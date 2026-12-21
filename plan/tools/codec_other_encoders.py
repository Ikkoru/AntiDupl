"""codec_header.py's readings on WebP, AVIF and HEIC files that other
programs wrote, against what is known of each (plan/08-lower-quality.md,
*The quality of WebP, AVIF and HEIC files*).

    py -3 codec_other_encoders.py scan <folder> <files.tsv> [--workers 8]
    py -3 codec_other_encoders.py report <files.tsv>
    py -3 codec_other_encoders.py cases <files.tsv> <new scratch folder>
    py -3 codec_other_encoders.py score <folder> <files.tsv> <scores.tsv>
        --work <scratch folder> --libjxl <dir>
    py -3 codec_other_encoders.py report <files.tsv> --scores <scores.tsv>

scan reads every .webp, .avif, .heic and .heif file under the folder and
writes one line a file: its path under the folder, the reading, and, for a
file that a manifest.tsv above it lists, how it was made. A manifest has
no header line and the columns release, format, tool, version, codec,
setting, source, output, ok or fail; output is the file's path under the
manifest's folder. A file already in the table is not read again, unless
--again is given.

report prints, from the table:

* per top folder and format, how many files were read, how many not, and
  how many are lossless;
* for the files with a known setting, per tool, codec and setting: the
  number the reader gives (lowest, median, highest), the share of files
  within 2 and within 5 of the number the setting stands for where it
  stands for one (EXPECTED), and how many files' blocks may differ from
  the quantiser read;
* for the others, the spread of the numbers per folder.

cases writes the table as cases.tsv for compression_test/run.cmd, which
then checks the core's reader against this one on the same files:
run.cmd <checkout> <the scratch folder> <the scanned folder>.

score decodes each lossy file whose manifest names a source, found as
<folder>/sources/<the manifest's folder name>/<source>, and writes its
SSIMULACRA2 against that source, with the source's own 4:4:4 JPEGs at
JPEG_CURVE beside it. Only sources every encoder saw alike count (plain);
a file decoded to another size (an encoder that cropped it) is noted and
left out. With --scores the report adds, per tool and setting, the JPEG
quality as close to the source: what the number read is worth, to set
against the medians the program compares two formats by.

Only score decodes, and nothing is written into the scanned folder.
"""
import argparse
import csv
import os
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import codec_header  # noqa: E402

ENDINGS = (".webp", ".avif", ".heic", ".heif")
COLS = ["path", "bytes", "read", "format", "lossless", "quantiser", "segments", "varies", "chroma", "own",
        "matrix", "deltas", "tool", "version", "codec", "setting", "source", "set"]


def expected(tool, codec, setting):
    """The number a setting stands for on the scale the reader answers
    in, or None where the setting is no quality (a rate control's input)
    or the scale is the reader's own (HEIC)."""
    if setting.startswith("q") and setting[1:].isdigit():
        return int(setting[1:])
    return None


def one(job):
    root, rel = job
    path = os.path.join(root, rel)
    row = {"path": rel.replace("\\", "/"), "bytes": os.path.getsize(path), "read": 0}
    try:
        r = codec_header.read(path)
    except Exception as e:  # noqa: BLE001 - the table says which file broke the reader
        r = None
        row["format"] = f"raised {type(e).__name__}"
    if r:
        row.update(read=1, format=r["format"], lossless=int(r["lossless"]), quantiser=round(r["quantiser"], 2),
                   segments=" ".join(str(s) for s in r["segments"]), varies=int(bool(r.get("varies"))),
                   chroma=r.get("chroma", ""), own="" if r["own"] is None else r["own"],
                   matrix="" if r.get("matrix") is None else r["matrix"],
                   deltas=" ".join(str(d) for d in r.get("deltas", []) if any(r.get("deltas", []))))
    return row


