"""The learned detectors of history_detector.py on pictures from outside
their sets: the real runs' pairs against what the user decided, and real
WebP files against PNGs from the same folders.

  PY history_detector_real.py pairs <run dir>... [--history M,..] [--upscale M,..] [--ai M] [--out NAME] [--all]
        Scores both pictures of the pair folders of each run
        (Research\\real-runs\\<run>, with analysis.tsv or pairs.tsv, scores.tsv
        and pairs\\<n>\\) where the user deleted just one of the two (--all:
        of every pair folder) with the named methods' three-fold ensembles:
        real-pairs.tsv in Research\\results\\learned-detectors\\, or
        real-pairs-NAME.tsv (one table per task, say). Animated GIFs and
        HEIC files are left out.
  PY history_detector_real.py webp <listing.tsv> [--count N] [--history M,..] [--out NAME]
        From a walk of the archive (columns root, ext, size, path, as
        Research\\originals\\listing.tsv): up to N lossy still WebP files
        and as many PNG files from the same artists' folders, each scored
        for a lossy history: real-webp.tsv, or real-webp-NAME.tsv. The
        choice of files is the same every run. The files are only read.
  PY history_detector_real.py summary
        real-summary.txt from every real-pairs*.tsv and real-webp*.tsv:
        where the user deleted one of two copies, whether the larger's
        upscale score separates the larger copies the user deleted from
        those kept, and whether the history score is higher on the
        deleted copy; how many real pictures score over the thresholds
        the made sets give for 1 % and 0.1 % false alarms
        (<task>-metrics.tsv, `cv`, mean pooling).

PY is the Python history_detector.py trains with (run it with -I -B).
"""
import argparse
import math
import os
import random
import struct
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import history_detector as hd  # noqa: E402

COPY_LIMIT = 15  # the Butteraugli score (aligned where the run has it) two copies of one picture stay under
STILL = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def table_quality(im):
    """The IJG quality whose luminance table sums closest to the JPEG's
    (study_metrics.jpeg_quality's rule); empty for other formats."""
    q = getattr(im, "quantization", None)
    if not q or 0 not in q:
        return ""
    std = np.array([16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56,
                    14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
                    49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99], dtype=np.float64)
    total = float(np.sum(q[0]))
    best = min(range(1, 101), key=lambda v: abs(np.clip(np.floor((std * (5000 / v if v < 50 else 200 - 2 * v) + 50) / 100),
                                                         1, 255).sum() - total))
    return best


def ensembles(a):
    out = []
    for task, names in (("history", a.history), ("upscale", getattr(a, "upscale", "")), ("ai-upscale", getattr(a, "ai", ""))):
        for m in [n for n in names.split(",") if n]:
            out.append((task, m, hd.Ensemble(task, m)))
    return out


def score_file(path, ens):
    """The file's facts and, per (task, method), mean, top4 and patch
    count; None where Pillow can't read it as a still picture."""
    try:
        with Image.open(path) as im:
            if getattr(im, "is_animated", False):
                return None
            fmt, q = im.format, table_quality(im)
        a = np.asarray(hd.load_rgb(path))
    except Exception:
        return None
    out = {"fmt": fmt, "w": a.shape[1], "h": a.shape[0], "bytes": os.path.getsize(path), "table_q": q}
    for task, m, e in ens:
        s = e.picture(a)
        key = f"{task}:{m}"
        if s is None:
            out[key + ":mean"] = out[key + ":top4"] = out[key + ":n"] = ""
        else:
            out[key + ":mean"] = round(float(s.mean()), 3)
            out[key + ":top4"] = round(float(hd.pool_scores(s[None], "top4")[0]), 3)
            out[key + ":n"] = len(s)
    return out


