"""The quantisation tables real JPEGs carry, for jpeg_from_pixels.py to
try (T40b).

    py -3 jpeg_tables.py <folder>... [--write <jpeg_tables.tsv>] [--add <jpeg_tables.tsv>]

Reads the header of every JPEG below the folders, whatever its extension
(each content once), and prints how many carry libjpeg's scaled standard
tables at one quality, and the other table pairs with their number of
files and chroma layouts. --write saves those pairs, the most common
first: files, layouts, the 64 luma and 64 chroma steps in natural order.
The file holds nothing else of where they came from. --add appends to a
saved list the pairs it lacks, the most common first, and leaves its rows
where they are: jpeg_encoders.py names a pair by its row.
"""
import argparse
import collections
import hashlib
import os
import struct

import numpy as np

ZIGZAG = [0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14,
          21, 28, 35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38, 31, 39, 46, 53,
          60, 61, 54, 47, 55, 62, 63]


def header(data):
    """(luma table, chroma table or None, layout) of a JPEG's bytes, the
    tables as tuples in natural order; None for another file."""
    if data[:2] != b"\xff\xd8":
        return None
    tables, frame, pos = {}, None, 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            return None
        marker = data[pos + 1]
        if marker == 0xFF:
            pos += 1
            continue
        size = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        part = data[pos + 4:pos + 2 + size]
        if marker == 0xDB:
            i = 0
            while i < len(part):
                wide, name = part[i] >> 4, part[i] & 15
                count = 128 if wide else 64
                steps = struct.unpack(">64H", part[i + 1:i + 129]) if wide else part[i + 1:i + 65]
                if len(steps) < 64:
                    return None
                table = [0] * 64
                for k, v in zip(ZIGZAG, steps):
                    table[k] = v
                tables[name] = tuple(table)
                i += 1 + count
        elif marker in (0xC0, 0xC1, 0xC2):
            frame = [(part[6 + 3 * k + 1] >> 4, part[6 + 3 * k + 1] & 15, part[6 + 3 * k + 2]) for k in range(part[5])]
        elif marker == 0xDA:
            break
        pos += 2 + size
    if not frame or frame[0][2] not in tables:
        return None
    if len(frame) < 3 or frame[1][2] not in tables:
        return tables[frame[0][2]], None, "gray"
    return (tables[frame[0][2]], tables[frame[1][2]],
            f"{frame[0][0] // frame[1][0]}{frame[0][1] // frame[1][1]}")


def load(path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "jpeg_tables.tsv")):
    """The saved pairs, as (luma, chroma) arrays, the most common first."""
    pairs = []
    with open(path, encoding="utf-8") as f:
        next(f)
        for line in f:
            _, _, luma, chroma = line.rstrip("\n").split("\t")
            pairs.append(tuple(np.array(t.split(), float).reshape(8, 8) for t in (luma, chroma)))
    return pairs


def main():
    from jpeg_from_pixels import STD_CHROMA, STD_LUMA, ijg_table
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--write")
    ap.add_argument("--add")
    a = ap.parse_args()
    standard = {(tuple(ijg_table(STD_LUMA, q).astype(int).ravel()), tuple(ijg_table(STD_CHROMA, q).astype(int).ravel())): q
                for q in range(1, 101)}
    lumas = {k[0] for k in standard}
    seen, kinds, others = set(), collections.Counter(), collections.defaultdict(collections.Counter)
    for root in a.folders:
        for folder, _, names in os.walk(root):
            for name in names:
                with open(os.path.join(folder, name), "rb") as f:
                    if f.read(2) != b"\xff\xd8":
                        continue
                    f.seek(0)
                    data = f.read()
                digest = hashlib.sha1(data).digest()
                h = header(data) if digest not in seen else None
                seen.add(digest)
                if h is None:
                    continue
                luma, chroma, layout = h
                if chroma is None:
                    kinds["gray, " + ("standard" if luma in lumas else "other")] += 1
                elif (luma, chroma) in standard:
                    kinds["standard " + layout] += 1
                else:
                    kinds["other " + layout] += 1
                    others[luma, chroma][layout] += 1
    for k, v in sorted(kinds.items()):
        print(k, v, sep="\t")
    ranked = sorted(others.items(), key=lambda kv: (-sum(kv[1].values()), kv[0]))
    print(len(ranked), "other pairs")
    for (luma, chroma), layouts in ranked[:40]:
        print(sum(layouts.values()), dict(layouts), "luma", luma[:8], "chroma", chroma[:5], "sum", sum(luma), sum(chroma))
    if a.write:
        with open(a.write, "w", encoding="utf-8", newline="\n") as f:
            f.write("files\tlayouts\tluma\tchroma\n")
            for (luma, chroma), layouts in ranked:
                f.write("\t".join((str(sum(layouts.values())), ",".join(sorted(layouts)),
                                   " ".join(map(str, luma)), " ".join(map(str, chroma)))) + "\n")


    if a.add:
        with open(a.add, encoding="utf-8") as f:
            have = {tuple(line.rstrip("\n").split("\t")[2:4]) for line in f}
        new = [(luma, chroma, layouts) for (luma, chroma), layouts in ranked
               if (" ".join(map(str, luma)), " ".join(map(str, chroma))) not in have]
        with open(a.add, "a", encoding="utf-8", newline="\n") as f:
            for luma, chroma, layouts in new:
                f.write("\t".join((str(sum(layouts.values())), ",".join(sorted(layouts)),
                                   " ".join(map(str, luma)), " ".join(map(str, chroma)))) + "\n")
        print(len(new), "pairs added to", a.add)


if __name__ == "__main__":
    main()
