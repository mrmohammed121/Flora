"""
leafvision_preprocessing.py - Verified Image Preprocessing for Agricultural Backbones

Preserves EXIF orientation, enforces RGB ordering, supports bicubic Resize(256) +
CenterCrop(224), leaf-ROI padded crop (without discarding foliar symptoms), and
configurable normalization presets (BSD-3 ImageNet or Leaf-Domain stats).
"""

from __future__ import annotations

import io
import json
import os
from typing import Tuple

import cv2
import numpy as np
from PIL import Image, ImageOps
import torch

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "leafvision_config.json")

LEAF_DOMAIN_MEAN = (0.4371, 0.5177, 0.3476)
LEAF_DOMAIN_STD = (0.1789, 0.1545, 0.1923)
IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


def load_config(path: str = CONFIG_PATH) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def get_norm_stats(preset: str = "imagenet") -> Tuple[Tuple[float, ...], Tuple[float, ...]]:
    if preset == "leaf_domain":
        return LEAF_DOMAIN_MEAN, LEAF_DOMAIN_STD
    return IMAGENET_MEAN, IMAGENET_STD


class _EvalTransform:
    """Torchvision-free equivalent of Resize(short, bicubic) -> CenterCrop -> ToTensor -> Normalize."""

    def __init__(self, mean, std, resize_short: int = 256, crop_size: int = 224):
        self.mean = torch.tensor(mean, dtype=torch.float32).view(3, 1, 1)
        self.std = torch.tensor(std, dtype=torch.float32).view(3, 1, 1)
        self.resize_short = int(resize_short)
        self.crop_size = int(crop_size)

    def __call__(self, img: Image.Image) -> torch.Tensor:
        w, h = img.size
        short, long = (w, h) if w <= h else (h, w)
        new_short = self.resize_short
        new_long = int(new_short * long / short)
        new_w, new_h = (new_short, new_long) if w <= h else (new_long, new_short)
        if (new_w, new_h) != (w, h):
            img = img.resize((new_w, new_h), Image.Resampling.BICUBIC)
        cw, ch = img.size
        crop = self.crop_size
        if crop > cw or crop > ch:
            pad_l = (crop - cw) // 2 if crop > cw else 0
            pad_t = (crop - ch) // 2 if crop > ch else 0
            pad_r = (crop - cw + 1) // 2 if crop > cw else 0
            pad_b = (crop - ch + 1) // 2 if crop > ch else 0
            canvas = Image.new("RGB", (cw + pad_l + pad_r, ch + pad_t + pad_b), 0)
            canvas.paste(img, (pad_l, pad_t))
            img = canvas
            cw, ch = img.size
        left = int(round((cw - crop) / 2.0))
        top = int(round((ch - crop) / 2.0))
        img = img.crop((left, top, left + crop, top + crop))
        arr = np.asarray(img, dtype=np.float32) / 255.0
        tensor = torch.from_numpy(np.ascontiguousarray(arr.transpose(2, 0, 1)))
        return (tensor - self.mean) / self.std


def build_eval_transform(preset: str = "imagenet", resize_short: int = 256, crop_size: int = 224):
    """Standard deterministic Resize(256, bicubic) -> CenterCrop(224) evaluation pipeline."""
    mean, std = get_norm_stats(preset)
    return _EvalTransform(mean, std, resize_short=resize_short, crop_size=crop_size)


def build_train_transform(preset: str = "imagenet", crop_size: int = 224):
    """Symptom-preserving geometric/photometric augmentation for field leaf training."""
    from torchvision import transforms
    mean, std = get_norm_stats(preset)
    return transforms.Compose([
        transforms.RandomResizedCrop(crop_size, scale=(0.68, 1.0), interpolation=transforms.InterpolationMode.BICUBIC),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomVerticalFlip(p=0.2),
        transforms.RandomRotation(15),
        transforms.ColorJitter(brightness=0.12, contrast=0.12, saturation=0.10),
        transforms.ToTensor(),
        transforms.Normalize(mean=mean, std=std),
    ])


