"""The same picture but for a part: what two files of one pixel size share
exactly (plan/09-research-audit.md, Animation frames).

A re-save changes a picture everywhere it has detail; an edit leaves the
rest as it was, bit for bit. So where most of the detailed blocks of two
pictures are identical and some differ, one is an edit of the other,
whatever a whole-picture score says. This reads that for a pair list and
counts what a rule on the readings marks.

    py -3 exact_part.py read <pairs.tsv> <out.tsv> [--root DIR] [--workers 10]
          [--skip TEXT ...] [--having COLUMN ...]
    py -3 exact_part.py count <out.tsv> --by COLUMN[,COLUMN] [--where COLUMN=VALUE ...]
          [--rule "tile_exact>=0.5,max>=24" ...] [--below COLUMN=N]
    py -3 exact_part.py resaves <pairs.tsv> <dir> <out pairs.tsv> [--count 80]

read   pairs.tsv has id, a, b (paths; relative ones are joined to --root)
       and columns of its own, which are kept. Transparency is laid over
       white. Readings per pair, at full resolution, d being the largest
       channel difference of a pixel:
         note        "sizes differ" (no reading), "identical", or empty
         exact       share of the pixels with d = 0
         near        share with d <= NEAR
         busy        8x8 blocks, on the grid from the top left corner, where
                     either picture's luma spans BUSY levels or more
         busy_exact  share of those blocks with d = 0 throughout
         tile_exact  the same for TILE px tiles holding a busy block
         max, p99    of d
         strong24, strong64   pixels with d >= 24, >= 64
         cluster24   pixels of the largest connected group of d >= 24
         box24       share of the picture their bounding box covers
         differing   share of the busy blocks' bounding box that the
                     differing busy blocks' bounding box covers
         shift8, shift16, shift32   the largest difference between the
                     two pictures' mean luma over one block of that many
                     pixels a side: a re-save moves single pixels and
                     leaves a block's mean, a faint change of shading
                     moves the mean
         shift16_p99, shift16_half  the 99th percentile and the median
                     of that over the 16 px blocks (a change of the whole
                     picture raises these too)
       --skip leaves out pairs with a path holding TEXT, --having those
       with an empty COLUMN.
count  per value of the --by columns: the pairs, those with a reading,
       and those each --rule marks. A rule is a list of conditions on the
       readings (>= or <=), all of which must hold, or several such
       lists joined by "+", one of which must; RULE is the default.
       --below counts only pairs whose COLUMN is at most N (a score the
       table brought along).
resaves  the copies most likely to share blocks exactly, as a pair list
       for read: --count of the table's first files (spread over its
       order), each saved as a JPEG and that JPEG saved again, by RESAVES
       (the same settings, another quality, reduced chroma). The files go
       to <dir> (rebuildable; existing ones are kept).
"""
import argparse
import csv
import hashlib
import os
import sys
from collections import Counter
from multiprocessing import Pool

import numpy as np
from PIL import Image
from scipy import ndimage

Image.MAX_IMAGE_PIXELS = None
NEAR = 2
BUSY = 16
BLOCK = 8
TILE = 64
SHIFTS = (8, 16, 32)
READINGS = ["note", "width", "height", "exact", "near", "busy", "busy_exact", "tile_exact", "max", "p99",
            "strong24", "strong64", "cluster24", "box24", "differing",
            "shift8", "shift16", "shift32", "shift16_p99", "shift16_half"]
LUMA = np.array([0.299, 0.587, 0.114], dtype=np.float32)
# The same in thousandths, for the busy test: whole numbers, so that a
# block on the limit falls on the same side here and in the core.
LUMA_1000 = np.array([299, 587, 114], dtype=np.int32)
RULE = "tile_exact>=0.5,max>=24"


def load(path):
    im = Image.open(path)
    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", rgba.size, (255, 255, 255, 255)), rgba)
    return np.asarray(im.convert("RGB"))


