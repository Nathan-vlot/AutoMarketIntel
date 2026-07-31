from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "production" / "prod.sqlite"
BACKUP_DIR = DB_PATH.parent / "database_backups"
SPECIFIC_GROUP = "车型/平台专用改装"
UNIVERSAL_GROUP = "通用改装"


PLATFORMS = {
    "Vehicle-Specific Oil Catch Can / CCV": (
        "Crankcase Ventilation Platform", "Multi-brand", "Vehicle-specific PCV / CCV routing",
        "Catch can / air-oil separator / CCV reroute", "Vehicle, engine and hose-routing specific oil separation",
    ),
    "Vehicle / Engine-Specific Ignition Wire Fitment": (
        "Ignition Fitment Platform", "Multi-brand", "Engine and ignition-interface specific",
        "Spark-plug wire length / terminal / boot geometry", "Vehicle or engine-specific performance ignition wire",
    ),
    "Jeep Wrangler / Gladiator Hood Latch": (
        "Body Fitment Platform", "Jeep / Stellantis", "JK / JKU / JL / JLU / JT",
        "Vehicle-specific hood latch mounting", "Jeep Wrangler and Gladiator aftermarket hood latch",
    ),
    "Vehicle-Specific Window Louver": (
        "Body Fitment Platform", "Multi-brand", "Model-year bounded rear and quarter window geometry",
        "Rear / side window louver", "Vehicle-specific cosmetic and shading louver",
    ),
    "Wheel Bolt Pattern / Hub Geometry": (
        "Wheel Fitment Platform", "Multi-brand", "PCD / center bore / thread pitch / thickness",
        "Wheel spacer and bolt-pattern adapter", "Geometry-specific fitment; not universal merely because several PCDs are listed",
    ),
    "Hub-Centric Ring Bore Geometry": (
        "Wheel Fitment Platform", "Multi-brand", "Wheel bore OD to vehicle hub ID",
        "Hub-centric reducing ring", "OD and ID geometry-specific wheel centering fitment",
    ),
    "Vehicle / Engine-Specific Performance Hose": (
        "Engine Plumbing Platform", "Multi-brand", "Engine bay routing and port geometry",
        "Performance silicone / coolant / vacuum hose", "Vehicle or engine-specific hose routing",
    ),
    "Carburetor Flange / Engine Family": (
        "Fuel System Platform", "Multi-brand", "2-barrel / 4-barrel / engine-family intake flange",
        "Performance carburetor", "Flange, CFM, choke and engine-family specific carburetor application",
    ),
    "Vehicle-Specific Throttle Body Spacer": (
        "Air Intake Fitment Platform", "Multi-brand", "Throttle-body bolt pattern and bore",
        "Performance throttle-body spacer", "Vehicle and engine-specific throttle-body interface",
    ),
    "Engine / Flywheel Performance Starter": (
        "Starting System Platform", "Multi-brand", "Bellhousing / flywheel tooth count / clocking",
        "High-torque performance starter", "Engine and transmission-interface specific starter application",
    ),
    "Vehicle-Specific Performance Throttle Body": (
        "Air Intake Fitment Platform", "Multi-brand", "Electronic / cable throttle and intake bore",
        "High-flow throttle body", "Vehicle, engine and control-interface specific throttle body",
    ),
    "Vehicle-Specific Auxiliary Switch Panel": (
        "Vehicle Electronics Fitment Platform", "Multi-brand", "Vehicle dash / A-pillar / console mounting",
        "Aftermarket auxiliary switch panel", "Vehicle-specific mounting with universal accessory circuits",
    ),
    "Vehicle-Specific Hood Deflector": (
        "Body Fitment Platform", "Multi-brand", "Hood leading-edge model-year geometry",
        "Bug shield / hood deflector", "Vehicle-specific hood contour and mounting",
    ),
    "Vehicle-Specific Fluid Cooling": (
        "Cooling System Platform", "Multi-brand", "Vehicle / engine / transmission line interface",
        "Performance oil or transmission cooler", "Vehicle-specific performance cooling upgrade",
    ),
    "Ford Engine / Vehicle Header Fitment": (
        "Exhaust Fitment Platform", "Ford Motor Company", "Ford engine and chassis-specific header applications",
        "Header primary / flange / steering and frame clearance", "Ford performance exhaust header application",
    ),
    "Vehicle-Specific Exhaust Header": (
        "Exhaust Fitment Platform", "Multi-brand", "Model, engine and chassis-bounded header applications",
        "Header flange / primary / chassis clearance", "Vehicle-specific header awaiting a narrower engine-family mapping",
    ),
}


