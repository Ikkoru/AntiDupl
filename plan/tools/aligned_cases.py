"""Does the aligned search find crops however they are turned, show the pairs
that line up over the threshold as such, and leave pictures alone that only
share a part? (plan/02-comparison-modes.md, Mode 5)

From each of the pictures given, makes a crop of 40 % of it in all eight
turns and mirrorings, the whole picture in the same eight, and a crop
recoloured and written over; and each picture twice more with something
other pictures carry too: one small logo, and the same small mark in all
four corners. Searches them with a build's core and prints PASS or FAIL per
check:

(1) with the transformed search, every crop is found under the threshold,
    laid over its picture, with the transform the whole picture turned the
    same way gets;
(2) without it, only the upright crop is;
(3) the recoloured crops are not in the results, and with --aligned-pairs
    they are, over the threshold and marked so;
(4) no two different pictures are paired for their logo (too small a part
    of them: ALIGN_PAIR_SPREAD_MIN) or for their corner marks (far apart,
    with different pictures between them: ALIGN_PAIR_LIKENESS_MIN);
(5) the same search again, its keypoints and scores read from the files the
    first one left, gives the same list;
(6) the list comes back from a results file as it was saved (core_search.py
    ends with an error otherwise);
(7) the difference maps of a picture and a crop with a disc painted into it
    are highest at the disc in both, whatever the crop's turn.

    py -3 aligned_cases.py <bin\\Release> <folder of pictures> <new scratch folder> [--count 8] [--level 3]
"""
import argparse
import csv
import ctypes
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from highlight_check import ARGB32, Bitmap, map_size

Image.MAX_IMAGE_PIXELS = None
THRESHOLD = 12
TURNS = 8  # 0-3 quarter turns, 4-7 the same mirrored first
# Sides of the shared parts, as shares of the picture's shorter side. Both
# are large enough to align by, so that only the rule named in (4) keeps
# each out: with either rule switched off in the core, pairs of its kind
# appear. A larger logo passes the first rule, larger marks the second.
LOGO_SIDE = .3
CORNER_SIDE = .08
CORE_SEARCH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "core_search.py")


def turned(im, turn):
    if turn >= 4:
        im = ImageOps.mirror(im)
    return im.rotate(-90 * (turn % 4), expand=True)


def crop_box(im):
    """40 % of the picture, off its middle."""
    w, h = im.size
    return round(w * .25), round(h * .12), round(w * .25) + round(w * .62), round(h * .12) + round(h * .645)


