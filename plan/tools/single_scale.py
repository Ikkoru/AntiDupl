"""Judging one image alone (T70): was it blown up, and from what size.
Measures every picture of a made set (made_upscale_set.py) with several
single-image estimators and writes what each says, for scoring against
the set's labels (single_scale_score.py).

    py -3 single_scale.py <set dir> <out dir> --resdet <resdet.exe>
        [--workers N] [--limit N]

<set dir> holds labels.tsv and the pictures it names. <out dir> gets
features.tsv, one line per picture, appended as pictures finish, so a
rerun resumes. Per axis (x = width, y = height):

  resdet      resdet's three most confident detections (-v 3), as
              size:confidence, in a JPEG without those within 0.5 % of
              k/8 of the picture's own size (the 8-px block grid's
              echoes, which resdet reports too)
  cut         the steepest fall of the luma power spectrum (rows' or
              columns' 1-D spectra, Hann-windowed, averaged), as a size:
              a picture blown up from S px by a smooth kernel keeps
              little above S/2 cycles; with the slope there (d log10 P /
              d log f; a natural picture falls at about -2 to -3) and the
              fall in log10 P across +-10 % of that frequency. JPEG block
              harmonics (k/8 cycles per px) are bridged first.
  dup, near   the share of neighbouring columns (rows) that are equal,
              exactly and within a third of the median neighbour
              difference: a nearest-neighbour blow-up by s repeats
              1 - 1/s of them, so the source size is the size times one
              minus that share
  spec        log10 power in 48 bands of frequency, 0 to 0.5 cycles per
              px, for later estimators without a rerun

and over both axes, `descale`: for each factor in DESCALE, the picture
reduced by it (area) and blown back up (bicubic), the RMS difference over
the RMS of the picture's own fine detail (itself minus a 1-px Gaussian
blur). A picture blown up by s loses little for factors up to s.

Needs OpenCV (STUDY_PYLIB) and numpy.
"""
import argparse
import csv
import os
import subprocess
import sys
import time
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import study_metrics  # noqa: E402,F401  (puts STUDY_PYLIB on the path)
import cv2  # noqa: E402
import numpy as np  # noqa: E402

DESCALE = [1.05, 1.1, 1.15, 1.2, 1.25, 1.3, 1.4, 1.5, 1.6, 1.75, 1.9, 2.0,
           2.25, 2.5, 2.75, 3.0, 3.5, 4.0, 5.0]
BANDS = 48
COLS = (["id", "w", "h", "jpeg", "resdet_x", "resdet_y",
         "cut_x", "slope_x", "fall_x", "cut_y", "slope_y", "fall_y",
         "dup_x", "near_x", "dup_y", "near_y", "descale", "spec_x", "spec_y",
         "seconds"])


def resdet(path, size, jpeg, exe):
    r = subprocess.run([exe, "-v", "3", path], capture_output=True, text=True)
    out = []
    lines = r.stdout.strip().splitlines()[:2]
    for ax in range(2):
        d = []
        if ax < len(lines):
            for tok in lines[ax].split():
                v, c = tok.split(":")
                v, c = int(v), float(c)
                if c <= 0:
                    continue
                if jpeg and any(abs(v - size[ax] * k / 8) <= 0.005 * size[ax] for k in range(1, 8)):
                    continue
                d.append((v, c))
        d.sort(key=lambda x: -x[1])
        out.append(";".join(f"{v}:{c:.3f}" for v, c in d[:3]))
    return out


def spectrum(gray, axis):
    """Mean power of the 1-D spectra along axis (1 = along rows, so of
    the width), bins 0 .. n/2."""
    a = gray if axis == 1 else gray.T
    n = a.shape[1]
    a = a - a.mean(axis=1, keepdims=True)
    a = a * np.hanning(n)[None, :]
    return (np.abs(np.fft.rfft(a, axis=1)) ** 2).mean(axis=0), n


