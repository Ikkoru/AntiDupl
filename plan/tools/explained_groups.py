"""Counts explained_residual.py's scores by any of the table's own columns:
for a pair list that is neither the study's, the runs' nor a made set's
(explained_score.py's three modes), such as pair_overlay_label.py's
labelled pairs of a folder (plan/09-research-audit.md).

    py -3 explained_groups.py <table.tsv> --by label[,folder]
        [--thresholds 12,15] [--measures core-high,ckc-high] [--where column=value]...

Per group: the pairs measured, and for each of explained_score.py's
measures named the count at or under each threshold, the lowest, the
median and the largest score. Rows the method skipped (another aspect
ratio) are counted apart.
"""
import argparse
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import explained_score as es  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("table")
    ap.add_argument("--by", required=True)
    ap.add_argument("--thresholds", default="12,15")
    ap.add_argument("--measures", default="core-high,ckc-high")
    ap.add_argument("--where", action="append", default=[])
    a = ap.parse_args()
    by, names = a.by.split(","), a.measures.split(",")
    thresholds = [float(t) for t in a.thresholds.split(",")]
    where = [w.split("=", 1) for w in a.where]
    rows = [r for r in csv.DictReader(open(a.table, encoding="utf-8", newline=""), delimiter="\t")
            if all(r.get(c) == v for c, v in where)]
    groups = {}
    for r in rows:
        m = None if r.get("skip") else es.measures(r)
        groups.setdefault(tuple(r[c] for c in by), []).append(m)
    head = "  ".join(f"<={t:g}" for t in thresholds)
    for name in names:
        print(f"\n== {name}\n{' / '.join(by):34} {'n':>5} {'skipped':>7}  {head}  lowest  median  largest")
        for key in sorted(groups):
            ms = groups[key]
            v = sorted(m[name] for m in ms if m and m[name] is not None)
            if not v:
                print(f"{' / '.join(key):34} {0:5} {len(ms):7}")
                continue
            counts = "  ".join(f"{sum(x <= t for x in v):4}" for t in thresholds)
            print(f"{' / '.join(key):34} {len(v):5} {len(ms) - len(v):7}  {counts}  {v[0]:6.2f}  {v[len(v) // 2]:6.2f}  {v[-1]:7.2f}")


if __name__ == "__main__":
    main()
