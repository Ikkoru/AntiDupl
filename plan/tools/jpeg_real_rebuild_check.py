"""Checks jpeg_from_pixels.py on real JPEGs (T40b): files below the folders
that carry other tables than libjpeg's, and as many that carry those,
decoded by Pillow, the central part rebuilt from the pixels; files with a luma step under 2 on
average are left out. Nothing is shown: only
numbers are printed, and no file name.

    py -3 jpeg_real_rebuild_check.py <folder>... --jpegcoef <jpegcoef.exe>
        [--per-table 3] [--standard 20] [--unknown] [--workers N]

Per file: the layout and qualities read ("known" or "read": see there);
whether layout, 16 px phase and both tables came out as the file has
them, counting only the steps that some coefficient of the file uses;
and the share of the non-zero coefficients rebuilt exactly. --unknown
withholds the saved tables, so that each step has to be read.
"""
import argparse
import collections
import hashlib
import os
import sys
from multiprocessing import Pool

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "jpegcoef"))
import jpeg_from_pixels as jfp  # noqa: E402
import jpeg_tables  # noqa: E402
import jpegcoef  # noqa: E402
from jpeg_rebuild_check import nz_exact  # noqa: E402


SIDE = 1024  # of the central part that is rebuilt


def one(job):
    number, path, exe, unknown = job
    if unknown:
        jpeg_tables.load = lambda: []
    ref = jpegcoef.read_jpeg(path, exe)
    im = Image.open(path)
    if im.mode != "RGB":
        return number, "skipped", im.mode, 0, 0, 0
    side = [min(n, SIDE) for n in im.size]
    left, top = ((n - s) // 2 // 16 * 16 for n, s in zip(im.size, side))
    rgb = np.asarray(im.crop((left, top, left + side[0], top + side[1])))
    sub = ref["components"][0]["h"]
    try:
        j, (gx, gy), how, quality = jfp.rebuild(rgb)
    except ValueError as e:
        return number, "skipped", str(e), 0, 0, 0
    place = (gx % (8 * sub), gy % (8 * sub)) == (0, 0) and (how == "444") == (sub == 1)
    wrong = []
    for k, (a, b) in enumerate(((0, 0), (1, 1))):
        used = np.zeros((8, 8), bool)
        for c in (ref["components"][:1] if k == 0 else ref["components"][1:]):
            used |= (c["coefs"] != 0).reshape(-1, 8, 8).any(axis=0)
        real = ref["tables"][ref["components"][a]["table"]]
        wrong.append(int(((real != j["tables"][b]) & used).sum()))
    exact = nz_exact(ref, j, left + gx, top + gy, 1 if how == "444" else 2) if place else [0.0] * 3
    return number, f"{how} {quality[0]},{quality[1]}", "444" if sub == 1 else "420", place, wrong, exact


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--jpegcoef", required=True)
    ap.add_argument("--per-table", type=int, default=3)
    ap.add_argument("--standard", type=int, default=20)
    ap.add_argument("--unknown", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    standard = {tuple(jfp.ijg_table(jfp.STD_LUMA, q).astype(int).ravel()) for q in range(1, 101)}
    seen, per, jobs, about = set(), collections.Counter(), [], []
    for root in a.folders:
        for folder, _, names in os.walk(root):
            for name in sorted(names):
                path = os.path.join(folder, name)
                with open(path, "rb") as f:
                    data = f.read()
                digest = hashlib.sha1(data).digest()
                h = jpeg_tables.header(data) if digest not in seen else None
                seen.add(digest)
                # Steps of 1 and 2 throughout lost nothing to restore.
                if h is None or h[2] not in ("11", "22") or sum(h[0]) < 128:
                    continue
                own = h[0] not in standard
                key = h[:2] if own else "standard"
                if per[key] >= (a.per_table if own else a.standard):
                    continue
                per[key] += 1
                about.append(("other" if own else "standard", sum(h[0]), sum(h[1])))
                jobs.append((len(jobs), path, os.path.abspath(a.jpegcoef), a.unknown))
    right = collections.Counter()
    with Pool(a.workers) as pool:
        for number, read, layout, place, wrong, exact in pool.imap(one, jobs):
            kind, luma, chroma = about[number]
            if read == "skipped":
                right[kind, "skipped"] += 1
                continue
            ok = bool(place) and wrong == [0, 0]
            right[kind, "right" if ok else "wrong"] += 1
            print(f"{kind:8} sums {luma:5} {chroma:5}  {layout} read as {read:18} place {'right' if place else 'WRONG'}  "
                  f"steps wrong {wrong[0]:2} {wrong[1]:2}  exact {exact[0]:6.2f} {exact[1]:6.2f} {exact[2]:6.2f}", flush=True)
    for k, v in sorted(right.items()):
        print(*k, v)


if __name__ == "__main__":
    main()
