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

import gc
import hashlib
import threading
import time
import cv2
import torch
import numpy as np

# Restrict CPU thread pools & disable MKL-DNN workspace arenas to keep container RSS < 512 MB on Render
cv2.setNumThreads(0)
torch.set_num_threads(1)
try:
    torch.set_num_interop_threads(1)
except RuntimeError:
    pass
try:
    torch.backends.mkldnn.enabled = False
except Exception:
    pass

from model import load_checkpoint, MODEL_VERSION
from image_preprocessing import (
    preprocess_image_bytes,
    calculate_lesion_metrics,
    IMAGENET_MEAN,
    IMAGENET_STD,
)
from leaf_detector import detect_leaves
from leaf_segmenter import segment_selected_leaf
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
from description_engine import analyze_leaf_visual_appearance
from species_resolver import resolve_species, log_florascan_trace

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_DIR, "models", "florascan_model.pth")
V2_MODEL_PATH = os.path.join(BASE_DIR, "models", "florascan_v2_multitask.pth")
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
        self.v2_model = None
        self.v2_meta = {}
        self.alt_backbone = None
        self._last_image_hash = None
        self._infer_lock = threading.Lock()
        self.load_engine()

    def load_engine(self):
        """Loads trained weights and class mappings."""
        if not os.path.exists(self.model_path):
            print(f"[!] Warning: Model checkpoint not found at {self.model_path}.")
            return

        with self._infer_lock:
            if self.model is not None and len(self.class_names) > 0:
                return
            try:
                self.model, self.class_names, self.metadata = load_checkpoint(
                    self.model_path, device=self.device
                )
                with torch.inference_mode():
                    dummy = torch.zeros(1, 3, 224, 224, device=self.device)
                    _ = self.model(dummy)
                    del dummy, _
                gc.collect()
                self._load_v2_engine_unlocked()
                self._load_alt_backbone_unlocked()
                print(
                    f"[OK] FloraScan Hierarchical Predictor active on {self.device}. "
                    f"Loaded {len(self.class_names)} classes."
                )
            except Exception as e:
                print(f"[-] Error loading model checkpoint: {e}")

    def _load_v2_engine_unlocked(self):
        """Optionally loads calibrated v2 38-species multi-task checkpoint for offline species + OOD checks."""
        if os.getenv("DISABLE_V2_MODEL") == "1" or not os.path.isfile(V2_MODEL_PATH):
            return
        try:
            from train_v2 import MultiTaskFloraModel
            ckpt = torch.load(V2_MODEL_PATH, map_location=self.device, weights_only=False)
            sp_names = ckpt["species_names"]
            dis_names = ckpt["disease_names"]
            m2 = MultiTaskFloraModel(len(sp_names), len(dis_names), pretrained=False).to(self.device)
            m2.load_state_dict(ckpt["state_dict"])
            m2.eval()
            self.v2_model = m2
            self.v2_meta = {
                "model_version": ckpt.get("model_version", "FloraScan-MultiTask-MobileNetV3-v2.0"),
                "species_names": sp_names,
                "disease_names": dis_names,
                "supported_disease_species": set(ckpt.get("supported_disease_species", [])),
                "species_temperature": float(ckpt.get("species_temperature", 1.0)),
                "disease_temperature": float(ckpt.get("disease_temperature", 1.0)),
                "species_centroids": ckpt.get("species_centroids"),
                "ood_cosine_threshold": float(ckpt.get("ood_cosine_threshold", 0.45)),
            }
            print(f"[OK] FloraScan v2 multi-task probe loaded ({len(sp_names)} species, {len(dis_names)} diseases).")
        except Exception as exc:
            print(f"[!] Optional v2 multi-task probe skipped: {exc}")

    def _load_alt_backbone_unlocked(self):
        """Feature-flagged loader for permissively licensed BSD-3 agricultural backbone checkpoints."""
        try:
            from leafvision_predictor import is_alt_backbone_enabled, get_alt_backbone_predictor
            if not is_alt_backbone_enabled():
                return
            alt = get_alt_backbone_predictor()
            if alt.load():
                self.alt_backbone = alt
                print(f"[OK] Feature-flagged BSD-3 backbone loaded: {alt.arch} ({alt.meta.get('license')}).")
        except Exception as exc:
            print(f"[!] Optional BSD-3 agricultural backbone skipped: {exc}")

    def _run_v2_species_probe(self, input_tensor: torch.Tensor):
        if self.v2_model is None or not self.v2_meta:
            return None
        with torch.inference_mode():
            sp_logits, dis_logits, emb = self.v2_model(input_tensor.to(self.device))
            sp_probs = torch.softmax(sp_logits / max(0.1, self.v2_meta["species_temperature"]), dim=1).cpu().numpy()[0]
            dis_probs = torch.softmax(dis_logits / max(0.1, self.v2_meta["disease_temperature"]), dim=1).cpu().numpy()[0]
            emb_norm = torch.nn.functional.normalize(emb, dim=1).cpu().numpy()[0]

        sp_order = np.argsort(-sp_probs)[:5]
        top_species = [
            {
                "species": self.v2_meta["species_names"][int(i)],
                "confidence": round(float(sp_probs[int(i)]), 4),
            }
            for i in sp_order
        ]
        dis_order = np.argsort(-dis_probs)[:5]
        top_diseases = []
        for i in dis_order:
            raw_d = self.v2_meta["disease_names"][int(i)]
            d_sp, d_name = [x.strip() for x in raw_d.split(" | ", 1)] if " | " in raw_d else ("Plant", raw_d)
            top_diseases.append({
                "raw_label": raw_d,
                "species": d_sp,
                "disease": d_name,
                "confidence": round(float(dis_probs[int(i)]), 4),
                "source": self.v2_meta["model_version"],
            })

        sp_idx = int(sp_order[0])
        sp_name = self.v2_meta["species_names"][sp_idx]
        dis_idx = int(dis_order[0])
        dis_name = self.v2_meta["disease_names"][dis_idx]
        centroids = self.v2_meta.get("species_centroids")
        cos_sim = float(np.max(centroids @ emb_norm)) if centroids is not None else 1.0
        ood_thr = self.v2_meta["ood_threshold"] if "ood_threshold" in self.v2_meta else self.v2_meta["ood_cosine_threshold"]
        return {
            "model_version": self.v2_meta["model_version"],
            "species": sp_name,
            "species_confidence": round(float(sp_probs[sp_idx]), 4),
            "top_species": top_species,
            "disease_raw": dis_name,
            "disease_confidence": round(float(dis_probs[dis_idx]), 4),
            "top_diseases": top_diseases,
            "cosine_similarity": round(cos_sim, 4),
            "ood_threshold": ood_thr,
            "in_distribution": bool(cos_sim >= ood_thr),
            "is_v1_disease_host": sp_name in BOTANICAL_HOSTS and sp_name != "Cucumber",
        }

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
            "species_resolution": {
                "status": "invalid_image",
                "identification_status": "invalid_image",
                "resolved_species": None,
                "resolved_species_profile": None,
                "canonical_species": None,
                "alternative_predictions": [],
                "requires_manual_verification": True,
                "taxonomy_verified": False,
                "cnn_prediction": None,
                "v2_prediction": None,
                "gemini_prediction": None,
                "agreement": False,
                "reason": msg,
                "disease_analysis_allowed": False,
            },
            "identification_status": "invalid_image",
            "resolved_species": None,
            "alternative_predictions": [],
            "requires_manual_verification": True,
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
        cv_bgr=None,
        cv_det: dict = None,
        seg_res: dict = None,
        offline_model_info: dict = None,
        species_resolution: dict = None,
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
        sr_profile = (species_resolution or {}).get("resolved_species_profile")
        if sr_profile and not status_override:
            plant_name = sr_profile["common_name"]
            plant_sci = sr_profile["scientific_name"]
            plant_genus = sr_profile.get("genus", "Unconfirmed")
            plant_family = sr_profile.get("family", "Unconfirmed")
            category = sr_profile.get("category", "Plant Specimen")
        elif status_override == "uncertain":
            plant_name = "Uncertain Plant"
            plant_sci = "Unconfirmed"
            plant_genus = "Unconfirmed"
            plant_family = "Unconfirmed"
            category = "Unconfirmed"
        else:
            plant_name = (crop_override or vision.get("plant_common_name") or "Unknown Plant").strip()
            plant_sci = (vision.get("plant_scientific_name") or "Unconfirmed").strip()
            plant_genus = (vision.get("plant_genus") or "Unconfirmed").strip()
            plant_family = (vision.get("plant_family") or "Unconfirmed").strip()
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
            or plant_name.lower() in ("unknown", "unknown plant", "uncertain plant", "unidentified", "unrecognized", "n/a", "")
        )

        # Determine exact status, display message, and category flags
        if status_override:
            status = status_override
            display_msg = message_override or suitability_reason or uncertainty_reason
            if status == "uncertain" and not crop_override:
                plant_name = "Uncertain Plant"
                plant_sci = "Unconfirmed"
                plant_genus = "Unconfirmed"
                plant_family = "Unconfirmed"
                category = "Unconfirmed"
                status_display = "Plant Identification Uncertain"
            elif status == "uncertain":
                status_display = "Plant Identified — Disease Diagnosis Uncertain"
            else:
                status_display = "Plant Identified — Disease Classification Unavailable"
        elif p_det == "no" or ctype == "non_plant":
            status = "non_plant"
            plant_name = "No Plant Detected"
            plant_sci = "N/A"
            plant_genus = "N/A"
            plant_family = "Non-Plant"
            category = "Non-Plant"
            display_msg = "No identifiable plant detected. Please upload a clear plant image."
            status_display = "Non-Plant Image Detected"
        elif vision.get("conflicting_views_detected"):
            status = "uncertain"
            plant_name = "Conflicting Plant Views"
            plant_sci = "Unconfirmed"
            plant_genus = "Unconfirmed"
            plant_family = "Unconfirmed"
            category = "Unconfirmed"
            display_msg = "Uploaded images appear to show different plant species. Please ensure all photos belong to the same specimen."
            status_display = "Conflicting Multi-Image Views Detected"
        elif ctype == "multiple_plants":
            status = "uncertain"
            plant_name = "Multiple Plants"
            plant_sci = "Unconfirmed"
            plant_genus = "Unconfirmed"
            plant_family = "Unconfirmed"
            category = "Unconfirmed"
            display_msg = "Multiple distinct plants detected in one image. Please upload a clear close-up of a single plant or leaf."
            status_display = "Multiple Plants Detected"
        elif plant_unknown:
            status = "uncertain"
            plant_name = "Uncertain Plant"
            plant_sci = "Unconfirmed"
            plant_genus = "Unconfirmed"
            plant_family = "Unconfirmed"
            category = "Unconfirmed"
            display_msg = (
                (characteristics or uncertainty_reason)
                or "Unable to confirm plant species. Please upload a clearer plant image."
            )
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
            display_msg = "Visible symptoms were analyzed, but a reliable disease classification is not available for this plant species."
            status_display = "Plant Identified — Disease Classification Unavailable"

        # Compute real OpenCV lesion & symptom measurements whenever a leaf is visible (never invent percentages)
        is_non_plant = status == "non_plant"
        det_info = cv_det or {}
        seg_info = seg_res or {}
        if cv_bgr is not None and not is_non_plant and (ctype == "leaf" or det_info.get("leaf_detected")):
            mask_q = seg_info.get("quality_score") if seg_info else (0.0 if not det_info.get("leaf_detected") else None)
            lesion_metrics = calculate_lesion_metrics(
                cv_bgr,
                is_healthy=False,
                leaf_mask_u8=seg_info.get("mask_u8"),
                mask_quality_score=mask_q,
            )
            lesion_metrics["measured"] = bool(lesion_metrics.get("affected_area_reliable"))
        else:
            lesion_metrics = {"affected_area_pct": None, "affected_area_reliable": False, "severity": "Not Assessed", "measured": False, "contour_overlay": ""}

        cv_obs = (
            analyze_leaf_visual_appearance(cv_bgr, leaf_mask_u8=seg_info.get("mask_u8"), lesion_metrics=lesion_metrics)
            if (cv_bgr is not None and not is_non_plant)
            else {"leaf_color": None, "leaf_shape": None, "visible_features": [], "cv_symptom_flags": []}
        )

        vis_sym = dict(vision.get("visual_symptoms") or {})
        obs_list = list(vision.get("observed_symptoms") or [])
        spot_cnt = int(lesion_metrics.get("spot_count") or 0)
        area_pct = lesion_metrics.get("affected_area_pct")
        morph = lesion_metrics.get("morphology") or {}
        if spot_cnt > 0 and area_pct is not None and area_pct > 0:
            cv_sym_note = f"OpenCV detected ~{spot_cnt} discrete discolored/necrotic regions covering ~{area_pct}% of the segmented leaf blade."
            if cv_sym_note not in obs_list:
                obs_list.append(cv_sym_note)
            if not vis_sym.get("spots_present") and int(lesion_metrics.get("dark_lesion_pixels") or 0) > 40:
                vis_sym["spots_present"] = True
            if (vis_sym.get("spot_color") in (None, "", "unspecified")) and int(lesion_metrics.get("dark_lesion_pixels") or 0) > 40:
                vis_sym["spot_color"] = "dark brown to black"
            if vis_sym.get("distribution") in (None, "", "unspecified"):
                vis_sym["distribution"] = f"{spot_cnt} scattered regions ({morph.get('pattern_display', 'irregular').lower()})"
        elif not vis_sym.get("description"):
            vis_sym["description"] = characteristics or display_msg

        poss_cond = list(vision.get("possible_conditions") or [])
        alt_expl = list(vision.get("alternative_explanations") or [])
        if status == "unsupported_species" and not obs_list and vis_sym.get("description"):
            obs_list.append(vis_sym["description"])

        disagreement = offline_disagreement or {"detected": False}
        safety_parts = [display_msg]
        if suitability_reason and suitability_reason not in display_msg and status in ("leaf_required", "identification_only"):
            safety_parts.append(suitability_reason)
        if disagreement.get("detected") and disagreement.get("message") and disagreement["message"] not in display_msg:
            safety_parts.append(disagreement["message"])

        visual_analysis = {
            "image_content_type": ctype,
            "plant_detected": p_det,
            "plant_category": category,
            "leaf_color": vision.get("leaf_color") or cv_obs.get("leaf_color"),
            "leaf_shape": vision.get("leaf_shape") or cv_obs.get("leaf_shape"),
            "visible_characteristics": characteristics,
            "visual_symptoms": vis_sym,
            "possible_conditions": poss_cond,
            "supporting_evidence": vision.get("supporting_evidence", ""),
            "alternative_explanations": alt_expl,
            "identification_uncertainty": uncertainty,
            "uncertainty_reason": uncertainty_reason,
            "suitable_for_disease_diagnosis": bool(suitable and not is_non_plant),
            "suitability_reason": suitability_reason or display_msg,
            "identification_source": vision.get("identification_source", "Gemini Vision"),
            "offline_vision_disagreement": disagreement,
        }

        from compatibility_engine import analyze_non_infectious_differentials, normalize_disease_name

        sr_block = species_resolution or {}
        v2_pred_block = sr_block.get("v2_prediction") or {}
        dis_cands = []
        for vd in (v2_pred_block.get("top_diseases") or [])[:4]:
            if plant_name not in ("Uncertain Plant", "No Plant Detected") and vd.get("species") not in (plant_name, None):
                continue
            dis_cands.append({
                "disease": normalize_disease_name(vd.get("disease"), species_hint=plant_name),
                "species": vd.get("species"),
                "confidence": vd.get("confidence"),
                "source": "FloraScan-v2 CNN",
            })
        for pc in poss_cond[:3]:
            dis_cands.append({"disease": pc, "species": plant_name, "confidence": None, "source": "Visual AI"})
        ab_diffs = analyze_non_infectious_differentials(lesion_metrics, cv_obs, vision)
        alt_expl = list(dict.fromkeys(alt_expl + [a for a in ab_diffs if a not in alt_expl]))
        dis_status_str = "INVALID" if is_non_plant else ("UNCERTAIN" if not dis_cands else "PROBABLE")

        off_info = offline_model_info or {
            "supported": bool(matched_host),
            "prediction_usable": False,
            "message": "Species not supported by the current offline classification model." if not matched_host else "CNN prediction bypassed in visual mode.",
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
                "genus": plant_genus,
                "family": "Unconfirmed" if (plant_unknown or status == "uncertain") else (plant_family if plant_family not in ("", "Unconfirmed") else category),
                "category": category,
                "confidence": vision.get("calibrated_species_confidence") if isinstance(vision.get("calibrated_species_confidence"), float) else None,
                "confidence_percent": round(float(vision["calibrated_species_confidence"]) * 100, 2) if isinstance(vision.get("calibrated_species_confidence"), float) else None,
                "uncertainty": uncertainty,
                "source": vision.get("identification_source", "Gemini Vision"),
                "user_selected": False,
            },
            "scientific_name": plant_sci,
            "severity": lesion_metrics.get("severity", "Not Assessed"),
            "affected_area_pct": lesion_metrics.get("affected_area_pct"),
            "description": vis_sym.get("description") or characteristics or display_msg,
            "symptoms": obs_list,
            "visual_symptoms": vis_sym,
            "possible_conditions": poss_cond,
            "alternative_explanations": alt_expl,
            "offline_model": off_info,
            "causes": display_msg,
            "prevention": [],
            "cultural_management": [],
            "cultural_remedy": "",
            "organic_remedies": [],
            "organic_remedy": "",
            "chemical_remedies": [],
            "chemical_treatments_allowed": False,
            "chemical_notice": (
                "No chemical prescription generated because validated species-level disease classification is unavailable."
            ),
            "chemical_overview": display_msg,
            "tank_mix": "N/A",
            "safety_message": " ".join(p for p in safety_parts if p),
            "clarification": {"needed": False},
            "visual_analysis": visual_analysis,
            "top_hosts": top_hosts[:3],
            "top_predictions": top_predictions[:5],
            "morphology": {
                "pattern": morph.get("pattern", "not_assessed"),
                "pattern_display": morph.get("pattern_display", f"Visual Content: {ctype.replace('_', ' ').title()}"),
                "diagnostic_note": morph.get("diagnostic_note") or vis_sym.get("description") or characteristics or display_msg,
                "alignment": "neutral",
            },
            "lesion_metrics": lesion_metrics,
            "cv_observations": cv_obs,
            "contour_overlay": lesion_metrics.get("contour_overlay", ""),
            "species_resolution": species_resolution,
            "identification_status": (species_resolution or {}).get("identification_status") or ("invalid_image" if is_non_plant else status),
            "species_status": (species_resolution or {}).get("species_status") or ("INVALID" if is_non_plant else "UNCERTAIN"),
            "species_candidates": (species_resolution or {}).get("species_candidates", []),
            "disease_status": dis_status_str,
            "disease_candidates": dis_cands[:5],
            "model_evidence": (species_resolution or {}).get("model_evidence", {}),
            "verification_required": bool((species_resolution or {}).get("requires_manual_verification", status in ("uncertain", "unsupported_species", "leaf_required"))),
            "uncertainty_reason": (species_resolution or {}).get("reason") or uncertainty_reason or display_msg,
            "resolved_species": (species_resolution or {}).get("resolved_species_profile"),
            "alternative_predictions": (species_resolution or {}).get("alternative_predictions", []),
            "requires_manual_verification": bool((species_resolution or {}).get("requires_manual_verification", status == "uncertain")),
            "image_quality": quality,
            "timing_profiling_ms": timing_profiling,
            "model_metadata": {
                "model_version": f"{MODEL_VERSION} + Botanical Vision",
                "architecture": "MobileNetV3-Small + Gemini Visual Understanding",
                "total_classes": len(self.class_names),
                "total_hosts": len(BOTANICAL_HOSTS),
            },
        }

    def _tensor_from_bgr(self, cv_bgr):
        """Encodes a BGR crop using identical 224x224 ImageNet normalization as training."""
        img = cv2.resize(cv_bgr, (224, 224), interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        mean = np.array(IMAGENET_MEAN, dtype=np.float32)
        std = np.array(IMAGENET_STD, dtype=np.float32)
        norm = (rgb - mean) / std
        return torch.from_numpy(norm.transpose(2, 0, 1)).unsqueeze(0).float().to(self.device)

    @staticmethod
    def _attach_segmentation_fields(result: dict, cv_det: dict = None, seg_res: dict = None) -> dict:
        """Attaches Part 19 leaf localization, segmentation quality, and safe preview data URLs."""
        det = cv_det or {}
        seg = seg_res or {}
        leaf_detected = bool(det.get("leaf_detected", result.get("is_leaf", False)))
        leaf_count = int(det.get("leaf_count", 0))
        sel_id = det.get("selected_leaf_id")
        candidates = [
            {
                "leaf_id": c["leaf_id"],
                "label": c.get("label", "leaf"),
                "score": c["score"],
                "area_pct": c["area_pct"],
                "bbox_norm": c.get("bbox_norm"),
                "selected": c["leaf_id"] == sel_id,
            }
            for c in det.get("candidates", [])
        ]

        warnings = list(result.get("warnings") or [])
        if leaf_count > 1:
            warnings.append(f"{leaf_count} leaves detected — select another highlighted leaf if you want to isolate a different specimen.")
        seg_status = seg.get("segmentation_status", "skipped" if not leaf_detected else "failed")
        seg_qual = seg.get("segmentation_quality", "none")
        if leaf_detected and seg_status == "failed":
            warnings.append("Leaf segmentation boundary confidence is low; upload a clearer single-leaf close-up if diagnosis seems off.")

        result["leaf_detected"] = leaf_detected
        result["detection_status"] = det.get("detection_status", "detected" if leaf_detected else "not_detected")
        result["detection_confidence"] = det.get("detection_confidence", round(float(det["selected_candidate"]["score"]), 4) if det.get("selected_candidate") else 0.0)
        result["leaf_count"] = leaf_count
        result["selected_leaf_id"] = sel_id
        result["leaf_candidates"] = candidates
        result["segmentation_status"] = seg_status
        result["segmentation_quality"] = seg_qual
        result["segmentation_quality_score"] = seg.get("quality_score", 0.0)
        result["warnings"] = warnings
        lm = result.get("lesion_metrics") or {}
        result["images"] = {
            "detection_overlay": det.get("detection_overlay", ""),
            "binary_mask": seg.get("binary_mask_b64", ""),
            "isolated_leaf_png": seg.get("isolated_leaf_png_b64", ""),
            "cropped_leaf": seg.get("cropped_leaf_b64", ""),
            "leaf_mask": lm.get("leaf_mask_b64", seg.get("binary_mask_b64", "")),
            "lesion_mask": lm.get("lesion_mask_b64", ""),
        }
        return result

    def predict(
        self,
        image_bytes: bytes,
        crop: str = None,
        clarification_answer: str = None,
        skip_vision: bool = False,
        request_id: str = None,
        filename: str = None,
        extra_images: list = None,
        selected_leaf_id: int = None,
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
            extra_images=extra_images,
            selected_leaf_id=selected_leaf_id,
        )
        result["request_id"] = req_id
        result["scan_id"] = req_id
        result["vision_status"] = vision_status.get("reason", "unknown")
        result["vision_available"] = bool(debug_trace.get("vision_used", False))
        if debug_trace.get("alt_backbone_probe") and isinstance(result.get("model_evidence"), dict):
            result["model_evidence"] = {**result["model_evidence"], "efficientnet_b0_gpu": debug_trace["alt_backbone_probe"]}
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
        extra_images: list = None,
        selected_leaf_id: int = None,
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
        with self._infer_lock, torch.inference_mode():
            outputs = self.model(tensor)
            raw_probs = torch.softmax(outputs, dim=1).cpu().numpy()[0]
            v2_probe = self._run_v2_species_probe(tensor)
            del outputs, tensor
        alt_probe = None
        if self.alt_backbone is not None and self.alt_backbone.is_ready():
            try:
                alt_probe = self.alt_backbone.predict(cv_bgr)
                debug_trace["alt_backbone_probe"] = {
                    k: alt_probe.get(k)
                    for k in ("model_version", "species", "raw_species", "species_confidence", "species_uncertain", "disease", "disease_confidence", "health_status", "health_confidence", "cosine_similarity", "ood_threshold", "is_ood")
                }
                if (
                    alt_probe.get("ready")
                    and not alt_probe.get("is_ood")
                    and float(alt_probe.get("species_confidence") or 0.0) >= 0.45
                ):
                    # Promote v1.1 EfficientNet-B0 38-species probe directly (works with or without legacy v2)
                    if v2_probe is not None:
                        debug_trace["v2_probe_raw"] = v2_probe
                    v2_probe = {
                        "model_version": alt_probe["model_version"],
                        "species": alt_probe["raw_species"],
                        "species_confidence": alt_probe["species_confidence"],
                        "top_species": alt_probe["top_species"],
                        "disease_raw": alt_probe["disease_raw"],
                        "disease_confidence": alt_probe["disease_confidence"],
                        "top_diseases": alt_probe["top_diseases"],
                        "health_status": alt_probe["health_status"],
                        "health_confidence": alt_probe["health_confidence"],
                        "cosine_similarity": alt_probe["cosine_similarity"],
                        "ood_threshold": alt_probe["ood_threshold"],
                        "in_distribution": True,
                        "is_v1_disease_host": alt_probe["is_v1_disease_host"],
                    }
            except Exception as exc:
                debug_trace["alt_backbone_error"] = str(exc)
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

        # 4. Multimodal Vision Botanical Identification (Task 1 & Optional Multi-View Inspection)
        extra_views = []
        for idx_ev, item_ev in enumerate((extra_images or [])[:3], 1):
            ev_organ = item_ev.get("organ", f"view_{idx_ev}") if isinstance(item_ev, dict) else f"view_{idx_ev}"
            ev_bytes = item_ev.get("bytes") if isinstance(item_ev, dict) else item_ev
            if ev_bytes:
                try:
                    ev_prep = preprocess_image_bytes(ev_bytes)
                    extra_views.append({"organ": ev_organ, "bgr": ev_prep["cv_bgr"]})
                except Exception:
                    pass
        debug_trace["views_submitted"] = 1 + len(extra_views)

        vision = None
        if skip_vision:
            vision_status["reason"] = "skipped"
        elif clarification_answer:
            vision_status["reason"] = "clarification_override"
        else:
            vision = identify_plant_and_disease_with_vision(
                cv_bgr, crop_hint=crop, status_out=vision_status, extra_views=extra_views
            )
        debug_trace["vision_used"] = vision is not None
        debug_trace["vision_status"] = vision_status.get("reason", "unknown")

        # 4b. Dedicated Leaf Detection & Symptom-Preserving Segmentation (Phases 2-3)
        t_cv_start = time.perf_counter()
        leaf_hint = (vision.get("plant_detected") != "no") if vision is not None else bool(leaf_check["is_leaf"])
        if vision is not None and vision.get("image_content_type") == "non_plant":
            leaf_hint = False
        cv_det = detect_leaves(
            cv_bgr,
            vision_boxes=(vision or {}).get("leaf_boxes"),
            selected_leaf_id=selected_leaf_id,
            leaf_hint_is_plant=leaf_hint,
        )
        seg_res = (
            segment_selected_leaf(cv_bgr, cv_det["selected_candidate"]["bbox"])
            if cv_det["leaf_detected"] and cv_det["selected_candidate"]
            else {}
        )
        t_cv_ms = round((time.perf_counter() - t_cv_start) * 1000, 2)
        debug_trace["leaf_cv_ms"] = t_cv_ms
        debug_trace["leaf_count"] = cv_det["leaf_count"]

        # Re-run v2 on leaf-cropped ROI when background occupies substantial frame, and re-run v1 when multi-leaf/selected leaf isolated
        sel_area_pct = float((cv_det.get("selected_candidate") or {}).get("area_pct") or 100.0)
        should_crop_v1 = (cv_det["leaf_count"] > 1 or selected_leaf_id is not None) and seg_res.get("cropped_bgr") is not None and seg_res.get("segmentation_status") == "success"
        should_crop_v2 = (self.v2_model is not None) and cv_det["leaf_detected"] and seg_res.get("cropped_bgr") is not None and (should_crop_v1 or sel_area_pct < 74.0)
        if should_crop_v1 or should_crop_v2:
            with self._infer_lock, torch.inference_mode():
                crop_tensor = self._tensor_from_bgr(seg_res["cropped_bgr"])
                if should_crop_v2:
                    crop_v2 = self._run_v2_species_probe(crop_tensor)
                    if crop_v2 and (
                        v2_probe is None
                        or (crop_v2["cosine_similarity"] >= v2_probe["cosine_similarity"] - 0.02 and crop_v2["species_confidence"] > v2_probe["species_confidence"])
                    ):
                        crop_v2["crop_refined"] = True
                        v2_probe = crop_v2
                if should_crop_v1:
                    outputs = self.model(crop_tensor)
                    raw_probs = torch.softmax(outputs, dim=1).cpu().numpy()[0]
                    del outputs
                del crop_tensor
            if should_crop_v1:
                host_probs = {}
                for idx, cname in enumerate(self.class_names):
                    host = self.get_host_for_class(cname)
                    host_probs[host] = host_probs.get(host, 0.0) + float(raw_probs[idx])
                sorted_hosts = sorted(host_probs.items(), key=lambda x: x[1], reverse=True)
                top_hosts = [
                    {
                        "host": h_name,
                        "botanical_name": BOTANICAL_HOSTS.get(h_name, {}).get("botanical", "N/A"),
                        "category": BOTANICAL_HOSTS.get(h_name, {}).get("category", "FOOD_CROP"),
                        "confidence": round(h_prob, 4),
                        "confidence_percent": round(h_prob * 100, 2),
                    }
                    for h_name, h_prob in sorted_hosts
                ]

        # Extract lesion/morphology context for species-disease compatibility fusion
        lm_preview = (
            calculate_lesion_metrics(
                cv_bgr,
                is_healthy=False,
                leaf_mask_u8=seg_res.get("mask_u8"),
                mask_quality_score=seg_res.get("quality_score"),
            )
            if cv_det["leaf_detected"]
            else {}
        )
        morph_preview = lm_preview.get("morphology") if isinstance(lm_preview, dict) else None

        # 5. Vision-led Stage A (Visual Content Understanding) -> Stage B (Conditioned Disease CNN)
        vision_disagreement = {"detected": False}
        if vision is not None:
            t_route_end = time.perf_counter()
            t_overall_end = time.perf_counter()
            timing_profiling = {
                "image_decode_and_resize_ms": timing_breakdown.get("image_decode_and_resize_ms", 0.0),
                "quality_screening_ms": timing_breakdown.get("quality_screening_ms", 0.0),
                "tensor_normalization_ms": timing_breakdown.get("tensor_normalization_ms", 0.0),
                "leaf_detection_and_seg_ms": t_cv_ms,
                "neural_inference_ms": round((t_inf_end - t_inf_start) * 1000, 2),
                "hierarchical_routing_ms": round((t_route_end - t_route_start) * 1000, 2),
                "total_pipeline_ms": round((t_overall_end - t_overall_start) * 1000, 2),
            }

            # Reject severely blurry / unusable uploads flagged by Vision + Quality check
            if vision.get("is_blurry_or_unusable") and (quality["score"] < 0.65 or vision.get("identification_uncertainty") == "high"):
                q_rej = self._build_quality_rejection(
                    quality,
                    custom_message=vision.get("visible_characteristics")
                    or vision.get("uncertainty_reason")
                    or "The uploaded image is too blurry or dark for reliable identification. Please upload a clearer photo.",
                )
                q_rej["timing_profiling_ms"] = timing_profiling
                return self._attach_segmentation_fields(q_rej, cv_det, seg_res)

            if vision.get("plant_detected") != "yes" or vision.get("image_content_type") in ("non_plant", "multiple_plants"):
                sr_non_plant = resolve_species(
                    quality_valid=True,
                    leaf_detected=cv_det["leaf_detected"],
                    top_hosts=top_hosts,
                    host_probs=host_probs,
                    vision=vision,
                    v2_probe=v2_probe,
                    morphology=morph_preview,
                    lesion_metrics=lm_preview,
                )
                log_florascan_trace(f"{img_w}x{img_h}", True, cv_det["leaf_detected"], seg_res.get("segmentation_status", "skipped"), self.metadata.get("model_version", MODEL_VERSION), top_predictions, sr_non_plant, None, "Partial report")
                return self._attach_segmentation_fields(
                    self._build_visual_mode_response(
                        vision=vision,
                        quality=quality,
                        top_hosts=top_hosts,
                        top_predictions=top_predictions,
                        timing_profiling=timing_profiling,
                        cv_bgr=cv_bgr,
                        cv_det=cv_det,
                        seg_res=seg_res,
                        species_resolution=sr_non_plant,
                    ),
                    cv_det,
                    seg_res,
                )

            # Recover species ID via trained CNN / v2 38-species probe when Gemini sees a leaf but marks species high-uncertainty/Unknown
            v_name_l = str(vision.get("plant_common_name") or "").strip().lower()
            v_uncertain_species = (
                vision.get("image_content_type") == "uncertain"
                or vision.get("identification_uncertainty") == "high"
                or v_name_l in ("unknown", "unknown plant", "unidentified", "unrecognized", "n/a", "")
            )
            if v_uncertain_species:
                top_h_name = top_hosts[0]["host"] if top_hosts else "Background"
                top_h_conf = top_hosts[0]["confidence"] if top_hosts else 0.0
                v2_ok = bool(v2_probe and v2_probe.get("cosine_similarity", 0.0) >= v2_probe.get("ood_threshold", 0.99) and v2_probe.get("species") not in ("Background", None))
                # Only trust v1 supported host if v2 agrees (or v2 is absent & v1 >= 0.85) to prevent OOD forcing
                if (
                    top_h_name != "Background"
                    and top_h_conf >= 0.70
                    and ((v2_ok and v2_probe.get("species") == top_h_name) or (v2_probe is None and top_h_conf >= 0.85))
                ):
                    vision = dict(vision)
                    vision["plant_common_name"] = top_h_name
                    vision["plant_scientific_name"] = BOTANICAL_HOSTS.get(top_h_name, {}).get("botanical", "Unconfirmed")
                    vision["identification_uncertainty"] = "moderate"
                    vision["identification_source"] = "PyTorch CNN + Visual Leaf Check"
                    if not vision.get("is_blurry_or_unusable"):
                        vision["suitable_for_disease_diagnosis"] = True
                elif v2_ok and v2_probe.get("species_confidence", 0.0) >= 0.50:
                    vision = dict(vision)
                    vision["plant_common_name"] = v2_probe["species"]
                    vision["identification_uncertainty"] = "moderate"
                    vision["identification_source"] = f"Offline CNN ({v2_probe['model_version']}) + Visual Check"
                    if not vision.get("is_blurry_or_unusable") and (vision.get("image_content_type") == "leaf" or cv_det.get("leaf_detected")):
                        vision["suitable_for_disease_diagnosis"] = True
                else:
                    sr_unknown = resolve_species(
                        quality_valid=True,
                        leaf_detected=cv_det["leaf_detected"],
                        top_hosts=top_hosts,
                        host_probs=host_probs,
                        vision=vision,
                        v2_probe=v2_probe,
                        morphology=morph_preview,
                        lesion_metrics=lm_preview,
                    )
                    if sr_unknown.get("status") in ("verified", "probable", "unsupported") and sr_unknown.get("resolved_species"):
                        prof_rescued = sr_unknown.get("resolved_species_profile") or {}
                        vision = dict(vision)
                        vision["plant_common_name"] = sr_unknown["resolved_species"]
                        vision["plant_scientific_name"] = prof_rescued.get("scientific_name", "Unconfirmed")
                        vision["plant_genus"] = prof_rescued.get("genus", "Unconfirmed")
                        vision["plant_family"] = prof_rescued.get("family", "Unconfirmed")
                        vision["identification_uncertainty"] = "moderate"
                        vision["identification_source"] = "Multi-Model Fusion (Visual + FloraScan-v2 + Compatibility)"
                        if not vision.get("is_blurry_or_unusable") and (vision.get("image_content_type") == "leaf" or cv_det.get("leaf_detected")):
                            vision["suitable_for_disease_diagnosis"] = True
                    else:
                        log_florascan_trace(f"{img_w}x{img_h}", True, cv_det["leaf_detected"], seg_res.get("segmentation_status", "skipped"), self.metadata.get("model_version", MODEL_VERSION), top_predictions, sr_unknown, None, "Partial report")
                        return self._attach_segmentation_fields(
                            self._build_visual_mode_response(
                                vision=vision,
                                quality=quality,
                                top_hosts=top_hosts,
                                top_predictions=top_predictions,
                                timing_profiling=timing_profiling,
                                cv_bgr=cv_bgr,
                                cv_det=cv_det,
                                seg_res=seg_res,
                                offline_model_info={
                                    "supported": True,
                                    "prediction_usable": False,
                                    "message": "Species could not be confirmed across Vision and offline classifiers.",
                                },
                                species_resolution=sr_unknown,
                            ),
                            cv_det,
                            seg_res,
                        )

            offline_host = top_hosts[0]["host"] if top_hosts else "Background"
            offline_host_conf = top_hosts[0]["confidence_percent"] if top_hosts else 0.0
            matched_host = resolve_supported_host(vision.get("plant_common_name", ""))
            sr = resolve_species(
                quality_valid=True,
                leaf_detected=cv_det["leaf_detected"],
                top_hosts=top_hosts,
                host_probs=host_probs,
                vision=vision,
                matched_host=matched_host,
                v2_probe=v2_probe,
                morphology=morph_preview,
                lesion_metrics=lm_preview,
            )

            # Mode 1 only when species is unsupported (e.g. Mango, Hibiscus, Neem):
            # NEVER surface forced 6-crop CNN guess (e.g. Citrus 83.7%) as valid evidence!
            if not matched_host:
                off_info = {
                    "supported": False,
                    "prediction_usable": False,
                    "message": "Species not supported by the current offline classification model.",
                }
                log_florascan_trace(f"{img_w}x{img_h}", True, cv_det["leaf_detected"], seg_res.get("segmentation_status", "skipped"), self.metadata.get("model_version", MODEL_VERSION), top_predictions, sr, None, "Partial report")
                return self._attach_segmentation_fields(
                    self._build_visual_mode_response(
                        vision=vision,
                        quality=quality,
                        top_hosts=top_hosts,
                        top_predictions=top_predictions,
                        timing_profiling=timing_profiling,
                        offline_disagreement={"detected": False, "type": "unsupported_species"},
                        cv_bgr=cv_bgr,
                        cv_det=cv_det,
                        seg_res=seg_res,
                        offline_model_info=off_info,
                        species_resolution=sr,
                    ),
                    cv_det,
                    seg_res,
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
                log_florascan_trace(f"{img_w}x{img_h}", True, cv_det["leaf_detected"], seg_res.get("segmentation_status", "skipped"), self.metadata.get("model_version", MODEL_VERSION), top_predictions, sr, None, "Partial report")
                return self._attach_segmentation_fields(
                    self._build_visual_mode_response(
                        vision=vision,
                        quality=quality,
                        top_hosts=top_hosts,
                        top_predictions=top_predictions,
                        timing_profiling=timing_profiling,
                        offline_disagreement=disagreement,
                        cv_bgr=cv_bgr,
                        cv_det=cv_det,
                        seg_res=seg_res,
                        species_resolution=sr,
                    ),
                    cv_det,
                    seg_res,
                )

            # Mode 2 Suitability confirmed: evidence-based cross-model species resolution
            matched_marginal = host_probs.get(matched_host, 0.0)
            v2_resolved_domain_shift = False
            if offline_host != matched_host:
                v2_resolved_domain_shift = (matched_marginal < 0.35 and sr.get("disease_analysis_allowed"))
                vision_disagreement = {
                    "detected": True,
                    "type": (
                        "v1_domain_shift_resolved_by_v2"
                        if v2_resolved_domain_shift
                        else ("cross_model_conflict" if matched_marginal < 0.35 else "minor_split")
                    ),
                    "vision_plant": vision.get("plant_common_name"),
                    "offline_cnn_guess": offline_host,
                    "offline_cnn_confidence_pct": round(offline_host_conf, 2),
                    "matched_host_marginal_pct": round(matched_marginal * 100, 2),
                    "v2_species": (sr.get("v2_prediction") or {}).get("species"),
                    "message": (
                        sr["reason"]
                        if v2_resolved_domain_shift
                        else (
                            f"Model disagreement: Gemini Vision identified {vision.get('plant_common_name')} ({vision.get('image_content_type')}), "
                            f"whereas the offline MobileNetV3 CNN predicted {offline_host} ({offline_host_conf:.1f}% vs {matched_marginal*100:.1f}% for {matched_host})."
                        )
                    ),
                }
                if not sr.get("disease_analysis_allowed"):
                    log_florascan_trace(f"{img_w}x{img_h}", True, cv_det["leaf_detected"], seg_res.get("segmentation_status", "skipped"), self.metadata.get("model_version", MODEL_VERSION), top_predictions, sr, None, "Partial report")
                    return self._attach_segmentation_fields(
                        self._build_visual_mode_response(
                            vision=vision,
                            quality=quality,
                            top_hosts=top_hosts,
                            top_predictions=top_predictions,
                            timing_profiling=timing_profiling,
                            offline_disagreement=vision_disagreement,
                            status_override="uncertain",
                            crop_override="Uncertain Plant",
                            message_override="Disease classification withheld until species identity is verified.",
                            cv_bgr=cv_bgr,
                            cv_det=cv_det,
                            seg_res=seg_res,
                            offline_model_info={
                                "supported": True,
                                "prediction_usable": False,
                                "message": "Offline CNN conflicted with Gemini Vision on species identity.",
                            },
                            species_resolution=sr,
                        ),
                        cv_det,
                        seg_res,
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
            if v2_resolved_domain_shift:
                # Cap certainty to <=78% ('likely', never overconfident 'confirmed') when v1 suffered domain shift
                final_confidence = min(final_confidence, 0.78)

            # Safeguard against studio-biased CNN returning *_healthy (e.g. Citrus___healthy 100% or Tomato___healthy)
            # when Gemini Vision + OpenCV lesions clearly show foliar spots/blight on the uploaded leaf.
            vis_syms = vision.get("visual_symptoms") or {}
            obs_text = " ".join([
                str(vision.get("disease_observation") or ""),
                " ".join(str(c) for c in (vision.get("possible_conditions") or [])),
                " ".join(str(s_item) for s_item in (vision.get("observed_symptoms") or [])),
            ]).lower()
            vis_diseased = (vision.get("is_healthy") is False) and (
                bool(vis_syms.get("spots_present"))
                or any(k in obs_text for k in ("spot", "blight", "lesion", "necrosis", "rust", "mildew", "rot", "scab", "scorch", "curl", "chlorosis", "fungal", "bacterial", "viral", "greening", "canker", "melanose"))
            )
            cv_lesions_clear = bool(
                lm_preview
                and lm_preview.get("affected_area_reliable")
                and float(lm_preview.get("affected_area_pct") or 0.0) >= 2.5
                and int(lm_preview.get("spot_count") or 0) >= 3
            )
            if "healthy" in primary_class_key.lower() and (vis_diseased or (vision.get("is_healthy") is False and cv_lesions_clear)):
                mapped_cls = map_vision_to_known_class(
                    selected_host,
                    f"{vision.get('disease_observation', '')} {' '.join(str(c) for c in (vision.get('possible_conditions') or []))}",
                    is_healthy=False,
                    available_classes=host_classes,
                )
                diseased_indices = [i for i, c in enumerate(host_classes) if "healthy" not in c.lower()]
                if mapped_cls and mapped_cls in host_classes:
                    m_i = host_classes.index(mapped_cls)
                    d_sum = float(np.sum(cond_probs[diseased_indices])) if diseased_indices else 0.0
                    d_share = float(cond_probs[m_i] / d_sum) if d_sum > 0 else 0.70
                    primary_class_key = mapped_cls
                    final_confidence = round(min(0.76, max(0.66, d_share)), 4)
                else:
                    # Check if a trained diseased class of selected_host has genuine raw/v2 support (e.g. Tomato Early Blight),
                    # otherwise avoid falsely claiming Healthy OR forcing an unrelated trained disease (e.g. Citrus HLB for Citrus Canker).
                    v2_dis = (v2_probe or {}).get("top_diseases") or []
                    best_d_cls = None
                    best_d_score = -1.0
                    best_d_share = 0.0
                    d_raw_sum = float(np.sum([raw_probs[self.class_names.index(host_classes[i])] for i in diseased_indices])) if diseased_indices else 0.0
                    for i_d in diseased_indices:
                        c_d = host_classes[i_d]
                        raw_d = float(raw_probs[self.class_names.index(c_d)])
                        d_share = float(raw_d / d_raw_sum) if d_raw_sum > 0 else 0.0
                        d_kw = c_d.split("___", 1)[-1].replace("_", " ").lower()
                        v2_match = max(
                            [float(vd.get("confidence") or 0.0) for vd in v2_dis if vd.get("species") == selected_host and d_kw in str(vd.get("disease") or "").lower()] + [0.0]
                        )
                        combined = 0.65 * d_share + 0.35 * v2_match
                        if (raw_d >= 0.08 or v2_match >= 0.15) and combined > best_d_score:
                            best_d_score = combined
                            best_d_cls = c_d
                            best_d_share = max(d_share, v2_match)

                    if best_d_cls is not None and len(diseased_indices) > 0:
                        primary_class_key = best_d_cls
                        final_confidence = round(min(0.76, max(0.66, best_d_share)), 4)
                    else:
                        log_florascan_trace(f"{img_w}x{img_h}", True, cv_det["leaf_detected"], seg_res.get("segmentation_status", "skipped"), self.metadata.get("model_version", MODEL_VERSION), top_predictions, sr, None, "Partial report")
                        return self._attach_segmentation_fields(
                            self._build_visual_mode_response(
                                vision=vision,
                                quality=quality,
                                top_hosts=top_hosts,
                                top_predictions=top_predictions,
                                timing_profiling=timing_profiling,
                                offline_disagreement={
                                    "detected": True,
                                    "type": "healthy_override_blocked",
                                    "vision_plant": vision.get("plant_common_name"),
                                    "offline_cnn_guess": selected_host,
                                    "message": (
                                        f"Visible foliar lesions detected on {selected_host}, overriding offline Healthy prediction; "
                                        f"observed symptoms did not confidently match the limited offline {selected_host} disease classes."
                                    ),
                                },
                                status_override="unsupported_species",
                                crop_override=selected_host,
                                message_override=(
                                    f"Visible abnormalities were observed on {selected_host} leaf, but the specific pathology "
                                    f"could not be mapped reliably to the offline {selected_host} disease classes."
                                ),
                                cv_bgr=cv_bgr,
                                cv_det=cv_det,
                                seg_res=seg_res,
                                offline_model_info={
                                    "supported": True,
                                    "prediction_usable": False,
                                    "message": f"Offline {selected_host} healthy score was overridden because visual inspection and OpenCV detected active leaf symptoms.",
                                },
                                species_resolution=sr,
                            ),
                            cv_det,
                            seg_res,
                        )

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

            if v2_probe:
                debug_trace["v2_probe"] = v2_probe
                v2_sp = v2_probe["species"]
                v2_conf = v2_probe["species_confidence"]
                v2_cos = v2_probe["cosine_similarity"]
                v2_thr = v2_probe["ood_threshold"]
                # Prevent unseen real-world crops (Mango, Neem, Hibiscus, Maize, etc.) or OOD images from being forced into Citrus/Rose offline
                if v2_cos < (v2_thr - 0.05) and global_best_conf < 0.75 and not user_override:
                    is_ood = True
                elif (
                    not user_override
                    and not (crop and crop.lower() not in ["all", "any", "unknown", ""])
                    and v2_sp not in ("Background",)
                    and not v2_probe["is_v1_disease_host"]
                    and v2_cos >= v2_thr
                    and ((v2_conf >= 0.65) or (v2_conf >= 0.55 and global_best_conf < 0.85))
                ):
                    v2_vision = {
                        "image_content_type": "leaf" if leaf_check["is_leaf"] else "plant",
                        "plant_detected": "yes",
                        "plant_common_name": v2_sp,
                        "plant_scientific_name": "Species identified by FloraScan-v2",
                        "plant_category": "Recognized Plant Species",
                        "visible_characteristics": f"Offline multi-task CNN matched {v2_sp} (cosine={v2_cos:.2f}).",
                        "identification_uncertainty": "low" if v2_conf >= 0.65 else "moderate",
                        "uncertainty_reason": "",
                        "suitable_for_disease_diagnosis": True,
                        "suitability_reason": "Plant identified offline, but disease classifier is only trained on Apple, Citrus, Pepper, Potato, Rose, and Tomato.",
                        "identification_source": f"Offline CNN ({v2_probe['model_version']})",
                        "calibrated_species_confidence": v2_conf,
                    }
                    v2_timing = {
                        "image_decode_and_resize_ms": timing_breakdown.get("image_decode_and_resize_ms", 0.0),
                        "quality_screening_ms": timing_breakdown.get("quality_screening_ms", 0.0),
                        "tensor_normalization_ms": timing_breakdown.get("tensor_normalization_ms", 0.0),
                        "neural_inference_ms": round((t_inf_end - t_inf_start) * 1000, 2),
                        "total_pipeline_ms": round((time.perf_counter() - t_overall_start) * 1000, 2),
                    }
                    return self._attach_segmentation_fields(
                        self._build_visual_mode_response(
                            vision=v2_vision,
                            quality=quality,
                            top_hosts=top_hosts,
                            top_predictions=top_predictions,
                            timing_profiling=v2_timing,
                            status_override="unsupported_species",
                            message_override="Visible symptoms were analyzed, but a reliable disease classification is not available for this plant species.",
                            cv_bgr=cv_bgr,
                            cv_det=cv_det,
                            seg_res=seg_res,
                            offline_model_info={
                                "supported": False,
                                "prediction_usable": False,
                                "species_v2": v2_sp,
                                "message": "Species not supported by the current offline disease classification model.",
                            },
                            species_resolution=resolve_species(
                                quality_valid=True,
                                leaf_detected=cv_det["leaf_detected"],
                                top_hosts=top_hosts,
                                host_probs=host_probs,
                                vision=None,
                                v2_probe=v2_probe,
                            ),
                        ),
                        cv_det,
                        seg_res,
                    )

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
                    if selected_host != "Background" and host_probs.get(selected_host, 0.0) >= 0.75:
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
                        primary_class_key = global_best_class
                        final_confidence = global_best_conf
            else:
                v2_offline_reliable = bool(
                    v2_probe
                    and v2_probe.get("cosine_similarity", 0.0) >= v2_probe.get("ood_threshold", 0.458)
                    and v2_probe.get("species_confidence", 0.0) >= 0.48
                    and v2_probe.get("is_v1_disease_host")
                    and host_probs.get(global_host, 0.0) < 0.75
                )
                if v2_offline_reliable and v2_probe["species"] != global_host:
                    selected_host = v2_probe["species"]
                    host_classes = [c for c in self.class_names if self.get_host_for_class(c) == selected_host]
                    host_indices = [self.class_names.index(c) for c in host_classes]
                    cond_probs = raw_probs[host_indices].copy()
                    s = float(np.sum(cond_probs))
                    if s > 0:
                        cond_probs /= s
                    best_local_idx = int(np.argmax(cond_probs))
                    primary_class_key = host_classes[best_local_idx]
                    final_confidence = min(float(cond_probs[best_local_idx]), 0.78)
                else:
                    selected_host = global_host
                    if selected_host != "Background" and host_probs.get(selected_host, 0.0) >= 0.75:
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
                        primary_class_key = global_best_class
                        final_confidence = global_best_conf

                # Offline Rose___Black_spot dataset-bias safeguard:
                # Prevent non-Rose outdoor leaves (e.g. powdery mildew or healthy leaves) from being
                # forced to Rose___Black_spot when lesion evidence contradicts Black Spot.
                if primary_class_key == "Rose___Black_spot":
                    probe_metrics = calculate_lesion_metrics(cv_bgr, is_healthy=False)
                    if (probe_metrics.get("affected_area_pct") or 0.0) < 1.5 or _has_powdery_white_coating(cv_bgr):
                        final_confidence = min(final_confidence, 0.42)

        # 7. Accurate Lesion Metrics Calculation restricted strictly to segmented leaf lamina when available
        is_healthy_pred = ("healthy" in primary_class_key.lower()) or is_ood
        lesion_metrics = calculate_lesion_metrics(
            cv_bgr,
            is_healthy=is_healthy_pred,
            leaf_mask_u8=seg_res.get("mask_u8"),
            mask_quality_score=seg_res.get("quality_score"),
        )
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
        severity_val = (
            "None"
            if is_healthy_pred
            else (
                "Unreliable"
                if lesion_metrics.get("severity") == "Unreliable"
                else (lesion_metrics["severity"] if lesion_metrics["severity"] != "None" else "Mild")
            )
        )
        sr_final = (
            sr
            if vision is not None
            else resolve_species(
                quality_valid=True,
                leaf_detected=cv_det["leaf_detected"],
                top_hosts=top_hosts,
                host_probs=host_probs,
                vision=None,
                v2_probe=v2_probe,
                is_ood=is_ood,
                user_override=user_override,
                user_host=selected_host if user_override else None,
                morphology=morphology,
                lesion_metrics=lesion_metrics,
            )
        )
        offline_host_ambiguous = (
            vision is None and not user_override and not is_ood and sr_final.get("status") == "uncertain"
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
            sr_prof = (sr_final or {}).get("resolved_species_profile")
            display_disease = recs["disease"]
            display_crop = sr_prof["common_name"] if sr_prof else selected_host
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
            "is_healthy": vision.get("is_healthy") if vision is not None else is_healthy_pred,
            "disease_observation": vision.get("disease_observation") if vision is not None else recs.get("disease"),
            "leaf_color": vision.get("leaf_color") if vision is not None else None,
            "leaf_shape": vision.get("leaf_shape") if vision is not None else None,
            "offline_vision_disagreement": vision_disagreement,
        }

        disease_conf_val = round(final_confidence * 100, 2) if (not is_ood and not offline_host_ambiguous) else None

        mode2_vis_sym = dict((vision or {}).get("visual_symptoms") or {})
        spot_cnt = int(lesion_metrics.get("spot_count") or 0)
        if not mode2_vis_sym.get("description"):
            mode2_vis_sym["description"] = (
                "; ".join(recs.get("symptoms", [])[:3])
                if not is_healthy_pred and recs.get("symptoms")
                else ("Uniform healthy foliage with no significant lesions." if is_healthy_pred else morphology.get("diagnostic_note", ""))
            )
        if not mode2_vis_sym.get("spots_present"):
            mode2_vis_sym["spots_present"] = bool(spot_cnt > 0 and not is_healthy_pred)

        sr_prof_final = (sr_final or {}).get("resolved_species_profile")
        resolved_sci_host = sr_prof_final["scientific_name"] if sr_prof_final else host_meta.get("botanical", "N/A")
        resolved_fam_host = sr_prof_final["family"] if sr_prof_final else host_meta.get("family", "N/A")
        resolved_cat_host = host_meta.get("category") or (sr_prof_final["category"] if sr_prof_final else visual_analysis["plant_category"])
        resolved_genus_host = sr_prof_final["genus"] if sr_prof_final else "N/A"

        from compatibility_engine import normalize_disease_name

        dis_cands = []
        if not is_ood and not offline_host_ambiguous:
            # Conditioned v1 top disease candidates inside selected_host
            local_host_classes = [c for c in self.class_names if self.get_host_for_class(c) == selected_host]
            use_cond = "cond_probs" in locals() and len(cond_probs) == len(local_host_classes)
            for l_i, p_cls in enumerate(local_host_classes):
                if not is_healthy_pred and "healthy" in p_cls.lower() and p_cls != primary_class_key:
                    continue
                idx_c = self.class_names.index(p_cls)
                d_label = normalize_disease_name(p_cls, species_hint=display_crop)
                c_val = round(float(cond_probs[l_i]), 4) if use_cond else round(float(raw_probs[idx_c]), 4)
                if p_cls == primary_class_key:
                    c_val = round(float(final_confidence), 4)
                dis_cands.append({
                    "disease": d_label,
                    "class_key": p_cls,
                    "species": display_crop,
                    "confidence": c_val,
                    "source": "MobileNetV3 CNN (v1)",
                })
            dis_cands.sort(key=lambda x: x.get("confidence") or 0.0, reverse=True)
            v2_pred_block = (sr_final or {}).get("v2_prediction") or {}
            for vd in (v2_pred_block.get("top_diseases") or [])[:4]:
                if vd.get("species") == display_crop:
                    dis_cands.append({
                        "disease": normalize_disease_name(vd.get("disease"), species_hint=display_crop),
                        "species": vd.get("species"),
                        "confidence": vd.get("confidence"),
                        "source": "FloraScan-v2 CNN",
                    })
        mode2_dis_status = (
            "INVALID"
            if is_ood
            else (
                "CONFIRMED"
                if (diagnosis_performed and display_status in ("confirmed", "Healthy") and not (sr_final or {}).get("requires_manual_verification"))
                else ("PROBABLE" if diagnosis_performed else "UNCERTAIN")
            )
        )

        resp_payload = {
            "scan_id": req_id,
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
                "host": "No Plant" if is_ood else ("Uncertain" if offline_host_ambiguous else display_crop),
                "botanical_name": "N/A" if is_ood else ("Unconfirmed" if offline_host_ambiguous else resolved_sci_host),
                "genus": "N/A" if is_ood else ("Unconfirmed" if offline_host_ambiguous else resolved_genus_host),
                "family": "Non-Plant" if is_ood else ("Unconfirmed" if offline_host_ambiguous else resolved_fam_host),
                "category": "Non-Plant" if is_ood else ("Unconfirmed" if offline_host_ambiguous else resolved_cat_host),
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
            "species_resolution": sr_final,
            "identification_status": (sr_final or {}).get("identification_status") or ("invalid_image" if is_ood else display_status),
            "species_status": (sr_final or {}).get("species_status") or ("INVALID" if is_ood else ("CONFIRMED" if diagnosis_performed else "PROBABLE")),
            "species_candidates": (sr_final or {}).get("species_candidates", []),
            "disease_status": mode2_dis_status,
            "disease_candidates": dis_cands[:5],
            "model_evidence": (sr_final or {}).get("model_evidence", {}),
            "verification_required": bool((sr_final or {}).get("requires_manual_verification", offline_host_ambiguous or is_uncertain_disease)),
            "uncertainty_reason": (sr_final or {}).get("reason") or safety_msg,
            "resolved_species": None if (is_ood or offline_host_ambiguous) else (sr_final or {}).get("resolved_species_profile"),
            "alternative_predictions": (sr_final or {}).get("alternative_predictions", []),
            "requires_manual_verification": bool((sr_final or {}).get("requires_manual_verification", offline_host_ambiguous)),
            "cv_observations": (
                analyze_leaf_visual_appearance(cv_bgr, leaf_mask_u8=seg_res.get("mask_u8"), lesion_metrics=lesion_metrics)
                if not is_ood
                else {"leaf_color": None, "leaf_shape": None, "visible_features": [], "cv_symptom_flags": []}
            ),
            "visual_symptoms": mode2_vis_sym,
            "possible_conditions": list((vision or {}).get("possible_conditions") or ([display_disease] if diagnosis_performed and not is_healthy_pred else [])),
            "alternative_explanations": list((vision or {}).get("alternative_explanations") or []),
            "offline_model": {
                "supported": bool(not is_ood),
                "prediction_usable": bool(diagnosis_performed),
                "message": "Evaluated with 6-crop disease classifier." if not is_ood else "Out-of-distribution input.",
            },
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
        final_out = self._attach_segmentation_fields(resp_payload, cv_det, seg_res)
        log_florascan_trace(
            f"{img_w}x{img_h}",
            True,
            cv_det["leaf_detected"],
            seg_res.get("segmentation_status", "skipped"),
            self.metadata.get("model_version", MODEL_VERSION),
            top_predictions,
            sr_final,
            display_disease if diagnosis_performed else None,
            "Full report" if diagnosis_performed else "Partial report",
        )
        return final_out


# Global Singleton
_predictor_instance = None


def get_predictor():
    global _predictor_instance
    if _predictor_instance is None:
        _predictor_instance = FloraScanPredictor()
    return _predictor_instance
