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
import base64
import cv2
import requests


# Reuse persistent TCP/TLS session for fast Gemini API calls
_HTTP_SESSION = requests.Session()

# Verified fast Gemini endpoints ordered by lowest latency
DEFAULT_GEMINI_MODELS = [
    "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest",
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
            "maxOutputTokens": 700,
        }

    last_err = "No response from Gemini models."
    for model_name in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        try:
            res = _HTTP_SESSION.post(url, headers=headers, json=payload, timeout=timeout)
            if res.ok:
                data = res.json()
                candidates = data.get("candidates", [])
                if candidates and "content" in candidates[0]:
                    parts = candidates[0]["content"].get("parts", [])
                    for part in parts:
                        if "text" in part and part["text"]:
                            return part["text"], None
                last_err = f"{model_name} returned empty candidates."
            else:
                raw_text = res.text[:160] if res.text else ""
                if api_key and api_key in raw_text:
                    raw_text = raw_text.replace(api_key, "[REDACTED]")
                last_err = f"{model_name} status {res.status_code}: {raw_text}"
        except Exception as exc:
            err_msg = str(exc)
            if api_key and api_key in err_msg:
                err_msg = err_msg.replace(api_key, "[REDACTED]")
            last_err = f"{model_name} error: {err_msg}"

    return None, last_err


def _extract_json_object(raw_text: str):
    """Safely extracts a JSON dict from model output (handles markdown fences or single-element lists)."""
    if not raw_text:
        return None
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw_text.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"```$", "", cleaned.strip()).strip()
    try:
        parsed = json.loads(cleaned)
    except Exception:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(0))
        except Exception:
            return None

    if isinstance(parsed, list) and len(parsed) > 0 and isinstance(parsed[0], dict):
        return parsed[0]
    if isinstance(parsed, dict):
        return parsed
    return None


def _encode_bgr_for_vision(cv_bgr, max_dim=384, jpeg_quality=78):
    """Resizes and encodes an OpenCV BGR image to base64 JPEG for fast multimodal inference."""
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


