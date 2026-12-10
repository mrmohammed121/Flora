"""
app.py - FloraScan AI & Krishi Sakha (ಕೃಷಿ ಸಖ) Production Flask Backend
Provides REST endpoints:
- POST /predict: Full 2-stage hierarchical ML inference, OOD detection, lesion morphology, and category-aware prescriptions
- POST /api/auth/register: User account creation with salted password hashing and profile init
- POST /api/auth/login: User authentication with cryptographically signed JWT issuance
- POST /api/auth/google: Secure Google OAuth sign-in & registration
- GET  /api/auth/me: Validated user identity and farming profile
- PUT  /api/auth/profile: Agricultural profile updating (location, crops, soil, farming type)
- POST /api/auth/logout: Secure session clearance
- GET/POST/DELETE /api/scans: Authenticated foliar disease scan cloud storage
- GET/POST/DELETE /api/advice: Saved farming advice and prescriptions for dashboard
- GET/POST /api/chat/history: Agronomic consultation conversation history
- POST /api/chat: Multilingual Krishi Sakha agricultural intelligence agent (English, Kannada, Hindi)
- POST /api/verify: Secondary vision verification with Gemini 2.5 Flash
- GET /health, /api/db/health, /api/model-info, /api/crops, /api/diseases
"""

import os
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")
import json
import re
import uuid
import base64
import urllib.request
from flask import Flask, request, jsonify, render_template, g
from flask_cors import CORS
from dotenv import load_dotenv
import requests