def cutoff(p, n, jpeg):
    """(size, slope, fall) of the steepest fall of log power, searched
    over sources from n/5 to n/1.04."""
    k = np.arange(len(p), dtype=np.float64)
    lp = np.log10(p + 1e-9)
    if jpeg:
        for j in range(1, 5):
            kj = n * j / 8
            m = np.abs(k - kj) <= max(2, n / 400)
            if m.any() and (~m).any():
                lp[m] = np.interp(k[m], k[~m], lp[~m])
    w = max(3, n // 200)
    sm = np.convolve(lp, np.ones(w) / w, mode="same")
    lo, hi = n / 10, n / 2 / 1.04
    grid = np.geomspace(lo, hi, 240)
    lg = np.interp(grid, k, sm)
    slope = np.gradient(lg, np.log(grid))
    i = int(np.argmin(slope[2:-2])) + 2
    kc = grid[i]
    fall = np.interp(kc * 0.9, k, sm) - np.interp(min(kc * 1.1, len(p) - 1), k, sm)
    return 2 * kc, slope[i], fall


def dups(gray, axis):
    """(exact, near) share of equal neighbouring columns (axis 1) or rows."""
    d = np.abs(np.diff(gray, axis=axis)).mean(axis=1 - axis)
    exact = float((d == 0).mean())
    med = float(np.median(d))
    near = float((d <= med / 3).mean()) if med > 0 else 1.0
    return exact, near


def descale(gray):
    h, w = gray.shape
    detail = gray - cv2.GaussianBlur(gray, (0, 0), 1.0)
    ref = float(np.sqrt((detail ** 2).mean())) or 1e-9
    out = []
    for s in DESCALE:
        sw, sh = max(1, round(w / s)), max(1, round(h / s))
        small = cv2.resize(gray, (sw, sh), interpolation=cv2.INTER_AREA)
        back = cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)
        out.append(float(np.sqrt(((gray - back) ** 2).mean())) / ref)
    return out


def bands(p, n):
    f = np.arange(len(p)) / n
    edges = np.linspace(0, 0.5, BANDS + 1)
    lp = np.log10(p + 1e-9)
    out = []
    for a, b in zip(edges[:-1], edges[1:]):
        m = (f > a) & (f <= b)
        out.append(float(lp[m].mean()) if m.any() else float("nan"))
    return ",".join(f"{v:.2f}" for v in out)


def measure(job):
    pid, path, exe = job
    t = time.perf_counter()
    buf = np.fromfile(path, dtype=np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if img is None:
        return None
    jpeg = path.lower().endswith((".jpg", ".jpeg"))
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    h, w = gray.shape
    row = {"id": pid, "w": w, "h": h, "jpeg": int(jpeg)}
    row["resdet_x"], row["resdet_y"] = resdet(path, (w, h), jpeg, exe)
    for ax, name in ((1, "x"), (0, "y")):
        p, n = spectrum(gray, ax)
        c, s, f = cutoff(p, n, jpeg)
        row[f"cut_{name}"], row[f"slope_{name}"], row[f"fall_{name}"] = f"{c:.1f}", f"{s:.2f}", f"{f:.2f}"
        row[f"spec_{name}"] = bands(p, n)
        e, nr = dups(gray, ax)
        row[f"dup_{name}"], row[f"near_{name}"] = f"{e:.4f}", f"{nr:.4f}"
    row["descale"] = ",".join(f"{v:.3f}" for v in descale(gray))
    row["seconds"] = f"{time.perf_counter() - t:.2f}"
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set_dir")
    ap.add_argument("out_dir")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--resdet", required=True)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    out = os.path.join(a.out_dir, "features.tsv")
    done = set()
    if os.path.exists(out):
        with open(out, encoding="utf-8") as f:
            done = {r["id"] for r in csv.DictReader(f, delimiter="\t")}
    with open(os.path.join(a.set_dir, "labels.tsv"), encoding="utf-8") as f:
        labels = list(csv.DictReader(f, delimiter="\t"))
    jobs = [(r["id"], os.path.join(a.set_dir, r["file"]), a.resdet)
            for r in labels if r["id"] not in done]
    if a.limit:
        jobs = jobs[:a.limit]
    print(f"{len(done)} done, {len(jobs)} to measure", flush=True)
    new = not os.path.exists(out)
    with open(out, "a", encoding="utf-8", newline="") as f:
        wr = csv.DictWriter(f, COLS, delimiter="\t", lineterminator="\n")
        if new:
            wr.writeheader()
        t0 = time.time()
        with Pool(a.workers) as pool:
            for i, row in enumerate(pool.imap_unordered(measure, jobs, chunksize=8), 1):
                if row is not None:
                    wr.writerow(row)
                if i % 500 == 0:
                    f.flush()
                    rate = i / (time.time() - t0)
                    print(f"{i}/{len(jobs)}  {rate:.1f}/s  {(len(jobs) - i) / rate / 60:.0f} min left", flush=True)


if __name__ == "__main__":
    main()
