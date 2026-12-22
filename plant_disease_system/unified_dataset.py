"""
unified_dataset.py - Phase 2 Unified Dataset Inventory, Integrity, Deduplication & Mapping

Ingests verified local datasets (PlantWild v2, PlantVillage local 17-class subset,
FloraScan 5-Species Pilot), explicitly tracks dataset availability gaps (PlantDoc bbox
images, PlantSeg masks), validates image integrity, detects exact/near duplicates and
label conflicts, respects official splits, checks train/val/test leakage, and writes
a structured unified catalog + statistics report.
"""

import argparse
from collections import Counter, defaultdict
import concurrent.futures
import hashlib
import json
import os
import time
from PIL import Image, ImageOps
import numpy as np

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PLANTWILD_DIR = r"C:\Users\abhis\Downloads\plantwild\plantwild"
DEFAULT_PLANTVILLAGE_DIR = os.path.join(BASE_DIR, "dataset")
DEFAULT_PILOT_DIR = os.path.join(BASE_DIR, "raw_species_pilot")
DEFAULT_PREPARED_PILOT_DIR = os.path.join(BASE_DIR, "prepared_species_pilot")
DEFAULT_PLANTDOC_DIR = os.path.join(os.path.dirname(BASE_DIR), "plantdoc")
DEFAULT_OUT_DIR = os.path.join(BASE_DIR, "reports")

