"""Explained residual: Butteraugli on what a copy's making can't explain.

A plain comparison scores everything that differs between two files: the
resize filter, the JPEG's rounding, a brightness shift, and an edit, all
in one number, so a strongly compressed copy can outscore a subtly edited
version (plan/09-research-audit.md). Here one image (the source) is first
put through the degradation the other (the target) shows, and only the
rest is scored. Everything happens at the working size, where the core
compares (the longest side at most --side, by an exact area average, as
the core's AreaResize):

1. size: the larger image reduced to the smaller's size by each of
   several filters (Lanczos, area, nearest, point-sampled bilinear,
   Lanczos in linear light), the
   one the fit below leaves the least error for kept;
2. colour (optional, bounded): a 3x4 matrix fitted on 16x reduced
   copies, used only within the COLOUR_* limits, so a brightness or
   saturation shift is explained and a recolour is not;
3. filter: a KERNEL x KERNEL linear filter of sum 1 per Y, Cb and Cr
   plane, fitted by least squares on sampled pixels and fitted again
   without the worst TRIM of them, so an edit does not pull it. It takes
   up a blur, a sharpening, chroma subsampling's blur and a sub-pixel
   shift, and no change of level (that is step 2's, which has bounds);
4. codec: when the target is a JPEG compared at its own size, the source
   is saved with the target's quantisation tables and chroma layout and
   decoded again, so both carry the same rounding.

Each comparison runs Butteraugli (libjxl's butteraugli_main, 400 nits)
twice, each picture as the reference in turn, since Butteraugli masks by
its reference's own detail and the two ways differ by up to a factor of
two: <name>_fwd has the source side as the reference, _rev the target,
_pmin is the largest value of the map that takes the lower of the two at
each pixel, with that map's percentiles, its largest 8 px box mean and
the share of it over half its maximum. The comparisons:

  base   plain, as the core's mode 4: the larger reduced by area to the
         smaller (fwd: the larger is the reference, the core's choice
         where the working sizes differ)
  k1     the larger explains the smaller: steps 1 and 3
  kc1    with step 4;  ck1  with step 2;  ckc1  with both
  k2..   the smaller explains the larger (as reduced by Lanczos); step 4
         only when the two files have one size

explained_score.py takes the lowest over the directions: a copy is
explained in the direction it was made, a version in neither.

Input: a TSV with the columns id, a, b (paths) and any others, which are
copied through (explained_pairs.py writes it). Rows whose two pictures
differ in aspect ratio by over ASPECT_TOLERANCE get skip=aspect: this
tool does not align. Resumes: ids already in the output are left out.

    py -3 explained_residual.py pairs.tsv out.tsv --libjxl <bin folder>
        [--workers 10] [--side 768] [--limit N] [--starts lanczos,box,nearest,point,linear]

--starts names the filters step 1 may try: with a set whose copies were
made by one of them, leaving that one out shows what the kernel of step 3
explains alone, as it must for a copy made by any other program.
"""
import argparse
import csv
import io
import os

# one BLAS thread per worker: the pool is the parallelism
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import subprocess
import sys
import tempfile
from collections import OrderedDict
from multiprocessing import Pool

import numpy as np
from PIL import Image, JpegImagePlugin
from scipy import ndimage, sparse

Image.MAX_IMAGE_PIXELS = None

KERNEL = 7
TRIM = 0.05                 # share of sampled pixels left out of the second fit
SAMPLES = 60_000
RIDGE = 1e-3
ASPECT_TOLERANCE = 0.01
INTENSITY = "400"           # the core's BUTTERAUGLI_INTENSITY_TARGET
# The colour fit is used only when it stays this near identity: a +5 %
# brightness or +15 % saturation copy fits, a hue change does not.
COLOUR_DIAGONAL = (0.80, 1.25)
COLOUR_OFF_DIAGONAL = 0.15
COLOUR_OFFSET = 20.0
STARTS = ("lanczos", "box", "nearest", "point", "linear")

LIBJXL = ""
SIDE = 768
_cache = OrderedDict()


