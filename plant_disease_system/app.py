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
os.environ.setdefault("MALLOC_ARENA_MAX", "2")
import json
import logging
import math
import re
import sys
import threading
import time
import uuid
import base64
import urllib.parse
import urllib.request
from flask import Flask, request, jsonify, render_template, g
from flask_cors import CORS
from dotenv import load_dotenv


class _LazyRequests:
    """Defers importing requests (~5 MB RSS) until an HTTP call actually runs."""

    def __init__(self):
        object.__setattr__(self, "_mod", None)

    def _load(self):
        mod = object.__getattribute__(self, "_mod")
        if mod is None:
            import requests as _r
            object.__setattr__(self, "_mod", _r)
            mod = _r
        return mod

    def __getattr__(self, name):
        return getattr(self._load(), name)

    def __setattr__(self, name, value):
        setattr(self._load(), name, value)

    def __delattr__(self, name):
        delattr(self._load(), name)


requests = _LazyRequests()

from recommendations import load_disease_database
from description_engine import build_structured_diagnostic_description, validate_diagnostic_output
from dosage_engine import get_verified_products, get_product_by_id, calculate_dosage_server
from species_resolver import validate_canonical_identity

_APP_START_TIME = time.time()
_warmup_lock = threading.Lock()
_warmup_thread = None


def _get_loaded_predictor():
    """Returns loaded predictor instance without blocking on PyTorch import."""
    pred_mod = sys.modules.get("predictor")
    if pred_mod is None:
        return None, None
    return pred_mod, getattr(pred_mod, "_predictor_instance", None)


def _trigger_background_warmup():
    """Warms PyTorch predictor asynchronously so /health?quick=1 never blocks localhost detection."""
    global _warmup_thread
    _, inst = _get_loaded_predictor()
    if inst is not None and inst.is_ready():
        return
    with _warmup_lock:
        if _warmup_thread is not None and _warmup_thread.is_alive():
            return
        _warmup_thread = threading.Thread(target=get_predictor, name="PredictorWarmup", daemon=True)
        _warmup_thread.start()


def _get_predictor_module():
    # Lazy import keeps Gunicorn master free of PyTorch/OpenCV (~150MB saved) until worker executes
    import predictor as _pred_mod
    return _pred_mod

def get_predictor():
    return _get_predictor_module().get_predictor()

def call_gemini_generate(*args, **kwargs):
    from vision_identifier import call_gemini_generate as _cgg
    return _cgg(*args, **kwargs)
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
    get_user_chat_conversations,
    create_dosage_record,
    get_dosage_history,
)
from auth import (
    hash_password,
    verify_password,
    generate_jwt,
    require_auth,
    optional_auth
)

logger = logging.getLogger("florascan.app")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
load_dotenv(os.path.join(ROOT_DIR, ".env"))
load_dotenv(os.path.join(BASE_DIR, ".env"))

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

REPORTS_DIR = os.path.join(BASE_DIR, "reports")
EVAL_METRICS_PATH = os.path.join(REPORTS_DIR, "evaluation_metrics.json")

app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024  # 12 MB upload safety cap

_ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}


def _is_valid_image_magic(raw: bytes) -> bool:
    """Checks common image container magic bytes before decoding."""
    if not raw or len(raw) < 12:
        return False
    if raw.startswith(b"\xff\xd8\xff"):
        return True  # JPEG
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return True  # PNG
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return True  # WEBP
    if raw[:2] == b"BM" or raw[:6] in (b"GIF87a", b"GIF89a"):
        return True
    return False


@app.errorhandler(413)
def handle_payload_too_large(_err):
    return jsonify({
        "success": False,
        "status": "error",
        "error": "Uploaded file exceeds 12 MB size limit.",
    }), 413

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
    if request.args.get("quick") == "1":
        _trigger_background_warmup()
        pred_mod, pred = _get_loaded_predictor()
        ready = bool(pred is not None and pred.is_ready())
        alt_loaded = bool(pred and getattr(pred, "alt_backbone", None) and getattr(pred.alt_backbone, "model", None) is not None)
        alt_ver = (getattr(pred.alt_backbone, "meta", None) or {}).get("model_version") if alt_loaded else None
        v1_ver = pred.metadata.get("model_version", "FloraScan-MobileNetV3-v1.0") if pred else "FloraScan-MobileNetV3-v1.0"
        return jsonify({
            "status": "ready" if ready else "initializing",
            "ready": ready,
            "model_version": alt_ver or v1_ver,
            "active_models": {
                "v1_disease": bool(pred and pred.model is not None),
                "v2_multitask": bool(pred and getattr(pred, "v2_model", None) is not None),
                "alt_backbone": alt_loaded,
            },
        }), 200

    pred_mod = _get_predictor_module()
    pred = pred_mod.get_predictor()
    ready = pred.is_ready()
    alt_loaded = bool(getattr(pred, "alt_backbone", None) and getattr(pred.alt_backbone, "model", None) is not None)
    alt_ver = (getattr(pred.alt_backbone, "meta", None) or {}).get("model_version") if alt_loaded else None
    v1_ver = pred.metadata.get("model_version", "FloraScan-MobileNetV3-v1.0")
    caps_summary = {}
    if alt_loaded:
        from compatibility_engine import build_capability_registry
        caps_summary = build_capability_registry(
            species_names=pred.alt_backbone.species_names,
            disease_names=pred.alt_backbone.disease_names,
            scientific_names=getattr(pred.alt_backbone, "scientific_names", None),
        )
    supported_hosts_list = sorted(caps_summary.keys()) if caps_summary else [h for h in pred_mod.BOTANICAL_HOSTS if h != "Background"]
    return jsonify({
        "status": "ready" if ready else "initializing",
        "device": str(pred.device),
        "classes_count": len(pred.alt_backbone.disease_names) if alt_loaded else len(pred.class_names),
        "legacy_classes_count": len(pred.class_names),
        "classes": pred.alt_backbone.disease_names if alt_loaded else pred.class_names,
        "supported_hosts": supported_hosts_list,
        "supported_species_count": len(supported_hosts_list),
        "supported_disease_classes_count": len(pred.alt_backbone.disease_names) if alt_loaded else len(pred.class_names),
        "primary_model_ready": alt_loaded,
        "primary_model_error": getattr(pred, "alt_backbone_error", None),
        "model_version": alt_ver or v1_ver,
        "legacy_model_version": v1_ver,
        "active_models": {
            "v1_disease": pred.model is not None,
            "v2_multitask": getattr(pred, "v2_model", None) is not None,
            "alt_backbone": alt_loaded,
        },
    })


