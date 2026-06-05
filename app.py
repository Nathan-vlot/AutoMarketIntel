from __future__ import annotations

import json
import math
import re
import shutil
import sqlite3
import html
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from rapidocr_onnxruntime import RapidOCR
import uvicorn


BASE_DIR = Path(__file__).parent
STATIC_DIR = BASE_DIR / "static"
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
CACHE_DIR = DATA_DIR / "cache_inbox"
UNMATCHED_DIR = UPLOAD_DIR / "_unmatched_asin"
OUTPUT_DIR = DATA_DIR / "outputs"
BACKUP_DIR = DATA_DIR / "backups"
DB_PATH = DATA_DIR / "product_selection.sqlite"
REPORT_PATH = OUTPUT_DIR / "product_selection_master.xlsx"

for folder in [DATA_DIR, UPLOAD_DIR, CACHE_DIR, UNMATCHED_DIR, OUTPUT_DIR, BACKUP_DIR]:
    folder.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Product Selection Console")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

ASIN_RE = re.compile(r"(?<![A-Z0-9])B0[A-Z0-9]{8}(?![A-Z0-9])", re.I)
PRICE_RE = re.compile(r"\$?\s?([0-9]{1,4}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)")
BSR_RE = re.compile(r"#\s?([0-9]{1,7}(?:,[0-9]{3})?)")
NOTE_SHEETS = {"note", "notes"}
EXCEL_EXTS = {".xlsx", ".xls", ".csv"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

_ocr_engine: RapidOCR | None = None


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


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
                manual_score real,
                rank_no integer,
                notes text
            );
            """
        )
        edit_cols = {row["name"] for row in conn.execute("pragma table_info(product_edits)").fetchall()}
        if "image_url" not in edit_cols:
            conn.execute("alter table product_edits add column image_url text")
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


def ocr_engine() -> RapidOCR:
    global _ocr_engine
    if _ocr_engine is None:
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


def latest_by_asin(rows: list[dict[str, Any]], date_key: str = "created_at") -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        asin = str(row.get("asin") or "").upper().strip()
        if not asin:
            continue
        if asin not in result or str(row.get(date_key) or "") >= str(result[asin].get(date_key) or ""):
            result[asin] = row
    return result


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


def text_between(pattern: str, source: str) -> str:
    match = re.search(pattern, source, re.I | re.S)
    if not match:
        return ""
    value = re.sub(r"<[^>]+>", " ", match.group(1))
    return html.unescape(re.sub(r"\s+", " ", value)).strip()


def fetch_amazon_public_fields(url: str) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125 Safari/537.36",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        page = resp.read().decode("utf-8", errors="ignore")
    if "captcha" in page.lower() or "robot check" in page.lower():
        raise HTTPException(status_code=409, detail="Amazon returned captcha/robot check. URL has been saved, please use screenshot or pasted text for fields.")
    title = text_between(r'id=["\']productTitle["\'][^>]*>(.*?)</span>', page)
    brand = text_between(r'id=["\']bylineInfo["\'][^>]*>(.*?)</a>', page)
    brand = re.sub(r"^(Visit the|Brand:)\s+", "", brand, flags=re.I).replace(" Store", "").strip()
    rating_avg = first_number(r'([0-5]\.[0-9])\s+out of 5 stars', page)
    image_url = ""
    og_match = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]*>', page, re.I | re.S)
    if og_match:
        image_url = text_between(r'content=["\']([^"\']+)["\']', og_match.group(0))
    if not image_url:
        landing_match = re.search(r'<img[^>]+id=["\']landingImage["\'][^>]*>|<img[^>]+data-a-image-name=["\']landingImage["\'][^>]*>', page, re.I | re.S)
        if landing_match:
            tag = landing_match.group(0)
            image_url = text_between(r'data-old-hires=["\']([^"\']+)["\']', tag) or text_between(r'src=["\']([^"\']+)["\']', tag)
    image_url = html.unescape(image_url)
    return {k: v for k, v in {"amazon_title": title, "brand": brand, "rating_avg": rating_avg, "image_url": image_url}.items() if v not in [None, ""]}


def build_product_library() -> list[dict[str, Any]]:
    scores = {str(r.get("asin") or "").upper(): r for r in calc_scores()}
    manual_latest = latest_by_asin(query("select * from manual_entries order by created_at asc"), "created_at")
    text_latest = latest_by_asin(query("select * from text_entries order by created_at asc"), "created_at")
    core_latest = latest_by_asin(query("select * from core_data_entries order by created_at asc"), "created_at")
    edits = {str(r.get("asin") or "").upper(): r for r in query("select * from product_edits")}
    asins = sorted(set(scores) | set(manual_latest) | set(text_latest) | set(core_latest) | set(edits))
    rows: list[dict[str, Any]] = []
    for asin in asins:
        score = scores.get(asin, {})
        manual = manual_latest.get(asin, {})
        text = text_latest.get(asin, {})
        core = core_latest.get(asin, {})
        edit = edits.get(asin, {})
        row = {
            "asin": asin,
            "custom_name": manual.get("product_name") or "",
            "amazon_title": text.get("title") or score.get("title") or core.get("query") or "",
            "brand": text.get("brand") or score.get("brand") or core.get("brand") or "",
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
            "monthly_sales": score.get("monthly_sales") or text.get("monthly_sales") or core.get("monthly_sales"),
            "monthly_revenue": score.get("monthly_revenue") or text.get("monthly_revenue") or core.get("monthly_revenue"),
            "small_bsr": score.get("small_bsr") or text.get("small_bsr"),
            "large_bsr": score.get("large_bsr") or text.get("large_bsr"),
            "price": score.get("price") or text.get("price") or core.get("price"),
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
            "updated_at": max(str(manual.get("created_at") or ""), str(text.get("created_at") or ""), str(core.get("created_at") or ""), str(edit.get("updated_at") or "")),
        }
        for key, value in edit.items():
            if key in row and value not in [None, ""]:
                row[key] = value
        rows.append(row)
    return rows


def calc_scores() -> list[dict[str, Any]]:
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
        select asin, product_name, modification_lane, vehicle_fitment, source_channel,
               price, estimated_monthly_sales, self_score, supply_score, risk_score, notes
        from manual_entries
        """
    )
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
            "small_bsr", "large_bsr", "rating_avg", "review_count", "modification_lane", "vehicle_fitment"
        ]:
            value = edit.get(key)
            if value not in [None, ""]:
                target_key = "title" if key == "amazon_title" else key
                base[target_key] = value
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

    def norm(v: Any, vals: list[float], inverse: bool = False) -> float:
        if v is None or not vals:
            return 0.0
        lo, hi = min(vals), max(vals)
        score = 1.0 if math.isclose(lo, hi) else (float(v) - lo) / (hi - lo)
        score = max(0, min(1, score))
        return 1 - score if inverse else score

    for r in rows:
        bsr = r.get("small_bsr") or r.get("large_bsr")
        reviews = r.get("review_count") or r.get("rating_count")
        manual = ((float(r.get("manual_self_score") or 3) + float(r.get("manual_supply_score") or 3) + (6 - float(r.get("manual_risk_score") or 3))) / 15)
        r["demand_score"] = round(norm(r.get("monthly_sales"), sales_vals) * 100, 1)
        r["bsr_score"] = round(norm(bsr, bsr_vals, True) * 100, 1)
        r["revenue_score"] = round(norm(r.get("monthly_revenue"), revenue_vals) * 100, 1)
        r["review_barrier_score"] = round(norm(reviews, review_vals, True) * 100, 1)
        r["manual_score"] = round(manual * 100, 1)
        r["opportunity_score"] = round(
            r["demand_score"] * 0.30
            + r["bsr_score"] * 0.20
            + r["revenue_score"] * 0.15
            + r["review_barrier_score"] * 0.10
            + r["manual_score"] * 0.25,
            1,
        )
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


