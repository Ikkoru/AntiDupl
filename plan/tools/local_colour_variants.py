"""Variations of the local colour difference (plan 02, mode 3) on a pair
list, to see whether another thumbnail size, block size, colour space,
statistic or a correction separates copies from versions better (plan 09).

The core's measure: both pictures as 64 x 64 thumbnails (area average,
aspect ratio ignored), a 16 x 16 grid of 4 x 4 blocks, per block the RMS
difference over pixels and B, G, R, the largest block's as a percentage
of 255. Every variation keeps that frame and changes one thing:

  core        the core's own (checked against the program by --check)
  b2, b8      blocks of 2 x 2 or 8 x 8 thumbnail pixels
  t128b8      128 px thumbnail, the same 16 x 16 regions (finer pixels)
  t128b4      128 px thumbnail, a 32 x 32 grid (smaller regions)
  t32b2       32 px thumbnail, the same 16 x 16 regions (coarser pixels)
  mean        the difference of the blocks' mean colours (a 16 x 16
              thumbnail): blind to what moves within a block
  linear      in linear light
  ycc         in Y, Cb, Cr with the chroma differences halved
  oklab       in Oklab, as a share of the lightness range
  second      the second largest block
  top4        the mean of the four largest blocks
  norm4       the 4-norm over the blocks
  masked10,   the block's RMS divided by 1 + its activity / 10 (or 30),
  masked30    the activity the lower of the two pictures' standard
              deviations within the block: a difference in a flat place
              counts in full, one in a busy place less
  colour      core after the second picture's colours are fitted to the
              first's by a 3 x 4 matrix within the bounds of
              explained_residual.py (a brightness or saturation change)

    py -3 local_colour_variants.py <pairs.tsv> <out.tsv> [--workers N]
    py -3 local_colour_variants.py --check <core_search --tsv output> <out.tsv>

The pair list is explained_pairs.py's or one with columns id, a, b. The
output repeats its columns and adds one per variation; judge it with
explained_score.py and --columns.
"""
import argparse
import csv
import os
import sys
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import explained_residual as er  # noqa: E402

VARIANTS = ("core", "b2", "b8", "t128b8", "t128b4", "t32b2", "mean", "linear", "ycc", "oklab", "second", "top4",
            "norm4", "masked10", "masked30", "colour")


def thumbnail(path):
    """The picture as a 128 x 128 area average, float (the 64 and 32 px
    ones are its 2 x 2 and 4 x 4 means, which is the same average)."""
    try:
        arr, _ = er.load(path)
    except Exception as e:
        return path, None, f"{type(e).__name__}: {e}"[:100]
    wy, wx = er.area_weights(arr.shape[0], 128), er.area_weights(arr.shape[1], 128)
    out = np.empty((128, 128, 3), np.float32)
    for c in range(3):
        out[..., c] = (wx @ (wy @ arr[..., c].astype(np.float32)).T).T
    return path, out, ""


def init(libjxl):
    er.LIBJXL = libjxl


def shrink(t, factor):
    n = t.shape[0] // factor
    return t.reshape(n, factor, n, factor, 3).mean((1, 3))


def blocks(d2, size):
    """Per block the mean of d2 (squared differences, any trailing
    channels) over the block's pixels and channels."""
    n = d2.shape[0] // size
    return d2.reshape(n, size, n, size, -1).mean((1, 3, 4))


def linear(t):
    c = t / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4) * 255


def ycc(t):
    m = np.array([[0.299, 0.587, 0.114], [-0.168736, -0.331264, 0.5], [0.5, -0.418688, -0.081312]], np.float32)
    out = t @ m.T
    out[..., 1:] *= 0.5
    return out * np.sqrt(3)       # a grey difference reads as in B, G, R


def oklab(t):
    lin = linear(t) / 255
    m1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566],
                   [0.0883024619, 0.2817188376, 0.6299787005]])
    m2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099],
                   [0.0259040371, 0.7827717662, -0.8086757660]])
    return np.cbrt(lin @ m1.T) @ m2.T * 255 * np.sqrt(3)


