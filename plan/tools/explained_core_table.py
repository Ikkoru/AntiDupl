"""A pair list under a threshold: by the core's search and by the research
tool's table, per class, and every pair the two decide differently
(plan/10-explained-residual-core.md, Checks).

    py -3 explained_core_table.py <mode> pairs.tsv tool.tsv core.tsv
          [--threshold 12] [--limit 2]

mode       explained_peak.py's: says which of the list's rows are copies
           and which versions (wide, study, runs, layers, labels). In the
           wide set an edit that changed no pixel is a class of its own
pairs.tsv  the pair list (explained_pairs.py's)
tool.tsv   explained_residual.py's table of the same pairs
core.tsv   peak_core_pairs.py --out: the pairs a search by the core shows
           at the threshold, with the plain score of those the explanation
           brought under it

Per class: the pairs the core shows, how many of them only through the
explanation and how many it marks for a difference in one place; the
pairs the tool's table has at the threshold or under, by the plain score
(the higher of the two directions) and by the explained one. Then the
pairs only one of the two shows, with the core's difference, the tool's
plain score and its explained one.
"""
import argparse
import csv
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import explained_peak as ep  # noqa: E402
import explained_score as es  # noqa: E402


def rows(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("wide", "study", "runs", "layers", "labels"))
    ap.add_argument("pairs")
    ap.add_argument("tool")
    ap.add_argument("core")
    ap.add_argument("--threshold", type=float, default=12.0)
    ap.add_argument("--limit", type=float, default=2.0)
    a = ap.parse_args()
    core = {r["id"]: r for r in rows(a.core)}
    tool = {r["id"]: r for r in rows(a.tool)}
    n = Counter()
    differ = []
    for r in rows(a.pairs):
        c = ep.classify(a.mode, r, {}, 0)
        if c is None:
            continue
        if a.mode == "wide" and c == "version" and float(r["changed_most"] or 0) == 0:
            c = "no change"
        n[c, "listed"] += 1
        shown = core.get(r["id"])
        if shown:
            n[c, "shown"] += 1
            n[c, "explained"] += bool(shown["plain"])
            n[c, "marked"] += float(shown["peak"] or 0) > a.limit
        t = tool.get(r["id"])
        m = es.measures(t) if t and not t.get("skip") else None
        if m is None:
            n[c, "unmeasured"] += 1
            continue
        n[c, "tool plain"] += m["core-high"] <= a.threshold
        n[c, "tool explained"] += m["ckc-high"] <= a.threshold
        if bool(shown) != (m["ckc-high"] <= a.threshold):
            differ.append((c, r["id"], shown["difference"] if shown else "", m["core-high"], m["ckc-high"]))
    print(f"threshold {a.threshold:g}")
    print(f"{'class':10} {'listed':>6}  core: {'shown':>6} {'explained':>9} {'marked':>6}  "
          f"tool: {'plain':>6} {'explained':>9} {'unmeasured':>10}")
    for c in sorted({c for c, _ in n}):
        print(f"{c:10} {n[c, 'listed']:6}        {n[c, 'shown']:6} {n[c, 'explained']:9} {n[c, 'marked']:6}        "
              f"{n[c, 'tool plain']:6} {n[c, 'tool explained']:9} {n[c, 'unmeasured']:10}")
    print(f"\n{len(differ)} pairs only one of the two shows (class, pair, the core's difference, the tool's plain and explained):")
    for c, i, d, plain, explained in sorted(differ, key=lambda d: (d[0], d[1])):
        print(f"  {c:10} {i:44} {d and format(float(d), '8.4f') or '       -'} {plain:8.4f} {explained:8.4f}")


if __name__ == "__main__":
    main()
