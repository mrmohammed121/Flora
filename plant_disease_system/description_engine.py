"""
description_engine.py - Evidence-Based Disease Description & Quality Validation Engine

Builds the structured Section 6 JSON blocks (`plant_identification`, `image_observations`,
`symptom_analysis`, `disease_analysis`, `final_description`), image-specific A-F diagnostic
reports from actual OpenCV + model + Vision evidence, and validates output consistency before
returning any response to the user.
"""

import argparse
import cv2
import numpy as np


def analyze_leaf_visual_appearance(cv_bgr: np.ndarray, leaf_mask_u8: np.ndarray = None, lesion_metrics: dict = None) -> dict:
    """
    Extracts verifiable OpenCV foliar color, shape, and visible surface traits directly
    from the uploaded image (even when Gemini Vision is unavailable).
    """
    if cv_bgr is None or cv_bgr.size == 0:
        return {"leaf_color": None, "leaf_shape": None, "visible_features": [], "cv_symptom_flags": []}

    h, w = cv_bgr.shape[:2]
    if leaf_mask_u8 is not None and int(cv2.countNonZero(leaf_mask_u8)) > 250:
        roi_mask = leaf_mask_u8 if leaf_mask_u8.shape[:2] == (h, w) else cv2.resize(leaf_mask_u8, (w, h), interpolation=cv2.INTER_NEAREST)
    else:
        # Broad foreground non-extreme region for color inspection
        gray = cv2.cvtColor(cv_bgr, cv2.COLOR_BGR2GRAY)
        roi_mask = ((gray > 18) & (gray < 245)).astype(np.uint8) * 255

    roi_bool = roi_mask > 0
    roi_px = int(np.sum(roi_bool))
    if roi_px < 100:
        return {"leaf_color": None, "leaf_shape": None, "visible_features": [], "cv_symptom_flags": []}

    hsv = cv2.cvtColor(cv_bgr, cv2.COLOR_BGR2HSV)
    h_vals = hsv[:, :, 0][roi_bool]
    s_vals = hsv[:, :, 1][roi_bool]
    v_vals = hsv[:, :, 2][roi_bool]

    med_h = float(np.median(h_vals))
    med_s = float(np.median(s_vals))
    med_v = float(np.median(v_vals))

    # Empirical foliar color description from actual HSV medians & patch ratios
    yellow_pct = float(np.mean((h_vals >= 15) & (h_vals <= 30) & (s_vals >= 60) & (v_vals >= 65))) * 100.0
    green_pct = float(np.mean((h_vals > 30) & (h_vals <= 92) & (s_vals >= 28))) * 100.0
    brown_pct = float(np.mean((h_vals >= 4) & (h_vals < 15) & (s_vals >= 30) & (v_vals <= 165))) * 100.0
    white_powder_pct = float(np.mean((s_vals <= 42) & (v_vals >= 155) & (v_vals <= 238))) * 100.0

    if med_s < 28 and med_v > 145:
        leaf_color = "pale / bleached surface"
    elif yellow_pct > 45.0 and green_pct < 35.0:
        leaf_color = "yellow / chlorotic foliage"
    elif brown_pct > 30.0 and green_pct < 40.0:
        leaf_color = "brown / dry necrotic tone"
    elif green_pct >= 30.0 and yellow_pct >= 18.0:
        leaf_color = "green with yellow discoloration"
    elif green_pct >= 25.0 and med_v < 95:
        leaf_color = "dark green"
    elif green_pct >= 20.0:
        leaf_color = "green"
    else:
        leaf_color = "mixed / discolored organic tone"

    # Shape estimate from main mask contour when explicit mask exists
    leaf_shape = None
    if leaf_mask_u8 is not None and int(cv2.countNonZero(roi_mask)) > 250:
        contours, _ = cv2.findContours(roi_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if contours:
            c = max(contours, key=cv2.contourArea)
            _, _, bw, bh = cv2.boundingRect(c)
            aspect = max(bw, bh) / max(1.0, float(min(bw, bh)))
            hull_area = max(1.0, float(cv2.contourArea(cv2.convexHull(c))))
            sol = float(cv2.contourArea(c)) / hull_area
            if aspect >= 2.6:
                leaf_shape = "narrow / elongated blade"
            elif sol < 0.72:
                leaf_shape = "lobed or irregular margin"
            elif aspect >= 1.5:
                leaf_shape = "elliptical / lanceolate blade"
            else:
                leaf_shape = "broad / ovate blade"

    lm = lesion_metrics or {}
    spot_cnt = int(lm.get("spot_count") or 0)
    dark_px = int(lm.get("dark_lesion_pixels") or 0)
    chl_px = int(lm.get("chlorosis_pixels") or 0)

    visible_features = []
    cv_flags = []
    visible_features.append(f"Dominant foliage tone is {leaf_color}")
    if leaf_shape:
        visible_features.append(f"Visible outline matches a {leaf_shape}")
    if spot_cnt > 0 and dark_px > 40:
        cv_flags.append(f"Discrete dark spots or lesions (~{spot_cnt} measured regions)")
        visible_features.append(f"Observed ~{spot_cnt} discrete dark brown/black spot regions across the leaf surface")
    if yellow_pct >= 12.0 or chl_px > max(120, int(roi_px * 0.04)):
        cv_flags.append("Yellow patches / chlorotic discoloration")
        visible_features.append(f"Yellow discoloration covers ~{round(max(yellow_pct, (chl_px / roi_px) * 100.0), 1)}% of visible ROI")
    if white_powder_pct >= 10.0 and green_pct >= 20.0:
        cv_flags.append("Pale powdery surface deposits")
        visible_features.append("Pale low-saturation surface coating visible on lamina")
    if brown_pct >= 10.0 and dark_px <= 40:
        cv_flags.append("Brownish / dry tissue areas")

    return {
        "leaf_color": leaf_color,
        "leaf_shape": leaf_shape,
        "visible_features": visible_features,
        "cv_symptom_flags": cv_flags,
    }


def build_structured_diagnostic_description(result: dict, cv_obs: dict = None) -> dict:
    """
    Constructs exact Section 6 structured response blocks and Section 7 A-F detailed report
    strictly from observed image measurements, model outputs, and Vision observations.
    """
    obs = cv_obs or {}
    va = result.get("visual_analysis") or {}
    host_info = result.get("botanical_host") or {}
    lm = result.get("lesion_metrics") or {}
    vis_sym = dict(result.get("visual_symptoms") or va.get("visual_symptoms") or {})

    status = str(result.get("status") or "uncertain")
    is_non_plant = status == "non_plant" or bool(result.get("is_ood"))
    is_quality_rej = status == "insufficient_quality"
    is_healthy = bool(result.get("is_healthy") or status == "Healthy")
    diag_performed = bool(result.get("diagnosis_performed", False))

    crop_name = result.get("crop")
    if is_non_plant:
        common_name = None
        sci_name = None
    elif crop_name in (None, "", "Unknown", "Uncertain Plant", "Unknown Plant"):
        common_name = None
        sci_name = None
    else:
        common_name = crop_name
        raw_sci = (
            host_info.get("botanical_name")
            or result.get("species_scientific_name")
            or (result.get("plant") or {}).get("scientific_name")
            or result.get("scientific_name")
        )
        sci_name = raw_sci if raw_sci not in (None, "", "N/A", "Unconfirmed") else None

    species_conf = host_info.get("confidence")
    if species_conf is None and result.get("species_confidence") is not None:
        species_conf = result.get("species_confidence")

    id_source = va.get("identification_source") or host_info.get("source") or "Offline Model"
    norm_source = (
        "vision_and_cnn"
        if "Gemini" in str(id_source) and "PyTorch" in str(id_source)
        else ("vision_model" if "Gemini" in str(id_source) else ("user_override" if "User" in str(id_source) else "offline_cnn"))
    )

    plant_identification = {
        "common_name": common_name,
        "scientific_name": sci_name,
        "confidence": round(float(species_conf), 4) if species_conf is not None else None,
        "source": None if is_quality_rej else norm_source,
    }

    # Image observations
    leaf_detected_flag = bool(result.get("leaf_detected", False))
    vis_features = []
    if va.get("visible_characteristics"):
        vis_features.append(va["visible_characteristics"])
    for vf in obs.get("visible_features", []):
        if vf not in vis_features:
            vis_features.append(vf)

    image_observations = {
        "leaf_detected": leaf_detected_flag,
        "leaf_color": (va.get("leaf_color") or obs.get("leaf_color")) if not is_non_plant else None,
        "leaf_shape": (va.get("leaf_shape") or obs.get("leaf_shape")) if not is_non_plant else None,
        "visible_features": vis_features,
    }

    # Symptom analysis
    symptoms_detected = list(result.get("symptoms") or [])
    for fl in obs.get("cv_symptom_flags", []):
        if fl not in symptoms_detected and not is_healthy and not is_non_plant:
            symptoms_detected.append(fl)

    spot_cnt = int(lm.get("spot_count") or 0)
    area_pct = result.get("affected_area_pct", lm.get("affected_area_pct"))
    lesion_color = vis_sym.get("spot_color")
    if lesion_color in (None, "", "unspecified"):
        if int(lm.get("dark_lesion_pixels") or 0) > 40:
            lesion_color = "dark brown to black"
        elif int(lm.get("chlorosis_pixels") or 0) > 80:
            lesion_color = "yellow / chlorotic"
        else:
            lesion_color = None

    lesion_dist = vis_sym.get("distribution")
    if lesion_dist in (None, "", "unspecified"):
        morph_disp = (result.get("morphology") or {}).get("pattern_display")
        if spot_cnt > 0:
            lesion_dist = f"~{spot_cnt} discrete regions ({morph_disp.lower() if morph_disp else 'scattered'})"
        else:
            lesion_dist = None

    raw_regions = vis_sym.get("affected_regions") or va.get("affected_regions")
    if isinstance(raw_regions, list):
        affected_regions = [str(r).strip() for r in raw_regions if str(r).strip()]
    elif isinstance(raw_regions, str) and raw_regions.strip() and raw_regions.strip().lower() not in ("unspecified", "none", "n/a"):
        affected_regions = [raw_regions.strip()]
    else:
        affected_regions = (["leaf lamina"] if (spot_cnt > 0 or (area_pct is not None and area_pct > 0)) else [])

    vis_sym_desc = vis_sym.get("description") or result.get("description")
    if is_healthy and not symptoms_detected:
        vis_sym_desc = vis_sym_desc or "The visible leaf surface appears generally uniform without prominent necrotic spots or lesions."

    symptom_analysis = {
        "symptoms_detected": [] if is_non_plant else symptoms_detected,
        "lesion_color": None if (is_non_plant or is_healthy) else lesion_color,
        "lesion_distribution": None if (is_non_plant or is_healthy) else lesion_dist,
        "affected_regions": [] if (is_non_plant or is_healthy) else affected_regions,
        "visual_description": vis_sym_desc,
    }

    # Disease analysis
    raw_dis_conf = result.get("confidence")
    dis_conf_norm = round(float(raw_dis_conf) / 100.0, 4) if raw_dis_conf is not None else None
    if diag_performed:
        pred_dis = result.get("disease") or result.get("prediction")
        if status == "Healthy" or is_healthy:
            diag_stat = "healthy"
        elif status == "confirmed":
            diag_stat = "confirmed"
        elif status == "likely":
            diag_stat = "likely"
        else:
            diag_stat = "uncertain"
    else:
        pred_dis = None
        diag_stat = "unavailable" if status in ("unsupported_species", "identification_only", "non_plant", "leaf_required") else "uncertain"

    supporting_evidence = []
    if va.get("supporting_evidence"):
        supporting_evidence.append(va["supporting_evidence"])
    if spot_cnt > 0 and area_pct is not None and not is_healthy and not is_non_plant:
        supporting_evidence.append(f"OpenCV measured ~{spot_cnt} distinct spot/lesion regions covering ~{area_pct}% of the segmented leaf mask.")
    elif is_healthy and leaf_detected_flag:
        supporting_evidence.append("Chlorophyll color distribution is uniform with minimal necrotic or chlorotic contrast.")

    alt_explanations = list(result.get("alternative_explanations") or va.get("alternative_explanations") or [])
    if not alt_explanations and not is_non_plant and not is_healthy:
        alt_explanations = [
            "Nutrient imbalance or soil moisture stress",
            "Environmental sun scorch or weather injury",
            "Insect feeding or mechanical leaf abrasion",
        ]

    disease_analysis_block = {
        "predicted_disease": pred_dis,
        "disease_confidence": dis_conf_norm,
        "diagnostic_status": diag_stat,
        "supporting_evidence": supporting_evidence,
        "alternative_explanations": alt_explanations if not is_non_plant else [],
    }

    # Detailed A-F Narrative grounded strictly in current observations
    unc_level = va.get("identification_uncertainty") or "moderate"
    if is_non_plant:
        sec_a = "No identifiable plant or diagnostic leaf was detected in the uploaded image."
        sec_b = vis_sym_desc or "The scene appears non-botanical or lacks recognizable foliar structures."
        sec_c = "Disease classification was not performed because no plant specimen was detected."
        sec_d = "No foliar pathology evidence observed."
        sec_e = "Upload shows non-plant subject matter or background clutter."
        next_steps = [
            "Upload a clear, well-lit close-up photograph of a single plant leaf.",
            "Avoid capturing surrounding buildings, vehicles, hands, or soil alone.",
        ]
    elif is_quality_rej:
        sec_a = "Plant species could not be identified due to insufficient image sharpness or lighting."
        sec_b = va.get("visible_characteristics") or "Image is too blurry, dark, or overexposed to inspect foliar surfaces."
        sec_c = "Disease classification is unavailable at this image quality."
        sec_d = "Surface texture and lesions cannot be verified reliably."
        sec_e = "Motion blur, poor focus, or low lighting."
        next_steps = [
            "Hold the camera steady in even natural daylight and refocus on a single leaf.",
            "Capture a higher-resolution close-up showing both healthy tissue and any spots.",
        ]
    else:
        if common_name:
            sec_a = f"The specimen is consistent with {common_name}" + (f" ({sci_name})" if sci_name else "") + f" based on {id_source} ({unc_level} identification uncertainty)."
        else:
            sec_a = "A plant specimen is visible, though species identity could not be confirmed reliably from this single image."

        sym_parts = []
        if obs.get("leaf_color"):
            sym_parts.append(f"Visible foliage shows a {obs['leaf_color']} appearance.")
        if vis_sym_desc and vis_sym_desc not in sym_parts:
            sym_parts.append(vis_sym_desc)
        if area_pct is not None and not is_healthy and area_pct > 0:
            sym_parts.append(f"Segmented lesion coverage is estimated at {area_pct}% ({result.get('severity', 'Measured')} severity).")
        elif not leaf_detected_flag and va.get("image_content_type") == "leaf":
            sym_parts.append("Leaf visible, but automated segmentation was unsuccessful; lesion area was not estimated.")
        sec_b = " ".join(sym_parts) if sym_parts else "No specific spot or necrotic abnormalities were measured."

        if diag_performed and pred_dis:
            conf_txt = f" ({round(float(dis_conf_norm) * 100, 1)}% model confidence)" if dis_conf_norm is not None else ""
            sec_c = f"Model classification suggests {pred_dis}{conf_txt}. Image-based AI screening is not a laboratory-confirmed diagnosis."
        elif status == "leaf_required":
            sec_c = "Disease classification requires a close-up image of an individual leaf blade rather than a whole-plant, flower, or distant view."
        elif status == "uncertain":
            poss_txt = "; ".join(str(p) for p in (va.get("possible_conditions") or [])[:3] if p)
            sec_c = (
                "Validated disease classification is withheld because species identity could not be confirmed reliably across visual and offline models."
                + (f" Visual-only possibilities noted: {poss_txt}." if poss_txt else "")
            )
        else:
            sec_c = "Visible symptoms were analyzed, but a reliable disease classification is not available for this plant species in the validated model."

        sec_d = " ".join(supporting_evidence) if supporting_evidence else "Direct surface inspection provides preliminary visual context only."
        sec_e = (
            "No alternative disease factors are indicated for healthy tissue."
            if is_healthy
            else "; ".join(alt_explanations[:4])
        )
        next_steps = (
            [
                "Continue routine watering, balanced nutrition, and periodic visual leaf checks.",
            ]
            if is_healthy
            else [
                "Capture additional clear close-up photographs of both upper and lower leaf surfaces.",
                "Photograph the whole plant and nearby stems to check symptom progression across the canopy.",
                "Avoid applying chemical pesticides until the disorder is verified by an agricultural specialist.",
            ]
        )

    limitations = (
        result.get("safety_message")
        or va.get("uncertainty_reason")
        or ("Offline 6-crop disease classifier does not cover this species." if status == "unsupported_species" else "Single-photo visual screening has inherent diagnostic limits.")
    )

    detailed_analysis = (
        f"PLANT IDENTIFICATION:\n{sec_a}\n\n"
        f"VISIBLE SYMPTOMS:\n{sec_b}\n\n"
        f"POSSIBLE DISEASE / CONDITION:\n{sec_c}\n\n"
        f"SUPPORTING EVIDENCE:\n{sec_d}\n\n"
        f"ALTERNATIVE CAUSES:\n{sec_e}\n\n"
        f"RECOMMENDED NEXT STEPS:\n- " + "\n- ".join(next_steps)
    )

    return {
        "plant_identification": plant_identification,
        "image_observations": image_observations,
        "symptom_analysis": symptom_analysis,
        "disease_analysis": disease_analysis_block,
        "final_description": {
            "summary": f"{sec_a} {sec_b}".strip(),
            "detailed_analysis": detailed_analysis,
            "diagnostic_limitations": limitations,
            "recommended_next_steps": next_steps,
        },
    }


def validate_diagnostic_output(payload: dict) -> dict:
    """
    Section 13 Diagnostic Quality Validation: verifies consistency between species support,
    disease predictions, lesion measurements, chemical gating, and generated descriptions.
    """
    issues = []
    pi = payload.get("plant_identification") or {}
    da = payload.get("disease_analysis") or {}
    fd = payload.get("final_description") or {}
    status = str(payload.get("status") or "")

    # Rule 1: Non-plant inputs must have no disease prediction or chemical prescription
    if status == "non_plant" or payload.get("is_ood"):
        if da.get("predicted_disease") is not None:
            issues.append("non_plant_had_predicted_disease")
            da["predicted_disease"] = None
            da["diagnostic_status"] = "unavailable"
        if payload.get("chemical_treatments_allowed"):
            issues.append("non_plant_allowed_chemicals")
            payload["chemical_treatments_allowed"] = False

    # Rule 2: Unsupported or unperformed diagnosis must never allow chemicals or confirmed status
    if not payload.get("diagnosis_performed") or status in ("unsupported_species", "uncertain", "identification_only", "leaf_required"):
        if payload.get("chemical_treatments_allowed"):
            issues.append("uncertain_or_unsupported_allowed_chemicals")
            payload["chemical_treatments_allowed"] = False
        if da.get("diagnostic_status") == "confirmed":
            issues.append("contradictory_confirmed_status")
            da["diagnostic_status"] = "unavailable" if status in ("unsupported_species", "identification_only", "leaf_required") else "uncertain"

    # Rule 3: Species-disease consistency check
    sp_name = str(pi.get("common_name") or "").lower()
    pred_dis = str(da.get("predicted_disease") or "").lower()
    if sp_name and pred_dis:
        for other_host in ("citrus", "apple", "tomato", "potato", "rose", "pepper"):
            if other_host in pred_dis and other_host not in sp_name:
                issues.append(f"species_disease_mismatch:{sp_name}_vs_{pred_dis}")
                da["predicted_disease"] = None
                da["diagnostic_status"] = "unavailable"
                payload["diagnosis_performed"] = False
                payload["chemical_treatments_allowed"] = False
                break

    # Rule 4: Never leave empty summary or detailed_analysis
    if not fd.get("summary") or len(str(fd.get("summary", "")).strip()) < 10:
        issues.append("empty_summary_regenerated")
        fd["summary"] = payload.get("safety_message") or "Image analysis completed with limited diagnostic certainty."
    if not fd.get("detailed_analysis"):
        issues.append("empty_detailed_analysis")
        fd["detailed_analysis"] = fd["summary"]

    return {"valid": len(issues) == 0, "issues_fixed": issues}


def _run_self_test():
    # Synthetic green leaf with distinct dark necrotic spots
    img = np.full((240, 240, 3), 235, dtype=np.uint8)
    mask = np.zeros((240, 240), dtype=np.uint8)
    cv2.ellipse(img, (120, 120), (85, 50), 15, 0, 360, (40, 145, 55), -1)
    cv2.ellipse(mask, (120, 120), (85, 50), 15, 0, 360, 255, -1)
    for cx, cy in [(90, 110), (115, 125), (140, 118), (155, 130)]:
        cv2.circle(img, (cx, cy), 5, (18, 22, 32), -1)

    obs = analyze_leaf_visual_appearance(img, mask, {"spot_count": 4, "dark_lesion_pixels": 310, "chlorosis_pixels": 0})
    assert "green" in obs["leaf_color"]
    assert obs["leaf_shape"] is not None
    assert len(obs["visible_features"]) >= 2

    sample_res = {
        "status": "unsupported_species",
        "crop": "Mango",
        "scientific_name": "Mangifera indica",
        "diagnosis_performed": False,
        "leaf_detected": True,
        "affected_area_pct": 4.2,
        "severity": "Mild",
        "symptoms": ["Dark brown to black scattered spots"],
        "chemical_treatments_allowed": False,
        "visual_analysis": {
            "identification_source": "Gemini Vision",
            "identification_uncertainty": "moderate",
            "visible_characteristics": "Broad green mango leaf with scattered dark brown spots.",
        },
        "lesion_metrics": {"spot_count": 4, "dark_lesion_pixels": 310, "affected_area_pct": 4.2},
    }
    blocks = build_structured_diagnostic_description(sample_res, obs)
    sample_res.update(blocks)
    val = validate_diagnostic_output(sample_res)
    assert val["valid"], val
    assert sample_res["plant_identification"]["common_name"] == "Mango"
    assert sample_res["disease_analysis"]["diagnostic_status"] == "unavailable"
    assert "PLANT IDENTIFICATION:" in sample_res["final_description"]["detailed_analysis"]
    assert "RECOMMENDED NEXT STEPS:" in sample_res["final_description"]["detailed_analysis"]

    # Validator catches contradictory species-disease mismatch cleanly
    bad = {
        "status": "confirmed",
        "diagnosis_performed": True,
        "chemical_treatments_allowed": True,
        "plant_identification": {"common_name": "Mango"},
        "disease_analysis": {"predicted_disease": "Healthy Citrus", "diagnostic_status": "confirmed"},
        "final_description": {"summary": "Test", "detailed_analysis": ""},
    }
    val_bad = validate_diagnostic_output(bad)
    assert not val_bad["valid"]
    assert bad["chemical_treatments_allowed"] is False
    assert bad["disease_analysis"]["predicted_disease"] is None
    print("[PASS] description_engine.py self-test passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        _run_self_test()
