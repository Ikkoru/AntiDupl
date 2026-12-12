"""Checks resdet as built into the core (adScaleCheck, T70's mark on the
smaller of a pair) against resdet's own program on the made set
(single_scale.py's features, three detections per axis).

Each picture is paired with a smaller copy of itself, reduced with a box
filter: a picture blown up, to the size it was blown up from; one never
resampled, to its own size over each of FACTORS. The core lays the two
over each other and asks resdet whether the larger was blown up from the
smaller's size. Per group: how often the core names the size on both axes
at the bar, how often resdet's program did, and how often they agree.
Pictures never resampled measure false hits, blown-up ones what is found.
Beside resdet: the core's JPEG grid at GRID_NAMED, and either of the two
per axis, as the scale marks name the smaller's size.

    py -3 resdet_check.py <bin\\Release> <made set> <features.tsv>
        [--per-group 300] [--bar 0.6] [--workers 8] [--seed 1]
        [--jpegqs <jpegqs64.exe> <scratch>] [--by-echo]

--jpegqs passes each JPEG through jpegQS (-q 3 -n 3) before the core sees
it; --by-echo splits the JPEG groups by whether the asked size falls on a
block echo, where the core needs a higher confidence.
"""
import argparse
import csv
import ctypes
import os
import random
import re
import subprocess
import time
from collections import defaultdict
from multiprocessing import Pool

from PIL import Image

Image.MAX_IMAGE_PIXELS = None
FACTORS = [1.25, 1.33, 1.5, 2, 3]
TOLERANCE = 0.02  # as the core's SIZE_TOLERANCE (adResdet.cpp)
ECHO_TOLERANCE = 0.005  # as the core's ECHO_TOLERANCE (adResdet.cpp)
GRID_NAMED = 5.0  # CoreLib.GridNamed


class Bitmap(ctypes.Structure):
    _fields_ = [("width", ctypes.c_uint32), ("height", ctypes.c_uint32), ("stride", ctypes.c_int32),
                ("format", ctypes.c_int32), ("data", ctypes.c_void_p)]


class Result(ctypes.Structure):
    _fields_ = [("lineDetail", ctypes.c_double), ("aligned", ctypes.c_int32),
                ("namedX", ctypes.c_float), ("namedY", ctypes.c_float),
                ("gridX", ctypes.c_float), ("gridY", ctypes.c_float),
                ("echoX", ctypes.c_int32), ("echoY", ctypes.c_int32),
                ("sourceWidth", ctypes.c_double), ("sourceHeight", ctypes.c_double)]  # as AntiDupl.h's adScaleCheckResult


_dll = None
_jpegqs = None  # (jpegqs64.exe, scratch folder) with --jpegqs


def init(bin_dir, jpegqs=None):
    global _dll, _jpegqs
    _jpegqs = jpegqs
    os.add_dll_directory(os.path.abspath(bin_dir))
    _dll = ctypes.CDLL(os.path.join(bin_dir, "AntiDupl.dll"))


def bitmap(im):
    raw = im.convert("RGBA").tobytes("raw", "BGRA")
    buf = ctypes.create_string_buffer(raw, len(raw))
    return Bitmap(im.width, im.height, im.width * 4, 1, ctypes.cast(buf, ctypes.c_void_p)), buf


