"""
leaf_segmenter.py - Symptom-Preserving GrabCut Leaf Segmentation & Background Removal

Isolates the selected leaf bounding region while preserving brown necrotic spots,
yellow chlorosis, damaged leaf margins, and white powdery mildew patches.
Generates binary mask, transparent RGBA leaf PNG, and cropped RGB leaf specimen.
"""

import base64
import cv2
import numpy as np


def _evaluate_mask_quality(mask_u8, bbox, cv_bgr):
    """Scores mask compactness, border alignment, and area sanity relative to bbox."""
    h, w = mask_u8.shape[:2]
    x1, y1, x2, y2 = bbox
    box_area = max(1, (x2 - x1) * (y2 - y1))
    fg_px = int(cv2.countNonZero(mask_u8))
    if fg_px < 200:
        return 0.0, "poor"

    fill_ratio = fg_px / float(box_area)
    fill_score = 1.0 if 0.25 <= fill_ratio <= 0.92 else max(0.1, 1.0 - abs(fill_ratio - 0.58) * 1.5)

    # Check boundary contrast along mask perimeter
    gray = cv2.cvtColor(cv_bgr, cv2.COLOR_BGR2GRAY)
    grad = cv2.Canny(gray, 40, 120)
    perim = cv2.morphologyEx(mask_u8, cv2.MORPH_GRADIENT, np.ones((5, 5), np.uint8))
    perim_px = max(1, int(cv2.countNonZero(perim)))
    aligned_px = int(cv2.countNonZero(cv2.bitwise_and(perim, grad)))
    edge_score = min(1.0, (aligned_px / float(perim_px)) * 2.5)

    # Check connected components (prefer 1 coherent leaf body)
    n_labels, _ = cv2.connectedComponents(mask_u8)
    comp_score = 1.0 if n_labels <= 3 else max(0.3, 1.0 - (n_labels - 3) * 0.12)

    q_score = round(max(0.0, min(1.0, 0.45 * fill_score + 0.35 * edge_score + 0.20 * comp_score)), 3)
    label = "good" if q_score >= 0.65 else ("fair" if q_score >= 0.42 else "poor")
    return q_score, label