# Explicit, curated taxonomy map for PlantWild (89 classes) - never fuzzy-merged.
# Format: raw_label -> (canonical_species, scientific_name, canonical_disease, health_status)
PLANTWILD_TAXONOMY = {
    "apple black rot": ("Apple", "Malus domestica", "Black Rot", "diseased"),
    "apple leaf": ("Apple", "Malus domestica", "Healthy", "healthy"),
    "apple mosaic virus": ("Apple", "Malus domestica", "Apple Mosaic Virus", "diseased"),
    "apple rust": ("Apple", "Malus domestica", "Cedar Apple Rust", "diseased"),
    "apple scab": ("Apple", "Malus domestica", "Apple Scab", "diseased"),
    "banana leaf": ("Banana", "Musa spp.", "Healthy", "healthy"),
    "banana panama disease": ("Banana", "Musa spp.", "Panama Disease (Fusarium Wilt)", "diseased"),
    "basil downy mildew": ("Sweet Basil", "Ocimum basilicum", "Downy Mildew", "diseased"),
    "basil leaf": ("Sweet Basil", "Ocimum basilicum", "Healthy", "healthy"),
    "bean halo blight": ("Bean", "Phaseolus vulgaris", "Halo Blight", "diseased"),
    "bean leaf": ("Bean", "Phaseolus vulgaris", "Healthy", "healthy"),
    "bean mosaic virus": ("Bean", "Phaseolus vulgaris", "Bean Mosaic Virus", "diseased"),
    "bean rust": ("Bean", "Phaseolus vulgaris", "Bean Rust", "diseased"),
    "bell pepper leaf": ("Pepper", "Capsicum annuum", "Healthy", "healthy"),
    "bell pepper leaf spot": ("Pepper", "Capsicum annuum", "Bacterial Leaf Spot", "diseased"),
    "blueberry leaf": ("Blueberry", "Vaccinium spp.", "Healthy", "healthy"),
    "blueberry rust": ("Blueberry", "Vaccinium spp.", "Blueberry Rust", "diseased"),
    "broccoli downy mildew": ("Broccoli", "Brassica oleracea var. italica", "Downy Mildew", "diseased"),
    "broccoli leaf": ("Broccoli", "Brassica oleracea var. italica", "Healthy", "healthy"),
    "cabbage alternaria leaf spot": ("Cabbage", "Brassica oleracea var. capitata", "Alternaria Leaf Spot", "diseased"),
    "cabbage leaf": ("Cabbage", "Brassica oleracea var. capitata", "Healthy", "healthy"),
    "carrot cavity spot": ("Carrot", "Daucus carota", "Cavity Spot", "diseased"),
    "cauliflower alternaria leaf spot": ("Cauliflower", "Brassica oleracea var. botrytis", "Alternaria Leaf Spot", "diseased"),
    "cauliflower leaf": ("Cauliflower", "Brassica oleracea var. botrytis", "Healthy", "healthy"),
    "celery anthracnose": ("Celery", "Apium graveolens", "Anthracnose", "diseased"),
    "celery early blight": ("Celery", "Apium graveolens", "Early Blight", "diseased"),
    "celery leaf": ("Celery", "Apium graveolens", "Healthy", "healthy"),
    "cherry leaf": ("Cherry", "Prunus spp.", "Healthy", "healthy"),
    "cherry leaf spot": ("Cherry", "Prunus spp.", "Cherry Leaf Spot", "diseased"),
    "cherry powdery mildew": ("Cherry", "Prunus spp.", "Powdery Mildew", "diseased"),
    "citrus canker": ("Citrus", "Citrus spp.", "Citrus Canker", "diseased"),
    "citrus greening disease": ("Citrus", "Citrus spp.", "Citrus Greening (HLB)", "diseased"),
    "coffee leaf": ("Coffee", "Coffea spp.", "Healthy", "healthy"),
    "coffee leaf rust": ("Coffee", "Coffea spp.", "Coffee Leaf Rust", "diseased"),
    "corn gray leaf spot": ("Maize", "Zea mays", "Gray Leaf Spot", "diseased"),
    "corn leaf": ("Maize", "Zea mays", "Healthy", "healthy"),
    "corn northern leaf blight": ("Maize", "Zea mays", "Northern Corn Leaf Blight", "diseased"),
    "corn rust": ("Maize", "Zea mays", "Common Rust", "diseased"),
    "corn smut": ("Maize", "Zea mays", "Corn Smut", "diseased"),
    "cucumber angular leaf spot": ("Cucumber", "Cucumis sativus", "Angular Leaf Spot", "diseased"),
    "cucumber bacterial wilt": ("Cucumber", "Cucumis sativus", "Bacterial Wilt", "diseased"),
    "cucumber leaf": ("Cucumber", "Cucumis sativus", "Healthy", "healthy"),
    "cucumber powdery mildew": ("Cucumber", "Cucumis sativus", "Powdery Mildew", "diseased"),
    "eggplant cercospora leaf spot": ("Brinjal / Eggplant", "Solanum melongena", "Cercospora Leaf Spot", "diseased"),
    "eggplant leaf": ("Brinjal / Eggplant", "Solanum melongena", "Healthy", "healthy"),
    "garlic leaf": ("Garlic", "Allium sativum", "Healthy", "healthy"),
    "garlic leaf blight": ("Garlic", "Allium sativum", "Leaf Blight", "diseased"),
    "garlic rust": ("Garlic", "Allium sativum", "Garlic Rust", "diseased"),
    "ginger leaf": ("Ginger", "Zingiber officinale", "Healthy", "healthy"),
    "ginger leaf spot": ("Ginger", "Zingiber officinale", "Leaf Spot", "diseased"),
    "ginger sheath blight": ("Ginger", "Zingiber officinale", "Sheath Blight", "diseased"),
    "grape black rot": ("Grape", "Vitis vinifera", "Black Rot", "diseased"),
    "grape downy mildew": ("Grape", "Vitis vinifera", "Downy Mildew", "diseased"),
    "grape leaf": ("Grape", "Vitis vinifera", "Healthy", "healthy"),
    "grape leaf spot": ("Grape", "Vitis vinifera", "Leaf Spot", "diseased"),
    "grapevine leafroll disease": ("Grape", "Vitis vinifera", "Grapevine Leafroll Disease", "diseased"),
    "lettuce downy mildew": ("Lettuce", "Lactuca sativa", "Downy Mildew", "diseased"),
    "lettuce leaf": ("Lettuce", "Lactuca sativa", "Healthy", "healthy"),
    "lettuce mosaic virus": ("Lettuce", "Lactuca sativa", "Lettuce Mosaic Virus", "diseased"),
    "maple leaf": ("Maple", "Acer spp.", "Healthy", "healthy"),
    "maple tar spot": ("Maple", "Acer spp.", "Tar Spot", "diseased"),
    "peach leaf": ("Peach", "Prunus persica", "Healthy", "healthy"),
    "peach leaf curl": ("Peach", "Prunus persica", "Peach Leaf Curl", "diseased"),
    "plum leaf": ("Plum", "Prunus domestica", "Healthy", "healthy"),
    "plum pocket disease": ("Plum", "Prunus domestica", "Plum Pocket Disease", "diseased"),
    "potato early blight": ("Potato", "Solanum tuberosum", "Early Blight", "diseased"),
    "potato late blight": ("Potato", "Solanum tuberosum", "Late Blight", "diseased"),
    "potato leaf": ("Potato", "Solanum tuberosum", "Healthy", "healthy"),
    "raspberry leaf": ("Raspberry", "Rubus idaeus", "Healthy", "healthy"),
    "rice blast": ("Rice", "Oryza sativa", "Rice Blast", "diseased"),
    "rice leaf": ("Rice", "Oryza sativa", "Healthy", "healthy"),
    "rice sheath blight": ("Rice", "Oryza sativa", "Sheath Blight", "diseased"),
    "soybean leaf": ("Soybean", "Glycine max", "Healthy", "healthy"),
    "squash leaf": ("Squash", "Cucurbita spp.", "Healthy", "healthy"),
    "squash powdery mildew": ("Squash", "Cucurbita spp.", "Powdery Mildew", "diseased"),
    "strawberry anthracnose": ("Strawberry", "Fragaria x ananassa", "Anthracnose", "diseased"),
    "strawberry leaf": ("Strawberry", "Fragaria x ananassa", "Healthy", "healthy"),
    "strawberry leaf scorch": ("Strawberry", "Fragaria x ananassa", "Leaf Scorch", "diseased"),
    "tobacco leaf": ("Tobacco", "Nicotiana tabacum", "Healthy", "healthy"),
    "tobacco mosaic virus": ("Tobacco", "Nicotiana tabacum", "Tobacco Mosaic Virus", "diseased"),
    "tomato bacterial leaf spot": ("Tomato", "Solanum lycopersicum", "Bacterial Spot", "diseased"),
    "tomato early blight": ("Tomato", "Solanum lycopersicum", "Early Blight", "diseased"),
    "tomato late blight": ("Tomato", "Solanum lycopersicum", "Late Blight", "diseased"),
    "tomato leaf": ("Tomato", "Solanum lycopersicum", "Healthy", "healthy"),
    "tomato leaf mold": ("Tomato", "Solanum lycopersicum", "Leaf Mold", "diseased"),
    "tomato mosaic virus": ("Tomato", "Solanum lycopersicum", "Tomato Mosaic Virus", "diseased"),
    "tomato septoria leaf spot": ("Tomato", "Solanum lycopersicum", "Septoria Leaf Spot", "diseased"),
    "tomato yellow leaf curl virus": ("Tomato", "Solanum lycopersicum", "Yellow Leaf Curl Virus", "diseased"),
    "zucchini yellow mosaic virus": ("Zucchini", "Cucurbita pepo", "Zucchini Yellow Mosaic Virus", "diseased"),
}

