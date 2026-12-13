"""Candidate retrieval for the crop search: for every made crop
(crop_set.py's made and crop-test sets), the rank of its true source among
the gallery's pictures by each descriptor, to see whether a stage that
costs one comparison per gallery picture can stand in for the keypoint
index.

    python crop_retrieval.py <research folder> <stage>... [--device cuda|cpu]
                             [--batch N] [--words N]

Stages, each kept in <research>\\cache\\crop-matchers\\ and skipped when its
file exists:

  sscd    SSCD (sscd_disc_mixup, TorchScript) of every gallery picture
          whole and of its windows, each squashed to 256 x 256: 3 x 3
          windows of half its sides and 7 x 7 of a quarter, each a half
          window apart; and of every query whole.
  dino    DINOv2 ViT-S/14: the CLS token at 224 x 224 of every picture, and
          the patch tokens of a gallery picture at 448 x 448 averaged over
          the same windows, of a query at 224 x 224 over the whole.
  sift    RootSIFT of every picture (the gallery's working copies; contrast
          threshold SIFT_CONTRAST, the SIFT_KEYPOINTS strongest).
  words   a vocabulary of --words visual words (k-means on WORD_SAMPLE
          descriptors a picture, the made set's and crop test's sources
          left out), every picture's word counts, and a VLAD over
          VLAD_WORDS words.
  rank    the ranks, written to <research>\\results\\crop-matchers\\
          retrieval.tsv (query, method, rank of the true source, gallery
          size) and retrieval-cost.tsv (seconds a picture, bytes a picture).

Methods ranked: sscd-whole, sscd-9 (whole and the nine half windows, the
best of them), sscd-58 (all windows); dino-cls, dino-9, dino-58 likewise;
bow-cosine (tf-idf, cosine), bow-contained (the query's words found in the
gallery picture, idf-weighted, not divided by the picture's own length:
a crop holds a part of its source's words); vlad; and bow+fit, the
SV_TOP best of bow-contained matched to the query (RootSIFT, mutual
neighbours, ratio test, similarity fit) and ordered by inliers.

A gallery picture that SSCD puts within RELATED of a query's source, whole
against whole, is another version of it: it is left out of that query's
ranking, neither a hit nor a distractor.

Run with a Python that has torch and timm (with -I -B).
"""
import argparse
import csv
import os
import sys
import time

import numpy as np

SIFT_CONTRAST = 0.01
SIFT_KEYPOINTS = 4000
WORD_SAMPLE = 400
VLAD_WORDS = 64
SV_TOP = 20
RELATED = 0.5
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)
TAG = "Signature: 8a477f597d28d172789f06886806bc55\n# Rebuilt by the fork's plan/tools/crop_retrieval.py\n"


def read_tsv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def load_rgb(path):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    return np.asarray(Image.open(path).convert("RGB"))


def windows(levels=(1, 3, 7)):
    """Windows as (level, x0, y0, x1, y1) in shares of the picture: the
    whole, then n x n windows of 2 / (n + 1) of each side."""
    out = []
    for level, n in enumerate(levels):
        size = 2 / (n + 1)
        for j in range(n):
            for i in range(n):
                out.append((level, i * size / 2, j * size / 2, i * size / 2 + size, j * size / 2 + size))
    return out


class Data:
    def __init__(self, research):
        self.research = research
        self.cache = os.path.join(research, "cache", "crop-matchers")
        os.makedirs(self.cache, exist_ok=True)
        tag = os.path.join(self.cache, "CACHEDIR.TAG")
        if not os.path.exists(tag):
            with open(tag, "w", encoding="ascii", newline="\n") as f:
                f.write(TAG)
        root = os.path.join(research, "set-crops")
        self.gallery = read_tsv(os.path.join(root, "gallery", "gallery.tsv"))
        self.index = {g["name"]: i for i, g in enumerate(self.gallery)}
        self.queries = []
        for part in ("made", "crop-test"):
            for p in read_tsv(os.path.join(root, part, "pairs.tsv")):
                stem = os.path.splitext(os.path.basename(p["a"]))[0]
                p["source"] = self.index[("o" if part == "made" else "t-") + stem]
                self.queries.append(p)

    def path(self, relative):
        return os.path.join(self.research, relative)

    def images(self):
        """Every picture's path: the gallery's, then the queries'."""
        return [self.path(g["file"]) for g in self.gallery] + [self.path(q["b"]) for q in self.queries]


def batches(items, n):
    for i in range(0, len(items), n):
        yield items[i:i + n]


