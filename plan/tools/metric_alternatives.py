"""Alternatives to Butteraugli for telling a copy from a version, each
measured on the pictures as the core's perceptual mode prepares them.

Every pair of a TSV (columns id, a, b; explained_pairs.py writes one for
the settings study) is prepared once: each picture reduced to the working
size (longest side at most --side, by area averaging), then the one with
more pixels reduced to the other's size. The larger one's reduction is
the reference, the smaller one's working picture the distorted image,
as in explained_residual.py's base_fwd. Pairs whose aspect ratios differ
by more than that tool's ASPECT_TOLERANCE are skipped. The prepared
pictures are PNGs in a cache folder, one per (file, size), shared by all
pairs and all measures.

Each measure family is a subcommand that appends one row per pair to
<out>/<family>.tsv, keyed by the pair's id, and skips the ids the file
already holds, so a stopped run continues. Every value is a difference:
0 for identical pictures, larger for more different.

    prepare   the prepared pictures and <out>/prepared.tsv
              (id, ref, dist, w, h, swapped, skip)
    libjxl    SSIMULACRA2 as 100 - score, and Butteraugli's max-norm and
              3-norm at 400 nits (libjxl's tools; a check of base_fwd)
    bmap      Butteraugli's difference map (the reference's way): max,
              median, 90th and 99th percentile, mean, and the largest
              8x8 and 32x32 box means
    flip      NVIDIA FLIP (LDR, its default 67 pixels per degree): mean,
              max, 99th percentile and largest 8x8 box mean of the map
    smooth    the signed Oklab difference after a Gaussian blur (sigma
              1.5, 3 and 6 px): the largest length of the blurred
              difference vector, x 100, and the median length. Noise
              that changes sign within the blur cancels, a changed
              region does not. Also the largest length divided by the
              local contrast of the pair (masked).
    cvvdp     ColorVideoVDP: 10 - JOD, and max, 99th percentile, largest
              8x8 box mean and mean of its difference map
    dino      DINOv2 patch tokens: both pictures resized to the same
              multiple of 14 (longest side per --dino-sides), per-patch
              cosine distance x 100 at each of --dino-layers (final norm
              applied): max, 99th percentile, mean of the 5 largest, max
              after a 3x3 mean, mean; and the class token's distance
    learned   LPIPS (AlexNet and VGG), DISTS and PieAPP, x 100, at the
              working size: the whole picture, and the worst tile of 128
              and of 256 px, half-overlapping, each tile scored as a
              picture of its own. PieAPP scores 64 px patches 27 px
              apart; its tiles are the 3x3 and 8x8 patch windows (118
              and 253 px) of that grid, weighted as PieAPP weights them.
    classic   GMSD, MDSI, HaarPSI, VSI, FSIM and DSS (piq), x 100, the
              similarity indices as 1 - index: whole and worst tile as
              for learned

prepare, libjxl and bmap need numpy, scipy and Pillow; flip also the
flip-evaluator package; the rest PyTorch (smooth nothing more), with
torchvision, timm and the packages named by --pylib (lpips,
DISTS_pytorch, pycvvdp with einops and imageio) and --piq (piq's package
folder, imported from where it is).
Nothing is fetched from the network: weights come from --dino, from
--torch-home (torchvision's AlexNet and VGG16) and --piq-home (PieAPP's).

    py -3 metric_alternatives.py prepare pairs.tsv out --cache DIR
        --libjxl <bin folder> [--workers 4] [--side 768]
    py -3 metric_alternatives.py libjxl pairs.tsv out --libjxl <bin folder>
    <python with torch> -I -B metric_alternatives.py dino pairs.tsv out
        --dino dinov2_vits14_pretrain.pth [--dino-sides 518,1036]
    <python with torch> -I -B metric_alternatives.py learned pairs.tsv out
        --pylib <lpips, DISTS_pytorch> --torch-home DIR --piq DIR
        --piq-home DIR

--limit N stops after N new pairs; --device cpu keeps off the GPU.
--sample SEED, for a measure too slow for every pair: the pairs with an
original.* file come first, then the rest in a random order of that
seed, so a run stopped early leaves a sample. --first FILE puts the
pairs whose ids the file lists before all of those: the pairs a
judgement turns on, picked by the measures that are complete.
"""
import argparse
import csv
import os
import random
import subprocess
import sys
import types
from collections import OrderedDict
from multiprocessing import Pool

