"""Restores one or two pictures' JPEG losses and opens them in WinMerge
(T89, T40b): for AntiDupl's external compare key, or Send To.

    <torch python> -I -B restore_compare.py <left> [<right>]
        --with fbcnn|swinir|jpegqs [--hold auto|encoder|file|none] --jpegcoef EXE [--jpegqs EXE] [--models DIR]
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

--with fbcnn and --with swinir run a neural restorer
(jpeg_learned_restore.py); --with jpegqs runs jpegQS with "-q 3 -n 3".
FBCNN is two models: the brightness is restored by the grey one trained
on JPEGs saved twice, from the file's own brightness plane, and the
colour by the colour model, whose brightness is dropped. Each reads the
quality from what it is given.
SwinIR has no model above q40 and is told nothing: its model is chosen by
the quality FBCNN reads from the picture. --hold says how far a network's
picture is put back inside what the JPEG stores:

    encoder  every stored value is respected as an encoder would see it:
             the colour stays at full resolution, only its averages move
    file     the same with the colour at the half resolution most files
             keep it in: a file that any decoder shows so
    none     the network's picture as it is
    auto     encoder, or none for a JPEG that was saved before at a lower
             quality on the same blocks

What the hold protects is right only if the last save made the damage.
Saved twice, the file stores the first save's blocks as if they were
picture, and the hold (jpegQS's too) puts them back. Such a file shows
more damage than its own tables can do, so its sign is a quality read
from the picture well below the tables'. A wrong "none" costs little: the
networks leave the stored intervals only slightly on a file saved once.
The networks read their models on every start and want a GPU: a tile that
finds no room there is tried again for a while, then done by the
processor, which is far slower.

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
SWINIR = (10, 20, 30, 40)  # the qualities it has models for
STD_LUMA = np.array([
    16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56,
    14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
    49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99])


SAVED_BEFORE = 10  # how far below its tables' quality a picture reads


def table_quality(j):
    """The IJG quality whose luma table is nearest to the file's."""
    table = jlr.steps(j, j["components"][0]).reshape(64)
    ijg = {q: np.clip((STD_LUMA * (5000 // q if q < 50 else 200 - 2 * q) + 50) // 100, 1, 255) for q in range(1, 101)}
    return min(ijg, key=lambda q: np.abs(np.log(ijg[q] / table)).mean())


def swinir_model(read):
    return 20 if read < 20 else 30 if read < 35 else 40


class Restorer:
    def __init__(self, a):
        self.a, self.nets = a, {}

    def network(self, model):
        """SwinIR's model for a quality, or FBCNN's "colour" or "grey" one."""
        a = self.a
        if model not in self.nets:
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
            space = types.SimpleNamespace(models=a.models, pylib=a.pylib, device=device, tile=a.tile, overlap=64)
            self.nets[model] = (jlr.Fbcnn(space, 3) if model == "colour" else
                                jlr.Fbcnn(space, 1, "fbcnn_gray_double.pth") if model == "grey" else jlr.Swinir(space, model))
        return self.nets[model]

    def fbcnn(self, j, picture):
        """Both models' picture, 0-255, and the quality the colour one read."""
        luma = self.network("grey")(jlr.luma_plane(j).astype(np.float32) / 255)[0].astype(np.float64) * 255
        if len(j["components"]) == 1:
            return np.repeat(luma[..., None], 3, axis=2), self.network("colour").quality(picture)
        colour, read = self.network("colour")(picture)
        return np.clip(jlr.to_rgb(luma, *jlr.to_ycc(colour.astype(np.float64) * 255)[1:]), 0, 255), read

    def __call__(self, jpeg, work):
        """The restored picture of a JPEG file, 8-bit RGB."""
        a = self.a
        if a.method == "jpegqs":
            out = os.path.join(work, "qs.jpg")
            subprocess.run([a.jpegqs, *QS, "-i", "0", jpeg, out], check=True, capture_output=True)
            return np.asarray(Image.open(out).convert("RGB"))
        j = jpegcoef.read_jpeg(jpeg, a.jpegcoef)
        rgb = np.asarray(Image.open(jpeg).convert("RGB"))
        picture = rgb.astype(np.float32) / 255
        if a.method == "fbcnn":
            free, read = self.fbcnn(j, picture)
        else:
            read = self.network("colour").quality(picture)
            free = self.network(a.model or swinir_model(read))(picture)[0].astype(np.float64) * 255
        hold = a.hold
        if hold == "auto":
            before = read < table_quality(j) - SAVED_BEFORE
            hold = "none" if before else "encoder"
            if before:
                print(f"  looks like quality {read:.0f}, saved at {table_quality(j)}: saved before, so not held to the file")
        if hold == "none":
            return jlr.to8(free)
        if hold == "encoder":
            return jlr.to8(jlr.project_encoder(free, j))
        coefs, _ = jlr.project(free, j)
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


def key(path, a):
    s = os.stat(path)
    method = "fbcnn-two-models" if a.method == "fbcnn" else a.method  # a change of the method needs a new name here
    text = f"{os.path.abspath(path).lower()}|{s.st_size}|{s.st_mtime_ns}|{method}|{a.hold}|{a.model}"
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:16]


def pane(path, a, restore, clock):
    """(file to show, label) of one side."""
    name = os.path.basename(path)
    stem = os.path.join(a.out, f"{a.method}__{key(path, a)}")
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
        if e.is_file() and e.name.startswith(("fbcnn__", "swinir__", "jpegqs__")) and time.time() - e.stat().st_mtime > days * 86400:
            try:
                os.remove(e.path)
            except OSError:  # still open in a viewer
                pass


def add_restorer_options(ap):
    ap.add_argument("--with", dest="method", choices=("fbcnn", "swinir", "jpegqs"), default="fbcnn")
    ap.add_argument("--hold", choices=("auto", "encoder", "file", "none"), default="auto")
    ap.add_argument("--model", type=int, choices=SWINIR, help="SwinIR's model, whatever the picture's quality")
    ap.add_argument("--jpegcoef", required=True)
    ap.add_argument("--jpegqs")
    ap.add_argument("--models")
    ap.add_argument("--pylib")
    ap.add_argument("--tile", type=int, default=320)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    add_restorer_options(ap)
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