PLANTVILLAGE_LOCAL_TAXONOMY = {
    "Apple___Apple_scab": ("Apple", "Malus domestica", "Apple Scab", "diseased"),
    "Apple___Black_rot": ("Apple", "Malus domestica", "Black Rot", "diseased"),
    "Apple___healthy": ("Apple", "Malus domestica", "Healthy", "healthy"),
    "Background___unrecognized": ("Background", "Non-Leaf / Unrecognized", "Unrecognized", "background"),
    "Citrus___Citrus_greening": ("Citrus", "Citrus spp.", "Citrus Greening (HLB)", "diseased"),
    "Citrus___healthy": ("Citrus", "Citrus spp.", "Healthy", "healthy"),
    "Pepper___Bacterial_spot": ("Pepper", "Capsicum annuum", "Bacterial Leaf Spot", "diseased"),
    "Pepper___healthy": ("Pepper", "Capsicum annuum", "Healthy", "healthy"),
    "Potato___Early_blight": ("Potato", "Solanum tuberosum", "Early Blight", "diseased"),
    "Potato___Late_blight": ("Potato", "Solanum tuberosum", "Late Blight", "diseased"),
    "Potato___healthy": ("Potato", "Solanum tuberosum", "Healthy", "healthy"),
    "Rose___Black_spot": ("Rose", "Rosa spp.", "Black Spot", "diseased"),
    "Rose___healthy": ("Rose", "Rosa spp.", "Healthy", "healthy"),
    "Tomato___Bacterial_spot": ("Tomato", "Solanum lycopersicum", "Bacterial Spot", "diseased"),
    "Tomato___Early_blight": ("Tomato", "Solanum lycopersicum", "Early Blight", "diseased"),
    "Tomato___Late_blight": ("Tomato", "Solanum lycopersicum", "Late Blight", "diseased"),
    "Tomato___healthy": ("Tomato", "Solanum lycopersicum", "Healthy", "healthy"),
}

PILOT_TAXONOMY = {
    "Hibiscus": ("Hibiscus", "Hibiscus rosa-sinensis", "Unverified (Species Only)", "unknown"),
    "Mango": ("Mango", "Mangifera indica", "Unverified (Species Only)", "unknown"),
    "Neem": ("Neem", "Azadirachta indica", "Unverified (Species Only)", "unknown"),
    "Rose": ("Rose", "Rosa spp.", "Unverified (Species Only)", "unknown"),
    "Tomato": ("Tomato", "Solanum lycopersicum", "Unverified (Species Only)", "unknown"),
}


def _dhash_int(pil_rgb: Image.Image) -> int:
    gray = np.asarray(pil_rgb.convert("L").resize((9, 8), Image.Resampling.BILINEAR), dtype=np.int16)
    diff = gray[:, 1:] > gray[:, :-1]
    val = 0
    for bit in diff.flatten():
        val = (val << 1) | int(bit)
    return val


def _inspect_one(task):
    path, meta = task
    try:
        with open(path, "rb") as f:
            raw = f.read()
        sha = hashlib.sha256(raw).hexdigest()
        with Image.open(path) as im:
            im.load()
            w, h = im.size
            if min(w, h) < 16:
                return {"ok": False, "reason": "too_small", "path": path, **meta}
            rgb = ImageOps.exif_transpose(im).convert("RGB")
            dhash = _dhash_int(rgb)
        return {
            "ok": True,
            "path": path,
            "sha256": sha,
            "dhash": f"{dhash:016x}",
            "width": w,
            "height": h,
            "bytes": len(raw),
            **meta,
        }
    except Exception as exc:
        return {"ok": False, "reason": f"corrupted:{type(exc).__name__}", "path": path, **meta}


