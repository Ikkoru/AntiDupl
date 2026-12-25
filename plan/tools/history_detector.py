"""Learned detectors for two things no hand-made test of the study reads
from one picture: a lossy step that is not JPEG (the picture went through
WebP or AVIF and is a lossless file or a high-quality JPEG since), and a
blown-up picture (a kernel or an AI upscaler spread its detail over more
pixels). Builds the training sets, trains three kinds of detector on
patches, and measures each at a fixed false-alarm rate on pictures whose
artist the detector never saw.

Two tasks:

  history   positives: WebP (q50-95) and AVIF (q40-90) round trips of a
            512 px crop at the picture's own scale, never resized, and
            chains with a JPEG before or after; negatives: the crop
            itself, a genuine reduction, a filtered copy, JPEGs
  upscale   the made upscale set's labels (made_upscale_set.py): upscaled
            against not

Three detectors, each scoring patches of a 448 px window of the picture
(logits; a picture's score pools them):

  cnn-plain, cnn-highpass   a small CNN trained from scratch on 112 px
            patches, on the pixels or behind a fixed bank of difference
            filters
  dino-lr, dino-mlp, vgg-lr a linear or one-hidden-layer probe on frozen
            features of 224 px patches (DINOv2 ViT-S/14, four depths;
            VGG16's first three stages)
  hand-lr, hand-gbm         hand-made statistics of 224 px patches (block
            grid profile, small-difference shares, residual spectrum,
            resampling periodicity) under logistic regression or boosted
            trees: the baseline the learned ones have to beat

Steps, in order (R is the workspace's Research folder, three levels up
from this file):

  py -3 history_detector.py screen
        study_metrics.jpeg_history on every lossless original of
        R\\originals\\ at least 512 px on its shorter side: those with a
        JPEG trace are left out of the never-lossy sources. Needs the
        study's Python (scikit-image, imagehash).
  PY history_detector.py make-history [--workers N]
        R\\set-history\\history\\: items\\<source>_<crop>\\ with one file per
        copy (the lossy file itself where the last step is lossy: its
        decoded pixels are what a lossless save of it holds) and
        index.tsv. Needs ImageMagick (`magick`) and libjxl's cjxl and djxl
        (LIBJXL, the folder; else PATH).
  PY history_detector.py pick-upscale
        R\\set-history\\upscale\\index.tsv: the pictures of
        R\\made-upscale\\ the upscale task uses.
  PY history_detector.py cache --task history|upscale [--workers N]
        pixels.npy: each picture's 448 px window, decoded.
  PY history_detector.py features --task T --feat hand|dino|vgg
  PY history_detector.py train-cnn --task T --front plain|highpass
        [--split S] [--folds 0,1,2] [--epochs N] [--lr RATE]
        The history task needs --lr 3e-4: at the default, right for the
        upscale task, its loss stays at chance.
  PY history_detector.py probe --task T --method dino-lr|... [--split S]
  PY history_detector.py evaluate --task T
        R\\results\\learned-detectors\\<task>-metrics.tsv from every score
        file.
  PY history_detector.py summary --task T
        <task>-summary.md: that table's main figures as Markdown.
  PY history_detector.py score --task T --method M [--pairs TSV] FILE...
        a whole picture's score (the three folds' models averaged), on
        files or on the two files of each line of a pair list.

PY is a Python with PyTorch, torchvision, timm and scikit-learn (run it
with -I -B). --split names what the training set leaves out, so the test
shows what does not carry over: `cv` (nothing), and per task the names in
SPLITS. Every split trains on two folds of artists and tests on the
third; one artist's pictures are all in one fold. The steps that use the
GPU wait for free memory on it (--gpu-wait MINUTES, before the step's
name) and use the CPU after that. `score` takes the CNNs, the probes
and hand-gbm.
"""
import argparse
import csv
import io
import math
import os
import queue
import random
import subprocess
import sys
import threading
import time
from multiprocessing import Pool

import numpy as np
from PIL import Image, ImageFilter

Image.MAX_IMAGE_PIXELS = None
HERE = os.path.dirname(os.path.abspath(__file__))
RESEARCH = os.path.normpath(os.path.join(HERE, "..", "..", "..", "Research"))
TAG = (b"Signature: 8a477f597d28d172789f06886806bc55\n"
       b"# history_detector.py: rebuildable from Research\\originals and Research\\made-upscale\n")

CROP = 512      # the square every history copy is encoded at
WINDOW = 448    # the part of it the detectors read
MARGIN = CROP - WINDOW  # the window starts 0..MARGIN px in, so a codec's block grid falls anywhere
PATCH = 112     # CNN patch; the window holds a 4 x 4 grid of them
BIG = 224       # patch of the frozen-feature probes and the hand-made statistics
FOLDS = 3

WEBP_BANDS = {"low": (50, 55, 60, 65), "mid": (70, 75, 80, 85), "high": (90, 95)}
AVIF_BANDS = {"low": (40, 45, 50, 55), "mid": (60, 65, 70, 75), "high": (80, 85, 90)}
# Encoder settings a copy is made with, and how often. `pil-*` is Pillow's
# libwebp or libavif (aom); `im-*` ImageMagick's (libwebp; libheif's aom).
WEBP_FAMILIES = [("pil-m4", 0.4), ("pil-m6", 0.2), ("im-sharp", 0.2), ("im-drawing", 0.2)]
AVIF_FAMILIES = [("pil-420-s6", 0.35), ("pil-444-s6", 0.25), ("pil-420-s9", 0.2), ("im-420", 0.2)]
BASE_FAMILIES = {"pil-m4", "pil-m6", "pil-420-s6", "pil-420-s9"}
DRAWN_KINDS = {"drawn", "pixiv-old", "small"}

SPLITS = {
    "history": {
        "cv": "nothing left out",
        "no-photo": "no photographs in training",
        "only-photo": "only photographs in training",
        "no-high": "no positive of the highest quality band (WebP 90-95, AVIF 80-90)",
        "base-families": "positives only from Pillow's 4:2:0 encoders (pil-m4, pil-m6, pil-420-s6, pil-420-s9)",
        "only-webp": "positives only whose codec is WebP",
        "only-avif": "positives only whose codec is AVIF",
    },
    "upscale": {
        "cv": "nothing left out",
        "no-photo": "no photographs in training",
        "only-photo": "only photographs in training",
        "no-waifu2x": "no waifu2x upscale in training",
        "no-realesrgan-anime": "no Real-ESRGAN x4plus-anime upscale in training",
        "no-animevideov3": "no Real-ESRGAN animevideov3 upscale in training",
        "no-realcugan": "no Real-CUGAN upscale in training",
        "no-ai": "no AI upscale in training (kernels only)",
        "only-ai": "no kernel upscale in training (AI only)",
    },
}


def task_dir(task):
    return os.path.join(RESEARCH, "set-history", task)


def results_dir():
    return os.path.join(RESEARCH, "results", "learned-detectors")


def weights_dir():
    return os.path.join(RESEARCH, "models", "detectors")


def ensure_set_root():
    root = os.path.join(RESEARCH, "set-history")
    os.makedirs(root, exist_ok=True)
    tag = os.path.join(root, "CACHEDIR.TAG")
    if not os.path.isfile(tag):
        with open(tag, "wb") as f:
            f.write(TAG)


def read_tsv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def write_tsv(path, rows, cols):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, cols, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


# ---------------------------------------------------------------- sources

def group_of(source):
    """The artist (or, for photographs, the camera folder) a source path
    belongs to: the folder after the collection's."""
    parts = source.split("\\")
    for key in ("Manual", "Pixiv", "[Us]", "Deviant", "Tumblr"):
        if key in parts[:-1]:
            return key + "/" + parts[parts.index(key) + 1]
    return "/".join(parts[:5])


def manifest():
    rows = read_tsv(os.path.join(RESEARCH, "originals", "manifest.tsv"))
    out = []
    for r in rows:
        if r["status"] not in ("ok", "copied") or not r["file"]:
            continue
        r["group"] = group_of(r["source"])
        r["ext"] = os.path.splitext(r["file"])[1].lower()
        out.append(r)
    return out


def fold_map(rows):
    """group -> fold. Within each kind the groups go, largest first, to the
    fold holding the fewest originals of that kind so far, so every fold
    gets its share of each kind and no group is split."""
    fold = {}
    for kind in sorted({r["kind"] for r in rows}):
        sizes = {}
        for r in rows:
            if r["kind"] == kind:
                sizes[r["group"]] = sizes.get(r["group"], 0) + 1
        load = [0] * FOLDS
        for g in fold:
            if g in sizes:
                load[fold[g]] += sizes[g]
        for g, n in sorted(sizes.items(), key=lambda t: (-t[1], t[0])):
            if g in fold:
                continue
            f = load.index(min(load))
            fold[g] = f
            load[f] += n
    return fold


def load_rgb(path):
    """The picture as RGB, transparency over white."""
    im = Image.open(path)
    im.load()
    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        white = Image.new("RGBA", im.size, (255, 255, 255, 255))
        return Image.alpha_composite(white, im).convert("RGB")
    return im.convert("RGB")


