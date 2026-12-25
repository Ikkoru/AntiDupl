"""Writes the folders the UI checks search, for ui_checks.ps1: every
picture is drawn here or by the case generators beside it, so no check
needs pictures from elsewhere. One subfolder per input:

  aligned      ui_aligned_check: a drawing and its left 55 %, proportions
               far apart, which only the aligned search pairs
  alignedover  ui_aligned_pairs_check: a drawing and a recoloured crop of
               it with lettering over it (aligned_cases.py's), which
               lines up and scores far over any threshold
  declog       ui_decision_log_check: three copies of one drawing
  explained    ui_explained_check: explained_cases.py's copy-sharpened
  peak         ui_explained_check -Reading peak and -Algorithm
               ButteraugliAligned: peak_cases.py's edit-shape-010 in cases\\,
               and copy-sharpened and edit-shape-010 cut down in cut\\
  tiles        ui_variant_marks_check: tile_cases.py's cases\\
  listtext     ui_list_text_check: make_list_text_pairs.py's pairs
  anim         ui_animation_sync_check: make_animation_pair.py's large, fast
               pair (the one a build playing each picture on its own clock
               fails)
  optbugs      ui_options_bugs_check: copies of one drawing in a\\ and b\\,
               more than the three pairs the results limit needs
  preview      ui_preview_check: one drawing at three sizes and
               proportions, in one\\ and two\\
  results      ui_results_list_check: copies of drawings under long folder
               names, enough rows for the list to scroll both ways
  restore      ui_restore_check: four drawings of 620 px and more
  picmarks     ui_picture_marks_check: two drawings, each beside itself
               enlarged 1.5 times; no drawing scores as an AI upscale, so
               the marks AI and AI? show only on pictures given by hand

The case generators' own core tests are not run: only their pictures are
written.

    py -3 ui_check_inputs.py <new folder> [--only name,name]
"""
import argparse
import os
import shutil
import subprocess
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import explained_cases as ec  # noqa: E402


def drawing(seed, size=None):
    im = ec.original(seed)
    return im.resize(size, Image.LANCZOS) if size else im


def write_case(folder, first, second):
    os.makedirs(folder)
    first.save(os.path.join(folder, "a.png"))
    second.save(os.path.join(folder, "b.png"))


def aligned(out):
    os.makedirs(out)
    im = drawing(21)
    im.save(os.path.join(out, "full.png"))
    im.crop((0, 0, round(im.width * 0.55), im.height)).save(os.path.join(out, "crop.png"))


def alignedover(out):
    import aligned_cases as ac
    os.makedirs(out)
    im = drawing(21)
    im.save(os.path.join(out, "full.png"))
    ac.recoloured(im.crop(ac.crop_box(im))).save(os.path.join(out, "crop.png"))


def copies(out, im, names):
    os.makedirs(out, exist_ok=True)
    for name in names:
        im.save(os.path.join(out, name))


def declog(out):
    copies(out, drawing(22, (800, 600)), [f"pic-{n}.png" for n in (1, 2, 3)])


def explained(out):
    _, first, second = ec.cases()["copy-sharpened"]
    write_case(os.path.join(out, "cases", "copy-sharpened"), first, second)


def peak(out):
    import peak_cases as pc
    made = pc.cases()
    _, first, second = made["edit-shape-010"]
    write_case(os.path.join(out, "cases", "edit-shape-010"), first, second)
    for name in ("copy-sharpened", "edit-shape-010"):
        _, first, second = made[name]
        write_case(os.path.join(out, "cut", name), first, pc.cropped(second))


def tiles(out):
    import tile_cases as tc
    for name, (_, pictures) in tc.cases().items():
        os.makedirs(os.path.join(out, "cases", name))
        for file, picture, how in pictures:
            picture.save(os.path.join(out, "cases", name, file), **how)


def tool(script, *args):
    subprocess.run([sys.executable, os.path.join(HERE, script), *args], check=True, stdout=subprocess.DEVNULL)


def listtext(out):
    tool("make_list_text_pairs.py", out)


def anim(out):
    tool("make_animation_pair.py", out, "--small", "1500", "--large", "3000", "--frames", "60", "--block", "12",
         "--delay", "20")


def optbugs(out):
    im = drawing(23, (640, 480))
    copies(os.path.join(out, "a"), im, ["one.png", "two.png"])
    copies(os.path.join(out, "b"), im, ["one.png", "two.png"])


def preview(out):
    im = drawing(24)
    copies(os.path.join(out, "one"), im.resize((800, 600), Image.LANCZOS), ["pic.png"])
    copies(os.path.join(out, "two"), im.resize((400, 320), Image.LANCZOS), ["pic.png"])
    copies(os.path.join(out, "two"), im.resize((640, 400), Image.LANCZOS), ["pic-b.png"])


def results(out):
    # Three copies of each drawing: three pairs a drawing, in folders whose
    # names make the path columns wide.
    for n in range(12):
        im = drawing(30 + n, (480, 360))
        for k in range(3):
            copies(os.path.join(out, f"a folder with a long name to widen the path column {k}"), im,
                   [f"drawing number {n:02d}.png"])


def restore(out):
    os.makedirs(out)
    for n in range(4):
        drawing(50 + n).save(os.path.join(out, f"drawing-{n}.png"))


def picmarks(out):
    for n in range(2):
        im = drawing(60 + n)
        copies(out, im, [f"drawing-{n}.png"])
        copies(out, im.resize((im.width * 3 // 2, im.height * 3 // 2), Image.BICUBIC), [f"drawing-{n}-large.png"])


MAKERS = {f.__name__: f for f in (aligned, alignedover, declog, explained, peak, tiles, listtext, anim, optbugs, preview,
                                   results, restore, picmarks)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--only", help="comma-separated subfolder names")
    args = ap.parse_args()
    names = args.only.split(",") if args.only else list(MAKERS)
    unknown = [n for n in names if n not in MAKERS]
    if unknown:
        sys.exit(f"no input named {', '.join(unknown)}; there are {', '.join(MAKERS)}")
    os.makedirs(args.out, exist_ok=True)
    for name in names:
        target = os.path.join(args.out, name)
        if os.path.exists(target):
            sys.exit(f"exists already: {target}")
        # Written beside the target and renamed when complete, so that an
        # interrupted run leaves no half-made folder under the input's name.
        part = target + ".part"
        if os.path.exists(part):
            shutil.rmtree(part)
        MAKERS[name](part)
        os.rename(part, target)
        print(name)


if __name__ == "__main__":
    main()
