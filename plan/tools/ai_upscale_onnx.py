"""Converts the AI-upscale detector (ai_upscale_detector.py's `dino-mlp`)
for AntiDupl's marks of AI upscales (AiUpscaleDetector.cs).

    <torch python> -I -B -W ignore ai_upscale_onnx.py --out DIR [--full] [--check PICTURE ...]

Reads the workspace's Research\\models\\dinov2 (DINOv2 ViT-S/14) and
Research\\models\\detectors (the three heads, one per fold of artists)
and writes <out>\\ai_upscale.onnx, one network from pixels to score:

    patches   [16, 3, 224, 224] float, R, G, B, 0-1 (adUpscalePatches)
    scores    [16], each patch's score: the three heads' mean

A picture's score is the mean of its patches'. Then prints how far the
file's scores lie from history_detector.py's own on random patches and,
with --check, on whole pictures.

The weights are stored in half precision, which halves the file and the
time on a graphics card; input and output stay 32-bit. --full keeps them
whole. The number of patches is fixed, since DirectML prepares a network
anew for every size it meets.

The `onnx` package isn't needed: the exporter would use it only to add
custom functions, and there are none.
"""
import argparse
import os
import sys

import numpy as np
import torch
from torch.onnx._internal.torchscript_exporter import onnx_proto_utils

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import history_detector as hd  # noqa: E402

PATCHES, SIDE = 16, 224
BLOCKS = (2, 5, 8, 11)


class Detector(torch.nn.Module):
    """The backbone, read after four of its blocks, and the heads."""

    def __init__(self, backbone, heads):
        super().__init__()
        self.backbone = backbone
        self.heads = torch.nn.ModuleList(net for net, _, _ in heads)
        for i, (_, mean, std) in enumerate(heads):
            self.register_buffer(f"mean{i}", mean)
            self.register_buffer(f"std{i}", std)
        self.register_buffer("pixel_mean", torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1))
        self.register_buffer("pixel_std", torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1))

    def forward(self, patches):
        x = ((patches - self.pixel_mean.float()) / self.pixel_std.float()).to(self.pixel_mean.dtype)
        parts = []
        for tokens, prefix in self.backbone.get_intermediate_layers(x, n=list(BLOCKS), return_prefix_tokens=True, norm=True):
            parts += [prefix[:, 0], tokens.mean(dim=1)]
        f = torch.cat(parts, dim=1)
        total = 0
        for i, head in enumerate(self.heads):
            total = total + head((f - getattr(self, f"mean{i}")) / getattr(self, f"std{i}")).squeeze(1).float()
        return total / len(self.heads)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--check", nargs="*", default=[])
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    import timm
    from timm.models.vision_transformer import checkpoint_filter_fn
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    ens = hd.Ensemble("ai-upscale", "dino-mlp", device)
    # The size fixed, so that the position table is fitted to it once, here.
    backbone = timm.create_model("vit_small_patch14_dinov2", pretrained=False, num_classes=0, img_size=SIDE)
    state = torch.load(os.path.join(hd.RESEARCH, "models", "dinov2", "dinov2_vits14_pretrain.pth"), map_location="cpu",
                       weights_only=True)
    backbone.load_state_dict(checkpoint_filter_fn(state, backbone), strict=True)
    # The fused attention has no counterpart in ONNX's older opsets.
    for block in backbone.blocks:
        block.attn.fused_attn = False
    model = Detector(backbone, ens.models).to(device).eval()
    if not a.full:
        model.half()

    def scored(p):
        """uint8 patches [n, side, side, 3] -> scores [n], as the program
        runs them: sixteen at a time, the last lot filled up."""
        out = []
        with torch.no_grad():
            for i in range(0, len(p), PATCHES):
                part = p[i:i + PATCHES]
                full = np.concatenate([part, np.repeat(part[-1:], PATCHES - len(part), axis=0)])
                x = torch.from_numpy(full).to(device).permute(0, 3, 1, 2).float() / 255
                out.append(model(x)[:len(part)].cpu().numpy())
        return np.concatenate(out)

    rng = np.random.default_rng(0)
    noise = rng.integers(0, 256, (PATCHES, SIDE, SIDE, 3), dtype=np.uint8)
    print(f"on noise, at most {np.abs(scored(noise) - ens.patches(noise)).max():.3f} from the detector")
    own = ens.patches
    for path in a.check:
        before = ens.picture(path)
        ens.patches = scored
        after = ens.picture(path)
        ens.patches = own
        if before is not None:
            print(f"{before.mean():8.3f} the detector, {after.mean():8.3f} this network, {len(before):3} patches  {os.path.basename(path)}")

    onnx_proto_utils._add_onnxscript_fn = lambda proto, custom: proto
    path = os.path.join(a.out, "ai_upscale.onnx")
    with torch.no_grad():
        torch.onnx.export(model, (torch.rand(PATCHES, 3, SIDE, SIDE, device=device),), path + ".part", dynamo=False,
                          opset_version=17, input_names=["patches"], output_names=["scores"])
    os.replace(path + ".part", path)
    print(f"{path}: {os.path.getsize(path) / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
