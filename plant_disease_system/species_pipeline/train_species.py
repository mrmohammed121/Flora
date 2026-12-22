"""
train_species.py - FloraScan AI Phase 4 Reproducible Plant Species Training & Evaluation Pipeline

Separate Stage-A Species Classifier supporting MobileNetV3-Small (Render lightweight default)
and EfficientNet-B0 (higher capacity for 30+ real-world botanical species).
Does NOT overwrite production weights; writes a staging candidate checkpoint & evaluation metrics.
"""

import argparse
import copy
import json
import os
import random
import tempfile
import time
from collections import Counter

import cv2
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader
from torchvision import datasets, models, transforms

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]


def set_seed(seed: int):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def build_species_model(arch: str, num_classes: int, pretrained: bool = True) -> nn.Module:
    if arch == "mobilenet_v3_small":
        weights = models.MobileNet_V3_Small_Weights.DEFAULT if pretrained else None
        model = models.mobilenet_v3_small(weights=weights)
        in_features = model.classifier[0].in_features
        model.classifier = nn.Sequential(
            nn.Linear(in_features, 512),
            nn.Hardswish(inplace=True),
            nn.Dropout(p=0.3),
            nn.Linear(512, num_classes),
        )
        return model
    if arch == "efficientnet_b0":
        weights = models.EfficientNet_B0_Weights.DEFAULT if pretrained else None
        model = models.efficientnet_b0(weights=weights)
        in_features = model.classifier[1].in_features
        model.classifier = nn.Sequential(
            nn.Dropout(p=0.3),
            nn.Linear(in_features, num_classes),
        )
        return model
    raise ValueError(f"Unsupported architecture '{arch}'. Choose 'mobilenet_v3_small' or 'efficientnet_b0'.")


def get_species_transforms(img_size: int = 224):
    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(img_size, scale=(0.70, 1.0)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomRotation(degrees=20),
        transforms.RandomPerspective(distortion_scale=0.15, p=0.3),
        transforms.ColorJitter(brightness=0.20, contrast=0.20, saturation=0.15),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])
    eval_tf = transforms.Compose([
        transforms.Resize((img_size, img_size)),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])
    return train_tf, eval_tf


def evaluate_species_model(
    model: nn.Module,
    test_dir: str,
    class_names: list,
    device: torch.device,
    ood_dir: str = None,
    unknown_threshold: float = 0.60,
):
    _, eval_tf = get_species_transforms()
    test_ds = datasets.ImageFolder(test_dir, transform=eval_tf)
    test_loader = DataLoader(test_ds, batch_size=32, shuffle=False, num_workers=0)

    num_classes = len(class_names)
    cm = np.zeros((num_classes, num_classes), dtype=int)
    top3_correct = 0
    total = 0
    latencies_ms = []
    max_probs_id = []

    model.eval()
    with torch.inference_mode():
        for x, y in test_loader:
            t0 = time.perf_counter()
            x = x.to(device)
            logits = model(x)
            probs = torch.softmax(logits, dim=1)
            dt_ms = (time.perf_counter() - t0) * 1000.0
            latencies_ms.append(dt_ms / max(1, x.size(0)))

            k = min(3, num_classes)
            _, topk_idx = torch.topk(probs, k=k, dim=1)
            top1 = topk_idx[:, 0].cpu().numpy()
            max_p, _ = torch.max(probs, dim=1)
            max_probs_id.extend(max_p.cpu().numpy().tolist())

            y_np = y.numpy()
            for idx_item in range(len(y_np)):
                cm[y_np[idx_item], top1[idx_item]] += 1
                if y_np[idx_item] in topk_idx[idx_item].cpu().tolist():
                    top3_correct += 1
                total += 1

    per_class = {}
    f1s = []
    for i, name in enumerate(class_names):
        tp = int(cm[i, i])
        fp = int(np.sum(cm[:, i]) - tp)
        fn = int(np.sum(cm[i, :]) - tp)
        sup = int(np.sum(cm[i, :]))
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        f1s.append(f1)
        per_class[name] = {
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1_score": round(f1, 4),
            "support": sup,
        }

    top1_acc = float(np.trace(cm)) / max(1, total)
    top3_acc = float(top3_correct) / max(1, total)

    ood_metrics = None
    if ood_dir and os.path.isdir(ood_dir):
        ood_ds = datasets.ImageFolder(ood_dir, transform=eval_tf)
        if len(ood_ds) > 0:
            ood_loader = DataLoader(ood_ds, batch_size=32, shuffle=False, num_workers=0)
            ood_rejected = 0
            ood_total = 0
            with torch.inference_mode():
                for x, _ in ood_loader:
                    probs = torch.softmax(model(x.to(device)), dim=1)
                    max_p, _ = torch.max(probs, dim=1)
                    for p in max_p.cpu().tolist():
                        ood_total += 1
                        if p < unknown_threshold:
                            ood_rejected += 1
            ood_metrics = {
                "ood_samples": ood_total,
                "unknown_threshold": unknown_threshold,
                "ood_rejection_rate": round(ood_rejected / max(1, ood_total), 4),
            }

    return {
        "test_samples": total,
        "top1_accuracy": round(top1_acc, 4),
        "top3_accuracy": round(top3_acc, 4),
        "macro_f1": round(float(np.mean(f1s)) if f1s else 0.0, 4),
        "mean_inference_ms_per_image": round(float(np.mean(latencies_ms)) if latencies_ms else 0.0, 3),
        "confusion_matrix": {"classes": class_names, "matrix": cm.tolist()},
        "per_class": per_class,
        "ood_rejection": ood_metrics,
    }


