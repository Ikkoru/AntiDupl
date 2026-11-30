"""How much of an original's fine detail a processed copy still shows,
by the detail's contrast, and how much structure the copy adds (plan 08,
*A detail measure that sees faint lines*).

    py -3 detail_kept.py <original> <processed> [--map <out.png>]

Both images the same size. Per pixel, in CIELAB L* (a step in a dark
area counts as the eye sees it, not by its 8-bit size), the fine
band-pass D = L* - blur(L*, 1 px) of each image; over a small Gaussian
window (1 px) the processed detail is split as D_proc = beta * D_orig + n:

* kept = beta, clipped to 0..1: how much of the original's structure is
  still there in its place and shape. A line that is a little paler or
  darker, or a pixel off in colour, still counts as kept; a line
  replaced by a blur does not.
* added = the RMS of n, in L*: structure that is not the original's
  (blocks, ringing, noise).
* legible = kept, discounted by how much added structure buries what is
  kept: kept * S / (S + added^2), S = (kept * the original's amplitude)^2.
  Compression noise that happens to follow a faint stroke's shape counts
  as kept, though the eye sees only noise there (the user's check); this
  is the figure for "is the detail still visible as itself".

Only where the original has detail above about a quarter L* step, and
reported per band of the original's detail amplitude: faint (0.25-1.5
L* with nothing stronger within 2 px: the thin low-contrast lines strong
JPEG compression zeroes out), medium (1.5-5), strong (5 and up, outlines
and hard edges).

Next to strong edges, `added` also counts small changes to the edge's
own profile, so there it does not tell cleanup from damage; it is
meaningful in the faint band. Measures that do not normalise by the
detail's own contrast (SSIM, Butteraugli, a Laplacian error on the
strongest edges) rank the loss of a faint line below harmless changes to
a strong one: this is why this measure exists.

--map writes the kept map: green kept, red lost, black where the
original has no fine detail.
"""
import argparse
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, maximum_filter
from skimage.color import rgb2lab

BANDS = (("faint", 0.25, 1.5), ("medium", 1.5, 5.0), ("strong", 5.0, float("inf")))


def lstar(rgb):
    return rgb2lab(np.asarray(rgb, np.float64)[..., :3] / 255.0)[..., 0]


def split_map(orig_rgb, proc_rgb, s1=1.0, s2=1.0, floor=0.25):
    """beta (unclipped), added, visible (bool), the original's amplitude."""
    lo, lp = lstar(orig_rgb), lstar(proc_rgb)
    do, dp = lo - gaussian_filter(lo, s1), lp - gaussian_filter(lp, s1)
    g = lambda a: gaussian_filter(a, s2)
    eo, ep, x = g(do * do), g(dp * dp), g(do * dp)
    beta = x / np.maximum(eo, 1e-9)
    added = np.sqrt(np.maximum(ep - 2 * beta * x + beta * beta * eo, 0))
    amp = np.sqrt(eo)
    return beta, added, amp > floor, amp


def bands(orig_rgb, proc_rgb):
    """{band: (kept, added, legible, pixels)} over the original's visible
    detail."""
    beta, added, vis, amp = split_map(orig_rgb, proc_rgb)
    kept = np.clip(beta, 0, 1)
    s = (kept * amp) ** 2
    legible = kept * s / (s + added * added + 1e-9)
    out = {}
    # Faint detail counts only away from stronger detail (none above the
    # band within 2 px): beside an edge, the faint band is the edge's own
    # soft tail, which dilutes the figure for the thin lines it is for.
    near = maximum_filter(amp, 5)
    for name, lo, hi in BANDS:
        sel = vis & (amp >= lo) & (amp < hi) & ((near < hi) if name == "faint" else True)
        n = int(sel.sum())
        out[name] = tuple(float(a[sel].mean()) if n else float("nan") for a in (kept, added, legible)) + (n,)
    return out


def kept_image(orig_rgb, proc_rgb):
    beta, _, vis, _ = split_map(orig_rgb, proc_rgb)
    k = np.clip(beta, 0, 1)
    a = np.zeros(k.shape + (3,), np.uint8)
    a[..., 0] = np.where(vis, (1 - k) * 255, 0)
    a[..., 1] = np.where(vis, k * 255, 0)
    return Image.fromarray(a)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("original")
    ap.add_argument("processed")
    ap.add_argument("--map")
    a = ap.parse_args()
    o = np.asarray(Image.open(a.original).convert("RGB"))
    p = np.asarray(Image.open(a.processed).convert("RGB"))
    if o.shape != p.shape:
        raise SystemExit(f"sizes differ: {o.shape[1]}x{o.shape[0]} and {p.shape[1]}x{p.shape[0]}")
    for name, (k, ad, lg, n) in bands(o, p).items():
        print(f"{name:7} kept {k:.2f}  legible {lg:.2f}  added {ad:.2f} L*  ({n} px)")
    if a.map:
        kept_image(o, p).save(a.map)


if __name__ == "__main__":
    main()