def check(job):
    group, path, jpeg, small_w, small_h, cli = job
    if _jpegqs and jpeg:
        # jpegQS at the user's setting; its output is a JPEG on the same
        # block grid, so the core still holds the grid's echoes to the
        # higher bar.
        exe, scratch = _jpegqs
        out = os.path.join(scratch, os.path.basename(path))
        if not os.path.isfile(out):
            subprocess.run([exe, "-q", "3", "-n", "3", "-t", "1", "-i", "0", path, out], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        path = out
    large = Image.open(path)
    large.load()
    small = large.convert("RGB").resize((small_w, small_h), Image.BOX)
    bl, keep_l = bitmap(large)
    bs, keep_s = bitmap(small)
    r = Result()
    t = time.perf_counter()
    err = _dll.adScaleCheck(ctypes.byref(bl), ctypes.byref(bs), int(jpeg), 0, ctypes.byref(r))
    seconds = time.perf_counter() - t
    if err:
        return group, None, None, None, cli, seconds, large.width * large.height
    return group, r.namedX, r.namedY, (r.gridX, r.gridY), cli, seconds, large.width * large.height


def dets(s):
    return [(int(v), float(c)) for v, c in (t.split(":") for t in s.split(";"))] if s else []


def best(d, target):
    return max([c for v, c in d if abs(v - target) <= TOLERANCE * target], default=0.0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bin")
    ap.add_argument("set")
    ap.add_argument("features")
    ap.add_argument("--per-group", type=int, default=300)
    ap.add_argument("--bar", type=float, default=0.6)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--jpegqs", nargs=2, metavar=("EXE", "SCRATCH"),
                    help="pass each JPEG through jpegQS (-q 3 -n 3) into SCRATCH before the core sees it")
    ap.add_argument("--by-echo", action="store_true",
                    help="split the JPEG groups by whether the asked size falls on a block echo, "
                         "where the core needs a higher confidence")
    a = ap.parse_args()

    def echo(size, length):
        # As adResdet.cpp's ECHO_TOLERANCE: within 0.5 % of k/8 of the length.
        return any(abs(size - length * k / 8) <= ECHO_TOLERANCE * length for k in range(1, 8))

    lab = {r["id"]: r for r in csv.DictReader(open(os.path.join(a.set, "labels.tsv"), encoding="utf-8"), delimiter="\t")}
    pools = defaultdict(list)
    for f in csv.DictReader(open(a.features, encoding="utf-8"), delimiter="\t"):
        l = lab[f["id"]]
        end = "jpeg" if l["route"].split("; ")[-1].startswith("jpeg") else "png"
        w, h = int(f["w"]), int(f["h"])
        dx, dy = dets(f["resdet_x"]), dets(f["resdet_y"])
        path = os.path.join(a.set, l["file"])
        jpeg = f["jpeg"] == "1"
        if l["upscaled"] == "1":
            m = re.search(r"up [\d.]+ ([^;\s]+)", l["route"])
            if not m or m.group(1).startswith("ai:"):
                continue
            sw, sh = round(float(l["source_w"])), round(float(l["source_h"]))
            if a.by_echo and end == "jpeg":
                end += ", on echo" if echo(sw, w) or echo(sh, h) else ", off echo"
            pools["blown up " + end].append((path, jpeg, sw, sh, (best(dx, sw), best(dy, sh))))
        elif l["native"] == "1":
            for fac in FACTORS:
                sw, sh = round(w / fac), round(h / fac)
                g = end
                if a.by_echo and end == "jpeg":
                    g += ", on echo" if echo(sw, w) or echo(sh, h) else ", off echo"
                pools["never resampled " + g].append((path, jpeg, sw, sh, (best(dx, sw), best(dy, sh))))
    rng = random.Random(a.seed)
    jobs = []
    for g, items in sorted(pools.items()):
        for item in rng.sample(items, min(a.per_group, len(items))):
            jobs.append((g,) + item)

    n = defaultdict(int)
    core_both, cli_both, agree, failed = defaultdict(int), defaultdict(int), defaultdict(int), 0
    core_one = defaultdict(int)
    grid_both, grid_one, either_both, either_one = (defaultdict(int) for _ in range(4))
    seconds, pixels = 0.0, 0
    if a.jpegqs:
        os.makedirs(a.jpegqs[1], exist_ok=True)
    with Pool(a.workers, initializer=init, initargs=(a.bin, a.jpegqs)) as pool:
        for g, x, y, grid, cli, s, px in pool.imap_unordered(check, jobs, chunksize=4):
            if x is None:
                failed += 1
                continue
            n[g] += 1
            c = x >= a.bar and y >= a.bar
            p = cli[0] >= a.bar and cli[1] >= a.bar
            core_both[g] += c
            core_one[g] += (x >= a.bar) != (y >= a.bar)
            gx, gy = grid[0] >= GRID_NAMED, grid[1] >= GRID_NAMED
            grid_both[g] += gx and gy
            grid_one[g] += gx != gy
            ex, ey = x >= a.bar or gx, y >= a.bar or gy
            either_both[g] += ex and ey
            either_one[g] += ex != ey
            cli_both[g] += p
            agree[g] += c == p
            seconds += s
            pixels += px
    print(f"bar {a.bar}, both axes (one axis only for the core in brackets){', JPEGs through jpegQS' if a.jpegqs else ''}; "
          f"{failed} pairs the core refused")
    for g in sorted(n):
        print(f"  {g:<22} {n[g]:>5}  core {core_both[g] / n[g]:7.2%} ({core_one[g] / n[g]:6.2%})  "
              f"resdet's program {cli_both[g] / n[g]:7.2%}  same call {agree[g] / n[g]:7.2%}  "
              f"grid {grid_both[g] / n[g]:7.2%} ({grid_one[g] / n[g]:6.2%})  "
              f"either {either_both[g] / n[g]:7.2%} ({either_one[g] / n[g]:6.2%})")
    if pixels:
        print(f"adScaleCheck: {seconds / pixels * 1e6:.2f} s per million pixels of the larger, alignment included")


if __name__ == "__main__":
    main()
