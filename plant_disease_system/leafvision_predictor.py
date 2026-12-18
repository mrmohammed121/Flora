"""
leafvision_predictor.py - Modular Inference Component for BSD-3 Agricultural Backbones

Enforces licensing guardrails (blocks un-licensed LABA-SNU/LeafVision checkpoints),
loads trained weights safely with `weights_only=True` and `strict=True`, runs
calibrated Species / Disease / Health inference + OOD cosine screening, and checks
species-disease botanical compatibility before emitting predictions.
"""

from __future__ import annotations

import json
import os
import sys
import threading

import torch
import torch.nn.functional as F

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from compatibility_engine import is_disease_compatible_with_species
from leafvision_preprocessing import load_config, preprocess_image_for_backbone
from leafvision_training import MultiHeadAgronomyNet, assert_license_safe

MAPPING_PATH = os.path.join(BASE_DIR, "leafvision_class_mapping.json")


def is_alt_backbone_enabled() -> bool:
    env_flag = os.getenv("FLORASCAN_ENABLE_ALT_BACKBONE")
    if env_flag is not None:
        return env_flag.strip() == "1"
    try:
        return bool(load_config().get("enable_alt_backbone", False))
    except Exception:
        return False


class AltBackbonePredictor:
    """Thread-safe CPU/GPU predictor for calibrated BSD-3 EfficientNet-B0 / ResNet-18 checkpoints."""

    def __init__(self, arch: str = None, checkpoint_path: str = None, device: str = "cpu"):
        cfg = load_config()
        self.cfg = cfg
        self.arch = arch or cfg.get("default_backbone", "efficientnet_b0")
        b_cfg = cfg.get("available_backbones", {}).get(self.arch)
        if not b_cfg:
            raise ValueError(f"Architecture '{self.arch}' not configured in leafvision_config.json.")

        rel_ckpt = checkpoint_path or b_cfg["checkpoint_path"]
        self.checkpoint_path = rel_ckpt if os.path.isabs(rel_ckpt) else os.path.join(BASE_DIR, rel_ckpt)
        assert_license_safe(self.arch, self.checkpoint_path)

        self.preset = b_cfg.get("preprocessing", "imagenet")
        self.device = torch.device(device)
        self._lock = threading.Lock()
        self.model: MultiHeadAgronomyNet | None = None
        self.meta: dict = {}
        self.mapping: dict = {}

    def is_ready(self) -> bool:
        return self.model is not None

    def load(self) -> bool:
        if not os.path.isfile(self.checkpoint_path):
            return False
        assert_license_safe(self.arch, self.checkpoint_path)
        with open(self.checkpoint_path, "rb") as f:
            head = f.read(80)
        if b"git-lfs.github.com" in head:
            raise RuntimeError(f"Refusing to load Git LFS pointer instead of weights: {self.checkpoint_path}")

        ckpt = torch.load(self.checkpoint_path, map_location=self.device, weights_only=True)
        with open(MAPPING_PATH, "r", encoding="utf-8") as f:
            self.mapping = json.load(f)

        species_names = ckpt["species_names"]
        disease_names = ckpt["disease_names"]
        health_labels = ckpt["health_labels"]
        net = MultiHeadAgronomyNet(
            arch=ckpt["arch"],
            num_species=len(species_names),
            num_diseases=len(disease_names),
            num_health=len(health_labels),
            pretrained=False,
        )
        net.load_state_dict(ckpt["model_state_dict"], strict=True)
        net.eval().to(self.device)

        self.model = net
        self.meta = {
            "arch": ckpt["arch"],
            "model_version": ckpt.get("model_version", f"FloraScan-Alt-{self.arch}-BSD3"),
            "license": ckpt.get("license", "BSD-3-Clause"),
            "weights_source": ckpt.get("weights_source"),
            "species_names": species_names,
            "disease_names": disease_names,
            "health_labels": health_labels,
            "centroids": ckpt["centroids"].to(self.device),
            "species_temperature": float(ckpt.get("species_temperature", 1.0)),
            "disease_temperature": float(ckpt.get("disease_temperature", 1.0)),
            "ood_threshold": float(ckpt.get("ood_cosine_threshold", 0.45)),
        }
        return True

    def predict(self, image_source, use_roi_crop: bool = False) -> dict:
        if not self.is_ready():
            if not self.load():
                return {"ready": False, "error": f"Checkpoint not trained/present at {self.checkpoint_path}"}

        tensor, prep_meta = preprocess_image_for_backbone(
            image_source,
            preset=self.preset,
            use_roi_crop=use_roi_crop,
        )
        with self._lock, torch.inference_mode():
            x = tensor.to(self.device)
            sp_logits, dis_logits, h_logits, emb = self.model(x)
            t_sp = max(0.05, self.meta["species_temperature"])
            t_dis = max(0.05, self.meta["disease_temperature"])
            sp_probs = torch.softmax(sp_logits / t_sp, dim=1)[0]
            dis_probs = torch.softmax(dis_logits / t_dis, dim=1)[0]
            h_probs = torch.softmax(h_logits, dim=1)[0]
            emb_n = F.normalize(emb, dim=1)
            cos_sim = float(torch.max(torch.matmul(emb_n, self.meta["centroids"].t())).item())

        sp_names = self.meta["species_names"]
        dis_names = self.meta["disease_names"]
        h_labels = self.meta["health_labels"]
        sci_map = self.mapping.get("scientific_names", {})

        top_sp_vals, top_sp_idx = torch.topk(sp_probs, k=min(3, len(sp_names)))
        top_species = [
            {
                "species": sp_names[int(i)],
                "scientific_name": sci_map.get(sp_names[int(i)], "Unconfirmed"),
                "confidence": round(float(v), 4),
            }
            for v, i in zip(top_sp_vals, top_sp_idx)
        ]

        primary_sp = top_species[0]["species"]
        primary_sp_conf = top_species[0]["confidence"]
        ood_thr = self.meta["ood_threshold"]
        is_ood = (primary_sp == "Background") or (cos_sim < ood_thr)
        sp_uncertain = is_ood or (primary_sp_conf < self.cfg["thresholds"]["species_unknown_threshold"])

        top_d_vals, top_d_idx = torch.topk(dis_probs, k=min(5, len(dis_names)))
        top_diseases = []
        for v, i in zip(top_d_vals, top_d_idx):
            raw_lbl = dis_names[int(i)]
            sp_part, dis_part = raw_lbl.split(" | ", 1) if " | " in raw_lbl else (primary_sp, raw_lbl)
            compat_ok, compat_reason, _ = is_disease_compatible_with_species(primary_sp, raw_lbl)
            top_diseases.append({
                "raw_label": raw_lbl,
                "species": sp_part,
                "disease": dis_part,
                "confidence": round(float(v), 4),
                "species_compatible": bool(compat_ok),
                "compatibility_note": compat_reason,
                "source": f"BSD3-{self.arch}",
            })

        h_best_i = int(torch.argmax(h_probs).item())
        health_pred = h_labels[h_best_i]
        health_conf = round(float(h_probs[h_best_i]), 4)

        compatible_dis = [d for d in top_diseases if d["species_compatible"]]
        if health_pred == "diseased" and health_conf >= 0.70:
            diseased_only = [d for d in compatible_dis if "healthy" not in d["disease"].lower()]
            if diseased_only:
                compatible_dis = diseased_only
        selected_dis = compatible_dis[0] if (not is_ood and compatible_dis) else top_diseases[0]

        return {
            "ready": True,
            "model_version": self.meta["model_version"],
            "license": self.meta["license"],
            "preprocessing": prep_meta,
            "species": "Uncertain Plant" if is_ood else primary_sp,
            "raw_species": primary_sp,
            "scientific_name": "Unconfirmed" if is_ood else sci_map.get(primary_sp, "Unconfirmed"),
            "species_confidence": primary_sp_conf,
            "species_uncertain": sp_uncertain,
            "is_ood": is_ood,
            "in_distribution": not is_ood,
            "is_v1_disease_host": primary_sp in ("Apple", "Citrus", "Pepper", "Potato", "Rose", "Tomato"),
            "cosine_similarity": round(cos_sim, 4),
            "ood_threshold": ood_thr,
            "top_species": top_species,
            "disease": None if is_ood else selected_dis["disease"],
            "disease_raw": None if is_ood else selected_dis["raw_label"],
            "disease_confidence": None if is_ood else selected_dis["confidence"],
            "top_diseases": top_diseases,
            "health_status": health_pred,
            "health_confidence": health_conf,
        }


_ALT_SINGLETON: AltBackbonePredictor | None = None


def get_alt_backbone_predictor(arch: str = None) -> AltBackbonePredictor:
    global _ALT_SINGLETON
    if _ALT_SINGLETON is None or (arch and _ALT_SINGLETON.arch != arch):
        _ALT_SINGLETON = AltBackbonePredictor(arch=arch)
    return _ALT_SINGLETON