def export_report() -> Path:
    scores = pd.DataFrame(calc_scores())
    product_library = pd.DataFrame(build_product_library())
    files = pd.DataFrame(query("select * from source_files order by imported_at desc"))
    ocr = pd.DataFrame(query("select file_name,text_count,avg_confidence,asins,prices,bsr_values,full_text,imported_at from ocr_summary order by imported_at desc"))
    manual = pd.DataFrame(query("select * from manual_entries order by created_at desc"))
    text_entries = pd.DataFrame(query("select * from text_entries order by created_at desc"))
    core_data = pd.DataFrame(query("select * from core_data_entries order by created_at desc"))
    keywords = pd.DataFrame(query("select * from keyword_history order by imported_at desc, search_volume desc"))
    score_history = pd.DataFrame(query("select * from score_history order by score_date desc, rank_no asc"))
    with pd.ExcelWriter(REPORT_PATH, engine="openpyxl") as writer:
        pd.DataFrame(
            [
                ["\u4f7f\u7528\u65b9\u5f0f", "\u7f51\u9875\u5185\u4e0a\u4f20\u6587\u4ef6\u3001\u8fd0\u884c OCR\u3001\u5f55\u5165\u975e\u4e9a\u9a6c\u900a\u6570\u636e\uff1b\u672c\u6587\u4ef6\u7528\u4e8e\u6c47\u62a5\u548c\u590d\u5236\u3002"],
                ["\u6570\u636e\u6587\u4ef6\u5939", str(DATA_DIR)],
                ["\u6570\u636e\u5e93", str(DB_PATH)],
                ["\u751f\u6210\u65f6\u95f4", now()],
            ],
            columns=["\u9879\u76ee", "\u8bf4\u660e"],
        ).to_excel(writer, sheet_name="\u4f7f\u7528\u8bf4\u660e", index=False)
        product_library.to_excel(writer, sheet_name="ASIN\u4ea7\u54c1\u5e93", index=False)
        scores.to_excel(writer, sheet_name="\u9009\u54c1\u6392\u884c\u699c", index=False)
        scores.head(80).to_excel(writer, sheet_name="\u9886\u5bfc\u6458\u8981Top80", index=False)
        manual.to_excel(writer, sheet_name="\u4eba\u5de5\u5f55\u5165", index=False)
        core_data.to_excel(writer, sheet_name="\u6838\u5fc3\u6570\u636e\u6e90", index=False)
        text_entries.to_excel(writer, sheet_name="\u7c98\u8d34\u6587\u672c\u89e3\u6790", index=False)
        keywords.to_excel(writer, sheet_name="\u5173\u952e\u8bcd\u5386\u53f2", index=False)
        score_history.to_excel(writer, sheet_name="\u8bc4\u5206\u5386\u53f2", index=False)
        ocr.to_excel(writer, sheet_name="\u622a\u56feOCR", index=False)
        files.to_excel(writer, sheet_name="\u6587\u4ef6\u5e93", index=False)

    wb = load_workbook(REPORT_PATH)
    header_fill = PatternFill("solid", fgColor="1F4E78")
    for ws in wb.worksheets:
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for c in ws[1]:
            c.fill = header_fill
            c.font = Font(color="FFFFFF", bold=True)
            c.alignment = Alignment(horizontal="center", wrap_text=True)
        for col_idx, cells in enumerate(ws.columns, 1):
            max_len = max(len(str(c.value or "")) for c in list(cells)[:80])
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 2, 10), 48)
    wb.save(REPORT_PATH)
    return REPORT_PATH


