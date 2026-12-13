"""The aligned search (algorithm 5) on the crop sets' pairs (crop_set.py)
at each keypoint level: the score the core gives each pair, for
crop_report.py to set beside the other methods'.

    py -3 crop_baseline.py <research folder> <dll dir> <scratch folder>
                           [--levels 1,2,3,4] [--groups G,...] [--workers N]
                           [--by-source] [--transformed]

Each pair's two files are copied to a folder of their own under
<scratch>\\L<level>\\ and searched by core_search.py with a fresh user folder
(algorithm 5, threshold 50, Butteraugli at 768 px, any aspect ratio, sides
from 1 to 99,999 px); the copies go once the pair is written. With
--by-source a folder holds a picture a and every b paired with it, one
search for all of them: far fewer searches, and the crops of one picture
are then candidates for each other too. --transformed also searches rotated
and mirrored copies and writes to baseline-L<level>~t.tsv.

Output, appended and resumed by pair id: <research>\\results\\crop-matchers\\
baseline-L<level>.tsv with the pair's score (empty when the search doesn't
report it under 50), the transform's number, the seconds its folder's
search took, process start included, and the files in that folder.
"""
import argparse
import csv
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

COLUMNS = ["id", "group", "kind", "share", "variant", "mirror", "score", "transform", "seconds", "files"]
HERE = os.path.dirname(os.path.abspath(__file__))


def read_pairs(research, groups):
    root = os.path.join(research, "set-crops")
    files = [os.path.join(root, d, "pairs.tsv") for d in sorted(os.listdir(root)) if os.path.exists(os.path.join(root, d, "pairs.tsv"))]
    files.append(os.path.join(root, "real-pairs.tsv"))
    rows = []
    for path in files:
        if os.path.exists(path):
            with open(path, encoding="utf-8", newline="") as f:
                rows += [r for r in csv.DictReader(f, delimiter="\t") if not groups or r["group"] in groups]
    return rows


def remove(folder):
    """Deletes a work folder; a file another program still holds open (a
    virus scan of the new copies) is tried again, then left in the scratch."""
    for _ in range(5):
        shutil.rmtree(folder, ignore_errors=True)
        if not os.path.exists(folder):
            return
        time.sleep(1)


def search(research, dll, scratch, level, transformed, name, pairs):
    """Searches one folder holding the pairs' files and returns a row per pair."""
    work = os.path.join(scratch, f"L{level}", name)
    images, user = os.path.join(work, "images"), os.path.join(work, "user")
    remove(work)
    if os.path.exists(work):
        work += f"-{os.getpid()}-{time.time_ns()}"
        images, user = os.path.join(work, "images"), os.path.join(work, "user")
    os.makedirs(images)
    os.makedirs(user)
    names = {}
    for pair in pairs:
        for side in ("a", "b"):
            if pair[side] not in names:
                names[pair[side]] = f"{side}{len(names)}{os.path.splitext(pair[side])[1]}"
                shutil.copyfile(os.path.join(research, pair[side]), os.path.join(images, names[pair[side]]))
    tsv = os.path.join(work, "pairs.tsv")
    cmd = [sys.executable, os.path.join(HERE, "core_search.py"), dll, user, images, "--algorithm", "5", "--threshold", "50",
           "--butteraugli-size", "768", "--any-ratio", "--min-size", "1", "--max-size", "99999", "--aligned-level", str(level),
           "--tsv", tsv]
    if transformed:
        cmd.append("--transformed")
    t = time.perf_counter()
    run = subprocess.run(cmd, capture_output=True, text=True, env=dict(os.environ, TEMP=scratch, TMP=scratch))
    seconds = time.perf_counter() - t
    if run.returncode != 0 or not os.path.exists(tsv):
        raise RuntimeError(f"{name}: core_search failed: {run.stderr[-400:] or run.stdout[-400:]}")
    found = {}
    with open(tsv, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            key = frozenset((os.path.basename(r["first"]), os.path.basename(r["second"])))
            if key not in found or float(r["difference"]) < float(found[key]["difference"]):
                found[key] = r
    rows = []
    for pair in pairs:
        row = dict(id=pair["id"], group=pair["group"], kind=pair["kind"], share=pair["share"], variant=pair["variant"],
                   mirror=pair["mirror"], seconds=f"{seconds:.2f}", files=len(names))
        best = found.get(frozenset((names[pair["a"]], names[pair["b"]])))
        if best:
            row.update(score=f"{float(best['difference']):.4f}", transform=best["transform"])
        rows.append(row)
    remove(work)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("research")
    ap.add_argument("dll")
    ap.add_argument("scratch")
    ap.add_argument("--levels", default="1,2,3,4")
    ap.add_argument("--groups")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--by-source", action="store_true")
    ap.add_argument("--transformed", action="store_true")
    a = ap.parse_args()
    research, scratch = os.path.abspath(a.research), os.path.abspath(a.scratch)
    out_dir = os.path.join(research, "results", "crop-matchers")
    os.makedirs(out_dir, exist_ok=True)
    pairs = read_pairs(research, a.groups.split(",") if a.groups else None)
    for level in (int(x) for x in a.levels.split(",")):
        out_path = os.path.join(out_dir, f"baseline-L{level}{'~t' if a.transformed else ''}.tsv")
        done = set()
        if os.path.exists(out_path):
            with open(out_path, encoding="utf-8", newline="") as f:
                done = {r["id"] for r in csv.DictReader(f, delimiter="\t")}
        units = {}
        for p in pairs:
            if p["id"] not in done:
                units.setdefault(p["a"] if a.by_source else p["id"], []).append(p)
        jobs = [(f"{'s' if a.by_source else 'p'}{i:04}", ps) for i, ps in enumerate(units.values())]
        new_file = not os.path.exists(out_path)
        with open(out_path, "a", encoding="utf-8", newline="") as f, ThreadPoolExecutor(a.workers) as pool:
            w = csv.DictWriter(f, COLUMNS, delimiter="\t", lineterminator="\n", restval="")
            if new_file:
                w.writeheader()
            for i, rows in enumerate(pool.map(lambda j: search(research, a.dll, scratch, level, a.transformed, *j), jobs)):
                w.writerows(rows)
                f.flush()
                if i % 50 == 0:
                    print(f"level {level}: {i} of {len(jobs)} folders", flush=True)
        print(f"level {level}: done, {out_path}", flush=True)


if __name__ == "__main__":
    main()