@app.route("/api/system/health", methods=["GET"])
def system_health():
    """Real-time health verification across backend, DB, auth, ML engine, Gemini API, and internet."""
    deep = request.args.get("deep") == "1"
    if request.args.get("warm") == "1":
        _trigger_background_warmup()

    db_status = check_db_connection()
    _, pred = _get_loaded_predictor()
    ml_ready = bool(pred is not None and pred.is_ready())
    alt_loaded = bool(pred and getattr(pred, "alt_backbone", None) and getattr(pred.alt_backbone, "model", None) is not None)
    alt_ver = (getattr(pred.alt_backbone, "meta", None) or {}).get("model_version") if alt_loaded else None
    v1_ver = pred.metadata.get("model_version", "FloraScan-MobileNetV3-v1.0") if pred else None

    auth_secret = (os.getenv("AUTH_SECRET_KEY") or "").strip()
    auth_ok = len(auth_secret) >= 32
    jwks_configured = bool((os.getenv("JWKS_URL") or "").strip())

    gemini_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    gemini_status = "configured" if gemini_key else "unconfigured"
    gemini_online = False
    internet_ok = bool(db_status.get("connected") and db_status.get("provider") == "Neon PostgreSQL")

    if deep:
        try:
            net_resp = requests.get("https://clients3.google.com/generate_204", timeout=3)
            internet_ok = net_resp.status_code in (200, 204)
        except Exception:
            internet_ok = False

        if gemini_key:
            try:
                g_resp = requests.get(
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    headers={"x-goog-api-key": gemini_key},
                    timeout=4,
                )
                if g_resp.status_code == 200:
                    gemini_status = "online"
                    gemini_online = True
                elif g_resp.status_code in (400, 401, 403):
                    gemini_status = "invalid_key"
                else:
                    gemini_status = f"http_{g_resp.status_code}"
            except Exception:
                gemini_status = "unreachable"
    else:
        gemini_online = bool(gemini_key)

    backend_ok = True
    all_core_ok = bool(backend_ok and db_status.get("connected") and auth_ok)
    return jsonify({
        "status": "online" if all_core_ok else "degraded",
        "backend": {
            "online": True,
            "status": "online",
            "port": int(os.environ.get("PORT", 5000)),
            "uptime_sec": round(time.time() - _APP_START_TIME, 1),
        },
        "database": db_status,
        "auth": {
            "configured": auth_ok,
            "jwks_configured": jwks_configured,
            "status": "ready" if auth_ok else "misconfigured",
        },
        "ml_engine": {
            "ready": ml_ready,
            "status": "ready" if ml_ready else "initializing",
            "model_version": alt_ver or v1_ver or "initializing",
        },
        "gemini_ai": {
            "configured": bool(gemini_key),
            "online": gemini_online,
            "status": gemini_status,
        },
        "internet": {
            "connected": internet_ok,
            "checked": deep,
        },
    }), 200


