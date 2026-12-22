"""
automated_flora_diagnostic_test.py
===================================
Resumable, zero-leakage automated verification & benchmarking harness for FloraScan AI.

Modes:
  --phase baseline      Runs baseline pipeline evaluation on held-out validation samples (all 37 crops)
                        plus representative Flask /predict & live-camera checks BEFORE fixes.
  --phase preproc-val   Compares Original (A), Leaf-Cropped (B), and Background-Removed (C)
                        preprocessing strategies on held-out validation images.
  --phase full-test     Evaluates ALL 3,699 held-out test images (clean_unified_splits.jsonl split=test),
                        per-species & per-disease metrics, 37-crop HTTP /predict parity checks,
                        and exports CSV/JSON/PNG deliverables.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import random
import sys
import time
from collections import defaultdict

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageOps
import torch

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
PDS_DIR = os.path.join(ROOT_DIR, "plant_disease_system")
if PDS_DIR not in sys.path:
    sys.path.insert(0, PDS_DIR)

os.environ.setdefault("FLORASCAN_ENABLE_ALT_BACKBONE", "1")
os.environ.setdefault("DISABLE_V2_MODEL", "1")

SPLITS_PATH = os.path.join(PDS_DIR, "reports", "clean_unified_splits.jsonl")
MAPPING_PATH = os.path.join(PDS_DIR, "leafvision_class_mapping.json")
DISEASES_PATH = os.path.join(PDS_DIR, "diseases.json")
CKPT_PATH = os.path.join(PDS_DIR, "models", "alt_backbone_efficientnet_b0.pth")
STATE_DIR = os.path.join(PDS_DIR, "reports", "automated_eval_state")


def ensure_state_dir():
    os.makedirs(STATE_DIR, exist_ok=True)


def load_splits(split_name: str):
    rows = []
    missing = 0
    with open(SPLITS_PATH, "r", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if (r.get("split") or "").lower() != split_name.lower():
                continue
            p = r.get("path") or ""
            if not os.path.isfile(p):
                missing += 1
                continue
            sp = r.get("species") or r.get("species_label")
            dis = r.get("disease") or r.get("disease_label") or "Unknown"
            hs = (r.get("health_status") or "unknown").lower()
            rows.append({
                "sha256": r.get("sha256") or p,
                "path": p,
                "species": sp,
                "scientific_name": r.get("scientific_name") or "",
                "disease": dis,
                "disease_full": f"{sp} | {dis}" if sp and dis else dis,
                "health_status": hs,
                "has_disease_label": bool(r.get("has_disease_label", hs in ("healthy", "diseased"))),
                "source_dataset": r.get("source_dataset") or "unknown",
            })
    return rows, missing


def select_stratified_val(rows: list, per_species: int = 10, seed: int = 42) -> list:
    rng = random.Random(seed)
    by_sp = defaultdict(list)
    for r in rows:
        by_sp[r["species"]].append(r)
    chosen = []
    for sp in sorted(by_sp.keys()):
        items = list(by_sp[sp])
        # Guarantee representation of each disease subgroup inside sp
        by_dis = defaultdict(list)
        for it in items:
            by_dis[it["disease"]].append(it)
        picked = []
        shas = set()
        for d in sorted(by_dis.keys()):
            rng.shuffle(by_dis[d])
            if by_dis[d]:
                it = by_dis[d][0]
                picked.append(it)
                shas.add(it["sha256"])
        rem = [it for it in items if it["sha256"] not in shas]
        rng.shuffle(rem)
        picked.extend(rem[: max(0, per_species - len(picked))])
        chosen.extend(picked[:per_species])
    return chosen


_SP_ALIAS = {
    "brinjal": "brinjal / eggplant",
    "eggplant": "brinjal / eggplant",
    "bell pepper": "pepper",
}


def canon_sp(s: str) -> str:
    k = str(s or "").strip().lower()
    return _SP_ALIAS.get(k, k)


def normalize_species_match(pred_sp: str, exp_sp: str) -> bool:
    if not pred_sp or not exp_sp:
        return False
    return canon_sp(pred_sp) == canon_sp(exp_sp)


def normalize_disease_match(pred_dis: str, exp_dis: str, exp_sp: str) -> bool:
    if not pred_dis or not exp_dis:
        return False
    p = pred_dis.lower().strip()
    e = exp_dis.lower().strip()
    if p == e or e in p:
        return True
    if e == "healthy" and ("healthy" in p):
        return True
    if ("citrus greening" in e or "hlb" in e) and ("citrus greening" in p or "huanglongbing" in p or "hlb" in p):
        return True
    # Normalize minor naming variations (e.g. 'Bacterial Leaf Spot' vs 'Bacterial Spot')
    p_clean = p.replace("leaf spot", "spot").replace(exp_sp.lower(), "").strip()
    e_clean = e.replace("leaf spot", "spot").replace(exp_sp.lower(), "").strip()
    if e_clean and (e_clean == p_clean or e_clean in p_clean):
        return True
    return False


def classify_failure_root_cause(row: dict, res: dict) -> str:
    status = str(res.get("status") or "")
    pred_sp = str(res.get("crop") or "")
    pred_dis = str(res.get("disease") or "")
    exp_sp = row["species"]
    exp_dis = row["disease"]
    hs = row["health_status"]
    if status == "unsupported_species" or res.get("unsupported"):
        return "incorrect_unsupported_warning" if row["has_disease_label"] else "species_only_plant_no_disease_labels"
    if status == "non_plant":
        return "false_non_plant_rejection"
    if status == "insufficient_quality":
        return "false_quality_rejection"
    if status == "uncertain":
        if normalize_species_match(pred_sp, exp_sp):
            return "disease_uncertain_withheld"
        return "species_uncertain_withheld"
    if not normalize_species_match(pred_sp, exp_sp):
        return "wrong_species_prediction"
    if hs == "diseased" and (status == "Healthy" or "healthy" in pred_dis.lower()):
        return "false_healthy_on_diseased_leaf"
    if hs == "healthy" and status != "Healthy" and "healthy" not in pred_dis.lower():
        return "false_diseased_on_healthy_leaf"
    if row["has_disease_label"] and not normalize_disease_match(pred_dis, exp_dis, exp_sp):
        return "wrong_disease_within_correct_species"
    return "ok"


def run_preproc_comparison(val_rows: list):
    from leafvision_predictor import get_alt_backbone_predictor
    from leaf_detector import detect_leaves
    from leaf_segmenter import segment_selected_leaf

    lv = get_alt_backbone_predictor()
    assert lv.load(), f"Failed to load checkpoint at {CKPT_PATH}"

    sample = select_stratified_val(val_rows, per_species=4, seed=101)
    print(f"[PREPROC-VAL] Comparing A (Original), B (Leaf-Cropped), C (Bg-Removed) on {len(sample)} held-out validation images...")

    stats = {
        mode: {"n": 0, "sp_ok": 0, "dis_ok": 0, "dis_n": 0, "ms": []}
        for mode in ("A_original", "B_leaf_cropped", "C_bg_removed")
    }

    for i, r in enumerate(sample, 1):
        bgr = cv2.imread(r["path"])
        if bgr is None:
            continue
        det = detect_leaves(bgr, leaf_hint_is_plant=True)
        seg = segment_selected_leaf(bgr, det["selected_candidate"]["bbox"]) if det.get("leaf_detected") and det.get("selected_candidate") else {}

        crop_bgr = seg.get("cropped_bgr") if seg.get("cropped_bgr") is not None else bgr
        if seg.get("mask_u8") is not None and seg.get("segmentation_status") == "success":
            mask = seg["mask_u8"]
            bg_rem = bgr.copy()
            bg_rem[mask == 0] = 0
            x1, y1, x2, y2 = det["selected_candidate"]["bbox"]
            bg_rem = bg_rem[y1:y2, x1:x2] if (x2 > x1 and y2 > y1) else bg_rem
        else:
            bg_rem = crop_bgr

        for mode, img_bgr in [("A_original", bgr), ("B_leaf_cropped", crop_bgr), ("C_bg_removed", bg_rem)]:
            t0 = time.perf_counter()
            out = lv.predict(img_bgr)
            dt_ms = (time.perf_counter() - t0) * 1000.0
            stats[mode]["n"] += 1
            stats[mode]["ms"].append(dt_ms)
            if (out.get("raw_species") or "").lower() == r["species"].lower():
                stats[mode]["sp_ok"] += 1
            if r["has_disease_label"]:
                stats[mode]["dis_n"] += 1
                pred_d = out.get("disease") or ""
                if normalize_disease_match(pred_d, r["disease"], r["species"]):
                    stats[mode]["dis_ok"] += 1
        if i % 40 == 0 or i == len(sample):
            print(f"  [PREPROC-VAL] {i}/{len(sample)} processed", flush=True)

    summary = {}
    for mode, st in stats.items():
        summary[mode] = {
            "n": st["n"],
            "species_accuracy_pct": round(st["sp_ok"] / max(1, st["n"]) * 100, 2),
            "disease_accuracy_pct": round(st["dis_ok"] / max(1, st["dis_n"]) * 100, 2),
            "mean_ms": round(float(np.mean(st["ms"])), 2),
        }
    out_p = os.path.join(STATE_DIR, "preproc_val_comparison.json")
    with open(out_p, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print("[PREPROC-VAL] Results:", json.dumps(summary, indent=2))
    return summary


def run_resumable_pipeline_eval(rows: list, tag: str, predictor, batch_save: int = 40, resume: bool = True, max_chunk: int = 0):
    ensure_state_dir()
    jsonl_path = os.path.join(STATE_DIR, f"{tag}_progress.jsonl")
    done_keys = set()
    records = []
    if resume and os.path.isfile(jsonl_path):
        with open(jsonl_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    sha = rec["sha256"]
                    if sha in done_keys:
                        continue
                    done_keys.add(sha)
                    records.append(rec)
        print(f"[{tag}] Resuming from checkpoint: {len(records)}/{len(rows)} already evaluated.")
    elif not resume and os.path.isfile(jsonl_path):
        os.remove(jsonl_path)

    lv = predictor.alt_backbone
    if lv is None or not lv.is_ready():
        from leafvision_predictor import get_alt_backbone_predictor
        lv = get_alt_backbone_predictor()
        lv.load()

    cv2.setNumThreads(1)
    try:
        import torch
        torch.set_num_threads(2)
    except Exception:
        pass

    pending = [r for r in rows if r["sha256"] not in done_keys]
    buf = []
    t_start = time.perf_counter()

    import contextlib, gc
    for idx, r in enumerate(pending, 1):
        with open(r["path"], "rb") as fh:
            raw_bytes = fh.read()

        t0 = time.perf_counter()
        with contextlib.redirect_stdout(io.StringIO()):
            pipe_out = predictor.predict(raw_bytes, filename=os.path.basename(r["path"]), skip_vision=True)
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        raw_out = (pipe_out.get("model_evidence") or {}).get("efficientnet_b0_gpu") or {}

        pred_sp = pipe_out.get("plant_name") or pipe_out.get("crop") or ""
        pred_dis = pipe_out.get("disease_name") or pipe_out.get("disease") or ""
        status = pipe_out.get("status") or ""
        diag_perf = bool(pipe_out.get("diagnosis_performed", status in ("confirmed", "likely", "Healthy")))
        root_cause = classify_failure_root_cause(r, pipe_out)

        rec = {
            "sha256": r["sha256"],
            "path": r["path"],
            "expected_species": r["species"],
            "expected_disease": r["disease"],
            "expected_disease_full": r["disease_full"],
            "expected_health": r["health_status"],
            "has_disease_label": r["has_disease_label"],
            "raw_model_species": raw_out.get("raw_species"),
            "raw_model_species_conf": raw_out.get("species_confidence"),
            "raw_model_disease": raw_out.get("disease_raw"),
            "raw_model_disease_conf": raw_out.get("disease_confidence"),
            "raw_model_health": raw_out.get("health_status"),
            "pred_species": pred_sp,
            "pred_disease": pred_dis,
            "pred_status": status,
            "pred_confidence": pipe_out.get("confidence"),
            "diagnosis_performed": diag_perf,
            "affected_area_pct": pipe_out.get("affected_area_pct"),
            "severity": pipe_out.get("severity"),
            "treatment_allowed": bool(pipe_out.get("chemical_treatments_allowed", False)),
            "has_description": bool(pipe_out.get("description")),
            "model_version": pipe_out.get("active_model_version") or pipe_out.get("model_version"),
            "latency_ms": dt_ms,
            "root_cause": root_cause,
        }
        buf.append(rec)
        records.append(rec)

        if len(buf) >= batch_save or idx == len(pending):
            with open(jsonl_path, "a", encoding="utf-8") as f:
                for b in buf:
                    f.write(json.dumps(b) + "\n")
            buf.clear()
            done_tot = len(records)
            sp_ok = sum(1 for x in records if normalize_species_match(x["pred_species"], x["expected_species"]))
            rate = idx / max(0.01, time.perf_counter() - t_start)
            print(
                f"[{tag}] Progress {done_tot}/{len(rows)} ({done_tot*100/len(rows):.1f}%) | "
                f"sp_acc={sp_ok*100/done_tot:.2f}% | {rate:.1f} img/s",
                flush=True,
            )
            gc.collect()
            if max_chunk and idx >= max_chunk and len(records) < len(rows):
                print(f"[{tag}] Chunk limit ({max_chunk}) reached cleanly; {len(rows) - len(records)} remaining.", flush=True)
                return None

    return records


def verify_http_and_camera_37_plants(val_rows: list):
    """Sends 1 representative image per trained plant to Flask test_client /predict and checks upload vs camera parity."""
    from app import app as flask_app
    from unittest.mock import patch

    by_sp = defaultdict(list)
    for r in val_rows:
        by_sp[r["species"]].append(r)

    client = flask_app.test_client()
    # Health check first
    h_resp = client.get("/health").get_json()
    http_rows = []
    parity_matches = 0
    parity_total = 0

    with patch("predictor.identify_plant_and_disease_with_vision", return_value=None):
        for sp in sorted(by_sp.keys()):
            r = by_sp[sp][0]
            with open(r["path"], "rb") as fh:
                raw = fh.read()
            up_resp = client.post(
                "/predict",
                data={"file": (io.BytesIO(raw), os.path.basename(r["path"])), "capture_mode": "upload"},
                content_type="multipart/form-data",
            )
            j_up = up_resp.get_json() or {}

            # Camera parity test on first 12 diverse crops
            parity_ok = None
            if parity_total < 12:
                cam_resp = client.post(
                    "/predict",
                    data={
                        "file": (io.BytesIO(raw), "cam0.jpg"),
                        "capture_mode": "live_camera",
                        "frames": [
                            (io.BytesIO(raw), "cam0.jpg"),
                            (io.BytesIO(raw), "cam1.jpg"),
                        ],
                    },
                    content_type="multipart/form-data",
                )
                j_cam = cam_resp.get_json() or {}
                parity_total += 1
                parity_ok = (j_up.get("crop") == j_cam.get("crop") and j_up.get("disease") == j_cam.get("disease"))
                if parity_ok:
                    parity_matches += 1

            http_rows.append({
                "expected_species": sp,
                "expected_disease": r["disease"],
                "http_status": up_resp.status_code,
                "pred_plant": j_up.get("plant_name") or j_up.get("crop"),
                "scientific_name": j_up.get("species_scientific_name") or j_up.get("scientific_name"),
                "pred_disease": j_up.get("disease_name") or j_up.get("disease"),
                "status": j_up.get("status"),
                "confidence": j_up.get("confidence"),
                "has_description": bool(j_up.get("description")),
                "has_treatment": bool(j_up.get("treatment")),
                "camera_parity_ok": parity_ok,
                "model_version": j_up.get("active_model_version") or j_up.get("model_version"),
            })
    return {
        "health": h_resp,
        "tested_species_count": len(http_rows),
        "http_200_count": sum(1 for x in http_rows if x["http_status"] == 200),
        "camera_upload_parity": f"{parity_matches}/{parity_total}",
        "per_plant_http": http_rows,
    }


def summarize_records(records: list, mapping: dict, train_counts: dict, diseases_db: dict):
    n = len(records)
    sp_ok = sum(1 for r in records if normalize_species_match(r["pred_species"], r["expected_species"]))
    dis_rows = [r for r in records if r["has_disease_label"]]
    dis_ok = sum(
        1 for r in dis_rows
        if normalize_species_match(r["pred_species"], r["expected_species"])
        and normalize_disease_match(r["pred_disease"], r["expected_disease"], r["expected_species"])
    )
    h_rows = [r for r in records if r["expected_health"] == "healthy"]
    h_ok = sum(1 for r in h_rows if r["pred_status"] == "Healthy" or "healthy" in (r["pred_disease"] or "").lower())

    false_healthy = sum(1 for r in records if r["root_cause"] == "false_healthy_on_diseased_leaf")
    false_unsup = sum(1 for r in records if r["root_cause"] == "incorrect_unsupported_warning")
    uncertain = sum(1 for r in records if r["pred_status"] == "uncertain")
    avg_ms = round(float(np.mean([r["latency_ms"] for r in records])), 2) if records else 0.0

    # Raw model accuracy too
    raw_sp_ok = sum(1 for r in records if (r.get("raw_model_species") or "").lower() == r["expected_species"].lower())
    raw_dis_ok = sum(1 for r in dis_rows if (r.get("raw_model_disease") or "").lower() == r["expected_disease_full"].lower())

    return {
        "total_images": n,
        "pipeline_species_accuracy_pct": round(sp_ok * 100 / max(1, n), 2),
        "raw_checkpoint_species_accuracy_pct": round(raw_sp_ok * 100 / max(1, n), 2),
        "pipeline_disease_accuracy_pct": round(dis_ok * 100 / max(1, len(dis_rows)), 2),
        "raw_checkpoint_disease_accuracy_pct": round(raw_dis_ok * 100 / max(1, len(dis_rows)), 2),
        "healthy_accuracy_pct": round(h_ok * 100 / max(1, len(h_rows)), 2),
        "false_healthy_count": false_healthy,
        "incorrect_unsupported_warnings": false_unsup,
        "uncertain_predictions": uncertain,
        "avg_latency_ms": avg_ms,
    }


def export_full_deliverables(records: list, http_summary: dict, baseline_path: str):
    mapping = json.load(open(MAPPING_PATH, encoding="utf-8"))
    diseases_db = json.load(open(DISEASES_PATH, encoding="utf-8"))
    train_counts = defaultdict(int)
    with open(SPLITS_PATH, "r", encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            if (row.get("split") or "").lower() == "train":
                train_counts[row.get("species") or row.get("species_label")] += 1

    # 1. PLANT_WISE_ACCURACY.csv
    by_sp = defaultdict(list)
    for r in records:
        by_sp[r["expected_species"]].append(r)

    sp_names_all = sorted(by_sp.keys())
    plant_csv = os.path.join(ROOT_DIR, "PLANT_WISE_ACCURACY.csv")
    retrain_csv = os.path.join(ROOT_DIR, "RETRAINING_REQUIRED.csv")
    retrain_rows = []
    with open(plant_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "Plant Name", "Total Tested Images", "Correct Species Predictions",
            "Correct Disease Predictions", "Wrong Predictions", "Uncertain Predictions",
            "Unsupported Predictions", "Species Accuracy (%)", "Disease Accuracy (%)",
            "Treatment Availability", "Retraining Required",
        ])
        for sp in sp_names_all:
            items = by_sp[sp]
            tot = len(items)
            c_sp = sum(1 for x in items if normalize_species_match(x["pred_species"], sp))
            dis_items = [x for x in items if x["has_disease_label"]]
            c_dis = sum(
                1 for x in dis_items
                if normalize_species_match(x["pred_species"], sp)
                and normalize_disease_match(x["pred_disease"], x["expected_disease"], sp)
            )
            unc = sum(1 for x in items if x["pred_status"] == "uncertain")
            unsup = sum(1 for x in items if x["pred_status"] == "unsupported_species")
            wrong = sum(1 for x in items if x["root_cause"] in ("wrong_species_prediction", "false_healthy_on_diseased_leaf", "false_diseased_on_healthy_leaf", "wrong_disease_within_correct_species", "false_non_plant_rejection"))
            sp_acc = round(c_sp * 100 / max(1, tot), 2)
            dis_acc = round(c_dis * 100 / max(1, len(dis_items)), 2) if dis_items else None
            has_rx = any(k.startswith(f"{sp}___") or k.startswith(f"{sp.split(' / ')[0]}___") for k in diseases_db)
            tx_avail = "Full (diseases.json + chemical/IPM)" if has_rx else ("General IPM / Management (No synthetic chemical)" if dis_items else "Species-Only (Needs disease data)")
            needs_retrain = (not dis_items) or (sp_acc < 65.0) or (train_counts[sp] < 200)
            reason = []
            if not dis_items:
                reason.append("0 disease classes/labels in training data")
            if train_counts[sp] < 200:
                reason.append(f"Low training images ({train_counts[sp]})")
            if sp_acc < 65.0:
                reason.append(f"Low test species accuracy ({sp_acc}%)")
            w.writerow([
                sp, tot, c_sp, c_dis, wrong, unc, unsup, sp_acc,
                dis_acc if dis_acc is not None else "N/A (Species-Only)",
                tx_avail, "Yes" if needs_retrain else "No",
            ])
            if needs_retrain:
                retrain_rows.append([sp, train_counts[sp], tot, sp_acc, dis_acc if dis_acc is not None else "N/A", "; ".join(reason)])

    with open(retrain_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Plant Name", "Train Images", "Test Images", "Test Species Accuracy (%)", "Test Disease Accuracy (%)", "Retraining / Data Expansion Reason"])
        w.writerows(retrain_rows)

    # 2. DISEASE_WISE_ACCURACY.csv
    by_dis = defaultdict(list)
    for r in records:
        if r["has_disease_label"]:
            by_dis[r["expected_disease_full"]].append(r)

    dis_csv = os.path.join(ROOT_DIR, "DISEASE_WISE_ACCURACY.csv")
    with open(dis_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Disease Class", "Species", "Disease", "Test Support", "Correct Raw Head", "Correct Pipeline", "Wrong", "Uncertain", "Pipeline Accuracy (%)", "Raw Head Accuracy (%)"])
        for dfull in sorted(by_dis.keys()):
            items = by_dis[dfull]
            sp, dn = [x.strip() for x in dfull.split("|", 1)]
            sup = len(items)
            c_raw = sum(1 for x in items if (x.get("raw_model_disease") or "").lower() == dfull.lower())
            c_pipe = sum(1 for x in items if normalize_species_match(x["pred_species"], sp) and normalize_disease_match(x["pred_disease"], dn, sp))
            unc = sum(1 for x in items if x["pred_status"] == "uncertain")
            wrong = sum(1 for x in items if x["root_cause"] in ("wrong_species_prediction", "false_healthy_on_diseased_leaf", "false_diseased_on_healthy_leaf", "wrong_disease_within_correct_species", "false_non_plant_rejection"))
            w.writerow([dfull, sp, dn, sup, c_raw, c_pipe, wrong, unc, round(c_pipe * 100 / max(1, sup), 2), round(c_raw * 100 / max(1, sup), 2)])

    # 3. FAILED_PREDICTIONS.csv & MODEL_INTEGRATION_FAILURES.csv
    fail_csv = os.path.join(ROOT_DIR, "FAILED_PREDICTIONS.csv")
    integ_csv = os.path.join(ROOT_DIR, "MODEL_INTEGRATION_FAILURES.csv")
    with open(fail_csv, "w", newline="", encoding="utf-8") as ff, open(integ_csv, "w", newline="", encoding="utf-8") as inf:
        fw = csv.writer(ff)
        iw = csv.writer(inf)
        hdr = ["Path", "Expected Species", "Expected Disease", "Raw Model Species", "Raw Model Disease", "Pipeline Species", "Pipeline Disease", "Status", "Confidence", "Root Cause"]
        fw.writerow(hdr)
        iw.writerow(hdr)
        for r in records:
            if r["root_cause"] != "ok":
                row_vals = [r["path"], r["expected_species"], r["expected_disease"], r.get("raw_model_species"), r.get("raw_model_disease"), r["pred_species"], r["pred_disease"], r["pred_status"], r["pred_confidence"], r["root_cause"]]
                fw.writerow(row_vals)
                if r["root_cause"] == "incorrect_unsupported_warning" or (normalize_species_match(r.get("raw_model_species"), r["expected_species"]) and not normalize_species_match(r["pred_species"], r["expected_species"])):
                    iw.writerow(row_vals)

    # 4. CONFUSION_MATRIX.png (37x37 species confusion across test set)
    sp_idx = {canon_sp(s): i for i, s in enumerate(sp_names_all)}
    cm = np.zeros((len(sp_names_all), len(sp_names_all) + 1), dtype=np.int32)
    for r in records:
        ti = sp_idx[canon_sp(r["expected_species"])]
        pi = sp_idx.get(canon_sp(r["pred_species"]), len(sp_names_all))
        cm[ti, pi] += 1
    row_sums = np.maximum(1, cm.sum(axis=1, keepdims=True))
    cm_norm = cm / row_sums
    fig, ax = plt.subplots(figsize=(18, 15))
    im = ax.imshow(cm_norm, cmap="YlGnBu", aspect="auto")
    ax.set_xticks(range(len(sp_names_all) + 1))
    ax.set_xticklabels(sp_names_all + ["Uncertain/OOD"], rotation=90, fontsize=8)
    ax.set_yticks(range(len(sp_names_all)))
    ax.set_yticklabels(sp_names_all, fontsize=8)
    ax.set_xlabel("Predicted Species")
    ax.set_ylabel("True Species")
    ax.set_title("FloraScan AI v1.1 — 37-Species Normalized Confusion Matrix (3,699 Held-Out Test Images)")
    fig.colorbar(im, ax=ax, fraction=0.025)
    plt.tight_layout()
    plt.savefig(os.path.join(ROOT_DIR, "CONFUSION_MATRIX.png"), dpi=160)
    plt.close(fig)

    # 5. BEFORE_AFTER_COMPARISON.json
    after_sum = summarize_records(records, mapping, train_counts, diseases_db)
    before_sum = json.load(open(baseline_path, encoding="utf-8")) if os.path.isfile(baseline_path) else {}
    comp = {
        "before_baseline_validation": before_sum.get("summary"),
        "before_baseline_http": before_sum.get("http"),
        "after_full_test_3699": after_sum,
        "after_http_37_plants": {
            "tested_species_count": http_summary.get("tested_species_count"),
            "http_200_count": http_summary.get("http_200_count"),
            "camera_upload_parity": http_summary.get("camera_upload_parity"),
            "unsupported_species_count": sum(1 for x in http_summary.get("per_plant_http", []) if x["status"] == "unsupported_species"),
            "health": http_summary.get("health"),
        },
    }
    with open(os.path.join(ROOT_DIR, "BEFORE_AFTER_COMPARISON.json"), "w", encoding="utf-8") as f:
        json.dump(comp, f, indent=2)
    return comp


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["baseline", "preproc-val", "full-test"], required=True)
    parser.add_argument("--val-per-species", type=int, default=8)
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--chunk-limit", type=int, default=0)
    args = parser.parse_args()

    ensure_state_dir()
    from predictor import get_predictor
    pred = get_predictor()

    if args.phase == "preproc-val":
        val_rows, miss = load_splits("validation")
        print(f"Validation rows found: {len(val_rows)} (missing files: {miss})")
        run_preproc_comparison(val_rows)
        return

    if args.phase == "baseline":
        val_rows, miss = load_splits("validation")
        sample = select_stratified_val(val_rows, per_species=args.val_per_species, seed=42)
        print(f"[BASELINE] Running unmodified pipeline on {len(sample)} stratified validation samples + 37-plant HTTP check...")
        records = run_resumable_pipeline_eval(sample, "baseline_val", pred, batch_save=30, resume=not args.no_resume)
        http_sum = verify_http_and_camera_37_plants(val_rows)
        mapping = json.load(open(MAPPING_PATH, encoding="utf-8"))
        diseases_db = json.load(open(DISEASES_PATH, encoding="utf-8"))
        summary = summarize_records(records, mapping, {}, diseases_db)
        out_p = os.path.join(STATE_DIR, "baseline_summary.json")
        with open(out_p, "w", encoding="utf-8") as f:
            json.dump({"summary": summary, "http": http_sum}, f, indent=2)
        print("[BASELINE SUMMARY]:", json.dumps(summary, indent=2))
        print("[BASELINE HTTP 37-PLANT UNSUPPORTED COUNT]:", sum(1 for x in http_sum["per_plant_http"] if x["status"] == "unsupported_species"), "/", http_sum["tested_species_count"])
        return

    if args.phase == "full-test":
        import faulthandler, gc
        faulthandler.enable()
        test_rows, miss = load_splits("test")
        val_rows, _ = load_splits("validation")
        print(f"[FULL-TEST] Evaluating ALL {len(test_rows)} held-out test images (missing files: {miss})...")
        records = run_resumable_pipeline_eval(
            test_rows, "full_test_3699", pred, batch_save=10, resume=not args.no_resume, max_chunk=args.chunk_limit
        )
        if records is None:
            sys.exit(42)
        gc.collect()
        http_sum = verify_http_and_camera_37_plants(val_rows)
        comp = export_full_deliverables(records, http_sum, os.path.join(STATE_DIR, "baseline_summary.json"))
        print("[FULL-TEST COMPLETE]:", json.dumps(comp, indent=2))


if __name__ == "__main__":
    main()
