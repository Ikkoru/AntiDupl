"""What the program's two marks say of the pairs of real runs
(decision_pairs.py --keep): the Restore column's mark on two JPEGs with an
estimate each, and the Quality column's on two JPEGs of different chroma
layouts, each beside what a fixed rule would say.

    py -3 real_pair_marks.py <folder of runs> <restore.tsv> <quality.tsv> --bin <bin\\Release> --user <scratch folder>
    py -3 real_pair_marks.py <folder of runs> <restore.tsv> <quality.tsv> --images <images.tsv>

<folder of runs>\\<run>\\pairs\\<n>\\ holds a pair's two pictures and
<run>\\pairs.tsv the user's decision on it. With --bin the pictures are
searched, not changed, by that build's core (core_search.py --images, at
a threshold wide enough that every pair is found); --images takes such a
table made before. The marks are worked out as CoreImageInfo does:

restore.tsv: each file's worth restored with its bounds; the worse of the
two by the bounds (WorseRestored), and from MARGIN points apart.
quality.tsv: what each file counts as beside another layout (LayoutWorth);
the worse by that, and by the fixed points off its number (ChromaPenalty).

Where a table is there already, the pairs whose mark differs from it are
printed: what a new model changes on files the user has judged.
"""
import argparse
import collections
import csv
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MARGIN = 15
UNSURE = 25
SAMPLES = {"4:4:4": 0, "4:2:2": 3, "4:4:0": 3, "4:2:0": 6, "4:1:1": 6, "4:1:0": 6}
RESAVED = re.compile(r"~?q(\d+) in ")


def number(r, name):
    return max(0, int(float(r[name] or 0)))


def restored(r):
    """A file's worth restored and its bounds, or nothing."""
    worth = number(r, "restored")
    if r["type"] != "JPEG" or RESAVED.match(r["quality"]) or not worth:
        return None
    return worth, min(number(r, "low") or worth, worth), max(number(r, "high") or worth, worth)


def layout_worth(r):
    """What a JPEG counts as beside one of another layout, and by the
    fixed points; whether its layout counts at all."""
    m = RESAVED.match(r["quality"])
    quality = int(m[1]) if m else number(r, "number")
    points = SAMPLES.get(r["chroma"], 0)
    fixed = max(1, quality - points)
    return (number(r, "own") if not m and number(r, "own") else fixed), fixed, quality, not (m and points < 6)


def lower(a, b):
    return "neither" if a == b else "a" if a < b else "b"


def write(path, rows, columns, mark, name):
    old = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            old = {(r["run"], r["pair"]): r for r in csv.DictReader(f, delimiter="\t")}
    with open(path, "w", encoding="utf-8", newline="") as f:
        out = csv.DictWriter(f, columns, delimiter="\t", lineterminator="\n")
        out.writeheader()
        out.writerows(rows)
    kinds = collections.Counter((r[mark[0]], r[mark[1]]) for r in rows)
    print(f"{name}: {len(rows)} pairs -> {path}")
    for (fixed, now), n in sorted(kinds.items()):
        print(f"  by the fixed rule {fixed}, by the estimate {now}: {n}")
    for r in rows:
        was = old.get((r["run"], r["pair"]), {}).get(mark[1])
        if was is not None and was != r[mark[1]]:
            print(f"  {r['run']} {r['pair']}: {was} -> {r[mark[1]]}   " + "  ".join(str(r[c]) for c in columns[2:-2]))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("runs")
    p.add_argument("restore")
    p.add_argument("quality")
    p.add_argument("--bin")
    p.add_argument("--user")
    p.add_argument("--images")
    a = p.parse_args()
    if not a.images:
        if not (a.bin and a.user):
            p.error("--bin with --user, or --images")
        a.images = os.path.join(a.user, "images.tsv")
        folders = [os.path.join(a.runs, run, "pairs") for run in sorted(os.listdir(a.runs)) if os.path.isdir(os.path.join(a.runs, run, "pairs"))]
        with open(os.path.join(a.user, "search.log") if os.path.isdir(a.user) else os.devnull, "w", encoding="utf-8") as log:
            if subprocess.run([sys.executable, os.path.join(HERE, "core_search.py"), a.bin, a.user, *folders, "--threshold", "30", "--any-ratio",
                               "--max-size", "99999", "--images", a.images], stdout=log, stderr=log).returncode:
                sys.exit("the search failed: " + log.name)
    decisions, pairs = {}, collections.defaultdict(dict)
    for run in os.listdir(a.runs):
        path = os.path.join(a.runs, run, "pairs.tsv")
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                decisions.update({(run, r["n"]): r["decision"] for r in csv.DictReader(f, delimiter="\t")})
    with open(a.images, encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            folder, name = os.path.split(r["path"])
            pairs[(os.path.basename(os.path.dirname(os.path.dirname(folder))), os.path.basename(folder))][name] = r
    figures = [w for v in pairs.values() for w in map(restored, v.values()) if w]
    print(len(figures), "files with a Restore figure,", sum(h - l >= UNSURE for _, l, h in figures), "of them unsure")
    by_bounds, by_layout = [], []
    for (run, n), v in sorted(pairs.items()):
        if len(v) != 2:
            continue
        (_, one), (_, two) = sorted(v.items())
        row = {"run": run, "pair": n, "a": one["quality"], "a_chroma": one["chroma"], "b": two["quality"], "b_chroma": two["chroma"],
               "decision": decisions.get((run, n), "")}
        x, y = restored(one), restored(two)
        if x and y:
            by_bounds.append(row | {"a_restored": x[0], "a_low": x[1], "a_high": x[2], "b_restored": y[0], "b_low": y[1], "b_high": y[2],
                                    "worse_by_margin": lower(x[0], y[0]) if abs(x[0] - y[0]) >= MARGIN else "neither",
                                    "worse_by_bounds": "a" if x[2] < y[1] else "b" if y[2] < x[1] else "neither"})
        if one["type"] == two["type"] == "JPEG" and one["chroma"] != two["chroma"]:
            x, y = layout_worth(one), layout_worth(two)
            count = x[3] and y[3]
            by_layout.append(row | {"a_size": f"{one['width']}x{one['height']}", "b_size": f"{two['width']}x{two['height']}",
                                    "a_counts_as": x[0], "b_counts_as": y[0],
                                    "worse_by_points": lower(x[1], y[1]) if count else lower(x[2], y[2]),
                                    "worse_by_estimate": lower(x[0], y[0]) if count else lower(x[2], y[2])})
    write(a.restore, by_bounds, ["run", "pair", "a", "a_chroma", "a_restored", "a_low", "a_high", "b", "b_chroma", "b_restored", "b_low", "b_high",
                                 "decision", "worse_by_margin", "worse_by_bounds"], ("worse_by_margin", "worse_by_bounds"), "Restore mark")
    write(a.quality, by_layout, ["run", "pair", "a", "a_chroma", "a_size", "a_counts_as", "b", "b_chroma", "b_size", "b_counts_as",
                                 "decision", "worse_by_points", "worse_by_estimate"], ("worse_by_points", "worse_by_estimate"), "Quality mark, two layouts")


if __name__ == "__main__":
    main()
