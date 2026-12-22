# FloraScan AI — Phase 9 Production Readiness Audit Report

**Audit Date:** 2026-12-19
**Target Model Version:** `FloraScan-Alt-efficientnet_b0-FullGPU-v1.1`
**Checkpoint Path:** `plant_disease_system/models/alt_backbone_efficientnet_b0.pth`
**Checkpoint Size / SHA-256:** `19,306,428` bytes (`19.31 MB`) / `97DB2E16BAA0F4C62F27EA60FF524DB1F4CCA28DA160A5A32CB130FE8AEC31C5`
**Overall Cloud Deployment Verdict:** **FAIL (Deploy Blocked Until Checkpoint/Code Tracked & Render 512 MB Margin Addressed)** — Local runtime and all post-fix test suites pass, but 1 critical Git/deployment blocker and 1 Render 512 MB memory risk must be resolved before pushing to GitHub/Render.

---

## 1. Executive Summary & Deployment Blockers

| Check Area | Status | Summary Evidence |
| --- | --- | --- |
| **Active Model Version** | **PASS (after fix)** | `GET /health` updated in `plant_disease_system/app.py` to report `"model_version": "FloraScan-Alt-efficientnet_b0-FullGPU-v1.1"` (`alt_backbone: true`). |
| **Local Servers & Build** | **PASS** | Flask (`127.0.0.1:5000`), Vite (`127.0.0.1:5173`), and `npm run build` (`2554` modules, `dist/index.html`) verified. |
| **Post-Edit Automated Tests** | **PASS** | `test_leafvision.py` (`5/5`), `test_diagnostic_accuracy_regression.py` (`24/24`), `test_pipeline.py` (`5/5`). |
| **Runtime Dependencies** | **PASS (after fix)** | Deferred `sklearn` & `train_v2` imports in `leafvision_training.py`; `requirements.txt` covers 100% of production imports. |
| **Google OAuth Endpoint** | **PASS (after fix)** | Fixed missing `urllib.request` & `logger` in `app.py` (`/api/auth/google` moved from `500` crash to clean `400` on invalid tokens). Live Google One-Tap login not run without interactive user session. |
| **Git / Render Artifact Sync** | **BLOCKER** | `.gitignore` (`*.pth` / `*.pt`) excludes `alt_backbone_efficientnet_b0.pth`, and `leafvision_*.py` / `leafvision_config.json` / `leafvision_class_mapping.json` are untracked in Git (`git ls-files` shows only `class_names.json` & `florascan_model.pth`). Pushing HEAD as-is omits `v1.1` on Render. |
| **Render 512 MB RAM Budget** | **HIGH RISK** | 2-thread concurrent `/predict` reached **`430.36 MB` Peak RSS** (`407.03 MB` private) on Windows Python alone, before Gunicorn master (`~35–50 MB`) and large multi-megapixel phone image buffers. |
| **Interactive Chrome UI E2E** | **PARTIAL / BLOCKED** | `chrome_devtools` MCP timed out (`context deadline exceeded`); live HTTP API flows, Vite dev serving, PDF generator build (`jspdf`/`jspdf-autotable`), and `src/App.jsx` camera code were verified instead. |

---

## 2. Issues Found & Fixed During Phase 9 Audit

1. **Runtime `scikit-learn` Missing Dependency & 16s Import Overhead (`plant_disease_system/leafvision_training.py`)**
   - **Finding:** `leafvision_predictor.py` imports `MultiHeadAgronomyNet, assert_license_safe` from `leafvision_training.py`, which imported `sklearn.metrics` and `train_v2` at module top level—even though `scikit-learn` is omitted from `plant_disease_system/requirements.txt` (would raise `ModuleNotFoundError` on Render). Importing `leafvision_predictor` took `16.43s` cold (`56.74s -> 73.17s` in module import trace).
   - **Fix Applied:** Moved `from sklearn.metrics import ...` inside `compute_detailed_metrics()` and `from train_v2 import ...` inside `compute_detailed_metrics()` / `train_approach_a_frozen()`. Verified via AST import audit that zero runtime-imported modules require `sklearn`.
2. **`/api/auth/google` HTTP 500 Crash (`plant_disease_system/app.py`)**
   - **Finding:** Lines `324–347` called `urllib.request.urlopen(...)` and `logger.warning(...)`, while `app.py` only imported `urllib.parse` and never imported `logging` or `urllib.request` or defined `logger`. Any `credential` or `access_token` verification raised `AttributeError` followed by `NameError` (`500`).
   - **Fix Applied:** Added `import logging`, `import urllib.request`, and `logger = logging.getLogger("florascan.app")`. Re-tested invalid credential probe: returned HTTP `400` cleanly.