# isolated mode (-I) leaves the script's folder off the path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
from PIL import Image

import explained_residual as er

Image.MAX_IMAGE_PIXELS = None

TILES = (128, 256)
TILE_BATCH = {128: 16, 256: 4}          # tiles scored at once: about half a working picture's pixels
PIEAPP_PATCH, PIEAPP_STRIDE = 64, 27
PIEAPP_WINDOWS = {128: 3, 256: 8}       # patches per side: 64 + (n - 1) * 27 px
SMOOTH_SIGMAS = (1.5, 3.0, 6.0)
DINO_MODELS = {                         # checkpoint name part -> timm model, blocks
    "vits14_reg4": ("vit_small_patch14_reg4_dinov2", 12),
    "vitb14_reg4": ("vit_base_patch14_reg4_dinov2", 12),
    "vits14": ("vit_small_patch14_dinov2", 12),
    "vitb14": ("vit_base_patch14_dinov2", 12),
}
IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], np.float32)


# ---------------------------------------------------------------- pairs

def read_tsv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def prepared_pairs(out):
    """The pairs to measure: (id, reference PNG, distorted PNG), in an
    order that brings the same pictures together."""
    rows = [r for r in read_tsv(os.path.join(out, "prepared.tsv")) if not r["skip"]]
    rows.sort(key=lambda r: (r["ref"], r["dist"]))
    return [(r["id"], r["ref"], r["dist"]) for r in rows]


class Table:
    """<out>/<name>.tsv, appended a row at a time; `done` holds the ids
    of an earlier run."""

    def __init__(self, out, name, fields):
        self.path = os.path.join(out, name + ".tsv")
        self.fields = ["id"] + list(fields)
        self.done = set()
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8", newline="") as f:
                reader = csv.DictReader(f, delimiter="\t")
                if reader.fieldnames != self.fields:
                    sys.exit(f"{self.path} has other columns than this run writes: move it away first")
                self.done = {r["id"] for r in reader}
        self.file = open(self.path, "a", encoding="utf-8", newline="")
        self.writer = csv.DictWriter(self.file, self.fields, delimiter="\t")
        if not self.done and self.file.tell() == 0:
            self.writer.writeheader()
        self.count = 0

    def write(self, pair_id, values):
        row = {"id": pair_id}
        for k, v in values.items():
            row[k] = f"{float(v):.6g}"
        self.writer.writerow(row)
        self.file.flush()
        self.count += 1
        if self.count % 200 == 0:
            print(self.count, "pairs", file=sys.stderr, flush=True)


def todo(args, table):
    pairs = [p for p in prepared_pairs(args.out) if p[0] not in table.done]
    if args.sample is not None:
        # a run that may be stopped early: the pairs with an original,
        # then the rest in a random order, so that what is done is a
        # sample of the whole
        def original(p):
            return any(os.path.basename(f).startswith("original.") for f in p[1:])
        first, rest = [p for p in pairs if original(p)], [p for p in pairs if not original(p)]
        random.Random(args.sample).shuffle(rest)
        pairs = first + rest
    if args.first:
        with open(args.first, encoding="utf-8") as f:
            wanted = set(f.read().split())
        pairs = [p for p in pairs if p[0] in wanted] + [p for p in pairs if p[0] not in wanted]
    return pairs[:args.limit] if args.limit else pairs


def read_png(path):
    return np.asarray(Image.open(path).convert("RGB"))


# -------------------------------------------------------------- prepare

def cache_name(cache, path, size):
    case = os.path.basename(os.path.dirname(path))
    return os.path.join(cache, case, f"{os.path.basename(path)}-{size[0]}x{size[1]}.png")


def prepare_image(task):
    """One picture's working copy, written unless it exists; its full
    and working sizes."""
    path, cache, libjxl, side = task
    er.LIBJXL, er.SIDE = libjxl, side
    arr, _ = er.load(path)
    er._cache.clear()
    full = (arr.shape[1], arr.shape[0])
    f = side / max(full)
    size = full if f >= 1 else (max(1, int(full[0] * f + 0.5)), max(1, int(full[1] * f + 0.5)))
    out = cache_name(cache, path, size)
    if not os.path.exists(out):
        os.makedirs(os.path.dirname(out), exist_ok=True)
        work = er.working(arr)
        assert (work.shape[1], work.shape[0]) == size
        Image.fromarray(work).save(out + ".tmp.png", compress_level=1)
        os.replace(out + ".tmp.png", out)
    return path, full, size


