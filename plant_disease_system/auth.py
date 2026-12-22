"""
auth.py - Robust Authentication, Password Hashing & JWT Middleware for Krishi Sakha
Supports:
1. PBKDF2-HMAC-SHA256 password hashing with cryptographic salt
2. HS256 JWT token generation and verification
3. Dual validation: Local secret key & optional remote JWKS
4. Strict route protection decorators (@require_auth, @optional_auth)
"""

import os
import time
import hmac
import hashlib
import secrets
import logging
from functools import wraps
from flask import request, jsonify, g
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
load_dotenv(os.path.join(ROOT_DIR, ".env"))
load_dotenv(os.path.join(BASE_DIR, ".env"))

logger = logging.getLogger("krishi_sakha.auth")

def _get_auth_secret_key() -> str:
    """Requires a cryptographically strong AUTH_SECRET_KEY (>=32 chars); never falls back to a hardcoded secret."""
    secret = (os.getenv("AUTH_SECRET_KEY") or "").strip()
    if len(secret) < 32:
        raise RuntimeError(
            "Server authentication configuration error: AUTH_SECRET_KEY environment variable is missing or shorter than 32 characters."
        )
    return secret


JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_SECONDS = 7 * 24 * 3600  # 7 days

JWKS_URL = os.getenv("JWKS_URL")
_jwks_client = None


def hash_password(password: str) -> str:
    """Hashes a password using PBKDF2-HMAC-SHA256 with a 16-byte random salt."""
    salt = secrets.token_bytes(16)
    kdf = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
    return f"{salt.hex()}${kdf.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verifies a plain password against the stored salt$hash string in constant time."""
    if not stored_hash or "$" not in stored_hash:
        return False
    try:
        salt_hex, kdf_hex = stored_hash.split("$", 1)
        salt = bytes.fromhex(salt_hex)
        expected_kdf = bytes.fromhex(kdf_hex)
        actual_kdf = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
        return hmac.compare_digest(actual_kdf, expected_kdf)
    except Exception as e:
        logger.warning(f"Password verification error: {e}")
        return False


def generate_jwt(user: dict) -> str:
    """Generates a signed HS256 JWT containing user identity and expiration."""
    import jwt
    now = int(time.time())
    payload = {
        "sub": str(user.get("id")),
        "id": str(user.get("id")),
        "email": user.get("email"),
        "name": user.get("name"),
        "provider": user.get("provider", "email"),
        "iat": now,
        "nbf": now,
        "exp": now + JWT_EXPIRATION_SECONDS,
        "iss": "krishi-sakha-api"
    }
    return jwt.encode(payload, _get_auth_secret_key(), algorithm=JWT_ALGORITHM)


def validate_jwt(token: str) -> dict:
    """
    Validates a JWT token:
    1. First tries local HS256 signature using required AUTH_SECRET_KEY
    2. Falls back to JWKS if configured
    """
    import jwt
    from jwt import ExpiredSignatureError, InvalidTokenError
    secret = (os.getenv("AUTH_SECRET_KEY") or "").strip()
    if len(secret) >= 32:
        try:
            payload = jwt.decode(
                token,
                secret,
                algorithms=[JWT_ALGORITHM],
                options={"verify_exp": True, "verify_nbf": True, "require": ["exp"]}
            )
            user_id = payload.get("sub") or payload.get("id") or payload.get("userId")
            if not user_id:
                raise InvalidTokenError("JWT missing user subject ('sub') claim.")
            payload["derived_user_id"] = str(user_id)
            return payload
        except ExpiredSignatureError:
            raise
        except InvalidTokenError as local_err:
            if not JWKS_URL:
                raise local_err
    elif not JWKS_URL:
        raise RuntimeError(
            "Server authentication configuration error: AUTH_SECRET_KEY environment variable is missing or shorter than 32 characters."
        )

    # 2. Try remote JWKS if configured
    try:
        from jwt import PyJWKClient
        global _jwks_client
        if _jwks_client is None:
            _jwks_client = PyJWKClient(JWKS_URL, cache_jwk_set=True, lifespan=3600)
        signing_key = _jwks_client.get_signing_key_from_jwt(token)
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["EdDSA", "Ed25519", "RS256", "ES256"],
            options={"verify_exp": True}
        )
        user_id = payload.get("sub") or payload.get("id")
        payload["derived_user_id"] = str(user_id)
        return payload
    except Exception as jwks_err:
        logger.debug(f"JWKS validation failed: {jwks_err}")
        raise InvalidTokenError("Token signature validation failed.")


def require_auth(f):
    """
    Decorator for Flask routes requiring cryptographic JWT validation.
    Extracts Bearer token from 'Authorization' header, validates signature,
    and sets flask.g.user with the verified identity.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        from jwt import ExpiredSignatureError, InvalidTokenError
        auth_header = request.headers.get("Authorization", "")
        if not auth_header or not auth_header.startswith("Bearer "):
            return jsonify({
                "success": False,
                "error": "Authentication required. Missing or malformed 'Authorization: Bearer <token>' header."
            }), 401

        token = auth_header.split(" ", 1)[1].strip()
        if not token:
            return jsonify({
                "success": False,
                "error": "Bearer token is empty."
            }), 401

        try:
            payload = validate_jwt(token)
            g.user = {
                "id": payload["derived_user_id"],
                "email": payload.get("email"),
                "name": payload.get("name"),
                "claims": payload
            }
        except ExpiredSignatureError:
            return jsonify({
                "success": False,
                "error": "Session token has expired. Please sign in again."
            }), 401
        except (InvalidTokenError, ValueError) as e:
            return jsonify({
                "success": False,
                "error": f"Invalid session token: {str(e)}"
            }), 401
        except RuntimeError:
            return jsonify({
                "success": False,
                "error": "Authentication service is unavailable (server secret not configured)."
            }), 503
        except Exception:
            return jsonify({
                "success": False,
                "error": "Authentication validation failed."
            }), 401

        return f(*args, **kwargs)
    return decorated_function


def optional_auth(f):
    """
    Optional authentication decorator:
    Populates flask.g.user if a valid Bearer token is provided; otherwise sets g.user = None.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        g.user = None
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ", 1)[1].strip()
            if token:
                try:
                    payload = validate_jwt(token)
                    g.user = {
                        "id": payload["derived_user_id"],
                        "email": payload.get("email"),
                        "name": payload.get("name"),
                        "claims": payload
                    }
                except Exception:
                    g.user = None
        return f(*args, **kwargs)
    return decorated_function
