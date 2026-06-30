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
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn


BASE_DIR = Path(__file__).parent
STATIC_DIR = BASE_DIR / "static"
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
CACHE_DIR = DATA_DIR / "cache_inbox"
UNMATCHED_DIR = UPLOAD_DIR / "_unmatched_asin"
OUTPUT_DIR = DATA_DIR / "outputs"
CATEGORY_REPORT_DIR = DATA_DIR / "category_reports"
DB_BACKUP_DIR = DATA_DIR / "database_backups"
DB_PATH = DATA_DIR / "product_selection.sqlite"
CANONICAL_DB_PATH = DATA_DIR / "database" / "automarketintel.sqlite"
AUTH_CONFIG_PATH = DATA_DIR / "auth_config.json"

for folder in [
    DATA_DIR,
    UPLOAD_DIR,
    CACHE_DIR,
    UNMATCHED_DIR,
    OUTPUT_DIR,
    CATEGORY_REPORT_DIR,
    DB_BACKUP_DIR,
    CANONICAL_DB_PATH.parent,
]:
    folder.mkdir(parents=True, exist_ok=True)

if DB_PATH.exists() and not CANONICAL_DB_PATH.exists():
    shutil.copy2(DB_PATH, CANONICAL_DB_PATH)

app = FastAPI(title="Product Selection Console")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

AUTH_USERNAME = "Nathan"
AUTH_SESSION_COOKIE = "automarket_session"
AUTH_SESSION_MAX_AGE = 12 * 60 * 60
AUTH_SESSIONS: set[str] = set()


