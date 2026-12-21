"""How much jpegQS restores (T40), over JPEG quality, picture size and
chroma subsampling. Per original (each case folder's original.png in the
study set), reduced by area to 100/50/25/12 % of its size, a central crop
of at most 1024 px of that reduction, saved as JPEG by libjpeg-turbo
(Pillow) at qualities 20-95 and both subsamplings; then SSIMULACRA2 and
Butteraugli's 3-norm against the crop before JPEG, for the JPEG and for
jpegQS at -q 3 and -q 6 (3 iterations). Appends to a TSV and skips rows
it already has.

    py -3 qs_gain.py <set> <work folder> <out.tsv> --jpegqs <jpegqs64.exe>
        --libjxl <folder with ssimulacra2.exe, butteraugli_main.exe>
    py -3 qs_gain.py --summary <out.tsv> [--level 3]
    py -3 qs_gain.py --axes <work folder> [--level 3] [--jpeg2png <jpeg2png.exe>]
    py -3 qs_gain.py <set> <work folder> --make [--cases <tsv>] [--min-side 128]
    py -3 qs_gain.py --methods <work folder> <out.tsv> --method NAME=FOLDER [--method ...] [--partial]
        --libjxl <folder> [--workers 8] [--qualities 30,50,70] [--subs 420] [--only-s2]
    py -3 qs_gain.py --summary-methods <out.tsv> [--only <regex>] [--subs 444]

--summary prints the median gain per quality and size, and the effective
quality: the plain-JPEG quality whose SSIMULACRA2 the jpegQS result
reaches, read off the same crop's curve over quality (100 when it passes
the curve's top). --level picks which jpegQS -q the two read (3 or 6,
the levels measured; 6 by default).

--axes measures a restoration on two axes the user sees separately
(plan 08), on the work folder's files: fine detail (the Laplacian's error
on the original's strongest Laplacian pixels, the top 5 %, over the
original's own there) and blocks (how much more the picture jumps across
the 8 px block edges than inside the blocks, beyond the original's own),
and places jpegQS's result, and with --jpeg2png jpeg2png's (written
beside them as -j2p.png), on each axis's plain-JPEG curve.

--make only writes the work folder's files: each crop before JPEG as a
PNG, its JPEGs and their decoded pictures; files that are there stay, so
a second run adds what is missing. In 4:4:4 it also saves q5-15 and
q96-100, which only lengthen the curve restorable.py places a result on.
--cases names other pictures
than the study's: a table of a name and a path (relative to <set>) a
line. An original that is a JPEG itself is left out at 100 %, where its
own blocks would count as picture, and a size whose crop would be under
--min-side is left out for every picture.

--methods measures any restorer on those files: each --method names a
folder that holds the restored picture of every JPEG of the work folder
under the JPEG's name as a PNG (restore_folder.py writes them so). Per
file and method, against the crop before JPEG: SSIMULACRA2, Butteraugli's
3-norm, the two axes, and detail_kept.py's faint band (kept, added,
legible); the plain decoding is the method "jpeg". One row per file and
method, appended; rows already there are skipped. --qualities and --subs
(420, 444) ask the named methods for those files only (the plain decoding
is measured at every quality, for the curves). --only-s2 measures
SSIMULACRA2 alone and writes nan for the rest. --partial measures the
pictures a method's folder holds and says how many it lacks, for a
restorer still running.

--summary-methods places each restored file on its own crop's plain-JPEG
curves (over quality, same size and subsampling) and prints, per method
and size, the median plain quality its result equals: by SSIMULACRA2, on
fine detail, on blocks, and on legible faint detail; >95 where it passes
the curve's best (the curves end at q95), 20 where it is under its worst.
Under each reading, over every size: the gain as a share of the way from
the file's quality to 100, (equal quality - q) / (100 - q), the figure
that predicts a restored file's worth from its quality alone; a file past
the curve's best counts as 100 there, so 1.00 means over half are past it.
Then how often it is worse than the plain decoding. --only takes the cases
whose name the expression matches from its start, --subs one subsampling.
A crop without faint detail has no faint reading and is left out of that
one.
"""
import argparse
import csv
import os
import re
import statistics
import subprocess

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
SCALES = (100, 50, 25, 12)
QUALITIES = range(20, 100, 5)
# Plain 4:4:4 saves that only lengthen the curve a result is placed on
# (place_up's ends): without them every result better than a plain q95
# reads 100, and every one worse than a plain q20 reads 20. No restorer
# is asked for them.
CURVE_ENDS = (5, 10, 15, 96, 97, 98, 99, 100)