def backup_report() -> Path:
    source = export_report()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = BACKUP_DIR / f"\u6539\u88c5\u4ea7\u54c1\u9009\u54c1\u4e3b\u63a7\u53f0-\u53d1\u9001\u7248-{stamp}.xlsx"
    shutil.copy2(source, target)
    return target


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
        "report_path": str(REPORT_PATH),
        "backup_dir": str(BACKUP_DIR),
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


@app.get("/api/product/{asin}")
def product_detail(asin: str):
    asin = asin.upper().strip()
    if not asin:
        raise HTTPException(status_code=400, detail="ASIN is required")
    library = next((row for row in build_product_library() if str(row.get("asin") or "").upper() == asin), {"asin": asin})
    text_rows = query("select * from text_entries where upper(asin)=? order by created_at desc limit 50", (asin,))
    sales_rows = query("select * from sales_history where upper(asin)=? order by period desc limit 100", (asin,))
    forecast_sales_rows = query(
        """
        select period,max(units) as units,max(revenue) as revenue
        from sales_history
        where upper(asin)=? and granularity in ('monthly','screenshot_snapshot')
        group by period
        order by period
        """,
        (asin,),
    )
    forecast = forecast_profit_model(asin, library, text_rows[0] if text_rows else {}, forecast_sales_rows)
    return {
        "asin": asin,
        "library": library,
        "edit": (query("select * from product_edits where upper(asin)=?", (asin,)) or [{}])[0],
        "snapshots": query("select * from product_snapshots where upper(asin)=? order by imported_at desc limit 50", (asin,)),
        "manual": query("select * from manual_entries where upper(asin)=? order by created_at desc limit 50", (asin,)),
        "text_entries": text_rows,
        "core_data": query("select * from core_data_entries where upper(asin)=? order by created_at desc limit 100", (asin,)),
        "sales": sales_rows,
        "bsr": query("select * from bsr_history where upper(asin)=? order by observed_at desc limit 100", (asin,)),
        "files": query("select * from source_files where upper(file_name) like ? order by imported_at desc", (f"{asin}/%",)),
        "forecast": forecast,
    }


