"""Does a pair's Butteraugli score depend on which file is the reference?

Butteraugli hides a difference where its reference has detail, so the
score of (a, b) is not the score of (b, a). For two images of one working
size the core has no reference by size. This check makes one picture and
an edited one of the same size, writes the edited one several times with
the same pixels and other bytes (a text chunk), and searches them: the
files' checksums then put the edited picture before the original in some
pairs and after it in others. PASS when every pair of the original and an
edited file has the same score, FAIL with the scores when they differ.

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
        user = os.path.join(out, "users", case)
        os.makedirs(user)
        tsv = os.path.join(out, case + ".tsv")
        r = subprocess.run([sys.executable, TOOL, dll, user, d, "--algorithm", "4", "--butteraugli-size", "768",
                            "--threshold", "50", "--paths", "--tsv", tsv], capture_output=True, text=True)
        if r.returncode:
            sys.exit(r.stderr)
        scores = []
        for row in csv.DictReader(open(tsv, encoding="utf-8", newline=""), delimiter="\t"):
            names = {os.path.basename(row["first"]), os.path.basename(row["second"])}
            if "original.png" in names:
                scores.append(round(float(row["difference"]), 6))
        distinct = sorted(set(scores))
        ok = len(scores) == COPIES and len(distinct) == 1
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {case:9} {len(scores)} pairs with the original, scores: "
              + ", ".join(f"{v:.4f} ({scores.count(v)})" for v in distinct))
    print("all passed" if not failures else f"{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
