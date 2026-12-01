"""The made upscale set (T70): from pictures at their true resolution,
copies whose history is known by construction, to build and test a
judgement of one image alone (blown up or not, and from what size).

    py -3 made_upscale_set.py <originals dir> <out dir> [--per N] [--seed S]
        [--workers N] [--ai <AI upscalers' program folder>] [--side PX]

<originals dir> holds manifest.tsv (id, kind, status, width, height,
source, file; rows with status ok or copied are used) and the files it
names. Each original gets --per routes, drawn at random (seeded by the
original's id, so a rerun makes the same set and resumes where it
stopped). A route:

  1. a crop of the original at its own scale, sized so the result comes
     out about --side px on its longer side (the whole picture if smaller);
  2. optionally reduced (x0.75, 0.5, 0.35; box, Lanczos, bicubic, bilinear
     without antialiasing, nearest): a genuine smaller copy;
  3. optionally saved as JPEG between steps (q50-95);
  4. for two routes in three, blown up (x1.25 to 4, round and not;
     nearest, bilinear, bicubic in two strengths, Mitchell, Lanczos, or an
     AI upscaler at 2x/4x with --ai);
  5. optionally: sharpened, resampled once more by 0.8-0.95 or 1.1-1.3,
     cropped to 85-97 %, saved as JPEG at the end (4:2:0 or 4:4:4).

labels.tsv, one line per image: id, original, kind (drawn/photo), route
(the steps as text), upscaled (1 when the picture's detail is spread over
more than 1.05 times as many pixels per side as the last image it was
made from at its own scale), factor (how many times, per side), native (1
for a picture never resampled), source_w/source_h (the detail-bearing
size in this picture's frame: its size over factor), width, height, file.

Needs OpenCV (STUDY_PYLIB) for the non-antialiased bilinear reduction and
the stronger bicubic, and ImageMagick (`magick`) for Mitchell and HEIC.
"""
import argparse
import os
import random
import subprocess
import sys
import tempfile
from multiprocessing import Lock, Pool

from PIL import Image, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import study_metrics  # noqa: E402,F401  (puts STUDY_PYLIB on the path)
import cv2  # noqa: E402
import numpy as np  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
COLS = ["id", "original", "kind", "route", "upscaled", "factor", "native",
        "source_w", "source_h", "width", "height", "file"]
DOWN = ["box", "lanczos", "bicubic", "bilinear-noaa", "nearest"]
UP = ["nearest", "bilinear", "bicubic", "bicubic-cv", "mitchell", "lanczos"]
UP_FACTORS = [1.25, 1.33, 1.5, 1.78, 2, 2, 2.5, 3, 4]
AI = {  # name -> (factors, program subfolder, exe, args)
    "waifu2x-cunet": ((2, 4), "waifu2x-ncnn-vulkan", "waifu2x-ncnn-vulkan_waifu2xEX.exe", ["-n", "0", "-m", "models-cunet"]),
    "waifu2x-cunet-n1": ((2, 4), "waifu2x-ncnn-vulkan", "waifu2x-ncnn-vulkan_waifu2xEX.exe", ["-n", "1", "-m", "models-cunet"]),
    "realesrgan-anime": ((4,), "realesrgan-ncnn-vulkan", "realesrgan-ncnn-vulkan_waifu2xEX.exe", ["-n", "realesrgan-x4plus-anime"]),
    "realesr-animevideov3": ((2, 4), "realesrgan-ncnn-vulkan", "realesrgan-ncnn-vulkan_waifu2xEX.exe", ["-n", "realesr-animevideov3"]),
    "realcugan-se": ((2, 4), "realcugan-ncnn-vulkan", "realcugan-ncnn-vulkan_W2xEX.exe", ["-n", "-1", "-m", "models-se"]),
}


