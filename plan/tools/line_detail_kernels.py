"""Line detail against the filter that made the smaller copy (T70): the
study set its bar with smaller and genuine larger copies both made by a
box filter, the filter line detail reduces the larger with; real sites
make their smaller copies with sharper ones (DeviantArt's match
Lanczos).

From pictures at their true resolution (Research\\originals), pairs of a
smaller copy and a larger one whose history is known:

  smaller   the original (a crop at its own scale, at most --side px a
            side) reduced 1.25 to 4 times by box, bilinear, bicubic,
            Lanczos or Lanczos then sharpened, sometimes saved as JPEG
            (q75-95) after;
  genuine   the original itself, or the original reduced 0.7-0.9 times
            by box, bicubic or Lanczos (a larger copy that is itself a
            resample);
  upscale   the smaller blown up to the genuine's size by nearest,
            bilinear, bicubic or Lanczos, sometimes saved as JPEG q90.

Each pair's line detail (adLineDetail.cpp's measure, on the whole
images: the made pairs need no alignment) with the larger reduced by
box (the core's), bilinear, bicubic and Lanczos, and each reduction's
mean squared difference from the smaller (which filter reproduces it);
and ref_bicubic, ref_lanczos: the smaller's own line detail as an
upscale's, blown up to the larger's size by that filter and reduced
back by box (a pair over its ref reads sharper than an upscale would).
line_detail_kernels_score.py scores the table.

    py -3 line_detail_kernels.py <originals dir> <out.tsv>
        [--originals N] [--pairs N] [--side PX] [--workers N] [--seed S]

--pairs is per original, half genuine and half upscales, drawn at random
(seeded by the original's id).
"""
import argparse
import csv
import io
import os
import random
from multiprocessing import Pool

import numpy as np
from PIL import Image, ImageFilter

Image.MAX_IMAGE_PIXELS = None

SMALL_KERNELS = ["box", "bilinear", "bicubic", "lanczos", "lanczos-sharp"]
GENUINE_KERNELS = ["box", "bicubic", "lanczos"]
UP_KERNELS = ["nearest", "bilinear", "bicubic", "lanczos"]
FACTORS = [1.25, 1.5, 2, 2.5, 2.96, 4]
REDUCTIONS = ["box", "bilinear", "bicubic", "lanczos"]
PIL = {"box": Image.Resampling.BOX, "bilinear": Image.Resampling.BILINEAR,
       "bicubic": Image.Resampling.BICUBIC, "lanczos": Image.Resampling.LANCZOS,
       "nearest": Image.Resampling.NEAREST}
# The smaller's own line detail as an upscale's: blown up to the larger's
# size by this filter and reduced back by the box filter (what the pair
# would read if the larger were that upscale of the smaller).
REFERENCES = ["bicubic", "lanczos"]
COLS = ["original", "kind", "pair", "factor", "small_kernel", "small_jpeg", "large_kernel", "large_jpeg",
        "small_w", "small_h", "large_w", "large_h"] + \
       [f"ld_{r}" for r in REDUCTIONS] + [f"mse_{r}" for r in REDUCTIONS] + [f"ref_{r}" for r in REFERENCES]


def gray(im):
    """Simd::BgraToGray: BT.601 in fixed point, as the core reads a picture."""
    a = np.asarray(im.convert("RGB"), np.float64)
    return np.floor((a[..., 0] * 9798 + a[..., 1] * 19235 + a[..., 2] * 3735 + 16384) / 32768)


def resize(im, size, kernel):
    if kernel == "lanczos-sharp":
        return im.resize(size, PIL["lanczos"]).filter(ImageFilter.UnsharpMask(radius=0.66, percent=100, threshold=0))
    return im.resize(size, PIL[kernel])


def jpeg(im, q):
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=q)
    buf.seek(0)
    return Image.open(buf).convert("RGB")


def spans(scale, n_out, limit):
    """adLineDetail.cpp's Spans at the plain resize's offset: whole pixels
    whose centres fall in the footprint, counted equally."""
    m = np.zeros((n_out, limit))
    offset = 0.5 * scale - 0.5
    for o in range(n_out):
        e0 = scale * (o - 0.5) + offset + 0.5
        e1 = scale * (o + 0.5) + offset + 0.5
        first = max(0, int(np.ceil(e0 - 0.5)))
        last = min(limit, int(np.ceil(e1 - 0.5)))
        if last <= first:
            first = min(limit - 1, max(0, int(np.floor((e0 + e1) / 2))))
            last = first + 1
        m[o, first:last] = 1.0 / (last - first)
    return m


def reduce(g, w, h, kernel):
    H, W = g.shape
    if kernel == "box":
        return spans(H / h, h, H) @ g @ spans(W / w, w, W).T
    return np.asarray(Image.fromarray(g.astype(np.float32), "F").resize((w, h), PIL[kernel]), np.float64)