def train_species(
    data_dir: str,
    out_path: str,
    arch: str = "mobilenet_v3_small",
    epochs_head: int = 5,
    epochs_ft: int = 15,
    batch_size: int = 32,
    lr: float = 3e-4,
    patience: int = 4,
    seed: int = 42,
    pretrained: bool = True,
    ood_dir: str = None,
    num_workers: int = 0,
    report_path: str = None,
):
    set_seed(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    train_dir = os.path.join(data_dir, "train")
    val_dir = os.path.join(data_dir, "validation")
    test_dir = os.path.join(data_dir, "test")
    if not (os.path.isdir(train_dir) and os.path.isdir(val_dir)):
        raise FileNotFoundError(f"Missing train/validation splits in {data_dir}")

    train_tf, eval_tf = get_species_transforms()
    train_ds = datasets.ImageFolder(train_dir, transform=train_tf)
    val_ds = datasets.ImageFolder(val_dir, transform=eval_tf)
    class_names = train_ds.classes
    num_classes = len(class_names)

    counts = Counter(train_ds.targets)
    class_weights = torch.tensor(
        [len(train_ds) / (num_classes * max(1, counts[i])) for i in range(num_classes)],
        dtype=torch.float32,
        device=device,
    )

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=num_workers)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=num_workers)

    model = build_species_model(arch=arch, num_classes=num_classes, pretrained=pretrained).to(device)
    for param in model.features.parameters():
        param.requires_grad = False

    criterion = nn.CrossEntropyLoss(weight=class_weights, label_smoothing=0.05)

    def _run_phase(epochs, optimizer, scheduler=None):
        nonlocal best_val_loss, best_weights
        no_improve = 0
        phase_hist = []
        for ep in range(1, epochs + 1):
            model.train()
            tr_loss, tr_hits = 0.0, 0
            for x, y in train_loader:
                x, y = x.to(device), y.to(device)
                optimizer.zero_grad()
                out = model(x)
                loss = criterion(out, y)
                loss.backward()
                optimizer.step()
                tr_loss += loss.item() * x.size(0)
                tr_hits += int((out.argmax(1) == y).sum().item())

            model.eval()
            va_loss, va_hits = 0.0, 0
            with torch.inference_mode():
                for x, y in val_loader:
                    x, y = x.to(device), y.to(device)
                    out = model(x)
                    loss = criterion(out, y)
                    va_loss += loss.item() * x.size(0)
                    va_hits += int((out.argmax(1) == y).sum().item())

            tr_l = tr_loss / max(1, len(train_ds))
            tr_a = tr_hits / max(1, len(train_ds))
            va_l = va_loss / max(1, len(val_ds))
            va_a = va_hits / max(1, len(val_ds))
            if scheduler:
                scheduler.step(va_l)
            phase_hist.append({"epoch": ep, "train_loss": round(tr_l, 4), "train_acc": round(tr_a, 4), "val_loss": round(va_l, 4), "val_acc": round(va_a, 4)})
            if va_l < best_val_loss:
                best_val_loss = va_l
                best_weights = copy.deepcopy(model.state_dict())
                no_improve = 0
            else:
                no_improve += 1
                if no_improve >= patience:
                    break
        return phase_hist

    best_val_loss = float("inf")
    best_weights = copy.deepcopy(model.state_dict())

    opt_head = torch.optim.AdamW(model.classifier.parameters(), lr=1e-3, weight_decay=1e-4)
    hist_head = _run_phase(epochs_head, opt_head)

    # Unfreeze upper blocks cleanly for fine-tuning
    n_blocks = len(model.features)
    for idx, block in enumerate(model.features):
        if idx >= max(0, n_blocks - 5):
            for param in block.parameters():
                param.requires_grad = True
    opt_ft = torch.optim.AdamW(
        [p for p in model.parameters() if p.requires_grad],
        lr=lr,
        weight_decay=1e-4,
    )
    sched = torch.optim.lr_scheduler.ReduceLROnPlateau(opt_ft, mode="min", factor=0.5, patience=2)
    hist_ft = _run_phase(epochs_ft, opt_ft, scheduler=sched)

    model.load_state_dict(best_weights)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    model_ver = f"FloraScan-Species-{arch}-v1.0"
    ckpt = {
        "model_version": model_ver,
        "arch": arch,
        "state_dict": model.state_dict(),
        "class_names": class_names,
        "num_classes": num_classes,
        "metadata": {
            "seed": seed,
            "best_val_loss": round(best_val_loss, 4),
            "train_samples": len(train_ds),
            "val_samples": len(val_ds),
        },
    }
    torch.save(ckpt, out_path)
    size_mb = round(os.path.getsize(out_path) / (1024 * 1024), 2)

    test_metrics = None
    if os.path.isdir(test_dir):
        test_metrics = evaluate_species_model(model, test_dir, class_names, device, ood_dir=ood_dir)
        test_metrics["checkpoint_size_mb"] = size_mb
        test_metrics["model_version"] = model_ver

    res = {
        "model_version": model_ver,
        "out_path": out_path,
        "checkpoint_size_mb": size_mb,
        "history": {"head": hist_head, "finetune": hist_ft},
        "test_metrics": test_metrics,
    }
    if report_path:
        os.makedirs(os.path.dirname(os.path.abspath(report_path)), exist_ok=True)
        with open(report_path, "w", encoding="utf-8") as rf:
            json.dump(res, rf, indent=2)
    return res


