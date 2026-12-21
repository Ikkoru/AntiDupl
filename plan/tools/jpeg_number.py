"""The quality number the core reads off a JPEG's luminance table
(adCompression.cpp's GetJpegQuality), computed here the same way, and how
well each way of reading it fits what files are worth.

    py -3 jpeg_number.py check <images.tsv>
    py -3 jpeg_number.py worth <methods.tsv>=<work folder>... --curves <methods.tsv>...

check: core_search.py's --images table; every JPEG's number must be this
file's. Exit 1 on a difference.

worth: the 4:4:4 files of qs_gain.py --methods tables that jpeg_encoders.py
made (their folders hold the JPEGs), each placed on its crop's libjpeg
curve (--curves: the tables with the plain libjpeg saves): per encoder,
how far the number lies from that worth, for the number as the core reads
it and for the sum of the steps alone; and mozjpeg's median worth at each
of its qualities, the figures MOZ_WORTH holds.
"""
import argparse
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jpeg_tables  # noqa: E402

STD_LUMA = [16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56,
            14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
            49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99]
MOZ_LUMA = [16, 16, 16, 18, 25, 37, 56, 85, 16, 17, 20, 27, 34, 40, 53, 75, 16, 20, 24, 31, 43, 62, 91, 135,
            18, 27, 31, 40, 53, 74, 106, 156, 25, 34, 43, 53, 69, 94, 131, 189, 37, 40, 62, 74, 94, 124, 169, 238,
            56, 53, 91, 106, 131, 169, 226, 311, 85, 75, 135, 156, 189, 238, 311, 418]
MOZ_FIRST, MOZ_STEP = 20, 5
MOZ_WORTH = [18, 20, 25, 30, 34, 36, 43, 46, 51, 57, 63, 71, 75, 80, 87, 92]
WEIGHT = [((1 << 20) + s // 2) // s for s in STD_LUMA]


def scaled(base, quality, top=255):
    scale = 5000 // quality if quality < 50 else 200 - quality * 2
    return [min(max((entry * scale + 50) // 100, 1), top) for entry in base]


STANDARD = {tuple(scaled(STD_LUMA, q)): q for q in range(100, 0, -1)}
MOZ = {tuple(scaled(MOZ_LUMA, q, top)): q for top in (255, 32767) for q in range(100, 0, -1)}
SUMS = [sum(e * w for e, w in zip(scaled(STD_LUMA, q), WEIGHT)) for q in range(1, 101)]
PLAIN = [sum(scaled(STD_LUMA, q)) for q in range(1, 101)]


def moz_worth(quality):
    last = MOZ_FIRST + MOZ_STEP * (len(MOZ_WORTH) - 1)
    if quality <= MOZ_FIRST:
        return max(1, quality - (MOZ_FIRST - MOZ_WORTH[0]))
    if quality >= last:
        return MOZ_WORTH[-1] + ((100 - MOZ_WORTH[-1]) * (quality - last) + (100 - last) // 2) // (100 - last)
    i, part = divmod(quality - MOZ_FIRST, MOZ_STEP)
    return MOZ_WORTH[i] + ((MOZ_WORTH[i + 1] - MOZ_WORTH[i]) * part + MOZ_STEP // 2) // MOZ_STEP


def nearest(total, sums):
    """The first quality whose sum is nearest, as the core's loop takes it."""
    return 1 + min(range(100), key=lambda i: (abs(sums[i] - total), i))


def number_of(table):
    """(quality, standard) of a luminance table in natural order."""
    table = tuple(int(v) for v in table)
    if table in STANDARD:
        return STANDARD[table], True
    if table in MOZ:
        return moz_worth(MOZ[table]), False
    return nearest(sum(e * w for e, w in zip(table, WEIGHT)), SUMS), False


def plain_sum(table):
    """The number by the sum of the steps alone."""
    return nearest(sum(int(v) for v in table), PLAIN)


def check(images):
    bad = total = 0
    with open(images, encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r["type"] != "JPEG":
                continue
            with open(r["path"], "rb") as g:
                h = jpeg_tables.header(g.read())
            if h is None:
                continue
            total += 1
            want, standard = number_of(h[0])
            # The label's ~ says the table is not libjpeg's
            if int(r["number"]) != want or ("~" in r["quality"]) == standard:
                bad += 1
                print(f"DIFFERENT: {r['path']}: the core {r['number']} ({r['quality']}), this file {want}, standard {standard}")
    print(total, "JPEGs,", bad, "different")
    return 1 if bad or not total else 0


def worth(pairs, curve_tables):
    import numpy as np
    import qs_gain
    import restorable as rs
    curves = rs.curves_of([t + "=" for t in curve_tables])
    rows = []
    for pair in pairs:
        methods, work = pair.split("=", 1)
        for (case, scale, kind), ms in rs.scores_of(methods).items():
            full = curves.get((case, scale))
            if not kind.startswith("444") or len(kind) == 3 or not full or not set(qs_gain.QUALITIES) <= set(full):
                continue
            points = sorted(full)
            for setting, score in ms.get("jpeg", {}).items():
                with open(os.path.join(work, f"{case}-{scale}-{kind}-q{setting}.jpg"), "rb") as g:
                    table = jpeg_tables.header(g.read())[0]
                own = qs_gain.place_up(score, [full[k] for k in points], points)
                # Past the curve's top a file's worth is not told apart
                if own < 99.5:
                    rows.append((re.sub(r"\d+$", "", kind[3:]), setting, own, number_of(table)[0], plain_sum(table)))

    def spread(v):
        v = np.abs(np.asarray(v, float))
        return f"median {np.median(v):4.1f}  90th {np.percentile(v, 90):4.1f}  99th {np.percentile(v, 99):4.1f}"
    print("the number's distance from the worth of a 4:4:4 file, by encoder")
    for enc in sorted({r[0] for r in rows}):
        sel = [r for r in rows if r[0] == enc]
        print(f"  {enc:6} {len(sel):5} files  as the core reads it: {spread([r[3] - r[2] for r in sel])}   "
              f"by the sum of the steps: {spread([r[4] - r[2] for r in sel])}")
    moz = sorted({r[1] for r in rows if r[0] == "moz"})
    if moz:
        print("mozjpeg's median worth by its quality:",
              ", ".join(f"{s}: {np.median([r[2] for r in rows if r[0] == 'moz' and r[1] == s]):.1f}" for s in moz))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("check", "worth"))
    ap.add_argument("args", nargs="+")
    ap.add_argument("--curves", nargs="*", default=[])
    a = ap.parse_args()
    if a.command == "check":
        sys.exit(check(a.args[0]))
    worth(a.args, a.curves)