def cmd_pairs(a):
    ens = ensembles(a)
    keys = ["fmt", "w", "h", "bytes", "table_q"] + [f"{t}:{m}:{k}" for t, m, _ in ens for k in ("mean", "top4", "n")]
    cols = ["run", "n", "decision", "gone", "copy_score"] + [f"{side}_{k}" for side in ("first", "second") for k in keys]
    out = os.path.join(hd.results_dir(), f"real-pairs-{a.out}.tsv" if a.out else "real-pairs.tsv")
    rows = []
    for run in a.runs:
        name = os.path.basename(os.path.normpath(run))
        src = os.path.join(run, "analysis.tsv")
        table = hd.read_tsv(src if os.path.isfile(src) else os.path.join(run, "pairs.tsv"))
        scores = {r["n"]: r for r in hd.read_tsv(os.path.join(run, "scores.tsv"))}
        aligned = os.path.join(run, "aligned-scores.tsv")
        if os.path.isfile(aligned):
            for r in hd.read_tsv(aligned):
                scores.setdefault(r["n"], {})["aligned-768"] = r["aligned"]
        done = 0
        for r in table:
            folder = os.path.join(run, "pairs", r["n"])
            if not os.path.isdir(folder):
                continue
            first = [f for f in os.listdir(folder) if f.startswith(r["n"] + "a.")]
            second = [f for f in os.listdir(folder) if f.startswith(r["n"] + "b.")]
            if len(first) != 1 or len(second) != 1:
                continue
            if os.path.splitext(first[0])[1].lower() not in STILL or os.path.splitext(second[0])[1].lower() not in STILL:
                continue
            if "gone" in r:
                gone = r["gone"]
            else:  # no action table: the side the Recycle Bin gave back is the deleted one
                bin_a, bin_b = r["from_a"].startswith("recycle bin"), r["from_b"].startswith("recycle bin")
                gone = "" if r["decision"] != "deleted" else "both" if bin_a and bin_b else "first" if bin_a else "second" if bin_b else ""
            if gone not in ("first", "second") and not a.all:
                continue
            sa, sb = score_file(os.path.join(folder, first[0]), ens), score_file(os.path.join(folder, second[0]), ens)
            if sa is None or sb is None:
                continue
            sc = scores.get(r["n"], {})
            row = {"run": name, "n": r["n"], "decision": r["decision"], "gone": gone,
                   "copy_score": sc.get("aligned-768") or sc.get("butteraugli-768") or ""}
            row.update({"first_" + k: v for k, v in sa.items()})
            row.update({"second_" + k: v for k, v in sb.items()})
            rows.append(row)
            done += 1
            if done % 100 == 0:
                print(name, done, flush=True)
                hd.write_tsv(out, rows, cols)
        print(name, done, "pairs scored", flush=True)
    hd.write_tsv(out, rows, cols)


def webp_kind(path):
    """lossy, lossless or animated, from the RIFF chunks; None if it is
    no WebP."""
    with open(path, "rb") as f:
        head = f.read(64)
    if head[:4] != b"RIFF" or head[8:12] != b"WEBP":
        return None
    chunk = head[12:16]
    if chunk == b"VP8 ":
        return "lossy"
    if chunk == b"VP8L":
        return "lossless"
    if chunk == b"VP8X":
        if head[20] & 0x02:
            return "animated"
        # After the 10-byte VP8X payload come optional chunks, then the
        # picture's: read on to the first VP8 or VP8L one.
        with open(path, "rb") as f:
            f.seek(30)
            while True:
                h = f.read(8)
                if len(h) < 8:
                    return None
                tag, size = h[:4], struct.unpack("<I", h[4:])[0]
                if tag == b"VP8 ":
                    return "lossy"
                if tag == b"VP8L":
                    return "lossless"
                f.seek(size + (size & 1), 1)
    return None