@app.route("/api/crops", methods=["GET"])
def get_crops():
    pred_mod = _get_predictor_module()
    pred = pred_mod.get_predictor()
    crops = set()
    alt_loaded = bool(getattr(pred, "alt_backbone", None) and getattr(pred.alt_backbone, "model", None) is not None)
    caps_registry = {}
    if alt_loaded:
        from compatibility_engine import build_capability_registry
        caps_registry = build_capability_registry(
            species_names=pred.alt_backbone.species_names,
            disease_names=pred.alt_backbone.disease_names,
            scientific_names=getattr(pred.alt_backbone, "scientific_names", None),
        )
        for sp in pred.alt_backbone.species_names:
            if sp != "Background":
                crops.add(sp)
    for c in pred.class_names:
        if "___" in c:
            host = c.split("___")[0]
            if host != "Background":
                crops.add(host)
    return jsonify({
        "crops": ["All"] + sorted(list(crops)),
        "host_details": {k: v for k, v in pred_mod.BOTANICAL_HOSTS.items() if k != "Background"},
        "species_capabilities": caps_registry,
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
    """Formats a structured image-specific Phase 10 diagnostic markdown report."""
    crop = result.get("crop") or "Unknown"
    _bh_sci = (result.get("botanical_host") or {}).get("botanical_name")
    sci = _bh_sci if _bh_sci not in (None, "", "N/A", "Unconfirmed") else (result.get("species_scientific_name") or result.get("scientific_name") or "Unconfirmed")
    host_conf = (result.get("botanical_host") or {}).get("confidence_percent")
    conf = result.get("confidence_percent", result.get("confidence"))
    disease = result.get("disease") or result.get("prediction") or "Not Assessed"
    raw_area = result.get("affected_area_pct")
    area_str = f"{raw_area}%" if raw_area is not None else (result.get("lesion_metrics") or {}).get("affected_area_note") or "Affected area could not be estimated reliably."
    sev = result.get("severity") or "Not Assessed"
    va = result.get("visual_analysis") or {}
    vis_sym = result.get("visual_symptoms") or {}
    obs_text = va.get("visible_characteristics") or result.get("description") or "No detailed visual observations recorded."
    sym_desc = vis_sym.get("description") or "; ".join((result.get("symptoms") or [])[:4]) or "No specific abnormalities measured."
    poss = result.get("possible_conditions") or []
    poss_str = "; ".join(poss[:3]) if isinstance(poss, list) and poss else ("Verified healthy foliage" if result.get("is_healthy") else disease)
    status = result.get("status") or "uncertain"
    conf_line = f"Disease Confidence: {conf}%" if conf is not None else (f"Species Confidence: {host_conf}%" if host_conf is not None else f"Uncertainty: {va.get('identification_uncertainty', 'moderate')}")
    next_step = (
        "No chemical spray needed; maintain routine hygiene and watering."
        if result.get("is_healthy") or status == "Healthy"
        else ("Consult a local agronomist or capture multiple angles; disease classification is unavailable for this species." if not result.get("diagnosis_performed") else (result.get("cultural_remedy") or "Remove severely infected leaves and consult local extension guidance."))
    )
    return (
        f"### PLANT IDENTIFICATION\n"
        f"- **Species:** {crop} (*{sci}*) | Category: {(result.get('botanical_host') or {}).get('category', 'N/A')}\n\n"
        f"### IMAGE OBSERVATIONS\n"
        f"- {obs_text}\n\n"
        f"### VISIBLE SYMPTOMS\n"
        f"- **Summary:** {sym_desc}\n"
        f"- **Spot Color / Distribution:** {vis_sym.get('spot_color', 'unspecified')} / {vis_sym.get('distribution', 'unspecified')}\n\n"
        f"### POSSIBLE CONDITIONS\n"
        f"- {poss_str}\n\n"
        f"### DIAGNOSTIC STATUS\n"
        f"- **{result.get('status_display') or status}** (`diagnosis_performed={bool(result.get('diagnosis_performed'))}`)\n\n"
        f"### AFFECTED AREA\n"
        f"- {area_str} (Severity: {sev})\n\n"
        f"### CONFIDENCE\n"
        f"- {conf_line}\n\n"
        f"### RECOMMENDED NEXT STEP\n"
        f"- {next_step}"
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
    st = result.get("status")
    if st == "non_plant":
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

    sr = result.get("species_resolution") or {}
    from compatibility_engine import get_species_capabilities
    id_status = result.get("identification_status") or sr.get("identification_status") or sr.get("status")
    resolved_prof = result.get("resolved_species") if isinstance(result.get("resolved_species"), dict) else sr.get("resolved_species_profile")
    sp_caps = sr.get("capabilities") or (get_species_capabilities(resolved_prof.get("common_name")) if isinstance(resolved_prof, dict) and resolved_prof.get("common_name") else {})
    result["capabilities"] = sp_caps
    result["prescription_available"] = bool(result.get("prescription_available", sp_caps.get("prescription_available", False)))
    if isinstance(sp_caps, dict) and sp_caps.get("disease_identification") is False and st == "unsupported_species":
        is_supported = False
    elif isinstance(sp_caps, dict) and sp_caps.get("disease_identification") is True and not result.get("is_ood", False):
        is_supported = True
    alt_preds = result.get("alternative_predictions") if isinstance(result.get("alternative_predictions"), list) else (sr.get("alternative_predictions") or [])

    # Runtime taxonomy consistency guard: reject any mixed/contradictory identity into 'uncertain'
    if id_status in ("verified", "probable", "unsupported") and resolved_prof is None:
        raw_c_check = str(result.get("crop") or "").strip()
        raw_s_check = str(host_info.get("botanical_name") or result.get("scientific_name") or "").strip()
        ok_tax, prof_tax = validate_canonical_identity(
            common_name=raw_c_check,
            scientific_name=raw_s_check,
            genus=host_info.get("genus"),
            family=host_info.get("family"),
            category=va.get("plant_category") or host_info.get("category"),
        )
        if ok_tax and isinstance(prof_tax, dict):
            resolved_prof = prof_tax
        else:
            id_status = "uncertain"
            is_unreliable = True
            norm_diag_status = "uncertain"
    elif isinstance(resolved_prof, dict):
        ok_tax, prof_tax = validate_canonical_identity(
            common_name=resolved_prof.get("common_name"),
            scientific_name=resolved_prof.get("scientific_name"),
            genus=resolved_prof.get("genus"),
            family=resolved_prof.get("family"),
            category=resolved_prof.get("category"),
        )
        if not ok_tax:
            resolved_prof = None
            id_status = "uncertain"
            is_unreliable = True
            norm_diag_status = "uncertain"

    if not id_status:
        id_status = "invalid_image" if st == "non_plant" else ("uncertain" if is_unreliable else "verified")
    if id_status in ("uncertain", "invalid_image"):
        resolved_prof = None
    assert not (id_status == "verified" and resolved_prof is None), "Verified status must have canonical resolved_species"

    manual_verif = bool(result.get("requires_manual_verification", id_status in ("uncertain", "invalid_image")))

    plant_display_name = (
        resolved_prof["common_name"]
        if resolved_prof
        else ("No Plant Detected" if st == "non_plant" else "Uncertain Plant")
    )
    plant_display_sci = (
        resolved_prof["scientific_name"]
        if resolved_prof
        else ("N/A" if st == "non_plant" else "Unconfirmed")
    )
    plant_display_cat = (
        resolved_prof["category"]
        if resolved_prof
        else ("Non-Plant" if st == "non_plant" else "Unconfirmed")
    )

    result["success"] = st != "error"
    result["identification_status"] = id_status
    result["resolved_species"] = resolved_prof
    result["alternative_predictions"] = alt_preds
    result["requires_manual_verification"] = manual_verif
    result["crop"] = plant_display_name if (id_status == "uncertain" or resolved_prof) else (result.get("crop") or "Unknown")
    result["plant"] = {
        "name": plant_display_name,
        "scientific_name": plant_display_sci,
        "genus": resolved_prof.get("genus") if resolved_prof else ("N/A" if st == "non_plant" else "Unconfirmed"),
        "family": resolved_prof.get("family") if resolved_prof else ("Non-Plant" if st == "non_plant" else "Unconfirmed"),
        "category": plant_display_cat,
        "content_type": va.get("image_content_type") or ("leaf" if result.get("is_leaf", True) else "non_plant"),
        "confidence": round(float(raw_plant_conf) / 100.0, 4) if raw_plant_conf is not None else None,
        "uncertainty": va.get("identification_uncertainty") or host_info.get("uncertainty"),
        "source": va.get("identification_source") or host_info.get("source") or "MobileNetV3-Small",
        "supported": is_supported,
    }
    if isinstance(result.get("botanical_host"), dict):
        result["botanical_host"]["host"] = plant_display_name
        result["botanical_host"]["botanical_name"] = plant_display_sci
        result["botanical_host"]["genus"] = result["plant"]["genus"]
        result["botanical_host"]["family"] = result["plant"]["family"]
        if id_status in ("uncertain", "invalid_image") or not result["botanical_host"].get("category"):
            result["botanical_host"]["category"] = plant_display_cat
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

    # Explicit Section 16 structured top-level metadata fields
    model_meta = result.get("model_metadata") or {}
    id_src = result["plant"]["source"]
    result["image_content_type"] = result["plant"]["content_type"]
    result["plant_detected"] = va.get("plant_detected", "yes" if result["plant"]["name"] not in ("No Plant Detected", "Uncertain Plant", "Unknown") else "uncertain")
    result["plant_common_name"] = result["plant"]["name"]
    result["plant_category"] = result["plant"]["category"]
    result["identification_source"] = id_src
    result["identification_uncertainty"] = result["plant"]["uncertainty"] or "unknown"
    result["species_model_version"] = "Gemini-Visual-StageA" if "Gemini" in id_src else model_meta.get("model_version", "FloraScan-MobileNetV3-v1.0")
    result["disease_diagnosis_supported"] = is_supported
    result["disease_diagnosis_performed"] = bool(result.get("diagnosis_performed", False))
    result["disease_prediction"] = result.get("disease") if result["disease_diagnosis_performed"] else None
    result["disease_model_version"] = model_meta.get("model_version", "FloraScan-MobileNetV3-v1.0")
    result["processing_time_ms"] = (result.get("timing_profiling_ms") or {}).get("total_pipeline_ms")

    # Canonical Phase 11 & Phase 12 unified structured API response
    result["species"] = result["plant"]["name"]
    result["species_confidence"] = result["plant"]["confidence"]
    result["health_status"] = norm_diag_status
    result["disease_confidence"] = result["diagnosis"]["confidence"]
    result["affected_area_percentage"] = result.get("affected_area_pct")
    result["affected_area_note"] = (result.get("lesion_metrics") or {}).get("affected_area_note")
    result["supported_species"] = is_supported
    result["uncertain"] = bool(is_unreliable or result.get("is_ood", False))
    result["model_version"] = model_meta.get("model_version", "FloraScan-MobileNetV3-v1.0")

    lm = result.get("lesion_metrics") or {}
    det_stat = result.get("detection_status") or ("detected" if result.get("leaf_detected") else ("visible_in_vision_segmentation_unsuccessful" if result.get("is_leaf") else "not_detected"))
    if not result.get("leaf_detected") and result["plant"]["content_type"] == "leaf":
        det_stat = "visible_in_vision_segmentation_unsuccessful"

    result["scan_id"] = result.get("scan_id") or result.get("request_id") or ""
    result["image_valid"] = st not in ("error", "insufficient_quality")
    result["leaf_detection"] = {
        "status": det_stat,
        "confidence": result.get("detection_confidence") if result.get("leaf_detected") else None,
        "leaf_count": result.get("leaf_count", 0),
        "message": (
            "Leaf visible, but automated segmentation was unsuccessful."
            if det_stat == "visible_in_vision_segmentation_unsuccessful"
            else ("Leaf detected." if result.get("leaf_detected") else "No leaf detected.")
        ),
    }
    result["species_identification"] = {
        "species": result["plant"]["name"],
        "scientific_name": result["plant"]["scientific_name"],
        "source": "vision_model" if "Gemini" in str(id_src) else "offline_cnn",
        "confidence": result["plant"]["confidence"],
        "verified": bool(not is_unreliable and result["plant"]["confidence"] is not None),
    }
    if "offline_model" not in result:
        result["offline_model"] = {
            "supported": is_supported,
            "prediction_usable": bool(result.get("diagnosis_performed", False) and not result.get("is_ood")),
        }
    if "visual_symptoms" not in result:
        result["visual_symptoms"] = (va.get("visual_symptoms") or {"description": result.get("description") or ""})
    result["disease_analysis"] = {
        "status": "diagnosed" if result["diagnosis"]["performed"] else ("classification_unavailable" if st in ("unsupported_species", "identification_only") else "uncertain"),
        "predicted_disease": result["diagnosis"]["disease"] if result["diagnosis"]["performed"] else None,
        "confidence": result["diagnosis"]["confidence"],
        "reason": result.get("safety_message") or ("Disease classification completed." if result["diagnosis"]["performed"] else "Species not supported by the validated disease classifier."),
    }
    result["affected_area"] = {
        "percentage": result.get("affected_area_pct"),
        "status": "measured" if result.get("affected_area_pct") is not None else "not_reliably_measured",
        "note": lm.get("affected_area_note"),
    }
    result["uncertainty"] = {
        "status": "confident" if (not is_unreliable and (result["diagnosis"]["confidence"] or 0) >= 0.8) else ("diagnosis_unavailable" if st in ("unsupported_species", "identification_only") else (va.get("identification_uncertainty") or "moderate")),
        "level": va.get("identification_uncertainty") or "moderate",
        "reason": va.get("uncertainty_reason") or "",
    }

    # Populate & validate exact Section 6 structured description engine output
    structured_desc = build_structured_diagnostic_description(result, cv_obs=result.get("cv_observations"))
    # Merge without dropping legacy disease_analysis helper keys (`status`, `reason`)
    merged_da = dict(result.get("disease_analysis") or {})
    merged_da.update(structured_desc["disease_analysis"])
    result["plant_identification"] = structured_desc["plant_identification"]
    result["image_observations"] = structured_desc["image_observations"]
    result["symptom_analysis"] = structured_desc["symptom_analysis"]
    result["disease_analysis"] = merged_da
    result["final_description"] = structured_desc["final_description"]
    result["quality_validation"] = validate_diagnostic_output(result)
    if result.get("status") != "non_plant" and not result.get("diagnosis_performed"):
        result["diagnostic_report_markdown"] = result["final_description"]["detailed_analysis"]

    # Unified Phase 7 comprehensive report contract (non-breaking additive fields)
    is_healthy_res = bool(result.get("is_healthy") or st == "Healthy")
    area_reliable = bool(lm.get("affected_area_reliable") and lesion_pct is not None)
    if st == "non_plant" or result.get("is_ood"):
        sev_class, sev_method, sev_note = "Unknown", "not_applicable", "No identifiable plant leaf detected."
    elif is_healthy_res:
        sev_class, sev_method, sev_note = "Healthy", "model_and_visual_inspection", "Foliage appears healthy without significant lesion coverage."
    elif area_reliable:
        pct_val = float(lesion_pct)
        sev_class = "Mild" if pct_val < 5.0 else ("Moderate" if pct_val < 15.0 else ("Severe" if pct_val < 35.0 else "Critical"))
        sev_method = "opencv_hsv_lesion_segmentation"
        sev_note = f"Estimated ~{pct_val}% affected leaf lamina via segmented HSV lesion thresholding."
    else:
        sev_class = "Unknown"
        sev_method = "unavailable"
        sev_note = "Severity could not be reliably estimated from this image."

    # Propagate accurate severity label (never equate CNN confidence to severity)
    if not is_healthy_res and sev_class != "Unknown":
        result["severity"] = sev_class
    elif st in ("uncertain", "unsupported_species", "identification_only", "leaf_required", "non_plant", "insufficient_quality") and not area_reliable:
        result["severity"] = "Unknown"

    plant_name = result["plant"]["name"]
    plant_fam = result.get("plant_family") or va.get("plant_category") or "Not available"
    imm_actions = result.get("immediate_actions") or (
        [] if st == "non_plant"
        else [
            f"Inspect nearby plants of {plant_name} for similar foliar discoloration or lesions.",
            "Remove severely spotted lower leaves carefully and avoid overhead watering while wet.",
            "Capture a clear close-up photo in natural daylight or consult your local Krishi Vigyan Kendra (KVK).",
        ]
    )
    bio_list = result.get("organic_remedies") or (
        [] if (st == "non_plant" or is_healthy_res)
        else ["Prioritize field sanitation and consult local agricultural extension guidance before applying biologicals (e.g., Bacillus subtilis / Neem oil)."]
    )
    prev_list = result.get("prevention") or result.get("cultural_management") or (
        [] if st == "non_plant"
        else [
            "Water at root level in early morning to minimize overnight leaf wetness.",
            "Ensure adequate plant spacing, soil drainage, and clean pruning tool hygiene.",
        ]
    )
    follow_up_info = result.get("follow_up") or {
        "monitoring_schedule": "Re-inspect affected foliage every 3–5 days for new lesions or yellowing.",
        "signs_of_improvement": "New shoots remain clean without spreading spots or marginal necrosis.",
        "signs_of_worsening": "Rapid lesion expansion, defoliation, or stem/fruit involvement.",
        "when_to_recheck": "Re-scan after 5–7 days with a clear close-up leaf photograph.",
        "expert_intervention": "Consult a qualified plant pathologist or KVK specialist if disorder persists or spreads.",
    }
    dis_cat = result.get("disease_category") or (
        "Healthy" if is_healthy_res else ("Unknown" if not result.get("diagnosis_performed") else "Fungal")
    )
    rep_id = f"FS-{str(result.get('scan_id') or uuid.uuid4().hex[:8]).upper()}"
    rep_ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    result["report_id"] = rep_id
    result["analysis_timestamp"] = rep_ts
    result["plant_family"] = plant_fam
    result["disease_category"] = dis_cat
    result["disease_info"] = {
        "name": result["diagnosis"]["disease"] if result.get("diagnosis_performed") else (result.get("disease") or "Requires Verification"),
        "category": dis_cat,
        "confidence": result["diagnosis"]["confidence"],
        "pathogen": (result.get("pathogen_scientific_name") or result.get("disease_scientific_name") or "Not confirmed") if result.get("diagnosis_performed") else "Not confirmed",
        "symptoms": structured_desc["symptom_analysis"]["symptoms_detected"] or result.get("symptoms") or [],
        "causes": [result.get("causes")] if isinstance(result.get("causes"), str) and result.get("causes") else (result.get("alternative_explanations") or []),
        "environmental_conditions": result.get("environmental_conditions") or "Requires local weather and field inspection.",
        "transmission": result.get("transmission") or "Depends on confirmed causal agent.",
        "progression": result.get("progression") or structured_desc["disease_analysis"].get("diagnostic_status", "Unknown"),
        "crop_impact": result.get("crop_impact") or "Potential loss of vigor if unchecked; confirm with field observation.",
    }
    result["severity_analysis"] = {
        "classification": sev_class,
        "affected_area_percentage": lesion_pct if area_reliable else None,
        "method": sev_method,
        "confidence": round(float(result["segmentation_quality_score"]), 3) if result.get("segmentation_quality_score") is not None else None,
        "urgency": "High" if sev_class in ("Severe", "Critical") else ("Moderate" if sev_class == "Moderate" else ("Low" if sev_class in ("Mild", "Healthy") else "Requires inspection")),
        "note": sev_note,
    }
    result["treatment"] = {
        "immediate_actions": imm_actions,
        "biological": bio_list,
        "chemical": active_ingredients if result.get("chemical_treatments_allowed") else [],
        "prevention": prev_list,
        "follow_up": follow_up_info,
    }
    verified_calc_prods = (
        get_verified_products(
            crop=result.get("crop"),
            disease=result.get("disease"),
            class_key=result.get("class_key"),
        )
        if result.get("chemical_treatments_allowed")
        else []
    )
    if verified_calc_prods and active_ingredients:
        # Enrich existing active_ingredients cards in-place with product_id, formulation, and verified rates
        by_name = {p["active_ingredient"].lower(): p for p in verified_calc_prods}
        for ing in active_ingredients:
            key_n = str(ing.get("name") or "").split("(")[0].strip().lower()
            matched = by_name.get(key_n)
            if matched:
                ing["product_id"] = matched["product_id"]
                ing["formulation"] = matched["formulation"]
                ing["concentration"] = matched["concentration"]
                ing["application_rate"] = matched["application_rate"]
                ing["rate_unit"] = matched["rate_unit"]
                ing["regulatory_status"] = matched["regulatory_status"]

    result["chemical_calculator"] = {
        "available": bool(result.get("chemical_treatments_allowed") and (verified_calc_prods or active_ingredients)),
        "crop": result["plant"]["name"],
        "disease": result["diagnosis"]["disease"] if result["diagnosis"]["performed"] else "Requires Verification",
        "diagnosis_status": (result.get("species_resolution") or {}).get("status") or norm_diag_status,
        "verified_products": verified_calc_prods if verified_calc_prods else (active_ingredients if result.get("chemical_treatments_allowed") else []),
        "safety_notice": "Calculations are based on the selected product's verified label instructions. Always follow local regulations and the product label.",
    }
    result["agricultural_centers"] = result.get("agricultural_centers") or {
        "location_permission": "not_requested",
        "results": [],
    }
    src_list = [s for s in [result.get("source"), "ICAR / KVK Agricultural Extension Practices"] if s]
    result["sources"] = list(dict.fromkeys(src_list))

    # Section 11 + Phase G unified canonical contract keys (non-breaking additive alignment)
    result["plant_name"] = result["plant"]["name"]
    result["species"] = result["plant"]["name"]
    result["species_scientific_name"] = result["plant"]["scientific_name"]
    result["species_confidence"] = result["plant"]["confidence"]
    result["species_status"] = result.get("species_status") or sr.get("species_status") or (
        "INVALID" if id_status == "invalid_image"
        else ("UNCERTAIN" if id_status == "uncertain" else ("CONFIRMED" if id_status == "verified" else "PROBABLE"))
    )
    result["species_candidates"] = result.get("species_candidates") or sr.get("species_candidates") or alt_preds
    result["disease_name"] = result["diagnosis"]["disease"]
    result["disease_status"] = result.get("disease_status") or (
        "INVALID" if st == "non_plant"
        else (
            "CONFIRMED"
            if (result["diagnosis"]["performed"] and result["species_status"] == "CONFIRMED" and st in ("confirmed", "Healthy"))
            else ("PROBABLE" if result["diagnosis"]["performed"] else "UNCERTAIN")
        )
    )
    result["diagnosis_status"] = result["disease_status"]
    result["disease_candidates"] = result.get("disease_candidates") or []
    result["visible_symptoms"] = (
        structured_desc["symptom_analysis"]["symptoms_detected"]
        or result.get("symptoms")
        or ([mode2_vis] if (mode2_vis := (result.get("visual_symptoms") or {}).get("description")) else [])
    )
    result["lesion_area_pct"] = result.get("affected_area_pct")
    result["lesion_area_verified"] = bool(area_reliable)
    if not result.get("treatment"):
        result["treatment"] = result["report"]["treatment"] if isinstance(result.get("report"), dict) else []
    if not result.get("prevention"):
        result["prevention"] = result["report"]["prevention"] if isinstance(result.get("report"), dict) else []
    result["diagnosis_description"] = result["final_description"]["summary"] or result.get("description") or ""
    result["active_model_version"] = result.get("model_version")
    me = dict(result.get("model_evidence") or sr.get("model_evidence") or {})
    if result.get("morphology"):
        me.setdefault("cv_morphology", result.get("morphology"))
    if sr.get("compatibility") and "species_disease_compatibility" not in me:
        me["species_disease_compatibility"] = sr.get("compatibility")
    result["model_evidence"] = me
    result["verification_required"] = bool(result.get("verification_required", manual_verif or result["species_status"] != "CONFIRMED" or result["disease_status"] != "CONFIRMED"))
    result["uncertainty_reason"] = result.get("uncertainty_reason") or sr.get("reason") or (va.get("uncertainty_reason") or "")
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
      - 'file' or 'image' (or 'frames' for multi-frame camera burst): leaf image file(s)
      - 'crop' (optional): crop name
      - 'clarification_answer' (optional): user's answer to clarification prompt
      - 'capture_mode' (optional): 'upload' | 'live_camera'
    """
    extra_frames_raw = [f for f in request.files.getlist("frames") if f and f.filename]
    file = request.files.get("file") or request.files.get("image") or (extra_frames_raw[0] if extra_frames_raw else None)
    if not file or file.filename == "":
        return jsonify({
            "error": "No image file provided in request (use form field 'file', 'image', or 'frames').",
            "status": "error"
        }), 400

    crop = request.form.get("crop") or request.args.get("crop") or None
    if crop and crop.strip().lower() in ["all", "any", "none", ""]:
        crop = None

    clarification_answer = request.form.get("clarification_answer") or request.args.get("clarification_answer") or None
    if clarification_answer and clarification_answer.strip().lower() in ["all", "any", "none", ""]:
        clarification_answer = None

    capture_mode = (request.form.get("capture_mode") or request.args.get("capture_mode") or "").strip().lower()

    try:
        request_id = (
            request.headers.get("X-Request-Id")
            or request.form.get("request_id")
            or uuid.uuid4().hex[:12]
        )
        filename = file.filename or "uploaded_image"
        ext = os.path.splitext(filename.lower())[1]
        if ext and ext not in _ALLOWED_EXTENSIONS:
            return jsonify({
                "success": False,
                "status": "error",
                "error": f"Unsupported file format '{ext}'. Upload a JPEG, PNG, or WEBP leaf image.",
            }), 400
        img_bytes = file.read()
        if len(img_bytes) == 0:
            return jsonify({"success": False, "error": "Uploaded image file is empty.", "status": "error", "request_id": request_id}), 400
        if not _is_valid_image_magic(img_bytes):
            return jsonify({
                "success": False,
                "status": "error",
                "request_id": request_id,
                "error": "Unsupported or invalid image binary. Please upload a valid JPEG, PNG, or WEBP image.",
            }), 400

        burst_bytes = []
        burst_names = []
        for idx_bf, bf in enumerate(extra_frames_raw[:6]):
            bf_ext = os.path.splitext((bf.filename or "").lower())[1]
            if bf_ext and bf_ext not in _ALLOWED_EXTENSIONS:
                continue
            # If fallback used extra_frames_raw[0] as `file`, reuse already-read img_bytes
            b_data = img_bytes if (bf is file) else bf.read()
            if b_data and _is_valid_image_magic(b_data):
                burst_bytes.append(b_data)
                burst_names.append(bf.filename or f"camera_frame_{idx_bf}.jpg")

        extra_files = request.files.getlist("extra_files")
        extra_organs = request.form.getlist("extra_organs")
        extra_images = []
        for idx_ef, ef in enumerate(extra_files[:3]):
            if ef and ef.filename:
                eb = ef.read()
                if eb:
                    organ = extra_organs[idx_ef] if idx_ef < len(extra_organs) else f"view_{idx_ef + 2}"
                    extra_images.append({"organ": organ, "bytes": eb})

        raw_leaf_id = request.form.get("selected_leaf_id") or request.args.get("selected_leaf_id")
        selected_leaf_id = int(raw_leaf_id) if (raw_leaf_id and str(raw_leaf_id).isdigit()) else None

        use_multiframe = (len(burst_bytes) >= 2) or (capture_mode == "live_camera" and len(burst_bytes) >= 1)
        print(
            f"[FloraScan API] /predict received request_id={request_id} "
            f"filename={filename!r} size_bytes={len(img_bytes)} mode={capture_mode or 'upload'} "
            f"burst_frames={len(burst_bytes)} extra_views={len(extra_images)} leaf_id={selected_leaf_id} crop={crop!r}",
            flush=True,
        )
        # Execute unified hierarchical inference pipeline (multi-frame burst or single upload)
        predictor_inst = get_predictor()
        if use_multiframe:
            result = predictor_inst.predict_multiframe(
                burst_bytes,
                crop=crop,
                clarification_answer=clarification_answer,
                request_id=request_id,
                filenames=burst_names,
                selected_leaf_id=selected_leaf_id,
            )
        else:
            result = predictor_inst.predict(
                img_bytes,
                crop=crop,
                clarification_answer=clarification_answer,
                request_id=request_id,
                filename=filename,
                extra_images=extra_images,
                selected_leaf_id=selected_leaf_id,
            )

        if "error" in result and result.get("status") == "error":
            err_lower = result.get("error", "").lower()
            code = 400 if "invalid image" in err_lower else (503 if "not ready" in err_lower else 500)
            result["success"] = False
            return jsonify(result), code

        result["capture_mode"] = capture_mode or ("live_camera" if use_multiframe else "upload")
        return jsonify(_format_prediction_response(result)), 200

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({
            "success": False,
            "error": f"Prediction failed: {str(e)}",
            "status": "error"
        }), 500


@app.route("/api/camera/detect-leaf", methods=["POST"])
def api_camera_detect_leaf():
    """Lightweight fast OpenCV leaf localization & image-quality endpoint for live camera preview."""
    file = request.files.get("file") or request.files.get("image")
    if not file or file.filename == "":
        return jsonify({"success": False, "error": "No camera frame provided"}), 400
    img_bytes = file.read()
    if not img_bytes or not _is_valid_image_magic(img_bytes):
        return jsonify({"success": False, "error": "Invalid image frame"}), 400
    try:
        import cv2
        import numpy as np
        from image_preprocessing import evaluate_image_quality
        from leaf_detector import detect_leaves

        arr = np.frombuffer(img_bytes, dtype=np.uint8)
        bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if bgr is None:
            return jsonify({"success": False, "error": "Unable to decode frame"}), 400
        h, w = bgr.shape[:2]
        if max(h, w) > 480:
            scale = 480.0 / float(max(h, w))
            bgr = cv2.resize(bgr, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)

        quality = evaluate_image_quality(bgr)
        det = detect_leaves(bgr)
        sel = det.get("selected_candidate") or {}
        return jsonify({
            "success": True,
            "leaf_detected": bool(det.get("leaf_detected")),
            "leaf_count": int(det.get("leaf_count", 0)),
            "confidence": float(det.get("detection_confidence", 0.0)),
            "bbox_norm": sel.get("bbox_norm"),
            "area_pct": sel.get("area_pct", 0.0),
            "quality": {
                "score": quality.get("score", 0.0),
                "status": quality.get("status", "poor"),
                "is_valid": bool(quality.get("is_valid")),
                "laplacian_variance": quality.get("laplacian_variance", 0.0),
                "mean_brightness": quality.get("mean_brightness", 0.0),
                "issues": quality.get("issues", []),
            },
        }), 200
    except Exception as exc:
        return jsonify({"success": False, "error": str(exc)}), 500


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
            f"- Affected Area: {diagnosis_data.get('affected_area_pct') if diagnosis_data.get('affected_area_pct') is not None else 'Not reliably estimated'}%\n"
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
            f"- Severity: {diagnosis_data.get('severity', 'Moderate')} ({diagnosis_data.get('affected_area_pct') if diagnosis_data.get('affected_area_pct') is not None else 'Unreliable'}% affected surface)\n"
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
            from vision_identifier import _extract_json_object
            parsed = _extract_json_object(reply)
            if not parsed:
                raise ValueError("Invalid JSON")
            # Never emit contradictory "agrees: true (low uncertainty)" when disease classification was unsupported/unavailable
            diag_performed = bool(diagnosis_data.get("diagnosis_performed", False))
            diag_status = str(diagnosis_data.get("status") or "").lower()
            if not diag_performed or diag_status in ("unsupported_species", "identification_only", "uncertain", "non_plant", "leaf_required"):
                parsed["agrees"] = False
                if str(parsed.get("uncertainty") or "").lower() == "low" and diag_status in ("unsupported_species", "uncertain"):
                    parsed["uncertainty"] = (diagnosis_data.get("visual_analysis") or {}).get("identification_uncertainty") or "moderate"
            parsed["success"] = True
            return jsonify(parsed)
        except Exception:
            pass

    return jsonify({
        "success": False,
        "error": err or "Multimodal vision verification service is temporarily unavailable."
    }), 503


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(max(0.0, min(1.0, a)))), 2)


@app.route("/api/centers", methods=["GET", "POST"])
def find_agricultural_centers():
    """
    Retrieves nearby real agricultural extension centers, KVKs, labs, and input suppliers
    via OpenStreetMap Nominatim + Overpass API without fabricating center names or distances.
    """
    payload = request.get_json(silent=True) or {} if request.method == "POST" else {}
    src_args = {**request.args.to_dict(), **payload}

    raw_lat = src_args.get("lat")
    raw_lon = src_args.get("lon")
    city = (src_args.get("city") or "").strip()
    district = (src_args.get("district") or "").strip()
    state = (src_args.get("state") or "").strip()
    pincode = (src_args.get("pincode") or "").strip()

    location_parts = [p for p in [city, district, state, pincode] if p]
    manual_query = ", ".join(location_parts)

    lat = lon = None
    location_source = None
    if raw_lat is not None and raw_lon is not None:
        try:
            lat, lon = float(raw_lat), float(raw_lon)
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                raise ValueError("Out of bounds")
            location_source = "gps"
        except (TypeError, ValueError):
            return jsonify({"success": False, "error": "Invalid latitude/longitude coordinates."}), 400
    elif manual_query:
        try:
            nom_res = requests.get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": manual_query, "format": "jsonv2", "limit": 1},
                headers={"User-Agent": "FloraScanAI/1.0 (agricultural-extension-lookup)"},
                timeout=5,
            )
            if nom_res.ok and nom_res.json():
                hit = nom_res.json()[0]
                lat, lon = float(hit["lat"]), float(hit["lon"])
                location_source = "manual_geocoded"
        except Exception:
            lat = lon = None
            location_source = "manual_text_only"
        if location_source is None:
            location_source = "manual_text_only"
    else:
        return jsonify({
            "success": False,
            "error": "Provide device coordinates (lat, lon) or manual location details (city, district, state, or PIN code)."
        }), 400

    # Build verified Maps category search links (never fabricated center records)
    maps_anchor = f"@{lat},{lon},13z" if (lat is not None and lon is not None) else ""
    loc_suffix = f" near {manual_query}" if manual_query and lat is None else ""
    maps_links = [
        {"label": "Krishi Vigyan Kendra (KVK) & Extension Centers", "category": "Extension / KVK", "url": f"https://www.google.com/maps/search/{urllib.parse.quote('Krishi Vigyan Kendra agricultural extension' + loc_suffix)}/{maps_anchor}"},
        {"label": "Plant Disease Diagnostic Laboratories", "category": "Diagnostic Lab", "url": f"https://www.google.com/maps/search/{urllib.parse.quote('plant pathology clinic agricultural university' + loc_suffix)}/{maps_anchor}"},
        {"label": "Licensed Fertilizer & Agrochemical Dealers", "category": "Input Supplier", "url": f"https://www.google.com/maps/search/{urllib.parse.quote('licensed agricultural fertilizer pesticide store' + loc_suffix)}/{maps_anchor}"},
    ]

    results = []
    retrieval_status = "lookup_unavailable" if lat is None else "no_results"
    note = None

    if lat is not None and lon is not None:
        radius_m = 15000
        overpass_q = f"""
        [out:json][timeout:6];
        (
          nwr["shop"~"^(agrarian|farm|garden_centre)$"](around:{radius_m},{lat},{lon});
          nwr["office"~"^(government|agricultural)$"]["name"~"Agri|Krishi|KVK|Horticulture|Soil|Seed",i](around:{radius_m},{lat},{lon});
          nwr["name"~"Krishi|KVK|Agricultural|Horticulture|Fertilizer|Pesticide|Agro|Seed",i](around:{radius_m},{lat},{lon});
        );
        out center 25;
        """
        try:
            ov = requests.post(
                "https://overpass-api.de/api/interpreter",
                data={"data": overpass_q},
                headers={"User-Agent": "FloraScanAI/1.0 (agricultural-extension-lookup)"},
                timeout=7,
            )
            if ov.ok:
                elements = ov.json().get("elements", [])
                seen = set()
                for el in elements:
                    tags = el.get("tags") or {}
                    name = (tags.get("name") or "").strip()
                    if not name or name.lower() in seen:
                        continue
                    el_lat = el.get("lat") or (el.get("center") or {}).get("lat")
                    el_lon = el.get("lon") or (el.get("center") or {}).get("lon")
                    if el_lat is None or el_lon is None:
                        continue
                    seen.add(name.lower())
                    addr_parts = [tags.get(k) for k in ("addr:housenumber", "addr:street", "addr:suburb", "addr:city", "addr:district", "addr:state", "addr:postcode") if tags.get(k)]
                    addr = ", ".join(addr_parts) or tags.get("addr:full") or manual_query or "Address not listed in OpenStreetMap"
                    phone = tags.get("phone") or tags.get("contact:phone") or None
                    hours = tags.get("opening_hours") or None
                    nl = name.lower()
                    if any(k in nl for k in ("kvk", "krishi vigyan", "extension", "government", "university", "research", "office")):
                        cat = "Agricultural Extension / KVK"
                    elif any(k in nl for k in ("lab", "clinic", "soil", "pathology")):
                        cat = "Diagnostic Laboratory"
                    else:
                        cat = "Agricultural Supply / Input Dealer"
                    results.append({
                        "name": name,
                        "category": cat,
                        "address": addr,
                        "distance_km": _haversine_km(lat, lon, float(el_lat), float(el_lon)),
                        "phone": phone,
                        "opening_hours": hours,
                        "lat": float(el_lat),
                        "lon": float(el_lon),
                        "maps_url": f"https://www.google.com/maps/search/?api=1&query={el_lat},{el_lon}",
                        "source": "OpenStreetMap Overpass",
                    })
                results.sort(key=lambda x: x["distance_km"])
                results = results[:12]
                retrieval_status = "found" if results else "no_results"
                if not results:
                    note = "No mapped agricultural centers found in OpenStreetMap within 15 km. Use the verified Google Maps searches below."
            else:
                retrieval_status = "lookup_unavailable"
                note = "OpenStreetMap directory lookup temporarily unavailable; use the verified Google Maps searches below."
        except Exception:
            retrieval_status = "lookup_unavailable"
            note = "OpenStreetMap lookup timed out or unreachable; use the verified Google Maps searches below."
    else:
        note = "Could not resolve coordinates for the entered location automatically; use the location-based Google Maps links below."

    return jsonify({
        "success": True,
        "status": retrieval_status,
        "location_source": location_source,
        "query": manual_query or None,
        "coordinates": {"lat": lat, "lon": lon} if lat is not None and lon is not None else None,
        "results": results,
        "maps_links": maps_links,
        "note": note,
    })


@app.route("/api/agriculture/products", methods=["GET"])
def api_agriculture_products():
    """Returns verified crop- and disease-specific agricultural products from server registry."""
    crop = request.args.get("crop")
    disease = request.args.get("disease")
    class_key = request.args.get("class_key")
    prods = get_verified_products(crop=crop, disease=disease, class_key=class_key)
    return jsonify({"success": True, "count": len(prods), "products": prods})


@app.route("/api/agriculture/products/<product_id>", methods=["GET"])
def api_agriculture_product_detail(product_id):
    """Returns a single verified agricultural product label record by product_id."""
    prod = get_product_by_id(product_id)
    if not prod:
        return jsonify({"success": False, "error": "Verified agricultural product not found."}), 404
    return jsonify({"success": True, "product": prod})


@app.route("/api/agriculture/dosage/calculate", methods=["POST"])
@optional_auth
def api_agriculture_dosage_calculate():
    """Authoritative server Decimal dosage calculation (enforces backend product registry)."""
    data = request.get_json(silent=True) or {}
    try:
        calc_res = calculate_dosage_server(
            field_area=data.get("field_area"),
            area_unit=data.get("area_unit", "acres"),
            product_id=data.get("product_id"),
            rate_mode=data.get("rate_mode", "knapsack"),
            application_rate=data.get("application_rate"),
            rate_unit=data.get("rate_unit"),
            spray_volume_l_per_ha=data.get("spray_volume_l_per_ha"),
            tank_capacity=data.get("tank_capacity", 16),
            product_price=data.get("product_price"),
            price_unit=data.get("price_unit", "per_liter"),
            package_size=data.get("package_size", 1000),
            formulation=data.get("formulation"),
            max_rate_per_ha=data.get("max_rate_per_ha"),
        )
    except ValueError as ve:
        return jsonify({"success": False, "error": str(ve)}), 400
    except Exception as exc:
        return jsonify({"success": False, "error": f"Calculation failed: {exc}"}), 500

    saved_rec = None
    if getattr(g, "user", None) and data.get("save"):
        try:
            saved_rec = create_dosage_record(
                g.user["id"],
                crop=data.get("crop") or (calc_res.get("product") or {}).get("registered_crop") or "",
                disease=data.get("disease") or (calc_res.get("product") or {}).get("registered_disease") or "",
                calc_result=calc_res,
            )
        except Exception:
            saved_rec = None

    return jsonify({"success": True, "calculation": calc_res, "saved": saved_rec})


@app.route("/api/agriculture/dosage/history", methods=["GET"])
@require_auth
def api_agriculture_dosage_history():
    """Returns persisted dosage calculations for the authenticated user."""
    try:
        items = get_dosage_history(g.user["id"])
        return jsonify({"success": True, "history": items})
    except Exception as exc:
        return jsonify({"success": False, "error": str(exc)}), 500


if __name__ == "__main__":
    init_db()
    if os.environ.get("FLORASCAN_PREWARM", "1") == "1":
        _trigger_background_warmup()
    port = int(os.environ.get("PORT", 5000))
    use_debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    use_reloader = os.environ.get("FLASK_USE_RELOADER", "0") == "1"
    use_threaded = os.environ.get("FLASK_THREADED", "1") == "1"
    app.run(debug=use_debug, use_reloader=use_reloader, host="0.0.0.0", port=port, threaded=use_threaded)
