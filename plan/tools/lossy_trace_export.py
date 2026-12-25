"""Writes the core's table of one of its detectors' trees.

  PY lossy_trace_export.py history|upscale [--out FILE] [--weights FOLDER]

history: a lossy WebP or AVIF save in a picture's past. upscale: a
picture blown up by a kernel or by an AI upscaler; read from its low end,
it tells pictures that were not, about half of them, and 1 upscale in
100 by mistake.

A detector is `history_detector.py`'s `hand-gbm` for that task: per fold of artists
one scikit-learn HistGradientBoostingClassifier on the 68 statistics of a
224 px patch. The core carries the three `cv` models and averages them
(adLossyTrace.cpp), as `history_detector.py score` does. This tool reads
their pickles from the workspace's `Research\\models\\detectors\\` and
writes `src/AntiDupl/adLossyTraceModel.inl` or `adUpscaleTraceModel.inl`:
per model its baseline, and every tree's nodes in the order scikit-learn
holds them, a child as its index within the tree.

Before it writes, it walks its own table on feature vectors placed on,
just under and just over the trees' thresholds and compares the sums with
the models' `decision_function`: the file is written only when they
agree, so a change in how scikit-learn stores or walks its trees stops
here.

PY is a Python with the scikit-learn the pickles were written by (1.9;
run it with -I -B).
"""
import argparse
import os
import pickle
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDS = 3
FEATURES = 68


# Per task: the table's file, the prefix of its names, what it detects.
TASKS = {"history": ("adLossyTraceModel.inl", "LOSSY_TRACE", "lossy-history"),
         "upscale": ("adUpscaleTraceModel.inl", "UPSCALE_TRACE", "upscale")}


def load(weights, task):
    models = []
    for fold in range(FOLDS):
        with open(os.path.join(weights, f"{task}-hand-gbm-cv-fold{fold}.pkl"), "rb") as f:
            models.append(pickle.load(f))
    return models


def tables(model):
    """(baseline, [tree]) with a tree as a list of
    (threshold, value, feature, left, right); feature -1 marks a leaf."""
    if model.n_features_in_ != FEATURES:
        raise SystemExit(f"a model of {model.n_features_in_} features, not {FEATURES}")
    trees = []
    for per_class in model._predictors:
        if len(per_class) != 1:
            raise SystemExit("not a two-class model")
        nodes = per_class[0].nodes
        if nodes["is_categorical"].any():
            raise SystemExit("a categorical split: the core's walk has none")
        tree = []
        for n in nodes:
            if n["is_leaf"]:
                tree.append((0.0, float(n["value"]), -1, 0, 0))
            else:
                tree.append((float(n["num_threshold"]), 0.0, int(n["feature_idx"]), int(n["left"]), int(n["right"])))
        trees.append(tree)
    return float(np.ravel(model._baseline_prediction)[0]), trees


def walk(baseline, trees, x):
    """The table's score of one feature vector, as the core computes it:
    left where the feature is at most the threshold."""
    total = baseline
    for tree in trees:
        i = 0
        while tree[i][2] >= 0:
            i = tree[i][3] if x[tree[i][2]] <= tree[i][0] else tree[i][4]
        total += tree[i][1]
    return total


def self_check(model, baseline, trees, rng):
    """The largest difference between the table's walk and the model, on
    vectors whose every feature sits on one of that feature's thresholds
    or a float32 step to either side."""
    by_feature = [[] for _ in range(FEATURES)]
    for tree in trees:
        for thr, _, feat, _, _ in tree:
            if feat >= 0:
                by_feature[feat].append(thr)
    x = np.zeros((400, FEATURES), dtype=np.float32)
    for f, thrs in enumerate(by_feature):
        if not thrs:
            continue
        pick = np.float32(rng.choice(thrs, size=len(x)))
        step = rng.integers(-1, 2, size=len(x))
        pick = np.where(step < 0, np.nextafter(pick, np.float32(-np.inf)), pick)
        pick = np.where(step > 0, np.nextafter(pick, np.float32(np.inf)), pick)
        x[:, f] = pick
    want = model.decision_function(x)
    got = np.array([walk(baseline, trees, row.astype(np.float64)) for row in x])
    return float(np.abs(want - got).max())


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("task", choices=list(TASKS))
    ap.add_argument("--out")
    ap.add_argument("--weights", default=os.path.normpath(os.path.join(HERE, "..", "..", "..", "Research", "models",
                                                                       "detectors")))
    a = ap.parse_args()
    file, prefix, detects = TASKS[a.task]
    out = a.out or os.path.normpath(os.path.join(HERE, "..", "..", "src", "AntiDupl", file))
    rng = np.random.default_rng(0)
    lines = [f"// The {detects} detector's trees (adLossyTrace.cpp walks them): generated",
             "// from the trained models, never edited by hand. A node is",
             "// {threshold, value, feature, left, right}: feature -1 marks a leaf, whose",
             "// value is what the tree adds; left and right are indices within the tree.",
             ""]
    starts, count, baselines = [0], 0, []
    body = []
    for fold, model in enumerate(load(a.weights, a.task)):
        baseline, trees = tables(model)
        worst = self_check(model, baseline, trees, rng)
        print(f"model {fold}: {len(trees)} trees, {sum(len(t) for t in trees)} nodes, "
              f"walk against decision_function: largest difference {worst:.2e}")
        if worst > 1e-9:
            raise SystemExit("the table's walk and the model disagree: nothing written")
        baselines.append(baseline)
        for tree in trees:
            if len(tree) > 65535:
                raise SystemExit("a tree too large for 16-bit child indices")
            for thr, value, feat, left, right in tree:
                body.append("{%r,%r,%d,%d,%d}," % (thr, value, feat, left, right))
            count += len(tree)
            starts.append(count)
    lines.append("static const int %s_MODELS = %d;" % (prefix, FOLDS))
    lines.append("static const int %s_TREES = %d; // per model" % (prefix, (len(starts) - 1) // FOLDS))
    lines.append("static const double %s_BASELINE[] = {%s};" % (prefix, ", ".join(repr(b) for b in baselines)))
    lines.append("static const TLossyTraceNode %s_NODES[] = {" % prefix)
    lines.extend(body)
    lines.append("};")
    lines.append("static const int %s_TREE_START[] = {" % prefix)
    for i in range(0, len(starts), 16):
        lines.append(",".join(str(s) for s in starts[i:i + 16]) + ",")
    lines.append("};")
    with open(out, "w", encoding="ascii", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")
    print(out, os.path.getsize(out), "bytes")


if __name__ == "__main__":
    sys.exit(main())
