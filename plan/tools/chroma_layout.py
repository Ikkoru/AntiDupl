"""What a JPEG's chroma layout is worth in table quality, and how the
better-copy rule fares on pairs that differ in it (plan 09).

The rule (settings_study.better_copy) reads the luminance table's quality
and ignores the layout, so a 4:2:0 file passes for the equal of a 4:4:4
one at the same quality, and being smaller it wins the tie.

    chroma_layout.py make out.tsv --libjxl DIR [--workers N] SET...
        Every <SET>/<case>/original.* encoded at QUALITIES x LAYOUTS with
        Pillow (libjpeg-turbo, optimised Huffman tables), each compared
        with the original by Butteraugli (max and 3-norm, 400 nits) and
        SSIMULACRA2. A picture over CROP px on a side is cut to its
        central CROP x CROP first: the layout's cost depends on the
        pixel scale, so the picture is never reduced. Pictures already
        in out.tsv are skipped.
    chroma_layout.py report out.tsv
        Per kind of picture (the case name up to its last "-"): the
        4:4:4 quality that equals each subsampled file, and the errors
        of the rule and of the rule with a layout penalty on the pairs
        of one picture that differ in layout.
    chroma_layout.py files PAIRS.tsv...
        Counts the layouts and table qualities in pair lists with
        columns a and b (explained_pairs.py): how often real pairs
        differ in layout, or have a chrominance table of another
        quality than the luminance one.
"""
import argparse
import csv
import io
import itertools
import os
import statistics
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from multiprocessing import Pool

import numpy as np
from PIL import Image, ImageFile, JpegImagePlugin

QUALITIES = (50, 60, 70, 75, 80, 85, 90, 92, 95, 98)
LAYOUTS = {"444": 0, "422": 1, "420": 2}
CROP = 1536
INTENSITY = "400"
# Pillow gives a file's encoder one buffer of this size and fails ("broken
# data stream") when an optimised JPEG of a small picture needs more.
ImageFile.MAXBLOCK = 1 << 22

STD_LUMA = np.array([16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56,
                     14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
                     49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99], float)
STD_CHROMA = np.array([17, 18, 24, 47, 99, 99, 99, 99, 18, 21, 26, 66, 99, 99, 99, 99, 24, 26, 56, 99, 99, 99, 99, 99,
                       47, 66, 99, 99, 99, 99, 99, 99] + [99] * 32, float)


def table_quality(table, standard):
    """IJG quality whose scaled standard table has the sum closest to the
    file's (the order of the entries doesn't matter)."""
    total = float(np.sum(table))
    best = None
    for quality in range(1, 101):
        scale = 5000 / quality if quality < 50 else 200 - 2 * quality
        err = abs(np.clip(np.floor((standard * scale + 50) / 100), 1, 255).sum() - total)
        if best is None or err < best[0]:
            best = (err, quality)
    return best[1]


def run(args):
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


def init(libjxl):
    global LIBJXL
    LIBJXL = libjxl


def one_original(job):
    case, path = job
    im = Image.open(path)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        white = Image.new("RGBA", im.size, "white")
        im = Image.alpha_composite(white, im)
    im = im.convert("RGB")
    w, h = im.size
    cw, ch = min(w, CROP) // 16 * 16, min(h, CROP) // 16 * 16
    left, top = (w - cw) // 2, (h - ch) // 2
    im = im.crop((left, top, left + cw, top + ch))
    rows = []
    with tempfile.TemporaryDirectory(dir=os.environ.get("TEMP"), ignore_cleanup_errors=True) as tmp:
        ref = os.path.join(tmp, "ref.png")
        im.save(ref, compress_level=1)
        for quality in QUALITIES:
            for layout, code in LAYOUTS.items():
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=quality, subsampling=code, optimize=True)
                test = os.path.join(tmp, "test.png")
                Image.open(io.BytesIO(buf.getvalue())).convert("RGB").save(test, compress_level=1)
                out = run([os.path.join(LIBJXL, "butteraugli_main.exe"), ref, test, "--intensity_target", INTENSITY]).split()
                ssim = run([os.path.join(LIBJXL, "ssimulacra2.exe"), ref, test]).split()
                try:
                    rows.append({"case": case, "width": cw, "height": ch, "quality": quality, "layout": layout,
                                 "bytes": buf.tell(), "butteraugli_max": float(out[0]),
                                 "butteraugli_3norm": float(out[out.index("3-norm:") + 1]), "ssimulacra2": float(ssim[0])})
                except (ValueError, IndexError):
                    print("no score:", case, quality, layout, out, ssim, file=sys.stderr, flush=True)
    return rows


