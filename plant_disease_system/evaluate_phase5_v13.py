"""
evaluate_phase5_v13.py - Phase 5 independent held-out evaluation of v1.2 vs v1.3.

Uses only the held-out `test` split of `reports/incremental_v13_splits.jsonl` (never used
for gradient updates by either checkpoint) plus the external `mangooo.webp` probe.
Reports real measured metrics only; no fabricated numbers.
"""
from __future__ import annotations

import io
import json
import os
import random
import sys
import time

import numpy as np
from PIL import Image, ImageOps
import torch
from torchvision import transforms

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from leafvision_predictor import AltBackbonePredictor
from leafvision_training import MultiHeadAgronomyNet

MANIFEST = os.path.join(BASE_DIR, "reports", "incremental_v13_splits.jsonl")
MAPPING_V12 = os.path.join(BASE_DIR, "leafvision_class_mapping.json")
MAPPING_V13 = os.path.join(BASE_DIR, "leafvision_class_mapping_v13.json")
CKPT_V12 = os.path.join(BASE_DIR, "models", "alt_backbone_efficientnet_b0_v12_mango.pth")
CKPT_V13 = os.path.join(BASE_DIR, "models", "alt_backbone_efficientnet_b0_v13_expanded.pth")
OUT_JSON = os.path.join(BASE_DIR, "reports", "phase5_v13_vs_v12_eval.json")
MANGOO = r"C:\Users\abhis\Downloads\mangooo.webp"

MEAN, STD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
TF = transforms.Compose([
    transforms.Resize(256, interpolation=transforms.InterpolationMode.BICUBIC),
    transforms.CenterCrop(224),
    transforms.ToTensor(),
    transforms.Normalize(MEAN, STD),
])


def resolve_path(r: dict) -> str:
    p = r.get("path")
    if p and os.path.isfile(p):
        return p
    rp = r.get("rel_path")
    if rp:
        cand = os.path.join(BASE_DIR, "raw_datasets", "_phaseN_staged", rp)
        if os.path.isfile(cand):
            return cand
    return ""


def load_rows() -> list:
    rows = []
    for line in open(MANIFEST, "r", encoding="utf-8"):
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("split") == "test":
            rows.append(r)
    return rows


def build_model(ckpt_path: str, device: torch.device):
    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=True)
    sp = ckpt["species_names"]
    dis = ckpt["disease_names"]
    hl = ckpt["health_labels"]
    net = MultiHeadAgronomyNet(arch=ckpt["arch"], num_species=len(sp), num_diseases=len(dis), num_health=len(hl), pretrained=False)
    net.load_state_dict(ckpt["model_state_dict"], strict=True)
    net.eval().to(device)
    meta = {
        "model_version": ckpt.get("model_version"),
        "species_names": list(sp),
        "disease_names": list(dis),
        "health_labels": list(hl),
        "T_sp": float(ckpt.get("species_temperature", 1.0)),
        "T_dis": float(ckpt.get("disease_temperature", 1.0)),
        "ood_thr": float(ckpt.get("ood_cosine_threshold", 0.45)),
        "centroids": ckpt["centroids"].to(device),
    }
    return net, meta


def run_inference(net, meta, paths: list, device: torch.device, batch_size: int = 64):
    n = len(paths)
    n_sp, n_dis = len(meta["species_names"]), len(meta["disease_names"])
    sp_logits = np.zeros((n, n_sp), dtype=np.float32)
    dis_logits = np.zeros((n, n_dis), dtype=np.float32)
    h_logits = np.zeros((n, len(meta["health_labels"])), dtype=np.float32)
    cos = np.zeros((n,), dtype=np.float32)
    t0 = time.perf_counter()
    done = 0
    for start in range(0, n, batch_size):
        chunk = paths[start : start + batch_size]
        tensors = []
        for p in chunk:
            try:
                with Image.open(p) as im:
                    rgb = ImageOps.exif_transpose(im).convert("RGB")
                tensors.append(TF(rgb))
            except Exception:
                tensors.append(torch.zeros(3, 224, 224))
        x = torch.stack(tensors, dim=0).to(device)
        with torch.inference_mode():
            sl, dl, hl, emb = net(x)
            emb_n = torch.nn.functional.normalize(emb, dim=1)
            c = torch.max(torch.matmul(emb_n, meta["centroids"].t()), dim=1).values
        b = len(chunk)
        sp_logits[start : start + b] = sl.cpu().numpy()
        dis_logits[start : start + b] = dl.cpu().numpy()
        h_logits[start : start + b] = hl.cpu().numpy()
        cos[start : start + b] = c.cpu().numpy()
        done += b
        if done % (batch_size * 10) == 0 or done >= n:
            print(f"  inference {done}/{n} ({time.perf_counter()-t0:.1f}s)", flush=True)
    return sp_logits, dis_logits, h_logits, cos, time.perf_counter() - t0


