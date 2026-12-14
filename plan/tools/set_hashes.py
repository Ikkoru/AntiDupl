"""The SHA-256 of every file a made set's index names, written before the
set is deleted, so that a set made again can be proven the same files.

A made set is rebuilt by its tool from the originals, but an encoder that
has been updated since can give other bytes for the same settings; the
measurements taken on the old files then no longer describe the new ones.

    py -3 set_hashes.py <set folder> <index.tsv> [--column file] --out <hashes.tsv>
    py -3 set_hashes.py <set folder> <hashes.tsv> --check

The index is a tab-separated table with a header; --column names the
column that holds each file's path, relative to the set folder. The
output has the columns file, size, sha256, in the index's order, each
file once. --check reads such a table and prints every file that is
missing or differs; exit 1 if any does.
"""
import argparse
import csv
import hashlib
import os
import sys
from concurrent.futures import ThreadPoolExecutor


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return os.path.getsize(path), h.hexdigest()


def names(table, column):
    seen = set()
    with open(table, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            name = row[column]
            if name not in seen:
                seen.add(name)
                yield row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("table")
    ap.add_argument("--column", default="file")
    ap.add_argument("--out")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if a.check == bool(a.out):
        sys.exit("give --out to write the hashes, or --check to compare with them")
    rows = list(names(a.table, "file" if a.check else a.column))
    files = [r["file" if a.check else a.column] for r in rows]

    def one(name):
        path = os.path.join(a.folder, name)
        return digest(path) if os.path.isfile(path) else None

    with ThreadPoolExecutor(8) as pool:
        found = list(pool.map(one, files))
    if a.check:
        bad = 0
        for row, got in zip(rows, found):
            if got is None:
                print(f"missing  {row['file']}")
            elif got != (int(row["size"]), row["sha256"]):
                print(f"differs  {row['file']}")
            else:
                continue
            bad += 1
        print(f"{len(rows)} files, {bad} missing or different")
        sys.exit(1 if bad else 0)
    missing = [n for n, got in zip(files, found) if got is None]
    if missing:
        sys.exit(f"{len(missing)} files of the index are not in the folder, the first: {missing[0]}")
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["file", "size", "sha256"])
        for name, (size, sha) in zip(files, found):
            w.writerow([name, size, sha])
    print(f"{len(files)} files, {sum(size for size, _ in found)} bytes")


if __name__ == "__main__":
    main()
