"""
predictor.py - FloraScan AI Two-Tier Hierarchical Inference & Diagnostic Engine

Core Capabilities:
1. Independent per-image inference (no static caching or reused prediction states)
2. Two-task botanical identification: Plant Species Identification -> Leaf Disease Classification
3. Multimodal Vision + MobileNetV3 hybrid pipeline (handles any plant species + offline fallback)
4. Robust Out-of-Distribution (OOD), blurry image, multiple-plant, and non-leaf rejection
5. Precise OpenCV lesion metrics (0% affected area on healthy foliage)
6. Confidence-gated agronomic descriptions, symptoms, causes, treatments, and prevention
"""

import os
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")

import hashlib
import time
import cv2
import torch
import numpy as np

# Restrict CPU thread pools to avoid OpenMP/pthread contention on low-core containers
cv2.setNumThreads(0)
torch.set_num_threads(1)
try:
    torch.set_num_interop_threads(1)
except RuntimeError:
    pass

from model import load_checkpoint, MODEL_VERSION
from image_preprocessing import preprocess_image_bytes, calculate_lesion_metrics
from recommendations import (
    get_recommendations,
    HIGH_CONFIDENCE_THRESHOLD,
    MODERATE_CONFIDENCE_THRESHOLD,
)
from vision_identifier import (
    identify_plant_and_disease_with_vision,
    map_vision_to_known_class,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_DIR, "models", "florascan_model.pth")
CLASS_NAMES_PATH = os.path.join(BASE_DIR, "models", "class_names.json")

# Botanical Host Mapping for local 17-class CNN
BOTANICAL_HOSTS = {
    "Apple": {
        "botanical": "Malus domestica",
        "family": "Rosaceae",
        "category": "PERENNIAL_ORCHARD",
        "common_name": "Apple",
    },
    "Citrus": {
        "botanical": "Citrus spp.",
        "family": "Rutaceae",
        "category": "PERENNIAL_ORCHARD",
        "common_name": "Citrus",
    },
    "Pepper": {
        "botanical": "Capsicum annuum",
        "family": "Solanaceae",
        "category": "FOOD_CROP",
        "common_name": "Bell Pepper",
    },
    "Potato": {
        "botanical": "Solanum tuberosum",
        "family": "Solanaceae",
        "category": "FOOD_CROP",
        "common_name": "Potato",
    },
    "Rose": {
        "botanical": "Rosa spp.",
        "family": "Rosaceae",
        "category": "ORNAMENTAL",
        "common_name": "Rose",
    },
    "Tomato": {
        "botanical": "Solanum lycopersicum",
        "family": "Solanaceae",
        "category": "FOOD_CROP",
        "common_name": "Tomato",
    },
    "Cucumber": {
        "botanical": "Cucumis sativus",
        "family": "Cucurbitaceae",
        "category": "FOOD_CROP",
        "common_name": "Cucumber",
    },
    "Background": {
        "botanical": "Non-crop background specimen",
        "family": "Non-Agricultural",
        "category": "NON_AGRICULTURAL",
        "common_name": "Unrecognized / Background",
    },
}


def _has_powdery_white_coating(cv_bgr) -> bool:
    """Detects significant pale-white powdery fungal coating inside leaf areas."""
    hsv = cv2.cvtColor(cv_bgr, cv2.COLOR_BGR2HSV)
    # Pale/white low-saturation bright regions (excluding pure white background >242)
    powdery = cv2.inRange(hsv, np.array([0, 0, 155]), np.array([180, 48, 240]))
    green = cv2.inRange(hsv, np.array([25, 25, 25]), np.array([95, 255, 255]))
    green_px = int(cv2.countNonZero(green))
    if green_px < 500:
        return False
    return (int(cv2.countNonZero(powdery)) / float(cv_bgr.shape[0] * cv_bgr.shape[1])) > 0.08


