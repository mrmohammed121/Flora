# FloraScan AI — Phase N (`v1.3`) Completion Report

## 1. Overview & Artifacts

- **Active Model Version:** `FloraScan-Alt-efficientnet_b0-FullGPU-v1.3-Expanded` (`BSD-3-Clause`, `torchvision` EfficientNet-B0 backbone)
- **Classes & Dataset Split (`incremental_v13_splits.jsonl`):**
  - `37,127` total images (`26,063` train / `4,633` validation / `6,431` held-out test)
  - `41` species logits (`40` cultivated/medicinal/ornamental plants + `1` `Background`)
  - `127` condition classes (preserves indices `0..97` from `v1.2`; adds `Coconut`, `Guava`, `Papaya`, `Banana`, `Neem`, `Mango | Gall Midge`, `Mango | Cutting Weevil`)
  - `3` health states (`background`, `diseased`, `healthy`)
- **Saved Checkpoints & Rollback Preservation:**
  - `plant_disease_system/models/alt_backbone_efficientnet_b0_v13_expanded.pth` — `19,395,947` bytes (`sha256=19c45993e81d4ba9e84de6597dbfd10b530953b76f9524a208c4850e960ee6bc`)
  - `plant_disease_system/models/alt_backbone_efficientnet_b0_v13_expanded.scripted.pt` — `19,824,732` bytes (`sha256=d6af601b2556a426c750578fe4add39284e025801a32c6b5240bf3f9a462967e`, `max_err=0.00e+00`)
  - Preserved untouched for rollback:
    - `v1.2-Mango`: `plant_disease_system/models/alt_backbone_efficientnet_b0_v12_mango.pth` (`19,320,966` bytes, `sha256=e4bdcc49da7d3dd9b0a373e883e0bdbeac857d5c3a03929f53aad0a164cf75d7`)
    - `v1.1`: `plant_disease_system/models/alt_backbone_efficientnet_b0.pth` (`19,306,428` bytes, `sha256=97db2e16baa0f4c62f27ea60ff524db1f4cca28da160a5a32cb130fe8aec31c5`)
    - `v1.2` mapping: `plant_disease_system/leafvision_class_mapping.json`

---

## 2. Google Colab T4 Training Summary

Recovered OpenCode's Epoch 8 resume state (`va_loss=2.2907`, `va_sp_acc=90.22%`, `va_dis_acc=84.16%`, `no_imp=0`), resumed training on free Tesla T4 (`florascan-v13`) through Epoch 13, and released the Colab runtime (`Active assignments: 0`).

- **Epochs 9–13:**
  - `Epoch 09/16`: `tr_loss=1.2170 | va_loss=2.3253 | va_sp_acc=90.24% | va_dis_acc=83.90%`
  - `Epoch 10/16`: `tr_loss=1.2113 | va_loss=2.3302 | va_sp_acc=90.33% | va_dis_acc=83.37%`
  - `Epoch 11/16`: `tr_loss=1.2014 | va_loss=2.3338 | va_sp_acc=90.07% | va_dis_acc=83.70%`
  - `Epoch 12/16`: `tr_loss=1.1885 | va_loss=2.3200 | va_sp_acc=90.14% | va_dis_acc=84.12%`
  - `Epoch 13/16`: `tr_loss=1.1822 | va_loss=2.3083 | va_sp_acc=90.16% | va_dis_acc=84.38%` (`Early stopping at epoch 13`; best epoch retained: **Epoch 8**, `va_loss=2.2907`)
- **Calibration Bug Fixed (`plant_disease_system/train_v13_colab.py`):**
  - Switched `run_eval` from `@torch.inference_mode()` to `@torch.no_grad()` and cloned `logits` / `y` inside `fit_temp` so L-BFGS temperature optimization works without `RuntimeError: Inference tensors cannot be saved for backward`.
- **Calibrated Parameters (`plant_disease_system/reports/v13_metrics.json`):**
  - `species_temperature = 0.8053`
  - `disease_temperature = 0.8563`
  - `ood_cosine_threshold = 0.5091`

---

## 3. Independent Held-Out Evaluation (`v1.2` vs `v1.3`)

From `plant_disease_system/reports/phase5_v13_vs_v12_eval.json` (`evaluate_phase5_v13.py` on CPU, `test_n=6,431`, `missing_paths=0`):

