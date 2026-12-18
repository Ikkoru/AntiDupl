"""Write the folder ui_list_text_check.ps1 searches: two pairs of copies in
one folder, each pair's files named differently (alpha-1.png and beta-1.png,
alpha-2.png and beta-2.png), so that the results list highlights the
differing part of each name and shows the same folder for both files.

    py -3 make_list_text_pairs.py <folder>
"""
import os
import random
import sys

from PIL import Image


def picture(seed):
    rng = random.Random(seed)
    small = Image.new("RGB", (16, 16))
    small.putdata([tuple(rng.randrange(256) for _ in range(3)) for _ in range(256)])
    return small.resize((256, 256), Image.NEAREST)


def main():
    folder = sys.argv[1]
    os.makedirs(folder, exist_ok=True)
    for n in (1, 2):
        image = picture(n)
        for name in ("alpha", "beta"):
            image.save(os.path.join(folder, f"{name}-{n}.png"))
    print(sorted(os.listdir(folder)))


if __name__ == "__main__":
    main()
