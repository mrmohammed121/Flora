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
from leafvision_training import assert_license_safe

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

    def __init__(self, arch: str = None, checkpoint_path: str = None, device: str = None):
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
        resolved_dev = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.device = torch.device(resolved_dev)
        self._lock = threading.Lock()
        self.model: MultiHeadAgronomyNet | None = None
        self.meta: dict = {}
        self.mapping: dict = {}
        self.species_names: list = []
        self.disease_names: list = []
        self.health_labels: list = []
        self.scientific_names: dict = {}
        self.load_error: str | None = None

    def is_ready(self) -> bool:
        return self.model is not None

    def load(self) -> bool:
        if not os.path.isfile(self.checkpoint_path):
            self.load_error = f"Checkpoint file missing: {self.checkpoint_path}"
            return False
        try:
            assert_license_safe(self.arch, self.checkpoint_path)
            with open(self.checkpoint_path, "rb") as f:
                head = f.read(80)
            if b"git-lfs.github.com" in head:
                raise RuntimeError(f"Refusing to load Git LFS pointer instead of weights: {self.checkpoint_path}")

            ckpt = torch.load(self.checkpoint_path, map_location=self.device, weights_only=True)
            species_names = ckpt["species_names"]
            disease_names = ckpt["disease_names"]
            health_labels = ckpt["health_labels"]

            b_cfg = (self.cfg.get("available_backbones") or {}).get(self.arch, {})
            configured_map = b_cfg.get("class_mapping_path") or self.cfg.get("class_mapping_path") or "leafvision_class_mapping.json"
            candidates = [configured_map, "leafvision_class_mapping_v13.json", "leafvision_class_mapping.json"]
            loaded_map = None
            for rel_map in candidates:
                map_path = rel_map if os.path.isabs(rel_map) else os.path.join(BASE_DIR, rel_map)
                if not os.path.isfile(map_path):
                    continue
                with open(map_path, "r", encoding="utf-8") as f:
                    cand = json.load(f)
                if cand.get("species_names") == list(species_names) and cand.get("disease_names") == list(disease_names):
                    loaded_map = cand
                    break
            if loaded_map is None:
                with open(MAPPING_PATH, "r", encoding="utf-8") as f:
                    loaded_map = json.load(f)
            self.mapping = loaded_map
            scripted_path = os.path.splitext(self.checkpoint_path)[0] + ".scripted.pt"
            if os.path.isfile(scripted_path):
                net = torch.jit.load(scripted_path, map_location=self.device)
                net.eval()
            else:
                from leafvision_training import MultiHeadAgronomyNet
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
            self.load_error = None
            self.species_names = species_names
            self.disease_names = disease_names
            self.health_labels = health_labels
            self.scientific_names = self.mapping.get("scientific_names", {})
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
        except Exception as exc:
            self.load_error = str(exc)
            raise

    def _decode_probs(self, sp_probs: torch.Tensor, dis_probs: torch.Tensor, h_probs: torch.Tensor, cos_sim: float, prep_meta: dict, raw_vecs: bool = False, species_override: str = None) -> dict:
        sp_names = self.meta["species_names"]
        dis_names = self.meta["disease_names"]
        h_labels = self.meta["health_labels"]
        sci_map = self.mapping.get("scientific_names", {})

        top_sp_vals, top_sp_idx = torch.topk(sp_probs, k=min(5, len(sp_names)))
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
        target_sp = species_override or primary_sp
        h_best_i = int(torch.argmax(h_probs).item())
        health_pred = h_labels[h_best_i]
        health_conf = round(float(h_probs[h_best_i]), 4)

        ood_thr = self.meta["ood_threshold"]
        strong_foliage_match = (
            primary_sp != "Background"
            and health_pred != "background"
            and primary_sp_conf >= 0.85
            and cos_sim >= max(0.38, ood_thr - 0.12)
        )
        is_ood = (primary_sp == "Background") or ((cos_sim < ood_thr) and not strong_foliage_match)
        sp_uncertain = is_ood or (primary_sp_conf < self.cfg["thresholds"]["species_unknown_threshold"])

        # Evaluate species-masked disease distribution strictly over diseases trained for target_sp
        # (prevents impossible cross-species labels such as Broccoli with Apple Scab).
        masked_indices = [
            idx_d for idx_d, lbl in enumerate(dis_names)
            if lbl.split(" | ", 1)[0].strip().lower() == target_sp.lower()
        ]
        # Conditional disease probabilities are inflated when species confidence is marginal
        # (e.g. 3-class Cherry softmax can reach 97.7% while Cherry species prob is 42.7%).
        # Calibrate offline disease confidence by the joint species probability.
        calib_factor = 1.0 if species_override else float(primary_sp_conf)
        masked_diseases = []
        if masked_indices:
            sub_probs = dis_probs[masked_indices]
            sub_sum = float(sub_probs.sum().item())
            norm_probs = (sub_probs / sub_sum) if sub_sum > 1e-8 else torch.full_like(sub_probs, 1.0 / len(masked_indices))
            order = torch.argsort(norm_probs, descending=True)
            for pos in order:
                orig_idx = masked_indices[int(pos)]
                raw_lbl = dis_names[orig_idx]
                sp_part, dis_part = raw_lbl.split(" | ", 1) if " | " in raw_lbl else (target_sp, raw_lbl)
                cond_conf = float(norm_probs[int(pos)])
                masked_diseases.append({
                    "raw_label": raw_lbl,
                    "species": sp_part,
                    "disease": dis_part,
                    "confidence": round(cond_conf * calib_factor, 4),
                    "conditional_confidence": round(cond_conf, 4),
                    "unconditional_confidence": round(float(dis_probs[orig_idx]), 4),
                    "species_compatible": True,
                    "compatibility_note": f"Directly trained class for {target_sp}.",
                    "source": self.meta["model_version"],
                })

        # Keep backward-compatible top_diseases preferring compatible classes of target_sp
        top_diseases = list(masked_diseases[:5])
        if not top_diseases:
            top_d_vals, top_d_idx = torch.topk(dis_probs, k=min(5, len(dis_names)))
            for v, i in zip(top_d_vals, top_d_idx):
                raw_lbl = dis_names[int(i)]
                sp_part, dis_part = raw_lbl.split(" | ", 1) if " | " in raw_lbl else (target_sp, raw_lbl)
                compat_ok, compat_reason, _ = is_disease_compatible_with_species(target_sp, raw_lbl)
                top_diseases.append({
                    "raw_label": raw_lbl,
                    "species": sp_part,
                    "disease": dis_part,
                    "confidence": round(float(v), 4),
                    "species_compatible": bool(compat_ok),
                    "compatibility_note": compat_reason,
                    "source": self.meta["model_version"],
                })

        selected_dis = None
        if masked_diseases and (not is_ood or species_override):
            cand_pool = masked_diseases
            if health_pred == "diseased" and health_conf >= 0.72:
                diseased_only = [d for d in masked_diseases if "healthy" not in d["disease"].lower()]
                if diseased_only:
                    cand_pool = diseased_only
            selected_dis = cand_pool[0]

        disease_species = sorted({lbl.split(" | ", 1)[0].strip() for lbl in dis_names if " | " in lbl})
        out = {
            "ready": True,
            "model_version": self.meta["model_version"],
            "license": self.meta["license"],
            "device": str(self.device),
            "preprocessing": prep_meta,
            "species": "Uncertain Plant" if is_ood else primary_sp,
            "raw_species": primary_sp,
            "scientific_name": "Unconfirmed" if is_ood else sci_map.get(primary_sp, "Unconfirmed"),
            "species_confidence": primary_sp_conf,
            "species_uncertain": sp_uncertain,
            "is_ood": is_ood,
            "in_distribution": not is_ood,
            "is_v1_disease_host": primary_sp in ("Apple", "Citrus", "Pepper", "Potato", "Rose", "Tomato"),
            "has_trained_diseases": len(masked_diseases) > 0,
            "disease_species": disease_species,
            "trained_species": list(sp_names),
            "cosine_similarity": round(cos_sim, 4),
            "ood_threshold": ood_thr,
            "top_species": top_species,
            "disease": selected_dis["disease"] if selected_dis else None,
            "disease_raw": selected_dis["raw_label"] if selected_dis else None,
            "disease_confidence": selected_dis["confidence"] if selected_dis else None,
            "disease_conditional_confidence": selected_dis.get("conditional_confidence") if selected_dis else None,
            "disease_unconditional_confidence": selected_dis.get("unconditional_confidence") if selected_dis else None,
            "disease_calibration_factor": round(calib_factor, 4),
            "unknown_condition": bool(is_ood or sp_uncertain),
            "condition_category": (
                "unknown_condition"
                if (is_ood or sp_uncertain)
                else (
                    "pest_damage"
                    if (selected_dis and selected_dis.get("raw_label") in set(self.mapping.get("pest_classes") or []))
                    else (
                        "healthy_leaf"
                        if (selected_dis and "healthy" in str(selected_dis.get("disease", "")).lower())
                        else ("plant_disease" if selected_dis else "unknown_condition")
                    )
                )
            ),
            "is_pest_damage": bool(selected_dis and selected_dis.get("raw_label") in set(self.mapping.get("pest_classes") or [])),
            "pest_classes": list(self.mapping.get("pest_classes") or []),
            "condition_labels": list(self.mapping.get("condition_labels") or ["Healthy leaf", "Plant disease", "Pest damage", "Unknown condition"]),
            "masked_diseases": masked_diseases,
            "top_diseases": top_diseases,
            "health_status": health_pred,
            "health_confidence": health_conf,
        }
        if raw_vecs:
            out["_probs"] = {
                "sp": sp_probs.detach().cpu(),
                "dis": dis_probs.detach().cpu(),
                "h": h_probs.detach().cpu(),
                "cos": cos_sim,
            }
        return out

    def predict(self, image_source, use_roi_crop: bool = False, return_probs: bool = False, species_override: str = None) -> dict:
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
            del x, sp_logits, dis_logits, h_logits, emb, emb_n

        return self._decode_probs(sp_probs, dis_probs, h_probs, cos_sim, prep_meta, raw_vecs=return_probs, species_override=species_override)

    def predict_batch_aggregate(self, image_sources: list, use_roi_crop: bool = False) -> dict:
        """Aggregates calibrated probabilities across multiple clear camera frames."""
        if not image_sources:
            return {"ready": False, "error": "No valid camera frames supplied"}
        per_frame = [self.predict(src, use_roi_crop=use_roi_crop, return_probs=True) for src in image_sources]
        valid = [p for p in per_frame if p.get("ready") and p.get("_probs")]
        if not valid:
            return per_frame[0] if per_frame else {"ready": False, "error": "Aggregation failed"}
        sp_mean = torch.stack([p["_probs"]["sp"] for p in valid]).mean(dim=0)
        dis_mean = torch.stack([p["_probs"]["dis"] for p in valid]).mean(dim=0)
        h_mean = torch.stack([p["_probs"]["h"] for p in valid]).mean(dim=0)
        cos_mean = float(sum(p["_probs"]["cos"] for p in valid) / len(valid))
        agg = self._decode_probs(sp_mean, dis_mean, h_mean, cos_mean, valid[0].get("preprocessing", {}), raw_vecs=False)
        agg["frames_aggregated"] = len(valid)
        agg["frame_species"] = [p.get("raw_species") for p in valid]
        agg["frame_diseases"] = [p.get("disease") for p in valid]
        return agg


_ALT_SINGLETON: AltBackbonePredictor | None = None


def get_alt_backbone_predictor(arch: str = None) -> AltBackbonePredictor:
    global _ALT_SINGLETON
    if _ALT_SINGLETON is None or (arch and _ALT_SINGLETON.arch != arch):
        _ALT_SINGLETON = AltBackbonePredictor(arch=arch)
    return _ALT_SINGLETON
