"""
prepare_phaseN_expansion.py - Phase N dataset validation and v1.3 incremental split builder

Adds verified CC BY 4.0 / CC BY-NC 3.0 leaf datasets to the audited v1.2 split:
  - MangoLeafBD pest classes (Gall Midge, Cutting Weevil) from local MangoLeafBD raw data
  - Neem (Mendeley 10.17632/sjtxmcv5d4.3, CC BY 4.0)
  - Guava (Mendeley 10.17632/n4td4ct2z4.2, CC BY 4.0)
  - Banana (Mendeley 10.17632/wfzpdmc5vx.1, CC BY 4.0)
  - Optional Papaya (10.17632/3kwgxg4stb.1) / Coconut (10.17632/gh56wbsnj5.1)
Preserves all v1.2 split assignments and all v1.2 class indices 0..97.
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import random
import shutil
import tempfile
import zipfile

import cv2
import numpy as np
from PIL import Image, ImageOps

from prepare_mango_incremental import compute_dhash, hamming

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DIR = os.path.join(BASE_DIR, "raw_datasets")
BASE_MANIFEST = os.path.join(BASE_DIR, "reports", "incremental_mango_splits.jsonl")
BASE_MAPPING = os.path.join(BASE_DIR, "leafvision_class_mapping.json")
BASE_ZIP = os.path.join(BASE_DIR, "florascan_mango_incremental_dataset.zip")
OUT_MANIFEST = os.path.join(BASE_DIR, "reports", "incremental_v13_splits.jsonl")
OUT_MAPPING = os.path.join(BASE_DIR, "leafvision_class_mapping_v13.json")
OUT_ZIP = os.path.join(BASE_DIR, "florascan_v13_incremental_dataset.zip")
OUT_REPORT = os.path.join(BASE_DIR, "reports", "phaseN_dataset_validation.json")

PEST_CLASSES = {"Mango | Gall Midge", "Mango | Cutting Weevil"}
BASE_SCIENTIFIC = {}

DATASET_META = {
    "MangoLeafBD_pests": {
        "doi": "10.17632/hxsnvwty3r.1",
        "url": "https://data.mendeley.com/datasets/hxsnvwty3r/1",
        "license": "CC-BY-NC-3.0 (MangoLeafBD)",
        "license_ok": True,
    },
    "Neem": {
        "doi": "10.17632/sjtxmcv5d4.3",
        "url": "https://data.mendeley.com/datasets/sjtxmcv5d4/3",
        "license": "CC-BY-4.0",
        "license_ok": True,
    },
    "Guava": {
        "doi": "10.17632/n4td4ct2z4.2",
        "url": "https://data.mendeley.com/datasets/n4td4ct2z4/2",
        "license": "CC-BY-4.0",
        "license_ok": True,
    },
    "Banana": {
        "doi": "10.17632/wfzpdmc5vx.1",
        "url": "https://data.mendeley.com/datasets/wfzpdmc5vx/1",
        "license": "CC-BY-4.0",
        "license_ok": True,
    },
    "Papaya": {
        "doi": "10.17632/3kwgxg4stb.1",
        "url": "https://data.mendeley.com/datasets/3kwgxg4stb/1",
        "license": "CC-BY-4.0",
        "license_ok": True,
    },
    "Coconut": {
        "doi": "10.17632/gh56wbsnj5.1",
        "url": "https://data.mendeley.com/datasets/gh56wbsnj5/1",
        "license": "CC-BY-4.0",
        "license_ok": True,
    },
}

NEW_SPECIES = {
    "Guava": "Psidium guajava",
    "Papaya": "Carica papaya",
    "Coconut": "Cocos nucifera",
}

# (species, canonical disease, health_status, condition_type)
CLASS_MAP = {
    # Neem
    "Neem|alternaria": ("Neem", "Alternaria Leaf Spot", "diseased", "disease"),
    "Neem|dieback": ("Neem", "Dieback", "diseased", "disease"),
    "Neem|leaf_blight": ("Neem", "Leaf Blight", "diseased", "disease"),
    "Neem|leaf_miners": ("Neem", "Leaf Miners", "diseased", "pest"),
    "Neem|leaf_miners_powdery_mildew": ("Neem", "Leaf Miners and Powdery Mildew", "diseased", "disease"),
    "Neem|powdery_mildew": ("Neem", "Powdery Mildew", "diseased", "disease"),
    "Neem|healthy": ("Neem", "Healthy", "healthy", "healthy"),
    # Guava
    "Guava|cercospora": ("Guava", "Cercospora Leaf Spot", "diseased", "disease"),
    "Guava|normal": ("Guava", "Healthy", "healthy", "healthy"),
    "Guava|pest": ("Guava", "Pest Damage", "diseased", "pest"),
    "Guava|rust_pest": ("Guava", "Rust and Pest Damage", "diseased", "disease"),
    "Guava|rust-pest": ("Guava", "Rust and Pest Damage", "diseased", "disease"),
    # Banana
    "Banana|cordana": ("Banana", "Cordana Leaf Spot", "diseased", "disease"),
    "Banana|fresh": ("Banana", "Healthy", "healthy", "healthy"),
    "Banana|pestalotiopsis": ("Banana", "Pestalotiopsis", "diseased", "disease"),
    "Banana|sigatoka": ("Banana", "Sigatoka Leaf Spot", "diseased", "disease"),
    # Mango pests
    "Mango|gall_midge": ("Mango", "Gall Midge", "diseased", "pest"),
    "Mango|cutting_weevil": ("Mango", "Cutting Weevil", "diseased", "pest"),
    # Papaya
    "Papaya|anthracnose": ("Papaya", "Anthracnose", "diseased", "disease"),
    "Papaya|bacterial_spot": ("Papaya", "Bacterial Spot", "diseased", "disease"),
    "Papaya|bacterialspot": ("Papaya", "Bacterial Spot", "diseased", "disease"),
    "Papaya|curl": ("Papaya", "Leaf Curl", "diseased", "disease"),
    "Papaya|curl_leaf": ("Papaya", "Leaf Curl", "diseased", "disease"),
    "Papaya|curl_leaf_disease": ("Papaya", "Leaf Curl", "diseased", "disease"),
    "Papaya|fungal_leaf_spot": ("Papaya", "Fungal Leaf Spot", "diseased", "disease"),
    "Papaya|mealybug": ("Papaya", "Mealybug", "diseased", "pest"),
    "Papaya|mite_disease": ("Papaya", "Mite Disease", "diseased", "pest"),
    "Papaya|mosaic": ("Papaya", "Mosaic", "diseased", "disease"),
    "Papaya|ringspot": ("Papaya", "Ringspot", "diseased", "disease"),
    "Papaya|white_spot": ("Papaya", "White Spot", "diseased", "disease"),
    "Papaya|healthy": ("Papaya", "Healthy", "healthy", "healthy"),
    "Papaya|normal": ("Papaya", "Healthy", "healthy", "healthy"),
    # Coconut
    "Coconut|bud_root_dropping": ("Coconut", "Bud Root Dropping", "diseased", "disease"),
    "Coconut|bud_rot": ("Coconut", "Bud Rot", "diseased", "disease"),
    "Coconut|gray_leaf_spot": ("Coconut", "Gray Leaf Spot", "diseased", "disease"),
    "Coconut|grey_leaf_spot": ("Coconut", "Gray Leaf Spot", "diseased", "disease"),
    "Coconut|leaf_rot": ("Coconut", "Leaf Rot", "diseased", "disease"),
    "Coconut|stem_bleeding": ("Coconut", "Stem Bleeding", "diseased", "disease"),
    "Coconut|healthy": ("Coconut", "Healthy", "healthy", "healthy"),
}


def norm_key(text: str) -> str:
    return "_".join(str(text).strip().lower().replace("-", " ").split())


def resolve_class(dataset: str, folder_or_name: str):
    base = os.path.splitext(os.path.basename(folder_or_name))[0]
    candidates = []
    if dataset == "Banana":
        # Banana files are named cordana1.jpg, fresh1.jpg, etc.
        import re
        candidates.append(re.sub(r"\d+$", "", base))
    candidates.append(base)
    for cand in candidates:
        k = f"{dataset}|{norm_key(cand)}"
        if k in CLASS_MAP:
            return CLASS_MAP[k]
    # fallback prefix matching for nested labels
    low = base.lower()
    for k, v in CLASS_MAP.items():
        ds, cls = k.split("|", 1)
        if ds == dataset and low.startswith(cls.replace("_", " ")) or (ds == dataset and low.startswith(cls)):
            return v
    return None


def iter_images_from_dir(dataset: str, root: str, tmp_ctx: list):
    """Yields (path, original_label, folder) for image files under root."""
    if not os.path.isdir(root):
        return
    for cur, _, files in os.walk(root):
        for fn in sorted(files):
            if fn.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".bmp")):
                yield os.path.join(cur, fn), os.path.basename(cur) or dataset


def iter_images_from_zip(dataset: str, zip_path: str, tmp_ctx: list):
    if not os.path.isfile(zip_path):
        return
    td = tempfile.TemporaryDirectory(prefix=f"florascan_{dataset}_")
    tmp_ctx.append(td)
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir() or "__MACOSX" in info.filename or os.path.basename(info.filename).startswith("._"):
                continue
            if info.filename.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".bmp")):
                zf.extract(info, td.name)
                yield os.path.join(td.name, info.filename), os.path.basename(os.path.dirname(info.filename)) or dataset


def collect_new_items(existing_shas: set, report: dict):
    tmp_ctx = []
    items_by_key = collections.defaultdict(list)
    seen_shas = set(existing_shas)
    try:
        # 1) Mango pests
        mango_raw = os.path.join(RAW_DIR, "MangoLeafBD", "MangoLeafBD Dataset")
        for folder, cls_key in (("Gall Midge", "Mango|gall_midge"), ("Cutting Weevil", "Mango|cutting_weevil")):
            cls = CLASS_MAP[cls_key]
            ds = "MangoLeafBD_pests"
            meta = DATASET_META[ds]
            stat = report["datasets"].setdefault(ds, {"raw_images": 0, "valid": 0, "invalid": 0, "duplicate_sha": 0, "too_small": 0, "classes": {}})
            fpath = os.path.join(mango_raw, folder)
            for p in sorted(os.listdir(fpath)) if os.path.isdir(fpath) else []:
                full = os.path.join(fpath, p)
                if not p.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                    continue
                stat["raw_images"] += 1
                add_item(p, full, ds, meta, cls, items_by_key, seen_shas, stat)
        # 2) Neem
        neem_dir = os.path.join(RAW_DIR, "phaseN_Neem")
        for zp in sorted(os.listdir(neem_dir)) if os.path.isdir(neem_dir) else []:
            if not zp.lower().endswith(".zip"):
                continue
            ds = "Neem"
            meta = DATASET_META[ds]
            stat = report["datasets"].setdefault(ds, {"raw_images": 0, "valid": 0, "invalid": 0, "duplicate_sha": 0, "too_small": 0, "classes": {}})
            for full, label in iter_images_from_zip(ds, os.path.join(neem_dir, zp), tmp_ctx):
                cls = resolve_class(ds, label)
                if cls is None:
                    cls = resolve_class(ds, os.path.basename(full))
                stat["raw_images"] += 1
                if cls is None:
                    stat.setdefault("unmapped", collections.Counter())[label] += 1
                    continue
                add_item(label, full, ds, meta, cls, items_by_key, seen_shas, stat)
        # 3) Guava
        guava_dir = os.path.join(RAW_DIR, "phaseN_Guava")
        for zp in sorted(os.listdir(guava_dir)) if os.path.isdir(guava_dir) else []:
            if not zp.lower().endswith(".zip"):
                continue
            ds = "Guava"
            meta = DATASET_META[ds]
            stat = report["datasets"].setdefault(ds, {"raw_images": 0, "valid": 0, "invalid": 0, "duplicate_sha": 0, "too_small": 0, "classes": {}})
            for full, label in iter_images_from_zip(ds, os.path.join(guava_dir, zp), tmp_ctx):
                cls = resolve_class(ds, label)
                stat["raw_images"] += 1
                if cls is None:
                    stat.setdefault("unmapped", collections.Counter())[label] += 1
                    continue
                add_item(label, full, ds, meta, cls, items_by_key, seen_shas, stat)
        # 4) Banana flat files
        banana_dir = os.path.join(RAW_DIR, "phaseN_Banana")
        if os.path.isdir(banana_dir):
            ds = "Banana"
            meta = DATASET_META[ds]
            stat = report["datasets"].setdefault(ds, {"raw_images": 0, "valid": 0, "invalid": 0, "duplicate_sha": 0, "too_small": 0, "classes": {}})
            for fn in sorted(os.listdir(banana_dir)):
                full = os.path.join(banana_dir, fn)
                if not os.path.isfile(full) or not fn.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                    continue
                stat["raw_images"] += 1
                cls = resolve_class(ds, fn)
                if cls is None:
                    stat.setdefault("unmapped", collections.Counter())[fn] += 1
                    continue
                add_item(fn, full, ds, meta, cls, items_by_key, seen_shas, stat)
        # 5) Optional Papaya / Coconut zip extraction
        for ds in ("Papaya", "Coconut"):
            ddir = os.path.join(RAW_DIR, f"phaseN_{ds}")
            if not os.path.isdir(ddir):
                continue
            meta = DATASET_META[ds]
            stat = report["datasets"].setdefault(ds, {"raw_images": 0, "valid": 0, "invalid": 0, "duplicate_sha": 0, "too_small": 0, "classes": {}})
            for zp in sorted(os.listdir(ddir)):
                if not zp.lower().endswith(".zip"):
                    continue
                for full, label in iter_images_from_zip(ds, os.path.join(ddir, zp), tmp_ctx):
                    stat["raw_images"] += 1
                    cls = resolve_class(ds, label) or resolve_class(ds, os.path.basename(full))
                    if cls is None:
                        stat.setdefault("unmapped", collections.Counter())[label] += 1
                        continue
                    add_item(label, full, ds, meta, cls, items_by_key, seen_shas, stat)
    finally:
        for td in tmp_ctx:
            td.cleanup()
    return items_by_key


def add_item(label, full, ds, meta, cls, items_by_key, seen_shas, stat):
    sp, disease, health, cond = cls
    sci_name = NEW_SPECIES.get(sp) or BASE_SCIENTIFIC.get(sp) or "Unconfirmed"
    try:
        with open(full, "rb") as bf:
            sha = hashlib.sha256(bf.read()).hexdigest()
        if sha in seen_shas:
            stat["duplicate_sha"] += 1
            return
        with Image.open(full) as im:
            rgb = np.asarray(ImageOps.exif_transpose(im).convert("RGB"))
        h, w = rgb.shape[:2]
        if min(h, w) < 96:
            stat["too_small"] += 1
            return
        seen_shas.add(sha)
        dh = compute_dhash(rgb)
        staged_dir = os.path.join(RAW_DIR, "_phaseN_staged")
        os.makedirs(staged_dir, exist_ok=True)
        ext = os.path.splitext(full)[1].lower() or ".jpg"
        staged_path = os.path.join(staged_dir, f"{sha}{ext}")
        if not os.path.isfile(staged_path):
            shutil.copy2(full, staged_path)
        stat["valid"] += 1
        stat["classes"][f"{sp} | {disease}"] = stat["classes"].get(f"{sp} | {disease}", 0) + 1
        items_by_key[(sp, disease, health, cond)].append({
            "ok": True,
            "source_path": os.path.abspath(staged_path),
            "sha256": sha,
            "dhash": f"{dh:016x}",
            "_dhash_int": dh,
            "width": int(w),
            "height": int(h),
            "bytes": os.path.getsize(full),
            "source_dataset": ds,
            "license": meta["license"],
            "source_url": meta["url"],
            "original_label": str(label),
            "species": sp,
            "scientific_name": sci_name,
            "disease": disease,
            "health_status": health,
            "condition_type": cond,
            "has_disease_label": True,
        })
    except Exception:
        stat["invalid"] += 1


def cluster_items(items, max_hamming=6):
    clusters = []
    for it in items:
        placed = False
        for rep, grp in clusters:
            if hamming(it["_dhash_int"], rep) <= max_hamming:
                grp.append(it)
                placed = True
                break
        if not placed:
            clusters.append((it["_dhash_int"], [it]))
    return [g for _, g in clusters]


def build():
    os.makedirs(os.path.dirname(OUT_MANIFEST), exist_ok=True)
    with open(BASE_MAPPING, "r", encoding="utf-8") as f:
        base_map = json.load(f)
    global BASE_SCIENTIFIC
    BASE_SCIENTIFIC = dict(base_map.get("scientific_names", {}))
    with open(BASE_MANIFEST, "r", encoding="utf-8") as f:
        base_rows = [json.loads(l) for l in f if l.strip()]

    report = {
        "base_manifest_rows": len(base_rows),
        "base_mapping_version": base_map.get("schema_version"),
        "datasets": {},
        "excluded": {
            "Pomegranate": "Fruit-only dataset (10.17632/b6s2rkpmvh.1); excluded from leaf training.",
            "Onion": "Not downloaded in this run; requires bulb-only filtering before foliar ingestion.",
            "Hibiscus": "Large multi-crop archive (3.4 GB) not downloaded in this run; subset verification still pending.",
            "Okra": "No verified Mendeley DOI confirmed.",
        },
    }
    existing_shas = {r.get("sha256") for r in base_rows if r.get("sha256")}
    items_by_key = collect_new_items(existing_shas, report)

    rng = random.Random(42)
    new_rows = []
    class_splits = {}
    for key in sorted(items_by_key):
        sp, disease, health, cond = key
        items = items_by_key[key]
        clusters = cluster_items(items)
        rng.shuffle(clusters)
        total = sum(len(c) for c in clusters)
        targets = {"train": total * 0.70, "validation": total * 0.15, "test": total * 0.15}
        counts = collections.Counter()
        for grp in sorted(clusters, key=len, reverse=True):
            split = max(("train", "validation", "test"), key=lambda s: (targets[s] - counts[s]) / max(1.0, targets[s]))
            for row in grp:
                clean = {k: v for k, v in row.items() if k not in ("_dhash_int", "source_path")}
                clean["split"] = split
                clean["path"] = row["source_path"]
                clean["rel_path"] = f"expansion/{row['source_dataset']}/{split}/{row['sha256'][:16]}_{os.path.basename(row['source_path'])}"
                clean["_src_path"] = row["source_path"]
                new_rows.append(clean)
                counts[split] += 1
        class_splits[f"{sp} | {disease}"] = dict(counts)

    all_rows = base_rows + new_rows
    with open(OUT_MANIFEST, "w", encoding="utf-8") as f:
        for r in all_rows:
            out_r = {k: v for k, v in r.items() if k != "_src_path"}
            f.write(json.dumps(out_r, ensure_ascii=False) + "\n")

    # Extend mapping preserving 0..97 indices
    out_map = dict(base_map)
    species_names = list(base_map["species_names"])
    scientific_names = dict(base_map.get("scientific_names", {}))
    for sp in sorted({k[0] for k in items_by_key}):
        if sp not in species_names:
            species_names.append(sp)
            scientific_names[sp] = NEW_SPECIES.get(sp, "Unconfirmed")
    disease_names = list(base_map["disease_names"])
    pest_classes = set(base_map.get("pest_classes", []))
    for key in sorted(items_by_key):
        sp, disease, health, cond = key
        full = f"{sp} | {disease}"
        if full not in disease_names:
            disease_names.append(full)
        if cond == "pest":
            pest_classes.add(full)
    # Ensure Neem/Guava etc healthy classes exist if data absent? only add if data present
    out_map.update({
        "schema_version": "1.3.0",
        "base_disease_count": len(base_map["disease_names"]),
        "species_names": species_names,
        "species_to_idx": {s: i for i, s in enumerate(species_names)},
        "num_species": len(species_names),
        "disease_names": disease_names,
        "disease_to_idx": {d: i for i, d in enumerate(disease_names)},
        "num_diseases": len(disease_names),
        "health_labels": base_map.get("health_labels", ["background", "diseased", "healthy"]),
        "health_to_idx": {h: i for i, h in enumerate(base_map.get("health_labels", ["background", "diseased", "healthy"]))},
        "num_health_states": len(base_map.get("health_labels", ["background", "diseased", "healthy"])),
        "scientific_names": scientific_names,
        "pest_classes": sorted(pest_classes),
        "condition_labels": ["Healthy leaf", "Plant disease", "Pest damage", "Unknown condition"],
        "pest_to_species": {p: p.split(" | ", 1)[0] for p in sorted(pest_classes)},
    })
    with open(OUT_MAPPING, "w", encoding="utf-8") as f:
        json.dump(out_map, f, indent=2)

    # Package v1.3 zip reusing v1.2 image payload + new expansion images
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_STORED) as zf:
        if os.path.isfile(BASE_ZIP):
            with zipfile.ZipFile(BASE_ZIP, "r") as bzf:
                for info in bzf.infolist():
                    if info.filename.startswith(("images/", "mango_incremental/")) or info.filename == "phase6_shared_test_ids.json":
                        zf.writestr(info, bzf.read(info.filename))
        for r in new_rows:
            zf.write(r["_src_path"], arcname=r["rel_path"])
        zf.write(OUT_MAPPING, arcname="leafvision_class_mapping_v13.json")
        lines = []
        for r in all_rows:
            lines.append(json.dumps({k: v for k, v in r.items() if k != "_src_path"}, ensure_ascii=False))
        zf.writestr("incremental_v13_splits.jsonl", "\n".join(lines) + "\n")

    report.update({
        "new_rows": len(new_rows),
        "total_rows": len(all_rows),
        "new_species": [s for s in species_names if s not in base_map["species_names"]],
        "new_classes": [d for d in disease_names if d not in base_map["disease_names"]],
        "pest_classes": sorted(pest_classes),
        "class_splits": class_splits,
        "v13_mapping": OUT_MAPPING,
        "v13_manifest": OUT_MANIFEST,
        "v13_zip": OUT_ZIP,
        "v13_zip_mb": round(os.path.getsize(OUT_ZIP) / 1e6, 1),
    })
    with open(OUT_REPORT, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(json.dumps({k: report[k] for k in ("base_manifest_rows", "new_rows", "total_rows", "new_species", "new_classes", "pest_classes", "v13_zip_mb")}, indent=2))
    return report


if __name__ == "__main__":
    build()
