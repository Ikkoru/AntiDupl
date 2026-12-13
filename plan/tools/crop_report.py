"""The crop search comparison's tables, from the files crop_baseline.py,
crop_matchers.py, crop_butteraugli.py and crop_retrieval.py wrote to
<research>\\results\\crop-matchers\\; written there as tables.md.

    py -3 crop_report.py <research folder> [--floor N]

How a pair counts:

  baseline   found when the aligned search reports it at FOUND (12) or
             less at that level; "any" when it reports it at all (under
             the searches' threshold of 50: it aligned the pair).
  matcher    aligned when the inliers' convex hull covers HULL (a tenth)
             of the picture b or more and their number reaches the
             method's threshold: one more than the most inliers with such
             a hull it gave a pair of different pictures with nothing in
             common (below), and --floor (10) at least. Without the hull
             the pictures of one artist would set the threshold: the same
             motif drawn twice gives tens of inliers in a small patch. For
             ncc the correlation's peak counts, NCC_MARGIN over those
             pairs' highest. A made crop is found when it is aligned and
             right: every mapped corner within RIGHT (1 %) of the
             picture's long side of the true box's. "any" counts the right
             fits whatever their inliers: what the matcher could give a
             later check that tells a true fit from a false one.
  negatives  "nothing in common": the study cases and made crops against
             other pictures, and the series pairs not listed in
             <research>\\set-crops\\shared-content.tsv. "sharing a part":
             the pairs with one logo or line of text laid over both, the
             photos with one site's logo, and the listed series pairs
             (one interface strip, inset or page template in both): a
             matcher that aligns these is right about the part, and the
             score of the overlap has to turn the pair down.
  mirrored   from pairs-<method>~mirror.tsv (b mirrored before its
             features are taken) and ~mirrordesc.tsv (b's descriptors
             turned into the mirrored picture's): a mirrored crop is
             found as above; any other pair aligned there is a false
             alignment.
  turned     from pairs-<method>~turn.tsv (b turned a quarter before its
             features are taken): a crop is found as above.
  Butteraugli  from butteraugli-<method>.tsv: the overlap's score by the
             matcher's fit, after the refinement, and after a colour fit.
  timing     from timing-<device>\\pairs-<method>.tsv, where there: one
             sample of pairs run with --out for the times alone.
  retrieval  the share of queries whose true source is ranked 1st, in the
             first 10, in the first 100.
"""
import argparse
import csv
import glob
import os
import statistics
from collections import defaultdict

FOUND = 12.0
RIGHT = 0.01
NCC_MARGIN = 0.02
NCC_FLOOR = 0.6
HULL = 0.1
# (inliers, hull) rules tabulated beside the main one.
RULES = [(10, 0.1), (6, 0.1), (6, 0.05), (6, 0.0), (15, 0.0), (30, 0.0)]
SHARES = ["50", "25", "10", "5", "2", "1"]
PLAIN = ["neg-study", "neg-made", "neg-series"]
REAL = ["photos-crops", "photos-watermark", "photos-variant", "composite"]
LISTED = "listed series pairs"
SHARED_GROUPS = ["neg-logo", "neg-text", "neg-site-logo", LISTED]
# Bytes a keypoint's descriptor takes as the model gives it (floats kept
# as float16; SIFT's as bytes); its place takes PLACE_BYTES more.
DESCRIPTOR_BYTES = {"sift": 128, "siftlow": 128, "aliked": 256, "disk": 256, "superpoint": 512, "xfeat": 128, "dedode": 512}
PLACE_BYTES = 4
BASELINE_KEYPOINT_BYTES = 36
BASELINE_KEYPOINTS = {"L1": 1000, "L2": 2000, "L3": 4000, "L4": 8000}


def read_tsv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def nominal(row):
    """The share a made crop was cut for, from its id."""
    return row["id"].split("-")[2] if row["group"] in ("made", "crop-test") else ""