3. **`/health` Model Version Visibility (`plant_disease_system/app.py`)**
   - **Finding:** `/health` returned `"model_version": "FloraScan-MobileNetV3-v1.0"` regardless of whether `FloraScan-Alt-efficientnet_b0-FullGPU-v1.1` was active.
   - **Fix Applied:** Updated `/health` to return `"model_version": "FloraScan-Alt-efficientnet_b0-FullGPU-v1.1"` when `alt_backbone` is loaded, plus `"legacy_model_version"` and `"active_models"`.

---

## 3. End-to-End Workflow Verification Matrix

| Workflow | Verification Method | Measured Result | Notes / Limitations |
| --- | --- | --- | --- |
| **Health & Model Discovery** | `GET /health` on `127.0.0.1:5000` | `200` (`103.8 ms` warm) | Reports `FloraScan-Alt-efficientnet_b0-FullGPU-v1.1`, `active_models: {alt_backbone: true, v1_disease: true, v2_multitask: true}`, `17` disease classes. |
| **Database Health** | `GET /api/db/health` | `200` (`3425.6 ms`) | Connected to `Neon PostgreSQL` (`PostgreSQL 18.7`, `neondb`, `latency_ms: 2939.41`). |
| **Register & Login** | `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`, `GET /api/auth/profile` | `201` (`30.4s`), `200`, `200`, `200` | JWT issued and validated; synthetic QA user deleted after test. Note `30.4s` register latency due to unpooled remote Neon TLS connections in `db.py`. |
| **Google OAuth** | `POST /api/auth/google` (invalid token probe) + code inspection | `400` (after fix) | Live interactive Google One-Tap OAuth token was not exercised in Chrome. |
| **Scan History CRUD** | `POST/GET/GET-id/DELETE /api/scans` | `201`, `200 (total=1)`, `200`, `200` | Persisted and cleaned up cleanly on Neon Postgres. |
| **Krishi Sakha Chatbot** | `POST /api/chat` (`en`, `kn`, `hi`, agronomy query) | All `200` (`reply_len` `601–2376`) | English, Kannada (`ಕನ್ನಡ`), Hindi (`हिंदी`) greetings and Tomato Early Blight agronomy reply verified live. |
| **Dosage Calculator** | `GET /api/agriculture/products` (`18` total, `17` verified), `POST /api/agriculture/dosage/calculate` | `200` (`success: true`) | Correctly rejects missing `spray_volume_l_per_ha` (`400`) and succeeds with `500 L/ha`. |
| **CORS Preflight** | `OPTIONS /predict` for `localhost:5173`, `flora-rosy-nine.vercel.app`, `florascan.ai` | All `200`, `ACAC: true` | Dynamic `Access-Control-Allow-Origin` echoed for all 3 origins. |
| **Live Camera Capture** | `src/App.jsx` L644–690 inspection + `GET http://127.0.0.1:5173/` (`200`) | Code & HTTPS guards verified | Interactive headless Chrome webcam UI test blocked (`chrome_devtools` MCP timeout). |
| **Prescription PDF Export** | `src/utils/generatePdfReport.js` inspection + `npm run build` | Compiled into `dist/` | Real browser PDF download click not executed due to `chrome_devtools` MCP timeout. |

---

## 4. Real-World Image Inference Results (`POST /predict`)

All requests executed live against `http://127.0.0.1:5000/predict` with `FloraScan-Alt-efficientnet_b0-FullGPU-v1.1` active:

| Test Case & Input File | HTTP / Latency | `status` | Identified Plant (`alt_gpu_species`) | Disease / Output | Severity / Lesion Area | Treatments / Description |
| --- | --- | --- | --- | --- | --- | --- |
| **Diseased (In-Scope)** `Tomato___Early_blight/0208ed52...JPG` | `200` / `15.22s` | `likely` | Tomato (`Tomato`) | Early Blight | Moderate / `12.0%` | `2` active ingredients / Yes |
| **Healthy (In-Scope)** `Apple___healthy/00a6039c...JPG` | `200` / `12.39s` | `Healthy` | Apple (`Apple`) | Healthy Apple | None / `0.0%` | `0` chemicals / Yes |
| **Newly Expanded Tree** `raw_species_pilot/Mango/inat_105454015_0.jpg` | `200` / `22.64s` | `identification_only` | Mango (`Mango`) | *Withheld* (detached leaf/fruit photo) | Moderate / `10.33%` | `0` chemicals / Yes |
| **Newly Expanded Tree** `raw_species_pilot/Neem/inat_104903364_0.jpg` | `200` / `19.87s` | `identification_only` | Neem (`Neem`) | *Withheld* (distant canopy photo) | Moderate / `9.26%` | `0` chemicals / Yes |
| **Non-Plant** `exported_ticket_card.png` | `200` / `11.19s` | `non_plant` | No Plant Detected (`Uncertain Plant`) | No identifiable plant detected | Unknown / `null` | `0` chemicals / Yes |