def scan(a):
    root = os.path.abspath(a.folder)
    made = {}
    files = []
    for folder, _, names in os.walk(root):
        if "manifest.tsv" in names:
            with open(os.path.join(folder, "manifest.tsv"), encoding="utf-8") as f:
                for line in f:
                    c = line.rstrip("\n").split("\t")
                    if len(c) >= 9 and c[8] == "ok":
                        made[os.path.normpath(os.path.join(folder, c[7]))] = c[2:7] + [os.path.basename(folder)]
        for name in names:
            path = os.path.join(folder, name)
            if name.lower().endswith(ENDINGS) and not os.path.islink(path):
                files.append(os.path.relpath(path, root))
    done = set()
    if a.again and os.path.exists(a.table):
        os.replace(a.table, a.table + ".old")
    if os.path.exists(a.table):
        with open(a.table, encoding="utf-8") as f:
            done = {r["path"] for r in csv.DictReader(f, delimiter="\t")}
    jobs = [(root, rel) for rel in sorted(files) if rel.replace("\\", "/") not in done]
    new = not os.path.exists(a.table)
    with open(a.table, "a", encoding="utf-8", newline="") as out, ProcessPoolExecutor(a.workers) as pool:
        if new:
            out.write("\t".join(COLS) + "\n")
        for n, row in enumerate(pool.map(one, jobs, chunksize=16), 1):
            how = made.get(os.path.normpath(os.path.join(root, row["path"])))
            if how:
                row.update(zip(("tool", "version", "codec", "setting", "source", "set"), how))
            out.write("\t".join(str(row.get(c, "")) for c in COLS) + "\n")
            if n % 1000 == 0:
                print(n, "of", len(jobs), flush=True)
    print(len(jobs), "files read,", len(done), "were in the table")


JPEG_CURVE = (5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100)


def plain(path, most):
    """A source as the picture every encoder saw the same way: 8 bits a
    channel, RGB, opaque, no colour profile, no more than most pixels.
    None for another."""
    from PIL import Image
    im = Image.open(path)
    if im.info.get("icc_profile") or im.width * im.height > most:
        return None
    if im.mode == "RGBA" and im.getchannel("A").getextrema() == (255, 255):
        im = im.convert("RGB")
    return im if im.mode == "RGB" else None


def score_one(job):
    """SSIMULACRA2 of one file, or of the source's JPEG at one quality,
    against the source."""
    import io
    import subprocess
    from PIL import Image
    name, ref, path, work, tools, magick = job
    test = os.path.join(work, f"t{os.getpid()}.png")
    note = ""
    try:
        size = Image.open(ref).size
        if name.startswith("jpeg:"):
            buf = io.BytesIO()
            Image.open(ref).save(buf, "JPEG", quality=int(name.split(":")[1]), subsampling=0)
            im = Image.open(buf).convert("RGB")
        elif path.lower().endswith((".heic", ".heif")):
            subprocess.run([magick, path, "-strip", "png24:" + test], check=True, capture_output=True)
            im = Image.open(test).convert("RGB")
        else:
            im = Image.open(path)
            if im.mode != "RGB":
                im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im.convert("RGBA")).convert("RGB")
        if im.size != size:
            return name, "", f"size {im.size[0]}x{im.size[1]}"
        im.save(test, compress_level=1)
        out = subprocess.run([os.path.join(tools, "ssimulacra2.exe"), ref, test], capture_output=True, text=True)
        return name, out.stdout.split()[0], note
    except Exception as e:  # noqa: BLE001 - the table says which file could not be scored
        return name, "", f"{type(e).__name__}: {str(e)[:80]}"
    finally:
        if os.path.exists(test):
            os.remove(test)


