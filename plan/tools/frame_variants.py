"""Real variants from animations' frames, through the core's searches
(plan/09-research-audit.md, Animation frames).

A frame set is a folder of subfolders, one animation each, holding its
frames as files. Two files of a subfolder with the same bytes are one
frame kept twice; every other two are variants of each other, and none
is a lower-quality copy of another. That is the set's owner's word:
nothing here checks it. So every pair of one subfolder that a search
shows, the same-bytes ones apart, is a variant shown as a copy.

    py -3 frame_variants.py index <set dir> <index.tsv>
    py -3 frame_variants.py search <dll dir> <set dir> <out dir> --work DIR
          [--only FOLDER ...] [--searches butteraugli,local_colour,...]
          [--limit N]
    py -3 frame_variants.py report <index.tsv> <out dir>... [--pairs out.tsv]
          [--tiles tiles.tsv] [--exact exact.tsv]
    py -3 frame_variants.py tiles <index.tsv> <set dir> <out.tsv> [--least 0.5]

index    one row per file: folder, file, position (among the folder's
         files sorted by name, the frames' order), bytes, sha1, width,
         height.
search   runs core_search.py on each subfolder by itself, once per search
         of SEARCHES, and writes <folder>-<search>-<limit>.tsv (the pairs) and
         .txt (what the tool printed) into <out dir>; a search whose table
         is there is left. The engine's user folders are made in --work
         and deleted after each search.
report   per search and limit, over the folders that search's tables
         are there for (in any of the out dirs): the variant pairs shown,
         by how far apart the two frames are, and the same-bytes pairs
         shown; for Butteraugli also those an explanation brought in and
         those with the peak mark (explained_peak.marked, the list's "!").
         --pairs writes every variant pair a search shows, as
         exact_part.py's pair list (a and b relative to the set's folder).
         --tiles (the tiles table) adds how many of the shown pairs share
         half their tiles; --exact (exact_part.py read of the --pairs
         table) adds, for Butteraugli, the pairs exact_part.py's rule
         marks, with the peak mark, and what neither marks.
tiles    what no search is needed for: of every pair of one subfolder
         and one picture size, the share of the tiles with detail that the
         two files hold bit for bit (exact_part.py's tile_exact, from a
         hash per tile). Prints how many pairs share at least which part,
         by how far apart the frames are, and the same between frames of
         different subfolders (every CROSS_STEP-th frame); writes the
         pairs sharing --least or more as exact_part.py's pair list.
"""
import argparse
import csv
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict

import numpy as np

import exact_part
import explained_peak

HERE = os.path.dirname(os.path.abspath(__file__))
COMMON = ["--any-ratio", "--max-size", "99999", "--paths"]
# name: the search's arguments, and the limits its pairs are counted at.
# Each is searched once, to its highest limit. For Butteraugli that is not
# the same as a search at the lower limit, since a pair is explained only
# from the search's own threshold up: search --limit runs that one too.
SEARCHES = {
    "butteraugli": (["--algorithm", "4", "--butteraugli-size", "768"], (12, 15)),
    "local_colour": (["--algorithm", "3"], (4, 10)),
    "ssim128": (["--algorithm", "1", "--size", "128"], (1, 5)),
    "ssim32": (["--algorithm", "1", "--size", "32"], (5,)),
}
DISTANCES = ((1, 1, "next frame"), (2, 5, "2 to 5 apart"), (6, 10**9, "6 or more"))
SHARES = (0.5, 0.8, 0.95)
CROSS_STEP = 10


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def write(path, columns, rows):
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        w = csv.DictWriter(f, columns, delimiter="\t", lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(path + ".tmp", path)


def folders(root):
    return sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)))


def index(a):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    root, out = os.path.abspath(a.set), []
    for d in folders(root):
        names = sorted(n for n in os.listdir(os.path.join(root, d)) if os.path.isfile(os.path.join(root, d, n)))
        for position, name in enumerate(names):
            path = os.path.join(root, d, name)
            with open(path, "rb") as f:
                data = f.read()
            with Image.open(path) as im:
                width, height = im.size
            out.append({"folder": d, "file": name, "position": position, "bytes": len(data),
                        "sha1": hashlib.sha1(data).hexdigest(), "width": width, "height": height})
    write(a.index, ["folder", "file", "position", "bytes", "sha1", "width", "height"], out)
    print(f"{len(out)} files of {len(folders(root))} folders -> {a.index}")


