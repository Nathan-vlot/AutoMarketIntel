from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "production" / "prod.sqlite"
BACKUP_DIR = ROOT / "data" / "production" / "database_backups"
CATEGORY_ID = 6


EXCLUSIONS = {
    "B07MVRV26K": "Cross-category throttle-body spacer",
    "B09Q28LZHK": "Off-category construction-equipment precleaner",
    "B09SPS5TNX": "Off-category Tesla exterior/cabin intake grille",
    "B09YRPZ9NW": "OE-equivalent intake duct cover",
    "B0C6TG54Q9": "Off-category motorcycle intake",
    "B0C73ZXLK4": "Off-category hybrid-battery cooling filter",
    "B0C74CBRKW": "Off-category motorcycle ram-air duct",
    "B0CCL7HCXT": "Off-category agricultural-equipment air filter",
    "B0CGRWYPXM": "Off-category cosmetic window louver",
    "B0D1XKGQSF": "Off-category powersports intake-screen accessory",
    "B0DFCMJKZY": "Off-category hybrid-battery cooling filter",
    "B0DG57JWDH": "OE-equivalent intake/filter-box cover",
    "B0DGG8677B": "Off-category Tesla exterior/cabin intake grille",
    "B0DNQRGKMC": "Off-category Tesla exterior/cabin intake grille",
    "B0DPVK8ZPQ": "OE-equivalent air-cleaner resonator chamber",
    "B0F9WQ8BQS": "Off-category powersports intake-grille accessory",
    "B0FRXGVSV5": "Off-category powersports clutch-intake cover",
    "B0G1X8WNX5": "Off-category motorcycle air-cleaner rain sock",
    "B0GWM7RN37": "Off-category ventilated-seat intake filter",
}


SPECIAL_SEGMENTS = {
    "B001S21LJ8": "进气管路与防护附件",
    "B07T8B5MP3": "车型专用汽油皮卡/SUV进气套件",
    "B0D5YQKHDH": "通用高流量滤芯/呼吸器",
    "B0F1TKK5BB": "通用高流量滤芯/呼吸器",
    "B0CJ2NK9T1": "通用冷进气管路/套件",
}


def classify(title: str, asin: str) -> str:
    if asin in SPECIAL_SEGMENTS:
        return SPECIAL_SEGMENTS[asin]
    text = title.lower()
    if any(key in text for key in ("monster-ram", "intake elbow", "resonator cover plate")):
        return "柴油进气歧管/进气角升级"
    if any(key in text for key in (
        "coupler", "heat shield", "pre-filter", "prefilter", "velocity stack", "turbo inlet guard",
        "protective cover", "filter cover", "filter screen", "scoop filter", "protective air intake",
        "heat shield wrap", "turbo guard",
    )):
        return "进气管路与防护附件"
    if any(key in text for key in ("diesel", "power stroke", "powerstroke", "cummins", "duramax")):
        return "车型专用柴油进气升级"
    if any(key in text for key in (
        "silverado", "sierra", "f-150", "f150", "tundra", "tacoma", "ram 1500", "ram 2500",
        "hummer", "tahoe", "suburban", "yukon", "land cruiser", "expedition", "escalade", "sequoia",
    )):
        return "车型专用汽油皮卡/SUV进气套件"
    if any(key in text for key in (
        "challenger", "charger", "chrysler", "civic", "cr-v", "rsx", "bmw", "cruze", "focus",
        "wrangler", "gladiator",
    )):
        return "车型专用轿车/越野车进气套件"
    if ("universal" in text or "76mm" in text or "3 inch" in text or "3“" in text or "3''" in text) and any(
        key in text for key in ("pipe", "kit", "induction", "hose", "tube")
    ):
        return "通用冷进气管路/套件"
    if any(key in text for key in (
        "replacement filter", "air filter intake", "air intake filter", "cold air intake filter",
        "cone air filter", "clamp-on air intake filter", "high-flow air filter", "high flow closed-top",
        "cold air breather filter", "mini air intake filter", "cold clean air intake filter",
    )):
        return "通用高流量滤芯/呼吸器"
    return ""


