"""
dataset_archives.py - PlantDoc & PlantSeg Archive Auditing and Safe Ingestion

Provides `audit_plantdoc` and `audit_plantseg` used by `unified_dataset.py`,
plus streaming zip extraction with zip-slip path-traversal protection.
"""

import argparse
from collections import Counter
import json
import os
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
from PIL import Image

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT_DIR = os.path.join(BASE_DIR, "reports")


def _safe_extract_zip(zip_path: str, dest_dir: str) -> str:
    """Extracts zip contents into dest_dir while rejecting path-traversal entries."""
    dest_real = os.path.realpath(dest_dir)
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            target = os.path.realpath(os.path.join(dest_real, member.filename))
            if not (target == dest_real or target.startswith(dest_real + os.sep)):
                raise ValueError(f"Blocked unsafe zip entry (zip-slip): {member.filename}")
        zf.extractall(dest_real)
    return dest_real


def _resolve_root(path: str, tmp_ctx: list):
    """Returns a local directory to inspect, extracting zip archives cleanly when needed."""
    if not path:
        return None
    if os.path.isdir(path):
        return path
    if os.path.isfile(path) and path.lower().endswith(".zip"):
        td = tempfile.TemporaryDirectory(prefix="florascan_arch_")
        tmp_ctx.append(td)
        return _safe_extract_zip(path, td.name)
    return None


def _write_json(out_path: str, payload: dict) -> None:
    if out_path:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)


def _check_image_size(path: str):
    """Returns (w, h) if image opens cleanly, else None."""
    try:
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            return im.size
    except Exception:
        return None


def audit_plantdoc(path: str = None, out_path: str = None) -> dict:
    """Audits a PlantDoc directory or zip archive for images and YOLO/VOC/COCO bounding boxes."""
    tmp_ctx = []
    try:
        root = _resolve_root(path, tmp_ctx)
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        if not root:
            res = {
                "generated_at": ts,
                "dataset": "PlantDoc",
                "source_path": path,
                "status": "missing_on_disk",
                "valid_images": 0,
                "invalid_images": 0,
                "annotation_format": None,
                "usable_bboxes": 0,
                "invalid_bboxes": 0,
                "classes": {},
                "splits": {},
                "samples": [],
                "notes": [f"PlantDoc path not found on disk: {path}" if path else "No PlantDoc path supplied."],
            }
            _write_json(out_path, res)
            return res

        img_files, xml_files, txt_files, coco_files = [], [], [], []
        for cur, _, files in os.walk(root):
            for fn in files:
                fp = os.path.join(cur, fn)
                ext = os.path.splitext(fn)[1].lower()
                if ext in IMAGE_EXTS:
                    img_files.append(fp)
                elif ext == ".xml":
                    xml_files.append(fp)
                elif ext == ".txt" and fn.lower() not in ("readme.txt", "requirements.txt", "classes.txt"):
                    txt_files.append(fp)
                elif fn.lower().endswith("_annotations.coco.json") or fn.lower() == "annotations.json":
                    coco_files.append(fp)

        valid_images, invalid_images = 0, 0
        splits = Counter()
        for fp in img_files:
            if _check_image_size(fp):
                valid_images += 1
                rel = os.path.relpath(fp, root).replace("\\", "/").lower()
                split = "test" if "test" in rel.split("/") else ("val" if "valid" in rel.split("/") else "train")
                splits[split] += 1
            else:
                invalid_images += 1

        usable_bboxes, invalid_bboxes = 0, 0
        classes = Counter()
        ann_fmt = None

        if coco_files:
            ann_fmt = "COCO"
            for cp in coco_files:
                try:
                    with open(cp, "r", encoding="utf-8") as f:
                        coco = json.load(f)
                    cat_map = {c["id"]: c["name"] for c in coco.get("categories", []) if "id" in c and "name" in c}
                    for ann in coco.get("annotations", []):
                        bb = ann.get("bbox") or []
                        if len(bb) == 4 and bb[2] > 0 and bb[3] > 0:
                            usable_bboxes += 1
                            classes[cat_map.get(ann.get("category_id"), "unknown")] += 1
                        else:
                            invalid_bboxes += 1
                except Exception:
                    invalid_bboxes += 1
        elif xml_files:
            ann_fmt = "VOC"
            for xp in xml_files:
                try:
                    tree = ET.parse(xp).getroot()
                    for obj in tree.findall("object"):
                        name = (obj.findtext("name") or "unknown").strip()
                        box = obj.find("bndbox")
                        if box is not None:
                            usable_bboxes += 1
                            classes[name] += 1
                        else:
                            invalid_bboxes += 1
                except Exception:
                    invalid_bboxes += 1
        elif txt_files:
            ann_fmt = "YOLO"
            for tp in txt_files:
                try:
                    with open(tp, "r", encoding="utf-8") as f:
                        for ln in f:
                            parts = ln.strip().split()
                            if len(parts) == 5:
                                _, _, _, bw, bh = parts
                                if float(bw) > 0 and float(bh) > 0:
                                    usable_bboxes += 1
                                    classes[f"class_{parts[0]}"] += 1
                                else:
                                    invalid_bboxes += 1
                except Exception:
                    invalid_bboxes += 1

        if valid_images == 0 and usable_bboxes == 0:
            status = "missing_images_and_annotations"
            notes = [f"Directory {path} contains 0 image files and 0 bounding-box annotations (code/docs only)."]
        elif valid_images > 0 and usable_bboxes > 0:
            status = "ready"
            notes = [f"Verified {valid_images} images and {usable_bboxes} {ann_fmt} bounding boxes."]
        else:
            status = "partial"
            notes = [f"Found {valid_images} images and {usable_bboxes} bounding boxes; dataset incomplete."]

        res = {
            "generated_at": ts,
            "dataset": "PlantDoc",
            "source_path": path,
            "status": status,
            "valid_images": valid_images,
            "invalid_images": invalid_images,
            "annotation_format": ann_fmt,
            "usable_bboxes": usable_bboxes,
            "invalid_bboxes": invalid_bboxes,
            "classes": dict(classes),
            "splits": dict(splits),
            "samples": [os.path.relpath(p, root) for p in img_files[:5]],
            "notes": notes,
        }
        _write_json(out_path, res)
        return res
    finally:
        for td in tmp_ctx:
            td.cleanup()