def make(args):
    jobs = []
    for root in args.sets:
        for case in sorted(os.listdir(root)):
            folder = os.path.join(root, case)
            if os.path.isdir(folder):
                found = [f for f in os.listdir(folder) if os.path.splitext(f)[0] == "original"]
                if found:
                    jobs.append((case, os.path.join(folder, found[0])))
    fields = ["case", "width", "height", "quality", "layout", "bytes", "butteraugli_max", "butteraugli_3norm", "ssimulacra2"]
    done = set()
    if os.path.exists(args.out):
        with open(args.out, encoding="utf-8", newline="") as f:
            done = {r["case"] for r in csv.DictReader(f, delimiter="\t")}
    jobs = [j for j in jobs if j[0] not in done]
    with open(args.out, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fields, delimiter="\t")
        if not done:
            w.writeheader()
        with Pool(args.workers, init, (args.libjxl,)) as pool:
            for n, rows in enumerate(pool.imap_unordered(one_original, jobs), 1):
                w.writerows(rows)
                f.flush()
                print(n, "of", len(jobs), file=sys.stderr, flush=True)


def kind_of(case):
    return case.rsplit("-", 1)[0] if "-" in case else "study"


def equal_quality(curve, score, lower_is_better):
    """The 4:4:4 quality whose score equals `score`, by linear
    interpolation along the picture's own 4:4:4 curve; the curve's end
    where the score lies beyond it."""
    pts = sorted(curve.items())
    sign = 1 if lower_is_better else -1
    if sign * score >= sign * pts[0][1]:
        return float(pts[0][0])
    for (q0, s0), (q1, s1) in zip(pts, pts[1:]):
        if sign * s0 >= sign * score >= sign * s1 and s0 != s1:
            return q0 + (q1 - q0) * (s0 - score) / (s0 - s1)
    return float(pts[-1][0])


def rule(a, b, penalty):
    """The better of two files of one picture by the rule: the higher
    quality when over 2 apart, else the smaller file. `penalty` is taken
    off a file's quality per layout."""
    qa, qb = a["quality"] - penalty[a["layout"]], b["quality"] - penalty[b["layout"]]
    if abs(qa - qb) > 2:
        return a if qa > qb else b
    return a if a["bytes"] < b["bytes"] else b


