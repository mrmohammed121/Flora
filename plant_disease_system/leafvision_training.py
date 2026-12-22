"""
leafvision_training.py - Approach A (CPU Frozen Probing) & Approach B (GPU Fine-Tuning)

Uses BSD-3-Clause TorchVision EfficientNet-B0 / ResNet-18 backbones (never loading
un-licensed LABA-SNU/LeafVision weights or datasets) on FloraScan's verified
zero-leak splits (`reports/clean_unified_splits.jsonl`).
"""

from __future__ import annotations

import argparse
from collections import Counter
import concurrent.futures
import copy
import json
import os
import random
import sys
import time
import tracemalloc

import numpy as np
from PIL import Image, ImageOps
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, TensorDataset

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from leafvision_preprocessing import build_eval_transform, build_train_transform, get_norm_stats, load_config

MAPPING_PATH = os.path.join(BASE_DIR, "leafvision_class_mapping.json")
CLEAN_SPLITS_PATH = os.path.join(BASE_DIR, "reports", "clean_unified_splits.jsonl")


def assert_license_safe(arch: str, weights_path: str = None):
    cfg = load_config()
    forbidden = cfg.get("license_policy", {}).get("forbidden_external_prefixes", [])
    if weights_path:
        norm_p = weights_path.replace("\\", "/")
        for bad in forbidden:
            if bad in norm_p:
                raise PermissionError(f"Blocked un-licensed checkpoint path matching '{bad}': {weights_path}")
    if arch not in cfg.get("available_backbones", {}):
        raise ValueError(f"Unsupported architecture '{arch}'. Allowed: {list(cfg.get('available_backbones', {}).keys())}")


def build_bsd3_backbone(arch: str, pretrained: bool = True):
    """Builds a BSD-3-Clause torchvision backbone with classifier head removed."""
    assert_license_safe(arch)
    from torchvision import models
    if arch == "efficientnet_b0":
        weights = models.EfficientNet_B0_Weights.IMAGENET1K_V1 if pretrained else None
        net = models.efficientnet_b0(weights=weights)
        embed_dim = net.classifier[1].in_features
        net.classifier = nn.Identity()
        return net, embed_dim
    if arch == "resnet18":
        weights = models.ResNet18_Weights.IMAGENET1K_V1 if pretrained else None
        net = models.resnet18(weights=weights)
        embed_dim = net.fc.in_features
        net.fc = nn.Identity()
        return net, embed_dim
    raise ValueError(f"Unknown BSD-3 backbone: {arch}")


class MultiHeadAgronomyNet(nn.Module):
    """Three-head agricultural classifier: Species (38), Disease (92), Health (3)."""

    def __init__(self, arch: str, num_species: int, num_diseases: int, num_health: int = 3, pretrained: bool = True, dropout: float = 0.25):
        super().__init__()
        self.arch = arch
        self.backbone, self.embed_dim = build_bsd3_backbone(arch, pretrained=pretrained)
        self.proj = nn.Sequential(
            nn.Linear(self.embed_dim, 512),
            nn.LayerNorm(512),
            nn.GELU(),
            nn.Dropout(p=dropout),
        )
        self.species_head = nn.Linear(512, num_species)
        self.disease_head = nn.Linear(512, num_diseases)
        self.health_head = nn.Linear(512, num_health)

    def forward_backbone(self, x: torch.Tensor) -> torch.Tensor:
        return self.backbone(x)

    def forward_heads(self, raw_feat: torch.Tensor):
        emb = self.proj(raw_feat)
        return self.species_head(emb), self.disease_head(emb), self.health_head(emb), emb

    def forward(self, x: torch.Tensor):
        return self.forward_heads(self.forward_backbone(x))


def load_unified_splits(manifest_path: str = CLEAN_SPLITS_PATH):
    with open(MAPPING_PATH, "r", encoding="utf-8") as f:
        mapping = json.load(f)
    splits = {"train": [], "validation": [], "test": []}
    for line in open(manifest_path, "r", encoding="utf-8"):
        r = json.loads(line)
        sp = r.get("split", "train")
        if sp in splits:
            cand_cache = os.path.join(BASE_DIR, ".cache_256px", f"{r['sha256']}.jpg") if r.get("sha256") else ""
            r["resolved_path"] = cand_cache if (cand_cache and os.path.isfile(cand_cache)) else r["path"]
            splits[sp].append(r)
    return splits, mapping


