"""
test_parsing_and_parity.py
Unit and integration tests for:
1. Candidate species parsing & anti-prose filtering (never emitting descriptive sentences as candidate labels)
2. Canonical fusion key normalization (e.g. 'Brinjal / Eggplant' -> 'Brinjal') & ROI refinement propagation
3. Strict retention of 'uncertain' when multi-model evidence is insufficient or conflicting
4. Camera multi-frame burst vs Upload preprocessing, resizing, and prediction parity
"""

import glob
import io
import os
import sys
import unittest
from unittest.mock import patch

import cv2
import numpy as np

os.environ.setdefault("FLORASCAN_ENABLE_ALT_BACKBONE", "1")
os.environ.setdefault("DISABLE_V2_MODEL", "1")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from app import app
from predictor import get_predictor
from species_resolver import (
    parse_candidate_species,
    extract_catalogued_species,
    is_plausible_species_label,
    _compute_multimodel_fusion,
    resolve_species,
)


def _encode_jpg(bgr, quality=92):
    ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    assert ok
    return buf.tobytes()


class TestParsingFusionAndCameraParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = app.test_client()
        cls.predictor = get_predictor()

    def test_01_descriptive_prose_never_becomes_species_candidates(self):
        prose_inputs = [
            "Broad green leaf with dark brown necrotic spots, margins appear serrated or curled",
            "The leaf blade shows diffuse yellowing, and possible fungal infection",
            "Unable to confirm species due to motion blur, uneven harsh lighting",
            "Leaf surface has small dark lesions with subtle chlorotic halos",
        ]
        for txt in prose_inputs:
            cands, is_multi = parse_candidate_species(txt)
            self.assertEqual(cands, [], f"Prose erroneously parsed as species candidates: {txt} -> {cands}")
            self.assertFalse(is_multi)
            self.assertFalse(is_plausible_species_label(txt))

        # True multi-species conflict still triggers cleanly
        apple_rose, is_multi_ar = parse_candidate_species("Apple or Rose")
        self.assertTrue(is_multi_ar)
        self.assertEqual({c["common_name"] for c in apple_rose}, {"Apple", "Rose"})

        # Synonym slash label ('Brinjal / Eggplant') maps to a single species
        brinjal, is_multi_br = parse_candidate_species("Brinjal / Eggplant")
        self.assertFalse(is_multi_br)
        self.assertEqual(len(brinjal), 1)
        self.assertEqual(brinjal[0]["common_name"], "Brinjal")

        # Descriptive hint blob extracts ONLY genuine catalogued taxa
        extracted = extract_catalogued_species(
            "Broad glossy Mango leaf with dark necrotic spots, unlike Citrus or Tomato foliage."
        )
        self.assertEqual({c["common_name"] for c in extracted}, {"Mango", "Citrus", "Tomato"})

    def test_02_brinjal_slash_key_normalized_in_fusion_and_prose_filtered_in_response(self):
        fusion = _compute_multimodel_fusion(
            top_hosts=[{"host": "Rose", "confidence": 0.72}],
            host_probs={"Rose": 0.72, "Tomato": 0.10},
            v2_probe={
                "species": "Brinjal / Eggplant",
                "species_confidence": 0.86,
                "cosine_similarity": 0.71,
                "ood_threshold": 0.45,
                "top_species": [
                    {"species": "Brinjal / Eggplant", "confidence": 0.86},
                    {"species": "Tomato", "confidence": 0.08},
                ],
                "top_diseases": [{"raw_label": "Brinjal / Eggplant | Cercospora Leaf Spot", "confidence": 0.77}],
            },
            vision=None,
            matched_host=None,
        )
        brinjal_cand = next((c for c in fusion["species_candidates"] if c["common_name"] == "Brinjal"), None)
        self.assertIsNotNone(brinjal_cand)
        self.assertAlmostEqual(brinjal_cand["v2_prob"], 0.86, places=4)

        # Ensure descriptive uncertainty prose from Vision never leaks into API species_candidates
        val_imgs = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "validation", "Tomato___healthy", "*")))
        self.assertTrue(val_imgs)
        with open(val_imgs[0], "rb") as f:
            raw = f.read()
        prose_uncertain_vision = {
            "image_content_type": "leaf",
            "plant_detected": "yes",
            "conflicting_views_detected": False,
            "is_multi_candidate_conflict": False,
            "plant_common_name": "Uncertain Plant",
            "plant_scientific_name": "Unconfirmed",
            "plant_genus": "Unconfirmed",
            "plant_family": "Unconfirmed",
            "plant_category": "Plant Specimen",
            "identification_status": "uncertain",
            "visible_characteristics": "Broad dark leaf blade with rough texture, margins curl downward slightly.",
            "visual_symptoms": {"spots_present": False, "spot_color": "none", "distribution": "none", "description": "Mild curl"},
            "possible_conditions": ["Abiotic heat or moisture stress affecting marginal curling across upper foliage."],
            "supporting_evidence": "Slight curl",
            "alternative_explanations": [],
            "identification_uncertainty": "high",
            "uncertainty_reason": "Venation is obscured by deep shadows, and petiole base is out of frame",
            "suitable_for_disease_diagnosis": False,
            "suitability_reason": "Ambiguous specimen",
            "is_blurry_or_unusable": False,
            "is_healthy": False,
            "disease_observation": "Not assessed",
            "observed_symptoms": [],
            "leaf_boxes": [],
        }
        fake_ambig_v1 = np.full(len(self.predictor.class_names), 1.0 / len(self.predictor.class_names), dtype=np.float32)
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=prose_uncertain_vision), \
             patch.object(self.predictor, "_run_v2_species_probe", return_value=None), \
             patch("predictor.torch.softmax", return_value=type("T", (), {"cpu": lambda s: type("C", (), {"numpy": lambda c: [fake_ambig_v1]})()})()):
            # Temporarily neutralize alt_backbone so insufficient-evidence uncertainty is tested purely
            with patch.object(self.predictor, "alt_backbone", None):
                resp = self.client.post("/predict", data={"file": (io.BytesIO(raw), "ambig.jpg")}, content_type="multipart/form-data")
        self.assertEqual(resp.status_code, 200)
        d = resp.get_json()
        self.assertEqual(d["species_status"], "UNCERTAIN")
        for sc in d.get("species_candidates", []):
            self.assertTrue(
                is_plausible_species_label(sc.get("common_name")),
                f"Descriptive text leaked into species_candidates: {sc}",
            )
        for dc in d.get("disease_candidates", []):
            self.assertLessEqual(len(dc.get("disease", "")), 55)

    def test_03_retains_uncertain_when_evidence_insufficient(self):
        sr = resolve_species(
            quality_valid=True,
            leaf_detected=True,
            top_hosts=[{"host": "Rose", "confidence": 0.41}, {"host": "Apple", "confidence": 0.38}],
            host_probs={"Rose": 0.41, "Apple": 0.38},
            vision={
                "plant_detected": "yes",
                "image_content_type": "leaf",
                "plant_common_name": "Uncertain Plant",
                "identification_uncertainty": "high",
                "is_multi_candidate_conflict": False,
                "suspected_candidates": [],
                "possible_conditions": [],
            },
            v2_probe={
                "species": "Rose",
                "species_confidence": 0.29,
                "cosine_similarity": 0.32,  # Below OOD threshold
                "ood_threshold": 0.45,
                "top_species": [{"species": "Rose", "confidence": 0.29}, {"species": "Apple", "confidence": 0.27}],
                "top_diseases": [],
            },
        )
        self.assertEqual(sr["status"], "uncertain")
        self.assertEqual(sr["species_status"], "UNCERTAIN")
        self.assertFalse(sr["disease_analysis_allowed"])

    def test_04_upload_vs_camera_burst_parity(self):
        val_imgs = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "validation", "Apple___Apple_scab", "*")))
        self.assertTrue(val_imgs)
        bgr = cv2.imread(val_imgs[0])
        self.assertIsNotNone(bgr)
        clean_bytes = _encode_jpg(bgr)

        h, w = bgr.shape[:2]
        m_cw = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), 2.5, 1.02)
        m_ccw = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), -2.0, 0.98)
        f1 = _encode_jpg(cv2.warpAffine(bgr, m_cw, (w, h), borderMode=cv2.BORDER_REFLECT_101))
        f2 = _encode_jpg(cv2.warpAffine(bgr, m_ccw, (w, h), borderMode=cv2.BORDER_REFLECT_101))
        f_blur = _encode_jpg(cv2.GaussianBlur(bgr, (21, 21), 0))

        with patch("predictor.identify_plant_and_disease_with_vision", return_value=None):
            r_up = self.client.post(
                "/predict",
                data={"file": (io.BytesIO(clean_bytes), "apple_up.jpg"), "capture_mode": "upload"},
                content_type="multipart/form-data",
            )
            r_cam = self.client.post(
                "/predict",
                data={
                    "file": (io.BytesIO(clean_bytes), "apple_cam0.jpg"),
                    "capture_mode": "live_camera",
                    "frames": [
                        (io.BytesIO(clean_bytes), "cam0.jpg"),
                        (io.BytesIO(f1), "cam1.jpg"),
                        (io.BytesIO(f2), "cam2.jpg"),
                        (io.BytesIO(f_blur), "cam_blur.jpg"),
                    ],
                },
                content_type="multipart/form-data",
            )

        self.assertEqual(r_up.status_code, 200)
        self.assertEqual(r_cam.status_code, 200)
        d_up = r_up.get_json()
        d_cam = r_cam.get_json()

        self.assertEqual(d_up["crop"], d_cam["crop"])
        self.assertEqual(d_up["disease"], d_cam["disease"])
        self.assertTrue(d_cam["leaf_detected"])
        self.assertEqual(d_up["capture_mode"], "upload")
        self.assertEqual(d_cam["capture_mode"], "live_camera")
        self.assertTrue((d_cam.get("multi_frame") or {}).get("enabled"))
        self.assertGreaterEqual((d_cam.get("multi_frame") or {}).get("frames_rejected_blur_or_exposure", 0), 1)
        self.assertEqual((d_cam.get("multi_frame") or {}).get("scene_consistent_frames"), 3)

    def test_05_lesion_metrics_zero_on_clean_healthy_and_detects_spots(self):
        from image_preprocessing import calculate_lesion_metrics
        healthy_dir = os.path.join(BASE_DIR, "dataset", "validation", "Apple___healthy")
        spot_dir = os.path.join(BASE_DIR, "dataset", "validation", "Rose___Black_spot")
        h_imgs = sorted(glob.glob(os.path.join(healthy_dir, "*")))[:3]
        s_imgs = sorted(glob.glob(os.path.join(spot_dir, "*")))[:3]
        self.assertTrue(h_imgs and s_imgs)
        for p in h_imgs:
            m = calculate_lesion_metrics(cv2.imread(p))
            self.assertEqual(m["affected_area_pct"], 0.0)
        spot_areas = [calculate_lesion_metrics(cv2.imread(p))["affected_area_pct"] for p in s_imgs]
        self.assertGreater(max(spot_areas), 3.0)

    def test_06_low_margin_cherry_probe_retains_uncertain_not_forced_prunus_avium(self):
        sr = resolve_species(
            quality_valid=True,
            leaf_detected=True,
            top_hosts=[{"host": "Citrus", "confidence": 0.62}, {"host": "Rose", "confidence": 0.25}],
            host_probs={"Citrus": 0.62, "Rose": 0.25},
            vision=None,
            v2_probe={
                "species": "Cherry",
                "species_confidence": 0.58,
                "cosine_similarity": 0.61,
                "ood_threshold": 0.4882,
                "top_species": [
                    {"species": "Cherry", "confidence": 0.58},
                    {"species": "Mango", "confidence": 0.48},
                ],
                "top_diseases": [],
            },
        )
        self.assertEqual(sr["status"], "uncertain")
        self.assertEqual(sr["species_status"], "UNCERTAIN")
        self.assertIsNone(sr["resolved_species"])
        self.assertIsNone(sr["resolved_species_profile"])
        self.assertFalse(sr["disease_analysis_allowed"])

    def test_07_phase_g_response_contract_and_no_duplicate_prescription(self):
        val_imgs = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "validation", "Rose___Black_spot", "*")))
        self.assertTrue(val_imgs)
        bgr = cv2.imread(val_imgs[0])
        raw = _encode_jpg(bgr)

        # Unsupported tree specimen (Guava via vision) must expose all Phase G fields cleanly
        guava_vision = {
            "plant_detected": "yes",
            "image_content_type": "leaf",
            "plant_common_name": "Guava",
            "plant_scientific_name": "Psidium guajava",
            "plant_category": "Fruit Tree",
            "identification_uncertainty": "low",
            "uncertainty_reason": "",
            "suitable_for_disease_diagnosis": True,
            "suitability_reason": "Clear leaf",
            "is_blurry_or_unusable": False,
            "is_healthy": False,
            "disease_observation": "Algal leaf spot",
            "observed_symptoms": ["Dark spots"],
            "leaf_boxes": [],
        }
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=guava_vision):
            resp = self.client.post(
                "/predict",
                data={"file": (io.BytesIO(raw), "guava_leaf.jpg")},
                content_type="multipart/form-data",
            )
        self.assertEqual(resp.status_code, 200)
        d = resp.get_json()
        required_keys = [
            "plant_name", "scientific_name", "species_confidence", "species_status",
            "species_candidates", "disease_name", "disease_confidence", "disease_status",
            "visible_symptoms", "lesion_area_pct", "lesion_area_verified", "severity",
            "treatment", "prevention", "diagnosis_status", "uncertainty_reason",
            "active_model_version", "model_evidence",
        ]
        for k in required_keys:
            self.assertIn(k, d, f"Missing Phase G key: {k}")
        self.assertEqual(d["plant_name"], "Guava")
        self.assertEqual(d["scientific_name"], "Psidium guajava")
        self.assertNotEqual(d["chemical_overview"], d["disease"])
        self.assertIn("withheld", (d.get("chemical_overview") or "").lower())

    def test_08_low_confidence_healthy_class_stays_uncertain(self):
        from recommendations import get_recommendations
        rec = get_recommendations(
            predicted_class="Tomato___healthy",
            confidence=0.2934,
            top_predictions=[],
            image_quality={"valid": True},
            morphology={},
            top_hosts=[{"host": "Tomato", "confidence": 0.5674}],
            is_ood=False,
        )
        self.assertEqual(rec["status_code"], "uncertain")
        self.assertFalse(rec["is_healthy"])
        self.assertFalse(rec["chemical_treatments_allowed"])

    def test_09_broccoli_and_v11_disease_detection_and_species_masking(self):
        from leafvision_predictor import get_alt_backbone_predictor
        from predictor import get_predictor
        alt = get_alt_backbone_predictor()
        if not alt.is_ready():
            alt.load()
        self.assertTrue(alt.is_ready(), f"Primary EfficientNet-B0 v1.2 unavailable: {alt.load_error}")

        val_imgs = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "validation", "Apple___healthy", "*")))
        self.assertTrue(val_imgs)
        bgr = cv2.imread(val_imgs[0])
        raw = _encode_jpg(bgr)

        broccoli_alt_dm = {
            "ready": True,
            "model_version": alt.meta["model_version"],
            "species": "Broccoli",
            "raw_species": "Broccoli",
            "species_confidence": 0.89,
            "species_uncertain": False,
            "top_species": [{"species": "Broccoli", "confidence": 0.89}, {"species": "Cabbage", "confidence": 0.06}],
            "disease": "Downy Mildew",
            "disease_raw": "Broccoli | Downy Mildew",
            "disease_confidence": 0.86,
            "top_diseases": [{"species": "Broccoli", "disease": "Downy Mildew", "raw_label": "Broccoli | Downy Mildew", "confidence": 0.86}],
            "masked_diseases": [
                {"species": "Broccoli", "disease": "Downy Mildew", "raw_label": "Broccoli | Downy Mildew", "confidence": 0.86},
                {"species": "Broccoli", "disease": "Healthy", "raw_label": "Broccoli | Healthy", "confidence": 0.14},
            ],
            "has_trained_diseases": True,
            "health_status": "diseased",
            "health_confidence": 0.88,
            "cosine_similarity": 0.71,
            "ood_threshold": 0.45,
            "is_ood": False,
            "in_distribution": True,
            "is_v1_disease_host": False,
        }
        pred = get_predictor()
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=None):
            res = pred.predict(raw, skip_vision=True, filename="broccoli_dm.jpg", alt_probe_override=broccoli_alt_dm)
        self.assertEqual(res["crop"], "Broccoli")
        self.assertEqual(res["disease"], "Downy Mildew")
        self.assertNotEqual(res["status"], "unsupported_species")
        self.assertTrue(res["diagnosis_performed"])
        self.assertFalse(res["chemical_treatments_allowed"])
        self.assertGreater(len(res["description"]), 40)

        # Verify impossible cross-species masking on real AltBackbonePredictor
        masked_res = alt.predict(bgr, species_override="Broccoli")
        for md in masked_res.get("masked_diseases", []):
            self.assertEqual(md["species"], "Broccoli")
        self.assertNotIn("Apple | Apple Scab", [md["raw_label"] for md in masked_res.get("masked_diseases", [])])

    def test_10_known_species_uncertain_disease_preserves_crop_name(self):
        from leafvision_predictor import get_alt_backbone_predictor
        from predictor import get_predictor
        alt = get_alt_backbone_predictor()
        if not alt.is_ready():
            alt.load()
        val_imgs = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "validation", "Apple___healthy", "*")))
        raw = _encode_jpg(cv2.imread(val_imgs[0]))

        broccoli_low_dis = {
            "ready": True,
            "model_version": alt.meta["model_version"],
            "species": "Broccoli",
            "raw_species": "Broccoli",
            "species_confidence": 0.87,
            "species_uncertain": False,
            "top_species": [{"species": "Broccoli", "confidence": 0.87}, {"species": "Cabbage", "confidence": 0.05}],
            "disease": "Downy Mildew",
            "disease_raw": "Broccoli | Downy Mildew",
            "disease_confidence": 0.52,
            "top_diseases": [{"species": "Broccoli", "disease": "Downy Mildew", "raw_label": "Broccoli | Downy Mildew", "confidence": 0.52}],
            "masked_diseases": [
                {"species": "Broccoli", "disease": "Downy Mildew", "raw_label": "Broccoli | Downy Mildew", "confidence": 0.52},
                {"species": "Broccoli", "disease": "Healthy", "raw_label": "Broccoli | Healthy", "confidence": 0.48},
            ],
            "has_trained_diseases": True,
            "health_status": "diseased",
            "health_confidence": 0.55,
            "cosine_similarity": 0.70,
            "ood_threshold": 0.45,
            "is_ood": False,
            "in_distribution": True,
            "is_v1_disease_host": False,
        }
        pred = get_predictor()
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=None):
            res = pred.predict(raw, skip_vision=True, filename="broccoli_unc.jpg", alt_probe_override=broccoli_low_dis)
        self.assertEqual(res["crop"], "Broccoli")
        self.assertNotEqual(res["crop"], "Uncertain Plant")
        self.assertEqual(res["status"], "uncertain")
        self.assertFalse(res["diagnosis_performed"])
        self.assertFalse(res["chemical_treatments_allowed"])

    def test_11_capability_registry_and_37_crop_endpoints(self):
        from compatibility_engine import get_species_capabilities
        mango = get_species_capabilities("Mango")
        self.assertTrue(mango["species_identification"])
        self.assertTrue(mango["disease_identification"])
        self.assertTrue(mango["pest_identification"])
        self.assertEqual(set(mango["trained_pests"]), {"Cutting Weevil", "Gall Midge"})
        self.assertFalse(mango["prescription_available"])
        self.assertEqual(mango["treatment_availability"], "general_management")
        self.assertEqual(len(mango["trained_diseases"]), 6)

        hibiscus = get_species_capabilities("Hibiscus")
        self.assertTrue(hibiscus["species_identification"])
        self.assertFalse(hibiscus["disease_identification"])
        self.assertFalse(hibiscus["prescription_available"])

        for expanded_sp in ("Neem", "Guava", "Papaya", "Coconut", "Banana"):
            ecaps = get_species_capabilities(expanded_sp)
            self.assertTrue(ecaps["species_identification"], expanded_sp)
            self.assertTrue(ecaps["disease_identification"], expanded_sp)

        broccoli = get_species_capabilities("Broccoli")
        self.assertTrue(broccoli["species_identification"])
        self.assertTrue(broccoli["disease_identification"])
        self.assertFalse(broccoli["prescription_available"])
        self.assertEqual(broccoli["treatment_availability"], "general_management")

        apple = get_species_capabilities("Apple")
        self.assertTrue(apple["disease_identification"])
        self.assertTrue(apple["prescription_available"])
        self.assertEqual(apple["treatment_availability"], "full_prescription")

        h_resp = self.client.get("/health")
        self.assertEqual(h_resp.status_code, 200)
        h = h_resp.get_json()
        self.assertTrue(h.get("primary_model_ready"))
        self.assertEqual(h.get("supported_species_count"), 40)
        self.assertEqual(h.get("supported_disease_classes_count"), 127)
        self.assertIn("Broccoli", h.get("supported_hosts", []))
        self.assertIn("Guava", h.get("supported_hosts", []))

        c_resp = self.client.get("/api/crops")
        self.assertEqual(c_resp.status_code, 200)
        c = c_resp.get_json()
        self.assertIn("Broccoli", c.get("crops", []))
        self.assertIn("Rice", c.get("crops", []))
        self.assertIn("Papaya", c.get("crops", []))
        self.assertEqual(len([x for x in c.get("crops", []) if x != "All"]), 40)

        # Verify every canonical taxonomy entry validates cleanly against its own scientific name (Broccoli, Cauliflower, etc.)
        from species_resolver import _TAXONOMY_ENTRIES, _to_public_profile, validate_canonical_identity
        for entry in _TAXONOMY_ENTRIES:
            prof = _to_public_profile(entry)
            ok, _ = validate_canonical_identity(
                common_name=prof["common_name"],
                scientific_name=prof["scientific_name"],
                genus=prof["genus"],
                family=prof["family"],
                category=prof["category"],
            )
            self.assertTrue(ok, f"Canonical self-validation failed for {prof['common_name']}")

    def test_12_mango_high_uncertainty_vision_with_v1_citrus_preserves_mango(self):
        val_imgs = sorted(glob.glob(os.path.join(BASE_DIR, "raw_species_pilot", "Mango", "*.jpg")))
        self.assertTrue(val_imgs)
        raw = _encode_jpg(cv2.imread(val_imgs[0]))

        mango_detached_vis = {
            "image_content_type": "leaf",
            "plant_detected": "yes",
            "conflicting_views_detected": False,
            "is_multi_candidate_conflict": False,
            "plant_common_name": "Mango",
            "plant_scientific_name": "Mangifera indica",
            "plant_genus": "Mangifera",
            "plant_family": "Anacardiaceae",
            "plant_category": "Fruit Tree",
            "identification_status": "uncertain",
            "visible_characteristics": "A person holding a detached elongated green leaf displaying numerous dark necrotic spots.",
            "visual_symptoms": {"spots_present": True, "spot_color": "dark brown", "distribution": "scattered spots", "description": "Scattered dark necrotic spots"},
            "possible_conditions": ["Fungal leaf spot"],
            "supporting_evidence": "Elongated leathery lamina with dark spots.",
            "alternative_explanations": [],
            "identification_uncertainty": "high",
            "uncertainty_reason": "Detached leaf without tree or fruit context.",
            "suitable_for_disease_diagnosis": True,
            "suitability_reason": "Leaf visible.",
            "is_blurry_or_unusable": False,
            "is_healthy": False,
            "disease_observation": "Dark spots on leaf blade",
            "observed_symptoms": ["Dark necrotic spots"],
            "leaf_boxes": [],
        }
        fake_citrus = np.zeros(len(self.predictor.class_names), dtype=np.float32)
        fake_citrus[self.predictor.class_names.index("Citrus___healthy")] = 0.90
        fake_citrus[self.predictor.class_names.index("Rose___Black_spot")] = 0.08
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=mango_detached_vis), \
             patch.object(self.predictor, "_run_v2_species_probe", return_value=None), \
             patch.object(self.predictor, "alt_backbone", None), \
             patch("predictor.torch.softmax", return_value=type("T", (), {"cpu": lambda s: type("C", (), {"numpy": lambda c: [fake_citrus]})()})()):
            resp = self.client.post("/predict", data={"file": (io.BytesIO(raw), "mango_hand.jpg")}, content_type="multipart/form-data")
        self.assertEqual(resp.status_code, 200)
        d = resp.get_json()
        self.assertNotEqual(d["crop"], "Citrus")
        self.assertIn(d["crop"], ("Mango", "Uncertain Plant"))
        self.assertNotEqual(d.get("plant_name"), "Citrus")
        self.assertNotIn("Citrus", d.get("disease", ""))
        self.assertFalse(d["diagnosis_performed"])
        self.assertFalse(d["chemical_treatments_allowed"])
        self.assertNotIn("A person holding", d.get("disease", ""))

    def test_13_offline_mango_preserved_and_captions_never_leak_into_disease(self):
        # 1. Offline v1.1 Mango at 0.419 (high margin 0.31, cos 0.62) must NOT be overridden by v1 Citrus 0.90
        canvas = np.full((300, 300, 3), (35, 115, 35), dtype=np.uint8)
        cv2.circle(canvas, (150, 150), 90, (25, 130, 30), -1)
        cv2.circle(canvas, (130, 140), 10, (25, 25, 45), -1)
        jpg = _encode_jpg(canvas)
        raw_probs = np.zeros(len(self.predictor.class_names), dtype=np.float32)
        raw_probs[self.predictor.class_names.index("Citrus___healthy")] = 0.90
        alt_mango = {
            "ready": True,
            "model_version": "FloraScan-Alt-efficientnet_b0-FullGPU-v1.1",
            "raw_species": "Mango",
            "species_confidence": 0.4191,
            "species_uncertain": True,
            "top_species": [
                {"species": "Mango", "scientific_name": "Mangifera indica", "confidence": 0.4191},
                {"species": "Coffee", "scientific_name": "Coffea spp.", "confidence": 0.1046},
            ],
            "disease": None,
            "disease_raw": "Apple | Healthy",
            "disease_confidence": 0.4,
            "top_diseases": [],
            "masked_diseases": [],
            "health_status": "unknown",
            "health_confidence": 0.5,
            "cosine_similarity": 0.6178,
            "ood_threshold": 0.4882,
            "in_distribution": True,
            "is_v1_disease_host": False,
            "has_trained_diseases": False,
            "disease_species": [],
            "trained_species": ["Mango"],
        }
        res_m = self.predictor.predict(
            jpg, skip_vision=True, raw_probs_override=raw_probs, alt_probe_override=alt_mango
        )
        self.assertEqual(res_m["crop"], "Uncertain Plant")
        self.assertEqual(res_m["status"], "uncertain")
        self.assertFalse(res_m["diagnosis_performed"])
        self.assertFalse(res_m["chemical_treatments_allowed"])
        self.assertNotIn("Citrus", res_m["disease"])

        # 1b. Confident offline v1.2 Mango probe routes to the trained Mango disease head
        alt_mango_ok = {
            **alt_mango,
            "model_version": "FloraScan-Alt-efficientnet_b0-FullGPU-v1.2-Mango",
            "species_confidence": 0.93,
            "species_uncertain": False,
            "top_species": [
                {"species": "Mango", "scientific_name": "Mangifera indica", "confidence": 0.93},
                {"species": "Citrus", "scientific_name": "Citrus spp.", "confidence": 0.03},
            ],
            "disease": "Anthracnose",
            "disease_raw": "Mango | Anthracnose",
            "disease_confidence": 0.96,
            "top_diseases": [
                {"species": "Mango", "disease": "Anthracnose", "raw_label": "Mango | Anthracnose", "confidence": 0.96},
                {"species": "Mango", "disease": "Healthy", "raw_label": "Mango | Healthy", "confidence": 0.04},
            ],
            "masked_diseases": [
                {"species": "Mango", "disease": "Anthracnose", "raw_label": "Mango | Anthracnose", "confidence": 0.96},
                {"species": "Mango", "disease": "Healthy", "raw_label": "Mango | Healthy", "confidence": 0.04},
            ],
            "health_status": "diseased",
            "health_confidence": 0.97,
            "cosine_similarity": 0.72,
            "has_trained_diseases": True,
            "disease_species": ["Mango"],
        }
        res_ok = self.predictor.predict(
            jpg, skip_vision=True, raw_probs_override=raw_probs, alt_probe_override=alt_mango_ok
        )
        self.assertEqual(res_ok["crop"], "Mango")
        self.assertEqual(res_ok["disease"], "Anthracnose")
        self.assertTrue(res_ok["diagnosis_performed"])
        self.assertFalse(res_ok["chemical_treatments_allowed"])
        self.assertIn(res_ok["status"], ("confirmed", "likely", "Healthy"))

        # 2. Ambiguous offline non-v1 image must withhold to uncertain, NEVER hallucinate Citrus Greening
        alt_low = {
            **alt_mango,
            "species_confidence": 0.25,
            "top_species": [
                {"species": "Mango", "scientific_name": "Mangifera indica", "confidence": 0.25},
                {"species": "Neem", "scientific_name": "Azadirachta indica", "confidence": 0.22},
            ],
        }
        res_u = self.predictor.predict(
            jpg, skip_vision=True, raw_probs_override=raw_probs, alt_probe_override=alt_low
        )
        self.assertEqual(res_u["status"], "uncertain")
        self.assertEqual(res_u["crop"], "Uncertain Plant")
        self.assertNotIn("Citrus", res_u["disease"])
        self.assertIsNone(res_u.get("diagnosis_description"))

        # 3. Vision descriptive caption must never become result["disease"]
        fake_vis = {
            "image_content_type": "leaf",
            "plant_detected": "yes",
            "plant_common_name": "Uncertain Plant",
            "plant_scientific_name": "Unconfirmed",
            "visible_characteristics": "A person holding a detached elongated green leaf displaying numerous dark necrotic spots.",
            "identification_uncertainty": "high",
            "suitable_for_disease_diagnosis": True,
        }
        with patch("predictor.identify_plant_and_disease_with_vision", return_value=fake_vis):
            res_cap = self.predictor.predict(
                jpg, skip_vision=False, raw_probs_override=raw_probs, alt_probe_override=alt_low
            )
        self.assertNotIn("person holding", res_cap["disease"].lower())
        self.assertIsNone(res_cap.get("diagnosis_description"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
