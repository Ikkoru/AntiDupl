"""A learned JPEG restorer held inside the file's own quantisation
intervals, measured against plain decoding, jpegQS and jpeg2png
(plan 08, *How much a JPEG can be restored*).

A JPEG stores each 8 x 8 block's DCT coefficient as a whole number k of
its table's step q, so the picture before compression had that
coefficient somewhere in [(k - 0.5) q, (k + 0.5) q]. A network that
removes JPEG artifacts (FBCNN, SwinIR) is free to leave those intervals,
which is how it invents detail. The projection here puts its output back:
the restored RGB goes to Y, Cb and Cr, each plane to the resolution the
file stores it at (2 x 2 means for 4:2:0, the edges repeated as an encoder
pads them), each block's coefficients are clamped into the file's
intervals, and the result is written as a JPEG with steps of 1 that any
decoder shows. A coefficient lands on a whole number strictly inside its
interval, so quantising the written file with the source's tables gives
the source's coefficients back: that is the proof `restore` prints and
`compare` tabulates.

    restore   one file: network, projection, the proof
        <torch python> -I -B jpeg_learned_restore.py restore in.jpg out.jpg
            --jpegcoef <jpegcoef.exe> --models DIR --pylib DIR
            [--net fbcnn|fbcnn-gray|swinir-30|swinir-40] [--free free.png]
            [--passes N] [--qf 1-100] [--device cuda|cpu] [--tile 320] [--overlap 64]
    select    choose the test files and their crops -> files.tsv
        py -3 jpeg_learned_restore.py select --root <Research> --out DIR
    compare   every method on every file of files.tsv, the checks, the
              measures -> metrics.tsv, projection-check.tsv,
              planted-line.tsv, faint-zeroed.tsv. Every stage but check
              skips what is already there, so a stopped run goes on
              where it was; check does its files again.
        py -3 jpeg_learned_restore.py compare --root <Research> --out DIR
            --work DIR --jpegcoef EXE --jpegqs EXE --jpeg2png EXE
            --libjxl DIR --torch-python EXE --models DIR --pylib DIR
            [--only REGEX] [--jobs N] [--stages prepare,classic,nets,check,measure,zeroed]
            [--x3-only REGEX] [--gray-only REGEX] [--swinir-only REGEX] [--q10-only REGEX]
    iqa       DISTS and PieAPP (piq, TORCH_HOME naming the folder of its
              weights) for the same pictures -> iqa.tsv
        <piq python> jpeg_learned_restore.py iqa --out DIR --work DIR [--only REGEX]
    report    print the tables' summary; writes summary.tsv and wins.tsv
        py -3 jpeg_learned_restore.py report --out DIR
    sheets    crops for the eye, one PNG per method, 3x nearest neighbour:
              plan 08's example at each quality, and per reason (SHEET_REASONS) the
              windows that score highest, one per picture -> sheets\\,
              sheets\\index.tsv. A folder of an earlier run that this run
              does not choose again stays, and is not in the index.
        py -3 jpeg_learned_restore.py sheets --out DIR --work DIR
            [--only REGEX] [--window 128] [--per-reason 3] [--jobs N]

--models holds fbcnn\\fbcnn_color.pth, fbcnn\\fbcnn_gray.pth and
swinir\\006_colorCAR_DFWB_s126w7_SwinIR-M_jpeg{30,40}.pth; --pylib holds
git clones of jiaxi-jiang/FBCNN (fbcnn\\) and JingyunLiang/SwinIR
(swinir\\), of which only the network definitions are loaded. That code
is downloaded, so the stage that imports it runs in a Python started
with -I -B (compare starts it that way itself).

The methods, each a PNG in the work folder beside the crop's original:

    plain            libjpeg-turbo's decoding (Pillow)
    jpegqs-q3n3      jpegQS -q 3 -n 3, its default
    jpegqs-q6n3      jpegQS at its highest quality level, where it also
                     writes the chroma at full resolution
    jpeg2png         jpeg2png's defaults
    fbcnn-free       FBCNN's colour model on the decoded picture, the
                     quality it reads from the picture as its setting
    fbcnn-proj       that, projected (the paragraph above)
    fbcnn-proj-enc   that, projected the way the encoder constrains the
                     picture: chroma stays at full resolution, and only
                     its 2 x 2 means are moved into the intervals. No
                     decoder shows a file this way, so it is a PNG.
    fbcnn-proj-x3    restore and project three times over, the network
                     reading the quality again each time
    fbcnn-proj-x3qf  the same, the network told the first quality each time
    fbcnngray-free   FBCNN's grey model on the file's luma plane alone,
    fbcnngray-proj   the chroma left as the file has it
    swinir-free      SwinIR's colour model for q30 (on q30 files) or q40
    swinir-proj      (on q45 and q50 files); it has none for higher qualities
    fbcnn-q10-free   FBCNN told the file is a q10 whatever it is, which
    fbcnn-q10-proj   makes it smooth far too much: what the projection
                     does to a restorer that leaves the intervals

Three checks, luma and chroma apart (projection-check.tsv):

    file      the method's JPEG, its coefficients quantised with the
              source's tables as libjpeg quantises: the share equal to
              the source's. The projection's proof.
    planes8   the same after the planes went through a decoder's 8-bit
              rounding and clipping (inverse DCT, round, forward DCT).
    reencode  the method's final RGB saved by libjpeg with the source's
              tables and sampling. Decoding half-resolution chroma and
              averaging it again is not the identity, so no decoder's
              output passes this in chroma; the row `original` is the
              control (the source's own original must give 100 %).

The measures (metrics.tsv), each against the crop of the original: PSNR
over RGB, Butteraugli's maximum and 3-norm at 400 nits, SSIMULACRA2, and
detail_kept.py's kept, added and legible per band of the original's
detail contrast. planted-line.tsv holds detail_kept's figures on the
faint 1 px line of plan 08's example alone. faint-zeroed.tsv splits the
faint band by what the file kept of it: the pixels in luma blocks whose
63 AC coefficients are all zero in the file (`zeroed`: only the block's
mean is left) and those in the other blocks (`partial`); and `lost`, the
case of plan 08's line: the stronger half of the faint band (0.75 L* and
up, which leaves out the one-level contours of smooth gradients) where
the plain decoding keeps under 0.15 of it over a 9 px window. The lost
part is chosen by the plain decoding's own error, so it reads low for
every method that shares that error and flatters one that errs
elsewhere: compare jpegQS, jpeg2png and fbcnn-proj with each other there
(all three show the file's own planes through a decoder), and fbcnn-free
with fbcnn-proj-enc (full-resolution chroma).

select's rule: the study set's illustrations, each with the central crop
plan 08 measured (at most 1024 px) and the 768 px window holding the most
isolated faint detail; and from the wide set, per kind, pictures evenly
spaced along the selection table's `edges` column, those with a lossless
original first. A large picture is cut on the 16 px grid, the JPEG's
coefficients cut with it, never reduced. An original with transparency
is laid over white, which is how study_set.py made the set's JPEGs of it.
"""
import argparse
import concurrent.futures
import csv
import importlib.util
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

import numpy as np
from PIL import Image
from scipy import fft

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "jpegcoef"))
import jpegcoef  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
QUALITIES = (30, 45, 60, 75, 85, 90)
# The case, crop and quality of plan 08's faint-line example, and the
# window of that crop its sheets show. The case is a name of the study
# set, which this file does not hold: the environment variable gives it
# (to the worker processes too), and without it no crop is treated so.
PLANTED = (os.environ.get("RESTORE_PLANTED_CASE", ""), "centre", 50)
PLANTED_WINDOW = (576, 160, 768, 352)
CLASSIC = ("plain", "jpegqs-q3n3", "jpegqs-q6n3", "jpeg2png")
LEARNED = ("fbcnn-free", "fbcnn-proj", "fbcnn-proj-enc", "fbcnn-proj-x3", "fbcnn-proj-x3qf",
           "fbcnngray-free", "fbcnngray-proj", "swinir-free", "swinir-proj", "fbcnn-q10-free", "fbcnn-q10-proj")
METHODS = CLASSIC + LEARNED
SWINIR_FOR = {30: 30, 45: 40, 50: 40}
# A tile the GPU has no memory for: tries after the first, seconds between.
GPU_RETRIES, GPU_RETRY_WAIT = 8, 20
BANDS = ("faint", "medium", "strong")
METRIC_COLS = ["psnr", "ba_max", "ba_3norm", "ssimulacra2"] + [
    f"{b}_{m}" for b in BANDS for m in ("kept", "added", "legible", "px")]
# Larger is better for these; smaller for the rest.
HIGHER = {"psnr", "ssimulacra2"} | {f"{b}_{m}" for b in BANDS for m in ("kept", "legible")}


# ---------------------------------------------------------------- JPEG maths

