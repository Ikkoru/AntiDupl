"""Scores line_detail_kernels.py's table: per way of reducing the larger
(box, bilinear, bicubic, Lanczos, "matched": whichever of them comes
nearest the smaller, and "relative": the box reduction's over the
smaller's own Lanczos round trip, ref_lanczos), the bar that keeps false
up marks on genuine pairs to a given share, and what share of upscales it
then marks; both broken down by the filter that made the smaller copy.
Then the relative rule at fixed bars, and its spread per kind of pair.

    py -3 line_detail_kernels_score.py <table.tsv> [--false 0.01]
"""
import argparse
import csv
from collections import defaultdict

import numpy as np

REDUCTIONS = ["box", "bilinear", "bicubic", "lanczos"]


def value(r, way):
    if way == "matched":
        best = min(REDUCTIONS, key=lambda k: float(r[f"mse_{k}"]))
        return float(r[f"ld_{best}"])
    if way == "relative":
        return float(r["ld_box"]) / float(r["ref_lanczos"])
    return float(r[f"ld_{way}"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("table")
    ap.add_argument("--false", type=float, default=0.01)
    a = ap.parse_args()
    with open(a.table, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    genuine = [r for r in rows if r["pair"] == "genuine"]
    upscale = [r for r in rows if r["pair"] == "upscale"]
    print(f"{len(genuine)} genuine pairs, {len(upscale)} upscales\n")
    kernels = sorted({r["small_kernel"] for r in rows})
    relative = "ref_lanczos" in rows[0]
    for way in REDUCTIONS + ["matched"] + (["relative"] if relative else []):
        g = np.array([value(r, way) for r in genuine])
        u = np.array([value(r, way) for r in upscale])
        # The bar: the genuine pairs' a.false quantile, excluding sharpened
        # smaller copies (no reduction can tell those apart).
        unsharpened = np.array([value(r, way) for r in genuine if r["small_kernel"] != "lanczos-sharp"])
        bar = float(np.quantile(unsharpened, a.false))
        print(f"== {way}: bar {bar:.3f} (genuine, unsharpened smaller, {a.false:.0%} under it)")
        if way == "box":
            print(f"   at the core's 0.865: genuine {np.mean(g < 0.865):.1%} marked, upscales {np.mean(u < 0.865):.1%} found")
        print(f"   upscales found: {np.mean(u < bar):.1%}")
        print("   smaller made by   genuine marked   upscales found   (n genuine, n upscales)")
        for k in kernels:
            gk = np.array([value(r, way) for r in genuine if r["small_kernel"] == k])
            uk = np.array([value(r, way) for r in upscale if r["small_kernel"] == k])
            print(f"   {k:16} {np.mean(gk < bar):8.1%}        {np.mean(uk < bar):8.1%}        ({len(gk)}, {len(uk)})")
        by_up = defaultdict(list)
        for r in upscale:
            by_up[(r["large_kernel"], r["large_jpeg"] != "0")].append(value(r, way))
        print("   upscale kernel (JPEG after): found  " + ", ".join(
            f"{k}{' jpeg' if j else ''} {np.mean(np.array(v) < bar):.0%}" for (k, j), v in sorted(by_up.items())))
        by_f = defaultdict(list)
        for r in upscale:
            by_f[r["factor"]].append(value(r, way))
        print("   by factor: " + ", ".join(f"{f}x {np.mean(np.array(v) < bar):.0%}" for f, v in sorted(by_f.items(), key=lambda t: float(t[0]))))
        print()
    if not relative:
        return
    plain = [r for r in genuine if r["small_kernel"] != "lanczos-sharp"]
    sharp = [r for r in genuine if r["small_kernel"] == "lanczos-sharp"]
    kernel_ups = [r for r in upscale if r["large_kernel"] != "nearest"]
    print("== relative at fixed bars (upscales: bilinear, bicubic, Lanczos)")
    for bar in (1.00, 1.02, 1.04, 1.06):
        share = lambda s: np.mean([value(r, "relative") < bar for r in s])
        print(f"   {bar:.2f}: genuine marked {share(plain):6.2%} (sharpened smaller {share(sharp):5.1%}),"
              f" upscales found {share(kernel_ups):6.2%}")
    print("\n   relative, quantiles 5, 25, 50, 75, 95 %:")
    groups = [(f"genuine, smaller by {k}", [r for r in genuine if r["small_kernel"] == k]) for k in kernels] + \
             [(f"upscale by {k} (PNG)", [r for r in upscale if r["large_kernel"] == k and r["large_jpeg"] == "0"])
              for k in sorted({r["large_kernel"] for r in upscale})]
    for label, sel in groups:
        q = np.quantile([value(r, "relative") for r in sel], [0.05, 0.25, 0.5, 0.75, 0.95])
        print(f"   {label:32} " + " ".join(f"{v:.3f}" for v in q))


if __name__ == "__main__":
    main()
