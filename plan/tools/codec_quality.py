"""Which JPEG quality a lossy WebP, AVIF or HEIC file's own number equals,
and how far that can be trusted to say which of two files is the worse
copy (plan/08-lower-quality.md).

    codec_quality.py make out.tsv --libjxl DIR [--workers N] SET...
        Every <SET>/<case>/original.* (chroma_layout.py's pictures and
        its central crop) saved at QUALITIES by Pillow as WebP and as
        AVIF in 4:2:0 and 4:4:4, and at QPS by ffmpeg's libx265 as one
        intra picture; each compared with the original as chroma_layout.py
        does. The quantiser is read from the file's header
        (codec_header.py), or is the one set, for HEVC. Pictures already
        in out.tsv are skipped. --low-jpeg: instead of those, 4:4:4 JPEGs
        at LOW_JPEG, below chroma_layout.py's lowest quality.
    codec_quality.py report out.tsv chroma-layout.tsv low-jpeg.tsv
        Per format and quantiser, the 4:4:4 JPEG quality whose file is as
        close to the original (SSIMULACRA2 and Butteraugli's 3-norm, read
        along the picture's own JPEG curve in the two JPEG tables): the
        median and the 10th and 90th percentile. The estimate is
        SSIMULACRA2's: the colour conversion of libavif and of ffmpeg
        moves the whole picture by about half a level, which no one sees
        and Butteraugli rates as a JPEG's q80, even where the codec loses
        nothing. Then the mark for the
        worse copy: over every pair of a file of one format and a file of
        another, of one picture, how many the estimates' order gets wrong,
        by how far apart the two estimates must be.
"""
import argparse
import csv
import io
import os
import statistics
import subprocess
import sys
import tempfile
from collections import defaultdict
from multiprocessing import Pool

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chroma_layout as cl  # noqa: E402
import codec_header  # noqa: E402

QUALITIES = (20, 30, 40, 50, 60, 70, 75, 80, 85, 90, 95, 100)
LOW_JPEG = (5, 10, 15, 20, 25, 30, 35, 40, 45)
QPS = (8, 12, 16, 18, 20, 22, 24, 26, 28, 30, 33, 36, 40)
FIELDS = ["case", "codec", "set", "quantiser", "own", "bytes", "butteraugli_max", "butteraugli_3norm", "ssimulacra2"]


def crop(path):
    im = Image.open(path)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im)
    im = im.convert("RGB")
    w, h = im.size
    cw, ch = min(w, cl.CROP) // 16 * 16, min(h, cl.CROP) // 16 * 16
    left, top = (w - cw) // 2, (h - ch) // 2
    return im.crop((left, top, left + cw, top + ch))


