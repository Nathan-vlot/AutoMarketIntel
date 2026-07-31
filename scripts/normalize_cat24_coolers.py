from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "production" / "prod.sqlite"
BACKUP_DIR = ROOT / "data" / "production" / "database_backups"
CATEGORY_ID = 28  # category_code=cat24, transmission cooler


EXCLUSIONS = {
    "B00HEDJ7OG": "OE-equivalent direct replacement transmission cooler",
    "B0083H5A3O": "OE-equivalent direct replacement transmission cooler",
    "B09HY3R3JZ": "OE-equivalent direct replacement transmission cooler",
    "B09HY3YHW2": "OE-equivalent direct replacement transmission cooler",
    "B0FP4C7L2Q": "OE-equivalent direct replacement transmission cooler",
    "B0DV3K5Y85": "OE-equivalent direct replacement transmission cooler",
    "B0CB3WRT4Q": "Off-category diesel fuel cooler",
    "B0D3PPKZZJ": "Off-category diesel fuel cooler",
    "B08XMDXFW4": "Off-category power-steering cooler",
    "B0CK14HKQJ": "Off-category power-steering cooler / OE fix",
    "B0DKXF6FHK": "Off-category hydraulic equipment cooler",
    "B0F98ZQS35": "Off-category hydraulic equipment cooler",
    "B0G5PMNWKS": "Off-category hydraulic equipment cooler",
    "B0F8Q6YJWV": "Off-category motorcycle cooler",
    "B0DL8ZQ159": "Off-category motorcycle cooler",
    "B0DZGG8M6T": "Off-category motorcycle / ATV cooler",
    "B0CPXXNJ5V": "Off-category motorcycle / ATV cooler",
}


SEGMENTS = {
    "通用变速箱冷却器": {
        "B0B6XJG3JP", "B000C3DDKO", "B0DK3J3XLP", "B0FGNGQ4XR", "B0C597FLG5",
        "B000C39CL8", "B01MYMSGFD", "B01N8S3X3L", "B0B4FZDFDD", "B009TACG54",
        "B0F5WDKNBT", "B0049EWEBG", "B0GXL6JM3L", "B000C39C86", "B000C3BB7G",
        "B0965GJD28", "B000CIY6TQ", "B0F66P22YN",
    },
    "通用机油/多流体冷却器": {
        "B07W3LQ72V", "B0FB3JYX5N", "B004XONRQ8", "B004XONRIQ", "B00TO6BU5K",
        "B07X39Q7BF", "B007ZG29DS", "B004XONRQS", "B000CJ25WK",
    },
    "远置风扇冷却器": {"B000CIY6VE", "B004XONUA6", "B004XONS9Y"},
    "车型专用高性能变速箱冷却器": {
        "B07NXJC1H7", "B01LOFQV3Y", "B07HZKB867", "B0711WJ8ZZ", "B01LOFQRLK",
        "B0DBW8QQWM", "B0B8K5BXTS",
    },
    "变速箱热旁通升级": {"B07RQ88H7K"},
}


GROUP_BY_SEGMENT = {
    "通用变速箱冷却器": "通用冷却器",
    "通用机油/多流体冷却器": "通用冷却器",
    "远置风扇冷却器": "通用冷却器",
    "车型专用高性能变速箱冷却器": "车型专用升级",
    "变速箱热旁通升级": "冷却控制附件",
}