GROUPS = {
    "车型专用汽油皮卡/SUV进气套件": "车型专用完整套件",
    "车型专用柴油进气升级": "车型专用完整套件",
    "车型专用轿车/越野车进气套件": "车型专用完整套件",
    "通用冷进气管路/套件": "通用进气改装",
    "通用高流量滤芯/呼吸器": "通用进气改装",
    "进气管路与防护附件": "进气附件",
    "柴油进气歧管/进气角升级": "柴油进气附件",
}


PLATFORM_DEFS = {
    "Universal Performance Air Intake": (
        "Air Intake Platform", "Multi-brand", "Universal performance intake", "1-5 inch inlet / cone filter / induction tube",
        "Universal intake filter, pipe and accessory", None, None,
        "Custom cars and trucks; inlet diameter, MAF provision, breather ports and mounting must be checked",
    ),
    "GM Full-Size Truck / SUV Performance Intake": (
        "Air Intake Platform", "General Motors", "GM full-size truck and SUV intake", "GMT400 / GMT800 / GMT900 / K2XX / T1XX",
        "Vehicle-specific cold-air intake", 1996, 2026,
        "Chevrolet Silverado/Suburban/Tahoe; GMC Sierra/Yukon; Cadillac Escalade",
    ),
    "Ford Truck Performance Intake": (
        "Air Intake Platform", "Ford Motor Company", "Ford truck intake", "F-Series / Expedition / Super Duty",
        "Vehicle-specific cold-air intake", 1997, 2026,
        "Ford F-150, Expedition and F-Series Super Duty",
    ),
    "Ford Focus Performance Intake": (
        "Air Intake Platform", "Ford Motor Company", "Ford Focus performance intake", "Focus / Focus ST / Focus RS",
        "Vehicle-specific performance intake", 2009, 2018,
        "Ford Focus; seller title claims RS/ST/MK3 applicability, but exact engine and trim must be checked",
    ),
    "Toyota Truck / SUV Performance Intake": (
        "Air Intake Platform", "Toyota", "Toyota truck and SUV intake", "Tacoma / Tundra / Sequoia / Land Cruiser",
        "Vehicle-specific cold-air intake", 2012, 2026,
        "Toyota Tacoma, Tundra, Sequoia and Land Cruiser",
    ),
    "Stellantis Performance Air Intake": (
        "Air Intake Platform", "Chrysler / Dodge / Jeep / Ram", "Stellantis performance intake", "LX / LD / DT / DJ / JL / JT",
        "Vehicle-specific cold-air intake", 2011, 2026,
        "Chrysler 300; Dodge Challenger/Charger; Jeep Wrangler/Gladiator; Ram trucks",
    ),
    "Ford 7.3L Power Stroke": (
        "Engine Platform", "Ford Motor Company", "Navistar T444E / Ford Power Stroke", "7.3L Power Stroke",
        "Diesel engine air intake", 1999, 2003, "Ford F-250/F-350/F-450 Super Duty",
    ),
    "GM Duramax 6.6L LML": (
        "Engine Platform", "General Motors / Isuzu", "Duramax", "LML 6.6L",
        "Diesel intake and resonator-delete accessory", 2011, 2016, "Chevrolet Silverado HD and GMC Sierra HD",
    ),
    "Cummins 5.9L Ram HD": (
        "Engine Platform", "Cummins / Dodge", "B-series ISB", "5.9L Cummins",
        "Diesel intake elbow and cold-air intake", 1998, 2007, "Dodge Ram 2500/3500",
    ),
    "BMW N54": (
        "Engine Platform", "BMW", "N54 inline-six", "N54 3.0L twin-turbo",
        "Performance cold-air intake", 2007, 2010, "BMW 135i and 335i",
    ),
}