def verify_dataset_ready(data_dir: str, batch_size: int = 16):
    """Task 6 readiness check: verifies DataLoader, transforms, matching split classes, and zero filename overlap."""
    train_tf, eval_tf = get_species_transforms()
    splits = {}
    split_files = {}
    for sp, tf in (("train", train_tf), ("validation", eval_tf), ("test", eval_tf)):
        d = os.path.join(data_dir, sp)
        if not os.path.isdir(d):
            raise FileNotFoundError(f"Missing {sp} directory in {data_dir}")
        ds = datasets.ImageFolder(d, transform=tf)
        splits[sp] = {"classes": ds.classes, "count": len(ds), "per_class": dict(Counter(ds.classes[t] for t in ds.targets))}
        split_files[sp] = {os.path.basename(p) for p, _ in ds.samples}
        sample_x, _ = ds[0]
        assert tuple(sample_x.shape) == (3, 224, 224)

    assert splits["train"]["classes"] == splits["validation"]["classes"] == splits["test"]["classes"], "Class mismatch across splits"
    assert len(split_files["train"] & split_files["validation"]) == 0, "Train/validation filename leakage detected"
    assert len(split_files["train"] & split_files["test"]) == 0, "Train/test filename leakage detected"
    assert len(split_files["validation"] & split_files["test"]) == 0, "Validation/test filename leakage detected"
    return {"ready": True, "batch_size": batch_size, "splits": splits}