def busy_share(a):
    """The share of an RGB array's 16 px cells that hold something: a luma
    standard deviation over 4."""
    luma = a[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    h, w = luma.shape[0] // 16 * 16, luma.shape[1] // 16 * 16
    cells = luma[:h, :w].reshape(h // 16, 16, w // 16, 16).transpose(0, 2, 1, 3).reshape(-1, 256)
    return float((cells.std(axis=1) > 4).mean()) if len(cells) else 0.0


def pick_boxes(a, side, count, rng, tries=16):
    """Up to `count` side x side boxes (x, y) that don't overlap, each the
    busiest of `tries` random places: a flat background holds no trace of
    anything. None under a busy share of 0.1."""
    h, w = a.shape[:2]
    boxes = []
    for _ in range(count):
        best = None
        for _ in range(tries):
            x, y = rng.randint(0, w - side), rng.randint(0, h - side)
            if any(abs(x - bx) < side and abs(y - by) < side for bx, by in boxes):
                continue
            s = busy_share(a[y:y + side, x:x + side])
            if best is None or s > best[0]:
                best = (s, x, y)
        if best is None or best[0] < 0.1:
            break
        boxes.append((best[1], best[2]))
    return boxes


# ---------------------------------------------------------------- screen

def _screen_one(job):
    sid, path = job
    import study_metrics
    try:
        q, n = study_metrics.jpeg_history(path)
    except Exception as e:
        return sid, "error", str(e)[:80]
    return sid, "" if q is None else q, n


def cmd_screen(a):
    """jpeg_history on the lossless originals: screen.tsv (id, quality of
    the JPEG trace or empty, coefficient positions that showed a step)."""
    sys.path.insert(0, HERE)
    ensure_set_root()
    os.makedirs(task_dir("history"), exist_ok=True)
    out = os.path.join(task_dir("history"), "screen.tsv")
    done = {r["id"]: r for r in read_tsv(out)} if os.path.isfile(out) else {}
    jobs = [(r["id"], os.path.join(RESEARCH, "originals", r["file"])) for r in manifest()
            if r["ext"] == ".png" and r["width"] and min(int(r["width"]), int(r["height"])) >= CROP
            and r["id"] not in done]
    print(f"{len(done)} screened, {len(jobs)} to go", flush=True)
    rows = list(done.values())
    with Pool(a.workers) as pool:
        for k, (sid, q, n) in enumerate(pool.imap_unordered(_screen_one, jobs, chunksize=4)):
            rows.append({"id": sid, "quality": q, "positions": n})
            if k % 500 == 499:
                write_tsv(out, rows, ["id", "quality", "positions"])
                print(k + 1, flush=True)
    write_tsv(out, sorted(rows, key=lambda r: int(r["id"])), ["id", "quality", "positions"])
    flagged = sum(1 for r in rows if r["quality"] not in ("", "error"))
    print(f"{len(rows)} screened, {flagged} with a JPEG trace")


# ---------------------------------------------------------------- make-history

INDEX_COLS = ["item", "source", "crop", "kind", "group", "fold", "base", "cls", "label", "codec", "q", "band",
              "family", "detail", "ox", "oy", "file"]


def _magick(src, dst, args):
    r = subprocess.run(["magick", src, *args, dst], capture_output=True, text=True)
    if r.returncode != 0 or not os.path.isfile(dst):
        raise RuntimeError("magick: " + r.stderr.strip()[:200])


def encode_lossy(im, codec, q, family, dst_base, tmp_png):
    """Saves `im` as WebP or AVIF at quality q with the family's encoder
    settings; returns the file written."""
    dst = dst_base + ("." + codec)
    if family.startswith("im-"):
        im.save(tmp_png, compress_level=1)
        if family == "im-sharp":
            args = ["-quality", str(q), "-define", "webp:method=4", "-define", "webp:use-sharp-yuv=true"]
        elif family == "im-drawing":  # cwebp's `-preset drawing`
            args = ["-quality", str(q), "-define", "webp:method=4", "-define", "webp:sns-strength=25",
                    "-define", "webp:filter-sharpness=6", "-define", "webp:filter-strength=10"]
        else:
            args = ["-quality", str(q)]
        _magick(tmp_png, dst, args)
        os.remove(tmp_png)
    elif family == "pil-m4":
        im.save(dst, "WEBP", quality=q, method=4)
    elif family == "pil-m6":
        im.save(dst, "WEBP", quality=q, method=6)
    elif family == "pil-420-s6":
        im.save(dst, "AVIF", quality=q, subsampling="4:2:0", speed=6)
    elif family == "pil-444-s6":
        im.save(dst, "AVIF", quality=q, subsampling="4:4:4", speed=6)
    elif family == "pil-420-s9":
        im.save(dst, "AVIF", quality=q, subsampling="4:2:0", speed=9)
    else:
        raise ValueError(family)
    return dst


def jpeg_bytes(im, q, sub):
    b = io.BytesIO()
    im.save(b, "JPEG", quality=q, subsampling=sub)
    return b.getvalue()


def decoded(path_or_bytes):
    im = Image.open(io.BytesIO(path_or_bytes) if isinstance(path_or_bytes, bytes) else path_or_bytes)
    return im.convert("RGB")


def draw_lossy(rng, codec=None, band=None):
    """(codec, band, q, family), each drawn at random unless given."""
    codec = codec or rng.choice(["webp", "avif"])
    bands = WEBP_BANDS if codec == "webp" else AVIF_BANDS
    band = band or rng.choice(sorted(bands))
    fams = WEBP_FAMILIES if codec == "webp" else AVIF_FAMILIES
    family = rng.choices([f for f, _ in fams], [w for _, w in fams])[0]
    return codec, band, rng.choice(bands[band]), family


def _history_source(job):
    """One source picture's crops and copies: (id, index rows, why it was
    skipped). A source that fails part-way leaves no rows and no files."""
    src, out_root = job[0], job[1]
    try:
        return _history_copies(job)
    except Exception as e:
        import shutil
        for name in os.listdir(out_root):
            if name.startswith(src["id"] + "_"):
                shutil.rmtree(os.path.join(out_root, name), ignore_errors=True)
        return src["id"], [], "failed: " + str(e)[:120].replace("\n", " ").replace("\t", " ")


def _history_copies(job):
    src, out_root, libjxl = job
    rng = random.Random("history-" + src["id"])
    rows = []
    try:
        full = load_rgb(os.path.join(RESEARCH, "originals", src["file"]))
    except Exception as e:
        return src["id"], rows, "unreadable: " + str(e)[:80]
    # The copies carry pixels only: a colour profile would go into some
    # formats and not others, and cjxl refuses one of the wrong kind.
    full.info.pop("icc_profile", None)
    a = np.asarray(full)
    if min(a.shape[:2]) < CROP:
        return src["id"], rows, "smaller than the crop"
    boxes = pick_boxes(a, CROP, src["crops"], rng)
    if not boxes:
        return src["id"], rows, "no busy crop"
    for ci, (x, y) in enumerate(boxes):
        d = os.path.join(out_root, f"{src['id']}_{ci}")
        os.makedirs(d, exist_ok=True)
        tmp_png = os.path.join(d, "_tmp.png")
        crop = full.crop((x, y, x + CROP, y + CROP))
        ox, oy = rng.randint(0, MARGIN), rng.randint(0, MARGIN)

        def row(cls, label, file, codec="", q="", band="", family="", detail=""):
            rows.append({"source": src["id"], "crop": ci, "kind": src["kind"], "group": src["group"],
                         "fold": src["fold"], "base": src["base"], "cls": cls, "label": label, "codec": codec,
                         "q": q, "band": band, "family": family, "detail": detail, "ox": ox, "oy": oy,
                         "file": os.path.relpath(file, os.path.dirname(out_root)).replace("\\", "/")})

        def lossy(cls, im, name, codec=None, band=None, detail=""):
            codec, band, q, family = draw_lossy(rng, codec, band)
            f = encode_lossy(im, codec, q, family, os.path.join(d, name), tmp_png)
            row(cls or codec, 1, f, codec, q, band, family, detail)

        def lossy_then_jpeg(name):
            codec, band, q, family = draw_lossy(rng)
            f = encode_lossy(crop, codec, q, family, os.path.join(d, "_chain"), tmp_png)
            mid = decoded(f)
            mid.load()
            os.remove(f)
            jq, sub = rng.randint(90, 98), rng.choice([0, 2])
            out = os.path.join(d, name + ".jpg")
            with open(out, "wb") as fh:
                fh.write(jpeg_bytes(mid, jq, sub))
            row("chain_b", 1, out, codec, q, band, family, f"then jpeg q{jq} sub{sub}")

        if src["base"] == "lossless":
            f = os.path.join(d, "clean.png")
            crop.save(f)
            row("clean", 0, f)
            # A genuine reduction of the surroundings, where the picture is
            # large enough: what a web copy of a master is.
            side_max = min(a.shape[0], a.shape[1])
            factor = rng.choice([0.5, 0.6, 0.7, 0.8, 0.85])
            if CROP / factor > side_max:
                factor = CROP / side_max if side_max >= CROP / 0.85 else None
            reduced = None
            if factor:
                s = int(round(CROP / factor))
                rx = min(max(0, x + CROP // 2 - s // 2), a.shape[1] - s)
                ry = min(max(0, y + CROP // 2 - s // 2), a.shape[0] - s)
                kernel = rng.choice(["LANCZOS", "BICUBIC", "BOX", "BILINEAR"])
                reduced = full.crop((rx, ry, rx + s, ry + s)).resize((CROP, CROP), getattr(Image.Resampling, kernel))
                f = os.path.join(d, "reduced.png")
                reduced.save(f)
                row("reduced", 0, f, detail=f"x{factor:.3f} {kernel.lower()}")
            # A filtered copy: smoothing or sharpening that no codec did.
            how = rng.choice(["blur", "unsharp", "median"])
            if how == "blur":
                sigma = rng.choice([0.5, 0.7, 1.0])
                proc, detail = crop.filter(ImageFilter.GaussianBlur(sigma)), f"blur {sigma}"
            elif how == "unsharp":
                pct = rng.choice([60, 100, 150])
                proc, detail = crop.filter(ImageFilter.UnsharpMask(radius=1, percent=pct, threshold=0)), f"unsharp r1 {pct}%"
            else:
                proc, detail = crop.filter(ImageFilter.MedianFilter(3)), "median 3"
            f = os.path.join(d, "proc.png")
            proc.save(f)
            row("proc", 0, f, detail=detail)
            jq, sub = rng.randint(50, 98), rng.choice([0, 2])
            f = os.path.join(d, "jpeg.jpg")
            with open(f, "wb") as fh:
                fh.write(jpeg_bytes(crop, jq, sub))
            row("jpeg", 0, f, q=jq, detail=f"sub{sub}")
            # A second JPEG-only history: of the reduction, or saved twice.
            f = os.path.join(d, "jpeg2.jpg")
            if reduced is not None and rng.random() < 0.5:
                jq, sub = rng.randint(70, 95), rng.choice([0, 2])
                data, detail = jpeg_bytes(reduced, jq, sub), f"of the reduction, sub{sub}"
            else:
                q1, jq, sub = rng.randint(50, 90), rng.randint(80, 98), rng.choice([0, 2])
                data, detail = jpeg_bytes(decoded(jpeg_bytes(crop, q1, 2)), jq, sub), f"after jpeg q{q1}, sub{sub}"
            with open(f, "wb") as fh:
                fh.write(data)
            row("jpeg2", 0, f, q=jq, detail=detail)
            for codec, bands in (("webp", WEBP_BANDS), ("avif", AVIF_BANDS)):
                for band in rng.sample(sorted(bands), 2):
                    lossy(codec, crop, f"{codec}_{band}", codec, band)
            jq, sub = rng.randint(60, 95), rng.choice([0, 2])
            lossy("chain_a", decoded(jpeg_bytes(crop, jq, sub)), "chain_a", detail=f"after jpeg q{jq} sub{sub}")
            lossy_then_jpeg("chain_b")
            if rng.random() < 0.2:  # a lossy codec no detector is trained on
                dist = rng.choice([1, 2, 3])
                jxl, f = os.path.join(d, "_tmp.jxl"), os.path.join(d, "jxl.png")
                subprocess.run([os.path.join(libjxl, "cjxl"), os.path.join(d, "clean.png"), jxl, "-d", str(dist),
                                "--quiet"], check=True, capture_output=True)
                subprocess.run([os.path.join(libjxl, "djxl"), jxl, f, "--quiet"], check=True, capture_output=True)
                os.remove(jxl)
                row("jxl", -1, f, codec="jxl", q=dist)
        else:  # the source is a JPEG: its crop as it is, and copies of that
            f = os.path.join(d, "asis.png")
            crop.save(f)
            row("asis", 0, f)
            jq, sub = rng.randint(85, 98), rng.choice([0, 2])
            f = os.path.join(d, "rejpeg.jpg")
            with open(f, "wb") as fh:
                fh.write(jpeg_bytes(crop, jq, sub))
            row("rejpeg", 0, f, q=jq, detail=f"sub{sub}")
            lossy("webp", crop, "webp", "webp")
            lossy("avif", crop, "avif", "avif")
            lossy(None, crop, "either")
            lossy_then_jpeg("chain_b")
    return src["id"], rows, ""


def history_sources():
    """The source pictures of the history set, each with its kind, group,
    fold, base (lossless: never through a lossy codec as far as the
    manifest and the JPEG screen can tell; jpeg: a JPEG file) and number
    of crops."""
    rows = manifest()
    folds = fold_map(rows)
    screen = {r["id"]: r for r in read_tsv(os.path.join(task_dir("history"), "screen.tsv"))}
    rng = random.Random("history-sources")
    out, jpeg_pool = [], {}
    for r in rows:
        if r["ext"] == ".heic" or not r["width"] or min(int(r["width"]), int(r["height"])) < CROP:
            continue
        r["fold"] = folds[r["group"]]
        side = min(int(r["width"]), int(r["height"]))
        if r["ext"] == ".png":
            s = screen.get(r["id"])
            if s is None or s["quality"] != "":
                continue  # a JPEG trace, or not screened
            r["base"] = "lossless"
            # More crops where the kind is scarce or the picture large.
            r["crops"] = 4 if r["kind"] == "photo" else 2 if (r["kind"] == "drawn" and side >= 1100) else 1
            out.append(r)
        else:
            r["base"], r["crops"] = "jpeg", 1
            jpeg_pool.setdefault(r["kind"], []).append(r)
    # JPEG sources: a sample per kind, no group over a cap, so no artist
    # or camera fills it.
    for kind, want, cap in (("photo", 1500, 400), ("pixiv-old", 1500, 60), ("small", 150, 150)):
        pool = sorted(jpeg_pool.get(kind, []), key=lambda r: int(r["id"]))
        rng.shuffle(pool)
        per, taken = {}, 0
        for r in pool:
            if taken >= want or per.get(r["group"], 0) >= cap:
                continue
            per[r["group"]] = per.get(r["group"], 0) + 1
            taken += 1
            out.append(r)
    return out


def cmd_make_history(a):
    ensure_set_root()
    root = task_dir("history")
    items = os.path.join(root, "items")
    os.makedirs(items, exist_ok=True)
    index = os.path.join(root, "index.tsv")
    part = os.path.join(root, "index.part.tsv")
    rows = read_tsv(part) if os.path.isfile(part) else []
    done = {r["source"] for r in rows}
    skipped_path = os.path.join(root, "skipped.tsv")
    skipped = read_tsv(skipped_path) if os.path.isfile(skipped_path) else []
    done |= {r["source"] for r in skipped}
    libjxl = os.environ.get("LIBJXL", "")
    sources = history_sources()
    if a.limit:
        sources = sources[::max(1, len(sources) // a.limit)][:a.limit]
    jobs = [(s, items, libjxl) for s in sources if s["id"] not in done]
    print(f"{len(sources)} sources, {len(jobs)} to make", flush=True)
    t0 = time.time()
    with Pool(a.workers) as pool:
        for k, (sid, new, why) in enumerate(pool.imap_unordered(_history_source, jobs, chunksize=2)):
            if why:
                skipped.append({"source": sid, "why": why})
                write_tsv(skipped_path, skipped, ["source", "why"])
            rows.extend(new)
            if k % 200 == 199:
                write_tsv(part, rows, INDEX_COLS[1:])
                print(f"{k + 1}/{len(jobs)} {time.time() - t0:.0f}s", flush=True)
    write_tsv(part, rows, INDEX_COLS[1:])
    rows.sort(key=lambda r: (int(r["source"]), int(r["crop"]), r["file"]))
    for i, r in enumerate(rows):
        r["item"] = i
    write_tsv(index, rows, INDEX_COLS)
    print(f"{len(rows)} items of {len({r['source'] for r in rows})} sources; {len(skipped)} sources skipped")


# ---------------------------------------------------------------- pick-upscale

UP_COLS = ["item", "id", "source", "kind", "group", "fold", "label", "cls", "up", "factor", "bin", "native", "again",
           "jpeg", "width", "height", "route", "file"]


def factor_bin(f):
    return "1.05-1.4" if f < 1.4 else "1.4-1.9" if f < 1.9 else "1.9-2.6" if f < 2.6 else "2.6-4"


def cmd_pick_upscale(a):
    """Per original of the made upscale set (every drawn one, a sample of
    the other kinds), up to two pictures not upscaled (a never-resampled
    one and a genuine reduction where both exist) and three upscaled ones
    (an AI one where there is one), each at least the window's size."""
    import re
    ensure_set_root()
    os.makedirs(task_dir("upscale"), exist_ok=True)
    man = {r["id"]: r for r in manifest()}
    folds = fold_map(list(man.values()))
    by = {}
    for r in read_tsv(os.path.join(RESEARCH, "made-upscale", "labels.tsv")):
        if r["original"] in man and min(int(r["width"]), int(r["height"])) >= WINDOW:
            by.setdefault(r["original"], []).append(r)
    rng = random.Random("upscale-pick")
    chosen = []
    for kind, want in (("drawn", None), ("photo", 2400), ("pixiv-old", 2400), ("small", 1000)):
        ids = sorted((o for o in by if man[o]["kind"] == kind), key=int)
        rng.shuffle(ids)
        chosen += ids if want is None else ids[:want]
    out = []
    for o in sorted(chosen, key=int):
        rows = sorted(by[o], key=lambda r: int(r["id"]))
        rng.shuffle(rows)
        for r in rows:
            m = re.search(r"(?:^|; )up ([\d.]+) ([^\s;]+)", r["route"])
            r["up"] = m.group(2).replace("ai:", "") if m else ("again" if r["upscaled"] == "1" else "")
            r["ai"] = bool(m and m.group(2).startswith("ai:"))
        neg = [r for r in rows if r["upscaled"] == "0"]
        native = [r for r in neg if r["native"] == "1"][:1]
        other = [r for r in neg if r["native"] == "0"][:1]
        take = native + other if native and other else neg[:2]
        pos = [r for r in rows if r["upscaled"] == "1"]
        ai = [r for r in pos if r["ai"]][:1]
        take += ai + [r for r in pos if not r["ai"]][:3 - len(ai)]
        for r in take:
            g = man[o]["group"]
            f = float(r["factor"])
            out.append({"id": r["id"], "source": o, "kind": r["kind"], "group": g, "fold": folds[g],
                        "label": r["upscaled"], "up": r["up"], "factor": r["factor"],
                        "cls": ("ai" if r["ai"] else "kernel") if r["upscaled"] == "1" else
                               ("native" if r["native"] == "1" else "reduced"),
                        "bin": factor_bin(f) if r["upscaled"] == "1" else "", "native": r["native"],
                        "again": int("; again " in r["route"]), "jpeg": int(r["file"].lower().endswith(".jpg")),
                        "width": r["width"], "height": r["height"], "route": r["route"], "file": r["file"]})
    out.sort(key=lambda r: int(r["id"]))
    for i, r in enumerate(out):
        r["item"] = i
    write_tsv(os.path.join(task_dir("upscale"), "index.tsv"), out, UP_COLS)
    print(f"{len(out)} pictures of {len(chosen)} originals")


# ---------------------------------------------------------------- cache

def load_index(task):
    return read_tsv(os.path.join(task_dir(task), "index.tsv"))


def pixels_path(task):
    return os.path.join(task_dir(task), "pixels.npy")


def _cache_chunk(job):
    task, rows = job
    out = np.zeros((len(rows), WINDOW, WINDOW, 3), dtype=np.uint8)
    for i, r in enumerate(rows):
        if task == "history":
            im = decoded(os.path.join(task_dir(task), r["file"]))
            x, y = int(r["ox"]), int(r["oy"])
        else:
            im = load_rgb(os.path.join(RESEARCH, "made-upscale", r["file"]))
            # The busiest of a few windows, the same for a rerun; the
            # middle one where none holds much.
            arr = np.asarray(im)
            boxes = pick_boxes(arr, WINDOW, 1, random.Random("upscale-window-" + r["id"]), tries=8)
            x, y = boxes[0] if boxes else ((arr.shape[1] - WINDOW) // 2, (arr.shape[0] - WINDOW) // 2)
        if task == "history" and im.size != (CROP, CROP):
            raise ValueError(f"{r['file']}: {im.size}")
        out[i] = np.asarray(im.crop((x, y, x + WINDOW, y + WINDOW)))
    # Written here, not sent back: a block of windows is too large for
    # the pool's pipe when memory is short.
    start = int(rows[0]["item"])
    mm = np.load(pixels_path(task) + ".part", mmap_mode="r+")
    mm[start:start + len(rows)] = out
    mm.flush()
    return len(rows)


def cmd_cache(a):
    rows = load_index(a.task)
    mm = new_array(pixels_path(a.task), np.uint8, (len(rows), WINDOW, WINDOW, 3))
    jobs = [(a.task, rows[i:i + 32]) for i in range(0, len(rows), 32)]
    t0, done = time.time(), 0
    with Pool(a.workers) as pool:
        for k, n in enumerate(pool.imap_unordered(_cache_chunk, jobs)):
            done += n
            if k % 200 == 199:
                print(f"{done}/{len(rows)} {time.time() - t0:.0f}s", flush=True)
    if done != len(rows):
        raise RuntimeError(f"{done} of {len(rows)} windows written")
    keep_array(mm, pixels_path(a.task))
    print(f"{len(rows)} windows in {pixels_path(a.task)}")


def new_array(path, dtype, shape):
    """A memory-mapped .npy being written beside `path`; keep_array puts
    it there, so a run that dies leaves no half-filled file a later step
    would read as whole."""
    return np.lib.format.open_memmap(path + ".part", mode="w+", dtype=dtype, shape=shape)


def keep_array(array, path):
    array.flush()
    array._mmap.close()
    os.replace(path + ".part", path)


def open_pixels(task):
    return np.load(pixels_path(task), mmap_mode="r")


def grid(block, side):
    """[n, 448, 448, 3] -> [n, k*k, side, side, 3]: the window's grid of
    side x side patches."""
    k = WINDOW // side
    n = block.shape[0]
    return block.reshape(n, k, side, k, side, 3).transpose(0, 1, 3, 2, 4, 5).reshape(n, k * k, side, side, 3)


# ---------------------------------------------------------------- hand-made statistics

_MASKS = {}


def spectrum_masks(n):
    """For an n x n patch's unshifted FFT: the Hann window, each bin's
    radial band (ten of 0.05 cycles per pixel, the corners beyond 0.5 as
    the eleventh), the bins from 0.25 up, and of those the ones within
    22.5 degrees of the horizontal and of the vertical axis."""
    if n not in _MASKS:
        w = np.hanning(n).astype(np.float32)
        fy, fx = np.meshgrid(np.fft.fftfreq(n), np.fft.fftfreq(n), indexing="ij")
        rad = np.hypot(fx, fy)
        ang = np.abs(np.arctan2(fy, fx))
        high = rad >= 0.25
        _MASKS[n] = (w[:, None] * w[None, :], np.minimum((rad / 0.05).astype(np.int64), 10), high,
                     high & ((ang < np.pi / 8) | (ang > 7 * np.pi / 8)), high & (np.abs(ang - np.pi / 2) < np.pi / 8))
    return _MASKS[n]


def hand_features(rgb):
    """One patch's hand-made statistics, a float32 vector. Per plane (luma
    and both chroma): the Fourier magnitudes of the mean absolute step
    between neighbours by position modulo 16 (a codec's block grid,
    whatever its phase), the shares of steps of 0, 1, 2, 3-4 and 5-8
    levels, the size of second differences against first, and the first
    differences' kurtosis. For luma also the residual's power by radial
    frequency band and by direction, the strongest periodicity of the
    second difference along rows and columns (resampling), and the share
    of columns and rows equal to their neighbour (nearest-neighbour
    enlargement)."""
    x = rgb.astype(np.float32)
    y = x @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    cb = x @ np.array([-0.168736, -0.331264, 0.5], dtype=np.float32)
    cr = x @ np.array([0.5, -0.418688, -0.081312], dtype=np.float32)
    out = []
    for p in (y, cb, cr):
        dh, dv = np.abs(np.diff(p, axis=1)), np.abs(np.diff(p, axis=0))
        mags = 0
        for prof in (dh.mean(axis=0), dv.mean(axis=1)):
            n = len(prof) // 16 * 16
            folded = prof[:n].reshape(-1, 16).mean(axis=0)
            f = np.abs(np.fft.rfft(folded))
            mags = mags + f[1:] / (f[0] + 1e-6)
        out.extend(mags / 2)
        d = np.concatenate([dh.ravel(), dv.ravel()])
        r = np.rint(d)
        out.extend([(r == 0).mean(), (r == 1).mean(), (r == 2).mean(), ((r >= 3) & (r <= 4)).mean(),
                    ((r >= 5) & (r <= 8)).mean()])
        d2 = np.abs(np.diff(p, n=2, axis=1)).mean() + np.abs(np.diff(p, n=2, axis=0)).mean()
        d1 = dh.mean() + dv.mean()
        s = np.diff(p, axis=1).ravel()
        kurt = float(((s - s.mean()) ** 4).mean() / (s.var() ** 2 + 1e-6))
        out.extend([math.log(d1 + 1e-3), math.log((d2 + 1e-3) / (d1 + 1e-3)), math.log(kurt + 1e-3)])
    win, bands, high, horiz, vert = spectrum_masks(y.shape[0])
    power = np.abs(np.fft.fft2((y - y.mean()) * win)) ** 2
    total = power.sum() + 1e-6
    out.extend(np.log(np.bincount(bands.ravel(), weights=power.ravel(), minlength=11) / total + 1e-9))
    hp = power[high].sum() + 1e-6
    out.extend([math.log(power[horiz].sum() / hp + 1e-9), math.log(power[vert].sum() / hp + 1e-9), math.log(total)])
    for axis in (1, 0):
        prof = np.abs(np.diff(y, n=2, axis=axis)).mean(axis=1 - axis)
        f = np.abs(np.fft.rfft(prof - prof.mean()))[2:]
        k = int(np.argmax(f))
        out.extend([math.log(f[k] / (np.median(f) + 1e-6) + 1e-6), (k + 2) / len(prof)])
    out.append(float((np.abs(np.diff(y, axis=1)).max(axis=0) == 0).mean()))
    out.append(float((np.abs(np.diff(y, axis=0)).max(axis=1) == 0).mean()))
    return np.asarray(out, dtype=np.float32)


def _hand_chunk(job):
    task, start, stop = job
    patches = grid(np.asarray(open_pixels(task)[start:stop]), BIG)
    return start, np.stack([[hand_features(p) for p in item] for item in patches])


def feature_path(task, feat):
    return os.path.join(task_dir(task), f"features-{feat}.npy")


def cmd_features(a):
    mm = open_pixels(a.task)
    n, per = len(mm), (WINDOW // BIG) ** 2
    if a.feat == "hand":
        dim = len(hand_features(np.zeros((BIG, BIG, 3), dtype=np.uint8)))
        out = new_array(feature_path(a.task, "hand"), np.float32, (n, per, dim))
        jobs = [(a.task, i, min(n, i + 32)) for i in range(0, n, 32)]
        with Pool(a.workers) as pool:
            for k, (start, block) in enumerate(pool.imap_unordered(_hand_chunk, jobs)):
                out[start:start + len(block)] = block
                if k % 200 == 199:
                    print(f"{(k + 1) * 32}/{n}", flush=True)
        keep_array(out, feature_path(a.task, "hand"))
        return
    import torch
    dev = pick_device()
    embed, dim = frozen_backbone(a.feat, dev)
    out = new_array(feature_path(a.task, a.feat), np.float16, (n, per, dim))
    t0 = time.time()
    for i in range(0, n, 32):
        patches = grid(np.asarray(mm[i:i + 32]), BIG)
        x = torch.from_numpy(patches.reshape(-1, BIG, BIG, 3)).to(dev)
        with torch.no_grad(), torch.autocast(dev.type, enabled=dev.type == "cuda"):
            f = embed(x)
        out[i:i + len(patches)] = f.float().cpu().numpy().reshape(len(patches), per, dim).astype(np.float16)
        if i % 3200 == 0:
            print(f"{i}/{n} {time.time() - t0:.0f}s", flush=True)
    keep_array(out, feature_path(a.task, a.feat))


GPU_WAIT_MIN = 240


def pick_device(need_gb=1.5):
    """The GPU once it has `need_gb` free, waiting up to GPU_WAIT_MIN
    (--gpu-wait) for the other programs that share it; the CPU after
    that."""
    import torch
    if not torch.cuda.is_available():
        return torch.device("cpu")
    for k in range(GPU_WAIT_MIN * 2 + 1):
        free, _ = torch.cuda.mem_get_info()
        if free >= need_gb * 2 ** 30:
            return torch.device("cuda")
        if k == 0:
            print(f"GPU has {free / 2 ** 30:.1f} GB free, waiting", flush=True)
        time.sleep(30)
    print("GPU still full: CPU", flush=True)
    return torch.device("cpu")


def frozen_backbone(name, dev):
    """(function from uint8 patches [n, s, s, 3] to features [n, dim], dim).
    dino: DINOv2 ViT-S/14 at the pixels' own scale, the class token and the
    mean patch token after blocks 3, 6, 9 and 12. vgg: VGG16, each
    channel's mean and standard deviation after its first three stages."""
    import torch
    mean = torch.tensor([0.485, 0.456, 0.406], device=dev).view(1, 3, 1, 1)
    std = torch.tensor([0.229, 0.224, 0.225], device=dev).view(1, 3, 1, 1)

    def prep(x):
        return (x.permute(0, 3, 1, 2).float() / 255 - mean) / std

    if name == "dino":
        import timm
        from timm.models.vision_transformer import checkpoint_filter_fn
        model = timm.create_model("vit_small_patch14_dinov2", pretrained=False, num_classes=0, dynamic_img_size=True)
        state = torch.load(os.path.join(RESEARCH, "models", "dinov2", "dinov2_vits14_pretrain.pth"),
                           map_location="cpu", weights_only=True)
        model.load_state_dict(checkpoint_filter_fn(state, model), strict=True)
        model = model.to(dev).eval()

        def embed(x):
            parts = []
            for tokens, prefix in model.get_intermediate_layers(prep(x), n=[2, 5, 8, 11], return_prefix_tokens=True,
                                                                norm=True):
                parts += [prefix[:, 0], tokens.mean(dim=1)]
            return torch.cat(parts, dim=1)
        return embed, 8 * 384
    if name == "vgg":
        import torchvision
        model = torchvision.models.vgg16()
        model.load_state_dict(torch.load(os.path.join(RESEARCH, "models", "torch", "hub", "checkpoints",
                                                      "vgg16-397923af.pth"), map_location="cpu", weights_only=True))
        layers = model.features[:16].to(dev).eval()  # through relu3_3

        def embed(x):
            x, parts = prep(x), []
            for i, layer in enumerate(layers):
                x = layer(x)
                if i in (3, 8, 15):  # relu1_2, relu2_2, relu3_3
                    parts += [x.mean(dim=(2, 3)), x.float().std(dim=(2, 3))]
            return torch.cat(parts, dim=1)
        return embed, 2 * (64 + 128 + 256)
    raise ValueError(name)


# ---------------------------------------------------------------- splits

def columns(task):
    """The index as arrays, plus the fields the splits and tables use."""
    rows = load_index(task)
    c = {k: np.array([r[k] for r in rows]) for k in rows[0]}
    c["label"] = c["label"].astype(int)
    c["fold"] = c["fold"].astype(int)
    c["photo"] = c["kind"] == "photo"
    return c


def run_masks(task, c, split, fold):
    """(training items, test items) of one run. Every run tests the whole
    fold; the split only takes pictures out of the other two folds'."""
    test = c["fold"] == fold
    train = ~test & (c["label"] >= 0)
    pos = c["label"] == 1
    if split == "no-photo":
        train &= ~c["photo"]
    elif split == "only-photo":
        train &= c["photo"]
    elif split != "cv" and task == "history":
        if split == "no-high":
            train &= ~(pos & (c["band"] == "high"))
        elif split == "base-families":
            train &= ~(pos & ~np.isin(c["family"], sorted(BASE_FAMILIES)))
        elif split == "only-webp":
            train &= ~(pos & (c["codec"] != "webp"))
        elif split == "only-avif":
            train &= ~(pos & (c["codec"] != "avif"))
        else:
            raise ValueError(split)
    elif split != "cv":
        ai = c["cls"] == "ai"
        if split == "no-waifu2x":
            train &= ~np.char.startswith(c["up"], "waifu2x")
        elif split == "no-realesrgan-anime":
            train &= c["up"] != "realesrgan-anime"
        elif split == "no-animevideov3":
            train &= c["up"] != "realesr-animevideov3"
        elif split == "no-realcugan":
            train &= c["up"] != "realcugan-se"
        elif split == "no-ai":
            train &= ~ai
        elif split == "only-ai":
            train &= ~(pos & ~ai)
        else:
            raise ValueError(split)
    return train, test


def scores_path(task, method, split):
    d = os.path.join(results_dir(), "scores")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{task}.{method}.{split}.npy")


def save_scores(task, method, split, fold, items, scores, n):
    """Puts one run's patch scores into the split's file; pictures no run
    of the split tested stay NaN."""
    path = scores_path(task, method, split)
    if os.path.isfile(path):
        full = np.load(path)
    else:
        full = np.full((n, scores.shape[1]), np.nan, dtype=np.float32)
    full[items] = scores
    np.save(path, full)


# ---------------------------------------------------------------- the CNN

def highpass_kernels():
    """Ten 5 x 5 difference filters: first, second and third differences
    along rows and columns, second differences along both diagonals, and
    the 3 x 3 and 5 x 5 residual filters of steganalysis (KV)."""
    k = np.zeros((10, 5, 5), dtype=np.float32)
    k[0, 2, 1:3] = [-1, 1]
    k[1, 1:3, 2] = [-1, 1]
    k[2, 2, 1:4] = [1, -2, 1]
    k[3, 1:4, 2] = [1, -2, 1]
    k[4, [1, 2, 3], [1, 2, 3]] = [1, -2, 1]
    k[5, [1, 2, 3], [3, 2, 1]] = [1, -2, 1]
    k[6, 1:4, 1:4] = np.array([[-1, 2, -1], [2, -4, 2], [-1, 2, -1]]) / 4
    k[7] = np.array([[-1, 2, -2, 2, -1], [2, -6, 8, -6, 2], [-2, 8, -12, 8, -2], [2, -6, 8, -6, 2],
                     [-1, 2, -2, 2, -1]]) / 12
    k[8, 2, 1:5] = [-1, 3, -3, 1]
    k[9, 1:5, 2] = [-1, 3, -3, 1]
    return k


def build_cnn(front):
    """The patch network: uint8 patches [n, s, s, 3] -> logits [n]. One
    3 x 3 convolution at full resolution, then three stride-2 stages of
    two, and each channel's mean and standard deviation over the patch
    into one linear layer. `highpass` puts the fixed difference filters in front,
    each on every colour channel, so the network sees residuals in grey
    levels and never the picture."""
    import torch
    from torch import nn
    import torch.nn.functional as F

    def block(i, o, stride):
        return nn.Sequential(nn.Conv2d(i, o, 3, stride, 1, bias=False), nn.BatchNorm2d(o), nn.ReLU(inplace=True))

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.front = front
            if front == "highpass":
                k = torch.from_numpy(highpass_kernels())
                self.register_buffer("filters", k.repeat(3, 1, 1).unsqueeze(1))
                first = 30
            else:
                first = 3
            self.body = nn.Sequential(block(first, 32, 1), block(32, 48, 2), block(48, 64, 1), block(64, 96, 2),
                                      block(96, 96, 1), block(96, 128, 2), block(128, 128, 1))
            self.head = nn.Linear(256, 1)

        def forward(self, x):
            x = x.permute(0, 3, 1, 2).float()
            if self.front == "highpass":
                x = F.conv2d(x, self.filters, groups=3) / 4  # no padding: a border would read as an edge
            else:
                x = (x - 127.5) / 64
            x = self.body(x).float()
            return self.head(torch.cat([x.mean(dim=(2, 3)), x.std(dim=(2, 3))], dim=1)).squeeze(1)

    return Net()


class Reader:
    """Reads whole windows from pixels.npy by file offset, so several
    threads read at once."""

    def __init__(self, task):
        mm = open_pixels(task)
        self.path, self.offset, self.n = pixels_path(task), mm.offset, len(mm)
        self.size = WINDOW * WINDOW * 3
        self.local = threading.local()

    def get(self, ids):
        f = getattr(self.local, "f", None)
        if f is None:
            f = self.local.f = open(self.path, "rb", buffering=0)
        out = np.empty((len(ids), WINDOW, WINDOW, 3), dtype=np.uint8)
        for k, i in enumerate(ids):
            f.seek(self.offset + int(i) * self.size)
            if f.readinto(memoryview(out[k]).cast("B")) != self.size:
                raise IOError(f"short read of window {i}")
        return out


def train_batches(reader, items, labels, epochs, seed, per_item=6, chunk=24, threads=3):
    """Yields (uint8 patches, labels) for `epochs` passes over `items`:
    from each window `per_item` patches at random places (any phase of a
    codec's grid), half of them mirrored."""
    q = queue.Queue(maxsize=12)
    order = []
    rng = np.random.default_rng(seed)
    for _ in range(math.ceil(epochs)):
        order.append(rng.permutation(items))
    order = np.concatenate(order)[:int(round(epochs * len(items)))]
    chunks = [order[i:i + chunk] for i in range(0, len(order), chunk)]
    lock, pos = threading.Lock(), [0]

    def work(tid):
        r = np.random.default_rng(seed * 1000 + tid)
        while True:
            with lock:
                k = pos[0]
                pos[0] += 1
            if k >= len(chunks):
                q.put(None)
                return
            ids = chunks[k]
            block = reader.get(ids)
            xs = np.empty((len(ids) * per_item, PATCH, PATCH, 3), dtype=np.uint8)
            for i in range(len(ids)):
                for j in range(per_item):
                    x, y = r.integers(0, WINDOW - PATCH + 1, size=2)
                    p = block[i, y:y + PATCH, x:x + PATCH]
                    xs[i * per_item + j] = p[:, ::-1] if r.random() < 0.5 else p
            q.put((xs, np.repeat(labels[ids], per_item).astype(np.float32)))

    for t in range(threads):
        threading.Thread(target=work, args=(t,), daemon=True).start()
    ended = 0
    while ended < threads:
        b = q.get()
        if b is None:
            ended += 1
        else:
            yield b


def cnn_scores(net, reader, items, dev):
    """[len(items), 16] logits: the 4 x 4 grid of patches of each window."""
    import torch
    net.eval()
    out = np.empty((len(items), (WINDOW // PATCH) ** 2), dtype=np.float32)
    with torch.no_grad():
        for i in range(0, len(items), 32):
            p = grid(reader.get(items[i:i + 32]), PATCH)
            x = torch.from_numpy(p.reshape(-1, PATCH, PATCH, 3)).to(dev)
            with torch.autocast(dev.type, enabled=dev.type == "cuda"):
                s = net(x)
            out[i:i + len(p)] = s.float().cpu().numpy().reshape(len(p), -1)
    return out


def cnn_weights_path(task, front, split, fold):
    return os.path.join(weights_dir(), f"{task}-cnn-{front}-{split}-fold{fold}.pt")


def cmd_train_cnn(a):
    import torch
    from sklearn.metrics import roc_auc_score
    os.makedirs(weights_dir(), exist_ok=True)
    c = columns(a.task)
    reader = Reader(a.task)
    for fold in [int(f) for f in a.folds.split(",")]:
        train, test = run_masks(a.task, c, a.split, fold)
        items, y = np.flatnonzero(train), c["label"].astype(np.float32)
        tested = np.flatnonzero(test)
        if a.trial:  # a quick look that the run works: nothing is kept
            pick = np.random.default_rng(0)
            items, tested = pick.choice(items, a.trial, replace=False), pick.choice(tested, a.trial, replace=False)
        dev = pick_device()
        torch.manual_seed(fold)
        net = build_cnn(a.front).to(dev)
        steps = math.ceil(round(a.epochs * len(items)) / 24)
        opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=1e-4)
        sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, total_steps=steps, pct_start=0.1)
        scaler = torch.amp.GradScaler(enabled=dev.type == "cuda")
        # Both classes weigh the same whatever the set's mix.
        weight = torch.tensor(float((y[items] == 0).sum() / max(1, (y[items] == 1).sum())), device=dev)
        loss_fn = torch.nn.BCEWithLogitsLoss(pos_weight=weight)
        print(f"{a.task} cnn-{a.front} {a.split} fold {fold}: {len(items)} training pictures "
              f"({int((y[items] == 1).sum())} positive), {int(test.sum())} test, {steps} steps on {dev}", flush=True)
        net.train()
        t0, run, k = time.time(), 0.0, 0
        for xb, yb in train_batches(reader, items, y, a.epochs, seed=fold):
            xb, yb = torch.from_numpy(xb).to(dev), torch.from_numpy(yb).to(dev)
            with torch.autocast(dev.type, enabled=dev.type == "cuda"):
                loss = loss_fn(net(xb), yb)
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            if k < steps - 1:
                sched.step()
            run, k = run + loss.item(), k + 1
            if k % 250 == 0:
                print(f"  step {k}/{steps} loss {run / 250:.4f} {time.time() - t0:.0f}s", flush=True)
                run = 0.0
        s = cnn_scores(net, reader, tested, dev)
        if not a.trial:
            save_scores(a.task, f"cnn-{a.front}", a.split, fold, tested, s, len(y))
            torch.save(net.state_dict(), cnn_weights_path(a.task, a.front, a.split, fold))
        known = c["label"][tested] >= 0
        print(f"  fold {fold}: AUC of the mean patch score {roc_auc_score(c['label'][tested][known], s.mean(axis=1)[known]):.4f}"
              f" in {time.time() - t0:.0f}s", flush=True)


# ---------------------------------------------------------------- probes

def fit_probe(x, y, hidden, dev, seed, epochs=12):
    """A standardised linear model (hidden 0) or a one-hidden-layer
    network on feature rows; returns a function from rows to logits and
    what a later call needs to rebuild it."""
    import torch
    from torch import nn
    torch.manual_seed(seed)
    mean = x.mean(axis=0, dtype=np.float64).astype(np.float32)
    std = x.astype(np.float32).std(axis=0) + 1e-4
    d = x.shape[1]
    net = (nn.Linear(d, 1) if not hidden else
           nn.Sequential(nn.Linear(d, hidden), nn.ReLU(), nn.Dropout(0.2), nn.Linear(hidden, 1))).to(dev)
    m, s = torch.from_numpy(mean).to(dev), torch.from_numpy(std).to(dev)
    steps = epochs * math.ceil(len(x) / 2048)
    opt = torch.optim.AdamW(net.parameters(), lr=1e-3, weight_decay=1e-3)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=1e-3, total_steps=steps, pct_start=0.1)
    weight = torch.tensor(float((y == 0).sum() / max(1, (y == 1).sum())), device=dev)
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=weight)
    rng = np.random.default_rng(seed)
    net.train()
    for _ in range(epochs):
        order = rng.permutation(len(x))
        for i in range(0, len(order), 2048):
            b = np.sort(order[i:i + 2048])
            xb = (torch.from_numpy(x[b].astype(np.float32)).to(dev) - m) / s
            loss = loss_fn(net(xb).squeeze(1), torch.from_numpy(y[b].astype(np.float32)).to(dev))
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            sched.step()
    net.eval()

    def predict(rows):
        out = []
        with torch.no_grad():
            for i in range(0, len(rows), 8192):
                xb = (torch.from_numpy(rows[i:i + 8192].astype(np.float32)).to(dev) - m) / s
                out.append(net(xb).squeeze(1).cpu().numpy())
        return np.concatenate(out)

    return predict, {"mean": mean, "std": std, "hidden": hidden, "state": {k: v.cpu() for k, v in net.state_dict().items()}}


def probe_weights_path(task, method, split, fold):
    return os.path.join(weights_dir(), f"{task}-{method}-{split}-fold{fold}.pt")


def cmd_probe(a):
    import torch
    from sklearn.metrics import roc_auc_score
    os.makedirs(weights_dir(), exist_ok=True)
    feat, kind = a.method.split("-")
    c = columns(a.task)
    f = np.load(feature_path(a.task, feat), mmap_mode="r")
    n, per, dim = f.shape
    y = c["label"]
    dev = torch.device("cpu")  # a probe is one or two small layers: the GPU would not help
    # More threads on steps this small only wait for each other where
    # the cores are shared.
    torch.set_num_threads(2)
    for fold in [int(x) for x in a.folds.split(",")]:
        train, test = run_masks(a.task, c, a.split, fold)
        tr, te = np.flatnonzero(train), np.flatnonzero(test)
        xtr = np.asarray(f[tr]).reshape(-1, dim)
        ytr = np.repeat(y[tr], per)
        t0 = time.time()
        if kind == "gbm":
            from sklearn.ensemble import HistGradientBoostingClassifier
            model = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.1, class_weight="balanced",
                                                   random_state=fold)
            model.fit(xtr, ytr)
            s = model.decision_function(np.asarray(f[te]).reshape(-1, dim))
            import pickle
            with open(probe_weights_path(a.task, a.method, a.split, fold)[:-3] + ".pkl", "wb") as fh:
                pickle.dump(model, fh)
        else:
            predict, state = fit_probe(xtr, ytr, 256 if kind == "mlp" else 0, dev, fold)
            s = predict(np.asarray(f[te]).reshape(-1, dim))
            torch.save(state, probe_weights_path(a.task, a.method, a.split, fold))
        s = s.reshape(len(te), per).astype(np.float32)
        save_scores(a.task, a.method, a.split, fold, te, s, n)
        known = y[te] >= 0
        print(f"{a.task} {a.method} {a.split} fold {fold}: {len(tr)} training pictures, AUC of the mean patch score "
              f"{roc_auc_score(y[te][known], s.mean(axis=1)[known]):.4f} in {time.time() - t0:.0f}s", flush=True)


# ---------------------------------------------------------------- evaluate

POOLS = ["mean", "top4", "max", "median"]


def pool_scores(s, how):
    """Patch logits [n, p] -> one score per picture. top4: the mean of the
    highest quarter, so a trace on part of the picture is enough."""
    if how == "mean":
        return s.mean(axis=1)
    if how == "max":
        return s.max(axis=1)
    if how == "median":
        return np.median(s, axis=1)
    k = max(1, s.shape[1] // 4)
    return np.sort(s, axis=1)[:, -k:].mean(axis=1)


def threshold_at(neg, rate):
    """The score above which at most `rate` of `neg` lie."""
    k = int(math.floor(rate * len(neg)))
    return float(np.sort(neg)[::-1][k]) if len(neg) > k else float("inf")


def groups_of(task, c):
    """(positive groups, negative groups, the untouched negatives): name ->
    mask. A detector's thresholds come from the untouched pictures."""
    pos, neg = {}, {}
    y = c["label"]
    kinds = sorted(set(c["kind"]))
    if task == "history":
        p = y == 1
        plain = p & np.isin(c["cls"], ["webp", "avif"])
        untouched = (y == 0) & np.isin(c["cls"], ["clean", "reduced"])
        pos["all"] = p
        for codec, bands in (("webp", WEBP_BANDS), ("avif", AVIF_BANDS)):
            pos[codec] = p & (c["codec"] == codec)
            for band in ("low", "mid", "high"):
                pos[f"{codec} {band} (q{bands[band][0]}-{bands[band][-1]}), saved lossless"] = plain & (c["codec"] == codec) & (c["band"] == band)
            for q in sorted({int(v) for v in c["q"][plain & (c["codec"] == codec)]}):
                pos[f"{codec} q{q}, saved lossless"] = plain & (c["codec"] == codec) & (c["q"] == str(q))
            pos[f"jpeg then {codec}"] = p & (c["cls"] == "chain_a") & (c["codec"] == codec)
            pos[f"{codec} then jpeg q90-98"] = p & (c["cls"] == "chain_b") & (c["codec"] == codec)
            for band in ("low", "mid", "high"):
                pos[f"{codec} {band}, all chains too"] = p & (c["codec"] == codec) & (c["band"] == band)
        for fam in sorted(set(c["family"][p])):
            pos[f"family {fam}"] = p & (c["family"] == fam)
        for k in kinds:
            pos[f"kind {k}"] = p & (c["kind"] == k)
            pos[f"kind {k}, lossless source"] = p & (c["kind"] == k) & (c["base"] == "lossless")
        pos["source lossless"] = p & (c["base"] == "lossless")
        pos["source a JPEG"] = p & (c["base"] == "jpeg")
        pos["drawn kinds"] = p & ~c["photo"]
        neg["untouched (clean and reduced)"] = untouched
        for cls in ("clean", "reduced", "proc", "jpeg", "jpeg2", "asis", "rejpeg"):
            neg[cls] = (y == 0) & (c["cls"] == cls)
        for d in ("blur", "unsharp", "median"):
            neg[f"proc {d}"] = (y == 0) & (c["cls"] == "proc") & np.char.startswith(c["detail"], d)
        for k in kinds:
            neg[f"untouched, kind {k}"] = untouched & (c["kind"] == k)
            neg[f"asis, kind {k}"] = (y == 0) & (c["cls"] == "asis") & (c["kind"] == k)
        neg["every negative"] = y == 0
        for dist in ("1", "2", "3"):
            pos[f"jpeg xl distance {dist}, saved lossless (a codec never trained on)"] = (c["cls"] == "jxl") & (c["q"] == dist)
    else:
        p = y == 1
        untouched = y == 0
        pos["all"] = p
        pos["kernel"] = p & (c["cls"] == "kernel")
        pos["ai"] = p & (c["cls"] == "ai")
        for up in sorted(set(c["up"][p])):
            m = p & (c["up"] == up)
            pos[f"up {up}"] = m
            for b in sorted(set(c["bin"][m])):
                pos[f"up {up} x{b}"] = m & (c["bin"] == b)
            pos[f"up {up}, png"] = m & (c["jpeg"] == "0")
            pos[f"up {up}, jpeg"] = m & (c["jpeg"] == "1")
        for b in sorted(set(c["bin"][p])):
            pos[f"factor {b}"] = p & (c["bin"] == b)
        pos["saved as png"] = p & (c["jpeg"] == "0")
        pos["saved as jpeg"] = p & (c["jpeg"] == "1")
        pos["resampled again after"] = p & (c["again"] == "1") & (c["up"] != "again")
        for k in kinds:
            pos[f"kind {k}"] = p & (c["kind"] == k)
            pos[f"kind {k}, kernel"] = p & (c["kind"] == k) & (c["cls"] == "kernel")
            pos[f"kind {k}, ai"] = p & (c["kind"] == k) & (c["cls"] == "ai")
        pos["drawn kinds"] = p & ~c["photo"]
        neg["untouched (not upscaled)"] = untouched
        neg["native"] = untouched & (c["cls"] == "native")
        neg["reduced"] = untouched & (c["cls"] == "reduced")
        neg["not upscaled, png"] = untouched & (c["jpeg"] == "0")
        neg["not upscaled, jpeg"] = untouched & (c["jpeg"] == "1")
        for k in kinds:
            neg[f"untouched, kind {k}"] = untouched & (c["kind"] == k)
    return pos, neg, untouched


def metric_rows(task, c, s, method, split, label):
    """One table row per pooling and group, over the pictures with a score."""
    from sklearn.metrics import roc_auc_score
    have = ~np.isnan(s).any(axis=1)
    pos, neg, untouched = groups_of(task, c)
    rows = []
    for how in POOLS:
        v = np.full(len(s), np.nan)
        v[have] = pool_scores(s[have], how)
        base = v[untouched & have]
        if len(base) < 10:
            continue
        t1, t01 = threshold_at(base, 0.01), threshold_at(base, 0.001)

        def add(kind, name, mask, ref, t1=t1, t01=t01):
            x = v[mask & have]
            if len(x) == 0:
                return
            row = {"task": task, "method": method, "split": split, "tested": label, "pooling": how, "side": kind,
                   "group": name, "n": len(x), "negatives": len(ref),
                   "flag_at_1pct": round(float((x > t1).mean()), 4), "flag_at_0.1pct": round(float((x > t01).mean()), 4),
                   "threshold_1pct": round(t1, 3), "threshold_0.1pct": round(t01, 3), "auc": ""}
            if kind != "negative" and len(ref):
                row["auc"] = round(float(roc_auc_score(np.r_[np.ones(len(x)), np.zeros(len(ref))], np.r_[x, ref])), 4)
            rows.append(row)

        for name, mask in pos.items():
            add("positive", name, mask, base)
        for name, mask in neg.items():
            add("negative", name, mask, base)
        if task == "history":
            # The untouched pictures are a small part of what a collection
            # holds: the same groups again with the thresholds that 1 % and
            # 0.1 % of every negative exceed, pictures with a JPEG history
            # and processed ones included.
            every = v[(c["label"] == 0) & have]
            e1, e01 = threshold_at(every, 0.01), threshold_at(every, 0.001)
            for name, mask in pos.items():
                add("positive, every negative", name, mask, every, e1, e01)
        # Within one kind of content: its positives against its own
        # untouched pictures, with thresholds of its own.
        for k in sorted(set(c["kind"])) + ["drawn kinds"]:
            km = ~c["photo"] if k == "drawn kinds" else c["kind"] == k
            own = v[untouched & have & km]
            x = v[(c["label"] == 1) & have & km]
            if len(own) < 100 or len(x) == 0:
                continue
            o1, o01 = threshold_at(own, 0.01), threshold_at(own, 0.001)
            rows.append({"task": task, "method": method, "split": split, "tested": label, "pooling": how,
                         "side": "positive", "group": f"{k}, against its own untouched", "n": len(x),
                         "negatives": len(own), "flag_at_1pct": round(float((x > o1).mean()), 4),
                         "flag_at_0.1pct": round(float((x > o01).mean()), 4), "threshold_1pct": round(o1, 3),
                         "threshold_0.1pct": round(o01, 3),
                         "auc": round(float(roc_auc_score(np.r_[np.ones(len(x)), np.zeros(len(own))], np.r_[x, own])), 4)})
    return rows


METRIC_COLS = ["task", "method", "split", "tested", "pooling", "side", "group", "n", "negatives", "flag_at_1pct",
               "flag_at_0.1pct", "threshold_1pct", "threshold_0.1pct", "auc"]


def cmd_evaluate(a):
    """<task>-metrics.tsv: for every score file, per pooling rule and
    group, how many pictures score over the thresholds that 1 % and 0.1 %
    of the untouched pictures exceed (for a positive group the detection
    rate, for a negative one its false alarms), and the AUC against the
    untouched. A split that left something out is tested on the folds it
    ran on, and `cv` again on exactly those pictures (`tested` names the
    split whose pictures they are), so the two rows differ only in what
    the training saw."""
    c = columns(a.task)
    d = os.path.join(results_dir(), "scores")
    rows = []
    files = sorted(f for f in os.listdir(d) if f.startswith(a.task + ".") and f.endswith(".npy"))
    cv = {}
    for f in files:
        _, method, split = f[:-4].split(".")
        s = np.load(os.path.join(d, f))
        if split == "cv":
            cv[method] = s
            rows += metric_rows(a.task, c, s, method, "cv", "all folds")
    for f in files:
        _, method, split = f[:-4].split(".")
        if split == "cv":
            continue
        s = np.load(os.path.join(d, f))
        rows += metric_rows(a.task, c, s, method, split, split)
        if method in cv:
            ref = cv[method].copy()
            ref[np.isnan(s).any(axis=1)] = np.nan
            rows += metric_rows(a.task, c, ref, method, "cv", split)
    out = os.path.join(results_dir(), f"{a.task}-metrics.tsv")
    write_tsv(out, rows, METRIC_COLS)
    print(f"{len(rows)} rows in {out}")


HELD_OUT_GROUPS = {  # split -> the groups its training never saw, then one it did see for comparison
    "history": {
        "no-photo": ["photo, against its own untouched", "kind photo", "drawn kinds"],
        "only-photo": ["drawn kinds, against its own untouched", "drawn kinds", "kind photo"],
        "no-high": ["webp high (q90-95), saved lossless", "avif high (q80-90), saved lossless",
                    "webp mid (q70-85), saved lossless", "avif mid (q60-75), saved lossless"],
        "base-families": ["family im-sharp", "family im-drawing", "family pil-444-s6", "family im-420",
                          "family pil-m4", "family pil-420-s6"],
        "only-webp": ["avif", "webp"],
        "only-avif": ["webp", "avif"],
    },
    "upscale": {
        "no-photo": ["photo, against its own untouched", "kind photo", "drawn kinds"],
        "only-photo": ["drawn kinds, against its own untouched", "drawn kinds", "kind photo"],
        "no-waifu2x": ["up waifu2x-cunet", "up waifu2x-cunet-n1", "kernel"],
        "no-realesrgan-anime": ["up realesrgan-anime", "kernel"],
        "no-animevideov3": ["up realesr-animevideov3", "kernel"],
        "no-realcugan": ["up realcugan-se", "kernel"],
        "no-ai": ["ai", "up waifu2x-cunet", "up waifu2x-cunet-n1", "up realesrgan-anime", "up realesr-animevideov3",
                  "up realcugan-se", "kernel"],
        "only-ai": ["kernel", "ai"],
    },
}


def cmd_summary(a):
    """<task>-summary.md from <task>-metrics.tsv: per detector the overall
    figures under each pooling rule, every group under mean pooling, and
    for each split that left something out the held-out groups beside
    `cv` on the same pictures."""
    rows = read_tsv(os.path.join(results_dir(), f"{a.task}-metrics.tsv"))
    key = {}
    for r in rows:
        key[(r["method"], r["split"], r["tested"], r["pooling"], r["side"], r["group"])] = r
    methods = sorted({r["method"] for r in rows if r["split"] == "cv" and r["tested"] == "all folds"})
    out = [f"# {a.task}: the detectors' figures", "",
           "Written by `history_detector.py summary` from `" + a.task + "-metrics.tsv`. A cell `a / b` is the share of the group's pictures scoring over the thresholds that 1 % and 0.1 % of the untouched pictures exceed: the detection rate for positives, the false alarms for negatives. Every picture is scored by a model that saw none of its artist's pictures.", ""]

    def pct(v):
        return f"{100 * float(v):.1f}"

    def cell(r):
        return "–" if r is None else f"{pct(r['flag_at_1pct'])} / {pct(r['flag_at_0.1pct'])}"

    out += ["## Overall, by pooling rule", "",
            "| Detector | Pooling | Positives | Untouched | AUC | Found at 1 % | Found at 0.1 % |", "|---|---|---|---|---|---|---|"]
    for m in methods:
        for how in POOLS:
            r = key.get((m, "cv", "all folds", how, "positive", "all"))
            if r:
                out.append(f"| {m} | {how} | {r['n']} | {r['negatives']} | {r['auc']} | {pct(r['flag_at_1pct'])} % | {pct(r['flag_at_0.1pct'])} % |")
    out += ["", "The CNNs score sixteen 112 px patches a picture, the others four 224 px patches, for which `top4` is `max`."]
    if any(k[4] == "positive, every negative" for k in key):
        out += ["", "## Overall, thresholds from every negative", "",
                "The same with the thresholds that 1 % and 0.1 % of all the negatives exceed (pictures with a JPEG history only and processed ones included), and the AUC against all of them.", "",
                "| Detector | Pooling | Positives | Negatives | AUC | Found at 1 % | Found at 0.1 % |", "|---|---|---|---|---|---|---|"]
        for m in methods:
            for how in POOLS:
                r = key.get((m, "cv", "all folds", how, "positive, every negative", "all"))
                if r:
                    out.append(f"| {m} | {how} | {r['n']} | {r['negatives']} | {r['auc']} | {pct(r['flag_at_1pct'])} % | {pct(r['flag_at_0.1pct'])} % |")
    for side, title in (("positive", "Detection by group (mean pooling)"), ("negative", "False alarms by group (mean pooling)"),
                        ("positive, every negative", "Detection by group, thresholds from every negative (mean pooling)")):
        names = []
        for r in rows:
            if (r["split"], r["tested"], r["pooling"], r["side"]) == ("cv", "all folds", "mean", side) and r["group"] not in names:
                names.append(r["group"])
        if not names:
            continue
        out += ["", f"## {title}", ""]
        if side == "positive, every negative":
            out += ["Here the two thresholds are the scores that 1 % and 0.1 % of all the negatives exceed: the untouched pictures, those with a JPEG history only, and the blurred, sharpened and median-filtered ones.", ""]
        out += ["| Group | Pictures | " + " | ".join(methods) + " |", "|---|---|" + "---|" * len(methods)]
        for g in names:
            first = next(key[(m, "cv", "all folds", "mean", side, g)] for m in methods if (m, "cv", "all folds", "mean", side, g) in key)
            out.append(f"| {g} | {first['n']} | " + " | ".join(cell(key.get((m, "cv", "all folds", "mean", side, g))) for m in methods) + " |")
    out += ["", "## What does not carry over", "",
            "Per split that left something out of training: the groups it never saw (first) and one it did, on the folds the split ran on; `cv` is the same detector trained with nothing left out, scored on the same pictures. Mean pooling; `found` at 1 % / 0.1 % false alarms, thresholds from the same model's untouched pictures.", ""]
    for split, groups in HELD_OUT_GROUPS[a.task].items():
        ms = sorted({r["method"] for r in rows if r["split"] == split})
        if not ms:
            continue
        out += [f"### {split}: {SPLITS[a.task][split]}", "", "| Detector | Group | Pictures | cv: found | cv: AUC | left out: found | left out: AUC |",
                "|---|---|---|---|---|---|---|"]
        for m in ms:
            for g in groups:
                ref, held = key.get((m, "cv", split, "mean", "positive", g)), key.get((m, split, split, "mean", "positive", g))
                if held:
                    out.append(f"| {m} | {g} | {held['n']} | {cell(ref)} | {ref['auc'] if ref else '–'} | {cell(held)} | {held['auc']} |")
        out.append("")
    path = os.path.join(results_dir(), f"{a.task}-summary.md")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    print(path)


# ---------------------------------------------------------------- score

class Ensemble:
    """The three `cv` models of one method, averaged: a detector no
    picture of the sets is held out from, for pictures from elsewhere."""

    def __init__(self, task, method, dev=None):
        import torch
        self.method = method
        self.dev = dev or (torch.device("cpu") if method.startswith("hand-") else pick_device(1.0))
        self.side = PATCH if method.startswith("cnn-") else BIG
        self.models = []
        if method == "hand-gbm":
            import pickle
            for fold in range(FOLDS):
                with open(probe_weights_path(task, method, "cv", fold)[:-3] + ".pkl", "rb") as fh:
                    self.models.append(pickle.load(fh))
        elif method.startswith("cnn-"):
            for fold in range(FOLDS):
                net = build_cnn(method[4:])
                net.load_state_dict(torch.load(cnn_weights_path(task, method[4:], "cv", fold), map_location="cpu",
                                               weights_only=True))
                self.models.append(net.to(self.dev).eval())
        else:
            from torch import nn
            feat, kind = method.split("-")
            self.embed = None if feat == "hand" else frozen_backbone(feat, self.dev)[0]
            for fold in range(FOLDS):
                st = torch.load(probe_weights_path(task, method, "cv", fold), map_location="cpu", weights_only=False)
                d = len(st["mean"])
                net = (nn.Linear(d, 1) if not st["hidden"] else
                       nn.Sequential(nn.Linear(d, st["hidden"]), nn.ReLU(), nn.Dropout(0.2), nn.Linear(st["hidden"], 1)))
                net.load_state_dict(st["state"])
                self.models.append((net.to(self.dev).eval(), torch.from_numpy(st["mean"]).to(self.dev),
                                    torch.from_numpy(st["std"]).to(self.dev)))

    def patches(self, p):
        """uint8 patches [n, side, side, 3] -> logits [n]."""
        import torch
        if self.method == "hand-gbm":
            # One thread: a handful of patches gains nothing from more, and
            # on a busy machine the thread pools' waiting takes a minute a
            # picture.
            from threadpoolctl import threadpool_limits
            with threadpool_limits(1):
                f = np.stack([hand_features(q) for q in p])
                return np.mean([m.decision_function(f) for m in self.models], axis=0)
        out = []
        with torch.no_grad():
            for i in range(0, len(p), 256):
                x = torch.from_numpy(np.ascontiguousarray(p[i:i + 256])).to(self.dev)
                with torch.autocast(self.dev.type, enabled=self.dev.type == "cuda"):
                    if self.method.startswith("cnn-"):
                        s = sum(net(x).float() for net in self.models) / len(self.models)
                    else:
                        if self.embed is None:
                            f = torch.from_numpy(np.stack([hand_features(q) for q in p[i:i + 256]])).to(self.dev)
                        else:
                            f = self.embed(x).float()
                        s = sum(net((f - m) / sd).squeeze(1).float() for net, m, sd in self.models) / len(self.models)
                out.append(s.cpu().numpy())
        return np.concatenate(out)

    def picture(self, path, area=256):
        """A whole picture's patch logits (`path`: a file, or its RGB
        array): the grid of patches over it from its top left corner,
        flat patches left out (they hold no trace of anything), and of
        the rest at most what covers `area` 112 px patches, evenly
        thinned. None for a picture under one patch."""
        a = np.asarray(load_rgb(path)) if isinstance(path, str) else path
        s = self.side
        ny, nx = a.shape[0] // s, a.shape[1] // s
        if ny == 0 or nx == 0:
            return None
        p = a[:ny * s, :nx * s].reshape(ny, s, nx, s, 3).transpose(0, 2, 1, 3, 4).reshape(-1, s, s, 3)
        busy = np.array([busy_share(q) for q in p])
        keep = np.flatnonzero(busy >= 0.1)
        if len(keep) == 0:
            keep = np.array([int(np.argmax(busy))])
        limit = area * PATCH * PATCH // (s * s)
        if len(keep) > limit:
            keep = keep[np.linspace(0, len(keep) - 1, limit).astype(int)]
        return self.patches(p[keep])


def cmd_score(a):
    """Prints each file's pooled scores. With --pairs, a table with
    columns `first` and `second` (paths): both files' scores per line."""
    ens = Ensemble(a.task, a.method)

    def one(path):
        s = ens.picture(path)
        return ["", "", ""] if s is None else [f"{pool_scores(s[None], h)[0]:.3f}" for h in ("mean", "top4")] + [str(len(s))]

    if a.pairs:
        print("n\tfirst_mean\tfirst_top4\tfirst_patches\tsecond_mean\tsecond_top4\tsecond_patches")
        for r in read_tsv(a.pairs):
            print("\t".join([r.get("n", "")] + one(r["first"]) + one(r["second"])), flush=True)
    else:
        print("mean\ttop4\tpatches\tfile")
        for f in a.files:
            print("\t".join(one(f) + [f]), flush=True)


def main():
    global GPU_WAIT_MIN
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--gpu-wait", type=int, default=GPU_WAIT_MIN,
                    help="minutes to wait for free GPU memory before using the CPU")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("screen")
    p.add_argument("--workers", type=int, default=8)
    p = sub.add_parser("make-history")
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--limit", type=int, help="only this many sources, evenly thinned (a trial)")
    sub.add_parser("pick-upscale")
    p = sub.add_parser("cache")
    p.add_argument("--task", required=True, choices=sorted(SPLITS))
    p.add_argument("--workers", type=int, default=8)
    p = sub.add_parser("features")
    p.add_argument("--task", required=True, choices=sorted(SPLITS))
    p.add_argument("--feat", required=True, choices=["hand", "dino", "vgg"])
    p.add_argument("--workers", type=int, default=8)
    p = sub.add_parser("train-cnn")
    p.add_argument("--task", required=True, choices=sorted(SPLITS))
    p.add_argument("--front", required=True, choices=["plain", "highpass"])
    p.add_argument("--split", default="cv")
    p.add_argument("--folds", default="0,1,2")
    p.add_argument("--epochs", type=float, default=3, help="passes over the training pictures (a fraction is fine)")
    p.add_argument("--lr", type=float, default=2e-3, help="the peak learning rate")
    p.add_argument("--trial", type=int, help="train and test on this many pictures only, and keep nothing")
    p = sub.add_parser("probe")
    p.add_argument("--task", required=True, choices=sorted(SPLITS))
    p.add_argument("--method", required=True, choices=["dino-lr", "dino-mlp", "vgg-lr", "hand-lr", "hand-gbm"])
    p.add_argument("--split", default="cv")
    p.add_argument("--folds", default="0,1,2")
    p = sub.add_parser("evaluate")
    p.add_argument("--task", required=True, choices=sorted(SPLITS))
    p = sub.add_parser("summary")
    p.add_argument("--task", required=True, choices=sorted(SPLITS))
    p = sub.add_parser("score")
    p.add_argument("--task", required=True, choices=sorted(SPLITS) + ["ai-upscale"])
    p.add_argument("--method", required=True)
    p.add_argument("--pairs")
    p.add_argument("files", nargs="*")
    a = ap.parse_args()
    GPU_WAIT_MIN = a.gpu_wait
    if getattr(a, "split", "cv") not in SPLITS.get(getattr(a, "task", "history"), {"cv": ""}):
        ap.error(f"--split: one of {', '.join(SPLITS[a.task])}")
    {"screen": cmd_screen, "make-history": cmd_make_history, "pick-upscale": cmd_pick_upscale, "cache": cmd_cache,
     "features": cmd_features, "train-cnn": cmd_train_cnn, "probe": cmd_probe, "evaluate": cmd_evaluate,
     "summary": cmd_summary, "score": cmd_score}[a.cmd](a)


if __name__ == "__main__":
    main()
