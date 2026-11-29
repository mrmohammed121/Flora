"""
image_preprocessing.py
FloraScan AI - Robust Image Preprocessing, Leaf Validation & Lesion Metrics Engine.

Provides:
- Independent image byte decoding & validation (OpenCV C++ with PIL fallback)
- True RGB color formatting and exact ImageNet normalization (Mean: [0.485, 0.456, 0.406], Std: [0.229, 0.224, 0.225])
- Strict tensor dimension generation (1, 3, 224, 224) with float32 precision
- Botanical foliar leaf presence detection (detects non-leaf objects, screens, solid colors)
- Accurate foliar lesion & necrosis segmentation (no false 40%+ lesion rates on healthy foliage)
- Clean, explainable diagnostic contour overlays
"""

import io
import time
import base64
import cv2
import numpy as np
import torch
from torchvision import transforms
from PIL import Image

# ImageNet normalization standard (identical to model training)
IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]

# Maximum dimension for foliar pathology analysis
MAX_ANALYSIS_DIM = 512

def evaluate_image_quality(cv_bgr):
    """
    Evaluates image quality based on resolution, blurriness, exposure, and color content.
    Returns:
        dict: {
            "score": float (0.0 to 1.0),
            "status": "good" | "fair" | "poor",
            "is_valid": bool,
            "issues": list[str],
            "laplacian_variance": float,
            "mean_brightness": float
        }
    """
    issues = []
    h, w = cv_bgr.shape[:2]

    # 1. Resolution Check
    if w < 100 or h < 100:
        issues.append("Image resolution is too low for microscopic lesion inspection")

    # 2. Blurriness Detection (Laplacian Variance)
    gray = cv2.cvtColor(cv_bgr, cv2.COLOR_BGR2GRAY)
    laplacian_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())

    blur_penalty = 0.0
    if laplacian_var < 30.0:
        issues.append("Image is significantly blurred or out of focus")
        blur_penalty = 0.45
    elif laplacian_var < 60.0:
        issues.append("Slight foliar motion blur detected")
        blur_penalty = 0.15

    # 3. Brightness & Exposure Check on Foreground
    mean_brightness = float(np.mean(gray))
    hsv = cv2.cvtColor(cv_bgr, cv2.COLOR_BGR2HSV)
    sat = hsv[:, :, 1]

    fg_mask = (gray < 245) & (gray > 15)
    has_foreground = np.sum(fg_mask) > (0.015 * w * h)

    if has_foreground:
        effective_brightness = float(np.mean(gray[fg_mask]))
        effective_sat = float(np.mean(sat[fg_mask]))
        max_sat = float(np.max(sat[fg_mask]))
    else:
        effective_brightness = mean_brightness
        effective_sat = float(np.mean(sat))
        max_sat = float(np.max(sat))

    exposure_penalty = 0.0
    if effective_brightness < 25.0:
        issues.append("Image is severely underexposed (too dark)")
        exposure_penalty = 0.40
    elif effective_brightness > 242.0:
        issues.append("Image is severely overexposed with washed-out highlights")
        exposure_penalty = 0.35
    elif effective_brightness < 45.0 or effective_brightness > 225.0:
        issues.append("Suboptimal lighting conditions (deep shadows or harsh glare)")
        exposure_penalty = 0.15

    # 4. Color Spectrum Check
    color_penalty = 0.0
    if effective_sat < 12.0 and max_sat < 30.0:
        issues.append("Image lacks organic pigment saturation (appears black-and-white or document screenshot)")
        color_penalty = 0.45
    elif effective_sat < 20.0 and max_sat < 45.0:
        issues.append("Foliar color saturation is weak")
        color_penalty = 0.10

    # Composite Quality Score
    raw_score = 1.0 - (blur_penalty + exposure_penalty + color_penalty)
    if w >= 224 and h >= 224:
        raw_score += 0.05
    if laplacian_var > 120.0:
        raw_score += 0.05

    score = round(max(0.1, min(1.0, raw_score)), 2)

    if score >= 0.70 and len(issues) == 0:
        status = "good"
        is_valid = True
    elif score >= 0.45:
        status = "fair"
        is_valid = True
    else:
        status = "poor"
        is_valid = False

    return {
        "score": score,
        "status": status,
        "is_valid": is_valid,
        "laplacian_variance": round(laplacian_var, 1),
        "mean_brightness": round(mean_brightness, 1),
        "issues": issues
    }