PLATFORM_DEFS = {
    "Universal Automotive Fluid Cooling": {
        "platform_type": "Cooling System Platform",
        "manufacturer": "Multi-brand",
        "platform_family": "Universal transmission, engine-oil and multi-fluid cooling",
        "platform_codes": "Tube-and-fin / stacked-plate / heat-sink / remote fan",
        "system_type": "Universal auxiliary fluid cooler",
        "representative_vehicles": "Custom cars, trucks, towing and performance builds; line size, pressure, fluid and mounting must be checked",
        "notes": "Cat24 universal-cooler grouping. Universal association is not a direct-fit vehicle claim.",
    },
    "GM K2XX 1500 Transmission Cooling": {
        "platform_type": "Transmission Cooling Platform",
        "manufacturer": "General Motors",
        "platform_family": "K2XX half-ton truck transmission cooling",
        "platform_codes": "K2 / LV3 / L83 / L8B / L86; 6L90 / 8L90",
        "system_type": "Vehicle-specific auxiliary transmission cooler",
        "year_start": 2014, "year_end": 2019,
        "representative_vehicles": "Chevrolet Silverado 1500 and GMC Sierra 1500",
        "notes": "Mishimoto MMTC-K2-14 manufacturer fitment; exact 2019 engine/transmission code must be checked.",
    },
    "GM Duramax / Allison Transmission Cooling": {
        "platform_type": "Transmission Cooling Platform",
        "manufacturer": "General Motors / Isuzu / Allison",
        "platform_family": "6.6L Duramax with Allison 1000/2000",
        "platform_codes": "LB7 / LLY / LBZ / LMM; Allison 1000/2000",
        "system_type": "Vehicle-specific performance transmission cooler",
        "year_start": 2003, "year_end": 2010,
        "representative_vehicles": "Chevrolet Silverado HD and GMC Sierra HD 6.6L Duramax",
        "notes": "PPE cooler fittings vary by model year and connector clip; exact part number must be checked.",
    },
    "Dodge / Ram Cummins HD Transmission Cooling": {
        "platform_type": "Transmission Cooling Platform",
        "manufacturer": "Dodge / Ram / Cummins",
        "platform_family": "Ram HD 5.9L and 6.7L Cummins transmission cooling",
        "platform_codes": "5.9L Cummins / 6.7L Cummins",
        "system_type": "Vehicle-specific performance transmission cooler",
        "year_start": 2003, "year_end": 2014,
        "representative_vehicles": "Dodge Ram and Ram 2500/3500 diesel trucks",
        "notes": "Uses company Dodge-to-Ram taxonomy boundary: Dodge through 2010; Ram from 2011.",
    },
    "Ford 7.3L Power Stroke / 4R100 Cooling": {
        "platform_type": "Transmission Cooling Platform",
        "manufacturer": "Ford Motor Company",
        "platform_family": "7.3L Power Stroke with 4R100",
        "platform_codes": "7.3L Power Stroke / 4R100",
        "system_type": "Vehicle-specific performance transmission cooler",
        "year_start": 1999, "year_end": 2003,
        "representative_vehicles": "Ford F-350 and F-450 Super Duty 7.3L Power Stroke",
        "notes": "Manufacturer application evidence for Mishimoto MMTC-F2D-99SL.",
    },
    "Ram 68RFE / AS69RC Transmission Cooling": {
        "platform_type": "Transmission Cooling Platform",
        "manufacturer": "Ram / Stellantis",
        "platform_family": "Ram HD automatic transmission cooling and thermal bypass",
        "platform_codes": "68RFE / AS68RC / AS69RC",
        "system_type": "Transmission cooler and thermal bypass upgrade",
        "year_start": 2010, "year_end": 2018,
        "representative_vehicles": "Dodge Ram and Ram 2500/3500 6.7L Cummins",
        "notes": "Cooler and bypass products remain model-year and transmission-code specific.",
    },
}


PLATFORM_ASINS = {
    "Universal Automotive Fluid Cooling": set().union(*[
        asins for segment, asins in SEGMENTS.items()
        if segment in {"通用变速箱冷却器", "通用机油/多流体冷却器", "远置风扇冷却器"}
    ]),
    "GM K2XX 1500 Transmission Cooling": {"B07NXJC1H7"},
    "GM Duramax / Allison Transmission Cooling": {"B01LOFQV3Y", "B01LOFQRLK"},
    "Dodge / Ram Cummins HD Transmission Cooling": {"B07HZKB867", "B0DBW8QQWM", "B0B8K5BXTS"},
    "Ford 7.3L Power Stroke / 4R100 Cooling": {"B0711WJ8ZZ"},
    "Ram 68RFE / AS69RC Transmission Cooling": {"B0DBW8QQWM", "B0B8K5BXTS", "B07RQ88H7K"},
}


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def normalize(value: str) -> str:
    return "".join(ch.lower() for ch in value if ch.isalnum())


def backup_database() -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    path = BACKUP_DIR / f"prod-before-cat24-cooler-normalization-{datetime.now():%Y%m%d-%H%M%S}.sqlite"
    with sqlite3.connect(DB) as source, sqlite3.connect(path) as target:
        source.backup(target)
    return path


