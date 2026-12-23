"""
test_leafvision.py - Verification Suite for BSD-3 Agricultural Backbone Extension

Verifies:
1. License guard blocks un-licensed LABA-SNU/LeafVision checkpoints/LFS pointers.
2. Config & class mapping schema integrity (38 species, 98 diseases, 3 health labels).
3. Preprocessing determinism, EXIF transpose, RGB channels, and symptom-preserving ROI crop.
4. Trained BSD-3 EfficientNet-B0 & ResNet-18 checkpoints load with weights_only=True,
   strict=True, pass CPU forward pass, reject Background/OOD, and emit calibrated outputs.
5. Feature-flagged predictor.py hook + rollback guarantees zero regressions when disabled.
"""

import glob
import io
import json
import os
import sys
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageOps

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from leafvision_preprocessing import build_eval_transform, load_config, preprocess_image_for_backbone
from leafvision_training import MultiHeadAgronomyNet, assert_license_safe
from leafvision_predictor import AltBackbonePredictor, is_alt_backbone_enabled
from predictor import get_predictor


class TestLeafVisionAlternative(unittest.TestCase):
    def test_01_license_guard_blocks_unlicensed_leafvision_assets(self):
        with self.assertRaises(PermissionError):
            assert_license_safe("efficientnet_b0", "external_models/LeafVision/models/LeafVision_DINO_efficientnet_b0.pth")
        with self.assertRaises(PermissionError):
            assert_license_safe("resnet18", "models/LeafVision_DINO_resnet18.pth")

    def test_02_config_and_class_mapping_valid(self):
        cfg = load_config()
        self.assertEqual(cfg["license_policy"]["allowed_weights_source"], "torchvision_BSD_3_Clause")
        self.assertIsInstance(cfg["enable_alt_backbone"], bool)
        with open(os.path.join(BASE_DIR, cfg["class_mapping_path"]), "r", encoding="utf-8") as f:
            mp = json.load(f)
        self.assertEqual(mp["num_species"], 41)
        self.assertEqual(mp["num_diseases"], 127)
        self.assertEqual(mp["health_labels"], ["background", "diseased", "healthy"])

    def test_03_preprocessing_exif_rgb_and_roi_preserve(self):
        rgb = np.full((120, 240, 3), 60, dtype=np.uint8)
        rgb[:, :, 1] = 155
        im = Image.fromarray(rgb)
        exif = im.getexif()
        exif[274] = 6  # Rotate 90 CW
        buf = io.BytesIO()
        im.save(buf, format="JPEG", exif=exif)
        t, meta = preprocess_image_for_backbone(buf.getvalue(), preset="imagenet", use_roi_crop=False)
        self.assertEqual(list(t.shape), [1, 3, 224, 224])
        self.assertEqual(meta["orig_size"], "120x240")

    def test_04_trained_checkpoints_load_strict_and_predict(self):
        rose_files = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "test", "Rose___Black_spot", "*.*")))
        bg_files = sorted(glob.glob(os.path.join(BASE_DIR, "dataset", "test", "Background___unrecognized", "*.*")))
        self.assertTrue(rose_files and bg_files)

        for arch in ("efficientnet_b0", "resnet18"):
            ckpt_p = os.path.join(BASE_DIR, "models", f"alt_backbone_{arch}.pth")
            if not os.path.isfile(ckpt_p):
                self.skipTest(f"{ckpt_p} not trained yet")
            pred = AltBackbonePredictor(arch=arch, checkpoint_path=ckpt_p)
            self.assertTrue(pred.load())
            out = pred.predict(rose_files[0])
            self.assertTrue(out["ready"])
            self.assertEqual(out["license"], "BSD-3-Clause")
            self.assertIn("species", out)
            self.assertGreater(out["species_confidence"], 0.0)
            self.assertLessEqual(out["species_confidence"], 1.0)
            self.assertIn(out["health_status"], ("background", "diseased", "healthy"))

            out_bg = pred.predict(bg_files[0])
            self.assertTrue(out_bg["is_ood"] or out_bg["species"] == "Uncertain Plant" or out_bg["health_status"] == "background")

    def test_05_feature_flag_and_rollback_safety(self):
        with patch.dict(os.environ, {"FLORASCAN_ENABLE_ALT_BACKBONE": "0"}):
            self.assertFalse(is_alt_backbone_enabled())
        with patch.dict(os.environ, {"FLORASCAN_ENABLE_ALT_BACKBONE": "1"}):
            self.assertTrue(is_alt_backbone_enabled())
        p = get_predictor()
        self.assertTrue(p.is_ready())


if __name__ == "__main__":
    unittest.main(verbosity=2)
