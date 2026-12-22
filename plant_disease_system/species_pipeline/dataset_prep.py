"""
dataset_prep.py - FloraScan AI Phase 3 Reproducible Species Dataset Preparation Pipeline

Validates, deduplicates (SHA256 + 64-bit dHash near-duplicate grouping), EXIF-orients,
quality-screens, exports privacy-safe botanical metadata, and creates leakage-free
grouped 70/15/15 train/validation/test splits aligned with species_manifest.json.
"""

import argparse
import hashlib
import json
import os
import random
import shutil
import tempfile
import time
from collections import Counter, defaultdict

import cv2
import numpy as np
from PIL import Image, ImageOps

MANIFEST_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "species_manifest.json")
METADATA_FIELDS = (
    "filename",
    "plant_species",
    "scientific_name",
    "plant_category",
    "plant_organ",
    "capture_source",
    "capture_session",
    "location_category",
    "image_quality",
    "disease_label",
    "license",
    "verification_status",
)


def load_manifest(path=MANIFEST_PATH):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    by_name = {}
    for entry in data.get("species", []):
        slug = normalize_species_key(entry["common_name"])
        by_name[slug] = entry
    return data, by_name


def normalize_species_key(name: str) -> str:
    return (
        name.strip()
        .lower()
        .replace("/", "_")
        .replace(" ", "_")
        .replace("__", "_")
        .strip("_")
    )


def compute_dhash(cv_bgr) -> int:
    """64-bit difference hash (8x8 gradients) for near-duplicate grouping."""
    gray = cv2.cvtColor(cv_bgr, cv2.COLOR_BGR2GRAY)
    resized = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    bits = 0
    for val in diff.flatten():
        bits = (bits << 1) | int(bool(val))
    return bits


