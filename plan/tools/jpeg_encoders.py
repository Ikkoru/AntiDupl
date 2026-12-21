"""The crops qs_gain.py measured, saved again as other programs and other
chroma layouts write a JPEG, so that what was fitted on libjpeg-turbo's
4:2:0 and 4:4:0-free files can be tested on the rest.

    py -3 jpeg_encoders.py make <set root> <work> --crops <features.tsv>... --cases <cases.tsv>...
        [--per-crop 7] [--tables jpeg_tables.tsv] [--tables-from N] [--image ad-jpeg-encoders] [--ffmpeg ffmpeg]
        [--only <regex>]

--crops: tables with the columns case and scale (restorable.py's feature
tables): the crops to make, each as qs_gain.py cuts it. --cases: lines of
case and the picture's path below the set root.

Per crop, --per-crop files drawn from these kinds, a quality drawn for
each (the seed is the crop's name, so a second run makes the same):

    422turbo          libjpeg-turbo, 4:2:2 (Pillow)
    440turbo 411turbo libjpeg-turbo's cjpeg, 4:4:0 and 4:1:1
    420moz 444moz     mozjpeg's cjpeg as it comes: its own tables, trellis
                      quantisation, progressive
    420li 444li       jpegli's cjpegli: adaptive quantisation, its tables
    420ff 444ff       ffmpeg's mjpeg encoder, -q:v as the setting
    444gz             guetzli, on crops up to 256 px (minutes a megapixel)
    <layout>tabNN     libjpeg-turbo with the NNth table pair of
                      jpeg_tables.tsv, tables real programs wrote, in a
                      layout that pair was found with

--tables-from N makes only the last kind, --per-crop files a crop, from
the list's rows N and later: the pairs added to the list after a set was
made, which leaves that set's own draws as they were.

A file is <case>-<scale>-<kind>-q<setting>.jpg, with its decoding beside
it as a PNG, the names qs_gain.py --methods and restorable.py read. The
encoders that are not on this machine run in a container
(jpeg_encoders/Dockerfile builds its image; Docker must be running).
"""
import argparse
import csv
import os
import random
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qs_gain  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
QUALITIES = list(qs_gain.QUALITIES)
FF_SETTINGS = (2, 3, 4, 5, 6, 8, 10, 13, 17, 22, 28)
GZ_SETTINGS = (84, 86, 88, 90, 92, 95)
GZ_SIDE = 256
# The rows of the table list the main draw takes its pairs from. Rows
# appended to the list go through --tables-from: with them in the main
# draw, a set made before they were added could not be made again.
MAIN_TABLES = 57


def tables_of(path):
    """jpeg_tables.tsv's pairs: (layouts, luma, chroma), the steps in
    natural order as Pillow's qtables takes them."""
    with open(path, encoding="utf-8") as f:
        return [(r["layouts"].split(","), [int(v) for v in r["luma"].split()], [int(v) for v in r["chroma"].split()])
                for r in csv.DictReader(f, delimiter="\t")]


def with_table(rng, tables, n):
    layouts = [{"22": "420", "11": "444"}[x] for x in tables[n][0] if x in ("22", "11")] or ["444"]
    return f"{rng.choice(layouts)}tab{n:02}", 0


def drawn(case, scale, side, tables, count, first=None):
    """The kinds and settings of one crop. first: only table pairs, from
    that row of the list on."""
    if first is not None:
        rng = random.Random(f"{case}-{scale}-tables-{first}")
        return [with_table(rng, tables, n) for n in rng.sample(range(first, len(tables)), count)]
    rng = random.Random(f"{case}-{scale}")
    q = lambda: rng.choice(QUALITIES)
    kinds = [("422turbo", q()), (rng.choice(("440turbo", "411turbo")), q()), (rng.choice(("420moz", "444moz")), q()),
             (rng.choice(("420li", "444li")), q()), (rng.choice(("420ff", "444ff")), rng.choice(FF_SETTINGS))]
    for n in rng.sample(range(MAIN_TABLES), 2):
        kinds.append(with_table(rng, tables, n))
    if side <= GZ_SIDE and rng.random() < 0.5:
        kinds[-1] = ("444gz", rng.choice(GZ_SETTINGS))
    rng.shuffle(kinds)
    return kinds[:count]