VEHICLE_WORDS = (
    "silverado", "sierra", "tahoe", "suburban", "yukon", "escalade", "avalanche", "camaro", "corvette",
    "f-150", "f150", "f-250", "f250", "f-350", "f350", "mustang", "focus", "expedition", "bronco",
    "wrangler", "gladiator", "grand cherokee", "challenger", "charger", "durango", "ram 1500", "ram 2500",
    "tacoma", "tundra", "4runner", "sequoia", "land cruiser", "camry", "corolla", "civic", "accord", "cr-v",
    "model 3", "model y", "bmw", "audi", "volkswagen", "nissan", "altima", "sentra", "kia", "hyundai",
)
ENGINE_WORDS = (
    " ls1", " ls2", " ls3", " ls6", " ls7", " ls swap", "lsx", "lt1", "lt4", "sbc", "bbc", "small block",
    "coyote", "hemi", "pentastar", "power stroke", "powerstroke", "cummins", "duramax", "ecoboost", "n54",
    "k20", "k24", "ea888", "m272", "windsor", "hei ", "carburetor", "carburettor",
)
UNIVERSAL_PLATFORM_NAMES = {
    "Universal Performance Air Intake", "Universal Automotive Fluid Cooling", "Universal 12V High-Flow EFI Fuel System",
}
# Category grouping belongs in category_related_asin, not in the platform library.
# Keep this operation disabled so reruns never recreate broad or universal platforms.
WRITE_PLATFORM_LINKS = False


def compact(value: str | None) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def lower_text(row: sqlite3.Row) -> str:
    return f" {compact(row['brand']).lower()} {compact(row['product_title']).lower()} "


def is_vehicle_claim(text: str) -> bool:
    has_application = any(word in text for word in VEHICLE_WORDS) or any(word in text for word in ENGINE_WORDS)
    has_scope = bool(re.search(r"\b(?:19|20)\d{2}\b", text)) or any(x in text for x in ("compatible with", " fits ", " fit for ", "replacement for"))
    return has_application and has_scope


def exclusion_reason(code: str, row: sqlite3.Row) -> str | None:
    text = lower_text(row)
    brand = compact(row["brand"]).lower()
    if brand == "a-premium":
        return "Excluded brand: A-Premium"
    if code == "cat03" and brand in {"acdelco", "motorcraft", "denso", "ngk", "standard motor products"}:
        return "OE/OE-equivalent ignition service part; modification-only scope"
    if code == "cat07" and any(x in text for x in ("hood cover fastener", "hood's flags", "triangle elastic", "tool cabinet", "battery box")):
        return "Non-performance hood fastener / utility latch"
    if code == "cat21":
        if any(x in text for x in (
            "multifunction switch assembly", "combination switch", "turn signal wiper", "transfer case selector switch",
            "4wd switch", "replace oe#", "mazda switch", "idrive buttons", "knob cover trim", "controller knob",
        )) or brand in {"dorman", "trq", "mazda"}:
            return "OE/OE-equivalent control switch or cosmetic trim; modification-only scope"
    if code == "cat22" and any(x in text for x in (
        "hood cover", "hood flag", "car hood flag", "bonnet banner", "horse fly mask", "horse mask", "presidents' day",
        "memorial day", "parades", "dustproof stretch fabric",
    )):
        return "Off-category hood cover/flag/non-automotive sample"
    if code == "cat23":
        if any(x in text for x in ("oil filter housing", "oil cooler housing", "oil cooler line scissor")):
            return "OE/OE-equivalent service housing/tool; performance cooler scope only"
        if "motorcycle" in text or "pit bike" in text or "atv" in text:
            return "Off-category powersports oil cooler"
    return None


