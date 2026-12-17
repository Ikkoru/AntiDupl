"""Checks the core's part of restoring JPEGs (adJpegRead, adJpegRestored)
against the Python that the restorers were ranked with.

    py -3 jpeg_restore_check.py <bin\\Release> <jpegcoef.exe> [<JPEG or folder> ...] [--break]

For each JPEG: the file's brightness, the decoded picture and the quality
its tables are nearest to, and the picture made of a stand-in for the
networks' output (the decoded picture with smooth and fine changes, enough
to leave the stored intervals), held and not held. Reports the largest
difference in levels and exits 1 over --limit (1: both sides round, and a
value near a half may go either way). Without files it makes its own: each
chroma layout, grey, odd sizes, one pixel, progressive; and files the core
must refuse (CMYK, RGB, not a JPEG, cut off inside its header). --break
hands the core another file's bytes, to see the check fail.
"""
import argparse
import ctypes
import io
import os
import sys
import tempfile

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "jpegcoef"))
import jpeg_learned_restore as jlr  # noqa: E402
import jpegcoef  # noqa: E402
import restore_compare as rc  # noqa: E402


class Bitmap(ctypes.Structure):
    _fields_ = [("width", ctypes.c_uint32), ("height", ctypes.c_uint32), ("stride", ctypes.c_int32),
                ("format", ctypes.c_int32), ("data", ctypes.c_void_p)]


ARGB32 = 1  # AD_PIXEL_FORMAT_ARGB32


class Core:
    def __init__(self, folder):
        os.add_dll_directory(os.path.abspath(folder))
        self.dll = ctypes.CDLL(os.path.join(os.path.abspath(folder), "AntiDupl.dll"))
        self.dll.adJpegRead.argtypes = [ctypes.c_void_p, ctypes.c_size_t] + [ctypes.c_void_p] * 6
        self.dll.adJpegRestored.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]

    def read(self, data):
        n = [ctypes.c_uint32() for _ in range(4)]
        refs = [ctypes.byref(v) for v in n]
        error = self.dll.adJpegRead(data, len(data), *refs, None, None)
        if error:
            return error
        w, h, components, quality = (v.value for v in n)
        luma, rgb = np.zeros((h, w), np.uint8), np.zeros((h, w, 3), np.uint8)
        error = self.dll.adJpegRead(data, len(data), *refs, luma.ctypes.data, rgb.ctypes.data)
        return error or (w, h, components, quality, luma, rgb)

    def restored(self, data, luma, rgb, hold):
        h, w = luma.shape
        out = np.zeros((h, w, 4), np.uint8)
        bitmap = Bitmap(w, h, w * 4, ARGB32, out.ctypes.data)
        luma = np.ascontiguousarray(luma, np.float32)
        planes = None if rgb is None else np.ascontiguousarray(rgb.transpose(2, 0, 1), np.float32)
        error = self.dll.adJpegRestored(data, len(data), luma.ctypes.data, None if planes is None else planes.ctypes.data,
                                        int(hold), ctypes.byref(bitmap))
        return error or out


def stand_in(picture, seed):
    """A changed copy, 0 to 1: a slow wave, noise, and a few hard spots."""
    rng = np.random.default_rng(seed)
    h, w = picture.shape[:2]
    y, x = np.mgrid[0:h, 0:w]
    wave = 12 * np.sin(x / 37) * np.cos(y / 23)
    out = picture + (wave if picture.ndim == 2 else wave[..., None]) + rng.normal(0, 6, picture.shape)
    out[::17, ::13] = 255 * rng.random(out[::17, ::13].shape)
    return np.clip(out / 255, 0, 1).astype(np.float32)


