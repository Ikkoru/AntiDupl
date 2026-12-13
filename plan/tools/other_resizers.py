"""Reduced copies of a set's originals made by ImageMagick, for measures
that were tuned on Pillow's copies (plan 09): filters Pillow's builder
doesn't use, a sharpening after the reduction as thumbnailers apply it,
a reduction in linear light, ratios that are not simple fractions.
explained_residual.py tries Pillow's own filters, so it reproduces the
study's resized copies exactly; these it has to explain.

    py -3 other_resizers.py <set> <out folder> <pairs.tsv> [--magick magick]

Per case of <set> (a folder with original.*), <out folder>\\<case>\\ gets
one file per kind of KINDS, transparency flattened over white first, and
pairs.tsv one row per copy: the set's original against it, in the columns
of explained_pairs.py made (class "copy"). Existing files are kept.
"""
import argparse
import csv
import os
import subprocess

# name, extension, description, ImageMagick operations
KINDS = [
    ("im-catrom-50", "png", "ImageMagick: 50 % Catmull-Rom (bicubic)", ["-filter", "Catrom", "-resize", "50%"]),
    ("im-mitchell-50", "png", "ImageMagick: 50 % Mitchell", ["-filter", "Mitchell", "-resize", "50%"]),
    ("im-triangle-71", "png", "ImageMagick: 71 % triangle (bilinear with support)", ["-filter", "Triangle", "-resize", "71%"]),
    ("im-lanczos-37-sharp", "png", "ImageMagick: 37 % Lanczos, then unsharp mask 0.75 px",
     ["-filter", "Lanczos", "-resize", "37%", "-unsharp", "0x0.75+0.75+0.008"]),
    ("im-linear-50", "png", "ImageMagick: 50 % Lanczos in linear light",
     ["-colorspace", "RGB", "-filter", "Lanczos", "-resize", "50%", "-colorspace", "sRGB"]),
    ("im-catrom-62-jpeg85", "jpg", "ImageMagick: 62 % Catmull-Rom, JPEG q85", ["-filter", "Catrom", "-resize", "62%", "-quality", "85"]),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set")
    ap.add_argument("out")
    ap.add_argument("pairs")
    ap.add_argument("--magick", default="magick")
    a = ap.parse_args()
    root, out = os.path.abspath(a.set), os.path.abspath(a.out)
    rows = []
    for case in sorted(os.listdir(root)):
        folder = os.path.join(root, case)
        found = [f for f in os.listdir(folder) if f.rsplit(".", 1)[0] == "original"] if os.path.isdir(folder) else []
        if not found:
            continue
        original = os.path.join(folder, found[0])
        os.makedirs(os.path.join(out, case), exist_ok=True)
        for name, ext, detail, ops in KINDS:
            made = os.path.join(out, case, f"{name}.{ext}")
            if not os.path.exists(made):
                # [0]: the first frame of a file with several
                done = subprocess.run([a.magick, original + "[0]", "-background", "white", "-alpha", "remove", "-alpha", "off",
                                       *ops, "-strip", made], capture_output=True, text=True, encoding="utf-8", errors="replace")
                if done.returncode or not os.path.exists(made):
                    print("failed:", case, name, done.stderr.strip()[:200])
                    continue
            rows.append({"id": f"{case}:{name}.{ext}", "a": original, "b": made, "case": case, "fa": found[0],
                         "fb": f"{name}.{ext}", "class": "copy", "detail": detail, "changed": "", "changed_most": ""})
        print(case, flush=True)
    with open(a.pairs, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]), delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    print(len(rows), "pairs ->", a.pairs)


if __name__ == "__main__":
    main()
