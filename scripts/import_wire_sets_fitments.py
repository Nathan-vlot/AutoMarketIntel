from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "production" / "prod.sqlite"
BACKUP_DIR = DB_PATH.parent / "database_backups"
CATEGORY_ID = 5
SOURCE_FILE = "US-Market-Wire_Sets-Last-30-days-400322.xlsx"
GM_9748UU_URL = "https://parts.chevrolet.com/product/acdelco-gold-spark-plug-wire-set-19297035"
GM_19431551_URL = "https://parts.chevrolet.com/product/gm-genuine-parts-sparkplug-wire-kit-19431551"
GM_GEN2_CATALOG_URL = "https://media.gm.com/content/dam/Media/images/US/Events/AutoShows/2013/SEMA/PerfParts/PerfPartsCatalog/ChevroletPerfPartsCatalog.pdf"


EXCLUDED_ASINS = {"B09NMK4Q15", "B000S2QVYE", "B0FCM5TK1T"}

HEI_GM_ASINS = {
    "B06XC2ZX63", "B088LJ4QF6", "B0DQBMWT1V", "B08FDK8D3J", "B07DQCCJMP",
    "B0B28C17PY", "B0CNH4LLK1", "B095KJJDTW", "B08FJ2779D", "B07WR9JTTQ",
}

LS_ENGINE_ASINS = {
    "B076G82DX3", "B00FG2N0AY", "B00FG2MZXM", "B0DZ28M26J", "B0DLN46H5Q",
    "B06XC1Z6VF", "B0CM8XZB28", "B0CJRFZVFS", "B0DKQTTPB2", "B0C4QY2P5L",
    "B0BDLH6VG2", "B0FBWN33ST", "B0CKM53XMQ", "B0G489QLKY", "B0C2HNB1MN",
    "B0125LJJFS", "B0FRS4J7MC", "B0C1RTTPJM", "B0DK89GWBQ", "B0DHZRL37Y",
    "B0DJGP2FBH",
}

GM_COIL_NEAR_PLUG_ASINS = LS_ENGINE_ASINS | {
    "B0DY7BCXQ9", "B0F8HGHK94", "B0BN7LQRDM",
}

LT_GEN5_ASINS = {
    "B0DZ28M26J", "B0DLN46H5Q", "B0CJRFZVFS", "B0FBWN33ST", "B0FRS4J7MC",
    "B0C2HNB1MN", "B0DY7BCXQ9", "B0F8HGHK94", "B0BN7LQRDM",
}

OPTISPARK_ASINS = {"B06XBYMYNZ"}

TOOL_ASINS = {"B07K2VG6XY", "B0CW66RQSF"}


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma foreign_keys=on")
    conn.execute("pragma busy_timeout=30000")
    return conn


def rows(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict]:
    return [dict(row) for row in conn.execute(sql, params)]


def create_backup() -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup = BACKUP_DIR / f"prod_before_wire_sets_fitments_{datetime.now():%Y%m%d_%H%M%S}.sqlite"
    with connect(DB_PATH) as source, sqlite3.connect(backup) as destination:
        source.backup(destination)
    with sqlite3.connect(backup) as check:
        result = check.execute("pragma integrity_check").fetchone()[0]
        if result != "ok":
            raise RuntimeError(f"Backup integrity check failed: {result}")
    return backup


