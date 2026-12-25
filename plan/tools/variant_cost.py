"""What a search for every variant costs (T88): per algorithm and threshold,
the share of the related pairs of one artist's folder it shows, and the
unrelated pairs it shows with them.

    python variant_cost.py galleries RESEARCH OUT --artists-root <folder name> [--min 90] [--most 300]
    python variant_cost.py features  RESEARCH OUT [--jobs 10]
    python variant_cost.py relate    RESEARCH OUT [--device cuda]
    python variant_cost.py search    RESEARCH OUT --dll BIN\\Release [--jobs 4]
    python variant_cost.py report    RESEARCH OUT

A gallery is one artist's pictures of RESEARCH\\originals (kinds pixiv-old
and drawn), at most --most of them, neighbours by their source path, so that
the pictures of one post stay together. --artists-root is the folder of the
source paths whose grandchildren are the artists. They are hard links in
OUT\\galleries\\<nn>\\; galleries.tsv maps each to its artist and is private.

Which pairs belong together is asked of every pair of a gallery without the
core: OpenCV's SIFT (RootSIFT, mutual nearest neighbours with the ratio
test) on a copy of at most 1024 px, and a similarity fitted to the matches
(crop_matchers.py). `related`: at least INLIERS matches agree and their
hull covers HULL of the smaller picture. `faint`: at least FAINT_INLIERS
agree over a smaller part: a shared logo or frame, or a picture too plain
for keypoints; left out of both counts. Else unrelated. A variant drawn
anew (another pose) without a common background is unrelated here, so the
shares are of the variants that keep a part of the drawing.

`features` and `relate` need OpenCV (RESEARCH\\pylib\\cv), `relate` torch:
run them with a Python that has it, with -I -B.
"""
import argparse
import collections
import csv
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
SIDE, KEYPOINTS = 1024, 2500
INLIERS, HULL, FAINT_INLIERS = 15, 0.10, 8
# The search for copies' limit, and the fewest variants a gallery needs for
# a share of its own.
COPY, FEW = 12, 5
# name: core_search.py's options, at the widest threshold that says something.
SEARCHES = {
    "mean square 32": ["--algorithm", "0", "--size", "32", "--threshold", "15"],
    "SSIM 32": ["--algorithm", "1", "--size", "32", "--threshold", "50"],
    "SSIM 128": ["--algorithm", "1", "--size", "128", "--threshold", "50"],
    "local colour": ["--algorithm", "3", "--threshold", "50"],
    "Butteraugli": ["--algorithm", "4", "--threshold", "50", "--butteraugli-size", "768"],
    "aligned": ["--algorithm", "5", "--threshold", "50", "--butteraugli-size", "768", "--aligned-pairs"],
}
LIMITS = {name: (1, 2, 3, 4, 5, 7, 10, 15) if name.startswith("mean") else (5, 10, 15, 20, 25, 30, 40, 50) for name in SEARCHES}
# The aligned search also lists pairs that line up whatever they score.
ANY = float("inf")
LIMITS["aligned"] += (ANY,)
# Searches run one after the other, each up to a limit.
TOGETHER = [(("aligned", ANY), ("SSIM 128", limit)) for limit in (20, 30, 40, 50)]