def to_tensor(arrays, device, half):
    import torch
    x = torch.from_numpy(np.stack(arrays)).to(device).permute(0, 3, 1, 2).float().div(255)
    x = (x - torch.tensor(MEAN, device=device)[None, :, None, None]) / torch.tensor(STD, device=device)[None, :, None, None]
    return x.half() if half else x


def stage_sscd(data, device, batch):
    import cv2
    import torch
    out = os.path.join(data.cache, "sscd.npz")
    if os.path.exists(out):
        return
    # Float32 on every device: in float16 this model gives every picture the
    # same descriptor (two different pictures come out at a cosine of 1).
    model = torch.jit.load(os.path.join(data.research, "models", "sscd", "sscd_disc_mixup.torchscript.pt"), map_location=device).eval()
    wins = windows()

    def embed(arrays):
        parts = []
        for chunk in batches(arrays, batch):
            parts.append(torch.nn.functional.normalize(model(to_tensor(chunk, device, False)).float(), dim=1).cpu().numpy())
        return np.concatenate(parts)

    def squash(im):
        return cv2.resize(im, (256, 256), interpolation=cv2.INTER_AREA if min(im.shape[:2]) > 256 else cv2.INTER_LINEAR)

    gallery = np.zeros((len(data.gallery), len(wins), 512), np.float16)
    seconds = 0.0
    for i, g in enumerate(data.gallery):
        im = load_rgb(data.path(g["file"]))
        h, w = im.shape[:2]
        t = time.perf_counter()
        crops = [squash(im[round(y0 * h):round(y1 * h), round(x0 * w):round(x1 * w)]) for _, x0, y0, x1, y1 in wins]
        gallery[i] = embed(crops)
        seconds += time.perf_counter() - t
        if i % 200 == 0:
            print("sscd gallery", i, flush=True)
    queries = np.zeros((len(data.queries), 512), np.float16)
    for i, q in enumerate(data.queries):
        queries[i] = embed([squash(load_rgb(data.path(q["b"])))])[0]
    np.savez(out, gallery=gallery, queries=queries, seconds=seconds / len(data.gallery), device=device)