class FloraScanPredictor:
    def __init__(self, model_path=MODEL_PATH, class_names_path=CLASS_NAMES_PATH):
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.model_path = model_path
        self.class_names_path = class_names_path
        self.model = None
        self.class_names = []
        self.metadata = {}
        self._last_image_hash = None
        self.load_engine()

    def load_engine(self):
        """Loads trained weights and class mappings."""
        if not os.path.exists(self.model_path):
            print(f"[!] Warning: Model checkpoint not found at {self.model_path}.")
            return

        try:
            self.model, self.class_names, self.metadata = load_checkpoint(
                self.model_path, device=self.device
            )
            with torch.inference_mode():
                _ = self.model(torch.zeros(1, 3, 224, 224, device=self.device))
            print(
                f"[OK] FloraScan Hierarchical Predictor active on {self.device}. "
                f"Loaded {len(self.class_names)} classes."
            )
        except Exception as e:
            print(f"[-] Error loading model checkpoint: {e}")

    def is_ready(self):
        return self.model is not None and len(self.class_names) > 0

    def get_host_for_class(self, class_name: str) -> str:
        """Extracts host species from class string (e.g. 'Rose___Black_spot' -> 'Rose')."""
        if "___" in class_name:
            return class_name.split("___")[0]
        return "Background"

    def _build_quality_rejection(self, quality: dict, custom_message: str = None) -> dict:
        msg = custom_message or (
            "Image quality is insufficient for reliable diagnosis. Please upload a steady, "
            "well-lit, focused photo of a single plant leaf."
        )
        return {
            "prediction": "Image Quality Insufficient",
            "disease": "Image Quality Insufficient",
            "crop": "Unknown",
            "scientific_name": "Unconfirmed",
            "class_key": "insufficient_quality",
            "raw_class": "insufficient_quality",
            "confidence": 0.0,
            "confidence_percent": 0.0,
            "status": "insufficient_quality",
            "status_code": "insufficient_quality",
            "status_display": "Image quality is insufficient for reliable diagnosis",
            "message": msg,
            "safety_message": msg,
            "is_healthy": False,
            "is_leaf": False,
            "is_ood": True,
            "uncertain": True,
            "severity": "None",
            "affected_area_pct": 0.0,
            "description": msg,
            "symptoms": ["Blurry, dark, washed-out, or obstructed input"],
            "causes": "Camera out of focus, motion blur, or poor lighting.",
            "prevention": [
                "Hold the camera steady and focus directly on the leaf",
                "Capture the leaf under bright, even natural daylight",
            ],
            "cultural_management": [
                "Hold the camera steady and focus directly on the leaf",
                "Capture the leaf under bright, even natural daylight",
            ],
            "organic_remedies": [],
            "organic_remedy": "",
            "cultural_remedy": "",
            "chemical_remedies": [],
            "active_ingredients": [],
            "chemical_treatments_allowed": False,
            "chemical_notice": "Chemical treatments are withheld because the image is too unclear for reliable diagnosis.",
            "chemical_overview": "Upload a clearer, well-lit leaf photograph before applying any treatment.",
            "tank_mix": "N/A",
            "image_quality": quality,
            "issues": quality.get("issues", []),
            "clarification": {"needed": False},
            "model_metadata": {
                "model_version": self.metadata.get("model_version", MODEL_VERSION),
                "architecture": "MobileNetV3-Small + Vision",
                "total_classes": len(self.class_names),
                "total_hosts": len(BOTANICAL_HOSTS),
            },
        }

    def _build_dynamic_vision_response(
        self,
        vision: dict,
        cv_bgr,
        quality: dict,
        top_hosts: list,
        top_predictions: list,
        timing_profiling: dict,
        user_override: bool = False,
    ) -> dict:
        """
        Builds a complete dynamic diagnostic response for any botanical species or condition
        identified by Multimodal Vision (e.g. Mango, Neem, Cucumber, Hibiscus, Healthy leaves,
        or uncertain / multi-plant specimens).
        """
        plant_name = (vision.get("plant_common_name") or "Unknown Plant").strip()
        plant_sci = (vision.get("plant_scientific_name") or "Unconfirmed").strip()
        plant_family = (vision.get("plant_family") or "Angiosperms").strip()
        category = (vision.get("plant_category") or "FOOD_CROP").strip()
        plant_conf = float(vision.get("plant_confidence", 0.0))
        disease_conf = float(vision.get("disease_confidence", 0.0))
        multiple_plants = bool(vision.get("multiple_plants_detected", False))
        is_healthy_vision = bool(vision.get("is_healthy", False))

        plant_unknown = plant_conf < 50.0 or plant_name.lower() in (
            "unknown",
            "unknown plant",
            "unidentified",
            "unrecognized",
            "",
        )

        # Evaluate OpenCV lesion segmentation on the actual uploaded leaf
        lesion_metrics = calculate_lesion_metrics(
            cv_bgr, is_healthy=(is_healthy_vision and not plant_unknown and not multiple_plants)
        )
        morphology = lesion_metrics.get("morphology", {})

        # Case 1: Multiple plants or uncertain plant species identification
        if multiple_plants or plant_unknown:
            reason_msg = (
                "Multiple distinct plant species detected in one image. Please photograph a single leaf clearly."
                if multiple_plants
                else "Plant identification uncertain – please upload a clearer close-up photo of a single leaf."
            )
            eff_conf = round(min(plant_conf, 48.0) if plant_unknown else min(plant_conf, 60.0), 2)
            return {
                "prediction": "Plant identification uncertain",
                "disease": "Plant identification uncertain",
                "crop": "Uncertain Plant" if plant_unknown else plant_name,
                "class_key": "uncertain_species",
                "raw_class": "uncertain_species",
                "confidence": eff_conf,
                "confidence_percent": eff_conf,
                "status": "uncertain",
                "status_code": "uncertain",
                "status_display": "Plant identification uncertain",
                "is_healthy": False,
                "is_ood": False,
                "is_leaf": True,
                "botanical_host": {
                    "host": "Uncertain" if plant_unknown else plant_name,
                    "botanical_name": "Unconfirmed",
                    "family": plant_family,
                    "category": category,
                    "confidence": round(eff_conf / 100.0, 4),
                    "confidence_percent": eff_conf,
                    "user_selected": user_override,
                },
                "scientific_name": "Unconfirmed",
                "severity": lesion_metrics.get("severity", "Mild"),
                "affected_area_pct": lesion_metrics.get("affected_area_pct", 0.0),
                "description": vision.get("description") or reason_msg,
                "symptoms": vision.get("observed_symptoms") or ["Visual features insufficient for species confirmation."],
                "causes": vision.get("possible_causes") or "Unclear leaf angle, mixed foliage, or unsupported species features.",
                "prevention": vision.get("cultural_management") or [
                    "Isolate a single representative leaf against a plain background",
                    "Ensure sharp focus on leaf margins and venation in daylight",
                ],
                "cultural_management": vision.get("cultural_management") or [
                    "Capture a single leaf filling at least 60% of the frame",
                ],
                "cultural_remedy": "; ".join(vision.get("cultural_management") or ["Capture a clear single-leaf photo."]),
                "organic_remedies": [],
                "organic_remedy": "Awaiting clear plant identification before prescribing treatment.",
                "chemical_remedies": [],
                "chemical_treatments_allowed": False,
                "chemical_notice": (
                    "Chemical prescriptions are withheld because plant species identification is uncertain. "
                    + reason_msg
                ),
                "chemical_overview": reason_msg,
                "tank_mix": "No chemical application recommended until species is verified.",
                "safety_message": reason_msg,
                "clarification": {"needed": False},
                "top_hosts": top_hosts[:3],
                "top_predictions": top_predictions[:5],
                "morphology": {
                    "pattern": morphology.get("pattern", "none"),
                    "pattern_display": morphology.get("pattern_display", "Surface Inspection"),
                    "margin_roughness": morphology.get("margin_roughness", 1.0),
                    "circularity": morphology.get("circularity", 1.0),
                    "concentric_score": morphology.get("concentric_score", 0.0),
                    "diagnostic_note": morphology.get("diagnostic_note", ""),
                    "alignment": "neutral",
                },
                "lesion_metrics": lesion_metrics,
                "contour_overlay": lesion_metrics.get("contour_overlay", ""),
                "image_quality": quality,
                "timing_profiling_ms": timing_profiling,
                "model_metadata": {
                    "model_version": f"{MODEL_VERSION} + Botanical Vision",
                    "architecture": "MobileNetV3-Small + Multimodal Vision",
                    "total_classes": len(self.class_names),
                    "total_hosts": len(BOTANICAL_HOSTS),
                },
            }

        # Case 2: Healthy leaf on any identified plant (e.g., Healthy Mango, Healthy Neem, Healthy Tomato)
        if is_healthy_vision:
            eff_conf = round(max(plant_conf, disease_conf) if disease_conf > 0 else plant_conf, 2)
            disease_label = f"Healthy {plant_name}"
            cultural = vision.get("cultural_management") or [
                f"Maintain balanced watering and soil drainage for {plant_name}.",
                "Monitor leaf undersides periodically for early pest activity.",
            ]
            organic = vision.get("organic_remedies") or [
                "No disease treatment needed; continue compost or vermicompost soil nutrition.",
            ]
            chem_notice = (
                f"No chemical fungicides are required. {plant_name} foliage appears healthy — "
                "maintain routine cultural care."
            )
            return {
                "prediction": disease_label,
                "disease": disease_label,
                "crop": plant_name,
                "class_key": f"{plant_name.replace(' ', '_')}___healthy",
                "raw_class": f"{plant_name.replace(' ', '_')}___healthy",
                "confidence": eff_conf,
                "confidence_percent": eff_conf,
                "status": "Healthy",
                "status_code": "Healthy",
                "status_display": "Optimal Plant Health",
                "is_healthy": True,
                "is_ood": False,
                "is_leaf": True,
                "botanical_host": {
                    "host": plant_name,
                    "botanical_name": plant_sci,
                    "family": plant_family,
                    "category": category,
                    "confidence": round(plant_conf / 100.0, 4),
                    "confidence_percent": round(plant_conf, 2),
                    "user_selected": user_override,
                },
                "scientific_name": f"{plant_sci} (Healthy Foliage)",
                "severity": "None",
                "affected_area_pct": 0.0,
                "description": vision.get("description")
                or f"{plant_name} ({plant_sci}) foliage exhibits healthy green pigmentation with no visible infectious lesions.",
                "symptoms": vision.get("observed_symptoms")
                or ["Uniform healthy chlorophyll pigmentation and intact leaf margins."],
                "causes": "Healthy vegetative growth without detectable pathogen damage.",
                "prevention": cultural,
                "cultural_management": cultural,
                "cultural_remedy": "; ".join(cultural),
                "organic_remedies": organic,
                "organic_remedy": "; ".join(organic),
                "chemical_remedies": [],
                "chemical_treatments_allowed": False,
                "chemical_notice": chem_notice,
                "chemical_overview": chem_notice,
                "tank_mix": "No spray required.",
                "safety_message": f"{plant_name} foliage appears healthy with no visible signs of disease.",
                "clarification": {"needed": False},
                "top_hosts": [
                    {
                        "host": plant_name,
                        "botanical_name": plant_sci,
                        "category": category,
                        "confidence": round(plant_conf / 100.0, 4),
                        "confidence_percent": round(plant_conf, 2),
                    }
                ]
                + top_hosts[:2],
                "top_predictions": [
                    {
                        "class_key": f"{plant_name.replace(' ', '_')}___healthy",
                        "crop": plant_name,
                        "disease": "Healthy",
                        "confidence": round(eff_conf / 100.0, 4),
                        "confidence_percent": eff_conf,
                    }
                ]
                + top_predictions[:4],
                "morphology": {
                    "pattern": "none",
                    "pattern_display": "Healthy / No Visible Lesions",
                    "margin_roughness": 1.0,
                    "circularity": 1.0,
                    "concentric_score": 0.0,
                    "diagnostic_note": "Uniform green leaf lamina without necrotic lesions.",
                    "alignment": "neutral",
                },
                "lesion_metrics": lesion_metrics,
                "contour_overlay": lesion_metrics.get("contour_overlay", ""),
                "image_quality": quality,
                "timing_profiling_ms": timing_profiling,
                "model_metadata": {
                    "model_version": f"{MODEL_VERSION} + Botanical Vision",
                    "architecture": "MobileNetV3-Small + Multimodal Vision",
                    "total_classes": len(self.class_names),
                    "total_hosts": len(BOTANICAL_HOSTS),
                },
            }

        # Case 3: Diseased leaf (or low-confidence disease) on any species
        disease_name = (vision.get("disease_name") or "Disease not confidently detected").strip()
        disease_sci = (vision.get("disease_scientific_name") or "N/A").strip()
        eff_conf = round(disease_conf if disease_conf > 0 else plant_conf, 2)
        is_uncertain_disease = (
            disease_conf < 50.0
            or "not confidently detected" in disease_name.lower()
            or "uncertain" in disease_name.lower()
        )

        if is_uncertain_disease:
            status_code = "uncertain"
            status_display = "Disease not confidently detected"
            chem_allowed = False
            chem_list = []
            chem_notice = (
                "Chemical prescriptions are suppressed because the disease could not be detected with "
                "sufficient confidence (<50%). Please upload a clearer close-up photo of the symptoms."
            )
            safety_msg = chem_notice
        elif eff_conf >= HIGH_CONFIDENCE_THRESHOLD * 100:
            status_code = "confirmed"
            status_display = "Confirmed Diagnosis"
            chem_list = vision.get("chemical_remedies") or []
            chem_allowed = len(chem_list) > 0
            chem_notice = None if chem_allowed else "Prioritize organic and cultural management for this condition."
            safety_msg = f"Confirmed diagnosis for {disease_name} on {plant_name}."
        else:
            status_code = "likely"
            status_display = "Likely Diagnosis"
            chem_list = vision.get("chemical_remedies") or []
            chem_allowed = len(chem_list) > 0
            chem_notice = None if chem_allowed else "Prioritize organic and cultural management for this condition."
            safety_msg = f"Foliar symptoms on {plant_name} are likely consistent with {disease_name} ({eff_conf:.1f}% confidence)."

        cultural = vision.get("cultural_management") or [
            f"Prune severely affected {plant_name} leaves and sanitize pruning tools.",
            "Avoid overhead watering late in the day to reduce leaf wetness.",
        ]
        organic = vision.get("organic_remedies") or [
            "Apply cold-pressed Neem oil (5 ml/L) or Bacillus subtilis bio-fungicide.",
        ]
        computed_severity = lesion_metrics.get("severity", "Mild")
        if not is_uncertain_disease and computed_severity == "None":
            computed_severity = "Mild"

        class_slug = f"{plant_name.replace(' ', '_')}___{disease_name.replace(' ', '_')}"

        return {
            "prediction": disease_name,
            "disease": disease_name,
            "crop": plant_name,
            "class_key": class_slug,
            "raw_class": class_slug,
            "confidence": eff_conf,
            "confidence_percent": eff_conf,
            "status": status_code,
            "status_code": status_code,
            "status_display": status_display,
            "is_healthy": False,
            "is_ood": False,
            "is_leaf": True,
            "botanical_host": {
                "host": plant_name,
                "botanical_name": plant_sci,
                "family": plant_family,
                "category": category,
                "confidence": round(plant_conf / 100.0, 4),
                "confidence_percent": round(plant_conf, 2),
                "user_selected": user_override,
            },
            "scientific_name": f"{disease_sci} ({plant_sci})" if disease_sci not in ("N/A", "Unconfirmed", "") else plant_sci,
            "severity": computed_severity,
            "affected_area_pct": lesion_metrics.get("affected_area_pct", 0.0),
            "description": vision.get("description") or f"{disease_name} detected on {plant_name} ({plant_sci}).",
            "symptoms": vision.get("observed_symptoms") or ["Localized foliar lesions observed on leaf lamina."],
            "causes": vision.get("possible_causes") or "Foliar pathogen or environmental stress.",
            "prevention": cultural,
            "cultural_management": cultural,
            "cultural_remedy": "; ".join(cultural),
            "organic_remedies": organic,
            "organic_remedy": "; ".join(organic),
            "chemical_remedies": chem_list if chem_allowed else [],
            "chemical_treatments_allowed": chem_allowed,
            "chemical_notice": chem_notice,
            "chemical_overview": (
                vision.get("chemical_overview")
                if chem_allowed
                else (chem_notice or "Follow cultural and organic sanitation measures.")
            ),
            "tank_mix": vision.get("tank_mix", "Always jar-test before mixing products.") if chem_allowed else "N/A",
            "safety_message": safety_msg,
            "clarification": {"needed": False},
            "top_hosts": [
                {
                    "host": plant_name,
                    "botanical_name": plant_sci,
                    "category": category,
                    "confidence": round(plant_conf / 100.0, 4),
                    "confidence_percent": round(plant_conf, 2),
                }
            ]
            + top_hosts[:2],
            "top_predictions": [
                {
                    "class_key": class_slug,
                    "crop": plant_name,
                    "disease": disease_name,
                    "confidence": round(eff_conf / 100.0, 4),
                    "confidence_percent": eff_conf,
                }
            ]
            + top_predictions[:4],
            "morphology": {
                "pattern": morphology.get("pattern", "none"),
                "pattern_display": morphology.get("pattern_display", "Foliar Lesion Analysis"),
                "margin_roughness": morphology.get("margin_roughness", 1.0),
                "circularity": morphology.get("circularity", 1.0),
                "concentric_score": morphology.get("concentric_score", 0.0),
                "diagnostic_note": morphology.get("diagnostic_note", ""),
                "alignment": "neutral",
            },
            "lesion_metrics": lesion_metrics,
            "contour_overlay": lesion_metrics.get("contour_overlay", ""),
            "image_quality": quality,
            "timing_profiling_ms": timing_profiling,
            "model_metadata": {
                "model_version": f"{MODEL_VERSION} + Botanical Vision",
                "architecture": "MobileNetV3-Small + Multimodal Vision",
                "total_classes": len(self.class_names),
                "total_hosts": len(BOTANICAL_HOSTS),
            },
        }

    def predict(
        self,
        image_bytes: bytes,
        crop: str = None,
        clarification_answer: str = None,
        skip_vision: bool = False,
        request_id: str = None,
        filename: str = None,
    ) -> dict:
        """Executes end-to-end two-tier botanical & pathological inference."""
        req_id = request_id or f"req_{int(time.time() * 1000)}"
        orig_filename = filename or "uploaded_image"
        image_sha256 = hashlib.sha256(image_bytes).hexdigest()[:16] if image_bytes else "empty"
        changed_from_prev = image_sha256 != self._last_image_hash
        self._last_image_hash = image_sha256

        if not self.is_ready():
            self.load_engine()
            if not self.is_ready():
                return {
                    "error": "Model engine is not ready. Verify models/florascan_model.pth exists.",
                    "status": "error",
                    "request_id": req_id,
                }

        model_version = self.metadata.get("model_version", MODEL_VERSION)
        print(
            f"[FloraScan AI] request_id={req_id} file={orig_filename!r} "
            f"size_bytes={len(image_bytes)} sha256={image_sha256} "
            f"changed_from_prev={changed_from_prev} crop_hint={crop!r}",
            flush=True,
        )

        debug_trace = {
            "request_id": req_id,
            "filename": orig_filename,
            "image_size_bytes": len(image_bytes),
            "image_sha256": image_sha256,
            "changed_from_previous": changed_from_prev,
            "model_version": model_version,
            "model_loaded": self.is_ready(),
        }
        vision_status = {"reason": "not_run"}

        result = self._predict_core(
            image_bytes=image_bytes,
            crop=crop,
            clarification_answer=clarification_answer,
            skip_vision=skip_vision,
            req_id=req_id,
            debug_trace=debug_trace,
            vision_status=vision_status,
        )
        result["request_id"] = req_id
        result["vision_status"] = vision_status.get("reason", "unknown")
        result["vision_available"] = bool(debug_trace.get("vision_used", False))
        result["debug_trace"] = debug_trace
        print(
            f"[FloraScan AI] COMPLETE request_id={req_id} "
            f"plant={result.get('crop')!r} disease={result.get('disease')!r} "
            f"conf={result.get('confidence_percent', result.get('confidence'))}% "
            f"vision={vision_status.get('reason')} status={result.get('status')}",
            flush=True,
        )
        return result

    def _predict_core(
        self,
        image_bytes: bytes,
        crop: str,
        clarification_answer: str,
        skip_vision: bool,
        req_id: str,
        debug_trace: dict,
        vision_status: dict,
    ) -> dict:

        t_overall_start = time.perf_counter()

        # 1. Image Preprocessing & Format Validation
        try:
            preprocessed = preprocess_image_bytes(image_bytes)
        except Exception as e:
            return {
                "error": f"Invalid image upload: {str(e)}",
                "status": "error",
            }

        cv_bgr = preprocessed["cv_bgr"]
        quality = preprocessed["quality"]
        leaf_check = preprocessed["leaf_check"]
        timing_breakdown = preprocessed.get("timing_breakdown", {})
        tensor = preprocessed["tensor"].to(self.device)
        img_h, img_w = cv_bgr.shape[:2]
        debug_trace["image_dimensions"] = f"{img_w}x{img_h}"
        debug_trace["tensor_shape"] = list(tensor.shape)
        debug_trace["tensor_stats"] = {
            "mean": round(float(tensor.mean().item()), 4),
            "std": round(float(tensor.std().item()), 4),
        }

        # Severe quality rejection: Unusable blurry or completely black/white image
        if not quality["is_valid"] and quality["score"] < 0.25 and quality.get("laplacian_variance", 0) < 20.0:
            vision_status["reason"] = "rejected_quality"
            return self._build_quality_rejection(quality)

        # 2. Local Neural Network Forward Pass
        t_inf_start = time.perf_counter()
        with torch.inference_mode():
            outputs = self.model(tensor)
            raw_probs = torch.softmax(outputs, dim=1).cpu().numpy()[0]
        t_inf_end = time.perf_counter()

        t_route_start = time.perf_counter()

        # 3. Host marginal probability distribution & Ranked Predictions from CNN
        host_probs = {}
        for idx, cname in enumerate(self.class_names):
            host = self.get_host_for_class(cname)
            host_probs[host] = host_probs.get(host, 0.0) + float(raw_probs[idx])

        sorted_hosts = sorted(host_probs.items(), key=lambda x: x[1], reverse=True)
        top_hosts = []
        for h_name, h_prob in sorted_hosts:
            host_info = BOTANICAL_HOSTS.get(h_name, {})
            top_hosts.append({
                "host": h_name,
                "botanical_name": host_info.get("botanical", "N/A"),
                "category": host_info.get("category", "FOOD_CROP"),
                "confidence": round(h_prob, 4),
                "confidence_percent": round(h_prob * 100, 2),
            })

        sorted_indices = np.argsort(raw_probs)[::-1]
        top_predictions = []
        for idx in sorted_indices[:5]:
            cname = self.class_names[idx]
            conf = float(raw_probs[idx])
            crop_prefix, disease_suffix = cname.split("___") if "___" in cname else ("", cname)
            clean_disease = disease_suffix.replace("_", " ")
            top_predictions.append({
                "class_key": cname,
                "crop": crop_prefix.capitalize() if crop_prefix else "Plant",
                "disease": clean_disease,
                "confidence": round(conf, 4),
                "confidence_percent": round(conf * 100, 2),
            })

        debug_trace["cnn_top3"] = [
            {"class": p["class_key"], "conf_pct": p["confidence_percent"]}
            for p in top_predictions[:3]
        ]
        print(
            f"[FloraScan AI] CNN request_id={req_id} dims={img_w}x{img_h} "
            f"tensor_mean={debug_trace['tensor_stats']['mean']} top3={debug_trace['cnn_top3']}",
            flush=True,
        )

        # 4. Multimodal Vision Botanical Identification (Task 1 & Task 2)
        vision = None
        if skip_vision:
            vision_status["reason"] = "skipped"
        elif clarification_answer:
            vision_status["reason"] = "clarification_override"
        else:
            vision = identify_plant_and_disease_with_vision(
                cv_bgr, crop_hint=crop, status_out=vision_status
            )
        debug_trace["vision_used"] = vision is not None
        debug_trace["vision_status"] = vision_status.get("reason", "unknown")

        # 5. Vision-led Routing (Handles all species: Rose, Tomato, Mango, Neem, Healthy, Non-leaf)
        if vision is not None:
            t_route_end = time.perf_counter()
            t_overall_end = time.perf_counter()
            timing_profiling = {
                "image_decode_and_resize_ms": timing_breakdown.get("image_decode_and_resize_ms", 0.0),
                "quality_screening_ms": timing_breakdown.get("quality_screening_ms", 0.0),
                "tensor_normalization_ms": timing_breakdown.get("tensor_normalization_ms", 0.0),
                "neural_inference_ms": round((t_inf_end - t_inf_start) * 1000, 2),
                "hierarchical_routing_ms": round((t_route_end - t_route_start) * 1000, 2),
                "total_pipeline_ms": round((t_overall_end - t_overall_start) * 1000, 2),
            }

            # Reject non-plant uploads
            if not vision["is_plant_leaf"]:
                recs = get_recommendations(
                    predicted_class="Background___unrecognized",
                    confidence=0.0,
                    top_predictions=top_predictions,
                    image_quality=quality,
                    morphology={},
                    top_hosts=top_hosts,
                    is_ood=True,
                )
                return {
                    "prediction": recs["disease"],
                    "disease": recs["disease"],
                    "crop": "Unrecognized",
                    "class_key": "Background___unrecognized",
                    "raw_class": "Background___unrecognized",
                    "confidence": 0.0,
                    "confidence_percent": 0.0,
                    "status": recs["status_code"],
                    "status_code": recs["status_code"],
                    "status_display": recs["status_display"],
                    "is_healthy": False,
                    "is_ood": True,
                    "is_leaf": False,
                    "botanical_host": {
                        "host": "Background",
                        "botanical_name": "Non-crop specimen",
                        "family": "Non-Agricultural",
                        "category": "NON_AGRICULTURAL",
                        "confidence": 0.0,
                        "confidence_percent": 0.0,
                        "user_selected": False,
                    },
                    "scientific_name": "N/A",
                    "severity": "None",
                    "affected_area_pct": 0.0,
                    "description": vision.get("description") or recs["description"],
                    "symptoms": recs["symptoms"],
                    "causes": recs["causes"],
                    "prevention": recs["prevention"],
                    "cultural_management": recs["cultural_management"],
                    "cultural_remedy": "; ".join(recs["cultural_management"]),
                    "organic_remedies": [],
                    "organic_remedy": "",
                    "chemical_remedies": [],
                    "chemical_treatments_allowed": False,
                    "chemical_notice": recs["chemical_notice"],
                    "chemical_overview": recs["chemical_notice"],
                    "tank_mix": recs["tank_mix"],
                    "safety_message": recs["safety_message"],
                    "clarification": {"needed": False},
                    "top_hosts": top_hosts[:3],
                    "top_predictions": top_predictions[:5],
                    "morphology": {"pattern": "none", "pattern_display": "Non-Leaf Image"},
                    "lesion_metrics": {"affected_area_pct": 0.0, "severity": "None"},
                    "contour_overlay": "",
                    "image_quality": quality,
                    "timing_profiling_ms": timing_profiling,
                    "model_metadata": {
                        "model_version": f"{MODEL_VERSION} + Botanical Vision",
                        "architecture": "MobileNetV3-Small + Multimodal Vision",
                        "total_classes": len(self.class_names),
                        "total_hosts": len(BOTANICAL_HOSTS),
                    },
                }

            # Reject severely blurry / unusable leaf uploads flagged by Vision + Quality check
            if vision["is_blurry_or_unusable"] and (quality["score"] < 0.65 or vision["plant_confidence"] < 55):
                return self._build_quality_rejection(
                    quality,
                    custom_message=vision.get("description")
                    or "The uploaded leaf image is too blurry or dark for reliable identification. Please upload a clearer photo.",
                )

            # Map Vision output to curated 17-class catalog if applicable (e.g. Tomato Early Blight, Rose Black Spot)
            known_class = None
            if not vision["multiple_plants_detected"] and vision["plant_confidence"] >= 50.0:
                if vision["is_healthy"] or vision["disease_confidence"] >= 50.0:
                    known_class = map_vision_to_known_class(
                        vision.get("plant_common_name", ""),
                        vision.get("disease_name", ""),
                        vision["is_healthy"],
                        self.class_names,
                    )

            if known_class:
                selected_host = self.get_host_for_class(known_class)
                primary_class_key = known_class
                v_conf = (
                    max(vision["plant_confidence"], vision["disease_confidence"])
                    if vision["is_healthy"]
                    else vision["disease_confidence"]
                ) / 100.0
                cnn_prob = float(raw_probs[self.class_names.index(known_class)])
                # Calibrated confidence grounded in both Vision and CNN when they align
                final_confidence = round(0.75 * v_conf + 0.25 * cnn_prob, 4) if cnn_prob >= 0.25 else round(v_conf, 4)
                is_ood = False
                user_override = False
                # Continue to unified curated recommendation assembly below
            else:
                return self._build_dynamic_vision_response(
                    vision=vision,
                    cv_bgr=cv_bgr,
                    quality=quality,
                    top_hosts=top_hosts,
                    top_predictions=top_predictions,
                    timing_profiling=timing_profiling,
                    user_override=False,
                )

        else:
            # 6. Offline / Fallback CNN Path (when Vision is unavailable or explicitly bypassed)
            bg_idx = (
                self.class_names.index("Background___unrecognized")
                if "Background___unrecognized" in self.class_names
                else -1
            )
            bg_prob = float(raw_probs[bg_idx]) if bg_idx != -1 else 0.0
            max_prob = float(np.max(raw_probs))

            is_ood = (
                (not leaf_check["is_leaf"])
                or (bg_prob > 0.40)
                or (max_prob < 0.20 and bg_prob > 0.20)
            )

            global_best_idx = int(np.argmax(raw_probs))
            global_best_class = self.class_names[global_best_idx]
            global_best_conf = float(raw_probs[global_best_idx])
            global_host = self.get_host_for_class(global_best_class)

            selected_host = global_host
            user_override = False

            if is_ood or global_best_class == "Background___unrecognized":
                is_ood = True
                primary_class_key = "Background___unrecognized"
                final_confidence = max(bg_prob, 0.95 if not leaf_check["is_leaf"] else bg_prob)
                selected_host = "Background"
            elif clarification_answer and clarification_answer in BOTANICAL_HOSTS:
                selected_host = clarification_answer
                user_override = True
                host_classes = [c for c in self.class_names if self.get_host_for_class(c) == selected_host]
                host_indices = [self.class_names.index(c) for c in host_classes]
                cond_probs = raw_probs[host_indices].copy()
                s = float(np.sum(cond_probs))
                if s > 0:
                    cond_probs /= s
                best_local_idx = int(np.argmax(cond_probs))
                primary_class_key = host_classes[best_local_idx]
                final_confidence = float(cond_probs[best_local_idx])
            elif crop and crop.lower() not in ["all", "any", "unknown", ""]:
                matched_host = next((h for h in BOTANICAL_HOSTS if h.lower() == crop.lower()), None)
                if matched_host:
                    if global_host != matched_host and global_best_conf >= 0.75:
                        selected_host = global_host
                        primary_class_key = global_best_class
                        final_confidence = global_best_conf
                    else:
                        selected_host = matched_host
                        user_override = True
                        host_classes = [c for c in self.class_names if self.get_host_for_class(c) == selected_host]
                        host_indices = [self.class_names.index(c) for c in host_classes]
                        cond_probs = raw_probs[host_indices].copy()
                        s = float(np.sum(cond_probs))
                        if s > 0:
                            cond_probs /= s
                        best_local_idx = int(np.argmax(cond_probs))
                        primary_class_key = host_classes[best_local_idx]
                        final_confidence = float(cond_probs[best_local_idx])
                else:
                    selected_host = global_host
                    primary_class_key = global_best_class
                    final_confidence = global_best_conf
            else:
                selected_host = global_host
                primary_class_key = global_best_class
                final_confidence = global_best_conf

                # Offline Rose___Black_spot dataset-bias safeguard:
                # Prevent non-Rose outdoor leaves (e.g. powdery mildew or healthy leaves) from being
                # forced to Rose___Black_spot when lesion evidence contradicts Black Spot.
                if primary_class_key == "Rose___Black_spot":
                    probe_metrics = calculate_lesion_metrics(cv_bgr, is_healthy=False)
                    if probe_metrics["affected_area_pct"] < 1.5 or _has_powdery_white_coating(cv_bgr):
                        final_confidence = min(final_confidence, 0.42)

        # 7. Accurate Lesion Metrics Calculation for Curated Classes
        is_healthy_pred = ("healthy" in primary_class_key.lower()) or is_ood
        lesion_metrics = calculate_lesion_metrics(cv_bgr, is_healthy=is_healthy_pred)
        morphology = lesion_metrics.get("morphology", {})

        morph_pattern = morphology.get("pattern", "none")
        morphology_alignment = "neutral"
        if primary_class_key == "Rose___Black_spot" and morph_pattern == "feathery_fringed":
            morphology_alignment = "high_congruence"
        elif "Early_blight" in primary_class_key and morph_pattern == "concentric_rings":
            morphology_alignment = "high_congruence"
        elif "Bacterial_spot" in primary_class_key and morph_pattern == "angular_vein_restricted":
            morphology_alignment = "high_congruence"

        t_route_end = time.perf_counter()

        # 8. Synthesize Curated Agronomic Recommendations
        t_recs_start = time.perf_counter()
        recs = get_recommendations(
            predicted_class=primary_class_key,
            confidence=final_confidence,
            top_predictions=top_predictions,
            image_quality=quality,
            morphology=morphology,
            top_hosts=top_hosts,
            is_ood=is_ood,
        )
        t_recs_end = time.perf_counter()
        t_overall_end = time.perf_counter()

        timing_profiling = {
            "image_decode_and_resize_ms": timing_breakdown.get("image_decode_and_resize_ms", 0.0),
            "quality_screening_ms": timing_breakdown.get("quality_screening_ms", 0.0),
            "tensor_normalization_ms": timing_breakdown.get("tensor_normalization_ms", 0.0),
            "neural_inference_ms": round((t_inf_end - t_inf_start) * 1000, 2),
            "hierarchical_routing_ms": round((t_route_end - t_route_start) * 1000, 2),
            "prescription_retrieval_ms": round((t_recs_end - t_recs_start) * 1000, 2),
            "total_pipeline_ms": round((t_overall_end - t_overall_start) * 1000, 2),
        }

        host_meta = BOTANICAL_HOSTS.get(selected_host, {})
        host_marginal = host_probs.get(selected_host, final_confidence)
        severity_val = "None" if is_healthy_pred else (lesion_metrics["severity"] if lesion_metrics["severity"] != "None" else "Mild")
        is_uncertain_offline = (recs["status_code"] == "uncertain" and not user_override)
        display_disease = "Unable to identify confidently" if is_uncertain_offline else recs["disease"]
        safety_msg = recs.get("safety_message", "")
        if vision is None and vision_status.get("reason") not in ("skipped", "clarification_override"):
            safety_msg = (
                f"{safety_msg} (Note: Multimodal botanical vision unavailable [{vision_status.get('reason')}]; "
                f"offline 17-class CNN only supports Apple, Citrus, Bell Pepper, Potato, Tomato, and Rose.)"
            ).strip()

        return {
            "prediction": display_disease,
            "disease": display_disease,
            "crop": selected_host if not is_ood else "Unrecognized",
            "class_key": primary_class_key,
            "raw_class": primary_class_key,
            "confidence": round(final_confidence * 100, 2),
            "confidence_percent": round(final_confidence * 100, 2),
            "status": recs["status_code"],
            "status_code": recs["status_code"],
            "status_display": recs["status_display"],
            "is_healthy": recs["is_healthy"],
            "is_ood": is_ood,
            "is_leaf": not is_ood,
            "botanical_host": {
                "host": selected_host,
                "botanical_name": host_meta.get("botanical", "N/A"),
                "family": host_meta.get("family", "N/A"),
                "category": host_meta.get("category", "FOOD_CROP"),
                "confidence": round(host_marginal, 4),
                "confidence_percent": round(host_marginal * 100, 2),
                "user_selected": user_override,
            },
            "scientific_name": recs["scientific_name"],
            "severity": severity_val,
            "affected_area_pct": lesion_metrics["affected_area_pct"],
            "description": recs["description"],
            "symptoms": recs["symptoms"],
            "causes": recs["causes"],
            "prevention": recs["prevention"],
            "cultural_management": recs["cultural_management"],
            "cultural_remedy": "; ".join(recs["cultural_management"]) if recs["cultural_management"] else "",
            "organic_remedies": recs["organic_remedies"],
            "organic_remedy": "; ".join(recs["organic_remedies"]) if recs["organic_remedies"] else "",
            "chemical_remedies": recs["chemical_remedies"],
            "chemical_treatments_allowed": recs["chemical_treatments_allowed"],
            "chemical_notice": recs.get("chemical_notice"),
            "chemical_overview": recs.get("chemical_overview", ""),
            "tank_mix": recs.get("tank_mix", "N/A"),
            "ornamental_care": recs.get("ornamental_care", {}),
            "orchard_care": recs.get("orchard_care", {}),
            "safety_message": safety_msg,
            "clarification": recs.get("clarification", {"needed": False}),
            "top_hosts": top_hosts[:3],
            "top_predictions": top_predictions[:5],
            "morphology": {
                "pattern": morphology.get("pattern", "none"),
                "pattern_display": morphology.get("pattern_display", "Uniform Surface"),
                "margin_roughness": morphology.get("margin_roughness", 1.0),
                "circularity": morphology.get("circularity", 1.0),
                "concentric_score": morphology.get("concentric_score", 0.0),
                "diagnostic_note": morphology.get("diagnostic_note", ""),
                "alignment": morphology_alignment,
            },
            "lesion_metrics": lesion_metrics,
            "contour_overlay": lesion_metrics.get("contour_overlay", ""),
            "image_quality": {
                "score": quality["score"],
                "status": quality["status"],
                "laplacian_variance": quality["laplacian_variance"],
                "issues": quality["issues"],
            },
            "timing_profiling_ms": timing_profiling,
            "model_metadata": {
                "model_version": self.metadata.get("model_version", MODEL_VERSION),
                "architecture": "MobileNetV3-Small + Botanical Vision",
                "total_classes": len(self.class_names),
                "total_hosts": len(BOTANICAL_HOSTS),
            },
        }


# Global Singleton
_predictor_instance = None


def get_predictor():
    global _predictor_instance
    if _predictor_instance is None:
        _predictor_instance = FloraScanPredictor()
    return _predictor_instance
