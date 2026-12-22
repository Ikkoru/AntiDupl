"""jxl_header.py's readings on JPEG XL files against what is known of
each (plan/08-lower-quality.md, *The quality of JPEG XL files*).

    py -3 jxl_check.py scan <folder> <files.tsv> [--jxlinfo <jxlinfo.exe>]
        [--workers 8] [--again]
    py -3 jxl_check.py report <files.tsv> [--scores <scores.tsv>]
    py -3 jxl_check.py score <folder> <files.tsv> <scores.tsv>
        --work <scratch folder> --libjxl <dir> [--workers 6]
    py -3 jxl_check.py curve <folder> <files.tsv> <scores.tsv> <curve.tsv>
        --at 0.5,1.5,2 --work <scratch folder> --libjxl <dir> [--cjxl <exe>]
    py -3 jxl_check.py cases <new scratch folder> --cjxl <cjxl.exe>
        --picture <png> --jpeg <jpg>
    py -3 jxl_check.py core-cases <folder> <new scratch folder> [--workers 8]

scan reads every .jxl file under the folder (links are skipped) and
writes one line a file: its path under the folder, what jxl_header.py
read with its entropy decoder, where the reader stops without it, and,
for a file that a manifest.tsv above it lists, how it was made (the
columns codec_other_encoders.py describes; a setting d<number> is the
distance cjxl was given). With --jxlinfo it also runs libjxl's jxlinfo on
each file and notes whether size, bit depth, lossy or not, alpha,
animation and the JPEG reconstruction data agree. A file already in the
table is not read again, unless --again is given, which keeps the old
table as <files.tsv>.old.

report prints, from the table: per top folder what the files store and
how many were followed to their last byte (toc_ok); for the files of a
known distance, per version and distance, the estimate's median and range
and how many lie within 10 % and 25 %; what stops a reader without an
entropy decoder; and the files jxlinfo disagrees on.

score decodes (djxl) each lossy file whose manifest names a source,
found as <folder>/sources/<the manifest's folder name>/<source>, and
writes its SSIMULACRA2 against that source, with the source's own 4:4:4
JPEGs beside it, as codec_other_encoders.py score does and for the same
plain sources. With --scores the report adds, per version and distance,
the JPEG quality as close to the source, on the sources every version
has.

curve fills in the distances between: it encodes each plain source the
table names with cjxl at every distance of --at, into the work folder
only, and prints what each distance is worth as a 4:4:4 JPEG along the
source's own curve in the scores table, with the distance the reader
reads back; one line a source and distance goes into <curve.tsv>, and
what is there already is not made again.

cases makes, with the cjxl given, one file per way of storing a picture
(lossy at four distances, lossless, lossy modular, a JPEG recompressed
with and without its reconstruction data) and checks the label of each;
it exits 1 when one is wrong.

core-cases writes, for every .jxl file under the folder, what the
program's core should read of it (the class, the number and the kind of
adCompression's Jxl, worked out here from jxl_header.py's reading) as the
cases.tsv that compression_test\run.cmd checks the core against:
run.cmd <checkout> <the scratch folder> <folder>.

Nothing is written into the scanned folder.
"""
import argparse
import csv
import os
import re
import statistics
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import codec_other_encoders as coe  # noqa: E402
import jxl_header  # noqa: E402

COLS = ["path", "bytes", "form", "storage", "jbrd", "encoding", "xyb", "width", "height", "bits", "alpha",
        "animation", "frames_before", "flags", "upsampling", "global_scale", "quant_dc", "x_qm_scale",
        "distance", "low", "high", "basis", "distance_exact", "vardct_distance", "quality", "jpeg_quality",
        "toc_ok", "stopped", "headers_only",
        "label", "jxlinfo", "tool", "version", "setting", "source", "set"]
FIRST = re.compile(r"JPEG XL (image|animation), (\d+)x(\d+), (lossy|\(possibly\) lossless), (\d+)-bit (.*)")


def plain(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, (list, tuple)):
        return " ".join(str(plain(v)) for v in value)
    return value


