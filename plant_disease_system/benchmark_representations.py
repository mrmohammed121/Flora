"""
benchmark_representations.py - Phase 3 & Phase 4 Empirical CV & Classification Benchmark

Evaluates:
1. Phase 3 Leaf Detection rate & Background False-Positive rate across:
   - Controlled leaves (PlantVillage_Local17 test)
   - Real-world cluttered plant photos (PlantWild_v2 test stratified sample + SpeciesPilot test)
   - Non-leaf / background images (Background___unrecognized)
2. Phase 4 Background Removal / Image Representation comparison on the EXACT same held-out test images:
   - original: full RGB image
   - bbox_crop: leaf_detector candidate crop
   - segmented_leaf: GrabCut foreground placed on neutral gray (128,128,128) background
   - masked_leaf: GrabCut foreground on black (0,0,0) mask
"""

import argparse
from collections import defaultdict
import json
import os
import random
import sys
import time

import cv2
import numpy as np
from PIL import Image, ImageOps
import torch
from torchvision import transforms

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from image_preprocessing import IMAGENET_MEAN, IMAGENET_STD
from leaf_detector import detect_leaves
from leaf_segmenter import segment_selected_leaf
from model import load_checkpoint

CLEAN_SPLITS_PATH = os.path.join(BASE_DIR, "reports", "clean_unified_splits.jsonl")
MODEL_PATH = os.path.join(BASE_DIR, "models", "florascan_model.pth")
OUT_REPORT_PATH = os.path.join(BASE_DIR, "reports", "cv_representation_benchmark.json")

# Map PlantWild canonical (species, disease) -> FloraScan v1 17-class label when exact equivalent exists
V1_EQUIV_MAP = {
    ("Apple", "Apple Scab"): "Apple___Apple_scab",
    ("Apple", "Black Rot"): "Apple___Black_rot",
    ("Apple", "Healthy"): "Apple___healthy",
    ("Citrus", "Citrus Greening (HLB)"): "Citrus___Citrus_greening",
    ("Pepper", "Bacterial Leaf Spot"): "Pepper___Bacterial_spot",
    ("Pepper", "Healthy"): "Pepper___healthy",
    ("Potato", "Early Blight"): "Potato___Early_blight",
    ("Potato", "Late Blight"): "Potato___Late_blight",
    ("Potato", "Healthy"): "Potato___healthy",
    ("Rose", "Black Spot"): "Rose___Black_spot",
    ("Rose", "Healthy"): "Rose___healthy",
    ("Tomato", "Bacterial Spot"): "Tomato___Bacterial_spot",
    ("Tomato", "Early Blight"): "Tomato___Early_blight",
    ("Tomato", "Late Blight"): "Tomato___Late_blight",
    ("Tomato", "Healthy"): "Tomato___healthy",
}

_EVAL_TF = transforms.Compose([
    transforms.Resize((224, 224)),
    transforms.ToTensor(),
    transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
])


