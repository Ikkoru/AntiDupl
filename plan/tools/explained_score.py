"""Judges explained_residual.py's output as plan 07 judges a measure:
sorted by it, how many version pairs come before the last copy.

Measures, each from the columns of one comparison or the lowest of
several (a pair is explained by whichever way explains it best):

  fwd, rev    plain Butteraugli with the larger (reduced) image, or the
              smaller, as the reference; "core" is what the program
              shows: fwd where the working sizes differ, either where
              they are equal (there the core goes by checksum; given
              here as the worse case, the higher of the two, and as the
              better, the lower)
  pmin        plain, the largest value of the pointwise lower of the two
              maps
  k           after the size and filter steps, either direction, pmin
  kc          k, or with the JPEG step
  ckc         kc, or with the bounded colour step
  k-high,     as k and ckc, but of each comparison the higher of its two
  ckc-high    reference directions instead of pmin, and never above
              core-high: the explanation may lower a score, the choice
              of reference may not

study mode (the pair list of explained_pairs.py study): versions before
the last plain copy, with and without the 12-25 % copies; the largest
plain copy and the lowest version; per kind of copy the largest score.
runs mode: kept and acted-on pairs up to each threshold.
wide mode (a set of many pictures, each original against its copies and
edits, columns case, class and detail): per kind of picture (the case
name up to its last "-") the largest plain copy and the lowest edit, the
edits at or under their own picture's largest plain copy and under the
whole set's; per kind of copy and of edit the range of scores; plain
copies over and edits up to each threshold. With --pairs (the pair list
of explained_pairs.py made), an edit that changes less than --min-changed
of its picture's pixels is left out: it made no version.

--columns names the table's own columns as the measures instead (any
table with the pair list's columns and one score per column, such as
local_colour_variants.py's).

    py -3 explained_score.py study <study.tsv> [--top 12] [--columns a,b]
    py -3 explained_score.py runs <runs.tsv> [--thresholds 4,6,8,10,12,15,20]
    py -3 explained_score.py wide <wide.tsv> [--thresholds ...] [--columns a,b] [--measures a,b]
        [--pairs <pairs.tsv>] [--min-changed 0.0002]
"""
import argparse
import csv
import math

PROCESSED = ("sharpen.png", "blur.png", "brighter.png", "saturated.png")
SHIFTED = "jpeg-q60-shifted-to-png.png"
TINY = ("scale-12", "scale-25")
NAMES = ("fwd", "rev", "core-high", "core-low", "pmin", "pmin-box8", "k", "k-box8", "k-p999", "kc", "ckc", "k-high", "ckc-high")
RUN_NAMES = ("fwd", "rev", "core-high", "core-low", "pmin", "k", "ckc", "k-high", "ckc-high")
COLUMNS = None
WIDE_PROCESSED = ("unsharp mask", "saturation", "brightness", "Gaussian blur")
WIDE_SHIFTED = "3 px cut"
WIDE_TINY = ("12 %", "25 %")


def num(r, key):
    try:
        v = float(r.get(key, ""))
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) else v


def lowest(r, keys):
    vals = [v for v in (num(r, k) for k in keys) if v is not None]
    return min(vals) if vals else None


def measures(r):
    if COLUMNS:
        m = {c: num(r, c) for c in COLUMNS}
        return m if any(v is not None for v in m.values()) else None
    fwd, rev = num(r, "base_fwd"), num(r, "base_rev")
    if fwd is None or rev is None:
        return None
    k = ["k1_pmin", "k2_pmin"]
    kc = k + ["kc1_pmin", "kc2_pmin"]
    ckc = kc + ["ck1_pmin", "ckc1_pmin", "ck2_pmin", "ckc2_pmin"]
    def high(prefixes):
        vals = [max(f, v) for f, v in ((num(r, p + "_fwd"), num(r, p + "_rev")) for p in prefixes)
                if f is not None and v is not None]
        return min(vals + [max(fwd, rev)])
    return {"fwd": fwd, "rev": rev, "core-high": max(fwd, rev), "core-low": min(fwd, rev),
            "pmin": num(r, "base_pmin"), "k": lowest(r, k), "kc": lowest(r, kc), "ckc": lowest(r, ckc),
            "k-high": high(["k1", "k2"]), "ckc-high": high(["k1", "k2", "kc1", "kc2", "ck1", "ck2", "ckc1", "ckc2"]),
            "k-box8": lowest(r, ["k1_box8", "k2_box8"]), "pmin-box8": num(r, "base_box8"),
            "k-p999": lowest(r, ["k1_p999", "k2_p999"])}


def kind_of(name):
    for tag in ("scale-12", "scale-25", "scale-33", "scale-50", "scale-75", "scale-90", "upscale", "jpeg-q", "webp", "avif", "jxl"):
        if name.startswith(tag):
            return tag
    return name.rsplit(".", 1)[0]


