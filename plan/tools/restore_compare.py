"""Restores one or two pictures' JPEG losses and opens them in WinMerge
(T89, T40b): for AntiDupl's external compare key, or Send To.

    <torch python> -I -B restore_compare.py <left> [<right>]
        --with fbcnn|jpegqs --jpegcoef EXE [--jpegqs EXE] [--models DIR]
        [--pylib DIR] [--winmerge EXE] [--out DIR] [--keep-days 1]
        [--no-launch] [--timing]

Two files: both restored the same way and compared with each other. One
file: the file as it is against its restored picture.

What is restored, told by the content, not the name:

* a JPEG;
* a lossless picture that was decoded from one: jpeg_from_pixels.py
  rebuilds the JPEG from the pixels, and the result is put back in its
  place in the picture (a picture cropped since has incomplete blocks at
  its edges, which stay as they are). Shown as "JPEG q60 rebuilt".

Any other picture, and a JPEG in other colours than YCbCr or grey, is
opened as it is, read-only.

--with fbcnn runs the neural restorer and puts its picture back inside
what the JPEG stores (jpeg_learned_restore.py); --with jpegqs runs
jpegQS with "-q 3 -n 3". Both give pictures that would be saved as the
very same JPEG again. FBCNN reads the models on every start and wants a
GPU: a tile that finds no room there is tried again for a while, then
done by the processor, which is far slower.

The pictures go to --out (default: restore-compare in the temporary
folder) as PNG, named after a hash of the source's path, size and time,
and are used again while the source is the same; those older than
--keep-days are deleted at the next start, and nothing else is, and only
in the default folder.
"""
import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
import time
import types

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "jpegcoef"))
import jpeg_from_pixels as jfp  # noqa: E402
import jpeg_learned_restore as jlr  # noqa: E402
import jpegcoef  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
LOSSLESS = {"PNG", "BMP", "TIFF", "GIF", "WEBP", "TGA"}
QS = ("-o", "-q", "3", "-n", "3")


class Restorer:
    def __init__(self, a):
        self.a, self.net = a, None

    def __call__(self, jpeg, work):
        """The restored picture of a JPEG file, 8-bit RGB."""
        a = self.a
        if a.method == "jpegqs":
            out = os.path.join(work, "qs.jpg")
            subprocess.run([a.jpegqs, *QS, "-i", "0", jpeg, out], check=True, capture_output=True)
            return np.asarray(Image.open(out).convert("RGB"))
        if self.net is None:
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
            self.net = jlr.Fbcnn(types.SimpleNamespace(models=a.models, pylib=a.pylib, device=device, tile=a.tile,
                                                       overlap=64), 3)
        j = jpegcoef.read_jpeg(jpeg, a.jpegcoef)
        rgb = np.asarray(Image.open(jpeg).convert("RGB"))
        free, _ = self.net(rgb.astype(np.float32) / 255)
        coefs, _ = jlr.project(free.astype(np.float64) * 255, j)
        out = os.path.join(work, "projected.jpg")
        jpegcoef.write_jpeg(jlr.unit_jpeg(j, coefs), out, a.jpegcoef)
        return np.asarray(Image.open(out).convert("RGB"))


def restored(path, restore, work, clock):
    """(picture, what was done) or (None, why not)."""
    im = Image.open(path)
    if im.format in ("JPEG", "MPO"):
        if im.mode not in ("RGB", "L"):
            return None, f"{im.mode} JPEG, as it is"
        out = restore(path, work)
        clock("restoring")
        return out, "restored"
    if im.format not in LOSSLESS or getattr(im, "n_frames", 1) > 1:
        return None, "as it is"
    rgba = np.asarray(im.convert("RGBA"))
    rgb = rgba[..., :3]
    if min(rgb.shape[:2]) < 64:
        return None, "as it is"
    read = jfp.rebuild(rgb, only_read=True)
    clock("reading the JPEG out of the pixels")
    if read is None:
        return None, "no JPEG found in it, as it is"
    j, (x, y), _, (quality, _) = read
    jpeg = os.path.join(work, "rebuilt.jpg")
    jpegcoef.write_jpeg(j, jpeg, restore.a.jpegcoef)
    part = restore(jpeg, work)
    clock("restoring")
    out = rgba.copy()
    out[y:y + part.shape[0], x:x + part.shape[1], :3] = part
    if (out[..., 3] == 255).all():
        out = out[..., :3]
    name = f"q{quality}" if isinstance(quality, int) else "with other tables"
    return out, f"JPEG {name} rebuilt, restored"


