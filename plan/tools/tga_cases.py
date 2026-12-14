"""Does the core read a TGA file's pixels as they are?

Makes one folder per case, each with a drawing as ref.bmp and the same
pixels as a TGA file written one of the ways TGA allows: 24 and 32 bits,
plain and run-length packed, rows bottom-up and top-down, with a colour
map, in grey, in 16 bits, with the origin field set as GIMP sets it for
a top-down file, and (when ImageMagick's magick is on PATH) written by
ImageMagick. Searches them all and reads each case's pair.

  PASS  the TGA pairs with its BMP at a difference of 0 (under LIMIT)
  FAIL  it pairs at a higher difference, or is in no pair at all (not
        read, or read as another picture)

    py -3 tga_cases.py <bin\\Release> <new scratch folder>
"""
import argparse
import csv
import os
import shutil
import struct
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "core_search.py")
LIMIT = 0.001  # percent; equal pixels come out at 0 or a rounding step above
SIZE = (320, 240)


def drawing(seed):
    """Flat areas (run-length packets), a noisy band (plain packets), and
    no symmetry: other colours left and right, top and bottom, and red far
    from blue."""
    rng = np.random.default_rng(seed)
    w, h = SIZE
    im = Image.new("RGB", SIZE, (230, 60, 20))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, w // 2, h // 3], fill=(20, 80, 240))
    d.rectangle([w // 3, h // 2, w - 1, h - 1], fill=(40, 200, 90))
    for _ in range(12):
        x, y = int(rng.integers(0, w - 40)), int(rng.integers(0, h - 30))
        colour = tuple(int(v) for v in rng.integers(0, 256, 3))
        d.ellipse([x, y, x + int(rng.integers(10, 40)), y + int(rng.integers(10, 30))], fill=colour)
    a = np.asarray(im).copy()
    a[h // 3:h // 3 + 24] = rng.integers(0, 256, (24, w, 3), dtype=np.uint8)
    return Image.fromarray(a)


def header(image_type, bits, attributes, y_origin=0, colour_map=(0, 0, 0, 0)):
    map_type, map_first, map_length, map_bits = colour_map
    return struct.pack("<BBBHHBHHHHBB", 0, map_type, image_type, map_first, map_length, map_bits,
                       0, y_origin, SIZE[0], SIZE[1], bits, attributes)


def rows_bgr(im, top_down):
    a = np.asarray(im.convert("RGB"))[:, :, ::-1]
    return (a if top_down else a[::-1]).tobytes()


def five_bits(im):
    """The picture with each channel cut to five bits, and those bits
    widened back to eight the way a reader does."""
    a = np.asarray(im.convert("RGB")) >> 3
    return Image.fromarray(((a << 3) | (a >> 2)).astype(np.uint8)), a.astype(np.uint16)


def cases(folder):
    """Writes the cases; returns their names."""
    names = []
    seed = [200]

    def case(name, make):
        seed[0] += 1
        d = os.path.join(folder, name)
        os.makedirs(d)
        ref = make(drawing(seed[0]), os.path.join(d, "case.tga"))
        ref.convert("RGB").save(os.path.join(d, "ref.bmp"))
        names.append(name)

    def pillow(mode=None, **options):
        def make(im, path):
            if mode == "P":
                im = im.quantize(64)
            elif mode:
                im = im.convert(mode)
            im.save(path, **options)
            return im
        return make

    def by_hand(image_type, bits, attributes, y_origin, top_down):
        def make(im, path):
            if bits == 16:
                im, a = five_bits(im)
                words = ((a[:, :, 0] << 10) | (a[:, :, 1] << 5) | a[:, :, 2]).astype("<u2")
                data = (words if top_down else words[::-1]).tobytes()
            else:
                data = rows_bgr(im, top_down)
            with open(path, "wb") as f:
                f.write(header(image_type, bits, attributes, y_origin) + data)
            return im
        return make

    case("rgb-24", pillow())
    case("rgb-24-rle", pillow(compression="tga_rle"))
    case("rgb-24-top-down", pillow(orientation=1))
    case("rgb-24-rle-top-down", pillow(compression="tga_rle", orientation=1))
    case("rgba-32", pillow("RGBA"))
    case("rgba-32-rle", pillow("RGBA", compression="tga_rle"))
    case("colour-map", pillow("P"))
    case("colour-map-rle", pillow("P", compression="tga_rle"))
    case("grey", pillow("L"))
    case("grey-rle", pillow("L", compression="tga_rle"))
    case("rgb-16", by_hand(2, 16, 0, 0, False))

    def map_from(first):
        """A colour map whose first stored entry is entry `first`: the
        pixels hold the entry's number, the file only the entries used."""
        def make(im, path):
            im = im.quantize(64)
            palette = np.asarray(im.getpalette()[:64 * 3], dtype=np.uint8).reshape(64, 3)[:, ::-1]
            rows = (np.asarray(im) + first).astype(np.uint8)[::-1]
            with open(path, "wb") as f:
                f.write(header(1, 8, 0, colour_map=(1, first, 64, 24)) + palette.tobytes() + rows.tobytes())
            return im
        return make

    case("colour-map-from-16", map_from(16))
    # Top-down with the origin's row set to the picture's height: what
    # GIMP writes for a picture stored from its top row.
    case("rgb-24-top-down-origin", by_hand(2, 24, 0x20, SIZE[1], True))
    magick = shutil.which("magick")
    if magick:
        def by_magick(*options):
            def make(im, path):
                source = path[:-4] + ".png"
                im.save(source)
                subprocess.run([magick, source, *options, path], check=True)
                os.remove(source)
                return im
            return make
        case("magick-24", by_magick())
        case("magick-24-rle", by_magick("-compress", "RLE"))
    else:
        print("magick is not on PATH: its two cases are left out")
    return names


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dll_dir")
    ap.add_argument("out")
    args = ap.parse_args()
    if os.path.exists(args.out):
        sys.exit("give a folder that doesn't exist yet")
    folder = os.path.join(args.out, "cases")
    names = cases(folder)
    user, tsv = os.path.join(args.out, "user"), os.path.join(args.out, "pairs.tsv")
    os.makedirs(user)
    r = subprocess.run([sys.executable, TOOL, args.dll_dir, user, folder, "--threshold", "15", "--paths", "--tsv", tsv],
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    found = {}
    for row in csv.DictReader(open(tsv, encoding="utf-8", newline=""), delimiter="\t"):
        a, b = os.path.dirname(row["first"]), os.path.dirname(row["second"])
        if a == b:
            found[os.path.basename(a)] = float(row["difference"])
    failures = 0
    for name in names:
        if name not in found:
            failures += 1
            print(f"FAIL  {name:26} in no pair with its BMP")
            continue
        ok = found[name] < LIMIT
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name:26} difference {found[name]:.6f}")
    print(f"{len(names)} tested;", "all passed" if not failures else f"{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