def report(args):
    with open(args.table, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    for r in rows:
        for k in ("quality", "bytes"):
            r[k] = int(r[k])
        for k in ("butteraugli_max", "butteraugli_3norm", "ssimulacra2"):
            r[k] = float(r[k])
    by_case = defaultdict(list)
    for r in rows:
        by_case[r["case"]].append(r)
    kinds = sorted({kind_of(c) for c in by_case})
    print(len(by_case), "pictures:", ", ".join(f"{k} {sum(kind_of(c) == k for c in by_case)}" for k in kinds))

    for metric, lower in (("butteraugli_3norm", True), ("butteraugli_max", True), ("ssimulacra2", False)):
        print(f"\n## 4:4:4 quality equal to a subsampled file, by {metric} (median; 10th-90th percentile)")
        for layout in ("422", "420"):
            print(f"\n{layout}: quality | " + " | ".join(kinds + ["all"]))
            for quality in QUALITIES:
                cells = []
                for kind in kinds + ["all"]:
                    found = []
                    for case, rs in by_case.items():
                        if kind not in ("all", kind_of(case)):
                            continue
                        curve = {r["quality"]: r[metric] for r in rs if r["layout"] == "444"}
                        mine = [r for r in rs if r["layout"] == layout and r["quality"] == quality]
                        if mine and len(curve) == len(QUALITIES):
                            found.append(equal_quality(curve, mine[0][metric], lower))
                    found.sort()
                    cells.append(f"{statistics.median(found):.0f} ({found[len(found) // 10]:.0f}-{found[-1 - len(found) // 10]:.0f})"
                                 if found else "-")
                print(f"  q{quality} | " + " | ".join(cells))

    print("\n## The rule on pairs of one picture that differ in layout")
    print("A pair counts when Butteraugli's 3-norm and SSIMULACRA2 agree which file is closer to the original and")
    print("the 3-norms are over 5 % apart. Per penalty (quality taken off a 4:2:2 / 4:2:0 file): wrong choices.")
    pairs = []
    for case, rs in by_case.items():
        for a, b in itertools.combinations(rs, 2):
            if a["layout"] == b["layout"]:
                continue
            by_b = a if a["butteraugli_3norm"] < b["butteraugli_3norm"] else b
            by_s = a if a["ssimulacra2"] > b["ssimulacra2"] else b
            lo, hi = sorted((a["butteraugli_3norm"], b["butteraugli_3norm"]))
            if by_b is by_s and hi > 1.05 * lo:
                pairs.append((case, a, b, by_b))
    print(len(pairs), "pairs")
    for p422, p420 in ((0, 0), (2, 4), (3, 6), (4, 8), (5, 10), (6, 12), (8, 15), (10, 20)):
        penalty = {"444": 0, "422": p422, "420": p420}
        wrong = Counter()
        total = Counter()
        near_wrong = near = 0
        for case, a, b, truth in pairs:
            miss = rule(a, b, penalty) is not truth
            for kind in (kind_of(case), "all"):
                total[kind] += 1
                wrong[kind] += miss
            if abs(a["quality"] - b["quality"]) <= 5:
                near += 1
                near_wrong += miss
        print(f"  -{p422}/-{p420}: " + ", ".join(f"{k} {wrong[k]}/{total[k]} ({100 * wrong[k] / total[k]:.1f} %)" for k in kinds + ["all"])
              + f"; qualities within 5: {near_wrong}/{near}")

    print("\n## Same quality, 4:4:4 against 4:2:0: how often the 4:2:0 file (always the smaller) is the closer one")
    for quality in QUALITIES:
        closer = total = 0
        gain = []
        for case, rs in by_case.items():
            a = [r for r in rs if r["quality"] == quality and r["layout"] == "444"]
            b = [r for r in rs if r["quality"] == quality and r["layout"] == "420"]
            if a and b and a[0]["butteraugli_max"] > 0:
                total += 1
                closer += b[0]["butteraugli_3norm"] < a[0]["butteraugli_3norm"]
                gain.append(b[0]["butteraugli_max"] / a[0]["butteraugli_max"])
        print(f"  q{quality}: {closer} of {total}; Butteraugli max of the 4:2:0 file over the 4:4:4 one, median {statistics.median(gain):.2f}")


def describe(path):
    try:
        im = Image.open(path)
    except Exception:
        return None
    if im.format != "JPEG" or not getattr(im, "quantization", None):
        return None
    q = im.quantization
    luma = table_quality(q[0], STD_LUMA)
    chroma = table_quality(q[1], STD_CHROMA) if 1 in q else None
    layout = {0: "444", 1: "422", 2: "420"}.get(JpegImagePlugin.get_sampling(im), "other") if im.mode != "L" else "grey"
    return luma, chroma, layout


def files(args):
    counts = Counter()
    layouts = Counter()
    gaps = Counter()
    seen = set()
    for table in args.tables:
        with open(table, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                a, b = describe(r["a"]), describe(r["b"])
                for path, d in ((r["a"], a), (r["b"], b)):
                    if d and path not in seen:
                        seen.add(path)
                        layouts[d[2]] += 1
                        if d[1] is not None:
                            gap = d[1] - d[0]
                            gaps["chroma table within 2 of the luma one" if abs(gap) <= 2 else
                                 "chroma table coarser by over 2" if gap < 0 else "chroma table finer by over 2"] += 1
                if not a or not b:
                    counts["not both JPEG"] += 1
                    continue
                counts["both JPEG"] += 1
                if a[2] != b[2]:
                    counts["both JPEG, layouts differ"] += 1
                    if abs(a[0] - b[0]) <= 2:
                        counts["both JPEG, layouts differ, luma quality within 2"] += 1
                    fine, coarse = (a, b) if (a[2], b[2]) in (("444", "420"), ("444", "422"), ("422", "420")) else (b, a)
                    if fine[0] < coarse[0] - 2:
                        counts["both JPEG, layouts differ, the subsampled file has the higher quality by over 2"] += 1
    for name, n in sorted(counts.items()):
        print(f"{n}\t{name}")
    print(len(seen), "JPEG files:", dict(layouts), dict(gaps))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    m = sub.add_parser("make")
    m.add_argument("out")
    m.add_argument("sets", nargs="+")
    m.add_argument("--libjxl", required=True)
    m.add_argument("--workers", type=int, default=6)
    r = sub.add_parser("report")
    r.add_argument("table")
    fl = sub.add_parser("files")
    fl.add_argument("tables", nargs="+")
    args = ap.parse_args()
    {"make": make, "report": report, "files": files}[args.mode](args)


if __name__ == "__main__":
    main()