def _load_bgr_bounded(path: str, max_dim: int = 512):
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        rgb = np.array(im)
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    h, w = bgr.shape[:2]
    if max(h, w) > max_dim:
        scale = max_dim / float(max(h, w))
        bgr = cv2.resize(bgr, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    return bgr


def _make_representations(cv_bgr: np.ndarray):
    det = detect_leaves(cv_bgr)
    cand = det.get("selected_candidate")
    bbox = cand["bbox"] if cand else [0, 0, cv_bgr.shape[1], cv_bgr.shape[0]]
    seg = segment_selected_leaf(cv_bgr, bbox)

    h, w = cv_bgr.shape[:2]
    x1, y1, x2, y2 = [int(v) for v in bbox]
    bw, bh = max(1, x2 - x1), max(1, y2 - y1)
    margin = max(8, int(min(bw, bh) * 0.06))
    cx1_o, cy1_o = max(0, x1 - margin), max(0, y1 - margin)
    cx2_o, cy2_o = min(w, x2 + margin), min(h, y2 + margin)

    crop_bgr = seg.get("cropped_bgr")
    if crop_bgr is None or crop_bgr.size == 0:
        crop_bgr = cv_bgr
    seg_neutral = seg.get("isolated_bgr")
    if seg_neutral is None or seg_neutral.size == 0:
        seg_neutral = crop_bgr

    mask_u8 = seg.get("mask_u8")
    if mask_u8 is not None and mask_u8.shape[:2] == (h, w):
        crop_mask = mask_u8[cy1_o:cy2_o, cx1_o:cx2_o]
        if crop_mask.shape[:2] == crop_bgr.shape[:2]:
            masked_black = crop_bgr.copy()
            masked_black[crop_mask == 0] = (0, 0, 0)
            fg_ratio = float(np.mean(crop_mask > 0))
        else:
            masked_black = seg_neutral
            fg_ratio = 0.0
    else:
        masked_black = seg_neutral
        fg_ratio = 0.0

    return {
        "det": det,
        "seg": seg,
        "fg_ratio": fg_ratio,
        "reps": {
            "original": cv_bgr,
            "bbox_crop": crop_bgr,
            "segmented_neutral": seg_neutral,
            "masked_black": masked_black,
        },
    }


def _predict_v1_batch(model, bgr_list):
    tensors = []
    for bgr in bgr_list:
        pil_rgb = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        tensors.append(_EVAL_TF(pil_rgb))
    batch = torch.stack(tensors, dim=0)
    with torch.no_grad():
        logits = model(batch)
        probs = torch.softmax(logits, dim=1).numpy()
    return probs


def run_benchmark(splits_path: str = CLEAN_SPLITS_PATH, model_path: str = MODEL_PATH, out_path: str = OUT_REPORT_PATH, wild_per_class: int = 4, seed: int = 42):
    rows = []
    with open(splits_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                if r["split"] == "test":
                    rows.append(r)

    pv_test = [r for r in rows if r["source_dataset"] == "PlantVillage_Local17"]
    pilot_test = [r for r in rows if r["source_dataset"] == "FloraScan_SpeciesPilot5"]
    pw_all = [r for r in rows if r["source_dataset"] == "PlantWild_v2"]

    rng = random.Random(seed)
    by_pw_cls = defaultdict(list)
    for r in pw_all:
        by_pw_cls[r["original_label"]].append(r)

    pw_sample = []
    for cls_name in sorted(by_pw_cls):
        items = sorted(by_pw_cls[cls_name], key=lambda x: x["path"])
        rng.shuffle(items)
        # Always prioritize classes that overlap with V1_EQUIV_MAP plus broad coverage
        pw_sample.extend(items[:wild_per_class])

    eval_rows = pv_test + pilot_test + pw_sample
    model, class_names, _ = load_checkpoint(model_path, torch.device("cpu"))
    idx_to_cls = {i: c for i, c in enumerate(class_names)}

    t0 = time.time()
    det_stats = defaultdict(lambda: {"total": 0, "leaf_detected": 0, "valid_mask": 0, "mask_ratios": []})
    rep_scores = defaultdict(lambda: {
        "pv_overlap_n": 0, "pv_overlap_hits": 0, "pv_conf": [],
        "wild_overlap_n": 0, "wild_overlap_hits": 0, "wild_conf": [],
        "wild_ood_bg_rate_n": 0, "wild_non_plant_rejected": 0,
        "v2_sp_n": 0, "v2_sp_top1": 0, "v2_sp_top3": 0,
        "v2_dis_n": 0, "v2_dis_top1": 0,
    })

    # Optional v2 representation benchmark alongside v1
    v2_path = os.path.join(BASE_DIR, "models", "florascan_v2_multitask.pth")
    v2_model, v2_sp_names, v2_dis_names, v2_sp_temp, v2_dis_temp = None, [], [], 1.0, 1.0
    if os.path.isfile(v2_path):
        from train_v2 import MultiTaskFloraModel
        v2_ckpt = torch.load(v2_path, map_location="cpu", weights_only=False)
        v2_sp_names = v2_ckpt["species_names"]
        v2_dis_names = v2_ckpt["disease_names"]
        v2_sp_temp = float(v2_ckpt.get("species_temperature", 1.0))
        v2_dis_temp = float(v2_ckpt.get("disease_temperature", 1.0))
        v2_model = MultiTaskFloraModel(len(v2_sp_names), len(v2_dis_names), pretrained=False)
        v2_model.load_state_dict(v2_ckpt["state_dict"])
        v2_model.eval()

    for row in eval_rows:
        bgr = _load_bgr_bounded(row["path"])
        out = _make_representations(bgr)
        det = out["det"]
        seg = out["seg"]

        domain = (
            "Background"
            if row["species"] == "Background"
            else ("PlantVillage_Controlled" if row["source_dataset"] == "PlantVillage_Local17" else "RealWorld_Wild_Pilot")
        )
        det_stats[domain]["total"] += 1
        if det["leaf_detected"]:
            det_stats[domain]["leaf_detected"] += 1
        if seg.get("segmentation_status") == "success":
            det_stats[domain]["valid_mask"] += 1
        det_stats[domain]["mask_ratios"].append(float(out.get("fg_ratio", 0.0)))

        v1_target = V1_EQUIV_MAP.get((row["species"], row["disease"]))
        if row["species"] == "Background":
            v1_target = "Background___unrecognized"

        for rep_name, rep_bgr in out["reps"].items():
            probs = _predict_v1_batch(model, [rep_bgr])[0]
            pred_idx = int(np.argmax(probs))
            pred_cls = idx_to_cls[pred_idx]
            conf = float(probs[pred_idx])
            bg_prob = float(probs[class_names.index("Background___unrecognized")])

            if row["source_dataset"] == "PlantVillage_Local17" and v1_target:
                rep_scores[rep_name]["pv_overlap_n"] += 1
                rep_scores[rep_name]["pv_conf"].append(conf)
                if pred_cls == v1_target:
                    rep_scores[rep_name]["pv_overlap_hits"] += 1
            elif row["source_dataset"] == "PlantWild_v2":
                if v1_target:
                    rep_scores[rep_name]["wild_overlap_n"] += 1
                    rep_scores[rep_name]["wild_conf"].append(conf)
                    if pred_cls == v1_target:
                        rep_scores[rep_name]["wild_overlap_hits"] += 1
                else:
                    # Out-of-domain species for v1 6-crop model (should NOT look overly confident)
                    rep_scores[rep_name]["wild_ood_bg_rate_n"] += 1
                    if pred_cls == "Background___unrecognized" or conf < 0.65:
                        rep_scores[rep_name]["wild_non_plant_rejected"] += 1

            if v2_model is not None:
                pil_rgb = Image.fromarray(cv2.cvtColor(rep_bgr, cv2.COLOR_BGR2RGB))
                t2 = _EVAL_TF(pil_rgb).unsqueeze(0)
                with torch.no_grad():
                    sl, dl, _ = v2_model(t2)
                    sp_p = torch.softmax(sl / max(0.1, v2_sp_temp), dim=1).numpy()[0]
                    di_p = torch.softmax(dl / max(0.1, v2_dis_temp), dim=1).numpy()[0]
                top3_sp = {v2_sp_names[i] for i in np.argsort(-sp_p)[:3]}
                rep_scores[rep_name]["v2_sp_n"] += 1
                if v2_sp_names[int(np.argmax(sp_p))] == row["species"]:
                    rep_scores[rep_name]["v2_sp_top1"] += 1
                if row["species"] in top3_sp:
                    rep_scores[rep_name]["v2_sp_top3"] += 1
                dis_label = f"{row['species']} | {row['disease']}"
                if row.get("has_disease_label") and dis_label in v2_dis_names:
                    rep_scores[rep_name]["v2_dis_n"] += 1
                    if v2_dis_names[int(np.argmax(di_p))] == dis_label:
                        rep_scores[rep_name]["v2_dis_top1"] += 1

    det_summary = {}
    for k, v in det_stats.items():
        n = max(1, v["total"])
        det_summary[k] = {
            "total": v["total"],
            "leaf_detected_rate": round(v["leaf_detected"] / n, 4),
            "valid_mask_rate": round(v["valid_mask"] / n, 4),
            "mean_mask_area_ratio": round(float(np.mean(v["mask_ratios"])), 4) if v["mask_ratios"] else 0.0,
        }

    rep_summary = {}
    for rep_name, d in rep_scores.items():
        pvn = max(1, d["pv_overlap_n"])
        wn = max(1, d["wild_overlap_n"])
        on = max(1, d["wild_ood_bg_rate_n"])
        rep_summary[rep_name] = {
            "controlled_test_n": d["pv_overlap_n"],
            "controlled_v1_acc": round(d["pv_overlap_hits"] / pvn, 4),
            "controlled_mean_conf": round(float(np.mean(d["pv_conf"])), 4) if d["pv_conf"] else 0.0,
            "wild_overlapping_test_n": d["wild_overlap_n"],
            "wild_v1_acc": round(d["wild_overlap_hits"] / wn, 4),
            "wild_mean_conf": round(float(np.mean(d["wild_conf"])), 4) if d["wild_conf"] else 0.0,
            "wild_unseen_crop_n": d["wild_ood_bg_rate_n"],
            "wild_unseen_rejection_rate_lt65_or_bg": round(d["wild_non_plant_rejected"] / on, 4),
            "v2_species_top1_acc": round(d["v2_sp_top1"] / max(1, d["v2_sp_n"]), 4) if d["v2_sp_n"] else None,
            "v2_species_top3_acc": round(d["v2_sp_top3"] / max(1, d["v2_sp_n"]), 4) if d["v2_sp_n"] else None,
            "v2_disease_uncond_top1_acc": round(d["v2_dis_top1"] / max(1, d["v2_dis_n"]), 4) if d["v2_dis_n"] else None,
        }

    result = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "elapsed_sec": round(time.time() - t0, 2),
        "evaluated_images": len(eval_rows),
        "note": "BBox/mask ground-truth IoU against PlantDoc/PlantSeg unavailable because those datasets are not present locally; classification impact across representations is measured directly on held-out test sets.",
        "phase3_leaf_detection_summary": det_summary,
        "phase4_representation_comparison_v1": rep_summary,
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    return result


def _run_self_test():
    img = np.full((256, 256, 3), 210, dtype=np.uint8)
    cv2.ellipse(img, (128, 128), (75, 45), 25, 0, 360, (35, 160, 45), -1)
    cv2.circle(img, (140, 120), 12, (40, 50, 90), -1)
    out = _make_representations(img)
    assert set(out["reps"].keys()) == {"original", "bbox_crop", "segmented_neutral", "masked_black"}
    assert out["det"]["leaf_detected"] is True
    assert out["seg"]["segmentation_status"] == "success"
    print("[PASS] benchmark_representations.py self-test passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Phase 3 & 4 CV Detection & Representation Benchmark")
    parser.add_argument("--wild-per-class", type=int, default=4)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        _run_self_test()
    else:
        res = run_benchmark(wild_per_class=args.wild_per_class)
        print(json.dumps(res, indent=2))