GM_FULLSIZE = {
    "B07GZDPNJQ", "B07PJRXQ3J", "B07T8B5MP3", "B082VH33Y4", "B083Q3P87S", "B09YPZMVNH",
    "B0BLV8B35K", "B0BTVMQKZQ", "B0DQM169NX", "B0DVGLW8W5", "B0DVH2N8NN", "B0DZXSR7T9",
    "B0FC4S58VN", "B0FNW1RMDH", "B0F18MNTCB", "B0FCRVVHR9",
}
FORD_TRUCK = {
    "B07R5PLWX8", "B09S3Y6YY2", "B09XB2M5BN", "B09YMH13FS", "B0BJMXC7H5", "B0BMPZSQVT",
    "B0CXDFC8PJ", "B0DZXSDPV8", "B0F5PMRGP3",
}
TOYOTA_TRUCK = {"B083Q2R21T", "B08667PZBT", "B0DHVZFX4S", "B0FC4D2NV1", "B0FLDDMWL5"}
STELLANTIS = {
    "B007ISGIOE", "B08CXMCG76", "B08LDVVPSK", "B09XLN3YSL", "B0DNF4PG49", "B0DSP6CHN2",
    "B0DVH5V6BV", "B0F5WKF4V5", "B0FWRQTGX3",
}


def stamp() -> str:
    return datetime.now().isoformat(timespec="seconds")


def normalized(value: str) -> str:
    return "".join(ch.lower() for ch in value if ch.isalnum())


def backup() -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"prod-before-cat04-air-intake-normalization-{datetime.now():%Y%m%d-%H%M%S}.sqlite"
    with sqlite3.connect(DB) as source, sqlite3.connect(target) as destination:
        source.backup(destination)
    return target


