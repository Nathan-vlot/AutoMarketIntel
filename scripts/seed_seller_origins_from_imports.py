from __future__ import annotations

import argparse
import sqlite3
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "production" / "prod.sqlite"
COUNTRY_NAMES = {
    "CN": "China", "HK": "Hong Kong", "TW": "Taiwan", "US": "United States",
    "CA": "Canada", "MX": "Mexico", "GB": "United Kingdom", "DE": "Germany",
}


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed seller-origin cache from user-imported seller location data")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--verified-asin", default="")
    parser.add_argument("--merchant-id", default="")
    parser.add_argument("--seller-name", default="")
    parser.add_argument("--business-name", default="")
    parser.add_argument("--business-address", default="")
    parser.add_argument("--country-code", default="")
    args = parser.parse_args()

    conn = sqlite3.connect(args.db, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma busy_timeout=30000")
    imported = conn.execute(
        """
        select t.* from text_entries t
        join (
            select upper(asin) asin, max(id) id
            from text_entries
            where length(trim(coalesce(asin,'')))=10
              and length(trim(coalesce(seller_country_code,'')))>0
            group by upper(asin)
        ) latest on latest.id=t.id
        """
    ).fetchall()
    seeded = 0
    for row in imported:
        asin = str(row["asin"] or "").upper().strip()
        code = str(row["seller_country_code"] or "").upper().strip()
        country = str(row["seller_country"] or "").strip() or COUNTRY_NAMES.get(code, code)
        conn.execute(
            """
            insert into asin_seller_origin(
                asin,seller_name,business_address,country_code,country_name,source,status,attempts,last_checked_at,last_error
            ) values(?,?,?,?,?,?,?,?,?,?)
            on conflict(asin) do update set
                seller_name=case when asin_seller_origin.status='ok' then asin_seller_origin.seller_name else excluded.seller_name end,
                business_address=case when asin_seller_origin.status='ok' then asin_seller_origin.business_address else excluded.business_address end,
                country_code=case when asin_seller_origin.status='ok' then asin_seller_origin.country_code else excluded.country_code end,
                country_name=case when asin_seller_origin.status='ok' then asin_seller_origin.country_name else excluded.country_name end,
                source=case when asin_seller_origin.status='ok' then asin_seller_origin.source else excluded.source end,
                status=case when asin_seller_origin.status='ok' then asin_seller_origin.status else excluded.status end,
                last_checked_at=excluded.last_checked_at,
                last_error=''
            """,
            (asin, row["seller_name"] or "", row["seller_location"] or "", code, country,
             row["seller_country_source"] or "user_imported_text", "ok", 1, now(), ""),
        )
        seeded += 1

    if args.verified_asin and args.country_code:
        asin = args.verified_asin.upper().strip()
        code = args.country_code.upper().strip()
        seller_url = f"https://www.amazon.com/sp?seller={args.merchant_id}" if args.merchant_id else ""
        conn.execute(
            """
            insert into asin_seller_origin(
                asin,seller_name,merchant_id,business_name,business_address,country_code,country_name,
                product_url,seller_url,source,status,attempts,last_checked_at,last_error
            ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            on conflict(asin) do update set seller_name=excluded.seller_name,merchant_id=excluded.merchant_id,
                business_name=excluded.business_name,business_address=excluded.business_address,
                country_code=excluded.country_code,country_name=excluded.country_name,product_url=excluded.product_url,
                seller_url=excluded.seller_url,source=excluded.source,status='ok',last_checked_at=excluded.last_checked_at,last_error=''
            """,
            (asin, args.seller_name, args.merchant_id, args.business_name, args.business_address, code,
             COUNTRY_NAMES.get(code, code), f"https://www.amazon.com/dp/{asin}", seller_url,
             "amazon_public_seller_profile_verified", "ok", 1, now(), ""),
        )
        if args.merchant_id:
            conn.execute(
                """
                insert into seller_origin_cache(
                    merchant_id,seller_name,business_name,business_address,country_code,country_name,source_url,status,checked_at,last_error
                ) values(?,?,?,?,?,?,?,?,?,?)
                on conflict(merchant_id) do update set seller_name=excluded.seller_name,business_name=excluded.business_name,
                    business_address=excluded.business_address,country_code=excluded.country_code,country_name=excluded.country_name,
                    source_url=excluded.source_url,status='ok',checked_at=excluded.checked_at,last_error=''
                """,
                (args.merchant_id, args.seller_name, args.business_name, args.business_address, code,
                 COUNTRY_NAMES.get(code, code), seller_url, "ok", now(), ""),
            )
    conn.commit()
    summary = conn.execute(
        """
        select count(*) total,
               sum(case when length(coalesce(country_code,''))>0 then 1 else 0 end) identified,
               sum(case when country_code='CN' then 1 else 0 end) china
        from asin_seller_origin
        """
    ).fetchone()
    print(f"seeded_from_imports={seeded} total={summary['total']} identified={summary['identified'] or 0} china={summary['china'] or 0}")
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
