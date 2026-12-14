"""The scale marks a build would show on a list of real pairs (T68, T70):
each pair the program would measure (the larger at least 1.21 times the
smaller's area, ScaleMarks.Measurable) measured with the core's adScaleCheck, the
marks then given as ScaleMarks gives them, the two-copy rule for the
green dot included (a smaller file named on one axis by two different
larger files of the list).

Input: a TSV with `first` and `second` columns of file paths (other
columns are carried through). Output: one row per pair measured, with
both sizes, whether each file is a JPEG (as the core's flag: Pillow
reads it as JPEG), line detail, whether the pair was aligned, resdet's
confidence and the JPEG grid's strength across and down, whether
resdet's detection lay on the larger JPEG's own block traces, the size
looked for (the whole larger at the smaller's scale), and the mark on
the larger and the smaller.
Then counts per mark, per `group` column value when there is one.

Pillow decodes the files (an animation's first frame), not the core,
so a file the core reads otherwise (a CMYK JPEG's colours, say) can
measure differently than in the program.

    py -3 pair_scale_marks.py <bin\\Release> <pairs.tsv> <out.tsv>
        [--group-column artist] [--workers 8] [--limit N]
"""
import argparse
import csv
import ctypes
import os
import sys
import time
from collections import Counter, defaultdict
from multiprocessing import Pool

from PIL import Image

Image.MAX_IMAGE_PIXELS = None
LINE_DETAIL_UPSCALED = 0.865  # CoreLib.LineDetailUpscaled
NAMED = 0.6  # CoreLib.ResdetNamed
GRID_NAMED = 5.0  # CoreLib.GridNamed
SOURCE_COPIES = 2  # ScaleMarks.SOURCE_COPIES
MIN_AREA_RATIO = 1.21  # ScaleMarks.MIN_AREA_RATIO


class Bitmap(ctypes.Structure):
    _fields_ = [("width", ctypes.c_uint32), ("height", ctypes.c_uint32), ("stride", ctypes.c_int32),
                ("format", ctypes.c_int32), ("data", ctypes.c_void_p)]


class Result(ctypes.Structure):
    _fields_ = [("lineDetail", ctypes.c_double), ("aligned", ctypes.c_int32),
                ("namedX", ctypes.c_float), ("namedY", ctypes.c_float),
                ("gridX", ctypes.c_float), ("gridY", ctypes.c_float),
                ("echoX", ctypes.c_int32), ("echoY", ctypes.c_int32),
                ("sourceWidth", ctypes.c_double), ("sourceHeight", ctypes.c_double)]  # as AntiDupl.h's adScaleCheckResult


_dll = None


def init(bin_dir):
    global _dll
    os.add_dll_directory(os.path.abspath(bin_dir))
    _dll = ctypes.CDLL(os.path.join(bin_dir, "AntiDupl.dll"))


def load(path):
    im = Image.open(path)
    jpeg = im.format == "JPEG"
    im.seek(0)
    im = im.convert("RGBA")
    raw = im.tobytes("raw", "BGRA")
    buf = ctypes.create_string_buffer(raw, len(raw))
    return Bitmap(im.width, im.height, im.width * 4, 1, ctypes.cast(buf, ctypes.c_void_p)), buf, jpeg


def measure(job):
    i, first, second = job
    try:
        b1, k1, j1 = load(first)
        b2, k2, j2 = load(second)
    except Exception as e:  # unreadable file: reported, not measured
        return i, None, f"{type(e).__name__}: {e}"
    a1, a2 = b1.width * b1.height, b2.width * b2.height
    # ScaleMarks.Measurable: a pair nearer in size is never measured nor
    # marked, and names no size for the two-copy rule.
    if max(a1, a2) < MIN_AREA_RATIO * min(a1, a2):
        return i, None, "too near in size"
    r = Result()
    t = time.perf_counter()
    err = _dll.adScaleCheck(ctypes.byref(b1), ctypes.byref(b2), int(j1), int(j2), ctypes.byref(r))
    seconds = time.perf_counter() - t
    if err:
        return i, None, f"adScaleCheck error {err}"
    return i, dict(w1=b1.width, h1=b1.height, jpeg1=int(j1), w2=b2.width, h2=b2.height, jpeg2=int(j2),
                   line_detail=r.lineDetail, aligned=r.aligned, named_x=r.namedX, named_y=r.namedY,
                   grid_x=r.gridX, grid_y=r.gridY, echo_x=r.echoX, echo_y=r.echoY,
                   source_w=r.sourceWidth, source_h=r.sourceHeight,
                   seconds=seconds), None