def variant(row):
    return row["id"].split("-")[-1] if row["group"] == "crop-test" else row["variant"]


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out) + "\n"


def count(rows, test):
    return f"{sum(1 for r in rows if test(r))}/{len(rows)}" if rows else "-"


def median(values, scale=1.0, digits=0):
    return f"{statistics.median(values) * scale:.{digits}f}" if values else "-"


def positive(rows, column):
    return [float(r[column]) for r in rows if r[column] and float(r[column]) > 0]


class Method:
    def __init__(self, name, rows, floor, shared):
        self.name, self.rows = name, rows
        self.ncc = name.startswith("ncc")
        self.floor = NCC_FLOOR if self.ncc else floor
        self.plain = [r for r in rows if r["group"] in PLAIN and r["id"] not in shared]
        self.shared = [r for r in rows if r["kind"] == "negative" and not (r["group"] in PLAIN and r["id"] not in shared)]
        self.plain_max = max([self.value(r) for r in self.plain if r["m0"]], default=0)
        self.wide_max = max([self.value(r) for r in self.plain if r["m0"] and self.wide(r)], default=0)
        self.threshold = max(self.floor, self.wide_max + NCC_MARGIN) if self.ncc else max(floor, int(self.wide_max) + 1)

    def value(self, r):
        return float(r["score"] or 0) if self.ncc else int(r["inliers"] or 0)

    def wide(self, r):
        return self.ncc or (bool(r["hull"]) and float(r["hull"]) >= HULL)

    def aligned(self, r):
        return bool(r["m0"]) and self.value(r) >= self.threshold and self.wide(r)

    def right(self, r):
        return bool(r["err"]) and float(r["err"]) <= RIGHT

    def found(self, r):
        return self.aligned(r) and self.right(r)


