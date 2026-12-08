"""Scores the single-image estimators of single_scale.py against a made
set's labels (T70): for each estimator and bar, how many pictures never
blown up it flags (false hits), and of the blown-up ones how many it
flags and how many it gives the right source size for (both axes within
--tol of the label's source_w/source_h), by group.

    py -3 single_scale_score.py <set dir>/labels.tsv <features.tsv>
        [--tol 0.03] [--by kernel|factor|kind|end] [--only <estimator>]

Groups of pictures never blown up: native (never resampled), reduced
(by the down kernel), and slight (only resampled down by 0.8-0.95 at the
end). Blown-up ones by --by: the up kernel (or `again <kernel>` when only
the final 1.1-1.3 resample enlarged it), the factor band, the kind of
original, whether it ended as a JPEG, or kernel-end, both.
"""
import argparse
import csv
import re
from collections import defaultdict

DESCALE = [1.05, 1.1, 1.15, 1.2, 1.25, 1.3, 1.4, 1.5, 1.6, 1.75, 1.9, 2.0,
           2.25, 2.5, 2.75, 3.0, 3.5, 4.0, 5.0]
BANDS = [(1.05, 1.3), (1.3, 1.7), (1.7, 2.5), (2.5, 9)]


def parse_resdet(s):
    out = []
    for tok in s.split(";") if s else []:
        v, c = tok.split(":")
        out.append((int(v), float(c)))
    return out


def est_resdet(f, bar):
    best = []
    for ax in ("x", "y"):
        d = parse_resdet(f["resdet_" + ax])
        best.append(d[0] if d and d[0][1] >= bar else None)
    if all(b is None for b in best):
        return False, None
    return True, tuple(b[0] if b else None for b in best)


def est_cut(f, bar):
    sx, sy = float(f["slope_x"]), float(f["slope_y"])
    if min(sx, sy) > bar:
        return False, None
    return True, (float(f["cut_x"]) if sx <= bar else None,
                  float(f["cut_y"]) if sy <= bar else None)


def est_near(f, bar):
    nx, ny = float(f["near_x"]), float(f["near_y"])
    if max(nx, ny) < bar:
        return False, None
    w, h = int(f["w"]), int(f["h"])
    return True, (w * (1 - nx) if nx >= bar else None, h * (1 - ny) if ny >= bar else None)


def est_dup(f, bar):
    """Exactly repeated columns (rows): a nearest-neighbour blow-up."""
    dx, dy = float(f["dup_x"]), float(f["dup_y"])
    if max(dx, dy) < bar:
        return False, None
    w, h = int(f["w"]), int(f["h"])
    return True, (w * (1 - dx) if dx >= bar else None, h * (1 - dy) if dy >= bar else None)


def est_descale(f, bar):
    """The residual curve over its value at the largest factor; the
    source is the largest factor still under the bar."""
    r = [float(v) for v in f["descale"].split(",")]
    r = [v / (r[-1] or 1e-9) for v in r]
    if r[1] >= bar:  # 1.1
        return False, None
    s = max(s for s, v in zip(DESCALE, r) if v < bar)
    w, h = int(f["w"]), int(f["h"])
    return True, (w / s, h / s)


def est_any(f, bar):
    """resdet at the bar, else repeated columns (rows) over 0.15."""
    flag, src = est_resdet(f, bar)
    if flag:
        return flag, src
    return est_dup(f, 0.15)


ESTIMATORS = {
    "resdet": (est_resdet, [0.5, 0.6, 0.65, 0.7, 0.8, 0.9]),
    "cut": (est_cut, [-6, -8, -10, -15]),
    "dup": (est_dup, [0.1, 0.15, 0.2]),
    "descale": (est_descale, [0.08, 0.1, 0.12, 0.15, 0.2]),
    "any": (est_any, [0.6, 0.65, 0.7, 0.8]),
}


def group(lab, by):
    g = group1(lab, "kernel" if by == "kernel-end" else by)
    if by == "kernel-end":
        g += " | " + ("jpeg" if lab["route"].split("; ")[-1].startswith("jpeg") else "png")
    return g


def group1(lab, by):
    route = lab["route"]
    if lab["upscaled"] != "1":
        if lab["native"] == "1":
            return "-native"
        m = re.search(r"down [\d.]+ ([^;\s]+)", route)
        return "-reduced " + m.group(1) if m else "-slight"
    if by == "kind":
        return lab["kind"]
    if by == "end":
        return "jpeg end" if route.split("; ")[-1].startswith("jpeg") else "png end"
    if by == "factor":
        x = float(lab["factor"])
        for a, b in BANDS:
            if a <= x < b:
                return f"x{a}-{b}"
    m = re.search(r"up [\d.]+ ([^;\s]+)", route)
    if m:
        return m.group(1)
    m = re.search(r"again [\d.]+ ([^;\s]+)", route)
    return "again " + (m.group(1) if m else "?")


def right(src, lab, tol):
    if src is None:
        return False
    ok = []
    for v, t in zip(src, (float(lab["source_w"]), float(lab["source_h"]))):
        if v is not None:
            ok.append(abs(v - t) <= tol * t)
    return bool(ok) and all(ok) and len(ok) == 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("labels")
    ap.add_argument("features")
    ap.add_argument("--tol", type=float, default=0.03)
    ap.add_argument("--by", default="kernel", choices=["kernel", "kernel-end", "factor", "kind", "end"])
    ap.add_argument("--only")
    a = ap.parse_args()
    with open(a.labels, encoding="utf-8") as f:
        labels = {r["id"]: r for r in csv.DictReader(f, delimiter="\t")}
    with open(a.features, encoding="utf-8") as f:
        feats = [r for r in csv.DictReader(f, delimiter="\t") if r["id"] in labels]
    print(f"{len(feats)} pictures measured; size right = both axes within {a.tol:.0%}")
    for name, (fn, bars) in ESTIMATORS.items():
        if a.only and name != a.only:
            continue
        print(f"\n== {name}")
        for bar in bars:
            n = defaultdict(int)
            hit = defaultdict(int)
            ok = defaultdict(int)
            for f in feats:
                lab = labels[f["id"]]
                g = group(lab, a.by)
                flag, src = fn(f, bar)
                n[g] += 1
                hit[g] += flag
                ok[g] += flag and right(src, lab, a.tol)
            print(f"-- bar {bar}")
            for g in sorted(n):
                if g.startswith("-"):
                    print(f"   {g[1:]:<24} {n[g]:>6}  false hits {hit[g] / n[g]:6.1%}")
                else:
                    print(f"   {g:<24} {n[g]:>6}  flagged {hit[g] / n[g]:6.1%}  size right {ok[g] / n[g]:6.1%}")


if __name__ == "__main__":
    main()
