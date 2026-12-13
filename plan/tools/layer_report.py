"""Judges a measure on a layer-variant set: explained_residual.py's table
of layer_pairs.py's pairs (plan/09-research-audit.md).

    py -3 layer_report.py <layers.tsv> [--thresholds 12,15] [--measures core-high,ckc-high]

Per kind of pair (as-built, reduced-jpeg, same-jpeg) and size of the
change, for each of explained_score.py's measures named:

* how many variants score at or under each threshold: shown as copies;
* for the two JPEG kinds, how many variants score at or under their own
  base saved the same way (base-reduced-jpeg, base-same-jpeg): a plain
  copy of the same picture made the same way scores as high, so no
  threshold on this measure tells that variant from that copy; and how
  many score at or under the largest such base copy of the whole set,
  the lowest threshold that shows every one of those copies;
* the base copies themselves over each threshold: copies missed.
"""
import argparse
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import explained_score as es  # noqa: E402

SIZES = ("under 0.1 %", "0.1-1 %", "1-5 %", "5-10 %")
FLOOR = {"reduced-jpeg": "base-reduced-jpeg", "same-jpeg": "base-same-jpeg"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("table")
    ap.add_argument("--thresholds", default="12,15")
    ap.add_argument("--measures", default="core-high,ckc-high")
    a = ap.parse_args()
    thresholds = [float(t) for t in a.thresholds.split(",")]
    names = a.measures.split(",")
    rows = [r for r in csv.DictReader(open(a.table, encoding="utf-8", newline=""), delimiter="\t") if not r.get("skip")]
    for r in rows:
        r["m"] = es.measures(r)
    floor = {(r["case"], r["kind"]): r["m"] for r in rows if r["kind"].startswith("base-")}
    print(len(rows), "pairs measured;", sum(r["kind"] == "as-built" for r in rows), "as built")
    for name in names:
        print(f"\n== {name}")
        for kind in ("base-reduced-jpeg", "base-same-jpeg"):
            v = sorted(r["m"][name] for r in rows if r["kind"] == kind and r["m"][name] is not None)
            if v:
                over = ", ".join(f"{sum(x > t for x in v)} over {t:g}" for t in thresholds)
                print(f"{kind}: {len(v)} plain copies, median {v[len(v) // 2]:.2f}, largest {v[-1]:.2f}; {over}")
        head = "  ".join(f"<={t:g}" for t in thresholds)
        print(f"{'kind':13} {'size':12} {'n':>4}  {head}  lowest  median  at or under own base copy, the set's largest")
        for kind in ("as-built", "reduced-jpeg", "same-jpeg"):
            for size in SIZES + ("all",):
                g = [r for r in rows if r["kind"] == kind and (size == "all" or r["size"] == size) and r["m"][name] is not None]
                if not g:
                    continue
                v = sorted(r["m"][name] for r in g)
                counts = "  ".join(f"{sum(x <= t for x in v):4}" for t in thresholds)
                under = ""
                if kind in FLOOR:
                    pairs = [(r["m"][name], floor.get((r["case"], FLOOR[kind]), {}).get(name)) for r in g]
                    pairs = [(x, f) for x, f in pairs if f is not None]
                    top = max(m[name] for (c, k), m in floor.items() if k == FLOOR[kind] and m[name] is not None)
                    under = f"{sum(x <= f for x, f in pairs)} of {len(pairs)}, {sum(x <= top for x in v)}"
                print(f"{kind:13} {size:12} {len(g):4}  {counts}  {v[0]:6.2f}  {v[len(v) // 2]:6.2f}  {under}")


if __name__ == "__main__":
    main()