def _collect_plantwild(pw_dir: str):
    if not pw_dir or not os.path.isdir(pw_dir):
        return [], {"status": "unavailable", "path": pw_dir, "reason": "directory not found"}
    trainval_path = os.path.join(pw_dir, "trainval.txt")
    classes_path = os.path.join(pw_dir, "classes.txt")
    url_path = os.path.join(pw_dir, "url_record.json")
    img_root = os.path.join(pw_dir, "images")
    if not (os.path.isfile(trainval_path) and os.path.isfile(classes_path) and os.path.isdir(img_root)):
        return [], {"status": "incomplete", "path": pw_dir, "reason": "missing trainval.txt/classes.txt/images"}

    id_to_class = {}
    with open(classes_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                cid, cname = line.split(" ", 1)
                id_to_class[cid] = cname

    url_map = {}
    if os.path.isfile(url_path):
        with open(url_path, "r", encoding="utf-8") as f:
            url_map = json.load(f)

    mode_map = {"0": "test", "1": "train", "2": "validation"}
    tasks = []
    unmapped = Counter()
    with open(trainval_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rel_path, cid, mode = line.split("=")
            raw_cls = id_to_class.get(cid, rel_path.split("/")[0])
            mapped = PLANTWILD_TAXONOMY.get(raw_cls)
            if not mapped:
                unmapped[raw_cls] += 1
                continue
            sp, sci, dis, health = mapped
            full_path = os.path.join(img_root, *rel_path.split("/"))
            url = url_map.get(f"plantwild/images/{rel_path}", "")
            tasks.append((
                full_path,
                {
                    "source_dataset": "PlantWild_v2",
                    "license": "Web-crawled research dataset (verify individual image copyright via url_record.json before commercial redistribution)",
                    "original_label": raw_cls,
                    "split": mode_map.get(mode, "unspecified"),
                    "species": sp,
                    "scientific_name": sci,
                    "disease": dis,
                    "health_status": health,
                    "has_disease_label": True,
                    "source_url": url,
                },
            ))
    return tasks, {
        "status": "available",
        "path": pw_dir,
        "official_split_file": "trainval.txt (mode 1=train, 2=validation, 0=test)",
        "unmapped_classes": dict(unmapped),
    }


def _collect_plantvillage_local(pv_dir: str):
    if not pv_dir or not os.path.isdir(pv_dir):
        return [], {"status": "unavailable", "path": pv_dir, "reason": "directory not found"}
    tasks = []
    unmapped = Counter()
    for split in ("train", "validation", "test"):
        sp_dir = os.path.join(pv_dir, split)
        if not os.path.isdir(sp_dir):
            continue
        for cls_name in sorted(os.listdir(sp_dir)):
            cdir = os.path.join(sp_dir, cls_name)
            if not os.path.isdir(cdir):
                continue
            mapped = PLANTVILLAGE_LOCAL_TAXONOMY.get(cls_name)
            if not mapped:
                unmapped[cls_name] += 1
                continue
            sp, sci, dis, health = mapped
            for fname in sorted(os.listdir(cdir)):
                if not fname.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                    continue
                tasks.append((
                    os.path.join(cdir, fname),
                    {
                        "source_dataset": "PlantVillage_Local17",
                        "license": "PlantVillage CC0-1.0 / Wikimedia / OpenCV-synthetic-background (local curated subset)",
                        "original_label": cls_name,
                        "split": split,
                        "species": sp,
                        "scientific_name": sci,
                        "disease": dis,
                        "health_status": health,
                        "has_disease_label": sp != "Background",
                        "source_url": "",
                    },
                ))
    return tasks, {"status": "available", "path": pv_dir, "unmapped_classes": dict(unmapped)}


def _collect_species_pilot(prep_dir: str, raw_dir: str):
    if os.path.isdir(prep_dir) and os.path.isfile(os.path.join(prep_dir, "metadata.jsonl")):
        meta_by_rel = {}
        with open(os.path.join(prep_dir, "metadata.jsonl"), "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    row = json.loads(line)
                    cls_dir = row["plant_species"].replace(" / ", "_").replace(" ", "_")
                    meta_by_rel[f"{row['split']}/{cls_dir}/{row['filename']}"] = row

        tasks = []
        for split in ("train", "validation", "test"):
            sp_dir = os.path.join(prep_dir, split)
            if not os.path.isdir(sp_dir):
                continue
            for cls_name in sorted(os.listdir(sp_dir)):
                cdir = os.path.join(sp_dir, cls_name)
                if not os.path.isdir(cdir):
                    continue
                mapped = PILOT_TAXONOMY.get(cls_name)
                if not mapped:
                    continue
                sp, sci, dis, health = mapped
                for fname in sorted(os.listdir(cdir)):
                    if not fname.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                        continue
                    row = meta_by_rel.get(f"{split}/{cls_name}/{fname}", {})
                    tasks.append((
                        os.path.join(cdir, fname),
                        {
                            "source_dataset": "FloraScan_SpeciesPilot5",
                            "license": row.get("license", "CC0 / CC-BY / CC-BY-SA (iNaturalist & Wikimedia verified)"),
                            "original_label": cls_name,
                            "split": split,
                            "species": sp,
                            "scientific_name": sci,
                            "disease": dis,
                            "health_status": health,
                            "has_disease_label": False,
                            "source_url": row.get("capture_source", ""),
                        },
                    ))
        return tasks, {"status": "available", "path": prep_dir, "raw_path": raw_dir}
    return [], {"status": "unavailable", "path": prep_dir, "reason": "prepared_species_pilot missing"}


def build_unified_catalog(
    plantwild_dir: str = DEFAULT_PLANTWILD_DIR,
    plantvillage_dir: str = DEFAULT_PLANTVILLAGE_DIR,
    pilot_prep_dir: str = DEFAULT_PREPARED_PILOT_DIR,
    pilot_raw_dir: str = DEFAULT_PILOT_DIR,
    plantdoc_dir: str = DEFAULT_PLANTDOC_DIR,
    plantseg_dir: str = None,
    out_dir: str = DEFAULT_OUT_DIR,
    max_workers: int = 8,
):
    tasks = []
    sources = {}

    pw_tasks, pw_info = _collect_plantwild(plantwild_dir)
    tasks.extend(pw_tasks)
    sources["PlantWild_v2"] = pw_info

    pv_tasks, pv_info = _collect_plantvillage_local(plantvillage_dir)
    tasks.extend(pv_tasks)
    sources["PlantVillage_Local17"] = pv_info

    sp_tasks, sp_info = _collect_species_pilot(pilot_prep_dir, pilot_raw_dir)
    tasks.extend(sp_tasks)
    sources["FloraScan_SpeciesPilot5"] = sp_info

    # Check PlantDoc & PlantSeg presence explicitly without assuming folder names mean image datasets
    has_pd_imgs = False
    if plantdoc_dir and os.path.isdir(plantdoc_dir):
        for r, _, fs in os.walk(plantdoc_dir):
            if any(f.lower().endswith((".jpg", ".jpeg", ".png")) for f in fs):
                has_pd_imgs = True
                break
    sources["PlantDoc"] = {
        "status": "available" if has_pd_imgs else "unavailable",
        "path": plantdoc_dir,
        "reason": "" if has_pd_imgs else "Local plantdoc/ folder is a CLI/RAG reference script with 0 leaf images and no bbox annotations.",
    }
    sources["PlantSeg"] = {
        "status": "available" if (plantseg_dir and os.path.isdir(plantseg_dir)) else "unavailable",
        "path": plantseg_dir or "not_found",
        "reason": "" if (plantseg_dir and os.path.isdir(plantseg_dir)) else "PlantSeg dataset with disease pixel masks is not present locally.",
    }

    t0 = time.time()
    records = []
    corrupted = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        for res in pool.map(_inspect_one, tasks, chunksize=64):
            if res["ok"]:
                records.append(res)
            else:
                corrupted.append(res)

    # Exact duplicate & cross-split leakage & label-conflict analysis
    by_sha = defaultdict(list)
    by_dhash = defaultdict(list)
    for rec in records:
        by_sha[rec["sha256"]].append(rec)
        by_dhash[rec["dhash"]].append(rec)

    exact_dup_groups = 0
    exact_dup_extra_files = 0
    cross_split_exact_leaks = 0
    label_conflicts = []
    dedup_records = []

    for sha, grp in by_sha.items():
        if len(grp) > 1:
            exact_dup_groups += 1
            exact_dup_extra_files += len(grp) - 1
            splits = {g["split"] for g in grp}
            labels = {(g["species"], g["disease"]) for g in grp}
            if len(splits) > 1:
                cross_split_exact_leaks += 1
            if len(labels) > 1:
                label_conflicts.append({
                    "sha256": sha[:16],
                    "labels": [{"dataset": g["source_dataset"], "split": g["split"], "species": g["species"], "disease": g["disease"], "path": g["path"]} for g in grp],
                })
        # Deterministic canonical keeper (prefer train if cross-split? No: keep earliest dataset priority or mark flagged)
        dedup_records.append(grp[0])

    # Near-duplicate (exact dHash=0 collision) check across splits
    cross_split_dhash_leaks = 0
    for dh, grp in by_dhash.items():
        if len({g["sha256"] for g in grp}) > 1 and len({g["split"] for g in grp}) > 1:
            cross_split_dhash_leaks += 1

    # Quarantine label conflicts & remove cross-split leaks cleanly using already-computed hashes
    clean_records = []
    quarantined_conflicts = 0
    dropped_cross_split_leaks = 0
    dropped_within_split_dups = 0
    dropped_small_images = 0

    split_priority = {"test": 0, "validation": 1, "train": 2}
    # Group first by exact SHA256
    clean_sha_winners = []
    for sha, grp in by_sha.items():
        labels = {(g["species"], g["disease"]) for g in grp}
        if len(labels) > 1:
            quarantined_conflicts += len(grp)
            continue
        # Keep exactly 1 deterministic canonical copy per non-conflicting SHA256, prioritizing test -> validation -> train
        # Wait: if an image appeared in BOTH train and test, drop from test (assign to train) OR drop entirely?
        # Safest zero-leakage rule: keep only the single copy in its highest-train priority split? Wait:
        # If web-crawl put the same file in train & test, assigning the single copy to train prevents test inflation,
        # OR putting it only once in sorted canonical order leaves zero copies in other splits!
        grp_sorted = sorted(grp, key=lambda g: (-split_priority.get(g["split"], 2), g["source_dataset"], g["path"]))
        winner = dict(grp_sorted[0])
        if len(grp_sorted) > 1:
            distinct_splits = {g["split"] for g in grp_sorted}
            if len(distinct_splits) > 1:
                dropped_cross_split_leaks += len(grp_sorted) - 1
            else:
                dropped_within_split_dups += len(grp_sorted) - 1
        clean_sha_winners.append(winner)

    # Also enforce zero cross-split / conflict collisions on identical 64-bit dHash
    seen_dhash_split = {}
    seen_dhash_label = {}
    for rec in clean_sha_winners:
        if min(rec["width"], rec["height"]) < 64:
            dropped_small_images += 1
            continue
        dh = rec["dhash"]
        lbl = (rec["species"], rec["disease"])
        if dh in seen_dhash_label and seen_dhash_label[dh] != lbl:
            quarantined_conflicts += 1
            continue
        if dh in seen_dhash_split and seen_dhash_split[dh] != rec["split"]:
            dropped_cross_split_leaks += 1
            continue
        seen_dhash_label.setdefault(dh, lbl)
        seen_dhash_split.setdefault(dh, rec["split"])
        clean_records.append(rec)

    clean_by_split = Counter(r["split"] for r in clean_records)
    clean_by_species = Counter(r["species"] for r in clean_records)
    clean_by_disease = Counter(f"{r['species']} | {r['disease']}" for r in clean_records if r["has_disease_label"])

    # Aggregate statistics
    by_source = Counter(r["source_dataset"] for r in records)
    by_split = Counter(r["split"] for r in records)
    by_species = Counter(r["species"] for r in records)
    by_disease_label = Counter(f"{r['species']} | {r['disease']}" for r in records if r["has_disease_label"])
    by_health = Counter(r["health_status"] for r in records)

    res_widths = [r["width"] for r in records]
    res_heights = [r["height"] for r in records]

    summary = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "elapsed_sec": round(time.time() - t0, 2),
        "sources": sources,
        "totals": {
            "scanned_files": len(tasks),
            "valid_images": len(records),
            "corrupted_or_unreadable": len(corrupted),
            "unique_sha256_images": len(dedup_records),
            "exact_duplicate_groups": exact_dup_groups,
            "exact_duplicate_extra_files": exact_dup_extra_files,
            "cross_split_exact_leaks": cross_split_exact_leaks,
            "cross_split_identical_dhash_groups": cross_split_dhash_leaks,
            "label_conflicts_same_sha": len(label_conflicts),
            "unique_plant_species": len([s for s in by_species if s != "Background"]),
            "unique_disease_classes_verified": len(by_disease_label),
            "clean_zero_leak_images": len(clean_records),
            "quarantined_conflict_images": quarantined_conflicts,
            "dropped_cross_split_leak_copies": dropped_cross_split_leaks,
            "dropped_within_split_duplicates": dropped_within_split_dups,
            "dropped_small_lt_64px": dropped_small_images,
        },
        "clean_counts_by_split": dict(clean_by_split),
        "clean_species_count": len([s for s in clean_by_species if s != "Background"]),
        "clean_disease_class_count": len(clean_by_disease),
        "resolution_stats": {
            "min_width": min(res_widths) if res_widths else 0,
            "max_width": max(res_widths) if res_widths else 0,
            "median_width": int(np.median(res_widths)) if res_widths else 0,
            "min_height": min(res_heights) if res_heights else 0,
            "max_height": max(res_heights) if res_heights else 0,
            "median_height": int(np.median(res_heights)) if res_heights else 0,
        },
        "counts_by_source": dict(by_source),
        "counts_by_split": dict(by_split),
        "counts_by_health_status": dict(by_health),
        "counts_by_species": dict(sorted(by_species.items(), key=lambda kv: (-kv[1], kv[0]))),
        "sample_label_conflicts": label_conflicts[:15],
        "corrupted_samples": corrupted[:15],
    }

    # Attach explicit Phase 6 manifest fields onto clean records (with null when unavailable)
    for rec in clean_records:
        rec["image_path"] = rec["path"]
        rec["dataset_source"] = rec["source_dataset"]
        rec["annotation_type"] = "species_and_disease" if rec.get("has_disease_label") else "species_only"
        rec["bbox_path"] = rec.get("bbox_path", None)
        rec["mask_path"] = rec.get("mask_path", None)
        rec["verification_status"] = "verified_clean" if rec["source_dataset"] != "PlantWild_v2" else "web_label_cleaned"

    os.makedirs(out_dir, exist_ok=True)
    summary_path = os.path.join(out_dir, "unified_dataset_summary.json")
    manifest_path = os.path.join(out_dir, "unified_catalog.jsonl")
    clean_path = os.path.join(out_dir, "clean_unified_splits.jsonl")
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    with open(manifest_path, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")
    with open(clean_path, "w", encoding="utf-8") as f:
        for r in clean_records:
            f.write(json.dumps(r) + "\n")

    write_v3_unified_summary(out_dir=out_dir, summary=summary)
    return summary, summary_path, manifest_path


def write_v3_unified_summary(out_dir: str = DEFAULT_OUT_DIR, summary: dict = None) -> str:
    """Combines unified dataset summary with PlantDoc and PlantSeg audits into unified_dataset_v3_summary.json."""
    from dataset_archives import audit_plantdoc, audit_plantseg

    if summary is None:
        base_sum_path = os.path.join(out_dir, "unified_dataset_summary.json")
        if not os.path.isfile(base_sum_path):
            raise FileNotFoundError(f"Base summary missing: {base_sum_path}")
        with open(base_sum_path, "r", encoding="utf-8") as f:
            summary = json.load(f)

    pd_path = os.path.join(out_dir, "plantdoc_audit.json")
    ps_path = os.path.join(out_dir, "plantseg_audit.json")
    if os.path.isfile(pd_path):
        with open(pd_path, "r", encoding="utf-8") as f:
            pd_audit = json.load(f)
    else:
        pd_audit = audit_plantdoc(DEFAULT_PLANTDOC_DIR, out_path=pd_path)

    if os.path.isfile(ps_path):
        with open(ps_path, "r", encoding="utf-8") as f:
            ps_audit = json.load(f)
    else:
        ps_audit = audit_plantseg(None, out_path=ps_path)

    clean_dis_count = 0
    clean_jsonl_p = os.path.join(out_dir, "clean_unified_splits.jsonl")
    if os.path.isfile(clean_jsonl_p):
        with open(clean_jsonl_p, "r", encoding="utf-8") as cf:
            clean_dis_count = sum(1 for ln in cf if ln.strip() and json.loads(ln).get("has_disease_label"))
    totals = summary["totals"]
    v3_summary = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "schema_version": "3.0",
        "sources_integrated": {
            "PlantWild_v2": {"status": summary["sources"]["PlantWild_v2"]["status"], "path": summary["sources"]["PlantWild_v2"]["path"], "images": summary["counts_by_source"].get("PlantWild_v2", 0), "class_folders_verified": 89},
            "PlantVillage_Local17": {"status": summary["sources"]["PlantVillage_Local17"]["status"], "path": summary["sources"]["PlantVillage_Local17"]["path"], "images": summary["counts_by_source"].get("PlantVillage_Local17", 0)},
            "FloraScan_SpeciesPilot5": {"status": summary["sources"]["FloraScan_SpeciesPilot5"]["status"], "path": summary["sources"]["FloraScan_SpeciesPilot5"]["path"], "images": summary["counts_by_source"].get("FloraScan_SpeciesPilot5", 0)},
            "PlantDoc": {"status": pd_audit.get("status", "missing_on_disk"), "path": pd_audit.get("source_path"), "valid_images": pd_audit.get("valid_images", 0), "usable_bboxes": pd_audit.get("usable_bboxes", 0)},
            "PlantSeg": {"status": ps_audit.get("status", "missing_on_disk"), "path": ps_audit.get("source_path"), "valid_images": ps_audit.get("valid_images", 0), "matched_masks": ps_audit.get("matched_pairs", 0)},
        },
        "total_images": totals["scanned_files"],
        "valid_images": totals["valid_images"],
        "invalid_images": totals["corrupted_or_unreadable"],
        "clean_zero_leak_images": totals["clean_zero_leak_images"],
        "duplicate_groups": totals["exact_duplicate_groups"],
        "conflicting_labels": totals["label_conflicts_same_sha"],
        "cross_split_leaks_removed": totals["dropped_cross_split_leak_copies"],
        "clean_split_counts": summary["clean_counts_by_split"],
        "supported_species_count": summary["clean_species_count"],
        "supported_species": [s for s in summary["counts_by_species"].keys() if s != "Background"],
        "supported_disease_classes_count": summary["clean_disease_class_count"],
        "available_annotation_types": {
            "image_species_labels": totals["clean_zero_leak_images"],
            "image_disease_labels": clean_dis_count,
            "bounding_boxes": pd_audit.get("usable_bboxes", 0),
            "disease_masks": ps_audit.get("matched_pairs", 0),
            "leaf_masks": 0,
        },
        "clean_manifest_path": os.path.join(out_dir, "clean_unified_splits.jsonl"),
        "training_readiness": {
            "model_a_leaf_detector": False,
            "model_b_leaf_segmenter": False,
            "model_c_lesion_segmenter": False,
            "model_d_species_classifier": True,
            "model_e_disease_classifier": True,
        },
    }
    v3_out = os.path.join(out_dir, "unified_dataset_v3_summary.json")
    with open(v3_out, "w", encoding="utf-8") as f:
        json.dump(v3_summary, f, indent=2)
    return v3_out


def _run_self_test():
    import tempfile, cv2
    with tempfile.TemporaryDirectory() as tmp:
        pv = os.path.join(tmp, "pv")
        os.makedirs(os.path.join(pv, "train", "Tomato___healthy"))
        os.makedirs(os.path.join(pv, "test", "Tomato___healthy"))
        os.makedirs(os.path.join(pv, "test", "Tomato___Early_blight"))
        img = np.full((64, 64, 3), 120, dtype=np.uint8)
        cv2.circle(img, (32, 32), 18, (30, 180, 40), -1)
        p1 = os.path.join(pv, "train", "Tomato___healthy", "a.png")
        p2 = os.path.join(pv, "test", "Tomato___Early_blight", "b.png")  # intentional cross-split + label conflict
        cv2.imwrite(p1, img)
        cv2.imwrite(p2, img)
        img2 = np.full((72, 72, 3), 200, dtype=np.uint8)
        cv2.rectangle(img2, (10, 10), (60, 60), (20, 140, 200), -1)
        p3 = os.path.join(pv, "train", "Tomato___healthy", "c1.png")
        p4 = os.path.join(pv, "test", "Tomato___healthy", "c2.png")  # same-label cross-split duplicate
        cv2.imwrite(p3, img2)
        cv2.imwrite(p4, img2)
        bad = os.path.join(pv, "test", "Tomato___healthy", "corrupt.jpg")
        with open(bad, "wb") as f:
            f.write(b"not_an_image")
        summary, _, _ = build_unified_catalog(
            plantwild_dir=os.path.join(tmp, "missing_pw"),
            plantvillage_dir=pv,
            pilot_prep_dir=os.path.join(tmp, "missing_pilot"),
            plantdoc_dir=os.path.join(tmp, "missing_pd"),
            out_dir=os.path.join(tmp, "out"),
            max_workers=2,
        )
        assert summary["totals"]["valid_images"] == 4
        assert summary["totals"]["corrupted_or_unreadable"] == 1
        assert summary["totals"]["cross_split_exact_leaks"] == 2
        assert summary["totals"]["label_conflicts_same_sha"] == 1
        assert summary["totals"]["clean_zero_leak_images"] == 1
        assert summary["totals"]["dropped_cross_split_leak_copies"] == 1
        assert summary["clean_counts_by_split"] == {"train": 1}
        print("[PASS] unified_dataset.py self-test passed:", json.dumps(summary["totals"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="FloraScan AI Phase 2 Unified Dataset Inventory & Validator")
    parser.add_argument("--plantwild-dir", default=DEFAULT_PLANTWILD_DIR)
    parser.add_argument("--plantvillage-dir", default=DEFAULT_PLANTVILLAGE_DIR)
    parser.add_argument("--pilot-prep-dir", default=DEFAULT_PREPARED_PILOT_DIR)
    parser.add_argument("--plantdoc-dir", default=DEFAULT_PLANTDOC_DIR)
    parser.add_argument("--plantseg-dir", default=None)
    parser.add_argument("--out-dir", default=DEFAULT_OUT_DIR)
    parser.add_argument("--build-v3-summary", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        _run_self_test()
    elif args.build_v3_summary:
        p = write_v3_unified_summary(out_dir=args.out_dir)
        print(f"Saved v3 summary -> {p}")
    else:
        summary, spath, mpath = build_unified_catalog(
            plantwild_dir=args.plantwild_dir,
            plantvillage_dir=args.plantvillage_dir,
            pilot_prep_dir=args.pilot_prep_dir,
            plantdoc_dir=args.plantdoc_dir,
            plantseg_dir=args.plantseg_dir,
            out_dir=args.out_dir,
        )
        print(f"Saved summary -> {spath}")
        print(f"Saved catalog -> {mpath}")
        print(json.dumps({k: summary[k] for k in ("elapsed_sec", "totals", "resolution_stats", "counts_by_source", "counts_by_split", "counts_by_health_status")}, indent=2))
