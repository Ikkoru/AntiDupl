"""Chooses originals for a wide test set: many kinds of picture, a few of
each, where the settings study (plan 07) has four illustrations by one
artist. Writes a study_set.py config (no variants or steps: every copy
and edit is derived), so the same builder makes the same kinds of file.

The choice is by measured properties, since nobody looks through
thousands of pictures:

1. a random pool per kind of original (the originals' manifest.tsv:
   drawn, photo, pixiv-old, small), at most MAX_PIXELS large and
   --min-side (MIN_SIDE) on the shorter side: lower it for pixel art,
   whose pictures are small at the size they were drawn;
2. per picture, on a 256 px copy: mean and spread of luma, mean
   saturation, edge density (mean absolute Laplacian), the share of flat
   8x8 blocks, and the pixel count;
3. within each kind, farthest-point sampling on those features (each
   standardised over the pool, the first pick the pool's medoid): every
   next pick is the picture least like the ones chosen, so the extremes
   (near-black, grey line art, flat colour, dense texture, tiny) are in
   and near-duplicates of a property are not;
4. drawn pictures: at most PER_ARTIST per artist folder of the source
   path (the layered sources come from few artists): the folder two
   below the one --artists-root names (<root>/<site>/<artist>), without
   the option the file's own folder.

The seed makes it repeatable. selection.tsv records each pick with its
features and source, so a later choice can be compared with this one.

    py -3 wide_set.py <originals dir> <out config.json> <out selection.tsv>
        [--counts drawn=45,photo=30,pixiv-old=25,small=20] [--pool 500] [--seed 1]
        [--min-side 200] [--artists-root <folder name>] [--exclude <selection.tsv> ...]

--exclude: selections of sets made before; their pictures are not picked
again, so that a second set tests what was tuned on the first.
"""
import argparse
import csv
import json
import os
import random
import re

import numpy as np
from PIL import Image
from scipy import ndimage

Image.MAX_IMAGE_PIXELS = None
MAX_PIXELS = 40_000_000
MIN_SIDE = 200
PER_ARTIST = 2
FEATURES = ("luma", "luma_sd", "saturation", "edges", "flat", "log_pixels")


def features(path):
    with Image.open(path) as im:
        w, h = im.size
        im.draft("RGB", (512, 512))
        im = im.convert("RGB")
        im.thumbnail((256, 256), Image.LANCZOS)
        rgb = np.asarray(im, np.float32)
    luma = rgb @ np.array([0.299, 0.587, 0.114], np.float32)
    mx, mn = rgb.max(2), rgb.min(2)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1), 0)
    hh, ww = luma.shape[0] // 8 * 8, luma.shape[1] // 8 * 8
    blocks = luma[:hh, :ww].reshape(hh // 8, 8, ww // 8, 8).std((1, 3)) if hh and ww else np.zeros((1, 1))
    return {"luma": float(luma.mean()), "luma_sd": float(luma.std()), "saturation": float(sat.mean()),
            "edges": float(np.abs(ndimage.laplace(luma)).mean()), "flat": float((blocks < 2).mean()),
            "log_pixels": float(np.log10(w * h)), "width": w, "height": h}


# --artists-root: the folder of the sources' paths whose grandchildren are
# the artists' folders.
ARTISTS_ROOT = ""


def artist(source):
    """The artist's folder of a source path: the folder after the site's
    (…\\<artists root>\\<site>\\<artist>\\…), else the file's folder."""
    parts = re.split(r"[\\/]", source)
    for i, p in enumerate(parts):
        if ARTISTS_ROOT and p == ARTISTS_ROOT and i + 2 < len(parts):
            return parts[i + 2]
    return parts[-2] if len(parts) > 1 else ""


def farthest(rows, count):
    x = np.array([[r[f] for f in FEATURES] for r in rows])
    x = (x - x.mean(0)) / np.maximum(x.std(0), 1e-9)
    first = int(np.argmin(((x[:, None] - x[None]) ** 2).sum(2).sum(1)))
    chosen = [first]
    dist = ((x - x[first]) ** 2).sum(1)
    while len(chosen) < min(count, len(rows)):
        nxt = int(np.argmax(dist))
        chosen.append(nxt)
        dist = np.minimum(dist, ((x - x[nxt]) ** 2).sum(1))
    return [rows[i] for i in chosen]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("originals")
    ap.add_argument("config")
    ap.add_argument("selection")
    ap.add_argument("--counts", default="drawn=45,photo=30,pixiv-old=25,small=20")
    ap.add_argument("--pool", type=int, default=500)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--min-side", type=int, default=MIN_SIDE)
    ap.add_argument("--artists-root", default="", metavar="FOLDER NAME")
    ap.add_argument("--exclude", nargs="*", default=[], metavar="SELECTION")
    a = ap.parse_args()
    global ARTISTS_ROOT
    ARTISTS_ROOT = a.artists_root
    counts = {k: int(v) for k, v in (c.split("=") for c in a.counts.split(","))}
    with open(os.path.join(a.originals, "manifest.tsv"), encoding="utf-8", newline="") as f:
        manifest = [r for r in csv.DictReader(f, delimiter="\t")
                    if not r["status"].startswith(("error", "blank", "preview")) and r["file"]
                    and r["width"].isdigit() and r["height"].isdigit()]
    used = set()
    for path in a.exclude:
        with open(path, encoding="utf-8", newline="") as f:
            used |= {r["id"] for r in csv.DictReader(f, delimiter="\t")}
    manifest = [r for r in manifest if r["id"] not in used]
    rng = random.Random(a.seed)
    picked = []
    for kind, count in counts.items():
        pool = [r for r in manifest if r["kind"] == kind
                and int(r["width"]) * int(r["height"]) <= MAX_PIXELS and min(int(r["width"]), int(r["height"])) >= a.min_side]
        rng.shuffle(pool)
        rows, seen = [], {}
        for r in pool:
            who = artist(r["source"])
            if kind == "drawn" and seen.get(who, 0) >= PER_ARTIST:
                continue
            path = os.path.join(a.originals, r["file"])
            if not os.path.exists(path):
                continue
            try:
                feat = features(path)
            except Exception:                    # an unreadable original is not a candidate
                continue
            seen[who] = seen.get(who, 0) + 1
            rows.append({"id": r["id"], "kind": kind, "status": r["status"], "artist": who, "file": r["file"],
                         "source": r["source"], **feat})
            if len(rows) >= a.pool:
                break
        chosen = farthest(rows, count)
        print(kind, "pool", len(rows), "chosen", len(chosen))
        picked += chosen
    config = {"archive": os.path.abspath(a.originals),
              "cases": [{"name": f"{r['kind']}-{r['id']}", "original": r["file"], "variants": [], "steps": []} for r in picked]}
    with open(a.config, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=1)
    with open(a.selection, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(picked[0]), delimiter="\t")
        w.writeheader()
        for r in picked:
            w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})


if __name__ == "__main__":
    main()
