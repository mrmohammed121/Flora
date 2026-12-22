"""
vision_identifier.py - Botanical Plant Species & Leaf Disease Multimodal Vision Engine

Performs two independent, per-image diagnostic tasks:
1. Botanical Plant Species Identification (supports any crop, tree, ornamental, or medicinal plant,
   as well as multiple plants, blurry/unusable photos, and non-plant rejection).
2. Leaf Symptom Analysis & Disease / Healthy Classification with confidence scoring.

Never caches predictions across distinct uploads and never defaults to any fixed species/disease.
"""

import os
import re
import json
import time
import base64


# Reuse persistent TCP/TLS session for fast Gemini API calls (lazy import keeps RSS low when unused)
_HTTP_SESSION = None


def _get_http_session():
    global _HTTP_SESSION
    if _HTTP_SESSION is None:
        import requests
        _HTTP_SESSION = requests.Session()
    return _HTTP_SESSION

# Verified fast Gemini endpoints ordered by lowest empirical latency
DEFAULT_GEMINI_MODELS = [
    "gemini-flash-lite-latest",
    "gemini-3.1-flash-lite",
    "gemini-3.1-flash-lite-preview",
]


def call_gemini_generate(
    contents,
    system_instruction=None,
    response_mime_type=None,
    candidate_models=None,
    timeout=10,
):
    """
    Calls Google Gemini generateContent API across verified active models.
    Returns (response_text, error_message).
    """
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None, "GEMINI_API_KEY is not configured on the server."

    models = candidate_models or DEFAULT_GEMINI_MODELS
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    payload = {"contents": contents}
    if system_instruction:
        payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}
    if response_mime_type:
        payload["generationConfig"] = {
            "responseMimeType": response_mime_type,
            "temperature": 0.2,
            "maxOutputTokens": 1400,
        }

    last_err = "No response from Gemini models."
    deadline = time.perf_counter() + min(20.0, float(timeout) + 6.0)
    for model_name in models:
        remaining = deadline - time.perf_counter()
        if remaining <= 1.5:
            break
        req_timeout = (min(4.0, remaining), max(2.5, min(7.5, remaining)))
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        for attempt in range(2):
            if time.perf_counter() >= deadline:
                break
            try:
                res = _get_http_session().post(url, headers=headers, json=payload, timeout=req_timeout)
                if res.ok:
                    data = res.json()
                    candidates = data.get("candidates", [])
                    if candidates and "content" in candidates[0]:
                        parts = candidates[0]["content"].get("parts", [])
                        for part in parts:
                            if "text" in part and part["text"]:
                                return part["text"], None
                    last_err = f"{model_name} returned empty candidates."
                    break
                if res.status_code in (429, 503) and attempt == 0:
                    time.sleep(0.75)
                    continue
                raw_text = res.text[:160] if res.text else ""
                if api_key and api_key in raw_text:
                    raw_text = raw_text.replace(api_key, "[REDACTED]")
                last_err = f"{model_name} status {res.status_code}: {raw_text}"
                break
            except Exception as exc:
                err_msg = str(exc)
                if api_key and api_key in err_msg:
                    err_msg = err_msg.replace(api_key, "[REDACTED]")
                last_err = f"{model_name} error: {err_msg}"
                break

    return None, last_err


def _extract_json_object(raw_text: str):
    """Safely extracts a JSON dict from model output (handles markdown fences, lists, or truncated tails)."""
    if not raw_text:
        return None
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw_text.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"```$", "", cleaned.strip()).strip()
    parsed = None
    try:
        parsed = json.loads(cleaned)
    except Exception:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            try:
                parsed = json.loads(match.group(0))
            except Exception:
                parsed = None
        if parsed is None and "{" in cleaned:
            frag = cleaned[cleaned.find("{"):]
            for trim in (frag, frag.rsplit(",", 1)[0]):
                stack = []
                in_str = False
                esc = False
                for ch in trim:
                    if esc:
                        esc = False
                    elif ch == "\\" and in_str:
                        esc = True
                    elif ch == '"':
                        in_str = not in_str
                    elif not in_str:
                        if ch in "{[":
                            stack.append("}" if ch == "{" else "]")
                        elif ch in "}]" and stack and stack[-1] == ch:
                            stack.pop()
                suffix = ('"' if in_str else "") + "".join(reversed(stack))
                try:
                    cand = json.loads(trim + suffix)
                    if isinstance(cand, dict) and cand:
                        parsed = cand
                        break
                except Exception:
                    continue

    if isinstance(parsed, list) and len(parsed) > 0 and isinstance(parsed[0], dict):
        return parsed[0]
    if isinstance(parsed, dict):
        return parsed
    return None


