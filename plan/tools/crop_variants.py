"""The marks and the explained score on crops and new canvases: what the
aligned search (core_search.py --algorithm 5) says of a picture's reframed
copies, and of the same reframings of its variants
(plan/10-explained-residual-core.md, pairs laid over each other).

    py -3 crop_variants.py build <layers.tsv> <out folder> [--score 36]
    py -3 crop_variants.py report <out folder> core.tsv [--list CLASS]

build   from explained_residual.py's table of the layer set (a picture,
        base, and its variants with one layer switched, each with the box
        that changed), for the variants whose plain score is at most
        --score: a window of WINDOW of each side that holds as much of the
        change as it can, cut from the variant and from the base and saved
        in each of WAYS under crops, and a copy of the base under whole, so
        that a search across the two folders scores each crop against the
        whole pictures and not against the other crops. Skipped for files
        that exist.
report  per way and class (copy: the base's window against the base;
        version: the variant's against the base): how many pairs the
        search shows, how many of them through the explanation, and how
        many carry the peak mark (explained_peak.marked). --list prints the
        pairs whose mark is wrong for the class.

The search:
    py -3 core_search.py <bin> <user folder> <out>/whole <out>/crops
        --across --algorithm 5 --threshold 12 --paths --any-ratio --min-size 1 --max-size 99999
        --tsv core.tsv

The out folder gets a CACHEDIR.TAG: all of it can be built again.
"""
import argparse
import csv
import os
import shutil
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor

from PIL import Image, ImageEnhance, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import explained_peak as ep  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
WINDOW = 0.7  # of the width and of the height: half the area
WAYS = ("cut.png", "cut-q90.jpg", "half.jpg", "seventy.jpg", "reduced-first.jpg", "enlarged.jpg",
        "sharpened.jpg", "brighter.jpg", "canvas.jpg")