def softmax_np(x: np.ndarray) -> np.ndarray:
    x = x - x.max(axis=1, keepdims=True)
    e = np.exp(x)
    return e / e.sum(axis=1, keepdims=True)


def evaluate_model(name: str, net, meta, rows: list, paths: list, device: torch.device) -> tuple:
    sp_logits, dis_logits, h_logits, cos, elapsed = run_inference(net, meta, paths, device)
    sp_names = meta["species_names"]
    dis_names = meta["disease_names"]
    sp_to_i = {s: i for i, s in enumerate(sp_names)}
    dis_to_i = {d: i for i, d in enumerate(dis_names)}
    sp_probs = softmax_np(sp_logits / max(0.05, meta["T_sp"]))
    dis_probs = softmax_np(dis_logits / max(0.05, meta["T_dis"]))
    sp_pred_idx = sp_probs.argmax(1)
    sp_pred_conf = sp_probs.max(1)
    sp_pred = np.array([sp_names[i] for i in sp_pred_idx], dtype=object)

    # Species-masked disease prediction (same rule as runtime predictor)
    dis_pred_idx = dis_probs.argmax(1)
    dis_pred_conf = dis_probs.max(1)
    masked_pred = np.full(len(rows), -1, dtype=np.int64)
    masked_conf = np.zeros(len(rows), dtype=np.float32)
    for i in range(len(rows)):
        psp = sp_pred[i]
        if psp == "Background":
            continue
        idxs = [j for j, d in enumerate(dis_names) if d.split(" | ", 1)[0].strip() == psp]
        if not idxs:
            continue
        sub = dis_probs[i, idxs]
        best_pos = int(np.argmax(sub))
        masked_pred[i] = idxs[best_pos]
        masked_conf[i] = float(sub[best_pos]) * float(sp_pred_conf[i])

    y_sp = np.array([r["species"] for r in rows], dtype=object)
    y_dis_raw = np.array([f"{r['species']} | {r.get('disease')}" for r in rows], dtype=object)
    has_dis = np.array([bool(r.get("has_disease_label")) for r in rows])
    y_dis_valid = np.array([has_dis[i] and y_dis_raw[i] in dis_to_i for i in range(len(rows))])
    y_health = np.array([r.get("health_status") or "" for r in rows], dtype=object)
    sources = np.array([r.get("source_dataset") or "" for r in rows], dtype=object)
    is_bg = y_sp == "Background"

    # Species metrics
    sp_correct = sp_pred == y_sp
    sp_acc = float(sp_correct.mean())
    base_sp = set(sp_names)
    base_sp_mask = np.array([s in base_sp for s in y_sp])
    sp_acc_base = float(sp_correct[base_sp_mask].mean()) if base_sp_mask.any() else None
    hi_wrong_sp = sp_correct == False
    hi_conf_wrong_sp = float(np.mean((sp_pred_conf >= 0.80) & hi_wrong_sp))
    uncertain_flag = (sp_pred == "Background") | (sp_pred_conf < 0.55) | (cos < meta["ood_thr"])
    unknown_reject_rate = float(uncertain_flag.mean())
    bg_recall = float((uncertain_flag | (sp_pred == "Background"))[is_bg].mean()) if is_bg.any() else None
    bg_exact_recall = float((sp_pred == "Background")[is_bg].mean()) if is_bg.any() else None

    # Disease metrics
    valid_idx = np.where(y_dis_valid)[0]
    y_dis_idx = np.array([dis_to_i[y_dis_raw[i]] for i in valid_idx], dtype=np.int64)
    dis_raw_pred = dis_pred_idx[valid_idx]
    dis_masked_pred = masked_pred[valid_idx]
    dis_raw_acc = float((dis_raw_pred == y_dis_idx).mean()) if len(valid_idx) else None
    dis_masked_acc = float((dis_masked_pred == y_dis_idx).mean()) if len(valid_idx) else None
    base_dis = set(dis_names)
    base_dis_mask = np.array([y_dis_raw[i] in base_dis for i in valid_idx])
    dis_masked_acc_base = float((dis_masked_pred[base_dis_mask] == y_dis_idx[base_dis_mask]).mean()) if base_dis_mask.any() else None

    # False healthy + high-confidence wrong disease
    diseased_mask = (y_health == "diseased")
    pred_healthy_masked = np.array([
        (masked_pred[i] >= 0 and "healthy" in dis_names[masked_pred[i]].lower())
        for i in range(len(rows))
    ])
    pred_healthy_raw = np.array([
        "healthy" in dis_names[dis_pred_idx[i]].lower() for i in range(len(rows))
    ])
    false_healthy_masked = float(pred_healthy_masked[diseased_mask].mean()) if diseased_mask.any() else None
    false_healthy_raw = float(pred_healthy_raw[diseased_mask].mean()) if diseased_mask.any() else None
    hi_conf_wrong_dis = float(np.mean((masked_conf[valid_idx] >= 0.80) & (dis_masked_pred != y_dis_idx))) if len(valid_idx) else None

    # Pest identification (v1.3 pest classes)
    pest_classes = {"Guava | Pest Damage", "Mango | Cutting Weevil", "Mango | Gall Midge", "Neem | Leaf Miners", "Papaya | Mealybug", "Papaya | Mite Disease"}
    pest_true = np.array([y_dis_raw[i] in pest_classes for i in range(len(rows))])
    pest_mask = np.where(pest_true & y_dis_valid)[0]
    pest_correct = 0
    for i in pest_mask:
        pred_cls = dis_names[masked_pred[i]] if masked_pred[i] >= 0 else None
        if pred_cls == y_dis_raw[i]:
            pest_correct += 1
    pest_acc = (pest_correct / len(pest_mask)) if len(pest_mask) else None

    # Real-world subsets
    wild_mask = sources == "PlantWild_v2"
    non_pv_mask = sources != "PlantVillage_Local17"
    real = {
        "PlantWild_v2_n": int(wild_mask.sum()),
        "PlantWild_v2_species_acc": float(sp_correct[wild_mask].mean()) if wild_mask.any() else None,
        "PlantWild_v2_disease_acc": float((masked_pred[wild_mask & y_dis_valid] == np.array([dis_to_i[y_dis_raw[i]] for i in np.where(wild_mask & y_dis_valid)[0]], dtype=np.int64)).mean()) if (wild_mask & y_dis_valid).any() else None,
        "non_PlantVillage_n": int(non_pv_mask.sum()),
        "non_PlantVillage_species_acc": float(sp_correct[non_pv_mask].mean()) if non_pv_mask.any() else None,
    }

    # New classes subset (v1.3 only)
    new_classes = sorted(set(dis_names) - set(json.load(open(MAPPING_V12, encoding="utf-8"))["disease_names"]))
    new_class_mask = np.array([y_dis_raw[i] in set(new_classes) for i in range(len(rows))])
    new_class_acc = None
    if (new_class_mask & y_dis_valid).any():
        idxs = np.where(new_class_mask & y_dis_valid)[0]
        new_class_acc = float((masked_pred[idxs] == np.array([dis_to_i[y_dis_raw[i]] for i in idxs], dtype=np.int64)).mean())

    res = {
        "model": name,
        "model_version": meta["model_version"],
        "test_n": len(rows),
        "species_accuracy": round(sp_acc, 4),
        "species_accuracy_base_classes": round(sp_acc_base, 4) if sp_acc_base is not None else None,
        "species_incorrect_high_conf_80_rate": round(hi_conf_wrong_sp, 4),
        "species_uncertain_rate": round(unknown_reject_rate, 4),
        "background_ood_rejection_recall": round(bg_recall, 4) if bg_recall is not None else None,
        "background_exact_recall": round(bg_exact_recall, 4) if bg_exact_recall is not None else None,
        "disease_n": int(len(valid_idx)),
        "disease_raw_accuracy": round(dis_raw_acc, 4) if dis_raw_acc is not None else None,
        "disease_masked_accuracy": round(dis_masked_acc, 4) if dis_masked_acc is not None else None,
        "disease_masked_accuracy_base_classes": round(dis_masked_acc_base, 4) if dis_masked_acc_base is not None else None,
        "disease_incorrect_high_conf_80_rate": round(hi_conf_wrong_dis, 4) if hi_conf_wrong_dis is not None else None,
        "false_healthy_rate_masked": round(false_healthy_masked, 4) if false_healthy_masked is not None else None,
        "false_healthy_rate_raw": round(false_healthy_raw, 4) if false_healthy_raw is not None else None,
        "pest_test_n": int(len(pest_mask)),
        "pest_identification_accuracy": round(pest_acc, 4) if pest_acc is not None else None,
        "new_class_disease_accuracy": round(new_class_acc, 4) if new_class_acc is not None else None,
        "real_world": real,
        "eval_seconds": round(elapsed, 2),
    }
    return res, {
        "sp_pred": sp_pred, "sp_conf": sp_pred_conf, "cos": cos,
        "dis_names": dis_names, "masked_pred": masked_pred, "masked_conf": masked_conf,
        "dis_probs": dis_probs, "y_dis_raw": y_dis_raw, "y_sp": y_sp,
    }