def lap(g):
    p = np.pad(g, 1, mode="edge")
    return np.abs(p[1:-1, :-2] + p[1:-1, 2:] + p[:-2, 1:-1] + p[2:, 1:-1] - 4 * g)


def ratio(s, r):
    """adLineDetail.cpp's Ratio."""
    gy, gx = np.gradient(s)
    grad = np.hypot(gx, gy)
    k = int((1 - 0.03) * (grad.size - 1))
    t = np.partition(grad.ravel(), k)[k]
    m = grad >= t
    kept, own = lap(r)[m].mean(), lap(s)[m].mean()
    return kept / own if min(kept, own) >= 0.5 else 1.0


def crop(im, side):
    w, h = im.size
    cw, ch = min(w, side), min(h, side)
    x, y = (w - cw) // 2, (h - ch) // 2
    return im.crop((x, y, x + cw, y + ch))


def job(args):
    oid, kind, path, n_pairs, side, seed = args
    rnd = random.Random(f"{seed}-{oid}")
    try:
        orig = crop(Image.open(path).convert("RGB"), side)
    except Exception:
        return []
    rows = []
    for i in range(n_pairs):
        # The larger: the original, or a resample of it (genuine either way).
        if rnd.random() < 0.5:
            large, large_kernel = orig, "original"
        else:
            large_kernel = rnd.choice(GENUINE_KERNELS)
            f0 = rnd.uniform(0.7, 0.9)
            large = resize(orig, (round(orig.width * f0), round(orig.height * f0)), large_kernel)
        factor = rnd.choice(FACTORS)
        sw, sh = round(large.width / factor), round(large.height / factor)
        if min(sw, sh) < 96:
            continue
        small_kernel = rnd.choice(SMALL_KERNELS)
        small = resize(orig, (sw, sh), small_kernel)
        small_jpeg = rnd.choice([0, 0, 75, 85, 95])
        if small_jpeg:
            small = jpeg(small, small_jpeg)
        pair = "genuine" if i % 2 == 0 else "upscale"
        large_jpeg = 0
        if pair == "upscale":
            large_kernel = rnd.choice(UP_KERNELS)
            large = small.resize(large.size, PIL[large_kernel])
            if rnd.random() < 0.4:
                large_jpeg = 90
                large = jpeg(large, 90)
        s, L = gray(small), gray(large)
        lds, mses = [], []
        for r in REDUCTIONS:
            red = reduce(L, sw, sh, r)
            lds.append(ratio(s, red))
            mses.append(float(((red - s)[4:-4, 4:-4] ** 2).mean()))
        refs = []
        for k in REFERENCES:
            up = np.asarray(Image.fromarray(s.astype(np.float32), "F").resize(large.size, PIL[k]), np.float64)
            refs.append(ratio(s, reduce(up, sw, sh, "box")))
        rows.append([oid, kind, pair, factor, small_kernel, small_jpeg, large_kernel, large_jpeg,
                     sw, sh, large.width, large.height] +
                    [f"{x:.4f}" for x in lds] + [f"{x:.3f}" for x in mses] + [f"{x:.4f}" for x in refs])
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("originals")
    ap.add_argument("out")
    ap.add_argument("--originals", dest="n", type=int, default=300)
    ap.add_argument("--pairs", type=int, default=8)
    ap.add_argument("--side", type=int, default=2048)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seed", default="ldk")
    a = ap.parse_args()
    with open(os.path.join(a.originals, "manifest.tsv"), encoding="utf-8", newline="") as f:
        manifest = [r for r in csv.DictReader(f, delimiter="\t")
                    if r["status"] in ("ok", "copied") and r["kind"] in ("drawn", "pixiv-old", "photo")
                    and r["width"].isdigit() and r["height"].isdigit()
                    and min(int(r["width"]), int(r["height"])) >= 400]
    rnd = random.Random(a.seed)
    by_kind = {}
    for r in manifest:
        by_kind.setdefault(r["kind"], []).append(r)
    # Drawn pictures first: the archive is mostly drawn art.
    share = {"drawn": 0.5, "pixiv-old": 0.3, "photo": 0.2}
    chosen = []
    for kind, rows in sorted(by_kind.items()):
        chosen += rnd.sample(rows, min(len(rows), round(a.n * share.get(kind, 0))))
    jobs = [(r["id"], r["kind"], os.path.join(a.originals, r["file"]), a.pairs, a.side, a.seed) for r in chosen]
    with open(a.out, "w", encoding="utf-8", newline="") as f, Pool(a.workers) as pool:
        w = csv.writer(f, delimiter="\t")
        w.writerow(COLS)
        done = 0
        for rows in pool.imap_unordered(job, jobs):
            w.writerows(rows)
            f.flush()
            done += 1
            if done % 25 == 0:
                print(f"{done} of {len(jobs)} originals", flush=True)


if __name__ == "__main__":
    main()