def _run_smoke_test():
    """Verifies full trainer + evaluator + checkpoint save/reload on tiny synthetic splits without downloading weights."""
    from dataset_prep import prepare_dataset

    with tempfile.TemporaryDirectory() as tmp:
        raw = os.path.join(tmp, "raw")
        prep = os.path.join(tmp, "prepared")
        ckpt = os.path.join(tmp, "species_candidate.pth")
        rng = np.random.default_rng(12)
        for idx, sp in enumerate(("Mango", "Rose", "Hibiscus")):
            d = os.path.join(raw, sp)
            os.makedirs(d, exist_ok=True)
            for k in range(7):
                img = rng.integers(35, 220, (180, 180, 3), dtype=np.uint8)
                cv2.circle(img, (90, 90), 40, (20 + idx * 70, 180 - idx * 40, 60), -1)
                cv2.imwrite(os.path.join(d, f"{sp}_{k}.jpg"), img)

        prep_info = prepare_dataset(raw, prep, seed=42)
        res = train_species(
            data_dir=prep,
            out_path=ckpt,
            arch="mobilenet_v3_small",
            epochs_head=1,
            epochs_ft=1,
            batch_size=4,
            seed=42,
            pretrained=False,
        )
        loaded = torch.load(ckpt, map_location="cpu")
        assert loaded["num_classes"] == 3
        assert res["test_metrics"]["test_samples"] == prep_info["splits"]["test"]
        assert "top3_accuracy" in res["test_metrics"]
        print("[PASS] train_species.py smoke test passed:", json.dumps(res["test_metrics"], indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="FloraScan AI Species Classifier Training & Evaluation")
    parser.add_argument("--data-dir", help="Prepared dataset dir (with train/validation/test)")
    parser.add_argument("--out-path", default=os.path.join(os.path.dirname(os.path.dirname(__file__)), "models", "species_model_candidate.pth"))
    parser.add_argument("--arch", default="mobilenet_v3_small", choices=["mobilenet_v3_small", "efficientnet_b0"])
    parser.add_argument("--epochs-head", type=int, default=5)
    parser.add_argument("--epochs-ft", type=int, default=15)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=3e-4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--ood-dir", default=None)
    parser.add_argument("--num-workers", type=int, default=0)
    parser.add_argument("--report-path", default=None)
    parser.add_argument("--no-pretrained", action="store_true")
    parser.add_argument("--verify-ready", action="store_true", help="Verify prepared splits, paths, transforms, and zero leakage without training")
    parser.add_argument("--smoke-test", action="store_true", help="Run fast 1-epoch synthetic smoke test")
    args = parser.parse_args()

    if args.smoke_test:
        _run_smoke_test()
    elif args.verify_ready and args.data_dir:
        print(json.dumps(verify_dataset_ready(args.data_dir, batch_size=args.batch_size), indent=2))
    elif args.data_dir:
        out = train_species(
            data_dir=args.data_dir,
            out_path=args.out_path,
            arch=args.arch,
            epochs_head=args.epochs_head,
            epochs_ft=args.epochs_ft,
            batch_size=args.batch_size,
            lr=args.lr,
            seed=args.seed,
            pretrained=not args.no_pretrained,
            ood_dir=args.ood_dir,
            num_workers=args.num_workers,
            report_path=args.report_path,
        )
        print(json.dumps(out, indent=2))
    else:
        parser.print_help()
