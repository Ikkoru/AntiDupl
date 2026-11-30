"""Checks the core's adLineDetail (T68, the upscale mark) against the
study's line_detail (study_metrics.py) on the pairs it was measured on:
upscale_grid.py's grid (each study original's smaller copy against its
genuine larger reduction or an upscale of it by a known kernel, as PNG,
q90 and q75) and, with --tumblr, the Tumblr run's judged pairs
(upscale_check.py's table). Per pair: both values, and whether both
call it blown up (under 0.865). Prints the disagreements and a summary.

    py -3 line_detail_check.py <bin\\Release> <grid work folder> <upscale-grid.tsv>
        [--tumblr <upscale-check-tumblr.txt> <tumblr run folder>]
"""
import argparse
import csv
import ctypes
import os
import re

from PIL import Image

Image.MAX_IMAGE_PIXELS = None
UPSCALED = 0.865


class Bitmap(ctypes.Structure):
    _fields_ = [("width", ctypes.c_uint32), ("height", ctypes.c_uint32), ("stride", ctypes.c_int32),
                ("format", ctypes.c_int32), ("data", ctypes.c_void_p)]


def bitmap(path):
    im = Image.open(path).convert("RGBA")
    raw = im.tobytes("raw", "BGRA")
    buf = ctypes.create_string_buffer(raw, len(raw))
    return Bitmap(im.width, im.height, im.width * 4, 1, ctypes.cast(buf, ctypes.c_void_p)), buf


def core_line_detail(dll, a, b):
    ba, keep_a = bitmap(a)
    bb, keep_b = bitmap(b)
    ratio, aligned = ctypes.c_double(), ctypes.c_int32()
    err = dll.adLineDetail(ctypes.byref(ba), ctypes.byref(bb), ctypes.byref(ratio), ctypes.byref(aligned))
    if err:
        raise RuntimeError(f"adLineDetail: error {err} on {a}")
    return ratio.value, bool(aligned.value)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bin")
    ap.add_argument("work")
    ap.add_argument("grid")
    ap.add_argument("--tumblr", nargs=2)
    a = ap.parse_args()
    os.add_dll_directory(os.path.abspath(a.bin))
    dll = ctypes.CDLL(os.path.join(a.bin, "AntiDupl.dll"))
    rows = []
    for r in csv.DictReader(open(a.grid, encoding="utf-8"), delimiter="\t"):
        small = os.path.join(a.work, f"{r['case']}-{r['factor']}-small.png")
        x = os.path.join(a.work, f"{r['case']}-{r['factor']}-{r['kind']}-{r['post']}" + (".png" if r["post"] == "png" else ".jpg"))
        if not (os.path.isfile(small) and os.path.isfile(x)):
            continue
        core, aligned = core_line_detail(dll, small, x)
        rows.append(("grid", f"{r['case']} {r['factor']}x {r['kind']} {r['post']}", r["kind"] == "genuine",
                     float(r["line_detail"]), core, aligned))
    if a.tumblr:
        table, run = a.tumblr
        for line in open(table, encoding="utf-8"):
            m = re.match(r"\s*(\d+)\s+(\w+)\s+(\w+)\s+([\d.]+)\s+([\d.]+)", line)
            if not m:
                continue
            pair, decision, kept, scale, python = m.groups()
            files = sorted(f for f in os.listdir(os.path.join(run, "pairs", pair)) if not f.endswith(".txt"))
            if len(files) < 2:
                continue
            core, aligned = core_line_detail(dll, os.path.join(run, "pairs", pair, files[0]), os.path.join(run, "pairs", pair, files[1]))
            rows.append(("tumblr", f"pair {pair} ({decision}, kept {kept})", kept != "larger" and decision != "deleted",
                         float(python), core, aligned))
    agree = 0
    for group, name, genuine, python, core, aligned in rows:
        same = (python < UPSCALED) == (core < UPSCALED)
        agree += same
        if not same or abs(python - core) > 0.1:
            print(f"{'DIFFERS' if not same else 'apart  '} {group:6} {name:40} python {python:.3f}  core {core:.3f}  aligned {aligned}")
    print(f"{agree} of {len(rows)} pairs called the same (under {UPSCALED} or not)")
    for group in ("grid", "tumblr"):
        g = [r for r in rows if r[0] == group]
        if g:
            d = sorted(abs(r[3] - r[4]) for r in g)
            print(f"{group}: {len(g)} pairs, |python - core| median {d[len(d) // 2]:.3f}, max {d[-1]:.3f}")
    grid = [r for r in rows if r[0] == "grid"]
    if grid:
        gen = [r[4] for r in grid if r[2]]
        up = [r for r in grid if not r[2]]
        print(f"core on the grid: genuine {min(gen):.2f}-{max(gen):.2f}, flagged {sum(c < UPSCALED for c in gen)} of {len(gen)}; "
              f"upscales flagged {sum(r[4] < UPSCALED for r in up)} of {len(up)}")


if __name__ == "__main__":
    main()