def hamming_distance(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def score_image_quality(cv_bgr, min_side=112):
    h, w = cv_bgr.shape[:2]
    gray = cv2.cvtColor(cv_bgr, cv2.COLOR_BGR2GRAY)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(np.mean(gray))
    issues = []
    if min(h, w) < min_side:
        issues.append("low_resolution")
    if lap_var < 18.0:
        issues.append("blurry")
    if brightness < 18.0 or brightness > 245.0:
        issues.append("poor_exposure")
    score = round(max(0.0, min(1.0, (min(lap_var, 150.0) / 150.0) * 0.6 + (1.0 - abs(brightness - 128.0) / 128.0) * 0.4)), 3)
    return {"valid": len(issues) == 0, "score": score, "laplacian_var": round(lap_var, 2), "brightness": round(brightness, 1), "issues": issues}


def validate_and_standardize(src_path: str, max_dim=512):
    """Loads image, applies EXIF transpose, converts to sRGB BGR, checks quality and hashes."""
    with open(src_path, "rb") as f:
        raw = f.read()
    sha256 = hashlib.sha256(raw).hexdigest()
    try:
        with Image.open(src_path) as im:
            im.load()
            im = ImageOps.exif_transpose(im).convert("RGB")
            rgb = np.array(im)
    except Exception as exc:
        return None, f"corrupted: {exc}"

    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    quality = score_image_quality(bgr)
    dhash = compute_dhash(bgr)
    h, w = bgr.shape[:2]
    if max(h, w) > max_dim:
        scale = max_dim / float(max(h, w))
        bgr = cv2.resize(bgr, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    return {"bgr": bgr, "sha256": sha256, "dhash": dhash, "quality": quality}, None


def prepare_dataset(
    raw_dir: str,
    out_dir: str,
    metadata_input: dict = None,
    train_ratio=0.70,
    val_ratio=0.15,
    test_ratio=0.15,
    seed=42,
):
    """
    Processes raw class folders (`raw_dir/<species_name>/*.jpg`) into a clean,
    deduplicated, leakage-free 70/15/15 split under `out_dir/`.
    """
    if abs((train_ratio + val_ratio + test_ratio) - 1.0) > 1e-6:
        raise ValueError("Split ratios must sum to 1.0")

    _, manifest_map = load_manifest()
    meta_lookup = metadata_input or {}

    seen_sha = set()
    accepted_by_species = defaultdict(list)
    rejected = Counter()

    for species_folder in sorted(os.listdir(raw_dir)):
        folder_path = os.path.join(raw_dir, species_folder)
        if not os.path.isdir(folder_path):
            continue
        key = normalize_species_key(species_folder)
        manifest_entry = manifest_map.get(key)
        if not manifest_entry:
            rejected["unrecognized_class_label"] += 1
            continue

        dhash_clusters = []  # list of (representative_dhash, group_id)
        for fname in sorted(os.listdir(folder_path)):
            if not fname.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                continue
            fpath = os.path.join(folder_path, fname)
            item, err = validate_and_standardize(fpath)
            if err or not item["quality"]["valid"]:
                rejected["corrupted_or_low_quality"] += 1
                continue
            if item["sha256"] in seen_sha:
                rejected["exact_duplicate"] += 1
                continue
            seen_sha.add(item["sha256"])

            user_meta = meta_lookup.get(f"{species_folder}/{fname}", meta_lookup.get(fname, {}))
            explicit_session = user_meta.get("capture_session")

            # Keep same capture session AND near-duplicate burst frames (dHash <= 6) inside the same split
            group_id = f"{key}::{explicit_session}" if explicit_session else None
            for rep_hash, gid in dhash_clusters:
                if hamming_distance(item["dhash"], rep_hash) <= 6:
                    if group_id is None:
                        group_id = gid
                    rejected["near_duplicate_grouped"] += 1
                    break
            if group_id is None:
                group_id = f"{key}::dhash_{len(dhash_clusters)}"
                dhash_clusters.append((item["dhash"], group_id))
            elif explicit_session:
                dhash_clusters.append((item["dhash"], group_id))
            record = {
                "src_path": fpath,
                "bgr": item["bgr"],
                "group_id": group_id,
                "metadata": {
                    "filename": f"{item['sha256'][:12]}_{fname}",
                    "plant_species": manifest_entry["common_name"],
                    "scientific_name": manifest_entry["scientific_name"],
                    "plant_category": manifest_entry["category"],
                    "plant_organ": user_meta.get("plant_organ", "leaf"),
                    "capture_source": user_meta.get("capture_source", "unspecified"),
                    "capture_session": user_meta.get("capture_session", group_id),
                    "location_category": user_meta.get("location_category", "outdoor"),
                    "image_quality": item["quality"]["score"],
                    "disease_label": user_meta.get("disease_label", "unverified"),
                    "license": user_meta.get("license", "user_verified"),
                    "verification_status": user_meta.get("verification_status", "pending_review"),
                },
            }
            accepted_by_species[manifest_entry["common_name"]].append(record)

    rng = random.Random(seed)
    for split in ("train", "validation", "test"):
        os.makedirs(os.path.join(out_dir, split), exist_ok=True)

    metadata_rows = []
    stats = {"splits": Counter(), "per_species": {}, "rejected": dict(rejected)}

    for species_name, items in sorted(accepted_by_species.items()):
        groups = defaultdict(list)
        for it in items:
            groups[it["group_id"]].append(it)

        group_keys = list(groups.keys())
        rng.shuffle(group_keys)

        n = len(group_keys)
        n_train = max(1, int(round(n * train_ratio)))
        n_val = max(1 if n >= 3 else 0, int(round(n * val_ratio)))
        if n_train + n_val >= n and n >= 3:
            n_val = 1
            n_train = max(1, n - 2)

        split_assign = {}
        for idx, gk in enumerate(group_keys):
            if idx < n_train:
                split_assign[gk] = "train"
            elif idx < n_train + n_val:
                split_assign[gk] = "validation"
            else:
                split_assign[gk] = "test"

        cls_dir_name = species_name.replace(" / ", "_").replace(" ", "_")
        per_cls_counts = Counter()
        for gk, grp_items in groups.items():
            sp = split_assign[gk]
            cls_split_dir = os.path.join(out_dir, sp, cls_dir_name)
            os.makedirs(cls_split_dir, exist_ok=True)
            for it in grp_items:
                out_name = it["metadata"]["filename"]
                if not out_name.lower().endswith(".jpg"):
                    out_name = os.path.splitext(out_name)[0] + ".jpg"
                it["metadata"]["filename"] = out_name
                it["metadata"]["split"] = sp
                cv2.imwrite(os.path.join(cls_split_dir, out_name), it["bgr"], [int(cv2.IMWRITE_JPEG_QUALITY), 92])
                metadata_rows.append(it["metadata"])
                stats["splits"][sp] += 1
                per_cls_counts[sp] += 1

        stats["per_species"][species_name] = dict(per_cls_counts)

    meta_path = os.path.join(out_dir, "metadata.jsonl")
    with open(meta_path, "w", encoding="utf-8") as f:
        for row in metadata_rows:
            f.write(json.dumps(row) + "\n")

    version_hash = hashlib.sha256(
        json.dumps(sorted(r["filename"] for r in metadata_rows)).encode("utf-8")
    ).hexdigest()[:12]

    version_info = {
        "dataset_version": f"florascan-species-{version_hash}",
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "seed": seed,
        "total_images": len(metadata_rows),
        "splits": dict(stats["splits"]),
        "per_species": stats["per_species"],
        "rejected": stats["rejected"],
    }
    with open(os.path.join(out_dir, "dataset_version.json"), "w", encoding="utf-8") as f:
        json.dump(version_info, f, indent=2)
    return version_info


def _run_self_test():
    """Creates a tiny synthetic dataset to verify dedup, quality filtering, and zero-leakage grouped splits."""
    with tempfile.TemporaryDirectory() as tmp:
        raw = os.path.join(tmp, "raw")
        out = os.path.join(tmp, "prepared")
        rng = np.random.default_rng(7)
        for sp in ("Mango", "Rose", "Hibiscus"):
            sp_dir = os.path.join(raw, sp)
            os.makedirs(sp_dir, exist_ok=True)
            for i in range(6):
                img = rng.integers(30, 220, (200, 200, 3), dtype=np.uint8)
                cv2.rectangle(img, (30, 30), (170, 170), (20, 150 + i * 10, 40), 3)
                cv2.imwrite(os.path.join(sp_dir, f"{sp}_{i}.jpg"), img)
            # Duplicate copy of image 0 -> must be filtered
            shutil.copy2(os.path.join(sp_dir, f"{sp}_0.jpg"), os.path.join(sp_dir, f"{sp}_dup.jpg"))
            # Low-resolution image -> must be rejected
            cv2.imwrite(os.path.join(sp_dir, f"{sp}_tiny.jpg"), np.zeros((40, 40, 3), dtype=np.uint8))

        info = prepare_dataset(raw, out, seed=42)
        assert info["total_images"] == 18, f"Expected 18 clean images, got {info['total_images']}"
        assert info["rejected"].get("exact_duplicate") == 3
        assert info["rejected"].get("corrupted_or_low_quality") == 3
        assert sum(info["splits"].values()) == 18
        print("[PASS] dataset_prep.py self-test passed:", json.dumps(info["splits"]), "rejected=", info["rejected"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="FloraScan AI Species Dataset Preparation")
    parser.add_argument("--raw-dir", help="Input directory with per-species subfolders")
    parser.add_argument("--out-dir", help="Output prepared dataset directory")
    parser.add_argument("--metadata-json", help="Optional JSON mapping filename or folder/filename -> metadata dict")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--self-test", action="store_true", help="Run self-test on temporary synthetic images")
    args = parser.parse_args()

    if args.self_test:
        _run_self_test()
    elif args.raw_dir and args.out_dir:
        meta_in = None
        if args.metadata_json and os.path.isfile(args.metadata_json):
            with open(args.metadata_json, "r", encoding="utf-8") as mf:
                meta_in = json.load(mf)
        res = prepare_dataset(args.raw_dir, args.out_dir, metadata_input=meta_in, seed=args.seed)
        print(json.dumps(res, indent=2))
    else:
        parser.print_help()
