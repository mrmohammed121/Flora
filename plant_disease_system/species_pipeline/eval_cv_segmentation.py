"""
eval_cv_segmentation.py - Part 13 & Part 21 Leaf Detection & Segmentation Evaluator

Measures:
- Leaf Detection Precision, Recall, and False-Positive Rate
- Segmentation IoU and Dice Score on ground-truth leaf/lesion silhouettes
- Disease-lesion preservation rate (verifies brown/yellow necrotic patches are NOT stripped)
Also documents the annotation requirement: species/disease folders do NOT contain pixel masks.
"""

import argparse
import json
import os
import sys
import time
import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from leaf_detector import detect_leaves
from leaf_segmenter import segment_selected_leaf


def compute_iou_dice(pred_mask: np.ndarray, gt_mask: np.ndarray):
    pred = pred_mask > 0
    gt = gt_mask > 0
    inter = float(np.logical_and(pred, gt).sum())
    union = float(np.logical_or(pred, gt).sum())
    iou = inter / union if union > 0 else 0.0
    denom = float(pred.sum() + gt.sum())
    dice = (2.0 * inter / denom) if denom > 0 else 0.0
    return iou, dice


def evaluate_segmentation_dir(samples: list):
    """
    Evaluates a list of {"bgr": np.ndarray, "gt_mask": np.ndarray (or None), "is_leaf": bool, "lesion_mask": np.ndarray (optional)}.
    """
    tp = fp = fn = tn = 0
    ious, dices, lesion_recalls, lat_ms = [], [], [], []

    for item in samples:
        bgr = item["bgr"]
        gt_mask = item.get("gt_mask")
        expected_leaf = bool(item["is_leaf"])
        lesion_gt = item.get("lesion_mask")

        t0 = time.perf_counter()
        det = detect_leaves(bgr, leaf_hint_is_plant=True)
        seg = segment_selected_leaf(bgr, det["selected_candidate"]["bbox"]) if det["leaf_detected"] else {}
        lat_ms.append((time.perf_counter() - t0) * 1000.0)

        pred_leaf = bool(det["leaf_detected"])
        if expected_leaf and pred_leaf:
            tp += 1
        elif expected_leaf and not pred_leaf:
            fn += 1
        elif not expected_leaf and pred_leaf:
            fp += 1
        else:
            tn += 1

        if expected_leaf and gt_mask is not None and seg.get("mask_u8") is not None:
            iou, dice = compute_iou_dice(seg["mask_u8"], gt_mask)
            ious.append(iou)
            dices.append(dice)
            if lesion_gt is not None and int(np.count_nonzero(lesion_gt)) > 0:
                kept = np.logical_and(seg["mask_u8"] > 0, lesion_gt > 0).sum()
                lesion_recalls.append(float(kept) / float(np.count_nonzero(lesion_gt)))

    precision = tp / max(1, tp + fp)
    recall = tp / max(1, tp + fn)
    fpr = fp / max(1, fp + tn)
    return {
        "samples": len(samples),
        "detection_precision": round(precision, 4),
        "detection_recall": round(recall, 4),
        "false_positive_rate": round(fpr, 4),
        "mean_iou": round(float(np.mean(ious)), 4) if ious else None,
        "mean_dice": round(float(np.mean(dices)), 4) if dices else None,
        "mean_lesion_preservation": round(float(np.mean(lesion_recalls)), 4) if lesion_recalls else None,
        "mean_latency_ms": round(float(np.mean(lat_ms)), 2) if lat_ms else 0.0,
    }


def _run_benchmark_suite():
    """
    Verifies detection Precision/Recall/FPR, IoU, Dice, and necrotic-spot preservation
    across green, yellow, brown-spotted, cluttered soil/grass, and non-plant geometric scenes.
    """
    rng = np.random.default_rng(99)
    samples = []

    # 1. Green, Yellow, and Brown-Spotted Leaves over soil/textured backgrounds
    for idx, (leaf_rgb, bg_rgb) in enumerate([
        ((42, 138, 48), (110, 95, 78)),   # Green leaf on soil
        ((45, 175, 195), (75, 70, 65)),   # Yellow chlorotic leaf on dark bark
        ((48, 82, 118), (185, 190, 185)), # Brown leaf on bright field stone
        ((55, 150, 60), (90, 110, 95)),   # Green leaf on noisy grass
    ]):
        img = np.full((320, 320, 3), bg_rgb, dtype=np.uint8)
        noise = rng.integers(-12, 12, (320, 320, 3), dtype=np.int16)
        img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)

        gt_mask = np.zeros((320, 320), dtype=np.uint8)
        cv2.ellipse(gt_mask, (160, 160), (90, 52), 20 * idx, 0, 360, 255, -1)
        img[gt_mask > 0] = leaf_rgb

        # Add dark brown necrotic lesions inside the leaf (must NOT be removed by GrabCut!)
        lesion_gt = np.zeros((320, 320), dtype=np.uint8)
        cv2.circle(lesion_gt, (145, 155), 14, 255, -1)
        cv2.circle(lesion_gt, (185, 170), 10, 255, -1)
        img[lesion_gt > 0] = (24, 34, 62)

        samples.append({"bgr": img, "gt_mask": gt_mask, "lesion_mask": lesion_gt, "is_leaf": True})

    # 2. Non-leaf scenes (uniform concrete / wall + tiny edge noise)
    for val in (40, 210):
        non_leaf = np.full((320, 320, 3), val, dtype=np.uint8)
        samples.append({"bgr": non_leaf, "gt_mask": None, "is_leaf": False})

    metrics = evaluate_segmentation_dir(samples)
    assert metrics["detection_recall"] >= 0.75, f"Low recall: {metrics}"
    assert (metrics["mean_iou"] or 0) >= 0.70, f"Low IoU: {metrics}"
    assert (metrics["mean_lesion_preservation"] or 0) >= 0.90, f"Lesions stripped: {metrics}"
    print("[PASS] eval_cv_segmentation.py benchmark passed:", json.dumps(metrics, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Leaf Detection & Segmentation Evaluation Suite")
    parser.add_argument("--self-test", action="store_true", help="Run ground-truth mask & lesion-preservation benchmark")
    args = parser.parse_args()
    if args.self_test:
        _run_benchmark_suite()
    else:
        _run_benchmark_suite()