def cmd_webp(a):
    ens = ensembles(a)
    listing = hd.read_tsv(a.listing)
    rng = random.Random("real-webp")
    # The study's originals are what the detectors were trained on: a
    # file among them is no test.
    used = {r["source"] for r in hd.read_tsv(os.path.join(hd.RESEARCH, "originals", "manifest.tsv"))}
    listing = [r for r in listing if r["path"] not in used]
    webp = [r for r in listing if r["ext"].lower() == ".webp"]
    rng.shuffle(webp)
    keys = ["fmt", "w", "h", "bytes", "table_q"] + [f"{t}:{m}:{k}" for t, m, _ in ens for k in ("mean", "top4", "n")]
    cols = ["what", "group", "webp_kind", "path"] + keys
    out = os.path.join(hd.results_dir(), f"real-webp-{a.out}.tsv" if a.out else "real-webp.tsv")
    rows, per = [], {}
    for r in webp:
        if sum(1 for x in rows if x["webp_kind"] == "lossy") >= a.count:
            break
        try:
            kind = webp_kind(r["path"])
        except OSError:
            continue
        if kind is None:
            continue
        g = hd.group_of(r["path"])
        s = score_file(r["path"], ens) if kind != "animated" else None
        if s is None or min(s["w"], s["h"]) < hd.WINDOW:
            continue
        per[g] = per.get(g, 0) + 1
        rows.append({"what": "webp file", "group": g, "webp_kind": kind, "path": r["path"], **s})
        if len(rows) % 50 == 0:
            print(len(rows), flush=True)
            hd.write_tsv(out, rows, cols)
    # As many PNG files from each of those artists' folders: what the
    # same people post when it is not WebP.
    png = {}
    for r in listing:
        if r["ext"].lower() == ".png":
            png.setdefault(hd.group_of(r["path"]), []).append(r)
    for g, n in sorted(per.items()):
        pool = png.get(g, [])
        rng.shuffle(pool)
        taken = 0
        for r in pool:
            if taken >= n:
                break
            s = score_file(r["path"], ens)
            if s is None or min(s["w"], s["h"]) < hd.WINDOW:
                continue
            taken += 1
            rows.append({"what": "png file", "group": g, "webp_kind": "", "path": r["path"], **s})
        print(g, n, taken, flush=True)
        hd.write_tsv(out, rows, cols)
    hd.write_tsv(out, rows, cols)


def thresholds(task, method):
    """(1 % threshold, 0.1 % threshold) of the method's mean-pooled `cv`
    scores on the made set's negatives: for the upscale task the pictures
    not upscaled, for the history task every negative, since most real
    files have a JPEG history."""
    side = "positive, every negative" if task == "history" else "positive"
    for r in hd.read_tsv(os.path.join(hd.results_dir(), f"{task}-metrics.tsv")):
        if (r["method"], r["split"], r["tested"], r["pooling"], r["side"], r["group"]) == (method, "cv", "all folds", "mean", side, "all"):
            return float(r["threshold_1pct"]), float(r["threshold_0.1pct"])
    raise KeyError((task, method))


def auc(pos, neg):
    """The share of (pos, neg) pairs with pos higher, ties half."""
    if not len(pos) or not len(neg):
        return float("nan")
    p, n = np.asarray(pos)[:, None], np.asarray(neg)[None, :]
    return float(((p > n).sum() + 0.5 * (p == n).sum()) / (len(pos) * len(neg)))


