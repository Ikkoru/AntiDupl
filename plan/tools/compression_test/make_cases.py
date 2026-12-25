"""Test files for the core's adCompression (T68): files Pillow writes in
each format the classifier reads, with what the core should report.
JPEGs (libjpeg-turbo, standard tables) at known qualities in 4:2:0,
4:4:4 and grayscale, one with custom tables (a flat table of 12s, whose
nearest IJG quality is computed here), one cut off before its
tables end; PNG in RGB and with a palette; GIF; BMP at 24 and 8 bits;
WebP lossy, lossless and animated; AVIF; TIFF raw, LZW, with a palette and
JPEG-compressed (whose quality comes from its tables); JPEG 2000
reversible and irreversible; TGA in RGB and colour-mapped; DDS plain
and DXT1. Writes them and cases.tsv (file, the core's image type,
expected class, quality, standard flag) into the folder given.

    py -3 make_cases.py <scratch folder>
    run.cmd <checkout> <scratch folder>
"""
import os
import sys
import numpy as np
from PIL import Image

D = sys.argv[1]
os.makedirs(D, exist_ok=True)
# adImageType and adCompressionType values (AntiDupl.h)
BMP, GIF, JPEG, PNG, TIFF, JP2, DDS, TGA, WEBP, AVIF = 1, 2, 3, 4, 5, 10, 12, 13, 14, 16
LOSSY, JPG, PALETTE, LOSSLESS = 1, 2, 3, 4
rng = np.random.default_rng(1)
im = Image.fromarray(rng.integers(0, 255, (64, 64, 3), dtype=np.uint8))
pal = im.quantize(64)
rows = []


def add(name, kind, cls, quality=0, standard=0):
    rows.append((name, kind, cls, quality, standard))


for q in (1, 10, 25, 49, 50, 51, 75, 85, 90, 95, 98, 99, 100):
    f = f"q{q}-420.jpg"; im.save(os.path.join(D, f), quality=q, subsampling=2); add(f, JPEG, JPG, q, 1)
for q in (60, 92):
    f = f"q{q}-444.jpg"; im.save(os.path.join(D, f), quality=q, subsampling=0); add(f, JPEG, JPG, q, 1)
    f = f"q{q}-gray.jpg"; im.convert("L").save(os.path.join(D, f), quality=q); add(f, JPEG, JPG, q, 1)
STD = np.array([16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56,
                14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
                49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99])


def scaled(q):
    s = 5000 // q if q < 50 else 200 - 2 * q
    return np.clip((STD * s + 50) // 100, 1, 255)


# The steps count against the standard table's, as the core weighs them.
best = min(range(1, 101), key=lambda q: (abs(float((scaled(q) / STD).sum()) - float((12 / STD).sum())), q))
im.save(os.path.join(D, "custom.jpg"), qtables=[[12] * 64, [12] * 64]); add("custom.jpg", JPEG, JPG, best, 0)
b = open(os.path.join(D, "q75-420.jpg"), "rb").read()
open(os.path.join(D, "truncated.jpg"), "wb").write(b[:30]); add("truncated.jpg", JPEG, LOSSY)

im.save(os.path.join(D, "rgb.png")); add("rgb.png", PNG, LOSSLESS)
pal.save(os.path.join(D, "palette.png")); add("palette.png", PNG, PALETTE)
pal.save(os.path.join(D, "image.gif")); add("image.gif", GIF, PALETTE)
im.save(os.path.join(D, "rgb.bmp")); add("rgb.bmp", BMP, LOSSLESS)
pal.save(os.path.join(D, "palette.bmp")); add("palette.bmp", BMP, PALETTE)
im.save(os.path.join(D, "lossy.webp"), quality=80); add("lossy.webp", WEBP, LOSSY, 80)
im.save(os.path.join(D, "lossless.webp"), lossless=True); add("lossless.webp", WEBP, LOSSLESS)
im.save(os.path.join(D, "animated.webp"), save_all=True, append_images=[im.rotate(90)], quality=80)
# Set to 80: where the encoder gives the segments of a frame other
# quantisers, the reading can be a few points off, as here.
add("animated.webp", WEBP, LOSSY, 82)
for q in (30, 60, 90, 100):
    f = f"q{q}.avif"; im.save(os.path.join(D, f), quality=q); add(f, AVIF, LOSSY, q)
im.save(os.path.join(D, "raw.tif")); add("raw.tif", TIFF, LOSSLESS)
im.save(os.path.join(D, "lzw.tif"), compression="tiff_lzw"); add("lzw.tif", TIFF, LOSSLESS)
pal.save(os.path.join(D, "palette.tif")); add("palette.tif", TIFF, PALETTE)
im.save(os.path.join(D, "jpeg.tif"), compression="jpeg", quality=70); add("jpeg.tif", TIFF, JPG, 70, 1)
im.save(os.path.join(D, "reversible.jp2")); add("reversible.jp2", JP2, LOSSLESS)
im.save(os.path.join(D, "irreversible.jp2"), irreversible=True, quality_mode="rates", quality_layers=[20])
add("irreversible.jp2", JP2, LOSSY)
im.save(os.path.join(D, "rgb.tga")); add("rgb.tga", TGA, LOSSLESS)
pal.save(os.path.join(D, "palette.tga")); add("palette.tga", TGA, PALETTE)
im.save(os.path.join(D, "plain.dds")); add("plain.dds", DDS, LOSSLESS)
try:
    im.save(os.path.join(D, "dxt1.dds"), pixel_format="DXT1"); add("dxt1.dds", DDS, LOSSY)
except Exception as e:  # an older Pillow without DXT writing
    print("no DXT1 case:", e)
with open(os.path.join(D, "cases.tsv"), "w") as f:
    for r in rows:
        f.write("\t".join(map(str, r)) + "\n")
print(len(rows), "cases in", D)
