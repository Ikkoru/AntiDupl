"""Group voting with resdet's targeted question on the made set.

Named: pairs of blown-up pictures made from the same original at the same
source size (the same crop size): how often one, either, both name it.
False: pairs of never-resampled pictures of the same original, asked the
same relative size (own size / factor): how often one, either, both hit.
"""
import csv
import itertools
import re
import sys
from collections import defaultdict

lab = {r["id"]: r for r in csv.DictReader(open(sys.argv[1], encoding="utf-8"), delimiter="\t")}
FACTORS = [1.25, 1.33, 1.5, 1.78, 2, 2.5, 3, 4]
BAR = float(sys.argv[3]) if len(sys.argv) > 3 else 0.6


def dets(s):
    return [(int(v), float(c)) for v, c in (t.split(":") for t in s.split(";"))] if s else []


def hit(dx, dy, tw, th, both):
    hx = any(abs(v - tw) <= 0.02 * tw and c >= BAR for v, c in dx)
    hy = any(abs(v - th) <= 0.02 * th and c >= BAR for v, c in dy)
    return (hx and hy) if both else (hx or hy)


feat = {f["id"]: f for f in csv.DictReader(open(sys.argv[2], encoding="utf-8"), delimiter="\t")}
up = defaultdict(list)      # (original, sw, sh) -> [(id, group)]
nat = defaultdict(list)     # original -> [id]
for i, f in feat.items():
    l = lab[i]
    end = "jpeg" if l["route"].split("; ")[-1].startswith("jpeg") else "png"
    if l["upscaled"] == "1":
        m = re.search(r"up [\d.]+ ([^;\s]+)", l["route"])
        if not m or m.group(1).startswith("ai:"):
            continue
        up[(l["original"], l["source_w"], l["source_h"])].append((i, end))
    elif l["native"] == "1":
        nat[l["original"]].append(i)

for both in (False, True):
    print(f"== bar {BAR}, {'both axes' if both else 'either axis'}")
    n, one, either, all2 = defaultdict(int), defaultdict(int), defaultdict(int), defaultdict(int)
    for (o, sw, sh), ms in up.items():
        for (a, ea), (b, eb) in itertools.combinations(ms, 2):
            g = "named " + "+".join(sorted((ea, eb)))
            ha = hit(dets(feat[a]["resdet_x"]), dets(feat[a]["resdet_y"]), float(sw), float(sh), both)
            hb = hit(dets(feat[b]["resdet_x"]), dets(feat[b]["resdet_y"]), float(sw), float(sh), both)
            n[g] += 1
            one[g] += (ha + hb) / 2
            either[g] += ha or hb
            all2[g] += ha and hb
    for o, ms in nat.items():
        for a, b in itertools.combinations(ms, 2):
            for fac in FACTORS:
                r = []
                for i in (a, b):
                    w, h = int(feat[i]["w"]), int(feat[i]["h"])
                    r.append(hit(dets(feat[i]["resdet_x"]), dets(feat[i]["resdet_y"]), w / fac, h / fac, both))
                g = "false natives"
                n[g] += 1
                one[g] += sum(r) / 2
                either[g] += any(r)
                all2[g] += all(r)
    for g in sorted(n):
        print(f"  {g:<22} pairs {n[g]:>8}  one {one[g]/n[g]:7.2%}  either {either[g]/n[g]:7.2%}  both {all2[g]/n[g]:7.3%}")