def _encode_bgr_for_vision(cv_bgr, max_dim=512, jpeg_quality=82):
    """Resizes and encodes an OpenCV BGR image to base64 JPEG for crisp multimodal visual analysis."""
    import cv2
    h, w = cv_bgr.shape[:2]
    if max(h, w) > max_dim:
        scale = max_dim / float(max(h, w))
        target_w = max(1, int(w * scale))
        target_h = max(1, int(h * scale))
        resized = cv2.resize(cv_bgr, (target_w, target_h), interpolation=cv2.INTER_AREA)
    else:
        resized = cv_bgr

    ok, buf = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), jpeg_quality])
    if not ok:
        raise ValueError("Failed to encode image for vision analysis")
    return base64.b64encode(buf.tobytes()).decode("utf-8")


_VALID_CONTENT_TYPES = {
    "leaf",
    "tree",
    "flower",
    "fruit",
    "vegetable",
    "whole_plant",
    "multiple_plants",
    "non_plant",
    "uncertain",
}

_VALID_PLANT_DETECTED = {"yes", "no", "uncertain"}
_VALID_UNCERTAINTY = {"low", "moderate", "high"}


def identify_plant_and_disease_with_vision(cv_bgr, crop_hint=None, status_out=None, extra_views=None):
    """
    Stage A Visual Content Understanding & Botanical Plant Identification via Gemini Vision.

    Supports single-image or optional multi-view inspection (same specimen: leaf, whole_plant, flower, fruit).
    Does NOT invent calibrated confidence percentages and does NOT assume every image is a leaf.
    """
    def _set_status(code):
        if isinstance(status_out, dict):
            status_out["reason"] = code

    if not os.getenv("GEMINI_API_KEY"):
        _set_status("gemini_key_missing")
        return None

    img_b64 = _encode_bgr_for_vision(cv_bgr)
    extra_views = [v for v in (extra_views or []) if v.get("bgr") is not None][:3]
    hint_line = (
        f"Optional user-selected crop filter (IGNORE if the photo clearly shows something else): {crop_hint}."
        if crop_hint and crop_hint.lower() not in ("all", "any", "unknown", "")
        else "No plant filter was assumed. Analyze strictly what is visually present in the uploaded image(s)."
    )
    multi_line = (
        f"The user supplied {1 + len(extra_views)} images intended to depict DIFFERENT VIEWS (e.g. leaf, whole_plant, flower, fruit) of the SAME single plant specimen. "
        "Verify whether ALL views depict the same species; if different views show conflicting plant species, set `conflicting_views_detected: true` and `identification_uncertainty: \"high\"`."
        if extra_views
        else "Single specimen image supplied (`conflicting_views_detected: false`)."
    )

    prompt = f"""You are analyzing an uploaded plant image for visible botanical characteristics and possible disease symptoms.

Analyze only what is visually supported by the supplied image.
First determine whether a plant or leaf is visible.
If a leaf is present, describe its observable morphology, color, and visible abnormalities.
Identify the location, appearance, and distribution of lesions or discoloration.
Distinguish observations from possible explanations.
Do not invent disease names.
Do not assume that every visible spot is caused by infection.
Do not claim laboratory-level diagnostic certainty.
If the plant species is uncertain, explicitly report uncertainty.
If the image is insufficient, request a clearer photograph.
Return structured JSON with observations, possible conditions, uncertainty, and supporting evidence.

{hint_line}
{multi_line}

STEP 1 — VISUAL CONTENT ANALYSIS (Never assume the image is a leaf):
- `image_content_type`: "leaf" | "tree" | "flower" | "fruit" | "vegetable" | "whole_plant" | "multiple_plants" | "non_plant" | "uncertain"
- `plant_detected`: "no" if non_plant, "uncertain" if blurred/ambiguous, "yes" only when a plant is clearly visible.

STEP 2 — PLANT IDENTIFICATION & UNCERTAINTY:
- If `plant_detected` is "no": set `common_name: "N/A"`, `scientific_name: "N/A"`, `genus: "N/A"`, `family: "N/A"`, `plant_category: "Non-Plant"`, `identification_status: "invalid_image"`, `identification_uncertainty: "low"`, `suitable_for_disease_diagnosis: false`.
- Identify ONE specific species whenever clearly visible (`common_name`, `scientific_name`, `genus`, `family`, `plant_category`, `identification_status`: `"identified"` | `"uncertain"`). Put only the botanical common name (e.g. `"Tomato"`) in `common_name` — put symptom notes and suspected reasoning in `visual_evidence` and `uncertainty_reason`.
- CRITICAL BOTANICAL RULE: NEVER merge two distinct species (for example NEVER output "Apple / Rose", "Apple or Rose", "Tomato / Potato", or mix "Rose" with "Malus domestica"). If you are unsure between two species, set `identification_status: "uncertain"`, `identification_uncertainty: "high"`, `common_name: "Uncertain Plant"`, `scientific_name: "Unconfirmed"`, and explain the visual candidates inside `uncertainty_reason`.
- Reserve `identification_status: "identified"` with `"moderate"` or `"low"` uncertainty ONLY when leaf venation, margins, phyllotaxy, or fruit/flower morphology clearly supports ONE species whose scientific name matches its common name.
- Note on `suitable_for_disease_diagnosis`: set `true` whenever a single leaf (attached or detached) is clearly visible and sharp enough (`image_content_type == "leaf"` and `is_blurry_or_unusable == false`) so foliar symptoms can be inspected.

STEP 3 — VISIBLE SYMPTOMS & POSSIBLE CONDITIONS:
- Describe observable features (`visible_characteristics`), structured `visual_symptoms` (`spots_present`, `spot_color`, `distribution`, `affected_regions`, `description`), `possible_conditions` (evidence-supported possibilities, NOT confirmed pathogen diagnoses), `supporting_evidence`, and `alternative_explanations` (e.g. insect feeding, mechanical abrasion, sunburn, aging).
- Set `suitable_for_disease_diagnosis: true` ONLY when `image_content_type == "leaf"` and `is_blurry_or_unusable` is false.

Respond ONLY with a valid JSON object matching this exact schema:
{{
  "image_content_type": "leaf | tree | flower | fruit | vegetable | whole_plant | multiple_plants | non_plant | uncertain",
  "plant_detected": "yes | no | uncertain",
  "conflicting_views_detected": false,
  "common_name": "Single common species name or Uncertain Plant or N/A",
  "scientific_name": "Matching binomial Latin name or Unconfirmed or N/A",
  "genus": "Botanical genus matching scientific_name or Unconfirmed",
  "family": "Botanical family (e.g. Rosaceae, Solanaceae) or Unconfirmed",
  "plant_category": "Fruit Tree | Vegetable Crop | Ornamental Flower | Ornamental Plant | Medicinal Tree | Field Crop | Non-Plant | Unconfirmed",
  "identification_status": "identified | uncertain | invalid_image",
  "visual_evidence": "Concise visual botanical cues supporting this identification",
  "leaf_color": "observed leaf color (e.g. green, yellow-green, browned, or null if non_plant)",
  "leaf_shape": "observed leaf morphology/shape (e.g. elliptical, ovate, lobed, or null)",
  "visible_characteristics": "1-2 concise sentences describing what is visibly in the image(s)",
  "visual_symptoms": {{
    "spots_present": false,
    "spot_color": "e.g. dark brown to black, yellow halo, or none",
    "distribution": "e.g. multiple scattered spots across blade, margin scorching, or uniform",
    "affected_regions": "e.g. lamina interior, margins, tip, or none",
    "description": "Concise factual description of visible abnormalities without claiming lab certainty"
  }},
  "possible_conditions": ["Evidence-supported possibility without claiming confirmation"],
  "supporting_evidence": "Visual cues observed that support the possibilities",
  "alternative_explanations": ["Non-infectious or differential explanation if applicable"],
  "identification_uncertainty": "low | moderate | high",
  "uncertainty_reason": "Concise explanation of visual cues or ambiguity",
  "suitable_for_disease_diagnosis": false,
  "suitability_reason": "Why the image is or is not suitable for leaf disease diagnosis",
  "is_blurry_or_unusable": false,
  "is_healthy": false,
  "disease_observation": "Concise visible symptom or Healthy state, or 'Not assessed'",
  "observed_symptoms": [],
  "leaf_boxes": [
    {{
      "box_2d": [100, 100, 900, 900],
      "label": "primary leaf or distinct leaf candidate"
    }}
  ]
}}

Note on `leaf_boxes`: Return up to 4 `[ymin, xmin, ymax, xmax]` (0-1000 scale) bounding boxes around visible leaves (empty `[]` if non_plant)."""

    parts = [{"inlineData": {"mimeType": "image/jpeg", "data": img_b64}}]
    for idx, ev in enumerate(extra_views, 2):
        ev_b64 = _encode_bgr_for_vision(ev["bgr"])
        parts.append({"text": f"Supplementary view {idx} (labeled by user as: {ev.get('organ', 'specimen')}):"})
        parts.append({"inlineData": {"mimeType": "image/jpeg", "data": ev_b64}})
    parts.append({"text": prompt})

    contents = [{"role": "user", "parts": parts}]

    reply, err = call_gemini_generate(
        contents,
        response_mime_type="application/json",
        timeout=14,
    )
    if not reply:
        print(f"[VisionIdentifier] Gemini unavailable: {err}")
        _set_status("gemini_api_error")
        return None

    parsed = _extract_json_object(reply)
    if not parsed:
        print("[VisionIdentifier] Failed to parse JSON from Gemini Vision response.")
        _set_status("gemini_parse_error")
        return None

    ctype = str(parsed.get("image_content_type") or "uncertain").strip().lower()
    if ctype not in _VALID_CONTENT_TYPES:
        ctype = "uncertain"

    p_det = str(parsed.get("plant_detected") or "uncertain").strip().lower()
    if p_det not in _VALID_PLANT_DETECTED:
        p_det = "no" if ctype == "non_plant" else "uncertain"

    unc = str(parsed.get("identification_uncertainty") or "high").strip().lower()
    if unc not in _VALID_UNCERTAINTY:
        unc = "high"

    conflicting_views = bool(parsed.get("conflicting_views_detected", False)) and bool(extra_views)
    if conflicting_views:
        p_det = "uncertain"
        unc = "high"

    # Normalize strict consistency across flags
    is_blurry = bool(parsed.get("is_blurry_or_unusable", False))
    suitable = bool(parsed.get("suitable_for_disease_diagnosis", False))
    if ctype in ("non_plant", "multiple_plants", "uncertain", "tree", "flower") or p_det != "yes" or is_blurry or conflicting_views:
        suitable = False

    symptoms_raw = parsed.get("observed_symptoms")
    if not isinstance(symptoms_raw, list):
        symptoms_raw = []

    raw_boxes = parsed.get("leaf_boxes")
    clean_boxes = []
    if isinstance(raw_boxes, list):
        for b in raw_boxes[:5]:
            if isinstance(b, dict) and isinstance(b.get("box_2d"), list) and len(b["box_2d"]) == 4:
                clean_boxes.append({
                    "box_2d": [max(0, min(1000, int(float(v)))) for v in b["box_2d"]],
                    "label": str(b.get("label") or "leaf"),
                })

    _set_status("gemini_ok")
    vis_sym = parsed.get("visual_symptoms")
    if not isinstance(vis_sym, dict):
        vis_sym = {}
    poss_cond = parsed.get("possible_conditions")
    if not isinstance(poss_cond, list):
        poss_cond = []
    alt_exp = parsed.get("alternative_explanations")
    if not isinstance(alt_exp, list):
        alt_exp = []

    from species_resolver import parse_candidate_species, validate_canonical_identity, extract_catalogued_species

    raw_common = str(parsed.get("common_name") or parsed.get("plant_common_name") or ("N/A" if p_det == "no" else "Unknown Plant")).strip()
    raw_sci = str(parsed.get("scientific_name") or parsed.get("plant_scientific_name") or ("N/A" if p_det == "no" else "Unconfirmed")).strip()
    raw_genus = str(parsed.get("genus") or parsed.get("plant_genus") or "").strip()
    raw_family = str(parsed.get("family") or parsed.get("plant_family") or "").strip()
    raw_cat = str(parsed.get("plant_category") or ("Non-Plant" if p_det == "no" else "Plant Specimen")).strip()
    raw_id_status = str(parsed.get("identification_status") or "").strip().lower()

    # Enforce strict candidate separation: NEVER pick the first name out of "Apple or Rose"
    cands, is_multi = parse_candidate_species(raw_common, raw_sci)
    multi_reason = ""
    if is_multi:
        cand_list_str = ", ".join(c["common_name"] for c in cands)
        unc = "high"
        raw_id_status = "uncertain"
        multi_reason = f"Multiple candidate species reported ({cand_list_str}); species not confirmed."
        suitable = False
    elif raw_id_status == "uncertain" and p_det == "yes":
        unc = "high"
        suitable = False
    elif p_det == "yes" and unc != "high":
        tax_ok, tax_res = validate_canonical_identity(
            common_name=cands[0]["common_name"] if len(cands) == 1 else raw_common,
            scientific_name=raw_sci,
            genus=raw_genus,
            family=raw_family,
            category=raw_cat,
        )
        if tax_ok and isinstance(tax_res, dict):
            raw_common = tax_res["common_name"]
            raw_sci = tax_res["scientific_name"]
            raw_genus = tax_res["genus"]
            raw_family = tax_res["family"]
            raw_cat = tax_res["category"]
        elif not tax_ok:
            # Taxonomic mismatch in Gemini output -> mark uncertain instead of guessing
            unc = "high"
            multi_reason = str(tax_res)
            suitable = False

    # Extract ONLY canonical species aliases mentioned in descriptive text (never raw prose clauses)
    suspected_cands = []
    if not is_multi and p_det == "yes":
        hint_blob = " ".join([
            str(parsed.get("uncertainty_reason") or ""),
            str(parsed.get("visible_characteristics") or ""),
            " ".join(str(c) for c in poss_cond),
        ])
        suspected_cands = extract_catalogued_species(hint_blob)

    if is_multi or unc == "high" or raw_id_status == "uncertain":
        common_out = raw_common if (raw_common and not is_multi) else "Uncertain Plant"
        sci_out = "Unconfirmed"
        genus_out = "Unconfirmed"
        family_out = "Unconfirmed"
    else:
        common_out = raw_common
        sci_out = raw_sci
        genus_out = raw_genus or "Unconfirmed"
        family_out = raw_family or "Unconfirmed"

    return {
        "image_content_type": ctype,
        "plant_detected": p_det,
        "conflicting_views_detected": conflicting_views,
        "views_analyzed": 1 + len(extra_views),
        "plant_common_name": common_out,
        "plant_scientific_name": sci_out,
        "plant_genus": genus_out,
        "plant_family": family_out,
        "plant_category": raw_cat,
        "identification_status": "uncertain" if (unc == "high" or is_multi) else ("invalid_image" if p_det == "no" else "identified"),
        "visual_evidence": str(parsed.get("visual_evidence") or parsed.get("supporting_evidence") or "").strip(),
        "candidate_species": cands if is_multi else [],
        "suspected_candidates": suspected_cands,
        "is_multi_candidate_conflict": bool(is_multi),
        "leaf_color": str(parsed.get("leaf_color") or "").strip() or None,
        "leaf_shape": str(parsed.get("leaf_shape") or "").strip() or None,
        "visible_characteristics": str(parsed.get("visible_characteristics") or "").strip(),
        "visual_symptoms": {
            "spots_present": bool(vis_sym.get("spots_present", False)),
            "spot_color": str(vis_sym.get("spot_color") or "unspecified").strip(),
            "distribution": str(vis_sym.get("distribution") or "unspecified").strip(),
            "affected_regions": str(vis_sym.get("affected_regions") or "unspecified").strip(),
            "description": str(vis_sym.get("description") or parsed.get("visible_characteristics") or "").strip(),
        },
        "possible_conditions": [str(c).strip() for c in poss_cond if str(c).strip()],
        "supporting_evidence": str(parsed.get("supporting_evidence") or "").strip(),
        "alternative_explanations": [str(a).strip() for a in alt_exp if str(a).strip()],
        "identification_uncertainty": unc,
        "uncertainty_reason": multi_reason or str(parsed.get("uncertainty_reason") or "").strip(),
        "suitable_for_disease_diagnosis": suitable,
        "suitability_reason": str(parsed.get("suitability_reason") or "").strip(),
        "is_blurry_or_unusable": is_blurry,
        "is_healthy": bool(parsed.get("is_healthy", False)) if suitable else False,
        "disease_observation": str(parsed.get("disease_observation") or "Not assessed").strip(),
        "observed_symptoms": [str(s).strip() for s in symptoms_raw if str(s).strip()],
        "leaf_boxes": clean_boxes,
        # Derived compatibility fields
        "is_plant_leaf": ctype == "leaf" and p_det == "yes",
        "multiple_plants_detected": ctype == "multiple_plants",
    }


