"""Judges the measures of metric_alternatives.py against Butteraugli on
the settings study's pairs: does any sort copies before versions
better, or add to it.

Reads the pairs' TSV (id, case, fa, fb, class), <folder>/prepared.tsv and
the measure tables in <folder> (libjxl, bmap, flip, smooth, cvvdp,
dino-*, learned, classic). A table that lacks pairs is left out, unless --partial
names it: then only the pairs it holds are judged, by every table. The
baseline is --baseline's base_fwd column (explained_residual.py's
output) when that file holds every pair judged, else libjxl.tsv's
bfly_max, the same value from the same tool. That file's other columns
join as statistics: base_rev (the smaller picture as Butteraugli's
reference), base_pmin (the largest value of the map that takes the lower
of the two ways at each pixel), that map's quantiles and largest 8x8 box
mean, and the two 3-norms. For each difference map with a
peak and a typical value, the peak over that value joins as a statistic
of its own (`peak:typical`), the typical value no smaller than a
hundredth of its median over the pairs.

A copy pair is plain unless one file is a processed copy (PROCESSED) or
the shifted one (SHIFTED); tiny files are those named scale-12* and
scale-25*. Per statistic, all pairs sorted by it, smallest first:

    before    version pairs up to the last plain copy: what the user
              looks through to see every copy; with every pair, and
              without the pairs that hold a tiny file; also up to the
              last copy of each processed kind and the last shifted one
    ratio     lowest version / highest plain copy; above 1 a threshold
              separates them. It depends on the statistic's scale
    gap       log(ratio) / log(median version / median plain copy): the
              same, free of the statistic's unit and exponent
    AUC       the chance a plain copy comes before a version
    medians   per class

What a statistic would add to the baseline: the near versions (those the
baseline puts within --near times its last plain copy) that it puts over
all its own plain copies, their lowest standing there (in the gap's
unit), and the copies the baseline has over --threshold that it puts
under every version the baseline has over it. The second look tests
that last count on unseen pictures: an illustration's bound is --margin
times the lowest value among the other illustrations' versions, and a
version of its own under that bound is one the rule would take for a
copy.

Writes to <folder> (names end in -<tag> with --tag):
    summary.tsv             every statistic: the above, its last plain
                            copy, its three lowest versions, each
                            class's median
    complement-summary.tsv  every statistic's counts of what it adds
    complement.tsv          each near version and each copy over the
                            threshold with every statistic's value over
                            that statistic's bound (its highest plain
                            copy for a version; its lowest version over
                            the threshold for a copy)
    second-look.tsv         every statistic as a second look: versions
                            taken for copies, copies freed per kind
    deciding.txt            with --deciding N: the ids of the N lowest
                            versions and N highest plain copies of every
                            statistic with at most DECIDING_BEFORE
                            versions before its last plain copy, for
                            metric_alternatives.py --first
and prints the tables as Markdown, with a combination of the baseline
and other statistics (logistic regression on logarithms, and small
trees), each illustration judged by a model fitted on the others; the
statistics are chosen inside each fit, greedily, by the fit's own cases.
The combination needs scikit-learn.

    py -3 metric_alternatives_report.py study-pairs.tsv <folder>
        [--baseline study.tsv] [--threshold 12] [--near 2] [--add 2]
        [--margin 0.7] [--fixed base_rev] [--no-combination]
        [--partial learned --tag learned]
"""
import argparse
import csv
import glob
import os
import sys

import numpy as np

VERSIONS = ("variant-minor", "variant-medium", "variant-major", "sketch", "wip-far", "wip-close",
            "edit-minor", "edit-medium", "edit-major")
PROCESSED = ("sharpen.png", "blur.png", "brighter.png", "saturated.png")
SHIFTED = "jpeg-q60-shifted-to-png.png"
TINY = ("scale-12", "scale-25")
FAMILIES = ("libjxl", "bmap", "flip", "smooth", "cvvdp", "dino-*", "learned", "classic")
REPEATS = ("bfly_max", "bfly_3norm", "bmap_max")    # the baseline file's base_fwd and base_fwd3 again
DECIDING_BEFORE = 150           # a statistic this good helps pick the pairs a judgement turns on
FLOOR = 1e-6                # values at or under 0 (identical pictures, PieAPP's sign) for logarithms


