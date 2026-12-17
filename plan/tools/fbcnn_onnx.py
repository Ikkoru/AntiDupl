"""Converts FBCNN's two models for AntiDupl's "Restore JPEGs" view.

    <torch python> -I -B fbcnn_onnx.py --models DIR --pylib DIR --out DIR [--full]

Reads <models>\\fbcnn\\fbcnn_color.pth and fbcnn_gray_double.pth and writes
<out>\\fbcnn_color.onnx and fbcnn_gray_double.onnx, then prints how far
half precision moves a picture. Each has

    picture   [1, C, 320, 320] float, 0-1
    quality   [1, 1] float, FBCNN's own scale: 0 is the best, 1 the worst
    restored  [1, C, 320, 320]
    read      [1, 1], the quality the network reads from the picture,
              whatever `quality` says

The weights are stored in half precision, which halves the files and the
time on a graphics card; inputs and outputs stay 32-bit. --full keeps them
whole. The size is fixed, since DirectML prepares a network anew for every
size it meets, which takes longer than several tiles. The exporter is the one that needs no `onnx` package: all that it
would use the package for is adding custom functions, and there are none.
"""
import argparse
import os
import sys

import torch
from torch.onnx._internal.torchscript_exporter import onnx_proto_utils

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jpeg_learned_restore as jlr  # noqa: E402

MODELS = {"fbcnn_color": 3, "fbcnn_gray_double": 1}


class Whole(torch.nn.Module):
    """The network with its 32-bit outside and its own precision inside."""

    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, picture, quality):
        kind = next(self.model.parameters()).dtype
        restored, read = self.model(picture.to(kind), quality.to(kind))
        return restored.float(), read.float()


def main():
    ap = argparse.ArgumentParser()
    for name in ("models", "pylib", "out"):
        ap.add_argument("--" + name, required=True)
    ap.add_argument("--full", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    net = jlr.load_module("network_fbcnn", os.path.join(a.pylib, "fbcnn", "models", "network_fbcnn.py"))
    onnx_proto_utils._add_onnxscript_fn = lambda proto, custom: proto
    for name, channels in MODELS.items():
        model = net.FBCNN(in_nc=channels, out_nc=channels, nc=[64, 128, 256, 512], nb=4, act_mode="R")
        weights = torch.load(os.path.join(a.models, "fbcnn", name + ".pth"), map_location="cpu", weights_only=True)
        model.load_state_dict(weights, strict=True)
        whole = Whole(model.eval().to(device))
        x, q = torch.rand(1, channels, 320, 320, device=device), torch.tensor([[0.4]], device=device)
        with torch.no_grad():
            before = whole(x, q)
            if not a.full:
                model.half()
            after = whole(x, q)
        path = os.path.join(a.out, name + ".onnx")
        with torch.no_grad():
            torch.onnx.export(whole, (x, q), path + ".part", dynamo=False, opset_version=17,
                              input_names=["picture", "quality"], output_names=["restored", "read"])
        os.replace(path + ".part", path)
        print(f"{path}: {os.path.getsize(path) / 1e6:.0f} MB; half precision moves noise by at most "
              f"{255 * float((before[0] - after[0]).abs().max()):.2f} of 255, the quality by {100 * float((before[1] - after[1]).abs()):.2f} of 100")


if __name__ == "__main__":
    main()
