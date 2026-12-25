"""A detector for AI upscales alone: a picture that an AI model blew up,
told from the picture by itself. history_detector.py's upscale task mixes
them with kernel upscales, and each spoils the other.

    PY ai_upscale_detector.py cache [--workers N]
    PY ai_upscale_detector.py features [--feat dino|hand]
    PY ai_upscale_detector.py train [--feat dino|hand] [--runs cv,no-waifu2x,...]
    PY ai_upscale_detector.py report

PY is a Python with PyTorch and timm (run it with -I -B); the pictures are
the made upscale set's (made_upscale_set.py), R the workspace's Research
folder.

cache: R\\cache\\ai-upscale\\: every AI upscale of the set, as many pictures
that were never blown up (native ones and reductions) and a sample of the
kernel upscales, each as one WINDOW px square, the busiest of a few.

features: DINOv2 ViT-S/14 at the pixels' own scale (history_detector.py's
frozen_backbone) on the window's four corners of PATCH px, or
history_detector.py's 68 hand-made statistics of the same corners.

train: a one-hidden-layer network on those (boosted trees on the
statistics), AI upscales against pictures
never blown up; the kernel upscales are only scored. Each run trains on two
folds of artists and is tested on the third (history_detector.py's folds).
A run no-<model> leaves that model's upscales out of the training: what it
finds of them is what to expect of a model nobody trained on. A run
only-<model> trains on that model's alone.

The cv run's three models are kept with history_detector.py's, as its
task ai-upscale, method dino-mlp or hand-gbm: `history_detector.py score
--task ai-upscale --method dino-mlp` and `history_detector_real.py pairs
--ai dino-mlp` score other pictures with their average.

Scores go to R\\results\\learned-detectors\\ai-only\\, one file per run and
fold; report.txt there has the share found at the thresholds that 1 % and
0.1 % of the pictures never blown up exceed.
"""
import argparse
import csv
import os
import pickle
import random
import re
import sys
import time
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import history_detector as hd  # noqa: E402

RESEARCH = hd.RESEARCH
CACHE = os.path.join(RESEARCH, "cache", "ai-upscale")
OUT = os.path.join(hd.results_dir(), "ai-only")
WINDOW, PATCH = 320, 224
MODELS = {"waifu2x": ("waifu2x-cunet", "waifu2x-cunet-n1"), "realesrgan-anime": ("realesrgan-anime",),
          "animevideov3": ("realesr-animevideov3",), "realcugan": ("realcugan-se",)}
RUNS = ["cv"] + ["no-" + m for m in MODELS] + ["only-" + m for m in MODELS]
COLUMNS = ["item", "id", "source", "kind", "group", "fold", "cls", "up", "factor", "jpeg", "again", "file"]


def pick():
    man = {r["id"]: r for r in hd.manifest()}
    folds = hd.fold_map(list(man.values()))
    by = {"ai": [], "native": [], "reduced": [], "kernel": []}
    for r in hd.read_tsv(os.path.join(RESEARCH, "made-upscale", "labels.tsv")):
        if r["original"] not in man or min(int(r["width"]), int(r["height"])) < WINDOW:
            continue
        m = re.search(r"(?:^|; )up ([\d.]+) ([^\s;]+)", r["route"])
        ai = bool(m and m[2].startswith("ai:"))
        cls = "ai" if ai else "kernel" if r["upscaled"] == "1" else "native" if r["native"] == "1" else "reduced"
        g = man[r["original"]]["group"]
        by[cls].append({"id": r["id"], "source": r["original"], "kind": r["kind"], "group": g, "fold": folds[g], "cls": cls,
                        "up": m[2].replace("ai:", "") if m else "", "factor": r["factor"], "again": int("; again " in r["route"]),
                        "jpeg": int(r["file"].lower().endswith(".jpg")), "file": r["file"]})
    rng = random.Random("ai-upscale")
    for rows in by.values():
        rows.sort(key=lambda r: int(r["id"]))
        rng.shuffle(rows)
    out = by["ai"] + by["native"][:14000] + by["reduced"][:14000] + by["kernel"][:5000]
    out.sort(key=lambda r: int(r["id"]))
    for i, r in enumerate(out):
        r["item"] = i
    return out