def read_tsv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def load(args):
    """ids, per-pair info, {statistic: values}, the baseline's name."""
    info = {r["id"]: r for r in read_tsv(args.pairs)}
    ids = {r["id"] for r in read_tsv(os.path.join(args.folder, "prepared.tsv")) if not r["skip"]}
    columns, family = {}, {}
    tables = {os.path.basename(path)[:-4]: read_tsv(path) for pattern in FAMILIES
              for path in sorted(glob.glob(os.path.join(args.folder, pattern + ".tsv")))}
    for name in args.partial:
        ids &= {r["id"] for r in tables[name]}
    for name, rows in tables.items():
        missing = len(ids - {r["id"] for r in rows})
        if missing:
            print(f"{name}.tsv lacks {missing} of the {len(ids)} pairs: left out", file=sys.stderr)
        else:
            for key in rows[0]:
                if key != "id":
                    columns[key] = {r["id"]: float(r[key]) for r in rows}
                    family[key] = name
    args.tag = "-" + args.tag if args.tag else ""
    baseline = "bfly_max"
    if args.baseline and os.path.exists(args.baseline):
        rows = {r["id"]: r for r in read_tsv(args.baseline)}
        if all(i in rows and rows[i].get("base_fwd") for i in ids):
            for key in ("base_fwd", "base_rev", "base_pmin", "base_fwd3", "base_rev3", "base_p50", "base_p90", "base_p99",
                        "base_p999", "base_box8"):
                columns[key] = {i: float(rows[i][key] or 0) for i in ids}
                family[key] = "baseline" if key in ("base_fwd", "base_rev", "base_pmin") else "baseline map"
            baseline = "base_fwd"
        else:
            print(f"{args.baseline} does not hold every pair: the baseline is libjxl.tsv's bfly_max", file=sys.stderr)
    if "bfly512" in next(iter(info.values())):
        columns["bfly512"] = {i: float(info[i]["bfly512"]) for i in ids}
        family["bfly512"] = "study"
    order = sorted(ids, key=int)
    values = {k: np.array([v[i] for i in order]) for k, v in columns.items()}
    for name, over, under in concentrations(values):
        # a pair identical over most of its area has a typical value of 0
        typical = np.maximum(values[under], 0.01 * np.median(values[under]))
        values[name] = np.where(values[over] > 0, values[over] / np.maximum(typical, FLOOR), 0.0)
        family[name] = "concentration"
    return order, [info[i] for i in order], values, family, baseline


def concentrations(values):
    """(name, numerator, denominator) of the statistics that say how far
    a difference map's peak stands over its typical value: a copy
    differs everywhere a little, a version somewhere a lot."""
    out = []
    for k in values:
        if k.endswith("_box3") and k[:-4] + "mean" in values:              # dino
            out.append((k + ":mean", k, k[:-4] + "mean"))
        if k.startswith("smooth_") and k.endswith("_median"):
            out.append((k[:-7] + ":median", k[:-7], k))
    for over, under in (("flip_box8", "flip_mean"), ("flip_max", "flip_mean"), ("cvvdp_map_box8", "cvvdp_map_mean"),
                        ("cvvdp_map_max", "cvvdp_map_mean"), ("base_pmin", "base_p50"), ("base_box8", "base_p50"),
                        ("base_pmin", "base_p90"), ("base_fwd", "base_fwd3"), ("bmap_max", "bmap_p50"), ("bmap_box8", "bmap_p50"),
                        ("bmap_box32", "bmap_p50"), ("bmap_max", "bmap_p90"), ("bmap_box8", "bmap_p90")):
        if over in values and under in values:
            out.append((f"{over}:{under.split('_')[-1]}", over, under))
    return out


def groups(rows):
    g = {}
    cls = np.array([r["class"] for r in rows])
    names = [(r["fa"], r["fb"]) for r in rows]
    g["version"] = np.isin(cls, VERSIONS)
    g["copy"] = cls == "copy"
    g["tiny"] = np.array([any(f.startswith(TINY) for f in n) for n in names])
    g["shifted"] = g["copy"] & np.array([SHIFTED in n for n in names])
    g["processed"] = g["copy"] & ~g["shifted"] & np.array([any(f in PROCESSED for f in n) for n in names])
    g["plain"] = g["copy"] & ~g["shifted"] & ~g["processed"]
    for kind in PROCESSED:
        g[kind] = g["processed"] & np.array([kind in n for n in names])
    g["case"] = np.array([r["case"] for r in rows])
    g["class"] = cls
    return g