def ensure_platform(conn: sqlite3.Connection, name: str, values: tuple, now: str) -> tuple[int, bool]:
    for row in conn.execute("select id,platform_name from platforms"):
        if normalized(row["platform_name"]) == normalized(name):
            return int(row["id"]), False
    cur = conn.execute(
        """
        insert into platforms(
            platform_type,platform_name,manufacturer,platform_family,platform_codes,system_type,
            year_start,year_end,representative_vehicles,notes,platform_description,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            values[0], name, values[1], values[2], values[3], values[4], values[5], values[6], values[7],
            "Cat04 normalized platform; exact fitment remains ASIN-specific.",
            f"{name}。用于 Cat04 进气产品归类，具体车型、年份、发动机、MAF 和接口尺寸仍以单品适配为准。",
            now, now,
        ),
    )
    return int(cur.lastrowid), True


def ensure_vehicle(conn: sqlite3.Connection, key: str, spec: tuple, now: str) -> tuple[int, bool, int]:
    brand, model, ys, ye, engine, source = spec
    row = conn.execute(
        """
        select id from vehicles where lower(brand)=lower(?) and lower(model)=lower(?)
          and coalesce(year_start,0)=? and coalesce(year_end,9999)=? and lower(coalesce(engine_code,''))=lower(?)
        limit 1
        """, (brand, model, ys, ye, engine),
    ).fetchone()
    created = False
    if row:
        vid = int(row["id"])
    else:
        cur = conn.execute(
            """
            insert into vehicles(
                brand,model,year_start,year_end,engine_code,vehicle_type,notes,fitment_object_type,
                created_at,updated_at,source_url
            ) values(?,?,?,?,?,'Automotive',?,'Vehicle Specific',?,?,?)
            """,
            (brand, model, ys, ye, engine, "Cat04 direct-fit record; company parc reference and product evidence checked.", now, now, source),
        )
        vid = int(cur.lastrowid)
        created = True
    alias = f"{brand} {model}"
    alias_added = 0
    if not conn.execute(
        "select id from vehicle_alias where lower(alias_name)=lower(?) and lower(standard_make)=lower(?) and lower(standard_model)=lower(?)",
        (alias, brand, model),
    ).fetchone():
        conn.execute(
            "insert into vehicle_alias(alias_name,standard_make,standard_model,alias_type,confidence,note,created_at,updated_at) values(?,?,?,'make_model',0.98,?,?,?)",
            (alias, brand, model, "Cat04 air-intake direct-fit normalization", now, now),
        )
        alias_added = 1
    return vid, created, alias_added


def add_fitment(conn: sqlite3.Connection, asin: str, vid: int, ys: int, ye: int, engine: str, source: str, note: str, now: str) -> bool:
    v = conn.execute("select * from vehicles where id=?", (vid,)).fetchone()
    row = conn.execute(
        "select id from asin_fitments where upper(asin)=? and vehicle_id=? and year_start=? and year_end=?",
        (asin, vid, ys, ye),
    ).fetchone()
    if row:
        conn.execute(
            """
            update asin_fitments set brand=?,model=?,generation=?,chassis_code=?,engine_code=?,
                fitment_confidence='High',fitment_source=?,fitment_note=?,verified_status='Verified',updated_at=? where id=?
            """,
            (v["brand"], v["model"], v["generation"], v["chassis_code"], engine, source, note, now, row["id"]),
        )
        return False
    conn.execute(
        """
        insert into asin_fitments(
            asin,vehicle_id,brand,model,generation,chassis_code,year_start,year_end,engine_code,trim,
            fitment_confidence,fitment_source,fitment_note,verified_status,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,'','High',?,?,'Verified',?,?)
        """,
        (asin, vid, v["brand"], v["model"], v["generation"], v["chassis_code"], ys, ye, engine, source, note, now, now),
    )
    return True


def main() -> None:
    backup_path = backup()
    now = stamp()
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    created_platforms: list[str] = []
    created_vehicles = aliases_added = vehicle_fitments_added = platform_fitments_added = removed = 0
    try:
        conn.execute("begin immediate")
        category = conn.execute("select id,category_code from category_market_library where id=?", (CATEGORY_ID,)).fetchone()
        if not category or str(category["category_code"]).lower() != "cat04":
            raise RuntimeError("Cat04 category guard failed")
        rows = conn.execute("select asin,product_title from category_related_asin where category_id=?", (CATEGORY_ID,)).fetchall()
        if len(rows) != 100:
            raise RuntimeError(f"Cat04 sample pool changed before write: expected 100, found {len(rows)}")
        actual = {str(r["asin"]).upper() for r in rows}
        missing_exclusions = set(EXCLUSIONS) - actual
        if missing_exclusions:
            raise RuntimeError(f"Reviewed exclusions missing: {sorted(missing_exclusions)}")
        assignments: dict[str, str] = {}
        for row in rows:
            asin = str(row["asin"]).upper()
            if asin in EXCLUSIONS:
                continue
            segment = classify(str(row["product_title"] or ""), asin)
            if not segment:
                raise RuntimeError(f"Unclassified Cat04 sample: {asin} {row['product_title']}")
            assignments[asin] = segment

        for asin, reason in EXCLUSIONS.items():
            if not conn.execute("select 1 from category_excluded_asin where category_id=? and upper(asin)=?", (CATEGORY_ID, asin)).fetchone():
                conn.execute(
                    "insert into category_excluded_asin(category_id,asin,reason,created_at) values(?,?,?,?)",
                    (CATEGORY_ID, asin, f"cat04_normalization:{reason}", now),
                )
            removed += conn.execute("delete from category_related_asin where category_id=? and upper(asin)=?", (CATEGORY_ID, asin)).rowcount
            conn.execute("delete from asin_fitments where upper(asin)=?", (asin,))
            conn.execute("delete from asin_platform_fitments where upper(asin)=?", (asin,))

        for asin, segment in assignments.items():
            conn.execute(
                """
                update category_related_asin set market_segment_group=?,market_segment=?,classification_confidence='High',
                    classification_reason=?,classified_at=? where category_id=? and upper(asin)=?
                """,
                (
                    GROUPS[segment], segment,
                    "Cat04 normalized by complete-kit/component form, universal/direct-fit scope, vehicle class and diesel/gasoline application; cross-category and OE-equivalent samples removed.",
                    now, CATEGORY_ID, asin,
                ),
            )

        platform_ids: dict[str, int] = {}
        for name, values in PLATFORM_DEFS.items():
            if name == "Universal Performance Air Intake":
                continue
            pid, created = ensure_platform(conn, name, values, now)
            platform_ids[name] = pid
            if created:
                created_platforms.append(name)
        existing_names = {r["platform_name"]: int(r["id"]) for r in conn.execute("select id,platform_name from platforms")}

        platform_asins = {
            "GM Full-Size Truck / SUV Performance Intake": GM_FULLSIZE & set(assignments),
            "Ford Truck Performance Intake": FORD_TRUCK & set(assignments),
            "Ford Focus Performance Intake": {"B0CWGSVSKS"},
            "Toyota Truck / SUV Performance Intake": TOYOTA_TRUCK & set(assignments),
            "Stellantis Performance Air Intake": STELLANTIS & set(assignments),
            "Ford 7.3L Power Stroke": {"B09XB2M5BN", "B0CXDFC8PJ"},
            "GM Duramax 6.6L LML": {"B0F18MNTCB", "B0FCRVVHR9"},
            "Cummins 5.9L Ram HD": {"B08CXMCG76"},
            "BMW N54": {"B0G3X2VKCY"},
            "Ford Power Stroke 6.7L": {"B09S3Y6YY2", "B09YMH13FS"},
            "Cummins 6.7L Ram HD": {"B09XLN3YSL"},
            "GM 1.4L Ecotec Turbo": {"B0GF6QJG9M"},
            "Honda / Acura K-series": {"B0DSVMJ3SM"},
            "Ford Coyote 5.0L": {"B07R5PLWX8"},
            "Ford Modular V8 (4.6L / 5.4L)": {"B0BMPZSQVT"},
            "Chrysler Pentastar 3.6L": {"B0FWRQTGX3"},
        }
        # A specific vehicle/engine platform is more useful than a simultaneous
        # generic label. Keep Universal only for ASINs without a narrower scope.
        for name, asins in platform_asins.items():
            pid = platform_ids.get(name) or existing_names.get(name)
            if not pid:
                raise RuntimeError(f"Required platform not found: {name}")
            platform = conn.execute("select * from platforms where id=?", (pid,)).fetchone()
            for asin in sorted(asins & set(assignments)):
                if not conn.execute("select id from asin_platform_fitments where upper(asin)=? and platform_id=?", (asin, pid)).fetchone():
                    conn.execute(
                        """
                        insert into asin_platform_fitments(
                            asin,platform_id,platform_name,platform_type,fitment_confidence,fitment_source,
                            fitment_note,verified_status,created_at,updated_at
                        ) values(?,?,?,?,?,'Manufacturer/Amazon title + company taxonomy',?,'Verified',?,?)
                        """,
                        (asin, pid, platform["platform_name"], platform["platform_type"], "High", platform["notes"], now, now),
                    )
                    platform_fitments_added += 1
        conn.execute("delete from asin_platform_fitments where asin in (select asin from category_related_asin where category_id=?) and platform_id is null", (CATEGORY_ID,))

        vehicle_specs = {
            "ford_f250_73": ("Ford", "F-250 Super Duty", 1999, 2003, "7.3L Power Stroke", "https://www.knfilters.com/"),
            "ford_f250_67a": ("Ford", "F-250 Super Duty", 2011, 2016, "6.7L Power Stroke", "https://www.roughcountry.com/cold-air-intakes"),
            "ford_f350_67a": ("Ford", "F-350 Super Duty", 2011, 2016, "6.7L Power Stroke", "https://www.roughcountry.com/cold-air-intakes"),
            "ford_f250_67b": ("Ford", "F-250 Super Duty", 2017, 2019, "6.7L Power Stroke", "https://www.roughcountry.com/gm-cold-air-intake-10490c.html"),
            "ford_f350_67b": ("Ford", "F-350 Super Duty", 2017, 2019, "6.7L Power Stroke", "https://www.roughcountry.com/gm-cold-air-intake-10490c.html"),
            "dodge_2500_59": ("Dodge", "Ram 2500", 1998, 2002, "5.9L Cummins", "Amazon product title B08CXMCG76"),
            "dodge_3500_59": ("Dodge", "Ram 3500", 1998, 2002, "5.9L Cummins", "Amazon product title B08CXMCG76"),
            "dodge_1500_0208": ("Dodge", "Ram 1500", 2002, 2008, "", "Amazon product title B0DSP6CHN2"),
            "dodge_2500_0208": ("Dodge", "Ram 2500", 2002, 2008, "", "Amazon product title B0DSP6CHN2"),
            "tundra_57": ("Toyota", "Tundra", 2012, 2021, "5.7L V8", "https://www.roughcountry.com/cold-air-intakes"),
            "sequoia_57": ("Toyota", "Sequoia", 2012, 2021, "5.7L V8", "https://www.knfilters.com/"),
            "land_cruiser_24": ("Toyota", "Land Cruiser", 2024, 2026, "2.4L Turbo i-FORCE MAX", "https://pressroom.toyota.com/2024-toyota-land-cruiser-returns-to-its-origin/"),
            "honda_crv": ("Honda", "CR-V", 2002, 2004, "2.4L I4", "Amazon product title B0DSVMJ3SM"),
            "acura_rsx": ("Acura", "RSX", 2002, 2006, "2.0L K-series I4", "Amazon product title B0DSVMJ3SM"),
            "bmw_335": ("BMW", "335i", 2007, 2010, "3.0L N54 twin-turbo", "Amazon product title B0G3X2VKCY"),
            "bmw_135": ("BMW", "135i", 2008, 2010, "3.0L N54 twin-turbo", "Amazon product title B0G3X2VKCY"),
            "cruze_14t": ("Chevrolet", "Cruze", 2011, 2015, "1.4L Turbo", "Amazon product title B0GF6QJG9M"),
            "ford_focus_0918": ("Ford", "Focus", 2009, 2018, "", "Company vehicle library + Amazon product title B0CWGSVSKS"),
            "chrysler_300": ("Chrysler", "300", 2011, 2023, "", "Amazon/K&N product title"),
            "chev_2500_lml": ("Chevrolet", "Silverado 2500 HD", 2011, 2016, "6.6L Duramax LML", "Amazon product title B0F18MNTCB"),
            "chev_3500_lml": ("Chevrolet", "Silverado 3500 HD", 2011, 2016, "6.6L Duramax LML", "Amazon product title B0F18MNTCB"),
            "gmc_2500_lml": ("GMC", "Sierra 2500 HD", 2011, 2016, "6.6L Duramax LML", "Amazon product title B0F18MNTCB"),
            "gmc_3500_lml": ("GMC", "Sierra 3500 HD", 2011, 2016, "6.6L Duramax LML", "Amazon product title B0F18MNTCB"),
            "chev_2500_2025": ("Chevrolet", "Silverado 2500 HD", 2020, 2025, "", "Amazon/K&N product title B0FC4S58VN"),
            "chev_3500_2025": ("Chevrolet", "Silverado 3500 HD", 2020, 2025, "", "Amazon/K&N product title B0FC4S58VN"),
            "gmc_2500_2025": ("GMC", "Sierra 2500 HD", 2020, 2025, "", "Amazon/K&N product title B0FC4S58VN"),
            "gmc_3500_2025": ("GMC", "Sierra 3500 HD", 2020, 2025, "", "Amazon/K&N product title B0FC4S58VN"),
        }
        vids: dict[str, int] = {}
        for key, spec in vehicle_specs.items():
            vid, created, alias_count = ensure_vehicle(conn, key, spec, now)
            vids[key] = vid
            created_vehicles += int(created)
            aliases_added += alias_count

        fitments: list[tuple[str, int, int, int, str, str, str]] = []
        def add(asin: str, vid: int, ys: int, ye: int, engine: str, source: str = "Amazon title + company vehicle library", note: str = "Direct-fit scope; verify trim, MAF and emissions configuration before purchase") -> None:
            fitments.append((asin, vid, ys, ye, engine, source, note))

        for vid in (144, 145): add("B07PJRXQ3J", vid, 2014, 2018, "5.3L / 6.2L V8", "Rough Country 10551 product range")
        add("B07R5PLWX8", 43, 2015, 2020, "5.0L Coyote V8", "Rough Country 10555 product range")
        add("B083Q2R21T", vids["tundra_57"], 2012, 2021, "5.7L V8", "Rough Country 10546 product range")
        for vid in (144, 145): add("B083Q3P87S", vid, 2009, 2013, "4.8L / 5.3L / 6.0L / 6.2L", "Rough Country 10543 product range")
        add("B08667PZBT", 51, 2016, 2023, "3.5L V6", "Rough Country 10547 product range")
        for key in ("dodge_2500_59", "dodge_3500_59"): add("B08CXMCG76", vids[key], 1998, 2002, "5.9L Cummins")
        add("B08LDVVPSK", 87, 2018, 2024, "3.6L Pentastar V6", "Rough Country 10479 product range")
        add("B08LDVVPSK", 81, 2020, 2024, "3.6L Pentastar V6", "Rough Country 10479 product range")
        for key in ("ford_f250_67a", "ford_f350_67a"): add("B09S3Y6YY2", vids[key], 2011, 2016, "6.7L Power Stroke", "Rough Country 10476 product range")
        for asin in ("B09XB2M5BN", "B0CXDFC8PJ"):
            for vid in (vids["ford_f250_73"], 209, 210): add(asin, vid, 1999, 2003, "7.3L Power Stroke")
        for vid in (203, 204): add("B09XLN3YSL", vid, 2019, 2024, "6.7L Cummins", "Banks 42799 official installation guide", "Pickup only; excludes Cab and Chassis")
        for key in ("ford_f250_67b", "ford_f350_67b"): add("B09YMH13FS", vids[key], 2017, 2019, "6.7L Power Stroke", "Rough Country 10490 official fitment")
        add("B0BJMXC7H5", 118, 2015, 2026, "", "K&N 77-2617KC title")
        add("B0BJMXC7H5", 119, 2015, 2024, "", "K&N 77-2617KC title")
        add("B0BJMXC7H5", 69, 2025, 2026, "", "K&N 77-2617KC title")
        add("B0DHVZFX4S", 52, 2024, 2026, "2.4L Turbo", "K&N 77-9043KP official installation guide")
        add("B0DHVZFX4S", vids["land_cruiser_24"], 2024, 2026, "2.4L Turbo i-FORCE MAX", "K&N 77-9043KP + Toyota official model source")
        add("B0DNF4PG49", 61, 2025, 2026, "3.0L Hurricane twin-turbo", "K&N 50-1598 dyno/title")
        for key in ("dodge_1500_0208", "dodge_2500_0208"): add("B0DSP6CHN2", vids[key], 2002, 2008, "")
        add("B0DSPL1NHS", 195, 2003, 2009, "6.0L / 6.2L V8")
        add("B0DSVMJ3SM", vids["honda_crv"], 2002, 2004, "2.4L I4")
        add("B0DSVMJ3SM", vids["acura_rsx"], 2002, 2006, "2.0L K-series I4")
        for asin, years, ids, engine, source in [
            ("B0DVGLW8W5", (2019, 2026), (57, 74), "5.3L / 6.2L V8", "K&N 50-3110 official instructions"),
            ("B0DVGLW8W5", (2021, 2026), (168, 165, 166, 167), "5.3L / 6.2L V8", "K&N 50-3110 official instructions"),
            ("B0DVH2N8NN", (2014, 2020), (144, 145, 149, 146, 147, 148), "5.3L / 6.2L V8", "K&N 50-3082 title"),
            ("B0DZXSR7T9", (2009, 2014), (144, 145, 149, 146, 147, 148), "V8 gasoline", "K&N 50-3070 title"),
        ]:
            for vid in ids: add(asin, vid, years[0], years[1], engine, source)
        add("B0DVH5V6BV", 61, 2019, 2026, "5.7L HEMI V8", "K&N 50-1578 official product page")
        add("B0DZXSDPV8", 118, 2015, 2025, "", "K&N 50-2591 title")
        for asin in ("B007ISGIOE", "B0F5WKF4V5"):
            add(asin, vids["chrysler_300"], 2011, 2023, "", "K&N product title")
            add(asin, 97, 2011, 2023, "", "K&N product title")
            add(asin, 96, 2012, 2023, "", "K&N product title")
        for vid in (vids["tundra_57"], vids["sequoia_57"]): add("B0FC4D2NV1", vid, 2012, 2021, "5.7L V8", "K&N 50-9036 title")
        for key in ("chev_2500_2025", "chev_3500_2025", "gmc_2500_2025", "gmc_3500_2025"): add("B0FC4S58VN", vids[key], 2020, 2025, "", "K&N 50-3103 title")
        for vid in (97, 96): add("B0FWRQTGX3", vid, 2011 if vid == 97 else 2012, 2023, "3.6L Pentastar V6")
        add("B0G3X2VKCY", vids["bmw_335"], 2007, 2010, "3.0L N54 twin-turbo")
        add("B0G3X2VKCY", vids["bmw_135"], 2008, 2010, "3.0L N54 twin-turbo")
        add("B0GF6QJG9M", vids["cruze_14t"], 2011, 2015, "1.4L Turbo")
        add(
            "B0CWGSVSKS", vids["ford_focus_0918"], 2009, 2018, "RS/ST claimed; exact engine unverified",
            "Company vehicle library + Amazon product title",
            "Medium-confidence candidate: seller title combines 2009-2018 with RS/ST/MK3; confirm model year, trim, engine and inlet diameter before purchase",
        )
        for asin in ("B0F18MNTCB", "B0FCRVVHR9"):
            for key in ("chev_2500_lml", "chev_3500_lml", "gmc_2500_lml", "gmc_3500_lml"): add(asin, vids[key], 2011, 2016, "6.6L Duramax LML")

        for item in fitments:
            vehicle_fitments_added += int(add_fitment(conn, *item, now))

        for table in ("category_brand_concentration", "category_seller_concentration", "category_price_band", "category_decision_cache"):
            conn.execute(f"delete from {table} where category_id=?", (CATEGORY_ID,))
        conn.execute(
            """
            update category_market_library set analysis_period='Filtered market sample + secondary segmentation 2026-07-17',
                opportunity_notes=?,updated_at=? where id=?
            """,
            (
                "Cat04 已剔除跨品类、摩托/农机/电池与 OE 外壳类噪声；市场按车型专用完整套件、通用进气改装、进气附件和柴油进气附件分层，并完成平台与明确车型适配。",
                now, CATEGORY_ID,
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    check = sqlite3.connect(DB)
    check.row_factory = sqlite3.Row
    result = {
        "backup": str(backup_path), "backup_exists": backup_path.exists(),
        "integrity": check.execute("pragma integrity_check").fetchone()[0],
        "removed": removed,
        "remaining_samples": check.execute("select count(*) from category_related_asin where category_id=?", (CATEGORY_ID,)).fetchone()[0],
        "classified_samples": check.execute("select count(*) from category_related_asin where category_id=? and market_segment is not null", (CATEGORY_ID,)).fetchone()[0],
        "created_platforms": created_platforms, "platform_fitments_added": platform_fitments_added,
        "created_vehicles": created_vehicles, "vehicle_fitments_added": vehicle_fitments_added, "aliases_added": aliases_added,
        "segments": [dict(r) for r in check.execute(
            """
            select market_segment_group,market_segment,count(*) products,
                   round(sum(coalesce(market_monthly_sales,monthly_sales,0)),1) monthly_sales,
                   round(sum(coalesce(market_monthly_revenue,monthly_revenue,0)),2) monthly_revenue
            from category_related_asin where category_id=? group by market_segment_group,market_segment order by monthly_revenue desc
            """, (CATEGORY_ID,)
        )],
    }
    check.close()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
