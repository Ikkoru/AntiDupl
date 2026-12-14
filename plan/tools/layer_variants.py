"""Variant pairs with a known changed region, made by switching layers of
layered files on and off.

A version of a picture (the same picture with an expression, a text, a
censor bar or a small object changed) is what the search must never take
for a copy. An artist draws such a difference on a layer of its own, so a
layered file gives realistic versions: the picture as saved (the base),
and the same picture with one layer or one group switched (a variant),
with the changed pixels known exactly (the mask).

Method
    1. Sources are the PSD and PSB rows of the originals manifest
       (originals_build.py). Each is opened for reading only and rendered
       by psd-tools; nothing is written next to it. Left out: files over
       --max-mb or --max-mp, other than 8-bit RGB, without a merged
       picture, and those whose visible layers times megapixels exceed
       --max-cost (render time: a composite takes about 0.4 s per layer
       and megapixel, a file about three composites).
    2. Fidelity gate. The file is composited with its saved visibility and
       compared with the merged picture the file embeds, both laid over
       white. It passes when the mean absolute difference is at most
       GATE_MAD levels, over the whole picture and over its central ninth
       (rendered first, so most failures cost a ninth of a composite), and
       at most GATE_OFF_SHARE of the pixels are off by more than
       GATE_OFF_LEVEL levels. A file psd-tools cannot reproduce (a layer
       feature it does not implement, or a merged picture saved in another
       state than the layers) would give pictures the artist never saw.
       The share allowed is that of one local defect, such as a glow
       psd-tools does not draw: base and variant then lack it alike, and
       step 5 keeps the changes away from it.
    3. Candidates: every layer and every group all of whose ancestors are
       visible, switched to the other state (a visible one off, a hidden
       one on). Left out: a clipped layer whose base is hidden (it shows
       nothing either way), Photoshop's Background layer, and a hidden
       layer or group with a layer effect in it (the embedded picture
       shows only what is visible, so nothing could tell an effect drawn
       wrongly).
    4. A candidate whose layer can paint on a small box (psd-tools' reach
       of the layer and its effects; for a large pixel layer the box of
       its non-transparent pixels; grown by PAD pixels) is rendered on that
       box only, once as saved and once switched. The as-saved render must
       equal the base there exactly, or the candidate is dropped; a
       difference of any size at the box's edge inside the canvas sends it
       to a render of the whole canvas. A candidate with a box over
       BIG_BOX of the canvas (a full-size layer, an adjustment, a group of
       them) is first screened: the switched picture is rendered piece by
       piece in random order and given up once more than MAX_SHARE has
       changed; what is left is then rendered like the others, on the box
       of everything that differs from the base. Small boxes go first,
       then the screened ones from the top of the layer stack down, each
       lot within a time budget tied to the file's composite time. A
       variant is the base with the switched render pasted in; `--verify`
       composites every kept variant on the whole canvas in one piece and
       reports the largest difference from it, which must be 0.
    5. Changed pixels are those where a channel differs by more than
       CHANGE_LEVEL levels. A candidate passes when their share of the
       picture is between MIN_SHARE and MAX_SHARE, the change is clear
       (their mean difference at least MIN_MEAN, MIN_STRONG_PX of them
       over STRONG_LEVEL) and psd-tools reproduces the embedded picture
       where the change is: a mean absolute difference of at most
       LOCAL_MAD levels over the change's box, and at most LOCAL_OFF of
       the changed pixels off by more than GATE_OFF_LEVEL.
    6. Up to --per-file variants per file: SLOTS names the size classes
       served in turn (small ones first, so most variants are under 1 %),
       and within a class a layer kind and a direction not taken yet come
       first. Two candidates whose masks overlap by more than SAME_IOU
       count as one change.
    7. Files are taken artist by artist in turn (the artist is the folder
       two below the one --artists-root names, `<root>\\<collection>\\
       <artist>`; without the option, the file's own folder), in an order
       fixed by a hash of the path, up to --per-artist cases per artist and
       --per-post per post (the dated folder or file name prefix).

Speed and memory. numpy on Windows pays a page fault for every fresh page
of an array over about 1 MB, and psd-tools decodes a layer again for every
render. So the layers' decoded pixels are cached (--cache-mb per process),
and where all of a file's visible layers fit in the cache and no layer
draws an effect, a vector shape or a fill, a render is a sweep of
TILE-pixel tiles, which is exact for per-pixel blending and about twice as
fast; other files are rendered in one piece, with a third of the cache.

Output, in OUT (tagged as a cache: all of it is rebuilt from the archive)
    <case>\\base.png, variant-NN.png, mask-NN.png (1-bit, white = changed),
    manifest.tsv (one row per variant), candidates.tsv (every candidate
    with its outcome and readings; a screened one given up early has the
    share found up to then)
    index.tsv     one row per pair: `base` and `variant` are its two
                  pictures and `mask` its changed pixels (paths from OUT),
                  then the variant's manifest row. Written when a build
                  ends.
    cases.tsv     one row per case; with rejected.tsv, what a build
                  resumes from
    rejected.tsv  one row per file tried and not kept, with the reason and
                  the gate's readings
    scores.tsv    `score`: index.tsv with the core's value under each
                  search

Usage
    py -3 layer_variants.py build MANIFEST OUT [--pylib DIR] [--workers 4]
        [--per-artist 12] [--per-post 2] [--tries 25] [--per-file 6]
        [--max-mb 300] [--max-mp 16] [--max-cost 600] [--mp-budget 24]
        [--cache-mb 1200] [--timeout 1800] [--hours H] [--limit N]
        [--artist NAME] [--redo CASE ...] [--verify]
    py -3 layer_variants.py check OUT
    py -3 layer_variants.py score OUT DLL_DIR USER_DIR [--core-search PY]
    py -3 layer_variants.py summary OUT [--ascii]

    build   resumes: a source in cases.tsv or rejected.tsv is not tried
            again (one left out by this run's limits, or missing, is: the
            reasons in STATIC), so a higher --per-artist, --per-post or
            --tries extends the set. An artist is given up after --tries
            files that gave no case, plus three for every case the artist
            did give. One process per file; --mp-budget caps the megapixels
            rendered at once (a file counts as at least MIN_JOB_MP; a
            composite in one piece peaks near 300 MB per megapixel).
            --redo deletes the cases named (a case is named after its
            source's id in the manifest), with their scores, and renders
            those sources again and nothing else: after a change to the
            rendering or the choice, or to try a rejected file again.
    check   reads every pair of index.tsv back from its three files: the
            mask is 1-bit and is exactly the pixels differing by more than
            CHANGE_LEVEL, and its count, share, box and largest difference
            are index.tsv's. Exits 1 on a problem.
    score   runs core_search.py on each case folder (masks filtered out)
            for Butteraugli, local colour and SSIM at sizes 128 and 32,
            keeps each run's pairs in OUT\\scores\\, and joins the
            base~variant pairs with the manifests. USER_DIR is a scratch
            folder for the engine. A pair the core does not report is
            above the search threshold and gets an empty value.
    summary prints the counts per artist, size, kind and direction, the
            rejection reasons, every candidate's outcome by layer kind,
            and from scores.tsv the pairs at or under each algorithm's
            thresholds.

psd-tools comes from --pylib (default: the workspace's
Research\\pylib\\psd, `pip install --target ... --only-binary=:all:
psd-tools`, then `--no-deps aggdraw`), put last on sys.path so numpy,
scipy and Pillow stay the interpreter's own.
"""

