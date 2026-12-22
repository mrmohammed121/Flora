# FloraScan AI — Phase 10 Cloud Deployment Blocker Resolution Report

**Date:** 2026-12-19
**Target Production Model:** `FloraScan-Alt-efficientnet_b0-FullGPU-v1.1`
**Checkpoint:** `plant_disease_system/models/alt_backbone_efficientnet_b0.pth`
**Size / SHA-256:** `19,306,428` bytes (`19.31 MB`) / `97DB2E16BAA0F4C62F27EA60FF524DB1F4CCA28DA160A5A32CB130FE8AEC31C5`
**Repository Actions Performed:** Local edits & local verification only — **no Git commit, push, Render deploy, or Vercel deploy executed**.

---

## 1. Files Modified / Added in Phase 10

| File | Change Summary |
| --- | --- |
| [.gitignore](file:///c:/Users/abhis/Downloads/WDC/.gitignore) | Excluded `*.db`, `*.sqlite*`, `colab_checkpoints/`, `.ipynb_checkpoints/`, `plant_disease_system/models/backups/`, `raw_species_pilot/`, `prepared_species_pilot/`, `.cache_256px/`, and unused `*.pt`; selectively exempted `!plant_disease_system/models/alt_backbone_efficientnet_b0.pth`. |
| [image_preprocessing.py](file:///c:/Users/abhis/Downloads/WDC/plant_disease_system/image_preprocessing.py) | Added `MAX_DECODE_PIXELS = 64_000_000` (64 MP bomb guard) and `MIN_IMAGE_DIM = 16` dimension checks, JPEG `pil_im.draft("RGB", (512, 512))` + `load()`, `exif_transpose`, and `LANCZOS` `thumbnail` downscaling before NumPy/OpenCV buffer allocation (`del cv_rgb, pil_rgb`). |
| [predictor.py](file:///c:/Users/abhis/Downloads/WDC/plant_disease_system/predictor.py) | Fixed lines `869–875` so `alt_backbone` (`v1.1`) promotes into `v2_probe` **even when `DISABLE_V2_MODEL=1`** (`v2_probe` no longer requires legacy `florascan_v2_multitask.pth` to be loaded). |
| [gunicorn.conf.py](file:///c:/Users/abhis/Downloads/WDC/plant_disease_system/gunicorn.conf.py) | Reduced Gunicorn `threads` from `2` to `1` (`workers = 1, worker_class = "gthread", threads = 1, timeout = 120, preload_app = False`) to eliminate concurrent request memory spikes on Render `512 MB` instances (since PyTorch already serializes via `_infer_lock`). |
| [render.yaml](file:///c:/Users/abhis/Downloads/WDC/render.yaml) | Added declarative Render Blueprint (`PYTHON_VERSION=3.11.11`, CPU-only PyTorch wheel build step from `https://download.pytorch.org/whl/cpu`, `DISABLE_V2_MODEL=1`, `FLORASCAN_ENABLE_ALT_BACKBONE=1`, single-thread BLAS/OMP/MKL + `MALLOC_ARENA_MAX=2`, `/health` check). |

*(Plus Phase 9 runtime fixes retained: lazy `sklearn`/`train_v2` imports in [leafvision_training.py](file:///c:/Users/abhis/Downloads/WDC/plant_disease_system/leafvision_training.py), missing `urllib.request`/`logger` fix in `/api/auth/google`, and active `v1.1` `/health` version reporting in [app.py](file:///c:/Users/abhis/Downloads/WDC/plant_disease_system/app.py).)*

---

## 2. Task 1 — `.gitignore`, Git Tracking & Licensing Verification

### Redistribution & License Verification
- **Weights License:** `alt_backbone_efficientnet_b0.pth` (`19.31 MB`) uses `torchvision.models.EfficientNet_B0_Weights.IMAGENET1K_V1` (**BSD-3-Clause**) fine-tuned locally/in Colab on FloraScan's verified splits. Checkpoint metadata explicitly records `"license": "BSD-3-Clause"` and `"weights_source": "torchvision_BSD_3_Clause_efficientnet_b0_IMAGENET1K_V1_GPU_FINETUNED"`. [leafvision_predictor.py](file:///c:/Users/abhis/Downloads/WDC/plant_disease_system/leafvision_predictor.py) enforces `assert_license_safe()` blocking unlicensed external `LABA-SNU/LeafVision` prefixes (`external_models/LeafVision`, `LeafVision_DINO_*`, etc.).
- **Dataset Redistribution Safety:** Distributing the `19.31 MB` model weight file does not redistribute third-party dataset photos (`raw_species_pilot/`, `prepared_species_pilot/`, `.cache_256px/` are excluded by `.gitignore`). Note: historical `plant_disease_system/dataset/` and `plant_disease_system/krishi_sakha.db` files were already committed in earlier repo history (`git ls-files`); **never run `git add .`**, stage only explicit production paths (Section 7), and leave `krishi_sakha.db` / pilot datasets / backups unstaged.

### `git check-ignore -v` Verification Results
- **Tracked / Exempted for Commit:** `plant_disease_system/models/alt_backbone_efficientnet_b0.pth` (`.gitignore:26:!plant_disease_system/models/alt_backbone_efficientnet_b0.pth`), `plant_disease_system/models/florascan_model.pth`, `leafvision_predictor.py`, `leafvision_preprocessing.py`, `leafvision_training.py`, `leafvision_config.json`, `leafvision_class_mapping.json`, `gunicorn.conf.py`, `render.yaml`, `app.py`, `predictor.py`, `image_preprocessing.py`.
- **Verified Ignored:**
  - `plant_disease_system/models/backups/alt_backbone_efficientnet_b0_cpu_pilot_bak.pth` -> `.gitignore:21`
  - `plant_disease_system/models/florascan_v2_multitask.pth` -> `.gitignore:14` (`*.pth`)
  - `plant_disease_system/models/florascan_v2_traced.pt` -> `.gitignore:15` (`*.pt`)
  - `plant_disease_system/raw_species_pilot/...` -> `.gitignore:22`
  - `plant_disease_system/.cache_256px` -> `.gitignore:24`
  - `plant_disease_system/florascan_colab_dataset.zip` -> `.gitignore:16` (`*.zip`)
  - `.env` -> `.gitignore:3`

---

## 3. Tasks 2 & 3 — Memory & High-Resolution Upload Optimization

### Key Findings & Changes
1. **Decoupled `v1.1` from Legacy `v2` (`predictor.py:869–875`):** Previously, `DISABLE_V2_MODEL=1` left `v2_probe = None`, silently preventing `alt_backbone` (`73.83%` vs `v2` `56.32%`) from promoting into species resolution! Fixing the guard allows `DISABLE_V2_MODEL=1` to run `v1` (legacy 17-class disease head) + `v1.1` (`38`-species EfficientNet-B0) cleanly without loading `florascan_v2_multitask.pth`.
2. **Bounded Decode for Mobile Camera Uploads (`image_preprocessing.py:473–518`):**
   - Rejects decompression bombs `> 64 MP` (`MAX_DECODE_PIXELS = 64_000_000`) **before** pixel allocation (tested with `8500x8500` PNG -> rejected cleanly with `ValueError: Image resolution (8500x8500) exceeds safe processing limit (64 MP)`).
   - Rejects degenerate tiny uploads `< 16px` (`MIN_IMAGE_DIM = 16`, tested with `8x8` JPEG -> rejected cleanly).
   - Uses JPEG libjpeg `pil_im.draft("RGB", (512, 512))` + `pil_im.load()` + `exif_transpose` + `thumbnail((512, 512), LANCZOS)` before NumPy/BGR conversion (`del cv_rgb, pil_rgb`), preventing 3x full-resolution buffer spikes in RAM.
3. **Single Gunicorn Thread (`gunicorn.conf.py`):** Changed `threads = 2 -> 1` (`workers = 1, worker_class = "gthread", preload_app = False`) to eliminate `+27.72 MB` concurrent request spikes (`402.64 MB -> 430.36 MB`) without hurting CPU throughput since inference is lock-serialized.

### Before-and-After RAM Measurements (Windows Python 3.14.7 CPU)

| Measurement Scenario | Before Phase 10 (All 3 Models) | After Phase 10 (`DISABLE_V2_MODEL=1` + `draft(512)` Fix) | Delta |
| --- | --- | --- | --- |
| Python Interpreter Boot | `15.01 MB` RSS (`8.15 MB` priv) | `15.00 MB` RSS (`7.99 MB` priv) | — |
| App Import (`preload_app=False`) | `64.64 MB` RSS (`6.56s`) | `64.30 MB` RSS (`1.04s`) | `-0.34 MB` / `-5.52s` |
| Idle (Models Loaded) | `384.54 MB` RSS (`387.55 MB` peak) | `376.66 MB` RSS (`380.91 MB` peak) | **`-7.88 MB` RSS** |
| Single `/predict` (`500x333` Rose) | `400.56 MB` RSS (`402.64 MB` peak) | `412.05 MB` RSS (`414.50 MB` peak) | `+11.86 MB` peak |
| **12 MP (`4032x3024`, `1.34 MB`) Upload Peak** | **`449.63 MB` peak** (`86.18 ms` decode) *(pre-`draft(512)`)* | **`408.79 MB` peak** (`405.54 MB` RSS, `55.11 ms` decode) | **`-40.84 MB` peak** |
| Concurrent 2-Thread `/predict` Peak | `430.36 MB` peak (`threads = 2`) | *Eliminated by `threads = 1` in `gunicorn.conf.py`* | **`-21.57 MB` vs 2-thread peak** |

> **Critical Linux/Render Environment Caveat:** Neither `docker` nor `wsl` is installed on this Windows workstation (`docker` command not found, `wsl --status` empty), so Linux glibc/manylinux container RSS could **not** be measured directly locally. With worker peak RSS at **`408.79–414.50 MB`** on Windows plus Gunicorn master overhead (`~35–50 MB` on Linux), **margin to Render's `512 MB` hard cap remains tight (~45–70 MB)**. Monitor Render metrics immediately after deploy; upgrade to Render Starter+/Standard (`1 GB+` / `2 GB`) if OOM restarts occur under multi-view uploads (`extra_files`) or Gemini latency.

---

## 4. Task 4 — Render Deployment Configuration Verification

- **Build Command (`render.yaml`):** `pip install --upgrade pip && pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu && pip install -r plant_disease_system/requirements.txt` (prevents `pip` on Linux from downloading ~2.5 GB CUDA PyTorch wheels).
- **Start Command:** `cd plant_disease_system && gunicorn -c gunicorn.conf.py app:app` (binds `PORT` via Gunicorn default/Render env; `app.py` also honors `PORT` env var).
- **Python Version:** Configured `PYTHON_VERSION=3.11.11` in `render.yaml` for broad prebuilt CPU wheel support.
- **CORS (`app.py`):** Verified `200 OK` preflight (`Access-Control-Allow-Credentials: true`) for `http://localhost:5173`, `https://flora-rosy-nine.vercel.app`, and `https://florascan.ai`.
- **Health & Active Model Check:** `GET /health` returns `200`, `"model_version": "FloraScan-Alt-efficientnet_b0-FullGPU-v1.1"`, `"active_models": {"alt_backbone": true, "v1_disease": true, "v2_multitask": false}` (when `DISABLE_V2_MODEL=1`).
- **Required Render Env Vars (keep secret values only in Render Dashboard):** `GEMINI_API_KEY`, `DATABASE_URL`, `AUTH_SECRET_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `FLORASCAN_ENABLE_ALT_BACKBONE=1`, `DISABLE_V2_MODEL=1`, `PYTHON_VERSION=3.11.11`.

---

## 5. Task 5 — Browser & Manual Verification Checklist

Automated Chrome DevTools (`chrome_devtools` MCP) could not connect (`context deadline exceeded`), so **interactive click-through in Chrome remains UNVERIFIED** and must be checked manually after staging/deploy:

- [ ] **Login & Registration:** Open navbar Auth modal -> register new account, sign out, sign back in -> confirm JWT session & user profile load.
- [ ] **Google OAuth:** Click Google Sign-In button in live browser -> confirm `POST /api/auth/google` returns `200` and profile populates. *(Code bug fixed: HTTP `500` -> `400` on invalid token probe verified via API; real Google user sign-in unverified.)*
- [ ] **Mobile Camera Access (HTTPS Vercel):** Open `Live Camera` tab on phone -> grant camera permission -> toggle rear/front camera -> capture clear leaf photo -> submit `Analyze Disease`.
- [ ] **Leaf Image Upload & Diagnosis:** Upload `Tomato___Early_blight`, `Apple___healthy`, `Mango`, and non-plant photo -> verify plant species badge, disease card, severity, lesion `%`, and treatment recommendations render without console errors.
- [ ] **Scan History Persistence:** Save a scan while logged in -> reload page -> verify scan appears under `Scan History` and deletes cleanly.
- [ ] **Prescription PDF Download:** Click `Prescription PDF` -> confirm `.pdf` downloads cleanly and contains Section 1–8 metrics without missing fields (`generatePdfReport.js` compiled in `npm run build`, runtime click unverified).
- [ ] **Krishi Sakha Multilingual Chatbot:** Open Assistant -> switch English / Kannada (`ಕನ್ನಡ`) / Hindi (`हिंदी`) -> ask follow-up crop question -> confirm localized response renders.

---

## 6. Task 6 — Final Automated Test & Build Results (Post-Final-Edit)

All automated checks below executed strictly **after** the final code & `.gitignore` edits:

| Suite / Command | Mode / Notes | Outcome | Time |
| --- | --- | --- | --- |
| `python plant_disease_system/test_leafvision.py` | Strict checkpoint load (`weights_only=True`, `strict=True`), license guard, preprocessing, rollback flag | **5/5 PASSED** | `1.18s` |
| `python plant_disease_system/test_diagnostic_accuracy_regression.py` | Default (all 3 models) | **24/24 PASSED** | `30.28s` |
| `python plant_disease_system/test_diagnostic_accuracy_regression.py` | **`DISABLE_V2_MODEL=1`** (`v1` + `v1.1` GPU only) | **24/24 PASSED** | `24.15s` |
| `python plant_disease_system/test_pipeline.py` | Default (all 3 models) | **5/5 PASSED** | Passed |
| `python plant_disease_system/test_pipeline.py` | **`DISABLE_V2_MODEL=1`** (`v1` + `v1.1` GPU only) | **5/5 PASSED** | Passed |
| `python plant_disease_system/description_engine.py --self-test` | Visual description guardrails | **PASS** | <1s |
| `python plant_disease_system/test_chat_greeting.py` | EN / KN / HI greetings + Flask `/api/chat` | **ALL PASSED** | <1s |
| `npm run build` | Vite production bundle (`2554` modules -> `dist/`) | **PASSED** | `9.27s` |

---

## 7. Task 7 — Selective Git Staging, Deployment & Rollback Commands

*(Run ONLY after your explicit review & approval — excludes `.env`, `krishi_sakha.db`, datasets, pilot images, backups, and caches.)*

### A. Verify Checksum & Stage Only Production Files
```powershell
(Get-FileHash plant_disease_system/models/alt_backbone_efficientnet_b0.pth -Algorithm SHA256).Hash
# Expected: 97DB2E16BAA0F4C62F27EA60FF524DB1F4CCA28DA160A5A32CB130FE8AEC31C5

git add .gitignore render.yaml vite.config.js src/
git add plant_disease_system/app.py plant_disease_system/db.py plant_disease_system/predictor.py `
  plant_disease_system/image_preprocessing.py plant_disease_system/recommendations.py `
  plant_disease_system/vision_identifier.py plant_disease_system/gunicorn.conf.py `
  plant_disease_system/requirements.txt plant_disease_system/description_engine.py `
  plant_disease_system/dosage_engine.py plant_disease_system/species_resolver.py `
  plant_disease_system/compatibility_engine.py plant_disease_system/leaf_detector.py `
  plant_disease_system/leaf_segmenter.py `
  plant_disease_system/leafvision_predictor.py plant_disease_system/leafvision_preprocessing.py `
  plant_disease_system/leafvision_training.py plant_disease_system/leafvision_config.json `
  plant_disease_system/leafvision_class_mapping.json `
  plant_disease_system/models/alt_backbone_efficientnet_b0.pth `
  plant_disease_system/test_leafvision.py plant_disease_system/test_diagnostic_accuracy_regression.py

git status
```
*Optional (recommended if fully on Neon Postgres):* `git rm --cached plant_disease_system/krishi_sakha.db` so local SQLite test rows never re-appear in diffs.

### B. Commit & Tag (Only When Ready)
```powershell
git commit -m "Phase 10: integrate v1.1 GPU EfficientNet-B0 and optimize Render 512MB deployment"
git tag v1.1-gpu-efficientnet-b0
git push origin HEAD --tags
```

### C. Cloud Deployment & Post-Deploy Verification
- **Render:** Use [render.yaml](file:///c:/Users/abhis/Downloads/WDC/render.yaml) (or set Build Command, Start Command `cd plant_disease_system && gunicorn -c gunicorn.conf.py app:app`, and secret env vars in Render Dashboard -> Manual Deploy).
- **Vercel:** Ensure `VITE_API_BASE_URL=https://florascan-backend-3jqi.onrender.com` and `VITE_GOOGLE_CLIENT_ID` are set in Vercel Environment Variables (`vercel --prod` or Git auto-deploy).
- **Post-Deploy Checks:**
  ```bash
  curl -fsSL https://florascan-backend-3jqi.onrender.com/health
  # Confirm: "status": "ready" and "model_version": "FloraScan-Alt-efficientnet_b0-FullGPU-v1.1"
  curl -fsSL https://florascan-backend-3jqi.onrender.com/api/db/health
  ```

### D. Instant Rollback Procedure
1. **Feature Flag Rollback (Zero Code Change / Zero Redeploy):** In Render Dashboard -> Environment -> set `FLORASCAN_ENABLE_ALT_BACKBONE=0` (and optionally remove `DISABLE_V2_MODEL` if you want `v2` fallback) -> Restart service. Reverts immediately to `MobileNetV3-v1.0` + Gemini Vision.
2. **Git / Config Rollback:** Set `"enable_alt_backbone": false` in [leafvision_config.json](file:///c:/Users/abhis/Downloads/WDC/plant_disease_system/leafvision_config.json) or `git revert HEAD`. Local pilot backup remains at `plant_disease_system/models/backups/alt_backbone_efficientnet_b0_cpu_pilot_bak.pth`.

---

## 8. Final Production Readiness Verdict

**VERDICT: CONDITIONAL PASS (Local Ready; Cloud Staging Verification Required)** — All Phase 10 code blockers (`.gitignore` selective inclusion of `alt_backbone_efficientnet_b0.pth`, `DISABLE_V2_MODEL=1` decouple from `v1.1`, high-res `<=64 MP` `draft(512)` decode dropping 12 MP peak RAM from `449.63 MB` to `408.79 MB`, single-thread Gunicorn config, CPU-only Render build config, and `5/5` + `24/24` + `5/5` + Vite build) are resolved locally. Final cloud verdict depends on: (1) Linux Render `512 MB` headroom observation under real staging traffic, and (2) manual completion of the Chrome browser UI checklist in Section 5.
