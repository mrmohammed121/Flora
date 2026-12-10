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
    resolve_supported_host,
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
            "confidence": None,
            "confidence_percent": None,
            "confidence_source": "none",
            "diagnosis_performed": False,
            "status": "insufficient_quality",
            "status_code": "insufficient_quality",
            "status_display": "Image quality is insufficient for reliable diagnosis",
            "message": msg,
            "safety_message": msg,
            "is_healthy": False,
            "is_leaf": False,
            "is_ood": True,
            "unsupported": True,
            "severity": "None",
            "affected_area_pct": None,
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
            "visual_analysis": {
                "image_content_type": "uncertain",
                "plant_detected": "uncertain",
                "plant_category": "Unconfirmed",
                "visible_characteristics": msg,
                "identification_uncertainty": "high",
                "uncertainty_reason": "; ".join(quality.get("issues", [])) or "Blurry, dark, or out-of-focus image.",
                "suitable_for_disease_diagnosis": False,
                "suitability_reason": msg,
                "identification_source": "Image Quality Screener",
                "offline_vision_disagreement": {"detected": False},
            },
            "image_quality": quality,
            "issues": quality.get("issues", []),
            "clarification": {"needed": False},
            "model_metadata": {
                "model_version": self.metadata.get("model_version", MODEL_VERSION),
                "architecture": "MobileNetV3-Small + Gemini Visual Understanding",
                "total_classes": len(self.class_names),
                "total_hosts": len(BOTANICAL_HOSTS),
            },
        }

    def _build_visual_mode_response(
        self,
        vision: dict,
        quality: dict,
        top_hosts: list,
        top_predictions: list,
        timing_profiling: dict,
        offline_disagreement: dict = None,
        status_override: str = None,
        crop_override: str = None,
        message_override: str = None,
    ) -> dict:
        """
        Builds an honest Mode 1 (Visual Content Understanding & Plant Identification)
        response when Mode 2 disease diagnosis should NOT run (non-plant, blurry,
        multiple plants, uncertain species, tree/flower/fruit close-up needed,
        unsupported species, or Vision-vs-CNN conflict).
        Never fabricates disease diagnoses, lesion %, chemical prescriptions, or LLM confidences.
        """
        ctype = vision.get("image_content_type", "uncertain")
        p_det = vision.get("plant_detected", "uncertain")
        plant_name = crop_override or (vision.get("plant_common_name") or "Unknown Plant").strip()
        plant_sci = (vision.get("plant_scientific_name") or "Unconfirmed").strip()
        category = (vision.get("plant_category") or "Plant Specimen").strip()
        characteristics = vision.get("visible_characteristics") or ""
        uncertainty = vision.get("identification_uncertainty", "high")
        uncertainty_reason = vision.get("uncertainty_reason") or ""
        suitable = bool(vision.get("suitable_for_disease_diagnosis", False))
        suitability_reason = vision.get("suitability_reason") or ""
        matched_host = resolve_supported_host(plant_name)

        plant_unknown = (
            p_det != "yes"
            or uncertainty == "high"
            or plant_name.lower() in ("unknown", "unknown plant", "unidentified", "unrecognized", "n/a", "")
        )

        # Determine exact status, display message, and category flags
        if status_override:
            status = status_override
            display_msg = message_override or suitability_reason or uncertainty_reason
            status_display = "Identification Conflict — Manual Check Needed"
        elif p_det == "no" or ctype == "non_plant":
            status = "non_plant"
            plant_name = "No Plant Detected"
            plant_sci = "N/A"
            category = "Non-Plant"
            display_msg = "No identifiable plant detected. Please upload a clear plant image."
            status_display = "Non-Plant Image Detected"
        elif ctype == "multiple_plants":
            status = "uncertain"
            plant_name = "Multiple Plants"
            plant_sci = "Unconfirmed"
            display_msg = "Multiple distinct plants detected in one image. Please upload a clear close-up of a single plant or leaf."
            status_display = "Multiple Plants Detected"
        elif plant_unknown:
            status = "uncertain"
            plant_name = "Uncertain Plant"
            plant_sci = "Unconfirmed"
            display_msg = "Unable to identify this plant reliably. Please upload a clearer plant image."
            status_display = "Plant Identification Uncertain"
        elif not suitable:
            # Plant IS identified (e.g. Mango tree, Rose flower, Citrus tree), but image is not a close-up diagnostic leaf
            status = "leaf_required" if matched_host else "identification_only"
            if matched_host:
                display_msg = (
                    suitability_reason
                    or f"Plant identified as {plant_name} ({ctype}). Please upload a clear close-up image of an affected leaf to run foliar disease diagnosis."
                )
                status_display = "Plant Identified — Close-Up Leaf Needed for Disease Diagnosis"
            else:
                display_msg = (
                    suitability_reason
                    or f"Plant identified as {plant_name} ({ctype}). Disease diagnosis is not supported for this species, and leaf diagnosis requires a close-up leaf image."
                )
                status_display = "Plant Identified — Disease Diagnosis Unavailable"
        else:
            # Close-up leaf of an unsupported species (e.g. Mango leaf, Hibiscus, Neem, Cucumber)
            status = "unsupported_species"
            display_msg = "Plant identified, but disease diagnosis is unavailable for this species."
            status_display = "Plant Identified — Disease Diagnosis Unsupported"

        is_non_plant = status == "non_plant"
        disagreement = offline_disagreement or {"detected": False}
        safety_parts = [display_msg]
        if suitability_reason and suitability_reason not in display_msg and status in ("leaf_required", "identification_only"):
            safety_parts.append(suitability_reason)
        if disagreement.get("detected") and disagreement.get("message"):
            safety_parts.append(disagreement["message"])

        visual_analysis = {
            "image_content_type": ctype,
            "plant_detected": p_det,
            "plant_category": category,
            "visible_characteristics": characteristics,
            "identification_uncertainty": uncertainty,
            "uncertainty_reason": uncertainty_reason,
            "suitable_for_disease_diagnosis": False,
            "suitability_reason": suitability_reason or display_msg,
            "identification_source": "Gemini Vision",
            "offline_vision_disagreement": disagreement,
        }

        return {
            "prediction": display_msg,
            "disease": display_msg,
            "crop": plant_name,
            "class_key": f"{plant_name.replace(' ', '_')}___{status}",
            "raw_class": f"{plant_name.replace(' ', '_')}___{status}",
            "confidence": None,
            "confidence_percent": None,
            "confidence_source": "none_mode1_only",
            "diagnosis_performed": False,
            "status": status,
            "status_code": status,
            "status_display": status_display,
            "is_healthy": False,
            "is_ood": is_non_plant,
            "unsupported": True,
            "is_leaf": ctype == "leaf",
            "botanical_host": {
                "host": plant_name,
                "botanical_name": plant_sci,
                "family": "Unconfirmed" if plant_unknown else category,
                "category": category,
                "confidence": None,
                "confidence_percent": None,
                "uncertainty": uncertainty,
                "source": "Gemini Vision",
                "user_selected": False,
            },
            "scientific_name": plant_sci,
            "severity": "Not Assessed",
            "affected_area_pct": None,
            "description": characteristics or display_msg,
            "symptoms": [],
            "causes": display_msg,
            "prevention": [],
            "cultural_management": [],
            "cultural_remedy": "",
            "organic_remedies": [],
            "organic_remedy": "",
            "chemical_remedies": [],
            "chemical_treatments_allowed": False,
            "chemical_notice": (
                "No chemical prescription generated because Mode 2 leaf disease diagnosis was not performed."
            ),
            "chemical_overview": display_msg,
            "tank_mix": "N/A",
            "safety_message": " ".join(p for p in safety_parts if p),
            "clarification": {"needed": False},
            "visual_analysis": visual_analysis,
            "top_hosts": top_hosts[:3],
            "top_predictions": top_predictions[:5],
            "morphology": {
                "pattern": "not_assessed",
                "pattern_display": f"Visual Content: {ctype.replace('_', ' ').title()}",
                "diagnostic_note": characteristics or display_msg,
                "alignment": "neutral",
            },
            "lesion_metrics": {"affected_area_pct": None, "severity": "Not Assessed", "measured": False},
            "contour_overlay": "",
            "image_quality": quality,
            "timing_profiling_ms": timing_profiling,
            "model_metadata": {
                "model_version": f"{MODEL_VERSION} + Botanical Vision",
                "architecture": "MobileNetV3-Small + Gemini Visual Understanding",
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

        # 5. Vision-led Stage A (Visual Content Understanding) -> Stage B (Conditioned Disease CNN)
        vision_disagreement = {"detected": False}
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

            # Reject severely blurry / unusable uploads flagged by Vision + Quality check
            if vision.get("is_blurry_or_unusable") and (quality["score"] < 0.65 or vision.get("identification_uncertainty") == "high"):
                return self._build_quality_rejection(
                    quality,
                    custom_message=vision.get("visible_characteristics")
                    or vision.get("uncertainty_reason")
                    or "The uploaded image is too blurry or dark for reliable identification. Please upload a clearer photo.",
                )

            # Mode 1 gate: reject non-plants, multiple plants, or uncertain plant identifications
            if (
                vision.get("plant_detected") != "yes"
                or vision.get("image_content_type") in ("non_plant", "multiple_plants", "uncertain")
                or vision.get("identification_uncertainty") == "high"
            ):
                return self._build_visual_mode_response(
                    vision=vision,
                    quality=quality,
                    top_hosts=top_hosts,
                    top_predictions=top_predictions,
                    timing_profiling=timing_profiling,
                )

            offline_host = top_hosts[0]["host"] if top_hosts else "Background"
            offline_host_conf = top_hosts[0]["confidence_percent"] if top_hosts else 0.0
            matched_host = resolve_supported_host(vision.get("plant_common_name", ""))

            # Mode 1 only when species is unsupported (e.g. Mango, Hibiscus, Neem)
            if not matched_host:
                disagreement = (
                    {
                        "detected": True,
                        "type": "unsupported_species",
                        "vision_plant": vision.get("plant_common_name"),
                        "offline_cnn_guess": offline_host,
                        "offline_cnn_confidence_pct": round(offline_host_conf, 2),
                        "message": (
                            f"Vision identified {vision.get('plant_common_name')} ({vision.get('image_content_type')}); "
                            f"the offline 6-crop CNN predicted {offline_host} ({offline_host_conf:.1f}%) because "
                            f"{vision.get('plant_common_name')} is outside its 6 trained crops."
                        ),
                    }
                    if offline_host != "Background"
                    else {"detected": False}
                )
                return self._build_visual_mode_response(
                    vision=vision,
                    quality=quality,
                    top_hosts=top_hosts,
                    top_predictions=top_predictions,
                    timing_profiling=timing_profiling,
                    offline_disagreement=disagreement,
                )

            # Mode 1 only when species IS supported (e.g. Rose flower, Tomato whole plant, Citrus tree)
            # but photo is NOT a close-up diagnostic leaf
            if not vision.get("suitable_for_disease_diagnosis"):
                disagreement = (
                    {
                        "detected": offline_host not in (matched_host, "Background"),
                        "type": "not_a_diagnostic_leaf",
                        "vision_plant": vision.get("plant_common_name"),
                        "offline_cnn_guess": offline_host,
                        "offline_cnn_confidence_pct": round(offline_host_conf, 2),
                        "message": (
                            f"Uploaded image depicts a {vision.get('image_content_type')}, not a close-up leaf; "
                            f"leaf-disease CNN output ({offline_host} {offline_host_conf:.1f}%) was excluded."
                        ),
                    }
                    if offline_host not in (matched_host, "Background")
                    else {"detected": False}
                )
                return self._build_visual_mode_response(
                    vision=vision,
                    quality=quality,
                    top_hosts=top_hosts,
                    top_predictions=top_predictions,
                    timing_profiling=timing_profiling,
                    offline_disagreement=disagreement,
                )

            # Mode 2 Suitability confirmed: check cross-model agreement between Vision & Offline CNN
            matched_marginal = host_probs.get(matched_host, 0.0)
            if offline_host != matched_host:
                vision_disagreement = {
                    "detected": True,
                    "type": "cross_model_conflict" if matched_marginal < 0.35 else "minor_split",
                    "vision_plant": vision.get("plant_common_name"),
                    "offline_cnn_guess": offline_host,
                    "offline_cnn_confidence_pct": round(offline_host_conf, 2),
                    "matched_host_marginal_pct": round(matched_marginal * 100, 2),
                    "message": (
                        f"Model disagreement: Gemini Vision identified {vision.get('plant_common_name')} ({vision.get('image_content_type')}), "
                        f"whereas the offline MobileNetV3 CNN predicted {offline_host} ({offline_host_conf:.1f}% vs {matched_marginal*100:.1f}% for {matched_host})."
                    ),
                }
                if matched_marginal < 0.35:
                    return self._build_visual_mode_response(
                        vision=vision,
                        quality=quality,
                        top_hosts=top_hosts,
                        top_predictions=top_predictions,
                        timing_profiling=timing_profiling,
                        offline_disagreement=vision_disagreement,
                        status_override="uncertain",
                        crop_override=f"{vision.get('plant_common_name')} / {offline_host} (Unconfirmed)",
                        message_override=vision_disagreement["message"] + " Disease diagnosis is withheld until species is verified.",
                    )

            selected_host = matched_host
            host_classes = [c for c in self.class_names if self.get_host_for_class(c) == selected_host]
            host_indices = [self.class_names.index(c) for c in host_classes]
            cond_probs = raw_probs[host_indices].copy()
            s = float(np.sum(cond_probs))
            if s > 0:
                cond_probs /= s
            best_local_idx = int(np.argmax(cond_probs))
            primary_class_key = host_classes[best_local_idx]
            final_confidence = float(cond_probs[best_local_idx])
            is_ood = False
            user_override = False
            # Continue to Mode 2 curated disease report assembly below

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
        debug_trace["stage1_host_marginal"] = round(host_marginal, 4)
        # Do not invent percentage confidence from Gemini; only report numerical confidence from PyTorch CNN.
        stage_a_conf = None if (vision is not None and not is_ood) else round(host_marginal, 4)
        id_source = (
            "Gemini Vision + PyTorch MobileNetV3-Small"
            if vision is not None
            else (
                "User Selection + PyTorch MobileNetV3-Small"
                if user_override
                else "Offline PyTorch CNN (MobileNetV3-Small — Vision Unavailable)"
            )
        )
        # Empirically derived from 85-image validation split:
        # Host ID < 0.75 drops to 54.5% val accuracy (vs 97.3% >= 0.75); disease < 0.65 drops to 26.7% val accuracy.
        debug_trace["validation_thresholds"] = {
            "stage1_host_min": 0.75,
            "stage2_disease_min": MODERATE_CONFIDENCE_THRESHOLD,
            "confirmed_min": HIGH_CONFIDENCE_THRESHOLD,
        }
        severity_val = "None" if is_healthy_pred else (lesion_metrics["severity"] if lesion_metrics["severity"] != "None" else "Mild")
        offline_host_ambiguous = (
            vision is None and not user_override and not is_ood and host_marginal < 0.75
        )
        is_uncertain_disease = (
            (recs["status_code"] == "uncertain" and not user_override) or offline_host_ambiguous
        )
        unsupported_flag = bool(is_ood or offline_host_ambiguous)
        diagnosis_performed = bool(not is_ood and not offline_host_ambiguous and not is_uncertain_disease)

        non_plant_msg = "No identifiable plant detected. Please upload a clear plant image."
        uncertain_msg = "Unable to identify this plant reliably. Please upload a clearer plant image."
        if is_ood:
            display_disease = non_plant_msg
            display_crop = "No Plant Detected"
            display_status = "non_plant"
            display_status_text = "Non-Plant Image Detected"
        elif offline_host_ambiguous:
            display_disease = uncertain_msg
            display_crop = "Uncertain Plant"
            display_status = "uncertain"
            display_status_text = "Plant Identification Uncertain"
        elif is_uncertain_disease:
            display_disease = "Plant identified, but disease diagnosis is uncertain or unsupported."
            display_crop = selected_host
            display_status = "uncertain"
            display_status_text = "Disease Diagnosis Uncertain"
        else:
            display_disease = recs["disease"]
            display_crop = selected_host
            display_status = recs["status_code"]
            display_status_text = recs["status_display"]

        safety_msg = non_plant_msg if is_ood else (uncertain_msg if offline_host_ambiguous else recs.get("safety_message", ""))
        if vision_disagreement.get("detected") and vision_disagreement.get("message"):
            safety_msg = f"{safety_msg} ({vision_disagreement['message']})".strip()
        if vision is None and vision_status.get("reason") not in ("skipped", "clarification_override"):
            safety_msg = (
                f"{safety_msg} (Note: Gemini Vision unavailable [{vision_status.get('reason')}]; "
                f"offline PyTorch MobileNetV3-Small only covers Apple, Citrus, Bell Pepper, Potato, Tomato, and Rose.)"
            ).strip()

        visual_analysis = {
            "image_content_type": vision.get("image_content_type", "leaf") if vision is not None else ("non_plant" if is_ood else "leaf"),
            "plant_detected": "no" if is_ood else ("uncertain" if offline_host_ambiguous else "yes"),
            "plant_category": (
                vision.get("plant_category")
                if vision is not None
                else ("Non-Plant" if is_ood else host_meta.get("category", "FOOD_CROP"))
            ),
            "visible_characteristics": (
                vision.get("visible_characteristics", "")
                if vision is not None
                else (morphology.get("diagnostic_note", "") if not is_ood else leaf_check.get("reason", ""))
            ),
            "identification_uncertainty": (
                vision.get("identification_uncertainty", "low")
                if vision is not None
                else ("high" if offline_host_ambiguous else ("low" if host_marginal >= 0.85 else "moderate"))
            ),
            "uncertainty_reason": vision.get("uncertainty_reason", "") if vision is not None else "",
            "suitable_for_disease_diagnosis": bool(diagnosis_performed),
            "suitability_reason": (
                vision.get("suitability_reason", "Close-up leaf specimen suitable for disease classification.")
                if vision is not None
                else ("No identifiable plant leaf detected." if is_ood else "Offline CNN leaf specimen analysis.")
            ),
            "identification_source": id_source,
            "offline_vision_disagreement": vision_disagreement,
        }

        disease_conf_val = round(final_confidence * 100, 2) if (not is_ood and not offline_host_ambiguous) else None

        return {
            "prediction": display_disease,
            "disease": display_disease,
            "crop": display_crop,
            "class_key": "non_plant" if is_ood else ("uncertain_species" if offline_host_ambiguous else primary_class_key),
            "raw_class": primary_class_key,
            "confidence": disease_conf_val,
            "confidence_percent": disease_conf_val,
            "confidence_source": "pytorch_mobilenetv3" if disease_conf_val is not None else "none",
            "diagnosis_performed": diagnosis_performed,
            "status": display_status,
            "status_code": display_status,
            "status_display": display_status_text,
            "is_healthy": False if (is_ood or offline_host_ambiguous or is_uncertain_disease) else recs["is_healthy"],
            "is_ood": is_ood,
            "unsupported": unsupported_flag,
            "is_leaf": not is_ood,
            "botanical_host": {
                "host": "No Plant" if is_ood else ("Uncertain" if offline_host_ambiguous else selected_host),
                "botanical_name": "N/A" if is_ood else ("Unconfirmed" if offline_host_ambiguous else (vision.get("plant_scientific_name") if vision else host_meta.get("botanical", "N/A"))),
                "family": "Non-Plant" if is_ood else ("Unconfirmed" if offline_host_ambiguous else host_meta.get("family", "N/A")),
                "category": visual_analysis["plant_category"],
                "confidence": stage_a_conf,
                "confidence_percent": round(stage_a_conf * 100, 2) if stage_a_conf is not None else None,
                "uncertainty": visual_analysis["identification_uncertainty"],
                "source": id_source,
                "user_selected": user_override,
            },
            "scientific_name": "N/A" if is_ood else ("Unconfirmed" if offline_host_ambiguous else recs["scientific_name"]),
            "severity": "None" if is_ood else ("Unknown" if offline_host_ambiguous else severity_val),
            "affected_area_pct": None if (is_ood or offline_host_ambiguous) else lesion_metrics["affected_area_pct"],
            "description": non_plant_msg if is_ood else (uncertain_msg if offline_host_ambiguous else recs["description"]),
            "symptoms": [] if (is_ood or offline_host_ambiguous or is_uncertain_disease) else recs["symptoms"],
            "causes": non_plant_msg if is_ood else ("Insufficient Stage-1 plant identification confidence on offline model." if offline_host_ambiguous else recs["causes"]),
            "prevention": [] if (is_ood or offline_host_ambiguous) else recs["prevention"],
            "cultural_management": [] if (is_ood or offline_host_ambiguous) else recs["cultural_management"],
            "cultural_remedy": "" if (is_ood or offline_host_ambiguous) else ("; ".join(recs["cultural_management"]) if recs["cultural_management"] else ""),
            "organic_remedies": [] if (is_ood or offline_host_ambiguous or is_uncertain_disease) else recs["organic_remedies"],
            "organic_remedy": "" if (is_ood or offline_host_ambiguous or is_uncertain_disease) else ("; ".join(recs["organic_remedies"]) if recs["organic_remedies"] else ""),
            "chemical_remedies": [] if (is_ood or offline_host_ambiguous or is_uncertain_disease) else recs["chemical_remedies"],
            "chemical_treatments_allowed": False if (is_ood or offline_host_ambiguous or is_uncertain_disease) else recs["chemical_treatments_allowed"],
            "chemical_notice": (non_plant_msg if is_ood else (uncertain_msg if offline_host_ambiguous else recs.get("chemical_notice"))),
            "chemical_overview": non_plant_msg if is_ood else (uncertain_msg if offline_host_ambiguous else recs.get("chemical_overview", "")),
            "tank_mix": "N/A" if (is_ood or offline_host_ambiguous or is_uncertain_disease) else recs.get("tank_mix", "N/A"),
            "ornamental_care": recs.get("ornamental_care", {}),
            "orchard_care": recs.get("orchard_care", {}),
            "safety_message": safety_msg,
            "clarification": recs.get("clarification", {"needed": False}),
            "visual_analysis": visual_analysis,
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
            "lesion_metrics": (
                {"affected_area_pct": None, "severity": "None", "measured": False}
                if (is_ood or offline_host_ambiguous)
                else lesion_metrics
            ),
            "contour_overlay": "" if (is_ood or offline_host_ambiguous) else lesion_metrics.get("contour_overlay", ""),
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