def to_ycc(rgb):
    """JFIF's RGB to YCbCr, unrounded."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    return (0.299 * r + 0.587 * g + 0.114 * b,
            -0.168735892 * r - 0.331264108 * g + 0.5 * b + 128,
            0.5 * r - 0.418687589 * g - 0.081312411 * b + 128)


def to_rgb(y, cb, cr):
    return np.stack([y + 1.402 * (cr - 128),
                     y - 0.344136286 * (cb - 128) - 0.714136286 * (cr - 128),
                     y + 1.772 * (cb - 128)], axis=-1)


def block_dct(plane):
    """A plane [8 hb, 8 wb] to JPEG's unquantised coefficients [hb, wb, 8, 8]."""
    h, w = plane.shape
    return fft.dctn(plane.reshape(h // 8, 8, w // 8, 8).transpose(0, 2, 1, 3) - 128.0, axes=(2, 3), norm="ortho")


def block_idct(coefs):
    hb, wb = coefs.shape[:2]
    return (fft.idctn(coefs, axes=(2, 3), norm="ortho") + 128.0).transpose(0, 2, 1, 3).reshape(hb * 8, wb * 8)


def factors(j):
    """Per component, how many picture pixels one stored sample spans,
    down and across."""
    vmax = max(c["v"] for c in j["components"])
    hmax = max(c["h"] for c in j["components"])
    return [(vmax // c["v"], hmax // c["h"]) for c in j["components"]]


def steps(j, comp):
    return j["tables"][comp["table"]].astype(np.float64)


def padded_planes(rgb, j):
    """The picture's Y, Cb, Cr at full resolution, each padded to the
    component's blocks by repeating the last row and column, as libjpeg's
    encoder pads."""
    h, w = rgb.shape[:2]
    ycc = to_ycc(rgb) if len(j["components"]) == 3 else (rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114,)
    out = []
    for plane, comp, (fy, fx) in zip(ycc, j["components"], factors(j)):
        hb, wb = comp["coefs"].shape[:2]
        out.append(np.pad(plane, ((0, hb * 8 * fy - h), (0, wb * 8 * fx - w)), mode="edge"))
    return out


def stored(full, fy, fx):
    """A full-resolution plane at the resolution the file stores it:
    libjpeg's downsampling, the mean of each fy x fx cell."""
    h, w = full.shape
    return full.reshape(h // fy, fy, w // fx, fx).mean(axis=(1, 3))


def clamp_stats(c, k, q):
    """What the clamp has to move: the share of coefficients outside
    their interval, among those the file holds as zero and as non-zero,
    and the distance moved as an RMS over the plane, in levels."""
    lo, hi = (k - 0.5) * q, (k + 0.5) * q
    out = (c < lo) | (c > hi)
    zero = k == 0
    moved = c - np.clip(c, lo, hi)
    return {"n": int(c.size), "outside": float(out.mean()),
            "outside_zero": float(out[zero].mean()) if zero.any() else float("nan"),
            "outside_nonzero": float(out[~zero].mean()) if (~zero).any() else float("nan"),
            "moved_rms": float(np.sqrt(np.mean(moved * moved)))}


def project(rgb, j, keep_chroma=False):
    """The restored picture's coefficients moved into the file's
    intervals: per component a whole-number array for a JPEG with steps
    of 1, and what the clamp moved. keep_chroma leaves the chroma
    components as the file has them (a restorer of the luma alone)."""
    out, stats = [], []
    for i, (full, comp, (fy, fx)) in enumerate(zip(padded_planes(rgb, j), j["components"], factors(j))):
        q, k = steps(j, comp), comp["coefs"].astype(np.float64)
        if keep_chroma and i:
            out.append((k * q).astype(np.int16))
            stats.append(None)
            continue
        c = block_dct(stored(full, fy, fx))
        # Whole numbers strictly inside the interval: on its edge libjpeg's
        # quantiser rounds away from zero, into the neighbouring k.
        lo, hi = np.floor((k - 0.5) * q) + 1, np.ceil((k + 0.5) * q) - 1
        out.append(np.clip(np.rint(c), lo, hi).astype(np.int16))
        stats.append(clamp_stats(c, k, q))
    return out, stats


def project_encoder(rgb, j):
    """The picture nearest the restored one that libjpeg's encoder would
    turn into the file's coefficients: each component's stored-resolution
    plane is clamped as in project(), and the change is spread back over
    the fy x fx cells it is the mean of, so chroma detail finer than the
    file stores stays as the network gave it. Float RGB. The intervals
    are narrowed by up to a level at each end: a coefficient left on the
    very edge is pushed out again by the rounding to 8-bit RGB about
    half the time."""
    h, w = rgb.shape[:2]
    planes = []
    for full, comp, (fy, fx) in zip(padded_planes(rgb, j), j["components"], factors(j)):
        q, k = steps(j, comp), comp["coefs"].astype(np.float64)
        low = stored(full, fy, fx)
        margin = np.minimum(1.0, q / 4)
        moved = block_idct(np.clip(block_dct(low), (k - 0.5) * q + margin, (k + 0.5) * q - margin)) - low
        planes.append((full + np.repeat(np.repeat(moved, fy, axis=0), fx, axis=1))[:h, :w])
    return to_rgb(*planes) if len(planes) == 3 else np.repeat(planes[0][..., None], 3, axis=2)


def unit_jpeg(j, coefs):
    """A jpegcoef dict holding `coefs` with steps of 1."""
    return {"width": j["width"], "height": j["height"],
            "tables": [np.ones((8, 8), np.uint16), None, None, None],
            "components": [{"h": c["h"], "v": c["v"], "table": 0, "coefs": p} for c, p in zip(j["components"], coefs)]}


def dequantised(j):
    return [c["coefs"].astype(np.float64) * steps(j, c) for c in j["components"]]


def quantise(c, q):
    """libjpeg's quantiser: half a step added to the magnitude, the
    division rounded down."""
    return np.sign(c) * np.floor((np.abs(c) + np.floor(q / 2)) / q)


def luma_chroma(per_component):
    """[(matches, total)] per component as (luma share, chroma share)."""
    def share(parts):
        total = sum(p[1] for p in parts)
        return sum(p[0] for p in parts) / total if total else float("nan")
    return share(per_component[:1]), share(per_component[1:])


def in_source_layout(src, out, eight_bit):
    """A restored JPEG's unquantised coefficients per component, in the
    source's layout. jpegQS at its highest level writes the chroma at
    full resolution where the source stores it halved: such a plane is
    averaged down as an encoder would, and transformed again. eight_bit
    puts every plane through a decoder's rounding and clipping first."""
    result = []
    for v, c, (sy, sx), (oy, ox) in zip(dequantised(out), src["components"], factors(src), factors(out)):
        if (sy, sx) == (oy, ox) and not eight_bit:
            result.append(v)
            continue
        plane = block_idct(v)
        if eight_bit:
            plane = np.clip(np.rint(plane), 0, 255)
        if (sy, sx) != (oy, ox):
            fy, fx = sy // oy, sx // ox
            hb, wb = c["coefs"].shape[:2]
            plane = plane[:-(-src["height"] // oy), :-(-src["width"] // ox)]
            plane = stored(np.pad(plane, ((0, hb * 8 * fy - plane.shape[0]), (0, wb * 8 * fx - plane.shape[1])), mode="edge"), fy, fx)
        result.append(np.rint(block_dct(plane)))
    return result


def check_file(src, out, eight_bit=False):
    """The share of a restored JPEG's coefficients that quantise to the
    source's with the source's tables."""
    return luma_chroma([(int((quantise(v, steps(src, c)) == c["coefs"]).sum()), v.size)
                        for v, c in zip(in_source_layout(src, out, eight_bit), src["components"])])


def check_planes8(src, out):
    """check_file after a decoder's sample precision: the planes rounded
    to 8 bits and clipped to 0-255 before they are transformed again."""
    return check_file(src, out, eight_bit=True)


def pil_tables(j):
    """The file's tables as Pillow's qtables argument takes them."""
    order = sorted({c["table"] for c in j["components"]})
    return [[int(x) for x in j["tables"][t].reshape(64)] for t in order]


def check_reencode(src, rgb8, exe):
    """The share of the source's coefficients that libjpeg's own encoder
    gives back from a method's final RGB, with the source's tables and
    sampling."""
    fy, fx = factors(src)[-1] if len(src["components"]) == 3 else (1, 1)
    sub = {(1, 1): 0, (1, 2): 1, (2, 2): 2}.get((fy, fx))
    if sub is None or len(src["components"]) != 3:
        return float("nan"), float("nan")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "a.jpg")
        Image.fromarray(rgb8).save(path, "JPEG", qtables=pil_tables(src), subsampling=sub)
        again = jpegcoef.read_jpeg(path, exe)
    return luma_chroma([(int((a["coefs"] == c["coefs"]).sum()), c["coefs"].size)
                        for a, c in zip(again["components"], src["components"])])


def crop_jpeg(j, x, y, w, h):
    """The file's own coefficients for a window whose corner is on the
    grid of its largest blocks (16 px for 4:2:0)."""
    comps = []
    vmax = max(c["v"] for c in j["components"])
    hmax = max(c["h"] for c in j["components"])
    for c, (fy, fx) in zip(j["components"], factors(j)):
        by, bx = y // (8 * fy), x // (8 * fx)
        hb, wb = -(-(-(-h * c["v"] // vmax)) // 8), -(-(-(-w * c["h"] // hmax)) // 8)
        comps.append({"h": c["h"], "v": c["v"], "table": c["table"], "coefs": c["coefs"][by:by + hb, bx:bx + wb].copy()})
    return {"width": w, "height": h, "tables": j["tables"], "components": comps}


def load_rgb(path):
    return np.asarray(Image.open(path).convert("RGB"))


def open_original(path):
    """A set's original as study_set.py turned it into the set's JPEGs:
    transparency over white. Dropping the alpha channel instead shows
    the colours stored under the transparent pixels, and the JPEG is
    then measured against a picture it was not made from (the check's
    `original` row catches that: it falls below 100 %)."""
    im = Image.open(path)
    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        return Image.alpha_composite(Image.new("RGBA", rgba.size, (255, 255, 255, 255)), rgba).convert("RGB")
    return im.convert("RGB")


def to8(a):
    return np.clip(np.rint(a), 0, 255).astype(np.uint8)


def write_tsv(path, cols, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, cols, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def read_tsv(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


# ------------------------------------------------------------------ networks

def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Tiles:
    """Runs a network over a picture in overlapping tiles whose corners
    sit on the 16 px grid, so every tile sees the JPEG's blocks where a
    whole picture would; the overlaps are cross-faded. A tile the GPU
    reports no memory for is tried again after a wait, and runs on the
    CPU when the GPU stays full. Small tiles keep the memory a shared GPU
    must find small: under Windows a full GPU rarely reports it, it pages
    into system memory and slows down instead."""

    def __init__(self, model, device, tile, overlap):
        import torch
        self.torch, self.model, self.device = torch, model.eval(), device
        if device != "cpu":
            try:
                self.model = model.to(device)
            except RuntimeError as e:
                if not self.no_memory(e):
                    raise
                self.device = "cpu"
        self.tile, self.overlap, self.cpu = tile, overlap, None
        self.on_gpu = self.on_cpu = 0

    def starts(self, n):
        if n <= self.tile:
            return [0]
        return list(range(0, n - self.tile, self.tile - self.overlap)) + [-(-(n - self.tile) // 16) * 16]

    def boxes(self, h, w):
        return [(y, x) for y in self.starts(h) for x in self.starts(w)]

    def no_memory(self, e):
        """Whether e says the GPU is full. PyTorch's allocator raises
        OutOfMemoryError; a refusal by the driver itself, which is what a
        GPU shared with other programs gives, arrives as the general
        accelerator error with the driver's text."""
        torch = self.torch
        return isinstance(e, torch.OutOfMemoryError) or (
            isinstance(e, getattr(torch, "AcceleratorError", ())) and "out of memory" in str(e))

    def call(self, fn, part):
        torch = self.torch
        if self.device != "cpu":
            # A full GPU is usually another program's peak: the tile waits
            # for it to pass before it takes the CPU, which is several
            # hundred times slower.
            for attempt in range(GPU_RETRIES + 1):
                try:
                    with torch.no_grad():
                        out = fn(self.model, part.to(self.device)).float().cpu()
                    self.on_gpu += 1
                    return out
                except RuntimeError as e:
                    if not self.no_memory(e):
                        raise
                    torch.cuda.empty_cache()
                    if attempt < GPU_RETRIES:
                        time.sleep(GPU_RETRY_WAIT)
        self.on_cpu += 1
        if self.cpu is None:
            import copy
            self.cpu = copy.deepcopy(self.model).to("cpu") if self.device != "cpu" else self.model
        with torch.no_grad():
            return fn(self.cpu, part)

    def ramp(self, n, before, after):
        r = self.torch.ones(n)
        edge = self.torch.arange(1, self.overlap + 1) / (self.overlap + 1)
        m = min(n, self.overlap)
        if before:
            r[:m] = edge[:m]
        if after:
            r[n - m:] = self.torch.minimum(r[n - m:], edge.flip(0)[self.overlap - m:])
        return r

    def run(self, fn, x):
        """x [1, C, H, W] on the CPU; fn(model, tile) -> a tile of the same size."""
        h, w = x.shape[-2:]
        out, weight = self.torch.zeros_like(x), self.torch.zeros(1, 1, h, w)
        for y, x0 in self.boxes(h, w):
            part = x[..., y:y + self.tile, x0:x0 + self.tile]
            ph, pw = part.shape[-2:]
            wy = self.ramp(ph, y > 0, y + ph < h)
            wx = self.ramp(pw, x0 > 0, x0 + pw < w)
            wgt = wy[:, None] * wx[None, :]
            out[..., y:y + ph, x0:x0 + pw] += self.call(fn, part) * wgt
            weight[..., y:y + ph, x0:x0 + pw] += wgt
        return out / weight


class Fbcnn:
    """FBCNN on a picture in 0-1, [H, W, C]. The network reads a quality
    from the picture and restores by it; over tiles it would read a
    different one in each, so the picture's quality is the median of three
    tiles' readings (the first, the middle and the last) and every tile
    is restored by that. `weights` names another file of the fbcnn folder
    than the model's own, such as fbcnn_gray_double.pth, the grey model
    trained on JPEGs saved twice."""

    def __init__(self, a, channels, weights=None):
        import torch
        self.torch = torch
        net = load_module("network_fbcnn", os.path.join(a.pylib, "fbcnn", "models", "network_fbcnn.py"))
        model = net.FBCNN(in_nc=channels, out_nc=channels, nc=[64, 128, 256, 512], nb=4, act_mode="R")
        weights = os.path.join(a.models, "fbcnn", weights or ("fbcnn_color.pth" if channels == 3 else "fbcnn_gray.pth"))
        model.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True), strict=True)
        self.tiles = Tiles(model, a.device, a.tile, a.overlap)

    def read_quality(self, x):
        def encoder(m, t):
            return m.qf_pred(m.m_body_encoder(m.m_down3(m.m_down2(m.m_down1(m.m_head(t))))))
        h, w = x.shape[-2:]
        tile = self.tiles.tile
        boxes = self.tiles.boxes(h, w)
        return statistics.median(float(self.tiles.call(encoder, x[..., y:y + tile, x0:x0 + tile]))
                                 for y, x0 in {boxes[0], boxes[len(boxes) // 2], boxes[-1]})

    def tensor(self, img):
        x = self.torch.from_numpy(np.ascontiguousarray(img, dtype=np.float32))
        return x[None, None] if x.ndim == 2 else x.permute(2, 0, 1)[None]

    def quality(self, img):
        """The quality read from the picture, 1-100, without restoring it."""
        return 100 * (1 - self.read_quality(self.tensor(img)))

    def __call__(self, img, quality=None):
        """-> the restored picture (float, clipped to 0-1) and the quality
        used, 1-100. FBCNN's own scale runs the other way (0 = best)."""
        torch, x = self.torch, self.tensor(img)
        qf = self.read_quality(x) if quality is None else 1 - quality / 100
        out = self.tiles.run(lambda m, t: m(t, torch.tensor([[qf]], dtype=torch.float32, device=t.device))[0], x)
        out = out.clamp(0, 1)[0].numpy()
        return (out[0] if img.ndim == 2 else out.transpose(1, 2, 0)), 100 * (1 - qf)


class Swinir:
    """SwinIR's colour JPEG model for one quality, on a picture in 0-1."""

    def __init__(self, a, quality):
        import torch
        self.torch = torch
        net = load_module("network_swinir", os.path.join(a.pylib, "swinir", "models", "network_swinir.py"))
        model = net.SwinIR(upscale=1, in_chans=3, img_size=126, window_size=7, img_range=255., depths=[6] * 6,
                           embed_dim=180, num_heads=[6] * 6, mlp_ratio=2, upsampler="", resi_connection="1conv")
        state = torch.load(os.path.join(a.models, "swinir", f"006_colorCAR_DFWB_s126w7_SwinIR-M_jpeg{quality}.pth"),
                           map_location="cpu", weights_only=True)
        model.load_state_dict(state.get("params", state), strict=True)
        # 224 is a multiple of the model's 7 px window and of the 16 px grid.
        self.tiles = Tiles(model, a.device, 224, 32)

    def __call__(self, img, quality=None):
        x = self.torch.from_numpy(np.ascontiguousarray(img, dtype=np.float32)).permute(2, 0, 1)[None]
        return self.tiles.run(lambda m, t: m(t), x).clamp(0, 1)[0].numpy().transpose(1, 2, 0), float("nan")


def save_projected(j, coefs, stem, exe):
    """Writes <stem>.jpg (steps of 1) and its decoding <stem>.png; returns
    the decoded RGB."""
    jpegcoef.write_jpeg(unit_jpeg(j, coefs), stem + ".jpg", exe)
    rgb = load_rgb(stem + ".jpg")
    Image.fromarray(rgb).save(stem + ".png")
    return rgb


def note(stem, **facts):
    """The facts of one method's run, written last: its presence marks the
    method as done."""
    with open(stem + ".json", "w", encoding="utf-8") as f:
        json.dump(facts, f)


def restore_colour(net, j, rgb, stem_free, stem_proj, exe, quality=None):
    """Network, then projection. -> the projected picture's decoded RGB,
    the quality the network used."""
    free, q = net(rgb.astype(np.float32) / 255, quality)
    if stem_free:
        Image.fromarray(to8(free * 255.0)).save(stem_free + ".png")
        note(stem_free, quality_read=q)
    coefs, stats = project(free.astype(np.float64) * 255, j)
    out = save_projected(j, coefs, stem_proj, exe)
    note(stem_proj, quality_read=q, clamp=stats)
    return free, out, q


def luma_plane(j):
    """The file's luma as a decoder's grey output: 8 bits, picture size."""
    return np.clip(np.rint(block_idct(dequantised(j)[0])), 0, 255)[:j["height"], :j["width"]]


def nets_one(folder, a, nets):
    """Every learned method still missing in one work folder."""
    src = os.path.join(folder, "src.jpg")
    j = jpegcoef.read_jpeg(src, a.jpegcoef)
    rgb = load_rgb(src)
    stem = lambda m: os.path.join(folder, m)  # noqa: E731
    done = lambda m: os.path.exists(stem(m) + ".json")  # noqa: E731
    name = os.path.basename(folder)
    quality = int(re.search(r"\.q(\d+)$", name).group(1))
    if not all(done(m) for m in ("fbcnn-free", "fbcnn-proj", "fbcnn-proj-enc")):
        fb = nets("fbcnn")
        free, first, q = restore_colour(fb, j, rgb, stem("fbcnn-free"), stem("fbcnn-proj"), a.jpegcoef)
        Image.fromarray(to8(project_encoder(free.astype(np.float64) * 255, j))).save(stem("fbcnn-proj-enc") + ".png")
        note(stem("fbcnn-proj-enc"), quality_read=q)
    for method, fixed in (("fbcnn-proj-x3", False), ("fbcnn-proj-x3qf", True)):
        if done(method) or not re.search(a.x3_only, name):
            continue
        fb = nets("fbcnn")
        cur, first_q = load_rgb(stem("fbcnn-proj") + ".png"), json.load(open(stem("fbcnn-proj") + ".json"))["quality_read"]
        read = []
        for _ in range(2):
            _, cur, q = restore_colour(fb, j, cur, None, stem(method), a.jpegcoef, first_q if fixed else None)
            read.append(q)
        facts = json.load(open(stem(method) + ".json"))
        note(stem(method), **dict(facts, qualities_read=read))
    if not done("fbcnngray-proj") and len(j["components"]) == 3 and re.search(a.gray_only, name):
        fg = nets("fbcnn-gray")
        y, q = fg(luma_plane(j).astype(np.float32) / 255)
        _, cb, cr = to_ycc(rgb.astype(np.float64))
        Image.fromarray(to8(to_rgb(y.astype(np.float64) * 255, cb, cr))).save(stem("fbcnngray-free") + ".png")
        note(stem("fbcnngray-free"), quality_read=q)
        coefs, stats = project(np.repeat(y[..., None].astype(np.float64) * 255, 3, axis=2), j, keep_chroma=True)
        save_projected(j, coefs, stem("fbcnngray-proj"), a.jpegcoef)
        note(stem("fbcnngray-proj"), quality_read=q, clamp=stats)
    if quality in SWINIR_FOR and not done("swinir-proj") and re.search(a.swinir_only, name):
        restore_colour(nets(f"swinir-{SWINIR_FOR[quality]}"), j, rgb, stem("swinir-free"), stem("swinir-proj"), a.jpegcoef)
    if not done("fbcnn-q10-proj") and re.search(a.q10_only, name):
        restore_colour(nets("fbcnn"), j, rgb, stem("fbcnn-q10-free"), stem("fbcnn-q10-proj"), a.jpegcoef, 10)


def net_factory(a):
    cache = {}

    def get(name):
        if name not in cache:
            cache[name] = (Fbcnn(a, 3) if name == "fbcnn" else Fbcnn(a, 1) if name == "fbcnn-gray"
                           else Swinir(a, int(name.split("-")[1])))
        return cache[name]
    get.loaded = cache
    return get


def spread(rows):
    """The files in an order that reaches every kind early, so that a run
    stopped half-way has covered the kinds evenly: one picture of each
    kind in turn, a kind's pictures taken from across its list (which is
    sorted by `edges`) rather than from one end, the planted example's
    picture first."""
    cases = {}
    for r in rows:
        cases.setdefault(r["kind"], [])
        if r["case"] not in cases[r["kind"]]:
            cases[r["kind"]].append(r["case"])
    turn = {}
    for kind, names in cases.items():
        # Bit-reversed positions: 0, 8, 4, 12, 2 ... of 16.
        by_reach = sorted(range(len(names)), key=lambda n: int(f"{n:016b}"[::-1], 2))
        if PLANTED[0] in names:
            by_reach.remove(names.index(PLANTED[0]))
            by_reach.insert(0, names.index(PLANTED[0]))
        turn.update({(kind, names[n]): t for t, n in enumerate(by_reach)})
    return sorted(rows, key=lambda r: turn[(r["kind"], r["case"])])


def cmd_nets(a):
    nets = net_factory(a)
    ids = [r["id"] for r in spread(read_tsv(os.path.join(a.out, "files.tsv"))) if re.search(a.only, r["id"])]
    for n, i in enumerate(ids, 1):
        t0 = time.time()
        nets_one(os.path.join(a.work, i), a, nets)
        print(f"nets {n}/{len(ids)} {i} {time.time() - t0:.0f} s; tiles so far on the GPU "
              f"{sum(m.tiles.on_gpu for m in nets.loaded.values())}, "
              f"on the CPU {sum(m.tiles.on_cpu for m in nets.loaded.values())}", flush=True)


def cmd_restore(a):
    nets = net_factory(a)
    j = jpegcoef.read_jpeg(a.src, a.jpegcoef)
    rgb = load_rgb(a.src)
    stem = os.path.splitext(a.dst)[0]
    cur, grey = rgb, a.net == "fbcnn-gray"
    for n in range(a.passes or 1):
        if grey:
            free, q = nets(a.net)(luma_plane(j).astype(np.float32) / 255, a.qf)
            _, cb, cr = to_ycc(rgb.astype(np.float64))
            coefs, stats = project(np.repeat(free[..., None].astype(np.float64) * 255, 3, axis=2), j, keep_chroma=True)
            free = to_rgb(free.astype(np.float64) * 255, cb, cr) / 255
        else:
            free, q = nets(a.net)(cur.astype(np.float32) / 255, a.qf)
            coefs, stats = project(free.astype(np.float64) * 255, j)
        if a.free and n == 0:
            Image.fromarray(to8(free * 255.0)).save(a.free)
        jpegcoef.write_jpeg(unit_jpeg(j, coefs), a.dst, a.jpegcoef)
        cur = load_rgb(a.dst)
        print(f"pass {n + 1}: quality read {q:.0f}; outside their interval before the clamp: " + ", ".join(
            f"{name} {100 * s['outside']:.1f} % ({s['moved_rms']:.2f} levels RMS)"
            for name, s in zip(("Y", "Cb", "Cr"), stats) if s))
    out = jpegcoef.read_jpeg(a.dst, a.jpegcoef)
    for name, (luma, chroma) in (("file", check_file(j, out)), ("planes8", check_planes8(j, out))):
        print(f"check {name}: luma {100 * luma:.4f} %, chroma {100 * chroma:.4f} % of the coefficients quantise to the source's")
    print(f"written {a.dst} ({stem})")


# ------------------------------------------------------------------- select

def faint_mask(rgb):
    """detail_kept.py's isolated faint detail of an original."""
    sys.path.insert(0, HERE)
    import detail_kept as dk
    from scipy.ndimage import maximum_filter
    _, _, vis, amp = dk.split_map(rgb, rgb)
    lo, hi = dk.BANDS[0][1], dk.BANDS[0][2]
    return vis & (amp >= lo) & (amp < hi) & (maximum_filter(amp, 5) < hi)


def window(size, side):
    """The crop's side along one axis: the whole picture, or `side`."""
    return size if size <= side else side


def richest(mask, w, h):
    """The w x h window on the 16 px grid holding the most of `mask`."""
    s = np.zeros((mask.shape[0] + 1, mask.shape[1] + 1), np.int64)
    s[1:, 1:] = mask.cumsum(0).cumsum(1)
    ys, xs = np.arange(0, mask.shape[0] - h + 1, 16), np.arange(0, mask.shape[1] - w + 1, 16)
    count = (s[ys + h][:, xs + w] - s[ys][:, xs + w] - s[ys + h][:, xs] + s[ys][:, xs])
    iy, ix = np.unravel_index(int(np.argmax(count)), count.shape)
    return int(xs[ix]), int(ys[iy]), int(count[iy, ix])


def evenly(items, n):
    if len(items) <= n:
        return list(items)
    return [items[round(i * (len(items) - 1) / (n - 1))] for i in range(n)]


def cmd_select(a):
    edges = {(r["kind"], r["id"]): float(r["edges"]) for r in read_tsv(os.path.join(a.root, "set-wide-selection.tsv"))}
    cases = []  # kind, case, folder (relative), original file, edges
    study = os.path.join(a.root, "set")
    for d in sorted(os.listdir(study)):
        if all(os.path.isfile(os.path.join(study, d, f)) for f in ("manifest.tsv", "original.png")):
            cases.append(("illustration", d, os.path.join("set", d), "original.png", float("nan")))
    wide = os.path.join(a.root, "set-wide")
    by_kind = {}
    for d in sorted(os.listdir(wide)):
        kind, _, ident = d.rpartition("-")
        folder = os.path.join(wide, d)
        orig = next((f for f in ("original.png", "original.jpg") if os.path.isfile(os.path.join(folder, f))), None)
        if orig and all(os.path.isfile(os.path.join(folder, f"jpeg-q{q}.jpg")) for q in QUALITIES):
            by_kind.setdefault(kind, []).append((edges.get((kind, ident), float("nan")), d, orig))
    for kind, found in sorted(by_kind.items()):
        found.sort()
        lossless = [f for f in found if f[2].endswith(".png")]
        chosen = evenly(lossless, a.per_kind)
        chosen += evenly([f for f in found if not f[2].endswith(".png")], a.per_kind - len(chosen)) if len(chosen) < a.per_kind else []
        cases += [(kind, d, os.path.join("set-wide", d), orig, e) for e, d, orig in sorted(chosen)]
    rows = []
    for kind, case, folder, orig, e in cases:
        rgb = np.asarray(open_original(os.path.join(a.root, folder, orig)))
        mask = faint_mask(rgb)
        hh, ww = mask.shape
        crops = []
        if kind == "illustration":
            # Plan 08's crop: central, square, at most 1024 px, on the 16 px grid.
            side = min(1024, ww, hh) // 16 * 16
            x, y = (ww - side) // 2 // 16 * 16, (hh - side) // 2 // 16 * 16
            crops.append(("centre", x, y, side, side, int(mask[y:y + side, x:x + side].sum())))
        w, h = window(ww, a.side), window(hh, a.side)
        x, y, n = richest(mask, w, h)
        crops.append(("faint", x, y, w, h, n))
        for crop, x, y, w, h, n in crops:
            qs = list(QUALITIES) + ([PLANTED[2]] if (case, crop) == PLANTED[:2] else [])
            for q in sorted(qs):
                # A quality the set has no file of is saved from the crop
                # when the work folder is prepared.
                jpg = os.path.join(folder, f"jpeg-q{q}.jpg")
                rows.append({"id": f"{case}.{crop}.q{q}", "kind": kind, "case": case, "crop": crop, "quality": q,
                             "original": os.path.join(folder, orig),
                             "jpeg": jpg if os.path.isfile(os.path.join(a.root, jpg)) else "",
                             "x": x, "y": y, "w": w, "h": h, "faint_px": n, "edges": e})
        print(kind, case, [c[:5] for c in crops], flush=True)
    os.makedirs(a.out, exist_ok=True)
    write_tsv(os.path.join(a.out, "files.tsv"),
              ["id", "kind", "case", "crop", "quality", "original", "jpeg", "x", "y", "w", "h", "faint_px", "edges"], rows)
    print(len(rows), "files")


# ------------------------------------------------------------------ compare

def prepare(r, a):
    folder = os.path.join(a.work, r["id"])
    if os.path.exists(os.path.join(folder, "plain.png")):
        return
    os.makedirs(folder, exist_ok=True)
    x, y, w, h = (int(r[c]) for c in "xywh")
    orig = open_original(os.path.join(a.root, r["original"]))
    whole = (x, y, w, h) == (0, 0, orig.width, orig.height)
    crop = orig if whole else orig.crop((x, y, x + w, y + h))
    crop.save(os.path.join(folder, "orig.png"))
    src = os.path.join(folder, "src.jpg")
    if not r["jpeg"]:
        crop.save(src, quality=int(r["quality"]), subsampling=2)
    elif whole:
        shutil.copyfile(os.path.join(a.root, r["jpeg"]), src)
    else:
        jpegcoef.write_jpeg(crop_jpeg(jpegcoef.read_jpeg(os.path.join(a.root, r["jpeg"]), a.jpegcoef), x, y, w, h),
                            src, a.jpegcoef)
    Image.open(src).convert("RGB").save(os.path.join(folder, "plain.png"))


def classic(r, a):
    """jpegQS and jpeg2png on one file, two threads each: several files
    run at once (--jobs), and on a busy machine more threads than free
    cores make both slower. The thread count doesn't change their output."""
    folder = os.path.join(a.work, r["id"])
    src = os.path.join(folder, "src.jpg")
    for name, level in (("jpegqs-q3n3", "3"), ("jpegqs-q6n3", "6")):
        out = os.path.join(folder, name)
        if not os.path.exists(out + ".png"):
            subprocess.run([a.jpegqs, "-q", level, "-n", "3", "-i", "0", "-t", "2", src, out + ".jpg"],
                           check=True, capture_output=True)
            Image.open(out + ".jpg").convert("RGB").save(out + ".png")
    out = os.path.join(folder, "jpeg2png.png")
    if not os.path.exists(out):
        # Written under another name first: an interrupted run must not
        # leave a partial picture that the next run takes for done.
        part = os.path.join(folder, "jpeg2png.part.png")
        subprocess.run([a.jpeg2png, src, "-o", part, "-f", "-q"], check=True, capture_output=True,
                       env=dict(os.environ, OMP_NUM_THREADS="2"))
        os.replace(part, out)
    return r["id"]


def check_one(args):
    i, work, exe = args
    folder = os.path.join(work, i)
    src = jpegcoef.read_jpeg(os.path.join(folder, "src.jpg"), exe)
    rows = []
    for m in ("original",) + METHODS:
        png = os.path.join(folder, ("orig" if m == "original" else m) + ".png")
        if not os.path.exists(png):
            continue
        row = {"id": i, "method": m}
        row["reencode_luma"], row["reencode_chroma"] = check_reencode(src, load_rgb(png), exe)
        jpg = os.path.join(folder, ("src" if m == "plain" else m) + ".jpg")
        if m != "original" and os.path.exists(jpg):
            out = jpegcoef.read_jpeg(jpg, exe)
            row["file_luma"], row["file_chroma"] = check_file(src, out)
            row["planes8_luma"], row["planes8_chroma"] = check_planes8(src, out)
        row["coefs_luma"] = src["components"][0]["coefs"].size
        row["coefs_chroma"] = sum(c["coefs"].size for c in src["components"][1:])
        facts = os.path.join(folder, m + ".json")
        if os.path.exists(facts):
            with open(facts, encoding="utf-8") as f:
                facts = json.load(f)
            row["quality_read"] = facts.get("quality_read")
            clamp = [s for s in facts.get("clamp") or [] if s]
            if clamp:
                row["outside_luma"], row["outside_luma_zero"], row["outside_luma_nonzero"], row["moved_luma_rms"] = (
                    clamp[0][k] for k in ("outside", "outside_zero", "outside_nonzero", "moved_rms"))
                if len(clamp) > 1:
                    row["outside_chroma"] = float(np.mean([s["outside"] for s in clamp[1:]]))
                    row["moved_chroma_rms"] = float(np.sqrt(np.mean([s["moved_rms"] ** 2 for s in clamp[1:]])))
        rows.append(row)
    return rows


CHECK_COLS = ["id", "method", "coefs_luma", "coefs_chroma", "file_luma", "file_chroma", "planes8_luma", "planes8_chroma",
              "reencode_luma", "reencode_chroma", "quality_read", "outside_luma", "outside_luma_zero",
              "outside_luma_nonzero", "moved_luma_rms", "outside_chroma", "moved_chroma_rms"]


def planted_mask(orig):
    """The faint 1 px line of plan 08's example inside its window: the
    pixels its metric test pastes over."""
    from scipy.ndimage import binary_dilation, maximum_filter, minimum_filter
    luma = 0.299 * orig[..., 0] + 0.587 * orig[..., 1] + 0.114 * orig[..., 2]
    line = (luma > 50) & (luma < 66) & (minimum_filter(luma, 7) > 40) & (maximum_filter(luma, 7) < 100)
    box = np.zeros_like(line)
    box[12:44, 19:39] = True
    return binary_dilation(line & box, iterations=2) & (minimum_filter(luma, 3) > 40)


def measure_one(args):
    """One method's measures on one file, or nothing when its picture
    can't be read yet (a later run measures what is missing)."""
    try:
        return measure(*args)
    except (OSError, SyntaxError, ValueError, AttributeError) as e:
        print(f"not measured: {args[0]} {args[1]}: {e}", flush=True)
        return None, None


def measure(i, m, work, libjxl, planted):
    sys.path.insert(0, HERE)
    import detail_kept as dk
    folder = os.path.join(work, i)
    ref, test = os.path.join(folder, "orig.png"), os.path.join(folder, m + ".png")
    o, p = load_rgb(ref), load_rgb(test)
    row = {"id": i, "method": m}
    mse = float(np.mean((o.astype(np.float64) - p) ** 2))
    row["psnr"] = 10 * np.log10(255 ** 2 / mse) if mse else float("inf")
    ba = subprocess.run([os.path.join(libjxl, "butteraugli_main.exe"), ref, test, "--intensity_target", "400"],
                        capture_output=True, text=True)
    row["ba_max"] = float(ba.stdout.split()[0])
    row["ba_3norm"] = float(re.search(r"3-norm:\s*([0-9.]+)", ba.stdout).group(1))
    s2 = subprocess.run([os.path.join(libjxl, "ssimulacra2.exe"), ref, test], capture_output=True, text=True)
    row["ssimulacra2"] = float(s2.stdout.split()[-1])
    beta, added, vis, amp = dk.split_map(o, p)
    kept = np.clip(beta, 0, 1)
    s = (kept * amp) ** 2
    legible = kept * s / (s + added * added + 1e-9)
    for name, (k, ad, lg, n) in dk.bands(o, p).items():
        row.update({f"{name}_kept": k, f"{name}_added": ad, f"{name}_legible": lg, f"{name}_px": n})
    line = None
    if planted:
        x0, y0, x1, y1 = PLANTED_WINDOW
        sel = planted_mask(o[y0:y1, x0:x1])
        cut = lambda v: v[y0:y1, x0:x1][sel]  # noqa: E731
        line = {"id": i, "method": m, "kept": float(cut(kept).mean()), "legible": float(cut(legible).mean()),
                "added": float(cut(added).mean()), "px": int(sel.sum())}
    return row, line


ZEROED_COLS = ["id", "method", "zero_blocks"] + [f"{part}_{m}" for part in ("zeroed", "partial", "lost")
                                                 for m in ("px", "kept", "legible", "added")]


def zeroed_one(args):
    """detail_kept's faint band of one file, split by whether the file's
    luma block under the pixel has any AC coefficient left, for each
    method in `methods`."""
    i, methods, work, exe = args
    sys.path.insert(0, HERE)
    import detail_kept as dk
    from scipy.ndimage import uniform_filter
    folder = os.path.join(work, i)
    o = load_rgb(os.path.join(folder, "orig.png"))
    luma = jpegcoef.read_jpeg(os.path.join(folder, "src.jpg"), exe)["components"][0]["coefs"]
    flat = np.abs(luma).reshape(luma.shape[0], luma.shape[1], 64)[..., 1:].sum(axis=-1) == 0
    flat_px = np.repeat(np.repeat(flat, 8, axis=0), 8, axis=1)[:o.shape[0], :o.shape[1]]
    faint = faint_mask(o)
    plain_kept = np.clip(dk.split_map(o, load_rgb(os.path.join(folder, "plain.png")))[0], 0, 1)
    gone = uniform_filter(plain_kept, 9) < 0.15
    rows = []
    for m in methods:
        try:
            beta, added, _, amp = dk.split_map(o, load_rgb(os.path.join(folder, m + ".png")))
        except (OSError, SyntaxError, ValueError, AttributeError) as e:
            print(f"not measured: {i} {m}: {e}", flush=True)
            continue
        kept = np.clip(beta, 0, 1)
        sig = (kept * amp) ** 2
        legible = kept * sig / (sig + added * added + 1e-9)
        row = {"id": i, "method": m, "zero_blocks": float(flat.mean())}
        for part, sel in (("zeroed", faint & flat_px), ("partial", faint & ~flat_px), ("lost", faint & gone & (amp >= 0.75))):
            n = int(sel.sum())
            row[f"{part}_px"] = n
            for name, v in (("kept", kept), ("legible", legible), ("added", added)):
                row[f"{part}_{name}"] = float(v[sel].mean()) if n else float("nan")
        rows.append(row)
    return rows


def cmd_compare(a):
    rows = [r for r in read_tsv(os.path.join(a.out, "files.tsv")) if re.search(a.only, r["id"])]
    stages = a.stages.split(",")
    if "prepare" in stages:
        for r in rows:
            prepare(r, a)
        print("prepared", len(rows), flush=True)
    if "classic" in stages:
        with concurrent.futures.ThreadPoolExecutor(a.jobs) as threads:
            for n, i in enumerate(threads.map(lambda r: classic(r, a), rows), 1):
                print(f"classic {n}/{len(rows)} {i}", flush=True)
    if "nets" in stages:
        # -I -B: this stage imports the downloaded network definitions.
        cmd = [a.torch_python, "-I", "-B", os.path.abspath(__file__), "nets", "--out", a.out, "--work", a.work,
               "--jpegcoef", a.jpegcoef, "--models", a.models, "--pylib", a.pylib, "--only", a.only,
               "--device", a.device, "--x3-only", a.x3_only, "--gray-only", a.gray_only,
               "--swinir-only", a.swinir_only, "--q10-only", a.q10_only,
               "--tile", str(a.tile), "--overlap", str(a.overlap)]
        subprocess.run(cmd, check=True)
    ids = [r["id"] for r in rows]
    with concurrent.futures.ProcessPoolExecutor(a.jobs) as pool:
        if "check" in stages:
            path = os.path.join(a.out, "projection-check.tsv")
            keep = [r for r in read_tsv(path) if r["id"] not in set(ids)]
            new = [row for part in pool.map(check_one, [(i, a.work, a.jpegcoef) for i in ids]) for row in part]
            write_tsv(path, CHECK_COLS, sorted(keep + new, key=lambda r: (r["id"], r["method"])))
            print("checked", len(ids), flush=True)
        if "measure" in stages:
            path, line_path = os.path.join(a.out, "metrics.tsv"), os.path.join(a.out, "planted-line.tsv")
            have = {(r["id"], r["method"]): r for r in read_tsv(path)}
            lines = {(r["id"], r["method"]): r for r in read_tsv(line_path)}
            # A learned method's picture counts once its .json, written
            # last, is there: the networks may still be running.
            todo = [(i, m, a.work, a.libjxl, i.startswith(f"{PLANTED[0]}.{PLANTED[1]}.")) for i in ids for m in METHODS
                    if (i, m) not in have and os.path.exists(os.path.join(a.work, i, m + (".json" if m in LEARNED else ".png")))]
            for n, (row, line) in enumerate(pool.map(measure_one, todo), 1):
                if row:
                    have[(row["id"], row["method"])] = row
                if line:
                    lines[(line["id"], line["method"])] = line
                if n % 50 == 0 or n == len(todo):
                    write_tsv(path, ["id", "method"] + METRIC_COLS, [have[k] for k in sorted(have)])
                    write_tsv(line_path, ["id", "method", "kept", "legible", "added", "px"], [lines[k] for k in sorted(lines)])
                    print(f"measured {n}/{len(todo)}", flush=True)
        if "zeroed" in stages:
            path = os.path.join(a.out, "faint-zeroed.tsv")
            have = {(r["id"], r["method"]): r for r in read_tsv(path)}
            todo = []
            for i in ids:
                missing = [m for m in METHODS if (i, m) not in have
                           and os.path.exists(os.path.join(a.work, i, m + (".json" if m in LEARNED else ".png")))]
                if missing:
                    todo.append((i, missing, a.work, a.jpegcoef))
            for n, rows_ in enumerate(pool.map(zeroed_one, todo), 1):
                have.update({(r["id"], r["method"]): r for r in rows_})
                if n % 20 == 0 or n == len(todo):
                    write_tsv(path, ZEROED_COLS, [have[k] for k in sorted(have)])
                    print(f"zeroed {n}/{len(todo)}", flush=True)


# ---------------------------------------------------------------------- iqa

def cmd_iqa(a):
    import piq
    import torch
    torch.set_grad_enabled(False)
    dists = piq.DISTS(reduction="none")
    pieapp = piq.PieAPP(reduction="none", stride=27, data_range=1.0)
    t = lambda p: torch.from_numpy(load_rgb(p).copy()).permute(2, 0, 1)[None].float() / 255.0  # noqa: E731
    path = os.path.join(a.out, "iqa.tsv")
    have = {(r["id"], r["method"]): r for r in read_tsv(path)}
    ids = [r["id"] for r in read_tsv(os.path.join(a.out, "files.tsv")) if re.search(a.only, r["id"])]
    for n, i in enumerate(ids, 1):
        ref = t(os.path.join(a.work, i, "orig.png"))
        for m in a.methods.split(","):
            test = os.path.join(a.work, i, m + ".png")
            if (i, m) in have or not os.path.exists(test):
                continue
            x = t(test)
            have[(i, m)] = {"id": i, "method": m, "dists": float(dists(x, ref)), "pieapp": float(pieapp(x, ref))}
        write_tsv(path, ["id", "method", "dists", "pieapp"], [have[k] for k in sorted(have)])
        print(f"iqa {n}/{len(ids)} {i}", flush=True)


# ------------------------------------------------------------------- report

def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float("nan")


def med(values):
    values = [v for v in values if v == v]
    return statistics.median(values) if values else float("nan")


def cmd_report(a):
    files = {r["id"]: r for r in read_tsv(os.path.join(a.out, "files.tsv"))}
    metrics = {(r["id"], r["method"]): r for r in read_tsv(os.path.join(a.out, "metrics.tsv"))}
    for r in read_tsv(os.path.join(a.out, "iqa.tsv")):
        if (r["id"], r["method"]) in metrics:
            metrics[(r["id"], r["method"])].update(dists=r["dists"], pieapp=r["pieapp"])
    checks = read_tsv(os.path.join(a.out, "projection-check.tsv"))
    cols = METRIC_COLS + ["dists", "pieapp"]
    ids = sorted({i for i, _ in metrics})
    print(f"{len(ids)} files measured, {len({files[i]['case'] for i in ids})} pictures; methods per file: "
          f"{min(sum((i, m) in metrics for m in METHODS) for i in ids)}-{max(sum((i, m) in metrics for m in METHODS) for i in ids)}")

    print("\nProjection check: the share of coefficients that give the source's back (all files pooled), luma / chroma")
    print(f"  {'method':17} {'files':>5}  {'file':>19}  {'planes8':>19}  {'reencode':>19}  worst file (file check)")
    for m in ("original",) + METHODS:
        rs = [r for r in checks if r["method"] == m and r["id"] in files]
        if not rs:
            continue

        def pooled(col, part):
            use = [r for r in rs if r.get(f"{col}_{part}") not in ("", None)]
            total = sum(int(r[f"coefs_{part}"]) for r in use)
            return 100 * sum(fnum(r[f"{col}_{part}"]) * int(r[f"coefs_{part}"]) for r in use) / total if total else float("nan")
        cells = [f"{pooled(c, 'luma'):8.4f} / {pooled(c, 'chroma'):8.4f}" for c in ("file", "planes8", "reencode")]
        worst = [min(fnum(r[f"file_{p}"]) for r in rs) for p in ("luma", "chroma")]
        print(f"  {m:17} {len(rs):5}  " + "  ".join(cells) + f"  {100 * worst[0]:.4f} / {100 * worst[1]:.4f}")

    control = [r["id"] for r in checks if r["method"] == "original" and r["id"] in files
               and min(fnum(r["reencode_luma"]), fnum(r["reencode_chroma"])) < 1]
    print(f"  files whose original does not give the source's coefficients back exactly (the reference is not the picture "
          f"the JPEG was made from): {len(control)}" + (": " + ", ".join(control) if control else ""))

    print("\nWhat the clamp moves (median over files): the share of the network's coefficients outside the file's intervals, luma")
    for m in ("fbcnn-proj", "fbcnngray-proj", "swinir-proj", "fbcnn-q10-proj"):
        for q in sorted({int(files[r["id"]]["quality"]) for r in checks if r["method"] == m and r["id"] in files}):
            rs = [r for r in checks if r["method"] == m and r["id"] in files and int(files[r["id"]]["quality"]) == q]
            print(f"  {m:15} q{q}: all {100 * med(fnum(r['outside_luma']) for r in rs):5.1f} %, "
                  f"zero in the file {100 * med(fnum(r['outside_luma_zero']) for r in rs):5.1f} %, "
                  f"non-zero {100 * med(fnum(r['outside_luma_nonzero']) for r in rs):5.1f} %, "
                  f"moved {med(fnum(r['moved_luma_rms']) for r in rs):.2f} levels RMS; chroma {100 * med(fnum(r['outside_chroma']) for r in rs):5.1f} % "
                  f"({len(rs)} files; quality read {med(fnum(r['quality_read']) for r in rs):.0f})")

    summary = []
    groups = [("all", lambda r: True)] + [(k, lambda r, k=k: r["kind"] == k) for k in sorted({r["kind"] for r in files.values()})]
    for gname, test in groups:
        for q in sorted({int(r["quality"]) for r in files.values()}):
            use = [i for i in ids if test(files[i]) and int(files[i]["quality"]) == q]
            for m in METHODS:
                have = [metrics[(i, m)] for i in use if (i, m) in metrics]
                if have:
                    summary.append(dict({"group": gname, "quality": q, "method": m, "files": len(have)},
                                        **{c: f"{med(fnum(r.get(c)) for r in have):.4f}" for c in cols}))
    write_tsv(os.path.join(a.out, "summary.tsv"), ["group", "quality", "method", "files"] + cols, summary)
    shown = ("psnr", "ssimulacra2", "ba_3norm", "ba_max", "faint_kept", "faint_legible", "faint_added",
             "medium_kept", "medium_legible", "medium_added", "strong_legible", "dists", "pieapp")
    for gname in [g[0] for g in groups]:
        print(f"\nMedians over the files, {gname}")
        for q in sorted({s["quality"] for s in summary if s["group"] == gname}):
            rs = [s for s in summary if s["group"] == gname and s["quality"] == q]
            print(f"  q{q}  {'':17}" + "".join(f"{c.replace('_legible', '_leg').replace('ssimulacra2', 'ssim2'):>12}" for c in shown))
            for s in rs:
                print(f"    {s['method']:17}{s['files']:>3}" + "".join(f"{fnum(s[c]):12.3f}" for c in shown))

    # Paired: per file, is the first method better than the second?
    pairs = [(x, y) for x in ("fbcnn-proj", "fbcnn-free", "fbcnn-proj-enc", "fbcnngray-proj", "fbcnn-proj-x3", "fbcnn-proj-x3qf", "swinir-proj")
             for y in ("plain", "jpegqs-q3n3", "jpegqs-q6n3", "jpeg2png")]
    pairs += [("fbcnn-proj", "fbcnn-free"), ("fbcnn-proj-enc", "fbcnn-free"), ("swinir-proj", "swinir-free"), ("fbcnngray-proj", "fbcnngray-free"),
              ("fbcnn-q10-proj", "fbcnn-q10-free"), ("fbcnn-q10-proj", "plain"), ("fbcnn-q10-proj", "fbcnn-proj"),
              ("fbcnn-proj-enc", "fbcnn-proj"), ("fbcnn-proj-x3", "fbcnn-proj"), ("fbcnn-proj-x3qf", "fbcnn-proj"),
              ("fbcnngray-proj", "fbcnn-proj"), ("swinir-proj", "fbcnn-proj"), ("jpegqs-q3n3", "plain"), ("jpeg2png", "plain")]
    wins = []
    for x, y in pairs:
        for gname, test in groups:
            both = [i for i in ids if test(files[i]) and (i, x) in metrics and (i, y) in metrics]
            if not both:
                continue
            row = {"first": x, "second": y, "group": gname, "files": len(both)}
            for c in cols:
                vals = [(fnum(metrics[(i, x)].get(c)), fnum(metrics[(i, y)].get(c))) for i in both]
                vals = [(u, v) for u, v in vals if u == u and v == v]
                better = sum((u > v) if c in HIGHER else (u < v) for u, v in vals)
                row[c] = f"{better}/{len(vals)}"
                row[c + "_median_diff"] = f"{med(u - v for u, v in vals):.4f}"
            wins.append(row)
    wcols = [c for c in cols if not c.endswith("_px")]
    write_tsv(os.path.join(a.out, "wins.tsv"), ["first", "second", "group", "files"] + [x for c in wcols for x in (c, c + "_median_diff")], wins)
    print("\nPaired over the files: files where the first is better / files compared, and the median difference first - second."
          "\nAll kinds for every pair; each kind for the projected FBCNN against the classic methods and the free network")
    for w in wins:
        if w["group"] == "all" or (w["first"] == "fbcnn-proj" and w["second"] in ("plain", "jpegqs-q3n3", "jpeg2png", "fbcnn-free")):
            print(f"  {w['first']:16} vs {w['second']:12} {w['group']:12} n={w['files']:3}  " + "  ".join(
                f"{c.replace('_legible', '_leg').replace('ssimulacra2', 'ssim2')} {w[c]} ({fnum(w[c + '_median_diff']):+.3f})"
                for c in ("psnr", "ssimulacra2", "ba_3norm", "ba_max", "faint_kept", "faint_legible", "faint_added", "medium_legible", "strong_legible")))

    zeroed = {(r["id"], r["method"]): r for r in read_tsv(os.path.join(a.out, "faint-zeroed.tsv")) if r["id"] in files}
    if zeroed:
        print("\nFaint detail by what the file kept of it: in luma blocks with every AC coefficient zero / in the other blocks."
              "\nMedians over the files with at least 200 such pixels in each part: kept, legible, added; and the same for"
              "\nthe lost part (0.75 L* and up, where the plain decoding keeps under 0.15 of it over 9 px)")
        for q in sorted({int(files[i]["quality"]) for i, _ in zeroed}):
            use = [i for i in ids if int(files[i]["quality"]) == q]
            print(f"  q{q} (blocks with no AC left: median {100 * med(fnum(zeroed[(i, 'plain')]['zero_blocks']) for i in use if (i, 'plain') in zeroed):.0f} % of the luma blocks)")
            for m in METHODS:
                rs = [zeroed[(i, m)] for i in use if (i, m) in zeroed
                      and min(int(zeroed[(i, m)]["zeroed_px"]), int(zeroed[(i, m)]["partial_px"])) >= 200]
                if rs:
                    cell = lambda part, of=None: " ".join(  # noqa: E731
                        f"{med(fnum(r[f'{part}_{c}']) for r in (rs if of is None else of)):.3f}" for c in ("kept", "legible", "added"))
                    lost = [r for r in rs if int(r["lost_px"]) >= 200]
                    print(f"    {m:17}{len(rs):>4}   zeroed {cell('zeroed')}   partial {cell('partial')}   lost {cell('lost', lost)} (n={len(lost)})")
        for part in ("zeroed", "lost"):
            print(f"  Paired, the {part} part (files with at least 200 such pixels): files where the first has the higher figure / "
                  "files compared, all kinds and each kind")
            for x, y in (("fbcnn-proj", "plain"), ("fbcnn-proj", "jpegqs-q3n3"), ("fbcnn-proj", "jpegqs-q6n3"),
                         ("fbcnn-proj", "jpeg2png"), ("fbcnn-free", "fbcnn-proj"),
                         ("fbcnn-proj-enc", "fbcnn-proj"), ("fbcnn-free", "fbcnn-proj-enc"), ("fbcnn-proj-enc", "jpegqs-q3n3"),
                         ("fbcnngray-proj", "fbcnn-proj"), ("fbcnngray-proj", "plain"), ("fbcnngray-proj", "jpegqs-q3n3"),
                         ("swinir-proj", "fbcnn-proj"), ("swinir-free", "swinir-proj"),
                         ("swinir-proj", "plain"), ("swinir-proj", "jpegqs-q3n3"),
                         ("jpegqs-q3n3", "plain")):
                for gname, test in groups:
                    both = [i for i in ids if (i, x) in zeroed and (i, y) in zeroed and test(files[i])
                            and int(zeroed[(i, x)][f"{part}_px"]) >= 200]
                    if not both:
                        continue
                    print(f"    {x:15} vs {y:12} {gname:12} n={len(both):3}  " + "  ".join(
                            f"{c} {sum(fnum(zeroed[(i, x)][f'{part}_{c}']) > fnum(zeroed[(i, y)][f'{part}_{c}']) for i in both)}/{len(both)} "
                            f"({med(fnum(zeroed[(i, x)][f'{part}_{c}']) - fnum(zeroed[(i, y)][f'{part}_{c}']) for i in both):+.3f})"
                            for c in ("kept", "legible")))

    lines = read_tsv(os.path.join(a.out, "planted-line.tsv"))
    if lines:
        print("\nPlan 08's faint line alone (detail_kept over the line's pixels): kept / legible / added")
        for i in sorted({r["id"] for r in lines}, key=lambda i: int(files[i]["quality"]) if i in files else 0):
            print(f"  {i}: " + "  ".join(f"{r['method']} {fnum(r['kept']):.2f}/{fnum(r['legible']):.2f}/{fnum(r['added']):.2f}"
                                          for r in lines if r["id"] == i))


# ------------------------------------------------------------------- sheets

SHEET_METHODS = (("1 original", "orig"), ("2 plain decode", "plain"), ("3 jpegqs -q3 -n3", "jpegqs-q3n3"),
                 ("4 jpeg2png", "jpeg2png"), ("5 fbcnn free", "fbcnn-free"), ("6 fbcnn projected", "fbcnn-proj"),
                 ("7 fbcnn projected, chroma at full resolution", "fbcnn-proj-enc"),
                 ("8 fbcnn grey model on the luma, projected", "fbcnngray-proj"),
                 ("9a swinir free", "swinir-free"), ("9b swinir projected", "swinir-proj"))


def write_sheet(out, work, i, box, why):
    folder = os.path.join(out, "sheets", f"{i} at {box[0]},{box[1]}")
    os.makedirs(folder, exist_ok=True)
    for label, name in SHEET_METHODS:
        path = os.path.join(work, i, name + ".png")
        if os.path.exists(path):
            crop = Image.open(path).convert("RGB").crop(box)
            crop.resize((crop.width * 3, crop.height * 3), Image.Resampling.NEAREST).save(os.path.join(folder, label + ".png"))
    return {"folder": os.path.basename(folder), "id": i, "x": box[0], "y": box[1], "w": box[2] - box[0], "h": box[3] - box[1], "why": why}


SHEET_REASONS = ("projected keeps more faint detail than jpegQS", "projected keeps less faint detail than jpegQS",
                 "the free network adds the most structure the projection removes",
                 "the free network keeps the most faint detail the projection loses")


def sheet_windows(args):
    """One file's best window for each of SHEET_REASONS: the faint
    band's kept map of the projected network against jpegQS's, either
    way round; the structure the free network adds beyond the projected
    one; the faint detail it keeps beyond the projected one.
    -> [(reason, score, id, case, box)]"""
    work, i, case, side = args
    sys.path.insert(0, HERE)
    import detail_kept as dk
    from scipy.ndimage import uniform_filter
    folder = os.path.join(work, i)
    paths = {m: os.path.join(folder, m + ".png") for m in ("orig", "jpegqs-q3n3", "fbcnn-proj", "fbcnn-free")}
    if not all(os.path.exists(p) for p in paths.values()):
        return []
    o = load_rgb(paths["orig"])
    if min(o.shape[:2]) < side:
        return []
    maps = {m: dk.split_map(o, load_rgb(paths[m])) for m in ("jpegqs-q3n3", "fbcnn-proj", "fbcnn-free")}
    faint = faint_mask(o)
    kept = {m: np.clip(v[0], 0, 1) for m, v in maps.items()}
    gain = uniform_filter((kept["fbcnn-proj"] - kept["jpegqs-q3n3"]) * faint, side, mode="constant")
    scores = (gain, -gain,
              uniform_filter((maps["fbcnn-free"][1] - maps["fbcnn-proj"][1]) * faint, side, mode="constant"),
              uniform_filter((kept["fbcnn-free"] - kept["fbcnn-proj"]) * faint, side, mode="constant"))
    half, found = side // 2, []
    for reason, score in zip(SHEET_REASONS, scores):
        inner = score[half:score.shape[0] - half, half:score.shape[1] - half]
        y, x = np.unravel_index(int(np.argmax(inner)), inner.shape)
        found.append((reason, float(inner[y, x]), i, case, (int(x), int(y), int(x) + side, int(y) + side)))
    return found


def cmd_sheets(a):
    files = read_tsv(os.path.join(a.out, "files.tsv"))
    index, side = [], a.window
    for q in sorted(QUALITIES + PLANTED[2:]):
        planted = f"{PLANTED[0]}.{PLANTED[1]}.q{q}"
        if os.path.isdir(os.path.join(a.work, planted)):
            index.append(write_sheet(a.out, a.work, planted, PLANTED_WINDOW,
                                     "plan 08's example: the faint 1 px line at 19-39, 12-44 of this window"))
    found = {reason: [] for reason in SHEET_REASONS}
    todo = [(a.work, r["id"], r["case"], side) for r in files if re.search(a.only, r["id"])]
    with concurrent.futures.ProcessPoolExecutor(a.jobs) as pool:
        for part in pool.map(sheet_windows, todo):
            for reason, score, i, case, box in part:
                found[reason].append((score, i, case, box))
    for why, items in found.items():
        used = set()
        for score, i, case, box in sorted(items, reverse=True):
            if case in used:
                continue
            used.add(case)
            index.append(write_sheet(a.out, a.work, i, box, f"{why} (window score {score:.4f})"))
            if len(used) == a.per_reason:
                break
    write_tsv(os.path.join(a.out, "sheets", "index.tsv"), ["folder", "id", "x", "y", "w", "h", "why"], index)
    print(len(index), "sheets")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, *names):
        for n in names:
            p.add_argument("--" + n, required=True)
    p = sub.add_parser("restore")
    p.add_argument("src")
    p.add_argument("dst")
    p.add_argument("--net", default="fbcnn", choices=("fbcnn", "fbcnn-gray", "swinir-30", "swinir-40"))
    p.add_argument("--free")
    p.add_argument("--qf", type=float)
    p.add_argument("--passes", type=int, default=1)
    common(p, "jpegcoef", "models", "pylib")
    p = sub.add_parser("select")
    common(p, "root", "out")
    p.add_argument("--per-kind", type=int, default=10)
    p.add_argument("--side", type=int, default=768)
    p = sub.add_parser("compare")
    common(p, "root", "out", "work", "jpegcoef", "jpegqs", "jpeg2png", "libjxl", "torch-python", "models", "pylib")
    p.add_argument("--stages", default="prepare,classic,nets,check,measure,zeroed")
    p.add_argument("--jobs", type=int, default=4)
    p = sub.add_parser("nets")
    common(p, "out", "work", "jpegcoef", "models", "pylib")
    p = sub.add_parser("iqa")
    common(p, "out", "work")
    p.add_argument("--methods", default="plain,jpegqs-q3n3,jpeg2png,fbcnn-free,fbcnn-proj,fbcnn-proj-enc")
    p = sub.add_parser("report")
    common(p, "out")
    p = sub.add_parser("sheets")
    common(p, "out", "work")
    p.add_argument("--window", type=int, default=128)
    p.add_argument("--per-reason", type=int, default=3)
    p.add_argument("--jobs", type=int, default=4)
    for name in ("restore", "compare", "nets"):
        sub.choices[name].add_argument("--device", default="cuda")
        sub.choices[name].add_argument("--tile", type=int, default=320)
        sub.choices[name].add_argument("--overlap", type=int, default=64)
    for name in ("compare", "nets"):
        # Which files get the methods beyond fbcnn-free, fbcnn-proj and
        # fbcnn-proj-enc: regular expressions on the file id.
        sub.choices[name].add_argument("--x3-only", default=".")
        sub.choices[name].add_argument("--gray-only", default=".")
        sub.choices[name].add_argument("--swinir-only", default=".")
        sub.choices[name].add_argument("--q10-only", default="(?!)")
    for name in ("compare", "nets", "iqa", "sheets"):
        sub.choices[name].add_argument("--only", default=".", help="a regular expression the file ids must match")
    a = ap.parse_args()
    {"restore": cmd_restore, "select": cmd_select, "compare": cmd_compare, "nets": cmd_nets, "iqa": cmd_iqa,
     "report": cmd_report, "sheets": cmd_sheets}[a.cmd](a)


if __name__ == "__main__":
    main()