def hevc(ref, test, stream, qp):
    """One intra picture at a fixed QP, and back."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", ref, "-vf",
                    "scale=out_color_matrix=bt709:out_range=full:sws_flags=accurate_rnd+full_chroma_int,format=yuv420p",
                    "-frames:v", "1", "-c:v", "libx265", "-x265-params",
                    f"qp={qp}:ipratio=1:log-level=none:pools=1:frame-threads=1", stream], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", stream, "-vf",
                    "scale=in_color_matrix=bt709:in_range=full:sws_flags=accurate_rnd+full_chroma_int+full_chroma_inp,format=rgb24",
                    "-frames:v", "1", test], check=True)
    return os.path.getsize(stream)


def one_original(job):
    case, path, tools, low_jpeg = job
    im = crop(path)
    rows = []
    with tempfile.TemporaryDirectory(dir=os.environ.get("TEMP"), ignore_cleanup_errors=True) as tmp:
        ref, test = os.path.join(tmp, "ref.png"), os.path.join(tmp, "test.png")
        im.save(ref, compress_level=1)

        def score(codec, setting, quantiser, own, size):
            out = cl.run([os.path.join(tools, "butteraugli_main.exe"), ref, test, "--intensity_target", cl.INTENSITY]).split()
            ssim = cl.run([os.path.join(tools, "ssimulacra2.exe"), ref, test]).split()
            try:
                rows.append(dict(zip(FIELDS, (case, codec, setting, quantiser, own, size, float(out[0]),
                                              float(out[out.index("3-norm:") + 1]), float(ssim[0])))))
            except (ValueError, IndexError):
                print("no score:", case, codec, setting, file=sys.stderr, flush=True)

        if low_jpeg:
            for quality in LOW_JPEG:
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=quality, subsampling=0)
                Image.open(buf).convert("RGB").save(test, compress_level=1)
                score("jpeg444", quality, quality, quality, buf.tell())
            return rows
        for codec, form, options in (("webp", "WEBP", {}), ("avif420", "AVIF", {"subsampling": "4:2:0", "max_threads": 1}),
                                     ("avif444", "AVIF", {"subsampling": "4:4:4", "max_threads": 1})):
            for quality in QUALITIES:
                buf = io.BytesIO()
                im.save(buf, form, quality=quality, **options)
                header = codec_header.read(buf.getvalue())
                Image.open(buf).convert("RGB").save(test, compress_level=1)
                score(codec, quality, header["quantiser"], header["own"], buf.tell())
        for qp in QPS:
            score("hevc", qp, qp, 100 - 2 * qp, hevc(ref, test, os.path.join(tmp, "a.hevc"), qp))
    return rows


def make(a):
    jobs = []
    for root in a.sets:
        for case in sorted(os.listdir(root)):
            folder = os.path.join(root, case)
            found = [f for f in os.listdir(folder) if os.path.splitext(f)[0] == "original"] if os.path.isdir(folder) else []
            if found:
                jobs.append((case, os.path.join(folder, found[0]), a.libjxl, a.low_jpeg))
    done = set()
    if os.path.exists(a.out):
        with open(a.out, encoding="utf-8", newline="") as f:
            done = {r["case"] for r in csv.DictReader(f, delimiter="\t")}
    jobs = [j for j in jobs if j[0] not in done]
    with open(a.out, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS, delimiter="\t", lineterminator="\n")
        if not done:
            w.writeheader()
        with Pool(a.workers) as pool:
            for n, rows in enumerate(pool.imap_unordered(one_original, jobs), 1):
                w.writerows(rows)
                f.flush()
                print(n, "of", len(jobs), file=sys.stderr, flush=True)


METRICS = (("ssimulacra2", False), ("butteraugli_3norm", True))


def load(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def spread(values):
    v = sorted(values)
    return statistics.median(v), v[len(v) // 10], v[-1 - len(v) // 10]


def interpolate(points, x):
    """Along (x, y) points in order of x, level beyond their ends."""
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


def report(a):
    jpeg = defaultdict(list)
    for r in load(a.jpeg):
        jpeg[r["case"]].append(r)
    for r in load(a.low_jpeg):
        if r["case"] in jpeg:
            jpeg[r["case"]].append(dict(r, layout="444", quality=r["set"]))
    files = [r for r in load(a.table) if r["case"] in jpeg]
    curves = {(case, m): {int(r["quality"]): float(r[m]) for r in rs if r["layout"] == "444"}
              for case, rs in jpeg.items() for m, _ in METRICS}
    print(len({r["case"] for r in files}), "pictures")
    equal = {}
    for codec in sorted({r["codec"] for r in files}):
        print(f"\n## {codec}: the 4:4:4 JPEG quality that equals it, median (10th to 90th percentile)")
        print("| Quantiser | Own number | " + " | ".join(m for m, _ in METRICS) + " | both |\n|---|---|---|---|---|")
        groups = defaultdict(list)
        for r in files:
            if r["codec"] == codec:
                groups[round(float(r["quantiser"]))].append(r)
        points = []
        for q in sorted(groups):
            found = {m: [cl.equal_quality(curves[r["case"], m], float(r[m]), low) for r in groups[q]] for m, low in METRICS}
            both = [(x + y) / 2 for x, y in zip(*found.values())]
            own = sorted({int(r["own"]) for r in groups[q] if r["own"]})
            if len(both) >= 10:
                points.append((q, statistics.median(found["ssimulacra2"])))
            cells = [f"{m:.0f} ({lo:.0f}-{hi:.0f})" for m, lo, hi in (spread(v) for v in (*found.values(), both))]
            print(f"| {q} | {own[0] if own else ''}{'-' + str(own[-1]) if len(own) > 1 else ''} | " + " | ".join(cells) + f" | {len(both)}")
        equal[codec] = points
    print("\nThe points of each curve (quantiser, JPEG quality):")
    for codec, points in equal.items():
        print(" ", codec, ", ".join(f"({q}, {v:.0f})" for q, v in points))

    penalty = {"444": 0, "422": 3, "420": 6}
    cases = defaultdict(list)
    for r in files:
        cases[r["case"]].append((r["codec"], interpolate(equal[r["codec"]], float(r["quantiser"])), r))
    for case, rs in jpeg.items():
        cases[case] += [("jpeg", int(r["quality"]) - penalty[r["layout"]], r) for r in rs] if case in cases else []
    print("\n## The worse of two files of one picture by the estimates")
    print("A pair counts when both measures agree which file is closer and the 3-norms are over 5 % apart;")
    print("wrong: the estimates' order is the other way round. By the least distance the mark asks for.")
    kinds = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))
    margins = (0, 2, 4, 6, 8, 10, 12, 15, 20)
    for rs in cases.values():
        for i, (ca, qa, a_) in enumerate(rs):
            for cb, qb, b_ in rs[i + 1:]:
                same = ca[:4] == cb[:4]
                if same and ca == "jpeg":
                    continue
                n1, n2 = float(a_["butteraugli_3norm"]), float(b_["butteraugli_3norm"])
                s1, s2 = float(a_["ssimulacra2"]), float(b_["ssimulacra2"])
                clear = (n1 < n2) == (s1 > s2) and max(n1, n2) > 1.05 * min(n1, n2)
                for margin in margins:
                    if abs(qa - qb) < margin or qa == qb:
                        continue
                    for name in (" / ".join(sorted({ca[:4], cb[:4]})) + (" (one format)" if same else ""),
                                 "one format" if same else "two formats"):
                        c = kinds[name][margin]
                        c[0] += 1
                        c[1] += clear
                        c[2] += clear and (qa > qb) != (n1 < n2)
    print("| Formats | " + " | ".join(f"{m}+" for m in margins) + " |\n|---|" + "---|" * len(margins))
    for name in sorted(kinds):
        print(f"| {name} | " + " | ".join(
            f"{kinds[name][m][2]} of {kinds[name][m][1]}" + (f" ({100 * kinds[name][m][2] / kinds[name][m][1]:.1f} %)" if kinds[name][m][1] else "")
            for m in margins) + " |")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    m = sub.add_parser("make")
    m.add_argument("out")
    m.add_argument("sets", nargs="+")
    m.add_argument("--libjxl", required=True)
    m.add_argument("--workers", type=int, default=8)
    m.add_argument("--low-jpeg", action="store_true")
    r = sub.add_parser("report")
    r.add_argument("table")
    r.add_argument("jpeg")
    r.add_argument("low_jpeg")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    (make if a.mode == "make" else report)(a)


if __name__ == "__main__":
    main()
