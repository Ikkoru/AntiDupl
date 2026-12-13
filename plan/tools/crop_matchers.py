"""Aligns the crop sets' pairs (crop_set.py) with a local-feature method and
writes what it found per pair, for comparing methods with the aligned
search (crop_baseline.py) in crop_report.py.

    python crop_matchers.py <research folder> <method> [--groups G,...]
                            [--device cuda|cpu] [--mirror | --mirror-descriptors | --turn]
                            [--limit N] [--out FOLDER]

<method> is  features[+matcher]@side[kN][ms], for example

    sift+mnn@2048k8000      OpenCV SIFT as RootSIFT, mutual nearest
                            neighbours with the ratio test
    siftlow+mnn@2048k8000   with the contrast threshold at a quarter of
                            OpenCV's, for the faint shading of drawings
    sift+lg@2048k4096       SIFT's keypoints matched by LightGlue
    aliked+lg@1024k2048     ALIKED-n16 and LightGlue (kornia)
    aliked+mnn@1024k2048ms  ALIKED on three reductions of the working copy
    superpoint+lg, disk+lg, xfeat+mnn (its own matcher: mutual neighbours
    over a cosine of 0.82), xfeat+lg (LighterGlue), dedode+mnn
    xfeatstar@1024, eloftr@832   matchers that take the two pictures
                                 (XFeat's semi-dense one, EfficientLoFTR)
    ncc@1024                no features: the middle of b sought in a by
                            normalised correlation at every size (ncc_fit);
                            no turn, and b must lie inside a

side is the long side of the working copy an image is area-reduced to (a
smaller image is not enlarged), kN the keypoints kept per image, ms adds
the same features from the copy at 1/2, 1/4 and 1/8 (while its short side
is 48 px or more), each level's share of N by its area.

Per pair: features of both images, matches, then a similarity (scale,
turn, shift) from the crop b into the picture a: the better of OpenCV's
two-point RANSAC and of MAGSAC's affine fit reduced to a similarity on its
inliers, by inliers within 3 px of the working copy. --mirror mirrors b
before its features are taken (a mirrored crop then fits; any other pair
must not). --mirror-descriptors (SIFT only) takes b's features as they are
and turns them into the mirrored picture's (mirrored_sift): what a search
that keeps descriptors would do, with no second extraction. --turn turns
b a quarter clockwise before its features are taken: every crop should
still be found, and the transform written is the one from b as stored.

Output, appended and resumed by pair id:
pairs-<method>[~mirror|~mirrordesc|~turn].tsv in
<research>\\results\\crop-matchers\\ (or --out) with the keypoints of a and
b, matches, inliers (for ncc instead score, the correlation's peak), the
transform (b's pixels to a's: x' = m0 x - m1 y + m2,
y' = m1 x + m0 y + m3), err (for a made crop, the largest distance of a
mapped corner of b from the true box's, as a share of a's long side), hull
(the inliers' convex hull as a share of b's area), the seconds to load,
extract and match, and the device.

Run with a Python that has torch (with -I -B, so that only the folders
below add packages to it); OpenCV and
kornia are read from <research>\\pylib, weights from <research>\\models
(names and sources in <research>\\results\\crop-matchers\\README.md).
"""
import argparse
import csv
import gc
import math
import os
import re
import sys
import time

import numpy as np

COLUMNS = ["id", "group", "kind", "share", "variant", "mirror", "na", "nb", "matches", "inliers", "score", "m0", "m1", "m2", "m3",
           "scale", "turn", "err", "hull", "t_load", "t_extract_a", "t_extract_b", "t_match", "device"]
NCC_CENTRE = 0.7
NCC_COARSE_SIDE = 384
NCC_MIN_SIDE = 20
NCC_STEP = 1.06
RATIO = {"sift": 0.8, "siftlow": 0.8}
SIFT_LOW_CONTRAST = 0.01
RATIO_LEARNED = 0.92
XFEAT_COSINE = 0.82
INLIER_PX = 3.0