def against_jxlinfo(exe, path, r):
    """'agrees' when jxlinfo's first lines say what the reader says, else
    the fields that differ."""
    out = subprocess.run([exe, "-v", path], capture_output=True, text=True, errors="replace").stdout
    m = FIRST.search(out)
    if not m:
        return "no answer"
    theirs = {"animation": m[1] == "animation", "width": int(m[2]), "height": int(m[3]), "xyb": m[4] == "lossy",
              "bits_per_sample": int(m[5]), "alpha": "+Alpha" in m[6],
              "jbrd": "JPEG bitstream reconstruction data available" in out}
    return " ".join(k for k, v in theirs.items()
                    if (bool(r.get(k)) if isinstance(v, bool) else r.get(k)) != v) or "agrees"


def one(job):
    root, rel, exe = job
    path = os.path.join(root, rel)
    r = jxl_header.read(path, entropy=True)
    low, high = r.get("distance_range") or (None, None)
    row = {"path": rel.replace("\\", "/"), "bytes": os.path.getsize(path),
           "form": "container" if r["container"] else "codestream", "bits": r.get("bits_per_sample"),
           "flags": r.get("flag_names"), "low": low, "high": high, "basis": r.get("distance_basis"),
           "headers_only": jxl_header.read(path).get("stopped"),
           "jxlinfo": against_jxlinfo(exe, path, r) if exe else ""}
    for c in COLS:
        if c not in row:
            row[c] = r.get(c)
    return {c: plain(v) for c, v in row.items()}


def scan(a):
    root = os.path.abspath(a.folder)
    made, files = {}, []
    for folder, _, names in os.walk(root):
        if "manifest.tsv" in names:
            with open(os.path.join(folder, "manifest.tsv"), encoding="utf-8") as f:
                for line in f:
                    c = line.rstrip("\n").split("\t")
                    if len(c) >= 9 and c[8] == "ok":
                        made[os.path.normpath(os.path.join(folder, c[7]))] = [c[2], c[3], c[5], c[6],
                                                                             os.path.basename(folder)]
        for name in names:
            path = os.path.join(folder, name)
            if name.lower().endswith(".jxl") and not os.path.islink(path):
                files.append(os.path.relpath(path, root))
    done = set()
    if a.again and os.path.exists(a.table):
        os.replace(a.table, a.table + ".old")
    if os.path.exists(a.table):
        with open(a.table, encoding="utf-8") as f:
            done = {r["path"] for r in csv.DictReader(f, delimiter="\t")}
    jobs = [(root, rel, a.jxlinfo) for rel in sorted(files) if rel.replace("\\", "/") not in done]
    new = not os.path.exists(a.table)
    with open(a.table, "a", encoding="utf-8", newline="") as out, ProcessPoolExecutor(a.workers) as pool:
        if new:
            out.write("\t".join(COLS) + "\n")
        for row in pool.map(one, jobs, chunksize=8):
            how = made.get(os.path.normpath(os.path.join(root, row["path"])))
            if how:
                row.update(zip(("tool", "version", "setting", "source", "set"), how))
            out.write("\t".join(str(row.get(c, "")) for c in COLS) + "\n")
    print(len(jobs), "files read,", len(done), "were in the table")


def asked(setting):
    """The distance a manifest's setting names, or None."""
    return float(setting[1:]) if re.fullmatch(r"d\d+(\.\d+)?", setting or "") else None


def counts(values):
    seen = {}
    for v in values:
        seen[v] = seen.get(v, 0) + 1
    return ", ".join(f"{k or '-'}: {n}" for k, n in sorted(seen.items(), key=lambda kv: -kv[1]))


