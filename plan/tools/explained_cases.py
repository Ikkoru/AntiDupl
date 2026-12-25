"""Does the Butteraugli search take off what saving a copy explains, and
only that? (plan/10-explained-residual-core.md)

Makes one drawing and, each in a folder with the picture it is compared
with: copies of it saved the ways a copy is (reduced with six filters,
blurred, sharpened, brighter, more saturated) and edits of it (a shape
added, an area recoloured, lines of text added, each at three strengths;
plain, and on a sharpened and a blurred copy). Searches them twice with
one build: at the highest threshold the core takes, where no pair it
shows is over the threshold, for every pair's plain score; then at
--threshold, where the pairs scoring up to BUTTERAUGLI_EXPLAIN_CAP times
it are explained. Run it at 8 and at 12: each threshold puts other cases
within the cap (the nearest-neighbour and point-sampled copies only at
12).

For the pairs with a plain score over the threshold and within the cap:

  PASS  a copy that is in the second search's results, an edit that isn't
  FAIL  a copy that isn't (nothing explained), an edit that is (an edit
        explained away)

Pairs at or under the threshold by their plain score, and over the cap,
are listed as not tested. So is an edit on a sharpened or blurred copy
whose edit alone, on the unprocessed picture, scores under MARGIN times
the threshold: taking the processing off leaves about the edit's own
score, which is then no failure to find under the threshold. A build
without the explanation fails every copy it tests.

--record, for a build whose results carry the plain difference and that
has the option to turn the explanation off: a copy passes only if its
record also holds the plain score the first search gave it, a third
search with the option off must show none of the copies tested, and the
result list must come back the same from a results file.

    py -3 explained_cases.py <bin\\Release> <new scratch folder> [--threshold 8] [--record]
"""
import argparse
import csv
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "core_search.py")
W, H = 1600, 1200
# Under the working size, so compared at its own size.
SMALL = (620, 465)
# A nearest-neighbour copy is made at a whole ratio: at any other, some of
# its positions fall so near a pixel border that each program's rounding
# picks its own pixel, and no two programs' copies are the same.
QUARTER = (W // 4, H // 4)
# Over the working size, as the original is: both pictures are reduced.
HALF, LARGE = (W // 2, H // 2), (1000, 750)
MARGIN = 1.25
BASE = (720, 540)       # the picture the same-size cases are made from
CAP = 3.0               # the core's BUTTERAUGLI_EXPLAIN_CAP
SEARCHES = 6            # at once
HIGHEST = 50            # the largest threshold the core takes
OF_SHARPENED, OF_BLURRED = "-sharpened", "-blurred"


def original(seed=11):
    rng = np.random.default_rng(seed)
    im = Image.new("RGB", (W, H), (232, 226, 214))
    d = ImageDraw.Draw(im)
    for _ in range(90):
        x, y = int(rng.integers(0, W - 200)), int(rng.integers(0, H - 200))
        c = tuple(int(v) for v in rng.integers(30, 235, 3))
        box = [x, y, x + int(rng.integers(40, 200)), y + int(rng.integers(40, 200))]
        (d.ellipse if rng.integers(0, 2) else d.rectangle)(box, fill=c, outline=(20, 20, 20), width=3)
    for _ in range(120):
        d.line([tuple(int(v) for v in rng.integers(0, W, 2)), tuple(int(v) for v in rng.integers(0, H, 2))],
               fill=(15, 15, 15), width=int(rng.integers(1, 5)))
    # shading, so that flat areas hold some tone for a filter to act on
    a = np.asarray(im).astype(np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    a *= (0.88 + 0.12 * np.sin(xx / 97.0) * np.cos(yy / 131.0))[..., None]
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def point_sampled(im, size):
    """Bilinear between the four nearest pixels, nothing averaged first."""
    sx, sy = im.width / size[0], im.height / size[1]
    return im.transform(size, Image.AFFINE, (sx, 0, 0, 0, sy, 0), resample=Image.BILINEAR)


def linear_light(im, size):
    v = np.asarray(im).astype(np.float32) / 255
    lin = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
    out = np.stack([np.asarray(Image.fromarray(lin[..., c], "F").resize(size, Image.LANCZOS)) for c in range(3)],
                   axis=-1).clip(0, 1)
    out = np.where(out <= 0.0031308, out * 12.92, 1.055 * out ** (1 / 2.4) - 0.055)
    return Image.fromarray(np.clip(np.rint(out * 255), 0, 255).astype(np.uint8))


def with_shape(im, strength=1.0):
    """A small disc laid over the picture, at the given opacity."""
    over = im.copy()
    ImageDraw.Draw(over).ellipse([300, 220, 322, 242], fill=(214, 60, 60))
    return Image.blend(im, over, strength)


def recoloured(im, strength=0.7):
    """One area's channels swapped, by the given share."""
    a = np.asarray(im).astype(np.float32)
    part = a[300:380, 420:520]
    a[300:380, 420:520] = part[..., [1, 2, 0]] * strength + part * (1 - strength)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def with_text(im, strength=1.0):
    over = im.copy()
    d = ImageDraw.Draw(over)
    for k in range(3):
        d.text((120, 400 + 14 * k), "a line of text that the other picture lacks", fill=(20, 20, 20))
    return Image.blend(im, over, strength)


def cases():
    """name -> (kind, first picture, second picture)"""
    im = original()
    base = im.resize(BASE, Image.LANCZOS)
    sharp = base.filter(ImageFilter.UnsharpMask(radius=1.0, percent=80, threshold=0))
    out = {
        "copy-lanczos": ("copy", im, im.resize(SMALL, Image.LANCZOS)),
        "copy-bicubic": ("copy", im, im.resize(SMALL, Image.BICUBIC)),
        "copy-nearest": ("copy", im, im.resize(QUARTER, Image.NEAREST)),
        "copy-nearest-corner": ("copy", im, Image.fromarray(np.asarray(im)[::4, ::4])),
        "copy-point": ("copy", im, point_sampled(im, SMALL)),
        "copy-linear-light": ("copy", im, linear_light(im, SMALL)),
        "copy-nearest-large": ("copy", im, im.resize(HALF, Image.NEAREST)),
        "copy-point-large": ("copy", im, point_sampled(im, LARGE)),
        "copy-linear-light-large": ("copy", im, linear_light(im, LARGE)),
        "copy-blurred": ("copy", base, base.filter(ImageFilter.GaussianBlur(0.9))),
        "copy-sharpened": ("copy", base, sharp),
        "copy-brighter": ("copy", base, ImageEnhance.Brightness(base).enhance(1.05)),
        "copy-saturated": ("copy", base, ImageEnhance.Color(base).enhance(1.15)),
        "copy-sharpened-brighter": ("copy", base, ImageEnhance.Brightness(sharp).enhance(1.05)),
    }
    # Edits at several strengths, so that some score within the cap at any
    # threshold: plain, and on a copy that was also sharpened or blurred.
    for name, edit, strengths in (("shape", with_shape, (0.15, 0.3, 0.6)), ("recoloured", recoloured, (0.05, 0.1, 0.2)),
                                  ("text", with_text, (0.15, 0.3, 0.6))):
        for strength in strengths:
            tag = f"edit-{name}-{round(strength * 100):02d}"
            out[tag] = ("edit", base, edit(base, strength))
            out[tag + OF_SHARPENED] = ("edit", base, edit(sharp, strength))
            out[tag + OF_BLURRED] = ("edit", base, edit(base, strength).filter(ImageFilter.GaussianBlur(0.9)))
    return out


def search(dll, out, root, threshold, run, extra=(), save=False):
    """Each case's difference, and its record's plain difference by the
    case's name in `recorded` (a second dictionary, for the cases that
    have one). Every case is searched on its own: the cases are versions of
    one picture, and together each would be compared with all the others.
    With save each list also goes through a results file, which the search
    tool reads back and compares."""
    def one(name):
        folder = os.path.join(out, run, name)
        user, tsv = os.path.join(folder, "user"), os.path.join(folder, "pairs.tsv")
        os.makedirs(user)
        saved = ["--save-results", os.path.join(folder, "shown.adr")] if save else []
        r = subprocess.run([sys.executable, TOOL, dll, user, os.path.join(root, name), "--algorithm", "4",
                            "--butteraugli-size", "768", "--threshold", str(threshold), "--paths", "--tsv", tsv,
                            *extra, *saved], capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f"{name}: {r.stderr}")
        with open(tsv, encoding="utf-8", newline="") as f:
            return name, next(iter(csv.DictReader(f, delimiter="\t")), None)
    found, recorded = {}, {}
    with ThreadPoolExecutor(SEARCHES) as pool:
        for name, row in pool.map(one, sorted(os.listdir(root))):
            if row:
                found[name] = float(row["difference"])
                if row.get("plain"):
                    recorded[name] = float(row["plain"])
    return found, recorded


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dll_dir")
    ap.add_argument("out")
    ap.add_argument("--threshold", type=float, default=8.0)
    ap.add_argument("--record", action="store_true")
    args = ap.parse_args()
    if os.path.exists(args.out):
        sys.exit("give a folder that doesn't exist yet")
    made = cases()
    root = os.path.join(args.out, "cases")
    for name, (_, first, second) in made.items():
        d = os.path.join(root, name)
        os.makedirs(d)
        first.save(os.path.join(d, "a.png"))
        second.save(os.path.join(d, "b.png"))
    plain, _ = search(args.dll_dir, args.out, root, HIGHEST, "plain")
    shown, recorded = search(args.dll_dir, args.out, root, args.threshold, "shown", save=args.record)
    off = {}
    if args.record:
        off, _ = search(args.dll_dir, args.out, root, args.threshold, "off", ["--no-explain"])

    failures = tested = 0
    for name, (kind, _, _) in made.items():
        score = plain.get(name)
        if score is None:
            print(f"----  {name:30} no pair at the highest threshold: not tested")
            continue
        if not args.threshold < score <= CAP * args.threshold:
            where = "at or under the threshold" if score <= args.threshold else "over the cap"
            print(f"----  {name:30} plain {score:6.2f}, {where}: not tested"
                  + (f" (in the results at {shown[name]:.2f})" if name in shown else ""))
            continue
        alone = next((plain.get(name[:-len(tag)]) for tag in (OF_SHARPENED, OF_BLURRED)
                      if kind == "edit" and name.endswith(tag)), None)
        if alone is not None and alone <= MARGIN * args.threshold:
            print(f"----  {name:30} plain {score:6.2f}, the edit alone scores {alone:.2f}: not tested"
                  + (f" (in the results at {shown[name]:.2f})" if name in shown else ""))
            continue
        tested += 1
        ok = (name in shown) == (kind == "copy")
        result = f"explained to {shown[name]:.2f}" if name in shown else "not in the results"
        if args.record and name in shown:
            if abs(recorded.get(name, -1) - score) > 1e-6:
                ok = False
                result += f", its record's plain score is {recorded.get(name, 'missing')}"
            if name in off:
                ok = False
                result += ", in the results with the explanation off too"
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name:30} plain {score:6.2f}, {result}")
    print(f"{tested} tested;", "all passed" if not failures else f"{failures} FAILED")
    return 1 if failures or not tested else 0


if __name__ == "__main__":
    raise SystemExit(main())