def camera_consistency(rows: list, paths: list) -> dict:
    """Compares upload vs simulated live-camera JPEG frames + 3-frame burst aggregation."""
    rng = random.Random(42)
    by_sp = {}
    for i, r in enumerate(rows):
        by_sp.setdefault(r["species"], []).append(i)
    chosen = []
    for sp in sorted(by_sp):
        idxs = by_sp[sp][:]
        rng.shuffle(idxs)
        chosen.extend(idxs[:4])
    chosen = chosen[:160]
    out = {}
    for label, ckpt_path in (("v1.2", CKPT_V12), ("v1.3", CKPT_V13)):
        alt = AltBackbonePredictor(arch="efficientnet_b0", checkpoint_path=ckpt_path, device="cpu")
        alt.load()
        same_sp = same_dis = n = 0
        lat = []
        agg_same_sp = agg_same_dis = 0
        for i in chosen:
            p = paths[i]
            try:
                with Image.open(p) as im:
                    rgb = ImageOps.exif_transpose(im).convert("RGB")
            except Exception:
                continue
            # Simulated live-camera frame: max side 640, JPEG quality 78
            w, h = rgb.size
            scale = min(1.0, 640.0 / max(w, h))
            cam = rgb.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.BICUBIC)
            buf = io.BytesIO()
            cam.save(buf, format="JPEG", quality=78)
            cam_bytes = buf.getvalue()
            t0 = time.perf_counter()
            up = alt.predict(rgb)
            lat.append((time.perf_counter() - t0) * 1000.0)
            cm = alt.predict(cam_bytes)
            n += 1
            if up.get("raw_species") == cm.get("raw_species"):
                same_sp += 1
            if up.get("disease_raw") == cm.get("disease_raw"):
                same_dis += 1
            if label == "v1.3":
                frames = []
                for q in (70, 80, 90):
                    fb = io.BytesIO()
                    cam.save(fb, format="JPEG", quality=q)
                    frames.append(fb.getvalue())
                agg = alt.predict_batch_aggregate(frames)
                if agg.get("raw_species") == up.get("raw_species"):
                    agg_same_sp += 1
                if agg.get("disease_raw") == up.get("disease_raw"):
                    agg_same_dis += 1
        out[label] = {
            "sample_n": n,
            "upload_vs_camera_species_agreement": round(same_sp / max(1, n), 4),
            "upload_vs_camera_disease_agreement": round(same_dis / max(1, n), 4),
            "mean_cpu_latency_ms": round(float(np.mean(lat)), 2) if lat else None,
            "burst3_vs_upload_species_agreement": round(agg_same_sp / max(1, n), 4) if label == "v1.3" else None,
            "burst3_vs_upload_disease_agreement": round(agg_same_dis / max(1, n), 4) if label == "v1.3" else None,
        }
    return out


