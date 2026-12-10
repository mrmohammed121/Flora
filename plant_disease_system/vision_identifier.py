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


def _encode_bgr_for_vision(cv_bgr, max_dim=512, jpeg_quality=82):
    """Resizes and encodes an OpenCV BGR image to base64 JPEG for crisp multimodal visual analysis."""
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


def identify_plant_and_disease_with_vision(cv_bgr, crop_hint=None, status_out=None):
    """
    Stage A Visual Content Understanding & Botanical Plant Identification via Gemini Vision.

    Does NOT invent calibrated confidence percentages and does NOT assume every image is a leaf.
    Returns structured visual understanding metadata, or None if Vision is unavailable.
    """
    def _set_status(code):
        if isinstance(status_out, dict):
            status_out["reason"] = code

    if not os.getenv("GEMINI_API_KEY"):
        _set_status("gemini_key_missing")
        return None

    img_b64 = _encode_bgr_for_vision(cv_bgr)
    hint_line = (
        f"Optional user-selected crop filter (IGNORE if the photo clearly shows something else): {crop_hint}."
        if crop_hint and crop_hint.lower() not in ("all", "any", "unknown", "")
        else "No plant filter was assumed. Analyze strictly what is visually present in this uploaded image."
    )

    prompt = f"""You are a senior botanist, agricultural vision specialist, and plant pathologist analyzing an uploaded photograph.
{hint_line}

Inspect THIS exact image honestly before making any claim:

STEP 1 — VISUAL CONTENT ANALYSIS (Never assume the image is a leaf):
- Determine what the image primarily depicts (`image_content_type`):
  * "leaf": close-up or clearly inspectable individual plant leaf / leaves
  * "tree": whole tree or distant tree canopy/trunk view
  * "flower": blossom / flower bloom (petals, corolla, stamens)
  * "fruit": fruit or pod specimen
  * "vegetable": harvested or whole edible vegetable / tuber / root
  * "whole_plant": potted plant, shrub, seedling, or full crop stand
  * "multiple_plants": two or more unrelated plant species filling the frame
  * "non_plant": car, building, person, animal, text, screen, soil/rocks without a plant, or non-botanical scene
  * "uncertain": too dark, out of focus, or visually ambiguous
- Set `plant_detected` to:
  * "no" if `image_content_type` is "non_plant"
  * "uncertain" if blurred/occluded/too ambiguous to tell whether or what plant is shown
  * "yes" ONLY when a real botanical specimen is clearly visible

STEP 2 — HONEST PLANT IDENTIFICATION & UNCERTAINTY:
- If `plant_detected` is "no": set `plant_common_name: "N/A"`, `plant_scientific_name: "N/A"`, `plant_category: "Non-Plant"`, `identification_uncertainty: "low"`, `suitable_for_disease_diagnosis: false`.
- If a plant IS visible:
  * State `plant_common_name` (e.g. Mango, Citrus, Tomato, Potato, Bell Pepper, Rose, Hibiscus, Neem, Cucumber, Coconut, Banana, etc.) and `plant_scientific_name` (e.g. Mangifera indica, Solanum lycopersicum, Rosa spp., Hibiscus rosa-sinensis) ONLY if distinguishing visual traits (leaf margin, venation, flower anatomy, fruit, bark/canopy architecture) actually support it.
  * If distant, blurry, or lacking distinguishing traits, set `plant_detected: "uncertain"`, `plant_common_name: "Unknown Plant"`, `plant_scientific_name: "Unconfirmed"`, `identification_uncertainty: "high"`. Do NOT guess random species like Hollyhock or Rose unless clearly supported.
  * Classify `plant_category` naturally (e.g. "Fruit Tree", "Vegetable Crop", "Ornamental Flower", "Ornamental Shrub", "Medicinal Tree", "Field Crop", "Non-Plant", "Unconfirmed").
  * Describe actual `visible_characteristics` seen in this specific photo.
  * Rate `identification_uncertainty` as "low", "moderate", or "high" with a short `uncertainty_reason`. Do NOT output numerical percentage probabilities.

STEP 3 — DISEASE DIAGNOSIS SUITABILITY GATE (Mode 2 Readiness):
- Set `suitable_for_disease_diagnosis: true` ONLY when BOTH:
  1. `image_content_type` is "leaf" (or foliage is clearly photographed close-up enough to examine spots, lesions, chlorosis, or healthy lamina), AND
  2. `is_blurry_or_unusable` is false and lighting/focus allow reliable symptom inspection.
- Set `suitable_for_disease_diagnosis: false` if the image shows a distant whole tree (`"tree"`), a flower without diagnostic foliage (`"flower"`), a fruit/vegetable alone, multiple unrelated plants, a non-plant object, or blurry/dark imagery, and explain clearly in `suitability_reason` (e.g. requesting a close-up leaf photo for disease diagnosis).
- Observe `is_healthy` and `observed_symptoms` ONLY when `suitable_for_disease_diagnosis` is true; otherwise set `is_healthy: false`, `disease_observation: "Not assessed — close-up leaf image required"`, and `observed_symptoms: []`.

Respond ONLY with a valid JSON object matching this exact schema:
{{
  "image_content_type": "leaf | tree | flower | fruit | vegetable | whole_plant | multiple_plants | non_plant | uncertain",
  "plant_detected": "yes | no | uncertain",
  "plant_common_name": "Common species name or Unknown Plant or N/A",
  "plant_scientific_name": "Binomial Latin name or Unconfirmed or N/A",
  "plant_category": "Fruit Tree | Vegetable Crop | Ornamental Flower | Ornamental Plant | Medicinal Tree | Field Crop | Non-Plant | Unconfirmed",
  "visible_characteristics": "1-2 concise sentences describing what is visibly in the image",
  "identification_uncertainty": "low | moderate | high",
  "uncertainty_reason": "Concise explanation of visual cues or any ambiguity",
  "suitable_for_disease_diagnosis": false,
  "suitability_reason": "Why the image is or is not suitable for leaf disease diagnosis",
  "is_blurry_or_unusable": false,
  "is_healthy": false,
  "disease_observation": "Concise visible symptom or Healthy state, or 'Not assessed'",
  "observed_symptoms": []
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
        timeout=12,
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

    # Normalize strict consistency across flags
    is_blurry = bool(parsed.get("is_blurry_or_unusable", False))
    suitable = bool(parsed.get("suitable_for_disease_diagnosis", False))
    if ctype in ("tree", "flower", "fruit", "vegetable", "multiple_plants", "non_plant", "uncertain") or p_det != "yes" or is_blurry:
        if ctype in ("non_plant", "multiple_plants", "uncertain", "tree", "flower") or p_det != "yes" or is_blurry:
            suitable = False

    symptoms_raw = parsed.get("observed_symptoms")
    if not isinstance(symptoms_raw, list):
        symptoms_raw = []

    _set_status("gemini_ok")
    return {
        "image_content_type": ctype,
        "plant_detected": p_det,
        "plant_common_name": str(parsed.get("plant_common_name") or ("N/A" if p_det == "no" else "Unknown Plant")).strip(),
        "plant_scientific_name": str(parsed.get("plant_scientific_name") or ("N/A" if p_det == "no" else "Unconfirmed")).strip(),
        "plant_category": str(parsed.get("plant_category") or ("Non-Plant" if p_det == "no" else "Plant Specimen")).strip(),
        "visible_characteristics": str(parsed.get("visible_characteristics") or "").strip(),
        "identification_uncertainty": unc,
        "uncertainty_reason": str(parsed.get("uncertainty_reason") or "").strip(),
        "suitable_for_disease_diagnosis": suitable,
        "suitability_reason": str(parsed.get("suitability_reason") or "").strip(),
        "is_blurry_or_unusable": is_blurry,
        "is_healthy": bool(parsed.get("is_healthy", False)) if suitable else False,
        "disease_observation": str(parsed.get("disease_observation") or "Not assessed").strip(),
        "observed_symptoms": [str(s).strip() for s in symptoms_raw if str(s).strip()],
        # Derived compatibility fields
        "is_plant_leaf": ctype == "leaf" and p_det == "yes",
        "multiple_plants_detected": ctype == "multiple_plants",
    }


def resolve_supported_host(plant_name: str):
    """Maps a Stage-A identified plant name to one of the 6 trained disease-model hosts, or None if unsupported."""
    if not plant_name:
        return None
    p_low = plant_name.strip().lower()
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
    for alias, canonical in host_aliases.items():
        if alias in p_low:
            return canonical
    return None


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