def cache_chunk(rows):
    mm = np.load(os.path.join(CACHE, "pixels.npy.part"), mmap_mode="r+")
    for r in rows:
        im = hd.load_rgb(os.path.join(RESEARCH, "made-upscale", r["file"]))
        a = np.asarray(im)
        boxes = hd.pick_boxes(a, WINDOW, 1, random.Random("ai-window-" + r["id"]), tries=8)
        x, y = boxes[0] if boxes else ((a.shape[1] - WINDOW) // 2, (a.shape[0] - WINDOW) // 2)
        mm[int(r["item"])] = a[y:y + WINDOW, x:x + WINDOW]
    mm.flush()
    return len(rows)


def cmd_cache(a):
    os.makedirs(CACHE, exist_ok=True)
    rows = pick()
    hd.write_tsv(os.path.join(CACHE, "index.tsv"), rows, COLUMNS)
    path = os.path.join(CACHE, "pixels.npy")
    mm = hd.new_array(path, np.uint8, (len(rows), WINDOW, WINDOW, 3))
    done, t0 = 0, time.time()
    with Pool(a.workers) as pool:
        for k, n in enumerate(pool.imap_unordered(cache_chunk, [rows[i:i + 32] for i in range(0, len(rows), 32)])):
            done += n
            if k % 200 == 199:
                print(f"{done}/{len(rows)} {time.time() - t0:.0f} s", flush=True)
    if done != len(rows):
        raise RuntimeError(f"{done} of {len(rows)} windows")
    hd.keep_array(mm, path)
    print(len(rows), "windows")


def corners(block):
    far = WINDOW - PATCH
    return np.stack([block[:, y:y + PATCH, x:x + PATCH] for y in (0, far) for x in (0, far)], 1)


def feature_path(feat):
    return os.path.join(CACHE, "features.npy" if feat == "dino" else f"features-{feat}.npy")


def hand_chunk(start):
    pixels = np.load(os.path.join(CACHE, "pixels.npy"), mmap_mode="r")
    return start, np.stack([[hd.hand_features(p) for p in item] for item in corners(np.asarray(pixels[start:start + 32]))])


def cmd_features(a):
    if a.feat == "hand":
        n = len(np.load(os.path.join(CACHE, "pixels.npy"), mmap_mode="r"))
        dim = len(hd.hand_features(np.zeros((PATCH, PATCH, 3), np.uint8)))
        out = hd.new_array(feature_path("hand"), np.float32, (n, 4, dim))
        with Pool(a.workers) as pool:
            for start, f in pool.imap_unordered(hand_chunk, range(0, n, 32)):
                out[start:start + len(f)] = f
        hd.keep_array(out, feature_path("hand"))
        return
    import torch
    pixels = np.load(os.path.join(CACHE, "pixels.npy"), mmap_mode="r")
    dev = hd.pick_device(1.5)
    embed, dim = hd.frozen_backbone("dino", dev)
    path = feature_path("dino")
    out = hd.new_array(path, np.float16, (len(pixels), 4, dim))
    t0 = time.time()
    for i in range(0, len(pixels), 32):
        block = np.asarray(pixels[i:i + 32])
        x = corners(block).reshape(-1, PATCH, PATCH, 3)
        with torch.no_grad(), torch.autocast(dev.type, enabled=dev.type == "cuda"):
            f = embed(torch.from_numpy(x).to(dev))
        out[i:i + len(block)] = f.float().cpu().numpy().reshape(len(block), 4, dim).astype(np.float16)
        if i % 6400 == 0:
            print(f"{i}/{len(pixels)} {time.time() - t0:.0f} s", flush=True)
    hd.keep_array(out, path)


def load_index():
    rows = hd.read_tsv(os.path.join(CACHE, "index.tsv"))
    c = {k: np.array([r[k] for r in rows]) for k in rows[0]}
    for k in ("item", "fold", "jpeg", "again"):
        c[k] = c[k].astype(int)
    c["factor"] = c["factor"].astype(float)
    return c


def cmd_train(a):
    import torch
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(hd.weights_dir(), exist_ok=True)
    c = load_index()
    f = np.load(feature_path(a.feat))
    dev = hd.pick_device(1.0) if a.feat == "dino" else None
    for run in a.runs.split(","):
        for fold in range(3):
            path = os.path.join(OUT, ("" if a.feat == "dino" else a.feat + "-") + f"{run}-fold{fold}.tsv")
            if os.path.exists(path):
                continue
            other, ai = c["fold"] != fold, c["cls"] == "ai"
            if run.startswith("no-"):
                ai = ai & ~np.isin(c["up"], MODELS[run[3:]])
            elif run.startswith("only-"):
                ai = ai & np.isin(c["up"], MODELS[run[5:]])
            train = np.flatnonzero(other & (ai | np.isin(c["cls"], ("native", "reduced"))))
            test = np.flatnonzero(c["fold"] == fold)
            t0 = time.time()
            x, y = f[train].reshape(-1, f.shape[2]), np.repeat((c["cls"][train] == "ai").astype(int), 4)
            if a.feat == "hand":
                from sklearn.ensemble import HistGradientBoostingClassifier
                model = HistGradientBoostingClassifier(max_iter=300, class_weight="balanced", random_state=fold).fit(x, y)
                predict = model.decision_function
                if run == "cv":
                    with open(hd.probe_weights_path("ai-upscale", "hand-gbm", run, fold)[:-3] + ".pkl", "wb") as h:
                        pickle.dump(model, h)
            else:
                predict, state = hd.fit_probe(x, y, 512, dev, fold)
            s = predict(f[test].reshape(-1, f.shape[2])).reshape(-1, 4).mean(1)
            if run == "cv" and a.feat == "dino":
                torch.save(state, hd.probe_weights_path("ai-upscale", "dino-mlp", run, fold))
            with open(path, "w", encoding="utf-8", newline="") as out:
                w = csv.writer(out, delimiter="\t", lineterminator="\n")
                w.writerow(["id", "score"])
                w.writerows((c["id"][i], f"{v:.4f}") for i, v in zip(test, s))
            print(f"{run} fold {fold}: {len(train)} pictures, {time.time() - t0:.0f} s", flush=True)


def auc(pos, neg):
    ranks = np.argsort(np.argsort(np.concatenate([pos, neg]))) + 1
    return (ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def cmd_report(a):
    c = load_index()
    at = {i: k for k, i in enumerate(c["id"])}
    lines, by = [], {}
    for f in sorted(os.listdir(OUT)):
        m = re.match(r"(.+)-fold(\d)\.tsv$", f)
        if m:
            by.setdefault(m[1], []).append(
                (int(m[2]), {at[r["id"]]: float(r["score"]) for r in hd.read_tsv(os.path.join(OUT, f))}))
    never = np.isin(c["cls"], ("native", "reduced"))
    ai = c["cls"] == "ai"
    for run, folds in sorted(by.items(), key=lambda kv: (kv[0].startswith("hand-"), RUNS.index(kv[0].removeprefix("hand-")))):
        # Each fold's model has a scale of its own: its thresholds come
        # from its own test fold.
        flags = {1.0: np.zeros(len(ai), bool), 0.1: np.zeros(len(ai), bool)}
        scored = np.zeros(len(ai), bool)
        aucs = []
        for _, s in folds:
            i = np.fromiter(s, int)
            v = np.array([s[k] for k in i])
            scored[i] = True
            neg = v[never[i]]
            aucs.append(auc(v[ai[i]], neg))
            for rate in flags:
                flags[rate][i] = v > np.percentile(neg, 100 - rate)
        lines.append(f"== {run}, folds {','.join(str(f) for f, _ in folds)}: AUC {np.mean(aucs):.4f}; "
                     "found at 1 % / 0.1 % false alarms")

        def row(name, mask, scored=scored, flags=flags):
            m = mask & scored
            if m.any():
                lines.append(f"  {name:36}{m.sum():7}  {100 * flags[1.0][m].mean():5.1f} / {100 * flags[0.1][m].mean():5.1f}")
        row("AI upscales", ai)
        for name, ups in MODELS.items():
            row(name + (" (not trained on)" if run.removeprefix("hand-") == "no-" + name or run.removeprefix("hand-").startswith("only-") and not run.endswith("only-" + name) else ""), ai & np.isin(c["up"], ups))
        for jpeg, name in ((0, "saved as PNG"), (1, "saved as JPEG")):
            row("AI, " + name, ai & (c["jpeg"] == jpeg))
        for low, high in ((1.0, 1.9), (1.9, 2.6), (2.6, 9.0)):
            row(f"AI, {low}x to {high}x", ai & (c["factor"] >= low) & (c["factor"] < high))
        for kind in ("drawn", "pixiv-old", "small", "photo"):
            row(f"AI, kind {kind}", ai & (c["kind"] == kind))
        row("AI, resampled again", ai & (c["again"] == 1))
        row("kernel upscales", c["cls"] == "kernel")
        for kind in ("drawn", "pixiv-old", "small", "photo"):
            row(f"never blown up, kind {kind}", never & (c["kind"] == kind))
    text = "\n".join(lines)
    print(text)
    with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(text + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("cache", "features", "train", "report"))
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--feat", default="dino", choices=("dino", "hand"))
    ap.add_argument("--runs", default=",".join(RUNS))
    a = ap.parse_args()
    {"cache": cmd_cache, "features": cmd_features, "train": cmd_train, "report": cmd_report}[a.step](a)


if __name__ == "__main__":
    main()