def prepare_reduction(task):
    """A working copy area-averaged to each of the sizes a pair needs."""
    path, cache, work_size, sizes = task
    work = None
    for size in sizes:
        out = cache_name(cache, path, size)
        if os.path.exists(out):
            continue
        if work is None:
            work = read_png(cache_name(cache, path, work_size))
        Image.fromarray(er.reduce_to(work, size, "box")).save(out + ".tmp.png", compress_level=1)
        os.replace(out + ".tmp.png", out)
    return path


def prepare(args):
    rows = read_tsv(args.pairs)
    paths = sorted({r["a"] for r in rows} | {r["b"] for r in rows})
    cache = os.path.abspath(args.cache)
    full, work = {}, {}
    with Pool(args.workers) as pool:
        tasks = [(p, cache, args.libjxl, args.side) for p in paths]
        for n, (path, f, w) in enumerate(pool.imap_unordered(prepare_image, tasks), 1):
            full[path], work[path] = f, w
            if n % 50 == 0:
                print(n, "of", len(paths), "pictures", file=sys.stderr, flush=True)
        table, reductions = [], {}
        for r in rows:
            a, b, swapped = r["a"], r["b"], ""
            if full[a][0] * full[a][1] < full[b][0] * full[b][1]:
                a, b, swapped = b, a, "1"
            (wa, ha), (wb, hb) = full[a], full[b]
            if abs(wa / ha - wb / hb) > er.ASPECT_TOLERANCE * (wb / hb):
                table.append({"id": r["id"], "skip": "aspect"})
                continue
            size = work[b]
            if work[a] != size:
                reductions.setdefault(a, set()).add(size)
            table.append({"id": r["id"], "ref": cache_name(cache, a, size), "dist": cache_name(cache, b, size),
                          "w": size[0], "h": size[1], "swapped": swapped, "skip": ""})
        tasks = [(p, cache, work[p], sorted(s)) for p, s in sorted(reductions.items())]
        for _ in pool.imap_unordered(prepare_reduction, tasks):
            pass
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "prepared.tsv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, ["id", "ref", "dist", "w", "h", "swapped", "skip"], delimiter="\t")
        w.writeheader()
        w.writerows(table)
    used = {t["ref"] for t in table if not t["skip"]} | {t["dist"] for t in table if not t["skip"]}
    print(f"{len(table)} pairs, {sum(1 for t in table if t['skip'])} skipped for their aspect ratio,"
          f" {len(used)} prepared pictures", flush=True)


# --------------------------------------------------- libjxl, flip, smooth

def box8_max(m):
    from scipy import ndimage
    return float(ndimage.uniform_filter(m.astype(np.float32), 8, mode="nearest").max())


def numbers(text):
    out = []
    for tok in text.replace(":", " ").split():
        try:
            out.append(float(tok))
        except ValueError:
            pass
    return out


def libjxl_pair(task):
    pair_id, ref, dist, libjxl = task
    if np.array_equal(read_png(ref), read_png(dist)):
        return pair_id, {"ssimulacra2": 0.0, "bfly_max": 0.0, "bfly_3norm": 0.0}
    run = subprocess.run([os.path.join(libjxl, "ssimulacra2.exe"), ref, dist], capture_output=True, text=True)
    s2 = numbers(run.stdout)
    run = subprocess.run([os.path.join(libjxl, "butteraugli_main.exe"), ref, dist, "--intensity_target",
                          er.INTENSITY, "--pnorm", "3"], capture_output=True, text=True)
    b = numbers(run.stdout + run.stderr)
    return pair_id, {"ssimulacra2": 100 - s2[0] if s2 else float("nan"),
                     "bfly_max": b[0] if len(b) >= 2 else float("nan"),
                     "bfly_3norm": b[-1] if len(b) >= 2 else float("nan")}


BMAP = ("bmap_max", "bmap_p50", "bmap_p90", "bmap_p99", "bmap_mean", "bmap_box8", "bmap_box32")