def scores(ta, tb):
    a64, b64 = np.rint(shrink(ta, 2)), np.rint(shrink(tb, 2))
    out = {}

    def worst(x, y, size):
        return 100 * float(np.sqrt(blocks((x - y) ** 2, size).max())) / 255
    grid = np.sqrt(blocks((a64 - b64) ** 2, 4)).ravel()
    ordered = np.sort(grid)[::-1]
    out["core"] = 100 * float(ordered[0]) / 255
    out["b2"], out["b8"] = worst(a64, b64, 2), worst(a64, b64, 8)
    a128, b128 = np.rint(ta), np.rint(tb)
    out["t128b8"], out["t128b4"] = worst(a128, b128, 8), worst(a128, b128, 4)
    out["t32b2"] = worst(np.rint(shrink(ta, 4)), np.rint(shrink(tb, 4)), 2)
    out["mean"] = worst(shrink(ta, 8), shrink(tb, 8), 1)
    out["linear"] = worst(linear(a64), linear(b64), 4)
    out["ycc"] = worst(ycc(a64), ycc(b64), 4)
    out["oklab"] = worst(oklab(a64), oklab(b64), 4)
    out["second"] = 100 * float(ordered[1]) / 255
    out["top4"] = 100 * float(ordered[:4].mean()) / 255
    out["norm4"] = 100 * float((grid ** 4).mean() ** 0.25) / 255

    def activity(t):
        n = t.shape[0] // 4
        return t.reshape(n, 4, n, 4, 3).std((1, 3)).mean(2).ravel()
    act = np.minimum(activity(a64), activity(b64))
    for k in (10, 30):
        out[f"masked{k}"] = 100 * float((grid / (1 + act / k)).max()) / 255
    x = np.concatenate([b64.reshape(-1, 3), np.ones((64 * 64, 1))], 1)
    m, *_ = np.linalg.lstsq(x, a64.reshape(-1, 3), rcond=None)
    lin3, off = m[:3].T, m[3]
    diag, rest = np.diag(lin3), lin3 - np.diag(np.diag(lin3))
    fits = (er.COLOUR_DIAGONAL[0] <= diag.min() and diag.max() <= er.COLOUR_DIAGONAL[1]
            and np.abs(rest).max() <= er.COLOUR_OFF_DIAGONAL and np.abs(off).max() <= er.COLOUR_OFFSET)
    fitted = np.clip(x @ m, 0, 255).reshape(64, 64, 3) if fits else b64
    out["colour"] = min(out["core"], worst(a64, fitted, 4))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pairs")
    ap.add_argument("out")
    ap.add_argument("--libjxl", required=True, help="the folder of libjxl's programs")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    with open(args.pairs, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    if args.check:
        for r in rows:
            r["a"], r["b"], r["id"] = r["first"], r["second"], r["first"] + "|" + r["second"]
    paths = sorted({p for r in rows for p in (r["a"], r["b"])})
    thumbs = {}
    with Pool(args.workers, init, (args.libjxl,)) as pool:
        for n, (path, t, error) in enumerate(pool.imap_unordered(thumbnail, paths, chunksize=2), 1):
            if t is None:
                print("not loaded:", path, error, file=sys.stderr)
            else:
                thumbs[path] = t
            if n % 500 == 0:
                print(n, "of", len(paths), "pictures", file=sys.stderr, flush=True)
    fields = list(rows[0].keys()) + list(VARIANTS)
    worst = 0.0
    with open(args.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fields, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        for r in rows:
            if r["a"] in thumbs and r["b"] in thumbs:
                s = scores(thumbs[r["a"]], thumbs[r["b"]])
                if args.check:
                    worst = max(worst, abs(s["core"] - float(r["difference"])))
                r.update({k: f"{v:.4f}" for k, v in s.items()})
                w.writerow(r)
    if args.check:
        print(f"largest gap between this tool's core and the program's difference: {worst:.4f} over {len(rows)} pairs")


if __name__ == "__main__":
    main()
