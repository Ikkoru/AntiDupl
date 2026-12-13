"""Whether a pair a matcher aligns would pass the aligned search's
threshold: lays b over a by the transform crop_matchers.py found, and
scores the overlap with plain Butteraugli at 768 px.

    py -3 crop_butteraugli.py <research folder> <method> <scratch folder>
                              [--min-inliers N] [--min-score X]
                              [--missed-at LEVELS] [--groups G,...] [--negatives]
                              [--butteraugli EXE] [--workers N]

Takes pairs-<method>.tsv's pairs with at least --min-inliers inliers (10;
for ncc a peak of --min-score, 0.8). With --missed-at 1,2,3,4 only the
pairs the baseline (baseline-L<level>.tsv) scores over 12 or not at all at
every level named. The pairs of different pictures are left out unless
--negatives is given: scored, they show whether an alignment on a shared
logo would pass.

Per pair, as the core's aligned score does: the image that shows the
picture larger is area-reduced to the other's scale (area_resize of
explained_residual.py) and resampled bicubically onto the other's pixels
by the transform; the overlap is the rectangle both cover. Scored twice:
by the matcher's transform alone ("fit"), and after OpenCV's ECC has
corrected it with an affine step on the overlap ("refined", the stand-in
for the core's patch refinement). Both pictures are area-reduced to a long
side of 768 px, saved as PNG, and compared by butteraugli_main with
--intensity_target 400; the first number it prints is the score. A third
score, "colour", is the refined one after the resampled picture's colours
are fitted to the other's by a 3 x 4 matrix (least squares, no bounds): what
a regrade leaves once it is explained. It would explain a recoloured
version as well, so it shows what a regraded crop needs, not a setting.

Output, appended and resumed by pair id: <research>\\results\\crop-matchers\\
butteraugli-<method>.tsv: id, group, inliers, the overlap's size, fit,
refined, colour, seconds.
"""
import argparse
import csv
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from explained_residual import area_resize  # noqa: E402

COLUMNS = ["id", "group", "inliers", "width", "height", "fit", "refined", "colour", "seconds"]
SIDE = 768
ECC_SIDE = 1024


def read_tsv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def load_rgb(path):
    im = Image.open(path)
    if getattr(im, "is_animated", False):
        im.seek(0)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, (255, 255, 255, 255)), im)
    return np.asarray(im.convert("RGB"))


def to3(m):
    return np.vstack([np.asarray(m, np.float64).reshape(2, 3), [0, 0, 1]])


def overlay(a, b, t):
    """(the reference, the other image area-reduced to its scale, the map
    from the reference's pixels to the reduced other's): the reference is
    the image whose pixels show the picture smaller. `t` maps b's pixels
    to a's."""
    scale = float(np.hypot(t[0, 0], t[1, 0]))
    if scale >= 1:
        frame, other, to_other = b, a, t            # a holds more pixels of the picture: reduced by 1 / scale
        factor = 1 / scale
    else:
        frame, other, to_other = a, b, np.linalg.inv(t)
        factor = scale
    h, w = other.shape[:2]
    size = (max(1, round(w * factor)), max(1, round(h * factor)))
    small = area_resize(other, size) if size != (w, h) else other
    reduce = np.diag([size[0] / w, size[1] / h, 1.0])
    m = reduce @ to_other                            # the frame's pixels to the reduced other's
    return frame, small, m


