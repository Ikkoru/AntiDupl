"""Writes explained_residual.py's pairs table from a layer-variant set
(layer_variants.py's index.tsv or scores.tsv), so the set's pairs can be
scored like any other (plan/09-research-audit.md).

    py -3 layer_pairs.py <set dir> <out pairs.tsv> [--table scores.tsv]
        [--copies DIR]

One row per pair with kind "as-built": the base against the variant, two
lossless files of one size. With --copies, two more rows per pair, the
way a variant reaches an archive, as another upload:

  reduced-jpeg   the variant at COPY_SCALE of its size (Lanczos), saved as
                 JPEG quality COPY_QUALITY with 4:2:0 chroma
  same-jpeg      the variant at its own size, saved the same way

and, for telling them from the copies a search must still find, the base
itself made the same two ways (kinds base-reduced-jpeg, base-same-jpeg:
plain copies, the floor a variant's score has to stay above). The files
go to DIR (rebuildable from the set; existing ones are kept).

Columns: id, a, b, kind, case, variant, then the table's own.
"""
import argparse
import csv
import os
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

Image.MAX_IMAGE_PIXELS = None
COPY_SCALE = 0.5
COPY_QUALITY = 85


def copy(src, dst, reduce):
    if os.path.exists(dst):
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    im = Image.open(src).convert("RGB")
    if reduce:
        im = im.resize((max(1, round(im.width * COPY_SCALE)), max(1, round(im.height * COPY_SCALE))), Image.LANCZOS)
    im.save(dst + ".tmp", "JPEG", quality=COPY_QUALITY, subsampling=2)
    os.replace(dst + ".tmp", dst)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set")
    ap.add_argument("out")
    ap.add_argument("--table", default="index.tsv")
    ap.add_argument("--copies")
    a = ap.parse_args()
    root = os.path.abspath(a.set)
    rows = list(csv.DictReader(open(os.path.join(root, a.table), encoding="utf-8", newline=""), delimiter="\t"))
    own = [c for c in rows[0] if c not in ("base", "variant", "mask", "case")]
    out, jobs, bases = [], [], set()
    for r in rows:
        base, variant = os.path.join(root, r["base"]), os.path.join(root, r["variant"])
        name = os.path.splitext(os.path.basename(r["variant"]))[0]
        key = f"{r['case']}-{name}"
        out.append({"id": key, "a": base, "b": variant, "kind": "as-built", "case": r["case"], "variant": name, **r})
        if not a.copies:
            continue
        d = os.path.join(os.path.abspath(a.copies), r["case"])
        for kind, reduce in (("reduced-jpeg", True), ("same-jpeg", False)):
            dst = os.path.join(d, f"{name}-{kind}.jpg")
            jobs.append((variant, dst, reduce))
            out.append({"id": f"{key}-{kind}", "a": base, "b": dst, "kind": kind, "case": r["case"], "variant": name, **r})
            if (r["case"], kind) not in bases:
                bases.add((r["case"], kind))
                dst = os.path.join(d, f"base-{kind}.jpg")
                jobs.append((base, dst, reduce))
                plain = {c: "" for c in own}
                out.append({"id": f"{r['case']}-base-{kind}", "a": base, "b": dst, "kind": f"base-{kind}",
                            "case": r["case"], "variant": "", **plain, "artist": r["artist"]})
    with ThreadPoolExecutor(10) as pool:
        list(pool.map(lambda j: copy(*j), jobs))
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, ["id", "a", "b", "kind", "case", "variant"] + own, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        w.writerows(out)
    print(len(out), "pairs;", len(jobs), "copies")


if __name__ == "__main__":
    main()