def stage_dino(data, device, batch):
    import cv2
    import timm
    import torch
    from timm.models.vision_transformer import checkpoint_filter_fn
    out = os.path.join(data.cache, "dino.npz")
    if os.path.exists(out):
        return
    model = timm.create_model("vit_small_patch14_dinov2", pretrained=False, num_classes=0, dynamic_img_size=True)
    state = torch.load(os.path.join(data.research, "models", "dinov2", "dinov2_vits14_pretrain.pth"), map_location="cpu", weights_only=True)
    model.load_state_dict(checkpoint_filter_fn(state, model), strict=True)
    model = model.to(device).eval()
    wins = windows()

    def tokens(im, side):
        x = to_tensor([cv2.resize(im, (side, side), interpolation=cv2.INTER_AREA if min(im.shape[:2]) > side else cv2.INTER_CUBIC)], device, False)
        t = model.forward_features(x)[0].float()
        return t[0], t[model.num_prefix_tokens:].reshape(side // 14, side // 14, -1)

    def unit(v):
        return torch.nn.functional.normalize(v, dim=-1).cpu().numpy()

    cls = np.zeros((len(data.gallery), 384), np.float16)
    win = np.zeros((len(data.gallery), len(wins), 384), np.float16)
    seconds = 0.0
    for i, g in enumerate(data.gallery):
        im = load_rgb(data.path(g["file"]))
        t = time.perf_counter()
        cls[i] = unit(tokens(im, 224)[0])
        _, grid = tokens(im, 448)
        n = grid.shape[0]
        for k, (_, x0, y0, x1, y1) in enumerate(wins):
            win[i, k] = unit(grid[round(y0 * n):round(y1 * n), round(x0 * n):round(x1 * n)].mean((0, 1)))
        seconds += time.perf_counter() - t
        if i % 200 == 0:
            print("dino gallery", i, flush=True)
    qcls = np.zeros((len(data.queries), 384), np.float16)
    qmean = np.zeros((len(data.queries), 384), np.float16)
    for i, q in enumerate(data.queries):
        c, grid = tokens(load_rgb(data.path(q["b"])), 224)
        qcls[i], qmean[i] = unit(c), unit(grid.mean((0, 1)))
    np.savez(out, cls=cls, windows=win, qcls=qcls, qmean=qmean, seconds=seconds / len(data.gallery), device=device)


def sift_file(data, path):
    name = os.path.relpath(path, data.research).replace("\\", "_").replace("/", "_")
    return os.path.join(data.cache, "sift", name + ".npz")


def load_sift(data, path):
    """(keypoints, RootSIFT descriptors as float32) of a picture."""
    z = np.load(sift_file(data, path))
    d = z["desc"].astype(np.float32)
    return z["kpts"], np.sqrt(d / (d.sum(1, keepdims=True) + 1e-7))


def stage_sift(data):
    import cv2
    cv2.setNumThreads(4)
    os.makedirs(os.path.join(data.cache, "sift"), exist_ok=True)
    sift = cv2.SIFT_create(nfeatures=SIFT_KEYPOINTS, contrastThreshold=SIFT_CONTRAST)
    done = os.path.join(data.cache, "sift.tsv")
    if os.path.exists(done):
        return
    seconds, count = 0.0, 0
    for i, path in enumerate(data.images()):
        out = sift_file(data, path)
        if os.path.exists(out):
            continue
        gray = cv2.cvtColor(load_rgb(path), cv2.COLOR_RGB2GRAY)
        t = time.perf_counter()
        points, desc = sift.detectAndCompute(gray, None)
        if i < len(data.gallery):
            seconds += time.perf_counter() - t
            count += 1
        if desc is None:
            kpts, desc = np.zeros((0, 2), np.float32), np.zeros((0, 128), np.uint8)
        else:
            kpts, desc = np.array([p.pt for p in points[:SIFT_KEYPOINTS]], np.float32), desc[:SIFT_KEYPOINTS].astype(np.uint8)
        np.savez(out, kpts=kpts, desc=desc)
        if i % 200 == 0:
            print("sift", i, "of", len(data.images()), flush=True)
    with open(done, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"seconds\t{seconds / max(count, 1):.4f}\n")


def nearest(x, centres, device, chunk=1024):
    """The nearest centre of each row of x, on the device; a chunk's
    distances take chunk x centres x 4 bytes there."""
    import torch
    c = torch.from_numpy(centres).to(device)
    c2 = (c * c).sum(1)
    out = np.zeros(len(x), np.int64)
    for i in range(0, len(x), chunk):
        part = torch.from_numpy(x[i:i + chunk]).to(device)
        out[i:i + chunk] = (c2[None] - 2 * part @ c.T).argmin(1).cpu().numpy()
    return out


def kmeans(x, k, device, rounds, seed):
    rng = np.random.default_rng(seed)
    centres = x[rng.choice(len(x), k, replace=False)].copy()
    for r in range(rounds):
        assign = nearest(x, centres, device)
        sums = np.zeros_like(centres)
        np.add.at(sums, assign, x)
        counts = np.bincount(assign, minlength=k)
        filled = counts > 0
        centres[filled] = sums[filled] / counts[filled, None]
        # An empty word takes a random descriptor, so every word is used.
        centres[~filled] = x[rng.choice(len(x), int((~filled).sum()), replace=False)]
        print(f"k-means {k}: round {r + 1} of {rounds}, {int((~filled).sum())} empty", flush=True)
    return centres


def stage_words(data, device, words):
    out = os.path.join(data.cache, f"words-{words}.npz")
    if os.path.exists(out):
        return
    rng = np.random.default_rng(1)
    sample = []
    for g in data.gallery:
        if g["role"] != "source":
            _, d = load_sift(data, data.path(g["file"]))
            if len(d):
                sample.append(d[rng.choice(len(d), min(WORD_SAMPLE, len(d)), replace=False)])
    sample = np.concatenate(sample)
    print("vocabulary from", len(sample), "descriptors", flush=True)
    vocab = kmeans(sample, words, device, 12, 2)
    small = kmeans(sample[rng.choice(len(sample), min(len(sample), 200000), replace=False)], VLAD_WORDS, device, 15, 3)
    paths = data.images()
    rows, cols, vlad = [], [], np.zeros((len(paths), VLAD_WORDS * 128), np.float16)
    seconds = 0.0
    for i, path in enumerate(paths):
        _, d = load_sift(data, path)
        t = time.perf_counter()
        if len(d):
            w = nearest(d, vocab, device)
            rows.append(np.full(len(w), i, np.int32))
            cols.append(w.astype(np.int32))
            a = nearest(d, small, device)
            v = np.zeros((VLAD_WORDS, 128), np.float32)
            np.add.at(v, a, d - small[a])
            v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-9
            vlad[i] = (v / (np.linalg.norm(v) + 1e-9)).ravel()
        seconds += time.perf_counter() - t
        if i % 500 == 0:
            print("words", i, "of", len(paths), flush=True)
    np.savez(out, rows=np.concatenate(rows), cols=np.concatenate(cols), vlad=vlad, seconds=seconds / len(paths), device=device)


def rank_of(scores, source, related):
    """The 1-based rank of `source` by descending score, the related pictures left out."""
    better = scores > scores[source]
    better[related] = False
    return int(better.sum()) + 1


def stage_rank(data, device, words):
    import scipy.sparse as sp
    import torch
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from crop_matchers import similarity
    n_g, n_q = len(data.gallery), len(data.queries)
    sscd = np.load(os.path.join(data.cache, "sscd.npz"))
    dino = np.load(os.path.join(data.cache, "dino.npz"))
    wz = np.load(os.path.join(data.cache, f"words-{words}.npz"))
    wins = windows()
    upto = {name: [k for k, w in enumerate(wins) if w[0] <= level] for level, name in enumerate(("whole", "9", "58"))}
    sg = sscd["gallery"].astype(np.float32)
    whole = sg[:, 0]
    related = {}
    for q in data.queries:
        if q["source"] not in related:
            r = whole @ whole[q["source"]] >= RELATED
            r[q["source"]] = False
            related[q["source"]] = r
    methods = {}

    def best_window(gallery, queries, keep):
        """Each query's best cosine over the kept windows of each picture."""
        best = np.full((len(queries), len(gallery)), -1.0, np.float32)
        for k in keep:
            np.maximum(best, queries @ gallery[:, k].T, out=best)
        return best

    sq = sscd["queries"].astype(np.float32)
    for name, keep in upto.items():
        methods["sscd-" + name] = best_window(sg, sq, keep)
    dg, dq = dino["windows"].astype(np.float32), dino["qmean"].astype(np.float32)
    methods["dino-cls"] = dino["qcls"].astype(np.float32) @ dino["cls"].astype(np.float32).T
    for name, keep in list(upto.items())[1:]:
        methods["dino-" + name] = best_window(dg, dq, keep)
    counts = sp.csr_matrix((np.ones(len(wz["rows"]), np.float32), (wz["rows"], wz["cols"])), shape=(n_g + n_q, words))
    df = np.asarray((counts[:n_g] > 0).sum(0)).ravel()
    idf = np.log(n_g / np.maximum(df, 1)).astype(np.float32)
    tfidf = counts.multiply(idf[None]).tocsr()
    norms = np.sqrt(np.asarray(tfidf.multiply(tfidf).sum(1)).ravel()) + 1e-9
    unit = sp.diags(1 / norms) @ tfidf
    methods["bow-cosine"] = np.asarray((unit[n_g:] @ unit[:n_g].T).todense())
    # The query's words found in the picture: sum of idf^2 min(tf_q, tf_g).
    contained = np.zeros((n_q, n_g), np.float32)
    gallery_counts = counts[:n_g].tocsc()
    idf2 = idf * idf
    t = time.perf_counter()
    for i in range(n_q):
        row = counts[n_g + i]
        part = gallery_counts[:, row.indices].tocsr()
        part.data = np.minimum(part.data, row.data[part.indices]) * idf2[row.indices][part.indices]
        contained[i] = np.asarray(part.sum(1)).ravel()
    bow_seconds = (time.perf_counter() - t) / n_q
    methods["bow-contained"] = contained
    vlad = wz["vlad"].astype(np.float32)
    methods["vlad"] = vlad[n_g:] @ vlad[:n_g].T
    # The best of bow-contained, matched and fitted.
    fit = np.full((n_q, n_g), -1.0, np.float32)
    feats = {}

    def sift(path):
        if path not in feats:
            if len(feats) > 400:
                feats.clear()
            k, d = load_sift(data, path)
            feats[path] = (k, torch.from_numpy(d).to(device))
        return feats[path]

    t = time.perf_counter()
    for i, q in enumerate(data.queries):
        kq, dq_ = sift(data.path(q["b"]))
        scores = contained[i].copy()
        scores[related[q["source"]]] = -1
        for g in np.argsort(-scores)[:SV_TOP]:
            kg, dg_ = sift(data.path(data.gallery[g]["file"]))
            inliers = 0
            if len(kq) >= 2 and len(kg) >= 2:
                sim = dq_ @ dg_.T
                top = sim.topk(2, dim=1)
                ia = top.indices[:, 0]
                ok = sim.argmax(0)[ia] == torch.arange(len(kq), device=device)
                d1 = (2 - 2 * top.values[:, 0]).clamp(min=0).sqrt()
                d2 = (2 - 2 * top.values[:, 1]).clamp(min=0).sqrt()
                ok &= d1 < 0.8 * d2
                ok = ok.cpu().numpy()
                _, inl = similarity(kg[ia.cpu().numpy()[ok]], kq[ok], 3.0)
                inliers = int(inl.sum())
            fit[i, g] = inliers + scores[g] / (scores.max() + 1e-9) * 0.5
        if i % 100 == 0:
            print("fit", i, "of", n_q, flush=True)
    fit_seconds = (time.perf_counter() - t) / n_q
    methods["bow+fit"] = fit
    out_dir = os.path.join(data.research, "results", "crop-matchers")
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "retrieval.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("id\tgroup\tkind\tshare\tvariant\tmirror\tmethod\trank\tgallery\trelated\n")
        for i, q in enumerate(data.queries):
            rel = related[q["source"]]
            for name, scores in methods.items():
                # A source the fit never saw (not among the SV_TOP) ranks last, not next after them.
                rank = rank_of(scores[i], q["source"], rel) if scores[i][q["source"]] >= 0 or name != "bow+fit" else n_g - int(rel.sum())
                f.write(f"{q['id']}\t{q['group']}\t{q['note'] or q['group']}\t{q['share']}\t{q['variant']}\t{q['mirror']}\t{name}\t"
                        f"{rank}\t{n_g - int(rel.sum())}\t{int(rel.sum())}\n")
    with open(os.path.join(data.cache, "sift.tsv"), encoding="utf-8") as f:
        sift_seconds = float(f.read().split("\t")[1])
    with open(os.path.join(out_dir, "retrieval-cost.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("method\tseconds per picture\tdevice\tbytes per picture\tnote\n")
        f.write(f"sscd-whole\t{float(sscd['seconds']) / len(wins):.4f}\t{sscd['device']}\t{512 * 2}\t512 numbers as float16\n")
        f.write(f"sscd-9\t{float(sscd['seconds']) / len(wins) * 10:.4f}\t{sscd['device']}\t{512 * 2 * 10}\t10 descriptors\n")
        f.write(f"sscd-58\t{float(sscd['seconds']):.4f}\t{sscd['device']}\t{512 * 2 * len(wins)}\t{len(wins)} descriptors\n")
        f.write(f"dino-cls, dino-9, dino-58\t{float(dino['seconds']):.4f}\t{dino['device']}\t{384 * 2} to {384 * 2 * len(wins)}\t"
                "one pass at 224 px and one at 448 px for all windows\n")
        per = counts[:n_g].getnnz() / n_g
        f.write(f"bow\t{sift_seconds + float(wz['seconds']):.4f}\tcpu SIFT, {wz['device']} words\t{round(per * 6)}\t"
                f"{per:.0f} distinct words a picture at 6 bytes (word, count); the query against the gallery took {bow_seconds * 1000:.1f} ms\n")
        f.write(f"vlad\t{sift_seconds + float(wz['seconds']):.4f}\tcpu SIFT, {wz['device']} words\t{VLAD_WORDS * 128 * 2}\tfloat16\n")
        f.write(f"bow+fit\t\t{device}\t\tthe {SV_TOP} best matched and fitted: {fit_seconds:.3f} s a query, the keypoints kept as for sift+mnn\n")
    print("ranked", n_q, "queries against", n_g, "pictures")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("research")
    ap.add_argument("stages", nargs="+")
    ap.add_argument("--device")
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--words", type=int, default=32768)
    a = ap.parse_args()
    research = os.path.abspath(a.research)
    sys.path[:0] = [os.path.join(research, "pylib", "cv")]
    import torch
    torch.set_grad_enabled(False)
    torch.set_num_threads(4)
    device = a.device or ("cuda" if torch.cuda.is_available() else "cpu")
    data = Data(research)
    for stage in a.stages:
        if stage == "sscd":
            stage_sscd(data, device, a.batch)
        elif stage == "dino":
            stage_dino(data, device, a.batch)
        elif stage == "sift":
            stage_sift(data)
        elif stage == "words":
            stage_words(data, device, a.words)
        elif stage == "rank":
            stage_rank(data, device, a.words)
        else:
            sys.exit("unknown stage " + stage)
        print(stage, "done", flush=True)


if __name__ == "__main__":
    main()
