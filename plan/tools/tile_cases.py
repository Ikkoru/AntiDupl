"""Does the core read what two files share bit for bit, and does it find the
pairs that share enough of it? (tasks.md, T56)

Makes a folder of pairs, each from a drawing of its own: an edit of a
part, strong and faint, small and over most of the picture; the same with
both files saved as JPEGs, in other pixel formats, and with transparency;
copies saved again, reduced, turned; two files of the same pixels; a
picture smaller than a tile; a picture with no detail. Searches it and
compares every pair's reading with exact_part.py's, which reads the same
two files in Python:

  PASS  the share of equal tiles and the largest difference are the same,
        and the marks they give (the GUI's ResultMarks) are the case's
  FAIL  anything else

Then, with the same build:
  * the pairs that share tiles whatever they score (--tile-pairs), for
    every algorithm at a low threshold: the result list must be the pairs
    the search finds without the option and, besides, every pair of one
    size that exact_part.py says shares TILE_PAIR_SHARE_MIN of its tiles,
    each once, with the difference a search at the highest threshold gives
    it where that search shows it;
  * --no-tiles: no pair may have a reading;
  * the list goes through a results file, which the search tool reads back
    and compares;
  * twice on one image database, the second time with every file locked
    against reading: the shares must come out of the database, and the
    largest difference, read from the files, be missing;
  * with every file open for reading in another program: the same readings;
  * with --older, on a database another build wrote before images had
    tiles: the same readings again, and once more on the database this
    build then saved.

    py -3 tile_cases.py <bin\\Release> <new scratch folder> [--older <bin\\Release>]
"""
import argparse
import contextlib
import csv
import ctypes
import itertools
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import exact_part as ep  # noqa: E402
import explained_cases as ec  # noqa: E402

SIZE = (720, 540)
PAIR_SHARE = 0.2                    # the core's TILE_PAIR_SHARE_MIN
LARGEST_SHARE = 0.5                 # the core's TILE_LARGEST_SHARE_MIN
LEVELS = 24                         # the GUI's ResultMarks.PART_LARGEST_MIN
ALGORITHMS = {0: "mean square", 1: "SSIM", 3: "local colour", 4: "Butteraugli", 5: "aligned Butteraugli"}
LOW = {0: 1, 1: 1, 3: 3, 4: 2, 5: 2}  # a threshold that leaves most edits out
HIGH = {0: 15}                        # the largest the core takes, where not ec.HIGHEST


def area(im, box, strength):
    """A box laid over the picture in a colour of its own."""
    over = im.copy()
    ImageDraw.Draw(over).rectangle(box, fill=(214, 60, 60))
    return Image.blend(im, over, strength)


def cases():
    """name -> (mark, [(file name, picture, save options), ...])"""
    made, seed = {}, itertools.count(300)
    png, jpg = {}, {"quality": 92, "subsampling": 0}

    def base(size=SIZE):
        return ec.original(next(seed)).resize(size, Image.LANCZOS)

    part, most = (200, 150, 330, 260), (0, 0, 560, 440)
    im = base()
    made["edit of a part"] = ("part", [("a.png", im, png), ("b.png", area(im, part, 0.8), png)])
    im = base()
    made["faint edit of a part"] = ("shared", [("a.png", im, png), ("b.png", area(im, part, 0.04), png)])
    im = base()
    made["soft edit of a part"] = ("part", [("a.png", im, png), ("b.png", area(im, part, 0.18), png)])
    im = base()
    made["edit of most"] = ("shared", [("a.png", im, png), ("b.png", area(im, most, 0.5), png)])
    im = base()
    made["edit of nearly all"] = ("", [("a.png", im, png), ("b.png", area(im, (0, 0, 719, 500), 0.5), png)])
    im = base()
    made["edit, both jpeg"] = ("part", [("a.jpg", im, jpg), ("b.jpg", area(im, part, 0.8), jpg)])
    im = base()
    made["copy as jpeg"] = ("", [("a.png", im, png), ("b.jpg", im, jpg)])
    im = base()
    made["same pixels"] = ("", [("a.png", im, {"compress_level": 1}), ("b.png", im, {"compress_level": 9})])
    im = base()
    made["reduced"] = ("", [("a.png", im, png), ("b.png", im.resize((640, 480), Image.LANCZOS), png)])
    im = base((576, 576))
    made["mirrored"] = ("", [("a.png", im, png), ("b.png", im.transpose(Image.FLIP_LEFT_RIGHT), png)])
    im = base().convert("L")
    made["grey against colour"] = ("part", [("a.png", im, png), ("b.png", area(im.convert("RGB"), part, 0.8), png)])
    im = base().quantize(200)
    made["palette against bmp"] = ("part", [("a.png", im, png), ("b.bmp", area(im.convert("RGB"), part, 0.8), png)])

    # Transparency: the drawing on a transparent ground. An edit under fully
    # transparent pixels is not one anybody sees.
    im = base().convert("RGBA")
    alpha = Image.new("L", SIZE, 0)
    ImageDraw.Draw(alpha).ellipse([60, 40, 660, 500], fill=255)
    im.putalpha(alpha)
    edited = area(im.convert("RGB"), part, 0.8).convert("RGBA")
    edited.putalpha(alpha)
    made["edit, transparent ground"] = ("part", [("a.png", im, png), ("b.png", edited, png)])
    hidden = np.asarray(im).copy()
    hidden[hidden[..., 3] == 0, :3] = 90
    made["edit under transparent pixels"] = ("", [("a.png", im, png), ("b.png", Image.fromarray(hidden), png)])

    im = base().crop((200, 150, 260, 210))
    made["smaller than a tile"] = ("", [("a.png", im, png), ("b.png", area(im, (10, 10, 30, 30), 0.8), png)])
    flat = Image.new("RGB", SIZE, (203, 210, 190))
    made["no detail"] = ("", [("a.png", flat, png), ("b.png", Image.blend(flat, Image.new("RGB", SIZE), 0.02), png)])
    return made