def report(a):
    with open(a.table, encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    print(len(rows), "files")
    tops = sorted({r["path"].split("/")[0] for r in rows})
    for top in tops:
        mine = [r for r in rows if r["path"].split("/")[0] == top]
        print(f"\n{top}: {len(mine)} files; followed to the last byte {sum(r['toc_ok'] == '1' for r in mine)},"
              f" stopped {sum(bool(r['stopped']) for r in mine)}")
        print("  stores:", counts(r["storage"] + (" " + r["encoding"] if r["encoding"] else "") for r in mine))
        print("  form:", counts(r["form"] for r in mine))
        print("  without an entropy decoder:", counts(r["headers_only"] or "read through" for r in mine))
        asked_it = [r for r in mine if r["jxlinfo"]]
        if asked_it:
            off = [r for r in asked_it if r["jxlinfo"] != "agrees"]
            print(f"  jxlinfo asked on {len(asked_it)}, disagrees on {len(off)}"
                  + "".join(f"\n    {r['path']}: {r['jxlinfo']}" for r in off))
    known = [r for r in rows if asked(r["setting"]) is not None]
    if known:
        print("\nknown distance: version, asked, files; estimate median (lowest to highest);"
              " within 10 %, within 25 %; no estimate; how it was reached")
    for key in sorted({(r["version"], asked(r["setting"])) for r in known}):
        mine = [r for r in known if (r["version"], asked(r["setting"])) == key]
        got = [float(r["distance"]) for r in mine if r["distance"]]
        near = [sum(abs(g - key[1]) <= share * key[1] for g in got) for share in (0.10, 0.25)]
        spread = f"{statistics.median(got):.3f} ({min(got):.3f} to {max(got):.3f})" if got else "-"
        print(f"  {key[0]:8} d{key[1]:<4g} {len(mine):4}  {spread:26} {near[0]:4} {near[1]:4}"
              f" {len(mine) - len(got):3}  {counts(r['basis'] for r in mine)}")
    rest = [r for r in rows if asked(r["setting"]) is None]
    if rest:
        print("\nthe others:")
        for r in rest:
            print(f"  {r['path']}: {r['label'] or r['stopped']}")
    if a.scores:
        measured(a, rows)


def score_one(job):
    """SSIMULACRA2 of one file, or of the source's JPEG at one quality,
    against the source."""
    from PIL import Image
    name, ref, path, work, tools = job
    if name.startswith("jpeg:"):
        return coe.score_one((name, ref, path, work, tools, None))
    test = os.path.join(work, f"j{os.getpid()}.png")
    try:
        subprocess.run([os.path.join(tools, "djxl.exe"), path, test], check=True, capture_output=True)
        im = Image.open(test)
        if im.size != Image.open(ref).size:
            return name, "", f"size {im.size[0]}x{im.size[1]}"
        if im.mode != "RGB":
            im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im.convert("RGBA")).convert("RGB")
        im.save(test, compress_level=1)  # without djxl's colour chunks, as the reference is
        out = subprocess.run([os.path.join(tools, "ssimulacra2.exe"), ref, test], capture_output=True, text=True)
        return name, out.stdout.split()[0], ""
    except Exception as e:  # noqa: BLE001 - the table says which file could not be scored
        return name, "", f"{type(e).__name__}: {str(e)[:80]}"
    finally:
        if os.path.exists(test):
            os.remove(test)


