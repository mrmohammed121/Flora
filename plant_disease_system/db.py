"""
db.py - Resilient Dual-Driver Database Engine for Krishi Sakha & FloraScan AI
Supports:
1. Neon Serverless PostgreSQL (when DATABASE_URL is reachable)
2. Local SQLite fallback (krishi_sakha.db) when PostgreSQL is not configured or network-isolated
Enforces:
- Strict parameterization to eliminate SQL injection
- Hashed passwords and secure user isolation
- Complete support for users, user_profiles, plant_scans, chat_conversations, and saved_advice
"""

import os
import socket
import time
import json
import sqlite3
import logging
import urllib.request
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse, quote
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
load_dotenv(os.path.join(ROOT_DIR, ".env"))
load_dotenv(os.path.join(BASE_DIR, ".env"))

logger = logging.getLogger("krishi_sakha.db")
SQLITE_DB_PATH = os.path.join(BASE_DIR, "krishi_sakha.db")

_active_driver = None  # 'postgres' or 'sqlite'
_pool = None
_cached_pg_hostaddr = None
_cached_pg_hostaddr_exp = 0.0


def _resolve_pg_hostaddr(hostname: str):
    """Falls back to DNS-over-HTTPS A-record lookup when local OS DNS fails to resolve *.neon.tech."""
    global _cached_pg_hostaddr, _cached_pg_hostaddr_exp
    if not hostname:
        return None
    try:
        socket.getaddrinfo(hostname, 5432)
        return None
    except socket.gaierror:
        now = time.time()
        if _cached_pg_hostaddr and now < _cached_pg_hostaddr_exp:
            return _cached_pg_hostaddr
        url = f"https://dns.google/resolve?name={quote(hostname)}&type=A"
        try:
            with urllib.request.urlopen(url, timeout=4) as resp:
                answers = json.loads(resp.read().decode("utf-8")).get("Answer", [])
            for ans in answers:
                if ans.get("type") == 1 and ans.get("data"):
                    _cached_pg_hostaddr = ans["data"]
                    _cached_pg_hostaddr_exp = now + 300.0
                    return _cached_pg_hostaddr
        except Exception:
            return None
    return None


def _connect_postgres(connect_timeout: int = 8):
    """Opens a TLS-verified psycopg connection using hostaddr fallback only if OS DNS fails."""
    import psycopg
    raw_url = os.getenv("DATABASE_URL")
    conn_str = normalize_neon_url(raw_url)
    host = urlparse(conn_str).hostname
    hostaddr = _resolve_pg_hostaddr(host)
    if hostaddr:
        return psycopg.connect(conn_str, hostaddr=hostaddr, connect_timeout=connect_timeout)
    return psycopg.connect(conn_str, connect_timeout=connect_timeout)


def normalize_neon_url(url: str) -> str:
    """Ensure the Neon connection string enforces SSL (sslmode=require)."""
    if not url:
        return url
    parsed = urlparse(url)
    query_params = parse_qs(parsed.query)
    if "sslmode" not in query_params:
        query_params["sslmode"] = ["require"]
    new_query = urlencode(query_params, doseq=True)
    return urlunparse(parsed._replace(query=new_query))


def is_postgres_accessible() -> bool:
    """Test if configured DATABASE_URL is genuinely reachable in DNS and network."""
    if not os.getenv("DATABASE_URL"):
        return False
    try:
        with _connect_postgres(connect_timeout=8) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")
                return True
    except Exception as e:
        logger.debug(f"Postgres check failed ({e}); defaulting to resilient SQLite engine.")
        return False


def get_driver_mode() -> str:
    """Determine whether to operate in Postgres or SQLite mode."""
    global _active_driver
    if _active_driver is not None:
        return _active_driver

    if is_postgres_accessible():
        _active_driver = "postgres"
        logger.info("Database Engine: Neon Serverless PostgreSQL (Active)")
    else:
        _active_driver = "sqlite"
        logger.info(f"Database Engine: Local Resilient SQLite at {SQLITE_DB_PATH}")
    return _active_driver