def plan_route(rng, with_ai):
    """The steps of one route, as data; nothing is read yet."""
    r = {"down": None, "jpeg_mid": None, "up": None, "sharpen": None, "again": None,
         "crop": None, "jpeg_end": None}
    if rng.random() < 0.5:
        r["down"] = (rng.choice([0.75, 0.5, 0.5, 0.35]), rng.choice(DOWN))
    if rng.random() < 0.3:
        r["jpeg_mid"] = rng.choice([50, 70, 85, 95])
    if rng.random() < 2 / 3:
        if with_ai and rng.random() < 0.25:
            name = rng.choice(sorted(AI))
            r["up"] = (rng.choice(AI[name][0]), "ai:" + name)
        else:
            r["up"] = (rng.choice(UP_FACTORS), rng.choice(UP))
    if rng.random() < 0.25:
        r["sharpen"] = (rng.choice([0.7, 1.0, 1.5, 2.0]), rng.choice([50, 80, 120, 160]))
    if rng.random() < 0.15:
        r["again"] = (round(rng.choice([rng.uniform(0.8, 0.95), rng.uniform(1.1, 1.3)]), 3), rng.choice(DOWN[:4]))
    if rng.random() < 0.2:
        r["crop"] = round(rng.uniform(0.85, 0.97), 3)
    if rng.random() < 0.5:
        r["jpeg_end"] = (rng.choice([60, 70, 80, 85, 90, 95]), rng.choice([2, 2, 0]))
    return r


def resize(im, size, kernel, tmpdir):
    size = (max(1, round(size[0])), max(1, round(size[1])))
    if kernel == "box":
        return im.resize(size, Image.Resampling.BOX)
    if kernel == "lanczos":
        return im.resize(size, Image.Resampling.LANCZOS)
    if kernel == "bicubic":
        return im.resize(size, Image.Resampling.BICUBIC)
    if kernel == "bilinear":
        return im.resize(size, Image.Resampling.BILINEAR)
    if kernel == "nearest":
        return im.resize(size, Image.Resampling.NEAREST)
    if kernel in ("bilinear-noaa", "bicubic-cv"):
        a = cv2.resize(np.asarray(im), size, interpolation=cv2.INTER_LINEAR if kernel == "bilinear-noaa" else cv2.INTER_CUBIC)
        return Image.fromarray(a)
    if kernel == "mitchell":
        src, dst = os.path.join(tmpdir, "m.png"), os.path.join(tmpdir, "m2.png")
        im.save(src)
        subprocess.run(["magick", src, "-filter", "Mitchell", "-resize", f"{size[0]}x{size[1]}!", dst], check=True)
        return Image.open(dst).convert(im.mode)
    raise ValueError(kernel)


def ai_upscale(im, name, factor, folder, tmpdir):
    _, sub, exe, args = AI[name]
    src, dst = os.path.join(tmpdir, "a.png"), os.path.join(tmpdir, "a2.png")
    im.save(src)
    subprocess.run([os.path.join(folder, sub, exe), "-i", src, "-o", dst, "-s", str(factor), *args],
                   cwd=os.path.join(folder, sub), check=True, capture_output=True)
    return Image.open(dst).convert(im.mode)


def jpeg(im, q, sub, tmpdir):
    p = os.path.join(tmpdir, "j.jpg")
    im.save(p, quality=q, subsampling=sub)
    return Image.open(p).convert(im.mode)


def load(path, tmpdir):
    if path.lower().endswith(".heic"):
        p = os.path.join(tmpdir, "h.png")
        subprocess.run(["magick", path, "-depth", "8", p], check=True)
        path = p
    im = Image.open(path)
    im.load()
    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        white = Image.new("RGBA", im.size, (255, 255, 255, 255))
        return Image.alpha_composite(white, im).convert("RGB")
    return im.convert("RGB")


GPU_LOCK = None


def init(lock):
    global GPU_LOCK
    GPU_LOCK = lock


def make(job):
    """Builds one original's routes; returns their labels lines."""
    orig_id, kind, path, routes, out_dir, ai_folder, side = job
    rows = []
    with tempfile.TemporaryDirectory(dir=out_dir) as tmp:
        try:
            original = load(path, tmp)
        except Exception:
            return rows
        for n, route in routes:
            try:
                row = make_one(n, orig_id, kind, original, route, out_dir, ai_folder, side, tmp)
            except Exception as e:  # one failed route: noted on stderr, the rest go on
                print(f"route {n}: {e}", file=sys.stderr, flush=True)
                row = None
            if row:
                rows.append(row)
    return rows


