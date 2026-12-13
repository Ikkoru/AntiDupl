"""Pair lists for explained_residual.py and the tools that share its
input (a TSV with id, a, b and columns passed through).

study   the settings study's pairs within a case: the copies and the
        version classes of pairs.csv, with their class
runs    real runs saved by decision_pairs.py --keep: the pairs the user
        acted on (deleted, linked, moved) or kept (mistake) that a
        Butteraugli column of scores.tsv puts up to --limit (default 50)
        and that are not pixel-identical; each image from the run's
        pairs folder, or else from the path pairs.tsv names (read only).
        --skip leaves out pairs with a text in a path: folders of copies
        the user keeps on purpose, whose "mistakes" are not versions.

    py -3 explained_pairs.py study <set> <results>\\pairs.csv out.tsv
    py -3 explained_pairs.py runs out.tsv [--skip TEXT]... [--limit 50] <run folder>...
"""
import argparse
import csv
import glob
import os

VERSIONS = {"variant-minor", "variant-medium", "variant-major", "sketch", "wip-far", "wip-close",
            "edit-minor", "edit-medium", "edit-major"}
ACTED = {"deleted", "linked", "moved"}


def write(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]), delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    print(len(rows), "pairs ->", path)


def study(a):
    root = os.path.abspath(a.set)
    out = []
    with open(a.pairs, encoding="utf-8", newline="") as f:
        for n, r in enumerate(csv.DictReader(f)):
            if r["case_a"] == r["case_b"] and (r["class"] == "copy" or r["class"] in VERSIONS):
                out.append({"id": n, "a": os.path.join(root, r["case_a"], r["a"]), "b": os.path.join(root, r["case_b"], r["b"]),
                            "case": r["case_a"], "fa": r["a"], "fb": r["b"], "class": r["class"], "changed": r["changed"],
                            "bfly512": r["butteraugli-512"]})
    write(a.out, out)


def number(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def runs(a):
    out = []
    for run in a.runs:
        name = os.path.basename(os.path.normpath(run))
        with open(os.path.join(run, "pairs.tsv"), encoding="utf-8", newline="") as f:
            named = {r["n"]: r for r in csv.DictReader(f, delimiter="\t")}
        with open(os.path.join(run, "scores.tsv"), encoding="utf-8", newline="") as f:
            scores = {r["n"]: r for r in csv.DictReader(f, delimiter="\t")}
        for n, r in named.items():
            s = scores.get(n)
            if s is None or (r["decision"] not in ACTED and r["decision"] != "mistake"):
                continue
            if any(text in r["first"] + r["second"] for text in a.skip):
                continue
            values = [v for v in (number(s.get("butteraugli-768")), number(s.get("aligned-768"))) if v is not None]
            if not values or min(values) > a.limit or min(values) <= 1e-6:
                continue
            files = []
            for side, key in (("a", "first"), ("b", "second")):
                kept = glob.glob(os.path.join(glob.escape(os.path.join(run, "pairs", n)), f"{n}{side}.*"))
                files.append(kept[0] if kept else r[key])
            if not all(os.path.exists(p) for p in files):
                continue
            out.append({"id": f"{name}-{n}", "a": os.path.abspath(files[0]), "b": os.path.abspath(files[1]), "run": name,
                        "decision": r["decision"], "label": "acted" if r["decision"] in ACTED else "kept",
                        "plain_logged": s.get("butteraugli-768", ""), "aligned_logged": s.get("aligned-768", "")})
    write(a.out, out)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("study")
    p.add_argument("set")
    p.add_argument("pairs")
    p.add_argument("out")
    p = sub.add_parser("runs")
    p.add_argument("out")
    p.add_argument("--skip", action="append", default=[])
    p.add_argument("--limit", type=float, default=50.0)
    p.add_argument("runs", nargs="+")
    a = ap.parse_args()
    (study if a.mode == "study" else runs)(a)


if __name__ == "__main__":
    main()
