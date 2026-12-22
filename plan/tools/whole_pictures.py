"""Whole pictures of the size real files have, for the Restore estimate
(restorable.py): qs_gain.py's crops end at 1024 px a side, and an estimate
fitted on them alone reads a larger file too high and too surely.

    py -3 whole_pictures.py make <cases.tsv> <work folder> [--seed 1] [--least 1100] [--most 3200]
    py -3 whole_pictures.py score <work folder> <methods.tsv> --libjxl <folder with ssimulacra2.exe> [--workers 7]

cases.tsv: a name (<kind>-<number>) and a picture's path a line.

make: each picture reduced (Lanczos) to a shorter side drawn between
--least and --most, evenly over the logarithm, or kept at its own size
where that is what was drawn; one that is a JPEG itself to half its size
at most, where its own blocks are gone. Saved whole as
<case>-<percent>.png, and as six JPEGs by libjpeg-turbo (Pillow):
4:2:0 and 4:4:4, each at a low, a middle and a high quality drawn from
QUALITIES. They are named <case>-<percent>-<layout>whole-q<quality>.jpg,
so restorable.py lists them as an encoder of its own beside
jpeg_encoders.py's. The folder's todo\\ holds the JPEGs alone, for
restore_folder.py.

score: SSIMULACRA2 of each picture's plain 4:4:4 JPEGs at every quality of
qs_gain.py's curve, the scale a restored file's worth is read off, and of
the six files as they are, as rows of qs_gain.py --methods' table. The
curve's files are deleted once scored: decoded, they are thirty times the
picture. What a restorer made of the six is then added to the same table
by qs_gain.py --methods <work folder> <methods.tsv> --method fbcnn=<folder>
--partial --only-s2, and restorable.py features and fit take it from there.
"""
import argparse
import csv
import math
import os
import random
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

from PIL import Image

import qs_gain

Image.MAX_IMAGE_PIXELS = None
QUALITIES = (range(40, 70), range(70, 87), range(87, 98))
LAYOUTS = (("420", 2), ("444", 0))


def make_one(job):
    case, path, work, seed, least, most = job
    rnd = random.Random(f"{seed} {case}")
    im = Image.open(path).convert("RGB")
    short = min(im.size)
    limit = min(most, short // 2 if path.lower().endswith((".jpg", ".jpeg")) else short)
    if limit < least:
        return f"{case}: too small"
    side = math.exp(rnd.uniform(math.log(least), math.log(most)))
    percent = 100 if side >= short else max(1, round(100 * min(side, limit) / short))
    if percent < 100:
        im = im.resize((im.width * percent // 100, im.height * percent // 100), Image.Resampling.LANCZOS)
    im = im.crop((0, 0, im.width // 16 * 16, im.height // 16 * 16))
    stem = f"{case}-{percent}"
    im.save(os.path.join(work, stem + ".png"), compress_level=1)
    for layout, sub in LAYOUTS:
        for some in QUALITIES:
            q = rnd.choice(some)
            name = f"{stem}-{layout}whole-q{q}"
            im.save(os.path.join(work, name + ".jpg"), quality=q, subsampling=sub)
            shutil.copyfile(os.path.join(work, name + ".jpg"), os.path.join(work, "todo", name + ".jpg"))
    return f"{case}: {im.width}x{im.height} ({percent} %)"


def make(a):
    os.makedirs(os.path.join(a.args[1], "todo"), exist_ok=True)
    with open(a.args[0], encoding="utf-8") as f:
        cases = [line.rstrip("\n").split("\t") for line in f if line.strip()]
    with ProcessPoolExecutor(a.workers) as pool:
        for line in pool.map(make_one, [(case, path, a.args[1], a.seed, a.least, a.most) for case, path in cases]):
            print(line, flush=True)


def score(a):
    work, table = a.args
    pictures = {}
    for name in sorted(os.listdir(work)):
        m = re.fullmatch(qs_gain.METHOD_NAME, name)
        if m:
            pictures.setdefault((m[1], m[2]), []).append((m[3], int(m[4]), name))
    done = set()
    if os.path.exists(table):
        with open(table, encoding="utf-8") as f:
            done = {(r["case"], r["scale"], r["sub"], int(r["quality"])) for r in csv.DictReader(f, delimiter="\t") if r["method"] == "jpeg"}
    exe = os.path.join(a.libjxl, "ssimulacra2.exe")
    curve = sorted({*qs_gain.QUALITIES, *qs_gain.CURVE_ENDS})
    jobs = [(key, sub, q, name) for key, files in pictures.items() for sub, q, name in files + [("444", q, None) for q in curve]
            if (*key, sub, q) not in done]

    def one(job):
        (case, scale), sub, q, name = job
        original = os.path.join(work, f"{case}-{scale}.png")
        with tempfile.TemporaryDirectory(dir=a.temp, ignore_cleanup_errors=True) as folder:
            path = os.path.join(work, name) if name else os.path.join(folder, "plain.jpg")
            if not name:
                Image.open(original).save(path, quality=q, subsampling=0)
            shown = os.path.join(folder, "shown.png")
            Image.open(path).convert("RGB").save(shown, compress_level=1)
            s2 = subprocess.run([exe, original, shown], capture_output=True, text=True).stdout.split()
        return [case, scale, sub, q, "jpeg", float(s2[-1])] + ["nan"] * 6

    new = not os.path.exists(table)
    with open(table, "a", encoding="utf-8", newline="") as out, ThreadPoolExecutor(a.workers) as pool:
        if new:
            out.write("\t".join(qs_gain.METHOD_COLS) + "\n")
        for n, row in enumerate(pool.map(one, jobs), 1):
            out.write("\t".join(str(v) for v in row) + "\n")
            out.flush()
            if n % 100 == 0:
                print(n, "of", len(jobs), flush=True)
    print(len(jobs), "rows added to", table)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=("make", "score"))
    p.add_argument("args", nargs=2)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--least", type=int, default=1100)
    p.add_argument("--most", type=int, default=3200)
    p.add_argument("--libjxl")
    p.add_argument("--temp", help="where the curve's files are made, a few at a time")
    p.add_argument("--workers", type=int, default=7)
    a = p.parse_args()
    make(a) if a.command == "make" else score(a)
