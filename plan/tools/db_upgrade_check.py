"""Does a build read files again that an older build's image database
holds wrongly?

A loader fix changes nothing for a file whose record is in the image
database: the record's thumbnails are reused, and a file recorded as
unreadable is never tried again. A build that fixes a loader must make
such records stale on loading (adFileStream.cpp, by FILE_VERSION).

Makes two pairs, each a picture and the same pixels in a format an older
build read wrongly or not at all (a 24-bit TGA; an animated WebP against
a PNG of its first frame), searches them with the older build and the
image database on, then with the newer build on the same database.

  PASS  the newer build pairs the two at a difference of 0
  FAIL  it does not: the older build's record was kept

    py -3 db_upgrade_check.py <older bin\\Release> <newer bin\\Release> <new scratch folder>
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import animation_cases  # noqa: E402
import tga_cases  # noqa: E402

TOOL = os.path.join(HERE, "core_search.py")
LIMIT = 0.001


def search(build, user, folder):
    """The folder's pair's difference, or None for no pair."""
    r = subprocess.run([sys.executable, TOOL, build, user, folder, "--threshold", "15", "--use-db"],
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    m = re.search(r"^(\S+)  shows", r.stdout, re.M)
    return float(m.group(1)) if m else None


def main():
    older, newer, out = sys.argv[1:4]
    if os.path.exists(out):
        sys.exit("give a folder that doesn't exist yet")
    cases = {}
    d = cases["tga"] = os.path.join(out, "cases", "tga")
    os.makedirs(d)
    im = tga_cases.drawing(7)
    im.save(os.path.join(d, "ref.bmp"))
    im.save(os.path.join(d, "case.tga"))
    d = cases["animated webp"] = os.path.join(out, "cases", "webp")
    os.makedirs(d)
    frames = animation_cases.frames(1)
    frames[0].save(os.path.join(d, "a.webp"), save_all=True, append_images=frames[1:], duration=100, loop=0, lossless=True)
    frames[0].save(os.path.join(d, "b.png"))
    failures = 0
    for name, folder in cases.items():
        user = os.path.join(out, "user-" + os.path.basename(folder))
        os.makedirs(user)
        before = search(older, user, folder)
        after = search(newer, user, folder)
        ok = after is not None and after < LIMIT
        failures += not ok
        said = lambda v: "no pair" if v is None else f"{v:.6f}"  # noqa: E731
        print(f"{'PASS' if ok else 'FAIL'}  {name:14} older build: {said(before)}; newer build on its database: {said(after)}")
        if before is not None and before < LIMIT:
            print(f"      the older build reads this file right: the case tests nothing for it")
    print("all passed" if not failures else f"{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
