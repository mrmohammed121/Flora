"""Creates TorchScript sidecar files so serving never imports torchvision (~99 MB RSS saved)."""
import os
import torch
from model import load_checkpoint, build_model
from leafvision_training import MultiHeadAgronomyNet

BASE = os.path.dirname(os.path.abspath(__file__))


def script_v1(ckpt_rel: str):
    ckpt = os.path.join(BASE, ckpt_rel)
    out = os.path.splitext(ckpt)[0] + ".scripted.pt"
    model, class_names, meta = load_checkpoint(ckpt, torch.device("cpu"))
    model.eval()
    dummy = torch.zeros(1, 3, 224, 224)
    with torch.inference_mode():
        ref = model(dummy)
    traced = torch.jit.trace(model, dummy, strict=False)
    traced.eval()
    with torch.inference_mode():
        got = traced(dummy)
    err = float((ref - got).abs().max().item())
    torch.jit.save(traced, out)
    print(f"v1 scripted {out} max_err={err:.2e} size_mb={os.path.getsize(out)/1e6:.1f}", flush=True)


def script_alt(ckpt_rel: str):
    ckpt = os.path.join(BASE, ckpt_rel)
    out = os.path.splitext(ckpt)[0] + ".scripted.pt"
    data = torch.load(ckpt, map_location="cpu", weights_only=True)
    net = MultiHeadAgronomyNet(
        arch=data["arch"],
        num_species=len(data["species_names"]),
        num_diseases=len(data["disease_names"]),
        num_health=len(data["health_labels"]),
        pretrained=False,
    )
    net.load_state_dict(data["model_state_dict"], strict=True)
    net.eval()
    dummy = torch.zeros(1, 3, 224, 224)
    with torch.inference_mode():
        ref = net(dummy)
    traced = torch.jit.trace(net, dummy, strict=False)
    traced.eval()
    with torch.inference_mode():
        got = traced(dummy)
    err = max(float((a - b).abs().max().item()) for a, b in zip(ref, got))
    torch.jit.save(traced, out)
    print(f"alt scripted {out} max_err={err:.2e} size_mb={os.path.getsize(out)/1e6:.1f}", flush=True)


if __name__ == "__main__":
    script_v1(os.path.join("models", "florascan_model.pth"))
    for rel in (
        os.path.join("models", "alt_backbone_efficientnet_b0_v13_expanded.pth"),
        os.path.join("models", "alt_backbone_efficientnet_b0_v12_mango.pth"),
        os.path.join("models", "alt_backbone_efficientnet_b0.pth"),
        os.path.join("models", "alt_backbone_resnet18.pth"),
    ):
        if os.path.isfile(os.path.join(BASE, rel)):
            script_alt(rel)