def study(path, top):
    with open(path, encoding="utf-8", newline="") as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t") if not r.get("skip")]
    data = []
    for r in rows:
        m = measures(r)
        if m is None:
            continue
        names = (r["fa"], r["fb"])
        copy = r["class"] == "copy"
        data.append({"r": r, "m": m, "copy": copy,
                     "plain": copy and not any(n in PROCESSED or n == SHIFTED for n in names),
                     "processed": copy and any(n in PROCESSED for n in names) and SHIFTED not in names,
                     "tiny": any(n.startswith(TINY) for n in names)})
    versions = [d for d in data if not d["copy"]]
    print(len(data), "pairs:", sum(d["copy"] for d in data), "copies,", sum(d["plain"] for d in data), "plain,", len(versions), "versions")
    print()
    print(f"{'measure':10} {'versions before the last plain copy':>36} {'largest plain copy':>22} {'lowest':>8} {'ratio':>6}  versions <= largest processed copy")
    print(f"{'':10} {'all':>12} {'no tiny':>11} {'+processed':>11} {'all':>11} {'no tiny':>10} {'version':>8}")
    for name in COLUMNS or NAMES:
        def top_of(sel):
            vals = [d["m"][name] for d in data if sel(d) and d["m"][name] is not None]
            return max(vals) if vals else float("nan")
        v = sorted(d["m"][name] for d in versions if d["m"][name] is not None)
        all_, notiny = top_of(lambda d: d["plain"]), top_of(lambda d: d["plain"] and not d["tiny"])
        proc = top_of(lambda d: d["plain"] or d["processed"])
        before = lambda bar: sum(x <= bar for x in v)
        print(f"{name:10} {before(all_):12d} {before(notiny):11d} {before(proc):11d} {all_:11.2f} {notiny:10.2f} {v[0]:8.2f} {v[0] / all_:6.2f}")
    print()
    for name in COLUMNS or ("core-high", "core-low", "pmin", "k", "kc", "ckc"):
        by = {}
        for d in data:
            if d["copy"] and d["m"][name] is not None and SHIFTED not in (d["r"]["fa"], d["r"]["fb"]):
                for n in (d["r"]["fa"], d["r"]["fb"]):
                    key = kind_of(n)
                    by[key] = max(by.get(key, 0), d["m"][name])
        print(name, "largest copy score per kind of file in the pair (the shifted copy's pairs left out):")
        print("  " + ", ".join(f"{k} {v:.1f}" for k, v in sorted(by.items(), key=lambda kv: -kv[1])[:14]))
        low = sorted(versions, key=lambda d: d["m"][name] if d["m"][name] is not None else 1e9)[:top]
        print("  lowest versions: " + "; ".join(f"{d['r']['case']} {d['r']['fa']}~{d['r']['fb']} [{d['r']['class']}] {d['m'][name]:.2f}" for d in low))
        print()


def runs(path, thresholds):
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    data = [(r, measures(r)) for r in rows if not r.get("skip")]
    data = [(r, m) for r, m in data if m is not None]
    print(len(rows), "pairs,", len(data), "measured (the rest differ in aspect ratio or failed to load)")
    for run in sorted({r["run"] for r, _ in data}) + ["all"]:
        sel = [(r, m) for r, m in data if run in ("all", r["run"])]
        print(f"\n{run}: {sum(r['label'] == 'acted' for r, _ in sel)} acted on, {sum(r['label'] == 'kept' for r, _ in sel)} kept")
        print(f"{'measure':10} " + " ".join(f"{t:>9g}" for t in thresholds) + "   (kept / acted on, up to each threshold)")
        for name in COLUMNS or RUN_NAMES:
            cells = []
            for t in thresholds:
                kept = sum(r["label"] == "kept" and m[name] is not None and m[name] <= t for r, m in sel)
                acted = sum(r["label"] == "acted" and m[name] is not None and m[name] <= t for r, m in sel)
                cells.append(f"{kept:>3}/{acted:<5}")
            print(f"{name:10} " + " ".join(cells))
        if run == "all":
            ranks = (1, 6, 7, 8, 9, 10, 12, 15, 20)
            print("\nacted-on pairs scoring under the n-th lowest kept pair (and that pair's score), n = "
                  + ", ".join(str(n) for n in ranks))
            for name in COLUMNS or RUN_NAMES:
                kept = sorted(m[name] for r, m in sel if r["label"] == "kept" and m[name] is not None)
                acted = [m[name] for r, m in sel if r["label"] == "acted" and m[name] is not None]
                print(f"{name:10} " + " ".join(f"{sum(a < kept[n - 1] for a in acted):>4} ({kept[n - 1]:5.2f})"
                                               for n in ranks if n <= len(kept)))