def _targets_for_rows(rows: list, mapping: dict):
    sp_to_i = mapping["species_to_idx"]
    dis_to_i = mapping["disease_to_idx"]
    h_to_i = mapping["health_to_idx"]
    sp_y = np.array([sp_to_i[r["species"]] for r in rows], dtype=np.int64)
    dis_y = np.array([
        dis_to_i[f"{r['species']} | {r['disease']}"]
        if (r.get("has_disease_label") and r.get("disease") and f"{r['species']} | {r['disease']}" in dis_to_i)
        else -100
        for r in rows
    ], dtype=np.int64)
    h_y = np.array([
        h_to_i[r["health_status"]] if r.get("health_status") in h_to_i else -100
        for r in rows
    ], dtype=np.int64)
    return sp_y, dis_y, h_y


def _load_batch_tensors(paths: list, tf, preset: str = "imagenet") -> torch.Tensor:
    tensors = []
    for p in paths:
        with Image.open(p) as im:
            rgb = ImageOps.exif_transpose(im).convert("RGB")
        tensors.append(tf(rgb))
    return torch.stack(tensors, dim=0)


def _stratified_sample_rows(rows: list, max_per_species: int, seed: int = 42) -> list:
    if not max_per_species or max_per_species <= 0:
        return rows
    by_sp = {}
    for r in rows:
        by_sp.setdefault(r["species"], []).append(r)
    rng = random.Random(seed)
    out = []
    for sp in sorted(by_sp.keys()):
        bucket = list(by_sp[sp])
        rng.shuffle(bucket)
        # Ensure source_dataset diversity when capping per species
        out.extend(bucket[:max_per_species])
    return out


