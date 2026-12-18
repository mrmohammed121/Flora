"""
leaf_detector.py - Structure-First Multi-Leaf Localization & Ranking Engine

Detects discrete leaf candidates without relying on HSV green-color thresholding as
the primary detector, supporting green, yellow, brown, red-flush, diseased, and
overlapping leaves while rejecting cluttered non-leaf backgrounds (vehicles, text, walls).
"""

import base64
import cv2
import numpy as np


def _iou(box_a, box_b) -> float:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    if inter == 0:
        return 0.0
    area_a = max(1, (ax2 - ax1) * (ay2 - ay1))
    area_b = max(1, (bx2 - bx1) * (by2 - by1))
    return inter / float(area_a + area_b - inter)


def _compute_saliency_and_edges(cv_bgr):
    """
    Combines border-contrast LAB color saliency with Scharr structural gradient edges.
    Color-agnostic: detects brown/yellow/red/purple leaves as strongly as green leaves.
    """
    h, w = cv_bgr.shape[:2]
    lab = cv2.cvtColor(cv_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)

    # Estimate outer 8% perimeter color as reference background
    border = max(4, int(min(h, w) * 0.08))
    perimeter_px = np.concatenate(
        [
            lab[:border, :, :].reshape(-1, 3),
            lab[-border:, :, :].reshape(-1, 3),
            lab[:, :border, :].reshape(-1, 3),
            lab[:, -border:, :].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_med = np.median(perimeter_px, axis=0)
    # Chromatic + lightness contrast vs perimeter (weighted toward color + midtone difference)
    diff = lab - bg_med
    saliency = np.sqrt(0.35 * diff[:, :, 0] ** 2 + diff[:, :, 1] ** 2 + diff[:, :, 2] ** 2)
    saliency_norm = cv2.normalize(saliency, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)

    gray = cv2.GaussianBlur(cv2.cvtColor(cv_bgr, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    gx = cv2.Scharr(gray, cv2.CV_32F, 1, 0)
    gy = cv2.Scharr(gray, cv2.CV_32F, 0, 1)
    grad_mag = cv2.magnitude(gx, gy)
    grad_u8 = np.clip(grad_mag / max(1.0, float(np.percentile(grad_mag, 98))) * 255.0, 0, 255).astype(np.uint8)

    return saliency_norm, grad_u8, gray


def _score_candidate(contour, bbox, area_px, img_w, img_h, gray, grad_u8):
    x, y, bw, bh = bbox
    frame_area = float(img_w * img_h)
    area_ratio = area_px / frame_area

    hull = cv2.convexHull(contour)
    hull_area = max(1.0, float(cv2.contourArea(hull)))
    solidity = area_px / hull_area

    # Measure centrality (1.0 at center, decaying smoothly near borders)
    cx, cy = x + bw * 0.5, y + bh * 0.5
    dist = np.hypot((cx - img_w * 0.5) / (img_w * 0.5), (cy - img_h * 0.5) / (img_h * 0.5))
    centrality = max(0.15, 1.0 - 0.55 * min(1.0, dist))

    # Measure interior sharpness via Laplacian variance on gray ROI
    roi = gray[y : y + bh, x : x + bw]
    sharp_var = float(cv2.Laplacian(roi, cv2.CV_64F).var()) if roi.size > 0 else 0.0
    sharpness_score = min(1.0, sharp_var / 140.0)

    # Edge continuity near bounding box perimeter (higher = coherent object boundary, lower = diffuse noise)
    roi_grad = grad_u8[y : y + bh, x : x + bw]
    edge_density = float(np.mean(roi_grad > 45)) if roi_grad.size > 0 else 0.0

    # Reject overly linear mechanical lines or tiny noise
    aspect = max(bw, bh) / max(1.0, min(bw, bh))
    if aspect > 6.5 or solidity < 0.35:
        return 0.0

    # Reject fragmented high-frequency background textures (e.g. distant forest/machinery/text)
    if edge_density > 0.65 and area_ratio < 0.12:
        return 0.0

    score = (
        0.38 * min(1.0, area_ratio / 0.45)
        + 0.25 * centrality
        + 0.22 * solidity
        + 0.15 * sharpness_score
    )
    return round(float(score), 4)


def _merge_vision_and_structural_boxes(vision_boxes, img_w, img_h, gray, grad_u8):
    """Converts normalized [ymin, xmin, ymax, xmax] 0..1000 Gemini boxes into scored pixel candidates."""
    candidates = []
    for vb in vision_boxes or []:
        box = vb.get("box_2d") if isinstance(vb, dict) else None
        if not box or len(box) != 4:
            continue
        ymin, xmin, ymax, xmax = [max(0, min(1000, int(v))) for v in box]
        x1 = int(xmin / 1000.0 * img_w)
        y1 = int(ymin / 1000.0 * img_h)
        x2 = int(xmax / 1000.0 * img_w)
        y2 = int(ymax / 1000.0 * img_h)
        bw, bh = x2 - x1, y2 - y1
        if bw < 28 or bh < 28:
            continue
        roi = gray[y1:y2, x1:x2]
        sharp_var = float(cv2.Laplacian(roi, cv2.CV_64F).var()) if roi.size > 0 else 0.0
        area_ratio = (bw * bh) / float(img_w * img_h)
        cx, cy = (x1 + x2) * 0.5, (y1 + y2) * 0.5
        dist = np.hypot((cx - img_w * 0.5) / (img_w * 0.5), (cy - img_h * 0.5) / (img_h * 0.5))
        centrality = max(0.2, 1.0 - 0.5 * min(1.0, dist))
        score = round(0.45 * min(1.0, area_ratio / 0.45) + 0.30 * centrality + 0.25 * min(1.0, sharp_var / 140.0), 4)
        candidates.append({
            "bbox": [x1, y1, x2, y2],
            "bbox_xywh": [x1, y1, bw, bh],
            "area_pct": round(area_ratio * 100.0, 2),
            "sharpness": round(sharp_var, 1),
            "score": score,
            "source": "vision_localization",
            "label": str(vb.get("label") or "leaf"),
        })
    return candidates


def detect_leaves(cv_bgr, vision_boxes=None, selected_leaf_id=None, leaf_hint_is_plant=True):
    """
    Detects and ranks discrete leaf candidates using border-contrast LAB saliency +
    structural Scharr contours, fused cleanly with optional Vision 2D localization boxes.

    Never relies on green-only HSV thresholding.
    """
    if not leaf_hint_is_plant and not vision_boxes:
        ok, buf = cv2.imencode(".jpg", cv_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
        overlay_b64 = ("data:image/jpeg;base64," + base64.b64encode(buf).decode("utf-8")) if ok else ""
        return {
            "leaf_detected": False,
            "leaf_count": 0,
            "selected_leaf_id": None,
            "selected_candidate": None,
            "candidates": [],
            "detection_overlay": overlay_b64,
        }

    h, w = cv_bgr.shape[:2]
    frame_area = float(h * w)
    saliency_u8, grad_u8, gray = _compute_saliency_and_edges(cv_bgr)

    # Combine Otsu saliency + closed Scharr edges without hardcoding plant hue
    _, sal_bin = cv2.threshold(saliency_u8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    edges = cv2.Canny(gray, 40, 120)
    closed_edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    combined = cv2.bitwise_or(sal_bin, closed_edges)
    combined = cv2.morphologyEx(combined, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    combined = cv2.morphologyEx(combined, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))

    contours, _ = cv2.findContours(combined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    structural_cands = []
    for c in contours:
        area = float(cv2.contourArea(c))
        ratio = area / frame_area
        if ratio < 0.035 or ratio > 0.996:
            continue
        x, y, bw, bh = cv2.boundingRect(c)
        if bw < 28 or bh < 28:
            continue
        # Close-up full-frame leaf: inset 3% so downstream GrabCut keeps perimeter background seeds
        if ratio > 0.94:
            ix = max(4, int(w * 0.03))
            iy = max(4, int(h * 0.03))
            x = max(x, ix)
            y = max(y, iy)
            bw = max(28, min(bw, w - 2 * ix))
            bh = max(28, min(bh, h - 2 * iy))
        score = _score_candidate(c, (x, y, bw, bh), area, w, h, gray, grad_u8)
        if score <= 0.16:
            continue
        roi = gray[y : y + bh, x : x + bw]
        structural_cands.append({
            "bbox": [x, y, x + bw, y + bh],
            "bbox_xywh": [x, y, bw, bh],
            "area_pct": round((bw * bh) / frame_area * 100.0, 2),
            "sharpness": round(float(cv2.Laplacian(roi, cv2.CV_64F).var()), 1),
            "score": score,
            "source": "structural_saliency",
            "label": "leaf_candidate",
        })

    vision_cands = _merge_vision_and_structural_boxes(vision_boxes, w, h, gray, grad_u8)

    # Prefer Vision-localized leaf boxes when present, deduplicating overlapping structural proposals via NMS
    merged = list(vision_cands)
    for sc in structural_cands:
        if all(_iou(sc["bbox"], vc["bbox"]) < 0.45 for vc in merged):
            merged.append(sc)

    # Non-maximum suppression keeping up to top 5 distinct leaf candidates
    merged.sort(key=lambda item: item["score"], reverse=True)
    final_cands = []
    for cand in merged:
        if all(_iou(cand["bbox"], kept["bbox"]) < 0.50 for kept in final_cands):
            final_cands.append(cand)
        if len(final_cands) >= 5:
            break

    # If image is explicitly non-plant and Vision detected 0 leaves, suppress false structural boxes
    if not leaf_hint_is_plant and len(vision_cands) == 0:
        final_cands = []

    for idx, cand in enumerate(final_cands, 1):
        cand["leaf_id"] = idx
        x1, y1, x2, y2 = cand["bbox"]
        cand["bbox_norm"] = [
            round(y1 / h, 4),
            round(x1 / w, 4),
            round(y2 / h, 4),
            round(x2 / w, 4),
        ]

    leaf_detected = len(final_cands) > 0
    selected = None
    if leaf_detected:
        if selected_leaf_id is not None:
            selected = next((c for c in final_cands if c["leaf_id"] == int(selected_leaf_id)), final_cands[0])
        else:
            selected = final_cands[0]

    # Render clean Leaf Detection Overlay
    overlay = cv_bgr.copy()
    for cand in final_cands:
        x1, y1, x2, y2 = cand["bbox"]
        is_sel = selected is not None and cand["leaf_id"] == selected["leaf_id"]
        color = (34, 197, 94) if is_sel else (245, 158, 11)
        thick = 3 if is_sel else 2
        cv2.rectangle(overlay, (x1, y1), (x2, y2), color, thick)
        tag = f"Leaf #{cand['leaf_id']} {'[Selected]' if is_sel else ''}".strip()
        cv2.rectangle(overlay, (x1, max(0, y1 - 22)), (min(w, x1 + 150), y1), color, -1)
        cv2.putText(overlay, tag, (x1 + 4, max(15, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (15, 23, 42), 1, cv2.LINE_AA)

    ok, buf = cv2.imencode(".jpg", overlay, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
    overlay_b64 = ("data:image/jpeg;base64," + base64.b64encode(buf).decode("utf-8")) if ok else ""

    return {
        "leaf_detected": leaf_detected,
        "detection_status": "detected" if leaf_detected else "not_detected",
        "detection_confidence": round(float(selected["score"]), 4) if selected else 0.0,
        "leaf_count": len(final_cands),
        "selected_leaf_id": selected["leaf_id"] if selected else None,
        "selected_candidate": selected,
        "candidates": final_cands,
        "detection_overlay": overlay_b64,
    }