def made(folder):
    rng = np.random.default_rng(1)
    small = Image.fromarray(rng.integers(0, 256, (24, 30, 3), np.uint8))
    for name, size, options in (("444", (211, 157), {"subsampling": 0, "quality": 85}), ("422", (211, 157), {"subsampling": 1, "quality": 60}),
                                ("420", (211, 157), {"subsampling": 2, "quality": 30}), ("progressive", (320, 320), {"subsampling": 2, "quality": 75, "progressive": True}),
                                ("one pixel", (1, 1), {"quality": 90}), ("narrow", (9, 400), {"quality": 50})):
        small.resize(size, Image.BICUBIC).save(os.path.join(folder, name + ".jpg"), **options)
    small.resize((211, 157), Image.BICUBIC).convert("L").save(os.path.join(folder, "grey.jpg"), quality=40)


def refused(core):
    im = Image.new("RGB", (40, 30), (200, 30, 90))

    def bytes_of(picture, **options):
        out = io.BytesIO()
        picture.save(out, **options)
        return out.getvalue()
    jpeg = bytes_of(im, format="JPEG")
    for name, data in (("CMYK", bytes_of(im.convert("CMYK"), format="JPEG")), ("RGB", bytes_of(im, format="JPEG", keep_rgb=True)),
                       ("a PNG", bytes_of(im, format="PNG")), ("cut off", jpeg[:100]), ("empty", b"\0")):
        error = core.read(data)
        ok = not isinstance(error, tuple)
        print(f"{'ok  ' if ok else 'FAIL'} refuses {name}")
        yield ok


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("bin")
    ap.add_argument("jpegcoef")
    ap.add_argument("files", nargs="*")
    ap.add_argument("--limit", type=int, default=1)
    ap.add_argument("--break", dest="wrong", action="store_true")
    a = ap.parse_args()
    a.jpegcoef = os.path.abspath(a.jpegcoef)
    core, results = Core(a.bin), []
    with tempfile.TemporaryDirectory() as own:
        files = []
        for p in a.files or [own]:
            if p == own:
                made(own)
                results += refused(core)
            files += [os.path.join(p, n) for n in sorted(os.listdir(p)) if n.lower().endswith((".jpg", ".jpeg", ".jfif", ".jpe"))] if os.path.isdir(p) else [p]
        for seed, path in enumerate(files):
            with open(path, "rb") as f:
                data = f.read()
            if a.wrong:
                image = Image.open(path)
                out = io.BytesIO()
                image.save(out, "JPEG", quality=20, subsampling=0)
                data = out.getvalue()
            got = core.read(data)
            name = os.path.basename(path)
            if not isinstance(got, tuple):
                print(f"     refused ({got}): {name}")
                continue
            w, h, components, quality, luma, rgb = got
            j = jpegcoef.read_jpeg(path, a.jpegcoef)
            plain = np.asarray(Image.open(path).convert("RGB"))
            expected = jlr.luma_plane(j)
            far = {"brightness": np.abs(expected - luma).max(), "picture": np.abs(plain.astype(int) - rgb).max()}
            y, colour = stand_in(expected, seed), stand_in(plain.astype(float), seed + 100) if components == 3 else None
            split = np.repeat(y[..., None] * 255.0, 3, axis=2) if colour is None else np.clip(
                jlr.to_rgb(y * 255.0, *jlr.to_ycc(colour * 255.0)[1:]), 0, 255)
            for hold in (False, True):
                out = core.restored(data, y, colour, hold)
                want = jlr.to8(jlr.project_encoder(split, j) if hold else split)
                far["held" if hold else "not held"] = np.abs(want.astype(int) - out[..., 2::-1]).max() if isinstance(out, np.ndarray) else 999
            moved = np.abs(jlr.project_encoder(split, j) - split).mean()
            ok = max(far.values()) <= a.limit and quality == rc.table_quality(j)
            results.append(ok)
            print(f"{'ok  ' if ok else 'FAIL'} {name} ({w} x {h}, q{quality}/{rc.table_quality(j)}): " + ", ".join(
                f"{k} {int(v)}" for k, v in far.items()) + f"; the hold moves {moved:.1f} levels")
    print(f"{sum(results)} of {len(results)} pass")
    return 0 if all(results) and results else 1


if __name__ == "__main__":
    raise SystemExit(main())
