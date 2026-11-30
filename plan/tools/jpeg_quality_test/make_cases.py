"""Test files for the core's adJpegQuality (T68): JPEGs that Pillow
(libjpeg-turbo, standard tables) saves at known qualities, in 4:2:0,
4:4:4 and grayscale; one with custom tables (a flat table of 12s, whose
nearest IJG quality by sum is computed here); a PNG; a JPEG cut off
before its tables end. Writes them and cases.tsv (file, expected
quality, expected standard flag) into the folder given.

    py -3 make_cases.py <scratch folder>
    run.cmd <checkout> <scratch folder>
"""
import os
import sys
import numpy as np
from PIL import Image

D = sys.argv[1]
os.makedirs(D, exist_ok=True)
rng = np.random.default_rng(1)
im = Image.fromarray(rng.integers(0, 255, (64, 64, 3), dtype=np.uint8))
rows = []
for q in (1, 10, 25, 49, 50, 51, 75, 85, 90, 95, 98, 99, 100):
    f = f"q{q}-420.jpg"; im.save(os.path.join(D, f), quality=q, subsampling=2); rows.append((f, q, 1))
for q in (60, 92):
    f = f"q{q}-444.jpg"; im.save(os.path.join(D, f), quality=q, subsampling=0); rows.append((f, q, 1))
    f = f"q{q}-gray.jpg"; im.convert("L").save(os.path.join(D, f), quality=q); rows.append((f, q, 1))
STD = np.array([16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56,
                14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
                49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99])


def scaled(q):
    s = 5000 // q if q < 50 else 200 - 2 * q
    return np.clip((STD * s + 50) // 100, 1, 255)


flat = [12] * 64
best = min(range(1, 101), key=lambda q: (abs(int(scaled(q).sum()) - 12 * 64), q))
im.save(os.path.join(D, "custom.jpg"), qtables=[flat, flat]); rows.append(("custom.jpg", best, 0))
im.save(os.path.join(D, "image.png")); rows.append(("image.png", 0, 0))
b = open(os.path.join(D, "q75-420.jpg"), "rb").read()
open(os.path.join(D, "truncated.jpg"), "wb").write(b[:30]); rows.append(("truncated.jpg", 0, 0))
with open(os.path.join(D, "cases.tsv"), "w") as f:
    for r in rows:
        f.write("\t".join(map(str, r)) + "\n")
print(len(rows), "cases in", D)