def ensure_platform(conn: sqlite3.Connection, name: str, values: dict, stamp: str) -> tuple[int, bool]:
    for row in conn.execute("select id,platform_name from platforms"):
        if normalize(row["platform_name"]) == normalize(name):
            return int(row["id"]), False
    columns = [
        "platform_type", "platform_name", "manufacturer", "platform_family", "platform_codes",
        "system_type", "year_start", "year_end", "representative_vehicles", "notes",
        "platform_description", "created_at", "updated_at",
    ]
    description = (
        f"{name}。用于 Cat24 冷却器产品的平台归类；具体车型、年份、发动机、变速箱代码、"
        "接头和管径仍以单品适配记录为准。"
    )
    cursor = conn.execute(
        f"insert into platforms({','.join(columns)}) values({','.join('?' for _ in columns)})",
        (
            values["platform_type"], name, values["manufacturer"], values["platform_family"],
            values["platform_codes"], values["system_type"], values.get("year_start"),
            values.get("year_end"), values["representative_vehicles"], values["notes"],
            description, stamp, stamp,
        ),
    )
    return int(cursor.lastrowid), True


def ensure_vehicle(
    conn: sqlite3.Connection, brand: str, model: str, ys: int, ye: int, engine: str,
    vehicle_type: str, source_url: str, stamp: str,
) -> tuple[int, bool, int]:
    row = conn.execute(
        """
        select id from vehicles
        where lower(brand)=lower(?) and lower(model)=lower(?)
          and coalesce(year_start,0)=? and coalesce(year_end,9999)=?
          and lower(coalesce(engine_code,''))=lower(?)
        limit 1
        """,
        (brand, model, ys, ye, engine),
    ).fetchone()
    created = False
    if row:
        vehicle_id = int(row["id"])
    else:
        cursor = conn.execute(
            """
            insert into vehicles(
                brand,model,year_start,year_end,engine_code,vehicle_type,notes,
                fitment_object_type,created_at,updated_at,source_url
            ) values(?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                brand, model, ys, ye, engine, vehicle_type,
                "Cat24 direct-fit record; company parc reference checked and manufacturer fitment evidence used.",
                "Vehicle Specific", stamp, stamp, source_url,
            ),
        )
        vehicle_id = int(cursor.lastrowid)
        created = True
    alias = f"{brand} {model}"
    alias_added = 0
    if not conn.execute(
        "select id from vehicle_alias where lower(alias_name)=lower(?) and lower(standard_make)=lower(?) and lower(standard_model)=lower(?)",
        (alias, brand, model),
    ).fetchone():
        conn.execute(
            """
            insert into vehicle_alias(alias_name,standard_make,standard_model,alias_type,confidence,note,created_at,updated_at)
            values(?,?,?,'make_model',0.98,?,?,?)
            """,
            (alias, brand, model, "Cat24 cooler direct-fit normalization", stamp, stamp),
        )
        alias_added = 1
    return vehicle_id, created, alias_added


def add_vehicle_fitment(
    conn: sqlite3.Connection, asin: str, vehicle_id: int, ys: int, ye: int,
    engine: str, confidence: str, source: str, note: str, stamp: str,
) -> bool:
    vehicle = conn.execute("select * from vehicles where id=?", (vehicle_id,)).fetchone()
    existing = conn.execute(
        "select id from asin_fitments where upper(asin)=? and vehicle_id=? and year_start=? and year_end=?",
        (asin, vehicle_id, ys, ye),
    ).fetchone()
    if existing:
        conn.execute(
            """
            update asin_fitments set brand=?,model=?,generation=?,chassis_code=?,engine_code=?,
                fitment_confidence=?,fitment_source=?,fitment_note=?,verified_status='Verified',updated_at=?
            where id=?
            """,
            (
                vehicle["brand"], vehicle["model"], vehicle["generation"], vehicle["chassis_code"],
                engine, confidence, source, note, stamp, existing["id"],
            ),
        )
        return False
    conn.execute(
        """
        insert into asin_fitments(
            asin,vehicle_id,brand,model,generation,chassis_code,year_start,year_end,engine_code,trim,
            fitment_confidence,fitment_source,fitment_note,verified_status,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,'',?,?,?,'Verified',?,?)
        """,
        (
            asin, vehicle_id, vehicle["brand"], vehicle["model"], vehicle["generation"],
            vehicle["chassis_code"], ys, ye, engine, confidence, source, note, stamp, stamp,
        ),
    )
    return True


def main() -> None:
    backup = backup_database()
    stamp = now()
    retained = set().union(*SEGMENTS.values())
    expected = retained | set(EXCLUSIONS)
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    created_platforms: list[str] = []
    created_vehicles = 0
    aliases_added = 0
    vehicle_fitments_added = 0
    platform_fitments_added = 0
    removed = 0
    try:
        conn.execute("begin immediate")
        required = {"vehicles", "vehicle_alias", "vehicle_parc_reference", "asin_fitments", "platforms", "asin_platform_fitments"}
        tables = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
        if not required.issubset(tables):
            raise RuntimeError(f"Missing tables: {sorted(required - tables)}")

        category = conn.execute("select id,category_code,category_name_en from category_market_library where id=?", (CATEGORY_ID,)).fetchone()
        if not category or str(category["category_code"]).lower() != "cat24":
            raise RuntimeError(f"Category guard failed: {dict(category) if category else None}")
        actual = {str(r[0]).upper() for r in conn.execute("select asin from category_related_asin where category_id=?", (CATEGORY_ID,))}
        unknown = actual - expected
        missing = expected - actual
        if unknown:
            raise RuntimeError(f"Unreviewed Cat24 samples detected: {sorted(unknown)}")
        if missing:
            raise RuntimeError(f"Reviewed Cat24 samples changed before write: {sorted(missing)}")

        for asin, reason in EXCLUSIONS.items():
            if not conn.execute(
                "select 1 from category_excluded_asin where category_id=? and upper(asin)=?",
                (CATEGORY_ID, asin),
            ).fetchone():
                conn.execute(
                    "insert into category_excluded_asin(category_id,asin,reason,created_at) values(?,?,?,?)",
                    (CATEGORY_ID, asin, f"cat24_normalization:{reason}", stamp),
                )
            removed += conn.execute(
                "delete from category_related_asin where category_id=? and upper(asin)=?", (CATEGORY_ID, asin)
            ).rowcount
            conn.execute("delete from asin_fitments where upper(asin)=?", (asin,))
            conn.execute("delete from asin_platform_fitments where upper(asin)=?", (asin,))

        for segment, asins in SEGMENTS.items():
            group = GROUP_BY_SEGMENT[segment]
            placeholders = ",".join("?" for _ in asins)
            conn.execute(
                f"""
                update category_related_asin
                set market_segment_group=?,market_segment=?,classification_confidence='High',
                    classification_reason=?,classified_at=?
                where category_id=? and upper(asin) in ({placeholders})
                """,
                (
                    group, segment,
                    "Cat24 normalized by product architecture, cooling medium, mounting form and direct-fit scope; OEM-equivalent and off-category samples removed.",
                    stamp, CATEGORY_ID, *sorted(asins),
                ),
            )

        platform_ids: dict[str, int] = {}
        for name, values in PLATFORM_DEFS.items():
            if name == "Universal Automotive Fluid Cooling":
                continue
            pid, created = ensure_platform(conn, name, values, stamp)
            platform_ids[name] = pid
            if created:
                created_platforms.append(name)
        for name, asins in PLATFORM_ASINS.items():
            if name == "Universal Automotive Fluid Cooling":
                continue
            pid = platform_ids[name]
            platform = conn.execute("select * from platforms where id=?", (pid,)).fetchone()
            for asin in sorted(asins):
                if not conn.execute(
                    "select id from asin_platform_fitments where upper(asin)=? and platform_id=?", (asin, pid)
                ).fetchone():
                    conn.execute(
                        """
                        insert into asin_platform_fitments(
                            asin,platform_id,platform_name,platform_type,fitment_confidence,
                            fitment_source,fitment_note,verified_status,created_at,updated_at
                        ) values(?,?,?,?,?,'Manufacturer product page + company category normalization',?,'Verified',?,?)
                        """,
                        (
                            asin, pid, platform["platform_name"], platform["platform_type"],
                            "High",
                            platform["notes"], stamp, stamp,
                        ),
                    )
                    platform_fitments_added += 1

        # Existing company vehicles cover K2XX Silverado/Sierra ranges; fitment years remain product-specific.
        silverado = conn.execute("select id from vehicles where id=144 and brand='Chevrolet' and model='Silverado 1500'").fetchone()
        sierra = conn.execute("select id from vehicles where id=145 and brand='GMC' and model='Sierra 1500'").fetchone()
        if not silverado or not sierra:
            raise RuntimeError("Expected company Silverado/Sierra vehicle records not found")
        k2_note = "Mishimoto MMTC-K2-14 manufacturer fitment. V8 scope follows Amazon title; verify 2019 engine/transmission code before purchase."
        vehicle_fitments_added += int(add_vehicle_fitment(conn, "B07NXJC1H7", 144, 2014, 2019, "5.3L / 6.2L V8", "High", "Mishimoto MMTC-K2-14 product page", k2_note, stamp))
        vehicle_fitments_added += int(add_vehicle_fitment(conn, "B07NXJC1H7", 145, 2014, 2019, "5.3L / 6.2L V8", "High", "Mishimoto MMTC-K2-14 product page", k2_note, stamp))

        vehicle_specs = [
            ("Dodge", "Ram 2500", 2003, 2010, "5.9L / 6.7L Cummins", "Truck", "https://www.mishimoto.com/dodge-ram-2003-2009-59-67-cummins-transmission-cooler.html"),
            ("Dodge", "Ram 3500", 2003, 2010, "5.9L / 6.7L Cummins", "Truck", "https://www.mishimoto.com/dodge-ram-2003-2009-59-67-cummins-transmission-cooler.html"),
            ("Ram", "2500", 2011, 2012, "6.7L Cummins", "Truck", "https://www.mishimoto.com/fits/dodge/ram-2500/2010/p/MMTC-RAM-10/dodge-ram-2500-3500-67l-cummins-transmission-cooler-2010-2012.html"),
            ("Ram", "3500", 2011, 2012, "6.7L Cummins", "Truck", "https://www.mishimoto.com/fits/dodge/ram-2500/2010/p/MMTC-RAM-10/dodge-ram-2500-3500-67l-cummins-transmission-cooler-2010-2012.html"),
            ("Ford", "F-350 Super Duty", 1999, 2003, "7.3L Power Stroke", "Truck", "https://www.mishimoto.com/ford-7-3l-powerstroke-transmission-cooler-99-03.html"),
            ("Ford", "F-450 Super Duty", 1999, 2003, "7.3L Power Stroke", "Truck", "https://www.mishimoto.com/ford-7-3l-powerstroke-transmission-cooler-99-03.html"),
        ]
        vids: dict[tuple[str, str], int] = {}
        for spec in vehicle_specs:
            vid, created, alias_count = ensure_vehicle(conn, *spec, stamp)
            vids[(spec[0], spec[1])] = vid
            created_vehicles += int(created)
            aliases_added += alias_count

        for model in ("Ram 2500", "Ram 3500"):
            vehicle_fitments_added += int(add_vehicle_fitment(
                conn, "B07HZKB867", vids[("Dodge", model)], 2003, 2009, "5.9L / 6.7L Cummins", "High",
                "Mishimoto MMTC-RAM-03SL product page", "Direct fit; product page covers 2003-2009 Dodge Ram Cummins.", stamp,
            ))
        for model in ("F-350 Super Duty", "F-450 Super Duty"):
            vehicle_fitments_added += int(add_vehicle_fitment(
                conn, "B0711WJ8ZZ", vids[("Ford", model)], 1999, 2003, "7.3L Power Stroke / 4R100", "High",
                "Mishimoto MMTC-F2D-99SL product page", "Manufacturer application; pre-12/08/1998 builds may require additional checking.", stamp,
            ))
        for model in ("Ram 2500", "Ram 3500"):
            vehicle_fitments_added += int(add_vehicle_fitment(
                conn, "B0DBW8QQWM", vids[("Dodge", model)], 2010, 2010, "6.7L Cummins", "High",
                "Mishimoto MMTC-RAM-10 product page", "Dodge taxonomy applies to model year 2010.", stamp,
            ))
        for model in ("2500", "3500"):
            vehicle_fitments_added += int(add_vehicle_fitment(
                conn, "B0DBW8QQWM", vids[("Ram", model)], 2011, 2012, "6.7L Cummins", "High",
                "Mishimoto MMTC-RAM-10 product page", "Ram taxonomy applies from model year 2011.", stamp,
            ))
        for asin, ys, ye, source in [
            ("B0B8K5BXTS", 2013, 2014, "Mishimoto MMTC-RAM-13SL product page"),
            ("B07RQ88H7K", 2013, 2018, "RevMax 68RFE-929AA product page"),
        ]:
            for vid in (201, 202):
                vehicle_fitments_added += int(add_vehicle_fitment(
                    conn, asin, vid, ys, ye, "6.7L Cummins / 68RFE or AS69RC", "High", source,
                    "Direct-fit cooler/bypass scope; confirm transmission code before purchase.", stamp,
                ))

        for name, pid in platform_ids.items():
            related_ids: set[int] = set()
            if name == "GM K2XX 1500 Transmission Cooling": related_ids = {144, 145}
            elif name == "Dodge / Ram Cummins HD Transmission Cooling": related_ids = {
                vids[("Dodge", "Ram 2500")], vids[("Dodge", "Ram 3500")],
                vids[("Ram", "2500")], vids[("Ram", "3500")], 201, 202,
            }
            elif name == "Ford 7.3L Power Stroke / 4R100 Cooling": related_ids = {
                vids[("Ford", "F-350 Super Duty")], vids[("Ford", "F-450 Super Duty")],
            }
            elif name == "Ram 68RFE / AS69RC Transmission Cooling": related_ids = {
                vids[("Dodge", "Ram 2500")], vids[("Dodge", "Ram 3500")],
                vids[("Ram", "2500")], vids[("Ram", "3500")], 201, 202,
            }
            for vid in related_ids:
                if not conn.execute("select id from platform_vehicle_links where platform_id=? and vehicle_id=?", (pid, vid)).fetchone():
                    conn.execute(
                        "insert into platform_vehicle_links(platform_id,vehicle_id,link_note,created_at,updated_at) values(?,?,?,?,?)",
                        (pid, vid, "Cat24 manufacturer-backed cooling-platform link", stamp, stamp),
                    )

        for table in ["category_brand_concentration", "category_seller_concentration", "category_price_band", "category_decision_cache"]:
            conn.execute(f"delete from {table} where category_id=?", (CATEGORY_ID,))
        conn.execute(
            """
            update category_market_library
            set analysis_period='Filtered market sample + secondary segmentation 2026-07-17',
                opportunity_notes=?,updated_at=?
            where id=?
            """,
            (
                "Cat24 已剔除 OE 替换型及燃油/助力转向/液压/摩托车等跨品类样品；保留通用冷却器、车型专用性能升级与热旁通控制件，并按销量重新计算。",
                stamp, CATEGORY_ID,
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    verify = sqlite3.connect(DB)
    verify.row_factory = sqlite3.Row
    rows = [dict(r) for r in verify.execute(
        """
        select market_segment_group,market_segment,count(*) products,
               round(sum(coalesce(market_monthly_sales,monthly_sales,0)),1) monthly_sales,
               round(sum(coalesce(market_monthly_revenue,monthly_revenue,0)),2) monthly_revenue
        from category_related_asin where category_id=?
        group by market_segment_group,market_segment order by monthly_revenue desc
        """, (CATEGORY_ID,)
    )]
    result = {
        "backup": str(backup), "backup_exists": backup.exists(),
        "integrity": verify.execute("pragma integrity_check").fetchone()[0],
        "removed": removed,
        "remaining_samples": verify.execute("select count(*) from category_related_asin where category_id=?", (CATEGORY_ID,)).fetchone()[0],
        "classified_samples": verify.execute("select count(*) from category_related_asin where category_id=? and market_segment is not null", (CATEGORY_ID,)).fetchone()[0],
        "created_platforms": created_platforms,
        "platform_fitments_added": platform_fitments_added,
        "created_vehicles": created_vehicles,
        "vehicle_fitments_added": vehicle_fitments_added,
        "aliases_added": aliases_added,
        "segments": rows,
    }
    verify.close()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