def classify(code: str, row: sqlite3.Row) -> tuple[str, str, str | None]:
    text = lower_text(row)
    old = compact(row["market_segment"])

    if code == "cat01":
        if any(x in text for x in ("ccv", "crankcase vent", "power stroke", "cummins", "duramax")):
            segment = "柴油CCV曲轴箱通风/油气分离"
        elif is_vehicle_claim(text):
            segment = "车型专用油气分离器"
        else:
            return UNIVERSAL_GROUP, "通用油气分离壶/透气壶", None
        return SPECIFIC_GROUP, segment, "Vehicle-Specific Oil Catch Can / CCV"
    if code == "cat02":
        if any(x in text for x in ("delete kit", "lifter", "camshaft", "valley cover")):
            segment = "AFM/DFM机械删除套件"
        elif any(x in text for x in ("refresh", "global b", "2022.5", "ra007")):
            segment = "Global B / Refresh DFM模块"
        elif any(x in text for x in ("tuner", "programmer", "flash")):
            segment = "ECU调校/编程设备"
        else:
            segment = "OBD即插式AFM/DFM屏蔽器"
        return SPECIFIC_GROUP, segment, "GM AFM/DFM Cylinder Deactivation"
    if code == "cat03":
        return SPECIFIC_GROUP, old or "发动机/点火平台专用高性能线组", "Vehicle / Engine-Specific Ignition Wire Fitment"
    if code == "cat04":
        if old.startswith("通用"):
            return UNIVERSAL_GROUP, old or "通用进气改装", None
        if old == "进气管路与防护附件" and not is_vehicle_claim(text):
            return UNIVERSAL_GROUP, old, None
        return SPECIFIC_GROUP, old or "车型/发动机专用进气升级", "Vehicle-Specific Performance Throttle Body"
    if code == "cat05":
        if "yellowtop" in text or "dual purpose" in text:
            segment = "高性能双用途AGM电池"
        elif "redtop" in text or "starting battery" in text:
            segment = "高性能启动AGM电池"
        else:
            segment = "高性能汽车电池"
        return UNIVERSAL_GROUP, segment, None
    if code == "cat06":
        if "repair" in text or "exhaustweld" in text:
            segment = "排气修补隔热带"
        elif any(x in text for x in ("sleeve", "sheath", "hose", "wiring")):
            segment = "线束/管路隔热套管"
        elif any(x in text for x in ("sheet", "barrier", "reflect-a-gold", "adhesive")):
            segment = "反射隔热板/胶带"
        else:
            segment = "排气管/头段隔热缠带"
        return UNIVERSAL_GROUP, segment, None
    if code == "cat07":
        if "jeep" in text and any(x in text for x in ("wrangler", "gladiator")):
            return SPECIFIC_GROUP, "Jeep车型专用引擎盖锁扣", "Jeep Wrangler / Gladiator Hood Latch"
        if "quick release" in text or "push button" in text:
            segment = "通用快拆式引擎盖锁"
        elif "latch" in text:
            segment = "通用重载引擎盖锁扣"
        else:
            segment = "通用赛车引擎盖插销"
        return UNIVERSAL_GROUP, segment, None
    if code == "cat08":
        if "hardware" in text or "mounting tape" in text:
            return UNIVERSAL_GROUP, "百叶窗安装附件", None
        if "rear+side" in text or "rear & side" in text:
            segment = "后窗+侧窗百叶套件"
        elif "rear window" in text or "windshield" in text:
            segment = "后窗百叶/遮阳板"
        else:
            segment = "侧窗/三角窗百叶"
        return SPECIFIC_GROUP, segment, "Vehicle-Specific Window Louver"
    if code == "cat09":
        return SPECIFIC_GROUP, old or "发动机平台专用进气歧管", None
    if code == "cat10":
        if re.search(r"\b\d+x(?:\d+(?:\.\d+)?|\d+\.\d+)\s+to\s+\d+x", text) or "changes bolt pattern" in text or "conversion" in text:
            segment = "变孔距轮毂转接法兰"
        elif "hubcentric" in text or "hub centric" in text:
            segment = "中心定位式轮距法兰"
        elif "universal" in text or "slip-on" in text or "slip on" in text:
            segment = "多孔位薄型轮距垫片"
        else:
            segment = "螺柱式轮距法兰"
        return SPECIFIC_GROUP, segment, "Wheel Bolt Pattern / Hub Geometry"
    if code == "cat11":
        segment = "铝合金轮毂变径圈" if any(x in text for x in ("aluminum", "aluminium", "alloy")) else "塑料/聚碳轮毂变径圈"
        return SPECIFIC_GROUP, segment, "Hub-Centric Ring Bore Geometry"
    if code == "cat12":
        if "universal" in text:
            return UNIVERSAL_GROUP, "通用硅胶/真空胶管", None
        if "radiator" in text or "coolant" in text:
            segment = "车型专用冷却液/散热器胶管"
        elif "turbo" in text or "intercooler" in text:
            segment = "车型专用涡轮/中冷胶管"
        else:
            segment = "车型/发动机专用性能胶管"
        return SPECIFIC_GROUP, segment, "Vehicle / Engine-Specific Performance Hose"
    if code == "cat13":
        if any(x in text for x in ("2 barrel", "2-barrel", "2 bbl")):
            segment = "双腔高性能化油器"
        elif any(x in text for x in ("4 barrel", "4-barrel", "4 bbl")):
            segment = "四腔高性能化油器"
        else:
            segment = "发动机/法兰专用高性能化油器"
        return SPECIFIC_GROUP, segment, "Carburetor Flange / Engine Family"
    if code == "cat14":
        return SPECIFIC_GROUP, "车型/节气门接口专用垫片", "Vehicle-Specific Throttle Body Spacer"
    if code == "cat15":
        segment = old or "发动机/底盘平台专用排气头段"
        if segment == "Mini Bike / Go-Kart 排气":
            platform = "Mini Bike"
        elif segment.startswith("LS Swap") or segment == "原厂LS车型直装头段":
            platform = "LS Engine"
        elif segment == "GM SBC 头段":
            platform = "GM SBC Engine"
        elif segment == "GM LT Gen V 车型头段":
            platform = "GM LT Engine"
        elif segment == "HEMI车型头段":
            platform = "Chrysler HEMI Gen III"
        elif segment == "Ford车型头段":
            platform = "Ford Engine / Vehicle Header Fitment"
        else:
            platform = "Vehicle-Specific Exhaust Header"
        return SPECIFIC_GROUP, segment, platform
    if code == "cat16":
        return SPECIFIC_GROUP, "发动机/飞轮接口专用高扭启动机", "Engine / Flywheel Performance Starter"
    if code == "cat17":
        return SPECIFIC_GROUP, "车型/发动机专用高流量节气门", "Vehicle-Specific Performance Throttle Body"
    if code == "cat18":
        if is_vehicle_claim(text):
            return SPECIFIC_GROUP, "车型/发动机专用性能燃油滤清器", None
        return UNIVERSAL_GROUP, "通用高流量燃油滤清器", None
    if code == "cat19":
        if any(x in text for x in ("electronic sensor", "wiring", "52mm", "digital")):
            segment = "电子式车载燃油压力表"
        elif any(x in text for x in ("test kit", "detector kit", "quick release")):
            segment = "燃油压力检测工具套件"
        else:
            segment = "机械式在线燃油压力表"
        return UNIVERSAL_GROUP, segment, None
    if code == "cat20":
        return UNIVERSAL_GROUP, "通用赛车刹车线锁/分配阀", None
    if code == "cat21":
        if is_vehicle_claim(text) and any(x in text for x in ("switch panel", "rocker switch", "auxiliary switch")):
            return SPECIFIC_GROUP, "车型专用辅助开关面板", "Vehicle-Specific Auxiliary Switch Panel"
        if "wireless" in text or "remote" in text or "bluetooth" in text or "app control" in text:
            segment = "无线/蓝牙多路开关面板"
        elif "rocker" in text:
            segment = "机械摇臂式开关面板"
        else:
            segment = "继电器集成多路开关面板"
        return UNIVERSAL_GROUP, segment, None
    if code == "cat22":
        segment = "TPE车型专用引擎盖砂石挡" if "tpe" in text else "硬质车型专用引擎盖导流罩"
        return SPECIFIC_GROUP, segment, "Vehicle-Specific Hood Deflector"
    if code == "cat23":
        if is_vehicle_claim(text) and "universal" not in text:
            return SPECIFIC_GROUP, "车型/动力平台专用油冷升级", "Vehicle-Specific Fluid Cooling"
        if "power steering" in text:
            segment = "通用助力转向油冷"
        elif "transmission" in text or "trans cooler" in text:
            segment = "通用变速箱油冷"
        else:
            segment = "通用发动机油冷"
        return UNIVERSAL_GROUP, segment, None
    if code == "cat24":
        if old.startswith("通用") or "universal" in text:
            return UNIVERSAL_GROUP, old or "通用辅助冷却器", None
        return SPECIFIC_GROUP, old or "车型/动力平台专用冷却器", "Vehicle-Specific Fluid Cooling"
    if code == "cat25":
        if any(x in text for x in ("ls swap", " ls1", " lt1", " lt4", " tbi ", "e2000")):
            segment = "发动机/燃油系统平台专用高流量油泵"
            return SPECIFIC_GROUP, segment, None
        if "intank" in text or "in tank" in text:
            segment = "通用内置式高流量油泵"
        else:
            segment = "通用外置直列高流量油泵"
        return UNIVERSAL_GROUP, segment, None
    return UNIVERSAL_GROUP, old or "通用改装产品", None


