"""Builds the crop search's test sets under <research>\\set-crops\\, each a
folder with a pairs.tsv that crop_matchers.py, crop_baseline.py and
crop_retrieval.py read.

    py -3 crop_set.py <research folder> [--only PART,...] [--workers N]
                      [--sources N] [--gallery N] [--seed N]

Parts, each skipped when its pairs.tsv exists (delete the folder to rebuild):

  crop-test  the crop test of the aligned search's levels: from every study
             case's original.png (<research>\\set\\<case>\\) and a generated
             picture of shapes, lines and text, crops of 50, 25, 10, 5, 2
             and 1 % of the area at three fixed places, as cut and scaled to
             half (Lanczos), JPEG quality 90.
  study      no pictures, only pairs: each study case's crop-*.png against
             its original.png and five of its copies (STUDY_COPIES).
  made       from --sources pictures per kind of <research>\\originals\\
             (drawn, photo, pixiv-old; MADE_PER_FOLDER per source folder,
             the shorter side MADE_MIN_SIDE or more): a crop per area share
             (AREAS) at the most
             detailed of six random places, its sides' ratio varied by up
             to a third, saved four ways: "cut" (JPEG q90), "half" (Lanczos
             to half, q80), "fit" (Lanczos to a long side of 1,024 px,
             enlarging small crops as a zoomed repost does, q85) and, for
             50, 10 and 2 %, "mirror" (cut, mirrored left-right, q90).
  gallery    working copies (long side 1,536 px at most, area-averaged,
             JPEG q95 4:4:4) of the made set's and the crop test's sources
             and of --gallery distractors from originals\\: every other
             picture of the sources' own folders first (up to
             SAME_FOLDER_MAX each: the same artist), the rest spread over
             the kinds. gallery.tsv lists them.
  negatives  pairs that must not align: the study cases' originals and
             crops against the other cases' originals; made crops against
             another source of their kind; pictures next to each other in
             one source folder of originals\\ whose thumbnails differ
             (series); and gallery pictures given one shared corner logo,
             or one shared line of text across the middle (watermark\\).
  tumblr     no pictures, only pairs: <research>\\real-runs\\tumblr\\
             alignment-test-set.tsv's pairs, where both images are saved.

pairs.tsv: id, group, a, b (paths relative to the research folder; a holds
the picture, b is the crop), kind (crop, real or negative), share (the
crop's share of a's area, %), variant, x0 y0 x1 y1 (the crop's box in a's
pixels), mirror (1 when b is mirrored), note. Pairs chosen by hand (the
user's real cases) are in set-crops\\real-pairs.tsv, same columns, which
this tool never writes.

Every folder made here gets a CACHEDIR.TAG: all of it is rebuilt by this
tool from <research>\\set and <research>\\originals. Needs NumPy, Pillow
and OpenCV (<research>\\pylib\\cv).
"""
import argparse
import csv
import os
import random
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageDraw, ImageFont

Image.MAX_IMAGE_PIXELS = None

COLUMNS = ["id", "group", "a", "b", "kind", "share", "variant", "x0", "y0", "x1", "y1", "mirror", "note"]
AREAS = [50, 25, 10, 5, 2, 1]
TEST_PLACES = [(0.5, 0.5), (0.3, 0.35), (0.7, 0.65)]
STUDY_COPIES = ["jpeg-q30.jpg", "webp-q50.webp", "scale-50-jpeg-q60.jpg", "scale-25-jpeg-q45.jpg", "blur.png"]
MADE_KINDS = ["drawn", "photo", "pixiv-old"]
MIRROR_AREAS = [50, 10, 2]
MADE_MIN_SIDE = {"drawn": 1200, "photo": 1200, "pixiv-old": 900}
MADE_PER_FOLDER = {"drawn": 1, "photo": 2, "pixiv-old": 1}
GALLERY_SIDE = 1536
SAME_FOLDER_MAX = 40
GALLERY_SHARES = {"drawn": 0.3, "photo": 0.2, "pixiv-old": 0.35, "small": 0.15}
TAG = "Signature: 8a477f597d28d172789f06886806bc55\n# Rebuilt by the fork's plan/tools/crop_set.py ({part})\n"