def audit_plantseg(path: str = None, out_path: str = None) -> dict:
    """Audits a PlantSeg directory or zip archive for paired RGB images and disease masks."""
    tmp_ctx = []
    try:
        root = _resolve_root(path, tmp_ctx)
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        if not root:
            res = {
                "generated_at": ts,
                "dataset": "PlantSeg",
                "source_path": path,
                "status": "missing_on_disk",
                "valid_images": 0,
                "valid_masks": 0,
                "matched_pairs": 0,
                "dimension_mismatches": 0,
                "unreadable_masks": 0,
                "mask_semantics": "unknown",
                "unique_mask_values_sample": [],
                "splits": {},
                "notes": ["No PlantSeg archive or directory exists locally on disk."],
            }
            _write_json(out_path, res)
            return res

        images_by_stem = {}
        masks_by_stem = {}
        for cur, _, files in os.walk(root):
            rel_dir = os.path.relpath(cur, root).replace("\\", "/").lower()
            is_mask_dir = any(k in rel_dir for k in ("mask", "annot", "label", "seg"))
            for fn in files:
                ext = os.path.splitext(fn)[1].lower()
                if ext not in IMAGE_EXTS:
                    continue
                fp = os.path.join(cur, fn)
                stem = os.path.splitext(fn)[0].replace("_mask", "")
                if is_mask_dir or "_mask" in fn.lower():
                    masks_by_stem[stem] = fp
                else:
                    images_by_stem[stem] = fp

        valid_images, valid_masks, matched_pairs, mismatches, unreadable_masks = 0, 0, 0, 0, 0
        splits = Counter()
        mask_vals = set()

        for stem, ip in images_by_stem.items():
            isize = _check_image_size(ip)
            if isize:
                valid_images += 1
            mp = masks_by_stem.get(stem)
            if not mp:
                continue
            msize = _check_image_size(mp)
            if not msize:
                unreadable_masks += 1
                continue
            valid_masks += 1
            if isize and msize == isize:
                matched_pairs += 1
                rel = os.path.relpath(ip, root).replace("\\", "/").lower()
                split = "test" if "test" in rel.split("/") else ("val" if "val" in rel.split("/") else "train")
                splits[split] += 1
                if len(mask_vals) < 16:
                    try:
                        with Image.open(mp) as mim:
                            raw_px = mim.get_flattened_data() if hasattr(mim, "get_flattened_data") else mim.getdata()
                            vals = sorted({int(v) if isinstance(v, int) else int(v[0]) for v in set(raw_px)})
                            mask_vals.update(vals[:8])
                    except Exception:
                        pass
            elif isize:
                mismatches += 1

        semantics = "binary_0_255" if mask_vals <= {0, 255} and mask_vals else ("binary_or_indexed" if mask_vals else "unknown")
        status = "ready" if matched_pairs > 0 else ("missing_masks" if valid_images > 0 else "missing_on_disk")
        notes = [f"Verified {matched_pairs} image-mask pairs ({mismatches} dimension mismatches)."] if matched_pairs else ["No valid PlantSeg image-mask pairs found."]

        res = {
            "generated_at": ts,
            "dataset": "PlantSeg",
            "source_path": path,
            "status": status,
            "valid_images": valid_images,
            "valid_masks": valid_masks,
            "matched_pairs": matched_pairs,
            "dimension_mismatches": mismatches,
            "unreadable_masks": unreadable_masks,
            "mask_semantics": semantics,
            "unique_mask_values_sample": sorted(mask_vals),
            "splits": dict(splits),
            "notes": notes,
        }
        _write_json(out_path, res)
        return res
    finally:
        for td in tmp_ctx:
            td.cleanup()