def blocks(plane, size, how):
    """A per-pixel plane reduced over size x size blocks; the right and
    bottom rest is left out."""
    h, w = plane.shape[0] // size * size, plane.shape[1] // size * size
    cut = plane[:h, :w].reshape(h // size, size, w // size, size)
    return how(how(cut, axis=3), axis=1)


def box(mask):
    """(top, bottom, left, right) of a mask's true cells, bottom and right
    exclusive; None for an empty one."""
    rows, columns = np.nonzero(mask.any(axis=1))[0], np.nonzero(mask.any(axis=0))[0]
    return (rows[0], rows[-1] + 1, columns[0], columns[-1] + 1) if rows.size else None


def area(b):
    return (b[1] - b[0]) * (b[3] - b[2]) if b else 0


def reading(a, b):
    d = np.abs(a.astype(np.int16) - b.astype(np.int16)).max(axis=2)
    out = {"width": a.shape[1], "height": a.shape[0], "note": ""}
    if not d.any():
        out["note"] = "identical"
        return out
    luma_a, luma_b = a.astype(np.float32) @ LUMA, b.astype(np.float32) @ LUMA
    busy = busy_blocks(a) | busy_blocks(b)
    same = blocks(d, BLOCK, np.max) == 0
    k = TILE // BLOCK
    th, tw = busy.shape[0] // k * k, busy.shape[1] // k * k
    tile_busy = busy[:th, :tw].reshape(th // k, k, tw // k, k).any(axis=(1, 3))
    tile_same = same[:th, :tw].reshape(th // k, k, tw // k, k).all(axis=(1, 3))
    shift = {size: np.abs(blocks(luma_a - luma_b, size, np.mean)) for size in SHIFTS}
    strong = d >= 24
    group = 0
    if strong.any():
        marks, n = ndimage.label(strong)
        group = int(np.bincount(marks[strong]).max()) if n else 0
    out.update(
        exact=round(float((d == 0).mean()), 6), near=round(float((d <= NEAR).mean()), 6),
        busy=int(busy.sum()),
        busy_exact=round(float(same[busy].mean()), 6) if busy.any() else "",
        tile_exact=round(float(tile_same[tile_busy].mean()), 6) if tile_busy.any() else "",
        max=int(d.max()), p99=float(np.percentile(d, 99)),
        strong24=int(strong.sum()), strong64=int((d >= 64).sum()), cluster24=group,
        box24=round(area(box(strong)) / d.size, 6),
        differing=round(area(box(busy & ~same)) / max(1, area(box(busy))), 6) if busy.any() else "")
    for size, moved in shift.items():
        out[f"shift{size}"] = round(float(moved.max()), 2) if moved.size else ""
    if shift[16].size:
        out.update(shift16_p99=round(float(np.percentile(shift[16], 99)), 2),
                   shift16_half=round(float(np.median(shift[16])), 2))
    return out


def busy_blocks(rgb):
    """Which BLOCK px blocks' luma spans BUSY levels or more."""
    luma = rgb.astype(np.int32) @ LUMA_1000
    return blocks(luma, BLOCK, np.max) - blocks(luma, BLOCK, np.min) >= BUSY * 1000


def grid(path):
    """A picture's (height, width), a hash of each TILE px tile's pixels,
    and which tiles hold a busy block. Two pictures of one size have
    reading()'s tile_exact as the share of equal hashes among the tiles
    busy in either, without their pixels being compared."""
    rgb = load(path)
    h, w = rgb.shape[0] // TILE * TILE, rgb.shape[1] // TILE * TILE
    k = TILE // BLOCK
    busy = busy_blocks(rgb)[:h // BLOCK, :w // BLOCK].reshape(h // TILE, k, w // TILE, k).any(axis=(1, 3))
    tiles = rgb[:h, :w].reshape(h // TILE, TILE, w // TILE, TILE, 3).transpose(0, 2, 1, 3, 4)
    tiles = np.ascontiguousarray(tiles).reshape(-1, TILE * TILE * 3)
    hashes = np.array([int.from_bytes(hashlib.blake2b(t.tobytes(), digest_size=8).digest(), "little") for t in tiles],
                      dtype=np.uint64)
    return rgb.shape[:2], hashes, busy.ravel()


def one(row):
    out = dict(row)
    try:
        a, b = load(row["_a"]), load(row["_b"])
    except Exception as e:
        out["note"] = f"unreadable: {e}"[:80]
        return out
    if a.shape != b.shape:
        out.update(note="sizes differ", width=a.shape[1], height=a.shape[0])
        return out
    out.update(reading(a, b))
    return out


RESAVES = (                 # kind, the first file's quality and chroma, the second's
    ("same settings", (87, 0), (87, 0)),
    ("same settings 4:2:0", (85, 2), (85, 2)),
    ("higher quality", (87, 0), (92, 0)),
    ("lower quality", (87, 0), (80, 0)),
    ("chroma reduced", (87, 0), (87, 2)),
)


def resave(job):
    source, folder, name = job
    out = []
    os.makedirs(folder, exist_ok=True)
    picture = Image.fromarray(load(source))
    for kind, (q1, s1), (q2, s2) in RESAVES:
        first = os.path.join(folder, f"{name}-q{q1}-s{s1}.jpg")
        second = os.path.join(folder, f"{name}-q{q1}-s{s1}-again-q{q2}-s{s2}.jpg")
        if not os.path.exists(first):
            picture.save(first + ".tmp", "JPEG", quality=q1, subsampling=s1)
            os.replace(first + ".tmp", first)
        if not os.path.exists(second):
            Image.open(first).convert("RGB").save(second + ".tmp", "JPEG", quality=q2, subsampling=s2)
            os.replace(second + ".tmp", second)
        out.append({"id": f"{name}-{kind}", "a": first, "b": second, "kind": kind, "source": source})
    return out


def resaves(a):
    sources = sorted({r["a"] for r in rows_of(a.pairs)})
    sources = sources[::max(1, len(sources) // a.count)][:a.count]
    folder = os.path.abspath(a.dir)
    with Pool(a.workers) as pool:
        made = pool.map(resave, [(s, folder, f"{i:03d}") for i, s in enumerate(sources)])
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, ["id", "a", "b", "kind", "source"], delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(r for rows in made for r in rows)
    print(f"{len(sources)} pictures, {sum(map(len, made))} pairs -> {a.out}")


def rows_of(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def read(a):
    rows = rows_of(a.pairs)
    kept = []
    for r in rows:
        r["_a"], r["_b"] = (p if os.path.isabs(p) or not a.root else os.path.join(a.root, p) for p in (r["a"], r["b"]))
        if any(t.lower() in p.lower() for t in a.skip or () for p in (r["_a"], r["_b"])):
            continue
        if all(r[c] for c in a.having or ()):
            kept.append(r)
    own = [c for c in rows[0] if c not in READINGS and not c.startswith("_")] if rows else ["id", "a", "b"]
    notes = Counter()
    with Pool(a.workers) as pool, open(a.out + ".tmp", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, own + READINGS, delimiter="\t", lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        for n, r in enumerate(pool.imap(one, kept, chunksize=4)):
            w.writerow(r)
            notes[r.get("note", "")[:10] or "read"] += 1
            if (n + 1) % 1000 == 0:
                print(n + 1, "of", len(kept), file=sys.stderr, flush=True)
    os.replace(a.out + ".tmp", a.out)
    print(f"{len(kept)} pairs ({len(rows) - len(kept)} skipped): {dict(notes)} -> {a.out}")


def conditions(rule):
    """A rule's alternatives (split at "+"), each a list of (column, sign,
    value)."""
    out = []
    for alternative in rule.split("+"):
        out.append([])
        for part in alternative.split(","):
            sign = ">=" if ">=" in part else "<="
            column, value = part.split(sign)
            out[-1].append((column.strip(), sign, float(value)))
    return out


def marked(r, rule):
    """Whether a pair's readings meet every condition of one of the rule's
    alternatives; a pair without the reading does not."""
    return any(all(r[c] != "" and (float(r[c]) >= v if sign == ">=" else float(r[c]) <= v) for c, sign, v in alternative)
               for alternative in rule)


def count(a):
    rows = rows_of(a.table)
    for condition in a.where or ():
        column, value = condition.split("=", 1)
        rows = [r for r in rows if r[column] == value]
    for condition in a.below or ():
        column, value = condition.split("=", 1)
        rows = [r for r in rows if r[column] and float(r[column]) <= float(value)]
    by = a.by.split(",")
    rules = a.rule or [RULE]
    groups = {}
    for r in rows:
        g = groups.setdefault(tuple(r[c] for c in by), Counter())
        g["pairs"] += 1
        if r["note"] == "identical":
            g["identical"] += 1
        elif r["note"]:
            g["no reading"] += 1
        else:
            g["read"] += 1
            for rule in rules:
                g[rule] += marked(r, conditions(rule))
    columns = ["pairs", "identical", "no reading", "read"] + rules
    print("\t".join(by + columns))
    for key in sorted(groups):
        print("\t".join(list(key) + [str(groups[key][c]) for c in columns]))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("read")
    p.add_argument("pairs")
    p.add_argument("out")
    p.add_argument("--root")
    p.add_argument("--workers", type=int, default=10)
    p.add_argument("--skip", nargs="*")
    p.add_argument("--having", nargs="*")
    p = sub.add_parser("count")
    p.add_argument("table")
    p.add_argument("--by", required=True)
    p.add_argument("--where", nargs="*")
    p.add_argument("--below", nargs="*")
    p.add_argument("--rule", action="append")
    p = sub.add_parser("resaves")
    p.add_argument("pairs")
    p.add_argument("dir")
    p.add_argument("out")
    p.add_argument("--count", type=int, default=80)
    p.add_argument("--workers", type=int, default=10)
    a = ap.parse_args()
    {"read": read, "count": count, "resaves": resaves}[a.mode](a)


if __name__ == "__main__":
    main()