def recoloured(im):
    x = np.asarray(im).astype(np.float32) / 255
    x = np.stack([x[..., 0] ** .6, x[..., 1] * .8, np.clip(x[..., 2] ** 1.5 + .1, 0, 1)], -1)
    im = Image.fromarray((x * 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    font = ImageFont.load_default(max(12, im.width // 12))
    d.text((im.width // 8, im.height // 3), "SAMPLE COPY", fill=(255, 255, 255), font=font, stroke_width=2, stroke_fill=(0, 0, 0))
    return im


def logo(side, seed=7):
    """Text and shapes with plenty of corners, the same for one seed."""
    rng = np.random.default_rng(seed)
    im = Image.new("RGB", (400, 400), (250, 250, 250))
    d = ImageDraw.Draw(im)
    for _ in range(60):
        x, y = rng.integers(0, 360, 2)
        w, h = rng.integers(12, 70, 2)
        d.rectangle([int(x), int(y), int(x + w), int(y + h)], fill=tuple(int(v) for v in rng.integers(0, 255, 3)))
    d.text((40, 180), "STUDIO", fill=(0, 0, 0), font=ImageFont.load_default(80))
    return im.resize((side, side), Image.LANCZOS)


def build(pictures, root):
    names = []
    for i, path in enumerate(pictures):
        im = Image.open(path).convert("RGB")
        im.thumbnail((2400, 2400), Image.LANCZOS)
        name = f"p{i:02}"
        names.append(name)
        im.save(os.path.join(root, f"{name}-a.png"))
        cut = im.crop(crop_box(im))
        for t in range(TURNS):
            turned(cut, t).save(os.path.join(root, f"{name}-crop{t}.jpg"), quality=93)
            if t:
                turned(im, t).save(os.path.join(root, f"{name}-whole{t}.jpg"), quality=93)
        recoloured(cut).save(os.path.join(root, f"{name}-recoloured.jpg"), quality=93)
        with_logo = im.copy()
        with_logo.paste(logo(round(min(im.size) * LOGO_SIDE)), (im.width // 10, im.height // 10))
        with_logo.save(os.path.join(root, "..", "marked", f"{name}-logo.png"))
        corners = im.copy()
        side = round(min(im.size) * CORNER_SIDE)
        gap = side // 4
        # A mark of its own in each corner: four of one kind would have no
        # one best match each, and so not align at all.
        for i, (x, y) in enumerate((x, y) for x in (gap, im.width - gap - side) for y in (gap, im.height - gap - side)):
            corners.paste(logo(side, 11 + i), (x, y))
        corners.save(os.path.join(root, "..", "marked", f"{name}-corners.png"))
    return names


def search(dll, user, folder, out, level, extra):
    os.makedirs(user, exist_ok=True)
    r = subprocess.run([sys.executable, CORE_SEARCH, dll, user, folder, "--algorithm", "5", "--size", "128", "--threshold", str(THRESHOLD),
                        "--any-ratio", "--max-size", "99999", "--aligned-level", str(level), "--aligned-time", "0", "--no-jpeg-history",
                        "--no-tiles", "--tsv", out] + extra, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise SystemExit(f"core_search.py failed: {r.stderr[-800:]}")
    with open(out, encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    stem = lambda p: os.path.splitext(os.path.basename(p))[0]  # noqa: E731
    return {tuple(sorted((stem(x["first"]), stem(x["second"])))): x for x in rows}, open(out, encoding="utf-8").read()


def bitmap(im):
    x = np.asarray(im.convert("RGB"))
    x = np.ascontiguousarray(np.dstack([x[..., 2], x[..., 1], x[..., 0], np.full(x.shape[:2], 255, np.uint8)]))
    return Bitmap(x.shape[1], x.shape[0], x.shape[1] * 4, ARGB32, x.ctypes.data), x


def highest(m, im):
    y, x = np.unravel_index(int(m.argmax()), m.shape)
    return (x + .5) * im.width / m.shape[1], (y + .5) * im.height / m.shape[0]


def check_maps(dll, path):
    """The turns whose maps don't peak at the disc, in either picture."""
    core = ctypes.CDLL(os.path.join(dll, "AntiDupl.dll"))
    im = Image.open(path).convert("RGB")
    im.thumbnail((1600, 1600), Image.LANCZOS)
    box = crop_box(im)
    cut = im.crop(box)
    r = max(6, min(cut.size) // 25)
    cx, cy = round(cut.width * .3), round(cut.height * .6)
    mean = np.asarray(cut.crop((cx - r, cy - r, cx + r, cy + r))).mean()
    colour = (255, 40, 40) if mean < 128 else (20, 40, 160)
    ImageDraw.Draw(cut).ellipse([cx - r, cy - r, cx + r, cy + r], fill=colour)
    spot = Image.new("L", cut.size)
    ImageDraw.Draw(spot).ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    bad = []
    for t in range(TURNS):
        second = turned(cut, t)
        b1, keep1 = bitmap(im)
        b2, keep2 = bitmap(second)
        s1, s2 = map_size(*im.size), map_size(*second.size)
        m1, m2 = np.zeros(s1[::-1], np.float32), np.zeros(s2[::-1], np.float32)
        aligned = ctypes.c_int32()
        core.adAlignedDifferenceMaps(ctypes.byref(b1), ctypes.byref(b2), s1[0], s1[1], m1.ctypes.data_as(ctypes.c_void_p),
                                     s2[0], s2[1], m2.ctypes.data_as(ctypes.c_void_p), ctypes.byref(aligned))
        ys, xs = np.nonzero(np.asarray(turned(spot, t)))
        x1, y1 = highest(m1, im)
        x2, y2 = highest(m2, second)
        near = r * 1.6
        if not aligned.value or np.hypot(x1 - box[0] - cx, y1 - box[1] - cy) > near or np.hypot(x2 - xs.mean(), y2 - ys.mean()) > near:
            bad.append(t)
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dll")
    ap.add_argument("pictures")
    ap.add_argument("out")
    ap.add_argument("--count", type=int, default=8)
    ap.add_argument("--level", type=int, default=3)
    a = ap.parse_args()
    if os.path.exists(a.out):
        sys.exit("give a folder that doesn't exist yet")
    files = [os.path.join(a.pictures, f) for f in sorted(os.listdir(a.pictures)) if f.lower().endswith((".png", ".jpg", ".jpeg"))]
    files = files[::max(1, len(files) // a.count)][:a.count]
    root = os.path.join(a.out, "images", "crops")
    os.makedirs(root)
    os.makedirs(os.path.join(a.out, "images", "marked"))
    names = build(files, root)
    images = os.path.join(a.out, "images")
    tsv = lambda n: os.path.join(a.out, n + ".tsv")  # noqa: E731
    failures = 0

    def say(ok, text):
        nonlocal failures
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {text}", flush=True)

    user = os.path.join(a.out, "user")
    both, text = search(a.dll, user, images, tsv("both"), a.level, ["--transformed", "--aligned-pairs", "--save-results", os.path.join(a.out, "both.adr")])
    missed, wrong = [], []
    for n in names:
        for t in range(TURNS):
            x = both.get((f"{n}-a", f"{n}-crop{t}"))
            if not x or x.get("aligned") != "1" or float(x["difference"]) > THRESHOLD:
                missed.append(f"{n} {t}")
                continue
            whole = both.get((f"{n}-a", f"{n}-whole{t}")) if t else {"transform": "0"}
            if not whole or whole["transform"] != x["transform"]:
                wrong.append(f"{n} {t}: {x['transform']} against {whole and whole['transform']}")
    say(not missed, f"(1) {len(names) * TURNS - len(missed)} of {len(names) * TURNS} turned crops found" + (f"; not {', '.join(missed)}" if missed else ""))
    say(not wrong, "(1) their transforms are the whole pictures'" + (f"; not {', '.join(wrong)}" if wrong else ""))
    plain, _ = search(a.dll, os.path.join(a.out, "user-plain"), images, tsv("plain"), a.level, [])
    found = sorted(t for n in names for t in range(TURNS) if (f"{n}-a", f"{n}-crop{t}") in plain)
    say(found == [0] * len(names), f"(2) without the transformed search, the crops found are upright: {found}")
    key = lambda n: (f"{n}-a", f"{n}-recoloured")  # noqa: E731
    over = [both.get(key(n)) for n in names]
    say(not [n for n in names if key(n) in plain], "(3) no recoloured crop in the plain search")
    good = [x for x in over if x and x["aligned"] == "2" and float(x["difference"]) > THRESHOLD]
    say(len(good) == len(names), f"(3) {len(good)} of {len(names)} recoloured crops marked as lining up: " +
        ", ".join(f"{float(x['difference']):.0f}" if x else "none" for x in over))
    marked = lambda n: n.endswith(("-logo", "-corners"))  # noqa: E731
    shared = sorted({k for r in (both, plain) for k in r if marked(k[0]) and marked(k[1]) and k[0][:3] != k[1][:3]})
    for kind in ("logo", "corners"):
        got = [k for k in shared if k[0].endswith(kind) and k[1].endswith(kind)]
        say(not got, f"(4) no two pictures paired for their {kind}{': ' + str(got) if got else ''}")
    got = [k for k in shared if k[0][3:] != k[1][3:]]
    say(not got, f"(4) nor one's logo with another's corners{': ' + str(got) if got else ''}")
    _, again = search(a.dll, user, images, tsv("again"), a.level, ["--transformed", "--aligned-pairs"])
    say(sorted(again.splitlines()) == sorted(text.splitlines()), f"(5) the second search gives the same {len(both)} pairs")
    say(True, "(6) the list came back from a results file")
    bad = {os.path.basename(f): b for f in files for b in [check_maps(a.dll, f)] if b}
    say(not bad, f"(7) the maps peak at the painted disc in every turn{'; not ' + str(bad) if bad else ''}")
    print("all passed" if not failures else f"{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