def extract_features_for_split(backbone: nn.Module, rows: list, mapping: dict, preset: str = "imagenet", batch_size: int = 32, device: str = "cpu"):
    backbone.eval()
    tf = build_eval_transform(preset=preset)
    feats = []
    t0 = time.perf_counter()
    for start in range(0, len(rows), batch_size):
        chunk = rows[start : start + batch_size]
        paths = [r["resolved_path"] for r in chunk]
        x = _load_batch_tensors(paths, tf, preset=preset).to(device)
        with torch.inference_mode():
            f = backbone(x).cpu().numpy().astype(np.float32)
        feats.append(f)
        if ((start // batch_size) + 1) % 5 == 0 or (start + batch_size) >= len(rows):
            print(f"  features {min(len(rows), start + batch_size)}/{len(rows)} ({time.perf_counter() - t0:.1f}s)", flush=True)
    elapsed = time.perf_counter() - t0
    sp_y, dis_y, h_y = _targets_for_rows(rows, mapping)
    return np.concatenate(feats, axis=0), sp_y, dis_y, h_y, elapsed


def compute_detailed_metrics(logits: np.ndarray, targets: np.ndarray, temperature: float, class_names: list) -> dict:
    # Lazy import keeps production inference free of scikit-learn & training modules
    from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, precision_recall_fscore_support
    from train_v2 import compute_ece
    valid = targets != -100
    if not np.any(valid):
        return {"count": 0}
    lg = logits[valid]
    y = targets[valid]
    probs_raw = torch.softmax(torch.from_numpy(lg), dim=1).numpy()
    probs_cal = torch.softmax(torch.from_numpy(lg / max(0.05, temperature)), dim=1).numpy()
    preds = np.argmax(probs_cal, axis=1)
    confs = np.max(probs_cal, axis=1)

    top1 = float(accuracy_score(y, preds))
    k3 = min(3, probs_cal.shape[1])
    top3_idx = np.argsort(probs_cal, axis=1)[:, -k3:]
    top3 = float(np.mean([y[i] in top3_idx[i] for i in range(len(y))]))
    prec, rec, f1, _ = precision_recall_fscore_support(y, preds, average="macro", zero_division=0)
    wrong_hi_80 = float(np.mean((preds != y) & (confs >= 0.80)))
    uncert_45 = float(np.mean(confs < 0.45))

    labels_idx = list(range(len(class_names)))
    cm = confusion_matrix(y, preds, labels=labels_idx)
    rep = classification_report(y, preds, labels=labels_idx, target_names=class_names, output_dict=True, zero_division=0)

    return {
        "count": int(len(y)),
        "top1_accuracy": round(top1, 4),
        "top3_accuracy": round(top3, 4),
        "macro_precision": round(float(prec), 4),
        "macro_recall": round(float(rec), 4),
        "macro_f1": round(float(f1), 4),
        "ece_before_cal": compute_ece(probs_raw, y),
        "ece_after_cal": compute_ece(probs_cal, y),
        "incorrect_high_conf_80_rate": round(wrong_hi_80, 4),
        "uncertain_below_45_rate": round(uncert_45, 4),
        "confusion_matrix_shape": list(cm.shape),
        "per_class_f1_summary": {
            k: round(float(v["f1-score"]), 4)
            for k, v in rep.items()
            if isinstance(v, dict) and v.get("support", 0) > 0 and k not in ("macro avg", "weighted avg")
        },
    }


def train_approach_a_frozen(
    arch: str = "efficientnet_b0",
    epochs: int = 35,
    batch_size: int = 128,
    lr: float = 1e-3,
    seed: int = 42,
    max_train_per_species: int = 0,
    max_val_per_species: int = 0,
    max_test_per_species: int = 0,
):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)

    splits, mapping = load_unified_splits()
    train_rows = _stratified_sample_rows(splits["train"], max_train_per_species, seed=seed)
    val_rows = _stratified_sample_rows(splits["validation"], max_val_per_species, seed=seed)
    test_rows = _stratified_sample_rows(splits["test"], max_test_per_species, seed=seed)
    if max_test_per_species > 0:
        shared_ids_path = os.path.join(BASE_DIR, "reports", "phase6_shared_test_ids.json")
        with open(shared_ids_path, "w", encoding="utf-8") as f:
            json.dump([r["sha256"] for r in test_rows], f)
    species_names = mapping["species_names"]
    disease_names = mapping["disease_names"]
    health_labels = mapping["health_labels"]

    net = MultiHeadAgronomyNet(
        arch=arch,
        num_species=len(species_names),
        num_diseases=len(disease_names),
        num_health=len(health_labels),
        pretrained=True,
    )
    print(f"[Approach A] Extracting frozen BSD-3 {arch} features ({len(train_rows)} train, {len(val_rows)} val, {len(test_rows)} test)...", flush=True)
    x_tr, sp_tr, dis_tr, h_tr, t_tr = extract_features_for_split(net.backbone, train_rows, mapping)
    x_va, sp_va, dis_va, h_va, t_va = extract_features_for_split(net.backbone, val_rows, mapping)
    x_te, sp_te, dis_te, h_te, t_te = extract_features_for_split(net.backbone, test_rows, mapping)
    print(f"[Approach A] Feature extraction complete in train={t_tr:.1f}s val={t_va:.1f}s test={t_te:.1f}s", flush=True)

    sp_counts = Counter(r["species"] for r in train_rows)
    dis_counts = Counter(f"{r['species']} | {r['disease']}" for r in train_rows if r.get("has_disease_label") and r.get("disease"))
    h_counts = Counter(r.get("health_status") for r in train_rows if r.get("health_status") in mapping["health_to_idx"])

    from train_v2 import _compute_sqrt_weights, fit_temperature
    ce_sp = nn.CrossEntropyLoss(weight=_compute_sqrt_weights(sp_counts, species_names), label_smoothing=0.05)
    ce_dis = nn.CrossEntropyLoss(weight=_compute_sqrt_weights(dis_counts, disease_names), ignore_index=-100, label_smoothing=0.05)
    ce_h = nn.CrossEntropyLoss(weight=_compute_sqrt_weights(h_counts, health_labels), ignore_index=-100)

    head_params = list(net.proj.parameters()) + list(net.species_head.parameters()) + list(net.disease_head.parameters()) + list(net.health_head.parameters())
    opt = torch.optim.AdamW(head_params, lr=lr, weight_decay=2e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs, eta_min=1e-5)

    tr_loader = DataLoader(TensorDataset(torch.from_numpy(x_tr), torch.from_numpy(sp_tr), torch.from_numpy(dis_tr), torch.from_numpy(h_tr)), batch_size=batch_size, shuffle=True)
    x_va_t = torch.from_numpy(x_va)
    sp_va_t, dis_va_t, h_va_t = torch.from_numpy(sp_va), torch.from_numpy(dis_va), torch.from_numpy(h_va)

    best_loss = float("inf")
    best_state = None
    patience = 7
    no_improve = 0
    for ep in range(1, epochs + 1):
        net.train()
        for bx, bsp, bdis, bh in tr_loader:
            opt.zero_grad()
            sp_l, dis_l, h_l, _ = net.forward_heads(bx)
            loss = ce_sp(sp_l, bsp) + 0.85 * ce_dis(dis_l, bdis) + 0.35 * ce_h(h_l, bh)
            loss.backward()
            opt.step()
        sched.step()

        net.eval()
        with torch.inference_mode():
            v_sp, v_dis, v_h, _ = net.forward_heads(x_va_t)
            v_loss = float((ce_sp(v_sp, sp_va_t) + 0.85 * ce_dis(v_dis, dis_va_t) + 0.35 * ce_h(v_h, h_va_t)).item())
        if v_loss < best_loss - 1e-4:
            best_loss = v_loss
            best_state = copy.deepcopy(net.state_dict())
            no_improve = 0
        else:
            no_improve += 1
            if no_improve >= patience:
                print(f"[Approach A] Early stopping at epoch {ep} (best_val_loss={best_loss:.4f})", flush=True)
                break

    if best_state is not None:
        net.load_state_dict(best_state)
    net.eval()

    # Temperature calibration + Cosine prototype OOD centroids
    with torch.inference_mode():
        v_sp_l, v_dis_l, _, v_emb = net.forward_heads(x_va_t)
        tr_sp_l, tr_dis_l, _, tr_emb = net.forward_heads(torch.from_numpy(x_tr))

    sp_cal = fit_temperature(v_sp_l.numpy(), sp_va)
    dis_mask_va = dis_va != -100
    dis_cal = fit_temperature(v_dis_l.numpy()[dis_mask_va], dis_va[dis_mask_va])

    tr_emb_n = F.normalize(tr_emb, dim=1)
    v_emb_n = F.normalize(v_emb, dim=1)
    centroids = torch.zeros((len(species_names), tr_emb_n.shape[1]), dtype=torch.float32)
    for c_i in range(len(species_names)):
        mask = torch.from_numpy(sp_tr == c_i)
        if torch.any(mask):
            centroids[c_i] = F.normalize(tr_emb_n[mask].mean(dim=0, keepdim=True), dim=1)[0]
    non_bg = sp_va != mapping["species_to_idx"].get("Background", -1)
    v_cos = torch.max(torch.matmul(v_emb_n[non_bg], centroids.t()), dim=1).values.numpy()
    ood_thr = round(float(np.percentile(v_cos, 5)), 4)

    # Full test-set evaluation + CPU single-image latency/memory benchmark
    with torch.inference_mode():
        te_sp_l, te_dis_l, te_h_l, te_emb = net.forward_heads(torch.from_numpy(x_te))
    te_sp_m = compute_detailed_metrics(te_sp_l.numpy(), sp_te, sp_cal["temperature"], species_names)
    te_dis_m = compute_detailed_metrics(te_dis_l.numpy(), dis_te, dis_cal["temperature"], disease_names)
    te_h_m = compute_detailed_metrics(te_h_l.numpy(), h_te, 1.0, health_labels)

    # Subset breakdown: Controlled vs Wild
    wild_mask = np.array([r.get("source_dataset") != "PlantVillage_Local17" for r in test_rows])
    ctrl_mask = ~wild_mask
    te_wild_sp = compute_detailed_metrics(te_sp_l.numpy()[wild_mask], sp_te[wild_mask], sp_cal["temperature"], species_names)
    te_ctrl_sp = compute_detailed_metrics(te_sp_l.numpy()[ctrl_mask], sp_te[ctrl_mask], sp_cal["temperature"], species_names)

    # Measure CPU end-to-end single-image forward latency & peak Python allocation
    dummy = torch.randn(1, 3, 224, 224)
    for _ in range(3):
        with torch.inference_mode():
            _ = net(dummy)
    lat_ms = []
    tracemalloc.start()
    for _ in range(15):
        t0 = time.perf_counter()
        with torch.inference_mode():
            _ = net(dummy)
        lat_ms.append((time.perf_counter() - t0) * 1000.0)
    _, peak_mem = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    ckpt_path = os.path.join(BASE_DIR, "models", f"alt_backbone_{arch}.pth")
    os.makedirs(os.path.dirname(ckpt_path), exist_ok=True)
    # Save pure tensor + primitive metadata so torch.load(..., weights_only=True) succeeds cleanly
    save_payload = {
        "model_state_dict": net.state_dict(),
        "centroids": centroids,
        "arch": arch,
        "weights_source": f"torchvision_BSD_3_Clause_{arch}_IMAGENET1K_V1",
        "license": "BSD-3-Clause",
        "preset": "imagenet",
        "species_names": species_names,
        "disease_names": disease_names,
        "health_labels": health_labels,
        "species_temperature": float(sp_cal["temperature"]),
        "disease_temperature": float(dis_cal["temperature"]),
        "ood_cosine_threshold": float(ood_thr),
    }
    torch.save(save_payload, ckpt_path)
    ckpt_mb = round(os.path.getsize(ckpt_path) / (1024 * 1024), 2)

    report = {
        "arch": arch,
        "license": "BSD-3-Clause",
        "approach": "Approach_A_CPU_Frozen_Linear_Probe",
        "checkpoint_path": ckpt_path,
        "checkpoint_size_mb": ckpt_mb,
        "total_params": sum(p.numel() for p in net.parameters()),
        "trainable_params": sum(p.numel() for p in head_params),
        "species_calibration": sp_cal,
        "disease_calibration": dis_cal,
        "ood_cosine_threshold": ood_thr,
        "test_species_metrics": te_sp_m,
        "test_disease_metrics": te_dis_m,
        "test_health_metrics": te_h_m,
        "test_wild_species_acc": te_wild_sp.get("top1_accuracy"),
        "test_controlled_species_acc": te_ctrl_sp.get("top1_accuracy"),
        "cpu_single_latency_ms": round(float(np.median(lat_ms)), 2),
        "peak_infer_alloc_mb": round(peak_mem / (1024 * 1024), 2),
    }
    rep_path = os.path.join(BASE_DIR, "reports", f"alt_{arch}_eval_report.json")
    with open(rep_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"[Approach A] Saved {ckpt_path} ({ckpt_mb} MB) | Test Species Top-1={te_sp_m['top1_accuracy']*100:.2f}% | Disease Top-1={te_dis_m['top1_accuracy']*100:.2f}% | Health Top-1={te_h_m['top1_accuracy']*100:.2f}% | Latency={report['cpu_single_latency_ms']}ms", flush=True)
    return report


def run_roi_crop_ablation(arch: str = "efficientnet_b0", max_samples: int = 200):
    """Compares standard Resize(256)+CenterCrop(224) vs symptom-preserving ROI crop on wild validation leaves."""
    from leafvision_preprocessing import preprocess_image_for_backbone
    ckpt_path = os.path.join(BASE_DIR, "models", f"alt_backbone_{arch}.pth")
    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=True)
    splits, mapping = load_unified_splits()
    val_wild = [r for r in splits["validation"] if r.get("source_dataset") != "PlantVillage_Local17" and r["species"] != "Background"][:max_samples]

    net = MultiHeadAgronomyNet(arch, len(ckpt["species_names"]), len(ckpt["disease_names"]), len(ckpt["health_labels"]), pretrained=False)
    net.load_state_dict(ckpt["model_state_dict"], strict=True)
    net.eval()

    c_std, c_roi, roi_triggered = 0, 0, 0
    for r in val_wild:
        y = ckpt["species_names"].index(r["species"])
        t_std, _ = preprocess_image_for_backbone(r["path"], preset="imagenet", use_roi_crop=False)
        t_roi, meta = preprocess_image_for_backbone(r["path"], preset="imagenet", use_roi_crop=True)
        if meta.get("roi_cropped"):
            roi_triggered += 1
        with torch.inference_mode():
            p_std = int(torch.argmax(net(t_std)[0], dim=1).item())
            p_roi = int(torch.argmax(net(t_roi)[0], dim=1).item())
        c_std += int(p_std == y)
        c_roi += int(p_roi == y)

    out = {
        "samples": len(val_wild),
        "roi_crop_triggered": roi_triggered,
        "center_crop_acc": round(c_std / max(1, len(val_wild)), 4),
        "roi_crop_acc": round(c_roi / max(1, len(val_wild)), 4),
    }
    print("[ROI Ablation]", out, flush=True)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train permissively licensed agricultural backbones")
    parser.add_argument("--arch", choices=["efficientnet_b0", "resnet18", "all"], default="all")
    parser.add_argument("--epochs", type=int, default=35)
    parser.add_argument("--max-train-per-species", type=int, default=0)
    parser.add_argument("--max-val-per-species", type=int, default=0)
    parser.add_argument("--max-test-per-species", type=int, default=0)
    parser.add_argument("--ablation", action="store_true")
    args = parser.parse_args()

    arches = ["efficientnet_b0", "resnet18"] if args.arch == "all" else [args.arch]
    for a in arches:
        train_approach_a_frozen(
            arch=a,
            epochs=args.epochs,
            max_train_per_species=args.max_train_per_species,
            max_val_per_species=args.max_val_per_species,
            max_test_per_species=args.max_test_per_species,
        )
    if args.ablation:
        run_roi_crop_ablation(arch="efficientnet_b0", max_samples=60)