| Metric | `v1.2` | `v1.3` | Change |
| :--- | :---: | :---: | :---: |
| Overall Species Accuracy (`n=6,431`) | `52.71%` | **`86.80%`** | `+34.09 pp` |
| Base-Species Accuracy (`species_accuracy_base_classes`) | `71.44%` | **`86.80%`** | `+15.36 pp` |
| Real-World `PlantWild_v2` Species Acc (`n=3,506`) | `76.55%` | **`77.50%`** | `+0.95 pp` |
| Real-World `PlantWild_v2` Disease Acc (`n=3,506`) | `66.69%` | **`67.34%`** | `+0.65 pp` |
| Non-PlantVillage Species Acc (`n=6,336`) | `52.18%` | **`86.79%`** | `+34.61 pp` |
| High-Conf Wrong Species Rate (`>=80%`) | `9.73%` | **`2.80%`** | `-6.93 pp` |
| Uncertain Species Rate | `32.56%` | **`14.27%`** | `-18.29 pp` |
| Masked Disease Accuracy | `70.84%` (`n=4,064`) | **`78.83%`** (`n=6,333`) | `+7.99 pp` |
| False-Healthy Rate (on diseased leaves) | `25.87%` | **`4.42%`** | `-21.45 pp` |
| Pest Identification Accuracy (`n=476`) | `N/A` | **`90.76%`** | New |
| New `v1.3` Class Disease/Pest Accuracy | `N/A` | **`92.07%`** | New |
| Upload vs Camera Species Agreement (`n=160`) | `95.00%` | **`95.00%`** | Preserved |
| Upload vs Camera Disease Agreement (`n=160`) | `91.87%` | **`93.13%`** | `+1.26 pp` |
| 3-Frame Burst vs Upload Agreement (`n=160`) | `N/A` | **`96.25%` sp / `94.37%` dis** | New |
| Mean CPU Inference Latency (`n=160`) | `22.13 ms` | **`23.70 ms`** | `+1.57 ms` |

- **New Per-Class Held-Out Highlights (`v13_metrics.json`):**
  - `Mango | Cutting Weevil`: `F1 = 1.0000` (`n=76`), `Mango | Gall Midge`: `F1 = 1.0000` (`n=75`), `mango_false_healthy_rate = 0.0`
  - `Coconut` species accuracy `100.0%` (`n=866`), all 5 Coconut diseases `F1 >= 0.9980`
  - `Guava` species accuracy `99.67%` (`n=301`), `Guava | Pest Damage` `F1 = 0.9412` (`n=113`)
  - `Papaya` species accuracy `99.81%` (`n=519`), `Papaya | Mealybug` `F1 = 0.9455`, `Papaya | Leaf Curl` `F1 = 0.9381`
  - `Banana`: `Pestalotiopsis` `F1 = 0.9474`, `Cordana Leaf Spot` `F1 = 0.8148`, `Sigatoka Leaf Spot` `F1 = 0.8000`
  - `Neem`: `Dieback` `F1 = 1.0000`, `Alternaria Leaf Spot` `F1 = 0.8966`, `Leaf Miners` `F1 = 0.8451`
- **External `C:\Users\abhis\Downloads\mangooo.webp` Probe:**
  - Raw offline CNN (`evaluate_phase5_v13.py`): `v1.2` misclassified it as `Cherry | Cherry Leaf Spot` (`is_ood=False`, `cos=0.5059 >= 0.4846`); `v1.3` safely rejects it as OOD (`cos=0.4997 < 0.5091`, `is_ood=True`, `disease=null`) instead of issuing a false diagnosis.

---

## 4. Backend Integration Changes

- `plant_disease_system/leafvision_config.json`: Activated `models/alt_backbone_efficientnet_b0_v13_expanded.pth`, `leafvision_class_mapping_v13.json`, and `reports/incremental_v13_splits.jsonl`.
- `plant_disease_system/build_scripted_models.py`: Added `alt_backbone_efficientnet_b0_v13_expanded.pth` and generated `alt_backbone_efficientnet_b0_v13_expanded.scripted.pt` (`max_err=0.00e+00`).
- `plant_disease_system/leafvision_predictor.py`: Added `strong_foliage_match` check (`primary_sp != "Background"`, `health_pred != "background"`, `primary_sp_conf >= 0.85`, `cos_sim >= max(0.38, ood_thr - 0.12)`) so wild-background field leaves like iNaturalist `Neem` (`97.14%` confidence, `cos=0.4324`) are not falsely flagged OOD while `Background` and synthetic OOD (`gray`, `noise`, `blue`) remain rejected (`sp=Background`).
- `plant_disease_system/predictor.py`: Aligned `_alt_probe_authoritative` and `v2_probe` routing with `in_distribution` so wild-background `v1.3` leaves do not fall back into the legacy 17-class `v1` Rose/Citrus classifier.
- `plant_disease_system/recommendations.py`: Improved the fallback healthy-class description so `* | Healthy` classes without dedicated `DISEASE_DESCRIPTIONS` keys no longer render `"Healthy <Crop> affecting <Crop> foliage."`.
- Updated `test_leafvision.py`, `test_parsing_and_parity.py`, and `test_diagnostic_accuracy_regression.py` to match the verified `v1.3` registry (`40` plant species / `127` classes; `Neem` with trained diseases/pests; `Hibiscus` remaining `species_only`).