def rows(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def window(width, height, box):
    """The window's corner: centred on the box, inside the picture."""
    w, h = round(width * WINDOW), round(height * WINDOW)
    x = min(max((box[0] + box[2] - w) // 2, 0), width - w)
    y = min(max((box[1] + box[3] - h) // 2, 0), height - h)
    return x, y, x + w, y + h


def scaled(im, factor, method):
    return im.resize((max(1, round(im.width * factor)), max(1, round(im.height * factor))), method)


def make(job):
    source, corner, folder, name = job
    paths = {way: os.path.join(folder, name + "." + way) for way in WAYS}
    if all(os.path.exists(p) for p in paths.values()):
        return
    os.makedirs(folder, exist_ok=True)
    whole = Image.open(source)
    if whole.mode in ("RGBA", "LA", "PA") or "transparency" in whole.info:
        whole = whole.convert("RGBA")
        whole = Image.alpha_composite(Image.new("RGBA", whole.size, "white"), whole)
    whole = whole.convert("RGB")
    cut = whole.crop(corner)
    cut.save(paths["cut.png"], compress_level=1)
    cut.save(paths["cut-q90.jpg"], quality=90)
    half = scaled(cut, 0.5, Image.LANCZOS)
    half.save(paths["half.jpg"], quality=90)
    scaled(cut, 0.7, Image.BICUBIC).save(paths["seventy.jpg"], quality=85)
    first = scaled(whole, 0.6, Image.LANCZOS)
    first.crop([round(v * 0.6) for v in corner]).save(paths["reduced-first.jpg"], quality=90)
    scaled(cut, 1.3, Image.BICUBIC).save(paths["enlarged.jpg"], quality=90)
    half.filter(ImageFilter.UnsharpMask(1.0, 80, 0)).save(paths["sharpened.jpg"], quality=90)
    ImageEnhance.Brightness(cut).enhance(1.05).save(paths["brighter.jpg"], quality=90)
    canvas = Image.new("RGB", (round(whole.width * 1.25), round(whole.height * 1.15)), "white")
    canvas.paste(whole, ((canvas.width - whole.width) // 2, (canvas.height - whole.height) // 3))
    canvas.save(paths["canvas.jpg"], quality=90)


def build(a):
    os.makedirs(a.out, exist_ok=True)
    tag = os.path.join(a.out, "CACHEDIR.TAG")
    if not os.path.exists(tag):
        with open(tag, "w", encoding="ascii", newline="\n") as f:
            f.write("Signature: 8a477f597d28d172789f06886806bc55\n# rebuilt by crop_variants.py build\n")
    os.makedirs(os.path.join(a.out, "whole"), exist_ok=True)
    jobs, pairs, based = [], [], set()
    for r in rows(a.table):
        if r["kind"] != "as-built" or r.get("skip"):
            continue
        score = max(float(r["base_fwd"]), float(r["base_rev"]))
        if score > a.score:
            continue
        corner = window(int(r["width"]), int(r["height"]), [int(v) for v in r["bbox"].split(",")])
        folder = os.path.join(a.out, "crops", r["case"])
        whole = os.path.join(a.out, "whole", r["case"] + ".png")
        name = os.path.splitext(os.path.basename(r["variant"]))[0]
        jobs.append((r["b"], corner, folder, name))
        pairs += [(f"{r['case']}/{name}.{way}", whole, os.path.join(folder, f"{name}.{way}"), "version", way, score)
                  for way in WAYS]
        if r["case"] not in based:
            based.add(r["case"])
            jobs.append((r["a"], corner, folder, "base"))
            shutil.copyfile(r["a"], whole)
            pairs += [(f"{r['case']}/base.{way}", whole, os.path.join(folder, f"base.{way}"), "copy", way, 0)
                      for way in WAYS]
    with ProcessPoolExecutor(a.workers) as pool:
        for i, _ in enumerate(pool.map(make, jobs), 1):
            if i % 50 == 0:
                print(i, "of", len(jobs), flush=True)
    with open(os.path.join(a.out, "pairs.tsv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(("id", "a", "b", "class", "way", "plain_uncropped"))
        w.writerows(pairs)
    print(len(pairs), "pairs of", len(based), "pictures")


def key(a, b):
    return frozenset((os.path.normcase(os.path.abspath(a)), os.path.normcase(os.path.abspath(b))))


def report(a):
    core = {key(r["first"], r["second"]): r for r in rows(a.core)}
    n = defaultdict(Counter)
    for r in rows(os.path.join(a.out, "pairs.tsv")):
        hit = core.get(key(r["a"], r["b"]))
        for way in (r["way"], "all"):
            c = n[r["class"], way]
            c["listed"] += 1
            if hit is None:
                continue
            difference, peak = float(hit["difference"]), float(hit["peak"] or 0)
            mark = ep.marked(difference, peak)
            c["shown"] += 1
            c["explained"] += float(hit["plain"] or 0) > 0
            c["marked"] += mark
            if way != "all" and a.list == r["class"] and mark == (r["class"] == "copy"):
                print(r["id"], hit["difference"], hit["plain"], hit["peak"], r["plain_uncropped"], sep="\t")
    print(f"{'class':8} {'way':18} {'pairs':>6} {'shown':>6} {'explained':>9} {'marked':>6} {'unmarked':>8}")
    for c in ("copy", "version"):
        for way in WAYS + ("all",):
            v = n[c, way]
            print(f"{c:8} {way:18} {v['listed']:6} {v['shown']:6} {v['explained']:9} {v['marked']:6} {v['shown'] - v['marked']:8}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    b.add_argument("table")
    b.add_argument("out")
    b.add_argument("--score", type=float, default=36)
    b.add_argument("--workers", type=int, default=12)
    r = sub.add_parser("report")
    r.add_argument("out")
    r.add_argument("core")
    r.add_argument("--list", choices=("copy", "version"))
    a = ap.parse_args()
    (build if a.command == "build" else report)(a)


if __name__ == "__main__":
    main()