def score(a):
    root = os.path.abspath(a.folder)
    sources = os.path.join(root, "sources")
    os.makedirs(a.work, exist_ok=True)
    with open(a.table, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t") if r["source"] and r["read"] == "1" and r["lossless"] != "1"]
    done = set()
    if os.path.exists(a.scores):
        with open(a.scores, encoding="utf-8") as f:
            done = {r["path"] for r in csv.DictReader(f, delimiter="\t")}
    refs, jobs = {}, []
    for r in rows:
        key = r["set"] + "/" + r["source"]
        if key not in refs:
            im = plain(os.path.join(sources, r["set"], r["source"]), a.max_pixels)
            refs[key] = None
            if im:
                refs[key] = os.path.join(a.work, key.replace("/", "_") + ".ref.png")
                im.save(refs[key], compress_level=1)  # without the source's gamma chunk, as the decoded files are
                jobs += [(f"jpeg:{q}:{key}", refs[key]) for q in JPEG_CURVE]
        if refs[key]:
            jobs.append((r["path"], refs[key]))
    jobs = [(n, ref, os.path.join(root, n), a.work, a.libjxl, a.magick) for n, ref in jobs if n not in done]
    new = not os.path.exists(a.scores)
    with open(a.scores, "a", encoding="utf-8", newline="") as out, ProcessPoolExecutor(a.workers) as pool:
        if new:
            out.write("path\tssimulacra2\tnote\n")
        for n, (name, value, note) in enumerate(pool.map(score_one, jobs, chunksize=4), 1):
            out.write(f"{name}\t{value}\t{note}\n")
            if n % 500 == 0:
                out.flush()
                print(n, "of", len(jobs), flush=True)
    print(len(jobs), "scored,", len(done), "were in the table;",
          sum(v is not None for v in refs.values()), "of", len(refs), "sources are plain")


def jpeg_equal(curve, value):
    """The 4:4:4 JPEG quality whose score against the same source is
    value, along the source's own curve; its ends for a score beyond."""
    points, best = [], -1e9
    for q, s in sorted(curve):
        best = max(best, s)
        points.append((q, best))
    if value <= points[0][1]:
        return points[0][0]
    for (q0, s0), (q1, s1) in zip(points, points[1:]):
        if value <= s1:
            return q0 + (q1 - q0) * (value - s0) / (s1 - s0) if s1 > s0 else q0
    return points[-1][0]


def program_tables(path):
    """What the program takes each format's number to be worth as a JPEG:
    the tables of CoreImageInfo.cs, as (number, JPEG quality) points."""
    import re
    text = open(path, encoding="utf-8").read()
    tables = {}
    for name, fmt in (("WEBP", "webp"), ("AVIF", "avif"), ("HEIC", "heic")):
        v = [int(x) for x in re.search(name + r"_AS_JPEG = \{([^}]*)\}", text).group(1).split(",")]
        tables[fmt] = list(zip(v[::2], v[1::2]))
    return tables


def flavour(r):
    """What of a file's making the headers show beyond the number: the
    chroma layout, and for an AVIF whether the encoder shaped its steps
    (a quantiser matrix with a quantiser of its own per block, libaom's
    tuning for still pictures) or took flat ones."""
    if r["format"] != "avif":
        return ""
    layout = {"11": "4:4:4", "22": "4:2:0", "21": "4:2:2"}.get(r["chroma"], r["chroma"])
    return layout + (" shaped" if r["matrix"] != "" and r["varies"] == "1" else " blocks differ" if r["varies"] == "1" else "")


KINDS = {0: "flat", 1: "matrix", 2: "blocks differ", 3: "shaped"}


def kind(r):
    """A lossy AVIF's kind as the core's record holds it (AntiDupl.h,
    adCodecKind): 1 for a quantiser matrix, plus 2 where blocks may take a
    quantiser of their own; 0 for another file."""
    if r["format"] != "avif" or r["read"] != "1" or r["lossless"] == "1":
        return 0
    return (1 if r["matrix"] != "" else 0) + (2 if r["varies"] == "1" else 0)


def measured(a, rows):
    with open(a.scores, encoding="utf-8") as f:
        scores = [r for r in csv.DictReader(f, delimiter="\t") if r["ssimulacra2"]]
    curves, by_path = {}, {}
    for r in scores:
        if r["path"].startswith("jpeg:"):
            _, q, key = r["path"].split(":", 2)
            curves.setdefault(key, []).append((int(q), float(r["ssimulacra2"])))
        else:
            by_path[r["path"]] = float(r["ssimulacra2"])
    program = program_tables(a.program) if a.program else {}
    groups, sources = {}, {}
    for r in rows:
        if r["path"] in by_path and r["own"] != "":
            source = r["set"] + "/" + r["source"]
            equal = jpeg_equal(curves[source], by_path[r["path"]])
            key = (r["format"], r["tool"], r["codec"].split("-")[0], r["setting"], flavour(r))
            groups.setdefault(key, []).append((r["version"], source, equal, r["set"], int(r["own"])))
            sources.setdefault((r["format"], key[:4]), set()).add(source)
    # A tool that cropped some sources has no file of them: only sources
    # every tool of the format has a file of are compared.
    common = {}
    for (fmt, _), found in sources.items():
        common[fmt] = common[fmt] & found if fmt in common else set(found)
    print("\nAgainst the source, over the sources every tool of the format has a file of ("
          + ", ".join(f"{fmt} {len(c)}" for fmt, c in sorted(common.items())) + "): per tool, setting, what the "
          "headers show and the number read (median), the versions, the files, the 4:4:4 JPEG quality as close "
          "to the source (10th percentile / median / 90th), its median per set, and what the program takes the "
          "number for")
    for key, found in sorted(groups.items()):
        found = [f for f in found if f[1] in common[key[0]]]
        if not found:
            continue
        equal = sorted(f[2] for f in found)
        own = statistics.median(f[4] for f in found)
        tenth = statistics.quantiles(equal, n=10) if len(equal) > 1 else [equal[0]] * 9
        per_set = ", ".join(f"{s} {statistics.median(f[2] for f in found if f[3] == s):.0f}"
                            for s in sorted({f[3] for f in found}))
        order = lambda v: [int(p) if p.isdigit() else 0 for p in v.split(".")]  # noqa: E731
        versions = sorted({f[0] for f in found}, key=order)
        span = versions[0] if len(versions) == 1 else f"{versions[0]} to {versions[-1]}"
        taken = f"{along(program[key[0]], own):.0f}" if key[0] in program else ""
        print(f"  {key[0]:5} {key[1]:9} {key[2]:9} {key[3]:8} {key[4]:20} {own:3g}  {span:18} {len(found):4}  "
              f"{tenth[0]:3.0f} / {statistics.median(equal):3.0f} / {tenth[8]:3.0f}   {per_set:34} {taken}")
    # What the program compares AVIFs of different kinds by: per kind, the
    # tools pooled, numbers within 3 of each other taken together.
    pooled = {}
    for r in rows:
        if r["format"] == "avif" and r["path"] in by_path and r["own"] != "" and r["set"] + "/" + r["source"] in common["avif"]:
            pooled.setdefault(kind(r), []).append((int(r["own"]), jpeg_equal(curves[r["set"] + "/" + r["source"]],
                                                                              by_path[r["path"]])))
    print("\nAVIF by kind, every tool together: the number read (lowest to highest), the files, the 4:4:4 JPEG "
          "quality as close to the source (10th percentile / median / 90th)")
    for k, found in sorted(pooled.items()):
        found.sort()
        start = 0
        for i in range(1, len(found) + 1):
            if i == len(found) or found[i][0] > found[start][0] + 3:
                equal = sorted(e for _, e in found[start:i])
                tenth = statistics.quantiles(equal, n=10) if len(equal) > 1 else [equal[0]] * 9
                print(f"  {KINDS[k]:14} {found[start][0]:3} to {found[i - 1][0]:3}  {len(equal):4}  "
                      f"{tenth[0]:3.0f} / {statistics.median(equal):3.0f} / {tenth[8]:3.0f}")
                start = i


def along(points, x):
    """Along the points in order of x, level beyond their ends."""
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


def spread(values):
    return f"{min(values):g} / {statistics.median(values):g} / {max(values):g}"


def report(a):
    with open(a.table, encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    ending = lambda r: os.path.splitext(r["path"])[1].lower().lstrip(".")  # noqa: E731
    top = lambda r: "/".join(r["path"].split("/")[:2])  # noqa: E731
    print("Files, by folder and ending: all, read, not read, lossless")
    groups = {}
    for r in rows:
        groups.setdefault((top(r), ending(r)), []).append(r)
    for (folder, end), rs in sorted(groups.items()):
        read = [r for r in rs if r["read"] == "1"]
        print(f"  {folder:32} {end:5} {len(rs):6} {len(read):6} {len(rs) - len(read):6} "
              f"{sum(r['lossless'] == '1' for r in read):6}")

    print("\nKnown settings: files, lossless, the number read (lowest / median / highest), "
          "expected, within 2, within 5, blocks may differ")
    groups = {}
    for r in rows:
        if r["tool"] and r["read"] == "1":
            groups.setdefault((r["format"], r["tool"], r["codec"].split("-")[0], r["setting"]), []).append(r)
    for (fmt, tool, codec, setting), rs in sorted(groups.items()):
        lossy = [r for r in rs if r["lossless"] != "1" and r["own"] != ""]
        want = expected(tool, codec, setting) if fmt != "heic" else None
        line = f"  {fmt:5} {tool:9} {codec:11} {setting:8} {len(rs):5} {len(rs) - len(lossy):4}  "
        if lossy:
            own = [int(r["own"]) for r in lossy]
            line += f"{spread(own):18}"
            if want is not None:
                line += (f" {want:3}  {sum(abs(o - want) <= 2 for o in own) / len(own):5.0%} "
                         f"{sum(abs(o - want) <= 5 for o in own) / len(own):5.0%}")
            else:
                line += " " * 17
            line += f"  {sum(r['varies'] == '1' for r in lossy):5}"
        print(line)

    print("\nBy version, the settings that stand for a number: the median read")
    groups = {}
    for r in rows:
        if r["tool"] and r["read"] == "1" and r["lossless"] != "1" and r["own"] != "":
            groups.setdefault((r["format"], r["tool"], r["codec"].split("-")[0], r["setting"]), {}).setdefault(
                r["version"], []).append(int(r["own"]))
    for key, versions in sorted(groups.items()):
        cells = [f"{v}: {statistics.median(o):g}" for v, o in sorted(versions.items(), key=lambda kv: [
            int(p) if p.isdigit() else 0 for p in kv[0].split(".")])]
        print("  " + " ".join(key) + "  " + ", ".join(cells))

    print("\nNo known setting: lossy files read, the number (lowest / quartile / median / quartile / highest), blocks may differ")
    groups = {}
    for r in rows:
        if not r["tool"] and r["read"] == "1" and r["lossless"] != "1" and r["own"] != "":
            groups.setdefault((top(r), r["format"]), []).append(r)
    for (folder, fmt), rs in sorted(groups.items()):
        own = sorted(int(r["own"]) for r in rs)
        q = statistics.quantiles(own, n=4) if len(own) > 1 else [own[0]] * 3
        print(f"  {folder:32} {fmt:5} {len(own):6}  {own[0]} / {q[0]:g} / {q[1]:g} / {q[2]:g} / {own[-1]}"
              f"  {sum(r['varies'] == '1' for r in rs):6}")

    if a.scores:
        measured(a, rows)

    missing = [r for r in rows if r["read"] != "1"]
    print(f"\nNot read: {len(missing)}")
    for r in missing[:a.list]:
        print("  " + r["path"], r["format"])


def cases(a):
    """The table as compression_test's cases: what the core must say of
    each file if it reads as this reader does (the core's image type by
    the ending; lossy with the number, lossy without one where nothing
    was read, or lossless; and a lossy AVIF's kind)."""
    kinds = {".webp": 14, ".heic": 15, ".heif": 15, ".avif": 16}
    os.makedirs(a.folder, exist_ok=True)
    with open(a.table, encoding="utf-8") as f, open(os.path.join(a.folder, "cases.tsv"), "w", encoding="utf-8",
                                                    newline="\n") as out:
        count = 0
        for r in csv.DictReader(f, delimiter="\t"):
            lossless = r["read"] == "1" and r["lossless"] == "1"
            quality = int(r["own"]) if r["read"] == "1" and not lossless and r["own"] != "" else 0
            out.write(f"{r['path']}\t{kinds[os.path.splitext(r['path'])[1].lower()]}\t{4 if lossless else 1}\t{quality}\t0"
                      f"\t{kind(r)}\n")
            count += 1
    print(count, "cases in", a.folder)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("scan")
    s.add_argument("folder")
    s.add_argument("table")
    s.add_argument("--workers", type=int, default=8)
    s.add_argument("--again", action="store_true", help="read every file anew; the table before is kept as .old")
    r = sub.add_parser("report")
    r.add_argument("table")
    r.add_argument("--list", type=int, default=40, help="how many unread files to name")
    r.add_argument("--scores", help="the table score wrote, for the part measured against the sources")
    r.add_argument("--program", help="the checkout's CoreImageInfo.cs, to set its tables beside the measured values")
    m = sub.add_parser("score")
    m.add_argument("folder")
    m.add_argument("table")
    m.add_argument("scores")
    m.add_argument("--work", required=True, help="a scratch folder for the pictures compared")
    m.add_argument("--libjxl", required=True, help="the folder of ssimulacra2.exe")
    m.add_argument("--magick", default="magick", help="ImageMagick with libheif, which decodes the HEIC files")
    m.add_argument("--max-pixels", type=int, default=4500000)
    m.add_argument("--workers", type=int, default=6)
    c = sub.add_parser("cases")
    c.add_argument("table")
    c.add_argument("folder")
    a = ap.parse_args()
    {"scan": scan, "report": report, "cases": cases, "score": score}[a.command](a)


if __name__ == "__main__":
    main()