import argparse
import csv
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PYLIB = os.path.normpath(os.path.join(HERE, "..", "..", "..", "Research", "pylib", "psd"))
CACHE_TAG = ("Signature: 8a477f597d28d172789f06886806bc55\n"
             "# Rebuilt from the archive's layered files by the fork's plan/tools/layer_variants.py\n")

# Fidelity gate (levels of 0-255)
GATE_MAD = 1.0
GATE_OFF_LEVEL = 8
GATE_OFF_SHARE = 0.03
# A candidate's change
CHANGE_LEVEL = 2
MIN_SHARE = 0.00005
MAX_SHARE = 0.10
STRONG_LEVEL = 32
MIN_STRONG_PX = 24
MIN_MEAN = 8.0
LOCAL_MAD = 2.0
LOCAL_OFF = 0.02
SAME_IOU = 0.6
PAD = 8
BIG_BOX = 0.30
TILE = 192
BANDS = 8
PATCH_BYTES = 16 << 20
PATCH_TOTAL = 300 << 20
MIN_JOB_MP = 6

# Size classes by the changed share of the picture; the study's bands
# (07-settings-study.md) are minor under 1 %, medium under 5 %, major above.
SIZES = (("under 0.1 %", 0.001, "minor"), ("0.1-1 %", 0.01, "minor"), ("1-5 %", 0.05, "medium"),
         ("5-10 %", 1.0, "major"))
SIZE_NAMES = [name for name, _, _ in SIZES]
SLOTS = ("under 0.1 %", "0.1-1 %", "under 0.1 %", "0.1-1 %", "1-5 %", "5-10 %")

CASE_FIELDS = ["case", "artist", "post", "source", "width", "height", "layers", "visible_layers", "tiled",
               "gate_mad", "gate_off_share", "candidates", "passing", "variants", "seconds"]
REJECT_FIELDS = ["id", "artist", "source", "reason", "detail", "seconds"]
# Reasons that depend on the run's limits or on the archive, not on the file
STATIC = ("missing", "file size", "canvas size", "too slow")
MANIFEST_FIELDS = ["file", "mask", "source", "layer", "layer_kind", "psd_kind", "switched", "changed_share",
                   "band", "size", "bbox", "mean_diff", "max_diff", "changed_px", "strong_px", "blend_mode",
                   "opacity", "clipping", "depth", "members", "local_mad", "local_off"]
CANDIDATE_FIELDS = ["layer", "layer_kind", "psd_kind", "switched", "outcome", "box_share", "changed_share",
                    "bbox", "mean_diff", "max_diff", "changed_px", "strong_px", "local_mad", "local_off",
                    "seconds"]
# index.tsv: the pair's files as paths from the set's folder, the picture's
# size, then the variant's manifest row without its two file names.
PAIR_FIELDS = ["case", "artist", "base", "variant", "mask", "width", "height"] \
    + [name for name in MANIFEST_FIELDS if name not in ("file", "mask")]

# Each search of `score`: its column, core_search.py's options, and the
# thresholds the summary counts at (the algorithm's defaults and the
# user's settings).
SEARCHES = (
    ("butteraugli", ["--algorithm", "4", "--threshold", "50", "--butteraugli-size", "768"], (12, 15)),
    ("local_colour", ["--algorithm", "3", "--threshold", "50"], (4,)),
    ("ssim128", ["--algorithm", "1", "--size", "128", "--threshold", "50"], (1,)),
    ("ssim32", ["--algorithm", "1", "--size", "32", "--threshold", "50"], (5,)),
)


def size_of(share):
    """(size class, the study's band) of a changed share."""
    for name, top, band in SIZES:
        if share < top:
            return name, band
    return SIZES[-1][0], SIZES[-1][2]


def clean(text):
    return re.sub(r"[\x00-\x1f\x7f]+", " ", str(text)).strip()


def read_tsv(path):
    """The rows of a table written by write_tsv: plain tab-separated cells,
    nothing quoted or escaped (paths keep their backslashes)."""
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", newline="") as f:
        lines = f.read().split("\n")
    fields = lines[0].split("\t")
    return [dict(zip(fields, line.split("\t"))) for line in lines[1:] if line]


def tsv_line(fields, row):
    return "\t".join(clean(row.get(field, "")) for field in fields) + "\n"


