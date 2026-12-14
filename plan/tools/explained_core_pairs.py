"""A pair list scored by two builds' cores, one without the explained score
and one with it: which pairs each build shows at a threshold, by the
list's label, and every pair only the build with the explanation shows.

Each pair's two files are copied to <work>\\files\\<row>\\ (a search by a
development build runs on copies, never on the files themselves) and the
folder is searched once per build with Butteraugli: the build without at
the threshold times the cap, which gives the plain scores of every pair
the other build may explain, and the build with at the threshold. Pairs
between files of different rows are scored too and left out.

    py -3 explained_core_pairs.py pairs.tsv <work folder> out.tsv
          --without <bin\\Release> --with <bin\\Release>
          [--threshold 12] [--cap 3] [--label label]

pairs.tsv   id, a, b and the label column (explained_pairs.py writes it)
out.tsv     per pair: its columns, plain (empty over the first search's
            threshold) and shown (the score the second build lists it
            with, empty when it does not)

The work folder is left in place for a second run (--reuse skips the
copying); delete it afterwards. Prints how fast the files were read, per
drive.
"""
import argparse
import csv
import os
import shutil
import subprocess
import sys
import time
from collections import defaultdict

HIGHEST = 50  # the largest threshold the core takes


def copy_pairs(rows, files):
    read = defaultdict(lambda: [0, 0.0, 0])
    missing = []
    for n, row in enumerate(rows):
        folder = os.path.join(files, f"{n:05d}")
        os.makedirs(folder)
        for side in "ab":
            src = row[side]
            if not os.path.isfile(src):
                missing.append(row["id"])
                continue
            t = time.perf_counter()
            shutil.copyfile(src, os.path.join(folder, side + os.path.splitext(src)[1]))
            d = read[os.path.splitdrive(src)[0].upper()]
            d[0] += os.path.getsize(src)
            d[1] += time.perf_counter() - t
            d[2] += 1
    for drive, (size, seconds, count) in sorted(read.items()):
        print(f"{drive} {count} files, {size / 2**20:.0f} MB in {seconds:.0f} s"
              f" ({size / 2**20 / max(seconds, 1e-9):.0f} MB/s, {seconds * 1000 / count:.0f} ms a file)")
    if missing:
        print(len(set(missing)), "pairs with a file that is gone:", " ".join(sorted(set(missing))))


def search(build, work, name, files, threshold):
    """The score of every pair of one row's two files, by the row's folder."""
    tsv = os.path.join(work, name + ".tsv")
    user = os.path.join(work, "user-" + name)
    shutil.rmtree(user, ignore_errors=True)
    tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), "core_search.py")
    t = time.perf_counter()
    done = subprocess.run(
        [sys.executable, tool, build, user, files, "--algorithm", "4", "--threshold", str(threshold),
         "--size", "128", "--any-ratio", "--max-size", "99999", "--tsv", tsv],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        sys.exit(f"the search with {build} failed:\n{done.stdout[-2000:]}\n{done.stderr[-2000:]}")
    print(f"{name}: threshold {threshold}, {time.perf_counter() - t:.0f} s")
    scores = {}
    with open(tsv, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            first, second = os.path.dirname(r["first"]), os.path.dirname(r["second"])
            if first == second:
                scores[os.path.basename(first)] = float(r["difference"])
    return scores


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pairs")
    ap.add_argument("work")
    ap.add_argument("out")
    ap.add_argument("--without", required=True)
    ap.add_argument("--with", dest="with_", required=True)
    ap.add_argument("--threshold", type=float, default=12)
    ap.add_argument("--cap", type=float, default=3)
    ap.add_argument("--label", default="label")
    ap.add_argument("--reuse", action="store_true")
    a = ap.parse_args()

    with open(a.pairs, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    files = os.path.join(a.work, "files")
    if not a.reuse:
        if os.path.exists(files):
            sys.exit(f"{files} exists: --reuse it, or name a new work folder")
        copy_pairs(rows, files)

    plain = search(a.without, a.work, "without", files, min(HIGHEST, a.threshold * a.cap))
    shown = search(a.with_, a.work, "with", files, a.threshold)

    count = defaultdict(lambda: [0, 0, 0])
    new = []
    for n, row in enumerate(rows):
        key = f"{n:05d}"
        row["plain"] = f"{plain[key]:.4f}" if key in plain else ""
        row["shown"] = f"{shown[key]:.4f}" if key in shown else ""
        c = count[row[a.label]]
        c[0] += 1
        c[1] += key in plain and plain[key] <= a.threshold
        c[2] += key in shown
        if key in shown and not (key in plain and plain[key] <= a.threshold):
            new.append(row)
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]), delimiter="\t")
        w.writeheader()
        w.writerows(rows)

    print(f"\n{'label':<12}{'pairs':>7}{'without':>9}{'with':>7}")
    for label, (pairs, without, with_) in sorted(count.items()):
        print(f"{label:<12}{pairs:>7}{without:>9}{with_:>7}")
    print(f"\n{len(new)} pairs only the build with the explanation shows:")
    for row in sorted(new, key=lambda r: (r[a.label], r["id"])):
        print(f"  {row[a.label]:<8} {row['id']:<28} plain {row['plain'] or '>cap':>8}  shown {row['shown']:>8}")


if __name__ == "__main__":
    main()
