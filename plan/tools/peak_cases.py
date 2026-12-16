"""Does the Butteraugli search read where a pair's difference sits, and
does the reading tell a small edit from what saving a copy leaves?
(plan/10-explained-residual-core.md, the peak mark)

Makes, each from a drawing of its own so that no case pairs with another,
a folder per case with the two pictures compared: copies saved the ways a
copy is (reduced, to under the working size and to over it, blurred,
sharpened, brighter, as a JPEG) and small edits (a shape, lines of text,
a recoloured area; on the picture itself, on a reduced copy and on a
sharpened one). Searches them at the highest
threshold the core takes, so that every pair is in the results by its
plain score, and reads each pair's peak.

  PASS  a copy whose peak is at or under the mark's limit for its score
        (explained_peak.marked; no mark), an edit whose peak is over it
        (marked)
  FAIL  a copy marked, an edit not marked

Listed with their reading, not tested:
  * an edit so faint that alone, on the unprocessed picture, it scores
    under EDIT_ALONE: it can sink into what a sharpening or a resize
    leaves of the picture, and the reading then does not see it;
  * a copy with a colour shift (brighter): only a filter is fitted before
    the reading, so a shift's leftovers count, and where it clips they
    are a peak.

Then three more searches:
  * at --threshold, where the pairs over it are explained and get their
    reading from the explanation: every pair in both searches must read
    the same;
  * with --no-peak: no pair may have a reading;
  * the first search's list goes through a results file, which the search
    tool reads back and compares.

And the aligned search (algorithm 5) on the same cases with the second
picture cut down by CUT, so that only an alignment lays the two over each
other: the same test, on the reading taken from the files laid over each
other. A part cut out unchanged must read 0: laid on whole pixels, it is
the same bytes.

    py -3 peak_cases.py <bin\\Release> <new scratch folder> [--threshold 8]
"""
import argparse
import csv
import io
import os
import subprocess
import sys

from PIL import Image, ImageEnhance, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import explained_cases as ec  # noqa: E402
import explained_peak as ep  # noqa: E402

EDIT_ALONE = 6.0
# The shares of the second picture cut off left, top, right and bottom.
CUT = (0.07, 0.11, 0.02, 0.03)
VARIANTS = ("-reduced", "-sharpened", "-both-large")
# A copy's size over the search's working size (--butteraugli-size 768),
# as the original's is: both working images are then reductions.
LARGE = (1000, 750)


def jpeg(im, quality):
    data = io.BytesIO()
    im.save(data, "JPEG", quality=quality, subsampling=0)
    return Image.open(io.BytesIO(data.getvalue())).convert("RGB")


def cases():
    """name -> (kind, first picture, second picture), each from its own
    drawing."""
    made = {}
    seed = [100]

    def add(name, kind, make):
        seed[0] += 1
        im = ec.original(seed[0])
        base = im.resize(ec.BASE, Image.LANCZOS)
        made[name] = (kind, *make(im, base))

    def sharp(base):
        return base.filter(ImageFilter.UnsharpMask(radius=1.0, percent=80, threshold=0))

    add("copy-lanczos", "copy", lambda im, base: (im, im.resize(ec.SMALL, Image.LANCZOS)))
    add("copy-bicubic", "copy", lambda im, base: (im, im.resize(ec.SMALL, Image.BICUBIC)))
    add("copy-blurred", "copy", lambda im, base: (base, base.filter(ImageFilter.GaussianBlur(0.9))))
    add("copy-sharpened", "copy", lambda im, base: (base, sharp(base)))
    add("copy-brighter", "shifted", lambda im, base: (base, ImageEnhance.Brightness(base).enhance(1.05)))
    add("copy-jpeg-90", "copy", lambda im, base: (base, jpeg(base, 90)))
    add("copy-lanczos-jpeg-90", "copy", lambda im, base: (im, jpeg(im.resize(ec.SMALL, Image.LANCZOS), 90)))
    for name, edit, strengths in (("shape", ec.with_shape, (0.05, 0.1, 0.2, 0.4)), ("text", ec.with_text, (0.05, 0.1, 0.2, 0.4)),
                                  ("recoloured", ec.recoloured, (0.03, 0.05, 0.1, 0.2))):
        for strength in strengths:
            tag = f"edit-{name}-{round(strength * 100):03d}"
            add(tag, "edit", lambda im, base, e=edit, s=strength: (base, e(base, s)))
            add(tag + "-reduced", "edit",
                lambda im, base, e=edit, s=strength: (im, e(im.resize(ec.SMALL, Image.LANCZOS), s)))
            add(tag + "-sharpened", "edit", lambda im, base, e=edit, s=strength: (base, e(sharp(base), s)))
    add("copy-lanczos-both-large", "copy", lambda im, base: (im, im.resize(LARGE, Image.LANCZOS)))
    add("copy-bicubic-both-large", "copy", lambda im, base: (im, im.resize(LARGE, Image.BICUBIC)))
    add("copy-lanczos-jpeg-90-both-large", "copy", lambda im, base: (im, jpeg(im.resize(LARGE, Image.LANCZOS), 90)))
    add("edit-shape-020-both-large", "edit",
        lambda im, base: (im, ec.with_shape(im.resize(LARGE, Image.LANCZOS), 0.2)))
    add("edit-text-020-both-large", "edit",
        lambda im, base: (im, ec.with_text(im.resize(LARGE, Image.LANCZOS), 0.2)))
    return made