def hash_auth_password(password: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{password}".encode("utf-8")).hexdigest()


def ensure_auth_config() -> dict[str, Any]:
    if AUTH_CONFIG_PATH.exists():
        try:
            current = json.loads(AUTH_CONFIG_PATH.read_text(encoding="utf-8"))
            if current.get("username") == AUTH_USERNAME and current.get("salt") and current.get("password_hash"):
                return current
        except (OSError, json.JSONDecodeError):
            pass
    password = os.environ.get("AUTOMARKET_PASSWORD") or secrets.token_urlsafe(10)
    salt = secrets.token_hex(16)
    config = {
        "username": AUTH_USERNAME,
        "salt": salt,
        "password_hash": hash_auth_password(password, salt),
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }
    AUTH_CONFIG_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    return config


AUTH_CONFIG = ensure_auth_config()


def verify_auth_password(password: str) -> bool:
    expected = str(AUTH_CONFIG.get("password_hash") or "")
    salt = str(AUTH_CONFIG.get("salt") or "")
    if not expected or not salt:
        return False
    actual = hash_auth_password(password, salt)
    return secrets.compare_digest(actual, expected)


def is_authenticated(request: Request) -> bool:
    token = request.cookies.get(AUTH_SESSION_COOKIE)
    return bool(token and token in AUTH_SESSIONS)


@app.middleware("http")
async def require_lan_auth(request: Request, call_next):
    path = request.url.path
    exempt = (
        path == "/"
        or path == "/favicon.ico"
        or path.startswith("/static/")
        or path.startswith("/api/auth/")
    )
    if exempt or is_authenticated(request):
        return await call_next(request)
    return JSONResponse({"detail": "请先输入访问密码"}, status_code=401)


@app.get("/api/auth/status")
def auth_status(request: Request):
    return {"authenticated": is_authenticated(request), "username": AUTH_USERNAME}


@app.post("/api/auth/login")
async def auth_login(request: Request):
    payload = await request.json()
    password = str(payload.get("password") or "")
    if not verify_auth_password(password):
        raise HTTPException(status_code=401, detail="密码不正确")
    token = secrets.token_urlsafe(32)
    AUTH_SESSIONS.add(token)
    response = JSONResponse({"ok": True, "username": AUTH_USERNAME})
    response.set_cookie(
        AUTH_SESSION_COOKIE,
        token,
        max_age=AUTH_SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
    )
    return response


@app.post("/api/auth/logout")
def auth_logout(request: Request):
    token = request.cookies.get(AUTH_SESSION_COOKIE)
    if token:
        AUTH_SESSIONS.discard(token)
    response = JSONResponse({"ok": True})
    response.delete_cookie(AUTH_SESSION_COOKIE)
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
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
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
                raw_text text,
                source_file text,
                created_at text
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
                relation_status text,
                imported_at text,
                unique(category_id, asin)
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
            create index if not exists idx_score_history_asin_date on score_history(asin, score_date);
            create index if not exists idx_source_files_imported_at on source_files(imported_at);
            create index if not exists idx_ocr_summary_imported_at on ocr_summary(imported_at);
            create index if not exists idx_review_issues_asin_created on review_issues(asin, created_at);
            create index if not exists idx_suppliers_asin_created on suppliers(asin, created_at);
            create index if not exists idx_category_market_updated on category_market_library(updated_at);
            create index if not exists idx_category_related_asin on category_related_asin(asin);
            create index if not exists idx_category_related_category on category_related_asin(category_id);
            create index if not exists idx_candidate_asin_updated on candidate_asin(updated_at);
            """
        )
        edit_cols = {row["name"] for row in conn.execute("pragma table_info(product_edits)").fetchall()}
        if "image_url" not in edit_cols:
            conn.execute("alter table product_edits add column image_url text")
        vehicle_cols = {row["name"] for row in conn.execute("pragma table_info(vehicles)").fetchall()}
        if "image_url" not in vehicle_cols:
            conn.execute("alter table vehicles add column image_url text")
        platform_cols = {row["name"] for row in conn.execute("pragma table_info(platforms)").fetchall()}
        if "platform_description" not in platform_cols:
            conn.execute("alter table platforms add column platform_description text")
        text_cols = {row["name"] for row in conn.execute("pragma table_info(text_entries)").fetchall()}
        text_extra_cols = {
            "fulfillment": "text",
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
            "category_name_en": "text",
            "category_keywords": "text",
        }
        for col, col_type in category_extra_cols.items():
            if col not in category_cols:
                conn.execute(f"alter table category_market_library add column {col} {col_type}")
        related_cols = {row["name"] for row in conn.execute("pragma table_info(category_related_asin)").fetchall()}
        if "image_url" not in related_cols:
            conn.execute("alter table category_related_asin add column image_url text")
        conn.execute(
            "delete from score_standard_versions where score_system='Amazon Opportunity Score' and version='Legacy Relative Score'"
        )
        conn.execute(
            "delete from score_standard_versions where score_system='Amazon Opportunity Score' and version='V0.1' and status='active_baseline'"
        )
        legacy_standard = AMAZON_OPPORTUNITY_LEGACY_STANDARD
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
    category_name = stem
    market_match = re.match(r"(?P<market>[A-Z]{2})-Market-(?P<rest>.+)", stem, re.I)
    if market_match:
        marketplace = market_match.group("market").upper()
        category_name = market_match.group("rest")
    period_match = re.search(r"Last[-_\s]*(?P<days>\d+)[-_\s]*days", category_name, re.I)
    if period_match:
        period = f"Last {period_match.group('days')} days"
        category_name = category_name[: period_match.start()]
    category_name = re.sub(r"[-_]*\d{5,}$", "", category_name)
    category_name = category_name.replace("（当前的）", "").replace("(当前的)", "")
    category_name = re.sub(r"[-_\s]+$", "", category_name).strip(" -_")
    return {
        "category_name": category_name or path.stem,
        "marketplace": marketplace or "US",
        "analysis_period": period or "Last 30 days",
        "source_platform": "卖家精灵",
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


def read_report_sheet(path: Path, sheet_name: str) -> pd.DataFrame:
    try:
        return clean_cols(pd.read_excel(path, sheet_name=sheet_name))
    except Exception:
        return pd.DataFrame()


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
    title_text = " ".join(str(x or "") for x in listing_df.get("Product Title", pd.Series(dtype=object)).dropna().head(30).tolist()) if not listing_df.empty else ""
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
    unique = []
    seen = set()
    for term in terms:
        clean = re.sub(r"\s+", " ", term).strip().lower()
        if len(clean) >= 5 and clean not in seen:
            unique.append(clean)
            seen.add(clean)
    return " | ".join(unique)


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
        manually_excluded = any(word in relation_status for word in ["忽略", "错类", "剔除", "remove", "ignore"])
        quality_score = number(item.get("sample_quality_score")) or 0
        core_ok = bool(str(item.get("asin") or "").strip())
        if core_ok and not manually_excluded and quality_score < 70:
            valid.append(item)
        else:
            rest.append(item)

    valid = sorted(valid, key=lambda r: (number(r.get("ranking")) or 999999, -(number(r.get("monthly_sales")) or 0)))
    top5_asins = {str(row.get("asin") or "").upper() for row in valid[:5]}
    ordered = []
    for row in valid[:5]:
        item = dict(row)
        item["sample_bucket"] = "Top5候选"
        item["sample_bucket_order"] = 0
        ordered.append(item)
    for row in [*valid[5:], *rest]:
        item = dict(row)
        item["sample_bucket"] = "沉底参考"
        item["sample_bucket_order"] = 1
        item["top5_candidate_duplicate"] = str(item.get("asin") or "").upper() in top5_asins
        ordered.append(item)
    return ordered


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


def entry_difficulty_score(category: dict[str, Any], brands: list[dict[str, Any]], sellers: list[dict[str, Any]], related_asins: list[dict[str, Any]]) -> dict[str, Any]:
    brand_top3 = top_share(brands, "sales_proportion") or 0
    seller_top3 = top_share(sellers, "sales_proportion") or 0
    listing_top5 = sum((number(row.get("sales_proportion")) or 0) for row in related_asins[:5])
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
    return {"overall": overall, "level": level, **dimensions}


def build_decision_layer(
    category: dict[str, Any],
    trend: list[dict[str, Any]],
    related_asins: list[dict[str, Any]],
    product_matches: list[dict[str, Any]],
    brands: list[dict[str, Any]],
    sellers: list[dict[str, Any]],
    price_bands: list[dict[str, Any]],
) -> dict[str, Any]:
    monthly_sales = number(category.get("monthly_sales")) or 0
    monthly_revenue = number(category.get("monthly_revenue")) or 0
    growth_rate = number(category.get("growth_rate"))
    concentration = number(category.get("market_concentration")) or 0
    main_price_band = main_price_band_from_rows(price_bands)
    high_price_share = high_price_revenue_share_from_rows(price_bands)
    opportunity = number(category.get("opportunity_score")) or 0
    difficulty = entry_difficulty_score(category, brands, sellers, related_asins)

    market_size = decision_band(monthly_revenue, [(800000, "大"), (250000, "中")], "小")
    growth_label = "未知"
    if growth_rate is not None:
        growth_label = "增长" if growth_rate >= 12 else "稳定" if growth_rate >= -5 else "下滑"
    competition_label = "高" if concentration >= 70 else "中" if concentration >= 45 else "低"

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
        f"竞争程度：{competition_label}（头部集中度约 {concentration:.1f}%）",
        f"主流价格带：{main_price_band or '未知'}",
    ]

    why_win: list[str] = []
    risks: list[str] = []
    if growth_rate is not None and growth_rate >= 10:
        why_win.append("需求趋势向上，适合继续寻找结构、套装或车型适配差异化。")
    if concentration < 55:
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
            "summary": "；".join(conclusion_parts),
        },
        "next_action": next_action,
        "entry_difficulty": difficulty,
        "why_we_can_win": why_win,
        "key_risks": risks,
        "decision_note": f"{next_action}：机会分 {opportunity:.1f}，进入难度 {difficulty['overall']}/5（{difficulty['level']}）。",
    }


def normalize_related_asin_proportions(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sales_total = sum(number(row.get("monthly_sales")) or 0 for row in rows)
    revenue_total = sum(number(row.get("monthly_revenue")) or 0 for row in rows)
    normalized = []
    for row in rows:
        item = dict(row)
        if sales_total:
            item["sales_proportion"] = (number(item.get("monthly_sales")) or 0) / sales_total
        if revenue_total:
            item["revenue_proportion"] = (number(item.get("monthly_revenue")) or 0) / revenue_total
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
    revenue = number(row.get("monthly_revenue")) or 0
    return bool(str(row.get("asin") or "").strip()) and not manually_excluded and quality_score < 70 and revenue > 0


def sample_revenue_cr3(rows: list[dict[str, Any]]) -> dict[str, Any]:
    effective = [dict(row) for row in rows if is_effective_category_sample(row)]
    effective = sorted(effective, key=lambda row: number(row.get("monthly_revenue")) or 0, reverse=True)
    total_revenue = sum(number(row.get("monthly_revenue")) or 0 for row in effective)
    top3 = effective[:3]
    top3_revenue = sum(number(row.get("monthly_revenue")) or 0 for row in top3)
    cr3 = (top3_revenue / total_revenue) if total_revenue else None
    return {
        "sample_cr3": round(cr3 * 100, 2) if cr3 is not None else None,
        "sample_cr3_ratio": cr3,
        "effective_sample_count": len(effective),
        "effective_sample_revenue": total_revenue,
        "sample_cr3_top3_revenue": top3_revenue,
        "sample_cr3_top3_asins": [
            {
                "asin": row.get("asin"),
                "monthly_revenue": number(row.get("monthly_revenue")) or 0,
                "revenue_share": ((number(row.get("monthly_revenue")) or 0) / total_revenue) if total_revenue else None,
            }
            for row in top3
        ],
        "sample_cr3_note": "有效样本月销售额 Top3 ASIN 合计 / 有效样本总月销售额",
    }


def main_price_band_from_related(rows: list[dict[str, Any]]) -> str:
    buckets = [
        (0, 25, "0-25"),
        (25, 50, "25-50"),
        (50, 75, "50-75"),
        (75, 100, "75-100"),
        (100, 150, "100-150"),
        (150, float("inf"), "150+"),
    ]
    totals = {label: 0.0 for _, _, label in buckets}
    for row in rows:
        price = number(row.get("price"))
        sales = number(row.get("monthly_sales")) or 0
        if price is None:
            continue
        for low, high, label in buckets:
            if low <= price < high:
                totals[label] += sales
                break
    best = max(totals.items(), key=lambda item: item[1], default=("", 0))
    return best[0] if best[1] else ""


def recalc_category_market_metrics(category_id: int) -> dict[str, Any]:
    rows = query("select * from category_related_asin where category_id=?", (category_id,))
    category_rows = query("select * from category_market_library where id=?", (category_id,))
    if not category_rows:
        raise HTTPException(status_code=404, detail="Category not found")
    category = category_rows[0]
    monthly_sales = sum(number(row.get("monthly_sales")) or 0 for row in rows)
    monthly_revenue = sum(number(row.get("monthly_revenue")) or 0 for row in rows)
    product_count = len(rows)
    avg_price = (monthly_revenue / monthly_sales) if monthly_sales else None
    brand_count = len({str(row.get("brand") or "").strip().lower() for row in rows if str(row.get("brand") or "").strip()})
    seller_count = len({str(row.get("seller") or "").strip().lower() for row in rows if str(row.get("seller") or "").strip()})
    brand_top3 = top_group_share(rows, "brand")
    seller_top3 = top_group_share(rows, "seller")
    market_concentration = round(max(brand_top3 or 0, seller_top3 or 0) * 100, 2) if rows else None
    high_price_revenue_share = (sum((number(row.get("monthly_revenue")) or 0) for row in rows if (number(row.get("price")) or 0) >= 80) / monthly_revenue) if monthly_revenue else None
    main_price_band = main_price_band_from_related(rows)
    growth_rate = number(category.get("growth_rate"))
    opportunity_score = score_category_market(monthly_sales, monthly_revenue, growth_rate, brand_top3, seller_top3, high_price_revenue_share)
    opportunity_notes = category_opportunity_note(growth_rate, brand_top3, seller_top3, main_price_band, high_price_revenue_share)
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
                now(),
                category_id,
            ),
        )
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
    }


def product_category_matches(category: dict[str, Any], related_asins: list[dict[str, Any]]) -> list[dict[str, Any]]:
    related_set = {str(row.get("asin") or "").upper() for row in related_asins}
    keywords = [x.strip().lower() for x in str(category.get("category_keywords") or "").split("|") if x.strip()]
    keywords = [kw for kw in keywords if len(kw) >= 5]
    matches = []
    for product in build_product_library():
        asin = str(product.get("asin") or "").upper()
        if not asin:
            continue
        haystack = " ".join(
            str(product.get(key) or "")
            for key in ["asin", "amazon_title", "custom_name", "brand", "category_path", "manual_notes"]
        ).lower()
        exact = asin in related_set
        keyword = next((kw for kw in keywords if kw in haystack), "")
        if exact or keyword:
            row = dict(product)
            row["category_match_type"] = "报告ASIN" if exact else "产品库关键词"
            row["category_match_keyword"] = "" if exact else keyword
            matches.append(row)
    return sorted(matches, key=lambda r: (0 if r.get("category_match_type") == "报告ASIN" else 1, str(r.get("asin") or "")))


def category_matches_for_product(product: dict[str, Any], categories: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    asin = str(product.get("asin") or "").upper().strip()
    if not asin:
        return []
    if categories is None:
        categories = query("select * from category_market_library order by updated_at desc")
    related_rows = query(
        """
        select r.*, c.category_name, c.category_name_en, c.opportunity_score as category_opportunity_score, c.status as category_status
        from category_related_asin r
        join category_market_library c on c.id=r.category_id
        where upper(r.asin)=?
        """,
        (asin,),
    )
    related_by_category = {row["category_id"]: row for row in related_rows}
    haystack = " ".join(
        str(product.get(key) or "")
        for key in ["asin", "amazon_title", "title", "custom_name", "brand", "category_path", "manual_notes"]
    ).lower()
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
        keywords = [x.strip().lower() for x in str(category.get("category_keywords") or "").split("|") if x.strip()]
        keyword = next((kw for kw in keywords if len(kw) >= 5 and kw in haystack), "")
        if keyword:
            matches.append(
                {
                    "category_id": category_id,
                    "category_name": category.get("category_name"),
                    "category_name_en": category.get("category_name_en"),
                    "category_status": category.get("status"),
                    "category_opportunity_score": category.get("opportunity_score"),
                    "match_type": "产品库关键词",
                    "match_keyword": keyword,
                    "ranking": "",
                    "sales_proportion": "",
                    "revenue_proportion": "",
                    "category_monthly_sales": category.get("monthly_sales"),
                    "category_monthly_revenue": category.get("monthly_revenue"),
                    "asin_monthly_sales": product.get("monthly_sales"),
                    "asin_monthly_revenue": product.get("monthly_revenue"),
                }
            )
            seen.add(category_id)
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
                category_name=excluded.category_name,
                category_name_en=excluded.category_name_en,
                category_keywords=excluded.category_keywords,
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
        title_match = re.search(
            rf"{asin}\s*[;?,?:\-\s]*\s*(.+?)(?:\n\s*(?:Brand|Material|About this item)\b|[;?]\s*(?:Brand|Material)\b|$)",
            text,
            re.I | re.S,
        )
        if title_match:
            title = title_match.group(1).strip()
    if not title:
        bad_title_words = [
            "weight", "dimension", "size", "price", "sales", "revenue", "rating", "review",
            "pounds", "inches", "商品重量", "商品尺寸", "包装重量", "包装尺寸", "销售额", "销量", "评分", "价格",
        ]
        for line in text.splitlines():
            candidate = ASIN_RE.sub("", line).strip(" ;?,-")
            lower_candidate = candidate.lower()
            if any(word.lower() in lower_candidate for word in bad_title_words):
                continue
            if len(candidate) > 12 and re.search(r"[A-Za-z]{3,}", candidate) and not candidate.startswith("#"):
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
    model_match = re.search(r"for\s+(.+?)(?:[;?]|\n\s*(?:Brand|Material|About this item)\b|$)", text, re.I | re.S)
    fitment_models = re.sub(r"\s+", " ", model_match.group(1)).strip(" ;?,-") if model_match else ""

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
        large_bsr = max(bsr_numbers) if bsr_numbers else None
        small_bsr = min(bsr_numbers) if bsr_numbers else None
    monthly_sales = first_metric_number(text, "Sales Graph")
    sales_numbers = [number(x) for x in re.findall(r"30.{0,25}?([0-9]{1,3}(?:,[0-9]{3})*|[0-9]{1,6})\+?", text, re.I)]
    sales_numbers = [v for v in sales_numbers if v is not None and v not in bsr_numbers]
    if monthly_sales is None:
        monthly_sales = max(sales_numbers) if sales_numbers else None
    monthly_revenue = first_metric_number(text, "Revenue")
    price = first_metric_number(text, "Price")
    revenue_values = [number(x) for x in re.findall(r"\$\s*([0-9]{1,4}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)", text)]
    revenue_values = [v for v in revenue_values if v is not None]
    if monthly_revenue is None:
        monthly_revenue = max(revenue_values) if revenue_values else None
    if price is None:
        price = next((v for v in revenue_values if 2 <= v <= 1000 and v not in [monthly_revenue, fba_fees]), None)
    rating_avg = first_metric_number(text, "Rating")
    if rating_avg is None:
        rating_avg = first_number(r"Rating\s*:\s*\n?\s*([0-5](?:\.[0-9])?)", text)
    rating_count = first_number(r"Rating\s*:\s*\n?\s*[0-5](?:\.[0-9])?\s*\(([0-9,]+)\)", text)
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


def save_text_entry(raw_text: str, asin_hint: str = "") -> dict[str, Any]:
    parsed = parse_product_text(raw_text, asin_hint)
    asin = parsed["asin"]
    if not asin:
        raise HTTPException(status_code=400, detail="ASIN is required in the input box, pasted text, or uploaded data")

    folder = UPLOAD_DIR / asin
    folder.mkdir(parents=True, exist_ok=True)
    source_ref = upload_rel_path(folder / "pasted_text")
    created_at = now()

    with db() as conn:
        conn.execute("delete from text_entries where upper(asin)=?", (asin,))
        text_fields = [
            "asin", "title", "brand", "material", "item_weight", "connector_type", "fitment_years", "fitment_models",
            "replace_part_numbers", "about_items", "fulfillment", "seller_count", "fba_fees", "gross_margin",
            "variation_count", "variation_sold_30d", "delivery_days", "prime_delivery_days", "size", "color",
            "product_weight", "product_dimensions", "package_weight", "package_dimensions", "launch_date", "days_live",
            "total_keywords", "organic_keywords", "ppc_keywords", "keyword_distribution", "price", "monthly_sales",
            "monthly_revenue", "small_bsr", "large_bsr", "rating_avg", "rating_count", "gross_profit_per_unit",
            "estimated_fba_profit_per_unit", "estimated_monthly_profit", "package_weight_kg", "purchase_cost_est",
            "packaging_cost_est", "first_leg_cost_est", "duty_cost_est", "referral_fee_est", "ad_cost_est",
            "true_profit_per_unit_est", "true_margin_est", "true_monthly_profit_est", "profit_model_note",
            "raw_text", "source_file", "created_at",
        ]
        text_values = {**parsed, "asin": asin, "source_file": source_ref, "created_at": created_at}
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
               v.image_url as vehicle_image_url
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


def vehicle_library_from_fitments() -> list[dict[str, Any]]:
    library = {str(row.get("asin") or "").upper(): row for row in build_product_library()}
    grouped: dict[int, dict[str, Any]] = {}
    for fitment in asin_fitment_rows():
        vehicle_id = fitment.get("vehicle_id") or 0
        key = int(vehicle_id or 0)
        if not key:
            key = -int(fitment["id"])
        item = grouped.setdefault(
            key,
            {
                "vehicle_id": vehicle_id,
                "brand": fitment.get("vehicle_brand"),
                "model": fitment.get("vehicle_model"),
                "generation": fitment.get("vehicle_generation"),
                "chassis_code": fitment.get("vehicle_chassis_code"),
                "year_start": fitment.get("vehicle_year_start"),
                "year_end": fitment.get("vehicle_year_end"),
                "engine_code": fitment.get("vehicle_engine_code"),
                "image_url": fitment.get("vehicle_image_url"),
                "vehicle_label": fitment.get("vehicle_label"),
                "asin_count": 0,
                "monthly_sales": 0,
                "monthly_revenue": 0,
                "related_asins": [],
                "categories": set(),
            },
        )
        asin = str(fitment.get("asin") or "").upper()
        product = library.get(asin, {})
        if asin and asin not in item["related_asins"]:
            item["related_asins"].append(asin)
            item["asin_count"] += 1
            item["monthly_sales"] += float(product.get("monthly_sales") or 0)
            item["monthly_revenue"] += float(product.get("monthly_revenue") or 0)
        if product.get("category_path"):
            item["categories"].add(product.get("category_path"))
    out = []
    for item in grouped.values():
        item["related_asins"] = " | ".join(item["related_asins"])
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


def platform_library_from_fitments() -> list[dict[str, Any]]:
    library = {str(row.get("asin") or "").upper(): row for row in build_product_library()}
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
    "amazon_url", "image_url", "notes",
]


def upsert_product_edit(asin: str, values: dict[str, Any]) -> dict[str, Any]:
    asin = asin.upper().strip()
    if not asin:
        raise HTTPException(status_code=400, detail="ASIN is required")
    existing_rows = query("select * from product_edits where upper(asin)=?", (asin,))
    existing = existing_rows[0] if existing_rows else {}
    payload = {field: (values[field] if field in values else existing.get(field)) for field in EDIT_FIELDS}
    for field in ["price", "monthly_sales", "monthly_revenue", "small_bsr", "large_bsr", "rating_avg", "review_count"]:
        payload[field] = number(payload.get(field))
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
    return {k: v for k, v in {"amazon_title": title, "brand": brand, "rating_avg": rating_avg, "image_url": image_url, "category_path": category_path}.items() if v not in [None, ""]}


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


def update_category_related_asin_images(category_id: int, limit: int = 30) -> dict[str, Any]:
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
    with db() as conn:
        for row in rows:
            asin = str(row.get("asin") or "").upper().strip()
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
                items.append({"asin": asin, "updated": False, "warning": str(exc.detail)})
            except Exception as exc:
                items.append({"asin": asin, "updated": False, "warning": str(exc)})
    return {"checked": len(rows), "updated": updated, "items": items}


def build_product_library() -> list[dict[str, Any]]:
    scores = {str(r.get("asin") or "").upper(): r for r in calc_scores()}
    manual_latest = latest_by_asin(query("select * from manual_entries order by created_at asc"), "created_at")
    text_latest = latest_by_asin(query("select * from text_entries order by created_at asc"), "created_at")
    core_latest = latest_by_asin(query("select * from core_data_entries order by created_at asc"), "created_at")
    edits = {str(r.get("asin") or "").upper(): r for r in query("select * from product_edits")}
    candidates = {str(r.get("asin") or "").upper(): r for r in query("select * from candidate_asin")}
    categories = query("select * from category_market_library order by updated_at desc")
    asins = sorted(set(scores) | set(manual_latest) | set(text_latest) | set(core_latest) | set(edits) | set(candidates))
    rows: list[dict[str, Any]] = []
    for asin in asins:
        score = scores.get(asin, {})
        manual = manual_latest.get(asin, {})
        text = text_latest.get(asin, {})
        core = core_latest.get(asin, {})
        edit = edits.get(asin, {})
        candidate = candidates.get(asin, {})
        row = {
            "asin": asin,
            "custom_name": manual.get("product_name") or "",
            "amazon_title": text.get("title") or score.get("title") or core.get("query") or candidate.get("product_title") or "",
            "brand": text.get("brand") or score.get("brand") or core.get("brand") or candidate.get("brand") or "",
            "modification_lane": manual.get("modification_lane") or score.get("modification_lane") or "",
            "vehicle_fitment": manual.get("vehicle_fitment") or score.get("vehicle_fitment") or " | ".join(
                x for x in [text.get("fitment_years"), text.get("fitment_models")] if x
            ),
            "fitment_years": text.get("fitment_years") or "",
            "fitment_models": text.get("fitment_models") or "",
            "replace_part_numbers": text.get("replace_part_numbers") or "",
            "material": text.get("material") or "",
            "connector_type": text.get("connector_type") or "",
            "opportunity_score": score.get("opportunity_score"),
            "monthly_sales": score.get("monthly_sales") or text.get("monthly_sales") or core.get("monthly_sales") or candidate.get("monthly_sales"),
            "monthly_revenue": score.get("monthly_revenue") or text.get("monthly_revenue") or core.get("monthly_revenue") or candidate.get("monthly_revenue"),
            "small_bsr": score.get("small_bsr") or text.get("small_bsr"),
            "large_bsr": score.get("large_bsr") or text.get("large_bsr"),
            "price": score.get("price") or text.get("price") or core.get("price") or candidate.get("price"),
            "review_count": score.get("review_count") or core.get("review_count"),
            "rating_avg": score.get("rating_avg") or core.get("rating_avg"),
            "fulfillment": text.get("fulfillment") or "",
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
            "updated_at": max(str(manual.get("created_at") or ""), str(text.get("created_at") or ""), str(core.get("created_at") or ""), str(edit.get("updated_at") or ""), str(candidate.get("updated_at") or "")),
        }
        for key, value in edit.items():
            if key in row and value not in [None, ""]:
                row[key] = value
        category_matches = category_matches_for_product(row, categories)
        row["category_matches"] = category_matches
        row["category_summary"] = " | ".join(
            f"{match.get('category_name')}({match.get('match_type')})"
            for match in category_matches[:3]
            if match.get("category_name")
        )
        rows.append(row)
    return rows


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

    rows = list(by_asin.values())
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
        "db_path": str(DB_PATH),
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
    raw_text = entry.get("raw_text", "")
    asin_hint = entry.get("asin", "")
    parsed = save_text_entry(raw_text, asin_hint)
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


@app.get("/api/categories")
def category_list():
    categories = query(
        """
        select c.*,
               (select count(*) from category_related_asin r where r.category_id=c.id) as related_asin_count
        from category_market_library c
        order by updated_at desc, id desc
        """
    )
    related_by_category = {
        row["id"]: query("select * from category_related_asin where category_id=?", (row["id"],))
        for row in categories
    }
    for row in categories:
        related_rows = annotate_related_asin_quality(row, related_by_category.get(row["id"], []))
        row.update(sample_revenue_cr3(related_rows))
        row["product_library_match_count"] = len(product_category_matches(row, related_rows))
        row["top5_fill_count"] = min(5, row["product_library_match_count"])
        row["top5_missing_count"] = max(0, 5 - row["product_library_match_count"])
        row["top5_notice"] = "Top5已补齐" if row["top5_missing_count"] == 0 else f"还差 {row['top5_missing_count']} 个ASIN"
        row["suspect_sample_count"] = sum(1 for item in related_rows if item.get("sample_quality_status") == "疑似错类")
        row["review_sample_count"] = sum(1 for item in related_rows if item.get("sample_quality_status") == "需人工复核")
    return {
        "items": categories
    }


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
    if not is_category_market_report(target):
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="This Excel does not look like a SellerSprite category market report")
    result = import_category_market_excel(target)
    register_source_file(target)
    return {"ok": True, "file": category_report_rel_path(target), "result": result}


@app.get("/api/categories/{category_id}")
def category_detail(category_id: int):
    rows = query("select * from category_market_library where id=?", (category_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="Category not found")
    related_asins = query(
        """
        select r.*
        from category_related_asin r
        where r.category_id=?
        order by coalesce(r.ranking, 999999), coalesce(r.monthly_sales, 0) desc
        """,
        (category_id,),
    )
    related_asins = normalize_related_asin_proportions(related_asins)
    related_asins = annotate_related_asin_quality(rows[0], related_asins)
    cr3_metrics = sample_revenue_cr3(related_asins)
    related_asins = top5_sample_rows(related_asins)
    trend = query("select * from category_trend where category_id=? order by period", (category_id,))
    product_matches = product_category_matches(rows[0], related_asins)
    brands = query("select * from category_brand_concentration where category_id=? order by coalesce(ranking, 999999)", (category_id,))
    sellers = query("select * from category_seller_concentration where category_id=? order by coalesce(ranking, 999999)", (category_id,))
    price_bands = query("select * from category_price_band where category_id=? order by id", (category_id,))
    return {
        "category": {**rows[0], **cr3_metrics},
        "sample_cr3_metrics": cr3_metrics,
        "decision_layer": build_decision_layer(rows[0], trend, related_asins, product_matches, brands, sellers, price_bands),
        "trend": trend,
        "related_asins": related_asins,
        "product_matches": product_matches,
        "brands": brands,
        "sellers": sellers,
        "price_bands": price_bands,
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


@app.post("/api/categories/{category_id}/related-images")
def refresh_category_related_images(category_id: int, payload: dict[str, Any] | None = None):
    rows = query("select id from category_market_library where id=?", (category_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="Category not found")
    payload = payload or {}
    limit = int(number(payload.get("limit")) or 30)
    limit = max(1, min(limit, 80))
    return {"ok": True, **update_category_related_asin_images(category_id, limit=limit)}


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
    library = next((row for row in build_product_library() if str(row.get("asin") or "").upper() == asin), {"asin": asin})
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
    return {
        "asin": asin,
        "library": library,
        "categories": category_matches,
        "edit": (query("select * from product_edits where upper(asin)=?", (asin,)) or [{}])[0],
        "snapshots": query("select * from product_snapshots where upper(asin)=? order by imported_at desc limit 50", (asin,)),
        "manual": query("select * from manual_entries where upper(asin)=? order by created_at desc limit 50", (asin,)),
        "text_entries": text_rows,
        "fitments": asin_fitment_rows(asin),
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
            values.update(fetched)
        except HTTPException as exc:
            warning = str(exc.detail)
        except Exception as exc:
            warning = f"Amazon public page fetch failed: {exc}"
    else:
        warning = "Only Amazon US URLs are fetched automatically. Canonical ASIN URL saved without page parsing."
    saved = upsert_product_edit(asin, values)
    return {"ok": True, "asin": asin, "saved": saved, "fetched": fetched, "warning": warning}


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
        order by case when version='V1.0' then 0 when version='V0.1 Legacy' then 1 else 2 end,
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
        revenues = [number(item.get("monthly_revenue")) or 0 for item in sample_rows]
        sales_units = [number(item.get("monthly_sales")) or 0 for item in sample_rows]
        prices = [number(item.get("price")) for item in sample_rows if number(item.get("price")) is not None]
        avg_monthly_sales = avg(sales_units)
        avg_revenue = avg(revenues)
        median_revenue = median(revenues)
        median_price = median(prices)

        monthly_sales_part = monthly_sales_bucket_score(avg_monthly_sales)
        bsr_stability_part = 0
        sales_trend_part = sales_trend_bucket_score(row.get("growth_rate"), row.get("monthly_sales"))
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
            "monthly_sales": row.get("monthly_sales"),
            "monthly_revenue": row.get("monthly_revenue"),
            "avg_monthly_sales_per_valid_asin": round(avg_monthly_sales, 1) if avg_monthly_sales is not None else None,
            "avg_revenue_per_valid_asin": round(avg_revenue, 1) if avg_revenue is not None else None,
            "median_revenue_per_valid_asin": round(median_revenue, 1) if median_revenue is not None else None,
            "median_price": round(median_price, 1) if median_price is not None else None,
            "growth_rate": row.get("growth_rate"),
            "related_asin_count": row.get("related_asin_count"),
            "valid_sample_count": len(effective),
            "raw_sample_count": len(annotated),
            "effective_sample_count": len(effective),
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
    product_library = build_product_library()
    counts = {
        "files": query("select count(*) as n from source_files")[0]["n"],
        "products": len(product_library),
        "manual": query("select count(distinct asin) as n from manual_entries where asin<>''")[0]["n"],
        "core_data": query("select count(*) as n from core_data_entries")[0]["n"],
        "text_entries": query("select count(distinct asin) as n from text_entries where asin<>''")[0]["n"],
        "ocr": query("select count(*) as n from ocr_summary")[0]["n"],
        "keywords": query("select count(*) as n from keyword_history")[0]["n"],
        "score_versions": query("select count(distinct score_version) as n from score_history")[0]["n"],
        "categories": query("select count(*) as n from category_market_library")[0]["n"],
        "candidate_asins": query("select count(*) as n from candidate_asin")[0]["n"],
        "vehicles": query("select count(*) as n from vehicles")[0]["n"],
        "fitments": query("select count(*) as n from asin_fitments")[0]["n"],
        "platforms": query("select count(*) as n from platforms")[0]["n"],
        "platform_fitments": query("select count(*) as n from asin_platform_fitments")[0]["n"],
    }
    return {
        "counts": counts,
        "score_weights": current_score_weights(),
        "ranking": ranking_view("opportunity")[:100],
        "product_library": product_library,
        "files": query("select file_name,file_type,size_bytes,imported_at from source_files order by imported_at desc limit 200"),
        "ocr": query("select file_name,text_count,avg_confidence,asins,prices,bsr_values,imported_at from ocr_summary order by imported_at desc limit 100"),
        "manual": query("select * from manual_entries order by created_at desc limit 100"),
        "core_data": query("select * from core_data_entries order by created_at desc limit 200"),
        "text_entries": query("select * from text_entries order by created_at desc limit 100"),
        "vehicles": vehicle_options(),
        "vehicle_library": vehicle_library_from_fitments(),
        "platforms": platform_options(),
        "platform_library": platform_library_from_fitments(),
        "score_history": query("select * from score_history order by score_date desc, rank_no asc limit 100"),
        "score_standards": score_standard_rows(),
        "score_samples": query("select * from amazon_score_samples order by created_at desc limit 100"),
        "categories": category_list()["items"],
    }


if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=False)
