"""
predictor.py - FloraScan AI Two-Tier Hierarchical Inference & Diagnostic Engine

Core Capabilities:
1. Independent per-image inference (no static caching or reused prediction states)
2. Accurate botanical host identification and disease classification
3. Robust Out-of-Distribution (OOD) & non-leaf rejection
4. Precise lesion metrics (prevents healthy leaves from registering false disease symptoms)
5. Comprehensive agronomic descriptions, symptoms, causes, treatments, and prevention guidelines
"""

import os
import json
import time
import torch
import numpy as np

from model import load_checkpoint, MODEL_VERSION
from image_preprocessing import preprocess_image_bytes, calculate_lesion_metrics
from recommendations import get_recommendations, HIGH_CONFIDENCE_THRESHOLD, MODERATE_CONFIDENCE_THRESHOLD

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_DIR, "models", "florascan_model.pth")
CLASS_NAMES_PATH = os.path.join(BASE_DIR, "models", "class_names.json")

# Botanical Host Mapping
BOTANICAL_HOSTS = {
    "Apple": {
        "botanical": "Malus domestica",
        "family": "Rosaceae",
        "category": "PERENNIAL_ORCHARD",
        "common_name": "Apple"
    },
    "Citrus": {
        "botanical": "Citrus spp.",
        "family": "Rutaceae",
        "category": "PERENNIAL_ORCHARD",
        "common_name": "Citrus"
    },
    "Pepper": {
        "botanical": "Capsicum annuum",
        "family": "Solanaceae",
        "category": "FOOD_CROP",
        "common_name": "Bell Pepper"
    },
    "Potato": {
        "botanical": "Solanum tuberosum",
        "family": "Solanaceae",
        "category": "FOOD_CROP",
        "common_name": "Potato"
    },
    "Rose": {
        "botanical": "Rosa spp.",
        "family": "Rosaceae",
        "category": "ORNAMENTAL",
        "common_name": "Rose"
    },
    "Tomato": {
        "botanical": "Solanum lycopersicum",
        "family": "Solanaceae",
        "category": "FOOD_CROP",
        "common_name": "Tomato"
    },
    "Cucumber": {
        "botanical": "Cucumis sativus",
        "family": "Cucurbitaceae",
        "category": "FOOD_CROP",
        "common_name": "Cucumber"
    },
    "Background": {
        "botanical": "Non-crop background specimen",
        "family": "Non-Agricultural",
        "category": "NON_AGRICULTURAL",
        "common_name": "Unrecognized / Background"
    }
}

