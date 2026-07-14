import json
import sqlite3


conn = sqlite3.connect("data/production/prod.sqlite")
conn.row_factory = sqlite3.Row

out = {
    "category_asin_missing_images": conn.execute(
        "select count(1) n from category_related_asin where coalesce(image_url,'')=''"
    ).fetchone()["n"],
    "vehicle_total": conn.execute("select count(1) n from vehicles").fetchone()["n"],
    "vehicle_missing_image": conn.execute(
        "select count(1) n from vehicles where coalesce(image_url,'')=''"
    ).fetchone()["n"],
    "vehicle_without_wikipedia_note": conn.execute(
        "select count(1) n from vehicles where lower(coalesce(notes,'')) not like '%wikipedia%'"
    ).fetchone()["n"],
}

print(json.dumps(out, ensure_ascii=False, indent=2))