def load(path):
    """RGB uint8 pixels (transparency over white) and, for a JPEG, its
    tables and chroma layout."""
    if path in _cache:
        _cache.move_to_end(path)
        return _cache[path]
    if path.lower().endswith(".jxl"):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "d.png")
            subprocess.run([os.path.join(LIBJXL, "djxl.exe"), path, out, "--quiet"], check=True, capture_output=True)
            im = Image.open(out)
            im.load()
    else:
        im = Image.open(path)
        im.load()
    jpeg = None
    if im.format == "JPEG" and im.mode in ("RGB", "L") and getattr(im, "quantization", None):
        tables = [list(im.quantization[k]) for k in sorted(im.quantization)]
        jpeg = (tables, JpegImagePlugin.get_sampling(im) if im.mode == "RGB" else -1, im.mode)
    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        white = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        im = Image.alpha_composite(white, rgba)
    arr = np.asarray(im.convert("RGB"))
    _cache[path] = (arr, jpeg)
    while len(_cache) > 6:
        _cache.popitem(last=False)
    return arr, jpeg


def area_weights(n_in, n_out):
    """The n_out x n_in matrix of an area average: each output pixel is
    the mean of the input it covers, a partly covered input pixel weighted
    by its share, as the core's AreaResize. (Pillow's BOX gives an input
    pixel whole to the output pixel its centre falls in, which aliases at
    ratios that are not whole numbers.)"""
    edges = np.arange(n_out + 1) * (n_in / n_out)
    rows, cols, vals = [], [], []
    for o in range(n_out):
        lo, hi = edges[o], edges[o + 1]
        for i in range(int(np.floor(lo)), min(n_in, int(np.ceil(hi)))):
            share = min(hi, i + 1) - max(lo, i)
            if share > 0:
                rows.append(o)
                cols.append(i)
                vals.append(share)
    m = sparse.csr_matrix((vals, (rows, cols)), shape=(n_out, n_in), dtype=np.float32)
    return m.multiply(n_out / n_in).tocsr()


def area_resize(arr, size):
    w, h = size
    wy, wx = area_weights(arr.shape[0], h), area_weights(arr.shape[1], w)
    out = np.empty((h, w, 3), np.float32)
    for c in range(3):
        out[..., c] = (wx @ (wy @ arr[..., c].astype(np.float32)).T).T
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def reduce_to(arr, size, how):
    """arr at size (w, h) by the named filter."""
    w, h = size
    if (arr.shape[1], arr.shape[0]) == (w, h):
        return arr
    im = Image.fromarray(arr)
    if how == "lanczos":
        return np.asarray(im.resize((w, h), Image.LANCZOS))
    if how == "box":
        return area_resize(arr, (w, h))
    if how == "nearest":
        return np.asarray(im.resize((w, h), Image.NEAREST))
    if how == "linear":
        # Lanczos on light instead of on sRGB values, as programs that
        # resize in linear light do: thin bright lines stay brighter,
        # which no kernel on sRGB values and no colour matrix gives
        v = arr.astype(np.float32) / 255
        lin = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
        out = np.stack([np.asarray(Image.fromarray(lin[..., c].astype(np.float32), "F").resize((w, h), Image.LANCZOS))
                        for c in range(3)], axis=-1).clip(0, 1)
        out = np.where(out <= 0.0031308, out * 12.92, 1.055 * out ** (1 / 2.4) - 0.055)
        return np.clip(np.rint(out * 255), 0, 255).astype(np.uint8)
    # point-sampled bilinear: no low-pass before sampling, as many
    # programs and browsers reduce
    ys = (np.arange(h) + 0.5) * arr.shape[0] / h - 0.5
    xs = (np.arange(w) + 0.5) * arr.shape[1] / w - 0.5
    grid = np.meshgrid(ys, xs, indexing="ij")
    out = np.empty((h, w, 3), np.float32)
    for c in range(3):
        out[..., c] = ndimage.map_coordinates(arr[..., c].astype(np.float32), grid, order=1, mode="nearest")
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def working(arr):
    if max(arr.shape[:2]) <= SIDE:
        return arr
    f = SIDE / max(arr.shape[:2])
    size = (max(1, int(arr.shape[1] * f + 0.5)), max(1, int(arr.shape[0] * f + 0.5)))
    return area_resize(arr, size)