def bmap_pair(task):
    import tempfile
    from scipy import ndimage
    pair_id, ref, dist, libjxl = task
    if np.array_equal(read_png(ref), read_png(dist)):
        return pair_id, dict.fromkeys(BMAP, 0.0)
    with tempfile.TemporaryDirectory() as tmp:
        pfm = os.path.join(tmp, "m.pfm")
        subprocess.run([os.path.join(libjxl, "butteraugli_main.exe"), ref, dist, "--intensity_target", er.INTENSITY,
                        "--rawdistmap", pfm], capture_output=True, text=True)
        m = er.read_pfm(pfm).astype(np.float32)
    q = np.quantile(m, [0.5, 0.9, 0.99])
    return pair_id, {"bmap_max": m.max(), "bmap_p50": q[0], "bmap_p90": q[1], "bmap_p99": q[2], "bmap_mean": m.mean(),
                     "bmap_box8": box8_max(m), "bmap_box32": ndimage.uniform_filter(m, 32, mode="nearest").max()}


def flip_pair(task):
    import flip_evaluator
    pair_id, ref, dist, _ = task
    a, b = (read_png(p).astype(np.float32) / 255 for p in (ref, dist))
    m, mean, _ = flip_evaluator.evaluate(a, b, "LDR", applyMagma=False)
    m = np.asarray(m, np.float32).reshape(a.shape[0], a.shape[1])
    return pair_id, {"flip_mean": mean, "flip_max": m.max(), "flip_p99": np.quantile(m, 0.99),
                     "flip_box8": box8_max(m)}


def oklab(rgb8):
    x = rgb8.astype(np.float32) / 255
    lin = np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
    m1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566],
                   [0.0883024619, 0.2817188376, 0.6299787005]], np.float32)
    m2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099],
                   [0.0259040371, 0.7827717662, -0.8086757660]], np.float32)
    return np.cbrt(lin @ m1.T) @ m2.T


def smooth_names():
    return [str(s).replace(".0", "").replace(".", "") for s in SMOOTH_SIGMAS]


def smooth(args):
    import torch
    device = device_of(args)
    table = Table(args.out, "smooth", [f"smooth_s{n}{m}" for n in smooth_names() for m in ("", "_median", "_masked")])
    cache = Lru((args.cache_mb or 400) * 2**20)

    def blur(x, sigma):
        """scipy.ndimage.gaussian_filter's result for x (N, 1, H, W): the
        kernel cut at 4 sigma, the borders mirrored with the edge pixel
        repeated."""
        r = int(4 * sigma + 0.5)
        k = torch.exp(-0.5 * (torch.arange(-r, r + 1, dtype=torch.float64) / sigma) ** 2)
        k = (k / k.sum()).float().to(device)
        for dim in (2, 3):
            n = x.shape[dim]
            idx = torch.arange(-r, n + r, device=device)
            idx = torch.where(idx < 0, -idx - 1, idx)
            idx = torch.where(idx >= n, 2 * n - 1 - idx, idx).clamp(0, n - 1)
            shape = [1, 1, 1, 1]
            shape[dim] = -1
            x = torch.nn.functional.conv2d(x.index_select(dim, idx), k.view(shape))
        return x

    def picture(path):
        """Oklab (3, 1, H, W) and, per sigma, the local contrast: the
        mean absolute deviation of lightness from its own blur."""
        lab = torch.from_numpy(np.ascontiguousarray(oklab(read_png(path)))).permute(2, 0, 1)[:, None].to(device)
        light = lab[:1]
        contrast = [blur((light - blur(light, s)).abs(), 2 * s) for s in SMOOTH_SIGMAS]
        return (lab, contrast), 4 * (lab.numel() + sum(c.numel() for c in contrast))

    with torch.inference_mode():
        for pair_id, ref, dist in todo(args, table):
            (a, ca), (b, cb) = cache.get(ref, lambda: picture(ref)), cache.get(dist, lambda: picture(dist))
            d = b - a
            values = {}
            for sigma, name, ma, mb in zip(SMOOTH_SIGMAS, smooth_names(), ca, cb):
                length = (blur(d, sigma) ** 2).sum(0).sqrt().flatten()
                # the larger of the two pictures' contrast, plus a floor
                mask = (torch.maximum(ma, mb) + 0.01).flatten()
                values[f"smooth_s{name}"] = 100 * length.max()
                values[f"smooth_s{name}_median"] = 100 * torch.quantile(length, 0.5)
                values[f"smooth_s{name}_masked"] = (length / mask).max()
            table.write(pair_id, values)