def of_group(rows, group, shared):
    if group == LISTED:
        return [r for r in rows if r["group"] == "neg-series" and r["id"] in shared]
    return [r for r in rows if r["group"] == group]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("research")
    ap.add_argument("--floor", type=int, default=10)
    a = ap.parse_args()
    research = os.path.abspath(a.research)
    results = os.path.join(research, "results", "crop-matchers")
    here = glob.escape(results)
    out = []
    shared = {}
    path = os.path.join(research, "set-crops", "shared-content.tsv")
    if os.path.exists(path):
        shared = {r["id"]: r["shared"] for r in read_tsv(path)}
    baseline = {os.path.basename(p)[9:11]: read_tsv(p) for p in sorted(glob.glob(os.path.join(here, "baseline-L?.tsv")))}
    methods, mirrored, turned = [], [], []
    for path in sorted(glob.glob(os.path.join(here, "pairs-*.tsv"))):
        name = os.path.basename(path)[6:-4]
        (turned if name.endswith("~turn") else mirrored if "~" in name else methods).append(Method(name, read_tsv(path), a.floor, shared))
    by_name = {m.name: m for m in methods}
    ba = {os.path.basename(p)[12:-4]: {r["id"]: r for r in read_tsv(p)} for p in sorted(glob.glob(os.path.join(here, "butteraugli-*.tsv")))}

    def base_found(r):
        return bool(r["score"]) and float(r["score"]) <= FOUND

    def base_any(r):
        return bool(r["score"])

    def passes(name, r, column="refined"):
        b = ba.get(name, {}).get(r["id"])
        return bool(b) and bool(b.get(column) or b["fit"]) and float(b.get(column) or b["fit"]) <= FOUND

    made_pairs = os.path.join(research, "set-crops", "made", "pairs.tsv")
    pair_kind = {r["id"]: r["note"] for r in read_tsv(made_pairs)} if os.path.exists(made_pairs) else {}

    # Made crops by share.
    for group, variants in (("crop-test", ["cut", "half"]), ("made", ["cut", "half", "fit"])):
        out.append(f"## {group}: crops found, by the crop's share of the picture's area\n")
        rows = []
        for level, data in baseline.items():
            part = [r for r in data if r["group"] == group and variant(r) in variants]
            if part:
                rows.append([f"aligned search, {level}"] + [count([r for r in part if nominal(r) == s], base_found) for s in SHARES] +
                            [count(part, base_found), count(part, base_any), ""])
        for m in methods:
            part = [r for r in m.rows if r["group"] == group and variant(r) in variants]
            if part:
                rows.append([m.name] + [count([r for r in part if nominal(r) == s], m.found) for s in SHARES] +
                            [count(part, m.found), count(part, m.right), sum(1 for r in part if m.aligned(r) and not m.right(r))])
        out.append(table(["Method"] + [s + " %" for s in SHARES] + ["all", "any", "aligned but wrong"], rows))
        out.append(f"### {group}: by the way the crop was saved (all shares)\n")
        rows = []
        for level, data in baseline.items():
            part = [r for r in data if r["group"] == group]
            if part:
                rows.append([f"aligned search, {level}"] + [count([r for r in part if variant(r) == v], base_found) for v in variants])
        for m in methods:
            part = [r for r in m.rows if r["group"] == group]
            if part:
                rows.append([m.name] + [count([r for r in part if variant(r) == v], m.found) for v in variants])
        out.append(table(["Method"] + variants, rows))
    out.append("### made: by the kind of picture (cut, half and fit)\n")
    kinds = ["drawn", "photo", "pixiv-old"]
    rows = []
    for level, data in baseline.items():
        part = [r for r in data if r["group"] == "made" and r["variant"] != "mirror"]
        if part:
            rows.append([f"aligned search, {level}"] + [count([r for r in part if pair_kind.get(r["id"]) == k], base_found) for k in kinds])
    for m in methods:
        part = [r for r in m.rows if r["group"] == "made" and r["variant"] != "mirror"]
        if part:
            rows.append([m.name] + [count([r for r in part if pair_kind.get(r["id"]) == k], m.found) for k in kinds])
    out.append(table(["Method"] + kinds, rows))

    # What a matcher adds to the aligned search, and the other way round.
    if baseline and methods:
        out.append("## crop-test and made together: a matcher beside the aligned search\n")
        out.append("Per level: the crops (mirrored ones left out) both find / only the aligned search / only the matcher / either, of those both ran on.\n")
        rows = []
        for m in methods:
            mine = {r["id"]: r for r in m.rows if r["group"] in ("crop-test", "made") and r["variant"] != "mirror"}
            cells = []
            for level, data in baseline.items():
                ids = [r["id"] for r in data if r["id"] in mine]
                b = {r["id"] for r in data if r["id"] in mine and base_found(r)}
                s = {i for i in ids if m.found(mine[i])}
                cells.append(f"{len(b & s)} / {len(b - s)} / {len(s - b)} / {len(b | s)} of {len(ids)}" if ids else "-")
            rows.append([m.name] + cells)
        out.append(table(["Method"] + list(baseline), rows))

    # The study set's crops.
    out.append("## study: the settings study's crops against the original and five copies\n")
    rows = []
    for level, data in baseline.items():
        part = [r for r in data if r["group"] == "study"]
        if part:
            rows.append([f"aligned search, {level}", count(part, base_found), count(part, base_any), ""])
    for m in methods:
        part = [r for r in m.rows if r["group"] == "study"]
        if part:
            rows.append([m.name, count(part, m.found), count(part, m.right), sum(1 for r in part if m.aligned(r) and not m.right(r))])
    out.append(table(["Method", "found", "any", "aligned but wrong"], rows))

    # Negatives.
    out.append("## Different pictures with nothing in common\n")
    out.append(f"Per matcher: the most inliers (ncc: the highest peak) of any such pair; the pairs with {a.floor} inliers or more (ncc: a peak of "
               f"{NCC_FLOOR:g}); the most inliers among the pairs whose inliers' hull covers {HULL:g} of b, which sets the threshold. "
               "The baseline's cell: reported at 12 or less / reported at all.\n")
    rows = []
    for level, data in baseline.items():
        part = [r for r in data if r["group"] in PLAIN and r["id"] not in shared]
        if part:
            rows.append([f"aligned search, {level}", len(part), f"{sum(1 for r in part if base_found(r))} / {sum(1 for r in part if base_any(r))}", "", "", ""])
    for m in methods:
        if m.plain:
            rows.append([m.name, len(m.plain), f"{m.plain_max:g}", sum(1 for r in m.plain if r["m0"] and m.value(r) >= m.floor), f"{m.wide_max:g}",
                         f"{m.threshold:g}"])
    out.append(table(["Method", "pairs", "most inliers", "at the floor", "most with the hull", "threshold"], rows))
    out.append("## Different pictures sharing a part\n")
    out.append("A matcher's cells: pairs with its threshold's inliers whatever their hull, and of those the aligned ones (with the hull) / pairs. "
               "Last column: of the pairs of different pictures crop_butteraugli.py scored (those with its floor's inliers, of either kind, whatever "
               "the hull), those whose overlap scores 12 or less, and the lowest score. "
               "The baseline's cells: reported at 12 or less, reported at all / pairs.\n")
    rows = []
    for level, data in baseline.items():
        if any(r["kind"] == "negative" for r in data):
            cells = []
            for g in SHARED_GROUPS:
                part = of_group(data, g, shared)
                cells.append(f"{sum(1 for r in part if base_found(r))}, {sum(1 for r in part if base_any(r))} / {len(part)}" if part else "-")
            rows.append([f"aligned search, {level}"] + cells + [""])
    for m in methods:
        cells = []
        for g in SHARED_GROUPS:
            part = of_group(m.shared, g, shared)
            many = [r for r in part if r["m0"] and m.value(r) >= m.threshold]
            cells.append(f"{len(many)}, {sum(1 for r in many if m.aligned(r))} / {len(part)}" if part else "-")
        scored = [ba[m.name][r["id"]] for r in m.rows if r["kind"] == "negative" and r["id"] in ba.get(m.name, {})]
        values = [float(b["refined"] or b["fit"]) for b in scored if b["fit"]]
        rows.append([m.name] + cells + [f"{sum(1 for v in values if v <= FOUND)} of {len(scored)}, lowest {min(values):.0f}" if values else ""])
    out.append(table(["Method"] + SHARED_GROUPS + ["overlap at 12 or less"], rows))
    out.append("## Other rules for calling a pair aligned\n")
    out.append("Per rule (inliers at least, hull at least): the crops of every set found, mirrored ones left out / the crops aligned but wrong / "
               "the pairs with nothing in common aligned / the pairs sharing a part aligned.\n")
    rows = []
    for m in methods:
        if m.ncc or not m.plain:
            continue
        crops = [r for r in m.rows if r["kind"] == "crop" and r["mirror"] != "1"]
        cells = []
        for inliers, hull in RULES:
            def ok(r):
                return bool(r["m0"]) and int(r["inliers"]) >= inliers and float(r["hull"] or 0) >= hull
            cells.append(f"{sum(1 for r in crops if ok(r) and m.right(r))} / {sum(1 for r in crops if ok(r) and not m.right(r))} / "
                         f"{sum(1 for r in m.plain if ok(r))} / {sum(1 for r in m.shared if ok(r))}")
        rows.append([m.name, len(crops)] + cells)
    out.append(table(["Method", "crops"] + [f"{i}, {h:g}" for i, h in RULES], rows))

    # Real pairs.
    out.append("## Real pairs\n")
    out.append("The baseline's cells: reported at 12 or less, reported at all / pairs. A matcher's: aligned / pairs, and in brackets, where "
               "crop_butteraugli.py scored the aligned pairs, those whose overlap scores 12 or less after the refinement, and after the colour fit.\n")
    rows = []
    for level, data in baseline.items():
        cells = []
        for g in REAL + ["tumblr"]:
            part = [r for r in data if r["group"] == g]
            cells.append(f"{sum(1 for r in part if base_found(r))}, {sum(1 for r in part if base_any(r))} / {len(part)}" if part else "-")
        rows.append([f"aligned search, {level}"] + cells)
    for m in methods:
        cells = []
        for g in REAL + ["tumblr"]:
            part = [r for r in m.rows if r["group"] == g]
            al = [r for r in part if m.aligned(r)]
            cell = f"{len(al)} / {len(part)}" if part else "-"
            scored = [r for r in al if r["id"] in ba.get(m.name, {})]
            if scored:
                cell += f" ({sum(1 for r in scored if passes(m.name, r))}, {sum(1 for r in scored if passes(m.name, r, 'colour'))} of {len(scored)})"
            cells.append(cell)
        rows.append([m.name] + cells)
    out.append(table(["Method"] + REAL + ["tumblr"], rows))
    ids = list(dict.fromkeys(r["id"] for m in methods for r in m.rows if r["group"] in REAL))
    if ids:
        out.append("### The user's cases one by one\n")
        out.append("Baseline cells: the score, - when not reported. Matcher cells: inliers (ncc: peak), bold when aligned, and in brackets the overlap's "
                   "Butteraugli score after refinement / after the colour fit, where it was computed.\n")
        header = ["Pair"] + [f"aligned search {level}" for level in baseline] + [m.name for m in methods]
        rows = []
        for pid in ids:
            row = [pid]
            for data in baseline.values():
                hit = [r for r in data if r["id"] == pid]
                row.append(hit[0]["score"][:5] if hit and hit[0]["score"] else "-")
            for m in methods:
                hit = [r for r in m.rows if r["id"] == pid]
                if not hit:
                    row.append("")
                    continue
                cell = f"{m.value(hit[0]):g}"
                if m.aligned(hit[0]):
                    cell = f"**{cell}**"
                b = ba.get(m.name, {}).get(pid)
                if b and (b["refined"] or b["fit"]):
                    cell += f" ({float(b['refined'] or b['fit']):.1f}" + (f" / {float(b['colour']):.1f})" if b.get("colour") else ")")
                row.append(cell)
            rows.append(row)
        out.append(table(header, rows))

    # Mirrored crops.
    if mirrored:
        out.append("## Mirrored crops\n")
        out.append("\"~mirror\": b mirrored before its features are taken; \"~mirrordesc\": b's descriptors turned into the mirrored picture's. "
                   "The threshold is the plain run's. Times: medians over the mirrored crops.\n")
        rows = []
        for m in mirrored:
            plain = by_name.get(m.name.split("~")[0])
            if plain:
                m.threshold = plain.threshold
            mir = [r for r in m.rows if r["mirror"] == "1"]
            rest = [r for r in m.rows if r["mirror"] != "1"]
            unmirrored = [r for r in plain.rows if r["mirror"] == "1"] if plain else []
            rows.append([m.name, count(unmirrored, plain.found) if plain else "-"] +
                        [count([r for r in mir if nominal(r) == s], m.found) for s in ("50", "10", "2")] +
                        [count(mir, m.found), count(rest, m.aligned), median(positive(mir, "t_extract_b"), 1000), median(positive(mir, "t_match"), 1000)])
        for level, data in baseline.items():
            mir = [r for r in data if r["variant"] == "mirror"]
            if mir:
                rows.append([f"aligned search, {level}", count(mir, base_found), "", "", "", "", "", "", ""])
        for path in sorted(glob.glob(os.path.join(here, "baseline-L?~t.tsv"))):
            data = read_tsv(path)
            mir = [r for r in data if r["variant"] == "mirror"]
            rest = [r for r in data if r["variant"] != "mirror"]
            if mir:
                rows.append([f"aligned search, {os.path.basename(path)[9:11]}, turned and mirrored copies searched too", ""] +
                            [count([r for r in mir if nominal(r) == s], base_found) for s in ("50", "10", "2")] +
                            [count(mir, base_found), count(rest, base_found) + " found", "", ""])
        out.append(table(["Method", "found without mirroring", "50 %", "10 %", "2 %", "all mirrored", "other pairs aligned", "extract b, ms", "match and fit, ms"], rows))

    # Turned crops.
    if turned:
        out.append("## Crops turned a quarter\n")
        out.append("\"~turn\": b turned a quarter clockwise before its features are taken; the made set's crops found (mirrored ones left out), "
                   "beside the plain run's on the same pairs. The threshold is the plain run's.\n")
        rows = []
        for m in turned:
            plain = by_name.get(m.name.split("~")[0])
            if plain:
                m.threshold = plain.threshold
            part = [r for r in m.rows if r["kind"] == "crop" and r["mirror"] != "1"]
            ids = {r["id"] for r in part}
            same = [r for r in plain.rows if r["id"] in ids] if plain else []
            rows.append([m.name, count(same, plain.found) if plain else "-"] + [count([r for r in part if nominal(r) == s], m.found) for s in SHARES] +
                        [count(part, m.found)])
        out.append(table(["Method", "found unturned"] + [s + " %" for s in SHARES] + ["all turned"], rows))

    # Butteraugli on what the matchers align.
    if ba and baseline:
        out.append("## Would the aligned pairs pass? Butteraugli on the overlap at 768 px\n")
        out.append("The pairs each matcher aligned that crop_butteraugli.py scored, by whether the baseline finds them (12 or less) at any level run.\n")
        best = {}
        for data in baseline.values():
            for r in data:
                if r["score"]:
                    best[r["id"]] = min(best.get(r["id"], 1e9), float(r["score"]))
        rows = []
        for name, data in ba.items():
            data = [r for r in data.values() if not r["group"].startswith("neg-")]
            for label, part in (("finds", [r for r in data if best.get(r["id"], 1e9) <= FOUND]),
                                ("misses", [r for r in data if best.get(r["id"], 1e9) > FOUND])):
                for group in sorted({r["group"] for r in part}):
                    g = [r for r in part if r["group"] == group and r["fit"]]
                    fit = [float(r["fit"]) for r in g]
                    ref = [float(r["refined"] or r["fit"]) for r in g]
                    col = [float(r["colour"]) for r in g if r.get("colour")]
                    rows.append([name, label, group, len(g), sum(1 for v in fit if v <= FOUND), sum(1 for v in ref if v <= FOUND),
                                 sum(1 for v in col if v <= FOUND), median(ref, 1, 2)])
        out.append(table(["Method", "Baseline", "Group", "scored", "12 or less by the fit", "refined", "with the colour fit", "median refined"], rows))

    # Cost.
    out.append("## Cost\n")
    out.append("Medians over all pairs of the main runs: milliseconds to extract a picture a and a crop b, to match and fit a pair; the keypoints kept, "
               f"and the bytes they take (a descriptor as the model gives it, floats as float16, and {PLACE_BYTES} bytes for the place).\n")
    rows = []
    for level in baseline:
        n = BASELINE_KEYPOINTS[level]
        rows.append([f"aligned search, {level}", "cpu", "", "", "", f"up to {n}", "", f"up to {n * BASELINE_KEYPOINT_BYTES:,}"])
    for m in methods:
        na = [int(r["na"]) for r in m.rows if r["na"]]
        nb = [int(r["nb"]) for r in m.rows if r["nb"]]
        per = DESCRIPTOR_BYTES.get(m.name.split("+")[0].split("@")[0])
        # SIFT's features are OpenCV's, on the CPU whatever the device: only the matcher runs there.
        device = m.rows[0]["device"] if m.rows else ""
        if m.name.startswith("sift") and device != "cpu":
            device = f"cpu, matcher on {device}"
        rows.append([m.name, device, median(positive(m.rows, "t_extract_a"), 1000), median(positive(m.rows, "t_extract_b"), 1000),
                     median(positive(m.rows, "t_match"), 1000), median(na), median(nb),
                     f"{round(statistics.median(na) * (per + PLACE_BYTES)):,}" if per and na else "the picture itself"])
    out.append(table(["Method", "device", "extract a, ms", "extract b, ms", "match and fit, ms", "keypoints a", "keypoints b", "bytes kept for a"], rows))
    timing = defaultdict(dict)
    for path in sorted(glob.glob(os.path.join(here, "timing-*", "pairs-*.tsv"))):
        data = read_tsv(path)
        if data:
            timing[os.path.basename(path)[6:-4]][os.path.basename(os.path.dirname(path))[7:]] = (
                median(positive(data, "t_extract_a"), 1000), median(positive(data, "t_match"), 1000), len(data))
    if timing:
        out.append("One sample of pairs timed alone, per device: extract a, ms / match and fit, ms. SIFT's features are taken on the CPU in both "
                   "columns; the device is its matcher's.\n")
        devices = sorted({d for v in timing.values() for d in v})
        out.append(table(["Method"] + devices + ["pairs"],
                         [[name] + [" / ".join(v[d][:2]) if d in v else "-" for d in devices] + [max(x[2] for x in v.values())] for name, v in timing.items()]))
    rows = []
    for level, data in baseline.items():
        t = [float(r["seconds"]) for r in data if r["files"] == "2"]
        if t:
            rows.append([level, median(t, 1, 1), len(t)])
    if rows:
        out.append("The aligned search, one pair in a folder: seconds for the whole search, process start and both images' decoding included.\n")
        out.append(table(["Level", "median seconds", "searches"], rows))

    # Retrieval.
    path = os.path.join(results, "retrieval.tsv")
    if os.path.exists(path):
        data = read_tsv(path)
        out.append("## Retrieval: the true source's rank in the gallery\n")
        names = list(dict.fromkeys(r["method"] for r in data))
        for label, keep in (("made, cut, half and fit", lambda r: r["group"] == "made" and r["variant"] != "mirror"),
                            ("made, mirrored", lambda r: r["group"] == "made" and r["variant"] == "mirror"),
                            ("crop-test", lambda r: r["group"] == "crop-test")):
            part = [r for r in data if keep(r)]
            if not part:
                continue
            out.append(f"### {label}: recall at 1 / 10 / 100, %, by the crop's share\n")
            shares = [s for s in SHARES if any(nominal(r) == s for r in part)]
            rows = []
            for name in names:
                row = [name]
                for s in shares + [None]:
                    ranks = [int(r["rank"]) for r in part if r["method"] == name and (s is None or nominal(r) == s)]
                    row.append(" / ".join(f"{100 * sum(1 for x in ranks if x <= k) / len(ranks):.0f}" for k in (1, 10, 100)) if ranks else "-")
                rows.append(row)
            out.append(table(["Method"] + [s + " %" for s in shares] + ["all"], rows))
        by_kind = defaultdict(list)
        for r in data:
            if r["group"] == "made" and r["variant"] != "mirror":
                by_kind[(r["method"], r["kind"])].append(int(r["rank"]))
        out.append("### made, cut, half and fit: recall at 10, %, by the kind of picture\n")
        kinds = sorted({k for _, k in by_kind})
        out.append(table(["Method"] + kinds, [[n] + [f"{100 * sum(1 for x in by_kind[(n, k)] if x <= 10) / len(by_kind[(n, k)]):.0f}" for k in kinds]
                                             for n in names]))
        cost = os.path.join(results, "retrieval-cost.tsv")
        if os.path.exists(cost):
            c = read_tsv(cost)
            out.append("### Cost\n")
            out.append(table(list(c[0].keys()), [list(r.values()) for r in c]))
    with open(os.path.join(results, "tables.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# Crop search comparison: tables\n\nWritten by the fork's `plan/tools/crop_report.py`; what each column counts is in its docstring and in `README.md`.\n\n")
        f.write("\n".join(out))
    print(os.path.join(results, "tables.md"))


if __name__ == "__main__":
    main()
