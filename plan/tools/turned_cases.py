"""The turn or mirroring the core reports for a pair (T104): one picture and
its eight turned and mirrored copies, each named so that it comes first and
so that it comes second, searched with the rotated and mirrored search on.
The transform of a result must take its first image to its second one, bit
for bit. A second set does the same with a picture that is nearly the same
whichever way it is turned, at a threshold that lets every turn through:
the search meets such a pair once per turn, and keeps the best.

    py -3 turned_cases.py <bin\\Release> <new scratch folder>

Prints PASS or FAIL per pair, and exits 1 on any FAIL.
"""
import csv
import os
import subprocess
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SIDE = 256


def turned(a, transform):
    """AD_TRANSFORM_*: mirrored left to right from 4 on, then turned
    counterclockwise by a quarter per step."""
    return np.rot90(a[:, ::-1] if transform >= 4 else a, transform % 4)


def pictures():
    rng = np.random.default_rng(5)
    blocks = np.kron(rng.integers(20, 235, (8, 8, 3)), np.ones((SIDE // 8, SIDE // 8, 1))).astype(np.uint8)
    y, x = np.mgrid[0:SIDE, 0:SIDE] - (SIDE - 1) / 2
    rings = np.repeat((128 + 90 * np.cos(np.hypot(x, y) / 9))[..., None], 3, axis=2).astype(np.uint8)
    rings[20:60, 90:130] = 255 - rings[20:60, 90:130]  # what tells the turns apart
    return {"distinct": (blocks, 5), "alike": (rings, 15)}


def main():
    dll, out = sys.argv[1:3]
    if os.path.exists(out):
        sys.exit("give a folder that doesn't exist yet")
    failed = tested = 0
    for kind, (picture, threshold) in pictures().items():
        for transform in range(8):
            for order in ("copy second", "copy first"):
                case = os.path.join(out, kind, f"{transform} {order}")
                os.makedirs(os.path.join(case, "images"))
                os.makedirs(os.path.join(case, "user"))
                names = ("a.png", "b.png") if order == "copy second" else ("b.png", "a.png")
                files = dict(zip(names, (picture, turned(picture, transform))))
                for name, pixels in files.items():
                    Image.fromarray(np.ascontiguousarray(pixels)).save(os.path.join(case, "images", name))
                tsv = os.path.join(case, "pairs.tsv")
                r = subprocess.run([sys.executable, os.path.join(HERE, "core_search.py"), dll, os.path.join(case, "user"),
                                    os.path.join(case, "images"), "--algorithm", "0", "--threshold", str(threshold),
                                    "--transformed", "--tsv", tsv], capture_output=True, text=True)
                if r.returncode:
                    sys.exit(r.stderr)
                with open(tsv, encoding="utf-8", newline="") as f:
                    rows = list(csv.DictReader(f, delimiter="\t"))
                tested += 1
                ok, says = len(rows) == 1, f"{len(rows)} results"
                if ok:
                    got = int(rows[0]["transform"])
                    first, second = (files[os.path.basename(rows[0][k])] for k in ("first", "second"))
                    ok, says = np.array_equal(turned(first, got), second), f"transform {got}"
                failed += not ok
                print(f"{'PASS' if ok else 'FAIL'}  {kind:9} copy's transform {transform}, {order:11}  {says}")
    print(f"{tested} tested;", "all passed" if not failed else f"{failed} FAILED")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
