import json
import sqlite3
import sys


DB_PATH = "data/production/prod.sqlite"


def main() -> None:
    asin = (sys.argv[1] if len(sys.argv) > 1 else "").strip().upper()
    if not asin:
        raise SystemExit("Usage: audit_asin_records.py ASIN")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    out = {}
    for table in [
        "product_edits",
        "category_related_asin",
        "category_excluded_asin",
        "asin_platform_links",
        "asin_fitment_evidence",
        "text_entries",
        "manual_entries",
        "core_data_entries",
        "score_history",
    ]:
        try:
            out[table] = [
                dict(row)
                for row in conn.execute(f"select * from {table} where upper(asin)=?", (asin,)).fetchall()
            ]
        except sqlite3.OperationalError as exc:
            out[table] = str(exc)
    print(json.dumps(out, ensure_ascii=True, indent=2, default=str))


if __name__ == "__main__":
    main()
