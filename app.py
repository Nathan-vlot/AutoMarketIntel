from __future__ import annotations

import json
import math
import re
import hashlib
import os
import secrets
import shutil
import sqlite3
import html
import urllib.request
import urllib.error
import urllib.parse
import threading
import time
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any
from contextlib import suppress

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn


BASE_DIR = Path(__file__).parent
STATIC_DIR = BASE_DIR / "static"


def load_env_file() -> None:
    env_file = os.environ.get("ENV_FILE") or os.environ.get("AUTOMARKET_ENV_FILE") or ".env.production"
    if not env_file:
        return
    path = Path(env_file)
    if not path.is_absolute():
        path = BASE_DIR / path
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def env_path(name: str, default: Path) -> Path:
    value = os.environ.get(name) or ""
    if name == "DB_PATH" and not value:
        value = os.environ.get("DATABASE_URL") or ""
    if value.startswith("sqlite:///"):
        value = value.removeprefix("sqlite:///")
    path = Path(value) if value else default
    return path if path.is_absolute() else BASE_DIR / path


load_env_file()

APP_ENV = os.environ.get("APP_ENV", "production").strip().lower() or "production"
APP_PORT = int(os.environ.get("PORT", "8000"))
APP_HOST = os.environ.get("AUTOMARKET_HOST", "172.21.24.25")
AUTO_IMAGE_BACKFILL_ENABLED = os.environ.get("AUTOMARKET_AUTO_IMAGE_BACKFILL", "1").strip().lower() not in {"0", "false", "no", "off"}
AUTO_VEHICLE_WIKI_BACKFILL_ENABLED = os.environ.get("AUTOMARKET_AUTO_VEHICLE_WIKI_BACKFILL", "1").strip().lower() not in {"0", "false", "no", "off"}
IMAGE_BACKFILL_BATCH_PER_CATEGORY = max(1, min(int(os.environ.get("AUTOMARKET_IMAGE_BACKFILL_BATCH", "20")), 50))
IMAGE_BACKFILL_ITEM_DELAY_SECONDS = max(0.0, float(os.environ.get("AUTOMARKET_IMAGE_BACKFILL_ITEM_DELAY", "1.5")))
IMAGE_BACKFILL_CYCLE_DELAY_SECONDS = max(30.0, float(os.environ.get("AUTOMARKET_IMAGE_BACKFILL_CYCLE_DELAY", "300")))
VEHICLE_WIKI_BACKFILL_BATCH = max(1, min(int(os.environ.get("AUTOMARKET_VEHICLE_WIKI_BACKFILL_BATCH", "8")), 30))
VEHICLE_WIKI_BACKFILL_ITEM_DELAY_SECONDS = max(0.0, float(os.environ.get("AUTOMARKET_VEHICLE_WIKI_BACKFILL_ITEM_DELAY", "3")))
VEHICLE_WIKI_BACKFILL_CYCLE_DELAY_SECONDS = max(60.0, float(os.environ.get("AUTOMARKET_VEHICLE_WIKI_BACKFILL_CYCLE_DELAY", "900")))
BACKGROUND_IDLE_SECONDS = max(0.0, float(os.environ.get("AUTOMARKET_BACKGROUND_IDLE_SECONDS", "90")))
DATA_DIR = env_path("DATA_DIR", BASE_DIR / "data")
UPLOAD_DIR = DATA_DIR / "uploads"
CACHE_DIR = DATA_DIR / "cache_inbox"
UNMATCHED_DIR = UPLOAD_DIR / "_unmatched_asin"
OUTPUT_DIR = DATA_DIR / "outputs"
CATEGORY_REPORT_DIR = DATA_DIR / "category_reports"
DB_BACKUP_DIR = DATA_DIR / "database_backups"
DB_PATH = env_path("DB_PATH", DATA_DIR / "product_selection.sqlite")
CANONICAL_DB_PATH = env_path("CANONICAL_DB_PATH", DATA_DIR / "database" / "automarketintel.sqlite")
AUTH_CONFIG_PATH = DATA_DIR / "auth_config.json"

for folder in [
    DATA_DIR,
    UPLOAD_DIR,
    CACHE_DIR,
    UNMATCHED_DIR,
    OUTPUT_DIR,
    CATEGORY_REPORT_DIR,
    DB_BACKUP_DIR,
    DB_PATH.parent,
    CANONICAL_DB_PATH.parent,
]:
    folder.mkdir(parents=True, exist_ok=True)

if DB_PATH.exists() and not CANONICAL_DB_PATH.exists():
    shutil.copy2(DB_PATH, CANONICAL_DB_PATH)

app = FastAPI(title="Product Selection Console")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

AUTH_USERNAME = "Nathan"
AUTH_SESSION_COOKIE = "automarket_session"
AUTH_TRUSTED_COOKIE = "automarket_trusted_device"
AUTH_SESSION_MAX_AGE = 12 * 60 * 60
AUTH_TRUSTED_MAX_AGE = 180 * 24 * 60 * 60
AUTH_TRUSTED_IPS = {"172.21.24.25", "127.0.0.1"}
AUTH_GUEST_PASSWORD = "911"
AUTH_SESSIONS: set[str] = set()
LAST_USER_ACTIVITY_AT = time.time()
LAST_USER_ACTIVITY_LOCK = threading.Lock()


def mark_user_activity(path: str) -> None:
    if (
        path.startswith("/static/")
        or path in {"/favicon.ico", "/api/auth/status", "/api/image-backfill/status", "/api/background-tasks/status"}
    ):
        return
    global LAST_USER_ACTIVITY_AT
    with LAST_USER_ACTIVITY_LOCK:
        LAST_USER_ACTIVITY_AT = time.time()


def background_idle_for_seconds() -> float:
    with LAST_USER_ACTIVITY_LOCK:
        return max(0.0, time.time() - LAST_USER_ACTIVITY_AT)


def wait_until_background_idle(stop_event: threading.Event) -> bool:
    while not stop_event.is_set():
        idle_for = background_idle_for_seconds()
        if idle_for >= BACKGROUND_IDLE_SECONDS:
            return True
        stop_event.wait(min(15.0, max(1.0, BACKGROUND_IDLE_SECONDS - idle_for)))
    return False


def hash_auth_password(password: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{password}".encode("utf-8")).hexdigest()


def ensure_auth_config() -> dict[str, Any]:
    advanced_password = os.environ.get("AUTOMARKET_PASSWORD") or ""
    guest_password = os.environ.get("AUTOMARKET_GUEST_PASSWORD") or AUTH_GUEST_PASSWORD
    if AUTH_CONFIG_PATH.exists():
        try:
            current = json.loads(AUTH_CONFIG_PATH.read_text(encoding="utf-8"))
            if current.get("username") == AUTH_USERNAME and current.get("salt") and current.get("password_hash"):
                changed = False
                salt = str(current.get("salt") or "")
                guest_hash = hash_auth_password(guest_password, salt)
                if advanced_password:
                    advanced_hash = hash_auth_password(advanced_password, salt)
                    if current.get("password_hash") != advanced_hash:
                        current["password_hash"] = advanced_hash
                        changed = True
                if current.get("guest_password_hash") != guest_hash:
                    current["guest_password_hash"] = guest_hash
                    changed = True
                if not isinstance(current.get("trusted_devices"), list):
                    current["trusted_devices"] = []
                    changed = True
                if changed:
                    current["updated_at"] = datetime.now().isoformat(timespec="seconds")
                    AUTH_CONFIG_PATH.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
                return current
        except (OSError, json.JSONDecodeError):
            pass
    salt = secrets.token_hex(16)
    generated_password = advanced_password or secrets.token_urlsafe(10)
    config = {
        "username": AUTH_USERNAME,
        "salt": salt,
        "password_hash": hash_auth_password(generated_password, salt),
        "guest_password_hash": hash_auth_password(guest_password, salt),
        "trusted_devices": [],
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }
    AUTH_CONFIG_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    return config


AUTH_CONFIG = ensure_auth_config()


def save_auth_config() -> None:
    AUTH_CONFIG["updated_at"] = datetime.now().isoformat(timespec="seconds")
    AUTH_CONFIG_PATH.write_text(json.dumps(AUTH_CONFIG, ensure_ascii=False, indent=2), encoding="utf-8")


def verify_auth_password(password: str, field: str = "password_hash") -> bool:
    expected = str(AUTH_CONFIG.get(field) or "")
    salt = str(AUTH_CONFIG.get("salt") or "")
    if not expected or not salt:
        return False
    actual = hash_auth_password(password, salt)
    return secrets.compare_digest(actual, expected)


def request_client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def trusted_device_hash(token: str) -> str:
    return hash_auth_password(token, str(AUTH_CONFIG.get("salt") or ""))


def is_trusted_device(request: Request) -> bool:
    if request_client_ip(request) in AUTH_TRUSTED_IPS:
        return True
    token = request.cookies.get(AUTH_TRUSTED_COOKIE)
    if not token:
        return False
    token_hash = trusted_device_hash(token)
    for item in AUTH_CONFIG.get("trusted_devices") or []:
        if isinstance(item, dict) and secrets.compare_digest(str(item.get("token_hash") or ""), token_hash):
            return True
    return False


def is_authenticated(request: Request) -> bool:
    token = request.cookies.get(AUTH_SESSION_COOKIE)
    return bool(token and token in AUTH_SESSIONS) or is_trusted_device(request)


def request_port(request: Request) -> str:
    host = str(request.headers.get("host") or "")
    if ":" in host:
        return host.rsplit(":", 1)[-1]
    return str(request.url.port or "")


def is_test_port(request: Request) -> bool:
    return request_port(request) == "9000"


@app.middleware("http")
async def require_lan_auth(request: Request, call_next):
    path = request.url.path
    mark_user_activity(path)
    exempt = (
        path == "/"
        or path == "/favicon.ico"
        or path.startswith("/static/")
        or path.startswith("/api/auth/")
    )
    if exempt or is_authenticated(request):
        return await call_next(request)
    return JSONResponse({"detail": "请先输入访问密码"}, status_code=401)


@app.on_event("startup")
def startup_tasks() -> None:
    start_image_backfill_worker()
    start_vehicle_wiki_backfill_worker()


@app.get("/api/auth/status")
def auth_status(request: Request):
    return {
        "authenticated": is_authenticated(request),
        "trusted": is_trusted_device(request),
        "client_ip": request_client_ip(request),
        "username": AUTH_USERNAME,
    }


@app.post("/api/auth/login")
async def auth_login(request: Request):
    payload = await request.json()
    password = str(payload.get("password") or "")
    is_advanced = verify_auth_password(password, "password_hash")
    is_guest = verify_auth_password(password, "guest_password_hash")
    if not is_advanced and not is_guest:
        raise HTTPException(status_code=401, detail="密码不正确")
    token = secrets.token_urlsafe(32)
    AUTH_SESSIONS.add(token)
    response = JSONResponse({"ok": True, "username": AUTH_USERNAME, "mode": "advanced" if is_advanced else "guest"})
    response.set_cookie(
        AUTH_SESSION_COOKIE,
        token,
        max_age=AUTH_SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
    )
    if is_advanced:
        trusted_token = secrets.token_urlsafe(32)
        devices = [item for item in (AUTH_CONFIG.get("trusted_devices") or []) if isinstance(item, dict)]
        devices.append({
            "token_hash": trusted_device_hash(trusted_token),
            "client_ip": request_client_ip(request),
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "last_label": str(request.headers.get("user-agent") or "")[:160],
        })
        AUTH_CONFIG["trusted_devices"] = devices[-20:]
        save_auth_config()
        response.set_cookie(
            AUTH_TRUSTED_COOKIE,
            trusted_token,
            max_age=AUTH_TRUSTED_MAX_AGE,
            httponly=True,
            samesite="lax",
        )
    return response

@app.post("/api/auth/logout")
def auth_logout(request: Request):
    token = request.cookies.get(AUTH_SESSION_COOKIE)
    if token:
        AUTH_SESSIONS.discard(token)
    trusted_token = request.cookies.get(AUTH_TRUSTED_COOKIE)
    if trusted_token:
        token_hash = trusted_device_hash(trusted_token)
        AUTH_CONFIG["trusted_devices"] = [
            item for item in (AUTH_CONFIG.get("trusted_devices") or [])
            if not (isinstance(item, dict) and secrets.compare_digest(str(item.get("token_hash") or ""), token_hash))
        ]
        save_auth_config()
    response = JSONResponse({"ok": True})
    response.delete_cookie(AUTH_SESSION_COOKIE)
    response.delete_cookie(AUTH_TRUSTED_COOKIE)
    return response

ASIN_RE = re.compile(r"(?<![A-Z0-9])B0[A-Z0-9]{8}(?![A-Z0-9])", re.I)
PRICE_RE = re.compile(r"\$?\s?([0-9]{1,4}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)")
BSR_RE = re.compile(r"#\s?([0-9]{1,7}(?:,[0-9]{3})?)")
NOTE_SHEETS = {"note", "notes"}
EXCEL_EXTS = {".xlsx", ".xls", ".csv"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

_ocr_engine: Any | None = None

AMAZON_OPPORTUNITY_V1_STANDARD = {
    "score_system": "Amazon Opportunity Score",
    "version": "V1.0",
    "status": "active_baseline",
    "purpose": "Evaluate Amazon data opportunity for automotive modification subcategories with as much automatic calculation as possible.",
    "separate_system_note": "Modification Strategy Score is a separate future system. Vehicle, platform, and engine libraries remain strategic support assets and are not included in the Amazon automatic score.",
    "total_points": 100,
    "dimensions": [
        {
            "key": "demand_strength_score",
            "name": "Demand Strength",
            "points": 30,
            "subdimensions": [
                {"key": "monthly_sales_score", "name": "Monthly Sales Score", "points": 10, "basis": "avg_monthly_sales_per_valid_asin", "rules": [
                    {"condition": "monthly_sales_gte_1000", "score": 10}, {"condition": "monthly_sales_700_999", "score": 9},
                    {"condition": "monthly_sales_500_699", "score": 8}, {"condition": "monthly_sales_300_499", "score": 7},
                    {"condition": "monthly_sales_200_299", "score": 6}, {"condition": "monthly_sales_100_199", "score": 5},
                    {"condition": "monthly_sales_50_99", "score": 4}, {"condition": "monthly_sales_20_49", "score": 2},
                    {"condition": "monthly_sales_10_19", "score": 1}, {"condition": "monthly_sales_lt_10", "score": 0}
                ]},
                {"key": "bsr_stability_score", "name": "BSR Stability Score", "points": 7, "rules": [
                    {"condition": "bsr_90d_continuous_stable_and_improving", "score": 7},
                    {"condition": "bsr_90d_mostly_continuous_stable_minor_fluctuation", "score": 6},
                    {"condition": "bsr_90d_continuous_large_fluctuation", "score": 5},
                    {"condition": "bsr_recorded_many_gaps_or_obvious_volatility", "score": 3},
                    {"condition": "short_term_bsr_spike_then_decline", "score": 1},
                    {"condition": "no_valid_bsr_data", "score": 0}
                ]},
                {"key": "sales_trend_score", "name": "Sales Trend Score", "points": 7, "rules": [
                    {"condition": "sales_90d_clear_growth", "score": 7}, {"condition": "sales_90d_stable_slight_growth", "score": 6},
                    {"condition": "sales_90d_basically_stable", "score": 5}, {"condition": "sales_30d_visible_90d_insufficient", "score": 4},
                    {"condition": "sales_90d_obvious_volatility_no_direction", "score": 2}, {"condition": "sales_90d_declining", "score": 1},
                    {"condition": "no_sales_trend_data", "score": 0}
                ]},
                {"key": "keyword_demand_score", "name": "Keyword Demand Score", "points": 6, "subdimensions": [
                    {"key": "keyword_search_volume_score", "name": "Keyword Search Volume Score", "points": 2},
                    {"key": "keyword_richness_score", "name": "Keyword Richness Score", "points": 2},
                    {"key": "keyword_precision_score", "name": "Keyword Precision Score", "points": 2, "formula": "valid_sample_count / raw_sample_count", "rules": [
                        {"condition": "keyword_precision_gte_70", "score": 2}, {"condition": "keyword_precision_50_69", "score": 1},
                        {"condition": "keyword_precision_lt_50", "score": 0}
                    ]}
                ]}
            ]
        },
        {
            "key": "revenue_potential_score",
            "name": "Revenue Potential",
            "points": 25,
            "subdimensions": [
                {"key": "avg_revenue_per_valid_asin_score", "name": "Average Revenue Per Valid ASIN Score", "points": 10, "unit": "USD/month", "rules": [
                    {"condition": "avg_revenue_gte_100000", "score": 10}, {"condition": "avg_revenue_80000_99999", "score": 9},
                    {"condition": "avg_revenue_50000_79999", "score": 8}, {"condition": "avg_revenue_30000_49999", "score": 7},
                    {"condition": "avg_revenue_20000_29999", "score": 6}, {"condition": "avg_revenue_15000_19999", "score": 5},
                    {"condition": "avg_revenue_8000_14999", "score": 4}, {"condition": "avg_revenue_4000_7999", "score": 2},
                    {"condition": "avg_revenue_1500_3999", "score": 1}, {"condition": "avg_revenue_lt_1500", "score": 0}
                ]},
                {"key": "median_revenue_per_valid_asin_score", "name": "Median Revenue Per Valid ASIN Score", "points": 7, "rules": [
                    {"condition": "median_revenue_gte_50000", "score": 7}, {"condition": "median_revenue_30000_49999", "score": 6},
                    {"condition": "median_revenue_15000_29999", "score": 5}, {"condition": "median_revenue_8000_14999", "score": 4},
                    {"condition": "median_revenue_4000_7999", "score": 2}, {"condition": "median_revenue_1500_3999", "score": 1},
                    {"condition": "median_revenue_lt_1500", "score": 0}
                ]},
                {"key": "top5_revenue_performance_score", "name": "Top5 Revenue Performance Score", "points": 5, "rules": [
                    {"condition": "top5_at_least_3_skus_revenue_gte_50000", "score": 5},
                    {"condition": "top5_at_least_2_skus_revenue_gte_40000", "score": 4},
                    {"condition": "top5_at_least_3_skus_revenue_gte_30000", "score": 3},
                    {"condition": "top5_at_least_2_skus_revenue_gte_20000", "score": 2},
                    {"condition": "top5_at_least_2_skus_revenue_gte_10000", "score": 1},
                    {"condition": "top5_less_than_2_skus_revenue_gte_10000", "score": 0}
                ]},
                {"key": "price_value_score", "name": "Price Value Score", "points": 3, "basis": "median_price", "rules": [
                    {"condition": "median_price_gte_150", "score": 3}, {"condition": "median_price_80_149", "score": 2},
                    {"condition": "median_price_40_79", "score": 1}, {"condition": "median_price_lt_40", "score": 0}
                ]}
            ]
        },
        {
            "key": "category_entry_opportunity_score",
            "name": "Modification Category Entry Opportunity",
            "points": 30,
            "note": "Calculated on the cleaned effective sample pool. Top5 is only for representative display.",
            "subdimensions": [
                {"key": "low_review_high_revenue_score", "name": "Low Review High Revenue Score", "points": 12, "low_review_definition": "review_count < 100", "rules": [
                    {"condition": "low_review_count_gte_3_revenue_gte_20000", "score": 12},
                    {"condition": "low_review_count_gte_2_revenue_gte_20000", "score": 10},
                    {"condition": "low_review_count_gte_2_revenue_gte_10000", "score": 8},
                    {"condition": "low_review_count_1_revenue_gte_10000", "score": 5},
                    {"condition": "low_review_has_sales_revenue_lt_10000", "score": 2},
                    {"condition": "no_low_review_high_revenue_asin", "score": 0}
                ]},
                {"key": "new_listing_sales_score", "name": "New Listing Sales Score", "points": 10, "new_listing_definition": "listing_age_months <= 24", "rules": [
                    {"condition": "new_listing_count_gte_3_revenue_gte_20000", "score": 10},
                    {"condition": "new_listing_count_gte_2_revenue_gte_20000", "score": 8},
                    {"condition": "new_listing_count_gte_2_revenue_gte_10000", "score": 6},
                    {"condition": "new_listing_count_1_revenue_gte_10000", "score": 4},
                    {"condition": "new_listing_with_sales_but_weak", "score": 2},
                    {"condition": "new_listing_no_sales_or_missing_listing_age", "score": 0, "flag": "listing_age_data_pending"}
                ]},
                {"key": "asin_cr4_revenue_score", "name": "ASIN CR4 Revenue Score", "points": 8, "formula": "top4_valid_asin_revenue / total_valid_sample_revenue", "field": "asin_cr4_revenue_share", "rules": [
                    {"condition": "asin_cr4_20_40_low_concentration_competitive", "score": 8},
                    {"condition": "asin_cr4_lt_20_fragmented_competitive", "score": 6},
                    {"condition": "asin_cr4_40_70_low_concentration_oligopoly", "score": 3},
                    {"condition": "asin_cr4_gte_70_high_concentration_oligopoly", "score": 0}
                ], "warning": "If denominator is Top5 total revenue, use Top4_in_Top5_share instead of asin_cr4_revenue_share."}
            ]
        },
        {
            "key": "competition_entry_score",
            "name": "Competition Entry Difficulty",
            "points": 15,
            "subdimensions": [
                {"key": "rating_health_score", "name": "Rating Health Score", "points": 5, "rules": [
                    {"condition": "amazon_rating_gte_3_8_score_equals_rating", "score": "rating_value"},
                    {"condition": "amazon_rating_lt_3_8", "score": 0}
                ], "note": "For category scoring, prefer median rating of valid samples. If only Top5 is shown, Top5 median rating can be used first."},
                {"key": "ad_competition_score", "name": "Ad Competition Score", "points": 10, "basis": "ad_cost_to_sales_or_reference_acos", "rules": [
                    {"condition": "acos_lt_10", "score": 10}, {"condition": "acos_10_20", "score": 8},
                    {"condition": "acos_20_35", "score": 5}, {"condition": "acos_35_50", "score": 2},
                    {"condition": "acos_gt_50", "score": 0}, {"condition": "no_ad_data", "score": 5, "flag": "ad_data_pending"}
                ]}
            ]
        }
    ],
    "grade_rules": [
        {"range": "80-100", "grade": "A", "meaning": "Strong Amazon data; prioritize for modification strategy review."},
        {"range": "65-79", "grade": "B", "meaning": "Opportunity exists; enter candidate pool."},
        {"range": "50-64", "grade": "C", "meaning": "Observation pool."},
        {"range": "<50", "grade": "D", "meaning": "Archive for now."}
    ]
}

AMAZON_OPPORTUNITY_LEGACY_STANDARD = {
    "score_system": "Amazon Opportunity Score",
    "version": "V0.1 Legacy",
    "status": "legacy_reference",
    "purpose": "Legacy ASIN-level relative normalization score, kept for historical reference only.",
    "note": "This version normalizes scores within the current sample pool, so scores change when the sample pool changes. It is not the V1.0 market-standard score.",
    "dimensions": [
        {"key": "demand", "name": "Demand relative score", "legacy_weight": 25},
        {"key": "revenue", "name": "Revenue relative score", "legacy_weight": 25},
        {"key": "bsr", "name": "BSR relative score", "legacy_weight": 15},
        {"key": "profit", "name": "Price and profit space", "legacy_weight": 10},
        {"key": "review_barrier", "name": "Review barrier", "legacy_weight": 10},
        {"key": "seller_competition", "name": "Seller competition", "legacy_weight": 10},
        {"key": "keyword", "name": "Keyword demand", "legacy_weight": 5},
    ],
}


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma busy_timeout=30000")
    conn.execute("pragma foreign_keys=on")
    return conn


def timestamp_slug() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def sqlite_backup_path(prefix: str = "AutoMarketIntel_DB") -> Path:
    return DB_BACKUP_DIR / f"{prefix}_{timestamp_slug()}.sqlite"


def create_sqlite_snapshot(target: Path) -> Path:
    if not DB_PATH.exists():
        raise HTTPException(status_code=404, detail="SQLite database not found")
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as source, sqlite3.connect(target) as destination:
        source.backup(destination)
    return target


def load_score_skill_standard(skill_name: str) -> dict[str, Any]:
    skill_path = BASE_DIR / "scoring_skills" / skill_name / "SKILL.md"
    if not skill_path.exists():
        return {}
    text = skill_path.read_text(encoding="utf-8")
    match = re.search(r"```json\s*(.*?)\s*```", text, re.S)
    if not match:
        return {}
    try:
        data = json.loads(match.group(1))
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def hill_score_standard() -> dict[str, Any]:
    return load_score_skill_standard("hill") or {
        "score_system": "Amazon Opportunity Score",
        "version": "Hill",
        "status": "active_alternative",
        "purpose": "Hill category-level score.",
        "total_points": 100,
        "dimensions": [],
    }


def sqlite_backup_summary(path: Path) -> dict[str, Any]:
    required_tables = {"source_files", "product_snapshots", "sales_history", "bsr_history"}
    important_tables = [
        "source_files", "product_snapshots", "sales_history", "bsr_history", "keyword_history",
        "manual_entries", "text_entries", "core_data_entries", "category_market_library",
        "category_related_asin", "vehicles", "platforms", "score_history", "score_standard_versions",
        "amazon_score_samples",
    ]
    if not path.exists() or path.stat().st_size < 100:
        raise HTTPException(status_code=400, detail="Invalid SQLite backup file")
    with path.open("rb") as f:
        if f.read(16) != b"SQLite format 3\x00":
            raise HTTPException(status_code=400, detail="File is not a SQLite database")
    try:
        with sqlite3.connect(path) as conn:
            conn.row_factory = sqlite3.Row
            integrity = conn.execute("pragma integrity_check").fetchone()[0]
            tables = {
                row["name"]
                for row in conn.execute("select name from sqlite_master where type='table'").fetchall()
            }
            missing_required = sorted(required_tables - tables)
            counts = {}
            for table in important_tables:
                if table in tables:
                    counts[table] = conn.execute(f"select count(*) from {table}").fetchone()[0]
    except sqlite3.DatabaseError as exc:
        raise HTTPException(status_code=400, detail=f"SQLite validation failed: {exc}") from exc
    return {
        "file_name": path.name,
        "size_bytes": path.stat().st_size,
        "integrity_check": integrity,
        "valid": integrity == "ok" and not missing_required,
        "missing_required_tables": missing_required,
        "table_counts": counts,
    }


def init_db() -> None:
    with db() as conn:
        conn.executescript(
            """
            create table if not exists source_files (
                id integer primary key autoincrement,
                file_name text unique,
                file_type text,
                stored_path text,
                size_bytes integer,
                imported_at text
            );
            create table if not exists product_snapshots (
                id integer primary key autoincrement,
                asin text,
                title text,
                brand text,
                category_path text,
                price real,
                monthly_sales real,
                monthly_revenue real,
                small_bsr real,
                large_bsr real,
                rating_avg real,
                rating_count real,
                review_count real,
                seller_count real,
                days_live real,
                source_file text,
                source_sheet text,
                imported_at text
            );
            create table if not exists sales_history (
                id integer primary key autoincrement,
                asin text,
                period text,
                units real,
                revenue real,
                granularity text,
                source_file text,
                source_sheet text,
                imported_at text
            );
            create table if not exists bsr_history (
                id integer primary key autoincrement,
                asin text,
                observed_at text,
                bsr_automotive real,
                bsr_subcategory real,
                source_file text,
                source_sheet text,
                imported_at text
            );
            create table if not exists keyword_history (
                id integer primary key autoincrement,
                asin text,
                keyword text,
                keyword_cn text,
                observed_at text,
                search_volume real,
                aba_rank real,
                natural_rank text,
                ad_rank text,
                traffic_share real,
                purchase_volume real,
                click_volume real,
                product_count real,
                source_file text,
                source_sheet text,
                imported_at text
            );
            create table if not exists ocr_summary (
                id integer primary key autoincrement,
                file_name text unique,
                text_count integer,
                avg_confidence real,
                asins text,
                prices text,
                bsr_values text,
                full_text text,
                imported_at text
            );
            create table if not exists ocr_detail (
                id integer primary key autoincrement,
                file_name text,
                line_no integer,
                text text,
                confidence real
            );
            create table if not exists manual_entries (
                id integer primary key autoincrement,
                asin text,
                product_name text,
                modification_lane text,
                vehicle_fitment text,
                source_channel text,
                price real,
                estimated_monthly_sales real,
                self_score real,
                supply_score real,
                risk_score real,
                notes text,
                created_at text
            );
            create table if not exists text_entries (
                id integer primary key autoincrement,
                asin text,
                title text,
                brand text,
                material text,
                item_weight text,
                connector_type text,
                fitment_years text,
                fitment_models text,
                replace_part_numbers text,
                about_items text,
                fulfillment text,
                seller_name text,
                seller_location text,
                seller_country text,
                seller_country_code text,
                seller_country_source text,
                seller_count real,
                fba_fees real,
                gross_margin real,
                variation_count real,
                variation_sold_30d text,
                delivery_days real,
                prime_delivery_days real,
                size text,
                color text,
                product_weight text,
                product_dimensions text,
                package_weight text,
                package_dimensions text,
                launch_date text,
                days_live real,
                total_keywords real,
                organic_keywords real,
                ppc_keywords real,
                keyword_distribution real,
                price real,
                monthly_sales real,
                monthly_revenue real,
                small_bsr real,
                large_bsr real,
                rating_avg real,
                rating_count real,
                gross_profit_per_unit real,
                estimated_fba_profit_per_unit real,
                estimated_monthly_profit real,
                package_weight_kg real,
                purchase_cost_est real,
                packaging_cost_est real,
                first_leg_cost_est real,
                duty_cost_est real,
                referral_fee_est real,
                ad_cost_est real,
                true_profit_per_unit_est real,
                true_margin_est real,
                true_monthly_profit_est real,
                profit_model_note text,
                fitment_type text,
                fitment_suggestion_json text,
                raw_text text,
                source_file text,
                created_at text
            );
            create table if not exists seller_origin_cache (
                merchant_id text primary key,
                seller_name text,
                business_name text,
                business_address text,
                country_code text,
                country_name text,
                source_url text,
                status text,
                checked_at text,
                last_error text
            );
            create table if not exists asin_seller_origin (
                asin text primary key,
                seller_name text,
                merchant_id text,
                business_name text,
                business_address text,
                country_code text,
                country_name text,
                product_url text,
                seller_url text,
                source text,
                status text,
                attempts integer default 0,
                last_checked_at text,
                last_error text
            );
            create table if not exists core_data_entries (
                id integer primary key autoincrement,
                asin text,
                source_type text,
                competitor_asin text,
                query text,
                observed_at text,
                monthly_sales real,
                monthly_revenue real,
                price real,
                review_count real,
                rating_avg real,
                first_available_date text,
                category_path text,
                brand text,
                has_a_plus integer,
                has_video integer,
                dimensions text,
                weight text,
                price_history_note text,
                bsr_history_note text,
                review_growth_note text,
                traffic_keywords text,
                raw_note text,
                created_at text
            );
            create table if not exists product_edits (
                asin text primary key,
                custom_name text,
                amazon_title text,
                brand text,
                category_path text,
                price real,
                monthly_sales real,
                monthly_revenue real,
                small_bsr real,
                large_bsr real,
                rating_avg real,
                review_count real,
                first_available_date text,
                modification_lane text,
                vehicle_fitment text,
                fitment_years text,
                fitment_models text,
                replace_part_numbers text,
                material text,
                connector_type text,
                amazon_url text,
                image_url text,
                fitment_type text,
                fitment_suggestion_json text,
                notes text,
                updated_at text
            );
            create table if not exists score_history (
                id integer primary key autoincrement,
                asin text,
                score_date text,
                score_version text,
                opportunity_score real,
                demand_score real,
                bsr_score real,
                revenue_score real,
                review_barrier_score real,
                profit_score real,
                seller_competition_score real,
                fitment_score real,
                lane_score real,
                keyword_score real,
                manual_score real,
                rank_no integer,
                notes text,
                weights_json text
            );
            create table if not exists score_weight_profiles (
                id integer primary key autoincrement,
                profile_name text unique,
                weights_json text,
                updated_at text
            );
            create table if not exists score_standard_versions (
                id integer primary key autoincrement,
                score_system text,
                version text,
                title text,
                status text,
                total_points real,
                standard_json text,
                notes text,
                created_at text,
                updated_at text,
                unique(score_system, version)
            );
            create table if not exists amazon_score_samples (
                id integer primary key autoincrement,
                score_system text,
                score_version text,
                sample_type text,
                sample_ref text,
                sample_name text,
                demand_strength_score real,
                revenue_potential_score real,
                category_entry_opportunity_score real,
                competition_entry_score real,
                total_score real,
                scoring_notes text,
                evidence_json text,
                created_at text
            );
            create table if not exists review_issues (
                id integer primary key autoincrement,
                asin text,
                review_rating real,
                review_text text,
                issue_type text,
                issue_severity text,
                issue_summary text,
                opportunity_hint text,
                source_file text,
                created_at text
            );
            create table if not exists suppliers (
                id integer primary key autoincrement,
                asin text,
                supplier_name text,
                supplier_channel text,
                estimated_cost real,
                moq real,
                lead_time text,
                supply_difficulty text,
                customization_available text,
                notes text,
                created_at text
            );
            create table if not exists category_market_library (
                id integer primary key autoincrement,
                category_code text,
                category_name text,
                category_name_en text,
                category_keywords text,
                marketplace text,
                source_platform text,
                analysis_period text,
                monthly_sales real,
                monthly_revenue real,
                avg_price real,
                product_count real,
                brand_count real,
                seller_count real,
                growth_rate real,
                market_concentration real,
                opportunity_score real,
                opportunity_notes text,
                market_evaluation text,
                market_star_rating integer,
                market_evaluated_at text,
                status text,
                source_file text unique,
                updated_at text,
                imported_at text
            );
            create table if not exists category_trend (
                id integer primary key autoincrement,
                category_id integer,
                period text,
                monthly_sales real,
                monthly_revenue real,
                avg_bsr real,
                avg_price real,
                source_sheet text,
                imported_at text
            );
            create table if not exists category_related_asin (
                id integer primary key autoincrement,
                category_id integer,
                asin text,
                ranking real,
                brand text,
                product_title text,
                image_url text,
                monthly_sales real,
                sales_proportion real,
                monthly_revenue real,
                revenue_proportion real,
                seller text,
                fulfillment text,
                price real,
                launch_date text,
                ratings real,
                rating real,
                reviews real,
                category_path text,
                category_bsr real,
                category_bsr_growth real,
                sub_category text,
                sub_category_bsr real,
                bullet_points text,
                product_overview text,
                source_url text,
                parent_asin text,
                relation_status text,
                imported_at text,
                unique(category_id, asin)
            );
            create table if not exists category_excluded_asin (
                id integer primary key autoincrement,
                category_id integer,
                asin text,
                reason text,
                created_at text,
                unique(category_id, asin)
            );
            create table if not exists global_excluded_brand (
                brand_key text primary key,
                brand_name text not null,
                reason text,
                created_at text,
                updated_at text
            );
            create table if not exists global_excluded_asin (
                asin text primary key,
                brand_key text,
                reason text,
                created_at text,
                updated_at text
            );
            create table if not exists category_update_snapshot (
                id integer primary key autoincrement,
                category_id integer,
                import_type text,
                source_file text,
                source_range text,
                sample_time text,
                row_count integer,
                matched_existing_count integer,
                updated_included_count integer,
                updated_excluded_count integer,
                unmatched_count integer,
                duplicate_count integer,
                error_count integer,
                summary_json text,
                created_at text
            );
            create table if not exists category_sales_update_log (
                id integer primary key autoincrement,
                snapshot_id integer,
                category_id integer,
                asin text,
                row_status text,
                source_rank real,
                monthly_sales real,
                monthly_revenue real,
                price real,
                reviews real,
                rating real,
                category_bsr real,
                source_file text,
                reason text,
                raw_json text,
                created_at text
            );
            create table if not exists category_brand_concentration (
                id integer primary key autoincrement,
                category_id integer,
                ranking real,
                brand text,
                products real,
                new_products real,
                monthly_sales real,
                sales_proportion real,
                monthly_revenue real,
                revenue_proportion real,
                avg_price real,
                ratings real,
                rating real,
                reviews real,
                imported_at text
            );
            create table if not exists category_seller_concentration (
                id integer primary key autoincrement,
                category_id integer,
                ranking real,
                seller_name text,
                products real,
                new_products real,
                monthly_sales real,
                sales_proportion real,
                monthly_revenue real,
                revenue_proportion real,
                imported_at text
            );
            create table if not exists category_price_band (
                id integer primary key autoincrement,
                category_id integer,
                price_band text,
                products real,
                sales real,
                sales_proportion real,
                monthly_revenue real,
                revenue_proportion real,
                imported_at text
            );
            create table if not exists category_decision_cache (
                category_id integer primary key,
                input_hash text not null,
                decision_json text not null,
                updated_at text not null
            );
            create table if not exists candidate_asin (
                asin text primary key,
                category_id integer,
                source text,
                brand text,
                product_title text,
                price real,
                monthly_sales real,
                monthly_revenue real,
                status text,
                notes text,
                created_at text,
                updated_at text
            );
            create table if not exists vehicles (
                id integer primary key autoincrement,
                brand text,
                model text,
                generation text,
                chassis_code text,
                year_start integer,
                year_end integer,
                engine_code text,
                vehicle_type text,
                image_url text,
                wiki_title text,
                wiki_extract text,
                source_url text,
                notes text,
                created_at text,
                updated_at text
            );
            create table if not exists asin_fitments (
                id integer primary key autoincrement,
                asin text not null,
                vehicle_id integer,
                brand text,
                model text,
                generation text,
                chassis_code text,
                year_start integer,
                year_end integer,
                engine_code text,
                trim text,
                fitment_confidence text,
                fitment_source text,
                fitment_note text,
                verified_status text default 'Unverified',
                created_at text,
                updated_at text,
                foreign key(vehicle_id) references vehicles(id)
            );
            create table if not exists platforms (
                id integer primary key autoincrement,
                platform_type text default 'Engine Platform',
                platform_name text not null,
                manufacturer text,
                platform_family text,
                platform_codes text,
                system_type text,
                year_start integer,
                year_end integer,
                representative_vehicles text,
                platform_description text,
                image_url text,
                notes text,
                created_at text,
                updated_at text
            );
            create table if not exists platform_urls (
                id integer primary key autoincrement,
                platform_id integer not null,
                url text not null,
                label text,
                notes text,
                created_at text,
                updated_at text,
                foreign key(platform_id) references platforms(id)
            );
            create table if not exists platform_vehicle_links (
                id integer primary key autoincrement,
                platform_id integer not null,
                vehicle_id integer,
                raw_vehicle_text text,
                link_note text,
                created_at text,
                updated_at text,
                foreign key(platform_id) references platforms(id),
                foreign key(vehicle_id) references vehicles(id)
            );
            create table if not exists asin_platform_fitments (
                id integer primary key autoincrement,
                asin text not null,
                platform_id integer,
                platform_name text,
                platform_type text,
                fitment_confidence text,
                fitment_source text,
                fitment_note text,
                verified_status text default 'Unverified',
                created_at text,
                updated_at text,
                foreign key(platform_id) references platforms(id)
            );
            create table if not exists vehicle_parc_reference (
                id integer primary key autoincrement,
                make text,
                model text,
                year integer,
                region text,
                liter text,
                block_type text,
                cylinders text,
                fuel_type text,
                vio real,
                normalized_make text,
                normalized_model text,
                model_family text,
                engine_label text,
                source_file text,
                imported_at text
            );
            create table if not exists vehicle_alias (
                id integer primary key autoincrement,
                alias_name text,
                standard_make text,
                standard_model text,
                alias_type text,
                confidence real,
                note text,
                created_at text,
                updated_at text,
                unique(alias_name, alias_type)
            );
            create table if not exists fitment_evidence (
                id integer primary key autoincrement,
                asin text not null,
                source_type text,
                source_text text,
                fitment_type text,
                extracted_make text,
                extracted_model text,
                extracted_year_start integer,
                extracted_year_end integer,
                extracted_engine text,
                engine_platform text,
                displacement text,
                year_scope text,
                confidence real,
                reason text,
                status text default 'suggested',
                matched_vehicle_id integer,
                standard_make text,
                standard_model text,
                matched_years text,
                population_data_json text,
                suggestion_json text,
                created_at text,
                updated_at text
            );
            create table if not exists asin_variation_vehicle_links (
                id integer primary key autoincrement,
                source_asin text not null,
                matched_asin text not null,
                vehicle_id integer not null,
                relation_type text default 'matched_variant_candidate',
                relation_status text default 'candidate',
                fitment_source text,
                fitment_note text,
                created_at text,
                updated_at text,
                foreign key(vehicle_id) references vehicles(id),
                unique(source_asin, matched_asin, vehicle_id)
            );
            create index if not exists idx_product_snapshots_asin on product_snapshots(asin);
            create index if not exists idx_sales_history_asin_period on sales_history(asin, period);
            create index if not exists idx_bsr_history_asin_observed on bsr_history(asin, observed_at);
            create index if not exists idx_keyword_history_asin_observed on keyword_history(asin, observed_at);
            create index if not exists idx_manual_entries_asin_created on manual_entries(asin, created_at);
            create index if not exists idx_text_entries_asin_created on text_entries(asin, created_at);
            create index if not exists idx_core_data_entries_asin_created on core_data_entries(asin, created_at);
            create index if not exists idx_product_edits_asin on product_edits(asin);
            create index if not exists idx_vehicles_brand_model on vehicles(brand, model);
            create index if not exists idx_asin_fitments_asin on asin_fitments(asin);
            create index if not exists idx_asin_fitments_vehicle on asin_fitments(vehicle_id);
            create index if not exists idx_platforms_type_name on platforms(platform_type, platform_name);
            create index if not exists idx_platform_urls_platform on platform_urls(platform_id);
            create index if not exists idx_platform_vehicle_links_platform on platform_vehicle_links(platform_id);
            create index if not exists idx_platform_vehicle_links_vehicle on platform_vehicle_links(vehicle_id);
            create index if not exists idx_asin_platform_fitments_asin on asin_platform_fitments(asin);
            create index if not exists idx_asin_platform_fitments_platform on asin_platform_fitments(platform_id);
            create index if not exists idx_vehicle_parc_make_model_year on vehicle_parc_reference(normalized_make, normalized_model, year);
            create index if not exists idx_vehicle_parc_family_year on vehicle_parc_reference(normalized_make, model_family, year);
            create index if not exists idx_vehicle_parc_region on vehicle_parc_reference(region);
            create index if not exists idx_vehicle_alias_alias on vehicle_alias(alias_name, alias_type);
            create index if not exists idx_fitment_evidence_asin on fitment_evidence(asin);
            create index if not exists idx_fitment_evidence_status on fitment_evidence(status);
            create index if not exists idx_asin_variation_source on asin_variation_vehicle_links(source_asin);
            create index if not exists idx_asin_variation_matched on asin_variation_vehicle_links(matched_asin);
            create index if not exists idx_asin_variation_vehicle on asin_variation_vehicle_links(vehicle_id);
            create index if not exists idx_score_history_asin_date on score_history(asin, score_date);
            create index if not exists idx_source_files_imported_at on source_files(imported_at);
            create index if not exists idx_ocr_summary_imported_at on ocr_summary(imported_at);
            create index if not exists idx_review_issues_asin_created on review_issues(asin, created_at);
            create index if not exists idx_suppliers_asin_created on suppliers(asin, created_at);
            create index if not exists idx_category_market_updated on category_market_library(updated_at);
            create index if not exists idx_category_related_asin on category_related_asin(asin);
            create index if not exists idx_category_related_category on category_related_asin(category_id);
            create index if not exists idx_category_excluded_asin on category_excluded_asin(category_id, asin);
            create index if not exists idx_category_update_snapshot on category_update_snapshot(category_id, created_at);
            create index if not exists idx_category_sales_update_log on category_sales_update_log(category_id, asin);
            create index if not exists idx_candidate_asin_updated on candidate_asin(updated_at);
            create index if not exists idx_asin_seller_origin_merchant on asin_seller_origin(merchant_id);
            create index if not exists idx_asin_seller_origin_country on asin_seller_origin(country_code);
            create index if not exists idx_seller_origin_country on seller_origin_cache(country_code);
            """
        )
        alias_now = now()
        conn.executemany(
            """
            insert or ignore into vehicle_alias(
                alias_name, standard_make, standard_model, alias_type, confidence, note, created_at, updated_at
            ) values (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("Optima", "", "", "brand_block", 0.98, "Optima battery/product term; only allow Kia Optima when Kia or clear sedan/model-year context is present.", alias_now, alias_now),
                ("Optima Batteries", "", "", "brand_block", 0.99, "Optima Batteries product brand; do not match Kia Optima by string alone.", alias_now, alias_now),
                ("Optima RedTop", "", "", "brand_block", 0.99, "Optima battery product line.", alias_now, alias_now),
                ("Optima YellowTop", "", "", "brand_block", 0.99, "Optima battery product line.", alias_now, alias_now),
                ("Optima BlueTop", "", "", "brand_block", 0.99, "Optima battery product line.", alias_now, alias_now),
                ("K&N", "", "", "brand_block", 0.95, "Aftermarket brand/product term; not a vehicle model.", alias_now, alias_now),
                ("AEM", "", "", "brand_block", 0.95, "Aftermarket brand/product term; not a vehicle model.", alias_now, alias_now),
                ("Spectre", "", "", "brand_block", 0.95, "Aftermarket brand/product term; not a vehicle model.", alias_now, alias_now),
                ("Mishimoto", "", "", "brand_block", 0.95, "Aftermarket brand/product term; not a vehicle model.", alias_now, alias_now),
                ("Rough Country", "", "", "brand_block", 0.95, "Aftermarket brand/product term; not a vehicle model.", alias_now, alias_now),
                ("Dorman", "", "", "brand_block", 0.95, "Aftermarket brand/product term; not a vehicle model.", alias_now, alias_now),
                ("MOOSUN", "", "", "brand_block", 0.9, "Aftermarket brand/product term; not a vehicle model.", alias_now, alias_now),
                ("GESEXI", "", "", "brand_block", 0.9, "Aftermarket brand/product term; not a vehicle model.", alias_now, alias_now),
                ("KAX", "", "", "brand_block", 0.9, "Aftermarket brand/product term; not a vehicle model.", alias_now, alias_now),
                ("DNA Motoring", "", "", "brand_block", 0.95, "Aftermarket brand/product term; not a vehicle model.", alias_now, alias_now),
                ("SBC", "Chevrolet", "Small Block Chevrolet", "engine_alias", 0.95, "Small Block Chevrolet engine platform alias.", alias_now, alias_now),
                ("Small Block Chevy", "Chevrolet", "Small Block Chevrolet", "engine_alias", 0.95, "Small Block Chevrolet engine platform alias.", alias_now, alias_now),
                ("Small Block Chevrolet", "Chevrolet", "Small Block Chevrolet", "engine_alias", 0.95, "Small Block Chevrolet engine platform alias.", alias_now, alias_now),
                ("Chevy", "Chevrolet", "", "vehicle_alias", 0.9, "Make alias for Chevrolet.", alias_now, alias_now),
                ("F150", "Ford", "F-150", "vehicle_alias", 0.9, "Model alias for Ford F-150.", alias_now, alias_now),
                ("F-150", "Ford", "F-150", "vehicle_alias", 0.95, "Standard Ford F-150 model form.", alias_now, alias_now),
                ("C10 Pickup", "Chevrolet", "C10", "vehicle_alias", 0.85, "Common C10 pickup alias.", alias_now, alias_now),
                ("K5 Blazer", "Chevrolet", "K5 Blazer", "vehicle_alias", 0.9, "Common Chevrolet K5 Blazer alias.", alias_now, alias_now),
            ],
        )
        edit_cols = {row["name"] for row in conn.execute("pragma table_info(product_edits)").fetchall()}
        if "image_url" not in edit_cols:
            conn.execute("alter table product_edits add column image_url text")
        if "fitment_type" not in edit_cols:
            conn.execute("alter table product_edits add column fitment_type text")
        if "fitment_suggestion_json" not in edit_cols:
            conn.execute("alter table product_edits add column fitment_suggestion_json text")
        vehicle_cols = {row["name"] for row in conn.execute("pragma table_info(vehicles)").fetchall()}
        vehicle_extra_cols = {
            "image_url": "text",
            "wiki_title": "text",
            "wiki_extract": "text",
            "source_url": "text",
        }
        for col, col_type in vehicle_extra_cols.items():
            if col not in vehicle_cols:
                conn.execute(f"alter table vehicles add column {col} {col_type}")
        platform_cols = {row["name"] for row in conn.execute("pragma table_info(platforms)").fetchall()}
        if "platform_description" not in platform_cols:
            conn.execute("alter table platforms add column platform_description text")
        text_cols = {row["name"] for row in conn.execute("pragma table_info(text_entries)").fetchall()}
        text_extra_cols = {
            "fulfillment": "text",
            "seller_name": "text",
            "seller_location": "text",
            "seller_country": "text",
            "seller_country_code": "text",
            "seller_country_source": "text",
            "seller_count": "real",
            "fba_fees": "real",
            "gross_margin": "real",
            "variation_count": "real",
            "variation_sold_30d": "text",
            "delivery_days": "real",
            "prime_delivery_days": "real",
            "size": "text",
            "color": "text",
            "product_weight": "text",
            "product_dimensions": "text",
            "package_weight": "text",
            "package_dimensions": "text",
            "launch_date": "text",
            "days_live": "real",
            "total_keywords": "real",
            "organic_keywords": "real",
            "ppc_keywords": "real",
            "keyword_distribution": "real",
            "price": "real",
            "monthly_sales": "real",
            "monthly_revenue": "real",
            "small_bsr": "real",
            "large_bsr": "real",
            "rating_avg": "real",
            "rating_count": "real",
            "gross_profit_per_unit": "real",
            "estimated_fba_profit_per_unit": "real",
            "estimated_monthly_profit": "real",
            "package_weight_kg": "real",
            "purchase_cost_est": "real",
            "packaging_cost_est": "real",
            "first_leg_cost_est": "real",
            "duty_cost_est": "real",
            "referral_fee_est": "real",
            "ad_cost_est": "real",
            "true_profit_per_unit_est": "real",
            "true_margin_est": "real",
            "true_monthly_profit_est": "real",
            "profit_model_note": "text",
            "fitment_type": "text",
            "fitment_suggestion_json": "text",
        }
        for col, col_type in text_extra_cols.items():
            if col not in text_cols:
                conn.execute(f"alter table text_entries add column {col} {col_type}")
        score_cols = {row["name"] for row in conn.execute("pragma table_info(score_history)").fetchall()}
        score_extra_cols = {
            "profit_score": "real",
            "seller_competition_score": "real",
            "fitment_score": "real",
            "lane_score": "real",
            "keyword_score": "real",
            "weights_json": "text",
        }
        for col, col_type in score_extra_cols.items():
            if col not in score_cols:
                conn.execute(f"alter table score_history add column {col} {col_type}")
        conn.execute(
            """
            update score_history
            set score_version='V0.1 Legacy'
            where score_version is null
               or trim(score_version)=''
               or lower(score_version) in ('current','amazon-v1','v1','v-legacy','legacy')
            """
        )
        category_cols = {row["name"] for row in conn.execute("pragma table_info(category_market_library)").fetchall()}
        category_extra_cols = {
            "category_code": "text",
            "category_name_en": "text",
            "category_keywords": "text",
            "market_evaluation": "text",
            "market_star_rating": "integer",
            "market_evaluated_at": "text",
        }
        for col, col_type in category_extra_cols.items():
            if col not in category_cols:
                conn.execute(f"alter table category_market_library add column {col} {col_type}")
        coded = {
            str(row["category_code"] or "").strip().lower()
            for row in conn.execute("select category_code from category_market_library where coalesce(category_code,'')<>''").fetchall()
        }
        uncoded = conn.execute(
            """
            select id
            from category_market_library
            where coalesce(category_code,'')=''
              and coalesce(status,'') <> 'archived_duplicate'
            order by imported_at, id
            """
        ).fetchall()
        next_code = 1
        for row in uncoded:
            while True:
                candidate = f"cat{next_code:02d}" if next_code < 100 else f"cat{next_code}"
                next_code += 1
                if candidate not in coded:
                    coded.add(candidate)
                    conn.execute("update category_market_library set category_code=? where id=?", (candidate, row["id"]))
                    break
        related_cols = {row["name"] for row in conn.execute("pragma table_info(category_related_asin)").fetchall()}
        related_extra_cols = {
            "image_url": "text",
            "category_path": "text",
            "category_bsr": "real",
            "category_bsr_growth": "real",
            "sub_category": "text",
            "sub_category_bsr": "real",
            "bullet_points": "text",
            "product_overview": "text",
            "source_url": "text",
            "parent_asin": "text",
            "latest_source_rank": "real",
            "latest_monthly_sales": "real",
            "latest_monthly_revenue": "real",
            "latest_price": "real",
            "latest_reviews": "real",
            "latest_rating": "real",
            "latest_category_bsr": "real",
            "latest_sales_sample_time": "text",
            "latest_sales_source_file": "text",
            "bsr_rank": "real",
            "market_rank": "real",
            "sample_source": "text",
            "sample_status": "text",
            "import_batch_id": "integer",
            "is_core_sample": "integer",
            "market_monthly_sales": "real",
            "market_monthly_revenue": "real",
            "market_price": "real",
            "market_reviews": "real",
            "market_rating": "real",
            "market_brand": "text",
            "market_seller": "text",
            "market_launch_date": "text",
            "market_category_path": "text",
            "market_keyword_source": "text",
            "market_source_file": "text",
            "market_segment": "text",
            "market_segment_group": "text",
            "classification_confidence": "text",
            "classification_reason": "text",
            "classified_at": "text",
        }
        for col, col_type in related_extra_cols.items():
            if col not in related_cols:
                conn.execute(f"alter table category_related_asin add column {col} {col_type}")
        conn.execute("create index if not exists idx_category_related_segment on category_related_asin(category_id, market_segment)")
        exclusion_now = now()
        conn.execute(
            """
            insert into global_excluded_brand(brand_key,brand_name,reason,created_at,updated_at)
            values('apremium','A-Premium','User-requested global sample exclusion',?,?)
            on conflict(brand_key) do update set
                brand_name=excluded.brand_name,reason=excluded.reason,updated_at=excluded.updated_at
            """,
            (exclusion_now, exclusion_now),
        )
        trigger_specs = {
            "product_snapshots": ["brand"],
            "text_entries": ["brand"],
            "core_data_entries": ["brand"],
            "product_edits": ["brand"],
            "candidate_asin": ["brand"],
            "category_related_asin": ["brand", "market_brand"],
        }
        for table_name in [
            "product_snapshots", "sales_history", "bsr_history", "keyword_history", "manual_entries",
            "score_history", "text_entries", "core_data_entries", "product_edits", "review_issues",
            "suppliers", "category_related_asin", "candidate_asin", "asin_fitments",
            "asin_platform_fitments", "fitment_evidence", "category_sales_update_log",
        ]:
            columns = {row["name"] for row in conn.execute(f"pragma table_info({table_name})").fetchall()}
            if "asin" not in columns:
                continue
            trigger_name = f"trg_global_exclusion_{table_name}"
            conn.execute(f"drop trigger if exists {trigger_name}_insert")
            conn.execute(f"drop trigger if exists {trigger_name}_update")
            brand_columns = [col for col in trigger_specs.get(table_name, []) if col in columns]
            brand_match = " or ".join(
                f"lower(replace(replace(replace(coalesce(new.{col},''),'-',''),' ',''),'_',''))='apremium'"
                for col in brand_columns
            ) or "0"
            condition = (
                f"({brand_match}) or exists(select 1 from global_excluded_asin e where upper(e.asin)=upper(new.asin))"
            )
            register = ""
            if brand_columns:
                register = (
                    "insert into global_excluded_asin(asin,brand_key,reason,created_at,updated_at) "
                    "select upper(trim(new.asin)),'apremium','A-Premium global exclusion',datetime('now'),datetime('now') "
                    f"where ({brand_match}) and coalesce(trim(new.asin),'')<>'' "
                    "on conflict(asin) do update set brand_key='apremium',reason='A-Premium global exclusion',updated_at=datetime('now');"
                )
            for event in ("insert", "update"):
                conn.executescript(
                    f"""
                    create trigger {trigger_name}_{event}
                    after {event} on {table_name}
                    when {condition}
                    begin
                        {register}
                        delete from {table_name} where rowid=new.rowid;
                    end;
                    """
                )
        conn.execute(
            "delete from score_standard_versions where score_system='Amazon Opportunity Score' and version='Legacy Relative Score'"
        )
        conn.execute(
            "delete from score_standard_versions where score_system='Amazon Opportunity Score' and version='V0.1' and status='active_baseline'"
        )
        legacy_standard = AMAZON_OPPORTUNITY_LEGACY_STANDARD
        hill_standard = hill_score_standard()
        standards = [
            (
                legacy_standard["score_system"],
                legacy_standard["version"],
                "Amazon Opportunity Score V0.1 Legacy",
                "legacy_reference",
                100,
                json.dumps(legacy_standard, ensure_ascii=False, sort_keys=True),
                "Legacy scoring renamed to V0.1 and kept for reference only.",
                now(),
                now(),
            ),
            (
                AMAZON_OPPORTUNITY_V1_STANDARD["score_system"],
                AMAZON_OPPORTUNITY_V1_STANDARD["version"],
                "Amazon Opportunity Score V1.0",
                "active_baseline",
                AMAZON_OPPORTUNITY_V1_STANDARD["total_points"],
                json.dumps(AMAZON_OPPORTUNITY_V1_STANDARD, ensure_ascii=False, sort_keys=True),
                "Active Amazon Opportunity Score baseline; thresholds will be calibrated as sample size grows.",
                now(),
                now(),
            ),
            (
                hill_standard.get("score_system") or "Amazon Opportunity Score",
                hill_standard.get("version") or "Hill",
                "Amazon Opportunity Score Hill",
                hill_standard.get("status") or "active_alternative",
                hill_standard.get("total_points") or 100,
                json.dumps(hill_standard, ensure_ascii=False, sort_keys=True),
                "Hill scoring loaded from scoring_skills/hill/SKILL.md.",
                now(),
                now(),
            ),
        ]
        for row in standards:
            conn.execute(
                """
                insert into score_standard_versions(
                    score_system,version,title,status,total_points,standard_json,notes,created_at,updated_at
                ) values(?,?,?,?,?,?,?,?,?)
                on conflict(score_system, version) do update set
                    title=excluded.title,
                    status=excluded.status,
                    total_points=excluded.total_points,
                    standard_json=excluded.standard_json,
                    notes=excluded.notes,
                    updated_at=excluded.updated_at
                """,
                row,
            )


init_db()


def clean_cols(df: pd.DataFrame) -> pd.DataFrame:
    out = df.dropna(how="all").copy()
    out.columns = [str(c).strip() for c in out.columns]
    return out


def number(value: Any) -> float | None:
    if pd.isna(value):
        return None
    text = str(value).strip().replace(",", "").replace("$", "").replace("%", "")
    if text.endswith("+"):
        text = text[:-1]
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_weight_kg(value: Any) -> float | None:
    text = str(value or "").lower().replace(",", " ").strip()
    if not text:
        return None
    matches = re.findall(r"([0-9]+(?:\.[0-9]+)?)\s*(kilograms?|kg|pounds?|lbs?|ounces?|oz)\b", text, re.I)
    if not matches:
        raw = number(text)
        return raw
    unit_priority = {"kilogram": 0, "kg": 0, "pound": 1, "lb": 1, "ounce": 2, "oz": 2}
    value_text, unit = sorted(matches, key=lambda item: unit_priority.get(item[1].rstrip("s").lower(), 9))[0]
    weight = float(value_text)
    unit = unit.rstrip("s").lower()
    if unit in ["kilogram", "kg"]:
        return round(weight, 3)
    if unit in ["pound", "lb"]:
        return round(weight * 0.453592, 3)
    if unit in ["ounce", "oz"]:
        return round(weight * 0.0283495, 3)
    return None


def estimate_profit_model(price: float | None, fba_fees: float | None, monthly_sales: float | None, package_weight: str) -> dict[str, Any]:
    if price is None or price <= 0:
        return {
            "package_weight_kg": parse_weight_kg(package_weight),
            "profit_model_note": "缺少售价，暂不能估算真实利润。",
        }
    package_weight_kg = parse_weight_kg(package_weight) or 0.5
    purchase_cost = price * 0.30
    packaging_cost = 0.50
    first_leg_cost = max(0.30, package_weight_kg * 1.50)
    duty_cost = price * 0.05
    referral_fee = price * 0.12
    fba_cost = fba_fees or 0
    ad_cost = price * 0.08
    true_profit = price - purchase_cost - packaging_cost - first_leg_cost - duty_cost - referral_fee - fba_cost - ad_cost
    return {
        "package_weight_kg": round(package_weight_kg, 3),
        "purchase_cost_est": round(purchase_cost, 2),
        "packaging_cost_est": round(packaging_cost, 2),
        "first_leg_cost_est": round(first_leg_cost, 2),
        "duty_cost_est": round(duty_cost, 2),
        "referral_fee_est": round(referral_fee, 2),
        "ad_cost_est": round(ad_cost, 2),
        "true_profit_per_unit_est": round(true_profit, 2),
        "true_margin_est": round(true_profit / price * 100, 1),
        "true_monthly_profit_est": round(true_profit * monthly_sales, 2) if monthly_sales is not None else None,
        "profit_model_note": "估算假设：采购=售价30%，包装=$0.50，宁波头程/海运=$1.50/kg且最低$0.30，关税=售价5%，Amazon佣金=售价12%，广告=售价8%；卖家精灵毛利率仅保留为平台参考。",
    }


def text_value(row: pd.Series, *cols: str) -> str:
    for col in cols:
        if col in row and pd.notna(row[col]) and str(row[col]).strip():
            return str(row[col]).strip()
    return ""


def num_value(row: pd.Series, *cols: str) -> float | None:
    for col in cols:
        if col in row:
            val = number(row[col])
            if val is not None:
                return val
    return None


def safe_folder_name(text: str) -> str:
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text)
    text = re.sub(r"\s+", " ", text).strip(" ._-")
    return text[:80] if text else ""


def upload_rel_path(path: Path) -> str:
    try:
        return str(path.relative_to(UPLOAD_DIR)).replace("\\", "/")
    except ValueError:
        return path.name


def category_report_rel_path(path: Path) -> str:
    try:
        return f"category_reports/{path.relative_to(CATEGORY_REPORT_DIR).as_posix()}"
    except ValueError:
        return f"category_reports/{path.name}" if CATEGORY_REPORT_DIR in path.parents else upload_rel_path(path)



def parse_category_file_meta(path: Path) -> dict[str, str]:
    stem = path.stem
    marketplace = ""
    period = ""
    category_hint = ""
    market_match = re.match(r"(?P<market>[A-Z]{2})-Market-(?P<rest>.+)", stem, re.I)
    if market_match:
        marketplace = market_match.group("market").upper()
    period_match = re.search(r"Last[-_\s]*(?P<days>\d+)[-_\s]*days", stem, re.I)
    if period_match:
        period = f"Last {period_match.group('days')} days"
        tail = stem[period_match.end():].strip("-_ ")
        if tail and re.search(r"[A-Za-z]", tail):
            category_hint = re.sub(r"[_-]+", " ", tail).strip()
    return {
        "category_name": "",
        "category_name_en": category_hint,
        "marketplace": marketplace or "US",
        "analysis_period": period or "Last 30 days",
        "source_platform": "SellerSprite",
    }

def is_category_market_report(path: Path) -> bool:
    if path.suffix.lower() not in {".xlsx", ".xls"}:
        return False
    try:
        xl = pd.ExcelFile(path)
        sheets = {str(s).strip().lower() for s in xl.sheet_names}
    except Exception:
        return False
    required = {"market analysis", "industry sell trends", "listing concentration"}
    return required.issubset(sheets)


def is_category_bsr_bundle_report(path: Path) -> bool:
    if path.suffix.lower() not in {".xlsx", ".xls"}:
        return False
    try:
        xl = pd.ExcelFile(path)
        sheets = {str(s).strip().lower() for s in xl.sheet_names}
        if not {"us", "brands", "sellers"}.issubset(sheets):
            return False
        us_df = clean_cols(pd.read_excel(path, sheet_name="US", nrows=5))
    except Exception:
        return False
    required_cols = {"ASIN", "Product Title", "Monthly Sales", "Monthly revenue($)", "Price($)", "Rating"}
    return required_cols.issubset(set(us_df.columns))


def is_product_sales_history_report(path: Path) -> bool:
    if path.suffix.lower() not in {".xlsx", ".xls"}:
        return False
    try:
        xl = pd.ExcelFile(path)
        sheets = {str(s).strip().lower() for s in xl.sheet_names}
        if not {"history sales", "history amounts"}.issubset(sheets):
            return False
        sales_df = clean_cols(pd.read_excel(path, sheet_name="History Sales", nrows=5))
    except Exception:
        return False
    return {"ASIN", "Product Title"}.issubset(set(sales_df.columns))


def latest_history_period(columns: list[Any], amount: bool = False) -> str:
    pattern = r"^\d{4}-\d{2}\(\$\)$" if amount else r"^\d{4}-\d{2}$"
    periods = sorted(str(col).replace("($)", "") for col in columns if re.match(pattern, str(col)))
    return periods[-1] if periods else ""


def load_product_sales_history_update_rows(path: Path) -> tuple[pd.DataFrame, str]:
    sales_df = read_report_sheet(path, "History Sales").fillna("")
    amounts_df = read_report_sheet(path, "History Amounts").fillna("")
    price_df = read_report_sheet(path, "History Price").fillna("")
    period = latest_history_period(sales_df.columns.tolist())
    amount_col = f"{period}($)" if period else ""
    if not period or amount_col not in set(amounts_df.columns):
        raise HTTPException(status_code=400, detail="Product sales history file has no readable monthly sales/revenue columns")

    amount_by_asin = {
        normalize_asin_value(text_col(row, "ASIN")): num_col(row, amount_col)
        for _, row in amounts_df.iterrows()
        if normalize_asin_value(text_col(row, "ASIN"))
    }
    price_by_asin = {}
    if not price_df.empty and amount_col in set(price_df.columns):
        price_by_asin = {
            normalize_asin_value(text_col(row, "ASIN")): num_col(row, amount_col)
            for _, row in price_df.iterrows()
            if normalize_asin_value(text_col(row, "ASIN"))
        }

    rows: list[dict[str, Any]] = []
    for _, row in sales_df.iterrows():
        asin = normalize_asin_value(text_col(row, "ASIN"))
        if not asin:
            continue
        rows.append({
            "#": None,
            "ASIN": asin,
            "Product Title": text_col(row, "Product Title"),
            "URL": text_col(row, "URL"),
            "ParentASIN": text_col(row, "ParentASIN"),
            "Category Path": text_col(row, "Dominant Category"),
            "Monthly Sales": num_col(row, period),
            "Monthly revenue($)": amount_by_asin.get(asin),
            "Price($)": price_by_asin.get(asin),
            "Ratings": None,
            "Rating": None,
            "Category BSR": None,
        })
    return pd.DataFrame(rows), f"History {period}"


def is_bullet_points_report(path: Path) -> bool:
    if path.suffix.lower() not in {".xlsx", ".xls"}:
        return False
    try:
        xl = pd.ExcelFile(path)
        if "US" not in xl.sheet_names:
            return False
        us_df = clean_cols(pd.read_excel(path, sheet_name="US", nrows=5))
    except Exception:
        return False
    cols = set(us_df.columns)
    return {"ASIN", "Title", "Bullet Points"}.issubset(cols)


def read_report_sheet(path: Path, sheet_name: str) -> pd.DataFrame:
    try:
        return clean_cols(pd.read_excel(path, sheet_name=sheet_name))
    except Exception:
        return pd.DataFrame()



def parse_bsr_bundle_meta(path: Path) -> dict[str, str]:
    stem = path.stem
    marketplace = "US"
    m = re.match(r"BSR\((?P<name>.+?)\)-(?P<count>\d+)-(?P<market>[A-Z]{2})-(?P<date>\d{8})", stem, re.I)
    if m:
        marketplace = m.group("market").upper()
    return {
        "category_name": "",
        "marketplace": marketplace,
        "analysis_period": "Current Top 50 + sales history",
        "source_platform": "SellerSprite",
    }

def find_bsr_companion_file(path: Path, patterns: list[str]) -> Path | None:
    for pattern in patterns:
        matches = sorted(path.parent.glob(pattern), key=lambda item: item.stat().st_mtime, reverse=True)
        if matches:
            return matches[0]
    return None


def bsr_bundle_companions(path: Path) -> dict[str, Path | None]:
    return {
        "sales": find_bsr_companion_file(path, ["*product-sales*.xlsx", "*Product-Sales*.xlsx"]),
        "bullet": find_bsr_companion_file(path, ["*Bullet-Points*.xlsx", "*bullet-points*.xlsx"]),
    }


def load_bsr_bullet_map(path: Path | None) -> dict[str, dict[str, str]]:
    if not path or not path.exists():
        return {}
    df = read_report_sheet(path, "US")
    out: dict[str, dict[str, str]] = {}
    for idx, row in df.iterrows():
        asin = text_col(row, "ASIN").upper()
        if not asin:
            continue
        out[asin] = {
            "listing_order": idx + 1,
            "bullet_points": clean_report_text(text_col(row, "Bullet Points")),
            "product_overview": clean_report_text(text_col(row, "Product Overview")),
            "title": clean_report_text(text_col(row, "Title")),
        }
    return out


def clean_report_text(value: Any) -> str:
    text = "" if value is None else str(value)
    if not text:
        return ""
    text = text.replace("\ufffdC", "-").replace("\ufffdc", "-")
    text = text.replace("\ufffd\ufffd", "\ufffd\ufffd")
    text = re.sub(r"\ufffd\ufffd([^:\n\ufffd]{1,80})\ufffd\ufffd(?=:)", r"【\1】", text)
    text = re.sub(r"\ufffd\ufffd([^:\n\ufffd]{1,80})\ufffd\ufffd", r"【\1】", text)
    text = text.replace("90\ufffd\ufffd", "90°").replace("180\ufffd\ufffd", "180°")
    text = re.sub(r"(?<=\d)\ufffd\ufffd(?=[\s,);]|$)", "\u00b0", text)
    text = text.replace("\ufffd\ufffd", "")
    text = text.replace("\ufffd", "")
    return text.strip()


def bullet_points_category_name(path: Path) -> str:
    return ""


def create_pending_bullet_category(conn: sqlite3.Connection, path: Path, bullet_map: dict[str, dict[str, str]], imported_at: str) -> dict[str, Any]:
    source_ref = category_report_rel_path(path)
    category_name = bullet_points_category_name(path)
    notes = (
        "Bullet Points file uploaded before the matching BSR/category ranking report. "
        "Rows keep the exported page order, but they are not used in CR4 or market size until the matching sales/category report is imported."
    )
    conn.execute(
        """
        insert into category_market_library(
            category_name,category_name_en,category_keywords,marketplace,source_platform,analysis_period,
            monthly_sales,monthly_revenue,avg_price,product_count,brand_count,seller_count,growth_rate,
            market_concentration,opportunity_score,opportunity_notes,status,source_file,updated_at,imported_at
        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        on conflict(source_file) do update set
            category_name=coalesce(nullif(category_market_library.category_name,''), excluded.category_name),
            category_name_en=coalesce(nullif(category_market_library.category_name_en,''), excluded.category_name_en),
            category_keywords=coalesce(nullif(category_market_library.category_keywords,''), excluded.category_keywords),
            product_count=excluded.product_count,
            opportunity_notes=excluded.opportunity_notes,
            status=excluded.status,
            updated_at=excluded.updated_at,
            imported_at=excluded.imported_at
        """,
        (
            category_name,
            "",
            "",
            "US",
            "SellerSprite",
            "Bullet Points pending BSR",
            None,
            None,
            None,
            len(bullet_map),
            None,
            None,
            None,
            None,
            None,
            notes,
            "needs_bsr",
            source_ref,
            imported_at,
            imported_at,
        ),
    )
    category_id = conn.execute("select id from category_market_library where source_file=?", (source_ref,)).fetchone()["id"]
    excluded_asins = {
        str(row["asin"] or "").upper()
        for row in conn.execute("select asin from category_excluded_asin where category_id=?", (category_id,)).fetchall()
    }
    conn.execute("delete from category_related_asin where category_id=?", (category_id,))
    for asin, bullet in bullet_map.items():
        if asin.upper() in excluded_asins:
            continue
        conn.execute(
            """
            insert into category_related_asin(
                category_id,asin,ranking,brand,product_title,monthly_sales,sales_proportion,monthly_revenue,
                revenue_proportion,seller,fulfillment,price,launch_date,ratings,rating,reviews,relation_status,
                imported_at,bullet_points,product_overview
            ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                category_id,
                asin,
                bullet.get("listing_order"),
                "",
                bullet.get("title", ""),
                None,
                None,
                None,
                None,
                "",
                "",
                None,
                "",
                None,
                None,
                None,
                "bullet_only_pending_bsr",
                imported_at,
                bullet.get("bullet_points", ""),
                bullet.get("product_overview", ""),
            ),
        )
    return {"category_id": category_id, "category_name": category_name, "pending_rows": len(bullet_map)}


def import_bullet_points_update(path: Path, create_pending_category: bool = False, apply_bullet_order: bool = False) -> dict[str, Any]:
    imported_at = now()
    bullet_map = load_bsr_bullet_map(path)
    updated = 0
    unmatched: list[str] = []
    matched_category_counts: dict[int, int] = {}
    pending_asin_rows = 0
    pending_category: dict[str, Any] | None = None
    with db() as conn:
        for asin, bullet in bullet_map.items():
            rows = conn.execute("select id, category_id from category_related_asin where upper(asin)=?", (asin,)).fetchall()
            if not rows:
                unmatched.append(asin)
                continue
            for row in rows:
                category_id = int(row["category_id"])
                matched_category_counts[category_id] = matched_category_counts.get(category_id, 0) + 1
                conn.execute(
                    """
                    update category_related_asin
                    set bullet_points=coalesce(nullif(?,''), bullet_points),
                        product_overview=coalesce(nullif(?,''), product_overview),
                        product_title=coalesce(nullif(product_title,''), ?),
                        ranking=coalesce(?, ranking),
                        imported_at=?
                    where id=?
                    """,
                    (
                        bullet.get("bullet_points", ""),
                        bullet.get("product_overview", ""),
                        bullet.get("title", ""),
                        bullet.get("listing_order") if apply_bullet_order else None,
                        imported_at,
                        row["id"],
                    ),
                )
                updated += 1
        if create_pending_category and bullet_map:
            if updated == 0:
                pending_category = create_pending_bullet_category(conn, path, bullet_map, imported_at)
            elif unmatched and matched_category_counts:
                target_category_id = max(matched_category_counts.items(), key=lambda item: item[1])[0]
                for asin in unmatched:
                    bullet = bullet_map.get(asin) or {}
                    conn.execute(
                        """
                        insert into category_related_asin(
                            category_id,asin,ranking,brand,product_title,monthly_sales,sales_proportion,monthly_revenue,
                            revenue_proportion,seller,fulfillment,price,launch_date,ratings,rating,reviews,relation_status,
                            imported_at,bullet_points,product_overview
                        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        on conflict(category_id, asin) do update set
                            ranking=coalesce(excluded.ranking, category_related_asin.ranking),
                            product_title=coalesce(nullif(excluded.product_title,''), category_related_asin.product_title),
                            bullet_points=coalesce(nullif(excluded.bullet_points,''), category_related_asin.bullet_points),
                            product_overview=coalesce(nullif(excluded.product_overview,''), category_related_asin.product_overview),
                            relation_status=coalesce(nullif(category_related_asin.relation_status,''), excluded.relation_status),
                            imported_at=excluded.imported_at
                        """,
                        (
                            target_category_id,
                            asin,
                            bullet.get("listing_order") if apply_bullet_order else None,
                            "",
                            bullet.get("title", ""),
                            None,
                            None,
                            None,
                            None,
                            "",
                            "",
                            None,
                            "",
                            None,
                            None,
                            None,
                            "bullet_only_pending_bsr",
                            imported_at,
                            bullet.get("bullet_points", ""),
                            bullet.get("product_overview", ""),
                        ),
                    )
                    pending_asin_rows += 1
            if apply_bullet_order and matched_category_counts:
                target_category_id = max(matched_category_counts.items(), key=lambda item: item[1])[0]
                placeholders = ",".join("?" for _ in bullet_map)
                conn.execute(
                    f"""
                    update category_related_asin
                    set ranking=null
                    where category_id=?
                      and upper(asin) not in ({placeholders})
                    """,
                    (target_category_id, *bullet_map.keys()),
                )
    note = "Bullet-only files update existing category ASIN evidence only."
    if bullet_map and updated == 0:
        note = (
            "No existing category ASIN matched this Bullet-only file, so a pending category was created with the exported page order. "
            "Import the matching sales/category report later to fill market size and CR4."
        )
    elif pending_asin_rows:
        note = (
            "Matched ASINs updated existing category rows. Unmatched Bullet rows were attached to the matched category as pending BSR rows; "
            "they are visible with the current page order, but do not carry sales or revenue until the matching category report is imported."
        )
    return {
        "type": "bullet_points_update",
        "rows_in_file": len(bullet_map),
        "updated_related_asin_rows": updated,
        "pending_asin_rows": pending_asin_rows,
        "pending_category": pending_category,
        "unmatched_asins": unmatched[:50],
        "unmatched_count": len(unmatched),
        "note": note,
    }


def history_month_columns(df: pd.DataFrame) -> list[str]:
    return [str(col) for col in df.columns if re.match(r"20\d{2}-\d{2}(?:\(\$\))?$", str(col))]


def import_bsr_history_trends(conn: sqlite3.Connection, category_id: int, sales_path: Path | None, imported_at: str) -> int:
    if not sales_path or not sales_path.exists():
        return 0
    sales_df = read_report_sheet(sales_path, "History Sales")
    amount_df = read_report_sheet(sales_path, "History Amounts")
    price_df = read_report_sheet(sales_path, "History Price")
    sales_months = history_month_columns(sales_df)
    amount_months = history_month_columns(amount_df)
    price_months = history_month_columns(price_df)
    rows_written = 0
    months = sorted({m.replace("($)", "") for m in sales_months + amount_months + price_months})
    for month in months:
        sales_col = month
        amount_col = f"{month}($)"
        price_col = f"{month}($)"
        monthly_sales = None
        monthly_revenue = None
        avg_price = None
        if sales_col in sales_df.columns:
            values = [number(v) for v in sales_df[sales_col].tolist()]
            values = [v for v in values if v is not None]
            monthly_sales = sum(values) if values else None
        if amount_col in amount_df.columns:
            values = [number(v) for v in amount_df[amount_col].tolist()]
            values = [v for v in values if v is not None]
            monthly_revenue = sum(values) if values else None
        if price_col in price_df.columns:
            values = [number(v) for v in price_df[price_col].tolist()]
            values = [v for v in values if v is not None]
            avg_price = sum(values) / len(values) if values else None
        if monthly_sales is None and monthly_revenue is None and avg_price is None:
            continue
        conn.execute(
            "insert into category_trend(category_id,period,monthly_sales,monthly_revenue,avg_bsr,avg_price,source_sheet,imported_at) values(?,?,?,?,?,?,?,?)",
            (category_id, month, monthly_sales, monthly_revenue, None, avg_price, "US-product-sales", imported_at),
        )
        rows_written += 1
    return rows_written


def import_category_bsr_bundle_excel(path: Path) -> dict[str, Any]:
    meta = parse_bsr_bundle_meta(path)
    imported_at = now()
    source_ref = category_report_rel_path(path)
    companions = bsr_bundle_companions(path)
    bullet_map = load_bsr_bullet_map(companions["bullet"])
    listing_df = read_report_sheet(path, "US").fillna("")
    brand_df = read_report_sheet(path, "Brands")
    seller_df = read_report_sheet(path, "Sellers")
    listing_df = listing_df[listing_df.get("ASIN", pd.Series(dtype=object)).astype(str).str.strip() != ""].copy()

    monthly_sales = sum(number(v) or 0 for v in listing_df.get("Monthly Sales", pd.Series(dtype=object)).tolist())
    monthly_revenue = sum(number(v) or 0 for v in listing_df.get("Monthly revenue($)", pd.Series(dtype=object)).tolist())
    prices = [number(v) for v in listing_df.get("Price($)", pd.Series(dtype=object)).tolist()]
    prices = [v for v in prices if v is not None]
    avg_price = (sum(prices) / len(prices)) if prices else None
    product_count = len(listing_df)
    brand_count = len([x for x in listing_df.get("Brand", pd.Series(dtype=object)).astype(str).str.strip().unique().tolist() if x])
    seller_count = len(seller_df.dropna(how="all")) if not seller_df.empty else None
    growth_rate = None
    market_concentration = None
    if not brand_df.empty and "Market Share" in brand_df.columns:
        top3 = sum(number(v) or 0 for v in brand_df["Market Share"].head(3).tolist())
        market_concentration = round(top3, 2) if top3 else None
    opportunity_score = score_category_market(monthly_sales, monthly_revenue, growth_rate, None, None, 0)
    status = "opportunity" if opportunity_score >= 72 else "watch" if opportunity_score >= 45 else "hold"
    opportunity_notes = (
        "Imported from SellerSprite BSR Top 50 bundle. Current BSR data, brand/seller concentration, "
        "sales history, and bullet-point evidence are merged by ASIN when companion files are present."
    )

    with db() as conn:
        conn.execute(
            """
            insert into category_market_library(
                category_name,category_name_en,category_keywords,marketplace,source_platform,analysis_period,monthly_sales,monthly_revenue,avg_price,
                product_count,brand_count,seller_count,growth_rate,market_concentration,opportunity_score,
                opportunity_notes,status,source_file,updated_at,imported_at
            ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            on conflict(source_file) do update set
                category_name=coalesce(nullif(category_market_library.category_name,''), excluded.category_name),
                category_name_en=coalesce(nullif(category_market_library.category_name_en,''), excluded.category_name_en),
                category_keywords=coalesce(nullif(category_market_library.category_keywords,''), excluded.category_keywords),
                marketplace=excluded.marketplace,
                source_platform=excluded.source_platform,
                analysis_period=excluded.analysis_period,
                monthly_sales=excluded.monthly_sales,
                monthly_revenue=excluded.monthly_revenue,
                avg_price=excluded.avg_price,
                product_count=excluded.product_count,
                brand_count=excluded.brand_count,
                seller_count=excluded.seller_count,
                growth_rate=excluded.growth_rate,
                market_concentration=excluded.market_concentration,
                opportunity_score=excluded.opportunity_score,
                opportunity_notes=excluded.opportunity_notes,
                status=excluded.status,
                updated_at=excluded.updated_at,
                imported_at=excluded.imported_at
            """,
            (
                meta["category_name"],
                "",
                "",
                meta["marketplace"],
                meta["source_platform"],
                meta["analysis_period"],
                monthly_sales,
                monthly_revenue,
                avg_price,
                product_count,
                brand_count,
                seller_count,
                growth_rate,
                market_concentration,
                opportunity_score,
                opportunity_notes,
                status,
                source_ref,
                imported_at,
                imported_at,
            ),
        )
        inserted_id = conn.execute("select id from category_market_library where source_file=?", (source_ref,)).fetchone()["id"]
        canonical = None
        category_id = canonical["id"] if canonical else inserted_id
        if category_id != inserted_id:
            conn.execute("delete from category_market_library where id=?", (inserted_id,))
            conn.execute(
                """
                update category_market_library
                set category_name=?, category_name_en=?, category_keywords=?, marketplace=?, source_platform=?,
                    analysis_period=?, monthly_sales=?, monthly_revenue=?, avg_price=?, product_count=?,
                    brand_count=?, seller_count=?, growth_rate=?, market_concentration=?, opportunity_score=?,
                    opportunity_notes=?, status=?, source_file=?, updated_at=?, imported_at=?
                where id=?
                """,
                (
                    meta["category_name"],
                    "",
                    "",
                    meta["marketplace"],
                    meta["source_platform"],
                    meta["analysis_period"],
                    monthly_sales,
                    monthly_revenue,
                    avg_price,
                    product_count,
                    brand_count,
                    seller_count,
                    growth_rate,
                    market_concentration,
                    opportunity_score,
                    opportunity_notes,
                    status,
                    source_ref,
                    imported_at,
                    imported_at,
                    category_id,
                ),
            )
        for table in [
            "category_trend",
            "category_related_asin",
            "category_brand_concentration",
            "category_seller_concentration",
            "category_price_band",
        ]:
            conn.execute(f"delete from {table} where category_id=?", (category_id,))
        excluded_asins = {
            str(row["asin"] or "").upper()
            for row in conn.execute("select asin from category_excluded_asin where category_id=?", (category_id,)).fetchall()
        }

        for _, row in listing_df.iterrows():
            asin = text_col(row, "ASIN").upper()
            if not asin:
                continue
            if asin in excluded_asins:
                continue
            bullet = bullet_map.get(asin, {})
            conn.execute(
                """
                insert into category_related_asin(
                    category_id,asin,ranking,brand,product_title,image_url,monthly_sales,sales_proportion,
                    monthly_revenue,revenue_proportion,seller,fulfillment,price,launch_date,ratings,rating,reviews,
                    category_path,category_bsr,category_bsr_growth,sub_category,sub_category_bsr,bullet_points,
                    product_overview,source_url,parent_asin,relation_status,imported_at
                ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    category_id,
                    asin,
                    num_col(row, "#"),
                    text_col(row, "Brand"),
                    text_col(row, "Product Title") or bullet.get("title", ""),
                    text_col(row, "Image URL"),
                    num_col(row, "Monthly Sales"),
                    None,
                    num_col(row, "Monthly revenue($)"),
                    None,
                    text_col(row, "BuyBox Seller", "Sellers"),
                    text_col(row, "Fulfillment"),
                    num_col(row, "Price($)"),
                    text_col(row, "Date Available"),
                    num_col(row, "Ratings"),
                    num_col(row, "Rating"),
                    num_col(row, "Ratings"),
                    text_col(row, "Category Path"),
                    num_col(row, "Category BSR"),
                    num_col(row, "Category BSR Growth"),
                    text_col(row, "Sub-Category"),
                    num_col(row, "Sub-Category BSR"),
                    bullet.get("bullet_points") or text_col(row, "Bullet Points"),
                    bullet.get("product_overview") or text_col(row, "Product Overview"),
                    text_col(row, "URL"),
                    text_col(row, "ParentASIN"),
                    "watch",
                    imported_at,
                ),
            )
        trend_rows = import_bsr_history_trends(conn, category_id, companions["sales"], imported_at)

        for idx, row in enumerate(brand_df.to_dict("records"), 1):
            brand = str(row.get("Brand") or "").strip()
            if not brand:
                continue
            conn.execute(
                """
                insert into category_brand_concentration(
                    category_id,ranking,brand,products,new_products,monthly_sales,sales_proportion,
                    monthly_revenue,revenue_proportion,avg_price,ratings,rating,reviews,imported_at
                ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    category_id,
                    idx,
                    brand,
                    None,
                    None,
                    number(row.get("Monthly Sales")),
                    number(row.get("Market Share")),
                    number(row.get("Monthly Revenue($)")),
                    None,
                    number(row.get("Avg. Price($)")),
                    None,
                    None,
                    None,
                    imported_at,
                ),
            )
        for idx, row in enumerate(seller_df.to_dict("records"), 1):
            seller = str(row.get("Sellers") or "").strip()
            if not seller:
                continue
            conn.execute(
                """
                insert into category_seller_concentration(
                    category_id,ranking,seller_name,products,new_products,monthly_sales,sales_proportion,
                    monthly_revenue,revenue_proportion,imported_at
                ) values(?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    category_id,
                    idx,
                    seller,
                    None,
                    None,
                    number(row.get("Monthly Sales")),
                    number(row.get("Market Share")),
                    number(row.get("Monthly Revenue($)")),
                    None,
                    imported_at,
                ),
            )
    return {
        "category_id": category_id,
        "category_name": meta["category_name"],
        "related_asins": int(product_count),
        "trend_rows": trend_rows,
        "brand_rows": int(len(brand_df.dropna(how="all"))) if not brand_df.empty else 0,
        "seller_rows": int(len(seller_df.dropna(how="all"))) if not seller_df.empty else 0,
        "companion_files": {key: category_report_rel_path(value) if value else "" for key, value in companions.items()},
        "monthly_sales": monthly_sales,
        "monthly_revenue": monthly_revenue,
    }


def rebuild_category_concentration_from_samples(conn: sqlite3.Connection, category_id: int, imported_at: str) -> dict[str, int]:
    rows = conn.execute("select * from category_related_asin where category_id=?", (category_id,)).fetchall()
    sales_total = sum(number(row["monthly_sales"]) or 0 for row in rows)
    revenue_total = sum(number(row["monthly_revenue"]) or 0 for row in rows)
    brand_map: dict[str, dict[str, float]] = {}
    seller_map: dict[str, dict[str, float]] = {}
    for row in rows:
        sales = number(row["monthly_sales"]) or 0
        revenue = number(row["monthly_revenue"]) or 0
        price = number(row["price"]) or 0
        brand = str(row["brand"] or "").strip()
        seller = str(row["seller"] or "").strip()
        if brand:
            item = brand_map.setdefault(brand, {"products": 0, "monthly_sales": 0, "monthly_revenue": 0, "price_total": 0})
            item["products"] += 1
            item["monthly_sales"] += sales
            item["monthly_revenue"] += revenue
            item["price_total"] += price
        if seller:
            item = seller_map.setdefault(seller, {"products": 0, "monthly_sales": 0, "monthly_revenue": 0})
            item["products"] += 1
            item["monthly_sales"] += sales
            item["monthly_revenue"] += revenue
    conn.execute("delete from category_brand_concentration where category_id=?", (category_id,))
    conn.execute("delete from category_seller_concentration where category_id=?", (category_id,))
    for idx, (brand, item) in enumerate(sorted(brand_map.items(), key=lambda x: x[1]["monthly_sales"], reverse=True), 1):
        conn.execute(
            """
            insert into category_brand_concentration(
                category_id,ranking,brand,products,new_products,monthly_sales,sales_proportion,
                monthly_revenue,revenue_proportion,avg_price,ratings,rating,reviews,imported_at
            ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                category_id,
                idx,
                brand,
                item["products"],
                None,
                item["monthly_sales"],
                (item["monthly_sales"] / sales_total) if sales_total else None,
                item["monthly_revenue"],
                (item["monthly_revenue"] / revenue_total) if revenue_total else None,
                (item["price_total"] / item["products"]) if item["products"] else None,
                None,
                None,
                None,
                imported_at,
            ),
        )
    for idx, (seller, item) in enumerate(sorted(seller_map.items(), key=lambda x: x[1]["monthly_sales"], reverse=True), 1):
        conn.execute(
            """
            insert into category_seller_concentration(
                category_id,ranking,seller_name,products,new_products,monthly_sales,sales_proportion,
                monthly_revenue,revenue_proportion,imported_at
            ) values(?,?,?,?,?,?,?,?,?,?)
            """,
            (
                category_id,
                idx,
                seller,
                item["products"],
                None,
                item["monthly_sales"],
                (item["monthly_sales"] / sales_total) if sales_total else None,
                item["monthly_revenue"],
                (item["monthly_revenue"] / revenue_total) if revenue_total else None,
                imported_at,
            ),
        )
    return {"brand_rows": len(brand_map), "seller_rows": len(seller_map)}


def update_category_samples_from_bsr_bundle(category_id: int, path: Path) -> dict[str, Any]:
    if not is_category_bsr_bundle_report(path):
        raise HTTPException(status_code=400, detail="This update file must be a SellerSprite BSR Top products workbook")
    imported_at = now()
    listing_df = read_report_sheet(path, "US").fillna("")
    listing_df = listing_df[listing_df.get("ASIN", pd.Series(dtype=object)).astype(str).str.strip() != ""].copy()
    with db() as conn:
        existing = conn.execute("select id from category_market_library where id=?", (category_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Category not found")
        excluded_asins = {
            str(row["asin"] or "").upper()
            for row in conn.execute("select asin from category_excluded_asin where category_id=?", (category_id,)).fetchall()
        }
        inserted = 0
        updated = 0
        skipped_excluded = 0
        skipped_blank = 0
        for _, row in listing_df.iterrows():
            asin = text_col(row, "ASIN").upper()
            if not asin:
                skipped_blank += 1
                continue
            if asin in excluded_asins:
                skipped_excluded += 1
                continue
            before = conn.execute(
                "select id from category_related_asin where category_id=? and upper(asin)=?",
                (category_id, asin),
            ).fetchone()
            conn.execute(
                """
                insert into category_related_asin(
                    category_id,asin,ranking,brand,product_title,image_url,monthly_sales,sales_proportion,
                    monthly_revenue,revenue_proportion,seller,fulfillment,price,launch_date,ratings,rating,reviews,
                    category_path,category_bsr,category_bsr_growth,sub_category,sub_category_bsr,bullet_points,
                    product_overview,source_url,parent_asin,relation_status,imported_at
                ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                on conflict(category_id, asin) do update set
                    ranking=coalesce(excluded.ranking, category_related_asin.ranking),
                    brand=coalesce(nullif(excluded.brand,''), category_related_asin.brand),
                    product_title=coalesce(nullif(excluded.product_title,''), category_related_asin.product_title),
                    image_url=coalesce(nullif(excluded.image_url,''), category_related_asin.image_url),
                    monthly_sales=coalesce(excluded.monthly_sales, category_related_asin.monthly_sales),
                    monthly_revenue=coalesce(excluded.monthly_revenue, category_related_asin.monthly_revenue),
                    seller=coalesce(nullif(excluded.seller,''), category_related_asin.seller),
                    fulfillment=coalesce(nullif(excluded.fulfillment,''), category_related_asin.fulfillment),
                    price=coalesce(excluded.price, category_related_asin.price),
                    launch_date=coalesce(nullif(excluded.launch_date,''), category_related_asin.launch_date),
                    ratings=coalesce(excluded.ratings, category_related_asin.ratings),
                    rating=coalesce(excluded.rating, category_related_asin.rating),
                    reviews=coalesce(excluded.reviews, category_related_asin.reviews),
                    category_path=coalesce(nullif(excluded.category_path,''), category_related_asin.category_path),
                    category_bsr=coalesce(excluded.category_bsr, category_related_asin.category_bsr),
                    category_bsr_growth=coalesce(excluded.category_bsr_growth, category_related_asin.category_bsr_growth),
                    sub_category=coalesce(nullif(excluded.sub_category,''), category_related_asin.sub_category),
                    sub_category_bsr=coalesce(excluded.sub_category_bsr, category_related_asin.sub_category_bsr),
                    bullet_points=coalesce(nullif(excluded.bullet_points,''), category_related_asin.bullet_points),
                    product_overview=coalesce(nullif(excluded.product_overview,''), category_related_asin.product_overview),
                    source_url=coalesce(nullif(excluded.source_url,''), category_related_asin.source_url),
                    parent_asin=coalesce(nullif(excluded.parent_asin,''), category_related_asin.parent_asin),
                    relation_status=category_related_asin.relation_status,
                    imported_at=excluded.imported_at
                """,
                (
                    category_id,
                    asin,
                    num_col(row, "#"),
                    text_col(row, "Brand"),
                    text_col(row, "Product Title"),
                    text_col(row, "Image URL"),
                    num_col(row, "Monthly Sales"),
                    None,
                    num_col(row, "Monthly revenue($)"),
                    None,
                    text_col(row, "BuyBox Seller", "Sellers"),
                    text_col(row, "Fulfillment"),
                    num_col(row, "Price($)"),
                    text_col(row, "Date Available"),
                    num_col(row, "Ratings"),
                    num_col(row, "Rating"),
                    num_col(row, "Ratings"),
                    text_col(row, "Category Path"),
                    num_col(row, "Category BSR"),
                    num_col(row, "Category BSR Growth"),
                    text_col(row, "Sub-Category"),
                    num_col(row, "Sub-Category BSR"),
                    text_col(row, "Bullet Points"),
                    text_col(row, "Product Overview"),
                    text_col(row, "URL"),
                    text_col(row, "ParentASIN"),
                    "watch",
                    imported_at,
                ),
            )
            if before:
                updated += 1
            else:
                inserted += 1
        concentration = rebuild_category_concentration_from_samples(conn, category_id, imported_at)
    recalculated = recalc_category_market_metrics(category_id)
    total = query("select count(1) as n from category_related_asin where category_id=?", (category_id,))[0]["n"]
    return {
        "category_id": category_id,
        "rows_in_file": len(listing_df),
        "inserted": inserted,
        "updated": updated,
        "skipped_excluded": skipped_excluded,
        "skipped_blank": skipped_blank,
        "total_samples": total,
        "recalculated": recalculated,
        **concentration,
    }


def normalize_asin_value(value: Any) -> str:
    text = str(value or "").strip().upper()
    match = ASIN_RE.search(text)
    if match:
        return match.group(0).upper()
    text = re.sub(r"[^A-Z0-9]", "", text)
    return text if re.fullmatch(r"B0[A-Z0-9]{8}", text) else ""


def source_range_from_rank(ranks: list[float]) -> str:
    valid = sorted(int(rank) for rank in ranks if rank)
    if not valid:
        return "Unknown"
    return f"Top{valid[0]}-{valid[-1]}"


def cautious_sample_status(value: str) -> str:
    text = str(value or "").strip().lower()
    if any(token in text for token in ["rejected", "excluded", "remove", "ignore", "剔除", "排除"]):
        return "excluded"
    if any(token in text for token in ["included", "confirmed"]):
        return "included"
    if "watch" in text or "观察" in text:
        return "watch"
    return "pending"


def market_listing_rows_from_file(path: Path) -> list[dict[str, Any]]:
    if not is_category_market_report(path):
        raise HTTPException(status_code=400, detail="This file must be a SellerSprite Market Analysis workbook")
    listing_df = read_report_sheet(path, "Listing Concentration").fillna("")
    rows: list[dict[str, Any]] = []
    for _, row in listing_df.iterrows():
        asin = normalize_asin_value(text_col(row, "ASIN"))
        if not asin:
            continue
        rows.append({
            "asin": asin,
            "market_rank": num_col(row, "Ranking", "#"),
            "brand": text_col(row, "Brand"),
            "product_title": text_col(row, "Product Title") or text_col(row, "Title"),
            "monthly_sales": num_col(row, "Monthly Sales"),
            "sales_proportion": num_col(row, "Sales Proportion"),
            "monthly_revenue": num_col(row, "Monthly Revenue($)", "Monthly revenue($)"),
            "revenue_proportion": num_col(row, "Revenue Proportion"),
            "seller": text_col(row, "Sellers"),
            "fulfillment": text_col(row, "Fulfillment"),
            "price": num_col(row, "Price($)"),
            "launch_date": text_col(row, "Launch Date"),
            "ratings": num_col(row, "Ratings"),
            "rating": num_col(row, "Rating"),
            "reviews": num_col(row, "reviews", "Reviews"),
            "category_path": text_col(row, "Category Path") or text_col(row, "Dominant Category"),
            "keyword_source": text_col(row, "Keyword") or text_col(row, "Source Keyword") or text_col(row, "Keyword Source"),
        })
    return rows


def market_overlay_preview(category_id: int, path: Path) -> dict[str, Any]:
    market_rows = market_listing_rows_from_file(path)
    market_asins: list[str] = []
    duplicates: set[str] = set()
    seen: set[str] = set()
    for row in market_rows:
        asin = row["asin"]
        if asin in seen:
            duplicates.add(asin)
        seen.add(asin)
        market_asins.append(asin)
    existing_rows = query("select asin from category_related_asin where category_id=?", (category_id,))
    existing = {str(row.get("asin") or "").upper() for row in existing_rows}
    excluded_rows = query("select asin from category_excluded_asin where category_id=?", (category_id,))
    excluded = {str(row.get("asin") or "").upper() for row in excluded_rows}
    market_set = set(market_asins)
    matched = sorted(existing & market_set)
    bsr_missing = sorted(existing - market_set)
    market_only = sorted(market_set - existing - excluded)
    skipped_excluded = sorted(market_set & excluded)
    return {
        "category_id": category_id,
        "market_sample_count": len(market_set),
        "bsr_sample_count": len(existing),
        "matched_count": len(matched),
        "bsr_missing_market_count": len(bsr_missing),
        "market_only_count": len(market_only),
        "skipped_excluded_count": len(skipped_excluded),
        "duplicate_count": len(duplicates),
        "match_rate": round((len(matched) / len(existing) * 100), 2) if existing else None,
        "matched_asins": matched[:100],
        "bsr_missing_market_asins": bsr_missing[:100],
        "market_only_asins": market_only[:100],
        "skipped_excluded_asins": skipped_excluded[:100],
        "duplicate_asins": sorted(duplicates)[:100],
    }


def import_market_overlay_for_category(category_id: int, path: Path) -> dict[str, Any]:
    imported_at = now()
    archived = CATEGORY_REPORT_DIR / path.name
    if path.resolve() != archived.resolve():
        if archived.exists():
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            archived = CATEGORY_REPORT_DIR / f"{archived.stem}_{stamp}{archived.suffix}"
        shutil.copy2(path, archived)
    source_ref = category_report_rel_path(archived)
    market_rows = market_listing_rows_from_file(archived)
    preview = market_overlay_preview(category_id, archived)
    with db() as conn:
        if not conn.execute("select id from category_market_library where id=?", (category_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Category not found")
        snapshot_id = conn.execute(
            """
            insert into category_update_snapshot(
                category_id,import_type,source_file,source_range,sample_time,row_count,
                matched_existing_count,updated_included_count,updated_excluded_count,unmatched_count,
                duplicate_count,error_count,summary_json,created_at
            ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                category_id,
                "market_analysis_overlay",
                source_ref,
                "Market Analysis",
                imported_at,
                len(market_rows),
                0,
                0,
                preview["skipped_excluded_count"],
                preview["market_only_count"],
                preview["duplicate_count"],
                0,
                "{}",
                imported_at,
            ),
        ).lastrowid
        existing = {
            str(row["asin"] or "").upper(): row
            for row in conn.execute("select * from category_related_asin where category_id=?", (category_id,)).fetchall()
        }
        excluded = {
            str(row["asin"] or "").upper()
            for row in conn.execute("select asin from category_excluded_asin where category_id=?", (category_id,)).fetchall()
        }
        market_seen: set[str] = set()
        matched_count = 0
        market_only_count = 0
        skipped_excluded_count = 0
        for row in market_rows:
            asin = row["asin"]
            if asin in market_seen:
                continue
            market_seen.add(asin)
            if asin in excluded:
                skipped_excluded_count += 1
                continue
            existing_row = existing.get(asin)
            if existing_row:
                matched_count += 1
                conn.execute(
                    """
                    update category_related_asin
                    set bsr_rank=coalesce(bsr_rank, ranking),
                        market_rank=?,
                        sample_source='BSR+Market',
                        sample_status='已匹配',
                        import_batch_id=?,
                        is_core_sample=1,
                        market_monthly_sales=?,
                        market_monthly_revenue=?,
                        market_price=?,
                        market_reviews=?,
                        market_rating=?,
                        market_brand=?,
                        market_seller=?,
                        market_launch_date=?,
                        market_category_path=?,
                        market_keyword_source=?,
                        market_source_file=?,
                        brand=coalesce(nullif(brand,''), ?),
                        product_title=coalesce(nullif(product_title,''), ?),
                        seller=coalesce(nullif(seller,''), ?),
                        price=coalesce(price, ?),
                        reviews=coalesce(reviews, ?),
                        rating=coalesce(rating, ?),
                        launch_date=coalesce(nullif(launch_date,''), ?),
                        category_path=coalesce(nullif(category_path,''), ?)
                    where id=?
                    """,
                    (
                        row["market_rank"],
                        snapshot_id,
                        row["monthly_sales"],
                        row["monthly_revenue"],
                        row["price"],
                        row["reviews"],
                        row["rating"],
                        row["brand"],
                        row["seller"],
                        row["launch_date"],
                        row["category_path"],
                        row["keyword_source"],
                        source_ref,
                        row["brand"],
                        row["product_title"],
                        row["seller"],
                        row["price"],
                        row["reviews"],
                        row["rating"],
                        row["launch_date"],
                        row["category_path"],
                        existing_row["id"],
                    ),
                )
            else:
                market_only_count += 1
                conn.execute(
                    """
                    insert into category_related_asin(
                        category_id,asin,ranking,brand,product_title,monthly_sales,monthly_revenue,
                        seller,price,launch_date,ratings,rating,reviews,category_path,
                        relation_status,imported_at,bsr_rank,market_rank,sample_source,sample_status,
                        import_batch_id,is_core_sample,market_monthly_sales,market_monthly_revenue,
                        market_price,market_reviews,market_rating,market_brand,market_seller,
                        market_launch_date,market_category_path,market_keyword_source,market_source_file
                    ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    on conflict(category_id,asin) do nothing
                    """,
                    (
                        category_id,
                        asin,
                        None,
                        row["brand"],
                        row["product_title"],
                        None,
                        None,
                        row["seller"],
                        None,
                        row["launch_date"],
                        row["ratings"],
                        row["rating"],
                        row["reviews"],
                        row["category_path"],
                        "market_only",
                        imported_at,
                        None,
                        row["market_rank"],
                        "Market",
                        "Market-only / 市场样本补充",
                        snapshot_id,
                        0,
                        row["monthly_sales"],
                        row["monthly_revenue"],
                        row["price"],
                        row["reviews"],
                        row["rating"],
                        row["brand"],
                        row["seller"],
                        row["launch_date"],
                        row["category_path"],
                        row["keyword_source"],
                        source_ref,
                    ),
                )
        for asin, existing_row in existing.items():
            if asin not in market_seen and asin not in excluded:
                conn.execute(
                    """
                    update category_related_asin
                    set bsr_rank=coalesce(bsr_rank, ranking),
                        sample_source=coalesce(nullif(sample_source,''), 'BSR'),
                        sample_status='Market缺失 / 待补数据',
                        is_core_sample=1,
                        import_batch_id=?
                    where id=?
                    """,
                    (snapshot_id, existing_row["id"]),
                )
        summary = {
            **preview,
            "snapshot_id": snapshot_id,
            "matched_count": matched_count,
            "market_only_count": market_only_count,
            "skipped_excluded_count": skipped_excluded_count,
        }
        conn.execute(
            """
            update category_update_snapshot
            set matched_existing_count=?, updated_included_count=?, updated_excluded_count=?,
                unmatched_count=?, summary_json=?
            where id=?
            """,
            (
                matched_count,
                matched_count,
                skipped_excluded_count,
                market_only_count,
                json.dumps(summary, ensure_ascii=False),
                snapshot_id,
            ),
        )
        conn.execute("update category_market_library set updated_at=? where id=?", (imported_at, category_id))
    return summary


def update_category_sales_metrics_only(category_id: int, path: Path) -> dict[str, Any]:
    imported_at = now()
    source_ref = category_report_rel_path(path)
    is_bsr_order_update = False
    if is_category_bsr_bundle_report(path):
        listing_df = read_report_sheet(path, "US").fillna("")
        ranks = [number(value) or 0 for value in listing_df.get("#", pd.Series(dtype=object)).tolist()]
        source_range = source_range_from_rank(ranks)
    elif is_product_sales_history_report(path):
        listing_df, source_range = load_product_sales_history_update_rows(path)
        listing_df = listing_df.fillna("")
    elif is_bullet_points_report(path):
        listing_df = read_report_sheet(path, "US").fillna("")
        source_range = "Product Info"
    else:
        raise HTTPException(status_code=400, detail="This update file must be SellerSprite Current Top products, US product sales history, or Bullet Points workbook")
    listing_df = listing_df[listing_df.get("ASIN", pd.Series(dtype=object)).astype(str).str.strip() != ""].copy()
    stats = {
        "row_count": int(len(listing_df)),
        "matched_existing_count": 0,
        "updated_included_count": 0,
        "updated_excluded_count": 0,
        "unmatched_count": 0,
        "duplicate_count": 0,
        "error_count": 0,
        "inserted_bsr_placeholder_count": 0,
    }
    matched_asins: list[str] = []
    excluded_asins_updated: list[str] = []
    unmatched_asins: list[str] = []
    error_rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    with db() as conn:
        if not conn.execute("select id from category_market_library where id=?", (category_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Category not found")
        snapshot_id = conn.execute(
            """
            insert into category_update_snapshot(
                category_id,import_type,source_file,source_range,sample_time,row_count,
                matched_existing_count,updated_included_count,updated_excluded_count,unmatched_count,
                duplicate_count,error_count,summary_json,created_at
            ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (category_id, "bsr_sample_overlay" if is_bsr_order_update else "sales_metrics_update", source_ref, source_range, imported_at, len(listing_df), 0, 0, 0, 0, 0, 0, "{}", imported_at),
        ).lastrowid
        excluded_set = {
            str(row["asin"] or "").upper()
            for row in conn.execute("select asin from category_excluded_asin where category_id=?", (category_id,)).fetchall()
        }
        for order, (idx, row) in enumerate(listing_df.iterrows(), start=1):
            asin = normalize_asin_value(text_col(row, "ASIN"))
            try:
                if not asin:
                    stats["error_count"] += 1
                    error_rows.append({"row": int(idx) + 2, "reason": "invalid_asin"})
                    continue
                if asin in seen:
                    stats["duplicate_count"] += 1
                    conn.execute(
                        """
                        insert into category_sales_update_log(
                            snapshot_id,category_id,asin,row_status,source_file,reason,raw_json,created_at
                        ) values(?,?,?,?,?,?,?,?)
                        """,
                        (snapshot_id, category_id, asin, "duplicate_in_file", source_ref, "Duplicate ASIN in sales file; ignored after first row.", json.dumps(row.to_dict(), ensure_ascii=False), imported_at),
                    )
                    continue
                seen.add(asin)
                source_rank = num_col(row, "#")
                if source_rank is None and is_bsr_order_update:
                    source_rank = float(order)
                metrics = {
                    "source_rank": source_rank,
                    "monthly_sales": num_col(row, "Monthly Sales"),
                    "monthly_revenue": num_col(row, "Monthly revenue($)"),
                    "price": num_col(row, "Price($)"),
                    "reviews": num_col(row, "Ratings"),
                    "rating": num_col(row, "Rating"),
                    "category_bsr": num_col(row, "Category BSR"),
                    "brand": text_col(row, "Brand"),
                    "product_title": text_col(row, "Product Title") or text_col(row, "Title"),
                    "image_url": text_col(row, "Image URL") or text_col(row, "Image"),
                    "category_path": text_col(row, "Category Path") or text_col(row, "Dominant Category"),
                    "sub_category": text_col(row, "Sub-Category"),
                    "sub_category_bsr": text_col(row, "Sub-Category BSR"),
                    "bullet_points": clean_report_text(text_col(row, "Bullet Points")),
                    "product_overview": clean_report_text(text_col(row, "Product Overview")),
                    "source_url": text_col(row, "URL"),
                    "parent_asin": text_col(row, "ParentASIN"),
                    "seller": text_col(row, "Sellers"),
                    "fulfillment": text_col(row, "Fulfillment"),
                    "launch_date": text_col(row, "Date Available"),
                }
                existing = conn.execute(
                    "select * from category_related_asin where category_id=? and upper(asin)=?",
                    (category_id, asin),
                ).fetchone()
                if existing:
                    status = cautious_sample_status(existing["relation_status"] or "")
                    if status == "excluded" or asin in excluded_set:
                        stats["updated_excluded_count"] += 1
                        excluded_asins_updated.append(asin)
                        conn.execute(
                            """
                            insert into category_sales_update_log(
                                snapshot_id,category_id,asin,row_status,source_file,reason,raw_json,created_at
                            ) values(?,?,?,?,?,?,?,?)
                            """,
                            (
                                snapshot_id,
                                category_id,
                                asin,
                                "skipped_excluded_asin",
                                source_ref,
                                "ASIN is excluded; skipped and not updated.",
                                json.dumps({"asin": asin}, ensure_ascii=False),
                                imported_at,
                            ),
                        )
                        continue
                    conn.execute(
                        """
                        update category_related_asin
                        set latest_source_rank=?, latest_monthly_sales=?, latest_monthly_revenue=?,
                            latest_price=?, latest_reviews=?, latest_rating=?, latest_category_bsr=?,
                            latest_sales_sample_time=?, latest_sales_source_file=?,
                            bsr_rank=case when ? then ? else bsr_rank end,
                            ranking=case when ? then coalesce(?, ranking) else ranking end,
                            sample_source=case
                                when ? then
                                    case
                                        when market_rank is not null or market_monthly_revenue is not null then 'BSR+Market'
                                        else 'BSR'
                                    end
                                else sample_source
                            end,
                            sample_status=case
                                when ? then
                                    case
                                        when market_rank is not null or market_monthly_revenue is not null then '已匹配'
                                        else 'Market缺失 / 待补数据'
                                    end
                                else sample_status
                            end,
                            is_core_sample=case when ? then 1 else is_core_sample end,
                            import_batch_id=case when ? then ? else import_batch_id end,
                            brand=coalesce(nullif(brand,''), ?),
                            product_title=coalesce(nullif(product_title,''), ?),
                            image_url=coalesce(nullif(image_url,''), ?),
                            category_path=coalesce(nullif(category_path,''), ?),
                            category_bsr=coalesce(category_bsr, ?),
                            sub_category=coalesce(nullif(sub_category,''), ?),
                            sub_category_bsr=coalesce(nullif(sub_category_bsr,''), ?),
                            bullet_points=coalesce(nullif(bullet_points,''), ?),
                            product_overview=coalesce(nullif(product_overview,''), ?),
                            source_url=coalesce(nullif(source_url,''), ?),
                            parent_asin=coalesce(nullif(parent_asin,''), ?),
                            seller=coalesce(nullif(seller,''), ?),
                            fulfillment=coalesce(nullif(fulfillment,''), ?),
                            launch_date=coalesce(nullif(launch_date,''), ?),
                            price=coalesce(price, ?),
                            reviews=coalesce(reviews, ?),
                            rating=coalesce(rating, ?)
                        where id=?
                        """,
                        (
                            metrics["source_rank"],
                            metrics["monthly_sales"],
                            metrics["monthly_revenue"],
                            metrics["price"],
                            metrics["reviews"],
                            metrics["rating"],
                            metrics["category_bsr"],
                            imported_at,
                            source_ref,
                            int(is_bsr_order_update),
                            metrics["source_rank"],
                            int(is_bsr_order_update),
                            metrics["source_rank"],
                            int(is_bsr_order_update),
                            int(is_bsr_order_update),
                            int(is_bsr_order_update),
                            int(is_bsr_order_update),
                            snapshot_id,
                            metrics["brand"],
                            metrics["product_title"],
                            metrics["image_url"],
                            metrics["category_path"],
                            metrics["category_bsr"],
                            metrics["sub_category"],
                            metrics["sub_category_bsr"],
                            metrics["bullet_points"],
                            metrics["product_overview"],
                            metrics["source_url"],
                            metrics["parent_asin"],
                            metrics["seller"],
                            metrics["fulfillment"],
                            metrics["launch_date"],
                            metrics["price"],
                            metrics["reviews"],
                            metrics["rating"],
                            existing["id"],
                        ),
                    )
                    stats["matched_existing_count"] += 1
                    stats["updated_included_count"] += 1
                    matched_asins.append(asin)
                    row_status = "updated_existing_sales_only"
                    conn.execute(
                        """
                        insert into category_sales_update_log(
                            snapshot_id,category_id,asin,row_status,source_rank,monthly_sales,monthly_revenue,
                            price,reviews,rating,category_bsr,source_file,reason,raw_json,created_at
                        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        (
                            snapshot_id,
                            category_id,
                            asin,
                            row_status,
                            metrics["source_rank"],
                            metrics["monthly_sales"],
                            metrics["monthly_revenue"],
                            metrics["price"],
                            metrics["reviews"],
                            metrics["rating"],
                            metrics["category_bsr"],
                            source_ref,
                            "Matched existing ASIN; filled blank product fields and updated latest sales fields. Manual status and CR4 fields were not changed.",
                            json.dumps(row.to_dict(), ensure_ascii=False, default=str),
                            imported_at,
                        ),
                    )
                    continue
                if asin in excluded_set:
                    stats["updated_excluded_count"] += 1
                    excluded_asins_updated.append(asin)
                    row_status = "skipped_excluded_asin"
                    reason = "ASIN is in excluded log; skipped and not updated."
                elif is_bsr_order_update:
                    conn.execute(
                        """
                        insert into category_related_asin(
                            category_id,asin,ranking,product_title,bullet_points,product_overview,
                            latest_source_rank,latest_monthly_sales,latest_monthly_revenue,latest_price,
                            latest_reviews,latest_rating,latest_category_bsr,latest_sales_sample_time,
                            latest_sales_source_file,brand,image_url,category_path,category_bsr,
                            sub_category,sub_category_bsr,source_url,parent_asin,seller,fulfillment,
                            launch_date,price,reviews,rating,imported_at,bsr_rank,sample_source,
                            sample_status,import_batch_id,is_core_sample
                        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        on conflict(category_id, asin) do nothing
                        """,
                        (
                            category_id,
                            asin,
                            metrics["source_rank"],
                            metrics["product_title"],
                            metrics["bullet_points"],
                            metrics["product_overview"],
                            metrics["source_rank"],
                            metrics["monthly_sales"],
                            metrics["monthly_revenue"],
                            metrics["price"],
                            metrics["reviews"],
                            metrics["rating"],
                            metrics["category_bsr"],
                            imported_at,
                            source_ref,
                            metrics["brand"],
                            metrics["image_url"],
                            metrics["category_path"],
                            metrics["category_bsr"],
                            metrics["sub_category"],
                            metrics["sub_category_bsr"],
                            metrics["source_url"],
                            metrics["parent_asin"],
                            metrics["seller"],
                            metrics["fulfillment"],
                            metrics["launch_date"],
                            metrics["price"],
                            metrics["reviews"],
                            metrics["rating"],
                            imported_at,
                            metrics["source_rank"],
                            "BSR",
                            "Market缺失 / 待补数据",
                            snapshot_id,
                            1,
                        ),
                    )
                    stats["inserted_bsr_placeholder_count"] += 1
                    unmatched_asins.append(asin)
                    row_status = "inserted_bsr_placeholder"
                    reason = "BSR/Bullet file contains ASIN that is missing from Market samples; inserted as BSR core placeholder and marked Market missing."
                else:
                    stats["unmatched_count"] += 1
                    unmatched_asins.append(asin)
                    row_status = "unmatched_sales_row"
                    reason = "Sales file contains ASIN that is not in current category sample; skipped."
                conn.execute(
                    """
                    insert into category_sales_update_log(
                        snapshot_id,category_id,asin,row_status,source_rank,monthly_sales,monthly_revenue,
                        price,reviews,rating,category_bsr,source_file,reason,raw_json,created_at
                    ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        snapshot_id,
                        category_id,
                        asin,
                        row_status,
                        None if row_status == "skipped_excluded_asin" else metrics["source_rank"],
                        None if row_status == "skipped_excluded_asin" else metrics["monthly_sales"],
                        None if row_status == "skipped_excluded_asin" else metrics["monthly_revenue"],
                        None if row_status == "skipped_excluded_asin" else metrics["price"],
                        None if row_status == "skipped_excluded_asin" else metrics["reviews"],
                        None if row_status == "skipped_excluded_asin" else metrics["rating"],
                        None if row_status == "skipped_excluded_asin" else metrics["category_bsr"],
                        source_ref,
                        reason,
                        json.dumps({"asin": asin}, ensure_ascii=False) if row_status == "skipped_excluded_asin" else json.dumps(row.to_dict(), ensure_ascii=False, default=str),
                        imported_at,
                    ),
                )
            except Exception as exc:
                stats["error_count"] += 1
                error_rows.append({"asin": asin, "row": int(idx) + 2, "reason": str(exc)})
        summary = {
            **stats,
            "snapshot_id": snapshot_id,
            "source_range": source_range,
            "matched_asins": matched_asins[:100],
            "excluded_asins_updated": excluded_asins_updated[:100],
            "unmatched_asins": unmatched_asins[:100],
            "error_rows": error_rows[:100],
            "protection_note": "Category pool uses Market Analysis as the sample source. BSR/Bullet files only fill existing product information/latest fields and do not create category samples.",
        }
        conn.execute(
            """
            update category_update_snapshot
            set matched_existing_count=?, updated_included_count=?, updated_excluded_count=?,
                unmatched_count=?, duplicate_count=?, error_count=?, summary_json=?
            where id=?
            """,
            (
                stats["matched_existing_count"],
                stats["updated_included_count"],
                stats["updated_excluded_count"],
                stats["unmatched_count"],
                stats["duplicate_count"],
                stats["error_count"],
                json.dumps(summary, ensure_ascii=False),
                snapshot_id,
            ),
        )
    return summary


CATEGORY_KEYWORD_STOPWORDS = {
    "for", "with", "and", "the", "kit", "set", "new", "replacement", "compatible",
    "auto", "car", "truck", "vehicle", "engine", "part", "parts", "system", "black",
    "universal", "stainless", "steel", "aluminum", "pair", "pack", "inch",
}


def title_phrase_candidates(text: str, limit: int = 10) -> list[str]:
    tokens = [
        token
        for token in re.findall(r"[a-z0-9]+", str(text or "").lower())
        if len(token) >= 3 and token not in CATEGORY_KEYWORD_STOPWORDS and not re.search(r"\d", token)
    ]
    counts: dict[str, int] = {}
    for size in (2, 3):
        for idx in range(0, max(0, len(tokens) - size + 1)):
            phrase_tokens = tokens[idx:idx + size]
            if not phrase_tokens or all(token.isdigit() for token in phrase_tokens):
                continue
            phrase = " ".join(phrase_tokens)
            if len(phrase) >= 5:
                counts[phrase] = counts.get(phrase, 0) + 1
    return [
        phrase
        for phrase, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        if count >= 2
    ][:limit]


def keyword_term_variants(term: str) -> list[str]:
    clean = re.sub(r"\s+", " ", str(term or "").strip().lower())
    if len(clean) < 5:
        return []
    variants = [clean]
    last = clean.rsplit(" ", 1)[-1]
    if not re.search(r"\d", clean) and last.endswith("s") and not last.endswith("ss") and len(last) > 4:
        variants.append(clean[:-1])
    return variants


def unique_keyword_terms(terms: list[str], limit: int = 18) -> list[str]:
    unique: list[str] = []
    seen: set[str] = set()
    for term in terms:
        for variant in keyword_term_variants(term):
            if variant and variant not in seen:
                unique.append(variant)
                seen.add(variant)
            if len(unique) >= limit:
                return unique
    return unique


def listing_title_text(listing_df: pd.DataFrame, limit: int = 50) -> str:
    if listing_df.empty or "Product Title" not in listing_df.columns:
        return ""
    return " ".join(str(x or "") for x in listing_df["Product Title"].dropna().head(limit).tolist())


def extract_category_english_name(demand_df: pd.DataFrame, listing_df: pd.DataFrame) -> str:
    if not demand_df.empty:
        for col in demand_df.columns:
            label = str(col or "").strip()
            if label and label.lower() != "month":
                return re.sub(r"\s+", " ", label).strip()
    if not listing_df.empty and "Product Title" in listing_df.columns:
        title = str(listing_df["Product Title"].dropna().head(1).tolist()[0] or "")
        phrase_patterns = [
            r"\bair oil separator\b",
            r"\boil catch can\b",
            r"\bfuel water separator\b",
            r"\bfuel filter water separator\b",
            r"\bwater separator\b",
        ]
        for pattern in phrase_patterns:
            match = re.search(pattern, title, re.I)
            if match:
                return match.group(0)
    return ""


def extract_category_keywords(demand_df: pd.DataFrame, listing_df: pd.DataFrame, category_name_en: str) -> str:
    terms: list[str] = []
    if category_name_en:
        terms.append(category_name_en)
    if not demand_df.empty:
        for col in demand_df.columns:
            label = re.sub(r"\s+", " ", str(col or "").strip())
            if label and label.lower() != "month":
                terms.append(label)
    title_text = listing_title_text(listing_df, 50)
    phrase_patterns = [
        r"\bair oil separator\b",
        r"\boil separator\b",
        r"\boil catch can\b",
        r"\bfuel water separator\b",
        r"\bfuel filter water separator\b",
        r"\bwater separator\b",
        r"\bfuel filter\b",
    ]
    for pattern in phrase_patterns:
        if re.search(pattern, title_text, re.I):
            terms.append(re.search(pattern, title_text, re.I).group(0))
    terms.extend(title_phrase_candidates(title_text, 8))
    return " | ".join(unique_keyword_terms(terms))


SAMPLE_STOPWORDS = {
    "for", "with", "and", "the", "kit", "set", "new", "replacement", "compatible",
    "auto", "car", "truck", "vehicle", "engine", "part", "parts", "system", "black",
}

OFF_CATEGORY_PATTERNS = [
    (r"\bdiesel treatment\b", "柴油添加剂/油品"),
    (r"\bfuel additive\b", "燃油添加剂"),
    (r"\bdiesel fuel additive\b", "柴油添加剂"),
    (r"\boil additive\b", "机油添加剂"),
    (r"\bengine oil\b", "发动机油"),
    (r"\bmotor oil\b", "机油"),
    (r"\btransmission fluid\b", "变速箱油"),
    (r"\bbrake fluid\b", "刹车油"),
    (r"\bcoolant\b|\bantifreeze\b", "冷却液"),
    (r"\bcetane\b", "柴油十六烷值添加剂"),
    (r"\blubricity\b", "润滑添加剂"),
    (r"\binjector cleaner\b", "喷油嘴清洁剂"),
    (r"\bdpf\b", "DPF清洁/养护"),
    (r"\boil filter\b", "机油滤清器"),
    (r"\bfuel filter\b", "燃油滤清器"),
    (r"\bair filter\b", "空气滤清器"),
    (r"\bcabin air filter\b", "空调滤清器"),
]


def sample_tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", text.lower())
        if len(token) >= 3 and token not in SAMPLE_STOPWORDS
    }


def category_terms(category: dict[str, Any]) -> list[str]:
    raw_terms = [
        str(category.get("category_name") or ""),
        str(category.get("category_name_en") or ""),
        *str(category.get("category_keywords") or "").split("|"),
    ]
    terms = []
    seen = set()
    for term in raw_terms:
        clean = re.sub(r"\s+", " ", term).strip().lower()
        if len(clean) >= 3 and clean not in seen:
            terms.append(clean)
            seen.add(clean)
    return terms


def category_match_keywords(category: dict[str, Any], related_asins: list[dict[str, Any]] | None = None) -> list[str]:
    raw_terms = [
        str(category.get("category_name_en") or ""),
        *str(category.get("category_keywords") or "").split("|"),
    ]
    category_name = str(category.get("category_name") or "")
    if re.search(r"[a-zA-Z]", category_name):
        raw_terms.append(category_name)
    return unique_keyword_terms(raw_terms, 24)


def category_sample_quality(category: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    title = str(row.get("product_title") or "").lower()
    brand = str(row.get("brand") or "").lower()
    haystack = f"{title} {brand}"
    terms = category_terms(category)
    phrase_hits = [term for term in terms if len(term) >= 5 and term in haystack]
    term_tokens = set()
    for term in terms:
        term_tokens.update(sample_tokens(term))
    token_hits = sorted(token for token in term_tokens if re.search(rf"\b{re.escape(token)}\b", haystack))

    risk = 0
    reasons = []
    if not title.strip():
        risk += 55
        reasons.append("标题缺失，无法判断")
    elif phrase_hits:
        reasons.append(f"命中品类短语：{', '.join(phrase_hits[:2])}")
    elif len(token_hits) >= 2:
        risk += 20
        reasons.append(f"命中核心词：{', '.join(token_hits[:4])}")
    elif len(token_hits) == 1:
        risk += 45
        reasons.append(f"仅命中弱核心词：{token_hits[0]}")
    else:
        risk += 65
        reasons.append("标题未命中品类核心词")

    category_text = " ".join(terms)
    off_hits = []
    for pattern, label in OFF_CATEGORY_PATTERNS:
        if re.search(pattern, haystack, re.I):
            if "filter" in pattern and any(word in category_text for word in ["filter", "separator"]):
                continue
            off_hits.append(label)
    if off_hits:
        risk += 25 if phrase_hits else 35
        reasons.append(f"出现偏离品类词：{', '.join(off_hits[:3])}")

    risk = min(100, risk)
    if risk >= 70:
        status = "疑似错类"
    elif risk >= 45:
        status = "需人工复核"
    else:
        status = "看起来相关"
    return {
        "sample_quality_status": status,
        "sample_quality_score": risk,
        "sample_quality_reason": "；".join(reasons),
    }


def annotate_related_asin_quality(category: dict[str, Any], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    annotated = []
    for row in rows:
        item = dict(row)
        item.update(category_sample_quality(category, item))
        annotated.append(item)
    return annotated


def top5_sample_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    valid: list[dict[str, Any]] = []
    rest: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        relation_status = str(item.get("relation_status") or "").lower()
        manually_excluded = any(word in relation_status for word in ["remove", "ignore", "exclude", "??", "??", "??"])
        quality_score = number(item.get("sample_quality_score")) or 0
        core_ok = bool(str(item.get("asin") or "").strip())
        has_market_signal = (
            number(item.get("market_rank")) is not None
            or number(item.get("market_monthly_sales")) is not None
            or number(item.get("market_monthly_revenue")) is not None
        )
        if core_ok and not manually_excluded and has_market_signal and quality_score < 70:
            valid.append(item)
        else:
            rest.append(item)

    valid = sorted(valid, key=lambda r: (number(r.get("market_rank")) or number(r.get("ranking")) or 999999, -category_sample_sales(r)))
    top5_asins = {str(row.get("asin") or "").upper() for row in valid[:5]}
    ordered = []
    for row in valid[:5]:
        item = dict(row)
        item["sample_bucket"] = "Top5\u5019\u9009"
        item["sample_bucket_order"] = 0
        ordered.append(item)
    for row in [*valid[5:], *rest]:
        item = dict(row)
        item["sample_bucket"] = "\u6c89\u5e95\u53c2\u8003"
        item["sample_bucket_order"] = 1
        item["top5_candidate_duplicate"] = str(item.get("asin") or "").upper() in top5_asins
        ordered.append(item)
    return ordered


def market_top_sample_rows(rows: list[dict[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    valid: list[dict[str, Any]] = []
    for row in rows:
        relation_status = str(row.get("relation_status") or "").lower()
        manually_excluded = any(word in relation_status for word in ["remove", "ignore", "exclude", "忽略", "错类", "剔除"])
        quality_score = number(row.get("sample_quality_score")) or 0
        has_market_signal = (
            number(row.get("market_rank")) is not None
            or number(row.get("market_monthly_sales")) is not None
            or number(row.get("market_monthly_revenue")) is not None
        )
        if str(row.get("asin") or "").strip() and not manually_excluded and has_market_signal and quality_score < 70:
            valid.append(dict(row))
    return sorted(valid, key=lambda r: (number(r.get("market_rank")) or number(r.get("ranking")) or 999999, -category_sample_sales(r)))[:limit]


def market_top5_fill_metrics(rows: list[dict[str, Any]], product_asins: set[str] | None = None) -> dict[str, Any]:
    top_rows = market_top_sample_rows(rows, 5)
    top_asins = [str(row.get("asin") or "").upper().strip() for row in top_rows if str(row.get("asin") or "").strip()]
    if product_asins is None:
        product_asins = {str(item.get("asin") or "").upper().strip() for item in build_product_library() if str(item.get("asin") or "").strip()}
    filled = [asin for asin in top_asins if asin in product_asins]
    return {
        "top5_market_asins": top_asins,
        "top5_fill_count": len(filled),
        "top5_missing_count": max(0, 5 - len(filled)),
        "top5_filled_asins": filled,
        "top5_notice": "Top5已补齐" if len(filled) >= 5 else f"还差 {max(0, 5 - len(filled))} 个ASIN",
    }


def col_value(row: pd.Series, *names: str) -> Any:
    wanted = {n.strip().lower() for n in names}
    for col in row.index:
        if str(col).strip().lower() in wanted:
            return row[col]
    return None


def num_col(row: pd.Series, *names: str) -> float | None:
    return number(col_value(row, *names))


def text_col(row: pd.Series, *names: str) -> str:
    value = col_value(row, *names)
    if value is None or pd.isna(value):
        return ""
    return str(value).strip()


def category_opportunity_note(
    growth_rate: float | None,
    brand_top3: float | None,
    seller_top3: float | None,
    main_price_band: str,
    high_price_revenue_share: float | None,
) -> str:
    parts = []
    if growth_rate is not None:
        parts.append(f"近12个月销量增长 {growth_rate:.1f}%")
    if brand_top3 is not None:
        parts.append(f"Top3品牌销量占比 {brand_top3 * 100:.1f}%")
    if seller_top3 is not None:
        parts.append(f"Top3卖家销量占比 {seller_top3 * 100:.1f}%")
    if main_price_band:
        parts.append(f"主流价格带 {main_price_band}")
    if high_price_revenue_share is not None:
        parts.append(f"$80+价格带销售额占比 {high_price_revenue_share * 100:.1f}%")
    if not parts:
        return ""
    return "；".join(parts)


def score_category_market(
    monthly_sales: float | None,
    monthly_revenue: float | None,
    growth_rate: float | None,
    brand_top3: float | None,
    seller_top3: float | None,
    high_price_revenue_share: float | None,
) -> float:
    demand = min((monthly_sales or 0) / 10000 * 35, 35)
    revenue = min((monthly_revenue or 0) / 400000 * 25, 25)
    growth = max(min(((growth_rate or 0) + 20) / 60 * 15, 15), 0)
    concentration = 15
    if brand_top3 is not None:
        concentration -= max(0, brand_top3 - 0.5) * 20
    if seller_top3 is not None:
        concentration -= max(0, seller_top3 - 0.5) * 15
    premium = min((high_price_revenue_share or 0) * 10, 10)
    return round(max(0, min(100, demand + revenue + growth + concentration + premium)), 1)


def decision_band(value: float | None, bands: list[tuple[float, str]], default: str) -> str:
    if value is None:
        return default
    for threshold, label in bands:
        if value >= threshold:
            return label
    return default


def top_share(rows: list[dict[str, Any]], field: str, n: int = 3) -> float | None:
    values = [number(row.get(field)) or 0 for row in rows[:n]]
    return sum(values) if values else None


def main_price_band_from_rows(price_bands: list[dict[str, Any]]) -> str:
    if not price_bands:
        return ""
    best = max(price_bands, key=lambda row: number(row.get("sales")) or 0)
    return str(best.get("price_band") or "")


def high_price_revenue_share_from_rows(price_bands: list[dict[str, Any]]) -> float:
    total = 0.0
    for row in price_bands:
        label = str(row.get("price_band") or "").lower()
        if any(token in label for token in ["80-150", "above150", "above 150"]):
            total += number(row.get("revenue_proportion")) or 0
    return total


def dynamic_trend_growth_rate(trend: list[dict[str, Any]]) -> float | None:
    points = [number(row.get("monthly_sales")) for row in trend]
    points = [value for value in points if value is not None and value > 0]
    if len(points) < 2 or points[0] <= 0:
        return None
    return (points[-1] - points[0]) / points[0] * 100


def entry_difficulty_score(category: dict[str, Any], brands: list[dict[str, Any]], sellers: list[dict[str, Any]], related_asins: list[dict[str, Any]]) -> dict[str, Any]:
    competition = category_competition_metrics(related_asins)
    brand_top3 = competition.get("brand_cr3_sales_ratio") or 0
    seller_top3 = competition.get("seller_cr3_sales_ratio") or 0
    listing_top5 = competition.get("top5_asin_sales_ratio") or 0
    avg_price = number(category.get("avg_price")) or 0
    brand_count = number(category.get("brand_count")) or 0
    seller_count = number(category.get("seller_count")) or 0

    supply = 2.0
    if avg_price >= 80:
        supply += 0.8
    if avg_price >= 150:
        supply += 0.6
    if seller_count <= 12 and seller_count:
        supply += 0.7
    if brand_count <= 12 and brand_count:
        supply += 0.5

    brand = 1.5 + brand_top3 * 4.0
    content = 2.0
    if avg_price >= 50:
        content += 0.4
    if listing_top5 >= 0.55:
        content += 0.7
    if brand_top3 >= 0.55:
        content += 0.4

    traffic = 1.5 + max(seller_top3, listing_top5) * 4.0

    dimensions = {
        "supply_chain_barrier": round(min(5, supply), 1),
        "brand_barrier": round(min(5, brand), 1),
        "content_operation_barrier": round(min(5, content), 1),
        "traffic_barrier": round(min(5, traffic), 1),
    }
    overall = round(sum(dimensions.values()) / len(dimensions), 1)
    if overall >= 4:
        level = "高"
    elif overall >= 3:
        level = "中"
    else:
        level = "低"
    return {
        "overall": overall,
        "level": level,
        **dimensions,
        "formula_version": COMPETITION_METRIC_VERSION,
        "formula_inputs": {
            "avg_price": avg_price,
            "brand_count": brand_count,
            "seller_count": seller_count,
            "brand_cr3_sales": competition.get("brand_cr3_sales"),
            "seller_cr3_sales": competition.get("seller_cr3_sales"),
            "brand_listing_cr3": competition.get("brand_listing_cr3"),
            "seller_listing_cr3": competition.get("seller_listing_cr3"),
            "brand_identity_coverage": competition.get("brand_identity_coverage"),
            "seller_identity_coverage": competition.get("seller_identity_coverage"),
            "top5_asin_sales": competition.get("top5_asin_sales"),
            "effective_sample_count": competition.get("effective_sample_count"),
        },
        "calculation_note": "统一使用有效保留样本：品牌/卖家CR3和Top5 ASIN均按月销量计算。",
    }


def build_decision_layer(
    category: dict[str, Any],
    trend: list[dict[str, Any]],
    related_asins: list[dict[str, Any]],
    product_matches: list[dict[str, Any]],
    brands: list[dict[str, Any]],
    sellers: list[dict[str, Any]],
    price_bands: list[dict[str, Any]],
) -> dict[str, Any]:
    monthly_sales = number(category.get("display_monthly_sales")) or number(category.get("monthly_sales")) or 0
    monthly_revenue = number(category.get("display_monthly_revenue")) or number(category.get("monthly_revenue")) or 0
    trend_growth = dynamic_trend_growth_rate(trend)
    growth_rate = trend_growth if trend_growth is not None else number(category.get("growth_rate"))
    competition = category_competition_metrics(related_asins)
    concentration = number(competition.get("legacy_market_concentration")) or 0
    listing_concentration = max(
        number(competition.get("brand_listing_cr3")) or 0,
        number(competition.get("seller_listing_cr3")) or 0,
    )
    main_price_band = main_price_band_from_rows(price_bands)
    high_price_share = high_price_revenue_share_from_rows(price_bands)
    opportunity = score_category_market(
        monthly_sales,
        monthly_revenue,
        growth_rate,
        competition.get("brand_cr3_sales_ratio"),
        competition.get("seller_cr3_sales_ratio"),
        high_price_share,
    )
    difficulty = entry_difficulty_score(category, brands, sellers, related_asins)

    market_size = decision_band(monthly_revenue, [(800000, "大"), (250000, "中")], "小")
    growth_label = "未知"
    if growth_rate is not None:
        growth_label = "增长" if growth_rate >= 12 else "稳定" if growth_rate >= -5 else "下滑"
    competition_composite = max(concentration, listing_concentration)
    competition_label = "高" if competition_composite >= 65 else "中" if competition_composite >= 40 else "低"

    if difficulty["overall"] >= 4 and opportunity < 85:
        next_action = "放弃"
    elif opportunity >= 78 and difficulty["overall"] <= 3.2:
        next_action = "进入评审"
    elif opportunity >= 60 and difficulty["overall"] <= 3.8:
        next_action = "值得深挖"
    elif opportunity < 45 or (growth_rate is not None and growth_rate < -10):
        next_action = "放弃"
    else:
        next_action = "观察中"

    conclusion_parts = [
        f"市场规模：{market_size}（月销量约 {monthly_sales:,.0f}，月销售额约 ${monthly_revenue:,.0f}）",
        f"增长趋势：{growth_label}" + (f"（近12个月销量变化 {growth_rate:.1f}%）" if growth_rate is not None else ""),
        f"竞争程度：{competition_label}（品牌/卖家销量CR3较高值 {concentration:.1f}%；Listing CR3较高值 {listing_concentration:.1f}%）",
        f"主流价格带：{main_price_band or '未知'}",
    ]

    why_win: list[str] = []
    risks: list[str] = []
    if growth_rate is not None and growth_rate >= 12:
        why_win.append("需求趋势向上，适合继续寻找结构、套装或车型适配差异化。")
    elif growth_rate is not None and growth_rate >= -5:
        why_win.append("需求总体稳定，需要依靠车型覆盖、产品定义或套装方案创造增量。")
    if competition_composite < 55:
        why_win.append("头部集中度不算极端，仍有机会通过产品定义和内容运营切入。")
    else:
        risks.append("头部集中度偏高，需要验证是否被强品牌或强卖家压制。")
    if high_price_share >= 0.12:
        why_win.append("高价格带已有销售额占比，说明用户愿意为更完整方案或更高规格付费。")
    if product_matches:
        why_win.append(f"产品库已有 {len(product_matches)} 个相关 ASIN，可从现有样本继续拆解卖点、差评和供应链。")
    if difficulty["overall"] >= 4:
        risks.append("进入难度高，即使市场规模可观，也不应直接进入 Top 项目池。")
    if not why_win:
        why_win.append("暂未形成明确胜因，需要补充供应链、差评痛点、车型适配和竞品内容分析。")

    return {
        "market_conclusion": {
            "market_size": market_size,
            "growth_trend": growth_label,
            "competition_degree": competition_label,
            "main_price_band": main_price_band,
            "brand_cr3_sales": competition.get("brand_cr3_sales"),
            "seller_cr3_sales": competition.get("seller_cr3_sales"),
            "brand_listing_cr3": competition.get("brand_listing_cr3"),
            "seller_listing_cr3": competition.get("seller_listing_cr3"),
            "brand_identity_coverage": competition.get("brand_identity_coverage"),
            "seller_identity_coverage": competition.get("seller_identity_coverage"),
            "summary": "；".join(conclusion_parts),
        },
        "next_action": next_action,
        "dynamic": True,
        "dynamic_opportunity_score": opportunity,
        "decision_inputs": {
            "monthly_sales": monthly_sales,
            "monthly_revenue": monthly_revenue,
            "growth_rate": growth_rate,
            "growth_source": "trend_records" if trend_growth is not None else "category_fallback",
            "competition_composite": competition_composite,
            "high_price_revenue_share": high_price_share,
            "product_library_overlap_count": len(product_matches),
            "effective_sample_count": competition.get("effective_sample_count"),
            "metric_version": COMPETITION_METRIC_VERSION,
        },
        "entry_difficulty": difficulty,
        "why_we_can_win": why_win,
        "key_risks": risks,
        "decision_note": f"动态判断：{next_action}；即时机会分 {opportunity:.1f}，进入难度 {difficulty['overall']}/5（{difficulty['level']}）。",
    }


def category_decision_input_hash(
    category: dict[str, Any],
    trend: list[dict[str, Any]],
    related_asins: list[dict[str, Any]],
    product_matches: list[dict[str, Any]],
) -> str:
    payload = {
        "version": "dynamic_decision_v2",
        "category": {
            key: category.get(key)
            for key in ["id", "display_monthly_sales", "display_monthly_revenue", "monthly_sales", "monthly_revenue", "growth_rate", "updated_at"]
        },
        "trend": [
            {key: row.get(key) for key in ["period", "monthly_sales", "monthly_revenue", "avg_price"]}
            for row in trend
        ],
        "samples": [
            {
                key: row.get(key)
                for key in [
                    "asin", "relation_status", "sample_status", "sample_quality_status", "sample_quality_score",
                    "monthly_sales", "market_monthly_sales", "latest_monthly_sales", "monthly_revenue",
                    "market_monthly_revenue", "latest_monthly_revenue", "price", "market_price", "latest_price",
                    "brand", "seller",
                ]
            }
            for row in related_asins
        ],
        "product_matches": sorted(str(row.get("asin") or "").upper() for row in product_matches),
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def cached_decision_layer(
    category: dict[str, Any],
    trend: list[dict[str, Any]],
    related_asins: list[dict[str, Any]],
    product_matches: list[dict[str, Any]],
    brands: list[dict[str, Any]],
    sellers: list[dict[str, Any]],
    price_bands: list[dict[str, Any]],
    force: bool = False,
) -> dict[str, Any]:
    category_id = int(category.get("id") or 0)
    input_hash = category_decision_input_hash(category, trend, related_asins, product_matches)
    if category_id and not force:
        cached = query("select * from category_decision_cache where category_id=?", (category_id,))
        if cached and cached[0].get("input_hash") == input_hash:
            try:
                decision = json.loads(cached[0].get("decision_json") or "{}")
                decision["cache"] = {"status": "hit", "updated_at": cached[0].get("updated_at"), "input_hash": input_hash[:12]}
                return decision
            except (TypeError, ValueError, json.JSONDecodeError):
                pass
    decision = build_decision_layer(category, trend, related_asins, product_matches, brands, sellers, price_bands)
    cache_time = now()
    if category_id:
        with db() as conn:
            conn.execute(
                """
                insert into category_decision_cache(category_id,input_hash,decision_json,updated_at)
                values(?,?,?,?)
                on conflict(category_id) do update set
                    input_hash=excluded.input_hash,
                    decision_json=excluded.decision_json,
                    updated_at=excluded.updated_at
                """,
                (category_id, input_hash, json.dumps(decision, ensure_ascii=False, default=str), cache_time),
            )
    decision["cache"] = {"status": "refreshed", "updated_at": cache_time, "input_hash": input_hash[:12]}
    return decision


def refresh_category_decision_cache(category_id: int) -> dict[str, Any]:
    rows = query("select * from category_market_library where id=?", (category_id,))
    if not rows:
        return {}
    category = attach_latest_sales_update_display(dict(rows[0]))
    related = query("select * from category_related_asin where category_id=?", (category_id,))
    product_library = build_product_library()
    related = enrich_related_asins_from_product_library(related, product_library, persist_missing=False)
    related = normalize_related_asin_proportions(related)
    related = annotate_related_asin_quality(category, related)
    category.update(retained_sample_market_metrics(related, category))
    category.update(category_competition_metrics(related))
    trend = query("select * from category_trend where category_id=? order by period", (category_id,))
    product_matches = product_category_matches(category, related, product_library)
    brands = sample_group_concentration_rows(related, "brand")
    sellers = sample_group_concentration_rows(related, "seller")
    price_bands = category_price_bands_from_related(related)
    return cached_decision_layer(category, trend, related, product_matches, brands, sellers, price_bands, force=True)


def normalize_related_asin_proportions(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sales_total = sum(category_sample_sales(row) for row in rows)
    revenue_total = sum(category_sample_revenue(row) for row in rows)
    normalized = []
    for row in rows:
        item = dict(row)
        item["display_monthly_sales"] = category_sample_sales(item)
        item["display_monthly_revenue"] = category_sample_revenue(item)
        item["display_price"] = number(item.get("market_price")) or number(item.get("price")) or number(item.get("latest_price"))
        if sales_total:
            item["sales_proportion"] = category_sample_sales(item) / sales_total
        if revenue_total:
            item["revenue_proportion"] = category_sample_revenue(item) / revenue_total
        normalized.append(item)
    return normalized


def top_group_share(rows: list[dict[str, Any]], group_key: str, value_key: str = "monthly_sales", n: int = 3) -> float | None:
    total = sum(number(row.get(value_key)) or 0 for row in rows)
    if not total:
        return None
    grouped: dict[str, float] = {}
    for row in rows:
        key = str(row.get(group_key) or "").strip() or "Unknown"
        grouped[key] = grouped.get(key, 0) + (number(row.get(value_key)) or 0)
    return sum(sorted(grouped.values(), reverse=True)[:n]) / total


def is_effective_category_sample(row: dict[str, Any]) -> bool:
    relation_status = str(row.get("relation_status") or "").lower()
    manually_excluded = any(
        word in relation_status
        for word in ["忽略", "错类", "剔除", "remove", "ignore"]
    )
    quality_score = number(row.get("sample_quality_score")) or 0
    revenue = category_sample_revenue(row)
    return bool(str(row.get("asin") or "").strip()) and not manually_excluded and quality_score < 70 and revenue > 0


def category_sample_revenue(row: dict[str, Any]) -> float:
    return number(row.get("market_monthly_revenue")) or number(row.get("monthly_revenue")) or number(row.get("latest_monthly_revenue")) or 0


def category_sample_sales(row: dict[str, Any]) -> float:
    return number(row.get("market_monthly_sales")) or number(row.get("monthly_sales")) or number(row.get("latest_monthly_sales")) or 0


COMPETITION_METRIC_VERSION = "retained_effective_v2"


def effective_category_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The one sample universe used by every category competition metric."""
    return [dict(row) for row in rows if is_effective_category_sample(row)]


def group_share_from_samples(rows: list[dict[str, Any]], group_key: str, value_getter, n: int = 3) -> float | None:
    total = sum(value_getter(row) for row in rows)
    if total <= 0:
        return None
    grouped: dict[str, float] = {}
    for row in rows:
        key = str(row.get(group_key) or "").strip().lower()
        if not key:
            continue
        grouped[key] = grouped.get(key, 0) + value_getter(row)
    if not grouped:
        return None
    return sum(sorted(grouped.values(), reverse=True)[:n]) / total


def listing_group_share_from_samples(rows: list[dict[str, Any]], group_key: str, n: int = 3) -> float | None:
    if not rows:
        return None
    grouped: dict[str, int] = {}
    for row in rows:
        key = str(row.get(group_key) or "").strip().lower()
        if not key:
            continue
        grouped[key] = grouped.get(key, 0) + 1
    if not grouped:
        return None
    return sum(sorted(grouped.values(), reverse=True)[:n]) / len(rows)


def group_identity_coverage(rows: list[dict[str, Any]], group_key: str) -> float | None:
    if not rows:
        return None
    return sum(1 for row in rows if str(row.get(group_key) or "").strip()) / len(rows)


def sample_group_concentration_rows(rows: list[dict[str, Any]], group_key: str) -> list[dict[str, Any]]:
    effective = effective_category_rows(rows)
    total_sales = sum(category_sample_sales(row) for row in effective)
    total_revenue = sum(category_sample_revenue(row) for row in effective)
    grouped: dict[str, dict[str, Any]] = {}
    for row in effective:
        label = str(row.get(group_key) or "").strip() or "Unknown"
        normalized_label = label.casefold()
        item = grouped.setdefault(
            normalized_label,
            {
                "label": label,
                "products": 0,
                "monthly_sales": 0.0,
                "monthly_revenue": 0.0,
            },
        )
        item["products"] += 1
        item["monthly_sales"] += category_sample_sales(row)
        item["monthly_revenue"] += category_sample_revenue(row)
    result = []
    ranked_groups = sorted(
        grouped.values(),
        key=lambda item: (item["monthly_revenue"], item["monthly_sales"], item["products"]),
        reverse=True,
    )
    for ranking, values in enumerate(ranked_groups, 1):
        label = values.pop("label")
        revenue_share = values["monthly_revenue"] / total_revenue if total_revenue else None
        result.append({
            "ranking": ranking,
            "brand" if group_key == "brand" else "seller_name": label,
            **values,
            "sales_proportion": values["monthly_sales"] / total_sales if total_sales else None,
            "revenue_proportion": revenue_share,
            "revenue_market_share": revenue_share,
            "revenue_market_share_pct": round(revenue_share * 100, 2) if revenue_share is not None else None,
            "category_total_monthly_revenue": total_revenue,
            "avg_price": values["monthly_revenue"] / values["monthly_sales"] if values["monthly_sales"] else None,
            "ranking_basis": "monthly_revenue",
            "metric_scope": "retained_effective_samples",
        })
    return result


def category_competition_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    effective = effective_category_rows(rows)
    by_revenue = sorted(effective, key=category_sample_revenue, reverse=True)
    total_revenue = sum(category_sample_revenue(row) for row in effective)
    total_sales = sum(category_sample_sales(row) for row in effective)
    enough = len(effective) >= MIN_CR4_EFFECTIVE_SAMPLE_COUNT

    def asin_revenue_share(n: int) -> float | None:
        if not enough or total_revenue <= 0:
            return None
        return sum(category_sample_revenue(row) for row in by_revenue[:n]) / total_revenue

    asin_cr3 = asin_revenue_share(3)
    asin_cr4 = asin_revenue_share(4)
    brand_cr3 = group_share_from_samples(effective, "brand", category_sample_sales, 3) if enough else None
    seller_cr3 = group_share_from_samples(effective, "seller", category_sample_sales, 3) if enough else None
    brand_listing_cr3 = listing_group_share_from_samples(effective, "brand", 3) if enough else None
    seller_listing_cr3 = listing_group_share_from_samples(effective, "seller", 3) if enough else None
    brand_coverage = group_identity_coverage(effective, "brand")
    seller_coverage = group_identity_coverage(effective, "seller")
    top5_asin_sales = None
    if enough and total_sales > 0:
        top5_asin_sales = sum(sorted((category_sample_sales(row) for row in effective), reverse=True)[:5]) / total_sales
    values = [value for value in [brand_cr3, seller_cr3] if value is not None]
    legacy_concentration = max(values) if values else None
    return {
        "competition_metric_version": COMPETITION_METRIC_VERSION,
        "competition_metric_scope": "retained_effective_samples",
        "effective_sample_count": len(effective),
        "effective_sample_revenue": total_revenue,
        "effective_sample_sales": total_sales,
        "asin_cr3_revenue": round(asin_cr3 * 100, 2) if asin_cr3 is not None else None,
        "asin_cr3_revenue_ratio": asin_cr3,
        "asin_cr4_revenue": round(asin_cr4 * 100, 2) if asin_cr4 is not None else None,
        "asin_cr4_revenue_ratio": asin_cr4,
        "brand_cr3_sales": round(brand_cr3 * 100, 2) if brand_cr3 is not None else None,
        "brand_cr3_sales_ratio": brand_cr3,
        "seller_cr3_sales": round(seller_cr3 * 100, 2) if seller_cr3 is not None else None,
        "seller_cr3_sales_ratio": seller_cr3,
        "brand_listing_cr3": round(brand_listing_cr3 * 100, 2) if brand_listing_cr3 is not None else None,
        "brand_listing_cr3_ratio": brand_listing_cr3,
        "seller_listing_cr3": round(seller_listing_cr3 * 100, 2) if seller_listing_cr3 is not None else None,
        "seller_listing_cr3_ratio": seller_listing_cr3,
        "brand_identity_coverage": round(brand_coverage * 100, 2) if brand_coverage is not None else None,
        "seller_identity_coverage": round(seller_coverage * 100, 2) if seller_coverage is not None else None,
        "top5_asin_sales": round(top5_asin_sales * 100, 2) if top5_asin_sales is not None else None,
        "top5_asin_sales_ratio": top5_asin_sales,
        "legacy_market_concentration": round(legacy_concentration * 100, 2) if legacy_concentration is not None else None,
        "competition_metric_note": "统一口径：有效保留样本；ASIN CR3/CR4按月销售额，品牌/卖家销量CR3按月销量，Listing CR3按ASIN数量。",
    }


def retained_sample_market_metrics(rows: list[dict[str, Any]], category: dict[str, Any] | None = None) -> dict[str, Any]:
    category = category or {}
    context_rows: dict[str, dict[str, Any]] = {}
    context_id = category.get("sales_update_context_category_id")
    if context_id:
        context_rows = {
            str(row.get("asin") or "").upper(): row
            for row in query("select asin, brand, seller from category_related_asin where category_id=?", (context_id,))
        }
    effective = [dict(row) for row in rows if is_effective_category_sample(row)]
    display_source = "保留样品"
    if not effective:
        market_effective = [
            dict(row)
            for row in rows
            if str(row.get("asin") or "").strip()
            and (
                number(row.get("market_monthly_sales")) is not None
                or number(row.get("market_monthly_revenue")) is not None
            )
        ]
        if market_effective:
            effective = market_effective
            display_source = "Market样本"
    sales = sum(category_sample_sales(row) for row in effective)
    revenue = sum(category_sample_revenue(row) for row in effective)
    brands: set[str] = set()
    seller_names: set[str] = set()
    seller_count_total = 0.0
    for row in effective:
        asin = str(row.get("asin") or "").upper()
        context = context_rows.get(asin, {})
        brand = str(row.get("brand") or row.get("market_brand") or context.get("brand") or "").strip()
        seller = str(row.get("seller") or row.get("market_seller") or context.get("seller") or "").strip()
        if brand:
            brands.add(brand.lower())
        seller_number = number(seller)
        if seller_number is not None:
            seller_count_total += seller_number
        elif seller:
            seller_names.add(seller.lower())
    return {
        "display_monthly_sales": sales,
        "display_monthly_revenue": revenue,
        "display_sales_source": display_source,
        "avg_price": (revenue / sales) if sales else None,
        "product_count": len(effective),
        "brand_count": len(brands),
        "seller_count": seller_count_total if seller_count_total else len(seller_names),
        "retained_sample_count": len(effective),
    }


MIN_CR4_EFFECTIVE_SAMPLE_COUNT = 10


def sample_revenue_cr4(rows: list[dict[str, Any]]) -> dict[str, Any]:
    effective = effective_category_rows(rows)
    effective = sorted(effective, key=category_sample_revenue, reverse=True)
    total_revenue = sum(category_sample_revenue(row) for row in effective)
    top4 = effective[:4]
    top4_revenue = sum(category_sample_revenue(row) for row in top4)
    has_enough_samples = len(effective) >= MIN_CR4_EFFECTIVE_SAMPLE_COUNT
    cr4 = (top4_revenue / total_revenue) if has_enough_samples and total_revenue else None
    return {
        "sample_cr4": round(cr4 * 100, 2) if cr4 is not None else None,
        "sample_cr4_ratio": cr4,
        "sample_cr4_min_effective_count": MIN_CR4_EFFECTIVE_SAMPLE_COUNT,
        "sample_cr4_skipped_reason": "" if has_enough_samples else "effective_sample_count_lt_10",
        "effective_sample_count": len(effective),
        "effective_sample_revenue": total_revenue,
        "sample_cr4_top4_revenue": top4_revenue,
        "sample_cr4_top4_asins": [
            {
                "asin": row.get("asin"),
                "monthly_revenue": category_sample_revenue(row),
                "revenue_share": (category_sample_revenue(row) / total_revenue) if total_revenue else None,
            }
            for row in top4
        ],
        "sample_cr4_note": "统一口径：有效保留样本月销售额 Top4 ASIN 合计 / 有效样本总月销售额",
    }


def market_revenue_cr4(rows: list[dict[str, Any]]) -> dict[str, Any]:
    effective = [
        dict(row)
        for row in rows
        if str(row.get("asin") or "").strip() and (number(row.get("market_monthly_revenue")) or 0) > 0
    ]
    effective = sorted(effective, key=lambda row: number(row.get("market_monthly_revenue")) or 0, reverse=True)
    total_revenue = sum(number(row.get("market_monthly_revenue")) or 0 for row in effective)
    top4 = effective[:4]
    top4_revenue = sum(number(row.get("market_monthly_revenue")) or 0 for row in top4)
    has_enough_samples = len(effective) >= MIN_CR4_EFFECTIVE_SAMPLE_COUNT
    cr4 = (top4_revenue / total_revenue) if has_enough_samples and total_revenue else None
    return {
        "market_cr4": round(cr4 * 100, 2) if cr4 is not None else None,
        "market_cr4_ratio": cr4,
        "market_cr4_min_effective_count": MIN_CR4_EFFECTIVE_SAMPLE_COUNT,
        "market_cr4_skipped_reason": "" if has_enough_samples else "market_effective_sample_count_lt_10",
        "market_effective_sample_count": len(effective),
        "market_effective_sample_revenue": total_revenue,
        "market_cr4_top4_revenue": top4_revenue,
        "market_cr4_top4_asins": [
            {
                "asin": row.get("asin"),
                "monthly_revenue": number(row.get("market_monthly_revenue")) or 0,
                "revenue_share": ((number(row.get("market_monthly_revenue")) or 0) / total_revenue) if total_revenue else None,
            }
            for row in top4
        ],
        "market_cr4_note": "Market有效样本月销售额 Top4 ASIN 合计 / Market有效样本总月销售额",
    }


def category_market_match_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    bsr_rows = [
        row for row in rows
        if str(row.get("sample_source") or "").lower() != "market"
        and "market-only" not in str(row.get("sample_status") or "").lower()
    ]
    market_rows = [row for row in rows if row.get("market_rank") is not None or row.get("market_monthly_revenue") is not None]
    matched = [row for row in bsr_rows if row.get("market_rank") is not None or row.get("market_monthly_revenue") is not None]
    missing = [row for row in bsr_rows if row not in matched]
    market_only = [
        row for row in rows
        if str(row.get("sample_source") or "").lower() == "market"
        or "market-only" in str(row.get("sample_status") or "").lower()
    ]
    return {
        "bsr_sample_count": len(bsr_rows),
        "market_sample_count": len(market_rows),
        "market_matched_count": len(matched),
        "bsr_missing_market_count": len(missing),
        "market_only_count": len(market_only),
        "market_match_rate": round((len(matched) / len(bsr_rows) * 100), 2) if bsr_rows else None,
    }


def sample_revenue_cr3(rows: list[dict[str, Any]]) -> dict[str, Any]:
    effective = sorted(effective_category_rows(rows), key=category_sample_revenue, reverse=True)
    total_revenue = sum(category_sample_revenue(row) for row in effective)
    top3 = effective[:3]
    top3_revenue = sum(category_sample_revenue(row) for row in top3)
    has_enough_samples = len(effective) >= MIN_CR4_EFFECTIVE_SAMPLE_COUNT
    cr3 = (top3_revenue / total_revenue) if has_enough_samples and total_revenue else None
    return {
        "sample_cr3": round(cr3 * 100, 2) if cr3 is not None else None,
        "sample_cr3_ratio": cr3,
        "sample_cr3_min_effective_count": MIN_CR4_EFFECTIVE_SAMPLE_COUNT,
        "sample_cr3_skipped_reason": "" if has_enough_samples else "effective_sample_count_lt_10",
        "effective_sample_count": len(effective),
        "effective_sample_revenue": total_revenue,
        "sample_cr3_top3_revenue": top3_revenue,
        "sample_cr3_top3_asins": [
            {
                "asin": row.get("asin"),
                "monthly_revenue": category_sample_revenue(row),
                "revenue_share": (category_sample_revenue(row) / total_revenue) if total_revenue else None,
            }
            for row in top3
        ],
        "sample_cr3_note": "统一口径：有效保留样本月销售额 Top3 ASIN 合计 / 有效样本总月销售额",
    }


CATEGORY_PRICE_BUCKETS = [
    (0, 50, "0-50"),
    (50, 100, "50-100"),
    (100, 150, "100-150"),
    (150, 200, "150-200"),
    (200, 400, "200-400"),
    (400, 500, "400-500"),
    (500, float("inf"), "500+"),
]


def category_price_bands_from_related(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build one internally consistent price distribution from retained ASIN samples."""
    buckets = {
        label: {"price_band": label, "products": 0, "sales": 0.0, "monthly_revenue": 0.0}
        for _, _, label in CATEGORY_PRICE_BUCKETS
    }
    effective_rows = [dict(row) for row in rows if is_effective_category_sample(row)]
    for row in effective_rows:
        price = number(row.get("market_price")) or number(row.get("price")) or number(row.get("latest_price"))
        if price is None or price < 0:
            continue
        for low, high, label in CATEGORY_PRICE_BUCKETS:
            if low <= price < high:
                bucket = buckets[label]
                bucket["products"] += 1
                bucket["sales"] += category_sample_sales(row)
                bucket["monthly_revenue"] += category_sample_revenue(row)
                break

    sales_total = sum(row["sales"] for row in buckets.values())
    revenue_total = sum(row["monthly_revenue"] for row in buckets.values())
    result = []
    for _, _, label in CATEGORY_PRICE_BUCKETS:
        row = buckets[label]
        row["sales_proportion"] = row["sales"] / sales_total if sales_total else 0
        row["revenue_proportion"] = row["monthly_revenue"] / revenue_total if revenue_total else 0
        result.append(row)
    return result


def main_price_band_from_related(rows: list[dict[str, Any]]) -> str:
    return main_price_band_from_rows(category_price_bands_from_related(rows))


def replace_category_price_bands(conn: sqlite3.Connection, category_id: int, rows: list[dict[str, Any]], imported_at: str) -> list[dict[str, Any]]:
    price_bands = category_price_bands_from_related(rows)
    conn.execute("delete from category_price_band where category_id=?", (category_id,))
    for row in price_bands:
        conn.execute(
            """
            insert into category_price_band(
                category_id,price_band,products,sales,sales_proportion,
                monthly_revenue,revenue_proportion,imported_at
            ) values(?,?,?,?,?,?,?,?)
            """,
            (
                category_id,
                row["price_band"],
                row["products"],
                row["sales"],
                row["sales_proportion"],
                row["monthly_revenue"],
                row["revenue_proportion"],
                imported_at,
            ),
        )
    return price_bands


def recalc_category_market_metrics(category_id: int) -> dict[str, Any]:
    rows = query("select * from category_related_asin where category_id=?", (category_id,))
    category_rows = query("select * from category_market_library where id=?", (category_id,))
    if not category_rows:
        raise HTTPException(status_code=404, detail="Category not found")
    category = category_rows[0]
    rows = annotate_related_asin_quality(category, rows)
    effective = effective_category_rows(rows)
    monthly_sales = sum(category_sample_sales(row) for row in effective)
    monthly_revenue = sum(category_sample_revenue(row) for row in effective)
    product_count = len(effective)
    avg_price = (monthly_revenue / monthly_sales) if monthly_sales else None
    brand_count = len({str(row.get("brand") or "").strip().lower() for row in effective if str(row.get("brand") or "").strip()})
    seller_count = len({str(row.get("seller") or "").strip().lower() for row in effective if str(row.get("seller") or "").strip()})
    competition = category_competition_metrics(rows)
    brand_top3 = competition.get("brand_cr3_sales_ratio")
    seller_top3 = competition.get("seller_cr3_sales_ratio")
    market_concentration = competition.get("legacy_market_concentration")
    high_price_revenue_share = (sum(category_sample_revenue(row) for row in effective if (number(row.get("market_price")) or number(row.get("price")) or number(row.get("latest_price")) or 0) >= 80) / monthly_revenue) if monthly_revenue else None
    main_price_band = main_price_band_from_related(effective)
    growth_rate = number(category.get("growth_rate"))
    opportunity_score = score_category_market(monthly_sales, monthly_revenue, growth_rate, brand_top3, seller_top3, high_price_revenue_share)
    opportunity_notes = category_opportunity_note(growth_rate, brand_top3, seller_top3, main_price_band, high_price_revenue_share)
    opportunity_notes = f"{opportunity_notes} 口径：有效保留样本；品牌/卖家CR3按月销量，ASIN CR3/CR4按月销售额。".strip()
    updated_at = now()
    with db() as conn:
        conn.execute(
            """
            update category_market_library
            set monthly_sales=?, monthly_revenue=?, avg_price=?, product_count=?, brand_count=?,
                seller_count=?, market_concentration=?, opportunity_score=?, opportunity_notes=?, updated_at=?
            where id=?
            """,
            (
                monthly_sales,
                monthly_revenue,
                avg_price,
                product_count,
                brand_count,
                seller_count,
                market_concentration,
                opportunity_score,
                opportunity_notes,
                updated_at,
                category_id,
            ),
        )
        replace_category_price_bands(conn, category_id, rows, updated_at)
    decision_cache = refresh_category_decision_cache(category_id)
    return {
        "monthly_sales": monthly_sales,
        "monthly_revenue": monthly_revenue,
        "avg_price": avg_price,
        "product_count": product_count,
        "brand_count": brand_count,
        "seller_count": seller_count,
        "market_concentration": market_concentration,
        "opportunity_score": opportunity_score,
        "opportunity_notes": opportunity_notes,
        "decision_cache_updated_at": (decision_cache.get("cache") or {}).get("updated_at"),
        **competition,
    }


def product_category_matches(
    category: dict[str, Any],
    related_asins: list[dict[str, Any]],
    product_library: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    related_map = {str(row.get("asin") or "").upper(): row for row in related_asins if str(row.get("asin") or "").strip()}
    related_set = set(related_map)
    matches = []
    for product in (product_library if product_library is not None else build_product_library()):
        asin = str(product.get("asin") or "").upper()
        if asin in related_set:
            related = related_map.get(asin) or {}
            row = dict(product)
            # A managed product can legitimately exist with only commercial
            # metrics populated.  Use the category report as a display fallback
            # for missing descriptive fields without overwriting product-library
            # edits or its sales/revenue values.
            fallback_fields = {
                "amazon_title": "product_title",
                "brand": "brand",
                "image_url": "image_url",
                "category_path": "category_path",
                "bullet_points": "bullet_points",
                "product_overview": "product_overview",
            }
            for target, source in fallback_fields.items():
                if row.get(target) in [None, ""] and related.get(source) not in [None, ""]:
                    row[target] = related.get(source)
            row["category_match_type"] = "\u62a5\u544aASIN"
            row["category_match_keyword"] = ""
            row["ranking"] = related.get("ranking")
            row["asin_monthly_sales"] = related.get("monthly_sales")
            row["asin_monthly_revenue"] = related.get("monthly_revenue")
            row["sample_bucket"] = related.get("sample_bucket")
            matches.append(row)
    return sorted(matches, key=lambda r: (0 if r.get("category_match_type") == "\u62a5\u544aASIN" else 1, number(r.get("ranking")) or 999999, str(r.get("asin") or "")))


def enrich_related_asins_from_product_library(
    related_asins: list[dict[str, Any]],
    product_library: list[dict[str, Any]],
    persist_missing: bool = False,
) -> list[dict[str, Any]]:
    product_map = {str(row.get("asin") or "").upper().strip(): row for row in product_library}
    enriched: list[dict[str, Any]] = []
    pending_updates: list[tuple[str, str, str, int]] = []
    for row in related_asins:
        item = dict(row)
        asin = str(item.get("asin") or "").upper().strip()
        product = product_map.get(asin) or {}
        title = usable_product_title(product.get("amazon_title"))
        brand = str(product.get("brand") or "").strip()
        image_url = str(product.get("image_url") or "").strip()
        changed = False
        if title and not usable_product_title(item.get("product_title")):
            item["product_title"] = title
            changed = True
        if brand and not str(item.get("brand") or "").strip():
            item["brand"] = brand
            changed = True
        if image_url and not str(item.get("image_url") or "").strip():
            item["image_url"] = image_url
            changed = True
        # These are display-only relationship summaries. Keep every underlying
        # fitment in its own table; the category view only borrows the compact
        # labels from the product-library row.
        for field in [
            "vehicle_fitment_tags",
            "vehicle_fitment_count",
            "platform_fitment_tags",
            "platform_fitment_count",
        ]:
            if product.get(field) not in [None, "", []]:
                item[field] = product.get(field)
        if persist_missing and changed and item.get("id"):
            pending_updates.append((title, brand, image_url, int(item["id"])))
        enriched.append(item)
    if pending_updates:
        with db() as conn:
            for title, brand, image_url, row_id in pending_updates:
                conn.execute(
                    """
                    update category_related_asin
                    set product_title=coalesce(nullif(product_title,''), ?),
                        brand=coalesce(nullif(brand,''), ?),
                        image_url=coalesce(nullif(image_url,''), ?)
                    where id=?
                    """,
                    (title, brand, image_url, row_id),
                )
    return enriched


def category_matches_for_product(
    product: dict[str, Any],
    categories: list[dict[str, Any]] | None = None,
    related_rows: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    asin = str(product.get("asin") or "").upper().strip()
    if not asin:
        return []
    if categories is None:
        categories = query("select * from category_market_library order by updated_at desc")
    if related_rows is None:
        related_rows = query(
            "select * from category_related_asin where upper(asin)=?",
            (asin,),
        )
    related_by_category = {row["category_id"]: row for row in related_rows}
    matches = []
    seen: set[int] = set()
    for category in categories:
        category_id = int(category["id"])
        related = related_by_category.get(category_id)
        if related:
            matches.append(
                {
                    "category_id": category_id,
                    "category_name": category.get("category_name"),
                    "category_name_en": category.get("category_name_en"),
                    "category_status": category.get("status"),
                    "category_opportunity_score": category.get("opportunity_score"),
                    "match_type": "报告ASIN",
                    "match_keyword": "",
                    "ranking": related.get("ranking"),
                    "product_small_bsr": product.get("small_bsr"),
                    "product_large_bsr": product.get("large_bsr"),
                    "product_category_path": product.get("category_path"),
                    "sales_proportion": related.get("sales_proportion"),
                    "revenue_proportion": related.get("revenue_proportion"),
                    "category_monthly_sales": category.get("monthly_sales"),
                    "category_monthly_revenue": category.get("monthly_revenue"),
                    "asin_monthly_sales": related.get("monthly_sales"),
                    "asin_monthly_revenue": related.get("monthly_revenue"),
                }
            )
            seen.add(category_id)
            continue
    return sorted(matches, key=lambda r: (0 if r.get("match_type") == "报告ASIN" else 1, -(r.get("category_opportunity_score") or 0)))


def import_category_market_excel(path: Path) -> dict[str, Any]:
    imported_at = now()
    meta = parse_category_file_meta(path)
    archived = CATEGORY_REPORT_DIR / path.name
    if path.resolve() != archived.resolve():
        shutil.copy2(path, archived)
    source_ref = category_report_rel_path(archived)

    market_df = read_report_sheet(path, "Market Analysis")
    demand_df = read_report_sheet(path, "Industry Demand and Trends")
    trend_df = read_report_sheet(path, "Industry Sell Trends")
    listing_df = read_report_sheet(path, "Listing Concentration")
    brand_df = read_report_sheet(path, "Brand Concentration")
    seller_df = read_report_sheet(path, "Seller Concentration")
    price_df = read_report_sheet(path, "Price")
    category_name_en = extract_category_english_name(demand_df, listing_df)
    category_keywords = extract_category_keywords(demand_df, listing_df, category_name_en)

    all_row = market_df.iloc[0] if not market_df.empty else pd.Series(dtype=object)
    product_count = num_col(all_row, "Sample Size")
    avg_sales = num_col(all_row, "Avg. Monthly Unit Sales")
    avg_revenue = num_col(all_row, "Avg. Monthly Revenue($)")
    avg_price = num_col(all_row, "Avg. Price($)")

    monthly_sales = None
    monthly_revenue = None
    growth_rate = None
    if not trend_df.empty:
        trend_df = trend_df.dropna(how="all")
        if len(trend_df):
            latest = trend_df.iloc[-1]
            monthly_sales = num_col(latest, "Monthly Sales")
            monthly_revenue = num_col(latest, "Monthly Revenue($)")
            if len(trend_df) >= 13:
                prev = num_col(trend_df.iloc[-13], "Monthly Sales")
                if prev:
                    growth_rate = round(((monthly_sales or 0) - prev) / prev * 100, 2)
    if monthly_sales is None and avg_sales is not None and product_count is not None:
        monthly_sales = avg_sales * product_count
    if monthly_revenue is None and avg_revenue is not None and product_count is not None:
        monthly_revenue = avg_revenue * product_count

    brand_count = len(brand_df.dropna(how="all")) if not brand_df.empty else None
    seller_count = len(seller_df.dropna(how="all")) if not seller_df.empty else None
    brand_top3 = None
    seller_top3 = None
    if not brand_df.empty:
        brand_top3 = sum(number(v) or 0 for v in brand_df.get("Sales Proportion", pd.Series(dtype=object)).head(3).tolist())
    if not seller_df.empty:
        seller_top3 = sum(number(v) or 0 for v in seller_df.get("Sales Proportion", pd.Series(dtype=object)).head(3).tolist())
    market_concentration = round(max(brand_top3 or 0, seller_top3 or 0) * 100, 2) if (brand_top3 or seller_top3) else None

    main_price_band = ""
    high_price_revenue_share = 0.0
    if not price_df.empty:
        price_rows = price_df.dropna(how="all")
        if len(price_rows):
            best = max(price_rows.to_dict("records"), key=lambda r: number(r.get("Sales")) or 0)
            main_price_band = str(best.get("Price($)") or "")
            for _, row in price_rows.iterrows():
                label = text_col(row, "Price($)").lower()
                revenue_share = num_col(row, "Revenue Proportion") or 0
                if any(token in label for token in ["80-150", "above150", "above 150"]):
                    high_price_revenue_share += revenue_share

    opportunity_score = score_category_market(monthly_sales, monthly_revenue, growth_rate, brand_top3, seller_top3, high_price_revenue_share)
    status = "有机会" if opportunity_score >= 72 else "观察中" if opportunity_score >= 45 else "暂不进入"
    opportunity_notes = category_opportunity_note(growth_rate, brand_top3, seller_top3, main_price_band, high_price_revenue_share)

    with db() as conn:
        conn.execute(
            """
            insert into category_market_library(
                category_name,category_name_en,category_keywords,marketplace,source_platform,analysis_period,monthly_sales,monthly_revenue,avg_price,
                product_count,brand_count,seller_count,growth_rate,market_concentration,opportunity_score,
                opportunity_notes,status,source_file,updated_at,imported_at
            ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            on conflict(source_file) do update set
                category_name=coalesce(nullif(category_market_library.category_name,''), excluded.category_name),
                category_name_en=coalesce(nullif(category_market_library.category_name_en,''), excluded.category_name_en),
                category_keywords=coalesce(nullif(category_market_library.category_keywords,''), excluded.category_keywords),
                marketplace=excluded.marketplace,
                source_platform=excluded.source_platform,
                analysis_period=excluded.analysis_period,
                monthly_sales=excluded.monthly_sales,
                monthly_revenue=excluded.monthly_revenue,
                avg_price=excluded.avg_price,
                product_count=excluded.product_count,
                brand_count=excluded.brand_count,
                seller_count=excluded.seller_count,
                growth_rate=excluded.growth_rate,
                market_concentration=excluded.market_concentration,
                opportunity_score=excluded.opportunity_score,
                opportunity_notes=excluded.opportunity_notes,
                status=excluded.status,
                updated_at=excluded.updated_at,
                imported_at=excluded.imported_at
            """,
            (
                meta["category_name"],
                category_name_en,
                category_keywords,
                meta["marketplace"],
                meta["source_platform"],
                meta["analysis_period"],
                monthly_sales,
                monthly_revenue,
                avg_price,
                product_count,
                brand_count,
                seller_count,
                growth_rate,
                market_concentration,
                opportunity_score,
                opportunity_notes,
                status,
                source_ref,
                imported_at,
                imported_at,
            ),
        )
        category_id = conn.execute("select id from category_market_library where source_file=?", (source_ref,)).fetchone()["id"]
        for table in [
            "category_trend",
            "category_related_asin",
            "category_brand_concentration",
            "category_seller_concentration",
            "category_price_band",
        ]:
            conn.execute(f"delete from {table} where category_id=?", (category_id,))
        excluded_asins = {
            str(row["asin"] or "").upper()
            for row in conn.execute("select asin from category_excluded_asin where category_id=?", (category_id,)).fetchall()
        }

        for _, row in trend_df.iterrows():
            period = text_col(row, "month")
            if not period:
                continue
            conn.execute(
                "insert into category_trend(category_id,period,monthly_sales,monthly_revenue,avg_bsr,avg_price,source_sheet,imported_at) values(?,?,?,?,?,?,?,?)",
                (category_id, period, num_col(row, "Monthly Sales"), num_col(row, "Monthly Revenue($)"), num_col(row, "Avg.BSR"), None, "Industry Sell Trends", imported_at),
            )
        for _, row in listing_df.iterrows():
            asin = text_col(row, "ASIN").upper()
            if not asin:
                continue
            if asin in excluded_asins:
                continue
            conn.execute(
                """
                insert into category_related_asin(
                    category_id,asin,ranking,brand,product_title,image_url,monthly_sales,sales_proportion,
                    monthly_revenue,revenue_proportion,seller,fulfillment,price,launch_date,ratings,rating,reviews,
                    relation_status,imported_at
                ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    category_id,
                    asin,
                    num_col(row, "Ranking"),
                    text_col(row, "Brand"),
                    text_col(row, "Product Title"),
                    "",
                    num_col(row, "Monthly Sales"),
                    num_col(row, "Sales Proportion"),
                    num_col(row, "Monthly Revenue($)"),
                    num_col(row, "Revenue Proportion"),
                    text_col(row, "Sellers"),
                    text_col(row, "Fulfillment"),
                    num_col(row, "Price($)"),
                    text_col(row, "Launch Date"),
                    num_col(row, "Ratings"),
                    num_col(row, "Rating"),
                    num_col(row, "reviews"),
                    "观察中",
                    imported_at,
                ),
            )
        conn.execute(
            """
            update category_related_asin
            set market_rank=coalesce(market_rank, ranking),
                sample_source='Market',
                sample_status='Market-only / 市场样本补充',
                is_core_sample=0,
                market_monthly_sales=coalesce(market_monthly_sales, monthly_sales),
                market_monthly_revenue=coalesce(market_monthly_revenue, monthly_revenue),
                market_price=coalesce(market_price, price),
                market_reviews=coalesce(market_reviews, reviews),
                market_rating=coalesce(market_rating, rating),
                market_brand=coalesce(nullif(market_brand,''), brand),
                market_seller=coalesce(nullif(market_seller,''), seller),
                market_launch_date=coalesce(nullif(market_launch_date,''), launch_date),
                market_source_file=coalesce(nullif(market_source_file,''), ?)
            where category_id=?
            """,
            (source_ref, category_id),
        )
        for _, row in brand_df.iterrows():
            brand = text_col(row, "Brand")
            if not brand:
                continue
            conn.execute(
                """
                insert into category_brand_concentration(
                    category_id,ranking,brand,products,new_products,monthly_sales,sales_proportion,
                    monthly_revenue,revenue_proportion,avg_price,ratings,rating,reviews,imported_at
                ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    category_id,
                    num_col(row, "Ranking"),
                    brand,
                    num_col(row, "Products"),
                    num_col(row, "New Products"),
                    num_col(row, "Monthly Sales"),
                    num_col(row, "Sales Proportion"),
                    num_col(row, "Monthly Revenue($)"),
                    num_col(row, "Revenue Proportion"),
                    num_col(row, "Avg.Price($)"),
                    num_col(row, "ratings"),
                    num_col(row, "rating"),
                    num_col(row, "reviews"),
                    imported_at,
                ),
            )
        for _, row in seller_df.iterrows():
            seller = text_col(row, "Seller Name")
            if not seller:
                continue
            conn.execute(
                """
                insert into category_seller_concentration(
                    category_id,ranking,seller_name,products,new_products,monthly_sales,sales_proportion,
                    monthly_revenue,revenue_proportion,imported_at
                ) values(?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    category_id,
                    num_col(row, "Ranking"),
                    seller,
                    num_col(row, "Products"),
                    num_col(row, "New Products"),
                    num_col(row, "Monthly Sales"),
                    num_col(row, "Sales Proportion"),
                    num_col(row, "Monthly Revenue($)"),
                    num_col(row, "Revenue Proportion"),
                    imported_at,
                ),
            )
        for _, row in price_df.iterrows():
            band = text_col(row, "Price($)")
            if not band:
                continue
            conn.execute(
                "insert into category_price_band(category_id,price_band,products,sales,sales_proportion,monthly_revenue,revenue_proportion,imported_at) values(?,?,?,?,?,?,?,?)",
                (category_id, band, num_col(row, "Products"), num_col(row, "Sales"), num_col(row, "Sales Proportion"), num_col(row, "Monthly Revenue($)"), num_col(row, "Revenue Proportion"), imported_at),
            )
    return {
        "category_id": category_id,
        "category_name": meta["category_name"],
        "related_asins": int(len(listing_df.dropna(how="all"))) if not listing_df.empty else 0,
        "trend_rows": int(len(trend_df.dropna(how="all"))) if not trend_df.empty else 0,
        "brand_rows": int(len(brand_df.dropna(how="all"))) if not brand_df.empty else 0,
        "seller_rows": int(len(seller_df.dropna(how="all"))) if not seller_df.empty else 0,
        "price_rows": int(len(price_df.dropna(how="all"))) if not price_df.empty else 0,
    }


def detect_asin_and_label_from_name(file_name: str) -> tuple[str, str]:
    stem = Path(file_name).stem
    match = ASIN_RE.search(stem.upper())
    if not match:
        return "", ""
    asin = match.group(0).upper()
    label = stem[: match.start()] + stem[match.end() :]
    label = re.sub(r"(?i)\b(US|CA|MX|sales|bsr|keepa|variations?|monthly|last[-_\s]*30[-_\s]*days)\b", " ", label)
    label = re.sub(r"\b20\d{6}\b", " ", label)
    label = re.sub(r"^[\s_\-+]+|[\s_\-+]+$", "", label)
    label = safe_folder_name(label)
    return asin, label


def detect_asin_from_excel(path: Path) -> str:
    try:
        if path.suffix.lower() == ".csv":
            df = pd.read_csv(path, nrows=30, dtype=str)
            text = " ".join(map(str, df.columns)) + " " + " ".join(df.fillna("").astype(str).head(30).to_numpy().ravel())
        else:
            xl = pd.ExcelFile(path)
            chunks = []
            for sheet in xl.sheet_names[:4]:
                df = pd.read_excel(path, sheet_name=sheet, nrows=30, dtype=str)
                chunks.append(" ".join(map(str, df.columns)))
                chunks.append(" ".join(df.fillna("").astype(str).to_numpy().ravel()))
            text = " ".join(chunks)
        match = ASIN_RE.search(text.upper())
        return match.group(0).upper() if match else ""
    except Exception:
        return ""


def folder_for_upload(path: Path) -> Path:
    asin, _label = detect_asin_and_label_from_name(path.name)
    if not asin and path.suffix.lower() in EXCEL_EXTS:
        asin = detect_asin_from_excel(path)
    if not asin:
        return UNMATCHED_DIR
    return UPLOAD_DIR / asin


def move_to_asin_folder(path: Path, asin: str) -> Path:
    asin = asin.upper().strip()
    if not asin:
        return path
    target_dir = UPLOAD_DIR / asin
    return move_to_upload_folder(path, target_dir)


def move_to_upload_folder(path: Path, target_dir: Path) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    if path.parent == target_dir:
        return path
    target = target_dir / path.name
    if target.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = target_dir / f"{target.stem}_{stamp}{target.suffix}"
    old_ref = upload_rel_path(path)
    shutil.move(str(path), str(target))
    with db() as conn:
        conn.execute("delete from source_files where file_name=?", (old_ref,))
    register_source_file(target)
    return target


def organize_upload_root_files() -> list[dict[str, str]]:
    moved: list[dict[str, str]] = []
    for path in sorted(UPLOAD_DIR.iterdir()):
        if not path.is_file():
            continue
        old_ref = upload_rel_path(path)
        target_dir = folder_for_upload(path)
        if target_dir == UNMATCHED_DIR:
            target = move_to_upload_folder(path, UNMATCHED_DIR)
        else:
            target = move_to_asin_folder(path, target_dir.name)
        new_ref = upload_rel_path(target)
        if new_ref != old_ref:
            moved.append({"from": old_ref, "to": new_ref})
    return moved


def process_cache_files(run_import: bool = True, run_ocr_images: bool = False) -> dict[str, Any]:
    moved: list[dict[str, str]] = []
    processed: list[dict[str, Any]] = []
    skipped: list[str] = []
    for path in sorted(CACHE_DIR.iterdir()):
        if not path.is_file():
            continue
        if path.suffix.lower() not in EXCEL_EXTS | IMAGE_EXTS:
            skipped.append(path.name)
            continue
        old_name = path.name
        target_dir = folder_for_upload(path)
        target = move_to_upload_folder(path, target_dir)
        moved.append({"from": old_name, "to": upload_rel_path(target)})
        suffix = target.suffix.lower()
        if run_import and suffix in EXCEL_EXTS:
            processed.append({"file": upload_rel_path(target), "type": "excel", "result": import_excel(target)})
        elif run_ocr_images and suffix in IMAGE_EXTS:
            processed.append({"file": upload_rel_path(target), "type": "ocr", "result": run_ocr(target)})
    return {"moved": moved, "processed": processed, "skipped": skipped}


def first_number(pattern: str, text: str) -> float | None:
    match = re.search(pattern, text, re.I | re.S)
    return number(match.group(1)) if match else None


def extract_ocr_product_snapshot(lines: list[dict[str, Any]], full_text: str, source_ref: str) -> dict[str, Any] | None:
    asins = ASIN_RE.findall(full_text.upper())
    if not asins:
        return None
    asin = asins[0].upper()
    text_lines = [str(x.get("text", "")).strip() for x in lines if str(x.get("text", "")).strip()]

    title = ""
    for idx, line in enumerate(text_lines):
        if asin in line.upper() and idx > 0:
            for prev in reversed(text_lines[max(0, idx - 8):idx]):
                prev_clean = prev.strip()
                if not prev_clean:
                    continue
                if "ASIN" in prev_clean.upper() or "FBA" in prev_clean.upper():
                    continue
                if re.fullmatch(r"[$#]?[0-9,]+(?:\.[0-9]+)?\+?", prev_clean):
                    continue
                if re.search(r"[A-Za-z]{3,}", prev_clean):
                    title = prev_clean
                    break
            break
    if not title:
        title = next((line for line in text_lines if re.search(r"[A-Za-z]{3,}", line) and "ASIN" not in line.upper()), "")
    for idx, line in enumerate(text_lines):
        if line.strip().upper() == "A+" and idx + 1 < len(text_lines):
            candidate = text_lines[idx + 1].strip()
            if re.search(r"[A-Za-z]{3,}", candidate):
                title = candidate
                break
    title = re.sub(r"\s*ASIN[:?]?.*$", "", title, flags=re.I).strip()
    title_index = next((idx for idx, line in enumerate(text_lines) if line == title), -1)

    brand = ""
    brand_match = re.search(r"(?:Brand|\u54c1\u724c)\s*[:?]?\s*([A-Za-z0-9][A-Za-z0-9 _&.\-]{1,40})", full_text, re.I)
    if brand_match:
        brand = brand_match.group(1).strip()
    elif title:
        first_token = title.split()[0].strip("-_:?")
        brand_from_new = re.match(r"^([A-Z][A-Z0-9]{2,})(?:New|NEW)", first_token)
        if brand_from_new:
            brand = brand_from_new.group(1)
        elif re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{1,30}", first_token):
            brand = first_token

    category_path = ""
    category_line = next((line for line in text_lines if "Automotive" in line and (">" in line or " in " in line or "#" in line)), "")
    if category_line and "#" not in category_line:
        category_path = category_line

    dollar_values = [number(m.group(1)) for m in re.finditer(r"\$\s*([0-9]{1,4}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)", full_text)]
    dollar_values = [v for v in dollar_values if v is not None]
    price = next((v for v in dollar_values if 1 <= v <= 800), None)
    revenue = max([v for v in dollar_values if v >= 1000], default=None)

    hash_bsr = [number(x) for x in re.findall(r"#\s*([0-9]{1,3}(?:,[0-9]{3})*|[0-9]{1,7})", full_text)]
    hash_bsr = [v for v in hash_bsr if v is not None]
    small_bsr = min(hash_bsr) if hash_bsr else None
    large_bsr = None
    top_lines = text_lines[title_index + 1:title_index + 14] if title_index >= 0 else text_lines[:30]
    top_numbers = [number(x) for x in re.findall(r"\b([0-9]{1,3}(?:,[0-9]{3})+|[0-9]{4,7})\b", "\n".join(top_lines))]
    top_numbers = [v for v in top_numbers if v is not None and v >= 1000]
    if top_numbers:
        large_bsr = top_numbers[0]

    monthly_sales = first_number(r"FBA\s*\n\s*([0-9]{1,3}(?:,[0-9]{3})*|[0-9]{1,6})\s*\n\s*[0-9,]+\+?", full_text)
    if title_index >= 0:
        after_title = text_lines[title_index + 1:title_index + 16]
        numeric_lines = []
        for line in after_title:
            if "$" in line or "#" in line or re.search(r"%|FBA|Q&A", line, re.I):
                continue
            val = number(line.replace("+", ""))
            if val is not None:
                numeric_lines.append(val)
        if monthly_sales is None and len(numeric_lines) >= 2 and large_bsr is not None and numeric_lines[0] == large_bsr:
            monthly_sales = numeric_lines[1]
    sales_patterns = [
        r"30.{0,30}?([0-9]{1,3}(?:,[0-9]{3})*|[0-9]{1,6})\+?",
        r"sales?.{0,20}?([0-9]{1,3}(?:,[0-9]{3})*|[0-9]{1,6})\+?",
        r"\n\s*([0-9]{1,5})\s*\n\s*[0-9.]+%\s*\n\s*\$[0-9,]+",
    ]
    for pattern in sales_patterns:
        if monthly_sales is not None:
            break
        monthly_sales = first_number(pattern, full_text)
    if monthly_sales in [large_bsr, small_bsr]:
        monthly_sales = None

    rating_avg = None
    rating_candidates = [number(x) for x in re.findall(r"\b([0-5]\.[0-9])\b", full_text)]
    rating_candidates = [v for v in rating_candidates if v is not None and 0 <= v <= 5]
    if rating_candidates:
        rating_avg = rating_candidates[-1]

    rating_count = None
    if price is not None and rating_avg is not None:
        price_text = str(price).rstrip("0").rstrip(".")
        price_idx = full_text.find(price_text)
        if price_idx >= 0:
            after_price = full_text[price_idx: price_idx + 200]
            nums = [number(x) for x in re.findall(r"\b([0-9]{1,3}(?:,[0-9]{3})*|[0-9]{2,6})\b", after_price)]
            nums = [v for v in nums if v is not None and v not in [price, monthly_sales, large_bsr, small_bsr]]
            rating_count = nums[0] if nums else None

    seller_count = first_number(r"seller.{0,10}?([0-9]+)", full_text)
    listed = first_text_match(r"(20\d{2}-\d{2}-\s*\n?\s*\d{1,2})", full_text)
    listed = listed.replace("\n", "").replace(" ", "") if listed else first_text_match(r"(20\d{2}-\d{2}-\d{2})", full_text)

    if not any([title, brand, price, monthly_sales, revenue, large_bsr, small_bsr, rating_count]):
        return None

    return {
        "asin": asin,
        "title": title,
        "brand": brand,
        "category_path": category_path,
        "price": price,
        "monthly_sales": monthly_sales,
        "monthly_revenue": revenue,
        "small_bsr": small_bsr,
        "large_bsr": large_bsr,
        "rating_avg": rating_avg,
        "rating_count": rating_count,
        "review_count": None,
        "seller_count": seller_count,
        "days_live": None,
        "listed_at": listed,
        "source_file": source_ref,
        "source_sheet": "ocr_screenshot",
        "imported_at": now(),
    }

def first_text_match(pattern: str, text: str) -> str | None:
    match = re.search(pattern, text, re.I | re.S)
    if not match:
        return None
    value = str(match.group(1)).strip()
    return value.splitlines()[0].strip() if value else None


def first_value_after_label(text: str, label: str) -> str:
    label_re = re.escape(label)
    patterns = [
        rf"{label_re}\s*:\s*([^\n;]+)",
        rf"{label_re}\s*\n\s*([^\n;]+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            return match.group(1).strip()
    return ""


def first_metric_number(text: str, label: str) -> float | None:
    value = first_value_after_label(text, label)
    return number(value) if value else None


SELLER_COUNTRY_ALIASES = {
    "china": ("China", "CN"),
    "cn": ("China", "CN"),
    "prc": ("China", "CN"),
    "中国": ("China", "CN"),
    "中国大陆": ("China", "CN"),
    "united states": ("United States", "US"),
    "united states of america": ("United States", "US"),
    "usa": ("United States", "US"),
    "us": ("United States", "US"),
    "美国": ("United States", "US"),
    "hong kong": ("Hong Kong", "HK"),
    "hk": ("Hong Kong", "HK"),
    "香港": ("Hong Kong", "HK"),
    "taiwan": ("Taiwan", "TW"),
    "tw": ("Taiwan", "TW"),
    "台湾": ("Taiwan", "TW"),
    "canada": ("Canada", "CA"),
    "ca": ("Canada", "CA"),
    "加拿大": ("Canada", "CA"),
    "mexico": ("Mexico", "MX"),
    "mx": ("Mexico", "MX"),
    "墨西哥": ("Mexico", "MX"),
}
SELLER_COUNTRY_FLAGS = {
    "🇨🇳": ("China", "CN"),
    "🇺🇸": ("United States", "US"),
    "🇭🇰": ("Hong Kong", "HK"),
    "🇹🇼": ("Taiwan", "TW"),
    "🇨🇦": ("Canada", "CA"),
    "🇲🇽": ("Mexico", "MX"),
}


def normalize_seller_country(value: Any) -> tuple[str, str]:
    cleaned = re.sub(r"[\s*_.-]+", " ", str(value or "")).strip(" [](){}:;|/").lower()
    return SELLER_COUNTRY_ALIASES.get(cleaned, ("", ""))


def seller_country_from_location(value: Any) -> tuple[str, str]:
    location = str(value or "").strip()
    for flag, normalized in SELLER_COUNTRY_FLAGS.items():
        if flag in location:
            return normalized
    direct = normalize_seller_country(location)
    if direct[0]:
        return direct
    tokens = [x for x in re.split(r"[\s,，;；|/]+", location) if x]
    for token in reversed(tokens[-3:]):
        normalized = normalize_seller_country(token)
        if normalized[0]:
            return normalized
    return "", ""


def parse_seller_identity(text: str) -> dict[str, str]:
    seller_raw = first_value_after_label(text, "Seller")
    seller_name = re.split(r"\[?\*{0,2}Sellers?\s*:", seller_raw, maxsplit=1, flags=re.I)[0]
    seller_name = re.sub(r"[*_]+", "", seller_name).strip(" [](){}:;|/")
    for flag in SELLER_COUNTRY_FLAGS:
        seller_name = seller_name.replace(flag, "").strip()
    location_match = re.search(
        r"(?:Seller\s*Location|Merchant\s*Location|Location|卖家(?:地址|所在地)|所在地)\s*[:：]\s*([^\n;]+)",
        text,
        re.I,
    )
    seller_location = re.sub(r"[*_]+", "", location_match.group(1)).strip() if location_match else ""
    country = code = source = ""

    for flag, normalized in SELLER_COUNTRY_FLAGS.items():
        if flag in text:
            country, code = normalized
            source = "copied_flag"
            break

    if not country:
        explicit = re.search(
            r"(?:Seller\s*Country|Merchant\s*Country|Country|卖家(?:国家|地区))\s*[:：]\s*([^\n;]+)",
            text,
            re.I,
        )
        if explicit:
            country, code = normalize_seller_country(explicit.group(1))
            source = "explicit_label" if country else ""

    if not country and seller_location:
        country, code = seller_country_from_location(seller_location)
        source = "location_country_code" if country else ""

    if not country:
        lines = [re.sub(r"[*_]+", "", line).strip() for line in text.splitlines() if line.strip()]
        if lines:
            country, code = normalize_seller_country(lines[-1])
            source = "manual_trailing_line" if country else ""

    if not country and seller_name:
        alias_pattern = "|".join(sorted((re.escape(x) for x in SELLER_COUNTRY_ALIASES), key=len, reverse=True))
        suffix = re.search(rf"\s*(?:\||/|\[|\()\s*({alias_pattern})\s*[\])]?\s*$", seller_name, re.I)
        if suffix:
            country, code = normalize_seller_country(suffix.group(1))
            if country:
                source = "seller_delimited_suffix"
                seller_name = seller_name[:suffix.start()].strip(" [](){}:;|/")

    return {
        "seller_name": seller_name,
        "seller_location": seller_location,
        "seller_country": country,
        "seller_country_code": code,
        "seller_country_source": source,
    }


def parse_product_text(raw_text: str, asin_hint: str = "") -> dict[str, Any]:
    text = (raw_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    asin_match = ASIN_RE.search((asin_hint + "\n" + text).upper())
    asin = asin_match.group(0).upper() if asin_match else asin_hint.upper().strip()

    def field(label: str) -> str:
        return first_value_after_label(text, label)

    brand = field("Brand")
    material = field("Material")
    item_weight = field("Item Weight") or field("Weight")
    connector_type = field("Connector Type") or field("Connector")
    fulfillment = field("Fulfillment")
    seller_identity = parse_seller_identity(text)
    seller_count = first_metric_number(text, "Sellers") or first_number(r"Sellers?\s*:\s*([0-9]+)", text)
    if fulfillment:
        seller_inline = re.search(r"([A-Z]{3,4})\s*Sellers?\s*:\s*([0-9]+)", fulfillment, re.I)
        if seller_inline:
            fulfillment = seller_inline.group(1).upper()
            seller_count = number(seller_inline.group(2))
    elif "FBA" in text.upper():
        fulfillment = "FBA"
    elif "FBM" in text.upper():
        fulfillment = "FBM"

    fba_fees = first_metric_number(text, "FBA Fees")
    gross_margin = first_metric_number(text, "Gross Margin")
    variation_count = first_metric_number(text, "Variations")
    variation_sold_30d = field("Variation Sold(30 days)") or field("Variation Sold")
    delivery_days = first_number(r"Delivery\s*:\s*([0-9]+)\s*days?", text)
    prime_delivery_days = first_number(r"Prime Delivery\s*:\s*([0-9]+)\s*days?", text)
    size = field("Size")
    color = field("Color")
    product_weight = field("Product Weight") or item_weight
    product_dimensions = field("Product Dimension") or field("Product Dimensions")
    package_weight = field("Package Weight")
    package_dimensions = field("Package Dimensions")
    launch_raw = field("Launch Date")
    launch_date = first_text_match(r"(20\d{2}-\d{2}-\d{2})", launch_raw or text) or ""
    days_live = first_number(r"Launch Date\s*:\s*20\d{2}-\d{2}-\d{2}\s*\(([0-9,]+)\s*days?\)", text)
    total_keywords = first_metric_number(text, "Total Keywords")
    organic_keywords = first_metric_number(text, "Organic Keywords")
    ppc_keywords = first_metric_number(text, "PPC Keywords")
    keyword_distribution = first_metric_number(text, "Keyword Distribution")

    title = ""
    if asin:
        before_asin = re.split(rf"\b{re.escape(asin)}\b", text, maxsplit=1, flags=re.I)[0]
        before_lines = [
            re.sub(r"\s+", " ", ASIN_RE.sub("", line)).strip(" ;?,-")
            for line in before_asin.splitlines()
            if line.strip()
        ]
        before_lines = [
            line for line in before_lines
            if len(line) > 12 and re.search(r"[A-Za-z]{3,}", line) and not re.search(r"^(ASIN|Hide|My List|BSR|Price|Rating|Launch Date)\b", line, re.I)
        ]
        if before_lines:
            title = before_lines[-1]
        title_match = re.search(
            rf"{asin}\s*[;?,?:\-\s]*\s*(.+?)(?:\n\s*(?:Brand|Material|About this item)\b|[;?]\s*(?:Brand|Material)\b|$)",
            text,
            re.I | re.S,
        )
        if title_match and not title:
            title = title_match.group(1).strip()
    if not title:
        bad_title_words = [
            "weight", "dimension", "size", "price", "sales", "revenue", "rating", "review",
            "keyword distribution", "total keywords", "organic keywords", "ppc keywords",
            "gross margin", "fba fees", "fulfillment", "seller", "my list", "variation",
            "delivery", "launch date", "hide",
            "pounds", "inches", "商品重量", "商品尺寸", "包装重量", "包装尺寸", "销售额", "销量", "评分", "价格",
        ]
        for line in text.splitlines():
            candidate = ASIN_RE.sub("", line).strip(" ;?,-")
            lower_candidate = candidate.lower()
            if any(word.lower() in lower_candidate for word in bad_title_words):
                continue
            if len(candidate) > 12 and re.search(r"[A-Za-z]{3,}", candidate) and not candidate.startswith("#") and candidate.lower() not in {"hide", "my list"}:
                title = candidate
                break
    title = re.sub(r"\s+", " ", title).strip(" ;?,-")

    about = ""
    about_match = re.search(r"About this item\s*(.+)", text, re.I | re.S)
    if about_match:
        about = re.sub(r"\n{2,}", "\n", about_match.group(1).strip())

    part_section = ""
    part_match = re.search(r"(?:Replace Part Number|Replacement Part Number|Part Number)\s*[:?]?\s*(.+)", text, re.I | re.S)
    if part_match:
        part_section = part_match.group(1)
    part_numbers = re.findall(r"\b[A-Z]?[0-9][A-Z0-9\-]{2,}\b", part_section.upper()) if part_section else []
    replace_part_numbers = " | ".join(dict.fromkeys(part_numbers))

    years = re.findall(r"\b(?:19|20)\d{2}\s*(?:-|~|to)\s*(?:19|20)\d{2}\b", text, re.I)
    fitment_years = " | ".join(dict.fromkeys(re.sub(r"\s+", "", y) for y in years))
    fitment_models = ""
    fitment_context = first_value_after_label(text, "Compatibility") or first_value_after_label(text, "Compatible With") or first_value_after_label(text, "Fits")
    if fitment_context:
        fitment_context = re.split(r"\b(?:Features|Customer Supports|Easy to Install|Package Includes)\b", fitment_context, maxsplit=1, flags=re.I)[0]
        if re.search(r"\b(?:Silverado|Sierra|Suburban|Tahoe|Yukon|Escalade|Avalanche|GMC|Chevy|Chevrolet|Cadillac)\b", fitment_context, re.I):
            fitment_models = re.sub(r"\s+", " ", fitment_context).strip(" ;?,-")

    lane = ""
    title_lower = title.lower()
    if "spark plug" in title_lower or "ignition wire" in title_lower:
        lane = "Ignition / Spark Plug Wires"
    elif "shifter" in title_lower or "shift" in title_lower:
        lane = "Shifter"
    elif "light" in title_lower or "bulb" in title_lower:
        lane = "Lighting"
    elif "radiator" in title_lower or "cooling" in title_lower:
        lane = "Cooling / Radiator"

    bsr_numbers: list[float] = []
    bsr_pairs = [(number(m.group(1)), m.group(2).strip()) for m in re.finditer(r"#\s*([0-9]{1,3}(?:,[0-9]{3})*|[0-9]{1,7})\s+in\s+([^\n]+)", text, re.I)]
    bsr_pairs = [(v, c) for v, c in bsr_pairs if v is not None]
    if bsr_pairs:
        bsr_numbers = [v for v, _c in bsr_pairs]
        large_bsr = next((v for v, c in bsr_pairs if c.lower().strip() == "automotive"), bsr_pairs[0][0])
        small_bsr = next((v for v, c in bsr_pairs if c.lower().strip() != "automotive"), bsr_pairs[-1][0])
    else:
        bsr_numbers = [number(x) for x in re.findall(r"#\s*([0-9]{1,3}(?:,[0-9]{3})*|[0-9]{1,7})", text)]
        bsr_numbers = [v for v in bsr_numbers if v is not None]
        if not bsr_numbers:
            bsr = first_number(r"\bBSR\s*:\s*([0-9]{1,3}(?:,[0-9]{3})*|[0-9]{1,7})", text)
            bsr_numbers = [bsr] if bsr is not None else []
        large_bsr = max(bsr_numbers) if bsr_numbers else None
        small_bsr = min(bsr_numbers) if bsr_numbers else None
    monthly_sales = first_metric_number(text, "Sales Graph")
    if monthly_sales is None:
        monthly_sales = first_number(r"Units Sold\)\s*:\s*[0-9.]+\s*%\s*\(\s*([0-9]{1,3}(?:,[0-9]{3})*|[0-9]{1,6})\s*\)", text)
    if monthly_sales is None:
        monthly_sales = first_number(r"Past\s+30-Day[^:\n]*:\s*[0-9.]+\s*%\s*\(\s*([0-9]{1,3}(?:,[0-9]{3})*|[0-9]{1,6})\s*\)", text)
    sales_numbers = [number(x) for x in re.findall(r"30.{0,25}?([0-9]{1,3}(?:,[0-9]{3})*|[0-9]{1,6})\+?", text, re.I)]
    sales_numbers = [v for v in sales_numbers if v is not None and v not in bsr_numbers]
    if monthly_sales is None:
        monthly_sales = max(sales_numbers) if sales_numbers else None
    monthly_revenue = first_metric_number(text, "Revenue")
    price = first_metric_number(text, "Price")
    explicit_price = first_number(r"\bPrice\s*:\s*\$?\s*([0-9]{1,4}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)", text)
    if explicit_price is not None:
        price = explicit_price
    revenue_values = [number(x) for x in re.findall(r"\$\s*([0-9]{1,4}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)", text)]
    revenue_values = [v for v in revenue_values if v is not None]
    if monthly_revenue is None:
        monthly_revenue = max(revenue_values) if revenue_values else None
    if price is None:
        price = next((v for v in revenue_values if 2 <= v <= 1000 and v not in [monthly_revenue, fba_fees]), None)
    if monthly_revenue == price and monthly_sales is not None and price is not None:
        monthly_revenue = round(price * monthly_sales, 2)
    rating_avg = first_metric_number(text, "Rating")
    if rating_avg is None:
        rating_avg = first_number(r"Rating\s*:\s*\n?\s*([0-5](?:\.[0-9])?)", text)
    if rating_avg is None:
        rating_avg = first_number(r"Num\.\s*of\s*Ratings\s*:\s*[0-9,]+\s*\(\s*([0-5](?:\.[0-9])?)\s*\)", text)
    rating_count = first_number(r"Rating\s*:\s*\n?\s*[0-5](?:\.[0-9])?\s*\(([0-9,]+)\)", text)
    if rating_count is None:
        rating_count = first_number(r"Num\.\s*of\s*Ratings\s*:\s*([0-9,]+)", text)
    gross_profit_per_unit = round(price * gross_margin / 100, 2) if price is not None and gross_margin is not None else None
    estimated_fba_profit_per_unit = round(gross_profit_per_unit - fba_fees, 2) if gross_profit_per_unit is not None and fba_fees is not None else gross_profit_per_unit
    estimated_monthly_profit = round(estimated_fba_profit_per_unit * monthly_sales, 2) if estimated_fba_profit_per_unit is not None and monthly_sales is not None else None
    profit_estimates = estimate_profit_model(price, fba_fees, monthly_sales, package_weight)

    return {
        "asin": asin,
        "title": title,
        "brand": brand,
        "material": material,
        "item_weight": item_weight,
        "connector_type": connector_type,
        "fitment_years": fitment_years,
        "fitment_models": fitment_models,
        "replace_part_numbers": replace_part_numbers,
        "about_items": about,
        "fulfillment": fulfillment,
        **seller_identity,
        "seller_count": seller_count,
        "fba_fees": fba_fees,
        "gross_margin": gross_margin,
        "variation_count": variation_count,
        "variation_sold_30d": variation_sold_30d,
        "delivery_days": delivery_days,
        "prime_delivery_days": prime_delivery_days,
        "size": size,
        "color": color,
        "product_weight": product_weight,
        "product_dimensions": product_dimensions,
        "package_weight": package_weight,
        "package_dimensions": package_dimensions,
        "launch_date": launch_date,
        "days_live": days_live,
        "total_keywords": total_keywords,
        "organic_keywords": organic_keywords,
        "ppc_keywords": ppc_keywords,
        "keyword_distribution": keyword_distribution,
        "price": price,
        "rating_avg": rating_avg,
        "rating_count": rating_count,
        "gross_profit_per_unit": gross_profit_per_unit,
        "estimated_fba_profit_per_unit": estimated_fba_profit_per_unit,
        "estimated_monthly_profit": estimated_monthly_profit,
        **profit_estimates,
        "raw_text": text,
        "modification_lane": lane,
        "monthly_sales": monthly_sales,
        "monthly_revenue": monthly_revenue,
        "small_bsr": small_bsr,
        "large_bsr": large_bsr,
    }


def normalize_fitment_clause(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").replace("Fitr", "Fits")).strip()


def clause_engine_code(clause: str) -> str:
    engines = re.findall(r"\b[0-9]\.[0-9]\s*L\b", clause, re.I)
    engines = [re.sub(r"\s+", "", e).upper().replace("L", "L") for e in engines]
    if not engines:
        return ""
    suffix = " V8" if re.search(r"\bV8\b", clause, re.I) else ""
    return "/".join(dict.fromkeys(engines)) + suffix


def clause_year_range(clause: str) -> tuple[int | None, int | None]:
    return split_year_range(clause)


def slash_variant_models(base: str, tail: str) -> list[str]:
    clean = re.split(r"\bwith\b|\bEngine\b|\(", tail, maxsplit=1, flags=re.I)[0]
    clean = re.sub(r"\b(?:Fits?|Replacement|Compatible|For)\b", " ", clean, flags=re.I)
    pieces = re.split(r"\s*/\s*|\s*,\s*|\s+and\s+", clean)
    models: list[str] = []
    for piece in pieces:
        token = re.sub(r"\s+", " ", piece).strip(" ;:-")
        token = re.sub(r"^(?:GMC|Chevrolet|Chevy|Cadillac)\s+", "", token, flags=re.I).strip()
        if not token:
            continue
        if re.search(rf"\b{re.escape(base)}\b", token, re.I):
            model = token
        else:
            model = f"{base} {token}".strip()
        model = re.sub(r"\s+", " ", model).strip()
        if len(model) >= len(base) and model.lower() not in {m.lower() for m in models}:
            models.append(model)
    return models or [base]


def bullet_fitment_entries(raw_text: str) -> list[dict[str, Any]]:
    clauses = [normalize_fitment_clause(x) for x in re.split(r"[;\n。]+", str(raw_text or "")) if normalize_fitment_clause(x)]
    entries: list[dict[str, Any]] = []

    def add_entry(brand: str, model: str, clause: str) -> None:
        year_start, year_end = clause_year_range(clause)
        engine_code = clause_engine_code(clause)
        if not (brand and model and (year_start or year_end)):
            return
        entry = {
            "brand": "Chevrolet" if brand.lower() in {"chevy", "chevrolet"} else brand,
            "model": re.sub(r"\s+", " ", model).strip(),
            "year_start": year_start,
            "year_end": year_end,
            "engine_code": engine_code,
            "vehicle_type": "Automotive",
            "fitment_confidence": "High" if engine_code else "Medium",
            "fitment_source": "SellerSprite Bullet Points",
            "verified_status": "Unverified",
            "fitment_note": "Auto parsed from pasted Bullet Points. Please verify against the Amazon listing before final approval.",
        }
        key = (entry["brand"].lower(), entry["model"].lower(), entry.get("year_start"), entry.get("year_end"), entry.get("engine_code", "").lower())
        if not any((x["brand"].lower(), x["model"].lower(), x.get("year_start"), x.get("year_end"), x.get("engine_code", "").lower()) == key for x in entries):
            entries.append(entry)

    for clause in clauses:
        if re.search(r"\bSilverado\b", clause, re.I):
            match = re.search(r"\bSilverado\b(.+)", clause, re.I)
            for model in slash_variant_models("Silverado", match.group(1) if match else ""):
                add_entry("Chevrolet", model, clause)
        if re.search(r"\bSuburban\b", clause, re.I):
            match = re.search(r"\bSuburban\b(.+)", clause, re.I)
            for model in slash_variant_models("Suburban", match.group(1) if match else ""):
                add_entry("Chevrolet", model, clause)
        if re.search(r"\bAvalanche\b", clause, re.I):
            match = re.search(r"\bAvalanche\b(.+)", clause, re.I)
            for model in slash_variant_models("Avalanche", match.group(1) if match else ""):
                add_entry("Chevrolet", model, clause)
        if re.search(r"\bTahoe\b", clause, re.I):
            add_entry("Chevrolet", "Tahoe", clause)
        if re.search(r"\bGMC\b|\bSierra\b|\bYukon\b", clause, re.I):
            if re.search(r"\bSierra\b", clause, re.I):
                match = re.search(r"\bSierra\b(.+)", clause, re.I)
                for model in slash_variant_models("Sierra", match.group(1) if match else ""):
                    add_entry("GMC", model, clause)
            if re.search(r"\bYukon\b", clause, re.I):
                match = re.search(r"\bYukon\b(.+)", clause, re.I)
                for model in slash_variant_models("Yukon", match.group(1) if match else ""):
                    add_entry("GMC", model, clause)
        if re.search(r"\bCadillac\b|\bEscalade\b", clause, re.I):
            add_entry("Cadillac", "Escalade", clause)
    return entries


def auto_link_text_fitments(asin: str, raw_text: str) -> dict[str, Any]:
    asin = str(asin or "").upper().strip()
    if not asin:
        return {"created": 0, "matched": 0, "entries": []}
    entries = bullet_fitment_entries(raw_text)
    created = 0
    linked = 0
    with db() as conn:
        for entry in entries:
            vehicle_id = find_or_create_vehicle(entry)
            if not vehicle_id:
                continue
            linked += 1
            exists = conn.execute(
                "select id from asin_fitments where upper(asin)=? and vehicle_id=? limit 1",
                (asin, vehicle_id),
            ).fetchone()
            if exists:
                continue
            vehicle = conn.execute("select * from vehicles where id=?", (vehicle_id,)).fetchone()
            conn.execute(
                """
                insert into asin_fitments(
                    asin,vehicle_id,brand,model,generation,chassis_code,year_start,year_end,
                    engine_code,trim,fitment_confidence,fitment_source,fitment_note,verified_status,created_at,updated_at
                ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    asin,
                    vehicle_id,
                    str(vehicle["brand"] or entry.get("brand") or "").strip(),
                    str(vehicle["model"] or entry.get("model") or "").strip(),
                    str(vehicle["generation"] or entry.get("generation") or "").strip(),
                    str(vehicle["chassis_code"] or entry.get("chassis_code") or "").strip(),
                    vehicle["year_start"] if vehicle["year_start"] is not None else entry.get("year_start"),
                    vehicle["year_end"] if vehicle["year_end"] is not None else entry.get("year_end"),
                    str(vehicle["engine_code"] or entry.get("engine_code") or "").strip(),
                    "",
                    str(entry.get("fitment_confidence") or "Medium").strip(),
                    str(entry.get("fitment_source") or "SellerSprite Bullet Points").strip(),
                    str(entry.get("fitment_note") or "").strip(),
                    str(entry.get("verified_status") or "Unverified").strip(),
                    now(),
                    now(),
                ),
            )
            created += 1
    return {"created": created, "matched": linked, "entries": entries}


def bullet_platform_entries(raw_text: str) -> list[dict[str, Any]]:
    text = normalize_fitment_clause(raw_text)
    lower = text.lower()
    has_gm_brand = bool(re.search(r"\b(gmc|chevy|chevrolet|chevro\.?let)\b", lower, re.I))
    has_model = bool(re.search(r"\b(silverado|sierra|suburban|tahoe|yukon|escalade|avalanche)\b", lower, re.I))
    year_start, year_end = split_year_range(text)
    if not year_start and not year_end:
        years = [int(x) for x in re.findall(r"\b(?:19|20)\d{2}\b", text)]
        if years:
            year_start, year_end = min(years), max(years)
    engine_code = clause_engine_code(text)
    if not (has_gm_brand and not has_model and year_start and year_end and engine_code):
        return []
    return [
        {
            "platform_name": f"GM Chevrolet/GMC V8 {year_start}-{year_end} {engine_code}",
            "platform_type": "Generic Fitment Clue",
            "fitment_confidence": "Review",
            "fitment_source": "SellerSprite Bullet Points",
            "verified_status": "Needs Review",
            "fitment_note": (
                "Auto parsed from generic compatibility text. Brand/year/engine are present, "
                "but no exact model is listed; verify with Amazon Garage or listing details before assigning vehicles."
            ),
        }
    ]


VEHICLE_MAKE_ALIASES = {
    "Honda": r"\bHonda\b",
    "Toyota": r"\bToyota\b",
    "Chevrolet": r"\bChevrolet\b|\bChevy\b",
    "GMC": r"\bGMC\b",
    "Cadillac": r"\bCadillac\b",
    "Ford": r"\bFord\b",
    "Dodge": r"\bDodge\b|\bRam\b",
    "Jeep": r"\bJeep\b",
    "Nissan": r"\bNissan\b",
    "BMW": r"\bBMW\b",
}

VEHICLE_MODEL_NAMES = [
    "Silverado", "Sierra", "Tacoma", "Civic", "Accord", "Camry", "Corolla", "Tundra", "4Runner",
    "F-150", "F150", "Mustang", "Camaro", "Corvette", "Tahoe", "Suburban", "Yukon", "Escalade",
    "Avalanche", "Ram", "Charger", "Challenger", "Wrangler", "Cherokee", "Altima", "Sentra",
]

ENGINE_PLATFORM_PATTERN = re.compile(
    r"\b(?:SBC|BBC|LS[0-9A-Z]*|LT[0-9A-Z]*|HEI|D15|D16|B16|B18|K20|K24|JDM|VTEC|"
    r"[1-9]\.[0-9]\s*L|7\.3\s*L|6\.7\s*L|5\.9\s*L|Powerstroke|Cummins|Hemi|V6|V8)\b",
    re.I,
)

UNIVERSAL_FITMENT_PATTERN = re.compile(
    r"\b(?:universal|all cars|all vehicles|most vehicles|adjustable|cut to fit|"
    r"2\.5\s*inch|3\s*inch|3\.0\s*inch|4\s*inch|2\.5\"|3\"|4\")\b",
    re.I,
)

BRAND_PRODUCT_GUARD_PATTERN = re.compile(
    r"\b(?:Optima\s+(?:Battery|Batteries|RedTop|YellowTop|BlueTop)|K&N|AEM|Spectre|Mishimoto|"
    r"Rough\s+Country|Dorman|MOOSUN|GESEXI|KAX|DNA\s+Motoring|Edelbrock)\b",
    re.I,
)

OPTIMA_VEHICLE_CONTEXT_PATTERN = re.compile(
    r"\b(?:Kia\s+Optima|for\s+Optima|Optima\s+(?:Sedan|2\.4L|2\.0L)|(?:19|20)\d{2}\s*-\s*(?:19|20)\d{2}\s+Optima)\b",
    re.I,
)

SBC_PATTERN = re.compile(
    r"\b(?:Edelbrock\s+2701|Small\s+Block\s+(?:Chevy|Chevrolet)|SBC|262\s*[-\s]*400\s*cid|1955\s*[-\s]*1986)\b",
    re.I,
)


def brand_product_guard(text: str) -> dict[str, Any]:
    matches = [m.group(0) for m in BRAND_PRODUCT_GUARD_PATTERN.finditer(text or "")]
    if not matches:
        return {"blocked": False, "matches": []}
    if any(str(x).lower().startswith("optima") for x in matches) and OPTIMA_VEHICLE_CONTEXT_PATTERN.search(text or ""):
        return {"blocked": False, "matches": matches, "vehicle_context": True}
    return {"blocked": True, "matches": list(dict.fromkeys(matches))}


def engine_platform_detection(text: str) -> dict[str, Any]:
    clean = text or ""
    if SBC_PATTERN.search(clean):
        return {
            "matched": True,
            "engine_platform": "Small Block Chevrolet / SBC",
            "displacement": "262-400 cid",
            "year_scope": "1955-1986",
            "confidence": 88,
            "reason": "Edelbrock 2701 / Small Block Chevy / SBC / 262-400 cid / 1955-1986 engine-platform context detected.",
            "note": "Specific vehicle fitment must be confirmed against SBC 262-400 cid usage and compatible cylinder-head type.",
        }
    engine_tokens = candidate_engine_entries(clean)
    if engine_tokens:
        return {
            "matched": True,
            "engine_platform": " / ".join(engine_tokens[:4]),
            "displacement": "",
            "year_scope": "",
            "confidence": 68,
            "reason": "Engine or platform tokens detected without enough confirmed vehicle context.",
            "note": "",
        }
    return {"matched": False}


def fitment_evidence_text(*parts: Any) -> str:
    text = " ".join(str(part or "") for part in parts if part not in [None, ""])
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"\s+", " ", text).strip()


def find_year_ranges(text: str) -> list[dict[str, int]]:
    ranges: list[dict[str, int]] = []
    for match in re.finditer(r"\b((?:19|20)\d{2})\s*(?:-|to|through|~|–|—)\s*((?:19|20)\d{2})\b", text, re.I):
        start = int(match.group(1))
        end = int(match.group(2))
        if 1950 <= start <= 2035 and 1950 <= end <= 2035:
            ranges.append({"year_start": min(start, end), "year_end": max(start, end)})
    years = [int(x) for x in re.findall(r"\b(?:19|20)\d{2}\b", text)]
    if len(years) >= 2 and not ranges:
        ranges.append({"year_start": min(years), "year_end": max(years)})
    elif len(years) == 1 and not ranges:
        ranges.append({"year_start": years[0], "year_end": years[0]})
    unique: list[dict[str, int]] = []
    seen = set()
    for item in ranges:
        key = (item["year_start"], item["year_end"])
        if key not in seen:
            unique.append(item)
            seen.add(key)
    return unique[:5]


def detect_vehicle_make_near(text: str, model: str) -> str:
    model_match = re.search(rf"\b{re.escape(model)}\b", text, re.I)
    window = text
    if model_match:
        start = max(0, model_match.start() - 80)
        end = min(len(text), model_match.end() + 80)
        window = text[start:end]
    for make, pattern in VEHICLE_MAKE_ALIASES.items():
        if re.search(pattern, window, re.I):
            return make
    if model in {"Silverado", "Tahoe", "Suburban", "Avalanche", "Camaro", "Corvette"}:
        return "Chevrolet"
    if model in {"Sierra", "Yukon"}:
        return "GMC"
    if model == "Escalade":
        return "Cadillac"
    return ""


def candidate_vehicle_entries(text: str) -> list[dict[str, Any]]:
    year_ranges = find_year_ranges(text)
    if not year_ranges:
        return []
    entries: list[dict[str, Any]] = []
    lower_text = text.lower()
    guard = brand_product_guard(text)

    def model_is_safe_match(model: str, make: str, normalized_model: str) -> bool:
        model_text = str(model or "").strip()
        normalized = str(normalized_model or "").strip().lower()
        make_text = str(make or "").strip()
        generic_models = {
            "fit", "frontier", "range", "focus", "pilot", "passport", "element", "edge", "escape",
            "journey", "quest", "fusion", "legacy", "sonic", "spark", "bolt", "volt", "leaf",
        }
        if normalized in generic_models:
            return bool(make_text and re.search(rf"\b{re.escape(make_text)}\b", text, re.I))
        if re.fullmatch(r"\d{2,4}", normalized):
            return bool(make_text and re.search(rf"\b{re.escape(make_text)}\b", text, re.I))
        if normalized == "optima" and not OPTIMA_VEHICLE_CONTEXT_PATTERN.search(text):
            return False
        if guard.get("blocked") and any(normalized in str(item).lower() for item in guard.get("matches", [])):
            return False
        if len(normalized) <= 3 and not re.search(rf"\b{re.escape(make_text)}\b", text, re.I):
            return False
        return True

    def add_entry(brand: str, model: str, year_range: dict[str, int], source: str) -> None:
        entry = {
            "brand": brand,
            "model": "F-150" if model == "F150" else model,
            "year_start": year_range["year_start"],
            "year_end": year_range["year_end"],
            "candidate_source": source,
        }
        key = (entry["brand"].lower(), entry["model"].lower(), entry["year_start"], entry["year_end"])
        if not any((x.get("brand", "").lower(), x.get("model", "").lower(), x.get("year_start"), x.get("year_end")) == key for x in entries):
            entries.append(entry)

    for year_range in year_ranges[:2]:
        parc_rows = query(
            """
            select make, model, normalized_model, sum(coalesce(vio,0)) as vio
            from vehicle_parc_reference
            where year between ? and ?
            group by make, model, normalized_model
            order by vio desc
            """,
            (year_range["year_start"], min(year_range["year_end"], year_range["year_start"] + 12)),
        )
        for row in parc_rows:
            model = str(row.get("model") or "").strip()
            normalized_model = str(row.get("normalized_model") or "").strip()
            if len(model) < 3:
                continue
            pattern = rf"(?<![a-z0-9]){re.escape(normalized_model)}(?![a-z0-9])"
            if re.search(pattern, lower_text, re.I):
                make = detect_vehicle_make_near(text, model) or str(row.get("make") or "").strip()
                if not model_is_safe_match(model, make, normalized_model):
                    continue
                add_entry(make, model, year_range, "vehicle_parc_reference")
                if len(entries) >= 20:
                    break
        if len(entries) >= 20:
            break

    for model in VEHICLE_MODEL_NAMES:
        if not re.search(rf"\b{re.escape(model)}\b", text, re.I):
            continue
        make = detect_vehicle_make_near(text, model)
        for year_range in year_ranges[:2]:
            add_entry(make, model, year_range, "built_in_rule")
    return entries[:12]


def candidate_engine_entries(text: str) -> list[str]:
    engines = [re.sub(r"\s+", "", x.upper()) for x in ENGINE_PLATFORM_PATTERN.findall(text)]
    normalized: list[str] = []
    for item in engines:
        item = item.replace("POWERSTROKE", "Powerstroke").replace("CUMMINS", "Cummins").replace("HEMI", "Hemi")
        if item not in normalized:
            normalized.append(item)
    return normalized[:16]


def fitment_type_suggestion(*parts: Any) -> dict[str, Any]:
    text = fitment_evidence_text(*parts)
    engine_info = engine_platform_detection(text)
    guard = brand_product_guard(text)
    vehicles = candidate_vehicle_entries(text)
    for vehicle in vehicles:
        parc = vehicle_parc_match(
            vehicle.get("brand"),
            vehicle.get("model"),
            vehicle.get("year_start"),
            vehicle.get("year_end"),
        )
        vehicle["parc_match"] = parc
        vehicle["parc_vio_usa"] = parc.get("vio_usa")
        vehicle["parc_vio_total"] = parc.get("vio_total")
        vehicle["parc_top_engines"] = parc.get("engines", [])
        vehicle["status"] = "matched_reference" if parc.get("matched") else "unmatched_external_fitment"
    engines = candidate_engine_entries(text)
    universal = bool(UNIVERSAL_FITMENT_PATTERN.search(text))
    reasons: list[str] = []
    fitment_type = "unknown"
    confidence = 25
    extra: dict[str, Any] = {}

    if engine_info.get("matched") and engine_info.get("engine_platform") == "Small Block Chevrolet / SBC":
        fitment_type = "engine_platform"
        confidence = int(engine_info.get("confidence") or 88)
        reasons.append(str(engine_info.get("reason") or "Engine platform context detected."))
        extra.update({
            "engine_platform": engine_info.get("engine_platform"),
            "displacement": engine_info.get("displacement", ""),
            "year_scope": engine_info.get("year_scope", ""),
            "engine_note": engine_info.get("note", ""),
        })
    elif guard.get("blocked"):
        fitment_type = "brand_or_product_term"
        confidence = 78
        reasons.append("{terms} appears to be a brand/product term, not vehicle model.".format(
            terms=", ".join(guard.get("matches") or [])
        ))
        vehicles = []
    elif vehicles:
        fitment_type = "vehicle_specific"
        confidence = 85 if any(v.get("brand") for v in vehicles) else 72
        reasons.append("Text contains a year range and a clear vehicle model context.")
        if any((vehicle.get("parc_match") or {}).get("matched") for vehicle in vehicles):
            reasons.append("Matched to Vehicle Master Reference; still requires manual confirmation.")
        else:
            reasons.append("External vehicle text was extracted, but no Vehicle Master Reference match was found.")
    elif engine_info.get("matched") or engines:
        fitment_type = "engine_platform"
        confidence = int(engine_info.get("confidence") or 68)
        reasons.append(str(engine_info.get("reason") or "Text contains engine/platform terms without a clear vehicle model."))
        extra.update({
            "engine_platform": engine_info.get("engine_platform") or " / ".join(engines[:4]),
            "displacement": engine_info.get("displacement", ""),
            "year_scope": engine_info.get("year_scope", ""),
            "engine_note": engine_info.get("note", ""),
        })
    elif universal:
        fitment_type = "universal"
        confidence = 62
        reasons.append("Text contains universal/all-cars/size/adjustable fitment signals.")
    else:
        reasons.append("No stable vehicle, engine-platform, or universal fitment signal was detected.")

    if universal and fitment_type != "universal":
        reasons.append("Universal fitment wording is also present; manual review is required.")
        confidence = max(45, confidence - 12)
    if engines and fitment_type == "vehicle_specific":
        reasons.append("Engine/platform terms were also detected and should be kept as supporting evidence.")

    result = {
        "fitment_type": fitment_type,
        "candidate_vehicles": vehicles,
        "candidate_engines": engines,
        "confidence": confidence,
        "reasons": reasons,
        "evidence_text": text[:1200],
        "write_policy": "manual_confirm_required",
    }
    result.update(extra)
    return result

def auto_link_verified_parc_fitment(asin: str, suggestion: dict[str, Any]) -> dict[str, Any]:
    asin = str(asin or "").upper().strip()
    vehicles = suggestion.get("candidate_vehicles") or []
    return {
        "created": 0,
        "matched": len(vehicles),
        "reason": "auto_write_disabled_fitment_evidence_only",
        "status": "suggested",
    }
    if not asin or suggestion.get("fitment_type") != "vehicle_specific":
        return {"created": 0, "matched": 0, "reason": "not_vehicle_specific"}
    if len(vehicles) != 1 or int_value(suggestion.get("confidence")) < 80:
        return {"created": 0, "matched": len(vehicles), "reason": "requires_manual_choice"}
    vehicle = vehicles[0]
    parc = vehicle.get("parc_match") or {}
    if not parc.get("matched") or parc.get("match_level") != "exact_model":
        return {"created": 0, "matched": len(vehicles), "reason": "no_exact_parc_match"}
    note = (
        "Auto linked from ASIN fitment suggestion after exact vehicle parc reference match. "
        f"USA VIO={parc.get('vio_usa')}; total VIO={parc.get('vio_total')}; "
        f"top engines={'; '.join(str(x.get('engine')) + ' ' + str(x.get('vio')) for x in parc.get('engines', [])[:3])}. "
        "Please verify trim/body style before relying on the fitment."
    )
    vehicle_id = find_or_create_vehicle({
        "brand": vehicle.get("brand"),
        "model": vehicle.get("model"),
        "year_start": vehicle.get("year_start"),
        "year_end": vehicle.get("year_end"),
        "vehicle_type": "Automotive",
        "fitment_note": note,
    })
    if not vehicle_id:
        return {"created": 0, "matched": 1, "reason": "vehicle_create_failed"}
    created = 0
    with db() as conn:
        exists = conn.execute(
            "select id from asin_fitments where upper(asin)=? and vehicle_id=? limit 1",
            (asin, vehicle_id),
        ).fetchone()
        if not exists:
            db_vehicle = conn.execute("select * from vehicles where id=?", (vehicle_id,)).fetchone()
            conn.execute(
                """
                insert into asin_fitments(
                    asin,vehicle_id,brand,model,generation,chassis_code,year_start,year_end,
                    engine_code,trim,fitment_confidence,fitment_source,fitment_note,verified_status,created_at,updated_at
                ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    asin,
                    vehicle_id,
                    str(db_vehicle["brand"] or vehicle.get("brand") or "").strip(),
                    str(db_vehicle["model"] or vehicle.get("model") or "").strip(),
                    str(db_vehicle["generation"] or "").strip(),
                    str(db_vehicle["chassis_code"] or "").strip(),
                    db_vehicle["year_start"] if db_vehicle["year_start"] is not None else vehicle.get("year_start"),
                    db_vehicle["year_end"] if db_vehicle["year_end"] is not None else vehicle.get("year_end"),
                    str(db_vehicle["engine_code"] or "").strip(),
                    "",
                    "High",
                    "Vehicle Parc Exact Match",
                    note,
                    "Needs Review",
                    now(),
                    now(),
                ),
            )
            created = 1
    return {"created": created, "matched": 1, "vehicle_id": vehicle_id, "reason": "exact_parc_match"}


def save_fitment_evidence(asin: str, source_type: str, source_text: str, suggestion: dict[str, Any]) -> dict[str, Any]:
    asin = str(asin or "").upper().strip()
    if not asin:
        return {"written": 0}
    created = app_now = now()
    rows: list[tuple[Any, ...]] = []
    reason = "；".join(str(x) for x in suggestion.get("reasons") or [])
    source_preview = str(source_text or suggestion.get("evidence_text") or "")[:4000]
    vehicles = suggestion.get("candidate_vehicles") or []
    if vehicles:
        for vehicle in vehicles:
            parc = vehicle.get("parc_match") or {}
            status = "matched_reference" if parc.get("matched") else "unmatched_external_fitment"
            rows.append((
                asin,
                source_type,
                source_preview,
                suggestion.get("fitment_type"),
                vehicle.get("brand"),
                vehicle.get("model"),
                int_value(vehicle.get("year_start")),
                int_value(vehicle.get("year_end")),
                "",
                "",
                "",
                "",
                suggestion.get("confidence"),
                reason,
                status,
                None,
                vehicle.get("brand") if parc.get("matched") else "",
                vehicle.get("model") if parc.get("matched") else "",
                "-".join(str(x) for x in [vehicle.get("year_start"), vehicle.get("year_end")] if x not in [None, ""]),
                json.dumps(parc, ensure_ascii=False),
                json.dumps(suggestion, ensure_ascii=False),
                created,
                app_now,
            ))
    else:
        status = "universal" if suggestion.get("fitment_type") == "universal" else "suggested"
        rows.append((
            asin,
            source_type,
            source_preview,
            suggestion.get("fitment_type"),
            "",
            "",
            None,
            None,
            " / ".join(suggestion.get("candidate_engines") or []),
            suggestion.get("engine_platform", ""),
            suggestion.get("displacement", ""),
            suggestion.get("year_scope", ""),
            suggestion.get("confidence"),
            reason,
            status,
            None,
            "",
            "",
            "",
            "",
            json.dumps(suggestion, ensure_ascii=False),
            created,
            app_now,
        ))
    with db() as conn:
        conn.execute(
            """
            delete from fitment_evidence
            where upper(asin)=?
              and source_type=?
              and status in ('suggested','matched_reference','unmatched_external_fitment','universal')
            """,
            (asin, source_type),
        )
        conn.executemany(
            """
            insert into fitment_evidence(
                asin,source_type,source_text,fitment_type,extracted_make,extracted_model,
                extracted_year_start,extracted_year_end,extracted_engine,engine_platform,displacement,year_scope,
                confidence,reason,status,matched_vehicle_id,standard_make,standard_model,matched_years,
                population_data_json,suggestion_json,created_at,updated_at
            ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            rows,
        )
    return {"written": len(rows)}


def auto_link_text_platform_fitments(asin: str, raw_text: str) -> dict[str, Any]:
    asin = str(asin or "").upper().strip()
    if not asin:
        return {"created": 0, "matched": 0, "entries": []}
    entries = bullet_platform_entries(raw_text)
    created = 0
    matched = 0
    with db() as conn:
        for entry in entries:
            matched += 1
            exists = conn.execute(
                """
                select id from asin_platform_fitments
                where upper(asin)=? and platform_id is null
                  and lower(coalesce(platform_name,''))=lower(?)
                  and lower(coalesce(platform_type,''))=lower(?)
                limit 1
                """,
                (asin, entry["platform_name"], entry["platform_type"]),
            ).fetchone()
            if exists:
                continue
            conn.execute(
                """
                insert into asin_platform_fitments(
                    asin,platform_id,platform_name,platform_type,fitment_confidence,fitment_source,fitment_note,verified_status,created_at,updated_at
                ) values(?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    asin,
                    None,
                    entry["platform_name"],
                    entry["platform_type"],
                    entry["fitment_confidence"],
                    entry["fitment_source"],
                    entry["fitment_note"],
                    entry["verified_status"],
                    now(),
                    now(),
                ),
            )
            created += 1
    return {"created": created, "matched": matched, "entries": entries}


def save_text_entry(raw_text: str, asin_hint: str = "") -> dict[str, Any]:
    parsed = parse_product_text(raw_text, asin_hint)
    asin = parsed["asin"]
    if not asin:
        raise HTTPException(status_code=400, detail="ASIN is required in the input box, pasted text, or uploaded data")
    suggestion = fitment_type_suggestion(
        parsed.get("title"),
        parsed.get("brand"),
        parsed.get("about_items"),
        parsed.get("fitment_years"),
        parsed.get("fitment_models"),
        raw_text,
    )

    folder = UPLOAD_DIR / asin
    folder.mkdir(parents=True, exist_ok=True)
    source_ref = upload_rel_path(folder / "pasted_text")
    created_at = now()

    with db() as conn:
        conn.execute("delete from text_entries where upper(asin)=?", (asin,))
        text_fields = [
            "asin", "title", "brand", "material", "item_weight", "connector_type", "fitment_years", "fitment_models",
            "replace_part_numbers", "about_items", "fulfillment", "seller_name", "seller_location", "seller_country",
            "seller_country_code", "seller_country_source", "seller_count", "fba_fees", "gross_margin",
            "variation_count", "variation_sold_30d", "delivery_days", "prime_delivery_days", "size", "color",
            "product_weight", "product_dimensions", "package_weight", "package_dimensions", "launch_date", "days_live",
            "total_keywords", "organic_keywords", "ppc_keywords", "keyword_distribution", "price", "monthly_sales",
            "monthly_revenue", "small_bsr", "large_bsr", "rating_avg", "rating_count", "gross_profit_per_unit",
            "estimated_fba_profit_per_unit", "estimated_monthly_profit", "package_weight_kg", "purchase_cost_est",
            "packaging_cost_est", "first_leg_cost_est", "duty_cost_est", "referral_fee_est", "ad_cost_est",
            "true_profit_per_unit_est", "true_margin_est", "true_monthly_profit_est", "profit_model_note",
            "fitment_type", "fitment_suggestion_json", "raw_text", "source_file", "created_at",
        ]
        text_values = {
            **parsed,
            "asin": asin,
            "fitment_type": suggestion["fitment_type"],
            "fitment_suggestion_json": json.dumps(suggestion, ensure_ascii=False),
            "source_file": source_ref,
            "created_at": created_at,
        }
        conn.execute(
            f"""
            insert into text_entries({",".join(text_fields)})
            values({",".join(["?"] * len(text_fields))})
            """,
            [text_values.get(field) for field in text_fields],
        )
        conn.execute("delete from product_snapshots where source_file=? and source_sheet='pasted_text'", (source_ref,))
        conn.execute(
            """
            insert into product_snapshots(
                asin,title,brand,category_path,price,monthly_sales,monthly_revenue,
                small_bsr,large_bsr,rating_avg,rating_count,review_count,seller_count,
                days_live,source_file,source_sheet,imported_at
            ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                asin,
                parsed["title"],
                parsed["brand"],
                "",
                parsed.get("price"),
                parsed.get("monthly_sales"),
                parsed.get("monthly_revenue"),
                parsed.get("small_bsr"),
                parsed.get("large_bsr"),
                parsed.get("rating_avg"),
                parsed.get("rating_count"),
                parsed.get("rating_count"),
                parsed.get("seller_count"),
                parsed.get("days_live"),
                source_ref,
                "pasted_text",
                created_at,
            ),
        )
    evidence = save_fitment_evidence(asin, "pasted_text", raw_text, suggestion)
    auto_fitment = auto_link_verified_parc_fitment(asin, suggestion)
    parsed["fitment_type"] = suggestion["fitment_type"]
    parsed["fitment_suggestion"] = suggestion
    parsed["fitment_evidence"] = evidence
    parsed["auto_fitments"] = auto_fitment
    parsed["auto_platform_fitments"] = {"created": 0, "matched": 0, "entries": [], "disabled": True}
    return parsed


def save_upload(file: UploadFile) -> Path:
    if not file.filename:
        raise HTTPException(status_code=400, detail="empty file name")
    suffix = Path(file.filename).suffix.lower()
    temp_dir = UPLOAD_DIR / "_pending_archive"
    temp_dir.mkdir(parents=True, exist_ok=True)
    temp = temp_dir / Path(file.filename).name
    with temp.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    target_dir = folder_for_upload(temp)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / Path(file.filename).name
    if target.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = target_dir / f"{target.stem}_{stamp}{target.suffix}"
    shutil.move(str(temp), str(target))
    if temp_dir.exists() and not any(temp_dir.iterdir()):
        temp_dir.rmdir()
    with db() as conn:
        conn.execute(
            """
            insert into source_files(file_name, file_type, stored_path, size_bytes, imported_at)
            values(?,?,?,?,?)
            on conflict(file_name) do update set
                file_type=excluded.file_type,
                stored_path=excluded.stored_path,
                size_bytes=excluded.size_bytes,
                imported_at=excluded.imported_at
            """,
            (upload_rel_path(target), "excel" if suffix in EXCEL_EXTS else "screenshot" if suffix in IMAGE_EXTS else "other", str(target), target.stat().st_size, now()),
        )
    return target


def register_source_file(path: Path) -> None:
    suffix = path.suffix.lower()
    file_type = "excel" if suffix in EXCEL_EXTS else "screenshot" if suffix in IMAGE_EXTS else "other"
    with db() as conn:
        conn.execute(
            """
            insert into source_files(file_name, file_type, stored_path, size_bytes, imported_at)
            values(?,?,?,?,?)
            on conflict(file_name) do update set
                file_type=excluded.file_type,
                stored_path=excluded.stored_path,
                size_bytes=excluded.size_bytes,
                imported_at=excluded.imported_at
            """,
            (upload_rel_path(path), file_type, str(path), path.stat().st_size, now()),
        )


def import_excel(path: Path) -> dict[str, Any]:
    rows = {"product": 0, "sales": 0, "bsr": 0, "keyword": 0}
    imported_at = now()
    source_ref = upload_rel_path(path)
    asin_match = ASIN_RE.search((path.name + " " + path.stem).upper())
    asin_from_name = asin_match.group(0).upper() if asin_match else ""

    if is_category_market_report(path):
        rows["category"] = import_category_market_excel(path)
        return rows

    if is_bullet_points_report(path):
        rows["bullet_points"] = import_bullet_points_update(path)
        return rows

    if path.suffix.lower() == ".csv":
        sheets = {"CSV": pd.read_csv(path)}
    else:
        xl = pd.ExcelFile(path)
        sheets = {sheet: pd.read_excel(path, sheet_name=sheet) for sheet in xl.sheet_names if sheet.lower() not in NOTE_SHEETS}

    def norm_col(col: Any) -> str:
        return str(col or "").strip().lower()

    def pick_col(cols: list[str], *needles: str) -> str:
        for needle in needles:
            needle = needle.lower()
            for col in cols:
                if needle and needle in norm_col(col):
                    return col
        return ""

    def looks_period_col(df: pd.DataFrame, col: str) -> bool:
        vals = [str(v) for v in df[col].head(10).tolist() if str(v).strip() and str(v).lower() != "nan"]
        return any(re.search(r"20\d{2}(?:[-/]\d{1,2})?", v) for v in vals)

    def first_numeric_col(df: pd.DataFrame, exclude: set[str]) -> str:
        for col in df.columns:
            if col in exclude:
                continue
            vals = [number(v) for v in df[col].head(20).tolist()]
            if sum(v is not None for v in vals) >= 2:
                return col
        return ""

    with db() as conn:
        for sheet, raw in sheets.items():
            df = clean_cols(raw)
            if df.empty:
                continue
            cols = list(df.columns)
            sheet_text = str(sheet)
            sheet_norm = sheet_text.lower()
            is_compare_sheet = "compare" in sheet_norm or "\u5bf9\u6bd4" in sheet_text
            asin_col = pick_col(cols, "asin")
            sheet_match = ASIN_RE.search(str(sheet).upper())
            sheet_asin = asin_from_name or (sheet_match.group(0).upper() if sheet_match else "")

            bsr_cols = [c for c in cols if "bsr" in norm_col(c)]
            date_col = pick_col(cols, "date", "time", "\u65e5\u671f", "\u65f6\u95f4") or (cols[0] if cols and looks_period_col(df, cols[0]) else "")
            if (asin_col or sheet_asin) and date_col and bsr_cols:
                for _, r in df.iterrows():
                    asin = text_value(r, asin_col).upper() if asin_col else sheet_asin
                    observed = text_value(r, date_col)
                    large = num_value(r, bsr_cols[0])
                    small = num_value(r, bsr_cols[1]) if len(bsr_cols) > 1 else None
                    if asin and observed and (large is not None or small is not None):
                        conn.execute(
                            "insert into bsr_history(asin,observed_at,bsr_automotive,bsr_subcategory,source_file,source_sheet,imported_at) values(?,?,?,?,?,?,?)",
                            (asin, observed, large, small, source_ref, sheet, imported_at),
                        )
                        rows["bsr"] += 1

            period_col = pick_col(cols, "month", "period", "\u6708\u4efd", "\u5e74\u4efd")
            if not period_col and not bsr_cols:
                period_col = next((c for c in cols if looks_period_col(df, c)), "")
            units_col = pick_col(cols, "units", "sales", "\u9500\u91cf", "\u6708\u9500\u91cf")
            revenue_col = pick_col(cols, "revenue", "\u9500\u552e\u989d", "\u91d1\u989d")
            if period_col and not units_col and not bsr_cols:
                units_col = first_numeric_col(df, {period_col})
            if period_col and units_col and not revenue_col and not bsr_cols:
                revenue_col = first_numeric_col(df, {period_col, units_col})
            is_yearly_sheet = "\u5e74\u6570\u636e" in str(sheet) or "year" in str(sheet).lower()
            if (asin_col or sheet_asin) and period_col and units_col and not bsr_cols and not is_compare_sheet:
                for _, r in df.iterrows():
                    asin = text_value(r, asin_col).upper() if asin_col else sheet_asin
                    period_raw = text_value(r, period_col).strip().replace("/", "-")
                    month_match = re.fullmatch(r"(20\d{2})-(\d{1,2})", period_raw)
                    year_match = re.fullmatch(r"20\d{2}", period_raw)
                    if month_match:
                        period = f"{month_match.group(1)}-{int(month_match.group(2)):02d}"
                        granularity = "monthly"
                    elif year_match:
                        period = period_raw
                        granularity = "yearly"
                    else:
                        continue
                    units = num_value(r, units_col)
                    revenue = num_value(r, revenue_col) if revenue_col else None
                    if asin and period and (units is not None or revenue is not None):
                        if is_yearly_sheet:
                            granularity = "yearly"
                        conn.execute(
                            "insert into sales_history(asin,period,units,revenue,granularity,source_file,source_sheet,imported_at) values(?,?,?,?,?,?,?,?)",
                            (asin, period, units, revenue, granularity, source_ref, sheet, imported_at),
                        )
                        rows["sales"] += 1

            title_col = pick_col(cols, "title", "product", "\u5546\u54c1", "\u6807\u9898")
            brand_col = pick_col(cols, "brand", "\u54c1\u724c")
            price_col = pick_col(cols, "price", "\u4ef7\u683c")
            rating_col = pick_col(cols, "rating", "\u661f\u7ea7", "\u8bc4\u5206")
            review_col = pick_col(cols, "reviews", "review count", "\u8bc4\u8bba", "\u8bc4\u5206\u6570")
            category_col = pick_col(cols, "category", "\u7c7b\u76ee")
            if (asin_col or sheet_asin) and any([title_col, brand_col, price_col, rating_col, review_col]):
                for _, r in df.iterrows():
                    asin = text_value(r, asin_col).upper() if asin_col else sheet_asin
                    if not asin:
                        continue
                    conn.execute(
                        """
                        insert into product_snapshots(
                            asin,title,brand,category_path,price,monthly_sales,monthly_revenue,
                            small_bsr,large_bsr,rating_avg,rating_count,review_count,seller_count,
                            days_live,source_file,source_sheet,imported_at
                        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        (asin, text_value(r, title_col), text_value(r, brand_col), text_value(r, category_col), num_value(r, price_col), None, None, None, None, num_value(r, rating_col), num_value(r, review_col), num_value(r, review_col), None, None, source_ref, sheet, imported_at),
                    )
                    rows["product"] += 1

            keyword_col = pick_col(cols, "keyword", "\u5173\u952e\u8bcd", "\u641c\u7d22\u8bcd", "\u6d41\u91cf\u8bcd")
            if keyword_col:
                search_volume_col = pick_col(cols, "search volume", "\u641c\u7d22\u91cf")
                traffic_col = pick_col(cols, "traffic", "\u6d41\u91cf\u5360\u6bd4")
                aba_col = pick_col(cols, "aba")
                for _, r in df.iterrows():
                    keyword = text_value(r, keyword_col)
                    if not keyword:
                        continue
                    asin = text_value(r, asin_col).upper() if asin_col else sheet_asin
                    conn.execute(
                        """
                        insert into keyword_history(
                            asin,keyword,keyword_cn,observed_at,search_volume,aba_rank,natural_rank,ad_rank,
                            traffic_share,purchase_volume,click_volume,product_count,source_file,source_sheet,imported_at
                        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        (asin, keyword, "", imported_at[:10], num_value(r, search_volume_col), num_value(r, aba_col), "", "", num_value(r, traffic_col), None, None, None, source_ref, sheet, imported_at),
                    )
                    rows["keyword"] += 1
    return rows


def ocr_engine() -> Any:
    global _ocr_engine
    if _ocr_engine is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail=f"OCR engine unavailable on this computer: {exc}",
            ) from exc
        _ocr_engine = RapidOCR()
    return _ocr_engine


def run_ocr(path: Path) -> dict[str, Any]:
    result, _ = ocr_engine()(str(path))
    lines = []
    if result:
        for item in result:
            _box, text, confidence = item
            if str(text).strip():
                lines.append({"text": str(text).strip(), "confidence": float(confidence)})

    full_text = "\n".join(x["text"] for x in lines)
    asins = sorted(set(ASIN_RE.findall(full_text.upper())))
    price_numbers = [number(m.group(1)) for m in re.finditer(r"\$([0-9]{1,4}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)", full_text)]
    prices = sorted(set(str(int(v)) if float(v).is_integer() else str(v) for v in price_numbers if v is not None and v >= 2))
    if not prices:
        prices = sorted(set(m.group(1).replace(",", "") for m in re.finditer(r"浠锋牸[:锛歖?\s*([0-9]{1,4}(?:\.[0-9]{1,2})?)\s*缇庡厓?", full_text)))
    bsr_values = sorted(set(m.group(1).replace(",", "") for m in BSR_RE.finditer(full_text)))
    if asins and UNMATCHED_DIR in path.parents:
        path = move_to_asin_folder(path, asins[0])
    source_ref = upload_rel_path(path)
    snapshot = extract_ocr_product_snapshot(lines, full_text, source_ref)
    avg = sum(x["confidence"] for x in lines) / len(lines) if lines else 0
    item = {
        "file_name": source_ref,
        "text_count": len(lines),
        "avg_confidence": round(avg, 4),
        "asins": " | ".join(asins),
        "prices": " | ".join(prices[:20]),
        "bsr_values": " | ".join(bsr_values[:20]),
        "full_text": full_text,
        "imported_at": now(),
    }
    with db() as conn:
        conn.execute("delete from product_snapshots where source_file=? and source_sheet in ('ocr_screenshot','OCR鎴浘')", (source_ref,))
        conn.execute("delete from sales_history where source_file=? and source_sheet in ('ocr_screenshot','OCR鎴浘')", (source_ref,))
        conn.execute("delete from bsr_history where source_file=? and source_sheet in ('ocr_screenshot','OCR鎴浘')", (source_ref,))
        conn.execute("delete from ocr_detail where file_name=?", (source_ref,))
        conn.execute(
            """
            insert into ocr_summary(file_name,text_count,avg_confidence,asins,prices,bsr_values,full_text,imported_at)
            values(?,?,?,?,?,?,?,?)
            on conflict(file_name) do update set
                text_count=excluded.text_count,
                avg_confidence=excluded.avg_confidence,
                asins=excluded.asins,
                prices=excluded.prices,
                bsr_values=excluded.bsr_values,
                full_text=excluded.full_text,
                imported_at=excluded.imported_at
            """,
            tuple(item.values()),
        )
        for i, line in enumerate(lines, 1):
            conn.execute(
                "insert into ocr_detail(file_name,line_no,text,confidence) values(?,?,?,?)",
                (source_ref, i, line["text"], round(line["confidence"], 4)),
            )
        if snapshot:
            conn.execute(
                """
                insert into product_snapshots(
                    asin,title,brand,category_path,price,monthly_sales,monthly_revenue,
                    small_bsr,large_bsr,rating_avg,rating_count,review_count,seller_count,
                    days_live,source_file,source_sheet,imported_at
                ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    snapshot["asin"],
                    snapshot["title"],
                    snapshot["brand"],
                    snapshot["category_path"],
                    snapshot["price"],
                    snapshot["monthly_sales"],
                    snapshot["monthly_revenue"],
                    snapshot["small_bsr"],
                    snapshot["large_bsr"],
                    snapshot["rating_avg"],
                    snapshot["rating_count"],
                    snapshot["review_count"],
                    snapshot["seller_count"],
                    snapshot["days_live"],
                    source_ref,
                    "ocr_screenshot",
                    snapshot["imported_at"],
                ),
            )
            if snapshot["monthly_sales"] is not None or snapshot["monthly_revenue"] is not None:
                conn.execute(
                    "insert into sales_history(asin,period,units,revenue,granularity,source_file,source_sheet,imported_at) values(?,?,?,?,?,?,?,?)",
                    (snapshot["asin"], datetime.now().strftime("%Y-%m-%d"), snapshot["monthly_sales"], snapshot["monthly_revenue"], "screenshot_snapshot", source_ref, "ocr_screenshot", snapshot["imported_at"]),
                )
            if snapshot["large_bsr"] is not None or snapshot["small_bsr"] is not None:
                conn.execute(
                    "insert into bsr_history(asin,observed_at,bsr_automotive,bsr_subcategory,source_file,source_sheet,imported_at) values(?,?,?,?,?,?,?)",
                    (snapshot["asin"], datetime.now().strftime("%Y-%m-%d"), snapshot["large_bsr"], snapshot["small_bsr"], source_ref, "ocr_screenshot", snapshot["imported_at"]),
                )
            item["structured_snapshot"] = snapshot
    return item


def query(sql: str, args: tuple = ()) -> list[dict[str, Any]]:
    with db() as conn:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]


SELLER_COUNTRY_NAMES = {
    "CN": "China",
    "HK": "Hong Kong",
    "TW": "Taiwan",
    "US": "United States",
    "CA": "Canada",
    "MX": "Mexico",
    "GB": "United Kingdom",
    "DE": "Germany",
    "JP": "Japan",
    "KR": "South Korea",
}


def seller_origin_stats_for_asins(asins: list[Any] | set[Any]) -> dict[str, Any]:
    normalized = sorted({str(value or "").upper().strip() for value in asins if str(value or "").strip()})
    total = len(normalized)
    if not normalized:
        return {
            "total_asins": 0, "identified_asins": 0, "unknown_asins": 0,
            "coverage_pct": 0.0, "china_mainland_asins": 0,
            "china_mainland_share_identified_pct": None, "greater_china_asins": 0,
            "greater_china_share_identified_pct": None, "country_breakdown": [],
        }
    placeholders = ",".join("?" for _ in normalized)
    rows = query(
        f"""
        select upper(asin) asin, upper(trim(coalesce(country_code,''))) country_code,
               coalesce(country_name,'') country_name, coalesce(status,'') status
        from asin_seller_origin
        where upper(asin) in ({placeholders})
        """,
        tuple(normalized),
    )
    by_asin = {row["asin"]: row for row in rows}
    counts: dict[str, int] = {}
    for asin in normalized:
        code = str((by_asin.get(asin) or {}).get("country_code") or "").upper()
        if code:
            counts[code] = counts.get(code, 0) + 1
    identified = sum(counts.values())
    mainland = counts.get("CN", 0)
    greater_china = mainland + counts.get("HK", 0)
    breakdown = [
        {
            "country_code": code,
            "country_name": SELLER_COUNTRY_NAMES.get(code, code),
            "asin_count": count,
            "share_identified_pct": round(count / identified * 100, 2) if identified else None,
        }
        for code, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]
    return {
        "total_asins": total,
        "identified_asins": identified,
        "unknown_asins": total - identified,
        "coverage_pct": round(identified / total * 100, 2) if total else 0.0,
        "china_mainland_asins": mainland,
        "china_mainland_share_identified_pct": round(mainland / identified * 100, 2) if identified else None,
        "greater_china_asins": greater_china,
        "greater_china_share_identified_pct": round(greater_china / identified * 100, 2) if identified else None,
        "country_breakdown": breakdown,
    }


def normalize_brand_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").strip().casefold())


def globally_excluded_asins() -> set[str]:
    return {
        str(row.get("asin") or "").upper().strip()
        for row in query("select asin from global_excluded_asin where coalesce(asin,'')<>''")
    }


def is_globally_excluded_product(asin: Any, brand: Any = "") -> bool:
    asin_key = str(asin or "").upper().strip()
    return normalize_brand_key(brand) == "apremium" or (asin_key and asin_key in globally_excluded_asins())


def int_value(value: Any) -> int | None:
    val = number(value)
    return int(val) if val is not None else None


def split_year_range(value: str) -> tuple[int | None, int | None]:
    text = str(value or "").strip()
    if not text:
        return None, None
    years = [int(x) for x in re.findall(r"(?:19|20)\d{2}", text)]
    if not years:
        return None, None
    return min(years), max(years)


def vehicle_label(row: dict[str, Any]) -> str:
    years = ""
    if row.get("year_start") or row.get("year_end"):
        years = f" {row.get('year_start') or ''}-{row.get('year_end') or ''}".strip()
    parts = [row.get("brand"), row.get("model"), row.get("generation") or row.get("chassis_code"), years, row.get("engine_code")]
    return " ".join(str(x).strip() for x in parts if str(x or "").strip())


def vehicle_family_model(model: Any) -> str:
    text = re.sub(r"\s+", " ", str(model or "").strip())
    if not text:
        return ""
    lowered = text.lower()
    families = [
        ("civic", "Civic"),
        ("tacoma", "Tacoma"),
        ("silverado", "Silverado"),
        ("suburban", "Suburban"),
        ("sierra", "Sierra"),
        ("yukon", "Yukon"),
        ("escalade", "Escalade"),
        ("avalanche", "Avalanche"),
        ("tahoe", "Tahoe"),
    ]
    for needle, family in families:
        if needle in lowered:
            return family
    cleaned = re.sub(r"\b(1500|2500|3500|4500|5500|6500|hd|ss|xl|denali|classic|limited)\b", "", text, flags=re.I)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or text


VEHICLE_FAMILY_KNOWLEDGE: dict[tuple[str, str], dict[str, str]] = {
    ("chevrolet", "silverado"): {
        "wiki_title": "Chevrolet Silverado",
        "platform_title": "GMT800",
        "source_url": "https://en.wikipedia.org/wiki/GMT800",
        "zh_summary": "Chevrolet Silverado 是雪佛兰全尺寸皮卡。当前样本里的 1999-2006 Silverado 1500/2500/3500/SS 基本对应 GM GMT800 世代，常见 4.8L、5.3L、6.0L V8，与这组冷进气套件的适配描述匹配。",
    },
    ("gmc", "sierra"): {
        "wiki_title": "GMC Sierra",
        "platform_title": "GMT800",
        "source_url": "https://en.wikipedia.org/wiki/GMT800",
        "zh_summary": "GMC Sierra 是 GMC 的全尺寸皮卡，和同年代 Chevrolet Silverado 属于通用同平台车系。当前样本中的 1999-2006 Sierra 1500/2500/HD/Denali 属 GMT800 相关范围，需按车重级别和发动机排量继续细分。",
    },
    ("chevrolet", "suburban"): {
        "wiki_title": "Chevrolet Suburban",
        "platform_title": "GMT830",
        "source_url": "https://en.wikipedia.org/wiki/GMT800",
        "zh_summary": "Chevrolet Suburban 是雪佛兰全尺寸 SUV。当前样本里的 2000-2006 Suburban 1500/2500 属 GMT830/GMT800 家族，常见 5.3L/6.0L V8，适配上要区分 1500 与 2500 版本。",
    },
    ("chevrolet", "tahoe"): {
        "wiki_title": "Chevrolet Tahoe",
        "platform_title": "GMT820",
        "source_url": "https://en.wikipedia.org/wiki/Chevrolet_Tahoe",
        "zh_summary": "Chevrolet Tahoe 是雪佛兰全尺寸 SUV。当前样本里的 2000-2006 Tahoe 为第二代 GMT800/GMT820 相关车型，常见 4.8L/5.3L V8，和同年代 Yukon 关系很近。",
    },
    ("gmc", "yukon"): {
        "wiki_title": "GMC Yukon",
        "platform_title": "GMT820/GMT830",
        "source_url": "https://en.wikipedia.org/wiki/GMT800",
        "zh_summary": "GMC Yukon 是 GMC 全尺寸 SUV。当前样本中的 Yukon Denali、Yukon Denali XL 1500/2500 覆盖 2001-2006 左右，属于 GMT820/GMT830 相关范围，需要按 Denali、XL 和发动机排量拆分适配。",
    },
    ("cadillac", "escalade"): {
        "wiki_title": "Cadillac Escalade",
        "platform_title": "GMT820/GMT830",
        "source_url": "https://en.wikipedia.org/wiki/Cadillac_Escalade",
        "zh_summary": "Cadillac Escalade 是凯迪拉克全尺寸豪华 SUV。当前样本里的 2002-2006 5.3L/6.0L V8 属第二代 GMT800 相关车系，品牌不能和 Chevrolet/GMC 混写，但底盘和动力系统存在通用集团共用关系。",
    },
    ("chevrolet", "avalanche"): {
        "wiki_title": "Chevrolet Avalanche",
        "platform_title": "GMT805",
        "source_url": "https://en.wikipedia.org/wiki/Chevrolet_Avalanche",
        "zh_summary": "Chevrolet Avalanche 是雪佛兰结合皮卡货斗和 SUV 乘员舱的车型。当前样本里的 2002-2006 Avalanche 1500 5.3L V8 属 GMT805/GMT800 家族，适配应独立保留，不要并入 Silverado。",
    },
}


VEHICLE_FAMILY_REFERENCE_OVERRIDES: dict[tuple[str, str], dict[str, str]] = {
    ("honda", "civic"): {
        "wiki_title": "Honda Civic",
        "source_url": "https://en.wikipedia.org/wiki/Honda_Civic",
        "image_url": "https://upload.wikimedia.org/wikipedia/commons/thumb/8/8a/2022_Honda_Civic_EX_in_Platinum_White_Pearl%2C_Front_Right%2C_07-11-2022.jpg/330px-2022_Honda_Civic_EX_in_Platinum_White_Pearl%2C_Front_Right%2C_07-11-2022.jpg",
        "zh_summary": "Honda Civic 是本田紧凑型轿车系列。当前系统只把它作为车型族参考，具体适配仍需按 Sedan/Hatchback、Type R/Si、年份和 trim 人工确认。",
    },
    ("chevrolet", "silverado"): {
        "wiki_title": "Chevrolet Silverado",
        "platform_title": "GMT800",
        "source_url": "https://en.wikipedia.org/wiki/Chevrolet_Silverado",
        "image_url": "https://upload.wikimedia.org/wikipedia/commons/thumb/b/b3/2022_Chevrolet_Silverado_2500HD_High_Country%2C_Front_Left%2C_11-21-2021.jpg/330px-2022_Chevrolet_Silverado_2500HD_High_Country%2C_Front_Left%2C_11-21-2021.jpg",
        "zh_summary": "Chevrolet Silverado 是通用旗下 Chevrolet 的全尺寸皮卡。1999-2006 Silverado 1500/2500/3500/SS 多数属于 GMT800 相关范围，适配需要继续区分载重级别、年份和发动机排量。",
    },
    ("gmc", "sierra"): {
        "wiki_title": "GMC Sierra",
        "platform_title": "GMT800",
        "source_url": "https://en.wikipedia.org/wiki/Chevrolet_Silverado",
        "image_url": "https://upload.wikimedia.org/wikipedia/commons/thumb/b/b3/2022_Chevrolet_Silverado_2500HD_High_Country%2C_Front_Left%2C_11-21-2021.jpg/330px-2022_Chevrolet_Silverado_2500HD_High_Country%2C_Front_Left%2C_11-21-2021.jpg",
        "zh_summary": "GMC Sierra 与 Chevrolet Silverado 同属通用全尺寸皮卡体系。系统把它作为独立品牌车型族显示，但底盘/发动机平台上与同年代 Silverado 有较强关联。",
    },
    ("chevrolet", "suburban"): {
        "wiki_title": "Chevrolet Suburban",
        "platform_title": "GMT830",
        "source_url": "https://en.wikipedia.org/wiki/Chevrolet_Suburban",
        "image_url": "https://upload.wikimedia.org/wikipedia/commons/thumb/5/5b/2015_Chevrolet_Suburban_1500_LTZ%2C_front_4.18.19.jpg/330px-2015_Chevrolet_Suburban_1500_LTZ%2C_front_4.18.19.jpg",
        "zh_summary": "Chevrolet Suburban 是 Chevrolet 全尺寸 SUV，和 GM 皮卡/SUV 平台有共用关系。2000-2006 Suburban 1500/2500 需要按轴距、载重级别和发动机继续拆分。",
    },
    ("chevrolet", "tahoe"): {
        "wiki_title": "Chevrolet Tahoe",
        "platform_title": "GMT820",
        "source_url": "https://en.wikipedia.org/wiki/Chevrolet_Tahoe",
        "image_url": "https://upload.wikimedia.org/wikipedia/commons/thumb/2/22/2022_Chevrolet_Tahoe_RST%2C_front_3.7.22.jpg/330px-2022_Chevrolet_Tahoe_RST%2C_front_3.7.22.jpg",
        "zh_summary": "Chevrolet Tahoe 是 Chevrolet 全尺寸 SUV。2000-2006 Tahoe 与同年代 GMC Yukon 关系紧密，适配判断仍需看年份、发动机和具体车身版本。",
    },
    ("gmc", "yukon"): {
        "wiki_title": "GMC Yukon",
        "platform_title": "GMT820/GMT830",
        "source_url": "https://en.wikipedia.org/wiki/Chevrolet_Tahoe",
        "image_url": "https://upload.wikimedia.org/wikipedia/commons/thumb/2/22/2022_Chevrolet_Tahoe_RST%2C_front_3.7.22.jpg/330px-2022_Chevrolet_Tahoe_RST%2C_front_3.7.22.jpg",
        "zh_summary": "GMC Yukon 是 GMC 全尺寸 SUV，与 Chevrolet Tahoe/Suburban 属于相近平台体系。Denali、XL、1500/2500 等版本需要单独核对。",
    },
    ("cadillac", "escalade"): {
        "wiki_title": "Cadillac Escalade",
        "platform_title": "GMT820/GMT830",
        "source_url": "https://en.wikipedia.org/wiki/Cadillac_Escalade",
        "image_url": "https://upload.wikimedia.org/wikipedia/commons/thumb/8/82/2021_Cadillac_Escalade_ESV_4WD_Premium_Luxury_in_Satin_Steel_Metallic%2C_front_right.jpg/330px-2021_Cadillac_Escalade_ESV_4WD_Premium_Luxury_in_Satin_Steel_Metallic%2C_front_right.jpg",
        "zh_summary": "Cadillac Escalade 是 Cadillac 的全尺寸豪华 SUV。2002-2006 车型与 GM 全尺寸 SUV/皮卡平台有关联，但品牌和配置不能与 Chevrolet/GMC 混写。",
    },
    ("chevrolet", "avalanche"): {
        "wiki_title": "Chevrolet Avalanche",
        "platform_title": "GMT805",
        "source_url": "https://en.wikipedia.org/wiki/Chevrolet_Avalanche",
        "image_url": "https://upload.wikimedia.org/wikipedia/commons/thumb/1/10/2007_Chevrolet_Avalanche_LS.jpg/330px-2007_Chevrolet_Avalanche_LS.jpg",
        "zh_summary": "Chevrolet Avalanche 是 Chevrolet 的四门全尺寸皮卡，介于 Suburban SUV 与 Silverado 皮卡之间。它应作为独立车型族保留，不应并入 Silverado。",
    },
}


def vehicle_family_key_parts(brand: Any, model: Any) -> tuple[str, str]:
    return (str(brand or "").strip().lower(), vehicle_family_model(model).strip().lower())


def normalize_parc_make(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "").strip()).lower()
    aliases = {
        "chevy": "chevrolet",
        "mercedes benz": "mercedes-benz",
        "vw": "volkswagen",
    }
    return aliases.get(text, text)


def normalize_parc_model(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "").strip()).lower()
    text = text.replace("f150", "f-150")
    return text


def vehicle_parc_engine_label(liter: Any, block_type: Any, cylinders: Any, fuel_type: Any) -> str:
    parts = []
    if str(liter or "").strip():
        parts.append(f"{str(liter).strip()}L")
    if str(block_type or "").strip():
        parts.append(str(block_type).strip())
    if str(cylinders or "").strip():
        parts.append(f"{str(cylinders).strip()} cyl")
    if str(fuel_type or "").strip():
        parts.append(str(fuel_type).strip())
    return " ".join(parts)


def import_vehicle_parc_reference(path: Path) -> dict[str, Any]:
    df = pd.read_csv(path, encoding="utf-8-sig")
    required = {"makename", "modelname", "yearname", "regionabbr", "liter", "blocktype", "cylinders", "fueltypename", "vio"}
    missing = sorted(required - set(df.columns))
    if missing:
        raise HTTPException(status_code=400, detail=f"Vehicle parc CSV missing columns: {', '.join(missing)}")
    imported_at = now()
    source_ref = path.name
    rows: list[tuple[Any, ...]] = []
    for row in df.to_dict("records"):
        make = str(row.get("makename") or "").strip()
        model = str(row.get("modelname") or "").strip()
        year = int_value(row.get("yearname"))
        region = str(row.get("regionabbr") or "").strip().upper()
        liter = str(row.get("liter") or "").strip()
        block_type = str(row.get("blocktype") or "").strip()
        cylinders = str(row.get("cylinders") or "").strip()
        fuel_type = str(row.get("fueltypename") or "").strip()
        vio = number(row.get("vio"))
        normalized_make = normalize_parc_make(make)
        normalized_model = normalize_parc_model(model)
        family = normalize_parc_model(vehicle_family_model(model))
        engine_label = vehicle_parc_engine_label(liter, block_type, cylinders, fuel_type)
        if not make or not model or not year:
            continue
        rows.append((
            make, model, year, region, liter, block_type, cylinders, fuel_type, vio,
            normalized_make, normalized_model, family, engine_label, source_ref, imported_at,
        ))
    with db() as conn:
        conn.execute("delete from vehicle_parc_reference")
        conn.executemany(
            """
            insert into vehicle_parc_reference(
                make,model,year,region,liter,block_type,cylinders,fuel_type,vio,
                normalized_make,normalized_model,model_family,engine_label,source_file,imported_at
            ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            rows,
        )
    return {
        "rows_imported": len(rows),
        "source_file": source_ref,
        "make_count": int(df["makename"].nunique()),
        "model_count": int(df[["makename", "modelname"]].drop_duplicates().shape[0]),
        "year_min": int(df["yearname"].min()),
        "year_max": int(df["yearname"].max()),
    }


def vehicle_parc_match(brand: Any, model: Any, year_start: Any = None, year_end: Any = None) -> dict[str, Any]:
    make = normalize_parc_make(brand)
    exact_model = normalize_parc_model(model)
    family_model = normalize_parc_model(vehicle_family_model(model))
    start = int_value(year_start)
    end = int_value(year_end)
    if not start and not end:
        start, end = None, None
    if start and not end:
        end = start
    if end and not start:
        start = end
    if not make or not exact_model:
        return {"matched": False, "vio_usa": 0, "vio_total": 0, "rows": 0, "engines": []}
    args: list[Any] = [make, exact_model]
    where = "normalized_make=? and normalized_model=?"
    if start and end:
        where += " and year between ? and ?"
        args.extend([start, end])
    rows = query(
        f"""
        select *
        from vehicle_parc_reference
        where {where}
        """,
        tuple(args),
    )
    match_level = "exact_model"
    if not rows and family_model and family_model != exact_model:
        args = [make, family_model]
        where = "normalized_make=? and model_family=?"
        if start and end:
            where += " and year between ? and ?"
            args.extend([start, end])
        rows = query(f"select * from vehicle_parc_reference where {where}", tuple(args))
        match_level = "model_family"
    if not rows:
        return {"matched": False, "vio_usa": 0, "vio_total": 0, "rows": 0, "engines": [], "match_level": "none"}
    vio_total = sum(float(row.get("vio") or 0) for row in rows)
    vio_usa = sum(float(row.get("vio") or 0) for row in rows if str(row.get("region") or "").upper() == "USA")
    engines: dict[str, float] = {}
    for row in rows:
        label = str(row.get("engine_label") or "").strip()
        if not label:
            continue
        engines[label] = engines.get(label, 0.0) + float(row.get("vio") or 0)
    top_engines = [
        {"engine": engine, "vio": round(vio, 2)}
        for engine, vio in sorted(engines.items(), key=lambda item: item[1], reverse=True)[:5]
    ]
    return {
        "matched": True,
        "match_level": match_level,
        "vio_usa": round(vio_usa, 2),
        "vio_total": round(vio_total, 2),
        "rows": len(rows),
        "engines": top_engines,
    }


@lru_cache(maxsize=64)
def vehicle_family_wikipedia_summary(wiki_title: str) -> dict[str, str]:
    summary = fetch_wikipedia_summary(wiki_title)
    if not summary:
        return {}
    thumbnail = summary.get("thumbnail") or {}
    original = summary.get("originalimage") or {}
    content_urls = summary.get("content_urls") or {}
    desktop = content_urls.get("desktop") or {}
    return {
        "wiki_title": str(summary.get("title") or wiki_title),
        "wiki_extract": wiki_clean_text(str(summary.get("extract") or "")),
        "image_url": str(original.get("source") or thumbnail.get("source") or ""),
        "source_url": str(desktop.get("page") or ""),
    }


def vehicle_family_reference(brand: Any, model: Any, use_live: bool = False) -> dict[str, str]:
    key = vehicle_family_key_parts(brand, model)
    info = dict(VEHICLE_FAMILY_KNOWLEDGE.get(key, {}))
    info.update(VEHICLE_FAMILY_REFERENCE_OVERRIDES.get(key, {}))
    wiki_title = info.get("wiki_title") or " ".join(x for x in [str(brand or "").strip(), vehicle_family_model(model)] if x)
    live = vehicle_family_wikipedia_summary(wiki_title) if use_live and wiki_title else {}
    expected = str(wiki_title or "").lower()
    live_title = str(live.get("wiki_title") or "").lower()
    live_matches = bool(live_title and (live_title == expected or expected in live_title))
    if live_matches:
        for field in ["wiki_title", "wiki_extract", "image_url", "source_url"]:
            if live.get(field):
                info[field] = live[field]
    platform_title = info.get("platform_title", "")
    platform_lookup_title = "GMT800" if str(platform_title).upper().startswith("GMT8") else platform_title
    platform_live = vehicle_family_wikipedia_summary(platform_lookup_title) if use_live and platform_lookup_title and not info.get("image_url") else {}
    if platform_live.get("image_url"):
        info["image_url"] = platform_live["image_url"]
    if not info.get("source_url") and wiki_title:
        info["source_url"] = f"https://en.wikipedia.org/wiki/{urllib.parse.quote(wiki_title.replace(' ', '_'))}"
    return info


def vehicle_variant_label(row: dict[str, Any]) -> str:
    parts = [
        row.get("vehicle_model") or row.get("model"),
        row.get("vehicle_generation") or row.get("generation"),
        row.get("vehicle_chassis_code") or row.get("chassis_code"),
    ]
    start = row.get("vehicle_year_start") or row.get("year_start")
    end = row.get("vehicle_year_end") or row.get("year_end")
    years = "-".join(str(x) for x in [start, end] if x not in [None, ""])
    if years:
        parts.append(years)
    engine = row.get("vehicle_engine_code") or row.get("engine_code")
    if engine:
        parts.append(engine)
    return " ".join(str(x).strip() for x in parts if str(x or "").strip())


def find_or_create_vehicle(entry: dict[str, Any]) -> int | None:
    vehicle_id = int_value(entry.get("vehicle_id"))
    if vehicle_id:
        return vehicle_id
    brand = str(entry.get("brand") or "").strip()
    model = str(entry.get("model") or "").strip()
    generation = str(entry.get("generation") or "").strip()
    chassis_code = str(entry.get("chassis_code") or "").strip()
    engine_code = str(entry.get("engine_code") or "").strip()
    year_start = int_value(entry.get("year_start"))
    year_end = int_value(entry.get("year_end"))
    if not year_start and not year_end:
        year_start, year_end = split_year_range(str(entry.get("year_range") or ""))
    if not brand or not model:
        return None
    existing = query(
        """
        select id
        from vehicles
        where lower(coalesce(brand,''))=lower(?)
          and lower(coalesce(model,''))=lower(?)
          and lower(coalesce(generation,''))=lower(?)
          and lower(coalesce(chassis_code,''))=lower(?)
          and coalesce(year_start,0)=coalesce(?,0)
          and coalesce(year_end,0)=coalesce(?,0)
          and lower(coalesce(engine_code,''))=lower(?)
        limit 1
        """,
        (brand, model, generation, chassis_code, year_start, year_end, engine_code),
    )
    if existing:
        if str(entry.get("image_url") or "").strip():
            with db() as conn:
                conn.execute(
                    "update vehicles set image_url=coalesce(nullif(image_url,''), ?), updated_at=? where id=?",
                    (str(entry.get("image_url") or "").strip(), now(), existing[0]["id"]),
                )
        return existing[0]["id"]
    with db() as conn:
        conn.execute(
            """
            insert into vehicles(
                brand,model,generation,chassis_code,year_start,year_end,engine_code,vehicle_type,image_url,notes,created_at,updated_at
            ) values(?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                brand,
                model,
                generation,
                chassis_code,
                year_start,
                year_end,
                engine_code,
                str(entry.get("vehicle_type") or "").strip(),
                str(entry.get("image_url") or "").strip(),
                str(entry.get("fitment_note") or entry.get("notes") or "").strip(),
                now(),
                now(),
            ),
        )
        return conn.execute("select last_insert_rowid() as id").fetchone()["id"]


def vehicle_options() -> list[dict[str, Any]]:
    rows = query("select * from vehicles order by brand, model, year_start, generation")
    for row in rows:
        row["label"] = vehicle_label(row)
        reference = vehicle_family_reference(row.get("brand"), row.get("model"))
        row["wiki_title"] = row.get("wiki_title") or reference.get("wiki_title", "")
        row["wiki_extract"] = row.get("wiki_extract") or reference.get("wiki_extract", "")
        row["zh_summary"] = reference.get("zh_summary", "")
        row["source_url"] = row.get("source_url") or reference.get("source_url", "")
        row["platform_family"] = reference.get("platform_title", "")
        if not row.get("image_url") and reference.get("image_url"):
            row["image_url"] = reference.get("image_url")
    return rows


def asin_fitment_rows(asin: str = "") -> list[dict[str, Any]]:
    filters = []
    args: list[Any] = []
    if asin:
        filters.append("upper(af.asin)=?")
        args.append(asin.upper().strip())
    where = f"where {' and '.join(filters)}" if filters else ""
    rows = query(
        f"""
        select af.*,
               coalesce(v.brand, af.brand) as vehicle_brand,
               coalesce(v.model, af.model) as vehicle_model,
               coalesce(v.generation, af.generation) as vehicle_generation,
               coalesce(v.chassis_code, af.chassis_code) as vehicle_chassis_code,
               coalesce(v.year_start, af.year_start) as vehicle_year_start,
               coalesce(v.year_end, af.year_end) as vehicle_year_end,
               coalesce(v.engine_code, af.engine_code) as vehicle_engine_code,
               v.image_url as vehicle_image_url,
               v.wiki_title as vehicle_wiki_title,
               v.wiki_extract as vehicle_wiki_extract,
               v.source_url as vehicle_source_url
        from asin_fitments af
        left join vehicles v on v.id = af.vehicle_id
        {where}
        order by coalesce(v.brand, af.brand), coalesce(v.model, af.model), coalesce(v.year_start, af.year_start), af.id
        """,
        tuple(args),
    )
    for row in rows:
        row["year_range"] = "-".join(str(x) for x in [row.get("vehicle_year_start"), row.get("vehicle_year_end")] if x not in [None, ""])
        row["vehicle_label"] = vehicle_label(
            {
                "brand": row.get("vehicle_brand"),
                "model": row.get("vehicle_model"),
                "generation": row.get("vehicle_generation"),
                "chassis_code": row.get("vehicle_chassis_code"),
                "year_start": row.get("vehicle_year_start"),
                "year_end": row.get("vehicle_year_end"),
                "engine_code": row.get("vehicle_engine_code"),
            }
        )
    return rows


def asin_variation_vehicle_rows(asin: str) -> list[dict[str, Any]]:
    asin = str(asin or "").upper().strip()
    if not asin:
        return []
    rows = query(
        """
        select l.*,
               v.brand as vehicle_brand,
               v.model as vehicle_model,
               v.generation as vehicle_generation,
               v.year_start as vehicle_year_start,
               v.year_end as vehicle_year_end,
               v.image_url as vehicle_image_url,
               exists(
                   select 1 from asin_fitments af
                   where upper(af.asin)=upper(l.matched_asin)
                     and af.vehicle_id=l.vehicle_id
               ) as direct_fitment_exists
        from asin_variation_vehicle_links l
        join vehicles v on v.id=l.vehicle_id
        where (upper(l.source_asin)=? or upper(l.matched_asin)=?)
          and upper(l.source_asin)<>upper(l.matched_asin)
        order by l.source_asin, v.brand, v.model, v.year_start, l.matched_asin
        """,
        (asin, asin),
    )
    catalog = vehicle_linkable_asin_catalog()
    for row in rows:
        matched_asin = str(row.get("matched_asin") or "").upper().strip()
        product = catalog.get(matched_asin) or {}
        row["view_role"] = "source_family" if str(row.get("source_asin") or "").upper() == asin else "matched_child"
        row["managed_asin"] = bool(product)
        row["activation_status"] = "active_direct" if product and row.get("direct_fitment_exists") else "latent_candidate"
        row["sales_scope"] = "candidate_no_sales"
        row["amazon_title"] = product.get("amazon_title") or ""
        row["image_url"] = product.get("image_url") or ""
        row["vehicle_label"] = vehicle_variant_label(row)
    return rows


def compact_vehicle_text(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def product_vehicle_evidence_text(product: dict[str, Any]) -> str:
    fields = [
        "amazon_title",
        "vehicle_fitment",
        "fitment_models",
        "fitment_years",
        "custom_name",
        "manual_notes",
    ]
    return " ".join(str(product.get(field) or "") for field in fields).strip()


def fitment_model_match_terms(fitment: dict[str, Any]) -> list[str]:
    brand = compact_vehicle_text(fitment.get("vehicle_brand") or fitment.get("brand"))
    model = compact_vehicle_text(fitment.get("vehicle_model") or fitment.get("model"))
    if not model:
        return []
    # A numeric pickup name such as Ram 1500 must never match another make's
    # Silverado/Sierra 1500 merely because the payload number is shared.
    terms = [f"{brand}{model}"] if model.isdigit() and brand else [model]
    if model.endswith("hd") and len(model) > 4:
        terms.append(model[:-2])
    # Titles commonly omit trim/generation suffixes while retaining the actual
    # model name (for example Silverado 1500 HD or Wrangler JL).
    for suffix in ["denalixl", "denali", "limited", "classic"]:
        if model.endswith(suffix) and len(model) > len(suffix) + 3:
            terms.append(model[: -len(suffix)])
    return sorted({term for term in terms if len(term) >= 4}, key=len, reverse=True)


def product_year_ranges(text: str) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    for start, end in re.findall(r"\b((?:19|20)\d{2})\s*(?:-|–|—|to)\s*((?:19|20)\d{2})\b", text, re.I):
        ranges.append((int(start), int(end)))
    for year in re.findall(r"\b((?:19|20)\d{2})\s*\+", text):
        ranges.append((int(year), 2100))
    covered = {year for start, end in ranges for year in range(start, min(end, 2100) + 1)}
    for year in re.findall(r"\b((?:19|20)\d{2})\b", text):
        value = int(year)
        if value not in covered:
            ranges.append((value, value))
    return ranges


def vehicle_product_fitment_matches(fitment: dict[str, Any], product: dict[str, Any]) -> bool:
    """Decide whether a managed ASIN is safe to expose for one vehicle row.

    Company fitment rows remain canonical.  The legacy 4-ASIN summary is the
    exception: each source/matched ASIN was copied to every vehicle in a row, so
    those candidates need title/model/year validation before display.
    """
    if not product:
        return False
    source = str(fitment.get("fitment_source") or "").strip().lower()
    if "4-asin" not in source:
        return True

    evidence = product_vehicle_evidence_text(product)
    compact_evidence = compact_vehicle_text(evidence)
    if not evidence or not any(term in compact_evidence for term in fitment_model_match_terms(fitment)):
        return False

    ranges = product_year_ranges(evidence)
    if not ranges:
        return True
    start = int_value(fitment.get("vehicle_year_start") or fitment.get("year_start"))
    end = int_value(fitment.get("vehicle_year_end") or fitment.get("year_end"))
    if not start and not end:
        return True
    start = start or end
    end = end or start
    return any(start <= product_end and end >= product_start for product_start, product_end in ranges)


def vehicle_fitment_family_identity(fitment: dict[str, Any]) -> tuple[str, str, str]:
    brand = str(fitment.get("vehicle_brand") or "").strip()
    family_model = vehicle_family_model(fitment.get("vehicle_model"))
    if not brand or not family_model:
        brand = brand or str(fitment.get("brand") or "").strip()
        family_model = family_model or str(fitment.get("vehicle_model") or fitment.get("model") or "").strip()
    key = f"{brand.lower()}::{family_model.lower()}" if brand or family_model else f"fitment::{fitment.get('id')}"
    return brand, family_model, key


def vehicle_library_from_fitments(product_library: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    # Only expose fitment ASINs that already exist in the managed product/market
    # universe.  Imported fitments remain in asin_fitments as latent evidence and
    # become visible automatically if that ASIN is added later.
    library = vehicle_linkable_asin_catalog(product_library)
    fitment_rows = asin_fitment_rows()
    visible_families_by_asin: dict[str, set[str]] = {}
    for fitment in fitment_rows:
        asin = str(fitment.get("asin") or "").upper().strip()
        product = library.get(asin) or {}
        if asin and vehicle_product_fitment_matches(fitment, product):
            _brand, _family_model, family_key = vehicle_fitment_family_identity(fitment)
            visible_families_by_asin.setdefault(asin, set()).add(family_key)
    grouped: dict[str, dict[str, Any]] = {}
    for fitment in fitment_rows:
        brand, family_model, key = vehicle_fitment_family_identity(fitment)
        item = grouped.setdefault(
            key,
            {
                "library_key": key,
                "vehicle_id": "",
                "brand": brand,
                "model": family_model,
                "family_model": family_model,
                "generation": "",
                "chassis_code": "",
                "year_start": None,
                "year_end": None,
                "engine_code": "",
                "image_url": fitment.get("vehicle_image_url"),
                "wiki_title": fitment.get("vehicle_wiki_title") or "",
                "wiki_extract": fitment.get("vehicle_wiki_extract") or "",
                "source_url": fitment.get("vehicle_source_url") or "",
                "vehicle_label": " ".join(x for x in [brand, family_model] if x),
                "variant_count": 0,
                "variants": [],
                "asin_count": 0,
                "monthly_sales": 0,
                "monthly_revenue": 0,
                "shared_monthly_sales": 0,
                "shared_monthly_revenue": 0,
                "shared_sales_asin_count": 0,
                "related_asins": [],
                "related_products": [],
                "hidden_asins": set(),
                "categories": set(),
                "engines": set(),
            },
        )
        if not item.get("vehicle_id") and fitment.get("vehicle_id"):
            item["vehicle_id"] = fitment.get("vehicle_id")
        if not item.get("image_url") and fitment.get("vehicle_image_url"):
            item["image_url"] = fitment.get("vehicle_image_url")
        if not item.get("wiki_extract") and fitment.get("vehicle_wiki_extract"):
            item["wiki_title"] = fitment.get("vehicle_wiki_title") or item.get("wiki_title")
            item["wiki_extract"] = fitment.get("vehicle_wiki_extract")
            item["source_url"] = fitment.get("vehicle_source_url") or item.get("source_url")
        start = int_value(fitment.get("vehicle_year_start"))
        end = int_value(fitment.get("vehicle_year_end"))
        if start:
            item["year_start"] = min([x for x in [item.get("year_start"), start] if x])
        if end:
            item["year_end"] = max([x for x in [item.get("year_end"), end] if x])
        if fitment.get("vehicle_engine_code"):
            item["engines"].add(str(fitment.get("vehicle_engine_code")).strip())
        asin = str(fitment.get("asin") or "").upper()
        candidate_product = library.get(asin, {})
        linked_asin = asin if vehicle_product_fitment_matches(fitment, candidate_product) else ""
        variant = {
            "fitment_id": fitment.get("id"),
            "vehicle_id": fitment.get("vehicle_id"),
            "brand": fitment.get("vehicle_brand"),
            "model": fitment.get("vehicle_model"),
            "generation": fitment.get("vehicle_generation"),
            "chassis_code": fitment.get("vehicle_chassis_code"),
            "year_start": fitment.get("vehicle_year_start"),
            "year_end": fitment.get("vehicle_year_end"),
            "engine_code": fitment.get("vehicle_engine_code"),
            "label": vehicle_variant_label(fitment),
            "asin": linked_asin,
        }
        existing_variant = next(
            (
                v
                for v in item["variants"]
                if str(v.get("vehicle_id") or "") == str(variant.get("vehicle_id") or "")
                and v.get("label") == variant.get("label")
            ),
            None,
        )
        if not existing_variant:
            item["variants"].append(variant)
            item["variant_count"] += 1
        elif linked_asin and not existing_variant.get("asin"):
            existing_variant["asin"] = linked_asin
        product = library.get(linked_asin, {})
        if linked_asin and linked_asin not in item["related_asins"]:
            asin = linked_asin
            item["related_asins"].append(asin)
            item["related_products"].append(product)
            item["asin_count"] += 1
            raw_sales = float(product.get("monthly_sales") or 0)
            raw_revenue = float(product.get("monthly_revenue") or 0)
            family_count = max(len(visible_families_by_asin.get(asin) or []), 1)
            item["monthly_sales"] += raw_sales / family_count
            item["monthly_revenue"] += raw_revenue / family_count
            item["shared_monthly_sales"] += raw_sales
            item["shared_monthly_revenue"] += raw_revenue
            if family_count > 1:
                item["shared_sales_asin_count"] += 1
        elif asin:
            item["hidden_asins"].add(asin)
        if product.get("category_path"):
            item["categories"].add(product.get("category_path"))
    out = []
    for item in grouped.values():
        item["variants"] = sorted(item["variants"], key=lambda x: (str(x.get("model") or ""), int_value(x.get("year_start")) or 0, str(x.get("engine_code") or "")))
        item["engine_code"] = " / ".join(sorted(item.pop("engines")))
        reference = vehicle_family_reference(item.get("brand"), item.get("model"))
        item["wiki_title"] = item.get("wiki_title") or reference.get("wiki_title", "")
        item["wiki_extract"] = item.get("wiki_extract") or reference.get("wiki_extract", "")
        item["zh_summary"] = reference.get("zh_summary", "")
        item["source_url"] = item.get("source_url") or reference.get("source_url", "")
        item["platform_family"] = reference.get("platform_title", "")
        if not item.get("image_url") and reference.get("image_url"):
            item["image_url"] = reference.get("image_url")
        item["related_asins"] = " | ".join(item["related_asins"])
        item["monthly_sales"] = round(item["monthly_sales"], 2)
        item["monthly_revenue"] = round(item["monthly_revenue"], 2)
        item["shared_monthly_sales"] = round(item["shared_monthly_sales"], 2)
        item["shared_monthly_revenue"] = round(item["shared_monthly_revenue"], 2)
        item["sales_scope"] = "dedup_allocated" if item.get("shared_sales_asin_count") else "direct"
        latent_asins = sorted(item.pop("hidden_asins"))
        item["hidden_asin_count"] = len(latent_asins)
        item["latent_asin_count"] = len(latent_asins)
        item["latent_asins"] = " | ".join(latent_asins)
        item["related_categories"] = " | ".join(sorted(item.pop("categories")))
        out.append(item)
    return sorted(out, key=lambda x: (str(x.get("brand") or ""), str(x.get("model") or ""), str(x.get("year_start") or "")))


def platform_label(row: dict[str, Any]) -> str:
    parts = [
        row.get("platform_name"),
        row.get("manufacturer"),
        row.get("platform_family"),
        row.get("platform_codes"),
        row.get("system_type"),
    ]
    return " ".join(str(x).strip() for x in parts if str(x or "").strip())


def platform_options() -> list[dict[str, Any]]:
    rows = query("select * from platforms order by platform_type, manufacturer, platform_name")
    urls_by_platform: dict[int, list[dict[str, Any]]] = {}
    for url_row in query("select * from platform_urls order by id"):
        urls_by_platform.setdefault(int(url_row.get("platform_id") or 0), []).append(url_row)
    for row in rows:
        row["label"] = platform_label(row)
        row["year_range"] = "-".join(str(x) for x in [row.get("year_start"), row.get("year_end")] if x not in [None, ""])
        row["platform_urls"] = urls_by_platform.get(int(row.get("id") or 0), [])
    return rows


def platform_vehicle_rows(platform_id: int | None = None) -> list[dict[str, Any]]:
    where = "where pvl.platform_id=?" if platform_id else ""
    args = (platform_id,) if platform_id else ()
    rows = query(
        f"""
        select pvl.*,
               v.brand as vehicle_brand,
               v.model as vehicle_model,
               v.generation as vehicle_generation,
               v.chassis_code as vehicle_chassis_code,
               v.year_start as vehicle_year_start,
               v.year_end as vehicle_year_end,
               v.engine_code as vehicle_engine_code,
               v.image_url as vehicle_image_url
        from platform_vehicle_links pvl
        left join vehicles v on v.id=pvl.vehicle_id
        {where}
        order by coalesce(v.brand, pvl.raw_vehicle_text), coalesce(v.model, '')
        """,
        args,
    )
    for row in rows:
        row["vehicle_label"] = vehicle_label(
            {
                "brand": row.get("vehicle_brand"),
                "model": row.get("vehicle_model"),
                "generation": row.get("vehicle_generation"),
                "chassis_code": row.get("vehicle_chassis_code"),
                "year_start": row.get("vehicle_year_start"),
                "year_end": row.get("vehicle_year_end"),
                "engine_code": row.get("vehicle_engine_code"),
            }
        ) or str(row.get("raw_vehicle_text") or "").strip()
        row["is_registered_vehicle"] = bool(row.get("vehicle_id"))
    return rows


def asin_platform_fitment_rows(asin: str = "") -> list[dict[str, Any]]:
    filters = []
    args: list[Any] = []
    if asin:
        filters.append("upper(apf.asin)=?")
        args.append(asin.upper().strip())
    where = f"where {' and '.join(filters)}" if filters else ""
    rows = query(
        f"""
        select apf.*,
               coalesce(p.platform_name, apf.platform_name) as linked_platform_name,
               coalesce(p.platform_type, apf.platform_type) as linked_platform_type,
               p.manufacturer,
               p.platform_family,
               p.platform_codes,
               p.system_type,
               p.year_start as platform_year_start,
               p.year_end as platform_year_end,
               p.representative_vehicles,
               p.image_url as platform_image_url
        from asin_platform_fitments apf
        left join platforms p on p.id=apf.platform_id
        {where}
        order by linked_platform_type, linked_platform_name, apf.id
        """,
        tuple(args),
    )
    for row in rows:
        row["platform_label"] = platform_label(
            {
                "platform_name": row.get("linked_platform_name"),
                "manufacturer": row.get("manufacturer"),
                "platform_family": row.get("platform_family"),
                "platform_codes": row.get("platform_codes"),
                "system_type": row.get("system_type"),
            }
        ) or str(row.get("linked_platform_name") or "").strip()
        row["year_range"] = "-".join(str(x) for x in [row.get("platform_year_start"), row.get("platform_year_end")] if x not in [None, ""])
        row["is_registered_platform"] = bool(row.get("platform_id"))
    return rows


def create_or_update_platform(entry: dict[str, Any], platform_id: int | None = None) -> int:
    payload = entry or {}
    year_start = int_value(payload.get("year_start"))
    year_end = int_value(payload.get("year_end"))
    if not year_start and not year_end:
        year_start, year_end = split_year_range(str(payload.get("year_range") or ""))
    platform_type = str(payload.get("platform_type") or "Engine Platform").strip() or "Engine Platform"
    platform_name = str(payload.get("platform_name") or "").strip()
    if not platform_name:
        raise HTTPException(status_code=400, detail="Platform name is required.")
    values = (
        platform_type,
        platform_name,
        str(payload.get("manufacturer") or "").strip(),
        str(payload.get("platform_family") or "").strip(),
        str(payload.get("platform_codes") or "").strip(),
        str(payload.get("system_type") or "").strip(),
        year_start,
        year_end,
        str(payload.get("representative_vehicles") or "").strip(),
        str(payload.get("platform_description") or "").strip(),
        str(payload.get("image_url") or "").strip(),
        str(payload.get("notes") or "").strip(),
        now(),
    )
    with db() as conn:
        if platform_id:
            if not conn.execute("select id from platforms where id=?", (platform_id,)).fetchone():
                raise HTTPException(status_code=404, detail="Platform not found.")
            conn.execute(
                """
                update platforms
                set platform_type=?, platform_name=?, manufacturer=?, platform_family=?, platform_codes=?,
                    system_type=?, year_start=?, year_end=?, representative_vehicles=?, platform_description=?, image_url=?, notes=?, updated_at=?
                where id=?
                """,
                (*values, platform_id),
            )
            pid = platform_id
        else:
            existing = conn.execute(
                """
                select id from platforms
                where lower(coalesce(platform_type,''))=lower(?)
                  and lower(coalesce(platform_name,''))=lower(?)
                  and lower(coalesce(manufacturer,''))=lower(?)
                limit 1
                """,
                (platform_type, platform_name, str(payload.get("manufacturer") or "").strip()),
            ).fetchone()
            if existing:
                pid = existing["id"]
                conn.execute(
                    """
                    update platforms
                    set platform_family=coalesce(nullif(?,''), platform_family),
                        platform_codes=coalesce(nullif(?,''), platform_codes),
                        system_type=coalesce(nullif(?,''), system_type),
                        year_start=coalesce(?, year_start),
                        year_end=coalesce(?, year_end),
                        representative_vehicles=coalesce(nullif(?,''), representative_vehicles),
                        platform_description=coalesce(nullif(?,''), platform_description),
                        image_url=coalesce(nullif(?,''), image_url),
                        notes=coalesce(nullif(?,''), notes),
                        updated_at=?
                    where id=?
                    """,
                    (values[3], values[4], values[5], year_start, year_end, values[8], values[9], values[10], values[11], now(), pid),
                )
            else:
                conn.execute(
                    """
                    insert into platforms(
                        platform_type,platform_name,manufacturer,platform_family,platform_codes,system_type,
                        year_start,year_end,representative_vehicles,platform_description,image_url,notes,created_at,updated_at
                    ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (*values, now()),
                )
                pid = conn.execute("select last_insert_rowid() as id").fetchone()["id"]
        if "platform_urls" in payload:
            conn.execute("delete from platform_urls where platform_id=?", (pid,))
            platform_urls = payload.get("platform_urls") or []
            if not isinstance(platform_urls, list):
                platform_urls = []
            seen_urls: set[str] = set()
            for url_row in platform_urls:
                if isinstance(url_row, str):
                    url = url_row.strip()
                    label = ""
                    notes = ""
                elif isinstance(url_row, dict):
                    url = str(url_row.get("url") or "").strip()
                    label = str(url_row.get("label") or "").strip()
                    notes = str(url_row.get("notes") or "").strip()
                else:
                    continue
                if not url or url.lower() in seen_urls:
                    continue
                seen_urls.add(url.lower())
                conn.execute(
                    "insert into platform_urls(platform_id,url,label,notes,created_at,updated_at) values(?,?,?,?,?,?)",
                    (pid, url, label, notes, now(), now()),
                )
        if platform_id and "vehicle_rows" in payload:
            conn.execute("delete from platform_vehicle_links where platform_id=?", (pid,))
        vehicle_rows = payload.get("vehicle_rows") or []
        if not isinstance(vehicle_rows, list):
            vehicle_rows = []
        raw_vehicle_texts: list[str] = []
        for vehicle_row in vehicle_rows:
            if not isinstance(vehicle_row, dict):
                continue
            row_brand = str(vehicle_row.get("brand") or "").strip()
            row_model = str(vehicle_row.get("model") or "").strip()
            row_year_range = str(vehicle_row.get("year_range") or "").strip()
            if not any([row_brand, row_model, row_year_range]):
                continue
            row_start, row_end = split_year_range(row_year_range)
            vehicle = None
            if row_brand and row_model:
                candidates = conn.execute(
                    """
                    select * from vehicles
                    where lower(coalesce(brand,''))=lower(?)
                      and lower(coalesce(model,''))=lower(?)
                    order by
                      case
                        when coalesce(year_start,0)=coalesce(?,0) and coalesce(year_end,0)=coalesce(?,0) then 0
                        when (? is null or year_start is null or year_start<=?) and (? is null or year_end is null or year_end>=?) then 1
                        else 2
                      end,
                      year_start, year_end
                    limit 1
                    """,
                    (row_brand, row_model, row_start, row_end, row_start, row_start, row_end, row_end),
                ).fetchone()
                vehicle = candidates
            if vehicle:
                exists = conn.execute(
                    "select id from platform_vehicle_links where platform_id=? and vehicle_id=? limit 1",
                    (pid, vehicle["id"]),
                ).fetchone()
                if not exists:
                    conn.execute(
                        "insert into platform_vehicle_links(platform_id,vehicle_id,raw_vehicle_text,created_at,updated_at) values(?,?,?,?,?)",
                        (pid, vehicle["id"], " ".join(x for x in [row_year_range, row_brand, row_model] if x), now(), now()),
                    )
            else:
                raw_vehicle_texts.append(" ".join(x for x in [row_year_range, row_brand, row_model] if x))
        raw_vehicle_text = str(payload.get("raw_vehicle_text") or "").strip()
        if raw_vehicle_text:
            raw_vehicle_texts.append(raw_vehicle_text)
        raw_vehicle_ids = payload.get("vehicle_ids") or payload.get("vehicle_id") or []
        if not isinstance(raw_vehicle_ids, list):
            raw_vehicle_ids = [raw_vehicle_ids]
        vehicle_ids = [int_value(x) for x in raw_vehicle_ids]
        vehicle_ids = [x for x in vehicle_ids if x]
        for vehicle_id in vehicle_ids:
            if not conn.execute("select id from vehicles where id=?", (vehicle_id,)).fetchone():
                continue
            exists = conn.execute(
                "select id from platform_vehicle_links where platform_id=? and vehicle_id=? limit 1",
                (pid, vehicle_id),
            ).fetchone()
            if not exists:
                conn.execute(
                    "insert into platform_vehicle_links(platform_id,vehicle_id,created_at,updated_at) values(?,?,?,?)",
                    (pid, vehicle_id, now(), now()),
                )
        for raw_vehicle_text in raw_vehicle_texts:
            exists = conn.execute(
                """
                select id from platform_vehicle_links
                where platform_id=? and vehicle_id is null and lower(coalesce(raw_vehicle_text,''))=lower(?)
                limit 1
                """,
                (pid, raw_vehicle_text),
            ).fetchone()
            if not exists:
                conn.execute(
                    "insert into platform_vehicle_links(platform_id,raw_vehicle_text,created_at,updated_at) values(?,?,?,?)",
                    (pid, raw_vehicle_text, now(), now()),
                )
    return int(pid)


def platform_library_from_fitments(product_library: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    source_rows = product_library if product_library is not None else build_product_library()
    library = {str(row.get("asin") or "").upper(): row for row in source_rows}
    vehicles_by_platform: dict[int, list[dict[str, Any]]] = {}
    for link in platform_vehicle_rows():
        vehicles_by_platform.setdefault(int(link.get("platform_id") or 0), []).append(link)
    fitments = asin_platform_fitment_rows()
    fitments_by_platform: dict[int, list[dict[str, Any]]] = {}
    generic_fitments: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for fitment in fitments:
        platform_id = int(fitment.get("platform_id") or 0)
        if platform_id:
            fitments_by_platform.setdefault(platform_id, []).append(fitment)
        else:
            platform_type = str(fitment.get("linked_platform_type") or fitment.get("platform_type") or "通用适配").strip() or "通用适配"
            platform_name = str(fitment.get("linked_platform_name") or fitment.get("platform_name") or "通用适配").strip() or "通用适配"
            generic_fitments.setdefault((platform_type, platform_name), []).append(fitment)
    generic_fitments.setdefault(("通用适配", "通用适配"), [])
    rows: list[dict[str, Any]] = []
    for platform in platform_options():
        pid = int(platform["id"])
        asin_rows = fitments_by_platform.get(pid, [])
        asins: list[str] = []
        categories: set[str] = set()
        monthly_sales = 0.0
        monthly_revenue = 0.0
        for fitment in asin_rows:
            asin = str(fitment.get("asin") or "").upper()
            product = library.get(asin, {})
            if asin and asin not in asins:
                asins.append(asin)
                monthly_sales += float(product.get("monthly_sales") or 0)
                monthly_revenue += float(product.get("monthly_revenue") or 0)
            if product.get("category_path"):
                categories.add(product.get("category_path"))
        links = vehicles_by_platform.get(pid, [])
        rows.append(
            {
                **platform,
                "platform_id": pid,
                "library_key": f"platform_{pid}",
                "platform_label": platform.get("label"),
                "asin_count": len(asins),
                "monthly_sales": monthly_sales,
                "monthly_revenue": monthly_revenue,
                "related_asins": " | ".join(asins),
                "related_categories": " | ".join(sorted(categories)),
                "linked_vehicle_count": sum(1 for link in links if link.get("vehicle_id")),
                "unregistered_vehicle_count": sum(1 for link in links if not link.get("vehicle_id")),
                "linked_vehicles": links,
                "fitments": asin_rows,
            }
        )
    for (platform_type, platform_name), asin_rows in generic_fitments.items():
        asins: list[str] = []
        categories: set[str] = set()
        monthly_sales = 0.0
        monthly_revenue = 0.0
        for fitment in asin_rows:
            asin = str(fitment.get("asin") or "").upper()
            product = library.get(asin, {})
            if asin and asin not in asins:
                asins.append(asin)
                monthly_sales += float(product.get("monthly_sales") or 0)
                monthly_revenue += float(product.get("monthly_revenue") or 0)
            if product.get("category_path"):
                categories.add(product.get("category_path"))
        rows.append(
            {
                "id": None,
                "platform_id": None,
                "library_key": f"generic::{platform_type}::{platform_name}",
                "platform_type": platform_type,
                "platform_name": platform_name,
                "platform_label": platform_name,
                "platform_description": "不限定具体车型或平台的常规适配收纳项。",
                "asin_count": len(asins),
                "monthly_sales": monthly_sales,
                "monthly_revenue": monthly_revenue,
                "related_asins": " | ".join(asins),
                "related_categories": " | ".join(sorted(categories)),
                "linked_vehicle_count": 0,
                "unregistered_vehicle_count": 0,
                "linked_vehicles": [],
                "fitments": asin_rows,
                "is_generic_fitment": True,
            }
        )
    return sorted(rows, key=lambda x: (str(x.get("platform_type") or ""), str(x.get("manufacturer") or ""), str(x.get("platform_name") or "")))


def latest_by_asin(rows: list[dict[str, Any]], date_key: str = "created_at") -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        asin = str(row.get("asin") or "").upper().strip()
        if not asin:
            continue
        if asin not in result or str(row.get(date_key) or "") >= str(result[asin].get(date_key) or ""):
            result[asin] = row
    return result


DEFAULT_SCORE_WEIGHTS: dict[str, float] = {
    "demand": 25,
    "revenue": 25,
    "bsr": 15,
    "profit": 10,
    "review_barrier": 10,
    "seller_competition": 10,
    "fitment": 0,
    "lane": 0,
    "keyword": 5,
    "manual": 0,
}

SCORE_WEIGHT_LABELS: dict[str, str] = {
    "demand": "销量",
    "revenue": "销售额",
    "bsr": "BSR",
    "profit": "利润",
    "review_barrier": "评论壁垒",
    "seller_competition": "竞品卖家数",
    "fitment": "适配车型",
    "lane": "改装赛道",
    "keyword": "关键词趋势",
    "manual": "人工判断",
}


def normalize_score_weights(weights: dict[str, Any] | None = None) -> dict[str, float]:
    merged = DEFAULT_SCORE_WEIGHTS.copy()
    for key, value in (weights or {}).items():
        if key in merged:
            parsed = number(value)
            if parsed is not None and parsed >= 0:
                merged[key] = parsed
    total = sum(merged.values())
    if total <= 0:
        return DEFAULT_SCORE_WEIGHTS.copy()
    return {key: round(value * 100 / total, 4) for key, value in merged.items()}


def current_score_weights() -> dict[str, float]:
    rows = query("select weights_json from score_weight_profiles where profile_name='default' limit 1")
    if not rows:
        return normalize_score_weights()
    try:
        return normalize_score_weights(json.loads(rows[0].get("weights_json") or "{}"))
    except json.JSONDecodeError:
        return normalize_score_weights()


def next_month(period: str) -> str:
    match = re.fullmatch(r"(20\d{2})-(\d{1,2})", str(period or ""))
    if not match:
        dt = datetime.now()
        return f"{dt.year}-{dt.month:02d}"
    year, month = int(match.group(1)), int(match.group(2))
    month += 1
    if month > 12:
        year += 1
        month = 1
    return f"{year}-{month:02d}"


def add_months(period: str, offset: int) -> str:
    match = re.fullmatch(r"(20\d{2})-(\d{1,2})", str(period or ""))
    if not match:
        dt = datetime.now()
        year, month = dt.year, dt.month
    else:
        year, month = int(match.group(1)), int(match.group(2))
    month_index = year * 12 + month - 1 + offset
    return f"{month_index // 12}-{month_index % 12 + 1:02d}"


def linear_forecast(values: list[float], periods: int = 12) -> list[float]:
    clean = [float(v) for v in values if v is not None and float(v) >= 0]
    if not clean:
        return [0.0] * periods
    if len(clean) == 1:
        return [round(clean[0], 1)] * periods
    recent = clean[-12:]
    n = len(recent)
    xs = list(range(n))
    mean_x = sum(xs) / n
    mean_y = sum(recent) / n
    denom = sum((x - mean_x) ** 2 for x in xs) or 1
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, recent)) / denom
    intercept = mean_y - slope * mean_x
    return [round(max(0, intercept + slope * (n + i)), 1) for i in range(periods)]


def forecast_profit_model(asin: str, library: dict[str, Any], text_latest: dict[str, Any], sales_rows: list[dict[str, Any]]) -> dict[str, Any]:
    monthly_rows = [
        row for row in sales_rows
        if re.fullmatch(r"20\d{2}-\d{1,2}", str(row.get("period") or "")) and number(row.get("units")) is not None
    ]
    monthly_rows = sorted(monthly_rows, key=lambda r: str(r.get("period") or ""))
    history_units = [number(row.get("units")) for row in monthly_rows]
    if not history_units:
        base_units = number(library.get("monthly_sales")) or number(text_latest.get("monthly_sales")) or 0
        history_units = [base_units]
    price = number(library.get("price")) or number(text_latest.get("price")) or 0
    if not price:
        revenue_unit_pairs = [
            (number(row.get("revenue")), number(row.get("units")))
            for row in sales_rows
            if number(row.get("revenue")) is not None and number(row.get("units")) not in [None, 0]
        ]
        if revenue_unit_pairs:
            price = round(sum(rev / units for rev, units in revenue_unit_pairs if rev is not None and units) / len(revenue_unit_pairs), 2)
    unit_profit = (
        number(library.get("true_profit_per_unit_est"))
        or number(text_latest.get("true_profit_per_unit_est"))
        or number(library.get("estimated_fba_profit_per_unit"))
        or number(text_latest.get("estimated_fba_profit_per_unit"))
        or 0
    )
    start_period = next_month(monthly_rows[-1]["period"]) if monthly_rows else next_month(datetime.now().strftime("%Y-%m"))
    forecast_units = linear_forecast([v or 0 for v in history_units], 12)
    rows = []
    for i, units in enumerate(forecast_units):
        period = add_months(start_period, i)
        gmv = round(units * price, 2)
        profit = round(units * unit_profit, 2)
        rows.append({"period": period, "forecast_units": units, "forecast_gmv": gmv, "forecast_profit": profit})
    return {
        "asin": asin,
        "method": "last_12_month_linear_trend_or_flat_true_profit_estimate",
        "price": price,
        "unit_profit": unit_profit,
        "history_months": len(monthly_rows),
        "total_forecast_units": round(sum(row["forecast_units"] for row in rows), 1),
        "total_forecast_gmv": round(sum(row["forecast_gmv"] for row in rows), 2),
        "total_forecast_profit": round(sum(row["forecast_profit"] for row in rows), 2),
        "rows": rows,
    }


EDIT_FIELDS = [
    "custom_name", "amazon_title", "brand", "category_path", "price", "monthly_sales",
    "monthly_revenue", "small_bsr", "large_bsr", "rating_avg", "review_count",
    "first_available_date", "modification_lane", "vehicle_fitment", "fitment_years",
    "fitment_models", "replace_part_numbers", "material", "connector_type",
    "amazon_url", "image_url", "fitment_type", "fitment_suggestion_json", "notes",
]


def usable_product_title(value: Any) -> str:
    title = re.sub(r"\s+", " ", str(value or "")).strip(" ;?,-")
    if not title or title.lower() in {"hide", "my list"}:
        return ""
    if title.lower().startswith(("asin:", "brand:", "seller:", "fulfillment:", "keyword distribution")):
        return ""
    if title.count("�") > 6 or "����" in title:
        return ""
    if len(title) > 160 and re.search(r"#\s*\d|PPC|FBA|Prime|Keyword|Rating|Price|Revenue|Launch Date", title, re.I):
        return ""
    return title


def upsert_product_edit(asin: str, values: dict[str, Any]) -> dict[str, Any]:
    asin = asin.upper().strip()
    if not asin:
        raise HTTPException(status_code=400, detail="ASIN is required")
    existing_rows = query("select * from product_edits where upper(asin)=?", (asin,))
    existing = existing_rows[0] if existing_rows else {}
    payload = {}
    for field in EDIT_FIELDS:
        incoming = values.get(field) if field in values else None
        payload[field] = incoming if incoming not in [None, ""] else existing.get(field)
    for field in ["price", "monthly_sales", "monthly_revenue", "small_bsr", "large_bsr", "rating_avg", "review_count"]:
        payload[field] = number(payload.get(field))
    if not payload.get("amazon_url"):
        payload["amazon_url"] = amazon_us_url(asin)
    payload["updated_at"] = now()
    columns = ["asin"] + EDIT_FIELDS + ["updated_at"]
    placeholders = ",".join(["?"] * len(columns))
    updates = ",".join([f"{field}=excluded.{field}" for field in EDIT_FIELDS + ["updated_at"]])
    with db() as conn:
        conn.execute(
            f"""
            insert into product_edits({",".join(columns)})
            values({placeholders})
            on conflict(asin) do update set {updates}
            """,
            [asin] + [payload.get(field) for field in EDIT_FIELDS] + [payload["updated_at"]],
        )
    return {"asin": asin, **payload}


def product_edit_values_from_parsed(parsed: dict[str, Any]) -> dict[str, Any]:
    title = str(parsed.get("title") or parsed.get("amazon_title") or "").strip()
    values = {
        "amazon_title": usable_product_title(title),
        "brand": parsed.get("brand"),
        "price": parsed.get("price"),
        "monthly_sales": parsed.get("monthly_sales"),
        "monthly_revenue": parsed.get("monthly_revenue"),
        "small_bsr": parsed.get("small_bsr"),
        "large_bsr": parsed.get("large_bsr"),
        "rating_avg": parsed.get("rating_avg"),
        "review_count": parsed.get("rating_count") or parsed.get("review_count"),
        "first_available_date": parsed.get("launch_date"),
        "modification_lane": parsed.get("modification_lane"),
        "vehicle_fitment": " | ".join(
            x for x in [parsed.get("fitment_years"), parsed.get("fitment_models")] if x
        ),
        "fitment_years": parsed.get("fitment_years"),
        "fitment_models": parsed.get("fitment_models"),
        "replace_part_numbers": parsed.get("replace_part_numbers"),
        "material": parsed.get("material"),
        "connector_type": parsed.get("connector_type"),
        "amazon_url": amazon_us_url(str(parsed.get("asin") or "")),
        "fitment_type": parsed.get("fitment_type"),
        "fitment_suggestion_json": parsed.get("fitment_suggestion_json"),
    }
    return {k: v for k, v in values.items() if v not in [None, ""]}


def ensure_product_library_basic_info(asin: str, parsed: dict[str, Any] | None = None, fetch: bool = True) -> dict[str, Any]:
    asin = asin.upper().strip()
    if not asin:
        raise HTTPException(status_code=400, detail="ASIN is required")
    saved: dict[str, Any] = {}
    if parsed:
        saved = upsert_product_edit(asin, product_edit_values_from_parsed({**parsed, "asin": asin}))
    existing = (query("select * from product_edits where upper(asin)=?", (asin,)) or [{}])[0]
    needs_fetch = fetch and any(not existing.get(field) for field in ["amazon_title", "brand", "image_url", "category_path"])
    warning = ""
    if needs_fetch:
        try:
            result = add_amazon_url({"asin": asin, "url": amazon_us_url(asin)})
            saved = result.get("saved") or saved
            warning = result.get("warning") or ""
        except HTTPException as exc:
            warning = str(exc.detail)
        except Exception as exc:
            warning = str(exc)
    if not saved:
        saved = upsert_product_edit(asin, {"amazon_url": amazon_us_url(asin)})
    return {"asin": asin, "saved": saved, "warning": warning}


def parse_suggestion_json(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        data = json.loads(str(value))
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def sanitize_fitment_suggestion(suggestion: dict[str, Any]) -> dict[str, Any]:
    if not suggestion:
        return {}
    cleaned = dict(suggestion)
    vehicles: list[dict[str, Any]] = []
    seen: set[tuple[str, str, int, int]] = set()
    for vehicle in suggestion.get("candidate_vehicles") or []:
        model = re.sub(r"[^a-z0-9]+", "", str(vehicle.get("model") or "").lower())
        if not model or model in {"note", "notes", "only", "fitment", "compatible"} or re.fullmatch(r"\d{1,3}", model):
            continue
        key = (
            str(vehicle.get("brand") or "").strip().lower(),
            model,
            int_value(vehicle.get("year_start")),
            int_value(vehicle.get("year_end")),
        )
        if key in seen:
            continue
        seen.add(key)
        vehicles.append(vehicle)
    cleaned["candidate_vehicles"] = vehicles
    return cleaned


def product_fitment_suggestion(library: dict[str, Any], edit: dict[str, Any], text_rows: list[dict[str, Any]]) -> dict[str, Any]:
    for source in [edit, *(text_rows or [])]:
        suggestion = parse_suggestion_json(source.get("fitment_suggestion_json") if source else "")
        if suggestion:
            return sanitize_fitment_suggestion(suggestion)
    latest_text = text_rows[0] if text_rows else {}
    return sanitize_fitment_suggestion(fitment_type_suggestion(
        edit.get("amazon_title") or library.get("amazon_title") or latest_text.get("title"),
        edit.get("brand") or library.get("brand") or latest_text.get("brand"),
        latest_text.get("about_items"),
        edit.get("vehicle_fitment") or library.get("vehicle_fitment"),
        edit.get("fitment_years") or library.get("fitment_years") or latest_text.get("fitment_years"),
        edit.get("fitment_models") or library.get("fitment_models") or latest_text.get("fitment_models"),
        latest_text.get("raw_text"),
        edit.get("notes"),
    ))


def extract_asin_from_url_or_text(value: str) -> str:
    match = ASIN_RE.search((value or "").upper())
    return match.group(0).upper() if match else ""


def amazon_us_url(asin: str) -> str:
    return f"https://www.amazon.com/dp/{asin.upper().strip()}"


def amazon_fetch_urls(asin: str, url: str = "") -> list[str]:
    asin = asin.upper().strip()
    urls = [f"{amazon_us_url(asin)}?th=1&psc=1", amazon_us_url(asin)]
    if url:
        urls.append(url)
        sep = "&" if "?" in url else "?"
        urls.append(f"{url}{sep}th=1&psc=1")
    seen: set[str] = set()
    return [x for x in urls if x and not (x in seen or seen.add(x))]


def text_between(pattern: str, source: str) -> str:
    match = re.search(pattern, source, re.I | re.S)
    if not match:
        return ""
    value = re.sub(r"<[^>]+>", " ", match.group(1))
    return html.unescape(re.sub(r"\s+", " ", value)).strip()


def best_amazon_image_url(page: str) -> str:
    image_urls: list[tuple[int, str]] = []
    for match in re.finditer(r'data-a-dynamic-image=["\']([^"\']+)["\']', page, re.I | re.S):
        raw = html.unescape(match.group(1))
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            data = {}
        for url, size in data.items():
            area = 0
            if isinstance(size, list) and len(size) >= 2:
                area = int((size[0] or 0) * (size[1] or 0))
            image_urls.append((area, url))
    for pattern in [
        r'"hiRes"\s*:\s*"([^"]+)"',
        r"'hiRes'\s*:\s*'([^']+)'",
        r'"large"\s*:\s*"([^"]+)"',
        r"'large'\s*:\s*'([^']+)'",
        r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'<img[^>]+id=["\']landingImage["\'][^>]+data-old-hires=["\']([^"\']+)["\']',
        r'<img[^>]+id=["\']landingImage["\'][^>]+src=["\']([^"\']+)["\']',
    ]:
        for match in re.finditer(pattern, page, re.I | re.S):
            image_urls.append((10**9 if "hiRes" in pattern or "og:image" in pattern else 1, match.group(1)))
    if not image_urls:
        return ""
    return html.unescape(sorted(image_urls, key=lambda item: item[0], reverse=True)[0][1]).replace("\\/", "/")


def extract_amazon_category_path(page: str) -> str:
    breadcrumb_match = re.search(
        r'id=["\']wayfinding-breadcrumbs_feature_div["\'][^>]*>(.*?)</ul>',
        page,
        re.I | re.S,
    )
    if breadcrumb_match:
        crumbs = [
            re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", crumb))).strip()
            for crumb in re.findall(r"<a[^>]*>(.*?)</a>", breadcrumb_match.group(1), re.I | re.S)
        ]
        crumbs = [crumb for crumb in crumbs if crumb]
        if crumbs:
            return " > ".join(crumbs)
    description = text_between(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']', page)
    desc_match = re.search(r":\s*([^:]+?)\s*-\s*Amazon\.com", description, re.I)
    title_category = ""
    title = text_between(r"<title[^>]*>(.*?)</title>", page)
    title_match = re.search(r"\s:\s*([^:]+?)\s*$", title)
    if title_match:
        title_category = title_match.group(1).strip()
    if desc_match and title_category:
        return f"{title_category} > {desc_match.group(1).strip()}"
    return title_category


def extract_amazon_public_fields_from_page(page: str) -> dict[str, Any]:
    title = text_between(r'id=["\']productTitle["\'][^>]*>(.*?)</span>', page)
    if not title:
        title = text_between(r"<title[^>]*>(.*?)</title>", page)
        title = re.sub(r"\s*:\s*Amazon\..*$", "", title, flags=re.I).strip()
    brand = (
        text_between(r'id=["\']bylineInfo["\'][^>]*>(.*?)</a>', page)
        or text_between(r'id=["\']bylineInfo["\'][^>]*>(.*?)</span>', page)
        or text_between(r'id=["\']brand["\'][^>]*>(.*?)</[^>]+>', page)
    )
    brand = re.sub(r"^(Visit the|Brand:)\s+", "", brand, flags=re.I).replace(" Store", "").strip()
    rating_avg = first_number(r'([0-5]\.[0-9])\s+out of 5 stars', page)
    image_url = best_amazon_image_url(page)
    category_path = extract_amazon_category_path(page)
    bullets = []
    bullets_block = re.search(r'id=["\']feature-bullets["\'][^>]*>(.*?)</div>', page, re.I | re.S)
    if bullets_block:
        bullets = [
            re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", item))).strip()
            for item in re.findall(r"<li[^>]*>(.*?)</li>", bullets_block.group(1), re.I | re.S)
        ]
        bullets = [item for item in bullets if item and "make sure this fits" not in item.lower()]
    description = (
        text_between(r'id=["\']productDescription["\'][^>]*>(.*?)</div>', page)
        or text_between(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']', page)
    )
    fields = {
        "amazon_title": title,
        "brand": brand,
        "rating_avg": rating_avg,
        "image_url": image_url,
        "category_path": category_path,
        "bullet_points": "\n".join(bullets),
        "product_description": description,
    }
    return {k: v for k, v in fields.items() if v not in [None, ""]}


def wiki_clean_text(value: str) -> str:
    text = re.sub(r"<ref[^>]*>.*?</ref>", " ", str(value or ""), flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\{\{[^{}]*\}\}", " ", text)
    text = re.sub(r"\[\[(?:[^|\]]+\|)?([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"\[[^\]]+\]", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def wiki_json(url: str) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "AutoMarketIntel/1.0 local vehicle fitment verifier",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=6) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def wikipedia_title_candidates(brand: str, model: str) -> list[str]:
    brand = re.sub(r"\s+", " ", str(brand or "").strip())
    model = re.sub(r"\s+", " ", str(model or "").strip())
    text = f"{brand} {model}".strip()
    rules = [
        (r"\bChevrolet\s+Silverado\b", "Chevrolet Silverado"),
        (r"\bGMC\s+Sierra\b", "GMC Sierra"),
        (r"\bGMC\s+Yukon\b", "GMC Yukon"),
        (r"\bCadillac\s+Escalade\b", "Cadillac Escalade"),
        (r"\bChevrolet\s+Avalanche\b", "Chevrolet Avalanche"),
        (r"\bChevrolet\s+Suburban\b", "Chevrolet Suburban"),
        (r"\bChevrolet\s+Tahoe\b", "Chevrolet Tahoe"),
    ]
    candidates: list[str] = []
    for pattern, title in rules:
        if re.search(pattern, text, re.I):
            candidates.append(title)
    candidates.append(text)
    unique = []
    seen = set()
    for candidate in candidates:
        clean = re.sub(r"\s+", " ", candidate).strip()
        key = clean.lower()
        if clean and key not in seen:
            unique.append(clean)
            seen.add(key)
    return unique


def fetch_wikipedia_summary(title: str) -> dict[str, Any] | None:
    url_title = urllib.parse.quote(title.replace(" ", "_"), safe="")
    url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{url_title}"
    try:
        data = wiki_json(url)
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError):
        return None
    if str(data.get("type") or "").lower() == "disambiguation":
        return None
    return data


def fetch_wikipedia_wikitext(title: str) -> str:
    params = urllib.parse.urlencode({
        "action": "query",
        "prop": "revisions",
        "rvprop": "content",
        "rvslots": "main",
        "format": "json",
        "titles": title,
    })
    try:
        data = wiki_json(f"https://en.wikipedia.org/w/api.php?{params}")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError):
        return ""
    pages = (data.get("query") or {}).get("pages") or {}
    for page in pages.values():
        revisions = page.get("revisions") or []
        if not revisions:
            continue
        revision = revisions[0]
        slots = revision.get("slots") or {}
        main = slots.get("main") or {}
        return str(main.get("*") or revision.get("*") or "")
    return ""


def wikipedia_vehicle_evidence(title: str) -> dict[str, Any] | None:
    summary = fetch_wikipedia_summary(title)
    if not summary:
        return None
    page_title = str(summary.get("title") or title)
    wikitext = fetch_wikipedia_wikitext(page_title)
    fields: dict[str, str] = {}
    for key in ["production", "platform", "engine", "body_style", "layout"]:
        match = re.search(rf"^\|\s*{re.escape(key)}\s*=\s*(.+)$", wikitext, re.I | re.M)
        if match:
            fields[key] = wiki_clean_text(match.group(1))
    image_url = ""
    thumbnail = summary.get("thumbnail") or {}
    original = summary.get("originalimage") or {}
    image_url = str(original.get("source") or thumbnail.get("source") or "")
    content_urls = summary.get("content_urls") or {}
    desktop = content_urls.get("desktop") or {}
    extract = wiki_clean_text(str(summary.get("extract") or ""))
    combined = " ".join([extract, *fields.values()])
    year_ranges = [
        (int(a), int(b))
        for a, b in re.findall(r"\b((?:19|20)\d{2})\s*(?:-|–|—|to)\s*((?:19|20)\d{2})\b", combined)
    ]
    engines = sorted(set(re.findall(r"\b[0-9]\.[0-9]\s*L\b", combined, re.I)))
    return {
        "title": page_title,
        "url": str(desktop.get("page") or f"https://en.wikipedia.org/wiki/{urllib.parse.quote(page_title.replace(' ', '_'))}"),
        "extract": extract,
        "image_url": image_url,
        "production": fields.get("production", ""),
        "platform": fields.get("platform", ""),
        "engine": fields.get("engine", ""),
        "body_style": fields.get("body_style", ""),
        "layout": fields.get("layout", ""),
        "year_ranges": year_ranges,
        "engine_tokens": engines,
    }


def year_ranges_overlap(a_start: int | None, a_end: int | None, ranges: list[tuple[int, int]]) -> bool | None:
    if not a_start and not a_end:
        return None
    if not ranges:
        return None
    start = a_start or a_end
    end = a_end or a_start
    if not start or not end:
        return None
    return any(start <= r_end and end >= r_start for r_start, r_end in ranges)


def vehicle_engine_tokens(engine_code: Any) -> list[str]:
    return sorted(set(re.findall(r"\b[0-9]\.[0-9]\s*L\b", str(engine_code or ""), re.I)))


def enrich_vehicle_from_wikipedia(vehicle_id: int, apply_update: bool = True) -> dict[str, Any]:
    rows = query("select * from vehicles where id=?", (vehicle_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="Vehicle not found")
    vehicle = rows[0]
    searched = wikipedia_title_candidates(str(vehicle.get("brand") or ""), str(vehicle.get("model") or ""))
    evidence = None
    for title in searched:
        evidence = wikipedia_vehicle_evidence(title)
        if evidence:
            break
    if not evidence:
        return {"ok": False, "vehicle_id": vehicle_id, "searched": searched, "message": "No Wikipedia page found"}

    year_overlap = year_ranges_overlap(int_value(vehicle.get("year_start")), int_value(vehicle.get("year_end")), evidence.get("year_ranges") or [])
    local_engines = vehicle_engine_tokens(vehicle.get("engine_code"))
    wiki_engine_text = " ".join([str(x) for x in evidence.get("engine_tokens") or []] + [str(evidence.get("engine") or "")]).lower()
    engine_matches = [token for token in local_engines if token.lower() in wiki_engine_text]
    confidence = "High" if year_overlap is True and (not local_engines or engine_matches) else "Medium" if year_overlap is not False else "Review"
    note = (
        f"Wikipedia校对 {datetime.now().strftime('%Y-%m-%d')}: {evidence['title']} | "
        f"production={evidence.get('production') or 'n/a'} | platform={evidence.get('platform') or 'n/a'} | "
        f"engine_match={','.join(engine_matches) or 'n/a'} | year_overlap={year_overlap} | {evidence['url']}"
    )
    if apply_update:
        current_notes = str(vehicle.get("notes") or "").strip()
        notes = current_notes if note in current_notes else "\n".join(x for x in [current_notes, note] if x)
        image_url = str(vehicle.get("image_url") or "").strip() or str(evidence.get("image_url") or "").strip()
        with db() as conn:
            conn.execute(
                """
                update vehicles
                set image_url=?, wiki_title=?, wiki_extract=?, source_url=?, notes=?, updated_at=?
                where id=?
                """,
                (
                    image_url,
                    evidence.get("title") or "",
                    evidence.get("extract") or "",
                    evidence.get("url") or "",
                    notes,
                    now(),
                    vehicle_id,
                ),
            )
            conn.execute(
                """
                update asin_fitments
                set fitment_confidence=case
                        when ?='High' and coalesce(fitment_confidence,'') in ('','Medium') then 'High'
                        else fitment_confidence
                    end,
                    fitment_note=case
                        when instr(coalesce(fitment_note,''), ?) = 0 then trim(coalesce(fitment_note,'') || char(10) || ?)
                        else fitment_note
                    end,
                    updated_at=?
                where vehicle_id=?
                """,
                (confidence, evidence["url"], note, now(), vehicle_id),
            )
    return {
        "ok": True,
        "vehicle_id": vehicle_id,
        "searched": searched,
        "confidence": confidence,
        "year_overlap": year_overlap,
        "engine_matches": engine_matches,
        "evidence": evidence,
    }


def fetch_amazon_page(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def fetch_amazon_public_fields(url: str, asin: str = "") -> dict[str, Any]:
    asin = (asin or extract_asin_from_url_or_text(url)).upper().strip()
    if not asin:
        raise HTTPException(status_code=400, detail="Cannot find ASIN in the URL. Please enter ASIN manually.")
    last_robot_check = False
    last_error = ""
    for fetch_url in amazon_fetch_urls(asin, url):
        try:
            page = fetch_amazon_page(fetch_url)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = str(exc)
            continue
        if "captcha" in page.lower() or "robot check" in page.lower():
            last_robot_check = True
            continue
        fields = extract_amazon_public_fields_from_page(page)
        if fields:
            return fields
    if last_robot_check:
        raise HTTPException(status_code=409, detail="Amazon returned captcha/robot check. URL has been saved, please use screenshot or pasted text for fields.")
    raise HTTPException(status_code=502, detail=f"Amazon page did not expose readable product fields. {last_error}".strip())


def update_category_related_asin_images(
    category_id: int,
    limit: int = 30,
    delay_seconds: float = 0,
    stop_on_robot_check: bool = False,
) -> dict[str, Any]:
    rows = query(
        """
        select id, asin
        from category_related_asin
        where category_id=?
          and coalesce(image_url, '')=''
        order by coalesce(ranking, 999999), coalesce(monthly_sales, 0) desc
        limit ?
        """,
        (category_id, limit),
    )
    items: list[dict[str, Any]] = []
    updated = 0
    robot_check = False
    with db() as conn:
        for row in rows:
            asin = str(row.get("asin") or "").upper().strip()
            if delay_seconds > 0 and items:
                time.sleep(delay_seconds)
            if not asin or not ASIN_RE.fullmatch(asin):
                items.append({"asin": asin, "updated": False, "warning": "Invalid ASIN"})
                continue
            try:
                fields = fetch_amazon_public_fields(amazon_us_url(asin), asin)
                image_url = str(fields.get("image_url") or "").strip()
                if image_url:
                    conn.execute("update category_related_asin set image_url=? where id=?", (image_url, row["id"]))
                    updated += 1
                    items.append({"asin": asin, "updated": True, "image_url": image_url})
                else:
                    items.append({"asin": asin, "updated": False, "warning": "No image found"})
            except HTTPException as exc:
                warning = str(exc.detail)
                items.append({"asin": asin, "updated": False, "warning": warning})
                if stop_on_robot_check and ("captcha" in warning.lower() or "robot check" in warning.lower()):
                    robot_check = True
                    break
            except Exception as exc:
                items.append({"asin": asin, "updated": False, "warning": str(exc)})
    return {"checked": len(items), "selected": len(rows), "updated": updated, "robot_check": robot_check, "items": items}


IMAGE_BACKFILL_STOP = threading.Event()
IMAGE_BACKFILL_LOCK = threading.Lock()
IMAGE_BACKFILL_THREAD: threading.Thread | None = None
IMAGE_BACKFILL_STATE: dict[str, Any] = {
    "enabled": AUTO_IMAGE_BACKFILL_ENABLED,
    "running": False,
    "started_at": "",
    "last_run_at": "",
    "last_category_id": None,
    "checked": 0,
    "updated": 0,
    "robot_check_count": 0,
    "last_warning": "",
    "last_items": [],
}


def sync_category_images_from_product_edits() -> int:
    with db() as conn:
        conn.execute(
            """
            update category_related_asin
            set image_url=(
                select p.image_url
                from product_edits p
                where upper(p.asin)=upper(category_related_asin.asin)
                  and coalesce(p.image_url,'')<>''
                limit 1
            )
            where coalesce(image_url,'')=''
              and exists (
                select 1
                from product_edits p
                where upper(p.asin)=upper(category_related_asin.asin)
                  and coalesce(p.image_url,'')<>''
              )
            """
        )
        return int(conn.total_changes)


def category_ids_needing_images() -> list[int]:
    return [
        int(row["id"])
        for row in query(
            """
            select c.id, count(r.id) as missing_count
            from category_market_library c
            join category_related_asin r on r.category_id=c.id
            where coalesce(c.status,'') <> 'archived_duplicate'
              and coalesce(r.image_url,'')=''
            group by c.id
            order by missing_count desc, c.id
            """
        )
    ]


def image_backfill_worker() -> None:
    with IMAGE_BACKFILL_LOCK:
        IMAGE_BACKFILL_STATE.update({"running": True, "started_at": now(), "last_warning": ""})
    while not IMAGE_BACKFILL_STOP.is_set():
        try:
            if not wait_until_background_idle(IMAGE_BACKFILL_STOP):
                break
            synced = sync_category_images_from_product_edits()
            if synced:
                with IMAGE_BACKFILL_LOCK:
                    IMAGE_BACKFILL_STATE["updated"] += synced
            ids = category_ids_needing_images()
            if not ids:
                with IMAGE_BACKFILL_LOCK:
                    IMAGE_BACKFILL_STATE.update({"last_run_at": now(), "last_warning": "All category images are filled."})
                IMAGE_BACKFILL_STOP.wait(IMAGE_BACKFILL_CYCLE_DELAY_SECONDS)
                continue
            robot_pause = False
            for category_id in ids:
                if IMAGE_BACKFILL_STOP.is_set():
                    break
                result = update_category_related_asin_images(
                    category_id,
                    limit=IMAGE_BACKFILL_BATCH_PER_CATEGORY,
                    delay_seconds=IMAGE_BACKFILL_ITEM_DELAY_SECONDS,
                    stop_on_robot_check=True,
                )
                first_warning = next((str(item.get("warning") or "") for item in result.get("items") or [] if item.get("warning")), "")
                with IMAGE_BACKFILL_LOCK:
                    IMAGE_BACKFILL_STATE["last_run_at"] = now()
                    IMAGE_BACKFILL_STATE["last_category_id"] = category_id
                    IMAGE_BACKFILL_STATE["checked"] += int(result.get("checked") or 0)
                    IMAGE_BACKFILL_STATE["updated"] += int(result.get("updated") or 0)
                    IMAGE_BACKFILL_STATE["last_warning"] = first_warning
                    IMAGE_BACKFILL_STATE["last_items"] = (result.get("items") or [])[-10:]
                    if result.get("robot_check"):
                        IMAGE_BACKFILL_STATE["robot_check_count"] += 1
                if result.get("robot_check"):
                    robot_pause = True
                    break
                IMAGE_BACKFILL_STOP.wait(5)
            IMAGE_BACKFILL_STOP.wait(900 if robot_pause else IMAGE_BACKFILL_CYCLE_DELAY_SECONDS)
        except Exception as exc:
            with IMAGE_BACKFILL_LOCK:
                IMAGE_BACKFILL_STATE.update({"last_run_at": now(), "last_warning": str(exc)})
            IMAGE_BACKFILL_STOP.wait(IMAGE_BACKFILL_CYCLE_DELAY_SECONDS)
    with IMAGE_BACKFILL_LOCK:
        IMAGE_BACKFILL_STATE["running"] = False


def start_image_backfill_worker() -> None:
    global IMAGE_BACKFILL_THREAD
    if not AUTO_IMAGE_BACKFILL_ENABLED:
        return
    if IMAGE_BACKFILL_THREAD and IMAGE_BACKFILL_THREAD.is_alive():
        return
    IMAGE_BACKFILL_STOP.clear()
    IMAGE_BACKFILL_THREAD = threading.Thread(target=image_backfill_worker, name="image-backfill", daemon=True)
    IMAGE_BACKFILL_THREAD.start()


VEHICLE_WIKI_STOP = threading.Event()
VEHICLE_WIKI_LOCK = threading.Lock()
VEHICLE_WIKI_THREAD: threading.Thread | None = None
VEHICLE_WIKI_FAILURE_COOLDOWN: dict[int, float] = {}
VEHICLE_WIKI_STATE: dict[str, Any] = {
    "enabled": AUTO_VEHICLE_WIKI_BACKFILL_ENABLED,
    "running": False,
    "started_at": "",
    "last_run_at": "",
    "last_vehicle_id": None,
    "checked": 0,
    "updated": 0,
    "failed": 0,
    "last_warning": "",
    "last_items": [],
}


def vehicle_ids_needing_wiki(limit: int = 100) -> list[int]:
    rows = query(
        """
        select id
        from vehicles
        where coalesce(brand,'')<>''
          and coalesce(model,'')<>''
          and (
            coalesce(image_url,'')=''
            or lower(coalesce(notes,'')) not like '%wikipedia%'
          )
        order by
          case when coalesce(image_url,'')='' then 0 else 1 end,
          updated_at,
          id
        limit ?
        """,
        (limit,),
    )
    now_ts = time.time()
    out = []
    for row in rows:
        vehicle_id = int(row["id"])
        if VEHICLE_WIKI_FAILURE_COOLDOWN.get(vehicle_id, 0) > now_ts:
            continue
        out.append(vehicle_id)
    return out


def vehicle_wiki_backfill_worker() -> None:
    with VEHICLE_WIKI_LOCK:
        VEHICLE_WIKI_STATE.update({"running": True, "started_at": now(), "last_warning": ""})
    while not VEHICLE_WIKI_STOP.is_set():
        try:
            if not wait_until_background_idle(VEHICLE_WIKI_STOP):
                break
            vehicle_ids = vehicle_ids_needing_wiki(limit=VEHICLE_WIKI_BACKFILL_BATCH * 4)
            if not vehicle_ids:
                with VEHICLE_WIKI_LOCK:
                    VEHICLE_WIKI_STATE.update({"last_run_at": now(), "last_warning": "All eligible vehicles have Wiki/image data or are cooling down."})
                VEHICLE_WIKI_STOP.wait(VEHICLE_WIKI_BACKFILL_CYCLE_DELAY_SECONDS)
                continue
            items: list[dict[str, Any]] = []
            for vehicle_id in vehicle_ids[:VEHICLE_WIKI_BACKFILL_BATCH]:
                if VEHICLE_WIKI_STOP.is_set():
                    break
                if not wait_until_background_idle(VEHICLE_WIKI_STOP):
                    break
                try:
                    result = enrich_vehicle_from_wikipedia(vehicle_id, apply_update=True)
                    ok = bool(result.get("ok"))
                    if not ok:
                        VEHICLE_WIKI_FAILURE_COOLDOWN[vehicle_id] = time.time() + 24 * 60 * 60
                    item = {
                        "vehicle_id": vehicle_id,
                        "updated": ok,
                        "confidence": result.get("confidence"),
                        "warning": "" if ok else result.get("message", "No Wikipedia evidence"),
                    }
                except Exception as exc:
                    VEHICLE_WIKI_FAILURE_COOLDOWN[vehicle_id] = time.time() + 24 * 60 * 60
                    item = {"vehicle_id": vehicle_id, "updated": False, "warning": str(exc)}
                items.append(item)
                with VEHICLE_WIKI_LOCK:
                    VEHICLE_WIKI_STATE["last_run_at"] = now()
                    VEHICLE_WIKI_STATE["last_vehicle_id"] = vehicle_id
                    VEHICLE_WIKI_STATE["checked"] += 1
                    VEHICLE_WIKI_STATE["updated"] += 1 if item.get("updated") else 0
                    VEHICLE_WIKI_STATE["failed"] += 0 if item.get("updated") else 1
                    VEHICLE_WIKI_STATE["last_warning"] = str(item.get("warning") or "")
                    VEHICLE_WIKI_STATE["last_items"] = items[-10:]
                VEHICLE_WIKI_STOP.wait(VEHICLE_WIKI_BACKFILL_ITEM_DELAY_SECONDS)
            VEHICLE_WIKI_STOP.wait(VEHICLE_WIKI_BACKFILL_CYCLE_DELAY_SECONDS)
        except Exception as exc:
            with VEHICLE_WIKI_LOCK:
                VEHICLE_WIKI_STATE.update({"last_run_at": now(), "last_warning": str(exc)})
            VEHICLE_WIKI_STOP.wait(VEHICLE_WIKI_BACKFILL_CYCLE_DELAY_SECONDS)
    with VEHICLE_WIKI_LOCK:
        VEHICLE_WIKI_STATE["running"] = False


def start_vehicle_wiki_backfill_worker() -> None:
    global VEHICLE_WIKI_THREAD
    if not AUTO_VEHICLE_WIKI_BACKFILL_ENABLED:
        return
    if VEHICLE_WIKI_THREAD and VEHICLE_WIKI_THREAD.is_alive():
        return
    VEHICLE_WIKI_STOP.clear()
    VEHICLE_WIKI_THREAD = threading.Thread(target=vehicle_wiki_backfill_worker, name="vehicle-wiki-backfill", daemon=True)
    VEHICLE_WIKI_THREAD.start()


def compact_fitment_years(start: Any, end: Any) -> str:
    year_start = int_value(start)
    year_end = int_value(end)
    if not year_start and not year_end:
        return ""
    if year_start and year_end and year_start == year_end:
        return str(year_start)[-2:]
    if year_start and year_end:
        return f"{str(year_start)[-2:]}–{str(year_end)[-2:]}"
    if year_start:
        return f"{str(year_start)[-2:]}+"
    return f"≤{str(year_end)[-2:]}"


def compact_vehicle_fitment_tags(fitments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tags: list[dict[str, Any]] = []
    seen: set[str] = set()
    for fitment in fitments:
        brand = str(fitment.get("vehicle_brand") or "").strip()
        model = str(fitment.get("vehicle_model") or "").strip()
        generation = str(fitment.get("vehicle_generation") or fitment.get("vehicle_chassis_code") or "").strip()
        # Some imported model names already carry a full year suffix. Strip it
        # before appending the compact year range so pills stay short.
        model_label = re.sub(
            r"\s+(?:19|20)\d{2}\s*(?:[-–]\s*(?:19|20)\d{2}|\+)?\s*$",
            "",
            model,
        ).strip()
        if model_label and re.fullmatch(r"[\d\W]+", model_label) and brand:
            model_label = f"{brand} {model_label}"
        if generation and not re.search(r"(?:19|20)\d{2}", generation) and len(generation) <= 12 and generation.lower() not in model_label.lower():
            model_label = " ".join(x for x in [model_label, generation] if x)
        years = compact_fitment_years(fitment.get("vehicle_year_start"), fitment.get("vehicle_year_end"))
        short_label = " ".join(x for x in [model_label or brand, years] if x).strip()
        full_label = str(fitment.get("vehicle_label") or short_label).strip()
        dedupe_key = short_label.casefold()
        if not short_label or dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        tags.append(
            {
                "label": short_label,
                "full_label": full_label,
                "vehicle_id": fitment.get("vehicle_id"),
            }
        )
    return tags


def compact_platform_label(label: Any) -> str:
    text = re.sub(r"\s+", " ", str(label or "").strip())
    if len(text) <= 24:
        return text
    first = re.split(r"\s*[|,/·]\s*", text, maxsplit=1)[0].strip()
    return first if 0 < len(first) <= 24 else f"{text[:21].rstrip()}…"


def build_product_library(score_rows: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    excluded_asins = globally_excluded_asins()
    scores = {
        str(r.get("asin") or "").upper(): r
        for r in (score_rows if score_rows is not None else calc_scores())
        if str(r.get("asin") or "").upper().strip() not in excluded_asins
        and normalize_brand_key(r.get("brand")) != "apremium"
    }
    manual_latest = latest_by_asin(query("select * from manual_entries order by created_at asc"), "created_at")
    text_latest = latest_by_asin(query("select * from text_entries order by created_at asc"), "created_at")
    core_latest = latest_by_asin(query("select * from core_data_entries order by created_at asc"), "created_at")
    edits = {str(r.get("asin") or "").upper(): r for r in query("select * from product_edits")}
    candidates = {str(r.get("asin") or "").upper(): r for r in query("select * from candidate_asin")}
    categories = query("select * from category_market_library order by updated_at desc")
    category_relations_by_asin: dict[str, list[dict[str, Any]]] = {}
    for relation in query("select * from category_related_asin where coalesce(asin,'')<>'' and not exists(select 1 from global_excluded_asin e where upper(e.asin)=upper(category_related_asin.asin))"):
        relation_asin = str(relation.get("asin") or "").upper().strip()
        if relation_asin:
            category_relations_by_asin.setdefault(relation_asin, []).append(relation)
    vehicle_fitments_by_asin: dict[str, list[dict[str, Any]]] = {}
    for fitment in asin_fitment_rows():
        fitment_asin = str(fitment.get("asin") or "").upper().strip()
        if fitment_asin:
            vehicle_fitments_by_asin.setdefault(fitment_asin, []).append(fitment)
    platform_fitments_by_asin: dict[str, list[dict[str, Any]]] = {}
    for fitment in asin_platform_fitment_rows():
        fitment_asin = str(fitment.get("asin") or "").upper().strip()
        if fitment_asin:
            platform_fitments_by_asin.setdefault(fitment_asin, []).append(fitment)
    asins = sorted((
        set(scores)
        | set(manual_latest)
        | set(text_latest)
        | set(core_latest)
        | set(edits)
        | set(candidates)
        | set(vehicle_fitments_by_asin)
        | set(platform_fitments_by_asin)
    ) - excluded_asins)
    rows: list[dict[str, Any]] = []
    for asin in asins:
        score = scores.get(asin, {})
        manual = manual_latest.get(asin, {})
        text = text_latest.get(asin, {})
        core = core_latest.get(asin, {})
        edit = edits.get(asin, {})
        candidate = candidates.get(asin, {})
        vehicle_fitments = vehicle_fitments_by_asin.get(asin, [])
        vehicle_fitment_tags = compact_vehicle_fitment_tags(vehicle_fitments)
        platform_fitments = platform_fitments_by_asin.get(asin, [])
        platform_labels = []
        platform_fitment_tags = []
        for fitment in platform_fitments:
            label = str(fitment.get("platform_label") or fitment.get("linked_platform_name") or "").strip()
            if label and label not in platform_labels:
                platform_labels.append(label)
                platform_fitment_tags.append(
                    {
                        "label": compact_platform_label(label),
                        "full_label": label,
                        "platform_id": fitment.get("platform_id"),
                    }
                )
        row = {
            "asin": asin,
            "custom_name": manual.get("product_name") or "",
            "amazon_title": (
                usable_product_title(edit.get("amazon_title"))
                or usable_product_title(text.get("title"))
                or usable_product_title(score.get("title"))
                or usable_product_title(core.get("query"))
                or usable_product_title(candidate.get("product_title"))
                or ""
            ),
            "brand": text.get("brand") or score.get("brand") or core.get("brand") or candidate.get("brand") or "",
            "modification_lane": manual.get("modification_lane") or score.get("modification_lane") or "",
            "vehicle_fitment": manual.get("vehicle_fitment") or score.get("vehicle_fitment") or " | ".join(
                x for x in [text.get("fitment_years"), text.get("fitment_models")] if x
            ),
            "fitment_years": text.get("fitment_years") or "",
            "fitment_models": text.get("fitment_models") or "",
            "fitment_type": edit.get("fitment_type") or text.get("fitment_type") or "",
            "fitment_suggestion_json": edit.get("fitment_suggestion_json") or text.get("fitment_suggestion_json") or "",
            "replace_part_numbers": text.get("replace_part_numbers") or "",
            "material": text.get("material") or "",
            "connector_type": text.get("connector_type") or "",
            "opportunity_score": score.get("opportunity_score"),
            "monthly_sales": score.get("monthly_sales") or text.get("monthly_sales") or core.get("monthly_sales") or candidate.get("monthly_sales"),
            "monthly_revenue": score.get("monthly_revenue") or text.get("monthly_revenue") or core.get("monthly_revenue") or candidate.get("monthly_revenue"),
            "small_bsr": score.get("small_bsr") or text.get("small_bsr"),
            "large_bsr": score.get("large_bsr") or text.get("large_bsr"),
            "price": score.get("price") or text.get("price") or core.get("price") or candidate.get("price"),
            "review_count": score.get("review_count") or text.get("rating_count") or core.get("review_count"),
            "rating_avg": score.get("rating_avg") or text.get("rating_avg") or core.get("rating_avg"),
            "fulfillment": text.get("fulfillment") or "",
            "seller_name": text.get("seller_name") or "",
            "seller_location": text.get("seller_location") or "",
            "seller_country": text.get("seller_country") or "",
            "seller_country_code": text.get("seller_country_code") or "",
            "seller_country_source": text.get("seller_country_source") or "",
            "seller_count": score.get("seller_count") or text.get("seller_count") or "",
            "fba_fees": text.get("fba_fees"),
            "gross_margin": text.get("gross_margin"),
            "gross_profit_per_unit": text.get("gross_profit_per_unit"),
            "estimated_fba_profit_per_unit": text.get("estimated_fba_profit_per_unit"),
            "estimated_monthly_profit": text.get("estimated_monthly_profit"),
            "package_weight_kg": text.get("package_weight_kg"),
            "purchase_cost_est": text.get("purchase_cost_est"),
            "packaging_cost_est": text.get("packaging_cost_est"),
            "first_leg_cost_est": text.get("first_leg_cost_est"),
            "duty_cost_est": text.get("duty_cost_est"),
            "referral_fee_est": text.get("referral_fee_est"),
            "ad_cost_est": text.get("ad_cost_est"),
            "true_profit_per_unit_est": text.get("true_profit_per_unit_est"),
            "true_margin_est": text.get("true_margin_est"),
            "true_monthly_profit_est": text.get("true_monthly_profit_est"),
            "profit_model_note": text.get("profit_model_note") or "",
            "product_weight": text.get("product_weight") or "",
            "product_dimensions": text.get("product_dimensions") or "",
            "package_weight": text.get("package_weight") or "",
            "package_dimensions": text.get("package_dimensions") or "",
            "launch_date": text.get("launch_date") or "",
            "days_live": score.get("days_live") or text.get("days_live") or "",
            "total_keywords": text.get("total_keywords"),
            "organic_keywords": text.get("organic_keywords"),
            "ppc_keywords": text.get("ppc_keywords"),
            "first_available_date": core.get("first_available_date") or "",
            "category_path": score.get("category_path") or core.get("category_path") or "",
            "amazon_url": amazon_us_url(asin),
            "image_url": "",
            "core_source_type": core.get("source_type") or "",
            "traffic_keywords": core.get("traffic_keywords") or "",
            "manual_notes": manual.get("notes") or score.get("manual_notes") or "",
            "candidate_status": candidate.get("status") or "",
            "vehicle_fitment_tags": vehicle_fitment_tags,
            "vehicle_fitment_count": len(vehicle_fitments),
            "platform_summary": " | ".join(platform_labels),
            "platform_fitment_tags": platform_fitment_tags,
            "platform_fitment_count": len(platform_fitments),
            "updated_at": max(str(manual.get("created_at") or ""), str(text.get("created_at") or ""), str(core.get("created_at") or ""), str(edit.get("updated_at") or ""), str(candidate.get("updated_at") or "")),
        }
        for key, value in edit.items():
            if key in row and value not in [None, ""]:
                if key == "amazon_title":
                    value = usable_product_title(value)
                    if not value:
                        continue
                row[key] = value
        if normalize_brand_key(row.get("brand")) == "apremium":
            continue
        explicit_source_flags = {
            "manual": asin in manual_latest,
            "pasted_or_imported": asin in text_latest,
            "core_data": asin in core_latest,
            "product_edit": bool(
                usable_product_title(edit.get("amazon_title"))
                or str(edit.get("custom_name") or "").strip()
            ),
        }
        row["product_library_source_flags"] = explicit_source_flags
        row["is_explicit_product_record"] = any(explicit_source_flags.values())
        row["has_product_identity"] = bool(
            usable_product_title(row.get("amazon_title"))
            or str(row.get("custom_name") or "").strip()
        )
        row["is_product_library_visible"] = bool(
            row["is_explicit_product_record"] and row["has_product_identity"]
        )
        category_matches = category_matches_for_product(row, categories, category_relations_by_asin.get(asin, []))
        row["category_matches"] = category_matches
        row["category_summary"] = " | ".join(
            f"{match.get('category_name')}({match.get('match_type')})"
            for match in category_matches[:3]
            if match.get("category_name")
        )
        rows.append(row)
    return rows


def vehicle_linkable_asin_catalog(product_library: list[dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    """Return the managed ASIN universe with enough data for vehicle links."""
    source_rows = product_library if product_library is not None else build_product_library()
    catalog = {
        str(row.get("asin") or "").upper().strip(): dict(row)
        for row in source_rows
        if str(row.get("asin") or "").strip()
    }
    market_rows = query(
        """
        select r.*, c.category_name, c.category_name_en
        from category_related_asin r
        left join category_market_library c on c.id=r.category_id
        where coalesce(r.asin,'')<>''
          and not exists(select 1 from global_excluded_asin e where upper(e.asin)=upper(r.asin))
        order by coalesce(r.monthly_revenue,0) desc, r.id desc
        """
    )
    field_map = {
        "amazon_title": "product_title",
        "brand": "brand",
        "image_url": "image_url",
        "monthly_sales": "monthly_sales",
        "monthly_revenue": "monthly_revenue",
        "price": "price",
        "rating_avg": "rating",
        "review_count": "reviews",
        "launch_date": "launch_date",
    }
    for row in market_rows:
        asin = str(row.get("asin") or "").upper().strip()
        if not asin:
            continue
        product = catalog.setdefault(asin, {"asin": asin, "amazon_url": amazon_us_url(asin)})
        for target, source in field_map.items():
            if product.get(target) in [None, ""] and row.get(source) not in [None, ""]:
                product[target] = row.get(source)
        category_path = str(row.get("category_path") or row.get("category_name") or "").strip()
        if not product.get("category_path") and category_path:
            product["category_path"] = category_path
        if not product.get("modification_lane") and row.get("category_name"):
            product["modification_lane"] = row.get("category_name")
        product.setdefault("market_category_id", row.get("category_id"))
        product.setdefault("market_relation_status", row.get("relation_status"))
    return catalog


def calc_scores(weights: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    active_weights = normalize_score_weights(weights or current_score_weights())
    products = query(
        """
        select asin,
               max(title) as title,
               max(brand) as brand,
               max(category_path) as category_path,
               max(price) as price,
               max(monthly_sales) as monthly_sales,
               max(monthly_revenue) as monthly_revenue,
               min(small_bsr) as small_bsr,
               min(large_bsr) as large_bsr,
               max(rating_count) as rating_count,
               max(review_count) as review_count,
               max(seller_count) as seller_count,
               max(days_live) as days_live
        from product_snapshots
        where asin is not null and asin <> ''
        group by asin
        """
    )
    manuals = query(
        """
        select id, asin, product_name, modification_lane, vehicle_fitment, source_channel,
               price, estimated_monthly_sales, self_score, supply_score, risk_score, notes, created_at
        from manual_entries
        """
    )
    text_latest = latest_by_asin(query("select * from text_entries order by created_at asc"), "created_at")
    core_latest = latest_by_asin(query("select * from core_data_entries order by created_at asc"), "created_at")
    keyword_agg = {
        str(row.get("asin") or "").upper(): row
        for row in query(
            """
            select asin,
                   count(*) as keyword_rows,
                   max(search_volume) as max_search_volume,
                   sum(coalesce(search_volume,0)) as total_search_volume,
                   avg(traffic_share) as avg_traffic_share
            from keyword_history
            where asin is not null and asin <> ''
            group by asin
            """
        )
    }
    sales_agg = query(
        """
        select asin,
               max(units) as monthly_sales,
               max(revenue) as monthly_revenue
        from sales_history
        where asin is not null and asin <> '' and granularity in ('monthly','screenshot_snapshot')
        group by asin
        """
    )
    bsr_agg = query(
        """
        select asin,
               min(bsr_automotive) as large_bsr,
               min(bsr_subcategory) as small_bsr
        from bsr_history
        where asin is not null and asin <> ''
        group by asin
        """
    )
    by_asin = {p["asin"]: p for p in products}
    for s in sales_agg:
        asin = str(s.get("asin") or "").upper()
        base = by_asin.setdefault(asin, {"asin": asin})
        base["monthly_sales"] = base.get("monthly_sales") or s.get("monthly_sales")
        base["monthly_revenue"] = base.get("monthly_revenue") or s.get("monthly_revenue")
    for b in bsr_agg:
        asin = str(b.get("asin") or "").upper()
        base = by_asin.setdefault(asin, {"asin": asin})
        base["large_bsr"] = base.get("large_bsr") or b.get("large_bsr")
        base["small_bsr"] = base.get("small_bsr") or b.get("small_bsr")
    for edit in query("select * from product_edits"):
        asin = str(edit.get("asin") or "").upper()
        if not asin:
            continue
        base = by_asin.setdefault(asin, {"asin": asin})
        for key in [
            "amazon_title", "brand", "category_path", "price", "monthly_sales", "monthly_revenue",
            "small_bsr", "large_bsr", "rating_avg", "review_count", "modification_lane", "vehicle_fitment",
            "fitment_years", "fitment_models", "replace_part_numbers", "notes"
        ]:
            value = edit.get(key)
            if value not in [None, ""]:
                target_key = "title" if key == "amazon_title" else key
                base[target_key] = value
    for asin, text in text_latest.items():
        base = by_asin.setdefault(asin, {"asin": asin})
        for key in [
            "title", "brand", "price", "monthly_sales", "monthly_revenue", "small_bsr", "large_bsr",
            "rating_avg", "rating_count", "review_count", "seller_count", "days_live",
            "fitment_years", "fitment_models", "replace_part_numbers", "total_keywords",
            "organic_keywords", "ppc_keywords", "keyword_distribution", "estimated_monthly_profit",
            "true_profit_per_unit_est", "true_margin_est", "true_monthly_profit_est"
        ]:
            value = text.get(key)
            if base.get(key) in [None, ""] and value not in [None, ""]:
                base[key] = value
    for asin, core in core_latest.items():
        base = by_asin.setdefault(asin, {"asin": asin})
        for key in ["monthly_sales", "monthly_revenue", "price", "review_count", "rating_avg", "category_path", "brand", "traffic_keywords"]:
            value = core.get(key)
            if base.get(key) in [None, ""] and value not in [None, ""]:
                base[key] = value
    for m in manuals:
        asin = (m["asin"] or f"MANUAL-{m['id'] if 'id' in m else len(by_asin)+1}").upper()
        base = by_asin.setdefault(asin, {"asin": asin})
        base["custom_name"] = m.get("product_name") or base.get("custom_name") or ""
        base["amazon_title"] = base.get("title") or ""
        base["title"] = base.get("title") or m.get("product_name")
        base["price"] = base.get("price") or m.get("price")
        base["monthly_sales"] = base.get("monthly_sales") or m.get("estimated_monthly_sales")
        base["modification_lane"] = m.get("modification_lane", "")
        base["vehicle_fitment"] = m.get("vehicle_fitment", "")
        base["source_channel"] = m.get("source_channel", "")
        base["manual_notes"] = m.get("notes", "")
        base["manual_self_score"] = m.get("self_score") or 3
        base["manual_supply_score"] = m.get("supply_score") or 3
        base["manual_risk_score"] = m.get("risk_score") or 3

    excluded_asins = globally_excluded_asins()
    rows = [
        row for asin, row in by_asin.items()
        if str(asin or "").upper().strip() not in excluded_asins
        and normalize_brand_key(row.get("brand")) != "apremium"
    ]
    sales_vals = [r.get("monthly_sales") for r in rows if r.get("monthly_sales") is not None]
    revenue_vals = [r.get("monthly_revenue") for r in rows if r.get("monthly_revenue") is not None]
    bsr_vals = [r.get("small_bsr") or r.get("large_bsr") for r in rows if (r.get("small_bsr") or r.get("large_bsr")) is not None]
    review_vals = [r.get("review_count") or r.get("rating_count") for r in rows if (r.get("review_count") or r.get("rating_count")) is not None]
    seller_vals = [r.get("seller_count") for r in rows if r.get("seller_count") is not None]
    profit_vals = [
        r.get("true_monthly_profit_est") or r.get("estimated_monthly_profit") or r.get("true_margin_est") or r.get("true_profit_per_unit_est")
        for r in rows
        if (r.get("true_monthly_profit_est") or r.get("estimated_monthly_profit") or r.get("true_margin_est") or r.get("true_profit_per_unit_est")) is not None
    ]
    keyword_vals: list[float] = []
    for r in rows:
        asin = str(r.get("asin") or "").upper()
        k = keyword_agg.get(asin, {})
        value = (
            r.get("total_keywords")
            or k.get("total_search_volume")
            or k.get("keyword_rows")
        )
        if value is not None:
            keyword_vals.append(value)

    def norm(v: Any, vals: list[float], inverse: bool = False) -> float:
        parsed = [number(x) for x in vals]
        parsed_vals = [x for x in parsed if x is not None]
        parsed_v = number(v)
        if parsed_v is None or not parsed_vals:
            return 0.0
        lo, hi = min(parsed_vals), max(parsed_vals)
        score = 1.0 if math.isclose(lo, hi) else (parsed_v - lo) / (hi - lo)
        score = max(0, min(1, score))
        return 1 - score if inverse else score

    for r in rows:
        asin = str(r.get("asin") or "").upper()
        bsr = r.get("small_bsr") or r.get("large_bsr")
        reviews = r.get("review_count") or r.get("rating_count")
        sellers = r.get("seller_count")
        profit_value = r.get("true_monthly_profit_est") or r.get("estimated_monthly_profit") or r.get("true_margin_est") or r.get("true_profit_per_unit_est")
        fitment_text = " ".join(
            str(r.get(key) or "")
            for key in ["vehicle_fitment", "fitment_years", "fitment_models", "replace_part_numbers"]
        ).strip()
        lane_text = str(r.get("modification_lane") or r.get("category_path") or "").strip()
        keyword_info = keyword_agg.get(asin, {})
        keyword_value = r.get("total_keywords") or keyword_info.get("total_search_volume") or keyword_info.get("keyword_rows")
        manual = ((float(r.get("manual_self_score") or 3) + float(r.get("manual_supply_score") or 3) + (6 - float(r.get("manual_risk_score") or 3))) / 15)
        r["demand_score"] = round(norm(r.get("monthly_sales"), sales_vals) * 100, 1)
        r["bsr_score"] = round(norm(bsr, bsr_vals, True) * 100, 1)
        r["revenue_score"] = round(norm(r.get("monthly_revenue"), revenue_vals) * 100, 1)
        r["review_barrier_score"] = round(norm(reviews, review_vals, True) * 100, 1)
        r["profit_score"] = round(norm(profit_value, profit_vals) * 100, 1)
        r["seller_competition_score"] = round(norm(sellers, seller_vals, True) * 100, 1)
        r["fitment_score"] = 0
        if fitment_text:
            token_count = len(re.findall(r"[A-Za-z0-9-]{2,}", fitment_text))
            part_bonus = 15 if r.get("replace_part_numbers") else 0
            r["fitment_score"] = round(min(100, 35 + token_count * 4 + part_bonus), 1)
        r["lane_score"] = 70 if lane_text else 0
        if lane_text and (r.get("monthly_sales") or r.get("monthly_revenue")):
            r["lane_score"] = 100
        r["keyword_score"] = round(norm(keyword_value, keyword_vals) * 100, 1)
        r["manual_score"] = round(manual * 100, 1)
        components = {
            "demand": r["demand_score"],
            "revenue": r["revenue_score"],
            "bsr": r["bsr_score"],
            "profit": r["profit_score"],
            "review_barrier": r["review_barrier_score"],
            "seller_competition": r["seller_competition_score"],
            "fitment": r["fitment_score"],
            "lane": r["lane_score"],
            "keyword": r["keyword_score"],
            "manual": r["manual_score"],
        }
        r["opportunity_score"] = round(
            sum(components[key] * active_weights[key] / 100 for key in active_weights),
            1,
        )
        r["score_weights"] = active_weights
        r["score_weight_summary"] = " / ".join(f"{SCORE_WEIGHT_LABELS[key]}{active_weights[key]:g}%" for key in active_weights)
        r["custom_name"] = r.get("custom_name", "")
        r["amazon_title"] = r.get("amazon_title") or r.get("title") or ""
    return sorted(rows, key=lambda x: x.get("opportunity_score", 0), reverse=True)


def ranking_view(mode: str = "opportunity") -> list[dict[str, Any]]:
    rows = calc_scores()
    mode = mode or "opportunity"
    if mode == "sales":
        return sorted(rows, key=lambda x: x.get("monthly_sales") or 0, reverse=True)
    if mode == "revenue":
        return sorted(rows, key=lambda x: x.get("monthly_revenue") or 0, reverse=True)
    if mode == "bsr":
        return sorted(rows, key=lambda x: x.get("small_bsr") or x.get("large_bsr") or 10**12)
    if mode == "category_sales":
        grouped: dict[str, dict[str, Any]] = {}
        for r in rows:
            key = r.get("category_path") or r.get("modification_lane") or "\u672a\u5206\u7c7b"
            item = grouped.setdefault(key, {"category": key, "asin_count": 0, "monthly_sales": 0, "monthly_revenue": 0, "avg_score": 0})
            item["asin_count"] += 1
            item["monthly_sales"] += r.get("monthly_sales") or 0
            item["monthly_revenue"] += r.get("monthly_revenue") or 0
            item["avg_score"] += r.get("opportunity_score") or 0
        for item in grouped.values():
            item["avg_score"] = round(item["avg_score"] / max(item["asin_count"], 1), 1)
        return sorted(grouped.values(), key=lambda x: x["monthly_sales"], reverse=True)
    if mode == "vehicle":
        grouped: dict[str, dict[str, Any]] = {}
        for r in build_product_library():
            vehicle = r.get("vehicle_fitment") or r.get("fitment_models") or "\u672a\u6807\u6ce8\u8f66\u578b"
            item = grouped.setdefault(vehicle, {"vehicle_fitment": vehicle, "asin_count": 0, "monthly_sales": 0, "score_sum": 0})
            item["asin_count"] += 1
            item["monthly_sales"] += r.get("monthly_sales") or 0
            item["score_sum"] += r.get("opportunity_score") or 0
        for item in grouped.values():
            item["vehicle_score"] = round(item["score_sum"] / max(item["asin_count"], 1), 1)
        return sorted(grouped.values(), key=lambda x: (x["vehicle_score"], x["monthly_sales"]), reverse=True)
    return rows




@app.get("/")
def home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "app_env": APP_ENV,
        "port": APP_PORT,
        "environment_label": "Production" if APP_ENV == "production" else "Test",
        "environment_notice": "正式环境，请勿进行实验性操作" if APP_ENV == "production" else "测试环境，数据不会影响正式库",
        "db_path": str(DB_PATH),
        "db_name": DB_PATH.name,
        "data_dir": str(DATA_DIR),
        "upload_dir": str(UPLOAD_DIR),
        "cache_dir": str(CACHE_DIR),
        "database_backup_dir": str(DB_BACKUP_DIR),
    }


@app.get("/api/database/export")
def export_database_backup():
    path = create_sqlite_snapshot(sqlite_backup_path())
    return FileResponse(path, filename=path.name, media_type="application/vnd.sqlite3")


@app.post("/api/database/import-check")
async def check_database_backup(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="empty file name")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in {".sqlite", ".db", ".sqlite3"}:
        raise HTTPException(status_code=400, detail="Please upload a .sqlite/.db database backup")
    target = DB_BACKUP_DIR / f"_check_{timestamp_slug()}_{safe_folder_name(Path(file.filename).name)}"
    with target.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        return sqlite_backup_summary(target)
    finally:
        target.unlink(missing_ok=True)


@app.post("/api/database/import")
async def import_database_backup(file: UploadFile = File(...), confirm: str = Form("")):
    if confirm != "RESTORE_DATABASE":
        raise HTTPException(status_code=400, detail="Second confirmation is required")
    if not file.filename:
        raise HTTPException(status_code=400, detail="empty file name")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in {".sqlite", ".db", ".sqlite3"}:
        raise HTTPException(status_code=400, detail="Please upload a .sqlite/.db database backup")
    incoming = DB_BACKUP_DIR / f"_incoming_{timestamp_slug()}_{safe_folder_name(Path(file.filename).name)}"
    with incoming.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    summary = sqlite_backup_summary(incoming)
    if not summary["valid"]:
        incoming.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Invalid backup: missing {summary['missing_required_tables']}")

    before_restore = create_sqlite_snapshot(sqlite_backup_path("Before_Restore_DB"))
    shutil.copy2(incoming, DB_PATH)
    shutil.copy2(incoming, CANONICAL_DB_PATH)
    incoming.unlink(missing_ok=True)
    init_db()
    return {
        "ok": True,
        "imported": summary,
        "pre_restore_backup": str(before_restore),
        "message": "Database restored. Refresh the page to reload current data.",
    }


@app.post("/api/upload")
async def upload(files: list[UploadFile] = File(...), run_import: bool = Form(True), run_ocr_images: bool = Form(False)):
    saved = []
    results = []
    for file in files:
        path = save_upload(file)
        saved.append(upload_rel_path(path))
        if run_import and path.suffix.lower() in EXCEL_EXTS:
            results.append({"file": upload_rel_path(path), "type": "excel", "result": import_excel(path)})
        if run_ocr_images and path.suffix.lower() in IMAGE_EXTS:
            results.append({"file": upload_rel_path(path), "type": "ocr", "result": run_ocr(path)})
    return {"ok": True, "saved": saved, "processed": results}


@app.post("/api/cache/process")
def process_cache(run_import: bool = True, run_ocr_images: bool = False):
    result = process_cache_files(run_import=run_import, run_ocr_images=run_ocr_images)
    return {"ok": True, **result}


@app.post("/api/rebuild")
def rebuild(run_ocr_images: bool = False):
    organized = organize_upload_root_files()
    with db() as conn:
        for table in ["product_snapshots", "sales_history", "bsr_history", "keyword_history"]:
            conn.execute(f"delete from {table}")
    results = []
    for path in sorted(UPLOAD_DIR.rglob("*")):
        if path.is_file() and path.suffix.lower() in EXCEL_EXTS:
            register_source_file(path)
            results.append({"file": upload_rel_path(path), "result": import_excel(path)})
    if run_ocr_images:
        for path in sorted(UPLOAD_DIR.rglob("*")):
            if path.is_file() and path.suffix.lower() in IMAGE_EXTS:
                register_source_file(path)
                results.append({"file": upload_rel_path(path), "result": run_ocr(path)})
    return {"ok": True, "organized": organized, "processed": results}


@app.post("/api/ocr/{file_name}")
def ocr_one(file_name: str):
    path = UPLOAD_DIR / file_name
    if not path.exists():
        matches = [p for p in UPLOAD_DIR.rglob(Path(file_name).name) if p.is_file()]
        path = matches[0] if matches else path
    if not path.exists():
        raise HTTPException(status_code=404, detail="screenshot file not found")
    return run_ocr(path)


@app.post("/api/manual")
def add_manual(entry: dict[str, Any]):
    asin = (entry.get("asin") or "").upper().strip()
    if not asin:
        raise HTTPException(status_code=400, detail="ASIN is required")
    created_at = now()
    with db() as conn:
        conn.execute("delete from manual_entries where upper(asin)=? and source_channel!='绮樿创鏂囨湰'", (asin,))
        conn.execute(
            """
            insert into manual_entries(
                asin,product_name,modification_lane,vehicle_fitment,source_channel,
                price,estimated_monthly_sales,self_score,supply_score,risk_score,notes,created_at
            ) values(?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                asin,
                entry.get("product_name", ""),
                entry.get("modification_lane", ""),
                entry.get("vehicle_fitment", ""),
                entry.get("source_channel", "") or "浜哄伐褰曞叆",
                number(entry.get("price")),
                number(entry.get("estimated_monthly_sales")),
                number(entry.get("self_score")) or 3,
                number(entry.get("supply_score")) or 3,
                number(entry.get("risk_score")) or 3,
                entry.get("notes", ""),
                created_at,
            ),
        )
    return {"ok": True, "asin": asin, "message": "saved and updated ASIN library"}


@app.post("/api/text-entry")
def add_text_entry(entry: dict[str, Any]):
    raw_text = str(entry.get("raw_text") or "")
    asin_hint = str(entry.get("asin") or "")
    category_code = normalize_category_code(entry.get("category_code")) or extract_category_code_from_text(raw_text)
    category_row = category_by_code(category_code) if category_code else None
    if category_code and not category_row:
        raise HTTPException(status_code=404, detail=f"Category code not found: {category_code}")
    if category_row and not raw_text.strip():
        asin = extract_asin_from_url_or_text(asin_hint)
        if not asin:
            raise HTTPException(status_code=400, detail="ASIN is required when linking a category code without pasted text")
        basic_info = ensure_product_library_basic_info(asin, fetch=True)
        category_link = manual_add_category_asin(int(category_row["id"]), asin, basic_info.get("saved") or {})
        return {
            "ok": True,
            "parsed": {
                "asin": asin,
                "product_library_saved": basic_info.get("saved") or {},
                "amazon_auto_fetch": {
                    "ok": not bool(basic_info.get("warning")),
                    "warning": basic_info.get("warning") or "",
                },
                "category_link": {
                    "category_id": category_row["id"],
                    "category_code": category_row.get("category_code"),
                    "category_name": category_row.get("category_name") or category_row.get("category_name_en"),
                    "result": category_link,
                },
            },
        }
    parsed = save_text_entry(strip_category_code_lines(raw_text), asin_hint)
    basic_info = ensure_product_library_basic_info(parsed["asin"], parsed, fetch=False)
    parsed["product_library_saved"] = basic_info.get("saved") or {}
    amazon_fetch = None
    if parsed.get("asin") and (
        looks_like_metric_title(parsed.get("title"))
        or not (basic_info.get("saved") or {}).get("image_url")
        or not (basic_info.get("saved") or {}).get("brand")
    ):
        try:
            amazon_fetch = add_amazon_url({"asin": parsed["asin"], "url": amazon_us_url(parsed["asin"])})
            saved = amazon_fetch.get("saved") or {}
            parsed["product_library_saved"] = saved or parsed["product_library_saved"]
            if saved.get("amazon_title"):
                parsed["amazon_title"] = saved.get("amazon_title")
                parsed["title"] = saved.get("amazon_title")
            if saved.get("image_url"):
                parsed["image_url"] = saved.get("image_url")
            parsed["amazon_auto_fetch"] = {
                "ok": True,
                "warning": amazon_fetch.get("warning", ""),
            }
        except Exception as exc:
            parsed["amazon_auto_fetch"] = {
                "ok": False,
                "warning": str(getattr(exc, "detail", exc)),
            }
    category_link = None
    if category_row:
        category_link = manual_add_category_asin(int(category_row["id"]), parsed["asin"], parsed.get("product_library_saved") or {})
        parsed["category_link"] = {
            "category_id": category_row["id"],
            "category_code": category_row.get("category_code"),
            "category_name": category_row.get("category_name") or category_row.get("category_name_en"),
            "result": category_link,
        }
    return {"ok": True, "parsed": parsed}


@app.post("/api/core-data")
def add_core_data(entry: dict[str, Any]):
    asin = (entry.get("asin") or entry.get("competitor_asin") or "").upper().strip()
    source_type = (entry.get("source_type") or "").strip()
    if not asin:
        raise HTTPException(status_code=400, detail="ASIN is required")
    if source_type not in {"competitor_lookup", "asin_detail", "keepa_info", "traffic_keyword"}:
        raise HTTPException(status_code=400, detail="source_type must be competitor_lookup, asin_detail, keepa_info, or traffic_keyword")
    created_at = now()
    with db() as conn:
        conn.execute(
            """
            insert into core_data_entries(
                asin,source_type,competitor_asin,query,observed_at,monthly_sales,monthly_revenue,price,
                review_count,rating_avg,first_available_date,category_path,brand,has_a_plus,has_video,
                dimensions,weight,price_history_note,bsr_history_note,review_growth_note,traffic_keywords,
                raw_note,created_at
            ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                asin,
                source_type,
                (entry.get("competitor_asin") or "").upper().strip(),
                entry.get("query", ""),
                entry.get("observed_at", ""),
                number(entry.get("monthly_sales")),
                number(entry.get("monthly_revenue")),
                number(entry.get("price")),
                number(entry.get("review_count")),
                number(entry.get("rating_avg")),
                entry.get("first_available_date", ""),
                entry.get("category_path", ""),
                entry.get("brand", ""),
                1 if entry.get("has_a_plus") in [True, "true", "on", "1", 1] else 0,
                1 if entry.get("has_video") in [True, "true", "on", "1", 1] else 0,
                entry.get("dimensions", ""),
                entry.get("weight", ""),
                entry.get("price_history_note", ""),
                entry.get("bsr_history_note", ""),
                entry.get("review_growth_note", ""),
                entry.get("traffic_keywords", ""),
                entry.get("raw_note", ""),
                created_at,
            ),
        )
    return {"ok": True, "asin": asin, "source_type": source_type, "message": "core data saved"}


@app.get("/api/core-data")
def get_core_data(asin: str = "", source_type: str = ""):
    filters = []
    args: list[Any] = []
    if asin:
        filters.append("upper(asin)=?")
        args.append(asin.upper().strip())
    if source_type:
        filters.append("source_type=?")
        args.append(source_type.strip())
    where = f" where {' and '.join(filters)}" if filters else ""
    return {"items": query(f"select * from core_data_entries{where} order by created_at desc limit 500", tuple(args))}


def sales_update_context_category(category_id: int, update_sales: float, update_revenue: float) -> dict[str, Any]:
    if not update_sales and not update_revenue:
        return {}
    rows = query(
        """
        select *
        from category_market_library
        where id<>?
          and coalesce(status,'')='archived_duplicate'
          and abs(coalesce(monthly_sales,0)-?) < 0.01
          and abs(coalesce(monthly_revenue,0)-?) < 0.01
        order by updated_at desc, id desc
        limit 1
        """,
        (category_id, update_sales, update_revenue),
    )
    return rows[0] if rows else {}


def attach_latest_sales_update_display(category: dict[str, Any]) -> dict[str, Any]:
    category_id = category.get("id")
    if not category_id:
        return category
    snapshots = query(
        """
        select *
        from category_update_snapshot
        where category_id=?
        order by id desc
        limit 1
        """,
        (category_id,),
    )
    if not snapshots:
        category["display_monthly_sales"] = category.get("monthly_sales")
        category["display_monthly_revenue"] = category.get("monthly_revenue")
        category["display_sales_source"] = "主样本"
        return category
    snapshot = snapshots[0]
    logs = query(
        """
        select row_status, monthly_sales, monthly_revenue
        from category_sales_update_log
        where snapshot_id=?
          and coalesce(row_status,'') not in ('duplicate_in_file')
        """,
        (snapshot["id"],),
    )
    update_sales = sum(number(row.get("monthly_sales")) or 0 for row in logs)
    update_revenue = sum(number(row.get("monthly_revenue")) or 0 for row in logs)
    category["sales_update_monthly_sales"] = update_sales
    category["sales_update_monthly_revenue"] = update_revenue
    category["sales_update_snapshot_id"] = snapshot.get("id")
    category["sales_update_source_range"] = snapshot.get("source_range")
    category["sales_update_matched_existing_count"] = snapshot.get("matched_existing_count")
    category["sales_update_updated_excluded_count"] = snapshot.get("updated_excluded_count")
    category["sales_update_unmatched_count"] = snapshot.get("unmatched_count")
    context = sales_update_context_category(int(category_id), update_sales, update_revenue)
    if context:
        category["sales_update_context_category_id"] = context.get("id")
    category["display_monthly_sales"] = category.get("monthly_sales") if number(category.get("monthly_sales")) else update_sales
    category["display_monthly_revenue"] = category.get("monthly_revenue") if number(category.get("monthly_revenue")) else update_revenue
    category["display_sales_source"] = "销售更新快照" if (update_sales or update_revenue) else "主样本"
    return category


def sales_update_context_sample_metrics(category: dict[str, Any]) -> dict[str, Any]:
    context_id = category.get("sales_update_context_category_id")
    if not context_id:
        return {}
    rows = query("select * from category_related_asin where category_id=?", (context_id,))
    if not rows:
        return {}
    metrics = sample_revenue_cr4(rows)
    metrics["sample_cr4_source"] = "sales_update_context"
    return metrics


def category_list_items(product_library: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    categories = query(
        """
        select c.*,
               (select count(*) from category_related_asin r where r.category_id=c.id) as related_asin_count
        from category_market_library c
        where coalesce(c.status,'') <> 'archived_duplicate'
        order by updated_at desc, id desc
        """
    )
    if product_library is None:
        product_library = build_product_library()
    product_asins = {str(item.get("asin") or "").upper().strip() for item in product_library if str(item.get("asin") or "").strip()}
    related_by_category: dict[int, list[dict[str, Any]]] = {}
    for related in query("select * from category_related_asin"):
        category_id = int(related.get("category_id") or 0)
        if category_id:
            related_by_category.setdefault(category_id, []).append(related)
    for row in categories:
        attach_latest_sales_update_display(row)
        related_rows = annotate_related_asin_quality(row, related_by_category.get(row["id"], []))
        row.update(category_competition_metrics(related_rows))
        row.update(sample_revenue_cr3(related_rows))
        row.update(sample_revenue_cr4(related_rows))
        row.update(category_market_match_stats(related_rows))
        row.update(retained_sample_market_metrics(related_rows, row))
        overlap_count = len(product_category_matches(row, related_rows, product_library))
        retained_count = row.get("retained_sample_count") or 0
        row["product_library_match_count"] = overlap_count
        row["product_library_overlap_count"] = overlap_count
        row["product_library_total_count"] = len(product_asins)
        row["product_library_overlap_rate"] = round(overlap_count / retained_count * 100, 2) if retained_count else None
        row.update(market_top5_fill_metrics(related_rows, product_asins))
        row["suspect_sample_count"] = sum(1 for item in related_rows if item.get("sample_quality_status") == "疑似错类")
        row["review_sample_count"] = sum(1 for item in related_rows if item.get("sample_quality_status") == "需人工复核")
    return categories


def normalize_category_code(value: Any) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    match = re.search(r"(?:cat)?\s*0*(\d{1,4})", text)
    if match:
        n = int(match.group(1))
        return f"cat{n:02d}" if n < 100 else f"cat{n}"
    return re.sub(r"[^a-z0-9]+", "", text)


def extract_category_code_from_text(value: Any) -> str:
    text = str(value or "")
    match = re.search(r"(?<![a-z0-9])cat\s*0*(\d{1,4})(?![a-z0-9])", text, re.I)
    if not match:
        return ""
    n = int(match.group(1))
    return f"cat{n:02d}" if n < 100 else f"cat{n}"


def strip_category_code_lines(value: Any) -> str:
    lines = str(value or "").splitlines()
    cleaned = [
        line
        for line in lines
        if not re.fullmatch(r"\s*cat\s*0*\d{1,4}\s*", line, re.I)
    ]
    return "\n".join(cleaned).strip()


def looks_like_metric_title(value: Any) -> bool:
    text = re.sub(r"\s+", " ", str(value or "")).strip().lower()
    if not text:
        return True
    metric_prefixes = [
        "keyword distribution",
        "total keywords",
        "organic keywords",
        "ppc keywords",
        "fba fees",
        "gross margin",
        "fulfillment",
        "seller",
        "sales graph",
        "variation sold",
        "launch date",
        "delivery",
        "prime delivery",
    ]
    return any(text.startswith(prefix) for prefix in metric_prefixes)


def next_category_code(conn: sqlite3.Connection) -> str:
    used = {
        normalize_category_code(row["category_code"])
        for row in conn.execute("select category_code from category_market_library where coalesce(category_code,'')<>''").fetchall()
    }
    n = 1
    while True:
        candidate = f"cat{n:02d}" if n < 100 else f"cat{n}"
        if candidate not in used:
            return candidate
        n += 1


def category_by_code(category_code: str) -> dict[str, Any] | None:
    code = normalize_category_code(category_code)
    if not code:
        return None
    rows = query(
        """
        select *
        from category_market_library
        where lower(coalesce(category_code,''))=?
          and coalesce(status,'') <> 'archived_duplicate'
        order by id desc
        limit 1
        """,
        (code,),
    )
    return rows[0] if rows else None


@app.get("/api/categories")
def category_list():
    return {
        "items": category_list_items()
    }


@app.post("/api/categories")
def create_manual_category(payload: dict[str, Any] | None = None):
    payload = payload or {}
    category_name = str(payload.get("category_name") or "").strip()
    category_name_en = str(payload.get("category_name_en") or "").strip()
    category_keywords = str(payload.get("category_keywords") or "").strip()
    if not category_name and not category_name_en:
        raise HTTPException(status_code=400, detail="Category name is required")
    imported_at = now()
    with db() as conn:
        category_code = normalize_category_code(payload.get("category_code")) or next_category_code(conn)
        cur = conn.execute(
            """
            insert into category_market_library(
                category_code, category_name, category_name_en, category_keywords, marketplace, source_platform,
                analysis_period, monthly_sales, monthly_revenue, avg_price, product_count,
                brand_count, seller_count, opportunity_score, opportunity_notes, status,
                source_file, updated_at, imported_at
            ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                category_code,
                category_name or category_name_en,
                category_name_en,
                category_keywords,
                "US",
                "Manual",
                "Manual ASIN seed",
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                "Manual category seed. Add ASINs one by one, then supplement Market data when available.",
                "manual_seed",
                None,
                imported_at,
                imported_at,
            ),
        )
        category_id = cur.lastrowid
    return {"ok": True, "category_id": category_id, "category_code": category_code}


@app.post("/api/categories/upload")
def upload_category_report(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="empty file name")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in {".xlsx", ".xls"}:
        raise HTTPException(status_code=400, detail="Please upload a SellerSprite Excel category report")
    target = CATEGORY_REPORT_DIR / Path(file.filename).name
    if target.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = CATEGORY_REPORT_DIR / f"{target.stem}_{stamp}{target.suffix}"
    with target.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    if is_category_market_report(target):
        result = import_category_market_excel(target)
    elif is_category_bsr_bundle_report(target):
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="品类机会池现在只接受 Market Analysis 文件；BSR 不再作为品类样本来源。")
    elif is_bullet_points_report(target):
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="品类机会池现在只接受 Market Analysis 文件；Bullet Points 不再创建品类。")
    else:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="This Excel does not look like a SellerSprite category market, BSR, or Bullet Points report")
    register_source_file(target)
    return {"ok": True, "file": category_report_rel_path(target), "result": result}


@app.post("/api/categories/{category_id}/samples/update")
def update_category_samples(category_id: int, file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="empty file name")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in {".xlsx", ".xls"}:
        raise HTTPException(status_code=400, detail="Please upload a SellerSprite BSR Excel report")
    if not query("select id from category_market_library where id=?", (category_id,)):
        raise HTTPException(status_code=404, detail="Category not found")
    safe_name = safe_folder_name(Path(file.filename).name) or f"category_{category_id}_update.xlsx"
    target = CATEGORY_REPORT_DIR / f"category_{category_id}_update_{safe_name}"
    if target.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = CATEGORY_REPORT_DIR / f"{target.stem}_{stamp}{target.suffix}"
    with target.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        result = update_category_sales_metrics_only(category_id, target)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    register_source_file(target)
    return {"ok": True, "file": category_report_rel_path(target), "result": result}


@app.post("/api/categories/{category_id}/market/preview")
def preview_category_market_overlay(category_id: int, file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="empty file name")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in {".xlsx", ".xls"}:
        raise HTTPException(status_code=400, detail="Please upload a SellerSprite Market Analysis Excel report")
    if not query("select id from category_market_library where id=?", (category_id,)):
        raise HTTPException(status_code=404, detail="Category not found")
    safe_name = safe_folder_name(Path(file.filename).name) or f"category_{category_id}_market_preview.xlsx"
    target = CATEGORY_REPORT_DIR / f"_preview_category_{category_id}_market_{safe_name}"
    with target.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        result = market_overlay_preview(category_id, target)
    finally:
        with suppress(OSError):
            target.unlink(missing_ok=True)
    return {"ok": True, "result": result}


@app.post("/api/categories/{category_id}/market/import")
def import_category_market_overlay_endpoint(category_id: int, file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="empty file name")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in {".xlsx", ".xls"}:
        raise HTTPException(status_code=400, detail="Please upload a SellerSprite Market Analysis Excel report")
    if not query("select id from category_market_library where id=?", (category_id,)):
        raise HTTPException(status_code=404, detail="Category not found")
    safe_name = safe_folder_name(Path(file.filename).name) or f"category_{category_id}_market.xlsx"
    target = CATEGORY_REPORT_DIR / f"category_{category_id}_market_{safe_name}"
    if target.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = CATEGORY_REPORT_DIR / f"{target.stem}_{stamp}{target.suffix}"
    with target.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        result = import_market_overlay_for_category(category_id, target)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    register_source_file(target)
    return {"ok": True, "file": category_report_rel_path(target), "result": result}


EXHAUST_HEADER_PLATFORM_SPECS = {
    "LS Engine": {
        "platform_type": "Engine Platform",
        "platform_name": "LS Engine",
        "manufacturer": "General Motors",
        "platform_family": "GM Small Block V8 Gen III / Gen IV",
        "platform_codes": "LS1 / LS2 / LS3 / LS6 / LS7 / LS9 / Vortec 4.8L-6.2L",
        "system_type": "LS Swap / Factory LS Exhaust Header Fitment",
    },
    "GM LT Gen V": {
        "platform_type": "Engine Platform",
        "platform_name": "GM LT Engine",
        "manufacturer": "General Motors",
        "platform_family": "GM LT Small Block V8 (Gen II / Gen V)",
        "platform_codes": "Gen II LT1 / LT4 / L99; Gen V LT1 / LT4 / L83 / L86 / L8B",
        "system_type": "LT engine-family grouping; exact generation remains product-specific",
    },
    "GM SBC": {
        "platform_type": "Engine Platform",
        "platform_name": "GM SBC Engine",
        "manufacturer": "General Motors / Chevrolet",
        "platform_family": "Chevrolet Small Block V8 Gen I",
        "platform_codes": "262 / 265 / 267 / 283 / 302 / 305 / 307 / 327 / 350 / 400",
        "system_type": "SBC engine-family grouping; conventional and Vortec head interfaces remain product-specific",
    },
    "Mini Bike": {
        "platform_type": "Powersports Mods",
        "platform_name": "Mini Bike",
        "manufacturer": "Multi-brand",
        "platform_family": "Honda GX160/GX200 clone / Predator 196-224cc",
        "platform_codes": "GX160 / GX200 / Predator 196 / Predator 212 / Predator 224",
        "system_type": "Mini Bike / Go-Kart exhaust fitment",
    },
    "HEMI Gen III": {
        "platform_type": "Engine Platform",
        "platform_name": "Chrysler HEMI Gen III",
        "manufacturer": "Chrysler / Dodge / Ram",
        "platform_family": "Gen III HEMI V8",
        "platform_codes": "5.7L / 6.1L / 6.2L / 6.4L HEMI",
        "system_type": "HEMI exhaust header fitment",
    },
}


def classify_exhaust_header_segment(row: dict[str, Any]) -> dict[str, str]:
    text = " ".join(
        str(row.get(key) or "")
        for key in ("product_title", "bullet_points", "product_overview", "category_path", "sub_category")
    ).lower()
    text = re.sub(r"[–—−]", "-", text)

    def result(segment: str, group: str, confidence: str, reason: str) -> dict[str, str]:
        return {
            "market_segment": segment,
            "market_segment_group": group,
            "classification_confidence": confidence,
            "classification_reason": reason,
        }

    if any(token in text for token in ("mini bike", "go kart", "predator 212", "predator 224", "196cc", "212cc", "224cc", "gx160", "gx200", "coleman ct200")):
        return result("Mini Bike / Go-Kart 排气", "Mini Bike", "High", "标题明确包含Mini Bike、Go-Kart或196-224cc水平轴发动机")

    lt_explicit = bool(re.search(r"\b(lt1|lt4|l83|l86|l8b)\b", text)) or "lt style" in text or "gen v" in text
    lt_vehicle = bool(re.search(r"\b2014(?:\s*-|\s+|\+)20", text)) and any(token in text for token in ("silverado", "sierra", "tahoe", "yukon", "escalade")) and any(token in text for token in ("5.3l", "6.2l"))
    if lt_explicit or lt_vehicle:
        return result("GM LT Gen V 车型头段", "GM LT Gen V", "High" if lt_explicit else "Medium", "识别到LT代号/Gen V，或2014+ GM 5.3L/6.2L车型组合")

    sbc_explicit = any(token in text for token in ("small block chevy", "small block sbc", "chevy small block", " sbc ", "chevy sb "))
    sbc_sizes = sum(token in text for token in (" 265", " 283", " 302", " 305", " 307", " 327", " 350", " 400")) >= 3
    if sbc_explicit or sbc_sizes:
        return result("GM SBC 头段", "GM SBC", "High" if sbc_explicit else "Medium", "识别到SBC/Small Block Chevy或典型Gen I排量组合")

    ls_explicit = "ls swap" in text or "lsx" in text or bool(re.search(r"\bls(?:1|2|3|6|7|9)\b", text))
    ls_truck = any(token in text for token in ("silverado", "sierra", "tahoe", "yukon", "suburban", "escalade", "avalanche")) and sum(token in text for token in ("4.8l", "5.3l", "6.0l", "6.2l")) >= 2
    if ls_explicit or "ls style engine" in text or ls_truck:
        if "long tube" in text:
            return result("LS Swap 长头段", "LS Engine", "High", "识别到LS/LS Swap与Long Tube")
        if "ls swap" in text or any(token in text for token in ("shorty", "block hugger", "conversion swap", "swaps only")):
            return result("LS Swap 短头段 / 通用移植", "LS Engine", "High" if ls_explicit else "Medium", "识别到LS移植与Shorty/通用移植语义")
        return result("原厂LS车型直装头段", "LS Engine", "Medium", "识别到GM卡车/SUV车型与LS系列排量组合")

    if "hemi" in text and any(token in text for token in ("dodge", "ram", "chrysler", "5.7l", "6.4l")):
        return result("HEMI车型头段", "HEMI Gen III", "High", "识别到Dodge/Ram/Chrysler与HEMI发动机")

    if any(token in text for token in ("f-150", "f150", "mustang", "powerstroke", " ford ")):
        return result("Ford车型头段", "Ford Engine / Vehicle", "Medium", "识别到Ford车型或发动机，但尚未细分具体发动机平台")

    if any(token in text for token in ("header", "exhaust manifold")):
        return result("其他车型头段", "Other Vehicle Engine", "Low", "确认是头段/排气歧管，但发动机平台证据不足")
    return result("待复核", "Unclassified", "Low", "现有标题、Bullet和简介不足以确定头段子类")


def category_segment_summary(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        segment = str(row.get("market_segment") or "待分类").strip() or "待分类"
        item = grouped.setdefault(segment, {
            "market_segment": segment,
            "market_segment_group": str(row.get("market_segment_group") or "").strip(),
            "asin_count": 0,
            "monthly_sales": 0.0,
            "monthly_revenue": 0.0,
            "avg_price": None,
            "priced_count": 0,
            "price_total": 0.0,
        })
        item["asin_count"] += 1
        # Market-normalized fields are the canonical opportunity-analysis values.
        # Imported source rows may leave legacy monthly_* fields empty even when
        # market_monthly_* contains valid SellerSprite data.
        item["monthly_sales"] += number(row.get("market_monthly_sales")) or number(row.get("latest_monthly_sales")) or number(row.get("monthly_sales")) or 0
        item["monthly_revenue"] += number(row.get("market_monthly_revenue")) or number(row.get("latest_monthly_revenue")) or number(row.get("monthly_revenue")) or 0
        price = number(row.get("market_price")) or number(row.get("latest_price")) or number(row.get("price"))
        if price is not None:
            item["price_total"] += price
            item["priced_count"] += 1
    output = []
    for item in grouped.values():
        item["monthly_sales"] = round(item["monthly_sales"], 2)
        item["monthly_revenue"] = round(item["monthly_revenue"], 2)
        item["avg_price"] = round(item["price_total"] / item["priced_count"], 2) if item["priced_count"] else None
        item.pop("price_total", None)
        item.pop("priced_count", None)
        output.append(item)
    return sorted(output, key=lambda item: (-item["monthly_revenue"], item["market_segment"]))


def ensure_platform_for_category_match(conn: sqlite3.Connection, group_name: str) -> int | None:
    spec = EXHAUST_HEADER_PLATFORM_SPECS.get(group_name)
    if not spec:
        return None
    existing = conn.execute(
        "select id from platforms where lower(platform_name)=lower(?) limit 1",
        (spec["platform_name"],),
    ).fetchone()
    if existing:
        return int(existing["id"])
    timestamp = now()
    conn.execute(
        """
        insert into platforms(
            platform_type,platform_name,manufacturer,platform_family,platform_codes,system_type,
            platform_description,notes,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,?)
        """,
        (
            spec["platform_type"], spec["platform_name"], spec["manufacturer"], spec["platform_family"],
            spec["platform_codes"], spec["system_type"],
            "由排气头段市场样本自动归组，用于批量管理发动机平台与ASIN的适配关系。",
            "自动分类仅建立平台级关联；具体底盘、转向柱和车架间隙仍需逐产品验证。",
            timestamp, timestamp,
        ),
    )
    return int(conn.execute("select last_insert_rowid() as id").fetchone()["id"])


@app.post("/api/categories/{category_id}/auto-classify")
def auto_classify_category(category_id: int, payload: dict[str, Any] | None = None):
    payload = payload or {}
    apply_platform_links = bool(payload.get("apply_platform_links", True))
    with db() as conn:
        category = conn.execute("select * from category_market_library where id=?", (category_id,)).fetchone()
        if not category:
            raise HTTPException(status_code=404, detail="Category not found")
        category_label = f"{category['category_name_en'] or ''} {category['category_keywords'] or ''}".lower()
        if "exhaust header" not in category_label:
            raise HTTPException(status_code=400, detail="当前自动分类规则仅支持 Exhaust Headers 品类")
        sample_rows = [dict(row) for row in conn.execute("select * from category_related_asin where category_id=?", (category_id,)).fetchall()]
        classified = 0
        linked = 0
        created_platforms: set[int] = set()
        timestamp = now()
        for sample in sample_rows:
            classification = classify_exhaust_header_segment(sample)
            conn.execute(
                """
                update category_related_asin
                set market_segment=?, market_segment_group=?, classification_confidence=?,
                    classification_reason=?, classified_at=?
                where id=?
                """,
                (
                    classification["market_segment"], "车型/平台专用改装",
                    classification["classification_confidence"], classification["classification_reason"],
                    timestamp, sample["id"],
                ),
            )
            classified += 1
            if not apply_platform_links:
                continue
            platform_id = ensure_platform_for_category_match(conn, classification["market_segment_group"])
            if not platform_id:
                continue
            created_platforms.add(platform_id)
            exists = conn.execute(
                "select id from asin_platform_fitments where upper(asin)=? and platform_id=? limit 1",
                (str(sample.get("asin") or "").upper().strip(), platform_id),
            ).fetchone()
            if exists or not str(sample.get("asin") or "").strip():
                continue
            platform = conn.execute("select platform_name,platform_type from platforms where id=?", (platform_id,)).fetchone()
            conn.execute(
                """
                insert into asin_platform_fitments(
                    asin,platform_id,platform_name,platform_type,fitment_confidence,fitment_source,
                    fitment_note,verified_status,created_at,updated_at
                ) values(?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    str(sample["asin"]).upper().strip(), platform_id, platform["platform_name"], platform["platform_type"],
                    classification["classification_confidence"], "Category auto classification: Exhaust Headers",
                    f"{classification['market_segment']}；{classification['classification_reason']}。平台级候选，具体底盘适配仍需验证。",
                    "Suggested", timestamp, timestamp,
                ),
            )
            linked += 1
        conn.execute("update category_market_library set updated_at=? where id=?", (timestamp, category_id))
    return {
        "ok": True,
        "classified": classified,
        "platform_links_created": linked,
        "matched_platform_count": len(created_platforms),
    }


@app.get("/api/seller-origins/summary")
def seller_origins_summary():
    rows = query(
        """
        select distinct upper(r.asin) asin
        from category_related_asin r
        where coalesce(r.asin,'')<>''
          and not exists(select 1 from global_excluded_asin e where upper(e.asin)=upper(r.asin))
        """
    )
    global_stats = seller_origin_stats_for_asins([row["asin"] for row in rows])
    categories = query(
        """
        select c.id category_id, c.category_code, c.category_name,
               group_concat(distinct upper(r.asin)) as asins
        from category_market_library c
        left join category_related_asin r on r.category_id=c.id
          and coalesce(r.asin,'')<>''
          and not exists(select 1 from global_excluded_asin e where upper(e.asin)=upper(r.asin))
        where coalesce(c.status,'')<>'archived_duplicate'
        group by c.id, c.category_code, c.category_name
        order by c.category_code, c.id
        """
    )
    by_category = []
    for category in categories:
        asins = [value for value in str(category.pop("asins") or "").split(",") if value]
        by_category.append({**category, **seller_origin_stats_for_asins(asins)})
    return {"global": global_stats, "categories": by_category}


@app.get("/api/categories/{category_id}")
def category_detail(category_id: int):
    rows = query("select * from category_market_library where id=?", (category_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="Category not found")
    category_row = attach_latest_sales_update_display(dict(rows[0]))
    related_asins = query(
        """
        select r.*
        from category_related_asin r
        where r.category_id=?
          and not exists(select 1 from global_excluded_asin e where upper(e.asin)=upper(r.asin))
        order by
            case
                when lower(coalesce(r.sample_status,'')) like '%待剔除%' or lower(coalesce(r.relation_status,'')) in ('remove_sample','ignored','excluded','rejected') then 4
                when lower(coalesce(r.sample_source,''))='market' or lower(coalesce(r.sample_status,'')) like '%market-only%' then 3
                when coalesce(r.sample_status,'') like 'Market缺失%' then 2
                else 1
            end,
            coalesce(r.bsr_rank, r.ranking, 999999),
            coalesce(r.market_rank, 999999),
            coalesce(r.market_monthly_revenue, r.monthly_revenue, r.latest_monthly_revenue, 0) desc
        """,
        (category_id,),
    )
    product_library = build_product_library()
    related_asins = enrich_related_asins_from_product_library(related_asins, product_library, persist_missing=True)
    related_asins = normalize_related_asin_proportions(related_asins)
    related_asins = annotate_related_asin_quality(category_row, related_asins)
    price_bands = category_price_bands_from_related(related_asins)
    cr4_metrics = sample_revenue_cr4(related_asins)
    cr3_metrics = sample_revenue_cr3(related_asins)
    competition_metrics = category_competition_metrics(related_asins)
    market_cr4_metrics = market_revenue_cr4(related_asins)
    market_match_stats = category_market_match_stats(related_asins)
    seller_origin_stats = seller_origin_stats_for_asins([row.get("asin") for row in related_asins])
    seller_origin_rows = query(
        """
        select upper(o.asin) asin, o.seller_name, o.business_name, o.business_address,
               o.country_code, o.country_name, o.seller_url as origin_source_url, o.source as origin_source
        from asin_seller_origin o
        join category_related_asin r on upper(r.asin)=upper(o.asin)
        where r.category_id=? and length(trim(coalesce(o.country_code,'')))>0
        """,
        (category_id,),
    )
    origin_by_asin = {row["asin"]: row for row in seller_origin_rows}
    for related in related_asins:
        origin = origin_by_asin.get(str(related.get("asin") or "").upper().strip())
        if origin:
            related.update(origin)
    china_seller_asins = [row for row in seller_origin_rows if row.get("country_code") == "CN"]
    category_row.update(retained_sample_market_metrics(related_asins, category_row))
    category_row.update(competition_metrics)
    category_row.update(cr3_metrics)
    category_row.update(cr4_metrics)
    category_row.update(market_match_stats)
    related_asins = top5_sample_rows(related_asins)
    top5_related_asins = related_asins[:5]
    trend = query("select * from category_trend where category_id=? order by period", (category_id,))
    product_matches = product_category_matches(category_row, related_asins, product_library)
    category_row["product_library_match_count"] = len(product_matches)
    category_row["product_library_overlap_count"] = len(product_matches)
    category_row["product_library_total_count"] = len({str(item.get("asin") or "").upper().strip() for item in product_library if str(item.get("asin") or "").strip()})
    category_row["product_library_overlap_rate"] = round(len(product_matches) / category_row["retained_sample_count"] * 100, 2) if category_row.get("retained_sample_count") else None
    brands = sample_group_concentration_rows(related_asins, "brand")
    sellers = sample_group_concentration_rows(related_asins, "seller")
    update_snapshots = query(
        """
        select *
        from category_update_snapshot
        where category_id=?
        order by id desc
        limit 5
        """,
        (category_id,),
    )
    latest_snapshot_id = update_snapshots[0]["id"] if update_snapshots else None
    sales_update_logs = query(
        """
        select *
        from category_sales_update_log
        where snapshot_id=?
        order by id
        limit 200
        """,
        (latest_snapshot_id,),
    ) if latest_snapshot_id else []
    return {
        "category": {**category_row, **cr4_metrics},
        "sample_cr4_metrics": cr4_metrics,
        "sample_cr3_metrics": cr3_metrics,
        "competition_metrics": competition_metrics,
        "market_cr4_metrics": market_cr4_metrics,
        "market_match_stats": market_match_stats,
        "seller_origin_stats": seller_origin_stats,
        "china_seller_asins": china_seller_asins,
        "decision_layer": cached_decision_layer(category_row, trend, related_asins, product_matches, brands, sellers, price_bands),
        "trend": trend,
        "related_asins": related_asins,
        "market_segments": category_segment_summary(related_asins),
        "top5_related_asins": top5_related_asins,
        "product_matches": product_matches,
        "brands": brands,
        "sellers": sellers,
        "price_bands": price_bands,
        "update_snapshots": update_snapshots,
        "sales_update_logs": sales_update_logs,
    }


@app.post("/api/categories/{category_id}/status")
def update_category_status(category_id: int, payload: dict[str, Any] | None = None):
    payload = payload or {}
    status = str(payload.get("status") or "").strip()
    notes = str(payload.get("opportunity_notes") or "").strip()
    allowed = {"观察中", "有机会", "暂不进入"}
    if status and status not in allowed:
        raise HTTPException(status_code=400, detail="Invalid category status")
    with db() as conn:
        existing = conn.execute("select id from category_market_library where id=?", (category_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Category not found")
        if status:
            conn.execute("update category_market_library set status=?, opportunity_notes=?, updated_at=? where id=?", (status, notes, now(), category_id))
        else:
            conn.execute("update category_market_library set opportunity_notes=?, updated_at=? where id=?", (notes, now(), category_id))
    return {"ok": True}


@app.post("/api/categories/{category_id}/market-evaluation")
def update_category_market_evaluation(category_id: int, payload: dict[str, Any] | None = None):
    payload = payload or {}
    evaluation = str(payload.get("market_evaluation") or "").strip()
    raw_rating = payload.get("market_star_rating")
    star_rating = None
    if raw_rating not in (None, ""):
        try:
            star_rating = int(raw_rating)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Market star rating must be an integer from 1 to 5")
        if star_rating < 1 or star_rating > 5:
            raise HTTPException(status_code=400, detail="Market star rating must be between 1 and 5")
    if len(evaluation) > 20000:
        raise HTTPException(status_code=400, detail="Market evaluation is too long (maximum 20,000 characters)")
    evaluated_at = now()
    with db() as conn:
        existing = conn.execute("select id from category_market_library where id=?", (category_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Category not found")
        conn.execute(
            """
            update category_market_library
            set market_evaluation=?, market_star_rating=?, market_evaluated_at=?, updated_at=?
            where id=?
            """,
            (evaluation, star_rating, evaluated_at, evaluated_at, category_id),
        )
    return {
        "ok": True,
        "category_id": category_id,
        "market_evaluation": evaluation,
        "market_star_rating": star_rating,
        "market_evaluated_at": evaluated_at,
    }


@app.post("/api/categories/{category_id}/metadata")
def update_category_metadata(category_id: int, payload: dict[str, Any] | None = None):
    payload = payload or {}
    category_code = normalize_category_code(payload.get("category_code"))
    category_name = str(payload.get("category_name") or "").strip()
    category_name_en = str(payload.get("category_name_en") or "").strip()
    category_keywords = str(payload.get("category_keywords") or "").strip()
    with db() as conn:
        existing = conn.execute("select id from category_market_library where id=?", (category_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Category not found")
        if category_code:
            conflict = conn.execute(
                "select id from category_market_library where lower(coalesce(category_code,''))=? and id<>? limit 1",
                (category_code, category_id),
            ).fetchone()
            if conflict:
                raise HTTPException(status_code=400, detail=f"{category_code} is already used by another category")
        conn.execute(
            """
            update category_market_library
            set category_code=coalesce(nullif(?,''), category_code),
                category_name=?, category_name_en=?, category_keywords=?, updated_at=?
            where id=?
            """,
            (category_code, category_name, category_name_en, category_keywords, now(), category_id),
        )
    return {"ok": True}


@app.post("/api/categories/{category_id}/related-images")
def refresh_category_related_images(category_id: int, payload: dict[str, Any] | None = None):
    rows = query("select id from category_market_library where id=?", (category_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="Category not found")
    payload = payload or {}
    limit = int(number(payload.get("limit")) or 30)
    limit = max(1, min(limit, 80))
    return {"ok": True, **update_category_related_asin_images(category_id, limit=limit)}


@app.get("/api/image-backfill/status")
def image_backfill_status():
    with IMAGE_BACKFILL_LOCK:
        state = dict(IMAGE_BACKFILL_STATE)
    missing = query(
        """
        select count(1) as n
        from category_related_asin
        where coalesce(image_url,'')=''
        """
    )[0]["n"]
    return {
        "ok": True,
        **state,
        "missing_category_images": missing,
        "batch_per_category": IMAGE_BACKFILL_BATCH_PER_CATEGORY,
        "item_delay_seconds": IMAGE_BACKFILL_ITEM_DELAY_SECONDS,
        "cycle_delay_seconds": IMAGE_BACKFILL_CYCLE_DELAY_SECONDS,
    }


@app.get("/api/background-tasks/status")
def background_tasks_status():
    with IMAGE_BACKFILL_LOCK:
        image_state = dict(IMAGE_BACKFILL_STATE)
    with VEHICLE_WIKI_LOCK:
        vehicle_state = dict(VEHICLE_WIKI_STATE)
    missing_category_images = query(
        """
        select count(1) as n
        from category_related_asin
        where coalesce(image_url,'')=''
        """
    )[0]["n"]
    vehicles_needing_wiki = query(
        """
        select count(1) as n
        from vehicles
        where coalesce(brand,'')<>''
          and coalesce(model,'')<>''
          and (
            coalesce(image_url,'')=''
            or lower(coalesce(notes,'')) not like '%wikipedia%'
          )
        """
    )[0]["n"]
    return {
        "ok": True,
        "idle_for_seconds": round(background_idle_for_seconds(), 1),
        "idle_required_seconds": BACKGROUND_IDLE_SECONDS,
        "category_asin_images": {
            **image_state,
            "missing": missing_category_images,
            "batch_per_category": IMAGE_BACKFILL_BATCH_PER_CATEGORY,
        },
        "vehicle_wikipedia": {
            **vehicle_state,
            "missing_or_unchecked": vehicles_needing_wiki,
            "batch": VEHICLE_WIKI_BACKFILL_BATCH,
        },
    }


@app.post("/api/categories/{category_id}/asin/{asin}/manual-add")
def manual_add_category_asin(category_id: int, asin: str, payload: dict[str, Any] | None = None):
    payload = payload or {}
    asin = asin.upper().strip()
    if not asin:
        raise HTTPException(status_code=400, detail="ASIN is required")
    category_rows = query("select * from category_market_library where id=?", (category_id,))
    if not category_rows:
        raise HTTPException(status_code=404, detail="Category not found")
    excluded_rows = query(
        "select reason,created_at from category_excluded_asin where category_id=? and upper(asin)=?",
        (category_id, asin),
    )
    force_restore = bool(payload.get("force_restore"))
    if excluded_rows and not force_restore:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "该ASIN已被当前品类明确排除；如确需恢复，请使用强制恢复操作。",
                "asin": asin,
                "category_id": category_id,
                "reason": excluded_rows[0].get("reason") or "",
            },
        )
    library = next((row for row in build_product_library() if str(row.get("asin") or "").upper() == asin), {"asin": asin})
    title = str(library.get("amazon_title") or library.get("title") or payload.get("product_title") or "").strip()
    brand = str(library.get("brand") or payload.get("brand") or "").strip()
    image_url = str(library.get("image_url") or payload.get("image_url") or "").strip()
    category_path = str(library.get("category_path") or payload.get("category_path") or "").strip()
    imported_at = now()
    with db() as conn:
        if force_restore:
            conn.execute("delete from category_excluded_asin where category_id=? and upper(asin)=?", (category_id, asin))
        conn.execute(
            """
            insert into category_related_asin(
                category_id,asin,brand,product_title,image_url,monthly_sales,monthly_revenue,
                seller,price,launch_date,ratings,rating,reviews,category_path,relation_status,
                imported_at,sample_source,sample_status,is_core_sample
            ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            on conflict(category_id, asin) do update set
                brand=coalesce(nullif(excluded.brand,''), category_related_asin.brand),
                product_title=coalesce(nullif(excluded.product_title,''), category_related_asin.product_title),
                image_url=coalesce(nullif(excluded.image_url,''), category_related_asin.image_url),
                monthly_sales=coalesce(excluded.monthly_sales, category_related_asin.monthly_sales),
                monthly_revenue=coalesce(excluded.monthly_revenue, category_related_asin.monthly_revenue),
                seller=coalesce(nullif(excluded.seller,''), category_related_asin.seller),
                price=coalesce(excluded.price, category_related_asin.price),
                launch_date=coalesce(nullif(excluded.launch_date,''), category_related_asin.launch_date),
                ratings=coalesce(excluded.ratings, category_related_asin.ratings),
                rating=coalesce(excluded.rating, category_related_asin.rating),
                reviews=coalesce(excluded.reviews, category_related_asin.reviews),
                category_path=coalesce(nullif(excluded.category_path,''), category_related_asin.category_path),
                relation_status='人工补充',
                sample_source='Manual',
                sample_status='人工补充 / 待补数据',
                is_core_sample=1,
                imported_at=excluded.imported_at
            """,
            (
                category_id,
                asin,
                brand,
                title,
                image_url,
                number(library.get("monthly_sales")),
                number(library.get("monthly_revenue")),
                str(library.get("seller") or "").strip(),
                number(library.get("price")),
                str(library.get("launch_date") or library.get("first_available_date") or "").strip(),
                number(library.get("ratings") or library.get("review_count")),
                number(library.get("rating") or library.get("rating_avg")),
                number(library.get("reviews") or library.get("review_count")),
                category_path,
                "人工补充",
                imported_at,
                "Manual",
                "人工补充 / 待补数据",
                1,
            ),
        )
    recalculated = recalc_category_market_metrics(category_id)
    return {"ok": True, "asin": asin, "category_id": category_id, "sample_status": "人工补充 / 待补数据", "recalculated": recalculated}


@app.post("/api/categories/{category_id}/asin/{asin}/action")
def category_asin_action(category_id: int, asin: str, payload: dict[str, Any] | None = None):
    payload = payload or {}
    action = str(payload.get("action") or "").strip()
    asin = asin.upper().strip()
    if action not in {"ignore", "competitor_reference", "observe", "remove_sample"}:
        raise HTTPException(status_code=400, detail="Invalid ASIN action")
    rows = query("select * from category_related_asin where category_id=? and upper(asin)=?", (category_id, asin))
    if not rows:
        raise HTTPException(status_code=404, detail="Related ASIN not found")
    related = rows[0]
    if action == "remove_sample":
        with db() as conn:
            conn.execute(
                """
                insert into category_excluded_asin(category_id, asin, reason, created_at)
                values(?,?,?,?)
                on conflict(category_id, asin) do update set reason=excluded.reason, created_at=excluded.created_at
                """,
                (category_id, asin, "removed_from_sample_pool", now()),
            )
            conn.execute("delete from category_related_asin where category_id=? and upper(asin)=?", (category_id, asin))
        recalculated = recalc_category_market_metrics(category_id)
        return {"ok": True, "asin": asin, "removed": True, "recalculated": recalculated}
    status_map = {
        "ignore": "忽略",
        "competitor_reference": "竞品参考",
        "observe": "观察中",
    }
    updated = now()
    with db() as conn:
        conn.execute("update category_related_asin set relation_status=? where category_id=? and upper(asin)=?", (status_map[action], category_id, asin))
    return {"ok": True, "asin": asin, "status": status_map[action]}


@app.get("/api/product/{asin}")
def product_detail(asin: str):
    asin = asin.upper().strip()
    if not asin:
        raise HTTPException(status_code=400, detail="ASIN is required")
    library = vehicle_linkable_asin_catalog().get(asin, {"asin": asin})
    category_matches = library.get("category_matches") or category_matches_for_product(library)
    text_rows = query("select * from text_entries where upper(asin)=? order by created_at desc limit 50", (asin,))
    sales_rows = query("select * from sales_history where upper(asin)=? order by period desc limit 100", (asin,))
    sales_trend_rows = query(
        """
        select period,max(units) as units,max(revenue) as revenue
        from sales_history
        where upper(asin)=?
          and coalesce(granularity,'') <> 'yearly'
          and length(coalesce(period,'')) >= 7
        group by period
        order by period
        """,
        (asin,),
    )
    bsr_trend_rows = query(
        """
        select observed_at,
               min(bsr_automotive) as bsr_automotive,
               min(bsr_subcategory) as bsr_subcategory,
               coalesce(min(bsr_subcategory),min(bsr_automotive)) as bsr_display
        from bsr_history
        where upper(asin)=?
        group by observed_at
        order by observed_at
        """,
        (asin,),
    )
    bsr_rows = query("select * from bsr_history where upper(asin)=? order by observed_at desc limit 100", (asin,))
    keyword_rows = query("select * from keyword_history where upper(asin)=? order by coalesce(search_volume,0) desc limit 100", (asin,))
    forecast_sales_rows = query(
        """
        select period,max(units) as units,max(revenue) as revenue
        from sales_history
        where upper(asin)=?
          and coalesce(granularity,'') <> 'yearly'
          and length(coalesce(period,'')) >= 7
        group by period
        order by period
        """,
        (asin,),
    )
    forecast = forecast_profit_model(asin, library, text_rows[0] if text_rows else {}, forecast_sales_rows)
    edit_row = (query("select * from product_edits where upper(asin)=?", (asin,)) or [{}])[0]
    suggestion = product_fitment_suggestion(library, edit_row, text_rows)
    return {
        "asin": asin,
        "library": library,
        "categories": category_matches,
        "edit": edit_row,
        "snapshots": query("select * from product_snapshots where upper(asin)=? order by imported_at desc limit 50", (asin,)),
        "manual": query("select * from manual_entries where upper(asin)=? order by created_at desc limit 50", (asin,)),
        "text_entries": text_rows,
        "fitments": asin_fitment_rows(asin),
        "variation_vehicle_candidates": asin_variation_vehicle_rows(asin),
        "fitment_evidence": query("select * from fitment_evidence where upper(asin)=? order by updated_at desc, id desc limit 100", (asin,)),
        "platform_fitments": asin_platform_fitment_rows(asin),
        "vehicles": vehicle_options(),
        "platforms": platform_options(),
        "core_data": query("select * from core_data_entries where upper(asin)=? order by created_at desc limit 100", (asin,)),
        "sales": sales_rows,
        "sales_trend": sales_trend_rows,
        "bsr": bsr_rows,
        "bsr_trend": bsr_trend_rows,
        "keywords": keyword_rows,
        "files": query("select * from source_files where upper(file_name) like ? order by imported_at desc", (f"{asin}/%",)),
        "forecast": forecast,
        "fitment_suggestion": suggestion,
        "v1_data_completeness": asin_v1_data_completeness(asin, library, sales_trend_rows, bsr_trend_rows, category_matches, keyword_rows),
    }


@app.post("/api/product/{asin}/edit")
def save_product_edit(asin: str, entry: dict[str, Any]):
    saved = upsert_product_edit(asin, entry or {})
    return {"ok": True, "edit": saved, "library": next((row for row in build_product_library() if row["asin"] == asin.upper().strip()), None)}


@app.post("/api/product/{asin}/fitments")
def add_product_fitment(asin: str, entry: dict[str, Any]):
    asin = asin.upper().strip()
    if not asin:
        raise HTTPException(status_code=400, detail="ASIN is required")
    payload = entry or {}
    year_start = int_value(payload.get("year_start"))
    year_end = int_value(payload.get("year_end"))
    if not year_start and not year_end:
        year_start, year_end = split_year_range(str(payload.get("year_range") or ""))
    raw_vehicle_ids = payload.get("vehicle_ids") or payload.get("vehicle_id") or []
    if not isinstance(raw_vehicle_ids, list):
        raw_vehicle_ids = [raw_vehicle_ids]
    vehicle_ids = [int_value(x) for x in raw_vehicle_ids]
    vehicle_ids = [x for x in vehicle_ids if x]
    if not vehicle_ids:
        vehicle_id = find_or_create_vehicle({**payload, "year_start": year_start, "year_end": year_end})
        if not vehicle_id:
            raise HTTPException(status_code=400, detail="Please select existing vehicles or enter brand and model to create a new vehicle.")
        vehicle_ids = [vehicle_id]
    created = now()
    with db() as conn:
        for vehicle_id in vehicle_ids:
            vehicle = conn.execute("select * from vehicles where id=?", (vehicle_id,)).fetchone()
            if not vehicle:
                continue
            exists = conn.execute(
                "select id from asin_fitments where upper(asin)=? and vehicle_id=? limit 1",
                (asin, vehicle_id),
            ).fetchone()
            if exists:
                continue
            conn.execute(
                """
                insert into asin_fitments(
                    asin,vehicle_id,brand,model,generation,chassis_code,year_start,year_end,
                    engine_code,trim,fitment_confidence,fitment_source,fitment_note,verified_status,created_at,updated_at
                ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    asin,
                    vehicle_id,
                    str(vehicle["brand"] or payload.get("brand") or "").strip(),
                    str(vehicle["model"] or payload.get("model") or "").strip(),
                    str(vehicle["generation"] or payload.get("generation") or "").strip(),
                    str(vehicle["chassis_code"] or payload.get("chassis_code") or "").strip(),
                    vehicle["year_start"] if vehicle["year_start"] is not None else year_start,
                    vehicle["year_end"] if vehicle["year_end"] is not None else year_end,
                    str(vehicle["engine_code"] or payload.get("engine_code") or "").strip(),
                    str(payload.get("trim") or "").strip(),
                    str(payload.get("fitment_confidence") or "Medium").strip(),
                    str(payload.get("fitment_source") or "Manual").strip(),
                    str(payload.get("fitment_note") or "").strip(),
                    str(payload.get("verified_status") or "Unverified").strip(),
                    created,
                    created,
                ),
            )
    return {"ok": True, "asin": asin, "fitments": asin_fitment_rows(asin), "vehicles": vehicle_options()}


@app.delete("/api/product/{asin}/fitments/{fitment_id}")
def delete_product_fitment(asin: str, fitment_id: int):
    asin = asin.upper().strip()
    with db() as conn:
        conn.execute("delete from asin_fitments where id=? and upper(asin)=?", (fitment_id, asin))
    return {"ok": True, "asin": asin, "fitments": asin_fitment_rows(asin)}


@app.post("/api/fitment-evidence/{evidence_id}/action")
def update_fitment_evidence_action(evidence_id: int, entry: dict[str, Any]):
    payload = entry or {}
    action = str(payload.get("action") or "").strip()
    rows = query("select * from fitment_evidence where id=?", (evidence_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="Fitment evidence not found.")
    evidence = rows[0]
    asin = str(evidence.get("asin") or "").upper().strip()
    updated = now()
    if action in {"reject", "ignore", "mark_mismatch"}:
        with db() as conn:
            conn.execute(
                "update fitment_evidence set status='rejected', reason=trim(coalesce(reason,'') || char(10) || ?), updated_at=? where id=?",
                (str(payload.get("note") or action), updated, evidence_id),
            )
        return {"ok": True, "status": "rejected", "asin": asin}
    if action == "confirm_engine_platform":
        with db() as conn:
            conn.execute("update fitment_evidence set status='engine_platform_only', updated_at=? where id=?", (updated, evidence_id))
        return {"ok": True, "status": "engine_platform_only", "asin": asin}
    if action == "confirm_vehicle_fitment":
        vehicle_id = find_or_create_vehicle({
            "brand": evidence.get("standard_make") or evidence.get("extracted_make"),
            "model": evidence.get("standard_model") or evidence.get("extracted_model"),
            "year_start": evidence.get("extracted_year_start"),
            "year_end": evidence.get("extracted_year_end"),
            "engine_code": evidence.get("extracted_engine") or "",
            "vehicle_type": "Automotive",
            "fitment_note": f"Confirmed from fitment evidence #{evidence_id}. {evidence.get('reason') or ''}",
        })
        if not vehicle_id:
            raise HTTPException(status_code=400, detail="Cannot create vehicle from this evidence.")
        with db() as conn:
            exists = conn.execute(
                "select id from asin_fitments where upper(asin)=? and vehicle_id=? limit 1",
                (asin, vehicle_id),
            ).fetchone()
            vehicle = conn.execute("select * from vehicles where id=?", (vehicle_id,)).fetchone()
            if not exists:
                conn.execute(
                    """
                    insert into asin_fitments(
                        asin,vehicle_id,brand,model,generation,chassis_code,year_start,year_end,
                        engine_code,trim,fitment_confidence,fitment_source,fitment_note,verified_status,created_at,updated_at
                    ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        asin,
                        vehicle_id,
                        str(vehicle["brand"] or "").strip(),
                        str(vehicle["model"] or "").strip(),
                        str(vehicle["generation"] or "").strip(),
                        str(vehicle["chassis_code"] or "").strip(),
                        vehicle["year_start"],
                        vehicle["year_end"],
                        str(vehicle["engine_code"] or "").strip(),
                        "",
                        "High",
                        "User Confirmed Fitment Evidence",
                        f"Confirmed from evidence #{evidence_id}.",
                        "Checked",
                        updated,
                        updated,
                    ),
                )
            conn.execute(
                "update fitment_evidence set status='confirmed', matched_vehicle_id=?, updated_at=? where id=?",
                (vehicle_id, updated, evidence_id),
            )
        return {"ok": True, "status": "confirmed", "asin": asin, "vehicle_id": vehicle_id}
    raise HTTPException(status_code=400, detail="Unknown fitment evidence action.")


@app.post("/api/product/{asin}/platform-fitments")
def add_product_platform_fitment(asin: str, entry: dict[str, Any]):
    asin = asin.upper().strip()
    if not asin:
        raise HTTPException(status_code=400, detail="ASIN is required")
    payload = entry or {}
    platform_id = int_value(payload.get("platform_id"))
    platform_type = str(payload.get("platform_type") or "").strip()
    platform_name = str(payload.get("platform_name") or "").strip()
    is_generic_fitment = (
        str(payload.get("generic_fitment") or "").lower() in {"1", "true", "yes", "on"}
        or platform_type == "通用适配"
        or platform_name == "通用适配"
    )
    if is_generic_fitment:
        platform_type = "通用适配"
        platform_name = "通用适配"
    if not platform_id:
        if not is_generic_fitment:
            platform_id = create_or_update_platform(payload)
    created = now()
    with db() as conn:
        platform = None
        if platform_id:
            platform = conn.execute("select * from platforms where id=?", (platform_id,)).fetchone()
            if not platform:
                raise HTTPException(status_code=404, detail="Platform not found.")
            exists = conn.execute(
                "select id from asin_platform_fitments where upper(asin)=? and platform_id=? limit 1",
                (asin, platform_id),
            ).fetchone()
        else:
            exists = conn.execute(
                """
                select id from asin_platform_fitments
                where upper(asin)=? and platform_id is null
                  and lower(coalesce(platform_type,''))=lower(?)
                  and lower(coalesce(platform_name,''))=lower(?)
                limit 1
                """,
                (asin, platform_type, platform_name),
            ).fetchone()
        if not exists:
            conn.execute(
                """
                insert into asin_platform_fitments(
                    asin,platform_id,platform_name,platform_type,fitment_confidence,fitment_source,fitment_note,verified_status,created_at,updated_at
                ) values(?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    asin,
                    platform_id,
                    str((platform["platform_name"] if platform else platform_name) or payload.get("platform_name") or "").strip(),
                    str((platform["platform_type"] if platform else platform_type) or payload.get("platform_type") or "Engine Platform").strip(),
                    str(payload.get("fitment_confidence") or "Medium").strip(),
                    str(payload.get("fitment_source") or "Manual").strip(),
                    str(payload.get("fitment_note") or "").strip(),
                    str(payload.get("verified_status") or "Unverified").strip(),
                    created,
                    created,
                ),
            )
    return {"ok": True, "asin": asin, "platform_fitments": asin_platform_fitment_rows(asin), "platforms": platform_options(), "platform_library": platform_library_from_fitments()}


@app.delete("/api/product/{asin}/platform-fitments/{fitment_id}")
def delete_product_platform_fitment(asin: str, fitment_id: int):
    asin = asin.upper().strip()
    with db() as conn:
        conn.execute("delete from asin_platform_fitments where id=? and upper(asin)=?", (fitment_id, asin))
    return {"ok": True, "asin": asin, "platform_fitments": asin_platform_fitment_rows(asin)}


@app.get("/api/vehicles")
def get_vehicles():
    return {"items": vehicle_options(), "library": vehicle_library_from_fitments()}


@app.post("/api/vehicles/{vehicle_id}/wikipedia-enrich")
def wikipedia_enrich_vehicle(vehicle_id: int, payload: dict[str, Any] | None = None):
    payload = payload or {}
    return enrich_vehicle_from_wikipedia(vehicle_id, apply_update=bool(payload.get("apply", True)))


@app.post("/api/product/{asin}/fitments/wikipedia-enrich")
def wikipedia_enrich_product_fitments(asin: str, payload: dict[str, Any] | None = None):
    asin = asin.upper().strip()
    payload = payload or {}
    fitments = asin_fitment_rows(asin)
    vehicle_ids = []
    for row in fitments:
        vehicle_id = int_value(row.get("vehicle_id"))
        if vehicle_id and vehicle_id not in vehicle_ids:
            vehicle_ids.append(vehicle_id)
    limit = int_value(payload.get("limit")) or len(vehicle_ids)
    results = []
    for vehicle_id in vehicle_ids[:limit]:
        try:
            results.append(enrich_vehicle_from_wikipedia(vehicle_id, apply_update=bool(payload.get("apply", True))))
        except Exception as exc:
            results.append({"ok": False, "vehicle_id": vehicle_id, "message": str(exc)})
    return {
        "ok": True,
        "asin": asin,
        "checked": len(results),
        "total_vehicle_fitments": len(vehicle_ids),
        "results": results,
        "fitments": asin_fitment_rows(asin),
    }


@app.get("/api/platforms")
def get_platforms():
    return {"items": platform_options(), "library": platform_library_from_fitments()}


@app.post("/api/platforms")
def create_platform(entry: dict[str, Any]):
    platform_id = create_or_update_platform(entry or {})
    return {"ok": True, "platform": next((row for row in platform_options() if row["id"] == platform_id), None), "library": platform_library_from_fitments()}


@app.put("/api/platforms/{platform_id}")
def update_platform(platform_id: int, entry: dict[str, Any]):
    updated_id = create_or_update_platform(entry or {}, platform_id)
    return {"ok": True, "platform": next((row for row in platform_options() if row["id"] == updated_id), None), "library": platform_library_from_fitments()}


@app.put("/api/vehicles/{vehicle_id}")
def update_vehicle(vehicle_id: int, entry: dict[str, Any]):
    payload = entry or {}
    year_start = int_value(payload.get("year_start"))
    year_end = int_value(payload.get("year_end"))
    if not year_start and not year_end:
        year_start, year_end = split_year_range(str(payload.get("year_range") or ""))
    brand = str(payload.get("brand") or "").strip()
    model = str(payload.get("model") or "").strip()
    if not brand or not model:
        raise HTTPException(status_code=400, detail="Brand and model are required.")
    updated = now()
    with db() as conn:
        vehicle = conn.execute("select id from vehicles where id=?", (vehicle_id,)).fetchone()
        if not vehicle:
            raise HTTPException(status_code=404, detail="Vehicle not found.")
        conn.execute(
            """
            update vehicles
            set brand=?, model=?, generation=?, chassis_code=?, year_start=?, year_end=?,
                engine_code=?, vehicle_type=?, image_url=?, notes=?, updated_at=?
            where id=?
            """,
            (
                brand,
                model,
                str(payload.get("generation") or "").strip(),
                str(payload.get("chassis_code") or "").strip(),
                year_start,
                year_end,
                str(payload.get("engine_code") or "").strip(),
                str(payload.get("vehicle_type") or "").strip(),
                str(payload.get("image_url") or "").strip(),
                str(payload.get("notes") or "").strip(),
                updated,
                vehicle_id,
            ),
        )
        conn.execute(
            """
            update asin_fitments
            set brand=?, model=?, generation=?, chassis_code=?, year_start=?, year_end=?, engine_code=?, updated_at=?
            where vehicle_id=?
            """,
            (
                brand,
                model,
                str(payload.get("generation") or "").strip(),
                str(payload.get("chassis_code") or "").strip(),
                year_start,
                year_end,
                str(payload.get("engine_code") or "").strip(),
                updated,
                vehicle_id,
            ),
        )
    return {"ok": True, "vehicle": next((row for row in vehicle_options() if row["id"] == vehicle_id), None)}


@app.post("/api/amazon-url")
def add_amazon_url(entry: dict[str, Any]):
    url = (entry.get("url") or entry.get("amazon_url") or "").strip()
    asin = (entry.get("asin") or extract_asin_from_url_or_text(url)).upper().strip()
    if not asin:
        raise HTTPException(status_code=400, detail="Cannot find ASIN in the URL. Please enter ASIN manually.")
    original_url = url or amazon_us_url(asin)
    existing = (query("select * from product_edits where upper(asin)=?", (asin,)) or [{}])[0]
    values: dict[str, Any] = {field: existing.get(field) for field in EDIT_FIELDS}
    values["amazon_url"] = amazon_us_url(asin)
    fetched: dict[str, Any] = {}
    warning = ""
    if "amazon.com" in original_url:
        try:
            fetched = fetch_amazon_public_fields(original_url, asin)
            values.update({k: v for k, v in fetched.items() if k in EDIT_FIELDS})
        except HTTPException as exc:
            warning = str(exc.detail)
        except Exception as exc:
            warning = f"Amazon public page fetch failed: {exc}"
    else:
        warning = "Only Amazon US URLs are fetched automatically. Canonical ASIN URL saved without page parsing."
    suggestion = fitment_type_suggestion(
        values.get("amazon_title"),
        values.get("brand"),
        fetched.get("bullet_points"),
        fetched.get("product_description"),
        values.get("vehicle_fitment"),
        values.get("fitment_years"),
        values.get("fitment_models"),
        values.get("notes"),
    )
    values["fitment_type"] = suggestion["fitment_type"]
    values["fitment_suggestion_json"] = json.dumps(suggestion, ensure_ascii=False)
    saved = upsert_product_edit(asin, values)
    evidence = save_fitment_evidence(
        asin,
        "amazon_detail",
        fitment_evidence_text(values.get("amazon_title"), values.get("brand"), fetched.get("bullet_points"), fetched.get("product_description")),
        suggestion,
    )
    auto_fitment = auto_link_verified_parc_fitment(asin, suggestion)
    return {"ok": True, "asin": asin, "saved": saved, "fetched": fetched, "fitment_suggestion": suggestion, "fitment_evidence": evidence, "auto_fitment": auto_fitment, "warning": warning}


@app.post("/api/product/{asin}/refresh-metadata")
def refresh_product_metadata(asin: str):
    asin = asin.upper().strip()
    if not ASIN_RE.fullmatch(asin):
        raise HTTPException(status_code=400, detail="Invalid ASIN")
    result = add_amazon_url({"asin": asin, "url": amazon_us_url(asin)})
    fetched = result.get("fetched") or {}
    managed_product = vehicle_linkable_asin_catalog().get(asin, {})
    related_rows = query(
        "select * from category_related_asin where upper(asin)=? order by coalesce(monthly_revenue,0) desc, id desc",
        (asin,),
    )

    def resolved_value(fetched_key: str, product_key: str, related_key: str = "") -> str:
        candidates = [fetched.get(fetched_key), managed_product.get(product_key)]
        if related_key:
            candidates.extend(row.get(related_key) for row in related_rows)
        return next((str(value).strip() for value in candidates if str(value or "").strip()), "")

    title = resolved_value("amazon_title", "amazon_title", "product_title")
    brand = resolved_value("brand", "brand", "brand")
    image_url = resolved_value("image_url", "image_url", "image_url")
    category_path = resolved_value("category_path", "category_path", "category_path")
    bullet_points = resolved_value("bullet_points", "bullet_points", "bullet_points")
    overview = resolved_value("product_description", "notes", "product_overview")
    intro = overview or bullet_points or title
    save_values = {
        "amazon_title": title,
        "brand": brand,
        "image_url": image_url,
        "category_path": category_path,
        "notes": intro,
    }

    result["saved"] = upsert_product_edit(asin, save_values)
    source = "amazon_live" if fetched else "company_asin_library"
    with db() as conn:
        conn.execute(
            """
            update category_related_asin
            set product_title=coalesce(nullif(?,''), product_title),
                brand=coalesce(nullif(?,''), brand),
                image_url=coalesce(nullif(?,''), image_url),
                category_path=coalesce(nullif(?,''), category_path),
                bullet_points=coalesce(nullif(?,''), bullet_points),
                product_overview=coalesce(nullif(?,''), product_overview),
                source_url=coalesce(nullif(?,''), source_url)
            where upper(asin)=?
            """,
            (
                title,
                brand,
                image_url,
                category_path,
                bullet_points,
                overview or intro,
                amazon_us_url(asin),
                asin,
            ),
        )
    return {
        **result,
        "metadata_source": source,
        "updated_fields": sorted(key for key, value in save_values.items() if value),
        "has_image": bool(image_url),
        "has_intro": bool(intro),
    }


@app.post("/api/amazon-url/bulk")
def update_all_amazon_urls():
    rows = build_product_library()
    results: list[dict[str, Any]] = []
    for row in rows:
        asin = str(row.get("asin") or "").upper().strip()
        if not asin or not ASIN_RE.fullmatch(asin):
            continue
        try:
            result = add_amazon_url({"asin": asin, "url": row.get("amazon_url") or amazon_us_url(asin)})
            results.append(
                {
                    "asin": asin,
                    "updated": bool(result.get("fetched")),
                    "fields": sorted((result.get("fetched") or {}).keys()),
                    "warning": result.get("warning") or "",
                }
            )
        except Exception as exc:
            results.append({"asin": asin, "updated": False, "fields": [], "warning": str(exc)})
    return {
        "ok": True,
        "total": len(results),
        "updated": sum(1 for item in results if item.get("updated")),
        "warnings": sum(1 for item in results if item.get("warning")),
        "items": results,
    }


@app.delete("/api/asin/{asin}")
def delete_asin(asin: str):
    asin = asin.upper().strip()
    if not asin:
        raise HTTPException(status_code=400, detail="ASIN涓嶈兘涓虹┖")
    deleted: dict[str, int] = {}
    with db() as conn:
        for table in ["product_snapshots", "sales_history", "bsr_history", "keyword_history", "manual_entries", "text_entries", "core_data_entries", "product_edits", "score_history", "candidate_asin", "asin_fitments", "asin_platform_fitments"]:
            cur = conn.execute(f"delete from {table} where upper(asin)=?", (asin,))
            deleted[table] = cur.rowcount
        cur = conn.execute("delete from ocr_summary where upper(asins) like ?", (f"%{asin}%",))
        deleted["ocr_summary"] = cur.rowcount
        cur = conn.execute("delete from ocr_detail where file_name not in (select file_name from ocr_summary)")
        deleted["ocr_detail_orphans"] = cur.rowcount
    return {"ok": True, "asin": asin, "deleted": deleted}


@app.get("/api/analysis/{asin}")
def analysis(asin: str):
    asin = asin.upper().strip()
    scores = calc_scores()
    score = next((x for x in scores if str(x.get("asin", "")).upper() == asin), None)
    return {
        "asin": asin,
        "score": score,
        "sales": query(
            """
            select period,
                   max(units) as units,
                   max(revenue) as revenue,
                   count(*) as source_count
            from sales_history
            where upper(asin)=?
              and granularity in ('monthly','screenshot_snapshot')
            group by period
            order by period
            """,
            (asin,),
        ),
        "bsr": query(
            """
            select observed_at,
                   min(bsr_automotive) as bsr_automotive,
                   min(bsr_subcategory) as bsr_subcategory,
                   coalesce(min(bsr_subcategory), min(bsr_automotive)) as bsr_display,
                   count(*) as source_count
            from bsr_history
            where upper(asin)=?
            group by observed_at
            order by observed_at
            """,
            (asin,),
        ),
        "keywords": query(
            """
            select keyword,keyword_cn,observed_at,search_volume,aba_rank,natural_rank,ad_rank,traffic_share,purchase_volume,click_volume,product_count,source_file
            from keyword_history
            where upper(asin)=? or asin=''
            order by coalesce(search_volume,0) desc, imported_at desc
            limit 200
            """,
            (asin,),
        ),
    }


@app.get("/api/search")
def search_products(q: str = ""):
    q_norm = (q or "").strip().upper()
    rows = build_product_library()
    if not q_norm:
        return {"items": rows[:50]}
    items = []
    for row in rows:
        haystack = " ".join(
            str(row.get(k) or "")
            for k in ["asin", "custom_name", "amazon_title", "brand", "modification_lane", "vehicle_fitment", "fitment_models", "replace_part_numbers"]
        ).upper()
        if q_norm in haystack:
            items.append(row)
    return {"items": items[:50]}


@app.get("/api/rankings/{mode}")
def rankings(mode: str):
    return {"mode": mode, "items": ranking_view(mode)}


@app.get("/api/compare")
def compare(asins: str):
    asin_list = [a.strip().upper() for a in asins.split(",") if a.strip()]
    if not asin_list:
        return {"items": []}
    scores = {str(x.get("asin", "")).upper(): x for x in calc_scores()}
    library = {str(x.get("asin", "")).upper(): x for x in build_product_library()}
    items = []
    for asin in asin_list:
        library_row = library.get(asin) or {"asin": asin}
        items.append(
            {
                "asin": asin,
                "score": scores.get(asin),
                "library": library_row,
                "categories": library_row.get("category_matches") or category_matches_for_product(library_row),
                "sales": query(
                    "select period,max(units) as units,max(revenue) as revenue from sales_history where upper(asin)=? and granularity in ('monthly','screenshot_snapshot') group by period order by period",
                    (asin,),
                ),
                "bsr": query(
                    "select observed_at,min(bsr_automotive) as bsr_automotive,min(bsr_subcategory) as bsr_subcategory,coalesce(min(bsr_subcategory),min(bsr_automotive)) as bsr_display from bsr_history where upper(asin)=? group by observed_at order by observed_at",
                    (asin,),
                ),
                "keywords": query("select keyword,search_volume,traffic_share from keyword_history where upper(asin)=? order by coalesce(search_volume,0) desc limit 20", (asin,)),
            }
        )
    return {"items": items}


def score_standard_rows() -> list[dict[str, Any]]:
    rows = query(
        """
        select * from score_standard_versions
        where score_system='Amazon Opportunity Score'
        order by case when version='V1.0' then 0 when version='Hill' then 1 when version='V0.1 Legacy' then 2 else 3 end,
                 updated_at desc
        """
    )
    for row in rows:
        try:
            row["standard"] = json.loads(row.get("standard_json") or "{}")
        except json.JSONDecodeError:
            row["standard"] = {}
    return rows



def monthly_sales_bucket_score(value: Any) -> float:
    sales = number(value) or 0
    if sales >= 1000: return 10
    if sales >= 700: return 9
    if sales >= 500: return 8
    if sales >= 300: return 7
    if sales >= 200: return 6
    if sales >= 100: return 5
    if sales >= 50: return 4
    if sales >= 20: return 2
    if sales >= 10: return 1
    return 0


def avg(values: list[float]) -> float | None:
    vals = [v for v in values if v is not None]
    return sum(vals) / len(vals) if vals else None


def median(values: list[float]) -> float | None:
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    mid = len(vals) // 2
    return vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2


def score_by_thresholds(value: Any, thresholds: list[tuple[float, float]]) -> float:
    current = number(value) or 0
    for threshold, score in thresholds:
        if current >= threshold:
            return score
    return 0


def sales_trend_bucket_score(growth_rate: Any, monthly_sales: Any) -> float:
    growth = number(growth_rate)
    if growth is None:
        return 4 if (number(monthly_sales) or 0) > 0 else 0
    if growth >= 20: return 7
    if growth > 3: return 6
    if growth >= -3: return 5
    if growth < 0: return 1
    return 2


def category_keyword_score(category: dict[str, Any], effective_count: float, original_count: float) -> float:
    keywords = [item.strip() for item in re.split(r"[,;/|\s]+", str(category.get("category_keywords") or "")) if item.strip()]
    search_volume_score = 1 if (number(category.get("monthly_sales")) or 0) > 0 else 0
    richness_score = 2 if len(set(keywords)) > 3 else 0
    ratio = (effective_count / original_count) if original_count else 0
    precision_score = 2 if ratio >= 0.7 else 1 if ratio >= 0.5 else 0
    return search_volume_score + richness_score + precision_score


def revenue_avg_score(value: Any) -> float:
    return score_by_thresholds(value, [(100000, 10), (80000, 9), (50000, 8), (30000, 7), (20000, 6), (15000, 5), (8000, 4), (4000, 2), (1500, 1)])


def revenue_median_score(value: Any) -> float:
    return score_by_thresholds(value, [(50000, 7), (30000, 6), (15000, 5), (8000, 4), (4000, 2), (1500, 1)])


def top5_revenue_score(revenues: list[float]) -> float:
    top5 = sorted([v for v in revenues if v is not None], reverse=True)[:5]
    if sum(1 for v in top5 if v >= 50000) >= 3: return 5
    if sum(1 for v in top5 if v >= 40000) >= 2: return 4
    if sum(1 for v in top5 if v >= 30000) >= 3: return 3
    if sum(1 for v in top5 if v >= 20000) >= 2: return 2
    if sum(1 for v in top5 if v >= 10000) >= 2: return 1
    return 0


def price_value_score(value: Any) -> float:
    return score_by_thresholds(value, [(150, 3), (80, 2), (40, 1)])


def low_review_high_revenue_score(rows: list[dict[str, Any]]) -> float:
    low_review_revenues = []
    for row in rows:
        reviews = number(row.get("reviews")) or number(row.get("review_count")) or number(row.get("ratings")) or 0
        revenue = number(row.get("monthly_revenue")) or 0
        if reviews < 100 and revenue > 0:
            low_review_revenues.append(revenue)
    if sum(1 for v in low_review_revenues if v >= 20000) >= 3: return 12
    if sum(1 for v in low_review_revenues if v >= 20000) >= 2: return 10
    if sum(1 for v in low_review_revenues if v >= 10000) >= 2: return 8
    if sum(1 for v in low_review_revenues if v >= 10000) >= 1: return 5
    if low_review_revenues: return 2
    return 0


def listing_age_months(launch_date: Any) -> float | None:
    text = str(launch_date or "").strip()
    if not text:
        return None
    match = re.search(r"(20\d{2}|19\d{2})(?:[-/?.](\d{1,2}))?", text)
    if not match:
        return None
    year = int(match.group(1))
    month = int(match.group(2) or 1)
    current = datetime.now()
    return max(0, (current.year - year) * 12 + current.month - month)


def new_listing_sales_score(rows: list[dict[str, Any]]) -> tuple[float, bool]:
    new_revenues = []
    saw_listing_data = False
    for row in rows:
        age = listing_age_months(row.get("launch_date"))
        if age is None:
            continue
        saw_listing_data = True
        if age <= 24:
            revenue = number(row.get("monthly_revenue")) or 0
            if revenue > 0:
                new_revenues.append(revenue)
    if sum(1 for v in new_revenues if v >= 20000) >= 3: return 10, False
    if sum(1 for v in new_revenues if v >= 20000) >= 2: return 8, False
    if sum(1 for v in new_revenues if v >= 10000) >= 2: return 6, False
    if sum(1 for v in new_revenues if v >= 10000) >= 1: return 4, False
    if new_revenues: return 2, False
    return 0, not saw_listing_data


def cr4_revenue_score(revenues: list[float]) -> tuple[float, float | None]:
    vals = sorted([v for v in revenues if v is not None and v > 0], reverse=True)
    total = sum(vals)
    if not total:
        return 0, None
    share = sum(vals[:4]) / total
    if 0.2 <= share < 0.4: return 8, share
    if share < 0.2: return 6, share
    if share < 0.7: return 3, share
    return 0, share


def rating_health_score(rows: list[dict[str, Any]]) -> tuple[float, float | None]:
    ratings = [number(row.get("rating")) for row in rows if number(row.get("rating")) is not None]
    rating = median(ratings)
    if rating is None:
        return 0, None
    return (round(min(5, rating), 1), rating) if rating >= 3.8 else (0, rating)


def present_text(value: Any) -> bool:
    return bool(str(value or "").strip())


def present_number(value: Any) -> bool:
    parsed = number(value)
    return parsed is not None and parsed > 0


def month_key(value: Any) -> str:
    text = str(value or "").strip()
    match = re.match(r"^(20\d{2}|19\d{2})[-/.年]\s*(1[0-2]|0?[1-9])", text)
    if not match:
        return ""
    return f"{match.group(1)}-{int(match.group(2)):02d}"


def asin_v1_data_completeness(
    asin: str,
    library: dict[str, Any],
    sales_trend_rows: list[dict[str, Any]],
    bsr_trend_rows: list[dict[str, Any]],
    category_matches: list[dict[str, Any]],
    keyword_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    sales_months = {
        month_key(row.get("period"))
        for row in sales_trend_rows
        if month_key(row.get("period")) and (present_number(row.get("units")) or present_number(row.get("revenue")))
    }
    bsr_points = [
        row for row in bsr_trend_rows
        if present_text(row.get("observed_at")) and (
            present_number(row.get("bsr_display"))
            or present_number(row.get("bsr_subcategory"))
            or present_number(row.get("bsr_automotive"))
        )
    ]
    listing_age_present = (
        present_text(library.get("first_available_date"))
        or present_text(library.get("launch_date"))
        or present_number(library.get("days_live"))
    )
    has_category = bool(category_matches)
    has_keyword = (
        present_text(library.get("traffic_keywords"))
        or present_number(library.get("total_keywords"))
        or bool(keyword_rows)
    )
    checks = [
        {
            "dimension": "市场需求",
            "score_key": "monthly_sales_score",
            "field_label": "月销量",
            "field_keys": ["monthly_sales"],
            "scope": "ASIN",
            "ok": present_number(library.get("monthly_sales")),
            "current_value": library.get("monthly_sales"),
            "why": "V1.0 月销量表现用于判断有效 ASIN 平均月销量。",
            "how_to_fill": "从 Amazon/卖家精灵/Keepa 报告补入 monthly_sales。",
        },
        {
            "dimension": "市场需求",
            "score_key": "bsr_stability_score",
            "field_label": "近90天 BSR 历史",
            "field_keys": ["bsr_history.bsr_subcategory", "bsr_history.bsr_automotive"],
            "scope": "ASIN",
            "ok": len(bsr_points) >= 3,
            "current_value": f"{len(bsr_points)} 条",
            "why": "V1.0 BSR 稳定性需要判断近90天是否连续、稳定或改善。",
            "how_to_fill": "补入近90天 BSR 截图或周期数据，至少覆盖多个时间点。",
        },
        {
            "dimension": "市场需求",
            "score_key": "sales_trend_score",
            "field_label": "近90天销量趋势",
            "field_keys": ["sales_history.period", "sales_history.units"],
            "scope": "ASIN",
            "ok": len(sales_months) >= 3,
            "current_value": f"{len(sales_months)} 个月",
            "why": "V1.0 销量趋势需要判断近90天增长、稳定、波动或下滑。",
            "how_to_fill": "补入最近3个月的月销量，最好带月销售额。",
        },
        {
            "dimension": "市场需求",
            "score_key": "keyword_demand_score",
            "field_label": "关键词需求数据",
            "field_keys": ["traffic_keywords", "keyword_history.search_volume", "category_keywords"],
            "scope": "品类/关键词",
            "ok": has_keyword or has_category,
            "current_value": "已有关联关键词/品类" if (has_keyword or has_category) else "",
            "why": "V1.0 关键词需求包含搜索量、丰富度、精准度。",
            "how_to_fill": "补核心关键词搜索量、相关关键词数量，并确认有效样本数/原始样本数。",
        },
        {
            "dimension": "销售额空间",
            "score_key": "avg_revenue_per_valid_asin_score",
            "field_label": "月销售额",
            "field_keys": ["monthly_revenue"],
            "scope": "ASIN",
            "ok": present_number(library.get("monthly_revenue")),
            "current_value": library.get("monthly_revenue"),
            "why": "V1.0 平均月销售额、中位数、Top5销售额都依赖 ASIN 月销售额。",
            "how_to_fill": "补入 monthly_revenue；如果只有价格和销量，系统后续可折算。",
        },
        {
            "dimension": "销售额空间",
            "score_key": "price_value_score",
            "field_label": "售价",
            "field_keys": ["price"],
            "scope": "ASIN",
            "ok": present_number(library.get("price")),
            "current_value": library.get("price"),
            "why": "V1.0 客单价价值分基于有效样本售价中位数。",
            "how_to_fill": "补入 Amazon 当前售价或报告中的 Buy Box 价格。",
        },
        {
            "dimension": "改装细分品类进入机会",
            "score_key": "low_review_high_revenue_score",
            "field_label": "评论数",
            "field_keys": ["review_count", "rating_count"],
            "scope": "ASIN",
            "ok": present_number(library.get("review_count")) or present_number(library.get("rating_count")),
            "current_value": library.get("review_count") or library.get("rating_count"),
            "why": "V1.0 低评论高销售机会点需要 review_count < 100 与月销售额配合判断。",
            "how_to_fill": "补入 review_count / ratings 数量。",
        },
        {
            "dimension": "改装细分品类进入机会",
            "score_key": "new_listing_sales_score",
            "field_label": "上架时间/上架天数",
            "field_keys": ["first_available_date", "launch_date", "days_live"],
            "scope": "ASIN",
            "ok": listing_age_present,
            "current_value": library.get("first_available_date") or library.get("launch_date") or library.get("days_live"),
            "why": "V1.0 新品出单能力需要识别上架时间是否 ≤24个月。",
            "how_to_fill": "补 Amazon first_available_date、launch_date 或 days_live。",
        },
        {
            "dimension": "改装细分品类进入机会",
            "score_key": "asin_cr4_revenue_score",
            "field_label": "有效样本池销售额",
            "field_keys": ["category_related_asin.monthly_revenue"],
            "scope": "品类样本池",
            "ok": has_category and present_number(library.get("monthly_revenue")),
            "current_value": "已关联品类" if has_category else "",
            "why": "V1.0 CR4 必须用清洗后的有效样本总月销售额作分母，不能只看单个 ASIN。",
            "how_to_fill": "把 ASIN 关联到细分品类，并补齐该品类有效样本池的 monthly_revenue。",
        },
        {
            "dimension": "竞争进入难度",
            "score_key": "rating_health_score",
            "field_label": "商品评分",
            "field_keys": ["rating_avg", "rating"],
            "scope": "ASIN",
            "ok": present_number(library.get("rating_avg")) or present_number(library.get("rating")),
            "current_value": library.get("rating_avg") or library.get("rating"),
            "why": "V1.0 商品评分低于3.8直接记0，高于等于3.8按评分计分。",
            "how_to_fill": "补入 Amazon Rating 星级。",
        },
        {
            "dimension": "竞争进入难度",
            "score_key": "ad_competition_score",
            "field_label": "广告竞争/ACOS",
            "field_keys": ["acos", "ad_cost_to_sales", "ad_cost_est"],
            "scope": "品类/广告",
            "ok": present_number(library.get("acos")) or present_number(library.get("ad_cost_to_sales")) or present_number(library.get("ad_cost_est")),
            "current_value": library.get("acos") or library.get("ad_cost_to_sales") or library.get("ad_cost_est"),
            "why": "V1.0 广告竞争强度优先使用广告成本占销售额/参考 ACOS；暂无数据默认5/10并标记待补。",
            "how_to_fill": "补广告成本占销售额、参考 ACOS，或保留“广告数据待补”。",
        },
    ]
    missing = [item for item in checks if not item["ok"]]
    ready = [item for item in checks if item["ok"]]
    by_dimension: dict[str, dict[str, Any]] = {}
    for item in checks:
        bucket = by_dimension.setdefault(item["dimension"], {"dimension": item["dimension"], "missing": 0, "ready": 0, "items": []})
        bucket["items"].append(item)
        bucket["ready" if item["ok"] else "missing"] += 1
    return {
        "score_system": "Amazon Opportunity Score",
        "score_version": "V1.0",
        "asin": asin,
        "summary": {
            "required_count": len(checks),
            "ready_count": len(ready),
            "missing_count": len(missing),
            "completion_rate": round(len(ready) / len(checks) * 100, 1) if checks else 0,
        },
        "missing_items": missing,
        "ready_items": ready,
        "dimensions": list(by_dimension.values()),
        "note": "单个 ASIN 只提示自身与关联样本所需数据；中位数、Top5、CR4 等仍按细分品类有效样本池计算。",
    }


def amazon_opportunity_ranking_v1() -> list[dict[str, Any]]:
    categories = category_list()["items"]
    rows: list[dict[str, Any]] = []
    for row in categories:
        related_rows = query("select * from category_related_asin where category_id=?", (row.get("id"),))
        annotated = annotate_related_asin_quality(row, related_rows)
        effective = [item for item in annotated if is_effective_category_sample(item)]
        sample_rows = effective or annotated
        revenues = [category_sample_revenue(item) for item in sample_rows]
        sales_units = [category_sample_sales(item) for item in sample_rows]
        prices = [number(item.get("price")) for item in sample_rows if number(item.get("price")) is not None]
        avg_monthly_sales = avg(sales_units)
        avg_revenue = avg(revenues)
        median_revenue = median(revenues)
        median_price = median(prices)

        monthly_sales_part = monthly_sales_bucket_score(avg_monthly_sales)
        bsr_stability_part = 0
        display_monthly_sales = number(row.get("display_monthly_sales")) or number(row.get("monthly_sales")) or sum(sales_units)
        display_monthly_revenue = number(row.get("display_monthly_revenue")) or number(row.get("monthly_revenue")) or sum(revenues)
        sales_trend_part = sales_trend_bucket_score(row.get("growth_rate"), display_monthly_sales)
        keyword_part = category_keyword_score(row, len(effective), len(annotated))
        demand_strength_score = round(monthly_sales_part + bsr_stability_part + sales_trend_part + keyword_part, 1)

        avg_revenue_score = revenue_avg_score(avg_revenue)
        median_revenue_score_value = revenue_median_score(median_revenue)
        top5_revenue_score_value = top5_revenue_score(revenues)
        price_value_score_value = price_value_score(median_price)
        revenue_potential_score = round(avg_revenue_score + median_revenue_score_value + top5_revenue_score_value + price_value_score_value, 1)

        low_review_score = low_review_high_revenue_score(sample_rows)
        new_listing_score, listing_age_pending = new_listing_sales_score(sample_rows)
        asin_cr4_score, asin_cr4_share = cr4_revenue_score(revenues)
        category_entry_opportunity_score = round(low_review_score + new_listing_score + asin_cr4_score, 1)

        rating_score, median_rating = rating_health_score(sample_rows)
        ad_competition_score = 5
        competition_entry_score = round(rating_score + ad_competition_score, 1)
        total_score = round(demand_strength_score + revenue_potential_score + category_entry_opportunity_score + competition_entry_score, 1)
        grade = "A" if total_score >= 80 else "B" if total_score >= 65 else "C" if total_score >= 50 else "D"
        pending_notes = ["BSR stability data pending", "ad data pending"]
        if listing_age_pending:
            pending_notes.append("listing age data pending")

        rows.append({
            "rank_type": "category",
            "score_version": "V1.0",
            "category_id": row.get("id"),
            "category_name": row.get("category_name"),
            "category_name_en": row.get("category_name_en"),
            "category_keywords": row.get("category_keywords"),
            "monthly_sales": display_monthly_sales,
            "monthly_revenue": display_monthly_revenue,
            "avg_monthly_sales_per_valid_asin": round(avg_monthly_sales, 1) if avg_monthly_sales is not None else None,
            "avg_revenue_per_valid_asin": round(avg_revenue, 1) if avg_revenue is not None else None,
            "median_revenue_per_valid_asin": round(median_revenue, 1) if median_revenue is not None else None,
            "median_price": round(median_price, 1) if median_price is not None else None,
            "growth_rate": row.get("growth_rate"),
            "related_asin_count": row.get("related_asin_count"),
            "valid_sample_count": len(effective),
            "raw_sample_count": len(annotated),
            "effective_sample_count": len(effective),
            "sample_cr4": row.get("sample_cr4"),
            "sample_cr3": row.get("sample_cr3"),
            "asin_cr4_revenue_share": round(asin_cr4_share * 100, 2) if asin_cr4_share is not None else None,
            "monthly_sales_score": monthly_sales_part,
            "bsr_stability_score": bsr_stability_part,
            "sales_trend_score": sales_trend_part,
            "keyword_demand_score": keyword_part,
            "avg_revenue_per_valid_asin_score": avg_revenue_score,
            "median_revenue_per_valid_asin_score": median_revenue_score_value,
            "top5_revenue_performance_score": top5_revenue_score_value,
            "price_value_score": price_value_score_value,
            "low_review_high_revenue_score": low_review_score,
            "new_listing_sales_score": new_listing_score,
            "asin_cr4_revenue_score": asin_cr4_score,
            "rating_health_score": rating_score,
            "median_rating": median_rating,
            "ad_competition_score": ad_competition_score,
            "demand_strength_score": demand_strength_score,
            "revenue_potential_score": revenue_potential_score,
            "category_entry_opportunity_score": category_entry_opportunity_score,
            "competition_entry_score": competition_entry_score,
            "opportunity_score": total_score,
            "amazon_opportunity_score": total_score,
            "amazon_opportunity_grade": grade,
            "score_note": "; ".join(pending_notes),
        })
    return sorted(rows, key=lambda item: item.get("opportunity_score") or 0, reverse=True)


def hill_weighted_score(level: float | None, points: float) -> float:
    return round(points * (level or 0) / 5, 1)


def hill_market_capacity_level(value_wan_usd: float | None) -> int | None:
    if value_wan_usd is None:
        return None
    if value_wan_usd > 40: return 5
    if value_wan_usd >= 30: return 4
    if value_wan_usd >= 20: return 3
    if value_wan_usd >= 10: return 2
    return 1


def hill_review_level(value: float | None) -> int | None:
    if value is None:
        return None
    if value < 50: return 5
    if value <= 200: return 4
    if value <= 500: return 3
    if value <= 800: return 2
    return 1


def hill_fba_level(value: float | None) -> int | None:
    if value is None:
        return None
    if value > 70: return 5
    if value >= 50: return 4
    if value >= 30: return 3
    if value >= 20: return 2
    return 1


def hill_balanced_share_level(value: float | None, bands: str) -> int | None:
    if value is None:
        return None
    if bands == "china_brand":
        if 30 <= value <= 40: return 5
        if 40 < value <= 60: return 4
        if 10 <= value < 30: return 3
        if 60 < value <= 90: return 2
        return 1
    if 40 <= value <= 50: return 5
    if 30 <= value < 40: return 4
    if 50 < value <= 60: return 3
    if 60 < value <= 80: return 2
    return 1


def hill_rating_level(value: float | None) -> int | None:
    if value is None:
        return None
    if 4 <= value < 4.3: return 5
    if 3.8 <= value < 4: return 4
    if 3 <= value < 3.8: return 3
    if 4.3 <= value < 4.7: return 2
    return 1


def hill_dimension_score(level: int | None, points: float) -> float:
    return 0 if level is None else hill_weighted_score(level, points)


def hill_category_ranking() -> list[dict[str, Any]]:
    categories = category_list()["items"]
    rows: list[dict[str, Any]] = []
    for row in categories:
        related_rows = query("select * from category_related_asin where category_id=?", (row.get("id"),))
        annotated = annotate_related_asin_quality(row, related_rows)
        effective = [item for item in annotated if is_effective_category_sample(item)]
        sample_rows = effective or annotated
        revenues = [category_sample_revenue(item) for item in sample_rows]
        sales_units = [category_sample_sales(item) for item in sample_rows]
        total_revenue = (
            number(row.get("display_monthly_revenue"))
            or number(row.get("monthly_revenue"))
            or sum(revenues)
            or None
        )
        market_capacity_wan = round(total_revenue / 10000, 2) if total_revenue is not None else None
        reviews = [
            number(item.get("reviews")) or number(item.get("review_count")) or number(item.get("ratings"))
            for item in sample_rows
        ]
        median_reviews = median([v for v in reviews if v is not None])
        fulfillment_values = [
            str(item.get("fulfillment") or "").upper()
            for item in sample_rows
            if str(item.get("fulfillment") or "").strip()
        ]
        fba_share = round(sum(1 for value in fulfillment_values if "FBA" in value) / len(fulfillment_values) * 100, 2) if fulfillment_values else None
        cr3_share = sample_revenue_cr3(annotated).get("sample_cr3")
        ratings = [
            number(item.get("rating")) or number(item.get("rating_avg")) or number(item.get("market_rating"))
            for item in sample_rows
        ]
        median_rating = median([v for v in ratings if v is not None])

        market_level = hill_market_capacity_level(market_capacity_wan)
        review_level = hill_review_level(median_reviews)
        fba_level = hill_fba_level(fba_share)
        china_brand_share = None
        china_brand_level = hill_balanced_share_level(china_brand_share, "china_brand")
        cr3_level = hill_balanced_share_level(cr3_share, "cr3")
        rating_level = hill_rating_level(median_rating)
        pending = []
        if market_level is None: pending.append("市场容量数据待补")
        if review_level is None: pending.append("评论数数据待补")
        if fba_level is None: pending.append("FBA占比数据待补")
        pending.append("中国品牌数占比字段待补")
        if cr3_level is None: pending.append("CR3销售额数据待补")
        if rating_level is None: pending.append("星级数据待补")

        scores = {
            "hill_market_capacity_score": hill_dimension_score(market_level, 30),
            "hill_review_count_score": hill_dimension_score(review_level, 20),
            "hill_fba_share_score": hill_dimension_score(fba_level, 15),
            "hill_china_brand_share_score": hill_dimension_score(china_brand_level, 15),
            "hill_cr3_score": hill_dimension_score(cr3_level, 10),
            "hill_rating_range_score": hill_dimension_score(rating_level, 10),
        }
        total_score = round(sum(scores.values()), 1)
        grade = "A" if total_score >= 80 else "B" if total_score >= 65 else "C" if total_score >= 50 else "D"
        rows.append({
            "rank_type": "category",
            "score_version": "Hill",
            "category_id": row.get("id"),
            "category_name": row.get("category_name"),
            "category_name_en": row.get("category_name_en"),
            "opportunity_score": total_score,
            "amazon_opportunity_score": total_score,
            "amazon_opportunity_grade": grade,
            "market_capacity_wan_usd": market_capacity_wan,
            "median_reviews": median_reviews,
            "fba_share": fba_share,
            "china_brand_share": china_brand_share,
            "cr3_share": cr3_share,
            "median_rating": median_rating,
            "market_capacity_level": market_level,
            "review_count_level": review_level,
            "fba_share_level": fba_level,
            "china_brand_share_level": china_brand_level,
            "cr3_level": cr3_level,
            "rating_range_level": rating_level,
            **scores,
            "valid_sample_count": len(effective),
            "raw_sample_count": len(annotated),
            "monthly_revenue": total_revenue,
            "monthly_sales": number(row.get("display_monthly_sales")) or number(row.get("monthly_sales")) or sum(sales_units),
            "score_note": "；".join(pending) if pending else "Hill字段已齐",
        })
    return sorted(rows, key=lambda item: item.get("opportunity_score") or 0, reverse=True)


@app.get("/api/score/ranking")
def score_ranking(version: str = "V1.0"):
    if version == "V0.1 Legacy":
        return {
            "version": version,
            "items": [
                {**row, "rank_type": "asin", "score_version": "V0.1 Legacy"}
                for row in calc_scores()[:100]
            ],
        }
    if version == "Hill":
        return {"version": "Hill", "items": hill_category_ranking()[:100]}
    return {"version": "V1.0", "items": amazon_opportunity_ranking_v1()[:100]}


@app.get("/api/score/standards")
def score_standards():
    standards = score_standard_rows()
    samples = query("select * from amazon_score_samples order by created_at desc limit 100")
    return {"standards": standards, "samples": samples}


@app.post("/api/score/samples")
def save_score_sample(payload: dict[str, Any] | None = None):
    payload = payload or {}
    score_version = payload.get("score_version") or "V1.0"
    sample_type = payload.get("sample_type") or "category"
    sample_ref = str(payload.get("sample_ref") or "").strip()
    sample_name = str(payload.get("sample_name") or "").strip()
    scores = {
        "demand_strength_score": number(payload.get("demand_strength_score")),
        "revenue_potential_score": number(payload.get("revenue_potential_score")),
        "category_entry_opportunity_score": number(payload.get("category_entry_opportunity_score")),
        "competition_entry_score": number(payload.get("competition_entry_score")),
    }
    total_score = sum(value or 0 for value in scores.values())
    total_score = max(0, min(100, total_score))
    evidence = payload.get("evidence") or {}
    created_at = now()
    with db() as conn:
        cur = conn.execute(
            """
            insert into amazon_score_samples(
                score_system,score_version,sample_type,sample_ref,sample_name,
                demand_strength_score,revenue_potential_score,category_entry_opportunity_score,
                competition_entry_score,total_score,scoring_notes,evidence_json,created_at
            ) values(?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                "Amazon Opportunity Score",
                score_version,
                sample_type,
                sample_ref,
                sample_name,
                scores["demand_strength_score"],
                scores["revenue_potential_score"],
                scores["category_entry_opportunity_score"],
                scores["competition_entry_score"],
                total_score,
                payload.get("scoring_notes") or "",
                json.dumps(evidence, ensure_ascii=False, sort_keys=True),
                created_at,
            ),
        )
    return {"ok": True, "id": cur.lastrowid, "total_score": total_score}


@app.post("/api/score/save")
def save_scores(payload: dict[str, Any] | None = None):
    payload = payload or {}
    version = payload.get("version") or "V0.1 Legacy"
    notes = payload.get("notes", "")
    weights = normalize_score_weights(payload.get("weights") or current_score_weights())
    weights_json = json.dumps(weights, ensure_ascii=False, sort_keys=True)
    rows = calc_scores(weights)
    score_date = now()
    with db() as conn:
        conn.execute(
            """
            insert into score_weight_profiles(profile_name,weights_json,updated_at)
            values('default',?,?)
            on conflict(profile_name) do update set
                weights_json=excluded.weights_json,
                updated_at=excluded.updated_at
            """,
            (weights_json, score_date),
        )
        for idx, r in enumerate(rows, 1):
            conn.execute(
                """
                insert into score_history(
                    asin,score_date,score_version,opportunity_score,demand_score,bsr_score,revenue_score,
                    review_barrier_score,profit_score,seller_competition_score,fitment_score,lane_score,
                    keyword_score,manual_score,rank_no,notes,weights_json
                ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    r.get("asin"),
                    score_date,
                    version,
                    r.get("opportunity_score"),
                    r.get("demand_score"),
                    r.get("bsr_score"),
                    r.get("revenue_score"),
                    r.get("review_barrier_score"),
                    r.get("profit_score"),
                    r.get("seller_competition_score"),
                    r.get("fitment_score"),
                    r.get("lane_score"),
                    r.get("keyword_score"),
                    r.get("manual_score"),
                    idx,
                    notes,
                    weights_json,
                ),
            )
    return {"ok": True, "version": version, "rows": len(rows), "weights": weights}


@app.get("/api/score/config")
def score_config():
    weights = current_score_weights()
    return {
        "weights": weights,
        "labels": SCORE_WEIGHT_LABELS,
        "items": calc_scores(weights)[:100],
    }


@app.post("/api/score/save-preview")
def score_preview(payload: dict[str, Any] | None = None):
    payload = payload or {}
    weights = normalize_score_weights(payload.get("weights") or current_score_weights())
    return {"weights": weights, "items": calc_scores(weights)[:100]}


@app.get("/api/dashboard")
def dashboard():
    score_rows = calc_scores()
    product_library = build_product_library(score_rows)
    product_library_asins = {
        str(row.get("asin") or "").upper().strip()
        for row in product_library
        if str(row.get("asin") or "").strip()
    }
    category_sample_asins = {
        str(row.get("asin") or "").upper().strip()
        for row in query("select distinct asin from category_related_asin where coalesce(asin,'')<>''")
        if str(row.get("asin") or "").strip()
    }
    for row in product_library:
        asin = str(row.get("asin") or "").upper().strip()
        row["is_category_sample"] = asin in category_sample_asins
    explicit_product_rows = [row for row in product_library if row.get("is_explicit_product_record")]
    visible_product_rows = [row for row in explicit_product_rows if row.get("is_product_library_visible")]
    explicit_product_asins = {
        str(row.get("asin") or "").upper().strip()
        for row in explicit_product_rows
        if str(row.get("asin") or "").strip()
    }
    visible_product_library_asins = {
        str(row.get("asin") or "").upper().strip()
        for row in visible_product_rows
        if str(row.get("asin") or "").strip()
    }
    counts = {
        "files": query("select count(*) as n from source_files")[0]["n"],
        "products": len(product_library_asins | category_sample_asins),
        "product_library_asins": len(explicit_product_asins),
        "visible_product_library_asins": len(visible_product_library_asins),
        "hidden_product_library_asins": len(product_library_asins - visible_product_library_asins),
        "incomplete_explicit_product_asins": len(explicit_product_asins - visible_product_library_asins),
        "sample_or_fitment_only_asins": len(product_library_asins - explicit_product_asins),
        "category_sample_asins": len(category_sample_asins),
        "asin_overlap": len(visible_product_library_asins & category_sample_asins),
        "manual": query("select count(distinct asin) as n from manual_entries where asin<>''")[0]["n"],
        "core_data": query("select count(*) as n from core_data_entries")[0]["n"],
        "text_entries": query("select count(distinct asin) as n from text_entries where asin<>''")[0]["n"],
        "ocr": query("select count(*) as n from ocr_summary")[0]["n"],
        "keywords": query("select count(*) as n from keyword_history")[0]["n"],
        "score_versions": query("select count(distinct score_version) as n from score_history")[0]["n"],
        "categories": query("select count(*) as n from category_market_library where coalesce(status,'') <> 'archived_duplicate'")[0]["n"],
        "candidate_asins": query("select count(*) as n from candidate_asin")[0]["n"],
        "vehicles": query("select count(*) as n from vehicles")[0]["n"],
        "fitments": query("select count(*) as n from asin_fitments")[0]["n"],
        "platforms": query("select count(*) as n from platforms")[0]["n"],
        "platform_fitments": query("select count(*) as n from asin_platform_fitments")[0]["n"],
    }
    return {
        "counts": counts,
        "score_weights": current_score_weights(),
        "ranking": score_rows[:100],
        "product_library": visible_product_rows,
        "files": query("select file_name,file_type,size_bytes,imported_at from source_files order by imported_at desc limit 200"),
        "ocr": query("select file_name,text_count,avg_confidence,asins,prices,bsr_values,imported_at from ocr_summary order by imported_at desc limit 100"),
        "manual": query("select * from manual_entries order by created_at desc limit 100"),
        "core_data": query("select * from core_data_entries order by created_at desc limit 200"),
        "text_entries": query("select * from text_entries order by created_at desc limit 100"),
        "vehicles": vehicle_options(),
        "vehicle_library": vehicle_library_from_fitments(product_library),
        "platforms": platform_options(),
        "platform_library": platform_library_from_fitments(product_library),
        "score_history": query("select * from score_history order by score_date desc, rank_no asc limit 100"),
        "score_standards": score_standard_rows(),
        "score_samples": query("select * from amazon_score_samples order by created_at desc limit 100"),
        "categories": category_list_items(product_library),
    }


if __name__ == "__main__":
    uvicorn.run("app:app", host=APP_HOST, port=APP_PORT, reload=False)