def detect_leaf_presence(cv_bgr):
    """
    Determines whether the uploaded image contains plant leaf foliage.
    Detects non-leaf objects (cars, rooms, text documents, solid colors, pets, sky).
    Returns:
        dict: {
            "is_leaf": bool,
            "foliar_coverage_pct": float,
            "confidence": float,
            "reason": str
        }
    """
    h, w = cv_bgr.shape[:2]
    total_pixels = h * w

    hsv = cv2.cvtColor(cv_bgr, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(cv_bgr, cv2.COLOR_BGR2GRAY)

    # Foliar pigments: Chlorophyll green, carotenoid yellow, or necrotic brown
    # Green/Yellow-Green: H in [25, 95], S in [25, 255], V in [25, 255]
    green_mask = cv2.inRange(hsv, np.array([25, 25, 25]), np.array([95, 255, 255]))
    # Yellow chlorosis / golden necrosis: H in [14, 25], S in [35, 255], V in [30, 245]
    yellow_mask = cv2.inRange(hsv, np.array([14, 35, 30]), np.array([25, 255, 245]))
    # Organic brown necrosis: H in [5, 14], S in [30, 220], V in [25, 160]
    brown_mask = cv2.inRange(hsv, np.array([5, 30, 25]), np.array([14, 220, 160]))

    foliar_mask = cv2.bitwise_or(green_mask, cv2.bitwise_or(yellow_mask, brown_mask))

    # Exclude uniform white sheet or black background borders
    non_extreme = (gray < 245) & (gray > 15)
    foliar_mask = cv2.bitwise_and(foliar_mask, foliar_mask, mask=non_extreme.astype(np.uint8))

    foliar_pixels = int(cv2.countNonZero(foliar_mask))
    foliar_coverage_pct = round((foliar_pixels / total_pixels) * 100.0, 2)

    # Check for connected component resembling a leaf lamina
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    clean_mask = cv2.morphologyEx(foliar_mask, cv2.MORPH_OPEN, kernel)
    contours, _ = cv2.findContours(clean_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    max_contour_area = 0
    if contours:
        max_contour_area = max(cv2.contourArea(c) for c in contours)

    max_contour_ratio = max_contour_area / total_pixels

    # Decision rule: Must have at least 4% organic plant pigment and a coherent foliar contour
    if foliar_coverage_pct < 4.0 or max_contour_ratio < 0.02:
        return {
            "is_leaf": False,
            "foliar_coverage_pct": foliar_coverage_pct,
            "confidence": 0.90,
            "reason": "Image lacks recognizable botanical leaf pigmentation or foliar contours."
        }

    return {
        "is_leaf": True,
        "foliar_coverage_pct": foliar_coverage_pct,
        "confidence": min(1.0, round(foliar_coverage_pct / 50.0, 2)),
        "reason": "Plant leaf structure and foliar coloration detected."
    }


def calculate_lesion_metrics(cv_bgr, is_healthy=False):
    """
    OpenCV HSV foliar analysis with adaptive thresholding.
    Accurately isolates necrotic lesions and chlorosis on diseased foliage.
    Avoids misclassifying healthy veins, petioles, or pale highlights as lesions.
    """
    h, w = cv_bgr.shape[:2]

    # If already confirmed healthy, return zero lesions cleanly
    if is_healthy:
        # Build clean green contour overlay
        overlay = cv_bgr.copy()
        gray = cv2.cvtColor(cv_bgr, cv2.COLOR_BGR2GRAY)
        hsv = cv2.cvtColor(cv_bgr, cv2.COLOR_BGR2HSV)
        leaf_mask = cv2.inRange(hsv, np.array([20, 25, 20]), np.array([105, 255, 255]))
        contours, _ = cv2.findContours(leaf_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        sig = [c for c in contours if cv2.contourArea(c) > 300]
        if sig:
            cv2.drawContours(overlay, sig, -1, (34, 197, 94), 2)

        success, buffer = cv2.imencode('.jpg', overlay, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        overlay_b64 = "data:image/jpeg;base64," + base64.b64encode(buffer).decode('utf-8') if success else ""

        return {
            "affected_area_pct": 0.0,
            "severity": "None",
            "healthy_leaf_detected": True,
            "contour_overlay": overlay_b64,
            "morphology": {
                "pattern": "none",
                "pattern_display": "Healthy / No Visible Lesions",
                "diagnostic_note": "Foliage exhibits uniform chlorophyll pigmentation without necrotic lesions."
            }
        }

    # 1. CLAHE illumination normalization on LAB L-channel
    lab = cv2.cvtColor(cv_bgr, cv2.COLOR_BGR2LAB)
    l, a, b_chan = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    cl = clahe.apply(l)
    normalized_bgr = cv2.cvtColor(cv2.merge((cl, a, b_chan)), cv2.COLOR_LAB2BGR)
    hsv = cv2.cvtColor(normalized_bgr, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(normalized_bgr, cv2.COLOR_BGR2GRAY)

    # 2. Extract Full Leaf Boundary (Lamina)
    fg_candidate = (gray < 242) & (gray > 18)
    foliar_broad = cv2.inRange(hsv, np.array([12, 15, 18]), np.array([110, 255, 255]))
    combined_leaf = cv2.bitwise_and(foliar_broad, foliar_broad, mask=fg_candidate.astype(np.uint8))

    kernel_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    leaf_mask_closed = cv2.morphologyEx(combined_leaf, cv2.MORPH_CLOSE, kernel_close)
    leaf_contours, _ = cv2.findContours(leaf_mask_closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    leaf_roi_mask = np.zeros(cv_bgr.shape[:2], dtype=np.uint8)
    sig_leaf = [c for c in leaf_contours if cv2.contourArea(c) > 350]
    if sig_leaf:
        cv2.drawContours(leaf_roi_mask, sig_leaf, -1, 255, thickness=-1)
    else:
        leaf_roi_mask = np.ones(cv_bgr.shape[:2], dtype=np.uint8) * 255

    leaf_pixels = int(cv2.countNonZero(leaf_roi_mask))

    # 3. Detect Pathological Lesions & Necrosis inside Leaf ROI
    # Dark brown / black necrosis: H in [0, 22] or [160, 180], S in [25, 255], V in [15, 135]
    dark_necrosis1 = cv2.inRange(hsv, np.array([0, 25, 15]), np.array([22, 255, 135]))
    dark_necrosis2 = cv2.inRange(hsv, np.array([160, 25, 15]), np.array([180, 255, 135]))
    dark_gray_rot = (gray < 68) & (leaf_roi_mask > 0)

    # Concentric chlorotic halos / bacterial water-soaked yellowing: H in [18, 30], S in [75, 255], V in [70, 230]
    yellow_chlorosis = cv2.inRange(hsv, np.array([18, 75, 70]), np.array([30, 255, 230]))

    lesion_mask = cv2.bitwise_or(dark_necrosis1, dark_necrosis2)
    lesion_mask = cv2.bitwise_or(lesion_mask, yellow_chlorosis)
    lesion_mask = cv2.bitwise_or(lesion_mask, dark_gray_rot.astype(np.uint8) * 255)
    lesion_mask = cv2.bitwise_and(lesion_mask, leaf_roi_mask)

    # Filter minute noise specks
    kernel_small = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    lesion_mask = cv2.morphologyEx(lesion_mask, cv2.MORPH_OPEN, kernel_small)
    lesion_pixels = int(cv2.countNonZero(lesion_mask))

    if leaf_pixels > 400:
        raw_pct = (lesion_pixels / leaf_pixels) * 100.0
    else:
        raw_pct = 0.0

    # Clean filtering: below 1.5% is considered trace natural foliar variation
    if raw_pct < 1.5:
        affected_area = 0.0
        severity = "None"
    elif raw_pct < 12.0:
        affected_area = round(raw_pct, 2)
        severity = "Mild"
    elif raw_pct < 28.0:
        affected_area = round(raw_pct, 2)
        severity = "Moderate"
    else:
        affected_area = round(raw_pct, 2)
        severity = "Critical"

    # 4. Generate Explainable Diagnostic Contour Overlay
    overlay = cv_bgr.copy()
    if sig_leaf:
        cv2.drawContours(overlay, sig_leaf, -1, (34, 197, 94), 2)

    lesion_contours, _ = cv2.findContours(lesion_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    sig_lesions = [c for c in lesion_contours if cv2.contourArea(c) > 20]
    if sig_lesions and affected_area > 0:
        cv2.drawContours(overlay, sig_lesions, -1, (0, 0, 235), 2)
        red_wash = overlay.copy()
        cv2.drawContours(red_wash, sig_lesions, -1, (0, 0, 235), thickness=-1)
        cv2.addWeighted(red_wash, 0.28, overlay, 0.72, 0, overlay)

    success, buffer = cv2.imencode('.jpg', overlay, [int(cv2.IMWRITE_JPEG_QUALITY), 78])
    overlay_b64 = "data:image/jpeg;base64," + base64.b64encode(buffer).decode('utf-8') if success else ""

    morphology = analyze_lesion_morphology(cv_bgr, lesion_mask)

    return {
        "affected_area_pct": affected_area,
        "severity": severity,
        "healthy_leaf_detected": leaf_pixels > 400,
        "morphology": morphology,
        "contour_overlay": overlay_b64,
        "leaf_pixels": leaf_pixels,
        "lesion_pixels": lesion_pixels
    }


def analyze_lesion_morphology(cv_bgr, disease_mask):
    """
    Evaluates fine-grained morphological lesion pattern distinctions:
    - Concentric target rings (Alternaria solani / Early Blight)
    - Feathery / fringed margins (Diplocarpon rosae / Rose Black Spot)
    - Angular, vein-restricted spots (Xanthomonas spp. / Bacterial Spot)
    - Diffuse water-soaked rot (Phytophthora infestans / Late Blight)
    """
    contours, _ = cv2.findContours(disease_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours or len(contours) == 0:
        return {
            "pattern": "none",
            "pattern_display": "Uniform / No Visible Necrosis",
            "margin_roughness": 1.0,
            "circularity": 1.0,
            "concentric_score": 0.0,
            "diagnostic_note": "Foliage exhibits uniform surface texture without necrotic lesion margins."
        }

    sig_contours = [c for c in contours if cv2.contourArea(c) > 50]
    if not sig_contours:
        return {
            "pattern": "speckled",
            "pattern_display": "Minute Foliar Stippling",
            "margin_roughness": 1.1,
            "circularity": 0.8,
            "concentric_score": 0.0,
            "diagnostic_note": "Scattered micro-lesions without distinct margin differentiation."
        }

    dominant = max(sig_contours, key=cv2.contourArea)
    area = float(cv2.contourArea(dominant))
    perimeter = float(cv2.arcLength(dominant, True))

    hull = cv2.convexHull(dominant)
    hull_area = float(cv2.contourArea(hull))
    hull_perimeter = float(cv2.arcLength(hull, True))

    margin_roughness = round(perimeter / max(1.0, hull_perimeter), 2)
    circularity = round(float((4.0 * np.pi * area) / max(1.0, perimeter ** 2)), 2)
    solidity = round(float(area / max(1.0, hull_area)), 2)

    concentric_score = 0.0
    x, y, w, h = cv2.boundingRect(dominant)
    if w > 20 and h > 20:
        crop_gray = cv2.cvtColor(cv_bgr[y:y+h, x:x+w], cv2.COLOR_BGR2GRAY)
        lap_lesion = cv2.Laplacian(crop_gray, cv2.CV_64F)
        radial_var = float(np.var(lap_lesion))
        if radial_var > 380.0 and circularity > 0.40:
            concentric_score = min(1.0, round(radial_var / 1200.0, 2))

    if margin_roughness >= 1.35 and circularity < 0.65:
        pattern = "feathery_fringed"
        pattern_display = "Feathery / Fringed Margins"
        diagnostic_note = "Diagnostic for Diplocarpon rosae (Rose Black Spot). Fringed margins rule out smooth circular bullseye rings."
    elif concentric_score >= 0.35 or (circularity >= 0.48 and concentric_score > 0.18):
        pattern = "concentric_rings"
        pattern_display = "Concentric 'Bullseye' Rings"
        diagnostic_note = "Diagnostic for Alternaria solani (Early Blight). Alternating concentric necrotic rings distinguish this from feathery margins."
    elif solidity < 0.72 and len(dominant) >= 5:
        pattern = "angular_vein_restricted"
        pattern_display = "Angular Vein-Restricted Spotting"
        diagnostic_note = "Diagnostic for Xanthomonas spp. (Bacterial Spot). Lesion edges are sharply bounded by leaf veins."
    elif area > 1400 and margin_roughness < 1.25:
        pattern = "diffuse_rot"
        pattern_display = "Diffuse Water-Soaked Necrosis"
        diagnostic_note = "Rapidly spreading water-soaked margin typical of Phytophthora infestans (Late Blight)."
    else:
        pattern = "circular_necrotic"
        pattern_display = "Discrete Circular Necrosis"
        diagnostic_note = "Localized foliar necrotic spot."

    return {
        "pattern": pattern,
        "pattern_display": pattern_display,
        "margin_roughness": margin_roughness,
        "circularity": circularity,
        "solidity": solidity,
        "concentric_score": concentric_score,
        "diagnostic_note": diagnostic_note
    }


def preprocess_image_bytes(image_bytes):
    """
    Decodes uploaded image bytes independently, converts to true RGB,
    resizes to model dimensions (224x224), applies ImageNet normalization,
    and returns a clean float32 PyTorch tensor (1, 3, 224, 224).
    """
    t_start = time.perf_counter()
    if not image_bytes or len(image_bytes) == 0:
        raise ValueError("Uploaded image payload is empty")

    # Fast direct C++ byte buffer decoding via cv2.imdecode
    nparr = np.frombuffer(image_bytes, np.uint8)
    cv_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

    # Fallback to PIL if cv2 decode fails
    if cv_bgr is None:
        try:
            pil_temp = Image.open(io.BytesIO(image_bytes)).convert("RGB")
            cv_rgb = np.array(pil_temp)
            cv_bgr = cv2.cvtColor(cv_rgb, cv2.COLOR_RGB2BGR)
        except Exception as e:
            raise ValueError(f"Corrupted or invalid image format: {e}")

    orig_h, orig_w = cv_bgr.shape[:2]

    # Normalize working resolution for low-latency pathology (max 512px)
    if max(orig_h, orig_w) > MAX_ANALYSIS_DIM:
        scale = MAX_ANALYSIS_DIM / float(max(orig_h, orig_w))
        target_w = max(1, int(orig_w * scale))
        target_h = max(1, int(orig_h * scale))
        working_bgr = cv2.resize(cv_bgr, (target_w, target_h), interpolation=cv2.INTER_AREA)
    else:
        working_bgr = cv_bgr.copy()

    t_decode = time.perf_counter()

    # 1. Image Quality Assessment
    quality = evaluate_image_quality(working_bgr)
    t_quality = time.perf_counter()

    # 2. Leaf Presence Detection
    leaf_check = detect_leaf_presence(working_bgr)

    # 3. Model Input Tensor Generation (224x224, RGB, ImageNet Normalized, float32)
    tensor_img = cv2.resize(working_bgr, (224, 224), interpolation=cv2.INTER_AREA)
    tensor_rgb = cv2.cvtColor(tensor_img, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    mean = np.array(IMAGENET_MEAN, dtype=np.float32)
    std = np.array(IMAGENET_STD, dtype=np.float32)
    tensor_norm = (tensor_rgb - mean) / std
    tensor = torch.from_numpy(tensor_norm.transpose(2, 0, 1)).unsqueeze(0).float()
    t_tensor = time.perf_counter()

    timing_breakdown = {
        "image_decode_and_resize_ms": round((t_decode - t_start) * 1000, 2),
        "quality_screening_ms": round((t_quality - t_decode) * 1000, 2),
        "tensor_normalization_ms": round((t_tensor - t_quality) * 1000, 2),
        "total_preprocessing_ms": round((t_tensor - t_start) * 1000, 2)
    }

    return {
        "cv_bgr": working_bgr,
        "tensor": tensor,
        "quality": quality,
        "leaf_check": leaf_check,
        "timing_breakdown": timing_breakdown
    }
