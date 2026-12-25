"""The lossy trace of a build's core, end to end: makes one drawn picture
in the forms below, searches the folder through the core and prints PASS
or FAIL per file against what its record and its Quality label should say.

  clean.png                the picture, never lossy: no trace, "lossless"
  clean-lossless.webp      the same pixels as a lossless WebP: no trace
  from-webp-q50.png, -q80, -q95
                           the picture saved as a lossy WebP and that
                           converted to PNG: its colours prove the save,
                           "WebP in LL"
  from-webp-q80-lossless.webp
                           the q80 WebP's pixels as a lossless WebP: proven
  crop-from-webp-q80.png, -lossless.webp
                           a part of them under one patch: proven too, by
                           its colours alone
  resized-from-webp-q50.png
                           the q50 WebP reduced to 9 tenths: other colours,
                           so no proof, whatever the detector says of it
  from-avif-q60.png        an AVIF converted to PNG (skipped where Pillow
                           writes none): no proof either
  from-jpeg-q85.png        a JPEG converted to PNG: no lossy trace (its
                           label names the JPEG save)
  lossy-q80.webp           the lossy WebP itself: not looked for (the file
                           says it is lossy)
  jpeg-q90.jpg             a JPEG: not looked for
  small-from-webp-q80.png  the q80 WebP reduced to under one patch and
                           converted to PNG: no trace (nothing to read)

Then the same search with "Find JPEG and WebP re-encodes" off (no file is
looked at), and twice with the image database (the second search reads
the records the first one stored: the same answers).

    py -3 lossy_trace_check.py <bin\\Release> <scratch dir>

The scratch folder must not exist. Exit code 1 when a line fails.
"""
import csv
import io
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "core_search.py")
WIDTH, HEIGHT = 1344, 1120
NONE, TRACE, PROVEN, UNREAD = "no trace", "a trace", "proven", "not looked for"
UNPROVEN = "not proven"  # either of the first two
PROOF = 1000000  # adLossyTrace.h, LOSSY_TRACE_PROVEN
EXPECTED = [
    ("clean.png", NONE, ("lossless",)),
    ("clean-lossless.webp", NONE, ("lossless",)),
    ("from-webp-q50.png", PROVEN, ("WebP in LL",)),
    ("from-webp-q80.png", PROVEN, ("WebP in LL",)),
    ("from-webp-q95.png", PROVEN, ("WebP in LL",)),
    ("from-webp-q80-lossless.webp", PROVEN, ("WebP in LL",)),
    ("crop-from-webp-q80.png", PROVEN, ("WebP in LL",)),
    ("crop-from-webp-q80-lossless.webp", PROVEN, ("WebP in LL",)),
    ("resized-from-webp-q50.png", UNPROVEN, ("lossless", "WebP in LL", "WebP? in LL")),
    ("from-avif-q60.png", UNPROVEN, ("lossless", "WebP in LL", "WebP? in LL")),
    ("from-jpeg-q85.png", NONE, ("q85 in LL", "q84 in LL", "q86 in LL")),
    ("lossy-q80.webp", UNREAD, ("WebP q80",)),
    ("jpeg-q90.jpg", UNREAD, ("q90",)),
    ("small-from-webp-q80.png", NONE, ("lossless",)),
]