def cmd_summary(a):
    out = []

    def say(*parts):
        out.append(" ".join(str(p) for p in parts))

    tables = sorted(f for f in os.listdir(hd.results_dir()) if f.startswith("real-pairs") and f.endswith(".tsv"))
    for path in (os.path.join(hd.results_dir(), f) for f in tables):
        rows = hd.read_tsv(path)
        say(f"#### {os.path.basename(path)}")
        methods = sorted({tuple(k.split("_", 1)[1].split(":")[:2]) for k in rows[0] if k.endswith(":mean")})
        seen, pairs = set(), []
        for r in rows:
            key = (r["run"], r["first_bytes"], r["second_bytes"], r["first_w"], r["second_w"])
            if key in seen:
                continue  # the same two files under another pair number
            seen.add(key)
            pairs.append(r)
        say(f"real pairs scored: {len(rows)}, distinct: {len(pairs)}")
        one = [r for r in pairs if r["decision"] == "deleted" and r["gone"] in ("first", "second") and r["copy_score"]
               and float(r["copy_score"]) <= COPY_LIMIT]
        say(f"copies (score up to {COPY_LIMIT}) with one side deleted: {len(one)}")
        for task, m in methods:
            t1, t01 = thresholds(task, m)
            k = f"{task}:{m}:mean"
            say(f"\n== {task} {m} (mean pooling; made-set thresholds {t1} at 1 %, {t01} at 0.1 %)")
            vals = [(r, side) for r in rows for side in ("first", "second") if r[f"{side}_{k}"] != ""]
            by = {}
            for r, side in vals:
                by.setdefault(r[f"{side}_fmt"], []).append(float(r[f"{side}_{k}"]))
            for fmt, v in sorted(by.items()):
                v = np.array(v)
                say(f"  every scored picture, {fmt}: {len(v)}; over the 1 % threshold {int((v > t1).sum())}, over the 0.1 % one {int((v > t01).sum())}; median {np.median(v):.2f}")
            usable = [r for r in one if r[f"first_{k}"] != "" and r[f"second_{k}"] != ""]
            if task == "upscale":
                lg_del, lg_kept = [], []
                for r in usable:
                    pa, pb = int(r["first_w"]) * int(r["first_h"]), int(r["second_w"]) * int(r["second_h"])
                    if max(pa, pb) / min(pa, pb) < 1.15:
                        continue
                    large = "first" if pa > pb else "second"
                    small = "second" if large == "first" else "first"
                    item = (r["run"], r["n"], float(r[f"{large}_{k}"]), float(r[f"{small}_{k}"]), r[f"{large}_fmt"], r[f"{small}_fmt"],
                            round(math.sqrt(max(pa, pb) / min(pa, pb)), 2))
                    (lg_del if r["gone"] == large else lg_kept).append(item)
                say(f"  copies of different size (1.15 times the pixels or more): the user deleted the larger in {len(lg_del)}, the smaller in {len(lg_kept)}")
                say(f"  the larger's score, deleted against kept: AUC {auc([x[2] for x in lg_del], [x[2] for x in lg_kept]):.3f}")
                say(f"  the larger's score minus the smaller's, deleted against kept: AUC {auc([x[2] - x[3] for x in lg_del], [x[2] - x[3] for x in lg_kept]):.3f}")
                say(f"  larger over the 1 % threshold: {sum(x[2] > t1 for x in lg_del)} of {len(lg_del)} deleted, {sum(x[2] > t1 for x in lg_kept)} of {len(lg_kept)} kept")
                say(f"  larger over the 0.1 % threshold: {sum(x[2] > t01 for x in lg_del)} of {len(lg_del)} deleted, {sum(x[2] > t01 for x in lg_kept)} of {len(lg_kept)} kept")
                say(f"  larger scoring over the smaller: {sum(x[2] > x[3] for x in lg_del)} of {len(lg_del)} deleted, {sum(x[2] > x[3] for x in lg_kept)} of {len(lg_kept)} kept")
                for label, group in (("larger deleted", lg_del), ("larger kept", lg_kept)):
                    for x in sorted(group, key=lambda x: (x[0], int(x[1]))):
                        say(f"    {label}: {x[0]} {x[1]}  larger {x[2]:.2f} ({x[4]})  smaller {x[3]:.2f} ({x[5]})  scale {x[6]}")
            else:
                tally = {}
                for r in usable:
                    pa, pb = int(r["first_w"]) * int(r["first_h"]), int(r["second_w"]) * int(r["second_h"])
                    size = "same size" if max(pa, pb) / min(pa, pb) < 1.15 else "different size"
                    gone, kept = r["gone"], "second" if r["gone"] == "first" else "first"
                    d, kp = float(r[f"{gone}_{k}"]), float(r[f"{kept}_{k}"])
                    key = (size, f"deleted {r[f'{gone}_fmt']}, kept {r[f'{kept}_fmt']}")
                    t = tally.setdefault(key, [0, 0, 0, 0, 0, 0])
                    t[0] += 1
                    t[1] += d > kp
                    t[2] += d > t1
                    t[3] += kp > t1
                    t[4] += d > t1 and kp <= t1
                    t[5] += kp > t1 and d <= t1
                say("  copies with one side deleted: pairs; deleted scores higher; deleted over the 1 % threshold; kept over it; only the deleted over it; only the kept over it")
                for key, t in sorted(tally.items()):
                    say(f"    {key[0]}, {key[1]}: {t[0]}; {t[1]}; {t[2]}; {t[3]}; {t[4]}; {t[5]}")
                tot = np.sum(list(tally.values()), axis=0) if tally else [0] * 6
                say(f"    all: {'; '.join(str(int(x)) for x in tot)}")
    tables = sorted(f for f in os.listdir(hd.results_dir()) if f.startswith("real-webp") and f.endswith(".tsv"))
    for path in (os.path.join(hd.results_dir(), f) for f in tables):
        rows = hd.read_tsv(path)
        methods = sorted({tuple(k.split(":")[:2]) for k in rows[0] if k.endswith(":mean")})
        say(f"\n#### {os.path.basename(path)}")
        say(f"real files of the archive: {len(rows)}")
        for task, m in methods:
            t1, t01 = thresholds(task, m)
            say(f"== {task} {m} (mean pooling; made-set thresholds {t1} at 1 %, {t01} at 0.1 %)")
            groups = {}
            for r in rows:
                if r[f"{task}:{m}:mean"] != "":
                    groups.setdefault((r["what"], r["webp_kind"]), []).append((float(r[f"{task}:{m}:mean"]), r["group"]))
            for key, v in sorted(groups.items()):
                s = np.array([x[0] for x in v])
                say(f"  {key[0]} {key[1]}: {len(s)}; over the 1 % threshold {int((s > t1).sum())}, over the 0.1 % one {int((s > t01).sum())}; median {np.median(s):.2f}")
                per = {}
                for x, g in v:
                    per.setdefault(g, []).append(x)
                for g, xs in sorted(per.items(), key=lambda t: -len(t[1])):
                    xs = np.array(xs)
                    say(f"      {g}: {len(xs)}; {int((xs > t1).sum())}; {int((xs > t01).sum())}")
            lossy = [x[0] for x in groups.get(("webp file", "lossy"), [])]
            png = [x[0] for x in groups.get(("png file", ""), [])]
            say(f"  lossy WebP files against the PNG files: AUC {auc(lossy, png):.3f}")
    with open(os.path.join(hd.results_dir(), "real-summary.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print("\n".join(out))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--gpu-wait", type=int, default=30, help="minutes to wait for free GPU memory before using the CPU")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pairs")
    p.add_argument("runs", nargs="+")
    p.add_argument("--history", default="cnn-highpass")
    p.add_argument("--upscale", default="cnn-highpass")
    p.add_argument("--ai", default="", help="ai_upscale_detector.py's models: dino-mlp, hand-gbm")
    p.add_argument("--out", help="write real-pairs-<this>.tsv")
    p.add_argument("--all", action="store_true", help="also the pairs where the user did not delete just one of the two")
    p = sub.add_parser("webp")
    p.add_argument("listing")
    p.add_argument("--count", type=int, default=400)
    p.add_argument("--history", default="cnn-highpass")
    p.add_argument("--out", help="write real-webp-<this>.tsv")
    sub.add_parser("summary")
    a = ap.parse_args()
    hd.GPU_WAIT_MIN = a.gpu_wait
    {"pairs": cmd_pairs, "webp": cmd_webp, "summary": cmd_summary}[a.cmd](a)


if __name__ == "__main__":
    main()