def score(a):
    root = os.path.abspath(a.folder)
    os.makedirs(a.work, exist_ok=True)
    with open(a.table, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t") if r["source"] and r["storage"] == "lossy"]
    done = set()
    if os.path.exists(a.scores):
        with open(a.scores, encoding="utf-8") as f:
            done = {r["path"] for r in csv.DictReader(f, delimiter="\t")}
    refs, jobs = {}, []
    for r in rows:
        key = r["set"] + "/" + r["source"]
        if key not in refs:
            im = coe.plain(os.path.join(root, "sources", r["set"], r["source"]), a.max_pixels)
            refs[key] = None
            if im:
                refs[key] = os.path.join(a.work, key.replace("/", "_") + ".ref.png")
                im.save(refs[key], compress_level=1)
                jobs += [(f"jpeg:{q}:{key}", refs[key]) for q in coe.JPEG_CURVE]
        if refs[key]:
            jobs.append((r["path"], refs[key]))
    jobs = [(n, ref, os.path.join(root, n), a.work, a.libjxl) for n, ref in jobs if n not in done]
    new = not os.path.exists(a.scores)
    with open(a.scores, "a", encoding="utf-8", newline="") as out, ProcessPoolExecutor(a.workers) as pool:
        if new:
            out.write("path\tssimulacra2\tnote\n")
        for name, value, note in pool.map(score_one, jobs, chunksize=4):
            out.write(f"{name}\t{value}\t{note}\n")
    print(len(jobs), "scored,", len(done), "were in the table;",
          sum(v is not None for v in refs.values()), "of", len(refs), "sources are plain")


def measured(a, rows):
    """Per version and distance, the JPEG quality as close to the source,
    over the sources that every version and distance has a score for."""
    curves, scores = {}, {}
    with open(a.scores, encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if not r["ssimulacra2"]:
                continue
            if r["path"].startswith("jpeg:"):
                _, q, key = r["path"].split(":", 2)
                curves.setdefault(key, []).append((int(q), float(r["ssimulacra2"])))
            else:
                scores[r["path"]] = float(r["ssimulacra2"])
    groups = {}
    for r in rows:
        if r["path"] in scores and asked(r["setting"]) is not None:
            groups.setdefault((r["version"], asked(r["setting"])), {})[r["set"] + "/" + r["source"]] = r
    if not groups:
        return
    common = set.intersection(*(set(g) for g in groups.values()))
    print(f"\nworth as a 4:4:4 JPEG, on the {len(common)} sources every version and distance has:"
          " version, asked, read (median), JPEG quality median (10th to 90th percentile)")
    for key in sorted(groups):
        equal = sorted(coe.jpeg_equal(curves[k], scores[groups[key][k]["path"]]) for k in common)
        read = statistics.median(float(groups[key][k]["distance"]) for k in common)
        print(f"  {key[0]:8} d{key[1]:<4g} read d{read:<6.3g} {statistics.median(equal):5.1f}"
              f" ({equal[len(equal) // 10]:.0f} to {equal[-1 - len(equal) // 10]:.0f})")


def curve_one(job):
    """One source encoded at one distance: what the reader reads from the
    file, and its SSIMULACRA2 against the source."""
    key, ref, distance, work, tools, cjxl = job
    out = os.path.join(work, f"c{os.getpid()}.jxl")
    try:
        made = subprocess.run([cjxl, ref, out, "-d", f"{distance:g}"], capture_output=True, text=True)
        if made.returncode:
            return key, distance, "", "", "", "cjxl failed"
        r = jxl_header.read(out, entropy=True)
        _, value, note = score_one((key, ref, out, work, tools))
        return key, distance, plain(r.get("distance")), r.get("upsampling", ""), value, note
    finally:
        if os.path.exists(out):
            os.remove(out)


def curve(a):
    root = os.path.abspath(a.folder)
    os.makedirs(a.work, exist_ok=True)
    cjxl = a.cjxl or os.path.join(a.libjxl, "cjxl.exe")
    with open(a.table, encoding="utf-8") as f:
        sources = sorted({(r["set"], r["source"]) for r in csv.DictReader(f, delimiter="\t") if r["source"]})
    curves, done = {}, set()
    with open(a.scores, encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r["path"].startswith("jpeg:") and r["ssimulacra2"]:
                _, q, key = r["path"].split(":", 2)
                curves.setdefault(key, []).append((int(q), float(r["ssimulacra2"])))
    if os.path.exists(a.out):
        with open(a.out, encoding="utf-8") as f:
            done = {(r["source"], float(r["asked"])) for r in csv.DictReader(f, delimiter="\t")}
    jobs = []
    for group, source in sources:
        key = group + "/" + source
        im = coe.plain(os.path.join(root, "sources", group, source), a.max_pixels) if len(curves.get(key, ())) == len(
            coe.JPEG_CURVE) else None
        if im:
            ref = os.path.join(a.work, key.replace("/", "_") + ".ref.png")
            im.save(ref, compress_level=1)
            jobs += [(key, ref, d, a.work, a.libjxl, cjxl) for d in a.at if (key, d) not in done]
    new = not os.path.exists(a.out)
    with open(a.out, "a", encoding="utf-8", newline="") as out, ProcessPoolExecutor(a.workers) as pool:
        if new:
            out.write("source\tasked\tread\tupsampling\tssimulacra2\tnote\n")
        for row in pool.map(curve_one, jobs, chunksize=2):
            out.write("\t".join(str(v) for v in row) + "\n")
    print(len(jobs), "encoded and scored,", len(done), "were in the table")
    with open(a.out, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t") if r["ssimulacra2"]]
    distances = sorted({float(r["asked"]) for r in rows})
    common = set.intersection(*({r["source"] for r in rows if float(r["asked"]) == d} for d in distances))
    print(f"worth as a 4:4:4 JPEG, on the {len(common)} sources every distance has: asked, read (median),"
          " stored at 1/n size, JPEG quality median (10th to 90th percentile)")
    for d in distances:
        mine = [r for r in rows if float(r["asked"]) == d and r["source"] in common]
        equal = sorted(coe.jpeg_equal(curves[r["source"]], float(r["ssimulacra2"])) for r in mine)
        read = [float(r["read"]) for r in mine if r["read"]]
        print(f"  d{d:<5g} read d{statistics.median(read) if read else float('nan'):<6.3g}"
              f" 1/{counts(r['upsampling'] for r in mine)}  {statistics.median(equal):5.1f}"
              f" ({equal[len(equal) // 10]:.0f} to {equal[-1 - len(equal) // 10]:.0f})")


# What cases makes from the picture (or, with jpeg, from the JPEG), and
# the start its label must have.
CASES = (
    ("d0.5", ["-d", "0.5"], False, "lossy d0.50 "),
    ("d1", ["-d", "1"], False, "lossy d1.0 "),
    ("d2", ["-d", "2"], False, "lossy d2.0 "),
    ("d4", ["-d", "4"], False, "lossy d4.0 "),
    ("lossless", ["-d", "0"], False, "lossless"),
    ("modular", ["-m", "1", "-d", "1"], False, "lossy d1.0 (q90) modular"),
    ("modular-fast", ["-m", "1", "-d", "1", "-e", "1"], False, "lossy (modular)"),
    ("jpeg", [], True, "JPEG q"),
    ("jpeg-bare", ["--allow_jpeg_reconstruction=0"], True, "JPEG q"),
)


def cases(a):
    os.makedirs(a.folder)
    wrong = 0
    for name, options, jpeg, start in CASES:
        out = os.path.join(a.folder, name + ".jxl")
        made = subprocess.run([a.cjxl, a.jpeg if jpeg else a.picture, out] + options, capture_output=True, text=True)
        label = jxl_header.read(out, entropy=True).get("label") if made.returncode == 0 else "cjxl failed"
        ok = bool(label) and label.startswith(start)
        wrong += not ok
        print("PASS" if ok else "FAIL", name, "->", label, "" if ok else f"(wanted {start}...)")
    print("FAIL" if wrong else "PASS", f"{len(CASES) - wrong} of {len(CASES)} labels")
    return 1 if wrong else 0


# adCompression.h's classes, AntiDupl.h's image type and kinds.
LOSSY, LOSSLESS, JXL = 1, 4, 17
JXL_DISTANCE, JXL_DISTANCE_ABOUT, JXL_JPEG, JXL_UNDECIDED = 1, 2, 3, 4


def core_case(job):
    """What adCompression's Jxl makes of a file: the class, the number,
    the kind."""
    root, rel = job
    r = jxl_header.read(os.path.join(root, rel), entropy=True)
    storage, quality, kind = r.get("storage"), 0, 0
    if storage not in ("lossless", "lossy", "jpeg"):
        kind = JXL_UNDECIDED
    if storage == "jpeg":
        kind = JXL_JPEG
        if r.get("jpeg_quality"):
            quality = sum(r["jpeg_quality"]) // 2
        elif r.get("jpeg_dc_steps"):
            # No libjpeg quality has these first steps: the one whose
            # luminance step is nearest, the middle one of several.
            off = [abs(jxl_header.libjpeg_dc_step(jxl_header.JPEG_LUMA_DC, q) - r["jpeg_dc_steps"][0]) for q in range(1, 101)]
            near = [q for q in range(1, 101) if off[q - 1] == min(off)]
            quality = (near[0] + near[-1]) // 2
    elif storage == "lossy" and r.get("distance", 0) > 0 and r.get("upsampling", 1) <= 2:
        # A picture stored at half its size was coded at a quarter of the
        # distance asked and a quarter more, where cjxl halved it unasked.
        # Halved by request at a small distance, it is still no better
        # than its size allows: what it measures as follows 6 + 2 * its
        # distance.
        # A modular frame's distance counts as the VarDCT distance that
        # measures the same, where the reader knows one, and is never
        # exact: that distance is a fit.
        half = r.get("upsampling", 1) == 2
        modular = r.get("encoding") == "modular"
        distance = r.get("vardct_distance") if modular else r["distance"]
        if distance:
            distance = max(4 * distance - 1, 6 + 2 * distance) if half else distance
            quality = max(1, int(jxl_header.quality_of_distance(distance) + 0.5))
            kind = JXL_DISTANCE if r["distance_exact"] and not half and not modular else JXL_DISTANCE_ABOUT
    return f"{rel.replace(os.sep, '/')}\t{JXL}\t{LOSSLESS if storage == 'lossless' else LOSSY}\t{quality}\t0\t{kind}"


def core_cases(a):
    root = os.path.abspath(a.folder)
    files = [os.path.relpath(os.path.join(folder, name), root) for folder, _, names in os.walk(root) for name in names
             if name.lower().endswith(".jxl") and not os.path.islink(os.path.join(folder, name))]
    os.makedirs(a.out)
    with open(os.path.join(a.out, "cases.tsv"), "w", encoding="utf-8", newline="\n") as out, \
            ProcessPoolExecutor(a.workers) as pool:
        for line in pool.map(core_case, [(root, rel) for rel in sorted(files)], chunksize=8):
            out.write(line + "\n")
    print(len(files), "cases in", a.out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("scan")
    s.add_argument("folder")
    s.add_argument("table")
    s.add_argument("--jxlinfo")
    s.add_argument("--workers", type=int, default=8)
    s.add_argument("--again", action="store_true")
    r = sub.add_parser("report")
    r.add_argument("table")
    r.add_argument("--scores")
    m = sub.add_parser("score")
    m.add_argument("folder")
    m.add_argument("table")
    m.add_argument("scores")
    m.add_argument("--work", required=True)
    m.add_argument("--libjxl", required=True, help="the folder of djxl.exe and ssimulacra2.exe")
    m.add_argument("--max-pixels", type=int, default=4500000)
    m.add_argument("--workers", type=int, default=6)
    v = sub.add_parser("curve")
    v.add_argument("folder")
    v.add_argument("table")
    v.add_argument("scores")
    v.add_argument("out")
    v.add_argument("--work", required=True)
    v.add_argument("--libjxl", required=True, help="the folder of djxl.exe and ssimulacra2.exe")
    v.add_argument("--cjxl", help="the encoder; cjxl.exe of --libjxl when not given")
    v.add_argument("--at", type=lambda t: [float(d) for d in t.split(",")], required=True)
    v.add_argument("--max-pixels", type=int, default=4500000)
    v.add_argument("--workers", type=int, default=6)
    c = sub.add_parser("cases")
    c.add_argument("folder")
    c.add_argument("--cjxl", required=True)
    c.add_argument("--picture", required=True)
    c.add_argument("--jpeg", required=True)
    k = sub.add_parser("core-cases")
    k.add_argument("folder")
    k.add_argument("out")
    k.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    return {"scan": scan, "report": report, "score": score, "curve": curve, "cases": cases,
            "core-cases": core_cases}[a.command](a)


if __name__ == "__main__":
    sys.exit(main())
