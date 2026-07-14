import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app  # noqa: E402


def asin_evidence_text(asin: str, product: dict) -> list[str]:
    asin = asin.upper().strip()
    edit = (app.query("select * from product_edits where upper(asin)=?", (asin,)) or [{}])[0]
    text_rows = app.query("select * from text_entries where upper(asin)=? order by created_at desc limit 5", (asin,))
    category_rows = app.query(
        """
        select product_title, bullet_points, product_overview, brand
        from category_related_asin
        where upper(asin)=?
        order by imported_at desc
        limit 10
        """,
        (asin,),
    )
    parts = [
        product.get("amazon_title"),
        product.get("custom_name"),
        product.get("brand"),
        product.get("vehicle_fitment"),
        product.get("fitment_years"),
        product.get("fitment_models"),
        product.get("replace_part_numbers"),
        edit.get("amazon_title"),
        edit.get("brand"),
        edit.get("vehicle_fitment"),
        edit.get("fitment_years"),
        edit.get("fitment_models"),
        edit.get("notes"),
    ]
    for row in text_rows:
        parts.extend([
            row.get("title"),
            row.get("brand"),
            row.get("about_items"),
            row.get("fitment_years"),
            row.get("fitment_models"),
            row.get("raw_text"),
        ])
    for row in category_rows:
        parts.extend([
            row.get("brand"),
            row.get("product_title"),
            row.get("bullet_points"),
            row.get("product_overview"),
        ])
    return [str(part) for part in parts if part not in (None, "")]


def refresh_existing_vehicle_parc_notes() -> dict:
    updated = 0
    matched = 0
    rows = app.query("select * from vehicles order by id")
    with app.db() as conn:
        for vehicle in rows:
            parc = app.vehicle_parc_match(
                vehicle.get("brand"),
                vehicle.get("model"),
                vehicle.get("year_start"),
                vehicle.get("year_end"),
            )
            if not parc.get("matched"):
                continue
            matched += 1
            engine_note = "; ".join(
                f"{item.get('engine')} {item.get('vio')}"
                for item in (parc.get("engines") or [])[:4]
            )
            note = (
                f"Vehicle parc reference: match={parc.get('match_level')}; "
                f"USA VIO={parc.get('vio_usa')}; total VIO={parc.get('vio_total')}; "
                f"engines={engine_note}"
            )
            current = str(vehicle.get("notes") or "").strip()
            if note in current:
                continue
            notes = (current + "\n" + note).strip()
            conn.execute(
                "update vehicles set notes=?, updated_at=? where id=?",
                (notes, app.now(), vehicle["id"]),
            )
            updated += 1
    return {"matched": matched, "updated": updated}


def batch_link_asins() -> dict:
    products = app.build_product_library()
    results = []
    created = 0
    candidates = 0
    skipped_existing = 0
    for product in products:
        asin = str(product.get("asin") or "").upper().strip()
        if not asin:
            continue
        existing = app.query("select count(*) as n from asin_fitments where upper(asin)=?", (asin,))[0]["n"]
        if existing:
            skipped_existing += 1
        suggestion = app.fitment_type_suggestion(*asin_evidence_text(asin, product))
        vehicle_candidates = suggestion.get("candidate_vehicles") or []
        if vehicle_candidates:
            candidates += 1
        evidence = app.save_fitment_evidence(asin, "batch_scan", " ".join(asin_evidence_text(asin, product)), suggestion)
        auto = {"created": 0, "matched": len(vehicle_candidates), "reason": "fitment_evidence_only", "status": "suggested"}
        results.append({
            "asin": asin,
            "title": (product.get("amazon_title") or product.get("custom_name") or "")[:160],
            "existing_fitments": existing,
            "fitment_type": suggestion.get("fitment_type"),
            "confidence": suggestion.get("confidence"),
            "candidate_count": len(vehicle_candidates),
            "candidates": vehicle_candidates[:5],
            "auto": auto,
            "evidence": evidence,
        })
    return {
        "products_scanned": len(products),
        "with_candidates": candidates,
        "existing_fitment_skipped": skipped_existing,
        "auto_created": created,
        "results": results,
    }


def main() -> None:
    app.init_db()
    before = {
        "vehicles": app.query("select count(*) as n from vehicles")[0]["n"],
        "fitments": app.query("select count(*) as n from asin_fitments")[0]["n"],
    }
    vehicle_notes = refresh_existing_vehicle_parc_notes()
    linked = batch_link_asins()
    after = {
        "vehicles": app.query("select count(*) as n from vehicles")[0]["n"],
        "fitments": app.query("select count(*) as n from asin_fitments")[0]["n"],
    }
    output = {
        "before": before,
        "after": after,
        "vehicle_notes": vehicle_notes,
        **linked,
    }
    out_path = ROOT / "data" / "vehicle_parc_batch_link_report.json"
    out_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "before": before,
        "after": after,
        "vehicle_notes": vehicle_notes,
        "products_scanned": linked["products_scanned"],
        "with_candidates": linked["with_candidates"],
        "existing_fitment_skipped": linked["existing_fitment_skipped"],
        "auto_created": linked["auto_created"],
        "report": str(out_path),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
