"""Checks what the first frame hides: of the pairs of animated files that
a first-frame comparison calls the same picture, which are different
animations (plan/09-research-audit.md). The core reads an animated GIF,
PNG or WebP by its first frame, so two animations that start alike score
as copies whatever follows.

    py -3 animation_pairs.py <labels.tsv> <out.tsv>

<labels.tsv>: pair_overlay_label.py's table; its pairs with animated=1
and a label of identical, copy-exact or copy-likely are read frame by
frame (every frame composed, transparency over white; the larger reduced
by nearest neighbour when the sizes differ by a whole factor). Verdicts:

  same-file     the two files have the same bytes
  same-frames   every frame is the same picture and lasts as long
  other-timing  the same frames with other durations or loop count
  other-frames  the frame counts differ, or a frame differs by more than
                FRAME_LEVELS anywhere: another animation
  not-compared  the two sizes are not a whole multiple of each other, so
                the frames can't be laid over each other pixel for pixel
  unreadable
"""
import csv
import hashlib
import sys

import numpy as np
from PIL import Image, ImageSequence

Image.MAX_IMAGE_PIXELS = None
FRAME_LEVELS = 8


def frames(path):
    im = Image.open(path)
    out, times = [], []
    for frame in ImageSequence.Iterator(im):
        rgba = frame.convert("RGBA")
        out.append(np.asarray(Image.alpha_composite(Image.new("RGBA", rgba.size, (255, 255, 255, 255)), rgba).convert("RGB")))
        times.append(frame.info.get("duration", 0))
    return out, times, im.info.get("loop")


def digest(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def verdict(a, b):
    if digest(a) == digest(b):
        return "same-file", ""
    try:
        fa, ta, la = frames(a)
        fb, tb, lb = frames(b)
    except Exception as e:
        return "unreadable", str(e)[:60]
    if len(fa) != len(fb):
        return "other-frames", f"{len(fa)} and {len(fb)} frames"
    worst, where = 0, 0
    for i, (x, y) in enumerate(zip(fa, fb)):
        if x.shape != y.shape:
            if x.shape[0] < y.shape[0]:
                x, y = y, x
            k = x.shape[0] // y.shape[0]
            if (y.shape[0] * k, y.shape[1] * k) != x.shape[:2]:
                return "not-compared", "sizes"
            x = x[k // 2::k, k // 2::k]
        d = int(np.abs(x.astype(np.int16) - y.astype(np.int16)).max())
        if d > worst:
            worst, where = d, i
    if worst > FRAME_LEVELS:
        return "other-frames", f"frame {where + 1} of {len(fa)} differs by {worst}"
    if ta != tb or la != lb:
        return "other-timing", f"{sum(ta)} and {sum(tb)} ms"
    return "same-frames", ""


def main():
    rows = [r for r in csv.DictReader(open(sys.argv[1], encoding="utf-8", newline=""), delimiter="\t")
            if r["animated"] == "1" and r["label"] in ("identical", "copy-exact", "copy-likely")]
    counts = {}
    with open(sys.argv[2], "w", encoding="utf-8", newline="") as f:
        f.write("id\ta\tb\tlabel\tverdict\tnote\n")
        for r in rows:
            v, note = verdict(r["a"], r["b"])
            counts[v] = counts.get(v, 0) + 1
            f.write(f"{r['id']}\t{r['a']}\t{r['b']}\t{r['label']}\t{v}\t{note}\n")
    print(len(rows), "pairs:", dict(sorted(counts.items())))


if __name__ == "__main__":
    main()