def parse_method(text):
    m = re.fullmatch(r"([a-z]+)(?:\+([a-z]+))?@(\d+)(?:k(\d+))?(ms)?", text)
    if not m:
        sys.exit("method must look like sift+mnn@2048k8000 or eloftr@832")
    return dict(feat=m.group(1), matcher=m.group(2), side=int(m.group(3)), kp=int(m.group(4) or 2048), ms=bool(m.group(5)))


def read_pairs(research, groups):
    root = os.path.join(research, "set-crops")
    files = [os.path.join(root, d, "pairs.tsv") for d in sorted(os.listdir(root)) if os.path.exists(os.path.join(root, d, "pairs.tsv"))]
    files.append(os.path.join(root, "real-pairs.tsv"))
    rows = []
    for path in files:
        if os.path.exists(path):
            with open(path, encoding="utf-8", newline="") as f:
                rows += [r for r in csv.DictReader(f, delimiter="\t") if not groups or r["group"] in groups]
    return rows


def load_rgb(path):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    im = Image.open(path)
    if getattr(im, "is_animated", False):
        im.seek(0)
    if im.mode in ("RGBA", "LA", "P"):
        # Transparency is shown over white, as a viewer without a pattern does.
        im = im.convert("RGBA")
        back = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(back, im)
    return np.asarray(im.convert("RGB"))


def reduce_to_side(rgb, side):
    import cv2
    h, w = rgb.shape[:2]
    f = side / max(w, h)
    if f >= 1:
        return rgb, 1.0
    small = cv2.resize(rgb, (max(1, round(w * f)), max(1, round(h * f))), interpolation=cv2.INTER_AREA)
    return small, small.shape[1] / w


class Features:
    """One image's keypoints (working-copy pixels) and descriptors."""

    def __init__(self, kpts, desc, size, scales=None, oris=None):
        self.kpts, self.desc, self.size, self.scales, self.oris = kpts, desc, size, scales, oris


def mirrored_sift(f):
    """The features SIFT gives the left-right mirrored picture, from the
    picture's own: x mirrored, the direction negated, and in the descriptor
    (4 x 4 cells of 8 direction bins, laid out along the keypoint's
    direction) the cell rows reversed and bin o moved to -o."""
    kpts = f.kpts.copy()
    kpts[:, 0] = f.size[0] - 1 - kpts[:, 0]
    desc = f.desc.reshape(-1, 4, 4, 8)[:, ::-1][..., (-np.arange(8)) % 8].reshape(-1, 128)
    return Features(kpts, np.ascontiguousarray(desc), f.size, f.scales, None if f.oris is None else (math.pi - f.oris) % (2 * math.pi))


