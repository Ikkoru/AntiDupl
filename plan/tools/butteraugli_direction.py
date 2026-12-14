"""Does a pair's Butteraugli score depend on which file is the reference?

Butteraugli hides a difference where its reference has detail, so the
score of (a, b) is not the score of (b, a). For two images of one working
size the core has no reference by size. This check makes one picture and
an edited one of the same size, writes the edited one several times with
the same pixels and other bytes (a text chunk), and searches them: the
files' checksums then put the edited picture before the original in some
pairs and after it in others. PASS when every pair of the original and an
edited file has the same score, FAIL with the scores when they differ.

The aligned search looks at such a pair a second time, the two laid over
each other, and keeps the lower score. Laid over each other at one scale
the pair has no reference by size either, so the same folders are
searched with it too: PASS when no pair scores more than TOLERANCE under
its score in the plain search (laying over costs a little by itself),
FAIL when one direction alone has pulled a score down.

Each case edits another way, so that the two directions differ:

  blurred    the edited picture is the original blurred
  sharpened  the original sharpened
  faded      one detailed area of the original faded towards grey

    py -3 butteraugli_direction.py <bin\\Release> <new scratch folder>
"""
import csv
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from PIL.PngImagePlugin import PngInfo

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "core_search.py")
W, H = 640, 480
COPIES = 8
TOLERANCE = 0.05  # of the plain score


def original():
    rng = np.random.default_rng(3)
    im = Image.new("RGB", (W, H), (228, 224, 214))
    d = ImageDraw.Draw(im)
    for _ in range(60):
        x, y = int(rng.integers(0, W - 80)), int(rng.integers(0, H - 80))
        c = tuple(int(v) for v in rng.integers(30, 230, 3))
        d.ellipse([x, y, x + int(rng.integers(20, 80)), y + int(rng.integers(20, 80))], fill=c, outline=(20, 20, 20))
    for _ in range(40):
        d.line([tuple(int(v) for v in rng.integers(0, W, 2)), tuple(int(v) for v in rng.integers(0, H, 2))],
               fill=(15, 15, 15), width=2)
    return im


def edits(im):
    a = np.asarray(im).astype(np.float32)
    faded = a.copy()
    faded[180:240, 260:330] = faded[180:240, 260:330] * 0.85 + 128 * 0.15
    return {"blurred": im.filter(ImageFilter.GaussianBlur(1.2)),
            "sharpened": im.filter(ImageFilter.UnsharpMask(radius=2, percent=120, threshold=0)),
            "faded": Image.fromarray(np.clip(faded, 0, 255).astype(np.uint8))}


def search(dll, user, folder, tsv, algorithm):
    """The scores of the pairs with the original, as the two files score:
    without the explained score, which would stand in for it."""
    os.makedirs(user)
    r = subprocess.run([sys.executable, TOOL, dll, user, folder, "--algorithm", algorithm, "--butteraugli-size", "768",
                        "--threshold", "50", "--no-explain", "--paths", "--tsv", tsv], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr)
    scores = []
    for row in csv.DictReader(open(tsv, encoding="utf-8", newline=""), delimiter="\t"):
        names = {os.path.basename(row["first"]), os.path.basename(row["second"])}
        if "original.png" in names:
            scores.append(round(float(row["difference"]), 6))
    return scores


def main():
    dll, out = sys.argv[1], sys.argv[2]
    if os.path.exists(out):
        sys.exit("give a folder that doesn't exist yet")
    im = original()
    failures = 0
    for case, edited in edits(im).items():
        d = os.path.join(out, "cases", case)
        os.makedirs(d)
        im.save(os.path.join(d, "original.png"))
        for k in range(COPIES):
            info = PngInfo()
            info.add_text("copy", str(k))
            edited.save(os.path.join(d, f"edited{k}.png"), pnginfo=info)
        scores = search(dll, os.path.join(out, "users", case), d, os.path.join(out, case + ".tsv"), "4")
        distinct = sorted(set(scores))
        ok = len(scores) == COPIES and len(distinct) == 1
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {case:9} {len(scores)} pairs with the original, scores: "
              + ", ".join(f"{v:.4f} ({scores.count(v)})" for v in distinct))
        aligned = search(dll, os.path.join(out, "users-aligned", case), d, os.path.join(out, case + "-aligned.tsv"), "5")
        low = [v for v in aligned if v < min(scores, default=0) * (1 - TOLERANCE)]
        ok = len(aligned) == COPIES and not low
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {case:9} aligned search, {len(aligned)} pairs with the original, scores: "
              + ", ".join(f"{v:.4f} ({aligned.count(v)})" for v in sorted(set(aligned))))
    print("all passed" if not failures else f"{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