def auc(neg, pos):
    """The chance that a value of neg is under one of pos."""
    allv = np.concatenate([neg, pos])
    _, inverse, counts = np.unique(allv, return_inverse=True, return_counts=True)
    ends = np.cumsum(counts)
    ranks = (ends - (counts - 1) / 2)[inverse]              # mean ranks for ties
    u = ranks[len(neg):].sum() - len(pos) * (len(pos) + 1) / 2
    return u / (len(neg) * len(pos))


def judge(v, g, keep=None):
    """before, ratio, gap of one statistic over the pairs of keep."""
    keep = np.ones(len(v), bool) if keep is None else keep
    plain, vers = v[g["plain"] & keep], v[g["version"] & keep]
    last = plain.max()
    ratio = max(vers.min(), FLOOR) / max(last, FLOOR)
    spread = np.log(max(np.median(vers), FLOOR) / max(np.median(plain), FLOOR))
    return int((vers <= last).sum()), ratio, (np.log(ratio) / spread if spread > 0 else float("nan"))


def label(r):
    return f"{r['case']}: {r['fa']} ~ {r['fb']} ({r['class']})"


def fmt(x, digits=3):
    if isinstance(x, str):
        return x
    if x != x:
        return "–"
    return f"{x:.{digits}g}" if abs(x) < 1000 else f"{x:.0f}"


def table(header, lines):
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    for line in lines:
        print("| " + " | ".join(fmt(c) for c in line) + " |")
    print()


