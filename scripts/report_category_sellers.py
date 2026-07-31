from __future__ import annotations

import argparse
import csv
import sqlite3
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "production" / "prod.sqlite"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--category-code", required=True)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    output = args.output or ROOT / "outputs" / f"{args.category_code.lower()}-seller-origin-worklist.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        select upper(r.asin) asin, coalesce(r.seller,'') seller, coalesce(r.brand,'') brand,
               coalesce(o.merchant_id,'') merchant_id, coalesce(o.business_name,'') business_name,
               coalesce(o.business_address,'') business_address, coalesce(o.country_code,'') country_code,
               coalesce(o.status,'unidentified') origin_status
        from category_related_asin r
        join category_market_library c on c.id=r.category_id
        left join asin_seller_origin o on upper(o.asin)=upper(r.asin)
        where lower(trim(c.category_code))=lower(trim(?))
          and not exists(select 1 from global_excluded_asin e where upper(e.asin)=upper(r.asin))
        order by lower(coalesce(r.seller,'')), upper(r.asin)
        """,
        (args.category_code,),
    ).fetchall()
    with output.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys() if rows else ["asin"])
        writer.writeheader()
        writer.writerows(dict(row) for row in rows)
    sellers = sorted({str(row["seller"] or "").strip() for row in rows if str(row["seller"] or "").strip()})
    print(f"category={args.category_code} asins={len({row['asin'] for row in rows})} named_sellers={len(sellers)} output={output}")
    for seller in sellers:
        count = sum(1 for row in rows if str(row["seller"] or "").strip() == seller)
        print(f"{count:>3}  {seller}")
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
