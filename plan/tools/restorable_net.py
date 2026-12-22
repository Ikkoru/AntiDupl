"""The small network restorable.py averages with its trees: training, its
answers without PyTorch, and its part of the table the core compiles.

One network answers all four questions the four sets of trees answer (a
subsampled file's own worth, the lower bound, the worth restored, the
upper bound), so it learns each from the others' files too. It is a plain
perceptron: every input clipped to the range the training files span,
brought to mean 0 and spread 1, then the HIDDEN layers with SiLU
(x / (1 + e^-x)) between them.

The clipping is load-bearing: the trees answer a file beyond the measured
ones (a picture larger than any that was restored) as they answer the
nearest measured one, and an unclipped network would run on along
whatever slope it had there.

train() makes several networks at once, one per list of training files,
which is what leaving pictures out costs: a batch of small matrices takes
the GPU no longer than one.
"""
import re

import numpy as np

HIDDEN = (96, 64, 32)
EPOCHS, BATCH, RATE, DECAY = 60, 256, 3e-3, 0.05
# The network's outputs: the percentile each is fitted to. The order is
# the core's (adRestorable.cpp, NetAnswers).
OWN, LOW, WORTH, HIGH = range(4)
PERCENTILES = (0.5, 0.05, 0.5, 0.95)


def train(x, own, share, lists, seed=0):
    """A network per list of file numbers. x: files x inputs; own: the own
    part, nan where the colour is stored whole; share: the share restored."""
    import torch
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    gen = torch.Generator(device=dev).manual_seed(seed)
    n = len(lists)
    size = min(len(files) for files in lists)
    ranges, inputs = [], []
    for files in lists:
        low, high = x[files].min(0), x[files].max(0)
        mean, spread = x[files].mean(0), x[files].std(0) + 1e-6
        ranges.append((low, high, mean, spread))
        inputs.append((np.clip(x, low, high) - mean) / spread)
    tensor = lambda v: torch.tensor(np.asarray(v), dtype=torch.float32, device=dev)
    inputs = tensor(np.array(inputs))
    truth = tensor(np.column_stack([np.nan_to_num(own), share, share, share]))
    counts = tensor(np.column_stack([np.isfinite(own), *[np.ones(len(share))] * 3]))
    percentile = tensor(PERCENTILES)
    sizes = [x.shape[1], *HIDDEN, len(PERCENTILES)]
    weights, biases = [], []
    for i, o in zip(sizes, sizes[1:]):
        weights.append(((torch.rand(n, i, o, device=dev, generator=gen) * 2 - 1) / i ** 0.5).requires_grad_())
        biases.append(((torch.rand(n, 1, o, device=dev, generator=gen) * 2 - 1) / i ** 0.5).requires_grad_())
    params = weights + biases
    # The weights kept are a running mean of the last steps', steadier than
    # any one step's.
    kept = [p.detach().clone() for p in params]
    steps = EPOCHS * (size // BATCH)
    opt = torch.optim.AdamW([{"params": weights, "weight_decay": DECAY}, {"params": biases, "weight_decay": 0.0}], lr=RATE)
    pace = torch.optim.lr_scheduler.OneCycleLR(opt, RATE, total_steps=steps, pct_start=0.06, div_factor=20, final_div_factor=200)
    each = torch.arange(n, device=dev)[:, None]
    files = [torch.tensor(np.asarray(f), device=dev) for f in lists]
    step = 0
    for _ in range(EPOCHS):
        order = torch.stack([f[torch.randperm(len(f), device=dev, generator=gen)][:size] for f in files])
        for at in range(0, size - BATCH + 1, BATCH):
            batch = order[:, at:at + BATCH]
            h = inputs[each, batch]
            for k, (w, b) in enumerate(zip(weights, biases)):
                h = torch.baddbmm(b, h, w)
                if k < len(HIDDEN):
                    h = torch.nn.functional.silu(h)
            off = truth[batch] - h
            loss = (torch.maximum(percentile * off, (percentile - 1) * off) * counts[batch]).mean((1, 2)).sum()
            opt.zero_grad(set_to_none=True)
            loss.backward()
            with torch.no_grad():
                norm = sum((p.grad ** 2).sum((1, 2)) for p in params).sqrt().clamp_min(1.0)
                for p in params:
                    p.grad /= norm[:, None, None]
            opt.step()
            pace.step()
            step += 1
            with torch.no_grad():
                torch._foreach_lerp_(kept, [p.detach() for p in params], 1 - min(0.998, (1 + step) / (10 + step)))
    layers = [p.cpu().numpy().astype(np.float64) for p in kept]
    m = len(weights)
    return [rounded((*ranges[k], [(layers[i][k], layers[m + i][k, 0]) for i in range(m)])) for k in range(n)]


def rounded(net):
    """The network at the digits the table holds, so that what is measured
    is what the core answers."""
    short = lambda v: np.array([float(f"{f:.7g}") for f in np.ravel(v)]).reshape(np.shape(v))
    low, high, mean, spread, layers = net
    return short(low), short(high), short(mean), short(spread), [(short(w), short(b)) for w, b in layers]


def answers(net, x):
    """The four outputs for one file's inputs or for many files'."""
    low, high, mean, spread, layers = net
    h = (np.clip(np.asarray(x, dtype=np.float64), low, high) - mean) / spread
    for k, (w, b) in enumerate(layers):
        h = h @ w + b
        if k < len(layers) - 1:
            h = h / (1 + np.exp(-h))
    return h


def table_lines(net):
    """The network as the table adRestorable.cpp reads: the inputs' ranges,
    then layer by layer each output's weights and its bias."""
    low, high, mean, spread, layers = net
    sizes = [len(low)] + [w.shape[1] for w, _ in layers]
    out = ["\tconstexpr int RESTORABLE_NET_SIZES[] = { %s };" % ", ".join(map(str, sizes))]
    rows = [("LEAST", low), ("MOST", high), ("MEAN", mean), ("SPREAD", spread),
            ("WEIGHTS", np.concatenate([np.concatenate([np.append(w[:, o], b[o]) for o in range(w.shape[1])]) for w, b in layers]))]
    for name, values in rows:
        out.append("\tconst double RESTORABLE_NET_%s[] = {" % name)
        out += ["\t\t" + ", ".join(f"{v:.7g}" for v in values[i:i + 12]) + "," for i in range(0, len(values), 12)]
        out.append("\t};")
    return out


def read_table(text):
    """table_lines read back from the model file's text."""
    def values(name):
        return np.array([float(v) for v in re.search(r"RESTORABLE_NET_%s\[\] = \{(.*?)\}" % name, text, re.S)[1].split(",") if v.strip()])
    sizes = [int(v) for v in values("SIZES")]
    flat, layers, at = values("WEIGHTS"), [], 0
    for i, o in zip(sizes, sizes[1:]):
        part = flat[at:at + o * (i + 1)].reshape(o, i + 1)
        layers.append((part[:, :-1].T, part[:, -1]))
        at += o * (i + 1)
    if at != len(flat):
        raise ValueError("the network's weights do not fill its layers")
    return values("LEAST"), values("MOST"), values("MEAN"), values("SPREAD"), layers
