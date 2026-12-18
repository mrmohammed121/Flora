"""
train_v2.py - Phase 5, 6, 8, 9, 10 Reproducible Multi-Task Species + Disease Training & Calibration

Trains a lightweight MobileNetV3-Small multi-task model on the zero-leakage unified splits:
  - Head 1 (Species): 37 plant species + Background (class-balanced CrossEntropyLoss)
  - Head 2 (Disease): verified (species, disease) classes ONLY (ignore_index=-100 for species-only pilot images)
  - Head 3 (OOD / Temperature Calibration): validation-fitted scalar temperatures (T_species, T_disease),
    ECE before/after calibration, cosine prototype centroids + calibrated confidence thresholds,
    and separate evaluation breakdowns across Controlled (PlantVillage) vs Real-World (PlantWild & Pilot).

Never modifies or overwrites existing models/florascan_model.pth.
"""

import argparse
from collections import Counter, defaultdict
import concurrent.futures
import copy
import hashlib
import json
import math
import os
import random
import sys
import tempfile
import time

import numpy as np
from PIL import Image, ImageOps
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset
from torchvision import models, transforms

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from image_preprocessing import IMAGENET_MEAN, IMAGENET_STD

CLEAN_SPLITS_PATH = os.path.join(BASE_DIR, "reports", "clean_unified_splits.jsonl")
DEFAULT_OUT_MODEL = os.path.join(BASE_DIR, "models", "florascan_v2_multitask.pth")
DEFAULT_OUT_REPORT = os.path.join(BASE_DIR, "reports", "v2_training_report.json")


def set_seed(seed: int = 42):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


class MultiTaskFloraModel(nn.Module):
    """Shared MobileNetV3-Small feature extractor with explicit Species and Disease heads."""

    def __init__(self, num_species: int, num_diseases: int, pretrained: bool = True, dropout: float = 0.30):
        super().__init__()
        weights = models.MobileNet_V3_Small_Weights.DEFAULT if pretrained else None
        backbone = models.mobilenet_v3_small(weights=weights)
        self.features = backbone.features
        self.avgpool = backbone.avgpool
        self.embed_proj = nn.Sequential(
            nn.Linear(576, 384),
            nn.Hardswish(inplace=True),
            nn.Dropout(p=dropout),
        )
        self.species_head = nn.Linear(384, num_species)
        self.disease_head = nn.Linear(384, num_diseases)

    def forward_features(self, x: torch.Tensor) -> torch.Tensor:
        x = self.features(x)
        x = self.avgpool(x)
        x = torch.flatten(x, 1)
        return self.embed_proj(x)

    def forward(self, x: torch.Tensor):
        emb = self.forward_features(x)
        return self.species_head(emb), self.disease_head(emb), emb


class UnifiedSplitDataset(Dataset):
    def __init__(self, rows: list, species_to_idx: dict, disease_to_idx: dict, transform=None):
        self.rows = rows
        self.species_to_idx = species_to_idx
        self.disease_to_idx = disease_to_idx
        self.transform = transform

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, idx: int):
        r = self.rows[idx]
        img_path = r.get("cached_path")
        if not img_path and r.get("sha256"):
            cand_cache = os.path.join(BASE_DIR, ".cache_256px", f"{r['sha256']}.jpg")
            if os.path.isfile(cand_cache):
                img_path = cand_cache
        is_cached = bool(img_path and os.path.isfile(img_path))
        if not is_cached:
            img_path = r["path"]
        with Image.open(img_path) as im:
            rgb = im.convert("RGB") if is_cached else ImageOps.exif_transpose(im).convert("RGB")
        if self.transform is not None:
            x = self.transform(rgb)
        else:
            x = transforms.ToTensor()(rgb)
        sp_idx = self.species_to_idx[r["species"]]
        if r.get("has_disease_label") and f"{r['species']} | {r['disease']}" in self.disease_to_idx:
            dis_idx = self.disease_to_idx[f"{r['species']} | {r['disease']}"]
        else:
            dis_idx = -100
        return x, sp_idx, dis_idx, idx


def _cache_one_row(args):
    row, cache_dir, short_edge = args
    key = row.get("sha256") or hashlib.sha256(row["path"].encode("utf-8")).hexdigest()
    out_p = os.path.join(cache_dir, f"{key}.jpg")
    if not os.path.isfile(out_p):
        with Image.open(row["path"]) as im:
            rgb = ImageOps.exif_transpose(im).convert("RGB")
            w, h = rgb.size
            if min(w, h) > short_edge:
                scale = short_edge / float(min(w, h))
                rgb = rgb.resize((max(1, int(round(w * scale))), max(1, int(round(h * scale)))), Image.Resampling.BILINEAR)
            rgb.save(out_p, format="JPEG", quality=92)
    row["cached_path"] = out_p
    return out_p