def table(out, folder, search, limit):
    return os.path.join(out, f"{folder}-{search}-{limit:g}")


def search(a):
    root, out, work = os.path.abspath(a.set), os.path.abspath(a.out), os.path.abspath(a.work)
    os.makedirs(out, exist_ok=True)
    os.makedirs(work, exist_ok=True)
    wanted = a.searches.split(",")
    for d in folders(root):
        if a.only and d not in a.only:
            continue
        for name in wanted:
            arguments, limits = SEARCHES[name]
            runs = [a.limit] if a.limit is not None else limits[-1:]
            if all(os.path.exists(table(out, d, name, limit) + ".tsv") for limit in runs):
                continue
            user = tempfile.mkdtemp(dir=work)
            try:
                for limit in runs:
                    stem = table(out, d, name, limit)
                    command = [sys.executable, os.path.join(HERE, "core_search.py"), os.path.abspath(a.dll), user,
                               os.path.join(root, d), *COMMON, *arguments, "--threshold", str(limit), "--details",
                               "--tsv", stem + ".part", "--images", stem + "-images.tsv"]
                    with open(stem + ".txt", "w", encoding="utf-8") as log:
                        code = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT).returncode
                    if code:
                        sys.exit(f"{d} {name} {limit:g}: core_search.py exited {code}, see {stem}.txt")
                    os.replace(stem + ".part", stem + ".tsv")
                    print(f"{d} {name} {limit:g}: {sum(1 for _ in open(stem + '.tsv', encoding='utf-8')) - 1} pairs",
                          flush=True)
            finally:
                shutil.rmtree(user, ignore_errors=True)


def shown(outs, files):
    """{(search, limit): {(folder, a, b): row}} for the pairs of one
    subfolder in the searches' tables, a before b in the frames' order."""
    found, searched = defaultdict(dict), defaultdict(set)
    for name, (_, limits) in SEARCHES.items():
        for d in sorted({k[0] for k in files}):
            for limit in limits:
                # A limit's own search where there is one, else the pairs
                # up to it of the search to the highest limit.
                path = next((p for p in (table(out, d, name, t) + ".tsv" for t in (limit, limits[-1]) for out in outs)
                             if os.path.exists(p)), None)
                if not path:
                    continue
                searched[name, limit].add(d)
                found[name, limit]              # a search that shows nothing still counts
                for r in read(path):
                    a, b = os.path.basename(r["first"]), os.path.basename(r["second"])
                    if (d, a) not in files or (d, b) not in files:
                        sys.exit(f"{path}: a file the index does not hold ({a}, {b})")
                    if files[d, a]["position"] > files[d, b]["position"]:
                        a, b = b, a
                    if float(r["difference"]) <= limit:
                        found[name, limit][d, a, b] = r
    return found, searched


