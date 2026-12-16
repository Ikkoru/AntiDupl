r"""What the marks leave among the pairs a Butteraugli search shows: for each
stored test set and each set of marks, the variants still unmarked at or
under a score, the lowest such score, and the copies the marks take along
(plan/09-research-audit.md, "The score range without variants").

    py -3 marks_range.py <results dir> [--low 1.4] [--shared 0.2]

<results dir> holds the tables of explained_residual.py (explained\,
real-sets\) and exact_part.py (exact-part\); nothing is measured here.

The marks:
  !       the peak reading over 2 (explained_peak.py); none for a pair that
          scores 2 or less, as in the core. --low is the limit tried for
          pairs that score 5 or less.
  part    exact_part.py's rule: the same picture but for a part.
  shared  the two files differ, and at least --shared of their tiles with
          detail are identical bit for bit: two files of one export.

A frame pair is "loop quiet" when its frames are a multiple of 15 apart
and no pixel differs by 24 levels (the same drawing a loop later), "loop
loud" with such a pixel, "other" when it is no repeat.
"""
import argparse
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import exact_part as ep  # noqa: E402
import explained_peak as pk  # noqa: E402
import explained_score as es  # noqa: E402

STEPS = (1, 2, 3, 5, 8, 12, 15)
LOW_SCORE = 5
NO_READING = 2
LOOP = 15
LOUD = 24


def rows(results, path):
    with open(os.path.join(results, path), encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def exact(r, rule, shared):
    """(part, shared) of one row of an exact_part.py table."""
    if r["tile_exact"] == "":
        return False, False
    return ep.marked(r, rule), shared <= float(r["tile_exact"]) < 1


def scored(results, mode, table, exact_table, rule, shared, pairs=None):
    """(class, score, peak, part, shared, kind) per pair of one set; a pair
    exact_part.py did not read is left out."""
    marks = {r["id"]: exact(r, rule, shared) for r in rows(results, exact_table)}
    changed = {}
    if pairs:
        changed = {r["id"]: float(r["changed"]) for r in rows(results, pairs) if r.get("changed")}
    out = []
    for r in rows(results, table):
        if r.get("skip") or r["id"] not in marks:
            continue
        m, p = es.measures(r), pk.peak(r)
        c = pk.classify(mode, r, changed, 0.0002)
        if m is None or c is None or m["ckc-high"] is None:
            continue
        out.append((c, m["ckc-high"], p["excess"] if p else None, *marks[r["id"]], r.get("kind", "")))
    return out


def frames(results, rule, shared):
    out = []
    for r in rows(results, "exact-part/frames-butteraugli.tsv"):
        loop = int(r["apart"]) % LOOP == 0
        quiet = float(r["max"]) < LOUD
        kind = "loop quiet" if loop and quiet else "loop loud" if loop else "other"
        peak = float(r["peak 15"]) if r["peak 15"] else None
        out.append(("version", float(r["butteraugli 15"]), peak, *exact(r, rule, shared), kind))
    return out


def peak_mark(score, excess, low):
    if excess is None or score <= NO_READING:
        return False
    return excess > (low if score <= LOW_SCORE else 2)


def regimes(low):
    return (
        ("no mark", lambda d: False),
        ("!", lambda d: peak_mark(d[1], d[2], 2)),
        ("!, part", lambda d: peak_mark(d[1], d[2], 2) or d[3]),
        (f"! from {low:g}, part", lambda d: peak_mark(d[1], d[2], low) or d[3]),
        ("!, part, shared", lambda d: peak_mark(d[1], d[2], 2) or d[3] or d[4]),
        (f"! from {low:g}, part, shared", lambda d: peak_mark(d[1], d[2], low) or d[3] or d[4]),
    )


def report(name, data, low):
    versions = [d for d in data if d[0] == "version"]
    copies = [d for d in data if d[0] == "copy"]
    print(f"\n== {name}: {len(versions)} variants, {len(copies)} copies")
    print(f"   {'score at or under':<44}" + "".join(f"{t:>6}" for t in STEPS) + "   lowest")
    for label, rule in regimes(low):
        left = [d for d in versions if not rule(d)]
        lowest = min((d[1] for d in left), default=None)
        print(f"   {'variants left: ' + label:<44}" + "".join(f"{sum(d[1] <= t for d in left):>6}" for t in STEPS)
              + (f"   {lowest:.2f}" if lowest is not None else "   none"))
    if copies:
        print(f"   {'copies':<44}" + "".join(f"{sum(d[1] <= t for d in copies):>6}" for t in STEPS))
        for label, rule in regimes(low)[1:]:
            held = [d for d in copies if rule(d)]
            print(f"   {'copies marked: ' + label:<44}" + "".join(f"{sum(d[1] <= t for d in held):>6}" for t in STEPS))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("results")
    ap.add_argument("--low", type=float, default=1.4)
    ap.add_argument("--shared", type=float, default=0.2)
    a = ap.parse_args()
    rule = ep.conditions(ep.RULE)

    def one(mode, table, exact_table, pairs=None):
        return scored(a.results, mode, table, exact_table, rule, a.shared, pairs)

    layers = one("layers", "explained/layers.tsv", "exact-part/layers.tsv")
    for kind in sorted({d[5] for d in layers if d[0] == "version"}):
        report(f"layer variants, {kind}", [d for d in layers if d[0] == "copy" or d[5] == kind], a.low)
    report("wide set", one("wide", "explained/wide.tsv", "exact-part/wide.tsv", "explained/wide-pairs.tsv"), a.low)
    report("wide set, pixel art and manga",
           one("wide", "explained/wide-kinds.tsv", "exact-part/wide-kinds.tsv", "explained/wide-kinds-pairs.tsv"), a.low)
    report("real folders, labelled by overlay", one("labels", "real-sets/labelled-explained.tsv", "exact-part/real-sets.tsv"), a.low)
    shown = frames(a.results, rule, a.shared)
    report("frames shown at 15", shown, a.low)
    for kind in ("loop quiet", "loop loud", "other"):
        report(f"frames, {kind}", [d for d in shown if d[5] == kind], a.low)


if __name__ == "__main__":
    main()