def crop_leaf_roi_preserve_symptoms(rgb_pil: Image.Image, pad_frac: float = 0.12) -> Tuple[Image.Image, dict]:
    """
    Uses FloraScan's leaf_detector to isolate the foreground leaf with generous padding
    so necrotic edges, marginal blight, and halos are never trimmed off.
    Falls back cleanly to the uncropped image if no confident bounding box exists.
    """
    rgb_np = np.asarray(rgb_pil)
    bgr = cv2.cvtColor(rgb_np, cv2.COLOR_RGB2BGR)
    h, w = bgr.shape[:2]
    try:
        from leaf_detector import detect_leaves
        det = detect_leaves(bgr, leaf_hint_is_plant=True)
        cand = det.get("selected_candidate")
        if det.get("leaf_detected") and cand and cand.get("bbox"):
            x1, y1, x2, y2 = [int(v) for v in cand["bbox"]]
            bw, bh = max(1, x2 - x1), max(1, y2 - y1)
            area_frac = (bw * bh) / float(max(1, w * h))
            # Only crop when leaf occupies <82% of the frame and is non-trivial in size
            if 0.08 <= area_frac < 0.82:
                px = int(round(bw * pad_frac))
                py = int(round(bh * pad_frac))
                cx1, cy1 = max(0, x1 - px), max(0, y1 - py)
                cx2, cy2 = min(w, x2 + px), min(h, y2 + py)
                return rgb_pil.crop((cx1, cy1, cx2, cy2)), {
                    "roi_cropped": True,
                    "bbox_xyxy": [cx1, cy1, cx2, cy2],
                    "raw_area_frac": round(area_frac, 4),
                }
    except Exception:
        pass
    return rgb_pil, {"roi_cropped": False, "raw_area_frac": 1.0}


def preprocess_image_for_backbone(
    image_source,
    preset: str = "imagenet",
    use_roi_crop: bool = False,
) -> Tuple[torch.Tensor, dict]:
    """
    Loads bytes / path / PIL.Image / BGR np.ndarray safely, normalizes orientation,
    applies optional symptom-preserving ROI crop, and returns (1x3x224x224 tensor, meta).
    """
    if isinstance(image_source, (bytes, bytearray)):
        if len(image_source) == 0:
            raise ValueError("Empty image bytes.")
        with Image.open(io.BytesIO(image_source)) as im:
            rgb = ImageOps.exif_transpose(im).convert("RGB")
    elif isinstance(image_source, str):
        with Image.open(image_source) as im:
            rgb = ImageOps.exif_transpose(im).convert("RGB")
    elif isinstance(image_source, Image.Image):
        rgb = ImageOps.exif_transpose(image_source).convert("RGB")
    elif isinstance(image_source, np.ndarray):
        if image_source.ndim != 3 or image_source.shape[2] != 3:
            raise ValueError(f"Expected HxWx3 BGR array, got {image_source.shape}")
        rgb = Image.fromarray(cv2.cvtColor(image_source, cv2.COLOR_BGR2RGB))
    else:
        raise TypeError(f"Unsupported image_source type: {type(image_source)}")

    orig_w, orig_h = rgb.size
    crop_meta = {"roi_cropped": False, "raw_area_frac": 1.0}
    if use_roi_crop:
        rgb, crop_meta = crop_leaf_roi_preserve_symptoms(rgb)

    tf = build_eval_transform(preset=preset)
    tensor = tf(rgb).unsqueeze(0)
    mean, std = get_norm_stats(preset)
    return tensor, {
        "orig_size": f"{orig_w}x{orig_h}",
        "preset": preset,
        "mean": list(mean),
        "std": list(std),
        "tensor_shape": list(tensor.shape),
        **crop_meta,
    }