def drawing(seed=7):
    """A painted picture: soft colour fields, shaded shapes with dark
    outlines, hatching and a little grain, so that every patch holds
    something."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
    base = np.zeros((HEIGHT, WIDTH, 3), dtype=np.float32)
    for c in range(3):
        for _ in range(5):
            fx, fy = rng.uniform(0.5, 4, 2) / np.array([WIDTH, HEIGHT])
            base[..., c] += rng.uniform(15, 40) * np.sin(2 * np.pi * (fx * xx + fy * yy) + rng.uniform(0, 6.28))
        base[..., c] += rng.uniform(110, 170)
    im = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(im)
    for _ in range(90):
        x, y = int(rng.integers(0, WIDTH)), int(rng.integers(0, HEIGHT))
        r = int(rng.integers(30, 160))
        fill = tuple(int(v) for v in rng.integers(40, 240, 3))
        box = (x - r, y - r, x + r, y + int(r * rng.uniform(0.5, 1.5)))
        if rng.random() < 0.5:
            d.ellipse(box, fill=fill, outline=(25, 20, 30), width=int(rng.integers(2, 5)))
        else:
            d.rectangle(box, fill=fill, outline=(25, 20, 30), width=int(rng.integers(2, 5)))
    for _ in range(500):
        x, y = int(rng.integers(0, WIDTH)), int(rng.integers(0, HEIGHT))
        dx, dy = (int(v) for v in rng.integers(-90, 90, 2))
        d.line((x, y, x + dx, y + dy), fill=tuple(int(v) for v in rng.integers(10, 90, 3)), width=int(rng.integers(1, 4)))
    im = im.filter(ImageFilter.GaussianBlur(0.6))
    grain = rng.normal(0, 1.5, (HEIGHT, WIDTH, 1))
    return Image.fromarray(np.clip(np.asarray(im).astype(np.float32) + grain, 0, 255).astype(np.uint8), "RGB")


def through(im, fmt, **options):
    buf = io.BytesIO()
    im.save(buf, fmt, **options)
    return buf.getvalue(), Image.open(io.BytesIO(buf.getvalue())).convert("RGB")


def make(folder):
    os.makedirs(folder)
    clean = drawing()
    clean.save(os.path.join(folder, "clean.png"))
    clean.save(os.path.join(folder, "clean-lossless.webp"), lossless=True)
    for q in (50, 80, 95):
        data, back = through(clean, "WEBP", quality=q, method=4)
        back.save(os.path.join(folder, f"from-webp-q{q}.png"))
        if q == 80:
            with open(os.path.join(folder, "lossy-q80.webp"), "wb") as f:
                f.write(data)
            back.save(os.path.join(folder, "from-webp-q80-lossless.webp"), lossless=True)
            back.resize((240, 200), Image.LANCZOS).save(os.path.join(folder, "small-from-webp-q80.png"))
            crop = back.crop((300, 300, 510, 500))
            crop.save(os.path.join(folder, "crop-from-webp-q80.png"))
            crop.save(os.path.join(folder, "crop-from-webp-q80-lossless.webp"), lossless=True)
        if q == 50:
            back.resize((WIDTH * 9 // 10, HEIGHT * 9 // 10), Image.LANCZOS).save(
                os.path.join(folder, "resized-from-webp-q50.png"))
    try:
        through(clean, "AVIF", quality=60)[1].save(os.path.join(folder, "from-avif-q60.png"))
    except (KeyError, OSError, ValueError):
        EXPECTED[:] = [e for e in EXPECTED if e[0] != "from-avif-q60.png"]
        print("SKIP  from-avif-q60.png: this Pillow writes no AVIF")
    through(clean, "JPEG", quality=85)[1].save(os.path.join(folder, "from-jpeg-q85.png"))
    clean.save(os.path.join(folder, "jpeg-q90.jpg"), quality=90)


def search(dll, user, folder, table, extra=()):
    r = subprocess.run([sys.executable, TOOL, dll, user, folder, "--threshold", "30", "--images", table, *extra],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        print(r.stdout[-2000:], r.stderr[-2000:])
        sys.exit("core_search.py failed")
    with open(table, encoding="utf-8", newline="") as f:
        return {os.path.basename(row["path"]): row for row in csv.DictReader(f, delimiter="\t")}


def state(row, want=None):
    if row is None:
        return "in no result"
    if row.get("lossy_trace", "") == "":
        return "no such field"
    v = int(row["lossy_trace"])
    got = UNREAD if v < 0 else PROVEN if v >= PROOF else TRACE if v > 0 else NONE
    return UNPROVEN if want == UNPROVEN and got in (NONE, TRACE) else got


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    dll, scratch = sys.argv[1], os.path.abspath(sys.argv[2])
    if os.path.exists(scratch):
        sys.exit(f"{scratch} exists: give a new folder")
    folder = os.path.join(scratch, "pictures")
    os.makedirs(scratch)
    make(folder)
    failed = 0

    def report(run, name, got, want, detail=""):
        nonlocal failed
        ok = got == want
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {run:12s} {name:30s} {got}{'' if ok else f', expected {want}'}{detail}")

    def user(name):
        path = os.path.join(scratch, name)
        os.makedirs(path)
        return path

    rows = search(dll, user("user-on"), folder, os.path.join(scratch, "on.tsv"))
    for name, want, labels in EXPECTED:
        row = rows.get(name)
        got = state(row, want)
        report("option on", name, got, want, f"  ({row['lossy_trace']})" if row and got in (TRACE, UNPROVEN) else "")
        if row is not None:
            label = row["quality"]
            report("option on", name + " label", label if label in labels else f"'{label}'", label if label in labels else labels[0])
    rows = search(dll, user("user-off"), folder, os.path.join(scratch, "off.tsv"), ["--no-jpeg-history"])
    for name, _, _ in EXPECTED:
        report("option off", name, state(rows.get(name)), UNREAD)
    stored = user("user-db")
    first = search(dll, stored, folder, os.path.join(scratch, "db1.tsv"), ["--use-db"])
    second = search(dll, stored, folder, os.path.join(scratch, "db2.tsv"), ["--use-db"])
    for name, want, _ in EXPECTED:
        a, b = first.get(name), second.get(name)
        same = a is not None and b is not None and a.get("lossy_trace") == b.get("lossy_trace")
        report("database", name, state(b, want) if same else f"{state(a)}, then {state(b)}", want)
    print(f"{failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
