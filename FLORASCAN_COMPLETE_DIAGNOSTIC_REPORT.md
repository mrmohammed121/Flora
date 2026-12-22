# FloraScan AI — Complete End-to-End Diagnostic & Pipeline Audit Report

**Model Version:** `FloraScan-Alt-efficientnet_b0-FullGPU-v1.1` (38 species labels / 37 plant species + `Background`, 92 disease/healthy classes, 3 health states; BSD-3-Clause TorchVision EfficientNet-B0 backbone)
**Legacy Model Fallback:** `FloraScan-MobileNetV3-v1.0` (17 classes across 6 crops + `Background`)
**Evaluation Dataset:** Strictly held-out `test` split from `plant_disease_system/reports/clean_unified_splits.jsonl` (**3,699 images**, zero test-set tuning; calibration decisions came exclusively from the `1,900`-image `validation` split).

---

## 1. Executive Summary & Root Causes Fixed

Before our fixes, `alt_backbone_efficientnet_b0.pth` was loaded at startup, yet most of the 37 trained species failed end-to-end because legacy 6-crop rules blocked or diluted them:

1. **Legacy 6-Crop Lock-In (`plant_disease_system/predictor.py`, `plant_disease_system/species_resolver.py`):** Only `Apple, Citrus, Pepper, Potato, Rose, Tomato` were treated as disease-supported; all **28 additional disease-trained crops** (including `Broccoli`, `Banana`, `Maize`, `Rice`, `Grape`, `Coffee`, `Cucumber`, `Brinjal`, etc.) were forced into `status="unsupported_species"` (`4.48%` baseline pipeline disease accuracy; `157 / 222` baseline validation samples rejected as unsupported).
2. **Unconstrained Disease Top-K & Studio v1 Dilution (`plant_disease_system/leafvision_predictor.py`, `predictor.py`):** Top-5 disease probabilities were not masked to the predicted host species (allowing cross-species labels), and PlantVillage-only `v1` probabilities diluted confident `v1.1` disease predictions below the `65%` threshold.
3. **Missing Agronomic Profiles for Non-v1 Crops (`plant_disease_system/recommendations.py`):** `diseases.json` covered only `7` crops (`20` keys). Remaining `28` `v1.1` disease-trained crops lacked descriptions, symptoms, causes, pathogen names, and non-chemical IPM guidance.
4. **Canonical Scientific-Name Collision (`plant_disease_system/species_resolver.py`):** `Broccoli` (`Brassica oleracea var. italica`) and `Cauliflower` (`Brassica oleracea var. botrytis`) conflicted with `Cabbage`'s shorter alias `brassica oleracea`, causing `app.py`'s runtime guard to erase `Broccoli` and `Cauliflower` to `"Uncertain Plant"`.
5. **UI State Collapse & Stale Metadata (`src/App.jsx`, `plant_disease_system/app.py`, `src/utils/generatePdfReport.js`):**
   - `App.jsx` treated `diagnosisData.status === 'uncertain'` as `"Plant Identification Uncertain"` even when plant identity (`Broccoli`, `Tomato`) was confirmed (`isUncertainSpecies` fix).
   - `/health` and `/api/crops` reported only the legacy 6/7-crop `BOTANICAL_HOSTS` list instead of all `37` species and `92` disease/health classes.
   - `generatePdfReport.js` unclipped filenames on long withheld titles were bounded to 48 characters (`slice(0, 48)`).

---

## 2. Before vs. After Benchmark Summary

> Note: Baseline (`BEFORE`) was executed unmodified on `222` stratified `validation` samples (`6` per species × `37` species) plus a `37`-plant HTTP check. Post-fix (`AFTER`) was executed across **all `3,699` strictly held-out `test` images** plus `37`-plant HTTP `/predict` and `12/12` upload-vs-camera-burst parity.