def _prepare_fast_cache(rows: list, cache_dir: str, short_edge: int = 256):
    if len(rows) <= 100:
        return
    os.makedirs(cache_dir, exist_ok=True)
    t0 = time.time()
    tasks = [(r, cache_dir, short_edge) for r in rows]
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(_cache_one_row, tasks, chunksize=64))
    print(f"[Cache] Ready {len(rows)} images in {cache_dir} ({time.time() - t0:.1f}s)", flush=True)


def get_v2_transforms(augment: bool = True):
    if augment:
        train_tf = transforms.Compose([
            transforms.RandomResizedCrop(224, scale=(0.68, 1.0)),
            transforms.RandomHorizontalFlip(p=0.5),
            transforms.RandomRotation(15),
            transforms.ColorJitter(brightness=0.15, contrast=0.15, saturation=0.15),
            transforms.ToTensor(),
            transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
        ])
    else:
        train_tf = transforms.Compose([
            transforms.Resize((224, 224)),
            transforms.ToTensor(),
            transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
        ])
    eval_tf = transforms.Compose([
        transforms.Resize((224, 224)),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])
    return train_tf, eval_tf


def _cv2_load_norm_batch(paths: list, hflip: bool = False) -> torch.Tensor:
    import cv2
    mean = np.array(IMAGENET_MEAN, dtype=np.float32).reshape(1, 1, 3)
    std = np.array(IMAGENET_STD, dtype=np.float32).reshape(1, 1, 3)

    def _one(p):
        bgr = cv2.imread(p)
        if bgr is None:
            rgb = np.zeros((224, 224, 3), dtype=np.uint8)
        else:
            rgb = cv2.cvtColor(cv2.resize(bgr, (224, 224), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        if hflip:
            rgb = rgb[:, ::-1, :]
        arr = (rgb.astype(np.float32) / 255.0 - mean) / std
        return np.transpose(arr, (2, 0, 1))

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        arrs = list(pool.map(_one, paths))
    return torch.from_numpy(np.stack(arrs, axis=0))


def _extract_cached_backbone_features(model, rows: list, species_to_idx: dict, disease_to_idx: dict, batch_size: int = 64, include_hflip: bool = False):
    model.eval()
    feats_list, sp_list, dis_list = [], [], []
    for start in range(0, len(rows), batch_size):
        chunk = rows[start : start + batch_size]
        paths = [r.get("cached_path") or r["path"] for r in chunk]
        sp_y = np.array([species_to_idx[r["species"]] for r in chunk], dtype=np.int64)
        dis_y = np.array([
            disease_to_idx[f"{r['species']} | {r['disease']}"]
            if (r.get("has_disease_label") and f"{r['species']} | {r['disease']}" in disease_to_idx)
            else -100
            for r in chunk
        ], dtype=np.int64)
        with torch.inference_mode():
            x = _cv2_load_norm_batch(paths, hflip=False)
            f = torch.flatten(model.avgpool(model.features(x)), 1).cpu().numpy()
            feats_list.append(f)
            sp_list.append(sp_y)
            dis_list.append(dis_y)
            if include_hflip:
                xf = _cv2_load_norm_batch(paths, hflip=True)
                ff = torch.flatten(model.avgpool(model.features(xf)), 1).cpu().numpy()
                feats_list.append(ff)
                sp_list.append(sp_y)
                dis_list.append(dis_y)
    return np.concatenate(feats_list, axis=0), np.concatenate(sp_list, axis=0), np.concatenate(dis_list, axis=0)


def _compute_sqrt_weights(counts: dict, names: list) -> torch.Tensor:
    freqs = [max(1, counts.get(n, 1)) for n in names]
    inv_sqrt = np.array([1.0 / math.sqrt(f) for f in freqs], dtype=np.float32)
    inv_sqrt = inv_sqrt / np.mean(inv_sqrt)
    inv_sqrt = np.clip(inv_sqrt, 0.4, 4.5)
    return torch.tensor(inv_sqrt, dtype=torch.float32)


def compute_ece(probs: np.ndarray, targets: np.ndarray, n_bins: int = 12) -> float:
    if len(targets) == 0:
        return 0.0
    confs = np.max(probs, axis=1)
    preds = np.argmax(probs, axis=1)
    accs = (preds == targets).astype(np.float32)
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        mask = (confs > lo) & (confs <= hi) if i > 0 else (confs >= lo) & (confs <= hi)
        if np.any(mask):
            ece += (np.sum(mask) / len(targets)) * abs(float(np.mean(accs[mask])) - float(np.mean(confs[mask])))
    return round(float(ece), 4)


def fit_temperature(logits: np.ndarray, targets: np.ndarray) -> dict:
    if len(targets) < 10:
        return {"temperature": 1.0, "nll_before": 0.0, "nll_after": 0.0, "ece_before": 0.0, "ece_after": 0.0}
    logits_t = torch.tensor(logits, dtype=torch.float32)
    targets_t = torch.tensor(targets, dtype=torch.long)
    probs_before = torch.softmax(logits_t, dim=1).numpy()
    nll_before = float(F.cross_entropy(logits_t, targets_t).item())
    ece_before = compute_ece(probs_before, targets)

    best_t, best_nll = 1.0, nll_before
    for t_cand in np.linspace(0.5, 3.0, 51):
        nll = float(F.cross_entropy(logits_t / float(t_cand), targets_t).item())
        if nll < best_nll:
            best_nll = nll
            best_t = float(t_cand)

    probs_after = torch.softmax(logits_t / best_t, dim=1).numpy()
    ece_after = compute_ece(probs_after, targets)
    return {
        "temperature": round(best_t, 3),
        "nll_before": round(nll_before, 4),
        "nll_after": round(best_nll, 4),
        "ece_before": ece_before,
        "ece_after": ece_after,
    }


def _collect_logits(model, loader, device):
    model.eval()
    sp_logits, sp_targets = [], []
    dis_logits, dis_targets = [], []
    embs, indices = [], []
    with torch.inference_mode():
        for x, sp_y, dis_y, idx in loader:
            x = x.to(device)
            s_log, d_log, emb = model(x)
            sp_logits.append(s_log.cpu().numpy())
            sp_targets.append(sp_y.numpy())
            dis_logits.append(d_log.cpu().numpy())
            dis_targets.append(dis_y.numpy())
            embs.append(F.normalize(emb, dim=1).cpu().numpy())
            indices.append(idx.numpy())
    return {
        "sp_logits": np.concatenate(sp_logits, axis=0),
        "sp_targets": np.concatenate(sp_targets, axis=0),
        "dis_logits": np.concatenate(dis_logits, axis=0),
        "dis_targets": np.concatenate(dis_targets, axis=0),
        "embs": np.concatenate(embs, axis=0),
        "indices": np.concatenate(indices, axis=0),
    }


def _classification_metrics(logits: np.ndarray, targets: np.ndarray, class_names: list, temp: float = 1.0, valid_mask: np.ndarray = None, species_mask_matrix: np.ndarray = None, pred_species_idx: np.ndarray = None):
    if valid_mask is not None:
        logits = logits[valid_mask]
        targets = targets[valid_mask]
        if pred_species_idx is not None:
            pred_species_idx = pred_species_idx[valid_mask]
    if len(targets) == 0:
        return {"samples": 0}

    scaled = logits / max(0.1, float(temp))
    if species_mask_matrix is not None and pred_species_idx is not None:
        # Mask disease probabilities strictly to diseases belonging to the predicted host when host has diseases
        masked = scaled.copy()
        for i, sp_i in enumerate(pred_species_idx):
            allowed = species_mask_matrix[sp_i]
            if np.any(allowed):
                masked[i, ~allowed] = -1e4
        scaled = masked

    probs = torch.softmax(torch.tensor(scaled, dtype=torch.float32), dim=1).numpy()
    preds = np.argmax(probs, axis=1)
    top3 = np.argsort(-probs, axis=1)[:, : min(3, probs.shape[1])]
    top1_acc = float(np.mean(preds == targets))
    top3_acc = float(np.mean([targets[i] in top3[i] for i in range(len(targets))]))
    ece = compute_ece(probs, targets)

    precs, recs, f1s = [], [], []
    per_cls = {}
    for cid, cname in enumerate(class_names):
        sup = int(np.sum(targets == cid))
        if sup == 0:
            continue
        tp = int(np.sum((preds == cid) & (targets == cid)))
        fp = int(np.sum((preds == cid) & (targets != cid)))
        fn = int(np.sum((preds != cid) & (targets == cid)))
        prec = tp / max(1, tp + fp)
        rec = tp / max(1, tp + fn)
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        precs.append(prec)
        recs.append(rec)
        f1s.append(f1)
        per_cls[cname] = {"precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4), "support": sup}

    max_probs = np.max(probs, axis=1)
    false_conf_80 = float(np.mean((preds != targets) & (max_probs >= 0.80)))
    unnec_uncert_45 = float(np.mean((preds == targets) & (max_probs < 0.45)))

    return {
        "samples": int(len(targets)),
        "top1_accuracy": round(top1_acc, 4),
        "top3_accuracy": round(top3_acc, 4),
        "macro_precision": round(float(np.mean(precs)) if precs else 0.0, 4),
        "macro_recall": round(float(np.mean(recs)) if recs else 0.0, 4),
        "macro_f1": round(float(np.mean(f1s)) if f1s else 0.0, 4),
        "false_confident_rate_ge80": round(false_conf_80, 4),
        "unnecessary_uncertainty_rate_lt45": round(unnec_uncert_45, 4),
        "ece": ece,
        "per_class": per_cls,
    }


def train_and_evaluate(
    splits_path: str = CLEAN_SPLITS_PATH,
    out_model: str = DEFAULT_OUT_MODEL,
    out_report: str = DEFAULT_OUT_REPORT,
    epochs_head: int = 2,
    epochs_ft: int = 4,
    batch_size: int = 64,
    lr_head: float = 1.5e-3,
    lr_ft: float = 4e-4,
    seed: int = 42,
    pretrained: bool = True,
    max_train_per_class: int = None,
    max_eval_per_class: int = None,
    fast_feature_cache: bool = False,
    unfreeze_last_blocks: int = 4,
    threads: int = 8,
):
    set_seed(seed)
    torch.set_num_threads(max(1, min(int(threads), os.cpu_count() or 8)))
    device = torch.device("cpu")

    all_rows = []
    with open(splits_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                all_rows.append(json.loads(line))

    _prepare_fast_cache(all_rows, os.path.join(BASE_DIR, ".cache_256px"), short_edge=256)

    def _cap_split(split_rows, cap):
        if not cap:
            return split_rows
        by_cls = defaultdict(list)
        rng = random.Random(seed)
        for r in split_rows:
            by_cls[(r["species"], r["disease"])].append(r)
        sampled = []
        for k in sorted(by_cls):
            items = by_cls[k]
            rng.shuffle(items)
            sampled.extend(items[:cap])
        return sampled

    train_rows = _cap_split([r for r in all_rows if r["split"] == "train"], max_train_per_class)
    val_rows = _cap_split([r for r in all_rows if r["split"] == "validation"], max_eval_per_class)
    test_rows = _cap_split([r for r in all_rows if r["split"] == "test"], max_eval_per_class)

    species_names = sorted({r["species"] for r in all_rows})
    species_to_idx = {s: i for i, s in enumerate(species_names)}

    disease_names = sorted({f"{r['species']} | {r['disease']}" for r in all_rows if r.get("has_disease_label")})
    disease_to_idx = {d: i for i, d in enumerate(disease_names)}

    # Species -> disease boolean compatibility matrix (prevents Tomato ever predicting Apple Scab)
    sp_dis_mask = np.zeros((len(species_names), len(disease_names)), dtype=bool)
    supported_disease_species = sorted({d.split(" | ", 1)[0] for d in disease_names})
    for did, dname in enumerate(disease_names):
        sp = dname.split(" | ", 1)[0]
        sp_dis_mask[species_to_idx[sp], did] = True

    train_tf, eval_tf = get_v2_transforms()
    train_ds = UnifiedSplitDataset(train_rows, species_to_idx, disease_to_idx, transform=train_tf)
    val_ds = UnifiedSplitDataset(val_rows, species_to_idx, disease_to_idx, transform=eval_tf)
    test_ds = UnifiedSplitDataset(test_rows, species_to_idx, disease_to_idx, transform=eval_tf)

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=0)
    test_loader = DataLoader(test_ds, batch_size=batch_size, shuffle=False, num_workers=0)

    sp_counts = Counter(r["species"] for r in train_rows)
    dis_counts = Counter(f"{r['species']} | {r['disease']}" for r in train_rows if r.get("has_disease_label"))
    sp_weights = _compute_sqrt_weights(sp_counts, species_names).to(device)
    dis_weights = _compute_sqrt_weights(dis_counts, disease_names).to(device)

    model = MultiTaskFloraModel(len(species_names), len(disease_names), pretrained=pretrained).to(device)
    sp_crit = nn.CrossEntropyLoss(weight=sp_weights, label_smoothing=0.05)
    dis_crit = nn.CrossEntropyLoss(weight=dis_weights, ignore_index=-100, label_smoothing=0.05)

    t_start = time.time()

    def _run_epochs(n_ep: int, optimizer, phase_name: str, scheduler=None):
        hist = []
        nonlocal best_val_loss, best_state
        for ep in range(1, n_ep + 1):
            t_ep = time.time()
            model.train()
            tr_loss, tr_sp_ok, tr_dis_ok, tr_dis_n, tr_n = 0.0, 0, 0, 0, 0
            for x, sp_y, dis_y, _ in train_loader:
                x, sp_y, dis_y = x.to(device), sp_y.to(device), dis_y.to(device)
                optimizer.zero_grad()
                s_log, d_log, _ = model(x)
                loss_s = sp_crit(s_log, sp_y)
                has_dis = dis_y != -100
                loss_d = dis_crit(d_log, dis_y) if torch.any(has_dis) else torch.tensor(0.0, device=device)
                loss = 0.55 * loss_s + 0.45 * loss_d
                loss.backward()
                optimizer.step()

                bs = x.size(0)
                tr_loss += float(loss.item()) * bs
                tr_n += bs
                tr_sp_ok += int(torch.sum(torch.argmax(s_log, dim=1) == sp_y).item())
                if torch.any(has_dis):
                    tr_dis_ok += int(torch.sum(torch.argmax(d_log[has_dis], dim=1) == dis_y[has_dis]).item())
                    tr_dis_n += int(torch.sum(has_dis).item())

            val_out = _collect_logits(model, val_loader, device)
            vs_t = torch.tensor(val_out["sp_logits"])
            vt_s = torch.tensor(val_out["sp_targets"], dtype=torch.long)
            vd_t = torch.tensor(val_out["dis_logits"])
            vt_d = torch.tensor(val_out["dis_targets"], dtype=torch.long)
            v_mask = vt_d != -100
            v_loss_s = float(F.cross_entropy(vs_t, vt_s).item())
            v_loss_d = float(F.cross_entropy(vd_t[v_mask], vt_d[v_mask]).item()) if torch.any(v_mask) else 0.0
            v_loss = 0.55 * v_loss_s + 0.45 * v_loss_d
            v_sp_acc = float(torch.mean((torch.argmax(vs_t, dim=1) == vt_s).float()).item())
            v_dis_acc = float(torch.mean((torch.argmax(vd_t[v_mask], dim=1) == vt_d[v_mask]).float()).item()) if torch.any(v_mask) else 0.0
            if scheduler is not None:
                scheduler.step()

            row = {
                "phase": phase_name,
                "epoch": ep,
                "elapsed_sec": round(time.time() - t_ep, 2),
                "train_loss": round(tr_loss / max(1, tr_n), 4),
                "train_species_acc": round(tr_sp_ok / max(1, tr_n), 4),
                "train_disease_acc": round(tr_dis_ok / max(1, tr_dis_n), 4),
                "val_loss": round(v_loss, 4),
                "val_species_acc": round(v_sp_acc, 4),
                "val_disease_acc": round(v_dis_acc, 4),
            }
            hist.append(row)
            print(f"[{phase_name} ep={ep}/{n_ep}] tr_sp={row['train_species_acc']:.3f} tr_dis={row['train_disease_acc']:.3f} val_loss={row['val_loss']:.4f} val_sp={row['val_species_acc']:.3f} val_dis={row['val_disease_acc']:.3f} ({row['elapsed_sec']}s)", flush=True)
            if v_loss < best_val_loss:
                best_val_loss = v_loss
                best_state = copy.deepcopy(model.state_dict())
        return hist

    best_val_loss = float("inf")
    best_state = copy.deepcopy(model.state_dict())
    head_params = list(model.embed_proj.parameters()) + list(model.species_head.parameters()) + list(model.disease_head.parameters())
    hist_head = []

    if fast_feature_cache:
        print(f"[FeatureCache] Extracting features for train={len(train_rows)}, val={len(val_rows)}, test={len(test_rows)}...", flush=True)
        t_fc = time.time()
        tr_f, tr_sy, tr_dy = _extract_cached_backbone_features(model, train_rows, species_to_idx, disease_to_idx, batch_size=batch_size, include_hflip=True)
        va_f, va_sy, va_dy = _extract_cached_backbone_features(model, val_rows, species_to_idx, disease_to_idx, batch_size=batch_size, include_hflip=False)
        te_f, te_sy, te_dy = _extract_cached_backbone_features(model, test_rows, species_to_idx, disease_to_idx, batch_size=batch_size, include_hflip=False)
        print(f"[FeatureCache] Extracted in {time.time() - t_fc:.1f}s (train_views={len(tr_f)})", flush=True)

        for p in model.features.parameters():
            p.requires_grad = False
        opt_head = torch.optim.AdamW(head_params, lr=lr_head, weight_decay=2e-4)
        sched_h = torch.optim.lr_scheduler.CosineAnnealingLR(opt_head, T_max=max(1, epochs_head))

        tr_ft = torch.tensor(tr_f, dtype=torch.float32)
        tr_syt = torch.tensor(tr_sy, dtype=torch.long)
        tr_dyt = torch.tensor(tr_dy, dtype=torch.long)
        va_ft = torch.tensor(va_f, dtype=torch.float32)
        va_syt = torch.tensor(va_sy, dtype=torch.long)
        va_dyt = torch.tensor(va_dy, dtype=torch.long)
        te_ft = torch.tensor(te_f, dtype=torch.float32)

        for ep in range(1, max(1, epochs_head) + 1):
            model.train()
            perm = torch.randperm(len(tr_ft))
            tr_loss, tr_sp_ok, tr_dis_ok, tr_dis_n = 0.0, 0, 0, 0
            for i0 in range(0, len(tr_ft), batch_size):
                bi = perm[i0 : i0 + batch_size]
                bf, bs_y, bd_y = tr_ft[bi], tr_syt[bi], tr_dyt[bi]
                opt_head.zero_grad()
                emb = model.embed_proj(bf)
                s_log, d_log = model.species_head(emb), model.disease_head(emb)
                loss_s = sp_crit(s_log, bs_y)
                has_dis = bd_y != -100
                loss_d = dis_crit(d_log, bd_y) if torch.any(has_dis) else torch.tensor(0.0)
                loss = 0.55 * loss_s + 0.45 * loss_d
                loss.backward()
                opt_head.step()
                tr_loss += float(loss.item()) * len(bi)
                tr_sp_ok += int(torch.sum(torch.argmax(s_log, dim=1) == bs_y).item())
                if torch.any(has_dis):
                    tr_dis_ok += int(torch.sum(torch.argmax(d_log[has_dis], dim=1) == bd_y[has_dis]).item())
                    tr_dis_n += int(torch.sum(has_dis).item())
            sched_h.step()

            model.eval()
            with torch.inference_mode():
                v_emb = model.embed_proj(va_ft)
                vs_t, vd_t = model.species_head(v_emb), model.disease_head(v_emb)
                v_mask = va_dyt != -100
                v_loss = 0.55 * float(F.cross_entropy(vs_t, va_syt).item()) + 0.45 * (float(F.cross_entropy(vd_t[v_mask], va_dyt[v_mask]).item()) if torch.any(v_mask) else 0.0)
                v_sp_acc = float(torch.mean((torch.argmax(vs_t, dim=1) == va_syt).float()).item())
                v_dis_acc = float(torch.mean((torch.argmax(vd_t[v_mask], dim=1) == va_dyt[v_mask]).float()).item()) if torch.any(v_mask) else 0.0
            row = {
                "phase": "feature_cache_head",
                "epoch": ep,
                "elapsed_sec": 0.1,
                "train_loss": round(tr_loss / max(1, len(tr_ft)), 4),
                "train_species_acc": round(tr_sp_ok / max(1, len(tr_ft)), 4),
                "train_disease_acc": round(tr_dis_ok / max(1, tr_dis_n), 4),
                "val_loss": round(v_loss, 4),
                "val_species_acc": round(v_sp_acc, 4),
                "val_disease_acc": round(v_dis_acc, 4),
            }
            hist_head.append(row)
            if v_loss < best_val_loss:
                best_val_loss = v_loss
                best_state = copy.deepcopy(model.state_dict())
        print(f"[FeatureCache] {epochs_head} head epochs done: best_val_loss={best_val_loss:.4f} last_val_sp={hist_head[-1]['val_species_acc']:.3f} last_val_dis={hist_head[-1]['val_disease_acc']:.3f}", flush=True)
    else:
        for p in model.features.parameters():
            p.requires_grad = False
        opt_head = torch.optim.AdamW(head_params, lr=lr_head, weight_decay=1e-4)
        hist_head = _run_epochs(epochs_head, opt_head, "head_warmup")

    # Phase B: fine-tune top MobileNetV3 blocks + heads cleanly on CPU/GPU
    if epochs_ft > 0:
        model.load_state_dict(best_state)
        n_blocks = len(model.features)
        for idx, blk in enumerate(model.features):
            if idx >= max(0, n_blocks - unfreeze_last_blocks):
                for p in blk.parameters():
                    p.requires_grad = True
        opt_ft = torch.optim.AdamW(
            [
                {"params": [p for p in model.features.parameters() if p.requires_grad], "lr": lr_ft * 0.4},
                {"params": head_params, "lr": lr_ft},
            ],
            weight_decay=1e-4,
        )
        sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt_ft, T_max=max(1, epochs_ft))
        hist_ft = _run_epochs(epochs_ft, opt_ft, "finetune_upper", scheduler=sched)
    else:
        hist_ft = []

    model.load_state_dict(best_state)
    model.eval()

    # Calibration & Prototype Cosine Centroids on Validation/Train splits
    if fast_feature_cache and epochs_ft == 0:
        with torch.inference_mode():
            ve = model.embed_proj(va_ft)
            val_out = {
                "sp_logits": model.species_head(ve).cpu().numpy(),
                "sp_targets": va_sy,
                "dis_logits": model.disease_head(ve).cpu().numpy(),
                "dis_targets": va_dy,
                "embs": F.normalize(ve, dim=1).cpu().numpy(),
            }
            te = model.embed_proj(te_ft)
            test_out = {
                "sp_logits": model.species_head(te).cpu().numpy(),
                "sp_targets": te_sy,
                "dis_logits": model.disease_head(te).cpu().numpy(),
                "dis_targets": te_dy,
                "embs": F.normalize(te, dim=1).cpu().numpy(),
            }
            tre = model.embed_proj(tr_ft[: len(train_rows)])
            tr_eval = {
                "sp_targets": tr_sy[: len(train_rows)],
                "embs": F.normalize(tre, dim=1).cpu().numpy(),
            }
    else:
        val_out = _collect_logits(model, val_loader, device)
        test_out = _collect_logits(model, test_loader, device)
        train_eval_loader = DataLoader(
            UnifiedSplitDataset(train_rows, species_to_idx, disease_to_idx, transform=eval_tf),
            batch_size=batch_size,
            shuffle=False,
            num_workers=0,
        )
        tr_eval = _collect_logits(model, train_eval_loader, device)

    sp_cal = fit_temperature(val_out["sp_logits"], val_out["sp_targets"])
    v_dis_mask = val_out["dis_targets"] != -100
    dis_cal = fit_temperature(val_out["dis_logits"][v_dis_mask], val_out["dis_targets"][v_dis_mask])
    centroids = []
    for sid in range(len(species_names)):
        m = tr_eval["sp_targets"] == sid
        if np.any(m):
            c = np.mean(tr_eval["embs"][m], axis=0)
            c = c / max(1e-8, float(np.linalg.norm(c)))
            centroids.append(c)
        else:
            centroids.append(np.zeros(tr_eval["embs"].shape[1], dtype=np.float32))
    centroids_arr = np.stack(centroids, axis=0)  # (S, 384)

    # Validation OOD threshold analysis (Plant IDs vs Background)
    val_cos_max = np.max(val_out["embs"] @ centroids_arr.T, axis=1)
    bg_idx = species_to_idx.get("Background")
    if bg_idx is not None:
        in_mask = val_out["sp_targets"] != bg_idx
        bg_mask = val_out["sp_targets"] == bg_idx
        in_cos_p05 = round(float(np.percentile(val_cos_max[in_mask], 5)), 4) if np.any(in_mask) else 0.45
        bg_cos_p95 = round(float(np.percentile(val_cos_max[bg_mask], 95)), 4) if np.any(bg_mask) else 0.40
    else:
        in_cos_p05, bg_cos_p95 = round(float(np.percentile(val_cos_max, 5)), 4), 0.40

    # Held-out Test Evaluation already collected into test_out above
    test_sp_metrics = _classification_metrics(test_out["sp_logits"], test_out["sp_targets"], species_names, temp=sp_cal["temperature"])
    test_pred_sp = np.argmax(test_out["sp_logits"], axis=1)
    t_dis_mask = test_out["dis_targets"] != -100
    test_dis_uncond = _classification_metrics(test_out["dis_logits"], test_out["dis_targets"], disease_names, temp=dis_cal["temperature"], valid_mask=t_dis_mask)
    test_dis_cond = _classification_metrics(
        test_out["dis_logits"], test_out["dis_targets"], disease_names, temp=dis_cal["temperature"],
        valid_mask=t_dis_mask, species_mask_matrix=sp_dis_mask, pred_species_idx=test_pred_sp,
    )

    # Phase 9 Domain Breakdown on Test Split
    src_arr = np.array([r["source_dataset"] for r in test_rows])
    domain_breakdown = {}
    for src_name in ("PlantVillage_Local17", "PlantWild_v2", "FloraScan_SpeciesPilot5"):
        m_src = src_arr == src_name
        if not np.any(m_src):
            continue
        sp_m = _classification_metrics(test_out["sp_logits"][m_src], test_out["sp_targets"][m_src], species_names, temp=sp_cal["temperature"])
        m_dis = m_src & t_dis_mask
        dis_m = _classification_metrics(
            test_out["dis_logits"][m_dis], test_out["dis_targets"][m_dis], disease_names, temp=dis_cal["temperature"],
            species_mask_matrix=sp_dis_mask, pred_species_idx=test_pred_sp[m_dis],
        ) if np.any(m_dis) else {"samples": 0}
        domain_breakdown[src_name] = {
            "species_top1_acc": sp_m.get("top1_accuracy"),
            "species_top3_acc": sp_m.get("top3_accuracy"),
            "species_samples": sp_m.get("samples"),
            "disease_cond_top1_acc": dis_m.get("top1_accuracy"),
            "disease_cond_macro_f1": dis_m.get("macro_f1"),
            "disease_samples": dis_m.get("samples"),
        }

    # Save versioned v2 checkpoint (NEVER overwrite florascan_model.pth)
    os.makedirs(os.path.dirname(os.path.abspath(out_model)), exist_ok=True)
    model_version = "FloraScan-MultiTask-MobileNetV3-v2.0"
    ckpt = {
        "model_version": model_version,
        "arch": "mobilenet_v3_small_multitask",
        "state_dict": model.state_dict(),
        "species_names": species_names,
        "disease_names": disease_names,
        "supported_disease_species": supported_disease_species,
        "species_disease_mask": sp_dis_mask,
        "species_temperature": sp_cal["temperature"],
        "disease_temperature": dis_cal["temperature"],
        "species_centroids": centroids_arr,
        "ood_cosine_threshold": round(max(0.25, min(0.65, 0.5 * (in_cos_p05 + bg_cos_p95))), 4),
        "calibration": {"species": sp_cal, "disease": dis_cal, "val_in_cos_p05": in_cos_p05, "val_bg_cos_p95": bg_cos_p95},
        "training_metadata": {
            "seed": seed,
            "epochs_head": epochs_head,
            "epochs_ft": epochs_ft,
            "train_samples": len(train_rows),
            "val_samples": len(val_rows),
            "test_samples": len(test_rows),
            "total_train_sec": round(time.time() - t_start, 2),
        },
    }
    torch.save(ckpt, out_model)
    ckpt_mb = round(os.path.getsize(out_model) / (1024 * 1024), 2)

    report = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model_version": model_version,
        "checkpoint_path": out_model,
        "checkpoint_size_mb": ckpt_mb,
        "num_species": len(species_names),
        "num_disease_classes": len(disease_names),
        "history": hist_head + hist_ft,
        "calibration": ckpt["calibration"],
        "ood_cosine_threshold": ckpt["ood_cosine_threshold"],
        "test_species_metrics": {k: v for k, v in test_sp_metrics.items() if k != "per_class"},
        "test_disease_unconditional": {k: v for k, v in test_dis_uncond.items() if k != "per_class"},
        "test_disease_species_conditioned": {k: v for k, v in test_dis_cond.items() if k != "per_class"},
        "phase9_domain_breakdown": domain_breakdown,
        "per_species_test": test_sp_metrics.get("per_class", {}),
    }
    os.makedirs(os.path.dirname(os.path.abspath(out_report)), exist_ok=True)
    with open(out_report, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return report


def _run_smoke_test():
    import cv2
    with tempfile.TemporaryDirectory() as tmp:
        jsonl = os.path.join(tmp, "splits.jsonl")
        rows = []
        rng = np.random.default_rng(7)
        for sp_i, (sp, has_dis, dis) in enumerate([
            ("Mango", False, "Unverified"),
            ("Tomato", True, "Early Blight"),
            ("Tomato", True, "Healthy"),
            ("Background", True, "Unrecognized"),
        ]):
            for split in ("train", "validation", "test"):
                for k in range(3 if split == "train" else 2):
                    p = os.path.join(tmp, f"{sp}_{dis}_{split}_{k}.jpg")
                    img = rng.integers(30, 220, (128, 128, 3), dtype=np.uint8)
                    cv2.circle(img, (64, 64), 30, (20 + sp_i * 50, 160, 40), -1)
                    cv2.imwrite(p, img)
                    rows.append({
                        "path": p, "split": split, "species": sp, "disease": dis,
                        "has_disease_label": has_dis, "source_dataset": "SmokeSynthetic",
                    })
        with open(jsonl, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")

        out_m = os.path.join(tmp, "v2.pth")
        out_r = os.path.join(tmp, "rep.json")
        rep = train_and_evaluate(
            splits_path=jsonl, out_model=out_m, out_report=out_r,
            epochs_head=1, epochs_ft=1, batch_size=4, pretrained=False,
        )
        ckpt = torch.load(out_m, map_location="cpu", weights_only=False)
        assert ckpt["num_classes"] if "num_classes" in ckpt else len(ckpt["species_names"]) == 3
        assert "Mango" in ckpt["species_names"] and "Mango" not in ckpt["supported_disease_species"]
        assert rep["test_species_metrics"]["samples"] == 8
        print("[PASS] train_v2.py smoke test passed:", json.dumps({
            "species": rep["test_species_metrics"]["top1_accuracy"],
            "dis_cond": rep["test_disease_species_conditioned"]["top1_accuracy"],
            "ckpt_mb": rep["checkpoint_size_mb"],
        }))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train & calibrate FloraScan v2 multi-task species+disease model")
    parser.add_argument("--splits-path", default=CLEAN_SPLITS_PATH)
    parser.add_argument("--out-model", default=DEFAULT_OUT_MODEL)
    parser.add_argument("--out-report", default=DEFAULT_OUT_REPORT)
    parser.add_argument("--epochs-head", type=int, default=2)
    parser.add_argument("--epochs-ft", type=int, default=4)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--max-train-per-class", type=int, default=None)
    parser.add_argument("--max-eval-per-class", type=int, default=None)
    parser.add_argument("--fast-feature-cache", action="store_true")
    parser.add_argument("--unfreeze-last-blocks", type=int, default=4)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--no-pretrained", action="store_true")
    parser.add_argument("--smoke-test", action="store_true")
    args = parser.parse_args()

    if args.smoke_test:
        _run_smoke_test()
    else:
        rep = train_and_evaluate(
            splits_path=args.splits_path,
            out_model=args.out_model,
            out_report=args.out_report,
            epochs_head=args.epochs_head,
            epochs_ft=args.epochs_ft,
            batch_size=args.batch_size,
            seed=args.seed,
            pretrained=not args.no_pretrained,
            max_train_per_class=args.max_train_per_class,
            max_eval_per_class=args.max_eval_per_class,
            fast_feature_cache=args.fast_feature_cache,
            unfreeze_last_blocks=args.unfreeze_last_blocks,
            threads=args.threads,
        )
        print(json.dumps({k: rep[k] for k in ("model_version", "checkpoint_size_mb", "num_species", "num_disease_classes", "calibration", "ood_cosine_threshold", "test_species_metrics", "test_disease_unconditional", "test_disease_species_conditioned", "phase9_domain_breakdown")}, indent=2))
