"""Files of several frames compared as one picture: makes the test pairs,
one folder per case, runs each through a build's core, and prints PASS or
FAIL per case against what it should give.

The core compares the one frame a loader shows (the first; the last of a
JPEG XL animation). A pair whose shown frames have the same pixels is
reported with difference 0 only when the whole files show the same: every
other frame and the timing count too. Every case here is a pair; what is
checked is whether its difference is 0 ("same") or the smallest one above
it ("other").

  <format>-other-frames  two animations with the same first and last
                         frame, other frames between: other
  <format>-still         an animation and a still picture of its shown
                         frame: other
  <format>-reencoded     one animation written twice, in other bytes: same
  gif-other-timing       the same frames, other delays: other (webp too)
  gif-other-loop         the same frames, played once or for ever: other
                         (webp too)
  gif-transparent        an animation with transparency written twice, in
                         other bytes: same
  tiff-other-pages       two TIFF files with the same first page and
                         another second one: other
  tiff-reencoded         the same pages, uncompressed and LZW: same

The formats: gif, apng (no -reencoded: the core hashes an APNG's frames as
stored, so only the same bytes are the same animation), avif (no
-reencoded: lossy), webp (lossless), and jxl with --libjxl (cjxl makes
the files).

    py -3 animation_cases.py <bin\\Release> <new scratch folder> [--libjxl DIR] [--butteraugli]

--butteraugli adds that search, for builds that have it.
"""
import os
import re
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "core_search.py")
W, H = 320, 240
FRAMES = 6
IDENTICAL_MAX = 0.00001
ALGORITHMS = [("SSIM", "1", "5"), ("local colour", "3", "10")]
BUTTERAUGLI = [("Butteraugli", "4", "12")]


def base(seed):
    rng = np.random.default_rng(seed)
    im = Image.new("RGB", (W, H), (236, 232, 220))
    d = ImageDraw.Draw(im)
    for _ in range(14):
        x, y = int(rng.integers(0, W - 60)), int(rng.integers(0, H - 60))
        c = tuple(int(v) for v in rng.integers(40, 220, 3))
        d.rectangle([x, y, x + int(rng.integers(20, 60)), y + int(rng.integers(20, 60))], fill=c, outline=(20, 20, 20))
    return im


def frames(motion, transparent=False):
    """FRAMES pictures: the first and the last are the base alone, the ones
    between have a disc whose path the motion seed sets. Few colours, so
    that a GIF holds them exactly."""
    rng = np.random.default_rng(100 + motion)
    start, step = rng.integers(40, 120, 2), rng.integers(8, 30, 2)
    out = []
    for i in range(FRAMES):
        im = base(1).convert("RGBA")
        if transparent:
            a = np.asarray(im).copy()
            a[:40, :, 3] = 0
            a[:, :40, 3] = 0
            im = Image.fromarray(a, "RGBA")
        if 0 < i < FRAMES - 1:
            x, y = (int(v) for v in start + step * i)
            ImageDraw.Draw(im).ellipse([x, y, x + 50, y + 50], fill=(200, 30, 30, 255), outline=(0, 0, 0, 255))
        out.append(im if transparent else im.convert("RGB"))
    return out


def save_gif(path, fr, **kw):
    kw.setdefault("duration", 100)
    kw.setdefault("loop", 0)
    pal = [f.convert("P", palette=Image.ADAPTIVE, colors=64) if f.mode == "RGB" else f for f in fr]
    pal[0].save(path, save_all=True, append_images=pal[1:], **kw)


def shown(path, last=False):
    """The frame the core shows of a file, as Pillow decodes it."""
    im = Image.open(path)
    if last:
        im.seek(im.n_frames - 1)
    return im.convert("RGBA" if "A" in im.mode or "transparency" in im.info else "RGB")