def get_connection():
    """Returns a database connection based on active engine."""
    mode = get_driver_mode()
    if mode == "postgres":
        return _connect_postgres(connect_timeout=8), "postgres"
    else:
        conn = sqlite3.connect(SQLITE_DB_PATH, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn, "sqlite"


def check_db_connection() -> dict:
    """Diagnostic check returning real database health, provider, and latency."""
    global _active_driver
    # Re-probe Postgres if a URL is configured and we previously latched onto local fallback during cold wake
    if _active_driver == "sqlite" and os.getenv("DATABASE_URL"):
        _active_driver = None
    mode = get_driver_mode()
    start_time = time.time()
    try:
        conn, driver = get_connection()
        with conn:
            cur = conn.cursor()
            if driver == "postgres":
                cur.execute("SELECT 1 AS ping, current_database() AS db_name, version() AS pg_version;")
                row = cur.fetchone()
                latency_ms = round((time.time() - start_time) * 1000, 2)
                return {
                    "status": "connected",
                    "connected": True,
                    "provider": "Neon PostgreSQL",
                    "database": row[1] if row else "neondb",
                    "latency_ms": latency_ms,
                    "version": row[2].split(" on ")[0] if row else "PostgreSQL"
                }
            else:
                cur.execute("SELECT 1 AS ping, sqlite_version() AS sq_version;")
                row = cur.fetchone()
                latency_ms = round((time.time() - start_time) * 1000, 2)
                return {
                    "status": "connected",
                    "connected": True,
                    "provider": "SQLite (Local Resilient Storage)",
                    "database": "krishi_sakha.db",
                    "latency_ms": latency_ms,
                    "version": f"SQLite {row[1]}" if row else "SQLite 3"
                }
    except Exception as e:
        return {
            "status": "error",
            "connected": False,
            "error": str(e),
            "message": "Database ping failed."
        }


def init_db() -> dict:
    """
    Idempotent schema initialization:
    Creates tables for users, user_profiles, plant_scans, chat_conversations, and saved_advice.
    """
    mode = get_driver_mode()
    try:
        conn, driver = get_connection()
        with conn:
            cur = conn.cursor()
            if driver == "postgres":
                cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id VARCHAR(64) PRIMARY KEY,
                    email VARCHAR(256) UNIQUE NOT NULL,
                    password_hash VARCHAR(256),
                    name VARCHAR(256),
                    provider VARCHAR(64) DEFAULT 'email',
                    avatar_url TEXT,
                    status VARCHAR(32) DEFAULT 'active',
                    last_login TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS user_profiles (
                    user_id VARCHAR(64) PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                    state VARCHAR(128),
                    district VARCHAR(128),
                    village VARCHAR(128),
                    soil_type VARCHAR(128),
                    farm_size_acres DOUBLE PRECISION DEFAULT 0.0,
                    preferred_language VARCHAR(32) DEFAULT 'en',
                    primary_crops TEXT,
                    farming_type VARCHAR(64) DEFAULT 'mixed',
                    irrigation_source VARCHAR(128),
                    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS plant_scans (
                    id VARCHAR(64) PRIMARY KEY,
                    user_id VARCHAR(128) NOT NULL DEFAULT 'anonymous',
                    crop VARCHAR(128) NOT NULL,
                    disease_name VARCHAR(256) NOT NULL,
                    scientific_name VARCHAR(256),
                    confidence DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                    severity VARCHAR(64) DEFAULT 'Moderate',
                    lesion_area_pct DOUBLE PRECISION DEFAULT 0.0,
                    status VARCHAR(64) DEFAULT 'Infected',
                    diagnosis JSONB DEFAULT '{}'::jsonb,
                    chemical_overview TEXT,
                    tank_mix TEXT,
                    thumbnail TEXT,
                    notes TEXT,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS saved_advice (
                    id VARCHAR(64) PRIMARY KEY,
                    user_id VARCHAR(128) NOT NULL,
                    title VARCHAR(256) NOT NULL,
                    category VARCHAR(64) DEFAULT 'Agronomy',
                    crop VARCHAR(128),
                    content TEXT NOT NULL,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS chat_conversations (
                    id VARCHAR(64) PRIMARY KEY,
                    user_id VARCHAR(128) NOT NULL,
                    title VARCHAR(256),
                    messages JSONB DEFAULT '[]'::jsonb,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS dosage_calculations (
                    id VARCHAR(64) PRIMARY KEY,
                    user_id VARCHAR(128) NOT NULL,
                    product_id VARCHAR(160),
                    product_name VARCHAR(256),
                    crop VARCHAR(128),
                    disease VARCHAR(256),
                    field_area DOUBLE PRECISION NOT NULL,
                    area_unit VARCHAR(32) NOT NULL,
                    area_hectares DOUBLE PRECISION NOT NULL,
                    tank_capacity DOUBLE PRECISION NOT NULL,
                    result_json JSONB DEFAULT '{}'::jsonb,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
                );

                CREATE INDEX IF NOT EXISTS idx_plant_scans_user_id ON plant_scans (user_id);
                CREATE INDEX IF NOT EXISTS idx_saved_advice_user_id ON saved_advice (user_id);
                CREATE INDEX IF NOT EXISTS idx_chat_conversations_user ON chat_conversations (user_id);
                CREATE INDEX IF NOT EXISTS idx_dosage_calc_user_id ON dosage_calculations (user_id);
                """)
            else:
                # SQLite Schema
                cur.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    password_hash TEXT,
                    name TEXT,
                    provider TEXT DEFAULT 'email',
                    avatar_url TEXT,
                    status TEXT DEFAULT 'active',
                    last_login DATETIME DEFAULT CURRENT_TIMESTAMP,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS user_profiles (
                    user_id TEXT PRIMARY KEY,
                    state TEXT,
                    district TEXT,
                    village TEXT,
                    soil_type TEXT,
                    farm_size_acres REAL DEFAULT 0.0,
                    preferred_language TEXT DEFAULT 'en',
                    primary_crops TEXT,
                    farming_type TEXT DEFAULT 'mixed',
                    irrigation_source TEXT,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS plant_scans (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL DEFAULT 'anonymous',
                    crop TEXT NOT NULL,
                    disease_name TEXT NOT NULL,
                    scientific_name TEXT,
                    confidence REAL NOT NULL DEFAULT 0.0,
                    severity TEXT DEFAULT 'Moderate',
                    lesion_area_pct REAL DEFAULT 0.0,
                    status TEXT DEFAULT 'Infected',
                    diagnosis TEXT DEFAULT '{}',
                    chemical_overview TEXT,
                    tank_mix TEXT,
                    thumbnail TEXT,
                    notes TEXT,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS saved_advice (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    category TEXT DEFAULT 'Agronomy',
                    crop TEXT,
                    content TEXT NOT NULL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS chat_conversations (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    title TEXT,
                    messages TEXT DEFAULT '[]',
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS dosage_calculations (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    product_id TEXT,
                    product_name TEXT,
                    crop TEXT,
                    disease TEXT,
                    field_area REAL NOT NULL,
                    area_unit TEXT NOT NULL,
                    area_hectares REAL NOT NULL,
                    tank_capacity REAL NOT NULL,
                    result_json TEXT DEFAULT '{}',
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );

                CREATE INDEX IF NOT EXISTS idx_plant_scans_user_id ON plant_scans (user_id);
                CREATE INDEX IF NOT EXISTS idx_saved_advice_user_id ON saved_advice (user_id);
                CREATE INDEX IF NOT EXISTS idx_chat_conversations_user ON chat_conversations (user_id);
                CREATE INDEX IF NOT EXISTS idx_dosage_calc_user_id ON dosage_calculations (user_id);
                """)

            # Run safe migrations for existing tables
            try:
                if driver == "postgres":
                    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS status VARCHAR(32) DEFAULT 'active';")
                    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS last_login TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP;")
                    cur.execute("ALTER TABLE user_profiles ADD COLUMN IF NOT EXISTS sprayer_capacity_l DOUBLE PRECISION DEFAULT 16.0;")
                else:
                    cur.execute("PRAGMA table_info(users);")
                    existing_cols = [c[1] for c in cur.fetchall()]
                    if "status" not in existing_cols:
                        cur.execute("ALTER TABLE users ADD COLUMN status TEXT DEFAULT 'active';")
                    if "last_login" not in existing_cols:
                        cur.execute("ALTER TABLE users ADD COLUMN last_login DATETIME;")
                    cur.execute("PRAGMA table_info(user_profiles);")
                    prof_cols = [c[1] for c in cur.fetchall()]
                    if "sprayer_capacity_l" not in prof_cols:
                        cur.execute("ALTER TABLE user_profiles ADD COLUMN sprayer_capacity_l REAL DEFAULT 16.0;")
            except Exception as e:
                logger.warning(f"Migration note: {e}")

            conn.commit()
            return {"status": "success", "driver": driver, "message": "Schema initialized successfully."}
    except Exception as e:
        logger.error(f"Schema initialization error: {e}")
        return {"status": "error", "error": str(e)}


# ============================================================================
# User & Profile Management
# ============================================================================

def update_last_login(user_id: str) -> None:
    """Updates the last_login timestamp for a user upon successful authentication."""
    try:
        conn, driver = get_connection()
        with conn:
            cur = conn.cursor()
            if driver == "postgres":
                cur.execute("UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = %s;", (user_id,))
            else:
                cur.execute("UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = ?;", (user_id,))
            conn.commit()
    except Exception as e:
        logger.warning(f"Failed to update last_login for user {user_id}: {e}")


def create_user(email: str, password_hash: str = None, name: str = None, provider: str = "email", avatar_url: str = None) -> dict:
    """Registers a new user and creates an initial profile record."""
    init_db()
    conn, driver = get_connection()
    user_id = f"user_{int(time.time() * 1000)}"
    clean_email = email.strip().lower()
    clean_name = (name or clean_email.split("@")[0]).strip()
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            sql = """
            INSERT INTO users (id, email, password_hash, name, provider, avatar_url, status, last_login, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            RETURNING id, email, name, provider, avatar_url, status, last_login, created_at;
            """
            cur.execute(sql, (user_id, clean_email, password_hash, clean_name, provider, avatar_url))
            row = cur.fetchone()
            cur.execute("INSERT INTO user_profiles (user_id, preferred_language, updated_at) VALUES (%s, 'en', CURRENT_TIMESTAMP);", (user_id,))
            user_data = {
                "id": row[0],
                "email": row[1],
                "name": row[2],
                "provider": row[3],
                "avatar_url": row[4],
                "status": row[5] or "active",
                "last_login": str(row[6]) if row[6] else now_iso,
                "created_at": str(row[7])
            }
        else:
            sql = """
            INSERT INTO users (id, email, password_hash, name, provider, avatar_url, status, last_login, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP);
            """
            cur.execute(sql, (user_id, clean_email, password_hash, clean_name, provider, avatar_url))
            cur.execute("INSERT INTO user_profiles (user_id, preferred_language, updated_at) VALUES (?, 'en', CURRENT_TIMESTAMP);", (user_id,))
            user_data = {
                "id": user_id,
                "email": clean_email,
                "name": clean_name,
                "provider": provider,
                "avatar_url": avatar_url,
                "status": "active",
                "last_login": now_iso,
                "created_at": now_iso
            }
        conn.commit()

    return user_data


def get_user_by_email(email: str) -> dict | None:
    """Retrieves a user by email address."""
    init_db()
    conn, driver = get_connection()
    clean_email = email.strip().lower()

    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            cur.execute("SELECT id, email, password_hash, name, provider, avatar_url, created_at, status, last_login FROM users WHERE LOWER(email) = %s;", (clean_email,))
            row = cur.fetchone()
        else:
            cur.execute("SELECT id, email, password_hash, name, provider, avatar_url, created_at, status, last_login FROM users WHERE LOWER(email) = ?;", (clean_email,))
            row = cur.fetchone()

        if not row:
            return None

        return {
            "id": row[0],
            "email": row[1],
            "password_hash": row[2],
            "name": row[3],
            "provider": row[4],
            "avatar_url": row[5],
            "created_at": str(row[6]),
            "status": row[7] if len(row) > 7 and row[7] else "active",
            "last_login": str(row[8]) if len(row) > 8 and row[8] else None
        }


def get_user_by_id(user_id: str) -> dict | None:
    """Retrieves user info and attached profile by user ID."""
    init_db()
    conn, driver = get_connection()
    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            cur.execute("SELECT id, email, name, provider, avatar_url, created_at, status, last_login FROM users WHERE id = %s;", (user_id,))
            u = cur.fetchone()
        else:
            cur.execute("SELECT id, email, name, provider, avatar_url, created_at, status, last_login FROM users WHERE id = ?;", (user_id,))
            u = cur.fetchone()

        if not u:
            return None

        profile = get_user_profile(user_id)
        return {
            "id": u[0],
            "email": u[1],
            "name": u[2],
            "provider": u[3],
            "avatar_url": u[4],
            "created_at": str(u[5]),
            "status": u[6] if len(u) > 6 and u[6] else "active",
            "last_login": str(u[7]) if len(u) > 7 and u[7] else None,
            "profile": profile
        }


def update_user_password(email: str, new_password_hash: str) -> bool:
    """Updates the password hash for a registered user by email."""
    init_db()
    conn, driver = get_connection()
    clean_email = email.strip().lower()
    try:
        with conn:
            cur = conn.cursor()
            if driver == "postgres":
                cur.execute("UPDATE users SET password_hash = %s, updated_at = CURRENT_TIMESTAMP WHERE LOWER(email) = %s;", (new_password_hash, clean_email))
            else:
                cur.execute("UPDATE users SET password_hash = ?, updated_at = CURRENT_TIMESTAMP WHERE LOWER(email) = ?;", (new_password_hash, clean_email))
            conn.commit()
            return True
    except Exception as e:
        logger.error(f"Failed to update password for {clean_email}: {e}")
        return False


def get_user_profile(user_id: str) -> dict:
    """Retrieves user's agricultural profile preferences."""
    conn, driver = get_connection()
    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            cur.execute("""
            SELECT state, district, village, soil_type, farm_size_acres, preferred_language, primary_crops, farming_type, irrigation_source, sprayer_capacity_l
            FROM user_profiles WHERE user_id = %s;
            """, (user_id,))
        else:
            cur.execute("""
            SELECT state, district, village, soil_type, farm_size_acres, preferred_language, primary_crops, farming_type, irrigation_source, sprayer_capacity_l
            FROM user_profiles WHERE user_id = ?;
            """, (user_id,))
        p = cur.fetchone()
        if not p:
            return {
                "state": "",
                "district": "",
                "village": "",
                "soil_type": "Red Loam",
                "farm_size_acres": 0.0,
                "preferred_language": "en",
                "primary_crops": "",
                "farming_type": "mixed",
                "irrigation_source": "borewell",
                "sprayer_capacity_l": 16.0,
            }
        return {
            "state": p[0] or "",
            "district": p[1] or "",
            "village": p[2] or "",
            "soil_type": p[3] or "Red Loam",
            "farm_size_acres": float(p[4] or 0.0),
            "preferred_language": p[5] or "en",
            "primary_crops": p[6] or "",
            "farming_type": p[7] or "mixed",
            "irrigation_source": p[8] or "borewell",
            "sprayer_capacity_l": float(p[9] or 16.0),
        }


def update_user_profile(user_id: str, data: dict) -> dict:
    """Updates agricultural profile details for the user."""
    init_db()
    conn, driver = get_connection()
    state = str(data.get("state") or "")[:128]
    district = str(data.get("district") or "")[:128]
    village = str(data.get("village") or "")[:128]
    soil_type = str(data.get("soil_type") or "")[:128]
    farm_size_acres = float(data.get("farm_size_acres") or 0.0)
    preferred_language = str(data.get("preferred_language") or "en")[:32]
    primary_crops = str(data.get("primary_crops") or "")[:512]
    farming_type = str(data.get("farming_type") or "mixed")[:64]
    irrigation_source = str(data.get("irrigation_source") or "")[:128]
    sprayer_capacity_l = float(data.get("sprayer_capacity_l") or 16.0)

    # Also update name in users table if passed
    if data.get("name"):
        new_name = str(data.get("name")).strip()
        with conn:
            cur = conn.cursor()
            if driver == "postgres":
                cur.execute("UPDATE users SET name = %s, updated_at = CURRENT_TIMESTAMP WHERE id = %s;", (new_name, user_id))
            else:
                cur.execute("UPDATE users SET name = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?;", (new_name, user_id))

    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            sql = """
            INSERT INTO user_profiles (
                user_id, state, district, village, soil_type, farm_size_acres,
                preferred_language, primary_crops, farming_type, irrigation_source, sprayer_capacity_l, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
            ON CONFLICT (user_id) DO UPDATE SET
                state = EXCLUDED.state,
                district = EXCLUDED.district,
                village = EXCLUDED.village,
                soil_type = EXCLUDED.soil_type,
                farm_size_acres = EXCLUDED.farm_size_acres,
                preferred_language = EXCLUDED.preferred_language,
                primary_crops = EXCLUDED.primary_crops,
                farming_type = EXCLUDED.farming_type,
                irrigation_source = EXCLUDED.irrigation_source,
                sprayer_capacity_l = EXCLUDED.sprayer_capacity_l,
                updated_at = CURRENT_TIMESTAMP;
            """
            cur.execute(sql, (user_id, state, district, village, soil_type, farm_size_acres, preferred_language, primary_crops, farming_type, irrigation_source, sprayer_capacity_l))
        else:
            sql = """
            INSERT INTO user_profiles (
                user_id, state, district, village, soil_type, farm_size_acres,
                preferred_language, primary_crops, farming_type, irrigation_source, sprayer_capacity_l, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT (user_id) DO UPDATE SET
                state = excluded.state,
                district = excluded.district,
                village = excluded.village,
                soil_type = excluded.soil_type,
                farm_size_acres = excluded.farm_size_acres,
                preferred_language = excluded.preferred_language,
                primary_crops = excluded.primary_crops,
                farming_type = excluded.farming_type,
                irrigation_source = excluded.irrigation_source,
                sprayer_capacity_l = excluded.sprayer_capacity_l,
                updated_at = CURRENT_TIMESTAMP;
            """
            cur.execute(sql, (user_id, state, district, village, soil_type, farm_size_acres, preferred_language, primary_crops, farming_type, irrigation_source, sprayer_capacity_l))
        conn.commit()

    return get_user_profile(user_id)


# ============================================================================
# Plant Scan Storage & History
# ============================================================================

def _row_to_scan_dict(row, cols) -> dict:
    data = dict(zip(cols, row))
    if data.get("created_at"):
        data["created_at"] = str(data["created_at"])
        data["timestamp"] = data["created_at"]
    if data.get("updated_at"):
        data["updated_at"] = str(data["updated_at"])

    # Parse diagnosis JSON if string
    if isinstance(data.get("diagnosis"), str):
        try:
            data["diagnosis"] = json.loads(data["diagnosis"])
        except Exception:
            pass

    data["diseaseName"] = data.get("disease_name")
    data["scientificName"] = data.get("scientific_name")
    data["lesionArea"] = data.get("lesion_area_pct")
    data["chemicalOverview"] = data.get("chemical_overview")
    data["tankMix"] = data.get("tank_mix")
    return data


def create_scan(user_id: str, data: dict) -> dict:
    """Creates or updates a plant scan record belonging to the authenticated user."""
    init_db()
    conn, driver = get_connection()

    scan_id = str(data.get("id") or f"scan_{int(time.time() * 1000)}")
    crop = str(data.get("crop") or "Foliar Specimen")[:128]
    disease_name = str(data.get("diseaseName") or data.get("disease_name") or data.get("disease") or "Unknown Pathology")[:256]
    scientific_name = str(data.get("scientificName") or data.get("scientific_name") or "")[:256]
    confidence = float(data.get("confidence") or 0.0)
    severity = str(data.get("severity") or "Moderate")[:64]
    lesion_area = float(data.get("lesionArea") or data.get("affected_area_pct") or data.get("lesion_area_pct") or 0.0)
    status = str(data.get("status") or "Infected")[:64]
    chemical_overview = str(data.get("chemicalOverview") or data.get("chemical_overview") or "")
    tank_mix = str(data.get("tankMix") or data.get("tank_mix") or "")
    thumbnail = data.get("thumbnail") or data.get("previewUrl")
    if thumbnail and not str(thumbnail).startswith("data:image"):
        thumbnail = str(thumbnail)[:1024]
    elif thumbnail and len(str(thumbnail)) > 300000:
        thumbnail = None
    notes = str(data.get("notes") or "")

    diagnosis_obj = data.get("diagnosis")
    if diagnosis_obj is None:
        diagnosis_obj = {
            "disease": disease_name,
            "crop": crop,
            "confidence": confidence,
            "severity": severity,
            "scientific_name": scientific_name,
            "status": status
        }
    diagnosis_json = json.dumps(diagnosis_obj)

    params = (
        scan_id, user_id, crop, disease_name, scientific_name,
        confidence, severity, lesion_area, status,
        diagnosis_json, chemical_overview, tank_mix, thumbnail, notes
    )

    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            sql = """
            INSERT INTO plant_scans (
                id, user_id, crop, disease_name, scientific_name,
                confidence, severity, lesion_area_pct, status,
                diagnosis, chemical_overview, tank_mix, thumbnail, notes,
                created_at, updated_at
            ) VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s::jsonb, %s, %s, %s, %s,
                CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
            )
            ON CONFLICT (id) DO UPDATE SET
                crop = EXCLUDED.crop,
                disease_name = EXCLUDED.disease_name,
                scientific_name = EXCLUDED.scientific_name,
                confidence = EXCLUDED.confidence,
                severity = EXCLUDED.severity,
                lesion_area_pct = EXCLUDED.lesion_area_pct,
                status = EXCLUDED.status,
                diagnosis = EXCLUDED.diagnosis,
                chemical_overview = EXCLUDED.chemical_overview,
                tank_mix = EXCLUDED.tank_mix,
                thumbnail = EXCLUDED.thumbnail,
                notes = EXCLUDED.notes,
                updated_at = CURRENT_TIMESTAMP
            RETURNING id, user_id, crop, disease_name, scientific_name, confidence, severity, lesion_area_pct, status, diagnosis, chemical_overview, tank_mix, thumbnail, notes, created_at, updated_at;
            """
            cur.execute(sql, params)
            row = cur.fetchone()
            cols = [desc[0] for desc in cur.description]
        else:
            sql = """
            INSERT INTO plant_scans (
                id, user_id, crop, disease_name, scientific_name,
                confidence, severity, lesion_area_pct, status,
                diagnosis, chemical_overview, tank_mix, thumbnail, notes,
                created_at, updated_at
            ) VALUES (
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
            )
            ON CONFLICT (id) DO UPDATE SET
                crop = excluded.crop,
                disease_name = excluded.disease_name,
                scientific_name = excluded.scientific_name,
                confidence = excluded.confidence,
                severity = excluded.severity,
                lesion_area_pct = excluded.lesion_area_pct,
                status = excluded.status,
                diagnosis = excluded.diagnosis,
                chemical_overview = excluded.chemical_overview,
                tank_mix = excluded.tank_mix,
                thumbnail = excluded.thumbnail,
                notes = excluded.notes,
                updated_at = CURRENT_TIMESTAMP
            RETURNING id, user_id, crop, disease_name, scientific_name, confidence, severity, lesion_area_pct, status, diagnosis, chemical_overview, tank_mix, thumbnail, notes, created_at, updated_at;
            """
            cur.execute(sql, params)
            row = cur.fetchone()
            cols = [desc[0] for desc in cur.description]
        conn.commit()

    return _row_to_scan_dict(row, cols)


def get_user_scans(user_id: str, page: int = 1, page_size: int = 25) -> dict:
    """Retrieves paginated scan history for the authenticated user only."""
    init_db()
    conn, driver = get_connection()
    page = max(1, int(page))
    page_size = max(1, min(100, int(page_size)))
    offset = (page - 1) * page_size

    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            cur.execute("SELECT COUNT(*) FROM plant_scans WHERE user_id = %s;", (user_id,))
            total = cur.fetchone()[0]
            cur.execute("""
            SELECT id, user_id, crop, disease_name, scientific_name, confidence, severity,
                   lesion_area_pct, status, diagnosis, chemical_overview, tank_mix, thumbnail, notes, created_at, updated_at
            FROM plant_scans WHERE user_id = %s ORDER BY created_at DESC LIMIT %s OFFSET %s;
            """, (user_id, page_size, offset))
            rows = cur.fetchall()
            cols = [desc[0] for desc in cur.description]
        else:
            cur.execute("SELECT COUNT(*) FROM plant_scans WHERE user_id = ?;", (user_id,))
            total = cur.fetchone()[0]
            cur.execute("""
            SELECT id, user_id, crop, disease_name, scientific_name, confidence, severity,
                   lesion_area_pct, status, diagnosis, chemical_overview, tank_mix, thumbnail, notes, created_at, updated_at
            FROM plant_scans WHERE user_id = ? ORDER BY created_at DESC LIMIT ? OFFSET ?;
            """, (user_id, page_size, offset))
            rows = cur.fetchall()
            cols = [desc[0] for desc in cur.description]

    items = [_row_to_scan_dict(r, cols) for r in rows]
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages
    }


def get_user_scan_by_id(user_id: str, scan_id: str) -> dict | None:
    """Retrieves a single scan by ID strictly owned by user_id."""
    init_db()
    conn, driver = get_connection()
    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            cur.execute("""
            SELECT id, user_id, crop, disease_name, scientific_name, confidence, severity,
                   lesion_area_pct, status, diagnosis, chemical_overview, tank_mix, thumbnail, notes, created_at, updated_at
            FROM plant_scans WHERE id = %s AND user_id = %s;
            """, (scan_id, user_id))
        else:
            cur.execute("""
            SELECT id, user_id, crop, disease_name, scientific_name, confidence, severity,
                   lesion_area_pct, status, diagnosis, chemical_overview, tank_mix, thumbnail, notes, created_at, updated_at
            FROM plant_scans WHERE id = ? AND user_id = ?;
            """, (scan_id, user_id))
        row = cur.fetchone()
        if not row:
            return None
        cols = [desc[0] for desc in cur.description]
    return _row_to_scan_dict(row, cols)


def delete_user_scan(user_id: str, scan_id: str) -> bool:
    """Deletes a single scan by ID strictly owned by user_id."""
    init_db()
    conn, driver = get_connection()
    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            cur.execute("DELETE FROM plant_scans WHERE id = %s AND user_id = %s RETURNING id;", (scan_id, user_id))
            deleted = cur.fetchone()
        else:
            cur.execute("DELETE FROM plant_scans WHERE id = ? AND user_id = ? RETURNING id;", (scan_id, user_id))
            deleted = cur.fetchone()
        conn.commit()
    return bool(deleted)


# ============================================================================
# Saved Farming Advice & Prescriptions
# ============================================================================

def save_advice(user_id: str, data: dict) -> dict:
    """Saves agricultural advice or prescription to user's dashboard."""
    init_db()
    conn, driver = get_connection()
    advice_id = str(data.get("id") or f"advice_{int(time.time() * 1000)}")
    title = str(data.get("title") or "Farming Advice")[:256]
    category = str(data.get("category") or "Agronomy")[:64]
    crop = str(data.get("crop") or "Crop Care")[:128]
    content = str(data.get("content") or "")

    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            sql = """
            INSERT INTO saved_advice (id, user_id, title, category, crop, content, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
            RETURNING id, user_id, title, category, crop, content, created_at;
            """
            cur.execute(sql, (advice_id, user_id, title, category, crop, content))
            row = cur.fetchone()
            cols = [desc[0] for desc in cur.description]
        else:
            sql = """
            INSERT INTO saved_advice (id, user_id, title, category, crop, content, created_at)
            VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            RETURNING id, user_id, title, category, crop, content, created_at;
            """
            cur.execute(sql, (advice_id, user_id, title, category, crop, content))
            row = cur.fetchone()
            cols = [desc[0] for desc in cur.description]
        conn.commit()

    res = dict(zip(cols, row))
    res["created_at"] = str(res["created_at"])
    return res


def get_saved_advice(user_id: str) -> list:
    """Retrieves all saved advice for the authenticated user."""
    init_db()
    conn, driver = get_connection()
    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            cur.execute("SELECT id, user_id, title, category, crop, content, created_at FROM saved_advice WHERE user_id = %s ORDER BY created_at DESC;", (user_id,))
        else:
            cur.execute("SELECT id, user_id, title, category, crop, content, created_at FROM saved_advice WHERE user_id = ? ORDER BY created_at DESC;", (user_id,))
        rows = cur.fetchall()
        cols = [desc[0] for desc in cur.description]

    items = []
    for r in rows:
        d = dict(zip(cols, r))
        d["created_at"] = str(d["created_at"])
        items.append(d)
    return items


def create_dosage_record(user_id: str, crop: str, disease: str, calc_result: dict) -> dict:
    """Persists an authoritative spray dosage calculation record."""
    init_db()
    conn, driver = get_connection()
    did = f"dose_{int(time.time() * 1000)}"
    res_json = json.dumps(calc_result)
    pid = calc_result.get("product_id") or ""
    pname = calc_result.get("product_name") or calc_result.get("formulation") or "Manual Calculation"
    area = float(calc_result.get("field_area") or 0.0)
    aunit = str(calc_result.get("area_unit") or "acres")
    aha = float(calc_result.get("area_hectares") or 0.0)
    tank = float(calc_result.get("tank_capacity") or 16.0)
    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            cur.execute(
                """
                INSERT INTO dosage_calculations (id, user_id, product_id, product_name, crop, disease, field_area, area_unit, area_hectares, tank_capacity, result_json, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, CURRENT_TIMESTAMP);
                """,
                (did, user_id, pid, pname, str(crop or ""), str(disease or ""), area, aunit, aha, tank, res_json),
            )
        else:
            cur.execute(
                """
                INSERT INTO dosage_calculations (id, user_id, product_id, product_name, crop, disease, field_area, area_unit, area_hectares, tank_capacity, result_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP);
                """,
                (did, user_id, pid, pname, str(crop or ""), str(disease or ""), area, aunit, aha, tank, res_json),
            )
        conn.commit()
    return {"id": did, "user_id": user_id, "crop": crop, "disease": disease, "result": calc_result}


def get_dosage_history(user_id: str, limit: int = 25) -> list:
    """Retrieves saved spray dosage calculations for an authenticated user."""
    init_db()
    conn, driver = get_connection()
    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            cur.execute(
                "SELECT id, product_id, product_name, crop, disease, field_area, area_unit, area_hectares, tank_capacity, result_json, created_at FROM dosage_calculations WHERE user_id = %s ORDER BY created_at DESC LIMIT %s;",
                (user_id, limit),
            )
        else:
            cur.execute(
                "SELECT id, product_id, product_name, crop, disease, field_area, area_unit, area_hectares, tank_capacity, result_json, created_at FROM dosage_calculations WHERE user_id = ? ORDER BY created_at DESC LIMIT ?;",
                (user_id, limit),
            )
        rows = cur.fetchall()
        cols = [desc[0] for desc in cur.description]
    items = []
    for r in rows:
        d = dict(zip(cols, r))
        d["created_at"] = str(d["created_at"])
        if isinstance(d.get("result_json"), str):
            try:
                d["result_json"] = json.loads(d["result_json"])
            except Exception:
                pass
        items.append(d)
    return items


def delete_saved_advice(user_id: str, advice_id: str) -> bool:
    """Deletes an advice item strictly owned by user_id."""
    init_db()
    conn, driver = get_connection()
    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            cur.execute("DELETE FROM saved_advice WHERE id = %s AND user_id = %s RETURNING id;", (advice_id, user_id))
            deleted = cur.fetchone()
        else:
            cur.execute("DELETE FROM saved_advice WHERE id = ? AND user_id = ? RETURNING id;", (advice_id, user_id))
            deleted = cur.fetchone()
        conn.commit()
    return bool(deleted)


# ============================================================================
# Chat Conversation History
# ============================================================================

def save_chat_conversation(user_id: str, conv_id: str, title: str, messages: list) -> dict:
    """Saves or updates full conversation history for the authenticated user."""
    init_db()
    conn, driver = get_connection()
    cid = conv_id or f"chat_{int(time.time() * 1000)}"
    clean_title = (title or "Agricultural Consultation")[:256]
    msg_json = json.dumps(messages)

    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            sql = """
            INSERT INTO chat_conversations (id, user_id, title, messages, created_at, updated_at)
            VALUES (%s, %s, %s, %s::jsonb, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            ON CONFLICT (id) DO UPDATE SET
                title = EXCLUDED.title,
                messages = EXCLUDED.messages,
                updated_at = CURRENT_TIMESTAMP
            RETURNING id, user_id, title, messages, created_at, updated_at;
            """
            cur.execute(sql, (cid, user_id, clean_title, msg_json))
        else:
            sql = """
            INSERT INTO chat_conversations (id, user_id, title, messages, created_at, updated_at)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            ON CONFLICT (id) DO UPDATE SET
                title = excluded.title,
                messages = excluded.messages,
                updated_at = CURRENT_TIMESTAMP
            RETURNING id, user_id, title, messages, created_at, updated_at;
            """
            cur.execute(sql, (cid, user_id, clean_title, msg_json))
        row = cur.fetchone()
        cols = [desc[0] for desc in cur.description]
        conn.commit()

    d = dict(zip(cols, row))
    d["created_at"] = str(d["created_at"])
    d["updated_at"] = str(d["updated_at"])
    if isinstance(d.get("messages"), str):
        try:
            d["messages"] = json.loads(d["messages"])
        except Exception:
            pass
    return d


def get_user_chat_conversations(user_id: str) -> list:
    """Retrieves saved chat conversations for the authenticated user."""
    init_db()
    conn, driver = get_connection()
    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            cur.execute("SELECT id, user_id, title, messages, created_at, updated_at FROM chat_conversations WHERE user_id = %s ORDER BY updated_at DESC;", (user_id,))
        else:
            cur.execute("SELECT id, user_id, title, messages, created_at, updated_at FROM chat_conversations WHERE user_id = ? ORDER BY updated_at DESC;", (user_id,))
        rows = cur.fetchall()
        cols = [desc[0] for desc in cur.description]

    items = []
    for r in rows:
        d = dict(zip(cols, r))
        d["created_at"] = str(d["created_at"])
        d["updated_at"] = str(d["updated_at"])
        if isinstance(d.get("messages"), str):
            try:
                d["messages"] = json.loads(d["messages"])
            except Exception:
                pass
        items.append(d)
    return items


def create_dosage_record(user_id: str, crop: str, disease: str, calc_result: dict) -> dict:
    """Persists an authoritative spray dosage calculation record."""
    init_db()
    conn, driver = get_connection()
    did = f"dose_{int(time.time() * 1000)}"
    res_json = json.dumps(calc_result)
    pid = calc_result.get("product_id") or ""
    pname = calc_result.get("product_name") or calc_result.get("formulation") or "Manual Calculation"
    area = float(calc_result.get("field_area") or 0.0)
    aunit = str(calc_result.get("area_unit") or "acres")
    aha = float(calc_result.get("area_hectares") or 0.0)
    tank = float(calc_result.get("tank_capacity") or 16.0)
    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            cur.execute(
                """
                INSERT INTO dosage_calculations (id, user_id, product_id, product_name, crop, disease, field_area, area_unit, area_hectares, tank_capacity, result_json, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, CURRENT_TIMESTAMP);
                """,
                (did, user_id, pid, pname, str(crop or ""), str(disease or ""), area, aunit, aha, tank, res_json),
            )
        else:
            cur.execute(
                """
                INSERT INTO dosage_calculations (id, user_id, product_id, product_name, crop, disease, field_area, area_unit, area_hectares, tank_capacity, result_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP);
                """,
                (did, user_id, pid, pname, str(crop or ""), str(disease or ""), area, aunit, aha, tank, res_json),
            )
        conn.commit()
    return {"id": did, "user_id": user_id, "crop": crop, "disease": disease, "result": calc_result}


def get_dosage_history(user_id: str, limit: int = 25) -> list:
    """Retrieves saved spray dosage calculations for an authenticated user."""
    init_db()
    conn, driver = get_connection()
    with conn:
        cur = conn.cursor()
        if driver == "postgres":
            cur.execute(
                "SELECT id, product_id, product_name, crop, disease, field_area, area_unit, area_hectares, tank_capacity, result_json, created_at FROM dosage_calculations WHERE user_id = %s ORDER BY created_at DESC LIMIT %s;",
                (user_id, limit),
            )
        else:
            cur.execute(
                "SELECT id, product_id, product_name, crop, disease, field_area, area_unit, area_hectares, tank_capacity, result_json, created_at FROM dosage_calculations WHERE user_id = ? ORDER BY created_at DESC LIMIT ?;",
                (user_id, limit),
            )
        rows = cur.fetchall()
        cols = [desc[0] for desc in cur.description]
    items = []
    for r in rows:
        d = dict(zip(cols, r))
        d["created_at"] = str(d["created_at"])
        if isinstance(d.get("result_json"), str):
            try:
                d["result_json"] = json.loads(d["result_json"])
            except Exception:
                pass
        items.append(d)
    return items