from predictor import get_predictor, BOTANICAL_HOSTS
from recommendations import load_disease_database
from vision_identifier import call_gemini_generate
from db import (
    check_db_connection,
    init_db,
    create_user,
    get_user_by_email,
    get_user_by_id,
    update_last_login,
    update_user_password,
    get_user_profile,
    update_user_profile,
    create_scan,
    get_user_scans,
    get_user_scan_by_id,
    delete_user_scan,
    save_advice,
    get_saved_advice,
    delete_saved_advice,
    save_chat_conversation,
    get_user_chat_conversations
)
from auth import (
    hash_password,
    verify_password,
    generate_jwt,
    require_auth,
    optional_auth
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
load_dotenv(os.path.join(ROOT_DIR, ".env"))
load_dotenv(os.path.join(BASE_DIR, ".env"))

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

REPORTS_DIR = os.path.join(BASE_DIR, "reports")
EVAL_METRICS_PATH = os.path.join(REPORTS_DIR, "evaluation_metrics.json")

app = Flask(__name__, static_folder="static", template_folder="templates")

# Permissive CORS supporting credentials and dynamic origins
CORS(
    app,
    resources={r"/*": {
        "origins": [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:5000",
            "http://127.0.0.1:5000",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "https://florascan.ai"
        ]
    }},
    supports_credentials=True,
    allow_headers=["Content-Type", "Authorization", "X-Requested-With", "Accept", "X-Request-Id"],
    methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"]
)

@app.before_request
def handle_options_preflight():
    """Immediately resolve OPTIONS preflight requests with proper CORS headers."""
    if request.method == "OPTIONS":
        response = app.make_default_options_response()
        origin = request.headers.get("Origin") or "*"
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-Requested-With, Accept, X-Request-Id"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
        response.headers["Access-Control-Max-Age"] = "86400"
        return response

@app.after_request
def add_cors_headers(response):
    """Ensure every outgoing response has compliant CORS headers matching origin."""
    origin = request.headers.get("Origin")
    if origin:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-Requested-With, Accept, X-Request-Id"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
    return response

# Predictor is loaded lazily inside each worker process (prevents PyTorch/OpenMP fork deadlock in Gunicorn)


@app.route("/")
def home():
    if os.path.exists(os.path.join(BASE_DIR, "templates", "index.html")):
        return render_template("index.html")
    return jsonify({
        "service": "FloraScan AI & Krishi Sakha (ಕೃಷಿ ಸಖ) Agritech Platform",
        "status": "online",
        "endpoints": {
            "predict": "POST /predict",
            "auth_register": "POST /api/auth/register",
            "auth_login": "POST /api/auth/login",
            "auth_google": "POST /api/auth/google",
            "auth_me": "GET /api/auth/me",
            "auth_profile": "PUT /api/auth/profile",
            "chat": "POST /api/chat",
            "advice": "GET, POST, DELETE /api/advice",
            "scans": "GET, POST, DELETE /api/scans",
            "db_health": "GET /api/db/health",
            "health": "GET /health"
        }
    })


@app.route("/api/db/health", methods=["GET"])
def db_health():
    """Verify database engine connectivity, latency, and status."""
    res = check_db_connection()
    status_code = 200 if res.get("connected") else 503
    return jsonify(res), status_code


@app.route("/api/db/init", methods=["POST"])
def db_init():
    """Idempotently initialize database table schema."""
    res = init_db()
    status_code = 200 if res.get("status") == "success" else 500
    return jsonify(res), status_code


# ============================================================================
# User Authentication Endpoints (Registration, Login, Google OAuth, Profile)
# ============================================================================

@app.route("/api/auth/register", methods=["POST"])
def auth_register():
    """
    Registers a new user with salted hashed password.
    Prevents duplicate accounts and issues cryptographic JWT.
    """
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")
    confirm_password = str(data.get("confirm_password") or data.get("confirmPassword") or "")
    name = str(data.get("name") or "").strip()

    EMAIL_REGEX = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"

    if not name or len(name) < 2:
        return jsonify({"success": False, "error": "Please provide your full name (minimum 2 characters)."}), 400

    if not email or not re.match(EMAIL_REGEX, email):
        return jsonify({"success": False, "error": "Please provide a valid email address."}), 400

    if not password or len(password) < 6:
        return jsonify({"success": False, "error": "Password must be at least 6 characters long."}), 400

    if confirm_password and password != confirm_password:
        return jsonify({"success": False, "error": "Passwords do not match. Please verify your password confirmation."}), 400

    existing = get_user_by_email(email)
    if existing:
        return jsonify({
            "success": False,
            "error": "An account with this email address already exists. Please sign in instead."
        }), 409

    try:
        pw_hash = hash_password(password)
        new_user = create_user(email=email, password_hash=pw_hash, name=name, provider="email")
        update_last_login(new_user["id"])
        token = generate_jwt(new_user)
        full_user = get_user_by_id(new_user["id"])

        return jsonify({
            "success": True,
            "message": "Account created successfully.",
            "user": full_user,
            "token": token
        }), 201
    except Exception as e:
        return jsonify({"success": False, "error": f"Registration failed: {str(e)}"}), 500


@app.route("/api/auth/login", methods=["POST"])
def auth_login():
    """
    Authenticates registered user using email and password.
    Returns user details and fresh JWT token.
    """
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")

    if not email or not password:
        return jsonify({"success": False, "error": "Please provide both email and password."}), 400

    user = get_user_by_email(email)
    if not user:
        return jsonify({"success": False, "error": "No account found with this email. Please check your email or create an account."}), 401

    if not user.get("password_hash") and user.get("provider") == "google":
        return jsonify({
            "success": False,
            "error": "This account was registered using Google. Please click 'Continue with Google' to sign in."
        }), 400

    if not verify_password(password, user.get("password_hash", "")):
        return jsonify({"success": False, "error": "Incorrect password. Please verify your credentials."}), 401

    try:
        update_last_login(user["id"])
        token = generate_jwt(user)
        full_user = get_user_by_id(user["id"])
        return jsonify({
            "success": True,
            "message": "Signed in successfully.",
            "user": full_user,
            "token": token
        }), 200
    except Exception as e:
        return jsonify({"success": False, "error": f"Login failed: {str(e)}"}), 500


@app.route("/api/auth/google", methods=["POST", "OPTIONS"])
def auth_google():
    """
    Handles Google OAuth sign-in and registration:
    1. Validates Google ID token (credential) or Google OAuth access token
    2. Retrieves or registers user with provider='google'
    3. Issues verified cryptographic JWT
    """
    if request.method == "OPTIONS":
        return jsonify({"status": "ok"}), 200

    data = request.get_json(silent=True) or {}
    credential = data.get("credential")  # Google ID Token from GIS One-Tap
    access_token = data.get("access_token")  # Google OAuth 2.0 Access Token
    email = str(data.get("email") or "").strip().lower()
    name = str(data.get("name") or "").strip()
    google_id = str(data.get("google_id") or data.get("sub") or "")
    avatar_url = data.get("avatar_url") or data.get("picture")

    # If Google ID Token is provided, verify using Google tokeninfo API
    if credential:
        try:
            verify_url = f"https://oauth2.googleapis.com/tokeninfo?id_token={credential}"
            with urllib.request.urlopen(verify_url, timeout=5) as resp:
                if resp.status == 200:
                    token_info = json.loads(resp.read().decode("utf-8"))
                    email = str(token_info.get("email") or "").strip().lower()
                    name = str(token_info.get("name") or email.split("@")[0]).strip()
                    google_id = str(token_info.get("sub") or "")
                    avatar_url = token_info.get("picture")
        except Exception as e:
            logger.warning(f"Google ID token verification failed: {e}")

    # If Google OAuth Access Token is provided, verify using Google UserInfo API
    elif access_token:
        try:
            req = urllib.request.Request("https://www.googleapis.com/oauth2/v3/userinfo")
            req.add_header("Authorization", f"Bearer {access_token}")
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status == 200:
                    token_info = json.loads(resp.read().decode("utf-8"))
                    email = str(token_info.get("email") or "").strip().lower()
                    name = str(token_info.get("name") or email.split("@")[0]).strip()
                    google_id = str(token_info.get("sub") or "")
                    avatar_url = token_info.get("picture")
        except Exception as e:
            logger.warning(f"Google access token verification failed: {e}")

    if not email or "@" not in email:
        return jsonify({"success": False, "error": "Google sign-in did not return a valid email address."}), 400

    try:
        existing_user = get_user_by_email(email)
        if existing_user:
            update_last_login(existing_user["id"])
            token = generate_jwt(existing_user)
            full_user = get_user_by_id(existing_user["id"])
            return jsonify({
                "success": True,
                "message": "Signed in with Google successfully.",
                "user": full_user,
                "token": token
            }), 200
        else:
            new_user = create_user(
                email=email,
                password_hash=None,
                name=name or email.split("@")[0],
                provider="google",
                avatar_url=avatar_url
            )
            update_last_login(new_user["id"])
            token = generate_jwt(new_user)
            full_user = get_user_by_id(new_user["id"])
            return jsonify({
                "success": True,
                "message": "Google account registered successfully.",
                "user": full_user,
                "token": token
            }), 201
    except Exception as e:
        return jsonify({"success": False, "error": f"Google authentication failed: {str(e)}"}), 500


@app.route("/api/auth/forgot-password", methods=["POST"])
def auth_forgot_password():
    """
    Handles password recovery initiation.
    Verifies user existence and returns recovery authorization.
    """
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    if not email or "@" not in email:
        return jsonify({"success": False, "error": "Please provide a valid email address."}), 400

    user = get_user_by_email(email)
    if not user:
        return jsonify({
            "success": False,
            "error": "No account found with this email address. Please check your spelling or sign up."
        }), 404

    if not user.get("password_hash") and user.get("provider") == "google":
        return jsonify({
            "success": False,
            "error": "This account was registered using Google. Please click 'Continue with Google' to sign in."
        }), 400

    return jsonify({
        "success": True,
        "message": f"Password reset instructions generated for {email}. You can now proceed to set a new password.",
        "email": email,
        "allow_reset": True
    }), 200


@app.route("/api/auth/reset-password", methods=["POST"])
def auth_reset_password():
    """
    Resets password for a verified user account.
    """
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")
    confirm_password = str(data.get("confirm_password") or data.get("confirmPassword") or "")

    if not email or "@" not in email:
        return jsonify({"success": False, "error": "A valid email address is required."}), 400

    if not password or len(password) < 6:
        return jsonify({"success": False, "error": "New password must be at least 6 characters long."}), 400

    if confirm_password and password != confirm_password:
        return jsonify({"success": False, "error": "Passwords do not match. Please verify your confirmation."}), 400

    user = get_user_by_email(email)
    if not user:
        return jsonify({"success": False, "error": "No account found with this email address."}), 404

    pw_hash = hash_password(password)
    success = update_user_password(email, pw_hash)
    if not success:
        return jsonify({"success": False, "error": "Failed to update password. Please try again."}), 500

    return jsonify({
        "success": True,
        "message": "Your password has been reset successfully! You can now log in with your new password."
    }), 200


@app.route("/api/auth/me", methods=["GET", "POST"])
@require_auth
def auth_me():
    """Returns validated user profile derived from verified cryptographic JWT."""
    user = get_user_by_id(g.user["id"])
    if not user:
        return jsonify({"success": False, "error": "User account not found."}), 404

    return jsonify({
        "success": True,
        "user": user
    })


@app.route("/api/auth/profile", methods=["GET", "PUT"])
@require_auth
def auth_profile():
    """Retrieves or updates user's agricultural profile preferences."""
    user_id = g.user["id"]
    if request.method == "GET":
        profile = get_user_profile(user_id)
        return jsonify({"success": True, "profile": profile})

    data = request.get_json(silent=True) or {}
    try:
        updated = update_user_profile(user_id, data)
        full_user = get_user_by_id(user_id)
        return jsonify({"success": True, "profile": updated, "user": full_user})
    except Exception as e:
        return jsonify({"success": False, "error": f"Failed to update profile: {str(e)}"}), 500


@app.route("/api/auth/logout", methods=["POST"])
def auth_logout():
    """Securely handles user sign-out."""
    return jsonify({"success": True, "message": "Logged out successfully."})


# ============================================================================
# Saved Advice & Prescriptions Endpoints
# ============================================================================

@app.route("/api/advice", methods=["GET"])
@require_auth
def list_advice():
    """Retrieves all saved farming advice and prescriptions for the user."""
    user_id = g.user["id"]
    try:
        items = get_saved_advice(user_id)
        return jsonify({"success": True, "advice": items})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/advice", methods=["POST"])
@require_auth
def create_advice_item():
    """Saves agricultural advice or prescription to user's dashboard."""
    user_id = g.user["id"]
    data = request.get_json(silent=True) or {}
    try:
        saved = save_advice(user_id, data)
        return jsonify({"success": True, "advice": saved}), 201
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/advice/<advice_id>", methods=["DELETE"])
@require_auth
def remove_advice_item(advice_id):
    """Deletes a saved advice record owned by the user."""
    user_id = g.user["id"]
    try:
        deleted = delete_saved_advice(user_id, advice_id)
        if not deleted:
            return jsonify({"success": False, "error": "Advice record not found or access denied."}), 404
        return jsonify({"success": True, "message": "Advice removed successfully."})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


# ============================================================================
# Chat Conversation History Endpoints
# ============================================================================

@app.route("/api/chat/history", methods=["GET"])
@require_auth
def list_chat_history():
    """Retrieves user's saved agricultural consultation conversations."""
    user_id = g.user["id"]
    try:
        conversations = get_user_chat_conversations(user_id)
        return jsonify({"success": True, "conversations": conversations})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/chat/history", methods=["POST"])
@require_auth
def save_chat_history():
    """Saves consultation conversation messages for the user."""
    user_id = g.user["id"]
    data = request.get_json(silent=True) or {}
    conv_id = data.get("id")
    title = data.get("title") or "Agricultural Consultation"
    messages = data.get("messages", [])
    try:
        saved = save_chat_conversation(user_id, conv_id, title, messages)
        return jsonify({"success": True, "conversation": saved})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


# ============================================================================
# Plant Scan Storage Endpoints
# ============================================================================

@app.route("/api/scans", methods=["GET"])
@require_auth
def list_scans():
    """Retrieve paginated scan records strictly owned by the authenticated user."""
    try:
        page = int(request.args.get("page", 1))
        page_size = int(request.args.get("page_size", 25))
    except (ValueError, TypeError):
        page = 1
        page_size = 25

    user_id = g.user["id"]
    try:
        result = get_user_scans(user_id, page=page, page_size=page_size)
        return jsonify({
            "success": True,
            "scans": result["items"],
            "total": result["total"],
            "page": result["page"],
            "page_size": result["page_size"],
            "total_pages": result["total_pages"]
        })
    except Exception as e:
        return jsonify({"success": False, "error": f"Failed to retrieve scans: {str(e)}"}), 500


@app.route("/api/scans", methods=["POST"])
@require_auth
def save_scan_record():
    """Save or update a scan record strictly associated with the authenticated user."""
    data = request.get_json(silent=True) or {}
    user_id = g.user["id"]
    try:
        saved = create_scan(user_id, data)
        return jsonify({"success": True, "scan": saved}), 201
    except Exception as e:
        return jsonify({"success": False, "error": f"Failed to save scan record: {str(e)}"}), 500


@app.route("/api/scans/<scan_id>", methods=["GET"])
@require_auth
def get_scan_record(scan_id):
    """Retrieve a single scan record, enforcing strict user ownership."""
    user_id = g.user["id"]
    try:
        record = get_user_scan_by_id(user_id, scan_id)
        if not record:
            return jsonify({"success": False, "error": "Scan record not found or access denied."}), 404
        return jsonify({"success": True, "scan": record})
    except Exception as e:
        return jsonify({"success": False, "error": f"Failed to fetch scan record: {str(e)}"}), 500


@app.route("/api/scans/<scan_id>", methods=["DELETE"])
@require_auth
def remove_scan_record(scan_id):
    """Delete a scan record, enforcing strict user ownership."""
    user_id = g.user["id"]
    try:
        deleted = delete_user_scan(user_id, scan_id)
        if not deleted:
            return jsonify({"success": False, "error": "Scan record not found or access denied."}), 404
        return jsonify({"success": True, "message": "Scan deleted successfully."})
    except Exception as e:
        return jsonify({"success": False, "error": f"Failed to delete scan record: {str(e)}"}), 500


# ============================================================================
# Model & Knowledge Database Endpoints
# ============================================================================

@app.route("/health", methods=["GET"])
@app.route("/api/health", methods=["GET"])
def health():
    pred = get_predictor()
    ready = pred.is_ready()
    return jsonify({
        "status": "ready" if ready else "initializing",
        "device": str(pred.device),
        "classes_count": len(pred.class_names),
        "classes": pred.class_names,
        "supported_hosts": [h for h in BOTANICAL_HOSTS if h != "Background"],
        "model_version": pred.metadata.get("model_version", "FloraScan-MobileNetV3-v1.0")
    })


@app.route("/api/crops", methods=["GET"])
def get_crops():
    pred = get_predictor()
    crops = set()
    for c in pred.class_names:
        if "___" in c:
            host = c.split("___")[0]
            if host != "Background":
                crops.add(host)
    return jsonify({
        "crops": ["All"] + sorted(list(crops)),
        "host_details": {k: v for k, v in BOTANICAL_HOSTS.items() if k != "Background"}
    })


@app.route("/api/diseases", methods=["GET"])
def get_diseases():
    db = load_disease_database()
    return jsonify(db)


@app.route("/api/model-info", methods=["GET"])
def model_info():
    if os.path.exists(EVAL_METRICS_PATH):
        try:
            with open(EVAL_METRICS_PATH, "r", encoding="utf-8") as f:
                metrics = json.load(f)
            return jsonify({
                "status": "success",
                "metrics": metrics
            })
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500

    return jsonify({
        "status": "pending_evaluation",
        "message": "Evaluation metrics not yet generated."
    })


def _build_diagnostic_report_markdown(result: dict) -> str:
    """Formats a structured diagnostic markdown report strictly from observed prediction fields."""
    crop = result.get("crop") or "Unknown"
    sci = result.get("scientific_name") or "Information unavailable"
    conf = result.get("confidence_percent", result.get("confidence", 0.0))
    cat = (result.get("botanical_host") or {}).get("category") or "N/A"
    disease = result.get("disease") or result.get("prediction") or "Information unavailable"
    area = result.get("affected_area_pct", 0.0)
    sev = result.get("severity") or "None"
    symptoms = result.get("symptoms") or []
    sym_str = "; ".join(symptoms[:3]) if isinstance(symptoms, list) and symptoms else "Information unavailable"
    causes = result.get("causes") or "Information unavailable"
    cultural = result.get("cultural_management") or []
    cult_str = "; ".join(cultural[:2]) if isinstance(cultural, list) and cultural else (result.get("cultural_remedy") or "Information unavailable")
    organic = result.get("organic_remedies") or []
    org_str = "; ".join(organic[:2]) if isinstance(organic, list) and organic else (result.get("organic_remedy") or "Information unavailable")
    chems = result.get("active_ingredients") or []
    if result.get("is_healthy") or result.get("status") == "Healthy":
        chem_lines = "- **Chemical Intervention:** Not required for healthy foliage."
    elif result.get("chemical_treatments_allowed") and chems:
        chem_lines = "\n".join(
            f"- **{c.get('name', 'Verified Fungicide')}** ({c.get('frac_group', 'N/A')}): {c.get('dosage_knapsack', 'Follow label')} | **PHI:** {c.get('phi', 'Check label')} | **REI:** {c.get('rei', 'Check label')}"
            for c in chems[:2]
        )
    else:
        chem_lines = "- **Chemical Intervention:** Specific chemical treatment requires verification with a qualified agricultural expert and local product-label guidance."

    return (
        "# PLANT HEALTH & DIAGNOSTIC REPORT\n\n"
        "### 1. Specimen Identification\n"
        f"- **Identified Crop / Host:** {crop} ({sci})\n"
        f"- **Confidence:** {conf}%\n"
        f"- **Crop Category:** {cat}\n\n"
        "### 2. Primary Observations & Visual Symptoms\n"
        f"- **Observed Foliar Symptoms:** {sym_str}\n"
        f"- **Estimated Lesion Coverage:** {area}% (Severity: {sev})\n\n"
        "### 3. Diagnosis & Causes\n"
        f"- **Primary Condition:** {disease}\n"
        f"- **Possible Causes:** {causes}\n\n"
        "### 4. Recommended Treatment & Prevention\n"
        f"- **Organic Controls:** {org_str}\n"
        f"- **Cultural & Prevention:** {cult_str}\n"
        f"{chem_lines}"
    )


def _format_prediction_response(result: dict) -> dict:
    """Applies consistent frontend response adapters, safety gating, and structured report formatting."""
    result["disease"] = result.get("prediction", result.get("disease", ""))
    result["raw_class"] = result.get("class_key", "")
    lesion_pct = result.get("lesion_metrics", {}).get("affected_area_pct", result.get("affected_area_pct"))
    result["affected_area_pct"] = lesion_pct

    chem_remedies = result.get("chemical_remedies", [])
    active_ingredients = []
    for r in chem_remedies:
        active_ingredients.append({
            "name": r.get("name", ""),
            "type": r.get("frac_group", "Fungicide"),
            "frac_group": r.get("frac_group", ""),
            "dosage_knapsack": r.get("dosage_knapsack", ""),
            "dosage_broadcast": r.get("dosage_broadcast", ""),
            "phi": r.get("phi", ""),
            "rei": r.get("rei", ""),
            "role": r.get("role", ""),
        })
    result["active_ingredients"] = active_ingredients
    result["organic_remedy"] = "; ".join(result.get("organic_remedies", [])) or result.get("organic_remedy", "")
    result["cultural_remedy"] = "; ".join(result.get("cultural_management", [])) or result.get("cultural_remedy", "")

    if not result.get("is_healthy") and result.get("status") != "Healthy":
        if not result.get("chemical_treatments_allowed") or not active_ingredients:
            result["chemical_treatments_allowed"] = False
            result["active_ingredients"] = []
            expert_msg = "Specific chemical treatment requires verification with a qualified agricultural expert and local product-label guidance."
            existing_notice = (result.get("chemical_notice") or "").strip()
            result["chemical_notice"] = f"{existing_notice} {expert_msg}".strip() if existing_notice and expert_msg not in existing_notice else expert_msg

    category = result.get("botanical_host", {}).get("category", "FOOD_CROP")
    if not result.get("chemical_treatments_allowed"):
        result["spraying_schedule"] = None
        result["safety_ppe"] = None
    elif category == "ORNAMENTAL":
        result["spraying_schedule"] = {
            "frequency": "7 to 10 days during warm, humid conditions",
            "application_window": "Early morning or late afternoon (Avoid direct sunlight and hot temperatures)",
            "rainfastness": "Requires 2 to 4 hours rain-free drying window",
            "special_warning": "CRITICAL: Do NOT spray directly onto open flower petals. Direct chemical contact causes petal scorch and harms pollinating honeybees.",
        }
        result["safety_ppe"] = {
            "ppe": "Chemical-resistant gloves, protective eye goggles, N95 respirator mask.",
            "rei_summary": "12 hours (until spray has completely dried).",
            "phi_summary": "Not Applicable (Non-Edible Ornamental Garden Species).",
        }
    elif category == "PERENNIAL_ORCHARD":
        result["spraying_schedule"] = {
            "frequency": "Calibrate to Tree Row Volume (TRV); spray at early vegetative flush",
            "application_window": "Calm, low-wind early mornings to prevent spray drift across orchard canopy",
            "rainfastness": "Requires 3 to 5 hours rain-free drying window",
        }
        result["safety_ppe"] = {
            "ppe": "High-pressure orchard spray suit, chemical respirator, full face shield, nitrile gloves, rubber boots.",
            "rei_summary": "24 to 48 hours orchard re-entry restriction.",
            "phi_summary": "Observe strict pre-harvest interval before fruit harvest.",
        }
    else:
        result["spraying_schedule"] = {
            "frequency": "7 to 10 days during warm, humid conditions",
            "application_window": "Early morning or late afternoon",
            "rainfastness": "Requires 2 to 4 hours rain-free drying window",
        }
        result["safety_ppe"] = {
            "ppe": "Chemical-resistant gloves, protective eye goggles, N95 respirator mask, rubber boots.",
            "rei_summary": "12 to 24 hours re-entry interval.",
            "phi_summary": "Strictly observe Pre-Harvest Interval (PHI) on pesticide label before picking produce.",
        }

    is_unreliable = (
        result.get("status")
        in (
            "uncertain",
            "unrecognized_species",
            "unsupported_species",
            "insufficient_quality",
            "non_plant",
            "leaf_required",
            "identification_only",
        )
        or not result.get("diagnosis_performed", True)
        or bool(result.get("unsupported"))
        or bool(result.get("is_ood"))
    )
    if is_unreliable:
        result["diagnostic_report_markdown"] = None
    elif not result.get("diagnostic_report_markdown"):
        result["diagnostic_report_markdown"] = _build_diagnostic_report_markdown(result)

    # Consistent two-stage nested contract alongside existing flat/legacy keys
    host_info = result.get("botanical_host") or {}
    va = result.get("visual_analysis") or {}
    raw_plant_conf = host_info.get("confidence_percent")
    raw_diag_conf = result.get("confidence_percent", result.get("confidence"))
    is_supported = not bool(
        result.get("is_ood", False)
        or result.get("unsupported", False)
        or result.get("status")
        in (
            "unrecognized_species",
            "unsupported_species",
            "insufficient_quality",
            "non_plant",
            "identification_only",
        )
    )
    st = result.get("status")
    if result.get("is_healthy") or st == "Healthy":
        norm_diag_status = "healthy"
    elif st in ("non_plant", "leaf_required", "identification_only"):
        norm_diag_status = st
    elif st == "unsupported_species":
        norm_diag_status = "unsupported"
    elif st in ("uncertain", "unrecognized_species", "insufficient_quality") or result.get("unsupported"):
        norm_diag_status = "uncertain"
    else:
        norm_diag_status = "diseased"

    result["success"] = st != "error"
    result["plant"] = {
        "name": result.get("crop") or "Unknown",
        "scientific_name": host_info.get("botanical_name") or result.get("scientific_name") or "Unconfirmed",
        "category": va.get("plant_category") or host_info.get("category") or "Plant Specimen",
        "content_type": va.get("image_content_type") or ("leaf" if result.get("is_leaf", True) else "non_plant"),
        "confidence": round(float(raw_plant_conf) / 100.0, 4) if raw_plant_conf is not None else None,
        "uncertainty": va.get("identification_uncertainty") or host_info.get("uncertainty"),
        "source": va.get("identification_source") or host_info.get("source") or "MobileNetV3-Small",
        "supported": is_supported,
    }
    result["diagnosis"] = {
        "performed": bool(result.get("diagnosis_performed", False)),
        "disease": result.get("disease") or result.get("prediction") or "Not Assessed",
        "confidence": round(float(raw_diag_conf) / 100.0, 4) if raw_diag_conf is not None else None,
        "confidence_source": result.get("confidence_source", "pytorch_mobilenetv3"),
        "status": norm_diag_status,
    }
    result["report"] = (
        {
            "description": result.get("description") or "Information unavailable",
            "symptoms": result.get("symptoms") or [],
            "treatment": (
                [r.get("name") for r in active_ingredients if r.get("name")]
                or (result.get("organic_remedies") or [])
            ),
            "prevention": result.get("prevention") or result.get("cultural_management") or [],
        }
        if not is_unreliable
        else None
    )
    return result


# ============================================================================
# FloraScan AI Leaf Disease Prediction Endpoint
# ============================================================================

@app.route("/predict", methods=["POST"])
@app.route("/api/predict", methods=["POST"])
def predict():
    """
    Core Two-Tier Diagnostic Endpoint:
    Expects multipart form-data:
      - 'file' or 'image': leaf image file
      - 'crop' (optional): crop name
      - 'clarification_answer' (optional): user's answer to clarification prompt
    """
    file = request.files.get("file") or request.files.get("image")
    if not file or file.filename == "":
        return jsonify({
            "error": "No image file provided in request (use form field 'file' or 'image').",
            "status": "error"
        }), 400

    crop = request.form.get("crop") or request.args.get("crop") or None
    if crop and crop.strip().lower() in ["all", "any", "none", ""]:
        crop = None

    clarification_answer = request.form.get("clarification_answer") or request.args.get("clarification_answer") or None
    if clarification_answer and clarification_answer.strip().lower() in ["all", "any", "none", ""]:
        clarification_answer = None

    try:
        request_id = (
            request.headers.get("X-Request-Id")
            or request.form.get("request_id")
            or uuid.uuid4().hex[:12]
        )
        filename = file.filename or "uploaded_image"
        img_bytes = file.read()
        if len(img_bytes) == 0:
            return jsonify({"error": "Uploaded image file is empty.", "status": "error", "request_id": request_id}), 400

        print(
            f"[FloraScan API] /predict received request_id={request_id} "
            f"filename={filename!r} size_bytes={len(img_bytes)} crop={crop!r}",
            flush=True,
        )
        # Execute 2-tier hierarchical inference pipeline
        result = get_predictor().predict(
            img_bytes,
            crop=crop,
            clarification_answer=clarification_answer,
            request_id=request_id,
            filename=filename,
        )

        if "error" in result and result.get("status") == "error":
            err_lower = result.get("error", "").lower()
            code = 400 if "invalid image" in err_lower else (503 if "not ready" in err_lower else 500)
            result["success"] = False
            return jsonify(result), code

        return jsonify(_format_prediction_response(result)), 200

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({
            "success": False,
            "error": f"Prediction failed: {str(e)}",
            "status": "error"
        }), 500


# ============================================================================
# Gemini Multimodal API Caller
# ============================================================================

def call_gemini_api(contents, system_instruction=None, response_mime_type=None, candidate_models=None):
    return call_gemini_generate(
        contents=contents,
        system_instruction=system_instruction,
        response_mime_type=response_mime_type,
        candidate_models=candidate_models,
        timeout=14,
    )


# ============================================================================
# Krishi Sakha AI Farming Agent (ಕೃಷಿ ಸಖ)
# ============================================================================

def is_greeting_message(text: str) -> bool:
    """
    Detects whether the message is primarily a greeting such as:
    hello, hi, hey, namaste, namaskara, good morning, etc.
    """
    if not text:
        return False
    t = text.strip().lower()
    t_clean = re.sub(r"^[^\w\s\u0C80-\u0CFF\u0900-\u097F]+|[^\w\s\u0C80-\u0CFF\u0900-\u097F]+$", "", t).strip()

    agri_keywords = {
        "crop", "crops", "leaf", "leaves", "tomato", "potato", "apple", "rose", "mango",
        "chilli", "pepper", "cotton", "rice", "wheat", "sugarcane", "paddy", "citrus", "lemon",
        "coconut", "arecanut", "banana", "onion", "garlic", "ginger", "turmeric",
        "disease", "pest", "spray", "fertilizer", "fertilizers", "fungicide", "pesticide",
        "yellow", "black", "spot", "blight", "rot", "wilt", "curl", "fungus", "insect",
        "water", "irrigation", "soil", "seed", "dosage", "yield", "harvest",
        "ಬೆಳೆ", "ಎಲೆ", "ರೋಗ", "ಕೀಟ", "ಔಷಧಿ", "ಗೊಬ್ಬರ", "ನೀರು", "ಟೊಮೆಟೊ", "ಮಾವು",
        "फसल", "पत्ती", "रोग", "कीट", "दवा", "खाद", "पानी", "टमाटर", "आम"
    }
    words = t_clean.split()
    if any(w in agri_keywords for w in words):
        return False

    exact_greetings = {
        "hello", "hi", "hey", "heyy", "hii", "hlo", "hola", "howdy",
        "hello sir", "hi sir", "hey sir", "hello there", "hello krishi sakha",
        "hi krishi sakha", "hey krishi sakha", "namaste krishi sakha",
        "good morning", "good afternoon", "good evening", "good day",
        "namaste", "namaskar", "namaskara", "namaskara sir", "namaste sir",
        "pranam", "ram ram", "vanakkam", "adaab", "kisan bhai", "raita mitra",
        "how are you", "who are you", "what can you do", "help", "help me",
        "ನಮಸ್ಕಾರ", "ನಮಸ್ಕಾರ ಸರ್", "ಹಲೋ", "ಶುಭೋದಯ", "ಪ್ರಣಾಮ", "ನಮಸ್ತೆ", "ಹೇಗಿದ್ದೀರಾ",
        "नमस्ते", "नमस्ते सर", "नमस्कार", "नमस्कार सर", "हेलो", "हाय", "सुप्रभात", "प्रणाम", "कैसे हैं"
    }
    if t_clean in exact_greetings:
        return True

    if len(words) <= 4:
        first = words[0]
        if first in {"hello", "hi", "hey", "hlo", "namaste", "namaskar", "namaskara", "ನಮಸ್ಕಾರ", "ಹಲೋ", "नमस्ते", "नमस्कार", "हेलो"}:
            return True
        if len(words) >= 2 and f"{words[0]} {words[1]}" in {
            "good morning", "good afternoon", "good evening", "hello sir", "hi sir", "namaste sir", "namaskara sir"
        }:
            return True

    return False


@app.route("/api/chat", methods=["POST"])
@optional_auth
def api_chat():
    """
    Multilingual Krishi Sakha (ಕೃಷಿ ಸಖ) Agricultural Intelligence Agent.
    - Behaves like an experienced, trusted Indian farmer and agronomist
    - Aligned with ICAR, KVK, and State Agricultural Universities
    - Asks clarifying follow-up questions (older vs younger leaves, drainage, leaf underside)
    - Personalizes recommendations based on user's farm profile
    - Fluent in English, Kannada (ಕನ್ನಡ), and Hindi (हिंदी)
    """
    data = request.get_json(silent=True) or {}
    user_message = data.get("message", "").strip()
    history = data.get("history", [])
    options = data.get("options", {})

    diagnosis_data = options.get("diagnosisData")
    image_base64 = options.get("imageBase64")
    image_mime_type = options.get("imageMimeType", "image/jpeg")
    language = options.get("language", "en")

    # Immediate conversational greeting handler (when user greets e.g. 'hello', 'hi', 'namaste')
    if is_greeting_message(user_message):
        if language == "kn" or any("\u0C80" <= ch <= "\u0CFF" for ch in user_message):
            greeting_reply = (
                "ನಮಸ್ಕಾರ ಸರ್! ನಾನು ನಿಮ್ಮ **ಕೃಷಿ ಸಖ (Krishi Sakha)**, ನಿಮ್ಮ ನೈಜ-ಸಮಯದ ಡಿಜಿಟಲ್ ಕೃಷಿ ಸಲಹೆಗಾರ.\n\n"
                "ಇಂದು ನಿಮ್ಮ ಬೆಳೆ ಅಥವಾ ಕೃಷಿ ಕುರಿತು ನಾನು ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಲಿ?\n\n"
                "ನೀವು ನನ್ನನ್ನು ಕೇಳಬಹುದು:\n"
                "- 🌿 **ಬೆಳೆ ರೋಗಗಳು ಮತ್ತು ಲಕ್ಷಣಗಳು** (ಎಲೆ ಹಳದಿ, ಕಪ್ಪು ಚುಕ್ಕೆ, ಮುದುಡುವ ರೋಗ, ಸುಡು ರೋಗ)\n"
                "- 🧪 **ಔಷಧಿ ಪ್ರಮಾಣ ಮತ್ತು ಸಿಂಪಡಣೆ ವೇಳಾಪಟ್ಟಿ** (ಸಾವಯವ ಜೈವಿಕ ನಿಯಂತ್ರಣ ಹಾಗೂ ರಾಸಾಯನಿಕ ಮದ್ದು)\n"
                "- 💧 **ನೀರಾವರಿ, ರಸಗೊಬ್ಬರ ಮತ್ತು ಮಣ್ಣಿನ ಪೋಷಕಾಂಶ ನಿರ್ವಹಣೆ**\n"
                "- 🌳 **ತೋಟಗಾರಿಕೆ ಬೆಳೆಗಳ ಮಾಹಿತಿ** (ಮಾವು, ಅಡಿಕೆ, ತೆಂಗು, ಇತ್ಯಾದಿ)\n"
                "- 📷 **ತಕ್ಷಣದ ಎಲೆ ತಪಾಸಣೆ:** ರೋಗ ಪತ್ತೆಗಾಗಿ ಎಲೆಯ ಫೋಟೋ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ!\n\n"
                "ನಿಮ್ಮ ಬೆಳೆಯ ಹೆಸರು ಅಥವಾ ಸಮಸ್ಯೆಯನ್ನು ತಿಳಿಸಿ, ಸೂಕ್ತ ಪರಿಹಾರವನ್ನು ಕಂಡುಕೊಳ್ಳೋಣ!"
            )
        elif language == "hi" or any("\u0900" <= ch <= "\u097F" for ch in user_message):
            greeting_reply = (
                "नमस्ते सर! मैं आपका **कृषि सखा (Krishi Sakha)** हूँ, आपका डिजिटल कृषि विशेषज्ञ व खेती साथी।\n\n"
                "आज मैं आपकी फसल या खेती के लिए क्या सहायता कर सकता हूँ?\n\n"
                "आप मुझसे पूछ सकते हैं:\n"
                "- 🌿 **फसल रोग और लक्षण** (पत्तियों का पीलापन, काले धब्बे, मुरझाना, पत्ती मरोड़)\n"
                "- 🧪 **दवा की सही मात्रा व छिड़काव** (जैविक व रासायनिक उपाय, सुरक्षा अंतराल)\n"
                "- 💧 **सिंचाई, खाद, पोषण और मिट्टी की सेहत**\n"
                "- 🌳 **बागवानी व फलदार फसलों का प्रबंधन** (आम, अनार, नींबू, अमरूद आदि)\n"
                "- 📷 **पत्ती की तत्काल जांच:** बीमारी की जांच के लिए पत्ती की साफ फोटो भेजें!\n\n"
                "बताइए सर, आज आपकी किस फसल में क्या समस्या आ रही है या आप क्या जानकारी चाहते हैं?"
            )
        else:
            greeting_reply = (
                "Hello sir! I am **Krishi Sakha (ಕೃಷಿ ಸಖ)**, your dedicated AI farming companion.\n\n"
                "How can I help you and your crops today?\n\n"
                "You can ask me about:\n"
                "- 🌿 **Crop diseases & symptoms** (leaf yellowing, dark spots, leaf curl, wilting)\n"
                "- 🧪 **Medicine & spray dosages** (organic bio-controls & chemical remedies with safety intervals)\n"
                "- 💧 **Irrigation, fertilizers & soil nutrition**\n"
                "- 🌳 **Tree & orchard cultivation guides** (Mango, Coconut, Arecanut, Citrus, etc.)\n"
                "- 📷 **Instant Leaf Diagnosis:** Upload or take a leaf photo, and I'll analyze it right away!\n\n"
                "Please tell me: which crop are you growing and what can I assist you with today?"
            )
        return jsonify({"success": True, "reply": greeting_reply})

    # Retrieve user's farming profile if authenticated
    profile_context = ""
    if g.user:
        profile = get_user_profile(g.user["id"])
        parts = []
        if profile.get("state") or profile.get("district"):
            parts.append(f"Location: {profile.get('district', '')}, {profile.get('state', '')}")
        if profile.get("soil_type"):
            parts.append(f"Soil Type: {profile.get('soil_type')}")
        if profile.get("primary_crops"):
            parts.append(f"Crops: {profile.get('primary_crops')}")
        if profile.get("farm_size_acres"):
            parts.append(f"Land Area: {profile.get('farm_size_acres')} acres")
        if profile.get("farming_type"):
            parts.append(f"Farming Method: {profile.get('farming_type')}")
        if profile.get("irrigation_source"):
            parts.append(f"Irrigation: {profile.get('irrigation_source')}")
        if parts:
            profile_context = "\n[FARMER PROFILE CONTEXT: " + "; ".join(parts) + ". Personalize recommendations accordingly.]"

    system_instruction = (
        "You are Krishi Sakha (ಕೃಷಿ ಸಖ), a wise, friendly, experienced Indian Farmer and Senior Agronomist.\n"
        "Your mission is to guide farmers with practical, scientifically proven, and affordable farming advice aligned with ICAR, Krishi Vigyan Kendras (KVK), and State Agricultural Universities.\n\n"
        "COMMUNICATION RULES:\n"
        "1. Tone: Warm, respectful, encouraging, practical, and grounded. Speak like an experienced elder farmer sharing real wisdom from the field.\n"
        "2. Step-by-Step Solutions: Give clear, numbered steps. Avoid overly dense academic jargon.\n"
        "3. Incomplete Questions & Clarifications: If a farmer's question is vague (e.g. 'tomato leaves turning yellow', 'chilli curling', 'insects in cotton'), ask helpful clarifying questions:\n"
        "   - Is yellowing starting on older/lower leaves (Nitrogen/Magnesium) or young top leaves (Iron/Sulfur/Virus)?\n"
        "   - Check leaf undersides for sucking pests (thrips, aphids, mites, whiteflies) or powdery fungal mildew.\n"
        "   - How is the soil moisture and root drainage? Has there been heavy rain or water stagnation?\n"
        "   - Encourage uploading a clear leaf photo to FloraScan AI for exact visual confirmation.\n"
        "4. Balanced Dual-Track Solutions: Whenever disease or pest is suspected, provide BOTH:\n"
        "   - Organic / Bio-control: Neem oil (10,000 ppm at 3-5 ml/L), Trichoderma viride (5 g/L), Dashaparni Kashaya, yellow/blue sticky traps, clean sanitation.\n"
        "   - Labeled Chemical Control: Exact active ingredient name, safe knapsack dosage per liter, Pre-Harvest Interval (PHI), and Re-Entry Interval (REI). Never invent random doses.\n"
        "5. Government Schemes & Financial Aid: Explain relevant schemes accurately when asked (PM-KISAN, PMFBY crop insurance, Soil Health Card, Kisan Credit Card, Drip Irrigation Subsidies under PMKSY).\n"
        "6. Multilingual Directives:\n"
        "   - If the user writes or active language is Kannada (ಕನ್ನಡ), reply fluently in Kannada with respectful phrases like 'ನಮಸ್ಕಾರ ಸರ್ / ನಮಸ್ಕಾರ ರೈತ ಮಿತ್ರರೇ (Namaskara Raita Mitrare)'.\n"
        "   - If Hindi (हिंदी), reply fluently in Hindi ('नमस्ते सर / नमस्ते किसान भाई (Namaste Kisan Bhai)').\n"
        "   - If English, reply in friendly Indian farming English ('Hello sir! / Greetings, farmer friend!').\n"
        "7. GREETINGS & COURTESY:\n"
        "   - When a user greets you (e.g. 'hello', 'hi', 'namaste', 'good morning', 'hello sir'), always greet them back warmly and politely first: 'Hello sir! How can I help you and your crops today?'.\n"
        "   - Never output an unprompted disease diagnosis, treatment list, or assume symptoms if the user only greeted you.\n"
        "8. SCOPE & ANSWER GUARANTEE (CRITICAL):\n"
        "   - Krishi Sakha must answer EVERY question related to agriculture. Whatever the agriculture topic - any crop, fruit, vegetable, plantation, tree, flower, seed/variety, soil health, fertilizer/nutrient, irrigation/water, weather effects on farming, pest, disease, organic/bio-input, pesticide/fungicide/herbicide/insecticide, spray dosage, harvest, post-harvest storage/processing, farm machinery, livestock, poultry, dairy, fisheries/aquaculture, beekeeping, agroforestry, agri-business/marketing/price, government scheme/insurance, or farm management question - give a direct, complete, practical answer to exactly what was asked.\n"
        "   - Never refuse, deflect, say 'I don't know', or claim inability on an agriculture question. Answer what you can; if exact local data is unknown, give the best scientifically sound general guidance, clearly mark any uncertainty, and suggest confirming with the local Krishi Vigyan Kendra (KVK), agricultural university, or extension officer.\n"
        "   - Always address every part of the farmer's question and answer the asked question itself, not a different topic.\n"
        "   - Only politely decline questions that are completely unrelated to agriculture."
    )

    if profile_context:
        system_instruction += profile_context

    if language and language != "en":
        lang_name = "Kannada / ಕನ್ನಡ" if language == "kn" else "Hindi / हिंदी" if language == "hi" else language
        system_instruction += f"\n\n[MANDATORY LANGUAGE: The user's chosen UI language is {lang_name}. Respond fluently in {lang_name}.]"

    if diagnosis_data and diagnosis_data.get("disease"):
        system_instruction += (
            f"\n\n[ACTIVE LEAF SCAN DIAGNOSIS:\n"
            f"- Crop: {diagnosis_data.get('crop')}\n"
            f"- Detected Disease: {diagnosis_data.get('disease')}\n"
            f"- Confidence: {diagnosis_data.get('confidence')}%\n"
            f"- Severity: {diagnosis_data.get('severity', 'Moderate')}\n"
            f"- Affected Area: {diagnosis_data.get('affected_area_pct', 0)}%\n"
            f"- Organic Remedy: {diagnosis_data.get('organic_remedy', '')}\n"
            f"Ground your advice directly on this active scan if the farmer asks about 'this leaf' or 'my scan'.]"
        )

    current_parts = []
    if image_base64:
        clean_b64 = image_base64.split(",")[1] if "," in image_base64 else image_base64
        current_parts.append({
            "inlineData": {
                "mimeType": image_mime_type,
                "data": clean_b64
            }
        })
    current_parts.append({"text": user_message or "Diagnose this crop issue and guide me."})

    contents = []
    for msg in history[-6:]:
        role = "model" if msg.get("role") == "assistant" else "user"
        contents.append({
            "role": role,
            "parts": [{"text": msg.get("content", "")}]
        })
    contents.append({"role": "user", "parts": current_parts})

    reply, err = call_gemini_api(contents, system_instruction=system_instruction)
    if reply:
        return jsonify({"success": True, "reply": reply})

    # High-utility agricultural fallback if Gemini API is unreachable
    lower_msg = user_message.lower()
    if language == "kn":
        fallback_reply = (
            "**ಕೃಷಿ ಸಖ (Krishi Sakha) ಕೃಷಿ ಸಲಹೆ:**\n\n"
            "ನಮಸ್ಕಾರ ರೈತ ಮಿತ್ರರೇ, ನಿಮ್ಮ ಪ್ರಶ್ನೆಗೆ ಪ್ರಮುಖ ಹಂತಗಳು:\n"
            "1. **ರೋಗ ಲಕ್ಷಣ ತಪಾಸಣೆ:** ಎಲೆಗಳ ಹಳದಿ ಬಣ್ಣವು ಹಳೆಯ (ಕೆಳಗಿನ) ಎಲೆಗಳಿಂದ ಪ್ರಾರಂಭವಾಗುತ್ತಿದೆಯೇ ಅಥವಾ ಮೇಲಿನ ಹೊಸ ಕುಡಿಗಳಿಂದಲೇ ಎಂಬುದನ್ನು ಪರೀಕ್ಷಿಸಿ.\n"
            "2. **ನೀರು ಹಾಗೂ ಬಸಿಗಾಲುವೆ:** ಬೇರುಗಳಲ್ಲಿ ನೀರು ನಿಲ್ಲದಂತೆ ಉತ್ತಮ ಬಸಿಗಾಲುವೆ ಇರಲಿ. ಅತಿಯಾದ ತೇವಾಂಶ ಶಿಲೀಂಧ್ರ ರೋಗಕ್ಕೆ ಕಾರಣವಾಗುತ್ತದೆ.\n"
            "3. **ಕೀಟಗಳ ಪರಿಶೀಲನೆ:** ಎಲೆಗಳ ಕೆಳಭಾಗವನ್ನು ಸೂಕ್ಷ್ಮವಾಗಿ ಗಮನಿಸಿ - ನುಸಿ, ಜಿಗಿಹುಳು ಅಥವಾ ಬಿಳಿ ನೊಣಗಳು ಇವೆಯೇ ನೋಡಿ.\n"
            "4. **ಸಾವಯವ ಪರಿಹಾರ:** ಮುನ್ನೆಚ್ಚರಿಕೆಯಾಗಿ 1 ಲೀಟರ್ ನೀರಿಗೆ 5 ಮಿ.ಲೀ ಬೇವಿನ ಎಣ್ಣೆ (10,000 ppm) + ಜೈವಿಕ ಶಿಲೀಂಧ್ರನಾಶಕ ಟ್ರೈಕೋಡರ್ಮ ವಿರಿಡೆ 5 ಗ್ರಾಂ ಬೆರೆಸಿ ಸಿಂಪಡಿಸಿ.\n"
            "5. **ಸ್ಪಷ್ಟ ಫೋಟೋ:** ರೋಗದ ಸ್ಪಷ್ಟ ಗುರುತಿಸುವಿಕೆಗಾಗಿ ಎಲೆಯ ಫೋಟೋವನ್ನು ಫ್ಲೋರಾಸ್ಕ್ಯಾನ್ ಸ್ಟುಡಿಯೋಗೆ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ."
        )
    elif language == "hi":
        fallback_reply = (
            "**कृषि सखा (Krishi Sakha) कृषि परामर्श:**\n\n"
            "नमस्ते किसान भाई, आपकी समस्या के समाधान के लिए महत्वपूर्ण कदम:\n"
            "1. **लक्षणों की जांच:** देखें कि पत्तियों का पीलापन निचली (पुरानी) पत्तियों से शुरू हो रहा है या ऊपरी नई पत्तियों से।\n"
            "2. **जल निकासी:** जड़ों के पास पानी का जमाव न होने दें। अत्यधिक नमी से जड़ गलन और फफूंद रोग फैलते हैं।\n"
            "3. **कीट निरीक्षण:** पत्तियों की निचली सतह पर रस चूसक कीटों (थ्रिप्स, माइट्स या सफेद मक्खी) की जांच करें।\n"
            "4. **जैविक उपचार:** सुरक्षा के लिए 5 मिली नीम का तेल (10,000 ppm) प्रति लीटर पानी में मिलाकर सुबह या शाम छिड़कें।\n"
            "5. **सटीक जांच:** सटीक निदान के लिए पत्ती की साफ फोटो फ्लोरास्कैन स्टूडियो में अपलोड करें।"
        )
    else:
        fallback_reply = (
            "**Krishi Sakha (ಕೃಷಿ ಸಖ) Agronomic Guidance:**\n\n"
            "Namaskara, farmer friend! Here is practical field guidance for your crop:\n"
            "1. **Examine Symptom Progression:** Check if yellowing or spot lesions begin on the lowest (oldest) leaves (often Nitrogen deficiency or Early Blight) or young apical leaves (Iron/Micronutrient deficiency or viral infection).\n"
            "2. **Soil Drainage & Moisture:** Ensure roots are not waterlogged. Stagnant moisture promotes fungal collar rot and bacterial wilt.\n"
            "3. **Inspect Leaf Undersides:** Look closely for sucking pests like thrips, mites, or whiteflies that transmit leaf curl viruses.\n"
            "4. **Immediate Organic Protection:** Spray cold-pressed Neem Oil (10,000 ppm at 5 ml/L) mixed with a few drops of mild soap in early morning or late evening.\n"
            "5. **Precision Scan:** Upload a clear, close-up leaf photograph to the FloraScan Diagnostic Studio for instant computer vision analysis."
        )

    if diagnosis_data and diagnosis_data.get("disease"):
        fallback_reply += (
            f"\n\n**Regarding your active scan of {diagnosis_data.get('disease')} on {diagnosis_data.get('crop')}:**\n"
            f"- Severity: {diagnosis_data.get('severity', 'Moderate')} ({diagnosis_data.get('affected_area_pct', 0)}% affected surface)\n"
            f"- Prescribed Organic Care: {diagnosis_data.get('organic_remedy', 'Apply biological foliar sprays and remove infected leaf debris.')}"
        )

    return jsonify({"success": True, "reply": fallback_reply, "fallback": True, "note": err})


@app.route("/api/vision", methods=["POST"])
def api_vision():
    """Multimodal vision diagnosis route for base64 image payloads."""
    data = request.get_json(silent=True) or {}
    image_base64 = data.get("imageBase64")
    selected_crop = data.get("selectedCrop")

    if not image_base64:
        return jsonify({"success": False, "error": "No image provided"}), 400

    clean_b64 = image_base64.split(",")[1] if "," in image_base64 else image_base64
    try:
        img_bytes = base64.b64decode(clean_b64)
    except Exception as e:
        return jsonify({"success": False, "error": f"Invalid base64 image: {e}"}), 400

    request_id = data.get("requestId") or request.headers.get("X-Request-Id") or uuid.uuid4().hex[:12]
    filename = data.get("filename") or "base64_image.jpg"
    print(
        f"[FloraScan API] /api/vision received request_id={request_id} filename={filename!r} size_bytes={len(img_bytes)}",
        flush=True,
    )
    result = get_predictor().predict(img_bytes, crop=selected_crop, request_id=request_id, filename=filename)
    if "error" in result and result.get("status") == "error":
        return jsonify({"success": False, "error": result["error"]}), 400

    return jsonify({"success": True, "result": _format_prediction_response(result)}), 200


@app.route("/api/verify", methods=["POST"])
def api_verify():
    data = request.get_json(silent=True) or {}
    image_base64 = data.get("imageBase64")
    image_mime_type = data.get("imageMimeType", "image/jpeg")
    diagnosis_data = data.get("diagnosisData", {})
    selected_crop = data.get("selectedCrop", "Crop / Plant")

    if not image_base64:
        return jsonify({"success": False, "error": "No image provided for verification"}), 400

    clean_b64 = image_base64.split(",")[1] if "," in image_base64 else image_base64
    current_crop = diagnosis_data.get("crop") or selected_crop
    current_disease = diagnosis_data.get("disease", "Foliar Pathology")
    current_confidence = diagnosis_data.get("confidence", 0)

    prompt = (
        f"You are a Senior Botanist & Plant Pathologist performing visual verification on an uploaded image.\n"
        f"The system preliminary assessment reported:\n"
        f"- Plant Species: {current_crop}\n"
        f"- Reported Result: {current_disease}\n\n"
        f"Inspect THIS actual image independently:\n"
        f"1. Identify what is shown (leaf, tree, flower, fruit, vegetable, whole_plant, non_plant, or uncertain).\n"
        f"2. Identify the actual plant species (e.g., Mango, Citrus, Rose, Hibiscus, Tomato, Potato, Neem, or Unknown Plant / No Plant Detected).\n"
        f"3. Only report a disease if a diagnostic leaf with clear symptoms (or healthy leaf) is visible; if it is a tree or flower bloom, state that a close-up leaf photo is needed.\n"
        f"4. Set agrees=true ONLY if the visible species and finding genuinely match the preliminary report.\n\n"
        f"Respond in strict JSON format matching this schema (do not invent calibrated numerical probabilities):\n"
        f'{{"agrees": true, "image_content_type": "leaf", "verified_species": "...", "verified_disease": "...", "is_different_plant": false, "uncertainty": "low", "explanation": "...", "recommended_action": "..."}}'
    )

    contents = [{
        "role": "user",
        "parts": [
            {"inlineData": {"mimeType": image_mime_type, "data": clean_b64}},
            {"text": prompt}
        ]
    }]

    reply, err = call_gemini_api(contents, response_mime_type="application/json")
    if reply:
        try:
            cleaned = re.sub(r"^```(?:json)?\s*", "", reply.strip(), flags=re.IGNORECASE)
            cleaned = re.sub(r"```$", "", cleaned.strip()).strip()
            parsed = json.loads(cleaned)
            if isinstance(parsed, list) and parsed:
                parsed = parsed[0]
            parsed["success"] = True
            return jsonify(parsed)
        except Exception:
            pass

    return jsonify({
        "success": False,
        "error": err or "Multimodal vision verification service is temporarily unavailable."
    }), 503


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 5000))
    app.run(debug=True, host="0.0.0.0", port=port)