def warp(small, m, size):
    import cv2
    out = cv2.warpAffine(small, m[:2], size, flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_CONSTANT)
    mask = cv2.warpAffine(np.full(small.shape[:2], 255, np.uint8), m[:2], size, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    return out, mask


def covered(mask):
    """The rectangle (x0, y0, x1, y1) inside which the mask is full: its
    bounding box, drawn in until every pixel is covered."""
    ys, xs = np.nonzero(mask >= 254)
    if len(xs) < 64:
        return None
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    for _ in range(40):
        if x1 - x0 < 8 or y1 - y0 < 8:
            return None
        if (mask[y0:y1, x0:x1] >= 254).all():
            return int(x0), int(y0), int(x1), int(y1)
        dx, dy = max(1, (x1 - x0) // 100), max(1, (y1 - y0) // 100)
        x0, x1, y0, y1 = x0 + dx, x1 - dx, y0 + dy, y1 - dy
    return None


def refine(frame, warped, box):
    """The affine correction ECC finds between the frame and the warped
    image inside the box, as a 3 x 3 map of the frame's pixels; None when
    it doesn't converge."""
    import cv2
    x0, y0, x1, y1 = box
    f = min(1.0, ECC_SIDE / max(x1 - x0, y1 - y0))
    ref = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_RGB2GRAY)
    mov = cv2.cvtColor(warped[y0:y1, x0:x1], cv2.COLOR_RGB2GRAY)
    if f < 1:
        size = (round((x1 - x0) * f), round((y1 - y0) * f))
        ref, mov = cv2.resize(ref, size, interpolation=cv2.INTER_AREA), cv2.resize(mov, size, interpolation=cv2.INTER_AREA)
    w = np.eye(2, 3, dtype=np.float32)
    try:
        _, w = cv2.findTransformECC(ref.astype(np.float32), mov.astype(np.float32), w, cv2.MOTION_AFFINE,
                                    (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 200, 1e-6), None, 5)
    except cv2.error:
        return None
    # From the reduced box's pixels to the frame's: x = x_r / f + (x0, y0).
    to_frame = np.array([[1 / f, 0, x0], [0, 1 / f, y0], [0, 0, 1]])
    return to_frame @ to3(w) @ np.linalg.inv(to_frame)


def recoloured(ref, dist):
    """`dist` through the 3 x 4 colour matrix that brings it closest to
    `ref` (least squares over the pixels, in the files' own values)."""
    x = np.concatenate([dist.reshape(-1, 3).astype(np.float32), np.ones((dist.shape[0] * dist.shape[1], 1), np.float32)], 1)
    m, *_ = np.linalg.lstsq(x, ref.reshape(-1, 3).astype(np.float32), rcond=None)
    return np.clip(np.rint(x @ m), 0, 255).astype(np.uint8).reshape(dist.shape)


def butteraugli(exe, ref, dist, work, name, colour=False):
    """The score of the two pictures at the working size, and with `colour`
    also the score once dist's colours are fitted to ref's."""
    def fit(im):
        h, w = im.shape[:2]
        f = SIDE / max(w, h)
        return area_resize(im, (max(1, round(w * f)), max(1, round(h * f)))) if f < 1 else im

    ref, dist = fit(ref), fit(dist)
    paths = [os.path.join(work, f"{name}-{k}.png") for k in ("ref", "dist")]
    scores = []
    for other in [dist] + ([recoloured(ref, dist)] if colour else []):
        for path, im in zip(paths, (ref, other)):
            Image.fromarray(im).save(path, compress_level=1)
        run = subprocess.run([exe, paths[0], paths[1], "--intensity_target", "400"], capture_output=True, text=True)
        for path in paths:
            os.remove(path)
        if run.returncode != 0:
            raise RuntimeError(run.stderr[-300:])
        scores.append(float(run.stdout.split()[0]))
    return scores if colour else scores[0]


def score_pair(research, exe, work, pair, row):
    t0 = time.perf_counter()
    a, b = load_rgb(os.path.join(research, pair["a"])), load_rgb(os.path.join(research, pair["b"]))
    m0, m1, m2, m3 = (float(row[k]) for k in ("m0", "m1", "m2", "m3"))
    t = np.array([[m0, -m1, m2], [m1, m0, m3], [0, 0, 1]])
    frame, small, m = overlay(a, b, t)
    size = (frame.shape[1], frame.shape[0])
    out = dict(id=pair["id"], group=pair["group"], inliers=row["inliers"] or row["score"])
    warped, mask = warp(small, m, size)
    box = covered(mask)
    if box:
        x0, y0, x1, y1 = box
        out.update(width=x1 - x0, height=y1 - y0, fit=f"{butteraugli(exe, frame[y0:y1, x0:x1], warped[y0:y1, x0:x1], work, pair['id'] + '-f'):.4f}")
        fix = refine(frame, warped, box)
        if fix is not None:
            warped2, mask2 = warp(small, m @ fix, size)
            box2 = covered(mask2)
            if box2:
                x0, y0, x1, y1 = box2
                plain, colour = butteraugli(exe, frame[y0:y1, x0:x1], warped2[y0:y1, x0:x1], work, pair["id"] + "-r", True)
                out.update(refined=f"{plain:.4f}", colour=f"{colour:.4f}")
    out["seconds"] = f"{time.perf_counter() - t0:.2f}"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("research")
    ap.add_argument("method")
    ap.add_argument("scratch")
    ap.add_argument("--min-inliers", type=int, default=10)
    ap.add_argument("--min-score", type=float, default=0.8)
    ap.add_argument("--missed-at")
    ap.add_argument("--groups")
    ap.add_argument("--negatives", action="store_true")
    ap.add_argument("--butteraugli", default="butteraugli_main", help="libjxl's butteraugli_main, when it is not on PATH")
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    research = os.path.abspath(a.research)
    sys.path.insert(0, os.path.join(research, "pylib", "cv"))
    import cv2
    cv2.setNumThreads(1)
    results = os.path.join(research, "results", "crop-matchers")
    os.makedirs(a.scratch, exist_ok=True)
    root = os.path.join(research, "set-crops")
    pairs = {}
    for d in sorted(os.listdir(root)):
        if os.path.exists(os.path.join(root, d, "pairs.tsv")):
            pairs.update({p["id"]: p for p in read_tsv(os.path.join(root, d, "pairs.tsv"))})
    pairs.update({p["id"]: p for p in read_tsv(os.path.join(root, "real-pairs.tsv"))})
    missed = None
    if a.missed_at:
        for level in a.missed_at.split(","):
            rows = read_tsv(os.path.join(results, f"baseline-L{level}.tsv"))
            ids = {r["id"] for r in rows if not r["score"] or float(r["score"]) > 12}
            missed = ids if missed is None else missed & ids
    out_path = os.path.join(results, f"butteraugli-{a.method}.tsv")
    done = {r["id"] for r in read_tsv(out_path)} if os.path.exists(out_path) else set()
    todo = []
    for row in read_tsv(os.path.join(results, f"pairs-{a.method}.tsv")):
        if row["id"] in done or row["id"] not in pairs or not row["m0"] or row["mirror"] == "1":
            continue
        if row["kind"] == "negative" and not a.negatives:
            continue
        if a.groups and row["group"] not in a.groups.split(","):
            continue
        if missed is not None and row["id"] not in missed:
            continue
        aligned = float(row["score"]) >= a.min_score if row["score"] else int(row["inliers"]) >= a.min_inliers
        if aligned:
            todo.append(row)
    new_file = not os.path.exists(out_path)
    with open(out_path, "a", encoding="utf-8", newline="") as f, ThreadPoolExecutor(a.workers) as pool:
        w = csv.DictWriter(f, COLUMNS, delimiter="\t", lineterminator="\n", restval="")
        if new_file:
            w.writeheader()
        for i, out in enumerate(pool.map(lambda r: score_pair(research, a.butteraugli, a.scratch, pairs[r["id"]], r), todo)):
            w.writerow(out)
            f.flush()
            if i % 25 == 0:
                print(f"{a.method}: {i} of {len(todo)}", flush=True)
    print("done", out_path)


if __name__ == "__main__":
    main()
