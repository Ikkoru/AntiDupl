"""How much of a JPEG's loss a restorer brings back, how sure that is,
and what a JPEG with fewer colour samples is worth as it is, all told
from the file alone:
the features the core reads from a JPEG's stored coefficients
(adRestorable.cpp), the models fitted on them, and the check that the
core and this file agree.

    py -3 restorable.py features <work folder> <features.tsv> --jpegcoef <exe> [--qualities 30,50,70,85,90]
    <python with scikit-learn> restorable.py fit <methods.tsv>=<features.tsv> [...]
        [--test <methods.tsv>=<features.tsv> ...] [--restorers fbcnn,swinir] [--trees 300]
        [--model <adRestorableModel.inc>] [--pairs <pairs.tsv>] [--loss squared_error] [--depth 3]
    <python with scikit-learn> restorable.py whole <methods.tsv>=<features.tsv> [...] --model <adRestorableModel.inc>
        [--restorers fbcnn,swinir] [--trees 300] [--depth 3]
    py -3 restorable.py predict <model.inc> <quality> <file.jpg> [...] --jpegcoef <exe>
    py -3 restorable.py check <model.inc> <core.tsv> --jpegcoef <exe>

features: one row per JPEG of a work folder (qs_gain.py --make, or
jpeg_encoders.py for other layouts and encoders), named
<case>-<scale>-<layout><encoder>-q<setting>.jpg, with the quality number
the program reads off the file's table (jpeg_number.py).

fit: what each file is worth restored, as the quality of a plain 4:4:4
JPEG of the same picture (qs_gain.py --methods gives each file's
SSIMULACRA2 against the source; the best of the restorers named counts,
and never less than the file itself), against the features. The first
restorer named is the one every file has; a file the others were not run
on is given what they add over the first on the files that have them, the
median at its quality and chroma layout. Printed: the later restorers
beside the first on the files that have both; the error leaving whole
pictures out, per kind of picture and per quality, and on the pairs after
--test, which the model never saw; and how well the estimate tells a file
that restores well from one that does not. Every worth is read off the
same crop's plain 4:4:4 JPEGs, all that were measured (qs_gain.py's
CURVE_ENDS lengthen that scale at both ends).

The second model is for the files whose colour is stored with fewer
samples than the brightness (4:2:0, 4:2:2, 4:4:0, 4:1:1): what the file
is worth as it is, on the same scale, as the share of its number it lies
under it. Printed for it, with pictures left out, per layout and
encoder: its error beside that of the fixed points the program takes off
without it, and how often each is right about such a file against the
4:4:4 file of the same crop saved 5 to 20 lower. --pairs writes every
such pair, at any quality of the 4:4:4 file, where the two rules mark
another file as the worse, with what was measured.

A third is for the files whose colour is stored whole (4:4:4) and whose
brightness table is not libjpeg's: their number is only the quality whose
table lies nearest, which says little of what an encoder with other
tables, or one that spreads the loss unevenly (jpegli, guetzli), made of
the picture. It is a set of trees alone, no network, and it may say more
than the number. whole fits it by itself and puts it in the model file
given, whose other tables stay as they are. A file with libjpeg's own
table is what the scale is made of: its number is its worth.

Two more models give the bounds of the worth restored, fitted to the 5th
and the 95th percentile of the same share (BOUNDS), and moved WIDER
times as far from the estimate, so that files of pictures the models
never saw lie between them as often as the percentiles say. Printed for
them, with pictures left out: how many files' measured worth lies between
them, how the estimate's error grows with their distance, and how often a
mark that compares the bounds names the wrong file, beside one that marks
from MARGIN apart whatever the file: against a file of another format
(whose JPEG equivalent is itself SPREAD off for some pictures) and
between two JPEGs of one crop.

Each of the others is answered twice, by a set of gradient-boosted trees
and by one output of a small network (restorable_net.py), and the two
answers are averaged. The network is the closer of the two by a little
and the mean level with it. The error of each alone is printed as well.

Whole pictures (whole_pictures.py: a shorter side over LARGE px, as most
real files have) are few among the measured files, since restoring one
costs what dozens of crops do, so each counts LARGE_COUNTS times in every
fit. The errors and the bounds are printed for them apart.

--model writes the five sets of trees and the network, fitted on every
table given, as the tables the core compiles.

predict: the models read back from those tables, on files of the quality
given ("~85" where the table is not libjpeg's, as the program writes it):
the worth restored, the worth as it is, the two bounds and the features,
as the core should give them.

check: core.tsv is core_search.py's --images table, with each image's
path, the quality number the core read, its two worths and the bounds;
exit 1 where a JPEG's differ from predict's with that number. The files
are read by JOBS processes.
"""
import argparse
import csv
import functools
import math
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "jpegcoef"))
import restorable_net  # noqa: E402

# Flat blocks differ by whole eighths of a table step, so steps between
# neighbours often lie exactly on a limit or a bin's edge, where the last
# bit of the arithmetic would decide: every limit is moved off them.
OFF = 1e-6
# <case>-<scale>-<chroma layout><encoder>-q<setting>.jpg: no encoder for
# qs_gain.py's own files (libjpeg-turbo, the setting its quality), one of
# jpeg_encoders.py's kinds for the rest.
NAME = re.compile(r"(.+)-(\d+)-(\d{3}[a-z0-9]*)-q(\d+)\.jpg$")
# The model's inputs, in the order of the core's TFeatures.
FEATURES = ["steps", "chroma", "side", "zero", "flat", "high", "mag", "hf", "edge_share", "smooth_share", "tex_share",
            "act_med", "act_p90", "grad_flat", "grad_top", "grad_mean", "lap_noise", "tex",
            "ones", "nz_mean", "nz_p90",
            "c_steps", "c_zero", "c_flat", "c_act_med", "c_act_p90", "c_edge", "c_dc_sd", "c_mse_est", "c_lost"]
COLOUR = FEATURES[FEATURES.index("c_steps"):]
# qs_gain.py's crops end at this many px a side. A larger file is a whole
# picture, and counts this many times in the fits.
LARGE = 1024
LARGE_COUNTS = 3


def idct_matrix():
    k = np.arange(8)
    m = np.cos((2 * k[None, :] + 1) * k[:, None] * np.pi / 16) * 0.5
    m[0] *= 1 / np.sqrt(2)
    return m


# A picture of more block rows than LIMIT is read in LIMIT / GROUP bands of
# GROUP block rows, spread evenly from its top to its bottom: what the
# inputs measure is the same all over most pictures, and reading it all
# costs a large picture's whole brightness plane.
LIMIT, GROUP = 128, 4