def resolve_supported_host(plant_name: str):
    """Maps a single canonical Stage-A plant name to one of the 6 trained disease-model hosts, or None if ambiguous/unsupported."""
    if not plant_name:
        return None
    from species_resolver import CANONICAL_TAXONOMY, parse_candidate_species

    cands, is_multi = parse_candidate_species(plant_name)
    if is_multi or len(cands) != 1:
        return None
    entry = CANONICAL_TAXONOMY.get(cands[0]["species_id"])
    return entry.get("supported_host") if entry else None


def map_vision_to_known_class(plant_name: str, disease_name: str, is_healthy: bool, available_classes: list):
    """
    Checks whether a Vision-identified (plant, disease) pair cleanly corresponds
    to one of the 17 curated classes in diseases.json. Returns the class key or None.
    """
    if not plant_name or not available_classes:
        return None

    matched_host = resolve_supported_host(plant_name)
    d_low = (disease_name or "").strip().lower()

    if not matched_host:
        return None

    if is_healthy or "healthy" in d_low:
        candidate = f"{matched_host}___healthy"
        return candidate if candidate in available_classes else None

    disease_map = {
        "Apple": [
            (["scab", "venturia"], "Apple___Apple_scab"),
            (["black rot", "frogeye", "botryosphaeria"], "Apple___Black_rot"),
        ],
        "Citrus": [
            (["greening", "hlb", "huanglongbing", "liberibacter"], "Citrus___Citrus_greening"),
        ],
        "Pepper": [
            (["bacterial spot", "xanthomonas"], "Pepper___Bacterial_spot"),
        ],
        "Potato": [
            (["early blight", "alternaria"], "Potato___Early_blight"),
            (["late blight", "phytophthora"], "Potato___Late_blight"),
        ],
        "Rose": [
            (["black spot", "diplocarpon", "marssonina"], "Rose___Black_spot"),
        ],
        "Tomato": [
            (["bacterial spot", "xanthomonas"], "Tomato___Bacterial_spot"),
            (["early blight", "alternaria"], "Tomato___Early_blight"),
            (["late blight", "phytophthora"], "Tomato___Late_blight"),
        ],
    }

    for keywords, class_key in disease_map.get(matched_host, []):
        if any(kw in d_low for kw in keywords) and class_key in available_classes:
            return class_key

    return None