RGB2YCC = np.array([[0.299, 0.587, 0.114], [-0.168736, -0.331264, 0.5], [0.5, -0.418688, -0.081312]], np.float32)
YCC2RGB = np.linalg.inv(RGB2YCC).astype(np.float32)


def to_ycc(rgb):
    return rgb.astype(np.float32) @ RGB2YCC.T


def to_rgb8(ycc):
    return np.clip(np.rint(ycc @ YCC2RGB.T), 0, 255).astype(np.uint8)


def fit_colour(src, dst):
    """The 3x4 matrix taking src's colours to dst's, from 16x reduced
    copies; None when it leaves the bounds."""
    def low(a):
        h, w = a.shape[0] // 16 * 16, a.shape[1] // 16 * 16
        if h < 32 or w < 32:
            return None
        return a[:h, :w].astype(np.float32).reshape(h // 16, 16, w // 16, 16, 3).mean((1, 3)).reshape(-1, 3)
    s, d = low(src), low(dst)
    if s is None:
        return None, 0.0
    x = np.hstack([s, np.ones((len(s), 1), np.float32)])
    m, *_ = np.linalg.lstsq(x, d, rcond=None)
    m = m.T                                           # 3 x 4
    lin, off = m[:, :3], m[:, 3]
    distance = float(np.abs(lin - np.eye(3)).max())
    diagonal = np.diag(lin)
    ok = (diagonal.min() >= COLOUR_DIAGONAL[0] and diagonal.max() <= COLOUR_DIAGONAL[1]
          and np.abs(lin - np.diag(diagonal)).max() <= COLOUR_OFF_DIAGONAL and np.abs(off).max() <= COLOUR_OFFSET)
    return (m if ok else None), distance


def apply_colour(arr, m):
    out = arr.astype(np.float32) @ m[:, :3].T + m[:, 3]
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def fit_kernel(src, dst, rng):
    """The KERNEL x KERNEL filter of sum 1 that takes plane src nearest to
    plane dst, and its trimmed RMS error on the sample. The sum is fixed
    so that the filter explains no change of level: that is the colour
    step's, which has bounds."""
    r = KERNEL // 2
    h, w = src.shape
    padded = np.pad(src, r, mode="edge")
    n = min(SAMPLES, h * w)
    idx = rng.integers(0, h * w, n) if n < h * w else np.arange(h * w)
    ys, xs = np.divmod(idx, w)
    centre = (KERNEL * KERNEL) // 2
    mid = padded[ys + r, xs + r]
    cols = np.empty((n, KERNEL * KERNEL - 1), np.float32)
    k = 0
    for dy in range(KERNEL):
        for dx in range(KERNEL):
            if dy * KERNEL + dx != centre:
                cols[:, k] = padded[ys + dy, xs + dx] - mid
                k += 1
    y = dst[ys, xs] - mid

    def solve(rows):
        a = cols[rows].astype(np.float64)
        gram = a.T @ a
        lam = RIDGE * np.trace(gram) / gram.shape[0] + 1e-6
        return np.linalg.solve(gram + lam * np.eye(gram.shape[0]), a.T @ y[rows].astype(np.float64))

    u = solve(slice(None))
    res = np.abs(cols @ u.astype(np.float32) - y)
    keep = res <= np.quantile(res, 1.0 - TRIM)
    u = solve(keep)
    res = cols[keep] @ u.astype(np.float32) - y[keep]
    wts = np.insert(u, centre, 1.0 - u.sum())
    return wts.reshape(KERNEL, KERNEL).astype(np.float32), float(np.sqrt(np.mean(res * res)))


def filtered(src_rgb, dst_rgb, seed):
    """src put through the per-plane filters that bring it nearest dst;
    also the luma fit's error."""
    rng = np.random.default_rng(seed)
    s, d = to_ycc(src_rgb), to_ycc(dst_rgb)
    out = np.empty_like(s)
    error = 0.0
    for c in range(3):
        kernel, err = fit_kernel(s[..., c], d[..., c], rng)
        out[..., c] = ndimage.correlate(s[..., c], kernel, mode="nearest")
        if c == 0:
            error = err
    return to_rgb8(out), error


def through_jpeg(arr, jpeg):
    tables, sampling, mode = jpeg
    im = Image.fromarray(arr)
    args = {"qtables": tables}
    if mode == "L":
        im = im.convert("L")
    else:
        args["subsampling"] = sampling
    buf = io.BytesIO()
    im.save(buf, "JPEG", **args)
    return np.asarray(Image.open(io.BytesIO(buf.getvalue())).convert("RGB"))


def read_pfm(pfm):
    with open(pfm, "rb") as f:
        kind = f.readline().strip()
        w, h = map(int, f.readline().split())
        scale = float(f.readline())
        data = np.frombuffer(f.read(), "<f4" if scale < 0 else ">f4")
    return data.reshape(h, w, -1)[..., 0] if kind == b"PF" else data.reshape(h, w)


def one_way(ref, dist, tmp):
    """Butteraugli's max-norm, 3-norm and map of dist against ref."""
    a, b, pfm = (os.path.join(tmp, n) for n in ("a.png", "b.png", "m.pfm"))
    Image.fromarray(ref).save(a, compress_level=1)
    Image.fromarray(dist).save(b, compress_level=1)
    cmd = [os.path.join(LIBJXL, "butteraugli_main.exe"), a, b, "--intensity_target", INTENSITY, "--pnorm", "3",
           "--rawdistmap", pfm]
    text = subprocess.run(cmd, capture_output=True, text=True)
    nums = []
    for line in (text.stdout + text.stderr).splitlines():
        for tok in line.replace(":", " ").split():
            try:
                nums.append(float(tok))
            except ValueError:
                pass
    if len(nums) < 2:
        return float("nan"), float("nan"), None
    return nums[0], nums[-1], read_pfm(pfm)


def compare(x, y, tmp):
    """Two pictures of one size, each as Butteraugli's reference in turn.
    Butteraugli masks by its reference's own detail, so the two ways can
    differ by a factor of two: fwd has x as the reference, rev has y; pmin
    is the largest value of the map that takes, at each pixel, the lower
    of the two ways (a difference counts only where neither picture's own
    detail masks it), with that map's statistics."""
    if np.array_equal(x, y):
        return dict.fromkeys(("fwd", "rev", "pmin", "fwd3", "rev3", "p50", "p90", "p99", "p999", "box8", "over_half"), 0.0)
    fwd, fwd3, m1 = one_way(x, y, tmp)
    rev, rev3, m2 = one_way(y, x, tmp)
    out = {"fwd": fwd, "rev": rev, "fwd3": fwd3, "rev3": rev3}
    if m1 is not None and m2 is not None:
        m = np.minimum(m1, m2)
        q = np.quantile(m, [0.5, 0.9, 0.99, 0.999])
        out.update({"pmin": float(m.max()), "p50": q[0], "p90": q[1], "p99": q[2], "p999": q[3],
                    "box8": float(ndimage.uniform_filter(m, 8, mode="nearest").max()),
                    "over_half": float((m > 0.5 * m.max()).mean()) if m.max() > 0 else 0.0})
    return out


def measure(row):
    """One pair's row. A failure (another program holding a temporary
    file, a picture the tools can't take) is tried again, then written as
    a skipped row: one pair must not end a run of thousands."""
    error = ""
    for _ in range(3):
        try:
            with tempfile.TemporaryDirectory(dir=os.environ.get("TEMP"), ignore_cleanup_errors=True) as tmp:
                return _measure(row, tmp)
        except Exception as e:
            error = f"{type(e).__name__}: {e}"[:120]
    out = dict(row)
    out["skip"] = "error: " + error
    return out


def _measure(row, tmp):
    out = dict(row)
    try:
        a, ja = load(row["a"])
        b, jb = load(row["b"])
    except Exception as e:                      # an unreadable file is a row of the result
        out["skip"] = "load: " + str(e)[:80]
        return out
    # a has at least as many pixels as b
    if a.shape[0] * a.shape[1] < b.shape[0] * b.shape[1]:
        a, ja, b, jb = b, jb, a, ja
        out["swapped"] = 1
    (ha, wa), (hb, wb) = a.shape[:2], b.shape[:2]
    if abs(wa / ha - wb / hb) > ASPECT_TOLERANCE * (wb / hb):
        out["skip"] = "aspect"
        return out
    same = (ha, wa) == (hb, wb)
    out["scale"] = round(wa / wb, 4)
    seed = (wb * 31 + hb) & 0xFFFF
    # Everything is fitted at the working size: the core compares there,
    # and what the reduction to it averages away needs no explaining. The
    # JPEG step applies only to a target that is compared at its own size.
    wb_img, wa_img = working(b), working(a)
    wsize = wb_img.shape[1::-1]
    jb = jb if wb_img.shape == b.shape else None
    ja = ja if same and wb_img.shape == b.shape else None

    def put(name, res):
        for k, v in res.items():
            out[f"{name}_{k}"] = v

    put("base", compare(reduce_to(wa_img, wsize, "box"), wb_img, tmp))

    # direction 1: the larger explains the smaller
    best = None
    for how in (("box",) if same else STARTS):
        start = wa_img if same else reduce_to(reduce_to(a, (wb, hb), how), wsize, "box")
        sim, err = filtered(start, wb_img, seed)
        if best is None or err < best[0]:
            best = (err, how, start, sim)
    _, how, start1, sim1 = best
    out["start"] = how
    put("k1", compare(sim1, wb_img, tmp))
    if jb:
        put("kc1", compare(through_jpeg(sim1, jb), wb_img, tmp))
    colour, distance = fit_colour(start1, wb_img)
    out["colour_distance"] = round(distance, 4)
    out["colour_used"] = int(colour is not None)
    if colour is not None:
        simc, _ = filtered(apply_colour(start1, colour), wb_img, seed)
        put("ck1", compare(simc, wb_img, tmp))
        if jb:
            put("ckc1", compare(through_jpeg(simc, jb), wb_img, tmp))

    # direction 2: the smaller explains the larger (as reduced)
    target = wa_img if same else reduce_to(reduce_to(a, (wb, hb), "lanczos"), wsize, "box")
    sim2, _ = filtered(wb_img, target, seed)
    put("k2", compare(sim2, target, tmp))
    if ja:
        put("kc2", compare(through_jpeg(sim2, ja), target, tmp))
    colour2, _ = fit_colour(wb_img, target)
    if colour2 is not None:
        simc, _ = filtered(apply_colour(wb_img, colour2), target, seed)
        put("ck2", compare(simc, target, tmp))
        if ja:
            put("ckc2", compare(through_jpeg(simc, ja), target, tmp))
    return out


STAT = ("fwd", "rev", "pmin", "fwd3", "rev3", "p50", "p90", "p99", "p999", "box8", "over_half")
FIELDS = (["skip", "swapped", "scale", "start", "colour_distance", "colour_used"]
          + [f"{p}_{s}" for p in ("base", "k1", "kc1", "ck1", "ckc1", "k2", "kc2", "ck2", "ckc2") for s in STAT])


def init(libjxl, side, starts):
    global LIBJXL, SIDE, STARTS
    LIBJXL, SIDE, STARTS = libjxl, side, starts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pairs")
    ap.add_argument("out")
    ap.add_argument("--libjxl", required=True)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--side", type=int, default=768)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--starts", default=",".join(STARTS))
    args = ap.parse_args()
    with open(args.pairs, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    passed = list(rows[0].keys())
    done = set()
    if os.path.exists(args.out):
        with open(args.out, encoding="utf-8", newline="") as f:
            done = {r["id"] for r in csv.DictReader(f, delimiter="\t")}
    todo = [r for r in rows if r["id"] not in done][:args.limit]
    todo.sort(key=lambda r: (r["a"], r["b"]))     # neighbours share images: the workers' caches hit
    fresh = not done
    with open(args.out, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, passed + FIELDS, delimiter="\t", extrasaction="ignore")
        if fresh:
            w.writeheader()
        with Pool(args.workers, init, (args.libjxl, args.side, tuple(args.starts.split(",")))) as pool:
            for n, res in enumerate(pool.imap_unordered(measure, todo, chunksize=4), 1):
                for k, v in list(res.items()):
                    if isinstance(v, float):
                        res[k] = f"{v:.5g}"
                w.writerow(res)
                f.flush()
                if n % 100 == 0:
                    print(n, "of", len(todo), file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