def make(a):
    os.makedirs(a.work, exist_ok=True)
    paths = {}
    for cases in a.cases:
        with open(cases, encoding="utf-8") as f:
            paths.update(line.rstrip("\n").split("\t")[:2] for line in f if line.strip())
    crops = set()
    for table in a.crops:
        with open(table, encoding="utf-8") as f:
            crops |= {(r["case"], int(r["scale"])) for r in csv.DictReader(f, delimiter="\t")}
    crops = sorted(c for c in crops if not a.only or re.match(a.only, c[0]))
    missing = sorted({c for c, _ in crops} - set(paths))
    if missing:
        raise SystemExit(f"{len(missing)} cases have no path, the first: {missing[0]}")
    tables = tables_of(a.tables)
    container, local = [], []
    for case in sorted({c for c, _ in crops}):
        orig = Image.open(os.path.join(a.set, paths[case])).convert("RGB")
        for scale in [s for c, s in crops if c == case]:
            ref = os.path.join(a.work, f"{case}-{scale}.png")
            im = qs_gain.crop_of(orig, scale)
            if not os.path.exists(ref):
                im.save(ref)
            for kind, setting in drawn(case, scale, im.width, tables, a.per_crop, a.tables_from):
                stem = f"{case}-{scale}-{kind}-q{setting}"
                out = os.path.join(a.work, stem + ".jpg")
                if os.path.exists(out):
                    continue
                layout, enc = kind[:3], kind[3:]
                if enc == "turbo" and layout == "422":
                    im.save(out, quality=setting, subsampling=1)
                elif enc.startswith("tab"):
                    _, luma, chroma = tables[int(enc[3:])]
                    im.save(out, qtables=[luma, chroma], subsampling={"444": 0, "420": 2}[layout])
                elif enc == "ff":
                    local.append([a.ffmpeg, "-nostdin", "-loglevel", "error", "-y", "-i", ref, "-c:v", "mjpeg", "-q:v", str(setting),
                                  "-pix_fmt", "yuvj420p" if layout == "420" else "yuvj444p", "-frames:v", "1", out])
                else:
                    ppm, src, dst = f"/tmp/{stem}.ppm", f"/w/{case}-{scale}.png", f"/w/{stem}.jpg"
                    sample = {"420": "2x2", "444": "1x1", "440": "1x2", "411": "4x1"}[layout]
                    command = {"turbo": f"cjpeg -baseline -quality {setting} -sample {sample} -outfile {dst} {ppm}",
                               "moz": f"/opt/mozjpeg/bin/cjpeg -quality {setting} -sample {sample} -outfile {dst} {ppm}",
                               "li": f"/opt/jpegli/cjpegli {ppm} {dst} -q {setting} --chroma_subsampling={layout}",
                               "gz": f"guetzli --quality {setting} {src} {dst}"}[enc]
                    container.append(f"pngtopnm {src} > {ppm} && {command} >/dev/null 2>&1; rm -f {ppm}")
    print(len(crops), "crops;", len(local), "files for ffmpeg,", len(container), "for the container", flush=True)
    with ThreadPoolExecutor(a.workers) as pool:
        list(pool.map(lambda c: subprocess.run(c, capture_output=True), local))
    if container:
        with open(os.path.join(a.work, "jobs.txt"), "w", encoding="ascii", newline="\n") as f:
            f.write("\n".join(container) + "\n")
        env = dict(os.environ, MSYS_NO_PATHCONV="1")
        subprocess.run(["docker", "run", "--rm", f"--cpus={a.workers}", "-v", f"{os.path.abspath(a.work)}:/w", a.image, "sh", "-c",
                        f"xargs -P {a.workers} -I CMD sh -c CMD < /w/jobs.txt"], env=env, check=False)
        os.remove(os.path.join(a.work, "jobs.txt"))
    made = failed = 0
    for name in sorted(os.listdir(a.work)):
        if not name.endswith(".jpg"):
            continue
        path = os.path.join(a.work, name)
        if os.path.getsize(path) == 0:
            os.remove(path)
            failed += 1
            continue
        if not os.path.exists(path[:-4] + ".png"):
            Image.open(path).convert("RGB").save(path[:-4] + ".png")
        made += 1
    print(made, "JPEGs in", a.work, "with their decodings;", failed, "empty ones removed")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=("make",))
    ap.add_argument("set")
    ap.add_argument("work")
    ap.add_argument("--crops", action="append", required=True)
    ap.add_argument("--cases", action="append", required=True)
    ap.add_argument("--per-crop", type=int, default=7)
    ap.add_argument("--tables", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "jpeg_tables.tsv"))
    ap.add_argument("--tables-from", type=int)
    ap.add_argument("--image", default="ad-jpeg-encoders")
    ap.add_argument("--ffmpeg", default="ffmpeg")
    ap.add_argument("--only")
    ap.add_argument("--workers", type=int, default=8)
    make(ap.parse_args())


if __name__ == "__main__":
    main()