def pooled(args, name, fields, work):
    table = Table(args.out, name, fields)
    tasks = [(i, r, d, args.libjxl) for i, r, d in todo(args, table)]
    with Pool(args.workers, pool_init, (args.pylib,)) as pool:
        for pair_id, values in pool.imap_unordered(work, tasks, chunksize=4):
            table.write(pair_id, values)


def pool_init(pylib):
    for p in pylib:
        sys.path.insert(0, p)
    for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[v] = "1"


# ---------------------------------------------------------------- torch

def device_of(args):
    import torch
    return args.device or ("cuda" if torch.cuda.is_available() else "cpu")


def tensor01(path, device):
    import torch
    x = read_png(path).astype(np.float32) / 255
    return torch.from_numpy(np.ascontiguousarray(x)).permute(2, 0, 1)[None].to(device)


def tile_starts(n, tile):
    """Starts of half-overlapping tiles covering n pixels, the last one
    ending at the border."""
    if n <= tile:
        return [0]
    starts = list(range(0, n - tile, tile // 2))
    return starts + [n - tile]


def tiles_of(x, tile):
    """x (1, C, H, W) cut into its tiles (N, C, th, tw)."""
    import torch
    h, w = x.shape[-2:]
    th, tw = min(tile, h), min(tile, w)
    return torch.cat([x[..., y:y + th, s:s + tw] for y in tile_starts(h, tile) for s in tile_starts(w, tile)])


def in_batches(fn, x, y, batch):
    import torch
    return torch.cat([fn(x[k:k + batch], y[k:k + batch]).flatten().float() for k in range(0, len(x), batch)])


def stub_modules(*names):
    for n in names:
        try:
            __import__(n)
        except ImportError:
            sys.modules[n] = types.ModuleType(n)


def cvvdp(args):
    import torch
    # cvvdp imports these for video files, EXR and plots, none used here
    stub_modules("ffmpeg", "pyexr", "matplotlib", "matplotlib.pyplot")
    import pycvvdp
    device = torch.device(device_of(args))
    metric = pycvvdp.cvvdp(display_name=args.display, heatmap="raw", device=device, quiet=True)
    table = Table(args.out, "cvvdp", ["cvvdp_jod_loss", "cvvdp_map_max", "cvvdp_map_p99", "cvvdp_map_box8", "cvvdp_map_mean"])
    for pair_id, ref, dist in todo(args, table):
        a, b = read_png(ref), read_png(dist)
        with torch.inference_mode():
            jod, stats = metric.predict(b, a, dim_order="HWC")
            m = stats["heatmap"].float().reshape(1, 1, a.shape[0], a.shape[1])
            box = torch.nn.functional.avg_pool2d(m, 8, 1).max()
            table.write(pair_id, {"cvvdp_jod_loss": 10 - float(jod), "cvvdp_map_max": m.max(),
                                  "cvvdp_map_p99": torch.quantile(m.flatten(), 0.99), "cvvdp_map_box8": box,
                                  "cvvdp_map_mean": m.mean()})


class Lru:
    """Values kept up to a byte budget, the least recently used dropped."""

    def __init__(self, budget):
        self.budget, self.used, self.items = budget, 0, OrderedDict()

    def get(self, key, make):
        if key in self.items:
            self.items.move_to_end(key)
            return self.items[key][0]
        value, size = make()
        self.items[key] = (value, size)
        self.used += size
        while self.used > self.budget and len(self.items) > 1:
            _, (_, old) = self.items.popitem(last=False)
            self.used -= old
        return value


def dino(args):
    import timm
    import torch
    from timm.models.vision_transformer import checkpoint_filter_fn
    device = device_of(args)
    base = os.path.basename(args.dino)
    part = next(k for k in DINO_MODELS if k in base)
    name, blocks = DINO_MODELS[part]
    model = timm.create_model(name, pretrained=False, num_classes=0, dynamic_img_size=True)
    state = checkpoint_filter_fn(torch.load(args.dino, map_location="cpu", weights_only=True), model)
    model.load_state_dict(state, strict=True)
    model = model.to(device).eval()
    sides = [int(s) for s in args.dino_sides.split(",")]
    layers = ([int(s) for s in args.dino_layers.split(",")] if args.dino_layers
              else [blocks // 2, blocks * 3 // 4, blocks])
    stats = ("max", "p99", "top5", "box3", "mean", "cls")
    fields = [f"{part}_{side}_l{layer}_{s}" for side in sides for layer in layers for s in stats]
    table = Table(args.out, "dino-" + part, fields)
    cache = Lru((args.cache_mb or 3000) * 2**20)

    def tokens(path, side):
        """Per layer: unit patch tokens (h, w, C) and the unit class token."""
        im = Image.open(path).convert("RGB")
        f = side / max(im.size)
        size = tuple(max(14, int(round(v * f / 14)) * 14) for v in im.size)
        x = (np.asarray(im.resize(size, Image.BICUBIC), np.float32) / 255 - IMAGENET_MEAN) / IMAGENET_STD
        x = torch.from_numpy(np.ascontiguousarray(x)).permute(2, 0, 1)[None].to(device)
        with torch.inference_mode(), torch.autocast(device, dtype=torch.float16, enabled=device == "cuda"):
            outs = model.forward_intermediates(x, indices=[n - 1 for n in layers], return_prefix_tokens=True,
                                               norm=True, output_fmt="NLC", intermediates_only=True)
        grid = (size[1] // 14, size[0] // 14)
        value = []
        for patch, prefix in outs:
            patch = torch.nn.functional.normalize(patch[0].float(), dim=-1).reshape(*grid, -1)
            value.append((patch.half().cpu(), torch.nn.functional.normalize(prefix[0, 0].float(), dim=-1).cpu()))
        return value, sum(p.numel() * 2 for p, _ in value)

    for pair_id, ref, dist in todo(args, table):
        values = {}
        for side in sides:
            fa = cache.get((ref, side), lambda: tokens(ref, side))
            fb = cache.get((dist, side), lambda: tokens(dist, side))
            for layer, (pa, ca), (pb, cb) in zip(layers, fa, fb):
                d = 100 * (1 - (pa.to(device).float() * pb.to(device).float()).sum(-1))
                flat = d.flatten()
                key = f"{part}_{side}_l{layer}_"
                values[key + "max"] = flat.max()
                values[key + "p99"] = torch.quantile(flat, 0.99)
                values[key + "top5"] = flat.topk(min(5, flat.numel())).values.mean()
                values[key + "box3"] = torch.nn.functional.avg_pool2d(d[None, None], 3, 1).max()
                values[key + "mean"] = flat.mean()
                values[key + "cls"] = 100 * (1 - float((ca * cb).sum()))
        table.write(pair_id, values)


def import_piq(folder):
    """piq from its own folder, without the rest of that environment."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("piq", os.path.join(folder, "__init__.py"),
                                                  submodule_search_locations=[folder])
    module = importlib.util.module_from_spec(spec)
    sys.modules["piq"] = module
    spec.loader.exec_module(module)
    return module


def lpips_fn(net):
    """lpips.LPIPS.forward on pictures in [0, 1], a layer at a time: the
    package keeps every layer of both pictures, about twice the memory."""
    import lpips
    slices = [getattr(net.net, f"slice{k}") for k in range(1, net.L + 1)]

    def fn(a, b):
        x, y = net.scaling_layer(a * 2 - 1), net.scaling_layer(b * 2 - 1)
        total = 0
        for k, part in enumerate(slices):
            x, y = part(x), part(y)
            d = (lpips.normalize_tensor(x) - lpips.normalize_tensor(y)) ** 2
            total = total + net.lins[k](d).mean([2, 3])
        return total
    return fn


def dists_fn(model):
    """DISTS_pytorch.DISTS.forward, a layer at a time for the same reason."""
    import torch
    stages = [model.stage1, model.stage2, model.stage3, model.stage4, model.stage5]

    def fn(a, b):
        c = 1e-6
        w_sum = model.alpha.sum() + model.beta.sum()
        alpha = torch.split(model.alpha / w_sum, model.chns, dim=1)
        beta = torch.split(model.beta / w_sum, model.chns, dim=1)
        x, y = a, b                         # the first "layer" is the picture itself
        total = 0
        for k in range(len(model.chns)):
            if k == 1:
                x, y = (x - model.mean) / model.std, (y - model.mean) / model.std
            if k:
                x, y = stages[k - 1](x), stages[k - 1](y)
            xm, ym = x.mean([2, 3], keepdim=True), y.mean([2, 3], keepdim=True)
            s1 = (2 * xm * ym + c) / (xm ** 2 + ym ** 2 + c)
            xv, yv = ((x - xm) ** 2).mean([2, 3], keepdim=True), ((y - ym) ** 2).mean([2, 3], keepdim=True)
            cov = (x * y).mean([2, 3], keepdim=True) - xm * ym
            s2 = (2 * cov + c) / (xv + yv + c)
            total = total + (alpha[k] * s1).sum(1) + (beta[k] * s2).sum(1)
        return 1 - total.flatten()
    return fn


def learned(args):
    import torch
    device = device_of(args)
    # torch.hub would fetch a missing file
    for home, names in ((args.torch_home, ("alexnet-owt-7be5be79.pth", "vgg16-397923af.pth")),
                        (args.piq_home, ("PieAPPv0.1.pth",))):
        for name in names:
            if not os.path.exists(os.path.join(home, "hub", "checkpoints", name)):
                sys.exit(f"{name} is not in {home}\\hub\\checkpoints")
    torch.hub.set_dir(os.path.join(args.torch_home, "hub"))
    import DISTS_pytorch
    import lpips
    nets = {}
    for name in ("alex", "vgg"):
        net = lpips.LPIPS(net=name, verbose=False).to(device).eval()
        nets["lpips_" + name] = lpips_fn(net)
    # DISTS() reads its weights from the Python installation's root; the
    # package folder holds a copy
    dists = DISTS_pytorch.DISTS(load_weights=False)
    weights = torch.load(os.path.join(os.path.dirname(DISTS_pytorch.__file__), "weights.pt"), map_location="cpu",
                         weights_only=True)
    dists.alpha.data, dists.beta.data = weights["alpha"], weights["beta"]
    dists = dists.to(device).eval()
    nets["dists"] = dists_fn(dists)
    piq = import_piq(args.piq)
    torch.hub.set_dir(os.path.join(args.piq_home, "hub"))
    pieapp = piq.PieAPP(reduction="none", stride=PIEAPP_STRIDE).to(device).eval()
    variants = ("whole",) + tuple(f"t{t}" for t in TILES)
    table = Table(args.out, "learned", [f"{n}_{v}" for n in (*nets, "pieapp") for v in variants])

    def pieapp_maps(a, b):
        """PieAPP's error and weight per patch of b against a, on the
        patch grid. A patch's features are 120,832 numbers: a few
        patches at a time, and nothing kept."""
        pa, pb = (piq.functional.crop_patches(x * 255, size=PIEAPP_PATCH, stride=PIEAPP_STRIDE) for x in (a, b))
        ds, ws = [], []
        for k in range(0, len(pa), 64):
            fa, wa = pieapp.model(pa[k:k + 64])
            fb, wb = pieapp.model(pb[k:k + 64])
            # as piq's PieAPP.forward, x the distorted picture and y the reference
            d, w = pieapp.model.compute_difference(fa - fb, wa - wb)
            ds.append(d.flatten())
            ws.append(w.flatten())
        grid = ((a.shape[-2] - PIEAPP_PATCH) // PIEAPP_STRIDE + 1, (a.shape[-1] - PIEAPP_PATCH) // PIEAPP_STRIDE + 1)
        return torch.cat(ds).reshape(1, 1, *grid), torch.cat(ws).reshape(1, 1, *grid), grid

    with torch.inference_mode():
        for pair_id, ref, dist in todo(args, table):
            a, b = tensor01(ref, device), tensor01(dist, device)
            values = {}
            for name, fn in nets.items():
                values[name + "_whole"] = 100 * fn(a, b).flatten()[0]
                for t in TILES:
                    values[f"{name}_t{t}"] = 100 * in_batches(fn, tiles_of(a, t), tiles_of(b, t), TILE_BATCH[t]).max()
            d, w, grid = pieapp_maps(a, b)
            values["pieapp_whole"] = 100 * (d * w).sum() / w.sum()
            for t, n in PIEAPP_WINDOWS.items():
                k = (min(n, grid[0]), min(n, grid[1]))
                pool = torch.nn.functional.avg_pool2d
                values[f"pieapp_t{t}"] = 100 * (pool(d * w, k, 1) / pool(w, k, 1)).max()
            table.write(pair_id, values)


def classic(args):
    import torch
    device = device_of(args)
    piq = import_piq(args.piq)
    nets = {
        "gmsd": lambda a, b: piq.gmsd(b, a, reduction="none"),
        "mdsi": lambda a, b: piq.mdsi(b, a, reduction="none"),
        "haarpsi": lambda a, b: 1 - piq.haarpsi(b, a, reduction="none"),
        "vsi": lambda a, b: 1 - piq.vsi(b, a, reduction="none"),
        "fsim": lambda a, b: 1 - piq.fsim(b, a, reduction="none"),
        "dss": lambda a, b: 1 - piq.dss(b, a, reduction="none"),
    }
    variants = ("whole",) + tuple(f"t{t}" for t in TILES)
    table = Table(args.out, "classic", [f"{n}_{v}" for n in nets for v in variants])
    with torch.inference_mode():
        for pair_id, ref, dist in todo(args, table):
            a, b = tensor01(ref, device), tensor01(dist, device)
            values = {}
            for name, fn in nets.items():
                values[name + "_whole"] = 100 * fn(a, b).flatten()[0]
                for t in TILES:
                    values[f"{name}_t{t}"] = 100 * in_batches(fn, tiles_of(a, t), tiles_of(b, t), TILE_BATCH[t]).max()
            table.write(pair_id, values)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("measure", choices=["prepare", "libjxl", "bmap", "flip", "smooth", "cvvdp", "dino", "learned", "classic"])
    ap.add_argument("pairs", help="the pairs' TSV (id, a, b)")
    ap.add_argument("out", help="the results folder")
    ap.add_argument("--cache", help="prepare: the folder for the prepared pictures")
    ap.add_argument("--libjxl", default="", help="libjxl's bin folder (djxl, ssimulacra2, butteraugli_main)")
    ap.add_argument("--side", type=int, default=768)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--sample", type=int, metavar="SEED",
                    help="measure the pairs with an original.* file first, then the rest shuffled by this seed")
    ap.add_argument("--first", metavar="FILE", help="measure the pairs whose ids this text file lists before any other")
    ap.add_argument("--device")
    ap.add_argument("--pylib", action="append", default=[], help="a pip --target folder; repeatable")
    ap.add_argument("--display", default="standard_4k", help="cvvdp: its display model")
    ap.add_argument("--dino", help="dino: the DINOv2 checkpoint; its name tells the model")
    ap.add_argument("--dino-sides", default="518,1036")
    ap.add_argument("--dino-layers", help="blocks counted from 1; default half, three quarters and all of the depth")
    ap.add_argument("--cache-mb", type=int,
                    help="dino: RAM for the pictures' tokens (default 3000); smooth: device memory for the pictures (400)")
    ap.add_argument("--torch-home", help="learned: the folder whose hub/checkpoints holds AlexNet and VGG16")
    ap.add_argument("--piq", help="learned, classic: piq's package folder")
    ap.add_argument("--piq-home", help="learned: the folder whose hub/checkpoints holds PieAPPv0.1.pth")
    args = ap.parse_args()
    for p in args.pylib:
        sys.path.insert(0, p)
    if args.measure == "prepare":
        prepare(args)
    elif args.measure == "libjxl":
        pooled(args, "libjxl", ["ssimulacra2", "bfly_max", "bfly_3norm"], libjxl_pair)
    elif args.measure == "bmap":
        pooled(args, "bmap", BMAP, bmap_pair)
    elif args.measure == "flip":
        pooled(args, "flip", ["flip_mean", "flip_max", "flip_p99", "flip_box8"], flip_pair)
    else:
        {"smooth": smooth, "cvvdp": cvvdp, "dino": dino, "learned": learned, "classic": classic}[args.measure](args)


if __name__ == "__main__":
    main()