def study_cases(set_dir):
    """The set's illustration cases: the folders with a manifest and an
    original (the photo and hand-added folders have neither)."""
    return sorted(d for d in os.listdir(set_dir)
                  if os.path.isfile(os.path.join(set_dir, d, "manifest.tsv"))
                  and os.path.isfile(os.path.join(set_dir, d, "original.png")))


COLS = ["case", "scale", "sub", "quality", "pixels", "bytes", "s2_jpeg", "s2_qs3", "s2_qs6", "ba_jpeg", "ba_qs3", "ba_qs6"]


def metrics(libjxl, ref, path):
    s2 = subprocess.run([os.path.join(libjxl, "ssimulacra2.exe"), ref, path], capture_output=True, text=True)
    ba = subprocess.run([os.path.join(libjxl, "butteraugli_main.exe"), ref, path, "--pnorm", "3"],
                        capture_output=True, text=True)
    m = re.search(r"3-norm:\s*([0-9.]+)", ba.stdout + ba.stderr)
    return float(s2.stdout.split()[-1]), float(m.group(1)) if m else float("nan")


def crop_of(orig, scale):
    """The part of a picture that is measured at a scale in percent: the
    picture reduced, then its centre, at most 1024 px a side, in whole
    16 px blocks."""
    im = orig if scale == 100 else orig.resize((orig.width * scale // 100, orig.height * scale // 100),
                                               Image.Resampling.BOX)
    side = min(1024, im.width, im.height) // 16 * 16
    x0, y0 = (im.width - side) // 2 // 16 * 16, (im.height - side) // 2 // 16 * 16
    return im.crop((x0, y0, x0 + side, y0 + side))


def make(a):
    """The work folder's files without any measuring."""
    os.makedirs(a.work, exist_ok=True)
    count = 0
    if a.cases:
        with open(a.cases, encoding="utf-8") as f:
            cases = [line.rstrip("\n").split("\t") for line in f if line.strip()]
    else:
        cases = [(case, os.path.join(case, "original.png")) for case in study_cases(a.set)]
    for case, path in cases:
        orig = Image.open(os.path.join(a.set, path)).convert("RGB")
        for scale in SCALES:
            if scale == 100 and path.lower().endswith((".jpg", ".jpeg")):
                continue
            im = crop_of(orig, scale)
            if im.width < a.min_side:
                continue
            if not os.path.exists(os.path.join(a.work, f"{case}-{scale}.png")):
                im.save(os.path.join(a.work, f"{case}-{scale}.png"))
            for sub, subname in ((2, "420"), (0, "444")):
                for q in list(QUALITIES) + (list(CURVE_ENDS) if subname == "444" else []):
                    stem = os.path.join(a.work, f"{case}-{scale}-{subname}-q{q}")
                    if os.path.exists(stem + ".png"):
                        continue
                    im.save(stem + ".jpg", quality=q, subsampling=sub)
                    Image.open(stem + ".jpg").convert("RGB").save(stem + ".png")
                    count += 1
    print(count, "JPEGs added to", a.work)


# <case>-<scale>-<chroma layout and, for a file jpeg_encoders.py made, the
# encoder>-q<setting>.jpg
METHOD_NAME = r"(.+)-(\d+)-(\d{3}[a-z0-9]*)-q(\d+)\.jpg"
METHOD_COLS = ["case", "scale", "sub", "quality", "method", "s2", "ba", "detail", "blocks", "faint_kept", "faint_added", "faint_legible"]


def measure_methods(a):
    from concurrent.futures import ThreadPoolExecutor
    import detail_kept
    methods = {"jpeg": a.methods}
    for m in a.method:
        name, folder = m.split("=", 1)
        methods[name] = folder
    done = set()
    if os.path.exists(a.out):
        with open(a.out, encoding="utf-8") as f:
            done = {tuple(r[c] for c in METHOD_COLS[:5]) for r in csv.DictReader(f, delimiter="\t")}
    jobs = []
    for f in sorted(os.listdir(a.methods)):
        m = re.fullmatch(METHOD_NAME, f)
        if not m:
            continue
        for name, folder in methods.items():
            if name != "jpeg" and (a.qualities and int(m.group(4)) not in a.qualities or a.subs and m.group(3) not in a.subs):
                continue
            if m.groups() + (name,) not in done:
                jobs.append((m.groups(), name, os.path.join(folder, f[:-4] + ".png")))
    missing = [j[2] for j in jobs if not os.path.exists(j[2])]
    if missing and a.partial:
        print(f"{len(missing)} restored pictures are missing and left out, the first: {missing[0]}")
        jobs = [j for j in jobs if os.path.exists(j[2])]
    elif missing:
        raise SystemExit(f"{len(missing)} restored pictures are missing, the first: {missing[0]}")

    def one(job):
        (case, scale, sub, q), name, path = job
        ref = os.path.join(a.methods, f"{case}-{scale}.png")
        if a.only_s2:
            s2 = subprocess.run([os.path.join(a.libjxl, "ssimulacra2.exe"), ref, path], capture_output=True, text=True)
            return [case, scale, sub, q, name, float(s2.stdout.split()[-1])] + ["nan"] * 6
        s2, ba = metrics(a.libjxl, ref, path)
        detail, blocks = Axes(luma(ref))(luma(path))
        kept, added, legible, _ = detail_kept.bands(np.asarray(Image.open(ref).convert("RGB")),
                                                    np.asarray(Image.open(path).convert("RGB")))["faint"]
        return [case, scale, sub, q, name, s2, ba, detail, blocks, kept, added, legible]

    new = not os.path.exists(a.out)
    with open(a.out, "a", encoding="utf-8", newline="") as out, ThreadPoolExecutor(a.workers) as pool:
        if new:
            out.write("\t".join(METHOD_COLS) + "\n")
        for n, row in enumerate(pool.map(one, jobs), 1):
            out.write("\t".join(str(v) for v in row) + "\n")
            out.flush()
            if n % 100 == 0:
                print(n, "of", len(jobs), flush=True)
    print(len(jobs), "rows added to", a.out)


def place_up(v, curve, qualities=QUALITIES):
    """As place, on a curve that rises with quality (higher = closer);
    qualities names the curve's points where they are not QUALITIES."""
    c = np.maximum.accumulate(np.array(curve))
    if v >= c[-1]:
        return 100.0
    if v <= c[0]:
        return float(qualities[0])
    return float(np.interp(v, c, np.array(qualities, float)))


def summary_methods(path, only, subs):
    with open(path, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t")
                if (not only or re.match(only, r["case"])) and (not subs or r["sub"] in subs)]
    by = {}
    for r in rows:
        by.setdefault((r["case"], r["scale"], r["sub"]), {}).setdefault(r["method"], {})[int(r["quality"])] = r
    names = sorted({r["method"] for r in rows} - {"jpeg"})
    readings = (("SSIMULACRA2", "s2", place_up), ("fine detail", "detail", place), ("blocks", "blocks", place),
                ("legible faint detail", "faint_legible", place_up))
    table, share, worse = {}, {}, {n: [0, 0, 0] for n in names}
    for (case, scale, sub), methods in by.items():
        plain = methods["jpeg"]
        if not set(QUALITIES) <= set(plain):
            raise SystemExit(f"{case} {scale} {sub}: the plain JPEGs' rows are not all there")
        for name in names:
            for q, r in methods.get(name, {}).items():
                for title, col, placing in readings:
                    curve = [float(plain[k][col]) for k in QUALITIES]
                    if not np.isnan(curve + [float(r[col])]).any():
                        placed = placing(float(r[col]), curve)
                        table.setdefault((name, title, scale, q), []).append(placed)
                        share.setdefault((name, title, q), []).append((placed - q) / (100 - q))
                worse[name][0] += 1
                worse[name][1] += float(r["s2"]) < float(plain[q]["s2"])
                worse[name][2] += float(r["ba"]) > float(plain[q]["ba"])
    for name in names:
        print(f"{name}: the plain JPEG quality its result equals, median over the pictures and subsamplings")
        for title, _, _ in readings:
            print(f"  by {title}")
            for scale in sorted({k[2] for k in table if k[0] == name}, key=lambda s: -int(s)):
                # Past the curve's best a file counts as 100, so a median
                # over QUALITIES[-1] says only that half the files are there.
                cells = [f"q{q}:" + (f"{m:.0f}" if m <= QUALITIES[-1] else f">{QUALITIES[-1]}")
                         for q in QUALITIES if (name, title, scale, q) in table
                         for m in [statistics.median(table[(name, title, scale, q)])]]
                print(f"    {scale:>3} %  " + " ".join(cells))
            # The restored file's gain as a share of the way from its own
            # quality to 100: the one figure that predicts the result's
            # worth from the quality alone, result = q + share * (100 - q).
            print("    share of the way to 100, every size  " + " ".join(
                f"q{q}:{statistics.median(share[(name, title, q)]):.2f}" for q in QUALITIES if (name, title, q) in share))
        n, s2, ba = worse[name]
        print(f"  {n} files of {len({k[0] for k, m in by.items() if name in m})} pictures; worse than the plain decoding by SSIMULACRA2 in {s2}, by Butteraugli in {ba}")


def measure(a):
    done = set()
    if os.path.exists(a.out):
        with open(a.out, encoding="utf-8") as f:
            done = {tuple(r[c] for c in COLS[:4]) for r in csv.DictReader(f, delimiter="\t")}
    os.makedirs(a.work, exist_ok=True)
    new = not os.path.exists(a.out)
    with open(a.out, "a", encoding="utf-8", newline="") as out:
        if new:
            out.write("\t".join(COLS) + "\n")
        for case in study_cases(a.set):
            orig = Image.open(os.path.join(a.set, case, "original.png")).convert("RGB")
            for scale in SCALES:
                im = orig if scale == 100 else orig.resize((orig.width * scale // 100, orig.height * scale // 100),
                                                           Image.Resampling.BOX)
                side = min(1024, im.width, im.height) // 16 * 16
                x0, y0 = (im.width - side) // 2 // 16 * 16, (im.height - side) // 2 // 16 * 16
                im = im.crop((x0, y0, x0 + side, y0 + side))
                ref = os.path.join(a.work, f"{case}-{scale}.png")
                im.save(ref)
                for sub, subname in ((2, "420"), (0, "444")):
                    for q in QUALITIES:
                        if (case, str(scale), subname, str(q)) in done:
                            continue
                        stem = os.path.join(a.work, f"{case}-{scale}-{subname}-q{q}")
                        im.save(stem + ".jpg", quality=q, subsampling=sub)
                        row = {"case": case, "scale": scale, "sub": subname, "quality": q, "pixels": side * side,
                               "bytes": os.path.getsize(stem + ".jpg")}
                        Image.open(stem + ".jpg").convert("RGB").save(stem + ".png")
                        row["s2_jpeg"], row["ba_jpeg"] = metrics(a.libjxl, ref, stem + ".png")
                        for level in (3, 6):
                            qs = f"{stem}-qs{level}"
                            subprocess.run([a.jpegqs, "-q", str(level), "-n", "3", "-i", "0", stem + ".jpg", qs + ".jpg"],
                                           check=True, capture_output=True)
                            Image.open(qs + ".jpg").convert("RGB").save(qs + ".png")
                            row[f"s2_qs{level}"], row[f"ba_qs{level}"] = metrics(a.libjxl, ref, qs + ".png")
                        out.write("\t".join(str(row[c]) for c in COLS) + "\n")
                        out.flush()
                        print(case, scale, subname, q, round(row["s2_jpeg"], 2), round(row["s2_qs6"], 2), flush=True)


def luma(path):
    a = np.asarray(Image.open(path).convert("RGB"), dtype=np.float64)
    return 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]


class Axes:
    """The two axes against one original (see --axes)."""

    def __init__(self, original):
        from scipy import ndimage
        self.nd = ndimage
        self.o = original
        self.lo = ndimage.laplace(original)
        self.lines = np.abs(self.lo) >= np.percentile(np.abs(self.lo), 95)
        self.own_blocks = self.block_excess(original)

    @staticmethod
    def block_excess(g):
        dx, dy = np.abs(np.diff(g, axis=1)), np.abs(np.diff(g, axis=0))
        ex, ey = (np.arange(dx.shape[1]) % 8) == 7, (np.arange(dy.shape[0]) % 8) == 7
        return dx[:, ex].mean() - dx[:, ~ex].mean() + dy[ey].mean() - dy[~ey].mean()

    def __call__(self, x):
        err = self.nd.laplace(x) - self.lo
        detail = np.sqrt(np.mean(err[self.lines] ** 2)) / np.sqrt(np.mean(self.lo[self.lines] ** 2))
        return detail, max(0.0, self.block_excess(x) - self.own_blocks)


def place(v, curve):
    """The plain quality with value v on a curve that falls with quality
    (lower = closer to the original); 100 past its best."""
    c = np.minimum.accumulate(np.array(curve))
    if v <= c[-1]:
        return 100.0
    if v >= c[0]:
        return float(QUALITIES[0])
    return float(np.interp(-v, -c, np.array(QUALITIES, float)))


def axes(work, jpeg2png, level):
    found = {}
    for f in os.listdir(work):
        m = re.fullmatch(r"(.+)-(\d+)-(420|444)-q20\.jpg", f)
        if m:
            found[(m.group(1), m.group(2), m.group(3))] = True
    table = {}
    for case, scale, sub in sorted(found):
        stem = os.path.join(work, f"{case}-{scale}-{sub}")
        measure_axes = Axes(luma(os.path.join(work, f"{case}-{scale}.png")))
        plain = [measure_axes(luma(f"{stem}-q{q}.png")) for q in QUALITIES]
        for q in QUALITIES:
            kinds = {f"jpegQS -q {level}": f"{stem}-q{q}-qs{level}.png"}
            if jpeg2png:
                out = f"{stem}-q{q}-j2p.png"
                if not os.path.exists(out):
                    subprocess.run([jpeg2png, f"{stem}-q{q}.jpg", "-o", out, "-f"], check=True, capture_output=True)
                kinds["jpeg2png"] = out
            for kind, path in kinds.items():
                d, b = measure_axes(luma(path))
                table.setdefault((kind, scale, q), []).append(
                    (place(d, [p[0] for p in plain]), place(b, [p[1] for p in plain])))
    for kind in (f"jpegQS -q {level}", "jpeg2png"):
        if not any(k[0] == kind for k in table):
            continue
        print(f"{kind}: the plain quality its result equals on fine detail / on blocks, median over the pictures and subsamplings")
        for scale in sorted({k[1] for k in table}, key=lambda s: -int(s)):
            cells = [f"q{q}:{statistics.median(v[0] for v in table[(kind, scale, q)]):.0f}/"
                     f"{statistics.median(v[1] for v in table[(kind, scale, q)]):.0f}" for q in QUALITIES]
            print(f"  {scale:>3} %  " + " ".join(cells))


def summary(path, level):
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    groups, gain, eq = {}, {}, {}
    for r in rows:
        groups.setdefault((r["case"], r["scale"], r["sub"]), []).append(r)
    for (case, scale, sub), rs in groups.items():
        rs.sort(key=lambda r: int(r["quality"]))
        qs = np.array([int(r["quality"]) for r in rs], float)
        curve = np.maximum.accumulate(np.array([float(r["s2_jpeg"]) for r in rs]))
        for r in rs:
            k = (scale, sub, int(r["quality"]))
            v = float(r[f"s2_qs{level}"])
            gain.setdefault(k, []).append(v - float(r["s2_jpeg"]))
            eq.setdefault(k, []).append(100.0 if v > curve[-1] else float(np.interp(v, curve, qs)))
    for title, table, fmt in ((f"SSIMULACRA2 gain of jpegQS -q {level}, median over the pictures", gain, "{:+.1f}"),
                              (f"Effective quality with jpegQS -q {level}, median over the pictures", eq, "{:.0f}")):
        print(title)
        for sub in ("420", "444"):
            print(f"  {sub}")
            for scale in sorted({k[0] for k in table}, key=lambda s: -int(s)):
                cells = [f"q{q}:" + fmt.format(statistics.median(table[(scale, sub, q)]))
                         for q in QUALITIES if (scale, sub, q) in table]
                print(f"    {scale:>3} %  " + " ".join(cells))
    worse = sum(1 for r in rows if float(r[f"ba_qs{level}"]) > float(r["ba_jpeg"]))
    worse_s2 = sum(1 for r in rows if float(r[f"s2_qs{level}"]) < float(r["s2_jpeg"]))
    print(f"rows: {len(rows)}; jpegQS -q {level} worse by SSIMULACRA2 in {worse_s2}, by Butteraugli in {worse}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set", nargs="?")
    ap.add_argument("work", nargs="?")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--jpegqs")
    ap.add_argument("--libjxl")
    ap.add_argument("--summary")
    ap.add_argument("--axes")
    ap.add_argument("--jpeg2png")
    ap.add_argument("--level", type=int, choices=(3, 6), default=6)
    ap.add_argument("--make", action="store_true")
    ap.add_argument("--methods")
    ap.add_argument("--method", action="append", default=[])
    ap.add_argument("--partial", action="store_true")
    ap.add_argument("--only-s2", action="store_true")
    ap.add_argument("--summary-methods")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--cases")
    ap.add_argument("--min-side", type=int, default=128)
    ap.add_argument("--qualities", type=lambda s: {int(q) for q in s.split(",")})
    ap.add_argument("--subs", type=lambda s: set(s.split(",")))
    ap.add_argument("--only")
    a = ap.parse_args()
    if a.summary:
        summary(a.summary, a.level)
    elif a.summary_methods:
        summary_methods(a.summary_methods, a.only, a.subs)
    elif a.methods:
        a.out = a.set  # the table is the only place given
        if not a.out:
            ap.error("--methods needs the table to write")
        measure_methods(a)
    elif a.make:
        make(a)
    elif a.axes:
        axes(a.axes, a.jpeg2png, a.level)
    else:
        measure(a)


if __name__ == "__main__":
    main()
