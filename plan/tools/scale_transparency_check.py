"""Checks that the scale check (adScaleCheck, T70) measures a pair with
transparency as shown, not by the colour under its transparent pixels
(T48's cause of false scale marks).

Each test picture becomes a genuine larger copy with transparency (an
ellipse of the picture, the rest transparent, its hidden colour noise)
and its reduction by 1.5, hidden colour black, as two encoders might
write the same picture. Neither should be marked: no up mark on the
larger (line detail 0.865 or over and not named on both axes), no
source mark on the smaller (not named on both axes). Each pair is also
measured with its alpha set opaque, which is how a core that reads only
the colour channels sees it; that column shows the case exercises what
the check guards, and is not checked.

    py -3 scale_transparency_check.py <bin\\Release> <picture> [<picture> ...]

Exit 1 when a pair with transparency is marked.
"""
import ctypes
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

LINE_DETAIL_UPSCALED = 0.865  # CoreLib.LineDetailUpscaled
NAMED = 0.6                   # CoreLib.ResdetNamed
GRID_NAMED = 5.0              # CoreLib.GridNamed
FACTOR = 1.5


class Bitmap(ctypes.Structure):
    _fields_ = [("width", ctypes.c_uint32), ("height", ctypes.c_uint32), ("stride", ctypes.c_int32),
                ("format", ctypes.c_int32), ("data", ctypes.c_void_p)]


class Result(ctypes.Structure):  # as AntiDupl.h's adScaleCheckResult
    _fields_ = [("lineDetail", ctypes.c_double), ("aligned", ctypes.c_int32),
                ("namedX", ctypes.c_float), ("namedY", ctypes.c_float),
                ("gridX", ctypes.c_float), ("gridY", ctypes.c_float),
                ("echoX", ctypes.c_int32), ("echoY", ctypes.c_int32),
                ("sourceWidth", ctypes.c_double), ("sourceHeight", ctypes.c_double)]


def bitmap(rgba):
    raw = np.ascontiguousarray(rgba[:, :, [2, 1, 0, 3]]).tobytes()
    buf = ctypes.create_string_buffer(raw, len(raw))
    h, w = rgba.shape[:2]
    return Bitmap(w, h, w * 4, 1, ctypes.cast(buf, ctypes.c_void_p)), buf


def pair(path, rng):
    """The larger with transparency and noise under it, and its reduction
    with black under it, as RGBA arrays."""
    im = Image.open(path).convert("RGB")
    w, h = im.size
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).ellipse((w // 8, h // 8, w - w // 8, h - h // 8), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(2))
    rgb = np.asarray(im, np.uint8).copy()
    alpha = np.asarray(mask, np.uint8)
    noise = rng.integers(0, 256, rgb.shape, dtype=np.uint8)
    rgb[alpha == 0] = noise[alpha == 0]
    larger = np.dstack([rgb, alpha])
    # Reduced premultiplied, as a viewer shows it; black where transparent.
    shown = Image.fromarray(np.dstack([np.asarray(im, np.uint8), alpha]), "RGBA").convert("RGBa")
    size = (round(w / FACTOR), round(h / FACTOR))
    small = np.asarray(shown.resize(size, Image.LANCZOS).convert("RGBA"), np.uint8).copy()
    small[small[:, :, 3] == 0, :3] = 0
    return larger, small


def check(dll, larger, smaller):
    bl, kl = bitmap(larger)
    bs, ks = bitmap(smaller)
    r = Result()
    err = dll.adScaleCheck(ctypes.byref(bl), ctypes.byref(bs), 0, 0, ctypes.byref(r))
    if err:
        raise RuntimeError(f"adScaleCheck error {err}")
    x = r.namedX >= NAMED or r.gridX >= GRID_NAMED
    y = r.namedY >= NAMED or r.gridY >= GRID_NAMED
    up = r.lineDetail < LINE_DETAIL_UPSCALED or (x and y)
    return r, up, x and y


def main():
    b = sys.argv[1]
    os.add_dll_directory(os.path.abspath(b))
    dll = ctypes.CDLL(os.path.join(b, "AntiDupl.dll"))
    rng = np.random.default_rng(1)
    bad = 0
    print(f"{'picture':40} {'as shown':>32}   {'alpha ignored':>32}")
    for path in sys.argv[2:]:
        larger, smaller = pair(path, rng)
        r, up, source = check(dll, larger, smaller)
        opaque = [a.copy() for a in (larger, smaller)]
        for a in opaque:
            a[:, :, 3] = 255
        r0, up0, source0 = check(dll, *opaque)

        def show(r, up, source):
            marks = ("UP " if up else "") + ("SOURCE" if source else "")
            return f"line {r.lineDetail:.3f} resdet {r.namedX:.2f} {r.namedY:.2f} {marks or 'none':>9}"

        ok = not up and not source
        bad += not ok
        print(f"{os.path.basename(path)[:40]:40} {show(r, up, source)}   {show(r0, up0, source0)}"
              f"  {'ok' if ok else 'WRONG'}")
    return int(bad > 0)


if __name__ == "__main__":
    sys.exit(main())