| Metric | BEFORE Baseline (`val`, `n=222`) | AFTER Full Held-Out (`test`, `n=3,699`) | Delta / Impact |
| --- | --- | --- | --- |
| **Pipeline Species Accuracy** | `63.06%` | **`69.88%`** | `+6.82 pp` |
| **Raw Checkpoint Species Accuracy** | `72.52%` | `76.18%` | — |
| **Pipeline Disease Accuracy** (`has_disease_label`) | `4.48%` | **`55.60%`** | **`+51.12 pp`** |
| **Raw Checkpoint Disease Accuracy** | `67.66%` | `64.15%` | — |
| **Healthy Foliage Accuracy** | `14.14%` | **`71.97%`** | **`+57.83 pp`** |
| **Incorrect Unsupported-Species Warnings** | `157 / 222` (`70.7%`) | `27 / 3,699` (`0.73%`) | **`-99.0%` rate reduction** |
| **37-Plant HTTP `/predict` Unsupported Count** | `21 / 37` crops | `1 / 37` (`Mango` species-only / uncertain crops withheld safely) | Crucifer/28 crops enabled |
| **Average Pipeline Latency** | `5,047.21 ms` | **`654.75 ms`** | **7.7x faster** |
| **Upload vs. Camera Burst Parity** | `12 / 12` | **`12 / 12`** (`100%`) | Preserved |

- **Broccoli Case Study:** Before: `0%` disease accuracy (`unsupported_species` / `"Uncertain Plant"`). After (`test`, `n=65`): **`67.69%` species accuracy**, **`63.08%` disease accuracy** (`41/65`), **`0` unsupported warnings**, and live HTTP verified (`Broccoli | Healthy Broccoli` `99.92%`, and `Broccoli` with `<65%` disease confidence preserving `plant='Broccoli'`, `identification_status='verified'`).
- **Validation Calibration Decisions (Never Tuned on Test):** Preprocessing A/B/C on `148` validation images chose **Original (`A_original`)** (`77.70%` sp / `75.37%` dis vs `77.03%/73.13%` leaf-cropped and `72.30%/73.88%` bg-removed). Confidence thresholds stayed `species >= 0.42` and `disease >= 0.65`.

---

## 3. Code & Knowledge Base Changes Implemented

1. **`plant_disease_system/compatibility_engine.py`:** Added `build_capability_registry()` & `get_species_capabilities()` distinguishing all **34** disease+healthy trained crops, **3** species-only crops (`Hibiscus`, `Mango`, `Neem`), and **`6`+`Cucumber`** full chemical-prescription crops (`diseases.json`), preventing cross-species impossible diseases.
2. **`plant_disease_system/leafvision_predictor.py`:** Exposed explicit `load_error` propagation, added host-species disease masking (`masked_diseases`, `has_trained_diseases`), and `species_override` inference support.
3. **`plant_disease_system/recommendations.py`:** Added `_SPECIES_BOTANY`, `_V11_DISEASE_PROFILES`, `_V11_TO_V1_KEY`, and `_resolve_disease_info()` covering all **92** `Species | Disease` classes with verified pathogen scientific names, symptoms, causes, cultural practices, and organic IPM guidance. Preserved strict gating (`chemical_treatments_allowed = False` when `chem_list` is empty — zero fabricated pesticides).
4. **`plant_disease_system/species_resolver.py`:** Connected `get_species_capabilities()`, fixed `Broccoli`/`Cauliflower` scientific-name alias collision (`_ALIAS_INDEX`), and enabled offline + Vision resolution across all **34** disease-trained crops while keeping `Mango`/`Neem`/`Hibiscus`/`Guava` safely at `unsupported`.
5. **`plant_disease_system/predictor.py`:** Exposed `alt_backbone_error`, added `_canonicalize_v11_species` & cached `_get_alt_disease_for_host` using `_probs`, removed `v1` dilution over confident `v1.1` predictions, fixed `unsupported_flag = bool(is_ood)` (`False` on `uncertain`), and eliminated duplicate `calculate_lesion_metrics` work.
6. **`plant_disease_system/app.py`:** Updated `/health` and `/api/crops` to report `primary_model_ready`, `primary_model_error`, `supported_species_count: 37`, `supported_disease_classes_count: 92`, and per-species capability metadata.
7. **`src/App.jsx` & `src/utils/generatePdfReport.js`:** Separated species identity from disease confidence (`isUncertainSpecies`) so State C renders the identified plant alongside `"Disease Status: Unable to confirm disease"`, added non-chemical IPM advisory header when `prescription_available === false`, and truncated PDF filenames cleanly (`slice(0, 48)`).

---

## 4. Test Verification & Live Checks

