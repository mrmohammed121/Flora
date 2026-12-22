# FloraScan AI — Phase 8 GPU Model Integration Report

**Date:** 2026-12-19
**Integrated Model:** `FloraScan-Alt-efficientnet_b0-FullGPU-v1.1` (BSD-3-Clause TorchVision `EfficientNet-B0`, 25-epoch T4 GPU fine-tuned)
**Activation Status:** **Enabled locally** via `"enable_alt_backbone": true` in [leafvision_config.json](file:///c:/Users/abhis/Downloads/WDC/plant_disease_system/leafvision_config.json) (instant rollback via `FLORASCAN_ENABLE_ALT_BACKBONE=0` or `"enable_alt_backbone": false`).

---

## 1. Checkpoint Verification, Backup & Files Modified

- **Backup Created:** Earlier CPU pilot weights backed up to `plant_disease_system/models/backups/alt_backbone_efficientnet_b0_cpu_pilot_bak.pth` (`19,323,104` bytes, `sha256: e410406785026e4e`).
- **Installed GPU Checkpoint:** [alt_backbone_efficientnet_b0.pth](file:///c:/Users/abhis/Downloads/WDC/plant_disease_system/models/alt_backbone_efficientnet_b0.pth) (`19,306,428` bytes, `sha256: 97db2e16baa0f4c6`).
- **Installed Evaluation Report:** [full_model_eval_report.json](file:///c:/Users/abhis/Downloads/WDC/plant_disease_system/reports/full_model_eval_report.json) (`4,035` bytes, `sha256: bb45e65ac1353382`).
- **Integrity Verified:** Loaded cleanly on CPU with `torch.load(..., weights_only=True)` and `strict=True`; exact match confirmed across all `38` species, `92` diseases, `3` health states, `(38, 512)` cosine prototypes, `preset='imagenet'`, `T_sp=0.9169`, `T_dis=0.9464`, and `ood_cosine_threshold=0.4882`. Zero un-licensed `LABA-SNU/LeafVision` assets used.

### Files Modified
1. [leafvision_predictor.py](file:///c:/Users/abhis/Downloads/WDC/plant_disease_system/leafvision_predictor.py) — Reads `ckpt["model_version"]` (`FloraScan-Alt-efficientnet_b0-FullGPU-v1.1`) and emits `raw_species`, `is_v1_disease_host`, and `in_distribution` fields for clean integration.
2. [predictor.py](file:///c:/Users/abhis/Downloads/WDC/plant_disease_system/predictor.py) — Upgrades the active 38-species CNN probe cleanly when `alt_probe` is confident (`>=0.45`, in-distribution) while preserving `FloraScan-v2` fallback when `alt_probe` is uncertain, and attaches `model_evidence.efficientnet_b0_gpu` in `predict()`.
3. [leafvision_config.json](file:///c:/Users/abhis/Downloads/WDC/plant_disease_system/leafvision_config.json) — Enabled `"enable_alt_backbone": true` after passing all benchmark & regression gates.
4. [test_leafvision.py](file:///c:/Users/abhis/Downloads/WDC/plant_disease_system/test_leafvision.py) — Updated `test_02` to validate boolean flag schema alongside rollback tests (`test_05`).

*(No changes made to React frontend UI, Neon PostgreSQL schema, authentication, Krishi Sakha chatbot, Tank Calculator, PDF generator, or Render/Vercel deployment configs.)*

---

## 2. Actual Quantitative Benchmark Results (`554` Shared Held-Out Test Images + Full `3,699`)

Evaluated locally on CPU over the **identical `554`-image shared zero-leak test slice** ([phase8_model_comparison.json](file:///c:/Users/abhis/Downloads/WDC/plant_disease_system/reports/phase8_model_comparison.json)) and full `3,699`-image split:

| Metric | MobileNetV3-v1 | FloraScan-v2 (GPU) | ResNet-18 (CPU Pilot) | EfficientNet-B0 (CPU Pilot) | **EfficientNet-B0 FullGPU-v1.1 (554 Shared)** | **FullGPU-v1.1 (`3,699` Test)** |
|---|---:|---:|---:|---:|---:|---:|
| **Species Top-1** | 5.96% *(6 crops: 36.67%)* | 56.32% | 52.35% | 62.27% | **73.83%** *(+17.51% vs v2)* | **76.26%** |
| **Species Top-3** | *N/A* | 75.27% | 74.01% | 79.78% | **88.09%** | **90.59%** |
| **Species Macro F1** | 3.07% | 56.38% | 52.22% | 60.45% | **71.96%** | **72.32%** |
| **Wild Species Top-1** | *Forced* | 56.17% | 52.49% | 62.43% | **74.03%** | *—* |
| **Controlled Species Top-1** | *Limited* | 63.64% | 45.45% | 54.55% | **63.64%** | *—* |
| **Disease Top-1** | *N/A (17-cls)* | 48.10% | 47.49% | 53.71% | **69.54%** *(+21.44% vs v2, `n=499`)* | **68.12%** *(`n=3,601`)* |
| **Disease Top-3** | *N/A* | 65.33% | 65.93% | 71.34% | **83.77%** | **85.67%** |
| **Disease Macro F1** | *N/A* | 39.81% | 34.88% | 37.21% | **59.97%** | **63.92%** |
| **Health Top-1 (`3-cls`)** | *N/A* | *N/A* | 85.37% | 85.77% | **89.78%** | **91.92%** |
| **Species Low-Conf (`<45%`)** | 38.81% (`<75%`) | 39.17% | 46.21% | 33.21% | **14.98%** *(-24.19% vs v2)* | *—* |
| **Disease Low-Conf (`<45%`)** | *N/A* | 50.90% | 52.51% | 42.69% | **21.44%** *(-29.46% vs v2)* | *—* |
| **Incorrect High-Conf (`>=80%`)** | 49.46% | 1.44% Sp / 1.80% Dis | 0.90% Sp / 1.60% Dis | 2.17% Sp / 2.40% Dis | 3.97% Sp / 4.21% Dis | *—* |
| **Disease ECE (After Cal)** | *Uncalibrated* | 0.0541 | 0.0528 | 0.0520 | **0.0252** | *—* |
| **Warm CPU Latency (1 img)** | 38.33 ms | 42.95 ms | 29.39 ms | 42.87 ms | **17.91 ms** | *—* |

---

## 3. Tomato / Potato Confusion & Spot-Check Analysis

- **Tomato ↔ Potato Confusion Fixed on 554-Image Benchmark:**
  - Pilot `EfficientNet-B0`: `Tomato 6/15` (`2 -> Potato`), `Potato 8/15` (`1 -> Tomato`).
  - **`FullGPU-v1.1`:** `Tomato 11/15` (**`0` misclassified as Potato**), `Potato 12/15` (**`0` misclassified as Tomato**).
- **Direct Spot Predictions (`AltBackbonePredictor`):**
  - `Healthy Rose` → `Rose (73.42%) | Healthy (82.63%) | health=healthy (99.72%)` *(previously misclassified as Strawberry in CPU pilot)*
  - `Rose Black Spot` → `Rose (95.81%) | Black Spot (97.72%) | health=diseased (99.94%)`
  - `Tomato Early Blight` → `Tomato (92.44%) | Early Blight (57.48%) | health=diseased (99.76%)` *(previously misclassified as Potato Late Blight in CPU pilot)*
  - `Apple Scab` → `Apple (98.94%) | Apple Scab (90.04%) | health=diseased (98.88%)`
  - `Citrus HLB` → `Citrus (97.17%) | Citrus Greening (HLB) (96.43%) | health=diseased (99.94%)`
  - `Background` → `Uncertain Plant | ood=True | health=background (100.0%)`

---

## 4. Remaining Limitations & Issues

1. **Botanical Cultivar / Sibling-Taxon Confusions:** Remaining top error pairs on the `554` test split are botanical close relatives: `Zucchini -> Squash (4)` (both *Cucurbita pepo*), `Bean -> Soybean (3)` (Fabaceae), `Broccoli -> Cabbage (3)` / `Cauliflower (3)` (*Brassica oleracea* cultivars), `Ginger -> Maize (3)`, and `Rose -> Apple (3)` (Rosaceae).
2. **Low-Confidence Species-Only Pilot Leaves (`Mango`, `Neem`, `Hibiscus`):** Individual wild test samples like `Wild Mango` (`Cherry 0.3327`) and `Wild Neem` (`Mango 0.4113`) scored **below `0.42`** (`species_uncertain=True`). Because `predictor.py` only allows `v1.1` to lead when `species_confidence >= 0.45`, FloraScan preserves Gemini Vision + `v2` species identification rather than forcing low-confidence mistakes.
3. **Incorrect High-Confidence Rate Trade-off:** Raising accuracy and sharpening logits reduced low-confidence `<45%` predictions by `~24%`, while lifting `>=80%` error rate from `1.44% (v2)` to `3.97%` (species) / `4.21%` (disease). Cross-model agreement with Gemini Vision remains active in `species_resolver.py` as a safety gate.
4. **Deployment Footprint Requirement:** Loading `florascan_model.pth` (`4.45 MB`), `florascan_v2_multitask.pth` (`5.02 MB`), and `alt_backbone_efficientnet_b0.pth` (`19.31 MB`) simultaneously requires ~`30 MB` disk (`*.pth` currently gitignored). Monitor RAM usage on Render's `512 MB` free tier before enabling `enable_alt_backbone: true` in cloud production.
