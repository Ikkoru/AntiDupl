"""Does the core read a JPEG's chroma layout, and does a record of an older
database get it without the image being decoded again?

Makes one picture as JPEGs of every layout Pillow writes (4:4:4, 4:2:2,
4:2:0), as a JPEG of one component, as a progressive 4:2:0 JPEG and as a
PNG, searches them with a build and compares the chroma column of
core_search's image table with what was written. PASS/FAIL per file.

With --old <bin\\Release of a build whose database has no chroma field>,
that build searches the folder first into the same user folder, so the
build under test starts from its database: the layouts must be the same,
and a JPEG whose pixels were swapped behind the database's back (same
size, same time) must keep its old score, which shows the header was read
and the image not decoded again.

    py -3 chroma_cases.py <bin\\Release> <new scratch folder> [--old <bin\\Release>]
"""
import argparse
import csv
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "core_search.py")
W, H = 480, 360
# File, Pillow's save arguments, the layout the core should name.
FILES = [("a444.jpg", dict(quality=90, subsampling=0), "4:4:4"),
         ("b422.jpg", dict(quality=90, subsampling=1), "4:2:2"),
         ("c420.jpg", dict(quality=90, subsampling=2), "4:2:0"),
         ("d420-progressive.jpg", dict(quality=85, subsampling=2, progressive=True), "4:2:0"),
         ("e-grey.jpg", dict(quality=90), ""),
         ("f.png", dict(), "")]


def picture(seed):
    rng = np.random.default_rng(seed)
    im = Image.new("RGB", (W, H), (236, 230, 220))
    d = ImageDraw.Draw(im)
    for _ in range(50):
        x, y = int(rng.integers(0, W - 60)), int(rng.integers(0, H - 60))
        c = tuple(int(v) for v in rng.integers(20, 240, 3))
        d.rectangle([x, y, x + int(rng.integers(15, 60)), y + int(rng.integers(15, 60))], fill=c, outline=(10, 10, 10))
    return im


def search(dll, user, folder, images, tsv):
    r = subprocess.run([sys.executable, TOOL, dll, user, folder, "--algorithm", "1", "--threshold", "50",
                        "--use-db", "--paths", "--tsv", tsv, "--images", images], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    rows = {os.path.basename(row["path"]): row for row in
            csv.DictReader(open(images, encoding="utf-8", newline=""), delimiter="\t")}
    pairs = {frozenset((os.path.basename(row["first"]), os.path.basename(row["second"]))): float(row["difference"])
             for row in csv.DictReader(open(tsv, encoding="utf-8", newline=""), delimiter="\t")}
    return rows, pairs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dll")
    ap.add_argument("out")
    ap.add_argument("--old")
    a = ap.parse_args()
    if os.path.exists(a.out):
        sys.exit("give a folder that doesn't exist yet")
    folder, user = os.path.join(a.out, "img"), os.path.join(a.out, "user")
    os.makedirs(folder)
    os.makedirs(user)
    im = picture(5)
    for name, args, _ in FILES:
        (im.convert("L") if "grey" in name else im).save(os.path.join(folder, name), **args)

    failures = 0
    stale = None
    if a.old:
        _, before = search(a.old, user, folder, os.path.join(a.out, "old-images.tsv"), os.path.join(a.out, "old.tsv"))
        stale = before.get(frozenset(("a444.jpg", "c420.jpg")))
        # Other pixels in the same file, size and time: a build that
        # decodes c420.jpg again scores the pair anew.
        path = os.path.join(folder, "c420.jpg")
        size, stat = os.path.getsize(path), os.stat(path)
        for quality in range(95, 20, -1):
            picture(6).save(path, quality=quality, subsampling=2)
            if os.path.getsize(path) <= size:
                break
        with open(path, "ab") as f:
            f.write(b"\0" * (size - os.path.getsize(path)))
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    rows, pairs = search(a.dll, user, folder, os.path.join(a.out, "images.tsv"), os.path.join(a.out, "new.tsv"))
    for name, _, expected in FILES:
        got = rows[name].get("chroma") if name in rows else None
        ok = got == expected
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name:22} chroma {got!r}, expected {expected!r}")
    if a.old:
        now = pairs.get(frozenset(("a444.jpg", "c420.jpg")))
        ok = stale is not None and now is not None and abs(now - stale) < 1e-6
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  the older database's record is kept: a444.jpg | c420.jpg scored {stale} "
              f"before c420.jpg's pixels were swapped, {now} after")
    print("all passed" if not failures else f"{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