def run(dll, user, folder, algorithm, threshold, tsv, extra=()):
    r = subprocess.run([sys.executable, ec.TOOL, dll, user, folder, "--algorithm", str(algorithm), "--threshold", str(threshold),
                        "--paths", "--min-size", "1", "--any-ratio", "--tsv", tsv, *extra], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    with open(tsv, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    if rows and "tiles" not in rows[0]:
        sys.exit("core_search.py writes no tile reading")
    found = {}
    for row in rows:
        key = frozenset((row["first"], row["second"]))
        if key in found:
            print(f"FAIL  {label(key)} is in the results twice")
            found["twice"] = True
        found[key] = (float(row["difference"]), float(row["tiles"] or 0), int(row["largest"] or 0), int(row["transform"]))
    return found


@contextlib.contextmanager
def opened(files, share):
    """The files open for reading, others allowed what share says."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                                     ctypes.c_uint32, ctypes.c_void_p]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    generic_read, open_existing = 0x80000000, 3
    handles = [kernel32.CreateFileW(f, generic_read, share, None, open_existing, 0, None) for f in files]
    if ctypes.c_void_p(-1).value in handles:
        sys.exit("a case file can't be opened")
    try:
        yield
    finally:
        for h in handles:
            kernel32.CloseHandle(h)


def label(key):
    return " | ".join("/".join(p.replace("\\", "/").split("/")[-2:]) for p in sorted(key))


def mark(share, largest):
    if share >= LARGEST_SHARE and largest >= LEVELS:
        return "part"
    return "shared" if PAIR_SHARE <= share < 1 else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dll_dir")
    ap.add_argument("out")
    ap.add_argument("--older")
    args = ap.parse_args()
    if os.path.exists(args.out):
        sys.exit("give a folder that doesn't exist yet")
    root = os.path.abspath(os.path.join(args.out, "cases"))
    made = cases()
    files = []
    for name, (_, pictures) in made.items():
        os.makedirs(os.path.join(root, name))
        for file, picture, how in pictures:
            path = os.path.join(root, name, file)
            picture.save(path, **how)
            files.append(path)
    failures = 0

    def check(ok, text):
        nonlocal failures
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {text}")

    def out(name):
        return os.path.join(args.out, name)

    # What Python reads of every two files of one size.
    pixels = {path: ep.load(path) for path in files}
    expected = {}
    for a, b in itertools.combinations(files, 2):
        if pixels[a].shape == pixels[b].shape:
            reading = ep.reading(pixels[a], pixels[b])
            share = 0.0 if reading["note"] == "identical" else reading["tile_exact"] or 0.0
            expected[frozenset((a, b))] = (share, reading.get("max", 0) if share >= LARGEST_SHARE else 0)

    shown = run(args.dll_dir, out("user"), root, 1, ec.HIGHEST, out("shown.tsv"), ["--save-results", out("shown.adr")])
    check("twice" not in shown, f"at the highest threshold: {len(shown)} pairs, each once")
    for name, (wanted, pictures) in made.items():
        if name == "mirrored":
            continue
        key = frozenset(os.path.join(root, name, p[0]) for p in pictures)
        if key not in shown:
            check(False, f"{name:30} not in the results")
            continue
        _, share, largest, _ = shown[key]
        e_share, e_largest = expected.get(key, (0.0, 0))
        check(abs(share - e_share) < 1e-5 and largest == e_largest and mark(share, largest) == wanted,
              f"{name:30} shares {share:.4f}, largest {largest:3}: {mark(share, largest) or 'no mark'}"
              + ("" if abs(share - e_share) < 1e-5 and largest == e_largest else f" (Python reads {e_share:.4f}, {e_largest})")
              + ("" if mark(share, largest) == wanted else f" (wanted: {wanted or 'no mark'})"))
    wrong = [k for k, v in shown.items() if k != "twice" and v[3] == 0
             and (abs(v[1] - expected.get(k, (0, 0))[0]) >= 1e-5 or v[2] != expected.get(k, (0, 0))[1])]
    check(not wrong, f"all {len(shown)} pairs read as in Python" + "".join(f"\n      {label(k)} {shown[k]}" for k in wrong[:5]))

    turned = run(args.dll_dir, out("user-turned"), root, 1, 1, out("turned.tsv"), ["--transformed"])
    key = frozenset(os.path.join(root, "mirrored", p) for p in ("a.png", "b.png"))
    check(key in turned and turned[key][3] != 0 and turned[key][1] == 0, "a mirrored copy is found and has no reading")

    off = run(args.dll_dir, out("user-off"), root, 1, ec.HIGHEST, out("off.tsv"), ["--no-tiles"])
    check(set(off) == set(shown) and not any(v[1] or v[2] for v in off.values()), "--no-tiles: the same pairs, none with a reading")

    must = {k for k, (share, _) in expected.items() if share >= PAIR_SHARE}
    for algorithm, name in ALGORITHMS.items():
        user = out(f"user-{algorithm}")
        low = run(args.dll_dir, user, root, algorithm, LOW[algorithm], out(f"low-{algorithm}.tsv"))
        high = run(args.dll_dir, user, root, algorithm, HIGH.get(algorithm, ec.HIGHEST), out(f"high-{algorithm}.tsv"),
                   ["--no-explain"] if algorithm > 3 else [])
        both = run(args.dll_dir, user, root, algorithm, LOW[algorithm], out(f"both-{algorithm}.tsv"), ["--tile-pairs"])
        added = must - set(low)
        check("twice" not in both and set(both) == set(low) | must and added,
              f"{name}: {len(low)} pairs at {LOW[algorithm]}, {len(added)} more share tiles, {len(both)} with --tile-pairs")
        moved = [k for k in set(both) & set(low) if both[k] != low[k]]
        check(not moved, f"{name}: the pairs under the threshold read the same with the option")
        compared = [k for k in added & set(both) if k in high]
        other = [k for k in compared if abs(both[k][0] - high[k][0]) > 1e-6]
        check(not other and compared, f"{name}: {len(compared)} of the added pairs have the difference the highest threshold shows"
              + "".join(f"\n      {label(k)} {both[k][0]} {high[k][0]}" for k in other[:5]))

    share_read = 1
    with opened(files, share_read):
        found = run(args.dll_dir, out("user-read"), root, 1, ec.HIGHEST, out("read.tsv"))
    check(found == shown, "every file open in another program: the same results")

    # A second search with the records of the first.
    for title, first in [("this build's database", args.dll_dir)] + ([("an older build's database", args.older)] if args.older else []):
        user = out("user-db-" + ("own" if first == args.dll_dir else "older"))
        begun = run(first, user, root, 1, ec.HIGHEST, out("db-first.tsv"), ["--use-db"])
        if first != args.dll_dir and any(v[1] for v in begun.values()):
            sys.exit("the older build reads tiles itself: it tests nothing")
        for again in ("", ", and once more"):
            found = run(args.dll_dir, user, root, 1, ec.HIGHEST, out("db.tsv"), ["--use-db"])
            check({k: v[1:] for k, v in found.items()} == {k: v[1:] for k, v in shown.items()}, f"on {title}{again}: the same readings")
        with opened(files, 0):
            found = run(args.dll_dir, user, root, 1, ec.HIGHEST, out("locked.tsv"), ["--use-db"])
        check({k: v[1] for k, v in found.items()} == {k: v[1] for k, v in shown.items()} and not any(v[2] for v in found.values()),
              f"on {title}, every file locked: the same shares, no largest difference")
    print("all passed" if not failures else f"{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