def write_tsv(path, fields, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("\t".join(fields) + "\n")
        f.writelines(tsv_line(fields, row) for row in rows)


def append_tsv(path, fields, row):
    new = not os.path.exists(path)
    with open(path, "a", encoding="utf-8", newline="") as f:
        if new:
            f.write("\t".join(fields) + "\n")
        f.write(tsv_line(fields, row))


# build's --artists-root: the folder of the sources' paths whose
# grandchildren are the artists' folders.
ARTISTS_ROOT = ""


def artist_of(source):
    parts = source.split("\\")
    if ARTISTS_ROOT and ARTISTS_ROOT in parts:
        i = parts.index(ARTISTS_ROOT)
        if len(parts) > i + 3:
            return parts[i + 2]
    return parts[-2] if len(parts) > 1 else ""


def post_of(source):
    """The post a file came with: the first folder or file name below the
    artist that starts with a date, cut to the date and the next word (the
    post's number in the archive's names); the file's folder otherwise."""
    parts = source.split("\\")
    start = parts.index(ARTISTS_ROOT) + 3 if ARTISTS_ROOT and ARTISTS_ROOT in parts else 0
    for part in parts[start:]:
        if re.match(r"\d{4}\.\d{2}", part):
            return " ".join(part.split(" ")[:2])
    return "\\".join(parts[start:-1])


# ---------------------------------------------------------------------------
# One file
# ---------------------------------------------------------------------------

class Reject(Exception):
    def __init__(self, reason, detail=""):
        super().__init__(reason)
        self.reason, self.detail = reason, detail


def build_case(source, case_dir, a):
    """Renders one file. Returns the result for cases.tsv, or raises Reject."""
    if a.pylib not in sys.path:
        sys.path.append(a.pylib)
    import logging
    logging.getLogger("psd_tools").setLevel(logging.ERROR)
    import numpy as np
    from PIL import Image
    from psd_tools import PSDImage
    from psd_tools.api import numpy_io
    from psd_tools.api.layers import AdjustmentLayer, FillLayer
    from psd_tools.composite import composite
    from psd_tools.composite import reach
    from psd_tools.constants import ColorMode

    Image.MAX_IMAGE_PIXELS = None
    started = time.time()
    with open(source, "rb") as f:
        psd = PSDImage.open(f)
    width, height = psd.width, psd.height
    canvas = (0, 0, width, height)
    pixels = width * height
    if psd.color_mode != ColorMode.RGB:
        raise Reject("colour mode", str(psd.color_mode).split(".")[-1])
    if psd.depth != 8:
        raise Reject("bit depth", str(psd.depth))
    if not psd.has_preview():
        raise Reject("no merged picture")
    everything = list(psd.descendants())
    if not everything:
        raise Reject("no layers")
    visible_layers = sum(1 for layer in everything if layer.is_visible())
    if visible_layers * pixels / 1e6 > a.max_cost:
        raise Reject("too slow", f"{visible_layers} visible layers x {pixels / 1e6:.1f} MP")

    def empty(box):
        return box[2] <= box[0] or box[3] <= box[1]

    def union(x, y):
        if empty(x):
            return y
        if empty(y):
            return x
        return (min(x[0], y[0]), min(x[1], y[1]), max(x[2], y[2]), max(x[3], y[3]))

    def clamp(box, pad=0):
        return (max(box[0] - pad, 0), max(box[1] - pad, 0), min(box[2] + pad, width), min(box[3] + pad, height))

    def area(box):
        return 0 if empty(box) else (box[2] - box[0]) * (box[3] - box[1])

    def crop(array, box):
        return array[box[1]:box[3], box[0]:box[2]]

    def diff(x, y):
        return np.abs(x.astype(np.int16) - y.astype(np.int16)).max(axis=2)

    def kind_of(layer):
        if layer.is_group():
            return "group"
        if isinstance(layer, AdjustmentLayer):
            return "adjustment"
        if isinstance(layer, FillLayer):
            return "fill"
        return layer.kind if layer.kind in ("pixel", "type", "shape", "smartobject") else "other"

    # ---- rendering --------------------------------------------------------
    # Tiles are exact where every layer blends pixel by pixel; an effect, a
    # vector shape or a fill is drawn on the box asked for, and could differ
    # at a tile's edge.
    plain = all(kind_of(layer) in ("group", "pixel", "type", "smartobject", "adjustment")
                and not layer.has_effects() and not layer.has_vector_mask() for layer in everything)
    cache_bytes = int(a.cache_mb) << 20
    decoded = 16 * sum(area(clamp(layer.bbox)) for layer in everything
                       if layer.is_visible() and not layer.is_group())
    tiled = plain and decoded <= cache_bytes
    cap = cache_bytes if tiled else cache_bytes // 3
    decode = numpy_io.get_array
    held = OrderedDict()
    state = {"bytes": 0, "copies": False, "on": tiled}

    def cached(layer, channel=None, **options):
        """psd-tools' layer pixels, kept between renders. The arrays are
        handed out read-only; a render that writes into one fails, and
        `direct` then switches to handing out copies."""
        if not state["on"]:
            return decode(layer, channel, **options)
        key = (id(layer), channel, tuple(sorted(options.items())))
        got = held.get(key)
        if got is None:
            got = decode(layer, channel, **options)
            if got is None:
                return None
            got.flags.writeable = False
            held[key] = got
            state["bytes"] += got.nbytes
            while state["bytes"] > cap and len(held) > 1:
                _, old = held.popitem(last=False)
                state["bytes"] -= old.nbytes
        else:
            held.move_to_end(key)
        return got.copy() if state["copies"] else got

    numpy_io.get_array = cached

    def direct(box):
        try:
            color, _, alpha = composite(psd, viewport=box)
        except ValueError as e:
            if "read-only" not in str(e) or state["copies"]:
                raise
            state["copies"] = True
            color, _, alpha = composite(psd, viewport=box)
        out = color[..., :3] * alpha + (1.0 - alpha)
        return np.clip(np.rint(out * 255.0), 0, 255).astype(np.uint8)

    def pieces(box):
        if tiled:
            return [(x, y, min(x + TILE, box[2]), min(y + TILE, box[3]))
                    for y in range(box[1], box[3], TILE) for x in range(box[0], box[2], TILE)]
        step = -(-(box[3] - box[1]) // BANDS)
        return [(box[0], y, box[2], min(y + step, box[3])) for y in range(box[1], box[3], step)]

    def render(box):
        if not tiled or area(box) <= 2 * TILE * TILE:
            return direct(box)
        out = np.empty((box[3] - box[1], box[2] - box[0], 3), np.uint8)
        for piece in pieces(box):
            out[piece[1] - box[1]:piece[3] - box[1], piece[0] - box[0]:piece[2] - box[0]] = direct(piece)
        return out

    # The embedded picture. A file with transparency stores its colour
    # either as drawn or already laid over white; the reading closer to the
    # composite counts.
    merged = psd.topil(apply_icc=False)
    if merged is None:
        raise Reject("no merged picture")
    merged = np.asarray(merged.convert("RGBA") if "A" in merged.mode else merged.convert("RGB"))
    if merged.shape[:2] != (height, width):
        raise Reject("merged picture size", f"{merged.shape[1]}x{merged.shape[0]}")
    readings = [np.ascontiguousarray(merged[..., :3])]
    if merged.shape[2] == 4 and merged[..., 3].min() < 255:
        alpha = merged[..., 3:4].astype(np.float32) / 255.0
        readings.append(np.clip(np.rint(merged[..., :3] * alpha + 255.0 * (1.0 - alpha)), 0, 255).astype(np.uint8))
    del merged

    def gate(rendered, box):
        best = None
        # gate() runs only before `del readings` below, which frees the
        # embedded picture's copies once the base is chosen.
        for index, reading in enumerate(readings):  # noqa: F821
            d = diff(rendered, crop(reading, box))
            got = (float(d.mean()), float((d > GATE_OFF_LEVEL).mean()), index)
            if best is None or got < best:
                best = got
        return best

    centre = (width // 3, height // 3, width - width // 3, height - height // 3)
    try:
        mad, off, _ = gate(render(centre), centre)
    except Exception as e:
        raise Reject("composite failed", clean(repr(e))[:200])
    if mad > GATE_MAD or off * area(centre) > GATE_OFF_SHARE * pixels:
        raise Reject("fidelity", f"centre mad={mad:.3f} off={off * 100:.3f}%")
    t = time.time()
    try:
        base = render(canvas)
    except Exception as e:
        raise Reject("composite failed", clean(repr(e))[:200])
    base_seconds = time.time() - t
    mad, off, reading = gate(base, canvas)
    if mad > GATE_MAD or off > GATE_OFF_SHARE:
        raise Reject("fidelity", f"mad={mad:.3f} off={off * 100:.3f}%")
    embedded = readings[reading]
    del readings
    state["on"] = True

    # ---- candidates -------------------------------------------------------
    own_memo = {}

    def own_pixels(layer):
        """The box of a layer's non-transparent pixels, or None."""
        if id(layer) not in own_memo:
            got = None
            try:
                shape = layer.topil(channel=-1) if layer.has_pixels() else None
            except Exception:
                shape = None
            if shape is not None:
                inner = shape.getbbox()
                got = (0, 0, 0, 0) if inner is None else (layer.left + inner[0], layer.top + inner[1],
                                                         layer.left + inner[2], layer.top + inner[3])
            own_memo[id(layer)] = got
        return own_memo[id(layer)]

    def leaf_box(layer, clip_base):
        """The box the layer can paint on; None is the whole canvas."""
        if isinstance(layer, AdjustmentLayer):
            # An adjustment rewrites what is under it: inside its mask where
            # the mask hides the rest, inside its base when it is clipped,
            # everywhere otherwise.
            mask = layer.mask
            if mask is not None and not mask.disabled and mask.background_color == 0:
                return mask.bbox
            if clip_base is not None:
                return group_box(clip_base) if clip_base.is_group() else leaf_box(clip_base, None)
            return None
        box = layer.bbox
        if empty(box):
            return (0, 0, 0, 0)
        grown = reach.effect_reach(layer)
        if area(clamp(box)) > 0.10 * pixels:
            tight = own_pixels(layer)
            if tight is not None:
                if empty(tight):
                    return (0, 0, 0, 0)
                grown = (tight[0] - (box[0] - grown[0]), tight[1] - (box[1] - grown[1]),
                         tight[2] + (grown[2] - box[2]), tight[3] + (grown[3] - box[3]))
        return grown

    def group_box(group):
        box = (0, 0, 0, 0)
        base_layer = None
        for layer in group:
            if not layer.clipping:
                base_layer = layer
            inner = group_box(layer) if layer.is_group() else leaf_box(layer, base_layer if layer.clipping else None)
            if inner is None:
                return None
            box = union(box, inner)
        return union(box, reach.effect_reach(group))

    candidates = []

    def walk(container, path, depth, parent):
        base_layer = None
        for layer in container:
            clip_base = None
            if layer.clipping:
                clip_base = base_layer
            else:
                base_layer = layer
            name = clean(layer.name) or "(unnamed)"
            c = {"layer_obj": layer, "layer": "/".join(path + [name]), "depth": depth, "clip_base": clip_base,
                 "parent": parent, "order": len(candidates)}
            candidates.append(c)
            if layer.is_group() and layer.visible:
                walk(layer, path + [name], depth + 1, c)

    walk(psd, [], 0, None)
    bottom = psd[0]
    small, big = [], []
    for c in candidates:
        layer = c["layer_obj"]
        c["layer_kind"] = kind_of(layer)
        c["psd_kind"] = layer.kind
        c["switched"] = "off" if layer.visible else "on"
        c["blend_mode"] = str(layer.blend_mode).split(".")[-1].lower()
        c["opacity"] = layer.opacity
        c["clipping"] = int(bool(layer.clipping))
        c["members"] = sum(1 for _ in layer.descendants()) if layer.is_group() else 0
        if layer.clipping and (c["clip_base"] is None or not c["clip_base"].visible):
            c["outcome"] = "clip base hidden"
            continue
        if not layer.visible and any(x.has_effects() for x in [layer] + (list(layer.descendants())
                                                                         if layer.is_group() else [])):
            c["outcome"] = "hidden with an effect"
            continue
        # Photoshop's Background layer has no transparency channel; without
        # it the picture has no ground.
        if layer is bottom and layer.kind == "pixel" and not any(ch.id == -1 for ch in layer._record.channel_info):
            c["outcome"] = "background"
            continue
        try:
            box = group_box(layer) if layer.is_group() else leaf_box(layer, c["clip_base"])
        except Exception as e:
            c["outcome"] = "box failed: " + clean(repr(e))[:80]
            continue
        box = canvas if box is None else clamp(box, PAD)
        if empty(box):
            c["outcome"] = "empty"
            continue
        c["box"] = box
        c["box_share"] = area(box) / pixels
        if area(box) < MIN_SHARE * pixels:
            c["outcome"] = "under the smallest share"
            continue
        (big if c["box_share"] > BIG_BOX else small).append(c)

    def switched(layer, box, how=render):
        old = layer.visible
        layer.visible = not old
        try:
            return how(box)
        finally:
            layer.visible = old

    def measure(c, box):
        """Renders the candidate on `box`, fills in its readings and returns
        the outcome."""
        whole = box == canvas
        if not whole and not np.array_equal(render(box), crop(base, box)):
            return "box render differs"
        changed_to = switched(c["layer_obj"], box)
        d = diff(changed_to, crop(base, box))
        mask = d > CHANGE_LEVEL
        count = int(mask.sum())
        c["changed_px"] = count
        c["changed_share"] = count / pixels
        if count == 0:
            return "no change"
        # A difference of any size at the box's edge inside the canvas: the
        # layer may reach further than its box, and the variant is the base
        # outside it.
        if not whole and ((d[0].any() and box[1] > 0) or (d[:, 0].any() and box[0] > 0)
                          or (d[-1].any() and box[3] < height) or (d[:, -1].any() and box[2] < width)):
            return "reaches the box edge"
        rows = np.flatnonzero(mask.any(axis=1))
        cols = np.flatnonzero(mask.any(axis=0))
        inner = (int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1)
        bbox = (box[0] + inner[0], box[1] + inner[1], box[0] + inner[2], box[1] + inner[3])
        values = d[mask]
        c["bbox"] = bbox
        c["mean_diff"] = float(values.mean())
        c["max_diff"] = int(values.max())
        c["strong_px"] = int((values > STRONG_LEVEL).sum())
        local = diff(crop(base, bbox), crop(embedded, bbox))
        c["local_mad"] = float(local.mean())
        c["local_off"] = float((local[crop(mask, inner)] > GATE_OFF_LEVEL).mean())
        c["mask"] = np.packbits(crop(mask, inner), axis=None)
        c["mask_shape"] = (inner[3] - inner[1], inner[2] - inner[0])
        # What a variant needs of this render: the part that differs from
        # the base at all, which is wider than the mask.
        any_rows = np.flatnonzero((d > 0).any(axis=1))
        any_cols = np.flatnonzero((d > 0).any(axis=0))
        part = (int(any_cols[0]), int(any_rows[0]), int(any_cols[-1]) + 1, int(any_rows[-1]) + 1)
        c["patch_box"] = (box[0] + part[0], box[1] + part[1], box[0] + part[2], box[1] + part[3])
        c["patch"] = np.ascontiguousarray(crop(changed_to, part))
        c["render_box"] = box
        if c["changed_share"] < MIN_SHARE:
            return "under the smallest share"
        if c["changed_share"] > MAX_SHARE:
            return "over the largest share"
        if c["mean_diff"] < MIN_MEAN or c["strong_px"] < MIN_STRONG_PX:
            return "faint"
        if c["local_mad"] > LOCAL_MAD or c["local_off"] > LOCAL_OFF:
            return "local fidelity"
        return "ok"

    def screen(c):
        """Renders the switched picture piece by piece in random order until
        more than MAX_SHARE has changed. Returns the outcome, or None with
        c["box"] set to the box of everything that differs from the base:
        also what differs by less than a changed pixel does, or the variant
        would lack the faint rim of a soft change."""
        order = pieces(canvas)
        random.Random(c["layer"]).shuffle(order)
        layer = c["layer_obj"]
        count, box = 0, (0, 0, 0, 0)
        old = layer.visible
        layer.visible = not old
        try:
            for piece in order:
                d = diff(direct(piece), crop(base, piece))
                differs = d > 0
                if not differs.any():
                    continue
                count += int((d > CHANGE_LEVEL).sum())
                rows = np.flatnonzero(differs.any(axis=1))
                cols = np.flatnonzero(differs.any(axis=0))
                box = union(box, (piece[0] + int(cols[0]), piece[1] + int(rows[0]),
                                  piece[0] + int(cols[-1]) + 1, piece[1] + int(rows[-1]) + 1))
                if count > MAX_SHARE * pixels:
                    break
        finally:
            layer.visible = old
        c["changed_px"] = count
        c["changed_share"] = count / pixels
        if count == 0:
            return "no change"
        if count > MAX_SHARE * pixels:
            return "over the largest share"
        if count < MIN_SHARE * pixels:
            return "under the smallest share"
        box = clamp(box, PAD)
        c["box"] = canvas if area(box) > 0.6 * pixels else box
        return None

    patches = 0

    def judge(c, screened):
        nonlocal patches
        t = time.time()
        try:
            outcome = screen(c) if screened else None
            if outcome is None:
                outcome = measure(c, c["box"])
            if outcome == "reaches the box edge":
                outcome = measure(c, canvas)
        except Exception as e:
            outcome = "render failed: " + clean(repr(e))[:80]
        c["outcome"] = outcome
        c["seconds"] = time.time() - t
        patch = c.get("patch")
        if patch is not None and (outcome != "ok" or patch.nbytes > PATCH_BYTES
                                  or patches + patch.nbytes > PATCH_TOTAL):
            c["patch"] = None
        elif patch is not None:
            patches += patch.nbytes
        return c["seconds"]

    budget = min(max(60.0, 1.0 * base_seconds), 400.0)
    for c in sorted(small, key=lambda c: (c["box_share"], c["order"])):
        if budget <= 0:
            c["outcome"] = "time budget"
            continue
        budget -= judge(c, False)
    budget = min(max(45.0, 1.5 * base_seconds), 400.0)
    for c in sorted(big, key=lambda c: (c["depth"], -c["order"])):
        if c["parent"] is not None and c["parent"].get("outcome") == "no change":
            c["outcome"] = "inside an unseen group"
            continue
        if budget <= 0:
            c["outcome"] = "time budget"
            continue
        budget -= judge(c, True)

    # ---- choice -----------------------------------------------------------
    def unpack(c):
        h, w = c["mask_shape"]
        return np.unpackbits(c["mask"], count=h * w).reshape(h, w).astype(bool)

    def same_change(x, y):
        bx, by = x["bbox"], y["bbox"]
        box = (max(bx[0], by[0]), max(bx[1], by[1]), min(bx[2], by[2]), min(bx[3], by[3]))
        larger = max(x["changed_px"], y["changed_px"])
        if min(x["changed_px"], y["changed_px"], area(box)) <= SAME_IOU * larger:
            return False
        mx = unpack(x)[box[1] - bx[1]:box[3] - bx[1], box[0] - bx[0]:box[2] - bx[0]]
        my = unpack(y)[box[1] - by[1]:box[3] - by[1], box[0] - by[0]:box[2] - by[0]]
        both = int((mx & my).sum())
        return both > SAME_IOU * (x["changed_px"] + y["changed_px"] - both)

    passing = [c for c in candidates if c.get("outcome") == "ok"]
    for c in passing:
        c["size"], c["band"] = size_of(c["changed_share"])
        c["hash"] = hashlib.sha1((source + "\0" + c["layer"]).encode("utf-8")).hexdigest()
    chosen = []
    taken = set()

    def take(size):
        pool = [c for c in passing if id(c) not in taken and (size is None or c["size"] == size)
                and not any(same_change(c, other) for other in chosen)]
        if not pool:
            return False
        kinds = {c["layer_kind"] for c in chosen}
        ways = {c["switched"] for c in chosen}
        pool.sort(key=lambda c: (c["layer_kind"] in kinds, c["switched"] in ways,
                                 SIZE_NAMES.index(c["size"]), c["hash"]))
        chosen.append(pool[0])
        taken.add(id(pool[0]))
        return True

    for size in SLOTS[:a.per_file]:
        take(size)
    while len(chosen) < a.per_file and take(None):
        pass
    for c in passing:
        if id(c) not in taken:
            c["outcome"] = "ok, not chosen"
    judged = sum(1 for c in candidates if "seconds" in c)

    def listed(c):
        row = {k: c.get(k, "") for k in CANDIDATE_FIELDS}
        for key, form, scale in (("box_share", "{:.5f}", 100), ("changed_share", "{:.5f}", 100),
                                 ("mean_diff", "{:.2f}", 1), ("local_mad", "{:.3f}", 1),
                                 ("local_off", "{:.4f}", 100), ("seconds", "{:.1f}", 1)):
            if row[key] != "":
                row[key] = form.format(row[key] * scale)
        if row["bbox"] != "":
            row["bbox"] = ",".join(map(str, row["bbox"]))
        return row

    if not chosen:
        outcomes = {}
        for c in candidates:
            outcomes[c["outcome"].split(":")[0]] = outcomes.get(c["outcome"].split(":")[0], 0) + 1
        raise Reject("no variant", "; ".join(f"{n} {name}" for name, n in sorted(outcomes.items(), key=lambda x: -x[1])))

    # ---- output -----------------------------------------------------------
    os.makedirs(case_dir, exist_ok=True)
    Image.fromarray(base).save(os.path.join(case_dir, "base.png"), compress_level=4)
    chosen.sort(key=lambda c: (c["changed_share"], c["layer"]))
    rows = []
    worst = 0
    for number, c in enumerate(chosen, 1):
        patch = c.get("patch")
        part = c["patch_box"]
        if patch is None:
            corner = c["render_box"]
            patch = switched(c["layer_obj"], c["render_box"])[part[1] - corner[1]:part[3] - corner[1],
                                                               part[0] - corner[0]:part[2] - corner[0]]
        variant = base.copy()
        variant[part[1]:part[3], part[0]:part[2]] = patch
        if a.verify:
            state["on"] = False
            worst = max(worst, int(diff(switched(c["layer_obj"], canvas, direct), variant).max()))
            state["on"] = True
        mask = np.zeros((height, width), bool)
        bbox = c["bbox"]
        mask[bbox[1]:bbox[3], bbox[0]:bbox[2]] = unpack(c)
        name = f"variant-{number:02d}.png"
        Image.fromarray(variant).save(os.path.join(case_dir, name), compress_level=4)
        Image.fromarray(mask).save(os.path.join(case_dir, f"mask-{number:02d}.png"), bits=1, optimize=True)
        c["outcome"] = "chosen " + name
        rows.append(dict(c, file=name, mask=f"mask-{number:02d}.png", source=source,
                         changed_share=f"{c['changed_share'] * 100:.5f}", bbox=",".join(map(str, bbox)),
                         mean_diff=f"{c['mean_diff']:.2f}", local_mad=f"{c['local_mad']:.3f}",
                         local_off=f"{c['local_off'] * 100:.4f}"))
    write_tsv(os.path.join(case_dir, "manifest.tsv"), MANIFEST_FIELDS, rows)
    write_tsv(os.path.join(case_dir, "candidates.tsv"), CANDIDATE_FIELDS, [listed(c) for c in candidates])
    result = {"width": width, "height": height, "layers": len(everything), "visible_layers": visible_layers,
              "tiled": int(tiled), "gate_mad": f"{mad:.4f}", "gate_off_share": f"{off * 100:.5f}",
              "candidates": judged, "passing": len(passing), "variants": len(chosen),
              "seconds": f"{time.time() - started:.0f}"}
    if a.verify:
        result["verify_worst"] = worst
    return result


def cmd_one(a):
    """Renders one file into a.case_dir and writes the outcome to a.result."""
    started = time.time()
    try:
        result = dict(build_case(a.source, a.case_dir, a), status="kept")
    except Reject as e:
        result = {"status": "rejected", "reason": e.reason, "detail": e.detail}
    except MemoryError:
        result = {"status": "rejected", "reason": "out of memory", "detail": ""}
    except Exception as e:
        result = {"status": "rejected", "reason": "error", "detail": clean(repr(e))[:300]}
    result.setdefault("seconds", f"{time.time() - started:.0f}")
    with open(a.result, "w", encoding="utf-8") as f:
        json.dump(result, f)


# ---------------------------------------------------------------------------
# The set
# ---------------------------------------------------------------------------

def cmd_build(a):
    global ARTISTS_ROOT
    ARTISTS_ROOT = a.artists_root
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    tag = os.path.join(out, "CACHEDIR.TAG")
    if not os.path.exists(tag):
        with open(tag, "w", encoding="ascii", newline="\n") as f:
            f.write(CACHE_TAG)
    work = os.path.join(out, "_work")
    if os.path.isdir(work):
        shutil.rmtree(work)
    os.makedirs(work)
    index_path = os.path.join(out, "cases.tsv")
    reject_path = os.path.join(out, "rejected.tsv")
    index = read_tsv(index_path)
    # --redo: the cases named leave the set, with their scores and their
    # rows in rejected.tsv, and the manifest rows of those ids are this
    # run's only work.
    redo = {f"{int(case):05d}" for case in a.redo or []}
    if redo:
        for case in sorted(redo):
            shutil.rmtree(os.path.join(out, case), ignore_errors=True)
            for name, _, _ in SEARCHES:
                scored = os.path.join(out, "scores", f"{case}.{name}.tsv")
                if os.path.exists(scored):
                    os.remove(scored)
        index = [r for r in index if r["case"] not in redo]
        write_tsv(index_path, CASE_FIELDS, index)
    # A file left out for its size, or missing, is looked at again: the
    # limits are this run's. A --redo run looks at no other file, and
    # keeps those rows.
    rejected = [r for r in read_tsv(reject_path)
                if f"{int(r['id']):05d}" not in redo and (redo or r["reason"] not in STATIC)]
    if os.path.exists(reject_path):
        write_tsv(reject_path, REJECT_FIELDS, rejected)
    done = {r["source"] for r in index} | {r["source"] for r in rejected}
    kept_artist, kept_post, failed_artist = {}, {}, {}
    for r in index:
        kept_artist[r["artist"]] = kept_artist.get(r["artist"], 0) + 1
        kept_post[(r["artist"], r["post"])] = kept_post.get((r["artist"], r["post"]), 0) + 1
    for r in rejected:
        failed_artist[r["artist"]] = failed_artist.get(r["artist"], 0) + 1

    queues, forced = {}, []
    with open(a.manifest, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            if r["status"] == "ok" and r["source"].lower().endswith((".psd", ".psb")) and r["source"] not in done:
                artist = artist_of(r["source"])
                if redo:
                    if f"{int(r['id']):05d}" in redo:
                        forced.append(r)
                    continue
                if a.artist and artist != a.artist:
                    continue
                queues.setdefault(artist, []).append(r)
    # Large pictures first, so the last ones fill the memory left over.
    forced.sort(key=lambda r: int(r["width"]) * int(r["height"]))
    for queue in queues.values():
        queue.sort(key=lambda r: hashlib.sha1(r["source"].encode("utf-8")).hexdigest(), reverse=True)

    def reject(row, reason, detail="", seconds=""):
        artist = artist_of(row["source"])
        append_tsv(reject_path, REJECT_FIELDS, {"id": row["id"], "artist": artist, "source": row["source"],
                                               "reason": reason, "detail": detail, "seconds": seconds})
        # A file too slow to render had to be opened to find out: it counts
        # against the artist for this run, like any file that gave no case.
        if reason not in STATIC or reason == "too slow":
            failed_artist[artist] = failed_artist.get(artist, 0) + 1

    running = []
    kept_now = 0
    started = time.time()

    def next_job():
        """The next file of the artist with the fewest cases, or None."""
        flying = {}
        for job in running:
            flying[job["artist"]] = flying.get(job["artist"], 0) + 1
        mp_running = sum(job["mp"] for job in running)
        if forced:
            row = forced[-1]
            mp = max(int(row["width"]) * int(row["height"]) / 1e6, MIN_JOB_MP)
            if running and mp_running + mp > a.mp_budget:
                return None
            forced.pop()
            artist = artist_of(row["source"])
            return {"row": row, "artist": artist, "post": (artist, post_of(row["source"])), "mp": mp}
        for artist in sorted(queues, key=lambda x: (kept_artist.get(x, 0) + flying.get(x, 0), x)):
            queue = queues[artist]
            if kept_artist.get(artist, 0) + flying.get(artist, 0) >= a.per_artist:
                continue
            # An artist whose files keep failing is given up: --tries
            # failures, and three more for every case it did give.
            if failed_artist.get(artist, 0) + flying.get(artist, 0) >= a.tries + 3 * kept_artist.get(artist, 0):
                continue
            while queue:
                row = queue[-1]
                source = row["source"]
                post = (artist, post_of(source))
                if kept_post.get(post, 0) + sum(1 for job in running if job["post"] == post) >= a.per_post:
                    queue.pop()  # stays untried: a higher --per-post takes it
                    continue
                try:
                    size = os.path.getsize(source)
                except OSError:
                    queue.pop()
                    reject(row, "missing")
                    continue
                mp = int(row["width"]) * int(row["height"]) / 1e6
                if size > a.max_mb * 1e6:
                    queue.pop()
                    reject(row, "file size", f"{size / 1e6:.0f} MB")
                    continue
                if mp > a.max_mp:
                    queue.pop()
                    reject(row, "canvas size", f"{mp:.1f} MP")
                    continue
                mp = max(mp, MIN_JOB_MP)
                if running and mp_running + mp > a.mp_budget:
                    break  # waits for memory; another artist's file may fit
                queue.pop()
                return {"row": row, "artist": artist, "post": post, "mp": mp}
        return None

    def launch(job):
        case = f"{int(job['row']['id']):05d}"
        job["case"] = case
        job["dir"] = os.path.join(work, case)
        job["result"] = os.path.join(work, case + ".json")
        cmd = [sys.executable, os.path.abspath(__file__), "one", job["row"]["source"], job["dir"], job["result"],
               "--pylib", a.pylib, "--per-file", str(a.per_file), "--max-cost", str(a.max_cost),
               "--cache-mb", str(a.cache_mb)] \
            + (["--verify"] if a.verify else [])
        job["proc"] = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        job["start"] = time.time()
        running.append(job)

    def finish(job, timed_out):
        nonlocal kept_now
        row = job["row"]
        seconds = f"{time.time() - job['start']:.0f}"
        result = None
        if not timed_out and os.path.exists(job["result"]):
            with open(job["result"], encoding="utf-8") as f:
                result = json.load(f)
        if result is None:
            status = "timeout" if timed_out else "crashed"
            reject(row, status, "" if timed_out else f"exit code {job['proc'].returncode}", seconds)
        elif result["status"] != "kept":
            reject(row, result["reason"], result.get("detail", ""), result.get("seconds", seconds))
            status = result["reason"] + " " + result.get("detail", "")
        else:
            final = os.path.join(out, job["case"])
            if os.path.isdir(final):
                shutil.rmtree(final)
            # Another program (a virus scanner, an indexer) can hold a new
            # picture open for a moment, and Windows then refuses the move.
            for attempt in range(60):
                try:
                    os.replace(job["dir"], final)
                    break
                except PermissionError:
                    if attempt == 59:
                        raise
                    time.sleep(1)
            append_tsv(index_path, CASE_FIELDS, dict(result, case=job["case"], artist=job["artist"],
                                                     post=job["post"][1], source=row["source"]))
            kept_artist[job["artist"]] = kept_artist.get(job["artist"], 0) + 1
            kept_post[job["post"]] = kept_post.get(job["post"], 0) + 1
            kept_now += 1
            status = f"kept, {result['variants']} variants" + (
                f", verify worst {result['verify_worst']}" if "verify_worst" in result else "")
        if os.path.isdir(job["dir"]):
            shutil.rmtree(job["dir"], ignore_errors=True)
        if os.path.exists(job["result"]):
            os.remove(job["result"])
        print(f"{job['case']} {job['artist']}: {status} ({seconds} s)".encode("ascii", "replace").decode(), flush=True)

    while True:
        for job in running[:]:
            timed_out = time.time() - job["start"] > a.timeout
            if job["proc"].poll() is None and not timed_out:
                continue
            if timed_out:
                job["proc"].kill()
                job["proc"].wait()
            running.remove(job)
            finish(job, timed_out)
        stop = (a.limit and kept_now + len(running) >= a.limit) or \
               (a.hours and time.time() - started > a.hours * 3600)
        while not stop and len(running) < a.workers:
            job = next_job()
            if job is None:
                break
            launch(job)
            stop = a.limit and kept_now + len(running) >= a.limit
        if not running:
            break
        time.sleep(0.5)
    shutil.rmtree(work, ignore_errors=True)
    index = sorted(read_tsv(index_path), key=lambda r: r["case"])
    write_tsv(index_path, CASE_FIELDS, index)
    pairs = all_variants(out)
    write_tsv(os.path.join(out, "index.tsv"), PAIR_FIELDS, pairs)
    print(f"{len(index)} cases, {len(pairs)} variants")


def all_variants(out):
    """Every pair: the variant's manifest row with its case, artist, the
    picture's size and the three files' paths from the set's folder (`file`
    keeps the variant's name inside the case)."""
    rows = []
    for case in sorted(read_tsv(os.path.join(out, "cases.tsv")), key=lambda r: r["case"]):
        for row in read_tsv(os.path.join(out, case["case"], "manifest.tsv")):
            rows.append(dict(row, case=case["case"], artist=case["artist"], width=case["width"],
                             height=case["height"], base=os.path.join(case["case"], "base.png"),
                             variant=os.path.join(case["case"], row["file"]),
                             mask=os.path.join(case["case"], row["mask"])))
    return rows


def cmd_score(a):
    out = os.path.abspath(a.out)
    scores = os.path.join(out, "scores")
    os.makedirs(scores, exist_ok=True)
    cases = sorted(r["case"] for r in read_tsv(os.path.join(out, "cases.tsv")))
    for case in cases:
        for name, options, _ in SEARCHES:
            tsv = os.path.join(scores, f"{case}.{name}.tsv")
            if os.path.exists(tsv):
                continue
            part = tsv + ".part"
            cmd = [sys.executable, a.core_search, a.dll_dir, os.path.join(a.user_dir, name),
                   os.path.join(out, case), "--any-ratio", "--max-size", "99999", "--paths",
                   "--collect-threads", str(a.threads), "--compare-threads", str(a.threads),
                   "--filename-filter", r"mask-\d+\.png", "--tsv", part] + options
            done = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if done.returncode != 0 or not os.path.exists(part):
                sys.exit(f"core_search failed on {case} ({name}):\n" + done.stdout.decode("utf-8", "replace")[-2000:])
            os.replace(part, tsv)
        print(case, flush=True)
    rows = []
    for row in all_variants(out):
        if row["case"] not in cases:
            continue  # a case a build added while this ran: the next run's
        for name, _, _ in SEARCHES:
            row[name] = ""
            with open(os.path.join(scores, f"{row['case']}.{name}.tsv"), encoding="utf-8") as f:
                next(f)
                for line in f:
                    cells = line.rstrip("\n").split("\t")
                    names = {os.path.basename(cells[2]).lower(), os.path.basename(cells[3]).lower()}
                    if names == {"base.png", row["file"].lower()}:
                        row[name] = cells[0]
        rows.append(row)
    write_tsv(os.path.join(out, "scores.tsv"), PAIR_FIELDS + [name for name, _, _ in SEARCHES], rows)
    print(f"{len(rows)} pairs in scores.tsv")


def cmd_check(a):
    """Checks every pair of index.tsv from its files alone."""
    import numpy as np
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    out = os.path.abspath(a.out)
    rows = read_tsv(os.path.join(out, "index.tsv"))
    bad = faint = 0
    base_path = base = None
    for row in rows:
        problems = []
        if row["base"] != base_path:
            base_path = row["base"]
            base = np.asarray(Image.open(os.path.join(out, base_path)).convert("RGB")).astype(np.int16)
        variant = np.asarray(Image.open(os.path.join(out, row["variant"])).convert("RGB")).astype(np.int16)
        picture = Image.open(os.path.join(out, row["mask"]))
        if picture.mode != "1":
            problems.append("mask mode " + picture.mode)
        mask = np.asarray(picture.convert("1"))
        if base.shape != variant.shape or base.shape[:2] != mask.shape:
            problems.append("sizes differ")
        elif not mask.any():
            problems.append("empty mask")
        else:
            d = np.abs(base - variant).max(axis=2)
            ys, xs = np.flatnonzero(mask.any(axis=1)), np.flatnonzero(mask.any(axis=0))
            for name, wrong in (
                    ("size", (base.shape[1], base.shape[0]) != (int(row["width"]), int(row["height"]))),
                    ("mask is not the pixels over CHANGE_LEVEL", not np.array_equal(d > CHANGE_LEVEL, mask)),
                    ("changed_px", int(mask.sum()) != int(row["changed_px"])),
                    ("changed_share", abs(100.0 * mask.sum() / mask.size - float(row["changed_share"])) > 1e-4),
                    ("bbox", f"{xs[0]},{ys[0]},{xs[-1] + 1},{ys[-1] + 1}" != row["bbox"]),
                    ("max_diff", int(d[mask].max()) != int(row["max_diff"]))):
                if wrong:
                    problems.append(name)
            faint += bool(((d > 0) & ~mask).any())
        if problems:
            bad += 1
            print(row["variant"], "; ".join(problems), flush=True)
    print(f"{len(rows)} pairs checked, {bad} with problems; {faint} variants also differ from the base "
          f"by up to {CHANGE_LEVEL} levels outside the mask")
    sys.exit(1 if bad else 0)


def table(title, head, rows):
    print(f"\n{title}\n")
    print("| " + " | ".join(head) + " |")
    print("|" + "|".join("---" for _ in head) + "|")
    for row in rows:
        print("| " + " | ".join(str(x) for x in row) + " |")


def cmd_summary(a):
    out = os.path.abspath(a.out)
    index = read_tsv(os.path.join(out, "cases.tsv"))
    rejected = read_tsv(os.path.join(out, "rejected.tsv"))
    variants = all_variants(out)

    def show(text):
        return text.encode("ascii", "backslashreplace").decode() if a.ascii else text

    def count(rows, key):
        got = {}
        for row in rows:
            got[row[key]] = got.get(row[key], 0) + 1
        return got

    def sizes(rows):
        got = count(rows, "size")
        return [got.get(name, 0) for name in SIZE_NAMES]

    print(f"{len(index)} cases, {len(variants)} variants; {len(rejected)} files tried and not kept")
    table("Variants per size", SIZE_NAMES, [sizes(variants)])
    tried = count(rejected, "artist")
    cases = count(index, "artist")
    by_artist = {}
    for row in variants:
        by_artist.setdefault(row["artist"], []).append(row)
    table("Per artist", ["artist", "not kept", "cases", "variants"] + SIZE_NAMES,
          [[show(artist), tried.get(artist, 0), cases.get(artist, 0), len(by_artist.get(artist, []))]
           + sizes(by_artist.get(artist, [])) for artist in sorted(set(tried) | set(cases))])
    for key in ("layer_kind", "switched"):
        groups = {}
        for row in variants:
            groups.setdefault(row[key], []).append(row)
        table(f"Per {key}", [key, "variants"] + SIZE_NAMES,
              [[value, len(rows)] + sizes(rows) for value, rows in sorted(groups.items())])
    table("Files not kept", ["reason", "files"], sorted(count(rejected, "reason").items(), key=lambda x: -x[1]))
    outcomes, kinds = {}, {}
    for case in index:
        for row in read_tsv(os.path.join(out, case["case"], "candidates.tsv")):
            outcome = "chosen" if row["outcome"].startswith("chosen") else row["outcome"].split(":")[0]
            kind = row["layer_kind"] + (", hidden" if row["switched"] == "on" else "")
            outcomes.setdefault(outcome, {})
            outcomes[outcome][kind] = outcomes[outcome].get(kind, 0) + 1
            kinds[kind] = kinds.get(kind, 0) + 1
    kinds = sorted(kinds, key=lambda kind: -kinds[kind])
    table("Candidates of the kept files, by outcome and layer kind", ["outcome", "all"] + kinds,
          [[outcome, sum(got.values())] + [got.get(kind, 0) for kind in kinds]
           for outcome, got in sorted(outcomes.items(), key=lambda x: -sum(x[1].values()))])

    scored = read_tsv(os.path.join(out, "scores.tsv"))
    if not scored:
        return

    def value(row, name):
        return float(row[name]) if row[name] != "" else float("inf")

    def line(label, values, thresholds):
        under = [sum(1 for v in values if v <= t) for t in thresholds]
        values = sorted(values)
        picks = [values[min(int(q * len(values)), len(values) - 1)] for q in (0, 0.1, 0.5, 0.9)] + [values[-1]]
        return [label, len(values)] + [f"{n} ({100 * n / len(values):.0f} %)" for n in under] \
            + ["over" if v == float("inf") else f"{v:.2f}" for v in picks]

    for name, _, thresholds in SEARCHES:
        for key in ("size", "layer_kind", "switched"):
            groups = {}
            for row in scored:
                groups.setdefault(row[key], []).append(value(row, name))
            order = SIZE_NAMES if key == "size" else sorted(groups)
            rows = [line(g, groups[g], thresholds) for g in order if g in groups]
            rows.append(line("all", [value(row, name) for row in scored], thresholds))
            table(f"{name} by {key}: variant pairs at or under the threshold, and the values",
                  [key, "pairs"] + [f"<= {t}" for t in thresholds] + ["min", "10 %", "median", "90 %", "max"], rows)
    lowest = sorted(scored, key=lambda row: value(row, "butteraugli"))[:a.lowest]
    table(f"The {a.lowest} lowest under Butteraugli",
          ["variant", "butteraugli", "local_colour", "ssim128", "share %", "kind", "switched", "layer"],
          [[r["variant"], r["butteraugli"], r["local_colour"], r["ssim128"], r["changed_share"],
            r["layer_kind"], r["switched"], show(r["layer"])] for r in lowest])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)

    b = sub.add_parser("build")
    b.add_argument("manifest")
    b.add_argument("out")
    b.add_argument("--pylib", default=DEFAULT_PYLIB)
    b.add_argument("--workers", type=int, default=4)
    b.add_argument("--per-artist", type=int, default=12)
    b.add_argument("--per-post", type=int, default=2)
    b.add_argument("--tries", type=int, default=25)
    b.add_argument("--per-file", type=int, default=6)
    b.add_argument("--max-cost", type=float, default=600)
    b.add_argument("--cache-mb", type=int, default=1200)
    b.add_argument("--max-mb", type=float, default=300)
    b.add_argument("--max-mp", type=float, default=16)
    b.add_argument("--mp-budget", type=float, default=24)
    b.add_argument("--timeout", type=float, default=1800)
    b.add_argument("--hours", type=float)
    b.add_argument("--limit", type=int)
    b.add_argument("--artist")
    b.add_argument("--artists-root", default="", metavar="FOLDER NAME")
    b.add_argument("--redo", nargs="+", metavar="CASE")
    b.add_argument("--verify", action="store_true")
    b.set_defaults(run=cmd_build)

    o = sub.add_parser("one")
    o.add_argument("source")
    o.add_argument("case_dir")
    o.add_argument("result")
    o.add_argument("--pylib", default=DEFAULT_PYLIB)
    o.add_argument("--per-file", type=int, default=6)
    o.add_argument("--max-cost", type=float, default=600)
    o.add_argument("--cache-mb", type=int, default=1200)
    o.add_argument("--verify", action="store_true")
    o.set_defaults(run=cmd_one)

    s = sub.add_parser("score")
    s.add_argument("out")
    s.add_argument("dll_dir")
    s.add_argument("user_dir")
    s.add_argument("--core-search", default=os.path.join(HERE, "core_search.py"))
    s.add_argument("--threads", type=int, default=4)
    s.set_defaults(run=cmd_score)

    c = sub.add_parser("check")
    c.add_argument("out")
    c.set_defaults(run=cmd_check)

    m = sub.add_parser("summary")
    m.add_argument("out")
    m.add_argument("--lowest", type=int, default=10)
    m.add_argument("--ascii", action="store_true")
    m.set_defaults(run=cmd_summary)

    a = ap.parse_args()
    a.run(a)


if __name__ == "__main__":
    main()