def identify_plant_and_disease_with_vision(cv_bgr, crop_hint=None, status_out=None):
    """
    Independently identifies the uploaded leaf's plant species (Task 1) and
    evaluates foliar health / disease (Task 2) using multimodal vision.

    Returns a normalized dict on success, or None if Vision is unavailable/unconfigured.
    """
    def _set_status(code):
        if isinstance(status_out, dict):
            status_out["reason"] = code

    if not os.getenv("GEMINI_API_KEY"):
        _set_status("gemini_key_missing")
        return None

    img_b64 = _encode_bgr_for_vision(cv_bgr)
    hint_line = (
        f"Optional user-provided crop hint (treat ONLY as a hint, override if the image clearly shows another plant): {crop_hint}."
        if crop_hint and crop_hint.lower() not in ("all", "any", "unknown", "")
        else "No plant species was pre-selected by the user. Identify the plant strictly from the image."
    )

    prompt = f"""You are a senior botanical taxonomist and plant pathologist analyzing an uploaded image.
{hint_line}

Perform two separate, honest visual tasks on THIS exact image:

TASK 1 — PLANT SPECIES IDENTIFICATION:
- First verify whether the image actually shows real plant leaf foliage (`is_plant_leaf`). Set `is_plant_leaf: false` for cars, humans, animals, text/documents, tools, pure soil, rocks, sky, buildings, food dishes, or non-plant scenes.
- Check if the image is too blurry, dark, overexposed, or distant to inspect (`is_blurry_or_unusable`).
- Check if multiple unrelated plant species fill the frame making single-species identification ambiguous (`multiple_plants_detected`).
- Identify the actual plant species visible (e.g., Rose, Tomato, Potato, Bell Pepper, Mango, Neem, Cucumber, Apple, Citrus/Lemon/Orange, Hibiscus, Banana, Papaya, Guava, Coconut, Rice, Wheat, Cotton, Grape, etc.).
- DO NOT guess "Rose" unless the leaf genuinely exhibits Rose (Rosa spp.) morphology (compound serrated leaflets).
- If the species cannot be visually determined reliably, set `plant_confidence` below 50 and `plant_common_name` to "Unknown Plant" (and `plant_scientific_name` to "Unconfirmed").

TASK 2 — LEAF SYMPTOM & DISEASE CLASSIFICATION:
- Inspect the leaf surface carefully for healthy chlorophyll vs fungal, bacterial, viral, oomycete, or pest symptoms (spots, concentric rings, feathery black margins, powdery white coating, angular water-soaked patches, yellow mottling, anthracnose necrosis, rust pustules, curl, etc.).
- If the leaf looks healthy with no clear pathology, set `is_healthy: true`, `disease_name: "Healthy <Plant>"` (e.g., "Healthy Mango", "Healthy Tomato", "Healthy Rose"), `disease_scientific_name: "N/A"`, and `chemical_remedies: []`.
- If symptoms are unclear or too ambiguous, set `disease_confidence` below 50, `disease_name: "Disease not confidently detected"`, and `chemical_remedies: []`.
- ONLY include `chemical_remedies` when `is_plant_leaf == true`, `is_healthy == false`, `plant_confidence >= 50`, AND `disease_confidence >= 50`. Always include appropriate PHI (days) and REI (hours) for edible crops (or "None (Ornamental)" / "None (Non-food tree)" when non-edible).

Respond ONLY with a valid JSON object matching this exact schema:
{{
  "is_plant_leaf": true,
  "is_blurry_or_unusable": false,
  "multiple_plants_detected": false,
  "plant_common_name": "Common name (e.g. Mango, Neem, Tomato, Rose, Apple, Unknown Plant)",
  "plant_scientific_name": "Botanical binomial (e.g. Mangifera indica, Azadirachta indica, or Unconfirmed)",
  "plant_family": "Botanical family (e.g. Anacardiaceae, Meliaceae, Solanaceae, Rosaceae)",
  "plant_category": "FOOD_CROP | PERENNIAL_ORCHARD | ORNAMENTAL | MEDICINAL_TREE | NON_AGRICULTURAL",
  "plant_confidence": 0.0,
  "is_healthy": false,
  "disease_name": "Specific disease name, Healthy <Plant>, or Disease not confidently detected",
  "disease_scientific_name": "Pathogen Latin name or N/A",
  "disease_confidence": 0.0,
  "description": "Concise 1-sentence summary of visual features in this image.",
  "observed_symptoms": ["Visual symptom 1", "Visual symptom 2"],
  "possible_causes": "Causal pathogen or environmental triggers",
  "cultural_management": ["Cultural step 1", "Cultural step 2"],
  "organic_remedies": ["Organic remedy 1", "Organic remedy 2"],
  "chemical_overview": "Concise chemical strategy or why no chemicals are needed.",
  "tank_mix": "Practical tank mix note or No spray required",
  "chemical_remedies": [
    {{
      "name": "Active ingredient",
      "frac_group": "FRAC group",
      "dosage_knapsack": "e.g. 2.0 g per 1 L water",
      "dosage_broadcast": "e.g. 1.5 kg/ha",
      "phi": "e.g. 7 days",
      "rei": "e.g. 12 hours",
      "role": "Mode of action"
    }}
  ]
}}"""

    contents = [
        {
            "role": "user",
            "parts": [
                {"inlineData": {"mimeType": "image/jpeg", "data": img_b64}},
                {"text": prompt},
            ],
        }
    ]

    reply, err = call_gemini_generate(
        contents,
        response_mime_type="application/json",
        timeout=10,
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

    # Normalize numeric confidence scales (accept 0-1 or 0-100)
    def _norm_conf(val, default=0.0):
        try:
            num = float(val)
        except Exception:
            return default
        if 0.0 < num <= 1.0:
            num *= 100.0
        return round(max(0.0, min(99.9, num)), 2)

    parsed["plant_confidence"] = _norm_conf(parsed.get("plant_confidence"), 0.0)
    parsed["disease_confidence"] = _norm_conf(parsed.get("disease_confidence"), 0.0)
    parsed["is_plant_leaf"] = bool(parsed.get("is_plant_leaf", True))
    parsed["is_blurry_or_unusable"] = bool(parsed.get("is_blurry_or_unusable", False))
    parsed["multiple_plants_detected"] = bool(parsed.get("multiple_plants_detected", False))
    parsed["is_healthy"] = bool(parsed.get("is_healthy", False))
    _set_status("gemini_ok")
    return parsed


def map_vision_to_known_class(plant_name: str, disease_name: str, is_healthy: bool, available_classes: list):
    """
    Checks whether a Vision-identified (plant, disease) pair cleanly corresponds
    to one of the 17 curated classes in diseases.json. Returns the class key or None.
    """
    if not plant_name or not available_classes:
        return None

    p_low = plant_name.strip().lower()
    d_low = (disease_name or "").strip().lower()

    host_aliases = {
        "apple": "Apple",
        "malus": "Apple",
        "citrus": "Citrus",
        "orange": "Citrus",
        "lemon": "Citrus",
        "lime": "Citrus",
        "pepper": "Pepper",
        "bell pepper": "Pepper",
        "capsicum": "Pepper",
        "chilli": "Pepper",
        "chili": "Pepper",
        "potato": "Potato",
        "rose": "Rose",
        "rosa": "Rose",
        "tomato": "Tomato",
    }

    matched_host = None
    for alias, canonical in host_aliases.items():
        if alias in p_low:
            matched_host = canonical
            break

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