def _run_self_test():
    with tempfile.TemporaryDirectory(prefix="da_test_") as td:
        # 1. Verify empty/missing paths
        ps = audit_plantseg(None)
        assert ps["status"] == "missing_on_disk" and ps["matched_pairs"] == 0
        # 2. Verify valid PlantSeg image+mask zip with zip-slip rejection
        img_p = os.path.join(td, "leaf1.png")
        msk_p = os.path.join(td, "leaf1_mask.png")
        Image.new("RGB", (32, 32), (20, 140, 30)).save(img_p)
        Image.new("L", (32, 32), 255).save(msk_p)
        z_ok = os.path.join(td, "plantseg_ok.zip")
        with zipfile.ZipFile(z_ok, "w") as zf:
            zf.write(img_p, "images/train/leaf1.png")
            zf.write(msk_p, "masks/train/leaf1_mask.png")
        ps_ok = audit_plantseg(z_ok)
        assert ps_ok["status"] == "ready" and ps_ok["matched_pairs"] == 1
        # 3. Verify zip-slip block
        z_bad = os.path.join(td, "evil.zip")
        with zipfile.ZipFile(z_bad, "w") as zf:
            zf.writestr("../escape.txt", "bad")
        try:
            _safe_extract_zip(z_bad, td)
            raise AssertionError("Expected zip-slip guard to raise ValueError")
        except ValueError:
            pass
        # 4. Verify PlantDoc YOLO audit
        lbl_p = os.path.join(td, "leaf1.txt")
        with open(lbl_p, "w", encoding="utf-8") as f:
            f.write("0 0.5 0.5 0.4 0.4\n")
        z_pd = os.path.join(td, "plantdoc_ok.zip")
        with zipfile.ZipFile(z_pd, "w") as zf:
            zf.write(img_p, "train/leaf1.png")
            zf.write(lbl_p, "train/leaf1.txt")
        pd_ok = audit_plantdoc(z_pd)
        assert pd_ok["status"] == "ready" and pd_ok["usable_bboxes"] == 1 and pd_ok["annotation_format"] == "YOLO"
    print("[PASS] dataset_archives.py self-test passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Audit PlantDoc and PlantSeg archives/folders.")
    parser.add_argument("--plantdoc-path", default=None, help="Path to PlantDoc directory or zip archive")
    parser.add_argument("--plantseg-path", default=None, help="Path to PlantSeg directory or zip archive")
    parser.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help="Output directory for audit JSON files")
    parser.add_argument("--self-test", action="store_true", help="Run built-in verification tests")
    args = parser.parse_args()

    if args.self_test:
        _run_self_test()
    else:
        pd_res = audit_plantdoc(args.plantdoc_path, out_path=os.path.join(args.out_dir, "plantdoc_audit.json"))
        ps_res = audit_plantseg(args.plantseg_path, out_path=os.path.join(args.out_dir, "plantseg_audit.json"))
        print(json.dumps({"plantdoc": pd_res["status"], "plantseg": ps_res["status"]}, indent=2))