def tag(folder, part):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "CACHEDIR.TAG"), "w", encoding="ascii", newline="\n") as f:
        f.write(TAG.format(part=part))


def write_pairs(folder, rows):
    with open(os.path.join(folder, "pairs.tsv"), "w", encoding="utf-8", newline="\n") as f:
        w = csv.DictWriter(f, COLUMNS, delimiter="\t", lineterminator="\n", restval="")
        w.writeheader()
        w.writerows(rows)


def read_pairs(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def rel(research, path):
    return os.path.relpath(path, research).replace("\\", "/")


def manifest(research):
    """originals\\manifest.tsv's usable rows: a file PIL opens, its size known."""
    rows = []
    with open(os.path.join(research, "originals", "manifest.tsv"), encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if not r["file"] or not r["width"] or not r["file"].lower().endswith((".png", ".jpg", ".jpeg")):
                continue
            if not (r["status"] in ("ok", "copied") or r["status"].startswith("nn")):
                continue
            r["w"], r["h"] = int(r["width"]), int(r["height"])
            r["folder"] = os.path.dirname(r["source"])
            rows.append(r)
    return rows


def generated():
    """A busy made-up picture: shapes, lines and text, no one's artwork."""
    rnd = random.Random(7)
    im = Image.new("RGB", (2400, 1600), (235, 230, 220))
    d = ImageDraw.Draw(im)
    for _ in range(260):
        x, y = rnd.randrange(2400), rnd.randrange(1600)
        r = rnd.randrange(10, 140)
        c = tuple(rnd.randrange(256) for _ in range(3))
        kind = rnd.randrange(3)
        if kind == 0:
            d.ellipse((x - r, y - r, x + r, y + r), fill=c, outline=(0, 0, 0), width=3)
        elif kind == 1:
            d.rectangle((x, y, x + r * 2, y + r), fill=c, outline=(20, 20, 20), width=2)
        else:
            pts = [(x + rnd.randrange(-r, r), y + rnd.randrange(-r, r)) for _ in range(5)]
            d.polygon(pts, fill=c, outline=(0, 0, 0))
    for _ in range(80):
        d.line([(rnd.randrange(2400), rnd.randrange(1600)) for _ in range(2)], fill=(30, 30, 30), width=rnd.randrange(1, 5))
    font = ImageFont.truetype("arial.ttf", 48)
    for i in range(30):
        d.text((rnd.randrange(2200), rnd.randrange(1550)), f"Sample {i:02}", fill=(10, 10, 10), font=font)
    return im


def study_cases(research):
    root = os.path.join(research, "set")
    return [c for c in sorted(os.listdir(root))
            if os.path.exists(os.path.join(root, c, "manifest.tsv")) and os.path.exists(os.path.join(root, c, "original.png"))]


def build_crop_test(research, out):
    tag(out, "crop-test")
    os.makedirs(os.path.join(out, "sources"), exist_ok=True)
    os.makedirs(os.path.join(out, "crops"), exist_ok=True)
    sources = {}
    for case in study_cases(research):
        sources[case] = os.path.join(out, "sources", case + ".png")
        shutil.copy2(os.path.join(research, "set", case, "original.png"), sources[case])
    sources["generated"] = os.path.join(out, "sources", "generated.png")
    generated().save(sources["generated"])
    rows = []
    for name, src in sources.items():
        im = Image.open(src).convert("RGB")
        w, h = im.size
        for area in AREAS:
            for k, (px, py) in enumerate(TEST_PLACES):
                f = (area / 100) ** 0.5
                cw, ch = max(16, int(w * f)), max(16, int(h * f))
                x0 = min(max(0, int(w * px) - cw // 2), w - cw)
                y0 = min(max(0, int(h * py) - ch // 2), h - ch)
                crop = im.crop((x0, y0, x0 + cw, y0 + ch))
                half = crop.resize((max(8, cw // 2), max(8, ch // 2)), Image.LANCZOS)
                for variant, c in (("cut", crop), ("half", half)):
                    path = os.path.join(out, "crops", f"{name}-{area}-{k}-{variant}.jpg")
                    c.save(path, quality=90)
                    rows.append(dict(id=f"test-{name}-{area}-{k}-{variant}", group="crop-test", a=rel(research, src),
                                     b=rel(research, path), kind="crop", share=area, variant=variant,
                                     x0=x0, y0=y0, x1=x0 + cw, y1=y0 + ch, mirror=0))
    write_pairs(out, rows)
    print("crop-test:", len(rows), "pairs")


def study_box(name, w, h):
    """The box study_set.py cut a crop-* file at, in the original's pixels."""
    stem = os.path.splitext(name)[0]
    if stem == "crop-square":
        side = min(w, h)
        left, top = (w - side) // 2, (h - side) // 2
        return left, top, left + side, top + side
    if stem == "crop-right-10":
        return 0, 0, round(w * 0.9), h
    c = int(stem.split("-")[1]) / 100
    return round(w * c), round(h * c), round(w * (1 - c)), round(h * (1 - c))


def build_study(research, out):
    tag(out, "study")
    rows = []
    for case in study_cases(research):
        folder = os.path.join(research, "set", case)
        w, h = Image.open(os.path.join(folder, "original.png")).size
        crops = sorted(f for f in os.listdir(folder) if f.startswith("crop-"))
        for target in ["original.png"] + [c for c in STUDY_COPIES if os.path.exists(os.path.join(folder, c))]:
            tw, th = Image.open(os.path.join(folder, target)).size
            for crop in crops:
                x0, y0, x1, y1 = study_box(crop, w, h)
                sx, sy = tw / w, th / h
                rows.append(dict(id=f"study-{case}-{os.path.splitext(target)[0]}-{os.path.splitext(crop)[0]}",
                                 group="study", a=rel(research, os.path.join(folder, target)),
                                 b=rel(research, os.path.join(folder, crop)), kind="crop",
                                 share=round(100 * (x1 - x0) * (y1 - y0) / (w * h), 2), variant=os.path.splitext(target)[0],
                                 x0=round(x0 * sx, 2), y0=round(y0 * sy, 2), x1=round(x1 * sx, 2), y1=round(y1 * sy, 2), mirror=0))
    write_pairs(out, rows)
    print("study:", len(rows), "pairs")


def detail(gray, box):
    x0, y0, x1, y1 = box
    part = gray[y0:y1, x0:x1].astype(np.float32)
    return float(np.abs(np.diff(part, axis=0)).mean() + np.abs(np.diff(part, axis=1)).mean())


def made_sources(rows, count, seed):
    """`count` pictures per kind, by a seeded shuffle."""
    rnd = random.Random(seed)
    chosen = []
    for kind in MADE_KINDS:
        pool = [r for r in rows
                if r["kind"] == kind and min(r["w"], r["h"]) >= MADE_MIN_SIDE[kind] and r["status"] in ("ok", "copied")]
        rnd.shuffle(pool)
        seen, taken = {}, 0
        for r in pool:
            if seen.get(r["folder"], 0) < MADE_PER_FOLDER[kind] and taken < count:
                seen[r["folder"]] = seen.get(r["folder"], 0) + 1
                taken += 1
                chosen.append(r)
    return chosen


def build_made(research, out, count, seed):
    tag(out, "made")
    os.makedirs(os.path.join(out, "sources"), exist_ok=True)
    os.makedirs(os.path.join(out, "crops"), exist_ok=True)
    rnd = random.Random(seed + 1)
    rows = []
    for r in made_sources(manifest(research), count, seed):
        src = os.path.join(out, "sources", r["file"])
        shutil.copy2(os.path.join(research, "originals", r["file"]), src)
        im = Image.open(src).convert("RGB")
        w, h = im.size
        gray = np.asarray(im.convert("L"))
        for area in AREAS:
            ratio = rnd.uniform(0.75, 1.333)
            cw = min(w, max(16, round(w * (area / 100 * ratio) ** 0.5)))
            ch = min(h, max(16, round(h * (area / 100 / ratio) ** 0.5)))
            places = [(rnd.randint(0, w - cw), rnd.randint(0, h - ch)) for _ in range(6)]
            x0, y0 = max(places, key=lambda p: detail(gray, (p[0], p[1], p[0] + cw, p[1] + ch)))
            crop = im.crop((x0, y0, x0 + cw, y0 + ch))
            scale = 1024 / max(cw, ch)
            forms = [("cut", crop, 90, 0),
                     ("half", crop.resize((max(8, cw // 2), max(8, ch // 2)), Image.LANCZOS), 80, 0),
                     ("fit", crop.resize((max(8, round(cw * scale)), max(8, round(ch * scale))), Image.LANCZOS), 85, 0)]
            if area in MIRROR_AREAS:
                forms.append(("mirror", crop.transpose(Image.FLIP_LEFT_RIGHT), 90, 1))
            for variant, c, quality, mirror in forms:
                path = os.path.join(out, "crops", f"{r['id']}-{area}-{variant}.jpg")
                c.save(path, quality=quality)
                rows.append(dict(id=f"made-{r['id']}-{area}-{variant}", group="made", a=rel(research, src), b=rel(research, path),
                                 kind="crop", share=round(100 * cw * ch / (w * h), 2), variant=variant,
                                 x0=x0, y0=y0, x1=x0 + cw, y1=y0 + ch, mirror=mirror, note=r["kind"]))
    write_pairs(out, rows)
    print("made:", len(rows), "pairs")


def working_copy(job):
    """Writes the copy; False for a picture that doesn't decode whole."""
    src, dst = job
    if os.path.exists(dst):
        return True
    import cv2
    try:
        im = np.asarray(Image.open(src).convert("RGB"))
    except OSError:
        return False
    h, w = im.shape[:2]
    f = GALLERY_SIDE / max(w, h)
    if f < 1:
        im = cv2.resize(im, (max(1, round(w * f)), max(1, round(h * f))), interpolation=cv2.INTER_AREA)
    Image.fromarray(im).save(dst, quality=95, subsampling=0)
    return True


def build_gallery(research, out, count, seed, workers):
    sys.path.insert(0, os.path.join(research, "pylib", "cv"))
    tag(out, "gallery")
    os.makedirs(os.path.join(out, "images"), exist_ok=True)
    rows = manifest(research)
    by_file = {r["file"]: r for r in rows}
    made = read_pairs(os.path.join(research, "set-crops", "made", "pairs.tsv"))
    test = read_pairs(os.path.join(research, "set-crops", "crop-test", "pairs.tsv"))
    entries, jobs, taken = [], [], set()

    def add(name, role, kind, folder, src):
        dst = os.path.join(out, "images", name + ".jpg")
        entries.append(dict(name=name, role=role, kind=kind, folder=folder, file=rel(research, dst), source=rel(research, src)))
        jobs.append((src, dst))

    folders = {}
    for a in sorted({p["a"] for p in made}):
        r = by_file[os.path.basename(a)]
        taken.add(r["file"])
        folders.setdefault(r["folder"], len(folders))
        add("o" + r["id"], "source", r["kind"], folders[r["folder"]], os.path.join(research, a))
    for a in sorted({p["a"] for p in test}):
        add("t-" + os.path.splitext(os.path.basename(a))[0], "source", "crop-test", "", os.path.join(research, a))
    rnd = random.Random(seed + 2)
    for folder, number in list(folders.items()):
        same = [r for r in rows if r["folder"] == folder and r["file"] not in taken]
        rnd.shuffle(same)
        for r in same[:SAME_FOLDER_MAX]:
            taken.add(r["file"])
            add("o" + r["id"], "same-folder", r["kind"], number, os.path.join(research, "originals", r["file"]))
    left = count - sum(1 for e in entries if e["role"] != "source")
    for kind, share in GALLERY_SHARES.items():
        pool = [r for r in rows if r["kind"] == kind and r["file"] not in taken]
        rnd.shuffle(pool)
        for r in pool[:round(left * share)]:
            taken.add(r["file"])
            folders.setdefault(r["folder"], len(folders))
            add("o" + r["id"], "distractor", r["kind"], folders[r["folder"]], os.path.join(research, "originals", r["file"]))
    with ThreadPoolExecutor(workers) as pool:
        made_ok = []
        for i, ok in enumerate(pool.map(working_copy, jobs)):
            made_ok.append(ok)
            if i % 200 == 0:
                print("gallery copy", i, "of", len(jobs), flush=True)
    entries = [e for e, ok in zip(entries, made_ok) if ok]
    with open(os.path.join(out, "gallery.tsv"), "w", encoding="utf-8", newline="\n") as f:
        w = csv.DictWriter(f, ["name", "role", "kind", "folder", "file", "source"], delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(entries)
    print("gallery:", len(entries), "pictures")


def thumb(path):
    g = np.asarray(Image.open(path).convert("L").resize((32, 32), Image.BILINEAR), dtype=np.float32).ravel()
    g -= g.mean()
    return g / (np.linalg.norm(g) + 1e-6)


def watermarked(im, how):
    """`im` with the shared overlay: a corner logo, or text across the middle."""
    im = im.convert("RGBA")
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if how == "logo":
        font = ImageFont.truetype("arialbd.ttf", 30)
        x, y = im.width - 300, im.height - 70
        d.rounded_rectangle((x, y, x + 280, y + 50), 8, fill=(255, 255, 255, 215))
        d.rectangle((x + 250, y + 6, x + 272, y + 44), fill=(235, 100, 20, 255))
        d.text((x + 12, y + 8), "PICTURE-SITE.NET", fill=(40, 40, 40, 255), font=font)
    else:
        font = ImageFont.truetype("arialbd.ttf", 110)
        d.text((im.width // 2, im.height // 2), "SAMPLE PREVIEW", fill=(255, 255, 255, 110), font=font, anchor="mm",
               stroke_width=2, stroke_fill=(0, 0, 0, 90))
    return Image.alpha_composite(im, layer).convert("RGB")


def build_negatives(research, out, seed):
    tag(out, "negatives")
    os.makedirs(os.path.join(out, "watermark"), exist_ok=True)
    rows = []

    def add(group, a, b, note=""):
        rows.append(dict(id=f"{group}-{sum(1 for r in rows if r['group'] == group):03}", group=group, a=a, b=b,
                         kind="negative", mirror=0, note=note))

    cases = study_cases(research)
    for i, c in enumerate(cases):
        for o in cases[i + 1:]:
            add("neg-study", f"set/{c}/original.png", f"set/{o}/original.png")
        for o in cases:
            if o != c:
                for crop in sorted(f for f in os.listdir(os.path.join(research, "set", c)) if f.startswith("crop-")):
                    add("neg-study", f"set/{o}/original.png", f"set/{c}/{crop}")
    made = read_pairs(os.path.join(research, "set-crops", "made", "pairs.tsv"))
    by_kind = {}
    for p in made:
        if p["a"] not in by_kind.setdefault(p["note"], []):
            by_kind[p["note"]].append(p["a"])
    for p in made:
        if p["variant"] == "cut" and p["id"].split("-")[2] in ("50", "10", "2"):
            sources = by_kind[p["note"]]
            add("neg-made", sources[(sources.index(p["a"]) + 1) % len(sources)], p["b"], p["note"])
    with open(os.path.join(research, "set-crops", "gallery", "gallery.tsv"), encoding="utf-8", newline="") as f:
        gallery = [g for g in csv.DictReader(f, delimiter="\t") if g["role"] != "source" and g["kind"] in ("drawn", "pixiv-old")]
    # Neighbours in one source folder, by their number in originals\: pages
    # and sketches of a series lie next to each other there.
    gallery.sort(key=lambda g: (g["folder"], int(g["name"][1:])))
    series = []
    for g, n in zip(gallery, gallery[1:]):
        if g["folder"] == n["folder"] and int(n["name"][1:]) - int(g["name"][1:]) <= 3:
            if abs(float(thumb(os.path.join(research, g["file"])) @ thumb(os.path.join(research, n["file"])))) < 0.3:
                series.append((g, n))
    random.Random(seed + 3).shuffle(series)
    used = set()
    for g, n in series:
        if g["name"] not in used and n["name"] not in used and len(used) < 160:
            used.update((g["name"], n["name"]))
            add("neg-series", g["file"], n["file"], g["kind"])
    rnd = random.Random(seed + 4)
    pool = [g for g in gallery if g["role"] == "distractor"]
    rnd.shuffle(pool)
    picks, folders = [], set()
    for g in pool:
        if g["folder"] not in folders and len(picks) < 24:
            w, h = Image.open(os.path.join(research, g["file"])).size
            if min(w, h) >= 700:
                folders.add(g["folder"])
                picks.append(g)
    for how, part in (("logo", picks[:12]), ("text", picks[12:])):
        files = []
        for g in part:
            im = Image.open(os.path.join(research, g["file"]))
            im.thumbnail((1280, 1280), Image.LANCZOS)
            path = os.path.join(out, "watermark", f"{how}-{g['name']}.jpg")
            watermarked(im, how).save(path, quality=88)
            files.append(rel(research, path))
        for i, a in enumerate(files):
            for b in files[i + 1:]:
                add("neg-" + how, a, b)
    write_pairs(out, rows)
    print("negatives:", len(rows), "pairs")


def build_tumblr(research, out):
    tag(out, "tumblr")
    run = os.path.join(research, "real-runs", "tumblr")
    rows = []
    with open(os.path.join(run, "alignment-test-set.tsv"), encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            folder = os.path.join(run, "pairs", r["n"])
            files = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
            a = [x for x in files if x.startswith(r["n"] + "a.")]
            b = [x for x in files if x.startswith(r["n"] + "b.")]
            if a and b:
                rows.append(dict(id="tumblr-" + r["n"], group="tumblr", a=rel(research, os.path.join(folder, a[0])),
                                 b=rel(research, os.path.join(folder, b[0])), kind="real", mirror=0))
    write_pairs(out, rows)
    print("tumblr:", len(rows), "pairs")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("research")
    ap.add_argument("--only")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--sources", type=int, default=10)
    ap.add_argument("--gallery", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=20261213)
    a = ap.parse_args()
    research = os.path.abspath(a.research)
    root = os.path.join(research, "set-crops")
    os.makedirs(root, exist_ok=True)
    parts = {
        "crop-test": lambda out: build_crop_test(research, out),
        "study": lambda out: build_study(research, out),
        "made": lambda out: build_made(research, out, a.sources, a.seed),
        "gallery": lambda out: build_gallery(research, out, a.gallery, a.seed, a.workers),
        "negatives": lambda out: build_negatives(research, out, a.seed),
        "tumblr": lambda out: build_tumblr(research, out),
    }
    for part, build in parts.items():
        if a.only and part not in a.only.split(","):
            continue
        out = os.path.join(root, part)
        done = os.path.join(out, "gallery.tsv" if part == "gallery" else "pairs.tsv")
        if os.path.exists(done):
            print(part + ": exists, skipped")
            continue
        build(out)


if __name__ == "__main__":
    main()