def mangooo_probe() -> dict:
    out = {}
    if not os.path.isfile(MANGOO):
        return {"error": "mangooo.webp not found"}
    for label, ckpt_path in (("v1.2", CKPT_V12), ("v1.3", CKPT_V13)):
        alt = AltBackbonePredictor(arch="efficientnet_b0", checkpoint_path=ckpt_path, device="cpu")
        alt.load()
        p = alt.predict(MANGOO)
        out[label] = {
            k: p.get(k)
            for k in (
                "model_version", "raw_species", "species_confidence", "species_uncertain",
                "disease", "disease_raw", "disease_confidence", "disease_conditional_confidence",
                "disease_calibration_factor", "health_status", "health_confidence",
                "cosine_similarity", "ood_threshold", "is_ood", "unknown_condition",
                "condition_category", "is_pest_damage",
            )
        }
    return out


def main():
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print("Phase 5 eval device:", device, flush=True)
    rows = load_rows()
    paths = [resolve_path(r) for r in rows]
    missing = sum(1 for p in paths if not p)
    print(f"Test rows={len(rows)} missing_paths={missing}", flush=True)
    keep = [i for i, p in enumerate(paths) if p]
    rows = [rows[i] for i in keep]
    paths = [paths[i] for i in keep]

    results = {"test_split_source": "reports/incremental_v13_splits.jsonl (held-out test split only)", "device": str(device)}
    for label, ckpt_path in (("v1.2", CKPT_V12), ("v1.3", CKPT_V13)):
        if not os.path.isfile(ckpt_path):
            raise SystemExit(f"Missing checkpoint: {ckpt_path}")
        print(f"Evaluating {label}: {ckpt_path}", flush=True)
        net, meta = build_model(ckpt_path, device)
        res, _ = evaluate_model(label, net, meta, rows, paths, device)
        results[label] = res
        del net
        torch.cuda.empty_cache() if torch.cuda.is_available() else None

    results["mangooo_webp"] = mangooo_probe()
    print("Camera vs upload consistency...", flush=True)
    results["camera_vs_upload_consistency"] = camera_consistency(rows, paths)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print("Saved:", OUT_JSON, flush=True)
    print(json.dumps({k: results[k] for k in ("v1.2", "v1.3", "mangooo_webp", "camera_vs_upload_consistency")}, indent=2))


if __name__ == "__main__":
    main()
