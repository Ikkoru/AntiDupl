"""Make a pair of animated GIFs for ui_animation_sync_check.ps1.

The two files show the same animation, one small and one large: each frame
is a square of a solid colour, one colour per frame, inside grey noise
that is new in every frame, so that the large file is slow to read and to
decode. The check tells which frame each panel shows by the square's
colour; after len(COLOURS) frames the colours repeat. The palette is fixed
and written with the frames, so the colours come out of the file exactly
as given here (COLOURS, in frame order).

    py -3 make_animation_pair.py <folder> [--small 256] [--large 1400]
        [--frames 12] [--delay 100] [--block 8]

--block is the noise's cell in the small file, in pixels; the large file's
cells are as much larger as the picture, so both show the same picture.
"""
import argparse
import os
import random

from PIL import Image

COLOURS = [
    (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (255, 0, 255), (0, 255, 255),
    (255, 128, 0), (128, 0, 255), (0, 255, 128), (255, 0, 128), (128, 255, 0), (0, 128, 255),
]
GREYS = 16  # palette entries 0..GREYS-1 are the noise's greys


def palette():
    entries = []
    for g in range(GREYS):
        v = 40 + g * 10
        entries += [v, v, v]
    for c in COLOURS:
        entries += list(c)
    return entries + [0] * (768 - len(entries))


def frame(size, cells, colour_index, rng_seed):
    """One frame: noise of cells x cells, the middle half a solid colour."""
    rng = random.Random(rng_seed)
    small = Image.new("P", (cells, cells))
    small.putdata([rng.randrange(GREYS) for _ in range(cells * cells)])
    image = small.resize((size, size), Image.NEAREST)
    q = size // 4
    image.paste(GREYS + colour_index % len(COLOURS), (q, q, size - q, size - q))
    image.putpalette(palette())
    return image


def save(path, size, cells, count, delay):
    frames = [frame(size, cells, i, 1000 + i) for i in range(count)]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=delay,
                   loop=0, optimize=False, disposal=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--small", type=int, default=256)
    ap.add_argument("--large", type=int, default=1400)
    ap.add_argument("--frames", type=int, default=12)
    ap.add_argument("--delay", type=int, default=100, help="ms per frame")
    ap.add_argument("--block", type=int, default=8)
    a = ap.parse_args()
    os.makedirs(a.folder, exist_ok=True)
    cells = a.small // a.block
    save(os.path.join(a.folder, "small.gif"), a.small, cells, a.frames, a.delay)
    save(os.path.join(a.folder, "large.gif"), a.large, cells, a.frames, a.delay)
    for name in ("small.gif", "large.gif"):
        p = os.path.join(a.folder, name)
        print(f"{p}: {os.path.getsize(p)} bytes")


if __name__ == "__main__":
    main()