def cropped(im):
    w, h = im.size
    return im.crop((round(w * CUT[0]), round(h * CUT[1]), w - round(w * CUT[2]), h - round(h * CUT[3])))


def search(dll, user, folder, threshold, tsv, extra=(), algorithm=4):
    """Each case's (difference, plain difference or None, peak)."""
    os.makedirs(user)
    r = subprocess.run([sys.executable, ec.TOOL, dll, user, folder, "--algorithm", str(algorithm), "--butteraugli-size", "768",
                        "--threshold", str(threshold), "--paths", "--tsv", tsv, *extra], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    found = {}
    for row in csv.DictReader(open(tsv, encoding="utf-8", newline=""), delimiter="\t"):
        a, b = os.path.dirname(row["first"]), os.path.dirname(row["second"])
        if a != b:
            sys.exit(f"two cases paired with each other: {a} | {b}")
        if "peak" not in row:
            sys.exit("this build has no peak reading")
        found[os.path.basename(a)] = (float(row["difference"]), float(row["plain"]) if row["plain"] else None,
                                      float(row["peak"] or 0))
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dll_dir")
    ap.add_argument("out")
    ap.add_argument("--threshold", type=float, default=8.0)
    args = ap.parse_args()
    if os.path.exists(args.out):
        sys.exit("give a folder that doesn't exist yet")
    made = cases()
    root, cut = os.path.join(args.out, "cases"), os.path.join(args.out, "cut")
    # A part cut out of the drawing unchanged, in place of the reduced copy:
    # of the full drawing, so that the two working images are reductions
    # on grids of their own and score over the floor of the reading.
    cuts = dict(made)
    drawing = cuts.pop("copy-lanczos")[1]
    cuts["copy-unchanged"] = ("copy", drawing, drawing)
    for folder, pictures in ((root, made), (cut, cuts)):
        for name, (_, first, second) in pictures.items():
            d = os.path.join(folder, name)
            os.makedirs(d)
            first.save(os.path.join(d, "a.png"))
            (second if folder == root else cropped(second)).save(os.path.join(d, "b.png"))

    def out(name):
        return os.path.join(args.out, name)

    plain = search(args.dll_dir, out("user-plain"), root, ec.HIGHEST, out("plain.tsv"),
                   ["--save-results", out("plain.adr")])
    aligned = search(args.dll_dir, out("user-cut"), cut, ec.HIGHEST, out("cut.tsv"), ["--any-ratio"], 5)
    failures = tested = 0
    if aligned.get("copy-unchanged", (0, 0, 1))[2] != 0:
        failures += 1
        print("FAIL  a part cut out unchanged:", aligned.get("copy-unchanged", "no pair"))
    for name, kind, label, found in [(n, c[0], n, plain) for n, c in made.items()] + \
            [(n, c[0], "cut " + n, aligned) for n, c in cuts.items()]:
        if name not in found:
            print(f"----  {label:30} no pair at the highest threshold: not tested")
            continue
        score, _, peak = found[name]
        if kind == "shifted":
            print(f"----  {label:30} score {score:6.2f}, peak {peak:6.2f}, a colour shift: not tested")
            continue
        alone = next((name[:-len(tag)] for tag in VARIANTS if name.endswith(tag)), name)
        if kind == "edit" and plain.get(alone, (0,))[0] < EDIT_ALONE:
            print(f"----  {label:30} score {score:6.2f}, peak {peak:6.2f}, the edit alone scores "
                  f"{plain.get(alone, (0,))[0]:.2f}: not tested")
            continue
        tested += 1
        ok = ep.marked(score, peak) == (kind == "edit")
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {label:30} score {score:6.2f}, peak {peak:6.2f}")

    shown = search(args.dll_dir, out("user"), root, args.threshold, out("shown.tsv"))
    explained = 0
    for name, (score, before, peak) in shown.items():
        explained += before is not None
        if abs(peak - plain[name][2]) > 1e-6:
            failures += 1
            print(f"FAIL  {name:30} peak {peak:.6f} at threshold {args.threshold:g}"
                  f"{' (explained)' if before is not None else ''}, {plain[name][2]:.6f} at the highest")
    print(f"at threshold {args.threshold:g}: {len(shown)} pairs, {explained} of them explained")
    if not explained:
        failures += 1
        print("FAIL  no pair was explained there: the reading that comes with an explanation is not tested")

    off = search(args.dll_dir, out("user-off"), root, ec.HIGHEST, out("off.tsv"), ["--no-peak"])
    read = [name for name, (_, _, peak) in off.items() if peak > 0]
    if read or len(off) != len(plain):
        failures += 1
        print(f"FAIL  with the reading off: {len(off)} pairs, {len(read)} with a reading")
    print(f"{tested} tested;", "all passed" if not failures else f"{failures} FAILED")
    return 1 if failures or not tested else 0


if __name__ == "__main__":
    raise SystemExit(main())
