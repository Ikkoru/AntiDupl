"""The crop sets searched as one folder, so that the aligned search's index
works among all their pictures at once (crop_baseline.py gives it a pair
or one picture's crops at a time, where it passes the most).

Copies every file of the pair list (crop_set.py's, in <research>\\set-crops)
into <work>\\stage under a number, searches that folder once with
core_search.py and counts, per group of pairs, how many are in the result:
within the threshold and laid over each other (1), lined up over the
threshold (2, with --aligned-pairs), turned or mirrored. The groups of
pairs that must not align count the same way: any of theirs found is a
false pair. Pairs found that the list doesn't hold are counted last; most
are two crops of one picture.

Writes <work>\\<name>.tsv (core_search.py's), <name>.log and
<name>-lost.txt (the pairs not found). The stage and the user folder
<work>\\user-<name> are kept: a second run with the same name reads the
stored keypoints and scores.

    py -3 crop_whole_search.py <research> <bin\\Release> <work dir> <name> --level 3 [--threshold 12] [core_search.py options, e.g. --transformed --aligned-pairs]
"""
import argparse
import collections
import csv
import os
import shutil
import subprocess
import sys
import time

from crop_baseline import read_pairs

CORE_SEARCH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "core_search.py")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("research")
    ap.add_argument("dll")
    ap.add_argument("work")
    ap.add_argument("name")
    ap.add_argument("--level", type=int, default=3)
    ap.add_argument("--threshold", type=float, default=12)
    a, rest = ap.parse_known_args()

    pairs = read_pairs(a.research, None)
    full = lambda p: os.path.normpath(p if os.path.isabs(p) else os.path.join(a.research, p))  # noqa: E731
    files = sorted({full(p[k]) for p in pairs for k in "ab"})
    stage, listing = os.path.join(a.work, "stage"), os.path.join(a.work, "stage.tsv")
    if not os.path.exists(listing):
        os.makedirs(stage)
        with open(listing, "w", encoding="utf-8") as f:
            for i, p in enumerate(files):
                q = os.path.join(stage, f"{i:05d}{os.path.splitext(p)[1]}")
                shutil.copyfile(p, q)
                f.write(f"{os.path.normpath(q)}\t{p}\n")
    staged = {}
    with open(listing, encoding="utf-8") as f:
        for line in f:
            q, p = line.rstrip("\n").split("\t")
            staged[p.lower()] = q.lower()
    missing = [p for p in files if p.lower() not in staged]
    if missing:
        sys.exit(f"{len(missing)} files of the pair list are not in {listing}: give a new work folder")

    user = os.path.join(a.work, "user-" + a.name)
    os.makedirs(user, exist_ok=True)
    out = os.path.join(a.work, a.name + ".tsv")
    started = time.time()
    r = subprocess.run([sys.executable, CORE_SEARCH, a.dll, user, stage, "--algorithm", "5", "--size", "128", "--threshold", str(a.threshold),
                        "--any-ratio", "--min-size", "1", "--max-size", "99999", "--aligned-level", str(a.level), "--aligned-time", "0",
                        "--no-jpeg-history", "--no-tiles", "--tsv", out] + rest, capture_output=True, text=True, encoding="utf-8")
    with open(os.path.join(a.work, a.name + ".log"), "w", encoding="utf-8") as f:
        f.write(r.stdout + r.stderr)
    if r.returncode:
        sys.exit(f"core_search.py failed: {r.stderr[-800:]}")
    print(f"{len(files)} files, {time.time() - started:.0f} s")
    for line in r.stdout.splitlines():
        if "aligned level" in line:
            print(line)

    found = {}
    with open(out, encoding="utf-8") as f:
        for x in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            found[tuple(sorted((x["first"].lower(), x["second"].lower())))] = x
    counts = collections.defaultdict(collections.Counter)
    known = set()
    with open(os.path.join(a.work, a.name + "-lost.txt"), "w", encoding="utf-8") as lost:
        for p in pairs:
            key = tuple(sorted((staged[full(p["a"]).lower()], staged[full(p["b"]).lower()])))
            known.add(key)
            group = p["group"] + (" mirrored" if p["mirror"] not in ("", "0", "no") else "")
            x = found.get(key)
            counts[group]["of"] += 1
            if not x:
                lost.write(f"{p['id']}\t{group}\t{p['a']}\t{p['b']}\n")
                continue
            counts[group]["found"] += 1
            counts[group]["kind " + (x.get("aligned") or "0")] += 1
            if x["transform"] != "0":
                counts[group]["turned"] += 1
    for group in counts:
        print(f"  {group}: " + ", ".join(f"{k} {v}" for k, v in counts[group].items()))
    other = [x for key, x in found.items() if key not in known]
    print("pairs not in the list:", len(other), dict(collections.Counter("kind " + (x.get("aligned") or "0") for x in other)))


if __name__ == "__main__":
    main()