def ensure_platform(conn: sqlite3.Connection, name: str, now: str) -> int:
    existing = conn.execute("select id from platforms where lower(platform_name)=lower(?) limit 1", (name,)).fetchone()
    if existing:
        return int(existing[0])
    platform_type, manufacturer, family, codes, system_type = PLATFORMS[name]
    cur = conn.execute(
        """
        insert into platforms(
            platform_type,platform_name,manufacturer,platform_family,platform_codes,system_type,
            representative_vehicles,notes,created_at,updated_at,platform_description
        ) values(?,?,?,?,?,?,?,'All-category normalization; exact ASIN evidence remains authoritative.',?,?,?)
        """,
        (
            platform_type, name, manufacturer, family, codes, system_type,
            "Exact vehicle/model/engine scope remains in the ASIN title and detailed fitment rows.", now, now,
            f"{name}: groups aftermarket products by a genuine interface or application boundary without claiming universal direct fit.",
        ),
    )
    return int(cur.lastrowid)


def sqlite_backup(source: Path, target: Path) -> None:
    source_conn = sqlite3.connect(source)
    target_conn = sqlite3.connect(target)
    try:
        source_conn.backup(target_conn)
    finally:
        target_conn.close()
        source_conn.close()


def run(apply: bool) -> dict:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    categories = conn.execute("select id,category_code,category_name from category_market_library order by category_code").fetchall()
    if len(categories) != 25:
        raise RuntimeError(f"Expected 25 categories, found {len(categories)}")
    preview = defaultdict(lambda: {"before": 0, "excluded": 0, "specific": 0, "universal": 0, "segments": Counter()})
    actions = []
    for category in categories:
        rows = conn.execute("select * from category_related_asin where category_id=? order by id", (category["id"],)).fetchall()
        code = category["category_code"]
        for row in rows:
            preview[code]["before"] += 1
            reason = exclusion_reason(code, row)
            if reason:
                preview[code]["excluded"] += 1
                actions.append(("exclude", category, row, reason, None, None, None))
                continue
            group, segment, platform = classify(code, row)
            preview[code]["specific" if group == SPECIFIC_GROUP else "universal"] += 1
            preview[code]["segments"][segment] += 1
            actions.append(("classify", category, row, None, group, segment, platform))
    if not apply:
        conn.close()
        return {
            "mode": "dry-run",
            "categories": {
                code: {**{k: v for k, v in values.items() if k != "segments"}, "segments": dict(values["segments"])}
                for code, values in preview.items()
            },
            "totals": {
                "before": sum(x["before"] for x in preview.values()),
                "excluded": sum(x["excluded"] for x in preview.values()),
                "specific": sum(x["specific"] for x in preview.values()),
                "universal": sum(x["universal"] for x in preview.values()),
            },
        }

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup = BACKUP_DIR / f"prod-before-all-category-fitment-normalization-{datetime.now():%Y%m%d-%H%M%S}.sqlite"
    conn.close()
    sqlite_backup(DB_PATH, backup)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    now = datetime.now().isoformat(timespec="seconds")
    platforms_created_before = conn.execute("select count(*) from platforms").fetchone()[0]
    links_added = 0
    try:
        conn.execute("begin immediate")
        platform_ids = {}
        if WRITE_PLATFORM_LINKS:
            platform_ids = {name: ensure_platform(conn, name, now) for name in PLATFORMS}
            for existing_name in (
                "GM AFM/DFM Cylinder Deactivation", "Mini Bike", "LS Engine", "GM SBC Engine",
                "GM LT Engine", "Chrysler HEMI Gen III",
            ):
                existing = conn.execute(
                    "select id from platforms where lower(platform_name)=lower(?) limit 1", (existing_name,)
                ).fetchone()
                if not existing:
                    raise RuntimeError(f"Required existing platform not found: {existing_name}")
                platform_ids[existing_name] = int(existing["id"])
        for action, category, row, reason, group, segment, platform in actions:
            asin = compact(row["asin"]).upper()
            if action == "exclude":
                conn.execute(
                    "insert or ignore into category_excluded_asin(category_id,asin,reason,created_at) values(?,?,?,?)",
                    (category["id"], asin, reason, now),
                )
                conn.execute("delete from category_related_asin where id=?", (row["id"],))
                continue
            conn.execute(
                """
                update category_related_asin
                set market_segment_group=?,market_segment=?,classification_confidence='High',
                    classification_reason=?,classified_at=?
                where id=?
                """,
                (
                    group, segment,
                    "All-category modification-only normalization: separated vehicle/platform-specific products from universal modifications; OEM and off-category samples excluded.",
                    now, row["id"],
                ),
            )
            if WRITE_PLATFORM_LINKS and platform and group == SPECIFIC_GROUP:
                pid = platform_ids[platform]
                p = conn.execute("select platform_name,platform_type from platforms where id=?", (pid,)).fetchone()
                has_detailed_fitment = conn.execute(
                    """
                    select 1 from asin_fitments where upper(asin)=? and vehicle_id is not null
                    union all
                    select 1
                    from asin_platform_fitments ap join platforms existing_platform on existing_platform.id=ap.platform_id
                    where upper(ap.asin)=? and ap.platform_id is not null
                      and existing_platform.platform_name not in (?,?,?)
                    limit 1
                    """,
                    (asin, asin, *sorted(UNIVERSAL_PLATFORM_NAMES)),
                ).fetchone()
                if has_detailed_fitment:
                    continue
                exists = conn.execute("select 1 from asin_platform_fitments where upper(asin)=? and platform_id=?", (asin, pid)).fetchone()
                if not exists:
                    conn.execute(
                        """
                        insert into asin_platform_fitments(
                            asin,platform_id,platform_name,platform_type,fitment_confidence,fitment_source,
                            fitment_note,verified_status,created_at,updated_at
                        ) values(?,?,?,?,?,'Category title + company taxonomy',?,'Suggested',?,?)
                        """,
                        (
                            asin, pid, p["platform_name"], p["platform_type"], "Medium",
                            f"{segment}; application-level grouping only. Exact vehicle/year/engine or dimensional interface must be confirmed from the ASIN evidence.",
                            now, now,
                        ),
                    )
                    links_added += 1
        for category in categories:
            cid = category["id"]
            for table in ("category_brand_concentration", "category_seller_concentration", "category_price_band", "category_decision_cache"):
                conn.execute(f"delete from {table} where category_id=?", (cid,))
            conn.execute(
                """
                update category_market_library
                set analysis_period='Modification-only sample + two-group secondary-market normalization 2026-07-17',
                    opportunity_notes=trim(coalesce(opportunity_notes,'') || ?),updated_at=?
                where id=?
                """,
                ("；已统一拆分车型/平台专用改装与通用改装，并排除识别到的OEM/原厂替换及跨品类样品。", now, cid),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    integrity = conn.execute("pragma integrity_check").fetchone()[0]
    final_counts = [dict(x) for x in conn.execute(
        """
        select c.category_code,c.category_name,count(r.id) samples,
            sum(case when r.market_segment_group=? then 1 else 0 end) specific,
            sum(case when r.market_segment_group=? then 1 else 0 end) universal,
            count(distinct r.market_segment) segments
        from category_market_library c left join category_related_asin r on r.category_id=c.id
        group by c.id order by c.category_code
        """,
        (SPECIFIC_GROUP, UNIVERSAL_GROUP),
    )]
    platforms_created_after = conn.execute("select count(*) from platforms").fetchone()[0]
    conn.close()
    return {
        "mode": "apply",
        "backup": str(backup),
        "backup_exists": backup.exists(),
        "integrity": integrity,
        "excluded": sum(x["excluded"] for x in preview.values()),
        "platforms_created": platforms_created_after - platforms_created_before,
        "platform_links_added": links_added,
        "categories": final_counts,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.apply), ensure_ascii=False, indent=2))