def wide(path, thresholds, shown, pairs, min_changed):
    with open(path, encoding="utf-8", newline="") as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t") if not r.get("skip")]
    changed = {}
    if pairs:
        with open(pairs, encoding="utf-8", newline="") as f:
            changed = {r["id"]: float(r["changed"]) for r in csv.DictReader(f, delimiter="\t") if r.get("changed")}
    data = []
    dropped = {}
    for r in rows:
        m = measures(r)
        if m is None:
            continue
        if r["class"] != "copy" and changed.get(r["id"], 1) < min_changed:
            dropped[r["detail"]] = dropped.get(r["detail"], 0) + 1
            continue
        copy = r["class"] == "copy"
        detail = r["detail"]
        data.append({"r": r, "m": m, "copy": copy, "kind": r["case"].rsplit("-", 1)[0],
                     "plain": copy and not detail.startswith(WIDE_PROCESSED) and WIDE_SHIFTED not in detail,
                     "tiny": detail.startswith(WIDE_TINY)})
    kinds = sorted({d["kind"] for d in data})
    print(len(rows), "pairs,", len(data), "measured;", len({d["r"]["case"] for d in data}), "pictures:",
          ", ".join(f"{k} {len({d['r']['case'] for d in data if d['kind'] == k})}" for k in kinds))
    if dropped:
        print(f"left out, edits that change under {100 * min_changed:g} % of their picture's pixels:",
              ", ".join(f"{n} of '{k}'" for k, n in sorted(dropped.items())))
    for name in COLUMNS or shown:
        have = [d for d in data if d["m"].get(name) is not None]
        print(f"\n## {name}")
        top_case = {}
        for d in have:
            if d["plain"]:
                top_case[d["r"]["case"]] = max(top_case.get(d["r"]["case"], 0), d["m"][name])
        top_all = max(d["m"][name] for d in have if d["plain"])
        print("pictures | largest plain copy (without the 12-25 % ones) | median of the pictures' largest | lowest edit | "
              "edits at or under the largest plain copy of their own picture, of the kind, of the set")
        for kind in kinds + ["all"]:
            sel = [d for d in have if kind in ("all", d["kind"])]
            plain = [d["m"][name] for d in sel if d["plain"]]
            notiny = [d["m"][name] for d in sel if d["plain"] and not d["tiny"]]
            edits = [d for d in sel if not d["copy"]]
            tops = sorted(v for c, v in top_case.items() if kind in ("all", c.rsplit("-", 1)[0]))
            own = sum(d["m"][name] <= top_case.get(d["r"]["case"], -1) for d in edits)
            print(f"  {kind:10} {max(plain):8.2f} ({max(notiny):.2f}) {tops[len(tops) // 2]:8.2f} {min(d['m'][name] for d in edits):8.2f}   "
                  f"{own} of {len(edits)}, {sum(d['m'][name] <= max(plain) for d in edits)}, {sum(d['m'][name] <= top_all for d in edits)}")
        print(f"copies, by kind: median, 90th percentile, largest, pictures over {thresholds[0]:g}")
        by = {}
        for d in have:
            if d["copy"]:
                by.setdefault(d["r"]["detail"], []).append(d["m"][name])
        for detail, vals in sorted(by.items(), key=lambda kv: -max(kv[1])):
            vals.sort()
            print(f"  {detail:58} {vals[len(vals) // 2]:7.2f} {vals[len(vals) * 9 // 10]:7.2f} {vals[-1]:7.2f} {sum(v > thresholds[0] for v in vals):5d}")
        print("edits, by kind: lowest, 10th percentile, median, at or under their own picture's largest plain copy")
        by = {}
        for d in have:
            if not d["copy"]:
                by.setdefault(d["r"]["detail"], []).append((d["m"][name], d["m"][name] <= top_case.get(d["r"]["case"], -1)))
        for detail, vals in sorted(by.items()):
            vals.sort()
            print(f"  {detail:58} {vals[0][0]:7.2f} {vals[len(vals) // 10][0]:7.2f} {vals[len(vals) // 2][0]:7.2f} {sum(u for _, u in vals):5d} of {len(vals)}")
        print("threshold: plain copies over it (without the 12-25 % ones) / edits up to it")
        print("  " + "  ".join(f"{t:g}: {sum(d['plain'] and d['m'][name] > t for d in have)} "
                               f"({sum(d['plain'] and not d['tiny'] and d['m'][name] > t for d in have)}) / "
                               f"{sum(not d['copy'] and d['m'][name] <= t for d in have)}" for t in thresholds))


def main():
    global COLUMNS
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("study", "runs", "wide"))
    ap.add_argument("tsv")
    ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--thresholds", default="4,6,8,10,12,15,20")
    ap.add_argument("--columns")
    ap.add_argument("--measures", default="core-high,core-low,ckc,ckc-high")
    ap.add_argument("--pairs")
    ap.add_argument("--min-changed", type=float, default=0.0002)
    a = ap.parse_args()
    COLUMNS = a.columns.split(",") if a.columns else None
    thresholds = [float(t) for t in a.thresholds.split(",")]
    if a.mode == "study":
        study(a.tsv, a.top)
    elif a.mode == "runs":
        runs(a.tsv, thresholds)
    else:
        wide(a.tsv, thresholds, a.measures.split(","), a.pairs, a.min_changed)


if __name__ == "__main__":
    main()