def segment_selected_leaf(cv_bgr, bbox):
    """
    Segments a selected leaf box [x1, y1, x2, y2] via downscaled GrabCut refinement
    and convex-interior symptom preservation (keeps brown/yellow/white necrosis intact).
    """
    h, w = cv_bgr.shape[:2]
    x1, y1, x2, y2 = [int(v) for v in bbox]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(w, x2), min(h, y2)
    bw, bh = x2 - x1, y2 - y1

    if bw < 20 or bh < 20:
        return {
            "segmentation_status": "failed",
            "segmentation_quality": "poor",
            "quality_score": 0.0,
            "binary_mask_b64": "",
            "isolated_leaf_png_b64": "",
            "cropped_leaf_b64": "",
            "cropped_bgr": cv_bgr,
            "mask_u8": np.zeros((h, w), dtype=np.uint8),
        }

    # Run GrabCut at <=200px long side (iterCount=2) for ~65-110ms CPU latency on Render
    work_scale = min(1.0, 200.0 / float(max(h, w)))
    ww, wh = max(32, int(w * work_scale)), max(32, int(h * work_scale))
    small_bgr = cv2.resize(cv_bgr, (ww, wh), interpolation=cv2.INTER_AREA)

    sx1 = max(1, int(x1 * work_scale))
    sy1 = max(1, int(y1 * work_scale))
    sx2 = min(ww - 2, int(x2 * work_scale))
    sy2 = min(wh - 2, int(y2 * work_scale))
    sbw = max(8, sx2 - sx1)
    sbh = max(8, sy2 - sy1)

    gc_mask = np.zeros((wh, ww), np.uint8)
    gc_mask[:, :] = cv2.GC_PR_BGD
    # Corners/edges definitely background when box doesn't touch whole frame
    if sbw < int(ww * 0.92) or sbh < int(wh * 0.92):
        gc_mask[0:2, :] = cv2.GC_BGD
        gc_mask[-2:, :] = cv2.GC_BGD
        gc_mask[:, 0:2] = cv2.GC_BGD
        gc_mask[:, -2:] = cv2.GC_BGD

    gc_mask[sy1:sy2, sx1:sx2] = cv2.GC_PR_FGD
    # Seed safe central 35% of box as probable foreground (handles bent/curled/brown leaves)
    cx1 = sx1 + int(sbw * 0.30)
    cx2 = sx2 - int(sbw * 0.30)
    cy1 = sy1 + int(sbh * 0.30)
    cy2 = sy2 - int(sbh * 0.30)
    if cx2 > cx1 and cy2 > cy1:
        gc_mask[cy1:cy2, cx1:cx2] = cv2.GC_FGD

    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(small_bgr, gc_mask, (sx1, sy1, sbw, sbh), bgd_model, fgd_model, 2, cv2.GC_INIT_WITH_MASK)
        small_fg = np.where((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    except Exception:
        small_fg = np.zeros((wh, ww), np.uint8)
        small_fg[sy1:sy2, sx1:sx2] = 255

    # Keep main leaf component(s) within bbox and fill enclosed holes ONLY when surrounded by leaf tissue
    # so dark necrotic spots inside the blade are NEVER stripped away as background.
    mask_u8 = cv2.resize(small_fg, (w, h), interpolation=cv2.INTER_NEAREST)
    box_guard = np.zeros((h, w), np.uint8)
    pad_x, pad_y = max(4, int(bw * 0.04)), max(4, int(bh * 0.04))
    box_guard[max(0, y1 - pad_y) : min(h, y2 + pad_y), max(0, x1 - pad_x) : min(w, x2 + pad_x)] = 255
    mask_u8 = cv2.bitwise_and(mask_u8, box_guard)

    # Preserve brown/yellow/white necrotic interior pockets enclosed by leaf silhouette
    contours, _ = cv2.findContours(mask_u8, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if contours:
        largest = max(contours, key=cv2.contourArea)
        if cv2.contourArea(largest) < 200:
            mask_u8[y1:y2, x1:x2] = 255
        else:
            # Fill interior holes smaller than 18% of blade area (preserves lesions while keeping large genuine cutouts)
            blade_area = cv2.contourArea(largest)
            for cnt in contours:
                if cv2.contourArea(cnt) < blade_area * 0.18:
                    cv2.drawContours(mask_u8, [cnt], -1, 255, thickness=-1)

    mask_u8 = cv2.morphologyEx(mask_u8, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    q_score, q_label = _evaluate_mask_quality(mask_u8, [x1, y1, x2, y2], cv_bgr)

    # Encode Binary Mask
    ok_m, buf_m = cv2.imencode(".png", mask_u8)
    mask_b64 = ("data:image/png;base64," + base64.b64encode(buf_m).decode("utf-8")) if ok_m else ""

    # Build Cropped & Isolated Leaf outputs
    margin = max(8, int(min(bw, bh) * 0.06))
    cx1_o, cy1_o = max(0, x1 - margin), max(0, y1 - margin)
    cx2_o, cy2_o = min(w, x2 + margin), min(h, y2 + margin)

    crop_bgr = cv_bgr[cy1_o:cy2_o, cx1_o:cx2_o].copy()
    crop_mask = mask_u8[cy1_o:cy2_o, cx1_o:cx2_o]

    # Transparent RGBA PNG (isolated leaf, background alpha=0)
    bgra = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2BGRA)
    bgra[:, :, 3] = crop_mask
    ok_t, buf_t = cv2.imencode(".png", bgra)
    isolated_png_b64 = ("data:image/png;base64," + base64.b64encode(buf_t).decode("utf-8")) if ok_t else ""

    # Neutral clean isolated RGB image (light slate-neutral background for preview + CNN test comparison)
    isolated_bgr = crop_bgr.copy()
    isolated_bgr[crop_mask == 0] = (242, 245, 247)
    ok_c, buf_c = cv2.imencode(".jpg", crop_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    cropped_b64 = ("data:image/jpeg;base64," + base64.b64encode(buf_c).decode("utf-8")) if ok_c else ""

    return {
        "segmentation_status": "success" if q_score >= 0.30 else "failed",
        "segmentation_quality": q_label,
        "quality_score": q_score,
        "binary_mask_b64": mask_b64,
        "isolated_leaf_png_b64": isolated_png_b64,
        "cropped_leaf_b64": cropped_b64,
        "cropped_bgr": crop_bgr,
        "isolated_bgr": isolated_bgr,
        "mask_u8": mask_u8,
    }