def summary(args, rows, values, family, baseline, g):
    notiny = ~g["tiny"]
    classes = ["plain, not tiny", "plain, tiny", "processed", "shifted"] + list(VERSIONS)
    masks = [g["plain"] & notiny, g["plain"] & g["tiny"], g["processed"], g["shifted"]] + [g["class"] == c for c in VERSIONS]
    out, shown = [], []
    for name, v in values.items():
        b_all, r_all, gap_all = judge(v, g)
        b_no, r_no, gap_no = judge(v, g, notiny)
        vers = np.flatnonzero(g["version"])
        lowest = vers[np.argsort(v[vers])[:3]]
        plain = np.flatnonzero(g["plain"])
        last = plain[np.argmax(v[plain])]
        row = {"statistic": name, "family": family[name], "before": b_all, "before_no_tiny": b_no,
               "ratio": r_all, "ratio_no_tiny": r_no, "gap": gap_all, "gap_no_tiny": gap_no,
               "auc": auc(v[g["plain"]], v[g["version"]])}
        for kind in (*PROCESSED, "shifted"):
            row["before " + kind.split(".")[0]] = int((v[g["version"]] <= v[g[kind]].max()).sum())
        row["last_plain_copy"] = label(rows[last]) + f" = {v[last]:.4g}"
        row["lowest_versions"] = "; ".join(label(rows[k]) + f" = {v[k]:.4g}" for k in lowest)
        for c, m in zip(classes, masks):
            row["median " + c] = float(np.median(v[m]))
        out.append(row)
    with open(os.path.join(args.folder, f"summary{args.tag}.tsv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(out[0]), delimiter="\t")
        w.writeheader()
        for row in out:
            w.writerow({k: (f"{x:.5g}" if isinstance(x, float) else x) for k, x in row.items()})
    n = {k: int(g[k].sum()) for k in ("version", "plain", "processed", "shifted")}
    print(f"{len(rows)} pairs: {n['version']} versions, {n['plain']} plain copies"
          f" ({int((g['plain'] & g['tiny']).sum())} with a tiny file), {n['processed']} processed, {n['shifted']} shifted;"
          f" baseline `{baseline}`\n")
    kinds = [k.split(".")[0] for k in PROCESSED] + ["shifted"]
    ranked = sorted(out, key=lambda r: (r["before"], r["before_no_tiny"], -r["gap"]))
    listed = [r for r in ranked if not args.show or r["statistic"] == baseline or r["family"] in args.show]
    for row in listed:
        shown.append([f"`{row['statistic']}`", str(row["before"]), str(row["before_no_tiny"]), row["ratio"],
                      row["ratio_no_tiny"], row["gap"], row["gap_no_tiny"], f"{row['auc']:.4f}",
                      *(str(row["before " + k]) for k in kinds)])
    table(["Statistic", "before", "before, no tiny", "ratio", "ratio, no tiny", "gap", "gap, no tiny", "AUC",
           *("before " + k for k in kinds)], shown)
    print("Medians per class:\n")
    table(["Statistic", *classes], [[f"`{r['statistic']}`", *(r["median " + c] for c in classes)] for r in listed])
    print("Lowest versions and the last plain copy of the statistics with the fewest versions before it:\n")
    table(["Statistic", "last plain copy", "lowest versions"],
          [[f"`{r['statistic']}`", r["last_plain_copy"], r["lowest_versions"]] for r in listed[:args.list]])
    return out


def deciding(args, rows, values, g):
    """Writes deciding.txt: the pairs a judgement turns on, for a slow
    measure to take first (metric_alternatives.py --first). They are the
    args.deciding lowest versions and as many highest plain copies of
    every statistic that has at most DECIDING_BEFORE versions before its
    last plain copy."""
    ids = set()
    vers, plain = np.flatnonzero(g["version"]), np.flatnonzero(g["plain"])
    for v in values.values():
        if judge(v, g)[0] <= DECIDING_BEFORE:
            picked = [*vers[np.argsort(v[vers])[:args.deciding]], *plain[np.argsort(-v[plain])[:args.deciding]]]
            ids |= {rows[i]["id"] for i in picked}
    with open(os.path.join(args.folder, "deciding.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(sorted(ids, key=int)) + "\n")
    print(f"deciding.txt: {len(ids)} pairs", file=sys.stderr)


def complement(args, rows, values, family, baseline, g):
    """What each statistic would add to the baseline: the versions the
    baseline has nearest the copies, and the copies it has over the
    threshold."""
    base = values[baseline]
    t = args.threshold
    top = base[g["plain"]].max()
    reach = max(t, args.near * top)
    near = np.flatnonzero(g["version"] & (base <= reach))
    over = base > t
    kinds = ["plain", *PROCESSED, "shifted"]
    high = {k: np.flatnonzero(g[k] & over) for k in kinds}
    stats = [k for k in values if k != baseline and family[k] != "study" and k not in REPEATS]

    def standing(v, x, bound):
        """How far x lies over bound, as a share of the distance from the
        median plain copy to the median version."""
        spread = np.log(max(np.median(v[g["version"]]), FLOOR) / max(np.median(v[g["plain"]]), FLOOR))
        return np.log(np.maximum(x, FLOOR) / max(bound, FLOOR)) / spread if spread > 0 else np.full(np.shape(x), np.nan)

    own = standing(base, base[near], top).min() if len(near) else float("nan")
    print(f"Baseline: last plain copy {top:.4g}; {int((g['version'] & (base <= t)).sum())} versions at or under {t:g};"
          f" {len(near)} versions at or under {reach:.4g} (the near versions), the lowest standing {own:.3g} over the last"
          f" plain copy; over {t:g}: " + ", ".join(f"{len(high[k])} of {int(g[k].sum())} {k.split('.')[0]}" for k in kinds)
          + " copies.\n")
    lines, detail = [], []
    for k in stats:
        v = values[k]
        top_k = v[g["plain"]].max()
        low_over = v[g["version"] & over].min()
        s = standing(v, v[near], top_k)
        line = {"statistic": k, "near versions over every plain copy": int((v[near] > top_k).sum()),
                "their lowest standing": float(s.min()) if len(near) else float("nan")}
        for kind in kinds:
            line[f"{kind.split('.')[0]} copies over the threshold put under every version over it"] = int((v[high[kind]] < low_over).sum())
        lines.append(line)
        for idx, bound, kind in ((near, top_k, "near version"), *((high[c], low_over, c.split(".")[0] + " copy over") for c in kinds)):
            for i in idx:
                detail.append({"kind": kind, "id": rows[i]["id"], "pair": label(rows[i]), "baseline": f"{base[i]:.4g}",
                               "statistic": k, "value": f"{v[i]:.5g}", "bound": f"{bound:.5g}",
                               "value_over_bound": f"{v[i] / max(bound, FLOOR):.4g}"})
    for name, table_rows in ((f"complement{args.tag}.tsv", detail), (f"complement-summary{args.tag}.tsv", lines)):
        with open(os.path.join(args.folder, name), "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, list(table_rows[0]) if table_rows else ["kind"], delimiter="\t")
            w.writeheader()
            for row in table_rows:
                w.writerow({c: (f"{x:.4g}" if isinstance(x, float) else x) for c, x in row.items()})
    keys = list(lines[0])
    freed = keys[3:]
    lines.sort(key=lambda r: (-r[keys[1]], -(r[keys[2]] if r[keys[2]] == r[keys[2]] else -9), -sum(r[c] for c in freed)))
    head = ["Statistic", f"near versions over every plain copy (of {len(near)})", "their lowest standing",
            *(f"{k.split('.')[0]} > {t:g} freed (of {len(high[k])})" for k in kinds)]
    print(f"The {args.list} statistics that keep the near versions best:\n")
    table(head, [[f"`{r['statistic']}`", *(r[c] for c in keys[1:])] for r in lines[:args.list]])
    lines.sort(key=lambda r: -sum(r[c] for c in freed))
    print(f"The {args.list} statistics that free the most copies over the threshold:\n")
    table(head, [[f"`{r['statistic']}`", *(r[c] for c in keys[1:])] for r in lines[:args.list]])
    print("The near versions:\n")
    show = [[label(rows[i]), base[i]] for i in near[np.argsort(base[near])]]
    table(["Pair", "baseline"], show[:args.list])
    if len(show) > args.list:
        print(f"and {len(show) - args.list} more, in complement.tsv.\n")


def second_look(args, rows, values, family, baseline, g):
    """Each statistic as a second look at the pairs the baseline has over
    the threshold: such a pair counts as a copy after all when the
    statistic is under its bound. An illustration's bound is --margin
    times the lowest value among the other illustrations' versions (at 1
    the illustration that holds the lowest version of all always has it
    under the others' lowest), so a version of its own under that bound
    is one the rule would take for a copy."""
    cases = g["case"]
    if len(set(cases)) < 2:
        return
    over = values[baseline] > args.threshold
    kinds = [*PROCESSED, "shifted"]
    lines = []
    for k, v in values.items():
        if k == baseline or family[k] == "study" or k in REPEATS:
            continue
        taken, lowest, freed = 0, float("inf"), dict.fromkeys(kinds, 0)
        for case in sorted(set(cases)):
            test = cases == case
            others = v[g["version"] & over & ~test].min()
            held = v[g["version"] & over & test]
            taken += int((held < args.margin * others).sum())
            lowest = min(lowest, held.min() / max(others, FLOOR))
            for kind in kinds:
                freed[kind] += int((v[g[kind] & over & test] < args.margin * others).sum())
        bound = args.margin * v[g["version"] & over].min()
        lines.append({"statistic": k, "versions taken for copies": taken, "lowest version over the others' lowest": lowest,
                      **{f"{kind.split('.')[0]} freed": n for kind, n in freed.items()},
                      "freed with every illustration's versions as the bound": int((v[g["copy"] & over] < bound).sum())})
    with open(os.path.join(args.folder, f"second-look{args.tag}.tsv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(lines[0]), delimiter="\t")
        w.writeheader()
        for row in lines:
            w.writerow({c: (f"{x:.4g}" if isinstance(x, float) else x) for c, x in row.items()})
    keys = list(lines[0])
    useful = [r for r in lines if sum(r[c] for c in keys[3:-1])]
    useful.sort(key=lambda r: (r[keys[1]], -sum(r[c] for c in keys[3:-1])))
    n = {kind: int((g[kind] & over).sum()) for kind in kinds}
    print(f"A second look at the pairs the baseline has over {args.threshold:g}, each illustration's bound {args.margin:g} times"
          " the lowest version of the other three:\n")
    table(["Statistic", "versions taken for copies", "lowest version over the others' lowest",
           *(f"{kind.split('.')[0]} freed (of {n[kind]})" for kind in kinds), "freed, bound from all four"],
          [[f"`{r['statistic']}`", *(r[c] for c in keys[1:])] for r in useful[:args.list]])


def combine(args, rows, values, family, baseline, g, with_processed):
    """The baseline joined with other statistics, to tell the plain
    copies (with_processed: and the processed ones) from the versions."""
    try:
        from sklearn.linear_model import LogisticRegression
        from sklearn.tree import DecisionTreeClassifier, export_text
    except ImportError:
        print("scikit-learn is not installed: no combination", file=sys.stderr)
        return
    cases = g["case"]
    if len(set(cases)) < 2:
        print("one illustration only: no combination", file=sys.stderr)
        return
    vers, tiny = g["version"], g["tiny"]
    copy = g["plain"] | g["processed"] if with_processed else g["plain"]
    other = g["copy"] & ~copy
    names = ("plain and processed", "shifted") if with_processed else ("plain", "processed and shifted")
    fitted = copy | vers                                # the pairs a model is fitted on
    y = copy.astype(int)
    logs = {k: np.log(np.maximum(v, FLOOR)) for k, v in values.items()}
    candidates = [k for k in values if family[k] not in ("baseline", "study") and k not in REPEATS]

    def fit_lr(cols, train):
        """A score (larger = more a version) from a logistic regression
        on the columns' logarithms, and its weights per log unit."""
        x = np.column_stack([logs[c] for c in cols])
        mean, std = x[train].mean(0), x[train].std(0) + 1e-9
        model = LogisticRegression(C=10.0, class_weight="balanced", max_iter=2000)
        model.fit((x[train] - mean) / std, y[train])
        return (lambda m: -model.decision_function((x[m] - mean) / std)), -model.coef_[0] / std

    def gap(score, keep):
        """Versions at or under the last copy, and the distance between
        the classes as a share of the distance between their medians."""
        c, v = score[copy & keep], score[vers & keep]
        spread = np.median(v) - np.median(c)
        return int((v <= c.max()).sum()), ((v.min() - c.max()) / spread if spread > 0 else float("nan"))

    def choose(train, add):
        """The baseline and `add` statistics, each the one whose fit
        with those before it separates the training pairs best."""
        cols = [baseline]
        for _ in range(add):
            best = None
            for c in candidates:
                if c not in cols:
                    score, _ = fit_lr(cols + [c], train)
                    full = np.full(len(y), np.nan)
                    full[train] = score(train)
                    n, share = gap(full, train)
                    if best is None or (-n, share) > best[0]:
                        best = ((-n, share), c)
            cols.append(best[1])
        return cols

    def held_out(make, ranked=True):
        """Each case scored by make(train) fitted on the other cases.
        make returns a score, the bound under which a pair counts as a
        copy (None: the fit's highest training copy) and a note."""
        pooled = np.full(len(y), np.nan)
        missed = shown = freed = 0
        notes = []
        for case in sorted(set(cases)):
            train, test = fitted & (cases != case), cases == case
            score, bound, note = make(train)
            pooled[test] = score(test)
            if bound is None:
                bound = score(train & copy).max()
            missed += int((pooled[test & copy] > bound).sum())
            shown += int((pooled[test & vers] <= bound).sum())
            freed += int((pooled[test & other] <= bound).sum())
            notes.append(f"{case}: {note}")
        everyone = np.ones(len(y), bool)
        res = ["–"] * 5
        if ranked:
            (n_all, g_all), (n_no, g_no) = gap(pooled, everyone), gap(pooled, ~tiny)
            res = [n_all, n_no, g_all, g_no, f"{auc(pooled[copy], pooled[vers]):.5f}"]
            notes.append(f"copies at or over the lowest version: {int((pooled[copy] >= pooled[vers].min()).sum())}")
            early = np.flatnonzero(vers & (pooled <= pooled[copy].max()))
            if 0 < len(early) <= 12:
                notes.append("versions before the last copy: " + "; ".join(label(rows[i]) for i in early[np.argsort(pooled[early])]))
        return res + [missed, shown, freed], notes

    def weights_note(cols, weights):
        return " + ".join(f"{w / weights[0]:.2f} × log `{c}`" for c, w in zip(cols, weights))

    lines, all_notes = [], []
    res, notes = held_out(lambda train: ((lambda m: logs[baseline][m]), None, ""))
    lines.append(["baseline alone, bound from the other three"] + res)
    all_notes += [f"baseline alone, {n}" for n in notes if not n.endswith(": ")]
    res, _ = held_out(lambda train: ((lambda m: logs[baseline][m]), np.log(args.threshold), ""))
    lines.append([f"baseline alone at {args.threshold:g}"] + res)
    for add in range(1, args.add + 1):
        def make(train, add=add):
            cols = choose(train, add)
            score, weights = fit_lr(cols, train)
            return score, None, weights_note(cols, weights)
        res, notes = held_out(make)
        lines.append([f"logistic regression, baseline + {add} chosen in each fit"] + res)
        all_notes += [f"+{add}, {n}" for n in notes]
    for cols in args.fixed:
        cols = [baseline] + cols.split(",")

        def make(train, cols=cols):
            score, weights = fit_lr(cols, train)
            return score, None, weights_note(cols, weights)
        res, notes = held_out(make)
        lines.append(["logistic regression, baseline + " + " + ".join(f"`{c}`" for c in cols[1:])] + res)
        all_notes += [f"+ {' + '.join(cols[1:])}, {n}" for n in notes]
    for depth in (2, 3) if args.add else ():
        def make(train, depth=depth):
            cols = choose(train, 2)
            x = np.column_stack([values[c] for c in cols])
            tree = DecisionTreeClassifier(max_depth=depth, class_weight="balanced", random_state=0).fit(x[train], y[train])
            text = " ".join(export_text(tree, feature_names=cols, decimals=3).replace("|", " ").split())
            return (lambda m: 1.0 - tree.predict(x[m])), 0.5, text
        res, notes = held_out(make, ranked=False)
        lines.append([f"tree of depth {depth} on the baseline + the 2 chosen"] + res)
        all_notes += [f"tree of depth {depth}, {n}" for n in notes]
    print(f"Combination, each illustration judged by a fit on the other three ({names[0]} copies against versions):\n")
    table(["Model", "before", "before, no tiny", "gap", "gap, no tiny", "AUC", f"{names[0]} copies missed (of {int(copy.sum())})",
           f"versions shown (of {int(vers.sum())})", f"{names[1]} copies found (of {int(other.sum())})"], lines)
    for n in all_notes:
        print("* " + n)
    print()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pairs")
    ap.add_argument("folder")
    ap.add_argument("--baseline", help="explained_residual.py's output, for base_fwd")
    ap.add_argument("--threshold", type=float, default=12)
    ap.add_argument("--add", type=int, default=2,
                    help="statistics added to the baseline in the combination; 0 fits only those of --fixed, and no tree")
    ap.add_argument("--list", type=int, default=25, help="rows of the lists of pairs and of the best statistics")
    ap.add_argument("--near", type=float, default=2.0,
                    help="the near versions: those the baseline puts within this factor of its last plain copy")
    ap.add_argument("--partial", action="append", default=[],
                    help="a table that lacks pairs: judge only the pairs it holds; repeatable")
    ap.add_argument("--tag", default="", help="ending of the written files' names")
    ap.add_argument("--fixed", action="append", default=[], help="also fit the baseline with these statistics (a,b); repeatable")
    ap.add_argument("--deciding", type=int, metavar="N",
                    help="write deciding.txt: the N lowest versions and N highest plain copies of each good statistic")
    ap.add_argument("--show", action="append", default=[],
                    help="print only this family's statistics and the baseline in the comparison tables; repeatable")
    ap.add_argument("--margin", type=float, default=0.7,
                    help="the second look's bound: this share of the lowest version of the other illustrations")
    ap.add_argument("--no-combination", action="store_true", help="leave the fitted combinations out: they take minutes")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    order, rows, values, family, baseline = load(args)
    g = groups(rows)
    summary(args, rows, values, family, baseline, g)
    if args.deciding:
        deciding(args, rows, values, g)
    complement(args, rows, values, family, baseline, g)
    second_look(args, rows, values, family, baseline, g)
    sys.stdout.flush()
    if not args.no_combination:
        combine(args, rows, values, family, baseline, g, False)
        combine(args, rows, values, family, baseline, g, True)


if __name__ == "__main__":
    main()