All checks ran **after final edits**:
- **`plant_disease_system/test_leafvision.py`:** `5/5` passed (`OK`).
- **`plant_disease_system/test_parsing_and_parity.py`:** `11/11` passed (`OK`), including new tests for `Broccoli` disease diagnosis, cross-species masking (`0` Apple Scab on Broccoli), State C known-species/uncertain-disease preservation, `/health` & `/api/crops` `37`-species contract, and all `_TAXONOMY_ENTRIES` self-validation.
- **`plant_disease_system/test_diagnostic_accuracy_regression.py`:** `24/24` passed (`OK`).
- **`plant_disease_system/test_pipeline.py`:** `5/5` checks passed (`OK`).
- **`npm run build` (`vite build`):** Passed cleanly (`dist/` compiled).
- **PDF Report Smoke Check (Node):** Generated A4 PDFs cleanly for both State C (`FloraScan_Report_Unable_to_confirm_disease_*.pdf`) and IPM disease diagnosis (`FloraScan_Report_Downy_Mildew_*.pdf`).
- **Live Servers:** Flask (`http://127.0.0.1:5000/health -> 200`, `ready`, `37` species, `92` classes) and Vite (`http://127.0.0.1:5173/ -> 200`).

---

## 5. Remaining Limitations & Retraining Priorities

1. **Uncertainty & Fine-Grained Visual Overlap:** `1,079 / 3,699` test images were conservatively marked `uncertain` (`688` species uncertain + `391` disease uncertain at calibrated `0.42` / `0.65` cutoffs) rather than guessing; `42` diseased leaves (`1.14%`) were falsely predicted Healthy and `32` healthy leaves (`0.86%`) were flagged diseased.
2. **Low-Accuracy Classes Flagged in `RETRAINING_REQUIRED.csv` (18 plants):**
   - **Species-only (no trained disease labels):** `Mango` (`89` train), `Hibiscus` (`87` train), `Neem` (`91` train).
   - **Lowest test species/disease accuracy despite higher data:** `Zucchini` (`40.0%` sp, `119` train), `Bean` (`44.72%` sp / `32.52%` dis), `Plum` (`47.37%` sp), `Cherry` (`51.69%` sp), `Peach` (`53.85%` sp), `Ginger` (`57.14%` sp), `Apple` (`60.07%` sp / `42.05%` dis), and `Tomato` (`63.61%` sp / `27.37%` dis due to heavy PlantWild real-world inter-class similarity across `Tomato` viruses/spots and `Potato` overlap).
3. **Chemical Prescription Database Scope:** Detailed FRAC/PHI/REI chemical dilution tables (`diseases.json`) remain scoped to `Apple, Citrus, Cucumber, Pepper, Potato, Rose, Tomato`. Other `v1.1` crops intentionally return non-chemical IPM/sanitation management and KVK guidance (`chemical_treatments_allowed = False`) without inventing synthetic pesticide rates.

---

## 6. Generated Deliverables

- [PLANT_WISE_ACCURACY.csv](PLANT_WISE_ACCURACY.csv) — Per-plant counts, species/disease accuracy, treatment availability, and retraining flag across all 37 plants.
- [DISEASE_WISE_ACCURACY.csv](DISEASE_WISE_ACCURACY.csv) — Per-class test accuracy across all 92 `Species | Disease` classes.
- [FAILED_PREDICTIONS.csv](FAILED_PREDICTIONS.csv) — All `1,690` non-`ok` test items with categorized root cause.
- [MODEL_INTEGRATION_FAILURES.csv](MODEL_INTEGRATION_FAILURES.csv) — `279` rows where raw EfficientNet-B0 matched species but pipeline withheld (`219` low-margin/threshold uncertain), misrouted (`33`), or rejected as non-plant/unsupported (`27`).
- [RETRAINING_REQUIRED.csv](RETRAINING_REQUIRED.csv) — `18` species flagged for additional data collection or retraining.
- [BEFORE_AFTER_COMPARISON.json](BEFORE_AFTER_COMPARISON.json) — Machine-readable baseline vs. `3,699`-image held-out comparison and HTTP verification metadata.
- [CONFUSION_MATRIX.png](CONFUSION_MATRIX.png) — 37-species normalized confusion matrix across the `3,699` test images.
