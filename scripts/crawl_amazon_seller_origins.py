from __future__ import annotations

import argparse
import html
import random
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "production" / "prod.sqlite"
ASIN_RE = re.compile(r"^[A-Z0-9]{10}$")
COUNTRY_NAMES = {
    "AE": "United Arab Emirates", "AT": "Austria", "AU": "Australia", "BE": "Belgium",
    "BR": "Brazil", "CA": "Canada", "CH": "Switzerland", "CN": "China", "CZ": "Czechia",
    "DE": "Germany", "DK": "Denmark", "ES": "Spain", "FI": "Finland", "FR": "France",
    "GB": "United Kingdom", "GR": "Greece", "HK": "Hong Kong", "HU": "Hungary",
    "IE": "Ireland", "IN": "India", "IT": "Italy", "JP": "Japan", "KR": "South Korea",
    "LU": "Luxembourg", "MX": "Mexico", "NL": "Netherlands", "NO": "Norway", "NZ": "New Zealand",
    "PL": "Poland", "PT": "Portugal", "RO": "Romania", "SE": "Sweden", "SG": "Singapore",
    "SK": "Slovakia", "TR": "Turkey", "TW": "Taiwan", "US": "United States", "VN": "Vietnam",
}
BLOCK_MARKERS = (
    "automated access to amazon data", "enter the characters you see below", "sorry, we just need to make sure",
    "api-services-support@amazon.com", "captcha",
)


class AmazonBlocked(RuntimeError):
    pass


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def clean_text(value: str) -> str:
    value = re.sub(r"<script\b.*?</script>|<style\b.*?</style>", " ", value, flags=re.I | re.S)
    value = re.sub(r"<br\s*/?>|</(?:div|p|li|tr|h\d)>", "\n", value, flags=re.I)
    value = re.sub(r"<[^>]+>", " ", value)
    value = html.unescape(value).replace("\xa0", " ")
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n\s*\n+", "\n", value)
    return value.strip()


def fetch(url: str, timeout: float) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "identity",
            "Cache-Control": "no-cache",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        if exc.code in {429, 503}:
            raise AmazonBlocked(f"Amazon HTTP {exc.code}") from exc
        raise
    lowered = body.lower()
    if status in {429, 503} or any(marker in lowered for marker in BLOCK_MARKERS):
        raise AmazonBlocked(f"Amazon verification/block page detected (HTTP {status})")
    return body


def parse_product_page(page: str) -> tuple[str, str]:
    merchant_id = ""
    seller_name = ""
    trigger = re.search(r"<a[^>]+id=[\"']sellerProfileTriggerId[\"'][^>]*>(.*?)</a>", page, re.I | re.S)
    if trigger:
        tag = trigger.group(0)
        seller_name = clean_text(trigger.group(1))
        match = re.search(r"(?:seller=|merchant(?:ID|Id)=)([A-Z0-9]+)", html.unescape(tag), re.I)
        merchant_id = match.group(1).upper() if match else ""
    if not merchant_id:
        patterns = (
            r'"merchantId"\s*:\s*"([A-Z0-9]+)"',
            r'"merchantID"\s*:\s*"([A-Z0-9]+)"',
            r'/sp\?seller=([A-Z0-9]+)',
            r'(?:seller=|merchant(?:ID|Id)=)([A-Z0-9]+)',
        )
        for pattern in patterns:
            match = re.search(pattern, page, re.I)
            if match:
                merchant_id = match.group(1).upper()
                break
    if not seller_name:
        match = re.search(r'"sellerName"\s*:\s*"([^"\\]*(?:\\.[^"\\]*)*)"', page, re.I)
        if match:
            seller_name = bytes(match.group(1), "utf-8").decode("unicode_escape", errors="replace")
    return merchant_id, seller_name.strip()


def extract_labeled_block(text: str, label: str, next_labels: tuple[str, ...]) -> str:
    endings = "|".join(re.escape(item) for item in next_labels)
    match = re.search(rf"{re.escape(label)}\s*:?\s*(.*?)(?=\s*(?:{endings})\s*:?|$)", text, re.I | re.S)
    return re.sub(r"\s+", " ", match.group(1)).strip(" :-") if match else ""


