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

study mode (the pair list of explained_pairs.py study): versions before
the last plain copy, with and without the 12-25 % copies; the largest
plain copy and the lowest version; per kind of copy the largest score.
runs mode: kept and acted-on pairs up to each threshold.

    py -3 explained_score.py study <study.tsv> [--top 12]
    py -3 explained_score.py runs <runs.tsv> [--thresholds 4,6,8,10,12,15,20]
"""
import argparse
import csv
import math

PROCESSED = ("sharpen.png", "blur.png", "brighter.png", "saturated.png")
SHIFTED = "jpeg-q60-shifted-to-png.png"
TINY = ("scale-12", "scale-25")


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
    fwd, rev = num(r, "base_fwd"), num(r, "base_rev")
    if fwd is None or rev is None:
        return None
    k = ["k1_pmin", "k2_pmin"]
    kc = k + ["kc1_pmin", "kc2_pmin"]
    ckc = kc + ["ck1_pmin", "ckc1_pmin", "ck2_pmin", "ckc2_pmin"]
    return {"fwd": fwd, "rev": rev, "core-high": max(fwd, rev), "core-low": min(fwd, rev),
            "pmin": num(r, "base_pmin"), "k": lowest(r, k), "kc": lowest(r, kc), "ckc": lowest(r, ckc),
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
    for name in ("fwd", "rev", "core-high", "core-low", "pmin", "pmin-box8", "k", "k-box8", "k-p999", "kc", "ckc"):
        def top_of(sel):
            vals = [d["m"][name] for d in data if sel(d) and d["m"][name] is not None]
            return max(vals) if vals else float("nan")
        v = sorted(d["m"][name] for d in versions if d["m"][name] is not None)
        all_, notiny = top_of(lambda d: d["plain"]), top_of(lambda d: d["plain"] and not d["tiny"])
        proc = top_of(lambda d: d["plain"] or d["processed"])
        before = lambda bar: sum(x <= bar for x in v)
        print(f"{name:10} {before(all_):12d} {before(notiny):11d} {before(proc):11d} {all_:11.2f} {notiny:10.2f} {v[0]:8.2f} {v[0] / all_:6.2f}")
    print()
    for name in ("core-high", "core-low", "pmin", "k", "kc", "ckc"):
        by = {}
        for d in data:
            if d["copy"] and d["m"][name] is not None:
                for n in (d["r"]["fa"], d["r"]["fb"]):
                    key = kind_of(n)
                    by[key] = max(by.get(key, 0), d["m"][name])
        print(name, "largest copy score per kind of file in the pair:")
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
        for name in ("fwd", "rev", "core-high", "core-low", "pmin", "k", "kc", "ckc"):
            cells = []
            for t in thresholds:
                kept = sum(r["label"] == "kept" and m[name] is not None and m[name] <= t for r, m in sel)
                acted = sum(r["label"] == "acted" and m[name] is not None and m[name] <= t for r, m in sel)
                cells.append(f"{kept:>3}/{acted:<5}")
            print(f"{name:10} " + " ".join(cells))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("study", "runs"))
    ap.add_argument("tsv")
    ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--thresholds", default="4,6,8,10,12,15,20")
    a = ap.parse_args()
    if a.mode == "study":
        study(a.tsv, a.top)
    else:
        runs(a.tsv, [float(t) for t in a.thresholds.split(",")])


if __name__ == "__main__":
    main()
