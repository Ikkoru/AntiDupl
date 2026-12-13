"""Labels candidate pairs of an undecided folder by overlaying them at full
resolution, for testing a measure on real pairs nobody has judged yet
(plan/09-research-audit.md). Only what the pixels prove gets a firm label:

  identical      the same pixels (transparency laid over white)
  copy-exact     the larger is the smaller enlarged a whole number of times
                 by nearest neighbour, pixel for pixel (pixel art's usual
                 second upload)
  version-exact  two lossless files of one size that are the same within
                 EXACT_LEVELS everywhere but in part of the picture (at most
                 VERSION_SHARE_MAX of it), and differ there by STRONG_LEVELS
                 or more somewhere: no re-save does that, an edit does
  faint-exact    the same, but nowhere by STRONG_LEVELS: a palette entry
                 shifted, a few pixels a shade off. Proven different files,
                 not proven a version an eye would see: reported apart
  copy-likely    one size, or one aspect ratio with the larger reduced by an
                 exact area average: differences everywhere small (no
                 STRONG_LEVELS cluster, 99th percentile up to COPY_P99_MAX)
  version-likely the same, with a cluster of at least CLUSTER_MIN pixels
                 differing by STRONG_LEVELS or more while nine tenths of the
                 picture differ by QUIET_LEVELS at most
  unknown        anything else (other aspect ratios, a global change with
                 strong differences, an animation against a still)

The likely labels are this tool's guess and are reported apart from the
exact ones. An animated file is read by its first frame, as the core
reads it, and marked.

    py -3 pair_overlay_label.py <out.tsv> <pairs.tsv>... [--workers 10]

<pairs.tsv>: core_search.py --tsv tables (difference, transform, first,
second); a pair in several keeps each table's difference in a column named
after the file. out.tsv: id, a, b, label, the readings behind it, and
those columns; in explained_residual.py's input format.
"""
import argparse
import csv
import os
import sys
from multiprocessing import Pool

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import explained_residual as er  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
LOSSLESS = {"PNG", "GIF", "BMP"}
EXACT_LEVELS = 2
VERSION_SHARE_MAX = 0.30
STRONG_LEVELS = 64
QUIET_LEVELS = 16
COPY_P99_MAX = 40
CLUSTER_MIN = 25
ASPECT_TOLERANCE = 0.01


def load(path):
    im = Image.open(path)
    fmt, frames = im.format, getattr(im, "n_frames", 1)
    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", rgba.size, (255, 255, 255, 255)), rgba)
    return np.asarray(im.convert("RGB")), fmt, frames


def cluster(strong):
    """Pixels of the largest connected group of strong differences."""
    if not strong.any():
        return 0
    marks, n = ndimage.label(ndimage.binary_dilation(strong, iterations=1))
    return int(np.bincount(marks[strong]).max()) if n else 0


def label(row):
    out = dict(row)
    try:
        a, fa, na = load(row["a"])
        b, fb, nb = load(row["b"])
    except Exception as e:
        out.update(label="unknown", why=f"unreadable: {e}"[:80])
        return out
    if a.shape[0] * a.shape[1] < b.shape[0] * b.shape[1]:
        a, b, fa, fb, na, nb = b, a, fb, fa, nb, na
    (ha, wa), (hb, wb) = a.shape[:2], b.shape[:2]
    out.update(size_a=f"{wa}x{ha}", size_b=f"{wb}x{hb}", format_a=fa, format_b=fb, animated=int(na > 1 or nb > 1),
               megapixels=round(wb * hb / 1e6, 3))
    lossless = fa in LOSSLESS and fb in LOSSLESS
    if (ha, wa) != (hb, wb):
        if abs(wa / ha - wb / hb) > ASPECT_TOLERANCE * (wb / hb):
            out.update(label="unknown", why="aspect ratio")
            return out
        k = wa // wb
        if wa == wb * k and ha == hb * k and np.array_equal(np.repeat(np.repeat(b, k, 0), k, 1), a):
            out.update(label="copy-exact", why=f"nearest neighbour x{k}", scale=k)
            return out
        a = er.area_resize(a, (wb, hb))
        lossless = False
        out["scale"] = round(wa / wb, 4)
    d = np.abs(a.astype(np.int16) - b.astype(np.int16)).max(axis=2)
    if not d.any():
        out.update(label="identical", why="")
        return out
    changed = float((d > EXACT_LEVELS).mean())
    strong = d >= STRONG_LEVELS
    group = cluster(strong)
    p90, p99 = (float(v) for v in np.percentile(d, (90, 99)))
    out.update(changed=round(changed, 6), strong=int(strong.sum()), cluster=group, p90=p90, p99=p99, max=int(d.max()))
    if out["animated"] and na != nb:
        out.update(label="unknown", why="frame counts differ")
    elif lossless and changed <= VERSION_SHARE_MAX:
        out.update(label="version-exact" if strong.any() else "faint-exact", why=f"{changed:.4%} of the pixels differ")
    elif group >= CLUSTER_MIN and p90 <= QUIET_LEVELS:
        out.update(label="version-likely", why=f"cluster of {group} strong pixels")
    elif group < 4 and p99 <= COPY_P99_MAX:
        out.update(label="copy-likely", why="small differences everywhere")
    else:
        out.update(label="unknown", why="")
    return out


COLUMNS = ["label", "why", "size_a", "size_b", "format_a", "format_b", "animated", "megapixels", "scale",
           "changed", "strong", "cluster", "p90", "p99", "max"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("tables", nargs="+")
    ap.add_argument("--workers", type=int, default=10)
    a = ap.parse_args()
    pairs, names = {}, []
    for path in a.tables:
        name = os.path.splitext(os.path.basename(path))[0]
        names.append(name)
        with open(path, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                key = tuple(sorted((r["first"], r["second"])))
                pairs.setdefault(key, {"a": key[0], "b": key[1]})[name] = r["difference"]
    rows = [{"id": str(i), **p} for i, p in enumerate(sorted(pairs.values(), key=lambda p: (p["a"], p["b"])))]
    with Pool(a.workers) as pool, open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, ["id", "a", "b"] + COLUMNS + names, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        counts = {}
        for n, r in enumerate(pool.imap(label, rows, chunksize=8)):
            w.writerow(r)
            counts[r["label"]] = counts.get(r["label"], 0) + 1
            if (n + 1) % 500 == 0:
                print(n + 1, "of", len(rows), file=sys.stderr, flush=True)
    print(len(rows), "pairs:", dict(sorted(counts.items())))


if __name__ == "__main__":
    main()
