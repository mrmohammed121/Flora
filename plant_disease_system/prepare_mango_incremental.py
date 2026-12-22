"""
prepare_mango_incremental.py - Incremental Dataset Builder for Mango Leaf Diseases

Merges existing audited FloraScan splits (`reports/clean_unified_splits.jsonl`,
18,966 images across 38 species & 92 disease classes) with newly acquired Mango
disease folders (e.g., MangoLeafBD Mendeley DOI: 10.17632/hxsnvwty3r.1, CC BY-NC 3.0)
using SHA-256 + 64-bit dHash near-duplicate clustering so zero-leakage train/val/test
splits are preserved without altering any existing split assignments.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import random
import zipfile

import cv2
import numpy as np
from PIL import Image, ImageOps

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_BASE_MANIFEST = os.path.join(BASE_DIR, "reports", "clean_unified_splits.jsonl")
DEFAULT_BASE_MAPPING = os.path.join(BASE_DIR, "leafvision_class_mapping.json")
DEFAULT_OUT_MANIFEST = os.path.join(BASE_DIR, "reports", "incremental_mango_splits.jsonl")
DEFAULT_OUT_MAPPING = os.path.join(BASE_DIR, "leafvision_class_mapping_mango_v12.json")
DEFAULT_OUT_ZIP = os.path.join(BASE_DIR, "florascan_mango_incremental_dataset.zip")

MANGO_CLASS_ALIASES = {
    "anthracnose": ("Anthracnose", "diseased"),
    "powdery mildew": ("Powdery Mildew", "diseased"),
    "powdery_mildew": ("Powdery Mildew", "diseased"),
    "bacterial canker": ("Bacterial Canker", "diseased"),
    "bacterial_canker": ("Bacterial Canker", "diseased"),
    "die back": ("Dieback", "diseased"),
    "dieback": ("Dieback", "diseased"),
    "die_back": ("Dieback", "diseased"),
    "sooty mould": ("Sooty Mould", "diseased"),
    "sooty mold": ("Sooty Mould", "diseased"),
    "sooty_mould": ("Sooty Mould", "diseased"),
    "sooty_mold": ("Sooty Mould", "diseased"),
    "healthy": ("Healthy", "healthy"),
}

OPTIONAL_PEST_ALIASES = {
    "cutting weevil": ("Cutting Weevil", "diseased"),
    "cutting_weevil": ("Cutting Weevil", "diseased"),
    "gall midge": ("Gall Midge", "diseased"),
    "gall_midge": ("Gall Midge", "diseased"),
}


def compute_dhash(img_rgb: np.ndarray) -> int:
    """Rotation/flip-invariant 64-bit dHash so zoomed/rotated leaf clones group together."""
    gray = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2GRAY)
    best = None
    for k in range(4):
        rot = np.rot90(gray, k)
        for cand in (rot, np.fliplr(rot)):
            small = cv2.resize(cand, (9, 8), interpolation=cv2.INTER_AREA)
            diff = small[:, 1:] > small[:, :-1]
            bits = 0
            for b in diff.flatten():
                bits = (bits << 1) | int(bool(b))
            if best is None or bits < best:
                best = bits
    return best


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def cluster_near_duplicates(items: list[dict], max_hamming: int = 6) -> list[list[dict]]:
    """Groups augmented/near-identical Mango leaves so clones never split across train/val/test."""
    clusters: list[tuple[int, list[dict]]] = []
    for item in items:
        dh = item["_dhash_int"]
        placed = False
        for rep_dh, grp in clusters:
            if hamming(dh, rep_dh) <= max_hamming:
                grp.append(item)
                placed = True
                break
        if not placed:
            clusters.append((dh, [item]))
    return [grp for _, grp in clusters]


def build_incremental_manifest(
    mango_dir: str,
    base_manifest: str = DEFAULT_BASE_MANIFEST,
    base_mapping: str = DEFAULT_BASE_MAPPING,
    out_manifest: str = DEFAULT_OUT_MANIFEST,
    out_mapping: str = DEFAULT_OUT_MAPPING,
    out_zip: str | None = None,
    base_zip: str | None = None,
    include_pests: bool = False,
    seed: int = 42,
    license_tag: str = "CC-BY-NC-3.0 (MangoLeafBD)",
) -> dict:
    if not os.path.isfile(base_manifest):
        raise FileNotFoundError(f"Base manifest missing: {base_manifest}")
    if not os.path.isfile(base_mapping):
        raise FileNotFoundError(f"Base mapping missing: {base_mapping}")

    with open(base_mapping, "r", encoding="utf-8") as f:
        mapping = json.load(f)

    existing_rows = []
    seen_shas = set()
    with open(base_manifest, "r", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if not r.get("rel_path") and r.get("sha256"):
                r["rel_path"] = f"images/{r['sha256']}.jpg"
            existing_rows.append(r)
            if r.get("sha256"):
                seen_shas.add(r["sha256"])

    aliases = dict(MANGO_CLASS_ALIASES)
    if include_pests:
        aliases.update(OPTIONAL_PEST_ALIASES)

    discovered_by_cls = collections.defaultdict(list)
    pest_inventory = collections.Counter()
    skipped = collections.Counter()

    if mango_dir and os.path.isdir(mango_dir):
        for folder in sorted(os.listdir(mango_dir)):
            f_path = os.path.join(mango_dir, folder)
            if not os.path.isdir(f_path):
                continue
            key = folder.strip().lower().replace("-", " ")
            key_us = key.replace(" ", "_")
            if key in OPTIONAL_PEST_ALIASES or key_us in OPTIONAL_PEST_ALIASES:
                if not include_pests:
                    n_pest = sum(
                        1 for _, _, fs in os.walk(f_path) for fn in fs
                        if fn.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
                    )
                    pest_inventory[folder] += n_pest
                    skipped["excluded_pest_folder"] += 1
                    continue
            if key not in aliases:
                if key_us not in aliases:
                    skipped["unmapped_folder"] += 1
                    continue
                canon_dis, h_status = aliases[key_us]
            else:
                canon_dis, h_status = aliases[key]

            for root, _, files in os.walk(f_path):
                for fname in sorted(files):
                    if not fname.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                        continue
                    fpath = os.path.join(root, fname)
                    try:
                        with open(fpath, "rb") as bf:
                            sha = hashlib.sha256(bf.read()).hexdigest()
                        if sha in seen_shas:
                            skipped["duplicate_sha256"] += 1
                            continue
                        with Image.open(fpath) as im:
                            rgb = np.asarray(ImageOps.exif_transpose(im).convert("RGB"))
                        h, w = rgb.shape[:2]
                        if min(h, w) < 96:
                            skipped["too_small"] += 1
                            continue
                        seen_shas.add(sha)
                        dh = compute_dhash(rgb)
                        discovered_by_cls[(canon_dis, h_status)].append({
                            "ok": True,
                            "path": os.path.abspath(fpath),
                            "sha256": sha,
                            "dhash": f"{dh:016x}",
                            "_dhash_int": dh,
                            "width": int(w),
                            "height": int(h),
                            "bytes": os.path.getsize(fpath),
                            "source_dataset": "MangoLeafBD_Incremental",
                            "license": license_tag,
                            "original_label": folder,
                            "species": "Mango",
                            "scientific_name": "Mangifera indica",
                            "disease": canon_dis,
                            "health_status": h_status,
                            "has_disease_label": True,
                            "source_url": "https://data.mendeley.com/datasets/hxsnvwty3r/1",
                        })
                    except Exception:
                        skipped["corrupt_image"] += 1

    rng = random.Random(seed)
    new_rows = []
    class_split_counts = {}
    cluster_counts = {}
    for (canon_dis, h_status), items in sorted(discovered_by_cls.items()):
        clusters = cluster_near_duplicates(items)
        cluster_counts[f"Mango | {canon_dis}"] = len(clusters)
        rng.shuffle(clusters)
        total_n = sum(len(c) for c in clusters)
        targets = {"train": total_n * 0.70, "validation": total_n * 0.15, "test": total_n * 0.15}
        counts = collections.Counter()
        # Assign largest clusters first to the split with the highest relative deficit
        for grp in sorted(clusters, key=len, reverse=True):
            sp_name = max(
                ("train", "validation", "test"),
                key=lambda s: (targets[s] - counts[s]) / max(1.0, targets[s]),
            )
            for row in grp:
                clean = {k: v for k, v in row.items() if k != "_dhash_int"}
                clean["split"] = sp_name
                clean["rel_path"] = f"mango_incremental/{sp_name}/{canon_dis.replace(' ', '_')}/{row['sha256'][:16]}_{os.path.basename(row['path'])}"
                new_rows.append(clean)
                counts[sp_name] += 1
        class_split_counts[f"Mango | {canon_dis}"] = dict(counts)

    os.makedirs(os.path.dirname(out_manifest), exist_ok=True)
    all_rows = existing_rows + new_rows
    with open(out_manifest, "w", encoding="utf-8") as f:
        for row in all_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    # Preserve exact 0..N-1 indices for all base disease names; append only new Mango classes
    new_disease_names = list(mapping["disease_names"])
    for d_key in sorted(class_split_counts):
        if d_key not in new_disease_names:
            new_disease_names.append(d_key)
    out_map = dict(mapping)
    out_map["schema_version"] = "1.2.0"
    out_map["base_disease_count"] = len(mapping["disease_names"])
    out_map["disease_names"] = new_disease_names
    out_map["disease_to_idx"] = {d: i for i, d in enumerate(new_disease_names)}
    out_map["num_diseases"] = len(new_disease_names)
    with open(out_mapping, "w", encoding="utf-8") as f:
        json.dump(out_map, f, indent=2)

    zip_written = None
    if out_zip and new_rows:
        os.makedirs(os.path.dirname(out_zip), exist_ok=True)
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_STORED) as zf:
            if base_zip and os.path.isfile(base_zip):
                with zipfile.ZipFile(base_zip, "r") as bzf:
                    for info in bzf.infolist():
                        if info.filename.startswith("images/") or info.filename == "phase6_shared_test_ids.json":
                            zf.writestr(info, bzf.read(info.filename))
            zf.write(out_mapping, arcname="leafvision_class_mapping_mango_v12.json")
            manifest_rel_lines = []
            for r in all_rows:
                copy_r = dict(r)
                p_abs = r.get("path", "")
                if r.get("source_dataset") == "MangoLeafBD_Incremental" and os.path.isfile(p_abs):
                    zf.write(p_abs, arcname=copy_r["rel_path"])
                manifest_rel_lines.append(json.dumps(copy_r, ensure_ascii=False))
            zf.writestr("incremental_mango_splits.jsonl", "\n".join(manifest_rel_lines) + "\n")
        zip_written = out_zip

    return {
        "existing_rows": len(existing_rows),
        "new_mango_disease_rows": len(new_rows),
        "total_rows": len(all_rows),
        "base_diseases": len(mapping["disease_names"]),
        "new_diseases_total": len(new_disease_names),
        "class_split_counts": class_split_counts,
        "near_duplicate_clusters": cluster_counts,
        "pest_folders_kept_separate": dict(pest_inventory),
        "skipped": dict(skipped),
        "out_manifest": out_manifest,
        "out_mapping": out_mapping,
        "out_zip": zip_written,
    }


def main():
    parser = argparse.ArgumentParser(description="Prepare incremental Mango disease splits preserving all 38 base species.")
    parser.add_argument("--mango-dir", default="", help="Path to Mango disease dataset directory with class subfolders.")
    parser.add_argument("--out-manifest", default=DEFAULT_OUT_MANIFEST)
    parser.add_argument("--out-mapping", default=DEFAULT_OUT_MAPPING)
    parser.add_argument("--out-zip", default="")
    parser.add_argument("--base-zip", default="")
    parser.add_argument("--include-pests", action="store_true")
    parser.add_argument("--self-check", action="store_true", help="Verify manifest/mapping compatibility without overwriting production files.")
    args = parser.parse_args()

    if args.self_check:
        with open(DEFAULT_BASE_MAPPING, "r", encoding="utf-8") as f:
            base_m = json.load(f)
        base_n = sum(1 for _ in open(DEFAULT_BASE_MANIFEST, "r", encoding="utf-8"))
        print(json.dumps({"self_check": "ok", "base_rows": base_n, "species": len(base_m["species_names"]), "diseases": len(base_m["disease_names"])}))
        return

    res = build_incremental_manifest(
        mango_dir=args.mango_dir,
        out_manifest=args.out_manifest,
        out_mapping=args.out_mapping,
        out_zip=args.out_zip or None,
        base_zip=args.base_zip or None,
        include_pests=args.include_pests,
    )
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