class FloraScanPredictor:
    def __init__(self, model_path=MODEL_PATH, class_names_path=CLASS_NAMES_PATH):
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.model_path = model_path
        self.class_names_path = class_names_path
        self.model = None
        self.class_names = []
        self.metadata = {}
        self.load_engine()

    def load_engine(self):
        """Loads trained weights and class mappings."""
        if not os.path.exists(self.model_path):
            print(f"[!] Warning: Model checkpoint not found at {self.model_path}.")
            return

        try:
            self.model, self.class_names, self.metadata = load_checkpoint(self.model_path, device=self.device)
            # Warm up PyTorch dispatch kernels
            with torch.inference_mode():
                _ = self.model(torch.zeros(1, 3, 224, 224, device=self.device))
            print(f"[OK] FloraScan Hierarchical Predictor active on {self.device}. Loaded {len(self.class_names)} classes.")
        except Exception as e:
            print(f"[-] Error loading model checkpoint: {e}")

    def is_ready(self):
        return self.model is not None and len(self.class_names) > 0

    def get_host_for_class(self, class_name: str) -> str:
        """Extracts host species from class string (e.g. 'Rose___Black_spot' -> 'Rose')."""
        if "___" in class_name:
            return class_name.split("___")[0]
        return "Background"

    def predict(self, image_bytes: bytes, crop: str = None, clarification_answer: str = None) -> dict:
        """
        Executes Independent Deep Learning Inference:
        1. Decodes and validates uploaded image bytes.
        2. Detects organic leaf presence (rejects non-leaf uploads, text, sky, cars).
        3. Runs MobileNetV3 forward pass yielding authentic softmax probability distribution.
        4. Detects Out-of-Distribution (OOD) background classes.
        5. Performs Bayesian classification and host routing.
        6. Computes accurate lesion metrics (0% for healthy foliage).
        7. Synthesizes complete agronomist recommendations, descriptions, symptoms, causes, treatments, and prevention.
        """
        if not self.is_ready():
            self.load_engine()
            if not self.is_ready():
                return {
                    "error": "Model engine is not ready. Verify models/florascan_model.pth exists.",
                    "status": "error"
                }

        t_overall_start = time.perf_counter()

        # 1. Image Preprocessing & Format Validation
        try:
            preprocessed = preprocess_image_bytes(image_bytes)
        except Exception as e:
            return {
                "error": f"Invalid image upload: {str(e)}",
                "status": "error"
            }

        cv_bgr = preprocessed["cv_bgr"]
        quality = preprocessed["quality"]
        leaf_check = preprocessed["leaf_check"]
        timing_breakdown = preprocessed.get("timing_breakdown", {})
        tensor = preprocessed["tensor"].to(self.device)

        # Severe quality rejection: Unusable blurry or completely black/white image
        if not quality["is_valid"] and quality["score"] < 0.25 and quality.get("laplacian_variance", 0) < 20.0:
            return {
                "prediction": "Image Quality Insufficient",
                "crop": "Unknown",
                "class_key": "insufficient_quality",
                "confidence": 0.0,
                "confidence_percent": 0.0,
                "status": "insufficient_quality",
                "status_code": "insufficient_quality",
                "status_display": "Image quality is insufficient for reliable diagnosis",
                "message": "Image quality is insufficient for reliable diagnosis. Please upload a clear leaf photo.",
                "safety_message": "Image quality is insufficient for reliable diagnosis. Please upload a steady, well-lit photo of an agricultural or garden plant leaf.",
                "is_healthy": False,
                "is_leaf": False,
                "is_ood": True,
                "uncertain": True,
                "severity": "None",
                "affected_area_pct": 0.0,
                "description": "Image quality is insufficient for reliable diagnosis. Foliar disease symptoms cannot be resolved.",
                "symptoms": ["Blurry or blank input", "Lack of leaf structure and contrast"],
                "causes": ["Camera out of focus, motion blur, or non-plant subject"],
                "prevention": ["Hold the camera steady", "Ensure adequate lighting on the leaf surface"],
                "cultural_management": [],
                "cultural_remedy": "",
                "organic_remedies": [],
                "organic_remedy": "",
                "chemical_remedies": [],
                "active_ingredients": [],
                "chemical_treatments_allowed": False,
                "image_quality": quality,
                "issues": quality["issues"],
                "recommendation": "Foliar disease symptoms cannot be resolved. Capture a steady, focused photo under daylight without heavy shadows."
            }

        # 2. Neural Network Forward Pass (Zero-overhead inference_mode)
        t_inf_start = time.perf_counter()
        with torch.inference_mode():
            outputs = self.model(tensor)
            raw_probs = torch.softmax(outputs, dim=1).cpu().numpy()[0]
        t_inf_end = time.perf_counter()

        t_route_start = time.perf_counter()

        # 3. Out-of-Distribution (OOD) & Non-Leaf Detection
        bg_idx = -1
        if "Background___unrecognized" in self.class_names:
            bg_idx = self.class_names.index("Background___unrecognized")

        bg_prob = float(raw_probs[bg_idx]) if bg_idx != -1 else 0.0
        max_prob = float(np.max(raw_probs))

        # Flag as OOD if non-leaf detected by computer vision OR background class dominates
        is_ood = (not leaf_check["is_leaf"]) or (bg_prob > 0.40) or (max_prob < 0.20 and bg_prob > 0.20)

        # 4. Host marginal probability distribution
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
                "confidence_percent": round(h_prob * 100, 2)
            })

        # 5. Global Best Prediction across all classes
        global_best_idx = int(np.argmax(raw_probs))
        global_best_class = self.class_names[global_best_idx]
        global_best_conf = float(raw_probs[global_best_idx])
        global_host = self.get_host_for_class(global_best_class)

        # 6. Host & Class Selection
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
            # Condition within clarified host
            host_classes = [c for c in self.class_names if self.get_host_for_class(c) == selected_host]
            host_indices = [self.class_names.index(c) for c in host_classes]
            cond_probs = raw_probs[host_indices]
            s = float(np.sum(cond_probs))
            if s > 0:
                cond_probs /= s
            best_local_idx = int(np.argmax(cond_probs))
            primary_class_key = host_classes[best_local_idx]
            final_confidence = float(cond_probs[best_local_idx])
        elif crop and crop.lower() not in ["all", "any", "unknown", ""]:
            # Check user selected crop
            matched_host = None
            for h in BOTANICAL_HOSTS:
                if h.lower() == crop.lower():
                    matched_host = h
                    break

            if matched_host:
                # If model is already very confident (> 75%) about a different crop, prioritize truth
                if global_host != matched_host and global_best_conf >= 0.75:
                    selected_host = global_host
                    primary_class_key = global_best_class
                    final_confidence = global_best_conf
                    user_override = False
                else:
                    selected_host = matched_host
                    user_override = True
                    host_classes = [c for c in self.class_names if self.get_host_for_class(c) == selected_host]
                    host_indices = [self.class_names.index(c) for c in host_classes]
                    cond_probs = raw_probs[host_indices]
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
            # Clean auto-detect Bayesian choice
            selected_host = global_host
            primary_class_key = global_best_class
            final_confidence = global_best_conf

        # 7. Assemble Ranked Top Predictions across classes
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
                "confidence_percent": round(conf * 100, 2)
            })

        # 8. Accurate Lesion Metrics Calculation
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

        # 9. Synthesize Agronomic Recommendations, Descriptions, Symptoms, Causes, Treatments & Prevention
        t_recs_start = time.perf_counter()
        recs = get_recommendations(
            predicted_class=primary_class_key,
            confidence=final_confidence,
            top_predictions=top_predictions,
            image_quality=quality,
            morphology=morphology,
            top_hosts=top_hosts,
            is_ood=is_ood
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
            "total_pipeline_ms": round((t_overall_end - t_overall_start) * 1000, 2)
        }

        # 10. Assemble Complete Diagnostic Response Payload
        host_meta = BOTANICAL_HOSTS.get(selected_host, {})
        host_marginal = host_probs.get(selected_host, final_confidence)

        response = {
            "prediction": recs["disease"],
            "disease": recs["disease"],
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
                "user_selected": user_override
            },
            "scientific_name": recs["scientific_name"],
            "severity": lesion_metrics["severity"] if not is_healthy_pred else "None",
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
            "tank_mix": recs.get("tank_mix", "N/A"),
            "ornamental_care": recs.get("ornamental_care", {}),
            "orchard_care": recs.get("orchard_care", {}),
            "safety_message": recs.get("safety_message", ""),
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
                "alignment": morphology_alignment
            },
            "lesion_metrics": lesion_metrics,
            "contour_overlay": lesion_metrics.get("contour_overlay", ""),
            "image_quality": {
                "score": quality["score"],
                "status": quality["status"],
                "laplacian_variance": quality["laplacian_variance"],
                "issues": quality["issues"]
            },
            "timing_profiling_ms": timing_profiling,
            "model_metadata": {
                "model_version": self.metadata.get("model_version", MODEL_VERSION),
                "architecture": "MobileNetV3-Small",
                "total_classes": len(self.class_names),
                "total_hosts": len(BOTANICAL_HOSTS)
            }
        }

        return response


# Global Singleton
_predictor_instance = None

def get_predictor():
    global _predictor_instance
    if _predictor_instance is None:
        _predictor_instance = FloraScanPredictor()
    return _predictor_instance