class Extractors:
    """Per-image feature extractors, built on first use."""

    def __init__(self, research, device):
        self.research, self.device, self.models = research, device, {}

    def weights(self, *parts):
        return os.path.join(self.research, "models", *parts)

    def tensor(self, rgb, gray=False):
        import torch
        t = torch.from_numpy(rgb).to(self.device).permute(2, 0, 1).float().div(255)[None]
        if gray:
            t = (0.299 * t[:, 0] + 0.587 * t[:, 1] + 0.114 * t[:, 2])[:, None]
        return t

    def siftlow(self, rgb, kp):
        return self.sift(rgb, kp, SIFT_LOW_CONTRAST)

    def sift(self, rgb, kp, contrast=0.04):
        import cv2
        key = ("sift", kp, contrast)
        if key not in self.models:
            self.models[key] = cv2.SIFT_create(nfeatures=kp, contrastThreshold=contrast)
        points, desc = self.models[key].detectAndCompute(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), None)
        if desc is None:
            return np.zeros((0, 2), np.float32), np.zeros((0, 128), np.float32), np.zeros(0, np.float32), np.zeros(0, np.float32)
        points, desc = points[:kp], desc[:kp]
        desc = np.sqrt(desc / (desc.sum(1, keepdims=True) + 1e-7)).astype(np.float32)
        return (np.array([p.pt for p in points], np.float32), desc, np.array([p.size for p in points], np.float32),
                np.deg2rad(np.array([p.angle for p in points], np.float32)))

    def aliked(self, rgb, kp):
        import kornia.feature as KF
        import torch
        if "aliked" not in self.models:
            model = KF.ALIKED(model_name="aliked-n16", max_num_keypoints=kp, detection_threshold=0.0)
            model.load_state_dict(torch.load(self.weights("aliked", "aliked-n16.pth"), map_location="cpu", weights_only=True))
            self.models["aliked"] = model.eval().to(self.device)
        model = self.models["aliked"]
        model.max_num_keypoints = kp
        f = model(self.tensor(rgb))[0]
        return f.keypoints.float().cpu().numpy(), f.descriptors.float().cpu().numpy()

    def disk(self, rgb, kp):
        import kornia.feature as KF
        import torch
        if "disk" not in self.models:
            model = KF.DISK()
            model.load_state_dict(torch.load(self.weights("disk", "depth-save.pth"), map_location="cpu", weights_only=True)["extractor"])
            self.models["disk"] = model.eval().to(self.device)
        f = self.models["disk"](self.tensor(rgb), n=kp, pad_if_not_divisible=True)[0]
        return f.keypoints.float().cpu().numpy(), f.descriptors.float().cpu().numpy()

    def xfeat_model(self):
        import kornia.feature as KF
        import torch
        if "xfeat" not in self.models:
            model = KF.XFeat()
            model.net.load_state_dict(torch.load(self.weights("xfeat", "xfeat.pt"), map_location="cpu", weights_only=True))
            self.models["xfeat"] = model.eval().to(self.device)
        return self.models["xfeat"]

    def xfeat(self, rgb, kp):
        f = self.xfeat_model().detectAndCompute(self.tensor(rgb), top_k=kp)[0]
        return f["keypoints"].float().cpu().numpy(), f["descriptors"].float().cpu().numpy()

    def superpoint(self, rgb, kp):
        import torch
        from transformers import SuperPointForKeypointDetection
        if "superpoint" not in self.models:
            self.models["superpoint"] = SuperPointForKeypointDetection.from_pretrained(self.weights("superpoint")).eval().to(self.device)
        model = self.models["superpoint"]
        model.config.max_keypoints = kp
        out = model(pixel_values=self.tensor(rgb))
        keep = out.mask[0].bool()
        size = torch.tensor([rgb.shape[1], rgb.shape[0]], device=self.device)
        return (out.keypoints[0][keep] * size).float().cpu().numpy(), out.descriptors[0][keep].float().cpu().numpy()

    def dedode(self, rgb, kp):
        import kornia.feature as KF
        import torch
        if "dedode" not in self.models:
            model = KF.DeDoDe(detector_model="L", descriptor_model="B", amp_dtype=torch.float16)
            model.detector.load_state_dict(torch.load(self.weights("dedode", "dedode_detector_L_v2.pth"), map_location="cpu", weights_only=True))
            model.descriptor.load_state_dict(torch.load(self.weights("dedode", "dedode_descriptor_B.pth"), map_location="cpu", weights_only=True))
            self.models["dedode"] = model.eval().to(self.device)
        n = min(kp, rgb.shape[0] * rgb.shape[1] // 16)
        points, _, desc = self.models["dedode"](self.tensor(rgb), n=n)
        desc = torch.nn.functional.normalize(desc[0].float(), dim=-1)
        return points[0].float().cpu().numpy(), desc.cpu().numpy()

    def extract(self, conf, rgb):
        """Features of a working copy, with the reduced levels' for ms."""
        import cv2
        fn = getattr(self, conf["feat"])
        levels = [1.0]
        if conf["ms"]:
            levels += [f for f in (0.5, 0.25, 0.125) if min(rgb.shape[:2]) * f >= 48]
        total = sum(f * f for f in levels)
        parts = []
        for f in levels:
            im = rgb if f == 1 else cv2.resize(rgb, (round(rgb.shape[1] * f), round(rgb.shape[0] * f)), interpolation=cv2.INTER_AREA)
            out = fn(im, max(64, round(conf["kp"] * f * f / total)))
            parts.append((out[0] / f, out[1]) + tuple(out[2:]))
        kpts = np.concatenate([p[0] for p in parts])
        desc = np.concatenate([p[1] for p in parts])
        scales = oris = None
        if len(parts[0]) > 2:
            scales = np.concatenate([p[2] / f for p, f in zip(parts, levels)])
            oris = np.concatenate([p[3] for p in parts])
        return Features(kpts, desc, (rgb.shape[1], rgb.shape[0]), scales, oris)


class Matchers:
    def __init__(self, research, device):
        self.research, self.device, self.models = research, device, {}

    def mnn(self, conf, fa, fb):
        """Mutual nearest neighbours of b's descriptors among a's; SIFT and
        the learned ones with the ratio test, XFeat by its cosine floor."""
        import torch
        if len(fa.desc) < 2 or len(fb.desc) < 2:
            return np.zeros((0, 2), np.int64)
        da = torch.from_numpy(fa.desc).to(self.device)
        db = torch.from_numpy(fb.desc).to(self.device)
        sim = db @ da.T
        top = sim.topk(2, dim=1)
        nearest_b = sim.argmax(0)
        ib = torch.arange(len(db), device=self.device)
        ia = top.indices[:, 0]
        ok = nearest_b[ia] == ib
        if conf["feat"] == "xfeat":
            ok &= top.values[:, 0] > XFEAT_COSINE
        else:
            ratio = RATIO.get(conf["feat"], RATIO_LEARNED)
            d1 = (2 - 2 * top.values[:, 0]).clamp(min=0).sqrt()
            d2 = (2 - 2 * top.values[:, 1]).clamp(min=0).sqrt()
            ok &= d1 < ratio * d2
        return torch.stack([ia[ok], ib[ok]], 1).cpu().numpy()

    def lg(self, conf, fa, fb):
        import kornia.feature as KF
        import torch
        name = "sift" if conf["feat"].startswith("sift") else conf["feat"]
        if name not in self.models:
            preset = {k: v for k, v in KF.LightGlue.features[name].items() if k != "weights"}
            model = KF.LightGlue(features=None, **preset)
            file = "xfeat-lighterglue.pt" if name == "xfeat" else name + "_lightglue.pth"
            state = torch.load(os.path.join(self.research, "models", "xfeat" if name == "xfeat" else "lightglue", file),
                               map_location="cpu", weights_only=True)
            # The key renames kornia's own loader applies to these checkpoints.
            state = {(k[len("matcher."):] if k.startswith("matcher.") else k): v for k, v in state.items()}
            for i in range(model.conf.n_layers):
                state = {k.replace(f"self_attn.{i}", f"transformers.{i}.self_attn"): v for k, v in state.items()}
                state = {k.replace(f"cross_attn.{i}", f"transformers.{i}.cross_attn"): v for k, v in state.items()}
            missing = model.load_state_dict(state, strict=False).missing_keys
            learned = dict(model.named_parameters())
            if any(k in learned for k in missing):
                sys.exit(f"LightGlue weights for {name} lack {[k for k in missing if k in learned][:3]}")
            self.models[name] = model.eval().to(self.device)
        if len(fa.desc) < 2 or len(fb.desc) < 2:
            return np.zeros((0, 2), np.int64)

        def side(f):
            d = {"keypoints": torch.from_numpy(f.kpts).to(self.device)[None],
                 "descriptors": torch.from_numpy(f.desc).to(self.device)[None],
                 "image_size": torch.tensor([f.size], device=self.device, dtype=torch.float32)}
            if f.scales is not None:
                d["scales"] = torch.from_numpy(f.scales).to(self.device)[None]
                d["oris"] = torch.from_numpy(f.oris).to(self.device)[None]
            return d

        out = self.models[name]({"image0": side(fa), "image1": side(fb)})
        return out["matches"][0].cpu().numpy()


def eloftr_points(research, device, models, a, b, side):
    """Matched points (a's and b's working pixels) by EfficientLoFTR, each
    picture resized to side x side as its processor does."""
    import cv2
    import torch
    from transformers import EfficientLoFTRForKeypointMatching
    if "eloftr" not in models:
        models["eloftr"] = EfficientLoFTRForKeypointMatching.from_pretrained(os.path.join(research, "models", "eloftr")).eval().to(device)
    pair = [cv2.resize(x, (side, side), interpolation=cv2.INTER_AREA if max(x.shape[:2]) > side else cv2.INTER_LINEAR) for x in (a, b)]
    x = torch.from_numpy(np.stack(pair)).to(device).permute(0, 3, 1, 2).float().div(255)[None]
    out = models["eloftr"](pixel_values=x)
    match, score = out.matches[0, 0], out.matching_scores[0, 0]
    keep = (match >= 0) & (score > 0.2)
    pa = out.keypoints[0, 0][keep] * torch.tensor([a.shape[1], a.shape[0]], device=device)
    pb = out.keypoints[0, 1][match[keep]] * torch.tensor([b.shape[1], b.shape[0]], device=device)
    return pa.float().cpu().numpy(), pb.float().cpu().numpy()


def similarity(pa, pb, threshold):
    """The similarity from b's points to a's with the most inliers within
    `threshold` of a: (m0, m1, m2, m3), the inliers' mask."""
    import cv2
    if len(pa) < 3:
        return None, np.zeros(len(pa), bool)
    pa, pb = pa.astype(np.float32), pb.astype(np.float32)

    def score(M):
        if M is None:
            return -1, None
        proj = pb @ M[:, :2].T + M[:, 2]
        inl = np.linalg.norm(proj - pa, axis=1) < threshold
        return int(inl.sum()), inl

    best = (-1, None, None)
    M, _ = cv2.estimateAffinePartial2D(pb, pa, method=cv2.RANSAC, ransacReprojThreshold=threshold, maxIters=10000, confidence=0.9999)
    n, inl = score(M)
    if n > best[0]:
        best = (n, M, inl)
    A, mask = cv2.estimateAffine2D(pb, pa, method=cv2.USAC_MAGSAC, ransacReprojThreshold=threshold, maxIters=10000, confidence=0.9999)
    if A is not None and mask is not None and int(mask.sum()) >= 3:
        keep = mask.ravel().astype(bool)
        M2, _ = cv2.estimateAffinePartial2D(pb[keep], pa[keep], method=cv2.LMEDS)
        n, inl = score(M2)
        if n > best[0]:
            best = (n, M2, inl)
    n, M, inl = best
    if M is None or n < 2:
        return None, np.zeros(len(pa), bool)
    return (float(M[0, 0]), float(M[1, 0]), float(M[0, 2]), float(M[1, 2])), inl


def corner_error(m, row, size_a, size_b):
    """The largest distance between b's mapped corners and the true box's,
    as a share of a's long side; None without a box."""
    if not row.get("x0"):
        return None
    wb, hb = size_b
    corners = np.array([[0, 0], [wb, 0], [wb, hb], [0, hb]], np.float64)
    mapped = corners @ np.array([[m[0], m[1]], [-m[1], m[0]]]) + [m[2], m[3]]
    x0, y0, x1, y1 = (float(row[k]) for k in ("x0", "y0", "x1", "y1"))
    truth = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
    return float(np.linalg.norm(mapped - truth, axis=1).max() / max(size_a))


def hull_share(points, size_b):
    import cv2
    if len(points) < 3:
        return 0.0
    return float(cv2.contourArea(cv2.convexHull(points.astype(np.float32))) / (size_b[0] * size_b[1]))


def ncc_fit(a_full, b_full, side):
    """Where b's central part lies in a, by normalised correlation of the
    colour pictures: b's middle (NCC_CENTRE of each side, so a logo or frame
    at its edge stays out) as the template, tried at every size from as
    large as fits a's coarse copy down to NCC_MIN_SIDE px in steps of
    NCC_STEP, then again around the best at a's working size.
    Returns (m0, m1, m2, m3) from b's pixels to a's, and the peak."""
    import cv2
    hb, wb = b_full.shape[:2]
    cx0, cy0 = round(wb * (1 - NCC_CENTRE) / 2), round(hb * (1 - NCC_CENTRE) / 2)
    centre = b_full[cy0:hb - cy0, cx0:wb - cx0]
    ch, cw = centre.shape[:2]
    if min(ch, cw) < 8:
        return None, 0.0

    def resized(im, f):
        size = (max(1, round(im.shape[1] * f)), max(1, round(im.shape[0] * f)))
        return cv2.resize(im, size, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)

    def peak(target, g, window=None):
        """The best place of the template at factor g in target (or in the window of it), as (value, x, y)."""
        t = resized(centre, g)
        x0 = y0 = 0
        if window:
            x0, y0 = max(0, window[0]), max(0, window[1])
            target = target[y0:window[3], x0:window[2]]
        if t.shape[0] < 6 or t.shape[1] < 6 or t.shape[0] > target.shape[0] or t.shape[1] > target.shape[1]:
            return -1.0, 0, 0
        if float(t.std()) < 1.0:
            return -1.0, 0, 0
        res = cv2.matchTemplate(target, t, cv2.TM_CCOEFF_NORMED)
        _, value, _, at = cv2.minMaxLoc(res)
        return float(value), at[0] + x0, at[1] + y0

    fa_coarse = min(1.0, NCC_COARSE_SIDE / max(a_full.shape[:2]))
    a_coarse = resized(a_full, fa_coarse) if fa_coarse < 1 else a_full
    g = min(a_coarse.shape[1] / cw, a_coarse.shape[0] / ch, 4.0)
    best = (-1.0, 0, 0, g)
    while g * max(cw, ch) >= NCC_MIN_SIDE:
        value, x, y = peak(a_coarse, g)
        if value > best[0]:
            best = (value, x, y, g)
        g /= NCC_STEP
    if best[0] < 0:
        return None, 0.0
    fa = min(1.0, side / max(a_full.shape[:2]))
    a_fine = resized(a_full, fa) if fa < 1 else a_full
    up = fa / fa_coarse
    fine = (-1.0, 0, 0, best[3] * up)
    for k in range(-4, 5):
        g = best[3] * up * NCC_STEP ** (k / 4)
        tw, th = cw * g, ch * g
        margin = round(0.08 * max(tw, th) + 8)
        x, y = round(best[1] * up), round(best[2] * up)
        value, px, py = peak(a_fine, g, (x - margin, y - margin, round(x + tw) + margin, round(y + th) + margin))
        if value > fine[0]:
            fine = (value, px, py, g)
    if fine[0] < 0:
        return None, 0.0
    value, px, py, g = fine
    return (g / fa, 0.0, (px - cx0 * g) / fa, (py - cy0 * g) / fa), value


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("research")
    ap.add_argument("method")
    ap.add_argument("--groups")
    ap.add_argument("--device")
    ap.add_argument("--mirror", action="store_true")
    ap.add_argument("--mirror-descriptors", action="store_true")
    ap.add_argument("--turn", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--out")
    a = ap.parse_args()
    research = os.path.abspath(a.research)
    sys.path[:0] = [os.path.join(research, "pylib", "cv"), os.path.join(research, "pylib", "kornia")]
    import cv2
    import torch
    torch.set_grad_enabled(False)
    torch.set_num_threads(4)
    cv2.setNumThreads(4)
    conf = parse_method(a.method)
    device = a.device or ("cuda" if torch.cuda.is_available() else "cpu")
    pairwise = conf["feat"] in ("eloftr", "xfeatstar", "ncc")
    if conf["feat"] == "ncc":
        device = "cpu"
    if not pairwise and conf["matcher"] not in ("mnn", "lg"):
        sys.exit("matcher must be mnn or lg")
    out_dir = a.out or os.path.join(research, "results", "crop-matchers")
    os.makedirs(out_dir, exist_ok=True)
    if a.mirror_descriptors and not (conf["feat"].startswith("sift") and conf["matcher"] == "mnn"):
        sys.exit("--mirror-descriptors is for sift+mnn")
    suffix = "~mirror" if a.mirror else "~mirrordesc" if a.mirror_descriptors else "~turn" if a.turn else ""
    out_path = os.path.join(out_dir, f"pairs-{a.method}{suffix}.tsv")
    done = set()
    if os.path.exists(out_path):
        with open(out_path, encoding="utf-8", newline="") as f:
            done = {r["id"] for r in csv.DictReader(f, delimiter="\t")}
    pairs = [p for p in read_pairs(research, a.groups.split(",") if a.groups else None) if p["id"] not in done]
    if a.limit:
        pairs = pairs[:a.limit]
    extractors, matchers, pair_models = Extractors(research, device), Matchers(research, device), {}
    cache = {}
    cold = {"extract": not pairwise, "match": True}

    def sync():
        if device == "cuda":
            torch.cuda.synchronize()

    def image(path, mirror):
        """(the picture, its working copy's scale, the full size, features,
        seconds to load and to extract), kept for the last few images. The
        picture is the working copy, or for ncc the full one."""
        key = (path, mirror)
        if key not in cache:
            t = time.perf_counter()
            rgb = load_rgb(os.path.join(research, path))
            if mirror is True:
                rgb = np.ascontiguousarray(rgb[:, ::-1])
            elif mirror == "turn":
                rgb = np.ascontiguousarray(np.rot90(rgb, -1))
            size = (rgb.shape[1], rgb.shape[0])
            if conf["feat"] == "ncc":
                small, f = rgb, 1.0
            else:
                small, f = reduce_to_side(rgb, conf["side"])
            del rgb
            t_load = time.perf_counter() - t
            feats, t_ext = None, 0.0
            if not pairwise:
                # A model's first call also builds its kernels, which is not
                # the extraction's time: the first image is extracted twice.
                for _ in range(2 if cold["extract"] else 1):
                    sync()
                    t = time.perf_counter()
                    feats = extractors.extract(conf, small)
                    sync()
                    t_ext = time.perf_counter() - t
                cold["extract"] = False
                if mirror == "descriptors":
                    feats = mirrored_sift(feats)
            while len(cache) >= (2 if conf["feat"] == "ncc" else 6):
                cache.pop(next(iter(cache)))
            cache[key] = (small, f, size, feats, t_load, t_ext)
        cache[key] = cache.pop(key)  # the last used image leaves last
        return cache[key]

    def align(p):
        sa, fa_scale, size_a, fa, tl_a, te_a = image(p["a"], False)
        sb, fb_scale, size_b, fb, tl_b, te_b = image(p["b"], "descriptors" if a.mirror_descriptors else "turn" if a.turn else a.mirror)
        score = None
        for _ in range(2 if cold["match"] else 1):
            sync()
            t = time.perf_counter()
            if conf["feat"] == "ncc":
                m, score = ncc_fit(sa, sb, conf["side"])
                pa = pb = pb_full = np.zeros((0, 2), np.float32)
                inl = np.zeros(0, bool)
            else:
                if conf["feat"] == "eloftr":
                    pa, pb = eloftr_points(research, device, pair_models, sa, sb, conf["side"])
                elif conf["feat"] == "xfeatstar":
                    ta, tb = extractors.tensor(sa), extractors.tensor(sb)
                    # One call takes a batch of equal sizes: both are padded
                    # at the right and bottom to the larger, and matches in
                    # the padding dropped.
                    h, wd = max(ta.shape[-2], tb.shape[-2]), max(ta.shape[-1], tb.shape[-1])
                    ta = torch.nn.functional.pad(ta, (0, wd - ta.shape[-1], 0, h - ta.shape[-2]))
                    tb = torch.nn.functional.pad(tb, (0, wd - tb.shape[-1], 0, h - tb.shape[-2]))
                    qa, qb = extractors.xfeat_model().match_xfeat_star(ta, tb, top_k=conf["kp"])
                    pa, pb = qa.float().cpu().numpy(), qb.float().cpu().numpy()
                    inside = ((pb[:, 0] < sb.shape[1]) & (pb[:, 1] < sb.shape[0]) &
                              (pa[:, 0] < sa.shape[1]) & (pa[:, 1] < sa.shape[0]))
                    pa, pb = pa[inside], pb[inside]
                else:
                    idx = getattr(matchers, conf["matcher"])(conf, fa, fb)
                    pa, pb = fa.kpts[idx[:, 0]], fb.kpts[idx[:, 1]]
                # Fitted in full-size pixels, the threshold 3 px of a's working copy.
                pa_full, pb_full = pa / fa_scale, pb / fb_scale
                m, inl = similarity(pa_full, pb_full, INLIER_PX / fa_scale)
            sync()
            t_match = time.perf_counter() - t
        cold["match"] = False
        row = dict(id=p["id"], group=p["group"], kind=p["kind"], share=p["share"], variant=p["variant"], mirror=p["mirror"],
                   na="" if fa is None else len(fa.kpts), nb="" if fb is None else len(fb.kpts), matches=len(pa),
                   inliers=int(inl.sum()), score="" if score is None else f"{score:.4f}", t_load=f"{tl_a + tl_b:.3f}",
                   t_extract_a=f"{te_a:.4f}", t_extract_b=f"{te_b:.4f}", t_match=f"{t_match:.4f}", device=device)
        if m is not None:
            hull = "" if score is not None else f"{hull_share(pb_full[inl], size_b):.4f}"
            if a.turn:
                # From the turned b to b as stored: a point (x, y) of b lies
                # at (height - 1 - y, x) of the turned picture.
                size_b = (size_b[1], size_b[0])
                m = (-m[1], m[0], m[0] * (size_b[1] - 1) + m[2], m[1] * (size_b[1] - 1) + m[3])
            err = corner_error(m, p, size_a, size_b)
            row.update(m0=f"{m[0]:.6f}", m1=f"{m[1]:.6f}", m2=f"{m[2]:.2f}", m3=f"{m[3]:.2f}",
                       scale=f"{math.hypot(m[0], m[1]):.4f}", turn=f"{math.degrees(math.atan2(m[1], m[0])):.2f}",
                       err="" if err is None else f"{err:.5f}",
                       hull=hull)
        return row

    new_file = not os.path.exists(out_path) or os.path.getsize(out_path) == 0
    failed = 0
    with open(out_path, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLUMNS, delimiter="\t", lineterminator="\n", restval="")
        if new_file:
            w.writeheader()
        for i, p in enumerate(pairs):
            row = None
            for attempt in range(4):
                # A large picture can fail to load while other programs hold
                # the memory: wait and try again; a pair that keeps failing
                # stays out of the file, for the next run.
                try:
                    row = align(p)
                    break
                except (MemoryError, cv2_error(), torch.OutOfMemoryError) as e:
                    print(f"{p['id']}: {type(e).__name__}, attempt {attempt + 1}", flush=True)
                    cache.clear()
                    gc.collect()
                    if device == "cuda":
                        torch.cuda.empty_cache()
                    time.sleep(10)
            if row is None:
                failed += 1
                continue
            w.writerow(row)
            f.flush()
            if i % 50 == 0:
                print(f"{a.method}: {i} of {len(pairs)}", flush=True)
    print(f"{a.method}: done, {failed} pairs failed, {out_path}")


def cv2_error():
    import cv2
    return cv2.error


if __name__ == "__main__":
    main()