def parse_seller_page(page: str) -> dict[str, str]:
    text = clean_text(page)
    business_name = extract_labeled_block(text, "Business Name", ("Business Address", "Customer Service", "Shipping Policies"))
    address = extract_labeled_block(
        text, "Business Address", ("Customer Service", "Shipping Policies", "Returns and Refunds", "Terms and Conditions", "Feedback")
    )
    country_code = ""
    json_country = re.search(r'"country(?:Code)?"\s*:\s*"([A-Z]{2})"', page, re.I)
    if json_country and json_country.group(1).upper() in COUNTRY_NAMES:
        country_code = json_country.group(1).upper()
    if not country_code and address:
        codes = re.findall(r"(?:^|[\s,])([A-Z]{2})(?=$|[\s,])", address.upper())
        for code in reversed(codes):
            if code in COUNTRY_NAMES:
                country_code = code
                break
    return {
        "business_name": business_name[:500],
        "business_address": address[:2000],
        "country_code": country_code,
        "country_name": COUNTRY_NAMES.get(country_code, ""),
    }


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        create table if not exists seller_origin_cache (
            merchant_id text primary key, seller_name text, business_name text, business_address text,
            country_code text, country_name text, source_url text, status text, checked_at text, last_error text
        );
        create table if not exists asin_seller_origin (
            asin text primary key, seller_name text, merchant_id text, business_name text, business_address text,
            country_code text, country_name text, product_url text, seller_url text, source text, status text,
            attempts integer default 0, last_checked_at text, last_error text
        );
        create index if not exists idx_asin_seller_origin_merchant on asin_seller_origin(merchant_id);
        create index if not exists idx_asin_seller_origin_country on asin_seller_origin(country_code);
        create index if not exists idx_seller_origin_country on seller_origin_cache(country_code);
        """
    )


def system_asins(conn: sqlite3.Connection, category_code: str = "") -> list[str]:
    tables = {row[0] for row in conn.execute("select name from sqlite_master where type='table'")}
    candidates: set[str] = set()
    if category_code:
        rows = conn.execute(
            """
            select distinct upper(trim(r.asin))
            from category_related_asin r
            join category_market_library c on c.id=r.category_id
            where lower(trim(c.category_code))=lower(trim(?))
              and length(trim(coalesce(r.asin,'')))=10
              and not exists(select 1 from global_excluded_asin e where upper(e.asin)=upper(r.asin))
            """,
            (category_code,),
        ).fetchall()
        return sorted({str(row[0] or "").upper().strip() for row in rows if ASIN_RE.fullmatch(str(row[0] or "").upper().strip())})
    for table in (
        "category_related_asin", "product_snapshots", "text_entries", "manual_entries", "core_data_entries",
        "candidate_asin", "asin_fitments", "asin_platform_fitments", "product_edits",
    ):
        if table not in tables:
            continue
        columns = {row[1] for row in conn.execute(f"pragma table_info({table})")}
        if "asin" not in columns:
            continue
        for row in conn.execute(f"select distinct upper(trim(asin)) from {table} where coalesce(trim(asin),'')<>''"):
            asin = str(row[0] or "").upper().strip()
            if ASIN_RE.fullmatch(asin):
                candidates.add(asin)
    if "global_excluded_asin" in tables:
        excluded = {str(row[0] or "").upper().strip() for row in conn.execute("select asin from global_excluded_asin")}
        candidates.difference_update(excluded)
    return sorted(candidates)


def upsert_asin(conn: sqlite3.Connection, asin: str, data: dict[str, str], error: str = "") -> None:
    conn.execute(
        """
        insert into asin_seller_origin(
            asin,seller_name,merchant_id,business_name,business_address,country_code,country_name,
            product_url,seller_url,source,status,attempts,last_checked_at,last_error
        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        on conflict(asin) do update set
            seller_name=excluded.seller_name,merchant_id=excluded.merchant_id,business_name=excluded.business_name,
            business_address=excluded.business_address,country_code=excluded.country_code,country_name=excluded.country_name,
            product_url=excluded.product_url,seller_url=excluded.seller_url,source=excluded.source,status=excluded.status,
            attempts=asin_seller_origin.attempts+1,last_checked_at=excluded.last_checked_at,last_error=excluded.last_error
        """,
        (
            asin, data.get("seller_name", ""), data.get("merchant_id", ""), data.get("business_name", ""),
            data.get("business_address", ""), data.get("country_code", ""), data.get("country_name", ""),
            data.get("product_url", ""), data.get("seller_url", ""), "amazon_public_seller_profile",
            data.get("status", "error"), 1, now(), error[:2000],
        ),
    )
    conn.commit()


def crawl(args: argparse.Namespace) -> int:
    conn = sqlite3.connect(args.db, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma busy_timeout=30000")
    ensure_schema(conn)
    asins = [args.asin.upper()] if args.asin else system_asins(conn, args.category_code)
    if not args.force:
        done = {
            row[0] for row in conn.execute(
                """
                select asin from asin_seller_origin
                where (status='ok' and country_code<>'')
                   or (status='blocked' and datetime(last_checked_at)>=datetime('now','-6 hours'))
                """
            )
        }
        asins = [asin for asin in asins if asin not in done]
    if args.limit:
        asins = asins[: args.limit]
    print(f"QUEUE total={len(asins)} db={args.db}", flush=True)
    ok = unknown = errors = 0
    for index, asin in enumerate(asins, 1):
        product_url = f"https://www.amazon.com/dp/{asin}"
        try:
            product_page = fetch(product_url, args.timeout)
            merchant_id, seller_name = parse_product_page(product_page)
            if not merchant_id:
                upsert_asin(conn, asin, {"seller_name": seller_name, "product_url": product_url, "status": "seller_not_found"})
                unknown += 1
            else:
                seller_url = f"https://www.amazon.com/sp?seller={merchant_id}"
                cached = conn.execute("select * from seller_origin_cache where merchant_id=? and status='ok'", (merchant_id,)).fetchone()
                if cached:
                    origin = dict(cached)
                else:
                    time.sleep(random.uniform(args.min_delay, args.max_delay))
                    seller_page = fetch(seller_url, args.timeout)
                    origin = parse_seller_page(seller_page)
                    cache_status = "ok" if origin["country_code"] else "country_not_found"
                    conn.execute(
                        """
                        insert into seller_origin_cache(merchant_id,seller_name,business_name,business_address,country_code,country_name,source_url,status,checked_at,last_error)
                        values(?,?,?,?,?,?,?,?,?,?)
                        on conflict(merchant_id) do update set seller_name=excluded.seller_name,business_name=excluded.business_name,
                            business_address=excluded.business_address,country_code=excluded.country_code,country_name=excluded.country_name,
                            source_url=excluded.source_url,status=excluded.status,checked_at=excluded.checked_at,last_error=excluded.last_error
                        """,
                        (merchant_id, seller_name, origin["business_name"], origin["business_address"], origin["country_code"],
                         origin["country_name"], seller_url, cache_status, now(), ""),
                    )
                    conn.commit()
                status = "ok" if origin.get("country_code") else "country_not_found"
                data = {
                    **origin, "merchant_id": merchant_id, "seller_name": seller_name or origin.get("seller_name", ""),
                    "product_url": product_url, "seller_url": seller_url, "status": status,
                }
                upsert_asin(conn, asin, data)
                if status == "ok":
                    ok += 1
                else:
                    unknown += 1
            print(f"[{index}/{len(asins)}] {asin} status={status if merchant_id else 'seller_not_found'} "
                  f"seller={seller_name[:32]} country={data.get('country_code','') if merchant_id else ''}", flush=True)
        except AmazonBlocked as exc:
            upsert_asin(conn, asin, {"product_url": product_url, "status": "blocked"}, str(exc))
            print(f"BLOCKED asin={asin}: {exc}. Stop now; complete Amazon verification and resume later.", flush=True)
            conn.close()
            return 3
        except Exception as exc:  # keep resumable state for isolated failures
            errors += 1
            upsert_asin(conn, asin, {"product_url": product_url, "status": "error"}, f"{type(exc).__name__}: {exc}")
            print(f"[{index}/{len(asins)}] {asin} ERROR {type(exc).__name__}: {exc}", flush=True)
        if index < len(asins):
            time.sleep(random.uniform(args.min_delay, args.max_delay))
    totals = conn.execute(
        "select count(*) total, sum(country_code<>'') identified, sum(country_code='CN') cn from asin_seller_origin"
    ).fetchone()
    print(f"DONE run_ok={ok} run_unknown={unknown} run_errors={errors} cached_total={totals[0]} "
          f"identified={totals[1] or 0} cn={totals[2] or 0}", flush=True)
    conn.close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Resumable Amazon public seller-country collector")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--asin", default="", help="Crawl one ASIN for validation")
    parser.add_argument("--category-code", default="", help="Limit queue to one category, for example cat04")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--min-delay", type=float, default=1.5)
    parser.add_argument("--max-delay", type=float, default=3.0)
    parser.add_argument("--timeout", type=float, default=25.0)
    return crawl(parser.parse_args())


if __name__ == "__main__":
    sys.exit(main())
