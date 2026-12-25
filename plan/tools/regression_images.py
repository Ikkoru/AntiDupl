"""Makes the images of the regression tests' cases (branch
feat/regression-tests, src/AntiDupl.NET.Regression.Tests/Cases): drawn
pictures, so that they can be published and stay small. The branch holds
the images themselves, and its README says nothing of this script, which
upstream does not have. Each case's case.txt is written by hand and left
as it is. A run writes every image anew; lossy ones can differ by the
encoder's version, and case.txt's ranges are then to be looked at again.

    py -3 regression_images.py <Cases folder> --libjxl <folder of cjxl.exe> [case ...]
"""
import argparse
import os
import shutil
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageDraw


def drawing(seed, size, shapes=26, transparent=False):
    """Shapes, lines and shading, drawn four times as large and reduced."""
    rng = np.random.default_rng(seed)
    w, h = size[0] * 4, size[1] * 4
    paper = tuple(int(v) for v in rng.integers(200, 245, 3))
    im = Image.new("RGBA", (w, h), paper + (0 if transparent else 255,))
    d = ImageDraw.Draw(im)
    unit = min(w, h)
    for _ in range(shapes):
        x, y = rng.uniform(-0.05, 0.9) * w, rng.uniform(-0.05, 0.9) * h
        a, b = rng.uniform(0.06, 0.28, 2) * unit
        fill = tuple(int(v) for v in rng.integers(30, 235, 3)) + (255,)
        kind = rng.integers(0, 3)
        if kind == 0:
            d.ellipse([x, y, x + a, y + b], fill=fill, outline=(25, 25, 30, 255), width=unit // 160)
        elif kind == 1:
            d.rectangle([x, y, x + a, y + b], fill=fill, outline=(25, 25, 30, 255), width=unit // 160)
        else:
            d.polygon([(x, y + b), (x + a / 2, y), (x + a, y + b)], fill=fill, outline=(25, 25, 30, 255))
    for _ in range(shapes // 2):
        p = [(rng.uniform(0, w), rng.uniform(0, h)) for _ in range(2)]
        d.line(p, fill=(25, 25, 30, 255), width=int(rng.uniform(0.003, 0.009) * unit))
    im = im.resize(size, Image.LANCZOS)
    a = np.asarray(im).astype(np.float32)
    yy, xx = np.mgrid[0:size[1], 0:size[0]].astype(np.float32)
    a[..., :3] *= (0.9 + 0.1 * np.sin(xx / size[0] * 7) * np.cos(yy / size[1] * 5))[..., None]
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA")
    return im if transparent else im.convert("RGB")


def cjxl(libjxl, im, path, *options):
    with tempfile.TemporaryDirectory() as tmp:
        source = os.path.join(tmp, "a.png")
        im.save(source)
        subprocess.run([os.path.join(libjxl, "cjxl.exe"), source, path, *options], check=True, capture_output=True)


def recompressed_copies(out, libjxl):
    im = drawing(1, (320, 240))
    im.save(out("picture.png"))
    im.save(out("q90.jpg"), quality=90)
    im.save(out("q50.jpg"), quality=50)
    im.save(out("q75.webp"), quality=75)
    im.save(out("q60.avif"), quality=60)
    cjxl(libjxl, im, out("d2.jxl"), "-d", "2")


def resized_copies(out, libjxl):
    im = drawing(2, (800, 600))
    im.save(out("800x600.jpg"), quality=90)
    im.resize((400, 300), Image.LANCZOS).save(out("400x300.jpg"), quality=90)
    im.resize((267, 200), Image.BICUBIC).save(out("267x200.png"))
    im.resize((400, 300), Image.LANCZOS).resize((1000, 750), Image.BICUBIC).save(out("blown-up-1000x750.jpg"), quality=85)


def converted_copies(out, libjxl):
    im = drawing(3, (160, 120))
    im.save(out("picture.png"))
    shutil.copyfile(out("picture.png"), out("same-file.png"))
    im.save(out("picture.bmp"))
    im.save(out("picture.tga"))
    im.save(out("picture.tif"), compression="tiff_lzw")
    im.save(out("picture.webp"), lossless=True)
    im.save(out("picture.jp2"), irreversible=False)
    cjxl(libjxl, im, out("picture.jxl"), "-d", "0")


def turned(im, transform):
    """AD_TRANSFORM_*: mirrored left to right from 4 on, then turned
    counterclockwise by a quarter per step."""
    a = np.asarray(im)
    return Image.fromarray(np.ascontiguousarray(np.rot90(a[:, ::-1] if transform >= 4 else a, transform % 4)))


def turned_copies(out, libjxl):
    im = drawing(4, (240, 180))
    im.save(out("picture.png"))
    for transform, name in ((1, "turned-90"), (2, "turned-180"), (3, "turned-270")):
        turned(im, transform).save(out(name + ".jpg"), quality=90)


def mirrored_copies(out, libjxl):
    im = drawing(4, (240, 180))
    im.save(out("picture.png"))
    turned(im, 4).save(out("mirrored.jpg"), quality=90)
    turned(im, 6).save(out("mirrored-180.jpg"), quality=90)


def mirrored_quarter_turns(out, libjxl):
    im = drawing(4, (240, 180))
    im.save(out("picture.png"))
    # Before and after picture.png, so that the pair is held both ways.
    turned(im, 5).save(out("mirrored-90.jpg"), quality=90)
    turned(im, 5).save(out("z-mirrored-90.jpg"), quality=90)
    turned(im, 7).save(out("mirrored-270.jpg"), quality=90)


def different_pictures(out, libjxl):
    for i in range(5):
        drawing(10 + i, (320, 240)).save(out(f"picture-{i + 1}.jpg"), quality=85)


def edited_pictures(out, libjxl):
    im = drawing(5, (480, 360))
    im.save(out("picture.png"))
    im.save(out("copy.jpg"), quality=85)
    d = im.copy()
    ImageDraw.Draw(d).ellipse([330, 60, 372, 102], fill=(200, 40, 50), outline=(25, 25, 30), width=2)
    d.save(out("shape-added.png"))
    a = np.asarray(im).copy()
    a[200:290, 60:190] = a[200:290, 60:190][..., [2, 0, 1]]
    Image.fromarray(a).save(out("part-recoloured.png"))


def transparent_copies(out, libjxl):
    im = drawing(6, (240, 180), shapes=9, transparent=True)
    a = np.asarray(im).copy()
    for name, colour in (("white-underneath.png", 255), ("black-underneath.png", 0)):
        b = a.copy()
        b[b[..., 3] == 0, :3] = colour
        Image.fromarray(b, "RGBA").save(out(name))
    for name, colour in (("on-white.jpg", (255, 255, 255)), ("on-black.jpg", (0, 0, 0))):
        flat = Image.new("RGBA", im.size, colour + (255,))
        flat.alpha_composite(Image.fromarray(a, "RGBA"))
        flat.convert("RGB").save(out(name), quality=90)
    Image.new("RGB", im.size, (255, 255, 255)).save(out("plain-white.png"))


def cropped_copies(out, libjxl):
    im = drawing(7, (800, 600), shapes=60)
    im.save(out("picture.jpg"), quality=88)
    im.crop((130, 90, 640, 480)).save(out("cropped.jpg"), quality=88)
    wide = Image.new("RGB", (900, 900), (255, 255, 255))
    wide.paste(im, (50, 150))
    wide.save(out("on-a-new-canvas.jpg"), quality=88)
    drawing(8, (800, 600), shapes=60).save(out("another-picture.jpg"), quality=88)


FRAMES = 6


def frames(motion, size=(160, 120)):
    base = drawing(9, size, shapes=8)
    out = []
    for i in range(FRAMES):
        f = base.copy()
        t = i / (FRAMES - 1)
        # The first and the last frame are the same whichever the motion.
        y = size[1] * (0.45 + (0.3 * np.sin(np.pi * t) if motion else 0))
        x = size[0] * (0.05 + 0.7 * t)
        ImageDraw.Draw(f).ellipse([x, y, x + 24, y + 24], fill=(210, 50, 40), outline=(20, 20, 20))
        out.append(f)
    return out


def animated_gif(out, libjxl):
    palette = frames(0)[0].quantize(64)

    def save(name, fr, duration=100, **kw):
        fr = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in fr]
        fr[0].save(out(name), save_all=True, append_images=fr[1:], duration=duration, **{"loop": 0, "disposal": 1, **kw})
        return fr
    fr = save("animation.gif", frames(0))
    save("reencoded.gif", frames(0), disposal=2, optimize=False)
    save("other-frames.gif", frames(1))
    save("other-timing.gif", frames(0), duration=250)
    save("other-loop.gif", frames(0), loop=1)
    fr[0].convert("RGB").save(out("still.png"))


def animated_png(out, libjxl):
    for name, motion in (("animation.png", 0), ("other-frames.png", 1)):
        fr = frames(motion)
        fr[0].save(out(name), save_all=True, append_images=fr[1:], duration=100, loop=0)
    frames(0)[0].save(out("still.png"))


def animated_avif(out, libjxl):
    for name, motion in (("animation.avif", 0), ("other-frames.avif", 1)):
        fr = frames(motion)
        fr[0].save(out(name), save_all=True, append_images=fr[1:], duration=100, quality=70)
    im = Image.open(out("animation.avif"))
    im.seek(0)
    im.convert("RGB").save(out("still.png"))


def animated_jxl(out, libjxl):
    def save(name, motion, effort):
        fr = frames(motion)
        with tempfile.TemporaryDirectory() as tmp:
            source = os.path.join(tmp, "a.png")
            fr[0].save(source, save_all=True, append_images=fr[1:], duration=100, loop=0)
            subprocess.run([os.path.join(libjxl, "cjxl.exe"), source, out(name), "-d", "0", "-e", effort], check=True, capture_output=True)
    save("animation.jxl", 0, "3")
    save("reencoded.jxl", 0, "7")
    save("other-frames.jxl", 1, "3")
    # The core shows an animation's last frame.
    cjxl(libjxl, frames(0)[-1], out("still.jxl"), "-d", "0")


def multipage_tiff(out, libjxl):
    a, b = frames(0)[0], frames(1)[3]
    c = drawing(15, a.size, shapes=8)
    a.save(out("two-pages.tif"), save_all=True, append_images=[b], compression="tiff_lzw")
    a.save(out("reencoded.tif"), save_all=True, append_images=[b], compression="tiff_adobe_deflate")
    a.save(out("other-second-page.tif"), save_all=True, append_images=[c], compression="tiff_lzw")


CASES = (recompressed_copies, resized_copies, converted_copies, turned_copies, mirrored_copies, mirrored_quarter_turns, different_pictures,
         edited_pictures, transparent_copies, cropped_copies, animated_gif, animated_png, animated_avif, animated_jxl,
         multipage_tiff)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cases")
    ap.add_argument("--libjxl", required=True)
    ap.add_argument("only", nargs="*")
    args = ap.parse_args()
    for case in CASES:
        name = case.__name__.replace("_", "-")
        if args.only and name not in args.only:
            continue
        folder = os.path.join(args.cases, name)
        os.makedirs(folder, exist_ok=True)
        case(lambda file: os.path.join(folder, file), args.libjxl)
        sizes = {f: os.path.getsize(os.path.join(folder, f)) for f in sorted(os.listdir(folder)) if f != "case.txt"}
        print(f"{name:24}{sum(sizes.values()) / 1024:7.0f} KB  " + ", ".join(f"{f} {s / 1024:.0f}" for f, s in sizes.items()))


if __name__ == "__main__":
    main()
