"""Test cases for the core's adJpegTrace (T68 step 2), against the study's
jpeg_history (study_metrics.py): from the settings study's lossless
originals, never-JPEG forms (as is, a 256-colour palette, nearest and
bicubic 2x, reduced, blurred, sharpened), JPEG then PNG at q30-90, a
q45 JPEG re-saved at q95, and a q60 JPEG cut 3 px off its grid; and
JPEG files read with their own table: single saves with IJG, flat and
camera-like tables (no earlier save to show), and re-saves of q50 and
q45 JPEGs. Each is written as raw 8-bit luma (<name>.gray), the JPEG
files also as themselves, with cases.tsv: name, width, height, the
earliest quality it went through (0 for none earlier), jpeg_history's
reading (0 for none; it does not know the file's own table), and 1 for
a JPEG file.

    py -3 make_cases.py <study set folder> <scratch folder>
    run.cmd <checkout> <scratch folder>
"""
import io
import os
import sys
from PIL import Image, ImageFilter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import study_metrics as sm  # noqa: E402

SET, D = sys.argv[1], sys.argv[2]
os.makedirs(D, exist_ok=True)


def jpeg(im, q):
    b = io.BytesIO(); im.save(b, "JPEG", quality=q); b.seek(0)
    return Image.open(b).convert("RGB")


rows = []
originals = sorted(c for c in os.listdir(SET) if os.path.isfile(os.path.join(SET, c, "original.png")))
for n, case in enumerate(originals):
    im = Image.open(os.path.join(SET, case, "original.png")).convert("RGB")
    im.thumbnail((1600, 1600))
    small = im.copy(); small.thumbnail((500, 500))
    forms = {
        "as-is": (im, 0),
        "palette": (im.quantize(256).convert("RGB"), 0),
        "nearest2x": (small.resize((small.width * 2, small.height * 2), Image.NEAREST), 0),
        "bicubic2x": (small.resize((small.width * 2, small.height * 2), Image.BICUBIC), 0),
        "reduced": (im.resize((im.width // 2, im.height // 2), Image.BOX), 0),
        "blurred": (im.filter(ImageFilter.GaussianBlur(1.5)), 0),
        "sharpened": (im.filter(ImageFilter.UnsharpMask(2, 150, 2)), 0),
        "q45-then-q95": (jpeg(jpeg(im, 45), 95), 45),
        "q60-shifted3": (jpeg(im, 60).crop((3, 3, im.width, im.height)), 60),
    }
    for q in (30, 50, 70, 90):
        forms[f"q{q}"] = (jpeg(im, q), q)
    for kind, (form, went) in forms.items():
        name = f"{n}-{kind}"
        png = os.path.join(D, name + ".png")
        form.save(png)
        traced, _ = sm.jpeg_history(png)
        os.remove(png)
        luma = form.convert("L")
        open(os.path.join(D, name + ".gray"), "wb").write(luma.tobytes())
        rows.append((name, luma.width, luma.height, went, 0 if traced is None else traced, 0))
    # JPEG files, read with their own table: a single save shows no
    # earlier one, whatever its table's shape; a re-save shows the first.
    camera = [max(1, round(v * 0.6 + 2)) for v in sm.STD_LUMA]  # a table unlike any IJG one
    files = {
        "q50.jpg": (im, {"quality": 50}, 0),
        "q90.jpg": (im, {"quality": 90}, 0),
        "flat12.jpg": (im, {"qtables": [[12] * 64, [12] * 64]}, 0),
        "camera.jpg": (im, {"qtables": [camera, camera]}, 0),
        "q90-from-q50.jpg": (jpeg(im, 50), {"quality": 90}, 50),
        "q95-from-q45.jpg": (jpeg(im, 45), {"quality": 95}, 45),
        "flat6-from-q50.jpg": (jpeg(im, 50), {"qtables": [[6] * 64, [6] * 64]}, 50),
    }
    for kind, (form, args, went) in files.items():
        name = f"{n}-{kind}"
        path = os.path.join(D, name)
        form.save(path, **args)
        traced, _ = sm.jpeg_history(path)
        luma = Image.open(path).convert("L")
        open(os.path.join(D, name + ".gray"), "wb").write(luma.tobytes())
        rows.append((name, luma.width, luma.height, went, 0 if traced is None else traced, 1))
    print(case, flush=True)
with open(os.path.join(D, "cases.tsv"), "w") as f:
    for r in rows:
        f.write("\t".join(map(str, r)) + "\n")
print(len(rows), "cases in", D)
