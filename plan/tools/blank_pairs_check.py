"""A picture of one colour against a drawing: makes the test pairs, one
folder per case, runs each through a build's core with Butteraugli and the
aligned Butteraugli search at a wide threshold, and prints PASS or FAIL
per case against what it should give.

  blank-pale-sketch    a white square and a pale pencil sketch on white: no
                       pair (the sketch is within the candidate threshold of
                       the blank page and scores under the wide threshold)
  blank-pale-jpeg      the same, the blank page a JPEG: no pair
  cream-pale-sketch    the same on cream paper: no pair
  two-blanks           a white PNG and a white JPEG of another size: a pair
  blank-noise-copy     a white page with noise of two levels and its JPEG:
                       a pair (both one colour)
  sketch-copy          the pale sketch and its JPEG: a pair
  blank-faint-wash     a white square and a page with a wash a few levels
                       deep, between the two limits: a pair (as close to
                       blank as a copy of a blank page can get)
  faint-wash-copy      that page and its JPEG: a pair

    py -3 blank_pairs_check.py <bin\\Release> <scratch dir>

The scratch folder must not exist. Exit code 1 when a case fails.
"""
import csv
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw

TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "core_search.py")
THRESHOLD = "50"
SIDE = 3000


def sketch(seed, paper=(255, 255, 255)):
    """Pencil lines, grey and thin, all over the page."""
    rng = np.random.default_rng(seed)
    im = Image.new("RGB", (SIDE, SIDE), paper)
    d = ImageDraw.Draw(im)
    for _ in range(140):
        x, y = (int(v) for v in rng.integers(200, SIDE - 200, 2))
        points = [(x, y)]
        for _ in range(8):
            x = int(np.clip(x + rng.integers(-350, 350), 0, SIDE - 1))
            y = int(np.clip(y + rng.integers(-350, 350), 0, SIDE - 1))
            points.append((x, y))
        grey = int(rng.integers(150, 200))
        d.line(points, fill=tuple(min(grey, p) for p in paper), width=int(rng.integers(3, 6)))
    return im


def blank(side, colour=(255, 255, 255)):
    return Image.new("RGB", (side, side), colour)


def noise(seed):
    rng = np.random.default_rng(seed)
    return Image.fromarray((255 - rng.integers(0, 3, (800, 800, 1))).astype(np.uint8).repeat(3, axis=2), "RGB")


def wash():
    """White, darkening by ten levels towards one corner."""
    ramp = np.add.outer(np.linspace(0, 5, 800), np.linspace(0, 5, 800))
    return Image.fromarray((255 - ramp).astype(np.uint8)[:, :, None].repeat(3, axis=2), "RGB")


def cases():
    pale = sketch(1)
    yield "blank-pale-sketch", False, (blank(400), "png"), (pale, "png")
    yield "blank-pale-jpeg", False, (blank(400), "jpg"), (pale, "png")
    yield "cream-pale-sketch", False, (blank(400, (250, 246, 236)), "png"), (sketch(2, (250, 246, 236)), "png")
    yield "two-blanks", True, (blank(800), "png"), (blank(640), "jpg")
    yield "blank-noise-copy", True, (noise(3), "png"), (noise(3), "jpg")
    yield "sketch-copy", True, (pale, "png"), (pale, "jpg")
    yield "blank-faint-wash", True, (blank(800), "png"), (wash(), "png")
    yield "faint-wash-copy", True, (wash(), "png"), (wash(), "jpg")


def main():
    dll, out = sys.argv[1:3]
    os.makedirs(out)
    failed = 0
    for name, pair, first, second in cases():
        folder = os.path.join(out, "cases", name)
        os.makedirs(folder)
        for side, (im, ext) in (("a", first), ("b", second)):
            im.save(os.path.join(folder, side + "." + ext), **({"quality": 90} if ext == "jpg" else {}))
        for algorithm, label in (("4", "Butteraugli"), ("5", "aligned")):
            user = os.path.join(out, "user-%s-%s" % (name, algorithm))
            os.makedirs(user)
            tsv = os.path.join(out, "%s-%s.tsv" % (name, algorithm))
            r = subprocess.run([sys.executable, TOOL, dll, user, folder, "--algorithm", algorithm, "--threshold", THRESHOLD,
                                "--any-ratio", "--min-size", "1", "--tsv", tsv], capture_output=True, text=True)
            if r.returncode:
                sys.exit(r.stderr)
            with open(tsv, encoding="utf-8") as f:
                rows = list(csv.DictReader(f, delimiter="\t"))
            got = bool(rows)
            failed += got != pair
            print("%-5s %-18s %-12s %s%s" % ("PASS" if got == pair else "FAIL", name, label,
                                              "pair %.2f" % float(rows[0]["difference"]) if got else "no pair",
                                              "" if got == pair else ", expected " + ("a pair" if pair else "no pair")))
    print("%d failed" % failed if failed else "all passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