def report(a):
    rows = read(a.index)
    for r in rows:
        r["position"] = int(r["position"])
    files = {(r["folder"], r["file"]): r for r in rows}
    by_folder = defaultdict(list)
    for r in rows:
        by_folder[r["folder"]].append(r)
    variants = same = 0
    in_folder = {}
    for d, members in by_folder.items():
        n = len(members)
        twice = sum(k * (k - 1) // 2 for k in Counter(r["sha1"] for r in members).values())
        same += twice
        variants += n * (n - 1) // 2 - twice
        in_folder[d] = (n * (n - 1) // 2 - twice, twice)
    sizes = Counter((r["width"], r["height"]) for r in rows)
    print(f"{len(rows)} files in {len(by_folder)} folders, {len({r['sha1'] for r in rows})} different;"
          f" pairs within a folder: {variants} of variants, {same} of one frame kept twice")
    print("picture sizes: " + ", ".join(f"{w}x{h} ({n})" for (w, h), n in sizes.most_common(6)))
    found, searched = shown([os.path.abspath(out) for out in a.out], files)
    share = {r["id"]: float(r["tiles"]) for r in read(a.tiles)} if a.tiles else None
    readings = {r["id"]: r for r in read(a.exact)} if a.exact else None
    rule = exact_part.conditions(exact_part.RULE)

    def name_of(v):
        return f"{v[0]}-{files[v[0], v[1]]['position']}-{files[v[0], v[2]]['position']}"

    listed = {}
    for (name, limit), pairs in sorted(found.items()):
        kept, versions = [], []
        for (d, x, y), r in pairs.items():
            (kept if files[d, x]["sha1"] == files[d, y]["sha1"] else versions).append((d, x, y, r))
        done = searched[name, limit]
        base, base_same = (sum(in_folder[d][i] for d in done) for i in (0, 1))
        print(f"\n{name} <= {limit:g}, {len(done)} of {len(by_folder)} folders searched: {len(versions)} of their {base}"
              f" variant pairs shown ({100 * len(versions) / max(1, base):.2f} %), in {len({v[0] for v in versions})} folders;"
              f" {len(kept)} of the {base_same} same-frame pairs")
        if share is not None:
            print(f"  sharing half their tiles or more: {sum(1 for v in versions if share.get(name_of(v), 0) >= 0.5)}")
        for low, high, label in DISTANCES:
            part = [v for v in versions if low <= files[v[0], v[2]]["position"] - files[v[0], v[1]]["position"] <= high]
            print(f"  {label}: {len(part)}")
        if name == "butteraugli":
            explained = [v for v in versions if v[3]["plain"]]
            marked = [v for v in versions if v[3]["peak"]
                      and explained_peak.marked(float(v[3]["difference"]), float(v[3]["peak"]))]
            read_at_all = [v for v in versions if v[3]["peak"]]
            values = sorted(float(v[3]["difference"]) for v in versions)
            print(f"  through an explanation: {len(explained)}; with the peak mark: {len(marked)},"
                  f" not marked: {len(versions) - len(marked)} ({len(versions) - len(read_at_all)} without a reading)")
            if values:
                print("  scores: lowest %.2f, tenth %.2f, median %.2f" % (
                    values[0], values[len(values) // 10], values[len(values) // 2]))
            if readings is not None:
                missing = [v for v in versions if name_of(v) not in readings]
                if missing:
                    sys.exit(f"{a.exact} lacks {len(missing)} of the pairs shown: read the --pairs table again")
                exact = {name_of(v) for v in versions if exact_part.marked(readings[name_of(v)], rule)}
                peak = {name_of(v) for v in marked}
                neither = [readings[name_of(v)] for v in versions if name_of(v) not in exact | peak]
                faint = [r for r in neither if int(r["max"]) < 24]
                print(f"  the same but for a part ({exact_part.RULE}): {len(exact)}; with the peak mark: both {len(exact & peak)},"
                      f" the peak only {len(peak - exact)}, this only {len(exact - peak)}, neither {len(neither)}")
                print(f"  of those neither marks: {len(faint)} with no pixel 24 levels apart, {len(neither) - len(faint)} others")
            per = Counter(v[0] for v in versions)
            print("  folders with most: " + ", ".join(f"{d} ({n})" for d, n in per.most_common(8)))
        for d, x, y, r in versions:
            row = listed.setdefault((d, x, y), {"id": f"{d}-{files[d, x]['position']}-{files[d, y]['position']}",
                                                "folder": d, "a": os.path.join(d, x), "b": os.path.join(d, y),
                                                "apart": files[d, y]["position"] - files[d, x]["position"]})
            row[f"{name} {limit:g}"] = r["difference"]
            if name == "butteraugli":
                row[f"plain {limit:g}"], row[f"peak {limit:g}"] = r["plain"], r["peak"]
    if a.pairs:
        first = ["id", "a", "b", "folder", "apart"]
        columns = first + sorted({c for r in listed.values() for c in r} - set(first))
        write(a.pairs, columns, [listed[k] for k in sorted(listed)])
        print(f"\n{len(listed)} variant pairs some search shows -> {a.pairs}")


def shared(hashes, busy):
    """For n pictures' tile hashes and busy flags (n x tiles): per i, the
    share of the tiles busy in i or j that are equal, for every j > i."""
    for i in range(len(hashes) - 1):
        either = busy[i + 1:] | busy[i]
        equal = (hashes[i + 1:] == hashes[i]) & either
        yield i, equal.sum(axis=1) / np.maximum(1, either.sum(axis=1)), either.any(axis=1)


def tiles(a):
    from multiprocessing import Pool
    rows = read(a.index)
    root = os.path.abspath(a.set)
    with Pool(a.workers) as pool:
        grids = pool.map(exact_part.grid, [os.path.join(root, r["folder"], r["file"]) for r in rows], chunksize=16)
    by = defaultdict(list)
    for r, (shape, hashes, busy) in zip(rows, grids):
        by[r["folder"], shape].append((int(r["position"]), r, hashes, busy))
    counts, out, pairs, same_bytes = Counter(), [], 0, 0
    for (folder, shape), members in sorted(by.items(), key=lambda kv: kv[0][0]):
        members.sort(key=lambda m: m[0])
        hashes, busy = np.stack([m[2] for m in members]), np.stack([m[3] for m in members])
        for i, share, any_busy in shared(hashes, busy):
            for j in range(len(share)):
                x, y = members[i][1], members[i + 1 + j][1]
                if x["sha1"] == y["sha1"]:
                    same_bytes += 1
                    continue
                pairs += 1
                apart = int(y["position"]) - int(x["position"])
                label = next(text for low, high, text in DISTANCES if low <= apart <= high)
                counts["no busy tile"] += not any_busy[j]
                for least in SHARES:
                    if any_busy[j] and share[j] >= least:
                        counts[least, label] += 1
                if any_busy[j] and share[j] >= a.least:
                    out.append({"id": f"{folder}-{x['position']}-{y['position']}", "a": os.path.join(folder, x["file"]),
                                "b": os.path.join(folder, y["file"]), "folder": folder, "apart": apart,
                                "tiles": f"{share[j]:.4f}"})
    print(f"{pairs} variant pairs of one size within a folder ({same_bytes} same-bytes pairs left out),"
          f" {counts['no busy tile']} without a tile with detail")
    for least in SHARES:
        parts = [counts[least, text] for _, _, text in DISTANCES]
        print(f"  at least {least:.0%} of the tiles shared: {sum(parts)} ({100 * sum(parts) / max(1, pairs):.2f} %): "
              + ", ".join(f"{text} {n}" for (_, _, text), n in zip(DISTANCES, parts)))
    # Frames of different animations: nothing says these are variants.
    sample = defaultdict(list)
    for (folder, shape), members in by.items():
        sample[shape] += [(folder, m[2], m[3]) for m in members[::CROSS_STEP]]
    cross, found = 0, Counter()
    for shape, members in sample.items():
        hashes, busy = np.stack([m[1] for m in members]), np.stack([m[2] for m in members])
        names = np.array([m[0] for m in members])
        for i, share, any_busy in shared(hashes, busy):
            other = names[i + 1:] != names[i]
            cross += int(other.sum())
            for least in SHARES:
                found[least] += int((other & any_busy & (share >= least)).sum())
    print(f"{cross} pairs of frames of different folders and one size (every {CROSS_STEP}th frame): "
          + ", ".join(f"{found[least]} share at least {least:.0%}" for least in SHARES))
    write(a.out, ["id", "a", "b", "folder", "apart", "tiles"], out)
    print(f"{len(out)} pairs sharing at least {a.least:.0%} -> {a.out}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("index")
    p.add_argument("set")
    p.add_argument("index")
    p = sub.add_parser("search")
    p.add_argument("dll")
    p.add_argument("set")
    p.add_argument("out")
    p.add_argument("--work", required=True)
    p.add_argument("--only", nargs="*")
    p.add_argument("--searches", default=",".join(SEARCHES))
    p.add_argument("--limit", type=float)
    p = sub.add_parser("report")
    p.add_argument("index")
    p.add_argument("out", nargs="+")
    p.add_argument("--pairs")
    p.add_argument("--tiles")
    p.add_argument("--exact")
    p = sub.add_parser("tiles")
    p.add_argument("index")
    p.add_argument("set")
    p.add_argument("out")
    p.add_argument("--least", type=float, default=0.5)
    p.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    {"index": index, "search": search, "report": report, "tiles": tiles}[a.mode](a)


if __name__ == "__main__":
    main()