*Note:* All 4 plant samples above belong to the 38 supported species (`Tomato`, `Apple`, `Mango`, `Neem`). An out-of-38-species plant sample was not separately run live; non-plant rejection passed cleanly (`exported_ticket_card.png`). Top-level `/predict` JSON `model_version` still reads `FloraScan-MobileNetV3-v1.0` (`v1` legacy disease head) while `model_evidence.efficientnet_b0_gpu` supplies `v1.1` 38-species evidence.

---

## 5. Backend Resource Consumption & Render 512 MB Analysis

Measured on local Windows CPU (`GetProcessMemoryInfo` WorkingSet / PrivateUsage) with isolated Flask test workers:

| Stage / Configuration | Working Set (RSS) | Peak RSS | Private Bytes | Time |
| --- | --- | --- | --- | --- |
| Python Interpreter Boot | `15.01 MB` | `15.01 MB` | `8.15 MB` | — |
| After `import app` (`preload_app = False` deferred PyTorch) | `64.64 MB` | `64.64 MB` | `50.57 MB` | `6.56s` |
| Idle After Model Load — All 3 Models (`v1` + `v2` + `v1.1`) | `384.54 MB` | `387.55 MB` | `373.43 MB` | `49.55s` (Windows cold DLL load) |
| Idle After Model Load — `DISABLE_V2_MODEL=1` (`v1` + `v1.1`) | `376.69 MB` | `380.79 MB` | `370.42 MB` | `86.76s` |
| Single `/predict` (`Rose___Black_spot`, `500x333`) — All 3 | `400.56 MB` | `402.64 MB` | `382.92 MB` | `22.62s` |
| Single `/predict` (`Rose___Black_spot`, `500x333`) — `DISABLE_V2_MODEL=1` | `394.59 MB` | `395.78 MB` | `376.91 MB` | `20.92s` |
| **Concurrent 2-Thread `/predict`** (`threads=2` matching Gunicorn) | `398.49 MB` | **`430.36 MB`** | `407.03 MB` | `19.86s` |

### Render `512 MB` Compatibility & Simultaneous Model Loading Assessment
- **`plant_disease_system/gunicorn.conf.py`:** `workers = 1`, `worker_class = "gthread"`, `threads = 2`, `timeout = 120`, `preload_app = False`, single-thread BLAS/OMP/MKL (`1` thread) + `MALLOC_ARENA_MAX=2`.
- **Simultaneous Models:** `load_engine()` currently loads **3 PyTorch models eagerly on first request**:
  1. `florascan_model.pth` (`4.45 MB`, MobileNetV3-v1.0, 17 classes)
  2. `florascan_v2_multitask.pth` (`5.02 MB`, MobileNetV3-v2.0, 38 species / 92 diseases)
  3. `alt_backbone_efficientnet_b0.pth` (`19.31 MB`, EfficientNet-B0 FullGPU v1.1, 38 species / 92 diseases)
- **Risk:** At `430.36 MB` Peak RSS on a tiny `500x333` JPEG, adding a Gunicorn master process (`~35–50 MB`), Linux container overhead, and high-res mobile camera photos (`12 MP` RGBA/RGB decode buffers `~40–90 MB`) pushes total container RSS to **`~505–570 MB`**, risking **OOM kill on Render Free/Starter `512 MB` instances**.
- **Recommendations Before Render Deploy:**
  1. Set `DISABLE_V2_MODEL=1` in Render env (saves `~7.85 MB` RSS directly and eliminates redundant lower-accuracy `v2` inference while `v1.1` is active).
  2. Set `threads = 1` (or resize uploads >1600px early during OpenCV load) if staying on `512 MB`, OR upgrade Render plan to **Standard (`2 GB` RAM)** to keep `threads = 2` with safe headroom.
  3. Check Render health check grace period: first `/health` triggers lazy PyTorch + checkpoint load (`preload_app = False`); configure health check path `/health` timeout >= `60s` or pre-warm via `preload_app = True` (only if `>=1 GB` RAM, since `preload_app = False` currently saves ~150 MB master duplication).