def rows(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def write(path, columns, data):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(columns)
        w.writerows(data)


def galleries(args):
    artists = collections.defaultdict(list)
    for r in rows(os.path.join(args.research, "originals", "manifest.tsv")):
        if r["file"] and r["kind"] in ("pixiv-old", "drawn") and not r["status"].startswith("error"):
            p = r["source"].split("\\")
            artists["\\".join(p[p.index(args.artists_root) + 1:][:2])].append(r)
    out, names = [], []
    for artist, pictures in sorted(artists.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(pictures) < args.min:
            continue
        pictures.sort(key=lambda r: r["source"])
        start = max(0, (len(pictures) - args.most) // 2)
        chosen = pictures[start:start + args.most]
        n = f"{len(names) + 1:02}"
        names.append((n, chosen[0]["kind"], len(chosen), len(pictures), artist))
        os.makedirs(os.path.join(args.out, "galleries", n), exist_ok=True)
        for r in chosen:
            name = os.path.basename(r["file"])
            target = os.path.join(args.out, "galleries", n, name)
            if not os.path.exists(target):
                os.link(os.path.join(args.research, "originals", name), target)
            out.append((n, name, r["width"], r["height"], r["source"]))
    write(os.path.join(args.out, "galleries.tsv"), ("gallery", "kind", "pictures", "of", "artist"), names)
    write(os.path.join(args.out, "pictures.tsv"), ("gallery", "file", "width", "height", "source"), out)
    print(len(names), "galleries,", len(out), "pictures,", sum(n * (n - 1) // 2 for _, _, n, _, _ in names), "pairs")


def feature(task):
    path, target, research = task
    if os.path.exists(target):
        return None
    sys.path[:0] = [HERE, os.path.join(research, "pylib", "cv")]
    import cv2
    import numpy as np
    import crop_matchers as cm
    cv2.setNumThreads(1)
    try:
        rgb, _ = cm.reduce_to_side(cm.load_rgb(path), SIDE)
        k, d, _, _ = cm.Extractors(research, "cpu").sift(rgb, KEYPOINTS)
    except Exception as e:
        return f"{path}: {e}"
    np.savez(target, k=k, d=np.round(d * 255).astype(np.uint8), size=np.array(rgb.shape[1::-1]))


def features(args):
    os.makedirs(os.path.join(args.out, "features"), exist_ok=True)
    tasks = [(os.path.join(args.out, "galleries", r["gallery"], r["file"]),
              os.path.join(args.out, "features", r["file"] + ".npz"), args.research) for r in rows(os.path.join(args.out, "pictures.tsv"))]
    with ProcessPoolExecutor(args.jobs) as pool:
        for error in pool.map(feature, tasks, chunksize=8):
            if error:
                print(error, flush=True)
    print(len(tasks), "pictures")


def fit(task):
    import cv2
    import crop_matchers as cm
    pa, pb, size_a, size_b = task
    # RANSAC with a fixed seed, so that a run gives the same again.
    cv2.setRNGSeed(1)
    _, inl = cm.similarity(pa, pb, cm.INLIER_PX)
    n = int(inl.sum())
    if n < 3:
        return n, 0.0
    return n, max(cm.hull_share(pa[inl], size_a), cm.hull_share(pb[inl], size_b))


def relate(args):
    sys.path[:0] = [HERE, os.path.join(args.research, "pylib", "cv")]
    import numpy as np
    import torch
    by = collections.defaultdict(list)
    for r in rows(os.path.join(args.out, "pictures.tsv")):
        by[r["gallery"]].append(r["file"])
    os.makedirs(os.path.join(args.out, "related"), exist_ok=True)
    for g, files in sorted(by.items()):
        target = os.path.join(args.out, "related", g + ".tsv")
        if os.path.exists(target):
            continue
        data = [np.load(os.path.join(args.out, "features", f + ".npz")) for f in files]
        kp = [d["k"] for d in data]
        size = [tuple(int(v) for v in d["size"]) for d in data]
        n = max(len(k) for k in kp)
        desc = torch.zeros((len(files), n, 128), dtype=torch.float16, device=args.device)
        for i, d in enumerate(data):
            t = torch.from_numpy(d["d"]).to(args.device).float()
            desc[i, :len(t)] = (t / t.norm(dim=1, keepdim=True).clamp(min=1e-6)).half()
        tasks, ids = [], []
        for i in range(len(files) - 1):
            if len(kp[i]) < 2:
                continue
            for j0 in range(i + 1, len(files), 16):
                sim = desc[j0:j0 + 16].reshape(-1, 128) @ desc[i, :len(kp[i])].T
                sim = sim.reshape(-1, n, len(kp[i]))
                back = sim.max(1).indices
                best, ia = sim.max(2)
                # The second best without a sort: the best struck out.
                second = sim.scatter_(2, ia[:, :, None], -1).amax(2).float()
                best = best.float()
                ok = back.gather(1, ia) == torch.arange(n, device=args.device)[None]
                ok &= ((2 - 2 * best).clamp(min=0).sqrt() < 0.8 * (2 - 2 * second).clamp(min=0).sqrt()) & (best > 0.1)
                ok, ia = ok.cpu().numpy(), ia.cpu().numpy()
                for b in range(ok.shape[0]):
                    j = j0 + b
                    ib = np.nonzero(ok[b])[0]
                    ib = ib[ib < len(kp[j])]
                    if len(ib) >= FAINT_INLIERS:
                        tasks.append((kp[i][ia[b][ib]], kp[j][ib], size[i], size[j]))
                        ids.append((i, j, len(ib)))
        with ThreadPoolExecutor(12) as pool:
            found = list(pool.map(fit, tasks, chunksize=64))
        kept = [(g, files[i], files[j], m, k, f"{h:.3f}") for (i, j, m), (k, h) in zip(ids, found) if k >= FAINT_INLIERS]
        write(target, ("gallery", "a", "b", "matches", "inliers", "hull"), kept)
        related = sum(1 for r in kept if r[4] >= INLIERS and float(r[5]) >= HULL)
        print(g, len(files), "pictures,", len(tasks), "pairs fitted,", related, "related,", len(kept) - related, "faint", flush=True)


def search(args):
    os.makedirs(os.path.join(args.out, "search"), exist_ok=True)

    def one(task):
        g, name, options = task
        tsv = os.path.join(args.out, "search", f"{g}-{name.replace(' ', '-')}.tsv")
        if os.path.exists(tsv):
            return None
        user = os.path.join(args.out, "user", f"{g}-{name.replace(' ', '-')}")
        r = subprocess.run([sys.executable, os.path.join(HERE, "core_search.py"), args.dll, user, os.path.join(args.out, "galleries", g), *options,
                            "--any-ratio", "--min-size", "1", "--max-size", "99999", "--compare-hardlinks", "--no-jpeg-history", "--tsv", tsv],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        return f"{g} {name}: exit {r.returncode}" + (f" {r.stderr[-300:]}" if r.returncode else "")
    tasks = [(r["gallery"], n, o) for n, o in SEARCHES.items() for r in rows(os.path.join(args.out, "galleries.tsv"))]
    with ThreadPoolExecutor(args.jobs) as pool:
        for line in pool.map(one, tasks):
            if line:
                print(line, flush=True)


def report(args):
    """report.tsv (one line per search and threshold) and the same as text.

    A variant is a related pair that the search for copies (Butteraugli up
    to COPY) does not show. Its share is given over all pairs, as the median
    of the galleries with at least FEW variants (one long series would
    decide the first), and by picture: of the pictures that have a variant,
    those shown with at least one. The false pairs are given per picture of
    a folder of 1,000 such pictures: they grow with the pairs compared, so a
    folder of n pictures has n / 1000 times as many per picture."""
    by, faint = collections.defaultdict(dict), collections.defaultdict(set)
    count = {r["gallery"]: int(r["pictures"]) for r in rows(os.path.join(args.out, "galleries.tsv"))}
    for g in count:
        for r in rows(os.path.join(args.out, "related", g + ".tsv")):
            pair = tuple(sorted((r["a"], r["b"])))
            if int(r["inliers"]) >= INLIERS and float(r["hull"]) >= HULL:
                by[g][pair] = int(r["inliers"])
            else:
                faint[g].add(pair)
    found, missing = {}, set()
    for name in SEARCHES:
        for g in count:
            best, path = {}, os.path.join(args.out, "search", f"{g}-{name.replace(' ', '-')}.tsv")
            if not os.path.exists(path):
                missing.add(name)
                break
            for r in rows(path):
                pair = tuple(sorted((os.path.basename(r["first"]), os.path.basename(r["second"]))))
                best[pair] = min(best.get(pair, 1e9), float(r["difference"]))
            found[name, g] = best
    variants = {g: {p for p in by[g] if found["Butteraugli", g].get(p, 99) > COPY} for g in count}
    pairs = sum(n * (n - 1) // 2 for n in count.values())
    related, total = sum(len(v) for v in by.values()), sum(len(v) for v in variants.values())
    unrelated = pairs - related - sum(len(v) for v in faint.values())
    print(f"{len(count)} galleries, {sum(count.values())} pictures, {pairs} pairs: {related} related ({related - total} shown as copies, "
          f"{total} variants in {sum(1 for v in variants.values() if v)} galleries), {pairs - related - unrelated} faint, {unrelated} unrelated")
    out = []
    steps = [(name, [((name, limit),) for limit in limits]) for name, limits in LIMITS.items()]
    steps.append(("one after the other", TOGETHER))
    for title, runs in steps:
        if missing & {name for run in runs for name, _ in run}:
            print("\n" + title, "not searched in every gallery yet")
            continue
        print(f"\n{title}\n{'':34}variants  median gallery  pictures   false per picture of 1,000  median gallery   false per variant")
        for run in runs:
            shown = {g: {p for name, limit in run for p, d in found[name, g].items() if d <= limit} for g in count}
            hit = {g: shown[g] & variants[g] for g in count}
            false = {g: len(shown[g] - set(by[g]) - faint[g]) for g in count}
            hits, wrong = sum(len(v) for v in hit.values()), sum(false.values())
            shares = sorted(len(hit[g]) / len(variants[g]) for g in count if len(variants[g]) >= FEW)
            have = sum(len({f for p in variants[g] for f in p}) for g in count)
            seen = sum(len({f for p in hit[g] for f in p}) for g in count)
            rates = sorted(false[g] / (count[g] * (count[g] - 1) / 2 - len(by[g]) - len(faint[g])) * 999 / 2 for g in count)
            label = ", ".join(name + (" any score" if limit == ANY else f" to {limit}") for name, limit in run)
            values = (hits / total, shares[len(shares) // 2], seen / have, wrong / unrelated * 999 / 2, rates[len(rates) // 2],
                      wrong / max(1, hits))
            print("  {:32}{:8.1%}  {:14.1%}  {:8.1%}   {:26.2f}  {:14.2f}   {:17.2f}".format(label, *values))
            out.append((label, *(f"{v:.4f}" for v in values)))
    write(os.path.join(args.out, "report.tsv"), ("search", "variants", "median gallery", "pictures", "false per picture of 1000",
                                                 "false per picture, median gallery", "false per variant"), out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("galleries", "features", "relate", "search", "report"))
    ap.add_argument("research")
    ap.add_argument("out")
    ap.add_argument("--artists-root", metavar="FOLDER NAME", help="needed by galleries")
    ap.add_argument("--min", type=int, default=90)
    ap.add_argument("--most", type=int, default=300)
    ap.add_argument("--jobs", type=int, default=10)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--dll")
    args = ap.parse_args()
    if args.step == "galleries" and not args.artists_root:
        ap.error("galleries needs --artists-root")
    globals()[args.step](args)


if __name__ == "__main__":
    main()