def bands(rows):
    """The block rows read, as (first, count) runs."""
    if rows <= LIMIT:
        return [(0, rows)]
    n = LIMIT // GROUP
    return [(g * (rows - GROUP) // (n - 1), GROUP) for g in range(n)]


def rank(values, percent):
    """The value at a percentile, by rank: no interpolation, so the core's
    nth_element gives the same."""
    ordered = np.sort(values, axis=None)
    return float(ordered[(len(ordered) - 1) * percent // 100])


def colour_of(comp, table):
    """A colour component's inputs (COLOUR), from its coefficients alone:
    the table's mean step; how many coefficients are zero and how many
    blocks hold nothing but their mean; the blocks' typical and upper
    energy and the share of strong ones; how far the blocks' means spread;
    and, taking each frequency's values for a Laplacian whose width the
    share of zeros gives, the error the table's steps made and the share
    of the energy that fell to zero."""
    table = table.astype(np.float64)
    coef = np.concatenate([comp["coefs"][a:a + n] for a, n in bands(comp["coefs"].shape[0])]).astype(np.float64)
    blocks = coef.shape[0] * coef.shape[1]
    ac = coef.copy()
    ac[..., 0, 0] = 0
    nz = ac != 0
    energy = np.sqrt(((ac * table) ** 2).sum(axis=(2, 3)) / 63)
    dc = coef[..., 0, 0]
    mean = float(dc.sum()) / blocks
    spread = float(table[0, 0]) / 8 * math.sqrt(max(0.0, float((dc * dc).sum()) / blocks - mean * mean))
    zeros = (ac == 0).sum(axis=(0, 1))
    error = lost = whole = 0.0
    for i in range(1, 64):
        t = float(table[i // 8, i % 8])
        p = min(max(float(zeros[i // 8, i % 8]) / blocks, 1e-6), 1 - 0.5 / blocks)
        width = min(-t / (2 * math.log(1 - p)), 64 * t)
        a = t / (2 * width)
        fallen = width * width * (2 - math.exp(-a) * (a * a + 2 * a + 2))
        error += fallen + (1 - p) * t * t / 12
        lost += fallen
        whole += 2 * width * width
    return [math.log2(float(table.sum()) / 64), 1 - float(nz.sum()) / (blocks * 63), float((nz.sum(axis=(2, 3)) == 0).sum()) / blocks,
            rank(energy, 50), rank(energy, 90), float((energy > 6).sum()) / blocks, spread,
            math.log2(error / 63 + 1e-3), lost / max(1e-9, whole)]


def features_of(j):
    """A JPEG's features from jpegcoef's reading of it; None for a file
    the core does not take (brightness not first, or not at full size)."""
    comps = j["components"]
    luma = comps[0]
    if len(comps) not in (1, 3) or any(c["h"] > luma["h"] or c["v"] > luma["v"] for c in comps):
        return None
    table = j["tables"][luma["table"]].astype(np.float64)
    runs = bands(luma["coefs"].shape[0])
    coef = np.concatenate([luma["coefs"][a:a + n] for a, n in runs]).astype(np.float64)
    rows, cols = coef.shape[:2]
    ac = coef.copy()
    ac[..., 0, 0] = 0
    nz = ac != 0
    per_block = nz.sum(axis=(2, 3))
    high = np.ones((8, 8), bool)
    high[:3, :3] = False
    deq = np.abs(ac * table)
    energy = np.sqrt((deq ** 2).sum(axis=(2, 3)) / 63)
    part = np.sort((deq ** 2).reshape(rows, cols, 64), axis=2)
    total = part.sum(axis=2)
    conc = np.where(total > 0, part[..., -3:].sum(axis=2) / np.maximum(total, 1e-9), 1.0)
    # The brightness plane, whole blocks, as an exact inverse transform
    # gives it: no decoder's rounding, so the core computes the same. Each
    # band is a plane of its own: no step is taken across the rows left out
    # between two.
    d = idct_matrix()
    plane = np.clip(d.T @ (coef * table) @ d + 128, 0, 255).transpose(0, 2, 1, 3).reshape(rows * 8, cols * 8)
    planes, at = [], 0
    for _, n in runs:
        planes.append(plane[at * 8:(at + n) * 8])
        at += n
    g = np.concatenate([np.abs(np.diff(y, axis=a)).ravel() for y in planes for a in (1, 0)])
    # The mass of the strongest twentieth of the steps between neighbours,
    # from a histogram of quarter levels; the bin the count ends in is
    # taken at its mean.
    bins = np.minimum((g * 4 + OFF).astype(np.int64), 1023)
    count = np.bincount(bins, minlength=1024)
    mass = np.bincount(bins, weights=g, minlength=1024)
    left, top = max(1, len(g) // 20), 0.0
    for b in range(1023, -1, -1):
        if count[b] >= left:
            top += mass[b] / count[b] * left
            break
        top += mass[b]
        left -= count[b]
    lap = np.concatenate([np.abs(y[1:-1, 1:-1] * 4 - y[:-2, 1:-1] - y[2:, 1:-1] - y[1:-1, :-2] - y[1:-1, 2:]).ravel()
                          for y in planes])
    lap_count = np.cumsum(np.bincount(np.minimum((lap * 4 + OFF).astype(np.int64), 4095), minlength=4096))
    lap_noise = float(np.searchsorted(lap_count, (lap.size - 1) // 2 + 1)) / 4
    chroma = comps[1] if len(comps) == 3 else luma
    colour = [0.0] * len(COLOUR)
    if len(comps) == 3:
        both = [colour_of(c, j["tables"][c["table"]]) for c in comps[1:]]
        colour = [(a + b) / 2 for a, b in zip(*both)]
    return dict(zip(COLOUR, colour)) | {
        "steps": float(np.log2(table.mean())),
        "chroma": chroma["h"] * chroma["v"] / (luma["h"] * luma["v"]),
        "side": float(np.log2(min(j["width"], j["height"]))),
        "zero": float(1 - nz.sum() / (rows * cols * 63)),
        "flat": float((per_block == 0).mean()),
        "high": float((nz & high).sum() / max(1, nz.sum())),
        "mag": float(np.abs(ac[nz]).mean()) if nz.any() else 0.0,
        "hf": float((deq * high).sum() / max(1e-9, deq.sum())),
        "edge_share": float((energy > 12).mean()),
        "smooth_share": float((energy < 2).mean()),
        "tex_share": float(((per_block >= 6) & (conc < 0.6)).mean()),
        "act_med": rank(energy, 50),
        "act_p90": rank(energy, 90),
        "grad_flat": float((g < 2 - OFF).mean()) if len(g) else 1.0,
        "grad_top": float(top / max(1e-9, g.sum())),
        "grad_mean": float(g.mean()) if len(g) else 0.0,
        "lap_noise": lap_noise,
        "tex": float(((g >= 2 - OFF) & (g < 12 - OFF)).mean()) if len(g) else 0.0,
        "ones": float((np.abs(ac) == 1).sum() / max(1, nz.sum())),
        "nz_mean": float(nz.sum() / (rows * cols)),
        "nz_p90": rank(per_block, 90),
    }


def features_of_file(args):
    """A file's features and the quality number the program reads off its
    table (jpeg_number.py), which for another encoder's file is not the
    setting in its name."""
    import jpeg_number
    import jpegcoef
    path, exe = args
    try:
        j = jpegcoef.read_jpeg(path, exe)
        row = features_of(j)
        if row is not None:
            row["read"] = jpeg_number.number_of(j["tables"][j["components"][0]["table"]].reshape(64))[0]
        return row
    except Exception as e:  # an unreadable file is a row without features, not the run's end
        return str(e)


def features(work, out, exe, qualities):
    names = sorted(n for n in os.listdir(work)
                   for m in [NAME.search(n)] if m and (len(m[3]) > 3 or int(m[4]) in qualities))
    with open(out, "w", encoding="utf-8", newline="") as f, ProcessPoolExecutor(10) as pool:
        f.write("\t".join(["case", "scale", "sub", "quality", "read"] + FEATURES) + "\n")
        done = 0
        for name, row in zip(names, pool.map(features_of_file, [(os.path.join(work, n), exe) for n in names], chunksize=8)):
            if not isinstance(row, dict):
                print("no features:", name, row)
                continue
            m = NAME.search(name)
            f.write("\t".join([m[1], m[2], m[3], m[4], str(row["read"])] + [f"{row[c]:.9g}" for c in FEATURES]) + "\n")
            done += 1
    print(done, "of", len(names), "files ->", out)


def scores_of(methods):
    """A qs_gain.py --methods table: per (case, scale, sub) and method,
    the SSIMULACRA2 score at each setting."""
    by = {}
    with open(methods, encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            by.setdefault((r["case"], r["scale"], r["sub"]), {}).setdefault(r["method"], {})[int(r["quality"])] = float(r["s2"])
    return by


def curves_of(pairs):
    """Per crop the scores of its plain 4:4:4 JPEGs, the scale every worth
    is read off, from all the tables: jpeg_encoders.py's files are placed
    on the curve the crop got when qs_gain.py's were measured."""
    full = {}
    for pair in pairs:
        for (case, scale, sub), ms in scores_of(pair.split("=")[0]).items():
            if sub == "444" and "jpeg" in ms:
                full.setdefault((case, scale), {}).update(ms["jpeg"])
    return full


def band(q):
    """The quality a file is counted at where files are grouped: another
    encoder's file is read at any number."""
    return int(5 * round(q / 5))


def load(pairs, restorers, curves=None):
    """Per file: case, scale, sub (the chroma layout), enc (the encoder,
    empty for qs_gain.py's own files), q (the quality the program reads),
    the worth restored (best of the restorers measured for it), the file's
    own worth, its features, and each restorer's worth. curves: curves_of
    of more tables than these."""
    import qs_gain
    data = []
    curves = curves_of(pairs) if curves is None else curves
    for pair in pairs:
        methods, feats = pair.split("=")
        with open(feats, encoding="utf-8") as f:
            fs = {(r["case"], r["scale"], r["sub"], r["quality"]): r for r in csv.DictReader(f, delimiter="\t")}
        for (case, scale, kind), ms in scores_of(methods).items():
            sub, enc = kind[:3], kind[3:]
            full = curves.get((case, scale), {})
            if not set(qs_gain.QUALITIES) <= set(full) or not (enc or set(qs_gain.QUALITIES) <= set(ms.get("jpeg", {}))):
                continue
            # Every file on the 4:4:4 JPEG's curve of the same crop: what a
            # 4:2:0 file is worth before and after, on one scale. The curve
            # takes every plain 4:4:4 save measured, qs_gain's CURVE_ENDS
            # with them: without those a result past a plain q95 reads 100.
            points = sorted(full)
            curve = [full[k] for k in points]
            if np.isnan(curve).any():
                continue
            for setting in sorted(ms.get("jpeg", {})) if enc else sorted(set(ms["jpeg"]) & set(qs_gain.QUALITIES)):
                key = (case, scale, kind, str(setting))
                each = {m: ms[m][setting] for m in restorers if setting in ms.get(m, {}) and not np.isnan(ms[m][setting])}
                if key not in fs or not each or np.isnan(ms["jpeg"][setting]):
                    continue
                # A file read as q100 has no way left to 100: no share.
                q = int(fs[key].get("read") or setting)
                if not 1 <= q < 100:
                    continue
                own = float(q) if kind == "444" else qs_gain.place_up(ms["jpeg"][setting], curve, points)
                placed = {m: max(qs_gain.place_up(s, curve, points), own) for m, s in each.items()}
                if restorers[0] not in placed:
                    continue
                data.append({"case": case, "scale": int(scale), "sub": sub, "enc": enc, "q": q, "setting": setting, "own": own,
                             "worth": max(placed.values()), "each": placed, "x": [float(fs[key][n]) for n in FEATURES],
                             "given": 0.0})
    return data


def added_by_others(data, restorers):
    """Per quality and layout, the median of what the restorers after the
    first add to its worth, over the files all were run on. A quality none
    of those files has gets the value between its measured neighbours' (the
    nearest one's past the ends): without it a file of such a quality would
    be taught as gaining nothing where its neighbours gain points."""
    added = {}
    for d in data:
        if len(d["each"]) == len(restorers):
            added.setdefault((band(d["q"]), d["sub"]), []).append(d["worth"] - d["each"][restorers[0]])
    added = {k: float(np.median(v)) for k, v in added.items()}
    for sub in {sub for _, sub in added}:
        known = sorted(q for q, s in added if s == sub)
        for q in {band(d["q"]) for d in data if d["sub"] == sub} - set(known):
            added[(q, sub)] = float(np.interp(q, known, [added[(k, sub)] for k in known]))
    return added


def against(data, restorers):
    """Each later restorer beside the first, over the files both were run
    on, per quality and layout: the share of the way to 100 each brings,
    and how much more the later one's result is worth."""
    first = restorers[0]
    for m in restorers[1:]:
        both = [d for d in data if first in d["each"] and m in d["each"]]
        print(f"{m} beside {first}: {len(both)} files of {len({d['case'] for d in both})} pictures have both")
        for key in sorted({(band(d["q"]), d["sub"]) for d in both}):
            sel = [d for d in both if (band(d["q"]), d["sub"]) == key]
            share = lambda name: np.median([(d["each"][name] - d["q"]) / (100 - d["q"]) for d in sel])
            more = np.array([d["each"][m] - d["each"][first] for d in sel])
            print(f"  q{key[0]} {key[1]}: {len(sel):4} files  share {first} {share(first):5.2f}, {m} {share(m):5.2f}"
                  f"   {m} is worth more by {np.median(more):5.1f} (10th {np.percentile(more, 10):5.1f}, "
                  f"90th {np.percentile(more, 90):5.1f}), ahead by over half a point in {np.mean(more > 0.5):4.0%}")


def give(data, restorers, added):
    """A file only the first restorer was run on gets the others' median
    addition, capped at 100."""
    for d in data:
        if len(d["each"]) < len(restorers):
            d["given"] = min(added.get((band(d["q"]), d["sub"]), 0.0), 100.0 - d["worth"])
            d["worth"] += d["given"]


# What the program takes a file's own worth to be (CoreImageInfo's
# ChromaPenalty): the quality, less 6 where the colour has a quarter of
# the samples and 3 where it has half.
def own_shown(d):
    chroma = d["x"][FEATURES.index("chroma")]
    return d["q"] - (6 if chroma <= 0.25 else 3 if chroma <= 0.5 else 0)


def target(d):
    """What the model learns: the share of the way from the quality to 100
    that the restored file is worth more (less than 0 where a 4:2:0 file,
    restored, is still worth less than its number)."""
    return (d["worth"] - d["q"]) / (100.0 - d["q"])


def own_target(d):
    """What the second model learns, for a file with fewer colour samples
    than brightness samples: the share of its number the file is worth
    less as it is, before any restoring."""
    return (d["own"] - d["q"]) / d["q"]


def is_whole(d):
    """A file the third model is for: colour stored whole, by an encoder
    or with a table pair of jpeg_encoders.py's whose brightness table is
    not libjpeg's."""
    return d["x"][FEATURES.index("chroma")] >= 1 and re.sub(r"\d+$", "", d["enc"]) in ("li", "gz", "moz", "ff", "tab") and \
        d["enc"] not in standard_pairs()


@functools.cache
def standard_pairs():
    """The pairs of jpeg_tables.tsv with libjpeg's brightness table, by
    the name jpeg_encoders.py gives their files."""
    import jpeg_encoders
    import jpeg_number
    pairs = jpeg_encoders.tables_of(os.path.join(HERE, "jpeg_tables.tsv"))
    return {f"tab{n:02}" for n, (_, luma, _) in enumerate(pairs) if jpeg_number.number_of(luma)[1]}


def whole_model(data, trees, depth, make=None):
    """The third model fitted on the files it is for; printed: its error
    with pictures left out beside that of the number, per encoder."""
    from sklearn.ensemble import GradientBoostingRegressor
    from sklearn.model_selection import GroupKFold, cross_val_predict
    data = [d for d in data if is_whole(d)]
    x, y = np.array([d["x"] for d in data]), np.array([own_target(d) for d in data])
    groups = np.array([d["case"] for d in data])
    grown = lambda: GradientBoostingRegressor(n_estimators=trees, max_depth=depth, learning_rate=0.05 * 300 / trees,
                                              subsample=0.8, random_state=0, loss="absolute_error")
    part = cross_val_predict(grown(), x, y, groups=groups, cv=GroupKFold(min(len(set(groups)), 20)), n_jobs=JOBS)
    q, own = np.array([d["q"] for d in data], float), np.array([d["own"] for d in data])
    est = np.floor(np.clip(q + part * q, 1, 100) + 0.5)
    encoders = np.array([re.sub(r"\d+$", "", d["enc"]) for d in data])
    print(f"own worth, colour whole and another table: {len(data)} files of {len(set(groups))} pictures; error, median / 90th percentile:")
    for name in sorted(set(encoders)):
        k = encoders == name
        say = lambda v: f"{np.median(np.abs(v - own)[k]):4.1f} / {np.percentile(np.abs(v - own)[k], 90):4.1f}"
        print(f"  {name:4} {k.sum():5} files  the number {say(q)}   the trees {say(est)}")
    return grown().fit(x, y), x


def own_estimated(d, part):
    """The own worth for a part the second model gave: never over the
    file's number (own_of)."""
    return min(max(1.0, d["q"] + part * d["q"]), float(d["q"]))


def marked(worth, other):
    """Which of a file with fewer colour samples, counted as worth, and a
    4:4:4 file of quality other the program marks as the worse
    (CoreImageInfo.WorseQuality)."""
    return "neither" if worth == other else "the subsampled file" if worth < other else "the 4:4:4 file"


def changed_pairs(data, parts, path):
    """Every pair of a file with fewer colour samples and a 4:4:4 file of
    the same crop (at each quality measured) that the fixed points and the
    estimate mark differently, with the first file's measured worth; and
    how many of them each rule has right, where the two files are 2 or
    more apart."""
    import qs_gain
    rows, right = [], [0, 0, 0]
    for d, part in zip(data, parts):
        estimate = int(np.floor(own_estimated(d, part) + 0.5))
        for other in qs_gain.QUALITIES:
            before, now = marked(own_shown(d), other), marked(estimate, other)
            if before == now:
                continue
            truth = marked(d["own"], other) if abs(d["own"] - other) >= 2 else "too close to say"
            rows.append((d["case"], d["scale"], d["sub"], d["enc"] or "libjpeg-turbo", d["q"], round(d["own"], 1), own_shown(d), estimate,
                         other, before, now, truth))
            right[0] += truth != "too close to say"
            right[1] += before == truth
            right[2] += now == truth
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("case\tscale\tlayout\tencoder\tquality\tworth_measured\tworth_fixed\tworth_estimated\tquality_444\tworse_before\t"
                "worse_now\tworse_measured\n")
        for r in sorted(rows):
            f.write("\t".join(str(v) for v in r) + "\n")
    print(f"  {len(rows)} pairs marked differently -> {path}; of the {right[0]} whose files are 2 or more apart, "
          f"the fixed points had {right[1]} right, the estimate has {right[2]}")


def own_report(tag, data, parts):
    """The estimate of the own worth of files with fewer colour samples
    beside the fixed points the program takes off without it (own_shown),
    and which of the two is right more often about such a file against
    the 4:4:4 file of the same crop saved 5 to 20 lower, where the two are
    over 2 apart in worth."""
    q = np.array([d["q"] for d in data], float)
    own = np.array([d["own"] for d in data])
    est = np.array([own_estimated(d, s) for d, s in zip(data, parts)])
    fixed = np.array([own_shown(d) for d in data], float)
    for name, e in (("the fixed points", np.abs(fixed - own)), ("the estimate", np.abs(est - own))):
        print(f"  {tag + ', ' + name:44} {len(e):5}  own worth error median {np.median(e):4.1f}  90th {np.percentile(e, 90):4.1f}  "
              f"99th {np.percentile(e, 99):4.1f}")
    total = by_fixed = by_estimate = 0
    for i in range(len(data)):
        for lower in range(int(q[i]) - 20, int(q[i]), 5):
            if lower >= 20 and abs(own[i] - lower) >= 2:
                total += 1
                by_fixed += (fixed[i] > lower) == (own[i] > lower)
                by_estimate += (est[i] > lower) == (own[i] > lower)
    if total:
        print(f"  {tag + ', against a 4:4:4 file 5 to 20 lower':44} {total:5} pairs  right by the fixed points "
              f"{by_fixed / total:.1%}, by the estimate {by_estimate / total:.1%}")


def own_groups(tag, data, parts):
    """own_report over all the files, then per chroma layout and per
    encoder."""
    parts = np.asarray(parts)
    own_report(tag, data, parts)
    for name, key in (("layout", lambda d: d["sub"]), ("encoder", lambda d: re.sub(r"\d+$", "", d["enc"]) or "libjpeg-turbo")):
        for k in sorted({key(d) for d in data}):
            sel = [i for i, d in enumerate(data) if key(d) == k]
            own_report(f"    {name} {k}", [data[i] for i in sel], parts[sel])


def shown(d, share, penalty=False):
    """The worth the program shows for a share the model gave: never under
    the number of a file whose colour is stored whole (worth_of). With
    penalty, the rule tried against it: never under the number less the
    chroma penalty, whatever the layout."""
    floor = own_shown(d) if penalty else d["q"] if d["x"][FEATURES.index("chroma")] >= 1 else 1.0
    return min(max(floor, d["q"] + share * (100 - d["q"])), 100.0)


# The percentiles the bounds are fitted to. The program's mark
# (CoreImageInfo.WorseRestored) names a file whose upper bound lies under
# the other's lower bound, a file of another format taking SPREAD either
# side of the JPEG quality it equals; the rule it is tried against marks
# from MARGIN apart whatever the files.
BOUNDS = (0.05, 0.95)
MARGIN, SPREAD = 15, 10
# How many times as far from the estimate the bounds are put as they were
# fitted: percentiles fitted on some pictures are too narrow for others.
WIDER = 1.15
# How many folds' trees are grown at once.
JOBS = 10


def bounds_report(tag, data, worth, low, high):
    """What the bounds are good for. worth, low, high: per file, as the
    program holds them (whole numbers, low <= worth <= high)."""
    true = np.array([d["worth"] for d in data])
    err, width = np.abs(worth - true), high - low
    print(f"  {tag + ', bounds':36} {len(data):5}  hold the measured worth for {np.mean((true >= low - 0.5) & (true <= high + 0.5)):.1%}; "
          f"apart by median {np.median(width):.0f}, 90th {np.percentile(width, 90):.0f}")
    for name, sel in (("bounds under 10 apart", width < 10), ("10 to 24", (width >= 10) & (width < 25)), ("25 or more", width >= 25)):
        if sel.any():
            print(f"  {'    ' + name:36} {sel.sum():5}  worth error median {np.median(err[sel]):4.1f}  "
                  f"90th {np.percentile(err[sel], 90):4.1f}  15 or more off {np.mean(err[sel] >= 15):5.1%}")

    def tally(name, marked, says_worse, truth, decidable):
        wrong = marked & decidable & (says_worse != truth)
        print(f"  {'    ' + name:36} {marked.sum():8} marks, wrong {wrong.sum():6} ({wrong.sum() / max(1, marked.sum()):.2%})")

    # Against a file of another format, of every true worth from 20 to
    # 100, read by the program with an error of SPREAD for one in ten.
    rng = np.random.default_rng(1)
    other = np.repeat(np.arange(20, 101, 1.0), 3)[None, :]
    read = np.round(other + rng.normal(0, SPREAD / 1.645, size=(len(data), other.shape[1])))
    t, w, l, h = true[:, None], worth[:, None], low[:, None], high[:, None]
    decidable = np.abs(t - other) >= 2
    print(f"  {'  against a file of another format':36}")
    tally(f"from {MARGIN} apart", np.abs(w - read) >= MARGIN, w < read, t < other, decidable)
    tally("the bounds apart", (h < read - SPREAD) | (read + SPREAD < l), w < read, t < other, decidable)
    # Two JPEGs of one crop.
    by = {}
    for i, d in enumerate(data):
        by.setdefault((d["case"], d["scale"]), []).append(i)
    a = np.array([v[x] for v in by.values() for x in range(len(v)) for y in range(x + 1, len(v))])
    b = np.array([v[y] for v in by.values() for x in range(len(v)) for y in range(x + 1, len(v))])
    decidable = np.abs(true[a] - true[b]) >= 2
    print(f"  {'  two JPEGs of one crop':36} {len(a):8} pairs")
    tally(f"from {MARGIN} apart", np.abs(worth[a] - worth[b]) >= MARGIN, worth[a] < worth[b], true[a] < true[b], decidable)
    tally("the bounds apart", (high[a] < low[b]) | (high[b] < low[a]), worth[a] < worth[b], true[a] < true[b], decidable)


def report(tag, data, shares, penalty=False):
    err = np.array([abs(shown(d, s, penalty) - d["worth"]) for d, s in zip(data, shares)])
    if len(err):
        print(f"  {tag:36} {len(err):5}  worth error median {np.median(err):4.1f}  90th {np.percentile(err, 90):4.1f}  "
              f"99th {np.percentile(err, 99):4.1f}  max {err.max():4.1f}  15 or more off {np.mean(err >= 15):5.1%}")
    return err


def ranks(values):
    order = np.argsort(values, kind="stable")
    out = np.empty(len(values))
    out[order] = np.arange(len(values))
    return out


def told_apart(tag, data, shares):
    """How well the estimate tells a file that restores well from one that
    does not: the rank correlation of the estimated and the measured
    share, and how the files it puts in its lowest and highest third were
    measured (the median share of each)."""
    for q in [None] + sorted({band(d["q"]) for d in data}):
        sel = [i for i, d in enumerate(data) if q is None or band(d["q"]) == q]
        if len(sel) < 9:
            continue
        got = np.asarray(shares)[sel]
        real = np.array([target(data[i]) for i in sel])
        by = np.argsort(got, kind="stable")
        third = len(sel) // 3
        print(f"  {tag if q is None else '    quality ' + str(q):36} {len(sel):5}  rank correlation "
              f"{np.corrcoef(ranks(got), ranks(real))[0, 1]:.2f}  measured share of the lowest third {np.median(real[by[:third]]):5.2f}, "
              f"the middle {np.median(real[by[third:-third]]):5.2f}, the highest {np.median(real[by[-third:]]):5.2f}")


def kind_of(case):
    return re.sub(r"-\d+$", "", case)


def is_large(d):
    return d["x"][FEATURES.index("side")] > math.log2(LARGE) + 1e-9


def by_groups(tag, data, shares):
    shares = np.asarray(shares)
    report(tag, data, shares)
    for name, key in (("kind", lambda d: kind_of(d["case"])), ("quality", lambda d: band(d["q"])), ("layout", lambda d: d["sub"]),
                      ("encoder", lambda d: re.sub(r"\d+$", "", d["enc"]) or "libjpeg-turbo"),
                      ("size", lambda d: f"over {LARGE} px" if is_large(d) else f"up to {LARGE} px")):
        for k in sorted({key(d) for d in data}):
            sel = [i for i, d in enumerate(data) if key(d) == k]
            report(f"    {name} {k}", [data[i] for i in sel], shares[sel])


def fit(train_pairs, test_pairs, restorers, trees, model_path, pairs_path=None, loss="absolute_error", depth=3):
    from sklearn.ensemble import GradientBoostingRegressor
    from sklearn.model_selection import GroupKFold, cross_val_predict
    curves = curves_of(train_pairs + test_pairs)
    data = load(train_pairs, restorers, curves)
    test = load(test_pairs, restorers, curves) if test_pairs else []
    if len(restorers) > 1:
        against(data + test, restorers)
        added = added_by_others(data + test, restorers)
        print("added over", restorers[0], "by the others, worth points, per quality and layout:",
              ", ".join(f"q{q} {sub}: {v:.1f}" for (q, sub), v in sorted(added.items())))
        give(data, restorers, added)
        give(test, restorers, added)
    y = np.array([target(d) for d in data])
    x = np.array([d["x"] for d in data])
    groups = np.array([d["case"] for d in data])
    times = np.array([LARGE_COUNTS if is_large(d) else 1 for d in data])
    print(len(data), "files of", len(set(groups)), "pictures; restorers", restorers)
    for m in restorers:
        best = [d for d in data if m in d["each"] and d["each"][m] >= d["worth"] - 1e-9]
        print(f"  {m}: measured on {sum(m in d['each'] for d in data)}, the best or level with it on {len(best)}")
    cv = GroupKFold(n_splits=min(len(set(groups)), 20))
    print("leaving pictures out:")
    report("the file's own worth (no restoring)", data, np.full(len(y), -9.0), True)
    by_q = {q: float(np.median([t for t, d in zip(y, data) if band(d["q"]) == q])) for q in {band(d["q"]) for d in data}}
    report("one share per quality", data, [by_q[band(d["q"])] for d in data])
    make = lambda **of: GradientBoostingRegressor(n_estimators=trees, max_depth=depth, learning_rate=0.05 * 300 / trees,
                                                  subsample=0.8, random_state=0, **of)
    grown = lambda model, rows, values: cross_val_predict(model, x[rows], values, groups=groups[rows], cv=cv, n_jobs=JOBS,
                                                          params={"sample_weight": times[rows]})
    every = np.arange(len(data))
    folds = list(cv.split(x, y, groups))
    own_all = np.array([own_target(d) if d["x"][FEATURES.index("chroma")] < 1 else np.nan for d in data])
    netted = np.empty((len(data), len(restorable_net.PERCENTILES)))
    for net, (_, out) in zip(restorable_net.train(x, own_all, y, [np.repeat(kept, times[kept]) for kept, _ in folds]), folds):
        netted[out] = restorable_net.answers(net, x[out])
    by_trees = grown(make(loss=loss), every, y)
    report(f"{trees} trees of depth {depth} alone", data, by_trees)
    report("the network alone", data, netted[:, restorable_net.WORTH])
    main = (by_trees + netted[:, restorable_net.WORTH]) / 2
    by_groups("both averaged", data, main)
    report("    floored at the chroma penalty", data, main, True)
    told_apart("high from low", data, main)
    # The second model: what a file with fewer colour samples than
    # brightness samples is worth as it is.
    quarter = [i for i, d in enumerate(data) if d["x"][FEATURES.index("chroma")] < 1]
    own_y = own_all[quarter]
    own_trees = grown(make(loss=loss), np.array(quarter), own_y)
    own_parts = (own_trees + netted[quarter, restorable_net.OWN]) / 2
    own_report("own worth, the trees alone", [data[i] for i in quarter], own_trees)
    own_report("own worth, the network alone", [data[i] for i in quarter], netted[quarter, restorable_net.OWN])
    own_groups("own worth", [data[i] for i in quarter], own_parts)
    if pairs_path:
        changed_pairs([data[i] for i in quarter], own_parts, pairs_path)
    # As the program shows the worth restored: never under the file's own
    # worth as the second model has it (worth_of).
    floors = {i: own_estimated(data[i], part) for i, part in zip(quarter, own_parts)}
    err = np.array([abs(max(shown(d, s), floors.get(i, 0.0)) - d["worth"]) for i, (d, s) in enumerate(zip(data, main))])
    print(f"  {'never under the own worth estimated':36} {len(err):5}  worth error median {np.median(err):4.1f}  "
          f"90th {np.percentile(err, 90):4.1f}  99th {np.percentile(err, 99):4.1f}  max {err.max():4.1f}")
    for q in sorted({band(d["q"]) for d in data}):
        sel = [i for i, d in enumerate(data) if band(d["q"]) == q]
        print(f"  {'    quality ' + str(q):36} {len(sel):5}  worth error median {np.median(err[sel]):4.1f}  "
              f"90th {np.percentile(err[sel], 90):4.1f}")
    # The bounds, as the program holds them (worth_of, bounds_of).
    edge = lambda alpha: make(loss="quantile", alpha=alpha)
    whole = lambda values: np.floor(np.asarray(values) + 0.5)
    ends = [(grown(edge(alpha), every, y) + netted[:, column]) / 2
            for alpha, column in zip(BOUNDS, (restorable_net.LOW, restorable_net.HIGH))]
    floor = np.array([floors.get(i, 0.0) for i in range(len(data))])
    worth = whole([max(shown(d, s), f) for d, s, f in zip(data, main, floor)])
    for wider in sorted({1.0, WIDER}):
        held_low, held_high = (main + wider * (end - main) for end in ends)
        low = np.minimum(whole([max(shown(d, s), f) for d, s, f in zip(data, held_low, floor)]), worth)
        high = np.maximum(whole([shown(d, s) for d, s in zip(data, held_high)]), worth)
        bounds_report(f"leaving pictures out, {wider:g} times", data, worth, low, high)
        large = [i for i, d in enumerate(data) if is_large(d)]
        if large:
            bounds_report(f"of them over {LARGE} px", [data[i] for i in large], worth[large], low[large], high[large])
    model = make(loss=loss).fit(x, y, sample_weight=times)
    order = np.argsort(-model.feature_importances_)
    print("  weights in the trees:", ", ".join(f"{FEATURES[i]} {model.feature_importances_[i]:.2f}" for i in order[:10]))
    if test_pairs:
        print("\nheld out:", len(test), "files of", len({d["case"] for d in test}), "pictures")
        test_x = np.array([d["x"] for d in test])
        net, = restorable_net.train(x, own_all, y, [np.repeat(every, times)])
        held = (model.predict(test_x) + restorable_net.answers(net, test_x)[:, restorable_net.WORTH]) / 2
        report("the file's own worth (no restoring)", test, np.full(len(test), -9.0), True)
        report("one share per quality", test, [by_q.get(band(d["q"]), 0.0) for d in test])
        report(f"{trees} trees of depth {depth} alone", test, model.predict(test_x))
        by_groups("both averaged", test, held)
        report("    floored at the chroma penalty", test, held, True)
        told_apart("high from low, held out", test, held)
        held_quarter = [d for d in test if d["x"][FEATURES.index("chroma")] < 1]
        if held_quarter:
            quarter_x = np.array([d["x"] for d in held_quarter])
            by_own_trees = make(loss=loss).fit(x[quarter], own_y, sample_weight=times[quarter]).predict(quarter_x)
            own_groups("held out, own worth", held_quarter,
                       (by_own_trees + restorable_net.answers(net, quarter_x)[:, restorable_net.OWN]) / 2)
    if model_path:
        # The table the core compiles is fitted on every picture measured,
        # the held-out ones too: the lines above say what to expect of it.
        both = data + test
        x, y = np.array([d["x"] for d in both]), np.array([target(d) for d in both])
        parts = np.array([own_target(d) if d["x"][FEATURES.index("chroma")] < 1 else np.nan for d in both])
        known = np.isfinite(parts)
        times = np.array([LARGE_COUNTS if is_large(d) else 1 for d in both])
        with ThreadPoolExecutor(4) as pool:
            models = list(pool.map(lambda job: job[0].fit(*job[1:]), [
                (make(loss=loss), x, y, times), (make(loss=loss), x[known], parts[known], times[known]),
                *[(edge(alpha), x, y, times) for alpha in BOUNDS]]))
        net, = restorable_net.train(x, parts, y, [np.repeat(np.arange(len(both)), times)])
        whole, _ = whole_model(both, trees, depth)
        print("\nthe tables: fitted on", len(both), "files of", len({d["case"] for d in both}), "pictures; the own worth on",
              int(known.sum()), "files")
        write_model(models, net, whole, model_path, x[::max(1, len(both) // 300)])


def fit_whole(pairs, restorers, trees, depth, model_path):
    """The third model alone, in place of the one the model file holds or
    after its other tables."""
    model, x = whole_model(load(pairs, restorers), trees, depth)
    with open(model_path, encoding="utf-8", newline="") as f:
        text = f.read()
    kept = re.sub(r"\tconst double RESTORABLE_WHOLE_BASE.*?_ROOTS\[\] = \{.*?\};\r\n", "", text, flags=re.S)
    with open(model_path, "w", encoding="utf-8", newline="") as f:
        f.write(kept + "\r\n".join(table_lines("RESTORABLE_WHOLE", model) + [""]))
    apart = read_back(model_path, "RESTORABLE_WHOLE", model, None, x[::max(1, len(x) // 300)])
    if apart > 1e-9:
        with open(model_path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        sys.exit(f"the table written does not answer as the model: {apart} apart; the file is as it was")
    print("->", model_path)


def tree_lines(model):
    """A model's trees as the table adRestorable.cpp walks: a node per
    line, the input's index (-1: a leaf), the threshold (left where the
    input, as a float, is not above it), the two children, and a leaf's
    value with the learning rate in it; and each tree's first node."""
    lines, roots = [], []
    for (tree,) in model.estimators_:
        t = tree.tree_
        roots.append(len(lines))
        for i in range(t.node_count):
            leaf = t.children_left[i] < 0
            lines.append("\t\t{ %d, %s, %d, %d, %s }," % (
                -1 if leaf else t.feature[i], "0" if leaf else repr(float(t.threshold[i])),
                0 if leaf else roots[-1] + t.children_left[i], 0 if leaf else roots[-1] + t.children_right[i],
                repr(float(t.value[i][0][0] * model.learning_rate)) if leaf else "0"))
    return lines, roots


# The trees' tables, and the network's output that answers the same; the
# last has none.
TABLES = {"RESTORABLE": restorable_net.WORTH, "RESTORABLE_OWN": restorable_net.OWN,
          "RESTORABLE_LOW": restorable_net.LOW, "RESTORABLE_HIGH": restorable_net.HIGH, "RESTORABLE_WHOLE": None}


def table_lines(name, model):
    """One set of trees as its tables: base, nodes, roots."""
    lines, roots = tree_lines(model)
    print(name + ":", len(roots), "trees,", len(lines), "nodes")
    return ["\tconst double %s_BASE = %s;" % (name, repr(float(model.init_.constant_[0][0]))),
            "\tconst TNode %s_NODES[] = {" % name, *lines, "\t};", "\tconst int %s_ROOTS[] = {" % name,
            *["\t\t" + ", ".join(str(r) for r in roots[i:i + 16]) + "," for i in range(0, len(roots), 16)], "\t};"]


def read_back(path, name, model, net, rows):
    """How far the table of that name answers from the model (and the
    network) it was written from, at most, on rows."""
    back = read_model(path)
    def want(row):
        trees = float(model.predict([row])[0])
        return trees if TABLES[name] is None else (trees + float(restorable_net.answers(net, row)[TABLES[name]])) / 2
    return max(abs(share_of(back, name, row) - want(row)) for row in rows)


def write_model(models, net, whole, path, rows):
    """The models as the tables the core compiles: the trees in TABLES'
    order (RESTORABLE for the worth restored, RESTORABLE_OWN for a
    subsampled file's own worth, RESTORABLE_LOW and _HIGH for the bounds of
    the first), then the network (RESTORABLE_NET), then RESTORABLE_WHOLE
    for the own worth of a file with whole colour and another table. The
    tables read back must answer as the models do on rows, or the file is
    not one the core may compile."""
    out = ["// Written by plan/tools/restorable.py fit --model: not edited by hand.",
           "// Inputs: " + ", ".join(FEATURES),
           "\tconst int RESTORABLE_INPUTS = %d;" % len(FEATURES),
           "\tconst double RESTORABLE_WIDER = %r;" % WIDER]
    for name, m in zip(TABLES, models):
        out += table_lines(name, m)
    out += restorable_net.table_lines(net)
    out += table_lines("RESTORABLE_WHOLE", whole)
    with open(path, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(out + [""]))
    for name, m in zip(TABLES, [*models, whole]):
        apart = read_back(path, name, m, net, rows)
        if apart > 1e-9:
            os.remove(path)
            sys.exit(f"the table written does not answer as the model: {name} {apart} apart")
    print("->", path, "(read back, the same answers on", len(rows), "files)")


def read_model(path):
    """The tables of a model file by name, (base, nodes, roots) each, with
    the network under "NET" and how far the bounds are moved under
    "WIDER"."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    model = {"NET": restorable_net.read_table(text), "WIDER": float(re.search(r"RESTORABLE_WIDER = ([0-9.]+);", text)[1])}
    for name in TABLES:
        if name + "_BASE" not in text:
            continue
        base = float(re.search(name + r"_BASE = ([-+0-9.e]+);", text)[1])
        nodes = [(int(a), float(b), int(c), int(d), float(e)) for a, b, c, d, e in
                 re.findall(r"\{ (-?\d+), ([-+0-9.e]+), (\d+), (\d+), ([-+0-9.e]+) \}",
                            re.search(name + r"_NODES\[\] = \{(.*?)\n\t\};", text, re.S)[1])]
        roots = [int(r) for r in re.search(name + r"_ROOTS\[\] = \{(.*?)\}", text, re.S)[1].replace("\n", " ").split(",") if r.strip()]
        model[name] = (base, nodes, roots)
    return model


def share_of(model, name, x):
    """What the trees of that name and the network's output answer for one
    file's inputs, averaged (the trees alone where the network has no
    output for it)."""
    base, nodes, roots = model[name]
    x32 = np.asarray(x, dtype=np.float32)
    total = base
    for i in roots:
        while nodes[i][0] >= 0:
            i = nodes[i][2] if float(x32[nodes[i][0]]) <= nodes[i][1] else nodes[i][3]
        total += nodes[i][4]
    if TABLES[name] is None:
        return total
    return (total + float(restorable_net.answers(model["NET"], x)[TABLES[name]])) / 2


def number_says(feats, standard):
    """Whether a file whose colour is stored whole is worth its number as
    it is: libjpeg's table, or a grey picture (no colour input is over 0),
    which no file the third model was fitted on is."""
    return standard or not any(feats[n] for n in COLOUR)


def own_of(models, feats, quality, standard):
    """What the file is worth as it is (GetRestoredQuality's own). Where
    the colour is stored whole: its number, or the third model's estimate
    where the number says little (number_says). Where it has a half or a
    quarter of the samples: the second model's estimate. 0 (not estimated)
    for any other layout, which no measured file had. standard: the
    brightness table is libjpeg's."""
    if feats["chroma"] >= 1:
        if number_says(feats, standard):
            return quality
        part = share_of(models, "RESTORABLE_WHOLE", [feats[n] for n in FEATURES])
        return int(np.floor(min(max(quality + part * quality, 1.0), 100.0) + 0.5))
    if feats["chroma"] not in (0.25, 0.5):
        return 0
    part = share_of(models, "RESTORABLE_OWN", [feats[n] for n in FEATURES])
    return int(np.floor(min(max(quality + part * quality, 1.0), float(quality)) + 0.5))


def worth_of(models, feats, quality, standard):
    """The number the core's record holds (GetRestoredQuality)."""
    share = share_of(models, "RESTORABLE", [feats[n] for n in FEATURES])
    # A file that is worth its number is not worth less restored.
    if feats["chroma"] >= 1 and number_says(feats, standard):
        share = max(share, 0.0)
    worth = int(np.floor(min(max(quality + share * (100 - quality), 1.0), 100.0) + 0.5))
    # Restoring never leaves a file worth less than it was.
    return max(worth, own_of(models, feats, quality, standard))


def bounds_of(models, feats, quality, standard):
    """The bounds the core's record holds beside the worth
    (GetRestoredQuality's low and high)."""
    def worth(share):
        if feats["chroma"] >= 1 and number_says(feats, standard):
            share = max(share, 0.0)
        return int(np.floor(min(max(quality + share * (100 - quality), 1.0), 100.0) + 0.5))
    x = [feats[n] for n in FEATURES]
    restored, own = worth_of(models, feats, quality, standard), own_of(models, feats, quality, standard)
    share = share_of(models, "RESTORABLE", x)
    low, high = (share + models["WIDER"] * (share_of(models, name, x) - share) for name in ("RESTORABLE_LOW", "RESTORABLE_HIGH"))
    return min(max(worth(low), own), restored), max(worth(high), restored)


def predict(model_path, quality, files, exe):
    import jpegcoef
    standard, quality = not quality.startswith("~"), int(quality.lstrip("~"))
    model = read_model(model_path)
    for path in files:
        feats = features_of(jpegcoef.read_jpeg(path, exe))
        if feats is None:
            print(path, "not taken")
            continue
        print(path, worth_of(model, feats, quality, standard), own_of(model, feats, quality, standard),
              *bounds_of(model, feats, quality, standard),
              " ".join(f"{n}={feats[n]:.9g}" for n in FEATURES))


def set_model(model_path, exe):
    """What answers_for needs, once per process."""
    global MODEL, JPEGCOEF
    MODEL, JPEGCOEF = read_model(model_path), exe


def answers_for(job):
    """A file's worth restored, own worth and bounds; zeros for a file the
    estimate does not read."""
    import jpegcoef
    path, quality, standard = job
    try:
        feats = features_of(jpegcoef.read_jpeg(path, JPEGCOEF))
    except Exception:
        return 0, 0, 0, 0
    return (worth_of(MODEL, feats, quality, standard), own_of(MODEL, feats, quality, standard),
            *bounds_of(MODEL, feats, quality, standard))


def check(model_path, core_tsv, exe):
    # A file jpegcoef cannot read counts as one the estimate does not read
    # (0), so a wrong path to jpegcoef itself must not pass for that.
    if not exe or not os.path.isfile(exe):
        sys.exit(f"jpegcoef not found: {exe}")
    bad = total = 0
    with open(core_tsv, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t") if r["type"] == "JPEG"]
    with ProcessPoolExecutor(JOBS, initializer=set_model, initargs=(model_path, os.path.abspath(exe))) as pool:
        answers = pool.map(answers_for, [(r["path"], int(r["number"]), "~q" not in r["quality"]) for r in rows], chunksize=8)
        for r, want in zip(rows, answers):
            got = int(r["restored"]), int(r["own"]), int(r["low"]), int(r["high"])
            total += 1
            if got != want:
                bad += 1
                print(f"DIFFERENT: {r['path']}: the core {got}, this file {want} (restored, own, low, high)")
    print(total, "files,", bad, "different")
    return 1 if bad or not total else 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["features", "fit", "whole", "predict", "check"])
    p.add_argument("args", nargs="*")
    p.add_argument("--jpegcoef")
    p.add_argument("--qualities", default="30,50,70,85,90")
    p.add_argument("--test", nargs="*", default=[])
    p.add_argument("--restorers", default="fbcnn")
    p.add_argument("--trees", type=int, default=300)
    p.add_argument("--model")
    p.add_argument("--pairs")
    p.add_argument("--loss", default="absolute_error", choices=["squared_error", "absolute_error", "huber"])
    p.add_argument("--depth", type=int, default=3)
    a = p.parse_args()
    if a.command == "features":
        features(a.args[0], a.args[1], a.jpegcoef, {int(q) for q in a.qualities.split(",")})
    elif a.command == "fit":
        fit(a.args, a.test, a.restorers.split(","), a.trees, a.model, a.pairs, a.loss, a.depth)
    elif a.command == "whole":
        fit_whole(a.args, a.restorers.split(","), a.trees, a.depth, a.model)
    elif a.command == "predict":
        predict(a.args[0], a.args[1], a.args[2:], a.jpegcoef)
    else:
        sys.exit(check(a.args[0], a.args[1], a.jpegcoef))