def named(r):
    """Whether the smaller's width and height are named, as
    ScaleCheckResult.NamedAcross and NamedDown."""
    return (r["named_x"] >= NAMED or r["grid_x"] >= GRID_NAMED,
            r["named_y"] >= NAMED or r["grid_y"] >= GRID_NAMED)


def marks(rows):
    """Adds larger, smaller, mark_larger and mark_smaller to each row, by
    ScaleMarks.MarkOf over the whole list."""
    named_by = defaultdict(set)
    for r in rows:
        r["larger"], r["smaller"] = (r["first"], r["second"]) if r["w1"] * r["h1"] > r["w2"] * r["h2"] \
            else (r["second"], r["first"])
        if r["line_detail"] == r["line_detail"] and any(named(r)):
            named_by[r["smaller"]].add(r["larger"])
    for r in rows:
        ld = r["line_detail"]
        if ld != ld:  # NaN: not measurable
            r["mark_larger"] = r["mark_smaller"] = ""
            continue
        x, y = named(r)
        r["mark_larger"] = "UP" if ld < LINE_DETAIL_UPSCALED or (x and y) else ""
        if x and y:
            r["mark_smaller"] = "SOURCE"
        elif x or y:
            r["mark_smaller"] = "SOURCE" if len(named_by[r["smaller"]]) >= SOURCE_COPIES else "LIKELY"
        else:
            # ScaleMarks.SameScale: a crop at the larger's scale.
            source = r["source_w"] * r["source_h"]
            same_scale = source > 0 and max(r["w1"] * r["h1"], r["w2"] * r["h2"]) < MIN_AREA_RATIO * source
            r["mark_smaller"] = "DOWN" if ld >= LINE_DETAIL_UPSCALED and not same_scale else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bin")
    ap.add_argument("pairs")
    ap.add_argument("out")
    ap.add_argument("--group-column")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()

    with open(a.pairs, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        src = list(reader)
        columns = reader.fieldnames
    if a.limit:
        src = src[:a.limit]
    jobs = [(i, r["first"], r["second"]) for i, r in enumerate(src)]
    rows, skipped = [], Counter()
    start = time.time()
    with Pool(a.workers, initializer=init, initargs=(a.bin,)) as pool:
        for n, (i, m, why) in enumerate(pool.imap_unordered(measure, jobs, chunksize=4), 1):
            if m is None:
                skipped[why if why == "too near in size" or why.startswith("adScaleCheck") else "unreadable"] += 1
                if why != "too near in size":
                    print(f"skipped: {why}: {src[i]['first']} | {src[i]['second']}", file=sys.stderr)
            else:
                rows.append(dict(src[i], **m))
            if n % 200 == 0:
                print(f"{n}/{len(jobs)} {time.time() - start:.0f} s", file=sys.stderr, flush=True)
    rows.sort(key=lambda r: (r["first"], r["second"]))
    marks(rows)

    out_cols = columns + ["w1", "h1", "jpeg1", "w2", "h2", "jpeg2", "line_detail", "aligned", "named_x",
                          "named_y", "grid_x", "grid_y", "echo_x", "echo_y", "source_w", "source_h",
                          "mark_larger", "mark_smaller", "seconds"]
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(out_cols)
        for r in rows:
            w.writerow([f"{r[c]:.4f}" if isinstance(r[c], float) else r[c] for c in out_cols])

    print(f"pairs {len(src)}: measured {len(rows)}, skipped {dict(skipped)}")
    groups = defaultdict(list)
    for r in rows:
        groups[r.get(a.group_column, "") if a.group_column else ""].append(r)
    for g in sorted(groups, key=lambda g: -len(groups[g])):
        rs = groups[g]
        large, small = Counter(r["mark_larger"] for r in rs), Counter(r["mark_smaller"] for r in rs)
        print(f"{g or 'all'}\t{len(rs)}\tlarger UP {large['UP']}\tsmaller SOURCE {small['SOURCE']} "
              f"LIKELY {small['LIKELY']} DOWN {small['DOWN']} none {small['']}\tunaligned "
              f"{sum(1 for r in rs if not r['aligned'])}")
    if rows:
        print(f"adScaleCheck {sum(r['seconds'] for r in rows) / len(rows):.2f} s per pair on average")


if __name__ == "__main__":
    main()