@app.post("/api/product/{asin}/edit")
def save_product_edit(asin: str, entry: dict[str, Any]):
    saved = upsert_product_edit(asin, entry or {})
    return {"ok": True, "edit": saved, "library": next((row for row in build_product_library() if row["asin"] == asin.upper().strip()), None)}


@app.post("/api/amazon-url")
def add_amazon_url(entry: dict[str, Any]):
    url = (entry.get("url") or "").strip()
    asin = (entry.get("asin") or extract_asin_from_url_or_text(url)).upper().strip()
    if not asin:
        raise HTTPException(status_code=400, detail="Cannot find ASIN in the URL. Please enter ASIN manually.")
    if not url:
        url = amazon_us_url(asin)
    values: dict[str, Any] = {"amazon_url": url}
    fetched: dict[str, Any] = {}
    warning = ""
    if url:
        try:
            fetched = fetch_amazon_public_fields(url)
            values.update(fetched)
        except HTTPException as exc:
            warning = str(exc.detail)
        except Exception as exc:
            warning = f"Amazon public page fetch failed: {exc}"
    saved = upsert_product_edit(asin, values)
    return {"ok": True, "asin": asin, "saved": saved, "fetched": fetched, "warning": warning}


@app.delete("/api/asin/{asin}")
def delete_asin(asin: str):
    asin = asin.upper().strip()
    if not asin:
        raise HTTPException(status_code=400, detail="ASIN涓嶈兘涓虹┖")
    deleted: dict[str, int] = {}
    with db() as conn:
        for table in ["product_snapshots", "sales_history", "bsr_history", "keyword_history", "manual_entries", "text_entries", "core_data_entries", "product_edits", "score_history"]:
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
        items.append(
            {
                "asin": asin,
                "score": scores.get(asin),
                "library": library.get(asin),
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


@app.post("/api/score/save")
def save_scores(payload: dict[str, Any] | None = None):
    payload = payload or {}
    version = payload.get("version") or f"v-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    notes = payload.get("notes", "")
    rows = calc_scores()
    score_date = now()
    with db() as conn:
        for idx, r in enumerate(rows, 1):
            conn.execute(
                """
                insert into score_history(
                    asin,score_date,score_version,opportunity_score,demand_score,bsr_score,revenue_score,
                    review_barrier_score,manual_score,rank_no,notes
                ) values(?,?,?,?,?,?,?,?,?,?,?)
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
                    r.get("manual_score"),
                    idx,
                    notes,
                ),
            )
    return {"ok": True, "version": version, "rows": len(rows)}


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
    }
    return {
        "counts": counts,
        "ranking": ranking_view("opportunity")[:100],
        "product_library": product_library,
        "files": query("select file_name,file_type,size_bytes,imported_at from source_files order by imported_at desc limit 200"),
        "ocr": query("select file_name,text_count,avg_confidence,asins,prices,bsr_values,imported_at from ocr_summary order by imported_at desc limit 100"),
        "manual": query("select * from manual_entries order by created_at desc limit 100"),
        "core_data": query("select * from core_data_entries order by created_at desc limit 200"),
        "text_entries": query("select * from text_entries order by created_at desc limit 100"),
        "score_history": query("select * from score_history order by score_date desc, rank_no asc limit 100"),
    }


@app.get("/api/export")
def export():
    path = export_report()
    return FileResponse(path, filename=path.name)


@app.post("/api/backup")
def create_backup():
    path = backup_report()
    return {"ok": True, "path": str(path), "file_name": path.name}


@app.get("/api/backups")
def list_backups():
    rows = []
    for path in sorted(BACKUP_DIR.glob("*.xlsx"), key=lambda p: p.stat().st_mtime, reverse=True):
        rows.append(
            {
                "file_name": path.name,
                "path": str(path),
                "size_bytes": path.stat().st_size,
                "created_at": datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds"),
            }
        )
    return {"items": rows}


if __name__ == "__main__":
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=False)