def make(out, libjxl):
    expected = {}

    def folder(name, same):
        d = os.path.join(out, name)
        os.makedirs(d)
        expected[name] = same
        return d

    def different_bytes(a, b):
        if open(a, "rb").read() == open(b, "rb").read():
            sys.exit(f"{a} and {b} hold the same bytes: the case would test nothing")

    one, two = frames(1), frames(2)

    d = folder("gif-other-frames", False)
    save_gif(os.path.join(d, "a.gif"), one)
    save_gif(os.path.join(d, "b.gif"), two)
    d = folder("gif-still", False)
    save_gif(os.path.join(d, "a.gif"), one)
    shown(os.path.join(d, "a.gif")).save(os.path.join(d, "b.png"))
    d = folder("gif-reencoded", True)
    save_gif(os.path.join(d, "a.gif"), one)
    save_gif(os.path.join(d, "b.gif"), one, disposal=2, optimize=True)
    different_bytes(os.path.join(d, "a.gif"), os.path.join(d, "b.gif"))
    d = folder("gif-other-timing", False)
    save_gif(os.path.join(d, "a.gif"), one)
    save_gif(os.path.join(d, "b.gif"), one, duration=40)
    d = folder("gif-other-loop", False)
    save_gif(os.path.join(d, "a.gif"), one)
    save_gif(os.path.join(d, "b.gif"), one, loop=1)
    d = folder("gif-transparent", True)
    clear = frames(1, transparent=True)
    clear[0].save(os.path.join(d, "a.gif"), save_all=True, append_images=clear[1:], duration=100, loop=0, disposal=2)
    clear[0].save(os.path.join(d, "b.gif"), save_all=True, append_images=clear[1:], duration=100, loop=0, disposal=2,
                  optimize=True, interlace=False, comment=b"other bytes")
    different_bytes(os.path.join(d, "a.gif"), os.path.join(d, "b.gif"))

    d = folder("tiff-other-pages", False)
    one[0].save(os.path.join(d, "a.tif"), save_all=True, append_images=[one[2]])
    one[0].save(os.path.join(d, "b.tif"), save_all=True, append_images=[two[2]])
    d = folder("tiff-reencoded", True)
    one[0].save(os.path.join(d, "a.tif"), save_all=True, append_images=[one[2]])
    one[0].save(os.path.join(d, "b.tif"), save_all=True, append_images=[one[2]], compression="tiff_lzw")

    d = folder("apng-other-frames", False)
    one[0].save(os.path.join(d, "a.png"), save_all=True, append_images=one[1:], duration=100, loop=0)
    two[0].save(os.path.join(d, "b.png"), save_all=True, append_images=two[1:], duration=100, loop=0)
    d = folder("apng-still", False)
    one[0].save(os.path.join(d, "a.png"), save_all=True, append_images=one[1:], duration=100, loop=0)
    one[0].save(os.path.join(d, "b.png"), compress_level=1)

    d = folder("avif-other-frames", False)
    one[0].save(os.path.join(d, "a.avif"), save_all=True, append_images=one[1:], duration=100, quality=90)
    two[0].save(os.path.join(d, "b.avif"), save_all=True, append_images=two[1:], duration=100, quality=90)
    d = folder("avif-still", False)
    one[0].save(os.path.join(d, "a.avif"), save_all=True, append_images=one[1:], duration=100, quality=90)
    shown(os.path.join(d, "a.avif")).save(os.path.join(d, "b.png"))

    def save_webp(path, fr, **kw):
        kw.setdefault("duration", 100)
        kw.setdefault("loop", 0)
        fr[0].save(path, save_all=True, append_images=fr[1:], lossless=True, **kw)

    d = folder("webp-other-frames", False)
    save_webp(os.path.join(d, "a.webp"), one)
    save_webp(os.path.join(d, "b.webp"), two)
    d = folder("webp-still", False)
    save_webp(os.path.join(d, "a.webp"), one)
    shown(os.path.join(d, "a.webp")).save(os.path.join(d, "b.png"))
    d = folder("webp-reencoded", True)
    save_webp(os.path.join(d, "a.webp"), one)
    save_webp(os.path.join(d, "b.webp"), one, method=6, minimize_size=True)
    different_bytes(os.path.join(d, "a.webp"), os.path.join(d, "b.webp"))
    d = folder("webp-other-timing", False)
    save_webp(os.path.join(d, "a.webp"), one)
    save_webp(os.path.join(d, "b.webp"), one, duration=40)
    d = folder("webp-other-loop", False)
    save_webp(os.path.join(d, "a.webp"), one)
    save_webp(os.path.join(d, "b.webp"), one, loop=1)

    if libjxl:
        cjxl = os.path.join(libjxl, "cjxl.exe")
        src = os.path.join(out, "jxl-sources")
        os.makedirs(src)
        for name, fr in (("one", one), ("two", two)):
            fr[0].save(os.path.join(src, name + ".png"), save_all=True, append_images=fr[1:], duration=100, loop=0)
        one[-1].save(os.path.join(src, "still.png"))

        def jxl(source, target, effort="3"):
            subprocess.run([cjxl, os.path.join(src, source), target, "-d", "0", "-e", effort, "--quiet"], check=True)
        d = folder("jxl-other-frames", False)
        jxl("one.png", os.path.join(d, "a.jxl"))
        jxl("two.png", os.path.join(d, "b.jxl"))
        d = folder("jxl-still", False)
        jxl("one.png", os.path.join(d, "a.jxl"))
        jxl("still.png", os.path.join(d, "b.jxl"))
        d = folder("jxl-reencoded", True)
        jxl("one.png", os.path.join(d, "a.jxl"))
        jxl("one.png", os.path.join(d, "b.jxl"), effort="7")
        different_bytes(os.path.join(d, "a.jxl"), os.path.join(d, "b.jxl"))
    return expected


def main():
    dll, out = sys.argv[1], sys.argv[2]
    libjxl = sys.argv[sys.argv.index("--libjxl") + 1] if "--libjxl" in sys.argv else None
    algorithms = ALGORITHMS + (BUTTERAUGLI if "--butteraugli" in sys.argv[3:] else [])
    if os.path.exists(out):
        sys.exit("give a folder that doesn't exist yet")
    expected = make(os.path.join(out, "cases"), libjxl)
    failures = 0
    for case, same in expected.items():
        for algorithm, number, threshold in algorithms:
            user = os.path.join(out, "users", f"{case}-{number}")
            os.makedirs(user)
            extra = ["--butteraugli-size", "768"] if number == "4" else []
            r = subprocess.run([sys.executable, TOOL, dll, user, os.path.join(out, "cases", case),
                                "--algorithm", number, "--threshold", threshold, *extra], capture_output=True, text=True)
            if r.returncode:
                sys.exit(r.stderr)
            m = re.match(r"(\S+)  shows", r.stdout)
            if m is None:
                got = "no pair"
            else:
                got = "same" if float(m.group(1)) < IDENTICAL_MAX else "other"
            ok = got == ("same" if same else "other")
            failures += not ok
            print(f"{'PASS' if ok else 'FAIL'}  {case:18} {algorithm:13} {got:8} (should be {'same' if same else 'other'})")
    print("all passed" if not failures else f"{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