def classify_sample(asin: str, brand: str, title: str) -> tuple[str, str, str, str]:
    text = f"{brand} {title}".upper()
    if asin in TOOL_ASINS or "CRIMPER" in text or "SOLID COPPER CORE" in text and "1M" in text:
        return "点火线工具/通用耗材", "No vehicle/platform fitment", "High", "工具或按长度销售的通用材料，不建立车型适配。"
    if re.search(r"MARINE|OUTBOARD|EVINRUDE|JOHNSON|\bOMC\b|MERCURY|MARINER|QUICKSILVER", text):
        return "船机点火线", "Marine ignition lead", "High", "标题明确为船外机或船机点火线。"
    if re.search(r"KOHLER|JOHN DEERE|TRACTOR|FARMALL|CASE-IH|CASE IH|POLARIS|MULE PRO|KAWASAKI", text):
        return "农机/园林/动力运动", "Small engine / tractor / powersports ignition", "High", "标题明确为农机、园林机械或动力运动设备。"
    if asin in OPTISPARK_ASINS:
        return "GM Gen II LT点火线", "GM LT Engine", "High", "标题明确为1992-1997 LT1/LT4；归入LT主平台，代际边界保留在适配备注。"
    if asin in GM_COIL_NEAR_PLUG_ASINS:
        return "GM LS/LT短点火线", "GM V8 Coil-Near-Plug Ignition (LS/LT)", "High", "标题、OE编号或已导入资料明确指向GM LS/LT短点火线接口。"
    if asin in HEI_GM_ASINS:
        return "GM SBC/BBC HEI长点火线", "HEI（High Energy Ignition）", "High", "标题明确包含Chevrolet/GM SBC、BBC与HEI接口。"
    if re.search(r"FORD|MUSTANG|F-?150|F-?250|F-?350|RANGER|EXPLORER|DODGE|JEEP|CHRYSLER", text):
        return "其他美系车型专用线组", "Vehicle-specific domestic ignition", "Medium", "标题提供美系车型或发动机范围，但未建立通用平台继承。"
    if re.search(r"NISSAN|INFINITI|TOYOTA|LEXUS|HONDA|CIVIC|SUBARU|SAAB|VOLKSWAGEN|\bVW\b|HYUNDAI|KIA", text):
        return "日系/韩系/欧系车型专用线组", "Vehicle-specific import application", "Medium", "标题提供进口品牌车型或发动机范围。"
    if re.search(r"CHEV|GMC|CADILLAC|ACDELCO|GM GENUINE|BUICK|PONTIAC|HUMMER", text):
        return "其他GM车型专用线组", "Exact OE/application lookup required", "Medium", "GM/ACDelco车型或零件号型产品，未自动继承LS/LT平台。"
    if re.search(r"UNIVERSAL|MSD|ACCEL|TAYLOR|PERFORMANCE|RACING", text):
        return "通用高性能线组", "Universal / custom-length wire set", "Low", "标题偏通用或改装型，需核对线长、胶帽角度与分电器端子。"
    return "待核验/零件号型线组", "Exact OE/application lookup required", "Low", "仅凭市场标题不足以确认发动机平台或车型。"


