"""The core's peak reading on a pair list, by copies and versions, beside
the research tool's reading of the same pairs
(plan/10-explained-residual-core.md, the peak mark).

    py -3 peak_core_pairs.py <mode> pairs.tsv core.tsv [--table tool.tsv]
          [--limit 2] [--low 1.4] [--out out.tsv]

mode       explained_peak.py's: says which of the list's rows are copies
           and which versions (layers, runs, labels, study, wide)
pairs.tsv  the pair list: id, a, b and the columns the mode reads
core.tsv   core_search.py --tsv --paths of a search over the pairs' files
           by a build with the reading; the pairs it holds between files
           of different rows are left out
--table    explained_residual.py's table of the same pairs: adds, for the
           pairs the core shows, how the core's mark and the tool's (its
           two comparisons with a filter alone, k1 and k2) agree
--out      per pair the core shows: id, class, difference, plain, peak

Prints, per class, the pairs the core shows and those it marks (a peak
over --limit, or over --low where the difference is at most
explained_peak.LOW_SCORE; both the list's own by default).
"""
import argparse
import csv
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import explained_peak as ep  # noqa: E402


def rows(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def key(a, b):
    return frozenset((os.path.normcase(os.path.abspath(a)), os.path.normcase(os.path.abspath(b))))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("wide", "study", "runs", "layers", "labels"))
    ap.add_argument("pairs")
    ap.add_argument("core")
    ap.add_argument("--table")
    ap.add_argument("--limit", type=float, default=ep.LIMIT)
    ap.add_argument("--low", type=float, default=ep.LOW_LIMIT)
    ap.add_argument("--out")
    a = ap.parse_args()
    core = rows(a.core)
    if core and "peak" not in core[0]:
        sys.exit("the search's table has no peak column: a build without the reading")
    shown = {key(r["first"], r["second"]): r for r in core}
    tool = {r["id"]: r for r in rows(a.table)} if a.table else {}
    listed, found, marked = Counter(), Counter(), Counter()
    agree = Counter()
    out = []
    for r in rows(a.pairs):
        c = ep.classify(a.mode, r, {}, 0)
        if c is None:
            continue
        listed[c] += 1
        hit = shown.get(key(r["a"], r["b"]))
        if hit is None:
            continue
        peak = float(hit["peak"] or 0)
        found[c] += 1
        limit = a.low if float(hit["difference"]) <= ep.LOW_SCORE else a.limit
        marked[c] += peak > limit
        out.append((r["id"], c, hit["difference"], hit["plain"], hit["peak"]))
        if r["id"] in tool and not tool[r["id"]].get("skip"):
            p = ep.peak(tool[r["id"]], ("k1", "k2"))
            if p is not None:
                agree[c, peak > limit, p["excess"] > limit] += 1
    for c in sorted(listed):
        print(f"{c:8} {listed[c]:5} listed, {found[c]:5} in the core's results, {marked[c]:5} of them marked")
    if tool:
        print("the core's mark against the tool's, for the pairs both have:")
        for c in sorted(listed):
            both, core_only = agree[c, True, True], agree[c, True, False]
            tool_only, neither = agree[c, False, True], agree[c, False, False]
            print(f"{c:8} both {both:5}, the core alone {core_only:5}, the tool alone {tool_only:5}, neither {neither:5}")
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter="\t", lineterminator="\n")
            w.writerow(["id", "class", "difference", "plain", "peak"])
            w.writerows(out)


if __name__ == "__main__":
    main()
