"""
test_diagnostic_accuracy_regression.py - Phase 13 10-Case Regression Test Suite

Verifies all root causes fixed across leaf detection, segmentation, species routing,
symptom preservation on unsupported species, Phase 12 JSON schema, API verification
consistency, and Vite/Flask pipeline behavior.
"""

import glob
import io
import json
import os
import sys
import unittest
from unittest.mock import patch

import cv2
import numpy as np

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from app import app
from image_preprocessing import calculate_lesion_metrics, detect_leaf_presence
from leaf_detector import detect_leaves
from predictor import get_predictor


def _encode_jpg(bgr: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    assert ok
    return buf.tobytes()


class TestFloraScanDiagnosticRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = app.test_client()
        cls.predictor = get_predictor()

    def test_01_mango_spotted_leaf_no_forced_citrus_preserves_symptoms(self):
        # Load real Mango photo and draw clear dark brown spots to guarantee crisp lesions
        mango_paths = sorted(glob.glob(os.path.join(BASE_DIR, "raw_species_pilot", "Mango", "*.jpg")))
        self.assertTrue(mango_paths)
        bgr = cv2.imread(mango_paths[0])
        h, w = bgr.shape[:2]
        rng = np.random.default_rng(7)
        for _ in range(35):
            cx, cy = int(rng.integers(int(w * 0.25), int(w * 0.75))), int(rng.integers(int(h * 0.25), int(h * 0.75)))
            cv2.circle(bgr, (cx, cy), max(4, min(h, w) // 45), (18, 22, 34), -1)
        img_bytes = _encode_jpg(bgr)

        mock_vision = {
            "image_content_type": "leaf",
            "plant_detected": "yes",
            "conflicting_views_detected": False,
            "plant_common_name": "Mango",
            "plant_scientific_name": "Mangifera indica",
            "plant_category": "Fruit Tree",
            "visible_characteristics": "Broad green elliptical mango leaf speckled with multiple dark brown to black spots.",
            "visual_symptoms": {
                "spots_present": True,
                "spot_color": "dark brown to black",
                "distribution": "multiple scattered spots across lamina",
                "affected_regions": "lamina interior",
                "description": "The visible leaf contains multiple small, dark brown to black spots across the leaf surface.",
            },
            "possible_conditions": ["Foliar fungal spotting or bacterial black spot (unconfirmed without lab test)"],
            "supporting_evidence": "Discrete dark necrotic spots surrounded by faint yellowing.",
            "alternative_explanations": ["Insect feeding punctures or weather stress"],
            "identification_uncertainty": "moderate",
            "uncertainty_reason": "Single detached leaf view without fruit or bark context.",
            "suitable_for_disease_diagnosis": True,
            "suitability_reason": "Clear close-up leaf visible.",
            "is_blurry_or_unusable": False,
            "is_healthy": False,
            "disease_observation": "Multiple dark spots",
            "observed_symptoms": ["Dark brown to black scattered leaf spots"],
            "leaf_boxes": [],
        }

        with patch("predictor.identify_plant_and_disease_with_vision", return_value=mock_vision):
            resp = self.client.post(
                "/predict",
                data={"file": (io.BytesIO(img_bytes), "mango_spotted.jpg")},
                content_type="multipart/form-data",
            )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["species_identification"]["species"], "Mango")
        self.assertTrue(data["offline_model"]["supported"])
        self.assertTrue(data["offline_model"]["prediction_usable"])
        self.assertEqual(data["disease_analysis"]["status"], "diagnosed")
        self.assertIn(
            data["disease_analysis"]["predicted_disease"],
            ("Anthracnose", "Bacterial Canker", "Dieback", "Powdery Mildew", "Sooty Mould"),
        )
        self.assertNotIn("Citrus", data["disease_analysis"]["reason"])
        self.assertNotIn("Citrus", data.get("safety_message", ""))
        self.assertTrue(data["visual_symptoms"]["spots_present"])
        self.assertGreater(len(data.get("symptoms", [])), 0)
        self.assertIsNotNone(data.get("diagnostic_report_markdown"))
        self.assertFalse(data["chemical_treatments_allowed"])

    def test_02_healthy_supported_leaf(self):
        paths = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "test", "Tomato___healthy", "*")))
        self.assertTrue(paths)
        with open(paths[0], "rb") as f:
            raw = f.read()
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=None):
            res = self.predictor.predict(raw, skip_vision=True)
        self.assertIn(res["status"], ("Healthy", "uncertain"))
        if res["status"] == "Healthy":
            self.assertTrue(res["is_healthy"])
            self.assertEqual(res["crop"], "Tomato")
            self.assertFalse(res["chemical_treatments_allowed"])

    def test_03_unsupported_species_offline_rejected_safely(self):
        # Hibiscus remains species-only (no disease classes trained) -> unsupported_species
        hib_paths = sorted(glob.glob(os.path.join(BASE_DIR, "raw_species_pilot", "Hibiscus", "*.jpg")))
        with open(hib_paths[0], "rb") as f:
            raw_hib = f.read()
        res_hib = self.predictor.predict(raw_hib, skip_vision=True)
        self.assertEqual(res_hib["crop"], "Hibiscus")
        self.assertEqual(res_hib["status"], "unsupported_species")
        self.assertFalse(res_hib["chemical_treatments_allowed"])

        # Neem gained trained disease/pest labels in v1.3 and must identify as Neem (never Citrus or Rose)
        neem_paths = sorted(glob.glob(os.path.join(BASE_DIR, "raw_species_pilot", "Neem", "*.jpg")))
        with open(neem_paths[0], "rb") as f:
            raw = f.read()
        res = self.predictor.predict(raw, skip_vision=True)
        self.assertEqual(res["crop"], "Neem")
        self.assertNotIn(res["crop"], ("Citrus", "Rose"))

    def test_04_yellow_leaf_detected_without_green_pixels(self):
        y_img = np.full((256, 256, 3), 235, dtype=np.uint8)
        cv2.ellipse(y_img, (128, 128), (76, 40), 25, 0, 360, (30, 195, 225), -1)  # BGR bright yellow
        self.assertTrue(detect_leaf_presence(y_img)["is_leaf"])
        det = detect_leaves(y_img)
        self.assertTrue(det["leaf_detected"])

    def test_05_multiple_leaves_detected_and_selectable(self):
        img = np.full((360, 480, 3), 220, dtype=np.uint8)
        cv2.ellipse(img, (110, 180), (60, 35), 15, 0, 360, (40, 150, 50), -1)
        cv2.ellipse(img, (250, 180), (55, 35), -10, 0, 360, (45, 165, 55), -1)
        cv2.ellipse(img, (390, 180), (55, 35), 20, 0, 360, (35, 140, 45), -1)
        det = detect_leaves(img)
        self.assertGreaterEqual(det["leaf_count"], 2)
        det2 = detect_leaves(img, selected_leaf_id=2)
        self.assertEqual(det2["selected_leaf_id"], 2)

    def test_06_non_plant_image_rejected(self):
        bg_paths = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "test", "Background___unrecognized", "*")))
        with open(bg_paths[0], "rb") as f:
            raw = f.read()
        res = self.predictor.predict(raw, skip_vision=True)
        self.assertEqual(res["status"], "non_plant")
        self.assertTrue(res["is_ood"])
        self.assertFalse(res["chemical_treatments_allowed"])

    def test_07_blurred_image_rejected_with_quality_warning(self):
        blur = np.full((224, 224, 3), 15, dtype=np.uint8)
        res = self.predictor.predict(_encode_jpg(blur), skip_vision=True)
        self.assertEqual(res["status"], "insufficient_quality")
        self.assertFalse(res["diagnosis_performed"])
        self.assertFalse(res["chemical_treatments_allowed"])

    def test_08_gemini_and_cnn_disagreement_transparent(self):
        tomato_paths = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "test", "Tomato___Early_blight", "*")))
        with open(tomato_paths[0], "rb") as f:
            raw = f.read()
        # Mock CNN Top1 strongly Citrus and Vision identifying Apple (supported crop conflict)
        fake_probs = np.zeros(len(self.predictor.class_names), dtype=np.float32)
        fake_probs[self.predictor.class_names.index("Citrus___Citrus_greening")] = 0.92
        mock_vision = {
            "image_content_type": "leaf",
            "plant_detected": "yes",
            "conflicting_views_detected": False,
            "plant_common_name": "Apple",
            "plant_scientific_name": "Malus domestica",
            "plant_category": "Fruit Tree",
            "visible_characteristics": "Apple-like serrated leaf",
            "visual_symptoms": {"spots_present": True, "spot_color": "brown", "distribution": "scattered", "description": "Spots seen"},
            "possible_conditions": ["Apple Scab"],
            "supporting_evidence": "Lesions",
            "alternative_explanations": [],
            "identification_uncertainty": "low",
            "uncertainty_reason": "",
            "suitable_for_disease_diagnosis": True,
            "suitability_reason": "Close-up leaf",
            "is_blurry_or_unusable": False,
            "is_healthy": False,
            "disease_observation": "Apple Scab",
            "observed_symptoms": ["Brown lesions"],
            "leaf_boxes": [],
        }
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=mock_vision), \
             patch.object(self.predictor, "_run_v2_species_probe", return_value=None), \
             patch("predictor.torch.softmax", return_value=type("T", (), {"cpu": lambda s: type("C", (), {"numpy": lambda c: [fake_probs]})()})()):
            res = self.predictor.predict(raw)
        self.assertEqual(res["status"], "uncertain")
        self.assertTrue(res["visual_analysis"]["offline_vision_disagreement"]["detected"])
        self.assertFalse(res["diagnosis_performed"])
        self.assertFalse(res["chemical_treatments_allowed"])

    def test_09_unreliable_segmentation_never_fabricates_area(self):
        img = np.full((128, 128, 3), 120, dtype=np.uint8)
        lm = calculate_lesion_metrics(img, is_healthy=False, mask_quality_score=0.12)
        self.assertIsNone(lm["affected_area_pct"])
        self.assertFalse(lm["affected_area_reliable"])
        self.assertEqual(lm["affected_area_note"], "Affected area could not be estimated reliably.")

    def test_10_consecutive_different_uploads_no_stale_cache(self):
        citrus_p = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "test", "Citrus___Citrus_greening", "*")))[0]
        mango_candidates = [
            os.path.join(BASE_DIR, "raw_species_pilot", "Mango", "inat_106108250_0.jpg"),
            *sorted(glob.glob(os.path.join(BASE_DIR, "raw_species_pilot", "Mango", "*.jpg"))),
        ]
        mango_p = next(p for p in mango_candidates if os.path.isfile(p))
        with open(citrus_p, "rb") as f1, open(mango_p, "rb") as f2:
            b1, b2 = f1.read(), f2.read()
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=None):
            r1 = self.client.post("/predict", data={"file": (io.BytesIO(b1), "citrus.jpg")}, content_type="multipart/form-data").get_json()
            r2 = self.client.post("/predict", data={"file": (io.BytesIO(b2), "mango.jpg")}, content_type="multipart/form-data").get_json()
        self.assertNotEqual(r1["scan_id"], r2["scan_id"])
        self.assertEqual(r1["species_identification"]["species"], "Citrus")
        self.assertEqual(r2["species_identification"]["species"], "Mango")
        self.assertIn(r2["disease_analysis"]["status"], ("uncertain", "diagnosed"))
        self.assertNotEqual(r2["disease_analysis"]["status"], "classification_unavailable")
        for req_block in ("plant_identification", "image_observations", "symptom_analysis", "disease_analysis", "final_description"):
            self.assertIn(req_block, r2)
        self.assertTrue(r2["quality_validation"]["valid"])
        self.assertIn("PLANT IDENTIFICATION:", r2["final_description"]["detailed_analysis"])
        self.assertIn("RECOMMENDED NEXT STEPS:", r2["final_description"]["detailed_analysis"])

    def test_12_yellow_patch_leaf_described_without_forced_certainty(self):
        # Natural textured green leaf with prominent chlorotic yellow patch + veins (not flat geometric background)
        rng = np.random.default_rng(9)
        img = np.full((256, 256, 3), 230, dtype=np.uint8)
        cv2.ellipse(img, (128, 128), (90, 55), 10, 0, 360, (38, 145, 52), -1)
        cv2.ellipse(img, (142, 128), (44, 30), 0, 0, 360, (25, 200, 225), -1)  # yellow chlorotic patch
        cv2.line(img, (44, 144), (212, 112), (55, 175, 80), 2)
        for dy in (-22, -10, 10, 22):
            cv2.line(img, (90, 136), (170, 120 + dy), (55, 170, 75), 1)
        noise = rng.integers(-12, 13, img.shape, dtype=np.int16)
        img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)
        mock_vision = {
            "image_content_type": "leaf",
            "plant_detected": "yes",
            "conflicting_views_detected": False,
            "plant_common_name": "Guava",
            "plant_scientific_name": "Psidium guajava",
            "plant_category": "Fruit Tree",
            "leaf_color": "green with yellow patches",
            "leaf_shape": "elliptical blade",
            "visible_characteristics": "Green elliptical leaf showing a distinct yellow chlorotic patch.",
            "visual_symptoms": {
                "spots_present": False,
                "spot_color": "yellow",
                "distribution": "localized yellow patch on blade",
                "affected_regions": "right lamina",
                "description": "Leaf exhibits prominent yellow chlorotic discoloration on the lamina.",
            },
            "possible_conditions": ["Chlorosis or nutrient deficiency"],
            "supporting_evidence": "Distinct yellowing relative to surrounding green blade.",
            "alternative_explanations": ["Nitrogen/iron deficiency or early foliar stress"],
            "identification_uncertainty": "moderate",
            "uncertainty_reason": "Single detached leaf.",
            "suitable_for_disease_diagnosis": True,
            "suitability_reason": "Clear leaf close-up.",
            "is_blurry_or_unusable": False,
            "is_healthy": False,
            "disease_observation": "Yellow chlorotic patch",
            "observed_symptoms": ["Yellow chlorotic patch"],
            "leaf_boxes": [],
        }
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=mock_vision):
            resp = self.client.post(
                "/predict",
                data={"file": (io.BytesIO(_encode_jpg(img)), "yellow_patch.jpg")},
                content_type="multipart/form-data",
            )
        self.assertEqual(resp.status_code, 200)
        d = resp.get_json()
        self.assertTrue(d["image_observations"]["leaf_detected"])
        self.assertIn("yellow", (d["image_observations"].get("leaf_color") or "").lower())
        self.assertIn("yellow", (d["final_description"]["summary"] or "").lower())
        self.assertNotEqual(d["disease_analysis"]["diagnostic_status"], "confirmed")
        self.assertTrue(d["quality_validation"]["valid"])

    def test_11_api_verify_never_confirms_unsupported_diagnosis(self):
        fake_reply = json.dumps({
            "agrees": True,
            "image_content_type": "leaf",
            "verified_species": "Mango",
            "verified_disease": "Unavailable",
            "uncertainty": "low",
            "explanation": "Mango leaf with spots",
        })
        with patch("app.call_gemini_api", return_value=(fake_reply, None)):
            resp = self.client.post(
                "/api/verify",
                json={
                    "imageBase64": "AAAA",
                    "diagnosisData": {
                        "crop": "Mango",
                        "disease": "Visible symptoms analyzed",
                        "status": "unsupported_species",
                        "diagnosis_performed": False,
                        "visual_analysis": {"identification_uncertainty": "moderate"},
                    },
                },
            )
        self.assertEqual(resp.status_code, 200)
        d = resp.get_json()
        self.assertFalse(d["agrees"])
        self.assertEqual(d["uncertainty"], "moderate")

    def test_13_vision_cnn_disagreement_tomato_vs_rose_full_description_no_duplicate(self):
        tomato_paths = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "test", "Tomato___Early_blight", "*")))
        with open(tomato_paths[0], "rb") as f:
            raw = f.read()
        fake_probs = np.zeros(len(self.predictor.class_names), dtype=np.float32)
        fake_probs[self.predictor.class_names.index("Rose___Black_spot")] = 0.75
        fake_probs[self.predictor.class_names.index("Tomato___Early_blight")] = 0.02
        mock_vision = {
            "image_content_type": "leaf",
            "plant_detected": "yes",
            "conflicting_views_detected": False,
            "plant_common_name": "Tomato",
            "plant_scientific_name": "Solanum lycopersicum",
            "plant_category": "Vegetable Crop",
            "leaf_color": "green with yellow and dark brown spots",
            "leaf_shape": "lobed or compound leaflet",
            "visible_characteristics": "Green compound leaf showing dark concentric spots and yellowing margins.",
            "visual_symptoms": {
                "spots_present": True,
                "spot_color": "dark brown",
                "distribution": "scattered concentric lesions",
                "affected_regions": "lower leaflets",
                "description": "Leaf exhibits dark brown target spots surrounded by chlorotic yellowing.",
            },
            "possible_conditions": ["Suspected Early Blight or foliar fungal spotting (unconfirmed due to species conflict)"],
            "supporting_evidence": "Visible dark concentric spots with yellow halos.",
            "alternative_explanations": ["Nutrient stress or bacterial leaf spot"],
            "identification_uncertainty": "low",
            "uncertainty_reason": "",
            "suitable_for_disease_diagnosis": True,
            "suitability_reason": "Clear close-up leaf",
            "is_blurry_or_unusable": False,
            "is_healthy": False,
            "disease_observation": "Dark leaf spots",
            "observed_symptoms": ["Dark brown target spots", "Chlorotic yellow halos"],
            "leaf_boxes": [],
        }
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=mock_vision), \
             patch.object(self.predictor, "_run_v2_species_probe", return_value=None), \
             patch("predictor.torch.softmax", return_value=type("T", (), {"cpu": lambda s: type("C", (), {"numpy": lambda c: [fake_probs]})()})()):
            resp = self.client.post(
                "/predict",
                data={"file": (io.BytesIO(raw), "tomato_leaf.jpg")},
                content_type="multipart/form-data",
            )
        self.assertEqual(resp.status_code, 200)
        d = resp.get_json()
        self.assertEqual(d["status"], "uncertain")
        self.assertTrue(d["offline_model"]["supported"])
        self.assertEqual(d["safety_message"].count("Model disagreement:"), 1)
        self.assertTrue(d["leaf_detected"])
        self.assertIsNotNone(d.get("diagnostic_report_markdown"))
        self.assertIn("PLANT IDENTIFICATION:", d["final_description"]["detailed_analysis"])
        self.assertIn("VISIBLE SYMPTOMS:", d["final_description"]["detailed_analysis"])
        self.assertIn("RECOMMENDED NEXT STEPS:", d["final_description"]["detailed_analysis"])
        self.assertEqual(d["species_resolution"]["status"], "uncertain")
        self.assertFalse(d["species_resolution"]["disease_analysis_allowed"])
        self.assertFalse(d["chemical_treatments_allowed"])

    def test_14_diseased_tomato_full_structured_report_and_treatments(self):
        tomato_paths = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "test", "Tomato___Early_blight", "*")))
        with open(tomato_paths[0], "rb") as f:
            raw = f.read()
        mock_vision = {
            "image_content_type": "leaf",
            "plant_detected": "yes",
            "conflicting_views_detected": False,
            "plant_common_name": "Tomato",
            "plant_scientific_name": "Solanum lycopersicum",
            "plant_category": "Vegetable Crop",
            "visible_characteristics": "Green compound leaf with concentric dark brown spots.",
            "visual_symptoms": {"spots_present": True, "spot_color": "dark brown", "distribution": "concentric", "description": "Early blight target lesions"},
            "possible_conditions": ["Tomato Early Blight"],
            "supporting_evidence": "Target ring lesions visible.",
            "alternative_explanations": [],
            "identification_uncertainty": "low",
            "uncertainty_reason": "",
            "suitable_for_disease_diagnosis": True,
            "suitability_reason": "Close-up leaf",
            "is_blurry_or_unusable": False,
            "is_healthy": False,
            "disease_observation": "Tomato Early Blight",
            "observed_symptoms": ["Dark concentric rings"],
            "leaf_boxes": [],
        }
        fake_probs = np.zeros(len(self.predictor.class_names), dtype=np.float32)
        fake_probs[self.predictor.class_names.index("Tomato___Early_blight")] = 0.91
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=mock_vision), \
             patch.object(self.predictor, "_run_v2_species_probe", return_value=None), \
             patch("predictor.torch.softmax", return_value=type("T", (), {"cpu": lambda s: type("C", (), {"numpy": lambda c: [fake_probs]})()})()):
            resp = self.client.post("/predict", data={"file": (io.BytesIO(raw), "eb.jpg")}, content_type="multipart/form-data")
        self.assertEqual(resp.status_code, 200)
        d = resp.get_json()
        self.assertTrue(d["report_id"].startswith("FS-"))
        self.assertEqual(d["disease_info"]["category"], "Fungal")
        self.assertIn("immediate_actions", d["treatment"])
        self.assertGreater(len(d["treatment"]["immediate_actions"]), 0)
        self.assertGreater(len(d["treatment"]["biological"]), 0)
        self.assertIn("monitoring_schedule", d["treatment"]["follow_up"])
        self.assertIn("severity_analysis", d)
        self.assertTrue(d["chemical_calculator"]["available"])
        self.assertGreater(len(d["sources"]), 0)

    def test_15_api_centers_gps_manual_and_no_fabricated_results(self):
        # 1. Missing input -> 400
        bad = self.client.post("/api/centers", json={})
        self.assertEqual(bad.status_code, 400)
        # 2. Empty Overpass response -> results=[] (never fabricates shops!)
        empty_ov = type("R", (), {"ok": True, "json": lambda s: {"elements": []}})()
        with patch("app.requests.post", return_value=empty_ov):
            res = self.client.post("/api/centers", json={"lat": 12.9716, "lon": 77.5946})
        self.assertEqual(res.status_code, 200)
        d = res.get_json()
        self.assertEqual(d["status"], "no_results")
        self.assertEqual(d["results"], [])
        self.assertEqual(len(d["maps_links"]), 3)
        # 3. Valid Overpass hit sorted with true Haversine distance
        real_ov = type("R", (), {
            "ok": True,
            "json": lambda s: {
                "elements": [{
                    "lat": 12.9800,
                    "lon": 77.6000,
                    "tags": {"name": "GKVK Krishi Vigyan Kendra", "phone": "+918023330153", "addr:city": "Bengaluru"},
                }]
            },
        })()
        with patch("app.requests.post", return_value=real_ov):
            res2 = self.client.post("/api/centers", json={"lat": 12.9716, "lon": 77.5946})
        d2 = res2.get_json()
        self.assertEqual(d2["status"], "found")
        self.assertEqual(d2["results"][0]["name"], "GKVK Krishi Vigyan Kendra")
        self.assertEqual(d2["results"][0]["category"], "Agricultural Extension / KVK")
        self.assertGreater(d2["results"][0]["distance_km"], 0)

    def test_16_v2_corroborates_tomato_against_v1_rose_domain_shift(self):
        tomato_paths = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "test", "Tomato___Early_blight", "*")))
        with open(tomato_paths[0], "rb") as f:
            raw = f.read()
        fake_probs = np.zeros(len(self.predictor.class_names), dtype=np.float32)
        fake_probs[self.predictor.class_names.index("Rose___Black_spot")] = 0.75
        fake_probs[self.predictor.class_names.index("Tomato___Early_blight")] = 0.02
        mock_vision = {
            "image_content_type": "leaf",
            "plant_detected": "yes",
            "conflicting_views_detected": False,
            "plant_common_name": "Tomato or related solanaceous crop",
            "plant_scientific_name": "Solanum lycopersicum",
            "plant_category": "Vegetable Crop",
            "visible_characteristics": "Lobed compound tomato leaf with concentric dark necrotic lesions.",
            "visual_symptoms": {"spots_present": True, "spot_color": "dark brown", "distribution": "concentric", "description": "Concentric brown leaf spots"},
            "possible_conditions": ["Tomato Early Blight"],
            "supporting_evidence": "Compound solanaceous leaf with concentric lesions.",
            "alternative_explanations": [],
            "identification_uncertainty": "moderate",
            "uncertainty_reason": "",
            "suitable_for_disease_diagnosis": True,
            "suitability_reason": "Close-up leaf",
            "is_blurry_or_unusable": False,
            "is_healthy": False,
            "disease_observation": "Early blight",
            "observed_symptoms": ["Dark spots"],
            "leaf_boxes": [],
        }
        v2_corroborate = {
            "model_version": "FloraScan-MultiTask-MobileNetV3-v2.0",
            "species": "Tomato",
            "species_confidence": 0.62,
            "disease_raw": "Tomato | Early Blight",
            "disease_confidence": 0.55,
            "cosine_similarity": 0.61,
            "ood_threshold": 0.458,
            "is_v1_disease_host": True,
        }
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=mock_vision), \
             patch.object(self.predictor, "_run_v2_species_probe", return_value=v2_corroborate), \
             patch("predictor.torch.softmax", return_value=type("T", (), {"cpu": lambda s: type("C", (), {"numpy": lambda c: [fake_probs]})()})()):
            resp = self.client.post("/predict", data={"file": (io.BytesIO(raw), "field_tomato.jpg")}, content_type="multipart/form-data")
        self.assertEqual(resp.status_code, 200)
        d = resp.get_json()
        self.assertEqual(d["species_resolution"]["status"], "probable")
        self.assertEqual(d["species_resolution"]["resolved_species"], "Tomato")
        self.assertEqual(d["species_resolution"]["cnn_prediction"]["species"], "Rose")
        self.assertEqual(d["species_resolution"]["gemini_prediction"]["species"], "Tomato or related solanaceous crop")
        self.assertFalse(d["species_resolution"]["agreement"])
        self.assertTrue(d["species_resolution"]["disease_analysis_allowed"])
        self.assertEqual(d["crop"], "Tomato")
        self.assertNotEqual(d["status"], "confirmed")
        self.assertLessEqual(d["confidence"], 78.0)

    def test_17_vision_only_species_resolution_fallback_on_v1_exception(self):
        from species_resolver import resolve_species
        # When CNN fails/returns empty & Vision is unavailable -> uncertain without crash
        sr = resolve_species(quality_valid=True, leaf_detected=True, top_hosts=[], host_probs={}, vision=None, v2_probe=None)
        self.assertEqual(sr["status"], "uncertain")
        self.assertFalse(sr["disease_analysis_allowed"])

    def test_18_agriculture_products_registry_and_server_dosage_math(self):
        # 1. Verified product listing & detail lookup
        r_list = self.client.get("/api/agriculture/products?crop=Tomato&disease=Early%20Blight")
        self.assertEqual(r_list.status_code, 200)
        d_list = r_list.get_json()
        self.assertTrue(d_list["success"])
        self.assertGreaterEqual(d_list["count"], 2)
        prod = d_list["products"][0]
        self.assertTrue(prod["label_verified"])
        pid = prod["product_id"]
        r_det = self.client.get(f"/api/agriculture/products/{pid}")
        self.assertEqual(r_det.status_code, 200)
        self.assertEqual(r_det.get_json()["product"]["registered_crop"], "Tomato")

        # 2. Trust boundary: frontend spoofed application_rate is IGNORED when product_id is passed
        r_calc = self.client.post(
            "/api/agriculture/dosage/calculate",
            json={
                "product_id": pid,
                "rate_mode": "broadcast",
                "field_area": 2,
                "area_unit": "acres",
                "application_rate": 999999,  # attempt to spoof rate
                "spray_volume_l_per_ha": 400,
                "tank_capacity": 200,
            },
        )
        self.assertEqual(r_calc.status_code, 200)
        c = r_calc.get_json()["calculation"]
        self.assertEqual(c["source_mode"], "verified_label")
        self.assertNotEqual(c["application_rate"], 999999)
        self.assertEqual(c["area_hectares"], 0.8094)
        self.assertAlmostEqual(c["total_water_liters"], 323.75, places=1)
        self.assertEqual(c["tank_loads"], 2)
        self.assertEqual(c["full_tanks"], 1)
        self.assertGreater(c["partial_tank_water"], 100.0)

    def test_19_dosage_validation_unit_mismatch_and_qualitative_label_blocked(self):
        # 1. Unit mismatch: per_kg pricing on liquid mL product must fail cleanly (400)
        prods = self.client.get("/api/agriculture/products?crop=Tomato&disease=Early%20Blight").get_json()["products"]
        liquid_pid = prods[0]["product_id"]
        r_bad_cost = self.client.post(
            "/api/agriculture/dosage/calculate",
            json={
                "product_id": liquid_pid,
                "rate_mode": "broadcast",
                "field_area": 1,
                "area_unit": "hectares",
                "product_price": 500,
                "price_unit": "per_kg",
            },
        )
        self.assertEqual(r_bad_cost.status_code, 400)

        # 2. Concentration rate without spray_volume must fail cleanly (400)
        r_no_vol = self.client.post(
            "/api/agriculture/dosage/calculate",
            json={"product_id": liquid_pid, "rate_mode": "knapsack", "field_area": 1, "area_unit": "acres"},
        )
        self.assertEqual(r_no_vol.status_code, 400)

        # 3. Qualitative trunk-injection label -> Verification Required, blocked from blind math (400)
        citrus_prods = self.client.get("/api/agriculture/products?crop=Citrus&disease=Citrus%20Greening").get_json()["products"]
        qual_prod = [p for p in citrus_prods if not p["label_verified"]][0]
        r_qual = self.client.post(
            "/api/agriculture/dosage/calculate",
            json={"product_id": qual_prod["product_id"], "field_area": 1, "area_unit": "acres"},
        )
        self.assertEqual(r_qual.status_code, 400)

        # 4. Persistence DB round-trip test via SQLite fallback/configured DB
        from db import create_dosage_record, get_dosage_history
        rec = create_dosage_record("test_dose_user", "Tomato", "Early Blight", {"product_id": liquid_pid, "product_name": "Chlorothalonil", "field_area": 2, "area_unit": "acres", "area_hectares": 0.8094, "tank_capacity": 16})
        self.assertTrue(rec["id"].startswith("dose_"))
        hist = get_dosage_history("test_dose_user")
        self.assertTrue(any(h["id"] == rec["id"] for h in hist))

    def test_20_canonical_taxonomy_no_merged_species_and_disagreement_guards(self):
        from species_resolver import CANONICAL_TAXONOMY, parse_candidate_species, resolve_species, validate_canonical_identity
        from vision_identifier import resolve_supported_host
        from app import _format_prediction_response

        # 1. Botanical taxonomy lookup & mismatch validation
        ok_apple, prof_apple = validate_canonical_identity("Apple", "Malus domestica")
        self.assertTrue(ok_apple)
        self.assertEqual(prof_apple["scientific_name"], "Malus domestica")
        self.assertEqual(prof_apple["family"], "Rosaceae")

        ok_rose, prof_rose = validate_canonical_identity("Rose", "Rosa spp.")
        self.assertTrue(ok_rose)
        self.assertEqual(prof_rose["scientific_name"], "Rosa spp.")

        # Rose + Malus domestica MUST fail taxonomic validation
        ok_bad, err_bad = validate_canonical_identity("Rose", "Malus domestica")
        self.assertFalse(ok_bad)
        self.assertIn("conflicts", err_bad.lower())

        # Distinct same-family species must not collapse into agreement or merged labels
        self.assertIsNone(resolve_supported_host("Apple or Rose"))
        self.assertIsNone(resolve_supported_host("Apple / Rose (Unconfirmed)"))
        cands_ar, multi_ar = parse_candidate_species("Apple or Rose")
        self.assertTrue(multi_ar)
        self.assertEqual([c["common_name"] for c in cands_ar], ["Apple", "Rose"])
        cands_lo, multi_lo = parse_candidate_species("Lemon or Orange")
        self.assertTrue(multi_lo)
        self.assertEqual([c["common_name"] for c in cands_lo], ["Lemon", "Orange"])

        # Shared Rosaceae family does NOT treat Vision=Apple and CNN=Rose as agreement
        sr_dis = resolve_species(
            quality_valid=True,
            leaf_detected=True,
            top_hosts=[{"host": "Rose", "confidence": 0.78}],
            host_probs={"Rose": 0.78, "Apple": 0.04},
            vision={
                "plant_detected": "yes",
                "image_content_type": "leaf",
                "plant_common_name": "Apple",
                "plant_scientific_name": "Malus domestica",
                "plant_category": "Fruit Tree",
                "identification_uncertainty": "moderate",
                "suitable_for_disease_diagnosis": True,
            },
            matched_host="Apple",
            v2_probe=None,
        )
        self.assertEqual(sr_dis["identification_status"], "uncertain")
        self.assertIsNone(sr_dis["resolved_species_profile"])
        self.assertIsNone(sr_dis["resolved_species"])
        self.assertFalse(sr_dis["agreement"])
        self.assertTrue(sr_dis["requires_manual_verification"])
        self.assertFalse(sr_dis["identification_status"] == "verified" and sr_dis["resolved_species_profile"] is None)

        # Formatter runtime consistency guard rejects mismatched plant object cleanly
        corrupted_payload = {
            "crop": "Rose",
            "status": "confirmed",
            "status_code": "confirmed",
            "botanical_host": {"host": "Rose", "botanical_name": "Malus domestica", "family": "Rosaceae"},
            "species_resolution": {
                "status": "verified",
                "identification_status": "verified",
                "resolved_species_profile": {"species_id": "rose", "common_name": "Rose", "scientific_name": "Malus domestica", "genus": "Rosa", "family": "Rosaceae", "category": "Ornamental Plant"},
            },
        }
        guarded = _format_prediction_response(corrupted_payload)
        self.assertEqual(guarded["identification_status"], "uncertain")
        self.assertIsNone(guarded["resolved_species"])
        self.assertTrue(guarded["requires_manual_verification"])

    def test_21_predict_apple_vs_rose_never_concatenates_names_and_preserves_verified_apple(self):
        # Use Apple Scab test image
        apple_paths = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "test", "Apple___Apple_scab", "*")))
        with open(apple_paths[0], "rb") as f:
            raw = f.read()

        # Case A: Vision=Apple + CNN=Rose (75%) -> UNCERTAIN, NEVER "Apple / Rose (Unconfirmed)", NEVER Rose (Malus domestica)
        fake_rose_probs = np.zeros(len(self.predictor.class_names), dtype=np.float32)
        fake_rose_probs[self.predictor.class_names.index("Rose___Black_spot")] = 0.75
        fake_rose_probs[self.predictor.class_names.index("Apple___Apple_scab")] = 0.03
        apple_vision = {
            "image_content_type": "leaf",
            "plant_detected": "yes",
            "conflicting_views_detected": False,
            "plant_common_name": "Apple",
            "plant_scientific_name": "Malus domestica",
            "plant_genus": "Malus",
            "plant_family": "Rosaceae",
            "plant_category": "Fruit Tree",
            "visible_characteristics": "Ovate serrated green leaf with scabby spots.",
            "visual_symptoms": {"spots_present": True, "spot_color": "olive-brown", "distribution": "scattered", "description": "Scab-like leaf spots"},
            "possible_conditions": ["Apple Scab"],
            "supporting_evidence": "Serrated margin apple foliage.",
            "alternative_explanations": [],
            "identification_uncertainty": "moderate",
            "uncertainty_reason": "",
            "suitable_for_disease_diagnosis": True,
            "suitability_reason": "Close-up leaf",
            "is_blurry_or_unusable": False,
            "is_healthy": False,
            "disease_observation": "Apple Scab",
            "observed_symptoms": ["Dark olive spots"],
            "leaf_boxes": [],
        }
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=apple_vision), \
             patch.object(self.predictor, "_run_v2_species_probe", return_value=None), \
             patch("predictor.torch.softmax", return_value=type("T", (), {"cpu": lambda s: type("C", (), {"numpy": lambda c: [fake_rose_probs]})()})()):
            resp = self.client.post("/predict", data={"file": (io.BytesIO(raw), "apple_leaf.jpg")}, content_type="multipart/form-data")
        self.assertEqual(resp.status_code, 200)
        d = resp.get_json()
        self.assertEqual(d["identification_status"], "uncertain")
        self.assertIsNone(d["resolved_species"])
        self.assertTrue(d["requires_manual_verification"])
        self.assertNotIn("Apple / Rose", d["crop"])
        self.assertNotIn("(Unconfirmed)", d["crop"])
        self.assertEqual(d["plant"]["name"], "Uncertain Plant")
        self.assertEqual(d["plant"]["scientific_name"], "Unconfirmed")
        alt_names = [a["common_name"] for a in d["alternative_predictions"]]
        self.assertIn("Apple", alt_names)
        self.assertIn("Rose", alt_names)

        # Case B: Vision=Apple + CNN=Apple -> VERIFIED Apple with Malus domestica
        fake_apple_probs = np.zeros(len(self.predictor.class_names), dtype=np.float32)
        fake_apple_probs[self.predictor.class_names.index("Apple___Apple_scab")] = 0.92
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=apple_vision), \
             patch.object(self.predictor, "_run_v2_species_probe", return_value=None), \
             patch("predictor.torch.softmax", return_value=type("T", (), {"cpu": lambda s: type("C", (), {"numpy": lambda c: [fake_apple_probs]})()})()):
            resp2 = self.client.post("/predict", data={"file": (io.BytesIO(raw), "apple_leaf_ok.jpg")}, content_type="multipart/form-data")
        self.assertEqual(resp2.status_code, 200)
        d2 = resp2.get_json()
        self.assertEqual(d2["identification_status"], "verified")
        self.assertIsNotNone(d2["resolved_species"])
        self.assertEqual(d2["resolved_species"]["common_name"], "Apple")
        self.assertEqual(d2["resolved_species"]["scientific_name"], "Malus domestica")
        self.assertEqual(d2["plant"]["scientific_name"], "Malus domestica")
        self.assertEqual(d2["crop"], "Apple")

    def test_22_multimodel_fusion_resolves_tomato_over_uncorroborated_rose_and_weak_neem(self):
        tomato_paths = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "test", "Tomato___Early_blight", "*")))
        with open(tomato_paths[0], "rb") as f:
            raw = f.read()

        # Reproduce: v1 CNN predicts Rose (75% vs 2% Tomato), v2 predicts Neem (33.3%) at #1 with Tomato (28%) at #2 + Tomato disease,
        # and Vision AI notes "Suspected tomato leaf exhibiting fungal leaf spot or blight symptoms."
        fake_rose_probs = np.zeros(len(self.predictor.class_names), dtype=np.float32)
        fake_rose_probs[self.predictor.class_names.index("Rose___Black_spot")] = 0.75
        fake_rose_probs[self.predictor.class_names.index("Tomato___Early_blight")] = 0.02

        suspected_tomato_vision = {
            "image_content_type": "leaf",
            "plant_detected": "yes",
            "conflicting_views_detected": False,
            "is_multi_candidate_conflict": False,
            "plant_common_name": "Uncertain Plant",
            "plant_scientific_name": "Unconfirmed",
            "plant_genus": "Unconfirmed",
            "plant_family": "Unconfirmed",
            "plant_category": "Vegetable Crop",
            "identification_status": "uncertain",
            "suspected_candidates": [{"species_id": "tomato", "common_name": "Tomato", "scientific_name": "Solanum lycopersicum", "genus": "Solanum", "family": "Solanaceae", "category": "Vegetable Crop"}],
            "visible_characteristics": "Green leaf with dark brown circular necrotic spots and yellowing.",
            "visual_symptoms": {"spots_present": True, "spot_color": "dark brown", "distribution": "scattered leaf spots", "description": "Fungal leaf spot or blight symptoms"},
            "possible_conditions": ["Tomato Early Blight", "Fungal Leaf Spot"],
            "supporting_evidence": "Dark concentric lesions.",
            "alternative_explanations": [],
            "identification_uncertainty": "high",
            "uncertainty_reason": "Suspected tomato leaf exhibiting fungal leaf spot or blight symptoms.",
            "suitable_for_disease_diagnosis": False,
            "suitability_reason": "Detached leaf",
            "is_blurry_or_unusable": False,
            "is_healthy": False,
            "disease_observation": "Leaf spot or blight",
            "observed_symptoms": ["Brown circular lesions with yellow halo"],
            "leaf_boxes": [],
        }
        v2_topk_probe = {
            "model_version": "FloraScan-MultiTask-MobileNetV3-v2.0",
            "species": "Neem",
            "species_confidence": 0.333,
            "top_species": [
                {"species": "Neem", "confidence": 0.333},
                {"species": "Tomato", "confidence": 0.285},
                {"species": "Potato", "confidence": 0.14},
            ],
            "disease_raw": "Tomato | Early Blight",
            "disease_confidence": 0.49,
            "top_diseases": [
                {"raw_label": "Tomato | Early Blight", "species": "Tomato", "disease": "Early Blight", "confidence": 0.49, "source": "FloraScan-v2 CNN"},
                {"raw_label": "Tomato | Septoria Leaf Spot", "species": "Tomato", "disease": "Septoria Leaf Spot", "confidence": 0.21, "source": "FloraScan-v2 CNN"},
            ],
            "cosine_similarity": 0.62,
            "ood_threshold": 0.458,
            "in_distribution": True,
            "is_v1_disease_host": False,
        }
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=suspected_tomato_vision), \
             patch.object(self.predictor, "_run_v2_species_probe", return_value=v2_topk_probe), \
             patch("predictor.torch.softmax", return_value=type("T", (), {"cpu": lambda s: type("C", (), {"numpy": lambda c: [fake_rose_probs]})()})()):
            resp = self.client.post("/predict", data={"file": (io.BytesIO(raw), "field_tomato_spots.jpg")}, content_type="multipart/form-data")
        self.assertEqual(resp.status_code, 200)
        d = resp.get_json()
        self.assertEqual(d["species_status"], "PROBABLE")
        self.assertEqual(d["species"], "Tomato")
        self.assertEqual(d["species_scientific_name"], "Solanum lycopersicum")
        self.assertTrue(d["verification_required"])
        self.assertNotIn("Rose Black Spot", d["disease"])
        self.assertTrue(d["model_evidence"]["mobilenetv3_v1"]["rose_shortcut_discounted"])
        self.assertEqual(d["species_candidates"][0]["common_name"], "Tomato")

    def test_23_section11_schema_exif_transpose_and_compatibility_validation(self):
        from PIL import Image
        from image_preprocessing import preprocess_image_bytes
        from compatibility_engine import is_disease_compatible_with_species, analyze_non_infectious_differentials

        # 1. EXIF orientation handling (200x100 rotated 90deg via Orientation=6 -> upright 100x200)
        rgb = np.full((100, 200, 3), 80, dtype=np.uint8)
        rgb[:, :, 1] = 160
        pil_im = Image.fromarray(rgb)
        exif = pil_im.getexif()
        exif[274] = 6  # Orientation = Rotate 90 CW
        buf = io.BytesIO()
        pil_im.save(buf, format="JPEG", exif=exif)
        prep = preprocess_image_bytes(buf.getvalue())
        self.assertEqual(prep["cv_bgr"].shape[:2], (200, 100))

        # 2. Species-disease compatibility checks (multi-host supported, cross-family blocked)
        ok_te, _, _ = is_disease_compatible_with_species("Tomato", "Early Blight")
        ok_pe, _, _ = is_disease_compatible_with_species("Potato", "Early Blight")
        ok_re, _, _ = is_disease_compatible_with_species("Rose", "Early Blight")
        self.assertTrue(ok_te)
        self.assertTrue(ok_pe)
        self.assertFalse(ok_re)

        diffs = analyze_non_infectious_differentials(
            lesion_metrics={"spot_count": 0, "dark_lesion_pixels": 0, "chlorosis_pixels": 450},
            cv_obs={"cv_symptom_flags": ["Yellow patches / chlorotic discoloration"]},
        )
        self.assertTrue(any("nutrient" in x.lower() for x in diffs))

        # 3. Verify complete Section 11 JSON schema keys on /predict response
        tomato_paths = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "test", "Tomato___healthy", "*")))
        with open(tomato_paths[0], "rb") as f:
            raw = f.read()
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=None):
            resp = self.client.post("/predict", data={"file": (io.BytesIO(raw), "healthy_t.jpg")}, content_type="multipart/form-data")
        self.assertEqual(resp.status_code, 200)
        d = resp.get_json()
        required_keys = [
            "species", "species_scientific_name", "species_confidence", "species_status",
            "species_candidates", "disease", "disease_confidence", "disease_status",
            "disease_candidates", "visible_symptoms", "diagnosis_description",
            "severity", "treatment", "prevention", "model_evidence",
            "verification_required", "uncertainty_reason",
        ]
        for k in required_keys:
            self.assertIn(k, d, f"Missing Section 11 key: {k}")

    def test_24_healthy_override_blocked_when_vision_sees_lesions_and_json_repair(self):
        from vision_identifier import _extract_json_object

        # 1. Verify truncated Gemini JSON tail repair
        truncated = '{"image_content_type": "leaf", "plant_detected": "yes", "common_name": "Tomato", "leaf_boxes": [{"box_2d": [10, 20, 900, 900], "label": "lea'
        repaired = _extract_json_object(truncated)
        self.assertIsNotNone(repaired)
        self.assertEqual(repaired.get("common_name"), "Tomato")

        # 2. Diseased Citrus spots (non-HLB) must NOT force "Healthy Citrus 100%"
        eb_paths = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "test", "Tomato___Early_blight", "*")))
        self.assertTrue(eb_paths)
        with open(eb_paths[0], "rb") as f:
            raw = f.read()

        fake_citrus_probs = np.zeros(len(self.predictor.class_names), dtype=np.float32)
        fake_citrus_probs[self.predictor.class_names.index("Citrus___healthy")] = 0.88
        fake_citrus_probs[self.predictor.class_names.index("Rose___healthy")] = 0.10
        citrus_spotted_vis = {
            "image_content_type": "leaf",
            "plant_detected": "yes",
            "conflicting_views_detected": False,
            "is_multi_candidate_conflict": False,
            "plant_common_name": "Citrus",
            "plant_scientific_name": "Citrus sinensis",
            "plant_genus": "Citrus",
            "plant_family": "Rutaceae",
            "plant_category": "Fruit Tree",
            "identification_status": "identified",
            "visible_characteristics": "Citrus leaf with dark raised brown necrotic spots across lamina.",
            "visual_symptoms": {"spots_present": True, "spot_color": "dark brown", "distribution": "scattered lesions", "description": "Foliar necrotic spots visible"},
            "possible_conditions": ["Citrus canker or melanose fungal spots"],
            "supporting_evidence": "Discrete dark brown lesions.",
            "alternative_explanations": [],
            "identification_uncertainty": "moderate",
            "uncertainty_reason": "",
            "suitable_for_disease_diagnosis": True,
            "suitability_reason": "Clear leaf.",
            "is_blurry_or_unusable": False,
            "is_healthy": False,
            "disease_observation": "Dark foliar spots",
            "observed_symptoms": ["Dark raised brown leaf spots"],
            "leaf_boxes": [],
        }
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=citrus_spotted_vis), \
             patch.object(self.predictor, "_run_v2_species_probe", return_value=None), \
             patch("predictor.torch.softmax", return_value=type("T", (), {"cpu": lambda s: type("C", (), {"numpy": lambda c: [fake_citrus_probs]})()})()):
            r_cit = self.client.post("/predict", data={"file": (io.BytesIO(raw), "citrus_spotted.jpg")}, content_type="multipart/form-data")
        self.assertEqual(r_cit.status_code, 200)
        d_cit = r_cit.get_json()
        self.assertFalse(d_cit["is_healthy"])
        self.assertNotIn("Healthy", d_cit["disease"])
        self.assertIn(d_cit["species"], ("Citrus", "Orange"))

        # 3. Tomato Early Blight where v1 leans Healthy (72%) must override Healthy and surface Early Blight
        fake_tom_probs = np.zeros(len(self.predictor.class_names), dtype=np.float32)
        fake_tom_probs[self.predictor.class_names.index("Tomato___healthy")] = 0.72
        fake_tom_probs[self.predictor.class_names.index("Tomato___Early_blight")] = 0.19
        fake_tom_probs[self.predictor.class_names.index("Tomato___Late_blight")] = 0.07
        tom_eb_vis = dict(citrus_spotted_vis, plant_common_name="Tomato", plant_scientific_name="Solanum lycopersicum", plant_genus="Solanum", plant_family="Solanaceae", plant_category="Vegetable Crop", possible_conditions=["Fungal leaf blight"])
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=tom_eb_vis), \
             patch.object(self.predictor, "_run_v2_species_probe", return_value=None), \
             patch("predictor.torch.softmax", return_value=type("T", (), {"cpu": lambda s: type("C", (), {"numpy": lambda c: [fake_tom_probs]})()})()):
            r_tom = self.client.post("/predict", data={"file": (io.BytesIO(raw), "tomato_eb.jpg")}, content_type="multipart/form-data")
        self.assertEqual(r_tom.status_code, 200)
        d_tom = r_tom.get_json()
        self.assertFalse(d_tom["is_healthy"])
        self.assertIn("Early Blight", d_tom["disease"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