---

## 5. Verification Results

- **Python Regression Suites (all passed after final edit):**
  - `python plant_disease_system\test_leafvision.py`: `Ran 5 tests in 1.720s` — `OK`
  - `python plant_disease_system\test_parsing_and_parity.py`: `Ran 13 tests` — `OK`
  - `python plant_disease_system\test_diagnostic_accuracy_regression.py`: `Ran 24 tests in 21.363s` — `OK`
  - `python plant_disease_system\test_pipeline.py`: `5/5` passed (`ALL 5 RIGOROUS VERIFICATION TESTS PASSED WITH 100% SPEC COMPLIANCE`)
- **Frontend Production Build:**
  - `npm run build`: `vite v5.4.21` built in `4.73s` (`✓ 2554 modules transformed`).
- **Live Local Servers & HTTP `/predict` (`plant_disease_system/reports/phaseN_live_e2e_check.json`):**
  - Vite dev server `http://127.0.0.1:5173/` -> `HTTP 200`
  - Flask `http://127.0.0.1:5000/health` (`PID 11088`, `DISABLE_V2_MODEL=1`, `FLORASCAN_ENABLE_ALT_BACKBONE=1`) -> `supported_species_count: 40`, `supported_disease_classes_count: 127`, `/api/crops` returns `40` crops (excluding `All`).
  - **Flask Memory Usage (Windows Working Set):** Idle `344.91 MB` (`peak: 354.96 MB`), Peak after predictions & 3-frame bursts `423.05 MB` (`peak: 442.92 MB`) — fits inside Render's `512 MB` limit.
  - **Sample Live Predictions:**
    - `Mango | Gall Midge` (upload): `crop="Mango"`, `disease="Gall Midge"`, `status="confirmed"`, `confidence=98.16%`, `condition_category="pest_damage"`, `pest_detected=true`, `chemical_allowed=false`, `affected_area_pct=7.27%`
    - `Mango | Gall Midge` (`live_camera` burst): `crop="Mango"`, `disease="Gall Midge"`, `status="confirmed"`, `confidence=98.24%`, `condition_category="pest_damage"`
    - `Guava | Pest Damage`: `crop="Guava"`, `disease="Pest Damage"`, `status="confirmed"`, `confidence=92.55%`, `condition_category="pest_damage"`, `pest_detected=true`, `chemical_allowed=false`
    - `Neem | Leaf Miners`: `crop="Neem"`, `disease="Leaf Miners"`, `status="likely"`, `confidence=79.53%`, `condition_category="pest_damage"`, `pest_detected=true`, `chemical_allowed=false`
    - `Papaya | Ringspot`: `crop="Papaya"`, `disease="Ringspot"`, `status="confirmed"`, `confidence=93.42%`, `condition_category="plant_disease"`
    - `Banana | Sigatoka`: `crop="Banana"`, `disease="Sigatoka Leaf Spot"`, `status="confirmed"`, `confidence=93.71%`, `condition_category="plant_disease"`, `affected_area_pct=29.63%`
    - `Rose | Black Spot`: `crop="Rose"`, `disease="Black Spot"`, `status="confirmed"`, `confidence=99.61%`, `condition_category="plant_disease"`, `chemical_allowed=true`
    - `Background`: `crop="No Plant Detected"`, `status="non_plant"`, `is_ood=true`, `chemical_treatments_allowed=false`
    - `mangooo.webp` (external, upload): `crop="Mango"`, `status="uncertain"`, `disease="Unable to confirm disease"`, `confidence=42.21%`, `chemical_allowed=false`, `affected_area_pct=3.01%`
    - `mangooo.webp` (external, `live_camera` burst): `crop="Uncertain Plant"`, `status="uncertain"`, `disease="Unable to confirm plant species"`

---

## 6. Remaining Limitations & Git/Deploy Status

- `mangooo.webp` shows hand-held wild Mango gall-midge damage outside MangoLeafBD's clean single-leaf studio domain; `v1.3` safely avoids `Cherry Leaf Spot` misdiagnosis (`v1.2`), identifying `Mango` on upload via Gemini + CNN, while automated `Gall Midge` confirmation on noisy multi-object field photos remains uncertain until in-the-wild gall-midge samples are added.
- `Mango | Cutting Weevil` sample triggered `insufficient_quality` on upload due to low source image blur/resolution; `Coconut | Bud Rot` whole-palm sample returned `identification_only` (`Whole Plant View`) per scope gating.
- Per instructions, **no Git commit, GitHub push, Render deploy, or Vercel deploy was executed**. Both `http://127.0.0.1:5173/` and `http://127.0.0.1:5000/` remain running locally for testing.
