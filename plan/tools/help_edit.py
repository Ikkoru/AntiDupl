"""Replaces text in the help pages (docs/data/help) without touching
their bytes otherwise: the English pages are ISO-8859-1 and the Russian
ones UTF-8, all with CRLF line ends, which an editor's rewrite loses.

    py -3 help_edit.py <edits.py> [values ...]

<edits.py> is a Python file that sets EDITS, a dict from a page's path
under docs/data/help (english/table.html) to a list of (old, new, count):
old must be in the page exactly count times, and every one is replaced.
Line ends inside old and new are written \\r\\n. The values after the file
are its sys.argv[1:]. Each page is written after each replacement, so a
count that does not hold stops the run with the earlier ones in place and
says which text it was.
"""
import os
import runpy
import sys

HELP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "docs", "data", "help")


def encoding_of(page):
    return "latin-1" if page.replace("\\", "/").startswith("english/") else "utf-8"


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.argv = sys.argv[1:]
    edits = runpy.run_path(sys.argv[0])["EDITS"]
    for page, pairs in edits.items():
        path = os.path.join(HELP, page)
        with open(path, encoding=encoding_of(page), newline="") as f:
            text = f.read()
        for old, new, count in pairs:
            if text.count(old) != count:
                sys.exit(f"{page}: found {text.count(old)} times, not {count}: {old[:80]!r}")
            text = text.replace(old, new)
            with open(path, "w", encoding=encoding_of(page), newline="") as f:
                f.write(text)
        print(page, len(pairs), "replaced")


if __name__ == "__main__":
    main()
