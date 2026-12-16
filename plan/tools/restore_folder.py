"""Restores every JPEG of a folder and saves each as a PNG.

    <torch python> -I -B restore_folder.py <folder> --out DIR [--suffix TEXT]
        --with fbcnn|swinir|jpegqs [--hold file|encoder|none] [--model 10|20|30|40]
        --jpegcoef EXE [--jpegqs EXE] [--models DIR] [--pylib DIR] [--again]

The restorers and --hold are restore_compare.py's. Takes the .jpg, .jpeg,
.jfif and .jpe files of the folder itself, not of its subfolders, and
writes "<name><suffix>.png"; two files that differ only in the extension
keep it in the name. The colour profile, the EXIF data and the resolution
go along, so the PNG is shown as the JPEG is. The network is loaded once
for all files. A PNG that is there already is left alone (--again makes
it anew), and a file that fails is reported and the rest goes on.
"""
import argparse
import collections
import os
import sys
import tempfile
import time

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import restore_compare as rc  # noqa: E402

ENDINGS = (".jpg", ".jpeg", ".jfif", ".jpe")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--out", required=True)
    ap.add_argument("--suffix", default="")
    ap.add_argument("--again", action="store_true")
    rc.add_restorer_options(ap)
    a = ap.parse_args()
    a.jpegcoef = os.path.abspath(a.jpegcoef)
    files = sorted((e.name for e in os.scandir(a.folder) if e.is_file() and e.name.lower().endswith(ENDINGS)), key=str.lower)
    if not files:
        print("No JPEG files in", os.path.abspath(a.folder))
        return 0
    os.makedirs(a.out, exist_ok=True)
    stems = collections.Counter(os.path.splitext(n)[0].lower() for n in files)
    restore, failed = rc.Restorer(a), 0
    for i, name in enumerate(files, 1):
        stem = os.path.splitext(name)[0]
        target = os.path.join(a.out, (name if stems[stem.lower()] > 1 else stem) + a.suffix + ".png")
        print(f"{i}/{len(files)}  {name}", flush=True)
        if os.path.exists(target) and not a.again:
            print("      is there already")
            continue
        start, source = time.time(), os.path.join(a.folder, name)
        try:
            with Image.open(source) as im:
                if im.mode not in ("RGB", "L"):
                    raise ValueError(f"a {im.mode} JPEG: only YCbCr and grey ones are restored")
                extra = {k: im.info[k] for k in ("icc_profile", "exif", "dpi") if im.info.get(k)}
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
                picture = restore(source, work)
            # Under another name until it is whole: a stopped run leaves no half PNG.
            Image.fromarray(picture).save(target + ".part", "PNG", **extra)
            os.replace(target + ".part", target)
            print(f"      {time.time() - start:.1f} s")
        except Exception as e:  # noqa: BLE001 - one bad file must not stop the folder
            failed += 1
            print(f"      FAILED: {e}")
    print(f"Done: {len(files) - failed} of {len(files)} files in", os.path.abspath(a.out))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