def make_one(n, orig_id, kind, im, route, out_dir, ai_folder, side, tmp):
    d = route["down"][0] if route["down"] else 1.0
    u = route["up"][0] if route["up"] else 1.0
    g = route["again"][0] if route["again"] else 1.0
    scale = d * u * g
    # The crop at the original's own scale that comes out about `side`.
    cw = min(im.width, max(16, round(side / scale)))
    ch = min(im.height, max(16, round(side / scale)))
    x0, y0 = (im.width - cw) // 2, (im.height - ch) // 2
    im = im.crop((x0, y0, x0 + cw, y0 + ch))
    steps = [f"crop {cw}x{ch}"]
    if route["down"]:
        f, k = route["down"]
        im = resize(im, (im.width * f, im.height * f), k, tmp)
        steps.append(f"down {f} {k}")
    if route["jpeg_mid"]:
        im = jpeg(im, route["jpeg_mid"], 2, tmp)
        steps.append(f"jpeg q{route['jpeg_mid']}")
    detail = im.size  # the last image at its own scale
    if route["up"]:
        f, k = route["up"]
        if k.startswith("ai:"):
            if not ai_folder:
                return None
            with GPU_LOCK:  # one GPU program at a time
                im = ai_upscale(im, k[3:], f, ai_folder, tmp)
        else:
            im = resize(im, (im.width * f, im.height * f), k, tmp)
        steps.append(f"up {f} {k}")
    if route["sharpen"]:
        rad, pct = route["sharpen"]
        im = im.filter(ImageFilter.UnsharpMask(radius=rad, percent=pct, threshold=0))
        steps.append(f"sharpen r{rad} {pct}%")
    if route["again"]:
        f, k = route["again"]
        im = resize(im, (im.width * f, im.height * f), k, tmp)
        steps.append(f"again {f} {k}")
    # Detail per pixel against the last image at its own scale.
    factor = im.width / detail[0]
    if route["crop"]:
        c = route["crop"]
        w2, h2 = round(im.width * c), round(im.height * c)
        x, y = (im.width - w2) // 3, (im.height - h2) // 2
        im = im.crop((x, y, x + w2, y + h2))
        steps.append(f"crop {c}")
    name = f"{n}.png"
    if route["jpeg_end"]:
        q, sub = route["jpeg_end"]
        name = f"{n}.jpg"
        im.save(os.path.join(out_dir, name), quality=q, subsampling=sub)
        steps.append(f"jpeg q{q} {'420' if sub == 2 else '444'}")
    else:
        im.save(os.path.join(out_dir, name), compress_level=6)
    native = int(not route["down"] and not route["up"] and not route["again"])
    up = int(factor > 1.05)
    return [n, orig_id, kind, "; ".join(steps), up, round(factor, 4), native,
            round(im.width / factor), round(im.height / factor), im.width, im.height, name]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("originals")
    ap.add_argument("out")
    ap.add_argument("--per", type=int, default=12)
    ap.add_argument("--seed", default="t70")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--ai")
    ap.add_argument("--side", type=int, default=1024)
    ap.add_argument("--limit", type=int, help="only the first N originals (a trial)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    labels = os.path.join(a.out, "labels.tsv")
    done = set()
    if os.path.exists(labels):
        for line in open(labels, encoding="utf-8"):
            p = line.split("\t")
            if p[0] != "id":
                done.add(int(p[0]))
    else:
        with open(labels, "w", encoding="utf-8") as f:
            f.write("\t".join(COLS) + "\n")
    jobs = []
    for line in open(os.path.join(a.originals, "manifest.tsv"), encoding="utf-8"):
        p = line.rstrip("\n").split("\t")
        if p[0] == "id" or len(p) < 7 or p[2] not in ("ok", "copied") or not p[6]:
            continue
        oid = int(p[0])
        rng = random.Random(f"{a.seed}-{oid}")
        routes = []
        for k in range(a.per):
            n = oid * 100 + k  # stable: the same original and route number, the same id
            route = plan_route(rng, bool(a.ai))
            if n not in done:
                routes.append((n, route))
        if a.limit and len(jobs) >= a.limit:
            break
        if routes:
            jobs.append((oid, p[1], os.path.join(a.originals, p[6]), routes, a.out, a.ai, a.side))
    print(f"{sum(len(j[3]) for j in jobs)} to make from {len(jobs)} originals, {len(done)} made before", flush=True)
    lock = Lock()
    with Pool(a.workers, initializer=init, initargs=(lock,)) as pool, open(labels, "a", encoding="utf-8") as f:
        for i, rows in enumerate(pool.imap_unordered(make, jobs)):
            for row in rows:
                f.write("\t".join(str(v) for v in row) + "\n")
            f.flush()
            if i % 100 == 0:
                print(f"{i}/{len(jobs)} originals", flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