---

## 6. `.gitignore`, Checkpoint Versioning & Cloud Configuration

### `.gitignore` & Tracked Files Audit
- Current `.gitignore` blocks `*.pth` and `*.pt`, exempting only:
  - `!plant_disease_system/models/florascan_model.pth`
  - `!plant_disease_system/models/florascan_v2_traced.pt`
- Currently **untracked** in Git (verified via `git ls-files`):
  - `plant_disease_system/models/alt_backbone_efficientnet_b0.pth` (`19.31 MB`)
  - `plant_disease_system/leafvision_predictor.py`, `leafvision_preprocessing.py`, `leafvision_training.py`, `leafvision_config.json`, `leafvision_class_mapping.json`
- **Recommended Deployment Strategy for `alt_backbone_efficientnet_b0.pth` (`19.31 MB`):**
  - **Option A (Simplest — Git Tracked Exception, `<100 MB` GitHub limit):** Add `!plant_disease_system/models/alt_backbone_efficientnet_b0.pth` to `.gitignore`, commit the `19.31 MB` checkpoint along with `leafvision_*.py` and `leafvision_*.json` using Git tag `v1.1-gpu-efficientnet-b0`. Zero external download failure risk on Render cold builds.
  - **Option B (Release Asset Pull):** Host `alt_backbone_efficientnet_b0.pth` as a GitHub Release asset with SHA-256 verification in Render's Build Command (`curl -fsSL <release_url> -o plant_disease_system/models/alt_backbone_efficientnet_b0.pth && echo "97db2e16...  plant_disease_system/models/alt_backbone_efficientnet_b0.pth" | sha256sum -c`).

### Environment, CORS & Start Commands
- **Frontend (`src/config/api.js`):** Targets `https://florascan-backend-3jqi.onrender.com` in production (prefers `http://127.0.0.1:5000` on localhost).
- **Render Backend Env Vars Required (`.env.example` + runtime flags):**
  - `GEMINI_API_KEY`, `DATABASE_URL` (Neon Postgres), `AUTH_SECRET_KEY` (explicitly set, overriding dev default in `auth.py:30`), `FLORASCAN_ENABLE_ALT_BACKBONE=1`, `DISABLE_V2_MODEL=1` (recommended for 512 MB), `GOOGLE_CLIENT_ID` (if validating audience), `PORT` (Render-injected).
- **Backend Start Command (from `plant_disease_system/` root on Render):**
  `gunicorn -c gunicorn.conf.py app:app`
- **Frontend Build (Vercel):** `npm run build` -> outputs `dist/`.

---

## 7. Rollback Strategy

1. **Instant Runtime Rollback (Zero Redeploy):** Set Render environment variable `FLORASCAN_ENABLE_ALT_BACKBONE=0` (overrides `leafvision_config.json`) to revert immediately to legacy `MobileNetV3-v1.0` + Gemini Vision fusion (`FloraScan-v2` if enabled).
2. **Code/Config Rollback:** Set `"enable_alt_backbone": false` in `plant_disease_system/leafvision_config.json`.
3. **Checkpoint File Rollback:** Local backup of the CPU pilot model is preserved at `plant_disease_system/models/backups/alt_backbone_efficientnet_b0_cpu_pilot_bak.pth` (`19,323,104` bytes, SHA-256 prefix `e410406785026e4e`).

---

## 8. Post-Edit Verification Results (Final State)

Executed strictly **after** final edits to `leafvision_training.py` and `app.py`:
- `python plant_disease_system/test_leafvision.py`: **5/5 PASSED** (`30.961s`)
- `python plant_disease_system/test_diagnostic_accuracy_regression.py`: **24/24 PASSED** (`166.196s`)
- `python plant_disease_system/test_pipeline.py`: **5/5 PASSED**
- `npm run build`: **PASSED** (`✓ 2554 modules transformed`, `dist/index.html` + bundles generated)
- Runtime AST import audit vs `plant_disease_system/requirements.txt`: **0 missing runtime dependencies**
- Live `GET /health`: **200**, confirms `"model_version": "FloraScan-Alt-efficientnet_b0-FullGPU-v1.1"`