def key(path, method):
    s = os.stat(path)
    text = f"{os.path.abspath(path).lower()}|{s.st_size}|{s.st_mtime_ns}|{method}"
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:16]


def pane(path, a, restore, clock):
    """(file to show, label) of one side."""
    name = os.path.basename(path)
    stem = os.path.join(a.out, f"{a.method}__{key(path, a.method)}")
    if os.path.exists(stem + ".txt"):
        with open(stem + ".txt", encoding="utf-8") as f:
            done = f.read()
    else:
        with tempfile.TemporaryDirectory(dir=a.out, ignore_cleanup_errors=True) as work:
            picture, done = restored(path, restore, work, clock)
        if picture is not None:
            Image.fromarray(picture).save(stem + ".png", compress_level=1)
        with open(stem + ".txt", "w", encoding="utf-8") as f:  # last: it marks the picture as whole
            f.write(done)
    shown = stem + ".png" if os.path.exists(stem + ".png") else path
    return shown, f"{name}  ({a.method}: {done})"


def prune(folder, days):
    for e in os.scandir(folder):
        if e.is_file() and e.name.startswith(("fbcnn__", "jpegqs__")) and time.time() - e.stat().st_mtime > days * 86400:
            try:
                os.remove(e.path)
            except OSError:  # still open in a viewer
                pass


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--with", dest="method", choices=("fbcnn", "jpegqs"), default="fbcnn")
    ap.add_argument("--jpegcoef", required=True)
    ap.add_argument("--jpegqs")
    ap.add_argument("--models")
    ap.add_argument("--pylib")
    ap.add_argument("--tile", type=int, default=320)
    ap.add_argument("--winmerge", default=r"C:\Program Files\WinMerge\WinMergeU.exe")
    ap.add_argument("--out")
    ap.add_argument("--keep-days", type=float, default=1)
    ap.add_argument("--no-launch", action="store_true")
    ap.add_argument("--timing", action="store_true")
    a = ap.parse_args()
    if len(a.files) > 2:
        ap.error("one or two files")
    a.jpegcoef = os.path.abspath(a.jpegcoef)
    own = a.out is None
    a.out = a.out or os.path.join(tempfile.gettempdir(), "restore-compare")
    os.makedirs(a.out, exist_ok=True)
    if own:
        prune(a.out, a.keep_days)
    last = [time.time()]

    def clock(what):
        if a.timing:
            print(f"{what}: {time.time() - last[0]:.1f} s", flush=True)
        last[0] = time.time()
    restore = Restorer(a)
    panes = []
    for path in a.files:
        print(os.path.basename(path), flush=True)
        panes.append(pane(path, a, restore, clock))
        print("  " + panes[-1][1], flush=True)
    if len(panes) == 1:
        if panes[0][0] == a.files[0]:
            print("Nothing to restore, so nothing to compare it with.")
            return 1
        panes.insert(0, (a.files[0], os.path.basename(a.files[0]) + "  (as it is)"))
    if a.no_launch:
        print(*(p for p, _ in panes), sep="\n")
        return 0
    # Read-only panes: one can be the picture itself. /e closes on Esc, /u
    # keeps the files out of the recent list.
    subprocess.Popen([a.winmerge, "/e", "/u", "/wl", "/wr", "/maximize", "/dl", panes[0][1], "/dr", panes[1][1],
                      panes[0][0], panes[1][0]])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