def ensure_optispark_platform(conn: sqlite3.Connection, now: str) -> int:
    found = conn.execute(
        "select id from platforms where lower(platform_name)=lower(?) limit 1",
        ("GM LT Engine",),
    ).fetchone()
    if found:
        return int(found["id"])
    conn.execute(
        """
        insert into platforms(
            platform_type,platform_name,manufacturer,platform_family,platform_codes,system_type,
            year_start,year_end,representative_vehicles,platform_description,image_url,notes,
            created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            "Engine Platform", "GM LT Engine", "General Motors",
            "GM LT Small Block V8 (Gen II / Gen V)", "Gen II LT1 / LT4 / L99; Gen V LT1 / LT4 / L83 / L86 / L8B",
            "LT engine-family grouping; exact generation remains product-specific",
            1992, None, "Gen II LT1/LT4 and Gen V LT-family applications; exact generation remains product-specific",
            "Umbrella LT engine-family platform. Gen II OptiSpark and Gen V direct-injection products are not cross-compatible; preserve generation in each ASIN fitment note.",
            None, "Three-family GM taxonomy: SBC / LT / LS. Product-specific generation boundaries remain mandatory.",
            now, now,
        ),
    )
    platform_id = int(conn.execute("select last_insert_rowid()").fetchone()[0])
    conn.execute(
        """
        insert into platform_urls(platform_id,url,label,notes,created_at,updated_at)
        values(?,?,?,?,?,?)
        """,
        (
            platform_id, GM_GEN2_CATALOG_URL, "Chevrolet Performance Parts catalog",
            "GM source distinguishes Gen II LT1/LT4 and vented/non-vented OptiSpark timing-cover applications.",
            now, now,
        ),
    )
    return platform_id


def upsert_platform_fitment(
    conn: sqlite3.Connection,
    asin: str,
    platform_id: int,
    confidence: str,
    source: str,
    note: str,
    now: str,
) -> str:
    platform = conn.execute(
        "select platform_name,platform_type from platforms where id=?", (platform_id,)
    ).fetchone()
    if not platform:
        raise RuntimeError(f"Missing platform {platform_id}")
    existing = conn.execute(
        "select id from asin_platform_fitments where upper(asin)=? and platform_id=? limit 1",
        (asin, platform_id),
    ).fetchone()
    if existing:
        conn.execute(
            """
            update asin_platform_fitments set
                platform_name=?,platform_type=?,fitment_confidence=?,fitment_source=?,
                fitment_note=?,verified_status='Imported',updated_at=?
            where id=?
            """,
            (platform["platform_name"], platform["platform_type"], confidence, source, note, now, existing["id"]),
        )
        return "updated"
    conn.execute(
        """
        insert into asin_platform_fitments(
            asin,platform_id,platform_name,platform_type,fitment_confidence,fitment_source,
            fitment_note,verified_status,created_at,updated_at
        ) values(?,?,?,?,?,?,?,'Imported',?,?)
        """,
        (asin, platform_id, platform["platform_name"], platform["platform_type"], confidence, source, note, now, now),
    )
    return "inserted"


def add_vehicle_fitment(
    conn: sqlite3.Connection,
    asin: str,
    vehicle_id: int,
    generation: str,
    year_start: int,
    year_end: int,
    engine_code: str,
    trim: str,
    now: str,
) -> str:
    vehicle = conn.execute("select * from vehicles where id=?", (vehicle_id,)).fetchone()
    if not vehicle:
        raise RuntimeError(f"Missing vehicle {vehicle_id}")
    note = (
        "Official ACDelco 9748UU application. Vehicle master is reused while this ASIN row keeps the "
        "narrow official year range; verify engine RPO and trim before final catalog use."
    )
    existing = conn.execute(
        "select id from asin_fitments where upper(asin)=? and vehicle_id=? limit 1",
        (asin, vehicle_id),
    ).fetchone()
    values = (
        vehicle["brand"], vehicle["model"], generation, vehicle["chassis_code"] or "",
        year_start, year_end, engine_code, trim, "High", f"GM/ACDelco official 9748UU | {GM_9748UU_URL}",
        note, "Verified", now,
    )
    if existing:
        conn.execute(
            """
            update asin_fitments set
                brand=?,model=?,generation=?,chassis_code=?,year_start=?,year_end=?,engine_code=?,trim=?,
                fitment_confidence=?,fitment_source=?,fitment_note=?,verified_status=?,updated_at=?
            where id=?
            """,
            (*values, existing["id"]),
        )
        return "updated"
    conn.execute(
        """
        insert into asin_fitments(
            asin,vehicle_id,brand,model,generation,chassis_code,year_start,year_end,engine_code,trim,
            fitment_confidence,fitment_source,fitment_note,verified_status,created_at,updated_at
        ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (asin, vehicle_id, *values[:-1], now, now),
    )
    return "inserted"


def main() -> None:
    if not DB_PATH.exists():
        raise FileNotFoundError(DB_PATH)
    backup = create_backup()
    now = datetime.now().isoformat(timespec="seconds")
    platform_changes = {"inserted": 0, "updated": 0}
    vehicle_changes = {"inserted": 0, "updated": 0}

    with connect(DB_PATH) as conn:
        required = {"vehicles", "vehicle_alias", "vehicle_parc_reference", "asin_fitments", "platforms", "asin_platform_fitments"}
        present = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
        if missing := sorted(required - present):
            raise RuntimeError(f"Missing required tables: {missing}")
        category = conn.execute("select * from category_market_library where id=?", (CATEGORY_ID,)).fetchone()
        if not category or category["category_name"] != "Wire_Sets":
            raise RuntimeError("Category 5 is no longer Wire_Sets")
        active_samples = rows(conn, "select * from category_related_asin where category_id=? order by ranking", (CATEGORY_ID,))
        active_asins = {str(r["asin"]).upper() for r in active_samples}
        if len(active_asins) != 97:
            raise RuntimeError(f"Expected 97 retained Wire_Sets ASINs, found {len(active_asins)}")
        excluded = {
            str(r["asin"]).upper()
            for r in conn.execute("select asin from category_excluded_asin where category_id=?", (CATEGORY_ID,))
        }
        if excluded != EXCLUDED_ASINS:
            raise RuntimeError(f"Wire_Sets exclusion set changed: {sorted(excluded)}")

        all_targets = HEI_GM_ASINS | LS_ENGINE_ASINS | GM_COIL_NEAR_PLUG_ASINS | LT_GEN5_ASINS | OPTISPARK_ASINS
        missing_targets = sorted(all_targets - active_asins)
        if missing_targets:
            raise RuntimeError(f"Platform target ASINs are not retained samples: {missing_targets}")

        # Required company-library and alias queries are deliberately part of the pre-write audit.
        company_reference_count = conn.execute(
            """
            select count(*) from vehicle_parc_reference
            where normalized_make='chevrolet' and normalized_model in (
                'avalanche','camaro','corvette','silverado 1500','silverado 2500 hd',
                'silverado 3500 hd','suburban','suburban 1500','suburban 2500','tahoe','trailblazer','express 1500','express 2500','express 3500'
            )
            """
        ).fetchone()[0]
        alias_count = conn.execute(
            """
            select count(*) from vehicle_alias
            where standard_make='Chevrolet' and standard_model in (
                'Avalanche 1500','Camaro','Corvette','Silverado 1500','Silverado 2500 HD',
                'Silverado 3500 HD','Suburban 1500','Suburban 2500','Tahoe','TrailBlazer',
                'Express 1500','Express 2500','Express 3500'
            )
            """
        ).fetchone()[0]
        if not company_reference_count or not alias_count:
            raise RuntimeError("Company vehicle reference or aliases are unavailable for the 9748UU fitment audit")

        conn.execute("begin immediate")
        try:
            for sample in active_samples:
                asin = str(sample["asin"]).upper()
                segment, group, confidence, reason = classify_sample(
                    asin, str(sample["brand"] or ""), str(sample["product_title"] or "")
                )
                conn.execute(
                    """
                    update category_related_asin set
                        market_segment=?,market_segment_group=?,classification_confidence=?,
                        classification_reason=?,classified_at=?
                    where id=? and category_id=?
                    """,
                    (segment, group, confidence, reason, now, sample["id"], CATEGORY_ID),
                )

            optispark_id = ensure_optispark_platform(conn, now)
            platform_specs = [
                (3, HEI_GM_ASINS, "High", "标题明确为GM/Chevrolet SBC或BBC HEI接口；仅建立平台关系，不推导具体车型。"),
                (6, LS_ENGINE_ASINS, "Medium", "标题、OE编号或现有资料指向LS/Vortec Gen III-IV；具体线长与胶帽角度仍按ASIN核验。"),
                (10, LT_GEN5_ASINS, "Medium", "标题年份、LT/EcoTec3或19431551范围包含Gen V；不与1990年代Gen II LT混用。"),
                (12, GM_COIL_NEAR_PLUG_ASINS, "High", "短点火线/coil-near-plug接口匹配；车型、发动机RPO和胶帽角度仍为产品级条件。"),
                (optispark_id, OPTISPARK_ASINS, "High", "1992-1997 LT1/LT4标题与GM Gen II/OptiSpark资料一致。"),
            ]
            for platform_id, asins, confidence, note in platform_specs:
                for asin in sorted(asins):
                    source = f"Wire_Sets retained market title | {SOURCE_FILE}"
                    if asin == "B00FG2N0AY":
                        source += f" | GM/ACDelco 9748UU {GM_9748UU_URL}"
                    elif asin == "B0FRS4J7MC":
                        source += " | Company AI fitment workbook + GM OE cross-check"
                    elif asin in {"B0DZ28M26J", "B0G489QLKY"}:
                        source += f" | claimed 19431551 replacement; GM reference {GM_19431551_URL}"
                    elif asin in OPTISPARK_ASINS:
                        source += f" | GM Gen II catalog {GM_GEN2_CATALOG_URL}"
                    action = upsert_platform_fitment(conn, asin, platform_id, confidence, source, note, now)
                    platform_changes[action] += 1

            official_9748uu_fitments = [
                (173, "LS/Vortec Gen IV", 2010, 2013, "5.3L / 6.0L V8; verify RPO", "9748UU official application"),
                (151, "5th Gen", 2013, 2015, "6.2L V8; verify trim", "9748UU official application"),
                (177, "C6", 2012, 2012, "6.2L / 7.0L V8; verify trim", "9748UU official application"),
                (99, "LS/Vortec Gen IV", 2009, 2013, "4.8L / 5.3L / 6.0L / 6.2L V8; verify RPO", "9748UU official application"),
                (169, "LS/Vortec Gen III-IV", 2009, 2018, "6.0L gasoline V8", "Gasoline V8 only"),
                (170, "LS/Vortec Gen III-IV", 2009, 2018, "6.0L gasoline V8", "Gasoline V8 only"),
                (101, "2000-2014", 2013, 2014, "5.3L / 6.0L V8; verify RPO", "9748UU official application"),
                (171, "LS/Vortec Gen III-IV", 2009, 2011, "6.0L V8", "9748UU official application"),
                (100, "LS/Vortec Gen IV", 2012, 2014, "5.3L / 6.2L V8; verify RPO", "9748UU official application"),
                (103, "LS/Vortec Gen IV", 2009, 2011, "4.8L / 5.3L / 6.0L V8; verify RPO", "9748UU official application"),
                (174, "LS/Vortec Gen IV", 2009, 2018, "4.8L / 6.0L gasoline V8", "Gasoline V8 only"),
                (175, "LS/Vortec Gen IV", 2009, 2018, "4.8L / 6.0L gasoline V8", "Gasoline V8 only"),
                (180, "LS/Vortec Gen IV", 2009, 2009, "5.3L / 6.0L V8; verify RPO", "9748UU official application"),
            ]
            for spec in official_9748uu_fitments:
                action = add_vehicle_fitment(conn, "B00FG2N0AY", *spec, now)
                vehicle_changes[action] += 1

            conn.execute("update category_market_library set updated_at=? where id=?", (now, CATEGORY_ID))
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    with connect(DB_PATH) as conn:
        integrity = conn.execute("pragma integrity_check").fetchone()[0]
        segment_summary = rows(
            conn,
            """
            select market_segment,market_segment_group,classification_confidence,count(*) asin_count,
                   round(sum(coalesce(market_monthly_sales,monthly_sales,0)),0) monthly_sales,
                   round(sum(coalesce(market_monthly_revenue,monthly_revenue,0)),2) monthly_revenue
            from category_related_asin where category_id=?
            group by market_segment,market_segment_group,classification_confidence
            order by monthly_revenue desc
            """,
            (CATEGORY_ID,),
        )
        platform_summary = rows(
            conn,
            """
            select p.id,p.platform_name,count(distinct apf.asin) asin_count
            from asin_platform_fitments apf join platforms p on p.id=apf.platform_id
            where upper(apf.asin) in (select upper(asin) from category_related_asin where category_id=?)
            group by p.id,p.platform_name order by asin_count desc,p.id
            """,
            (CATEGORY_ID,),
        )
        fitments = rows(
            conn,
            """
            select af.id,af.asin,af.vehicle_id,af.brand,af.model,af.generation,af.year_start,af.year_end,
                   af.engine_code,af.fitment_confidence,af.verified_status
            from asin_fitments af where upper(af.asin)='B00FG2N0AY'
            order by af.brand,af.model,af.year_start
            """,
        )
        excluded_link_count = conn.execute(
            """
            select count(*) from asin_platform_fitments
            where upper(asin) in ('B09NMK4Q15','B000S2QVYE','B0FCM5TK1T')
            """
        ).fetchone()[0]
        unclassified_count = conn.execute(
            """
            select count(*) from category_related_asin
            where category_id=? and coalesce(market_segment,'')=''
            """,
            (CATEGORY_ID,),
        ).fetchone()[0]
        platform_duplicates = conn.execute(
            """
            select count(*) from (
                select upper(asin),platform_id,count(*) n from asin_platform_fitments
                where upper(asin) in (select upper(asin) from category_related_asin where category_id=?)
                group by upper(asin),platform_id having n>1
            )
            """,
            (CATEGORY_ID,),
        ).fetchone()[0]
        vehicle_duplicates = conn.execute(
            """
            select count(*) from (
                select upper(asin),vehicle_id,count(*) n from asin_fitments
                where upper(asin)='B00FG2N0AY'
                group by upper(asin),vehicle_id having n>1
            )
            """
        ).fetchone()[0]
        aliases_checked = conn.execute(
            """
            select count(*) from vehicle_alias
            where standard_make='Chevrolet' and standard_model in (
                'Avalanche 1500','Camaro','Corvette','Silverado 1500','Silverado 2500 HD',
                'Silverado 3500 HD','Suburban 1500','Suburban 2500','Tahoe','TrailBlazer',
                'Express 1500','Express 2500','Express 3500'
            )
            """
        ).fetchone()[0]

    print(json.dumps({
        "database": str(DB_PATH),
        "backup": str(backup),
        "backup_readable": backup.exists() and backup.stat().st_size > 0,
        "integrity_check": integrity,
        "retained_samples_classified": 97,
        "excluded_samples_preserved": sorted(EXCLUDED_ASINS),
        "excluded_platform_links": excluded_link_count,
        "unclassified_rows": unclassified_count,
        "platform_fitment_changes": platform_changes,
        "vehicle_fitment_changes": vehicle_changes,
        "vehicle_rows_changed": 0,
        "aliases_changed": 0,
        "aliases_checked": aliases_checked,
        "duplicate_platform_links": platform_duplicates,
        "duplicate_9748uu_vehicle_links": vehicle_duplicates,
        "segments": segment_summary,
        "platforms": platform_summary,
        "official_9748uu_fitments": fitments,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
