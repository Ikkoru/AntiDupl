"""Writes the cases `test.cpp` checks the core's adLossyTrace against.

  PY make_cases.py <scratch folder> [--limit N] [--webp Q,Q,...] PICTURE-OR-FOLDER...

Every picture (transparency over white) is written as raw RGB, and beside
it what `history_detector.py`'s `hand-gbm` detector says of it: the
whole picture's score, the number of patches it read, the 68
statistics of the first of them, and what the detector of upscales, other
trees over the same statistics, says. With --webp each picture is also saved
as a lossy WebP at each quality and read back: copies with the history
the detector looks for. A picture under one patch is written too: the
core must give it no score.

`cases.tsv`, one line a case: name, width, height, patches (0: no
score), score, the first read patch's left and top, and the score as an
upscale.

PY is a Python with scikit-learn and Pillow (run it with -I -B).
"""
import argparse
import io
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import history_detector as hd  # noqa: E402

STILL = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
TAG = (b"Signature: 8a477f597d28d172789f06886806bc55\n"
       b"# lossy_trace_test cases: made by make_cases.py, deleted at will\n")


def first_patch(a, side):
    """(left, top) of the first patch Ensemble.picture reads."""
    ny, nx = a.shape[0] // side, a.shape[1] // side
    p = a[:ny * side, :nx * side].reshape(ny, side, nx, side, 3).transpose(0, 2, 1, 3, 4).reshape(-1, side, side, 3)
    busy = np.array([hd.busy_share(q) for q in p])
    keep = np.flatnonzero(busy >= 0.1)
    i = int(keep[0]) if len(keep) else int(np.argmax(busy))
    return (i % nx) * side, (i // nx) * side


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out")
    ap.add_argument("sources", nargs="+")
    ap.add_argument("--limit", type=int, help="at most this many pictures, evenly thinned")
    ap.add_argument("--webp", default="", help="qualities of lossy WebP copies to add")
    a = ap.parse_args()
    files = []
    for s in a.sources:
        if os.path.isdir(s):
            for root, _, names in os.walk(s):
                files += [os.path.join(root, n) for n in sorted(names) if os.path.splitext(n)[1].lower() in STILL]
        else:
            files.append(s)
    if a.limit and len(files) > a.limit:
        files = [files[i] for i in np.linspace(0, len(files) - 1, a.limit).astype(int)]
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "CACHEDIR.TAG"), "wb") as f:
        f.write(TAG)
    ens, upscales = hd.Ensemble("history", "hand-gbm"), hd.Ensemble("upscale", "hand-gbm")
    qualities = [int(q) for q in a.webp.split(",") if q]
    lines, n = [], 0
    for path in files:
        try:
            base = hd.load_rgb(path)
        except Exception as e:
            print(f"skipped {path}: {e}")
            continue
        forms = [("as-is", base)]
        for q in qualities:
            buf = io.BytesIO()
            base.save(buf, "WEBP", quality=q, method=4)
            forms.append((f"webp{q}", Image.open(io.BytesIO(buf.getvalue())).convert("RGB")))
        for form, im in forms:
            arr = np.asarray(im)
            name = f"{n:05d}-{form}"
            arr.tofile(os.path.join(a.out, name + ".rgb"))
            s = ens.picture(arr)
            if s is None:
                lines.append(f"{name}\t{arr.shape[1]}\t{arr.shape[0]}\t0\t0\t0\t0\t0")
            else:
                left, top = first_patch(arr, hd.BIG)
                hd.hand_features(arr[top:top + hd.BIG, left:left + hd.BIG]).astype("<f4").tofile(
                    os.path.join(a.out, name + ".statistics"))
                lines.append(f"{name}\t{arr.shape[1]}\t{arr.shape[0]}\t{len(s)}\t{float(s.mean())!r}\t{left}\t{top}\t{float(upscales.picture(arr).mean())!r}")
            n += 1
        if n % 50 < len(forms):
            print(n, flush=True)
    with open(os.path.join(a.out, "cases.tsv"), "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print(f"{len(lines)} cases in {a.out}")


if __name__ == "__main__":
    main()
