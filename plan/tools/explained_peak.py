"""A second reading of the explained map: how far its peak stands above
the rest of it (plan/09-research-audit.md). A copy's leftover difference
is spread over the picture, so its largest value is little above the
map's own 99th percentile; a small edit is a peak on a quiet map, however
low the peak. Asks whether that tells the versions that score under the
threshold from the copies there.

    py -3 explained_peak.py <mode> <table.tsv> [--score ckc-high]
        [--thresholds 12,15] [--excess 1,1.5,2,3,4] [--ratio 2,3,4,6]
        [--pairs <pairs.tsv>] [--min-changed 0.0002] [--plain]

--plain reads the peak from the plain comparison's map instead (what the
core computes today), to see whether the reading needs the explanation.

The peak is read from the comparison that explains the pair best (the
lowest pmin among explained_residual.py's k, kc, ck and ckc comparisons
in both directions): excess = pmin - p99 of that map, ratio = pmin / p99.

Modes say which rows are copies and which versions:
  wide    explained_score.py's wide mode: plain copies, and edits
  study   its study mode: plain copies, and the version classes
  runs    pairs the user acted on (copies) and kept (versions)
  layers  layer_pairs.py's table: the base-* kinds are copies, the rest
          versions
  labels  pair_overlay_label.py's labels: copy-*, version-*

Per score threshold: the copies and versions at or under it, and for each
peak limit how many of those copies would be held back for a look (peak
over the limit) and how many of those versions still pass as copies.
"""
import argparse
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import explained_score as es  # noqa: E402

# The GUI's rule for "!" (ResultMarks.PEAK_LIMIT, PEAK_LOW_LIMIT and
# PEAK_LOW_DIFFERENCE): the limit, and the lower one for a low score.
LIMIT = 2.0
LOW_LIMIT = 1.4
LOW_SCORE = 5.0

PREFIXES = ("k1", "k2", "kc1", "kc2", "ck1", "ck2", "ckc1", "ckc2")


def marked(score, excess):
    return excess > (LOW_LIMIT if score <= LOW_SCORE else LIMIT)


def peak(r, prefixes=PREFIXES):
    best = None
    for p in prefixes:
        m, p99 = es.num(r, p + "_pmin"), es.num(r, p + "_p99")
        if m is not None and p99 is not None and (best is None or m < best[0]):
            best = (m, p99)
    if best is None:
        return None
    return {"excess": best[0] - best[1], "ratio": best[0] / max(best[1], 0.05)}


def classify(mode, r, changed, min_changed):
    """'copy', 'version' or None (left out)."""
    if mode == "wide":
        if r["class"] == "copy":
            d = r["detail"]
            return "copy" if not d.startswith(es.WIDE_PROCESSED) and es.WIDE_SHIFTED not in d else None
        return "version" if changed.get(r["id"], 1) >= min_changed else None
    if mode == "study":
        if r["class"] == "copy":
            names = (r["fa"], r["fb"])
            return "copy" if not any(n in es.PROCESSED or n == es.SHIFTED for n in names) else None
        return "version"
    if mode == "runs":
        return {"acted": "copy", "kept": "version"}.get(r["label"])
    if mode == "layers":
        return "copy" if r["kind"].startswith("base-") else "version"
    if mode == "labels":
        return r["label"].split("-")[0] if r["label"].startswith(("copy", "version")) else None
    raise SystemExit("unknown mode")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("wide", "study", "runs", "layers", "labels"))
    ap.add_argument("table")
    ap.add_argument("--score", default="ckc-high")
    ap.add_argument("--thresholds", default="12,15")
    ap.add_argument("--excess", default="1,1.5,2,3,4")
    ap.add_argument("--ratio", default="2,3,4,6")
    ap.add_argument("--pairs")
    ap.add_argument("--min-changed", type=float, default=0.0002)
    ap.add_argument("--plain", action="store_true")
    a = ap.parse_args()
    changed = {}
    if a.pairs:
        with open(a.pairs, encoding="utf-8", newline="") as f:
            changed = {r["id"]: float(r["changed"]) for r in csv.DictReader(f, delimiter="\t") if r.get("changed")}
    data = []
    with open(a.table, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r.get("skip"):
                continue
            m, p = es.measures(r), peak(r, ("base",) if a.plain else PREFIXES)
            c = classify(a.mode, r, changed, a.min_changed)
            if m is None or p is None or c is None or m[a.score] is None:
                continue
            data.append((c, m[a.score], p))
    copies = [d for d in data if d[0] == "copy"]
    versions = [d for d in data if d[0] == "version"]
    print(f"{len(copies)} copies, {len(versions)} versions; score {a.score}")
    for t in (float(x) for x in a.thresholds.split(",")):
        c = [d for d in copies if d[1] <= t]
        v = [d for d in versions if d[1] <= t]
        print(f"\nscore <= {t:g}: {len(c)} copies, {len(v)} versions")
        for key, limits in (("excess", a.excess), ("ratio", a.ratio)):
            for limit in (float(x) for x in limits.split(",")):
                held = sum(d[2][key] > limit for d in c)
                passed = sum(d[2][key] <= limit for d in v)
                print(f"  {key} <= {limit:g}: copies held back {held:5} ({100 * held / max(len(c), 1):5.1f} %), versions still passing {passed:4} of {len(v)}")


if __name__ == "__main__":
    main()
