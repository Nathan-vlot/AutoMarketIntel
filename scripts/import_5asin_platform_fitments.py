from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "production" / "prod.sqlite"
BACKUP_DIR = DB_PATH.parent / "database_backups"
SOURCE_NAME = "5个ASIN_车型适配汇总.xlsx"

PLATFORMS = {
    "mini_bike": {
        "match_name": "Mini Bike",
        "platform_type": "Powersports Mods",
        "platform_name": "Mini Bike",
        "manufacturer": "Multi-brand",
        "platform_family": "Honda GX160/GX200 clone / Predator 196-224cc",
        "platform_codes": "GX160 / GX200 / Predator 196 / Predator 212 / Predator 224 / Tillotson 196 / Tillotson 212",
        "system_type": "Horizontal-shaft OHV single-cylinder / Mini Bike & Go-Kart",
        "representative_vehicles": "Coleman CT200U/BT200X/B200; Baja MB165/MB200; Massimo MB200; Axis M200; TrailMaster/Hammerhead/Coleman go-karts",
        "platform_description": "北美 Mini Bike 与小型卡丁车常用的 196cc-224cc 卧式单缸 OHV 发动机改装生态。适配以发动机接口、Hemi/Non-Hemi、排气走向和车架空间为准，不应仅凭整车型号判定。",
        "notes": "公司AI适配表归并平台；覆盖 Predator、Honda GX clone、Tillotson 及常见 Coleman/Baja/Massimo/Axis/TrailMaster/Hammerhead 设备。",
        "image_from_asin": "B0B4WHYCFQ",
        "vehicle_links": [
            ("Coleman CT200U / CT200U-EX / CT200U-EXR / CT200U-A / BT200X / B200 / B200R / RB200 / Trail 200", "Mini Bike 候选；仍需核对发动机版本与排气空间"),
            ("Baja MB165 / MB200 / Warrior; Massimo MB200; Realtree RT200; Axis M200", "Mini Bike 候选；仍需核对发动机版本与排气空间"),
            ("Mega Moto MM-B212MX; Monster Moto 212cc; Motovox MBX20; TrailMaster MB200-1", "Mini Bike 候选；仍需核对发动机版本与排气空间"),
            ("Coleman KT196 / BK200 / RTK200; Hammerhead 80T / MudHead 208R / Mini Shark", "Go-Kart 候选；仍需核对发动机版本与排气空间"),
            ("TrailMaster 163 Mini XRX / R+ / XRS+ / Blazer 200-R; Yerf Dog / Murray / Manco Go Kart", "Go-Kart 候选；仍需核对发动机版本与排气空间"),
        ],
    },
    "ls_engine": {
        "match_name": "LS Engine",
        "platform_type": "Engine Platform",
        "platform_name": "LS Engine",
        "manufacturer": "General Motors",
        "platform_family": "GM Small Block V8 Gen III / Gen IV",
        "platform_codes": "LS1 / LS2 / LS3 / LS6 / LS7 / LS9",
        "system_type": "LS Swap / Exhaust Header Fitment / V8 4.8L-6.2L",
        "representative_vehicles": "Chevrolet/GMC C10/C20/C30; K5 Blazer; Suburban; C1500/Silverado/Sierra OBS; S10 pickup (LS swap applications only)",
        "platform_description": "GM LS Gen III/IV V8 换装平台。这里的车型是常见换装底盘，不代表原厂直装；必须同时核对头段结构、底盘年份、转向与车架间隙。",
        "notes": "公司AI适配表归并平台。当前样本包含短头段与长头段，二者车型边界不同；LT 2014+ 不应被视为 LS 正向适配。",
        "image_from_asin": "B0CTXKG8KL",
        "vehicle_links": [
            ("1967-1972 Chevrolet/GMC C10 / C20", "LS swap 候选底盘；不是原厂直装结论"),
            ("1973-1987 Chevrolet/GMC C10 / C20 / C30 Square Body", "LS swap 候选底盘；不是原厂直装结论"),
            ("1967-1991 Chevrolet K5 Blazer", "LS swap 候选底盘；不是原厂直装结论"),
            ("1973-1991 Chevrolet/GMC Suburban", "LS swap 候选底盘；不是原厂直装结论"),
            ("1988-1999 Chevrolet C1500/Silverado and GMC C1500/Sierra OBS", "LS swap 候选底盘；不是原厂直装结论"),
            ("Chevrolet S10 Pickups", "仅在具体商品确认时使用；需核对换装空间"),
            ("1960-1998 Chevrolet/GMC C10 / C1500 / Silverado / Sierra", "合并自长头段与短头段样本；以各 ASIN 备注的具体年份为准"),
        ],
    },
}

FITMENTS = [
    {
        "asin": "B0B4WHYCFQ",
        "platform_key": "mini_bike",
        "summary": "Predator 196/212/224、Honda GX160/GX200、Tillotson 196/212 与常见 Mini Bike/Go-Kart",
        "models": "Coleman CT200U/BT200X/B200; Baja MB165/MB200; Massimo MB200; Axis M200; TrailMaster/Hammerhead/Coleman Go-Kart",
        "note": "212cc 排气管/消声器；覆盖 Hemi 与 Non-Hemi 列表，但安装前仍需核对接口、排气走向与车架空间。",
    },
    {
        "asin": "B0CHB13JJZ",
        "platform_key": "mini_bike",
        "summary": "Predator 196/212、Honda GX160/GX200 与常见 196cc/212cc OHV clone Mini Bike/Go-Kart",
        "models": "Coleman CT200U/CT200U-EX/BT200X/KT196/B200/B200R/RB200; Baja MB165/MB200; Massimo MB200; Axis M200; Hammerhead/TrailMaster",
        "note": "212cc 排气头段套件；重点适配 Non-Hemi Predator 212，表中同时列出 Honda GX 与其他 OHV clone，需核对发动机版本。",
    },
    {
        "asin": "B0CTXKG8KL",
        "platform_key": "ls_engine",
        "summary": "GM LS Gen III/IV 4.8L-6.2L 换装平台（LS1/LS2/LS3/LS6/LS7）",
        "models": "1967-1972 C10/C20; 1973-1987 C10/C20/C30; 1967-1991 K5 Blazer; 1973-1991 Suburban; 1988-1999 C1500/Silverado/Sierra OBS; S10",
        "note": "Shorty headers，仅用于 LS swap；不适用于原厂即搭载 LS 的车辆，也不兼容 2014+ LT 发动机。",
    },
    {
        "asin": "B0B5X6XKGZ",
        "platform_key": "ls_engine",
        "summary": "GM LS 换装平台（LS1/LS2/LS3/LS6/LS7）",
        "models": "1960-1998 Chevrolet/GMC C10/C1500/Silverado/Sierra",
        "note": "Long Tube headers；车型与空间边界按长头段产品单独判断，不与 Shorty headers 直接互换。",
    },
    {
        "asin": "B0DWMDP7PY",
        "platform_key": "ls_engine",
        "summary": "GM LS V8 4.8L/5.3L/5.7L/6.0L/6.2L 换装平台（LS1/LS2/LS3/LS6/LS9）",
        "models": "1960-1986 Chevrolet/GMC C10 LS swap",
        "note": "Shorty headers；表格支持范围为 1960-1986 C10 LS swap，不能扩展理解为所有 LS 车型通用。",
    },
]


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma foreign_keys=on")
    return conn


def snapshot_database() -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = BACKUP_DIR / f"prod_before_5asin_platform_fitments_{stamp}.sqlite"
    with connect(DB_PATH) as source, sqlite3.connect(target) as destination:
        source.backup(destination)
    return target


def find_platform(conn: sqlite3.Connection, name: str) -> sqlite3.Row | None:
    return conn.execute(
        "select * from platforms where lower(trim(platform_name))=lower(trim(?)) order by id limit 1",
        (name,),
    ).fetchone()


def preview(conn: sqlite3.Connection) -> dict:
    asins = [item["asin"] for item in FITMENTS]
    marks = ",".join("?" for _ in asins)
    return {
        "database": str(DB_PATH),
        "source": SOURCE_NAME,
        "platforms": [dict(row) for row in conn.execute("select * from platforms where platform_name in ('Mini Bike','LS Engine') order by id")],
        "current_fitments": [
            dict(row)
            for row in conn.execute(
                f"select * from asin_platform_fitments where upper(asin) in ({marks}) order by asin,id",
                tuple(asins),
            )
        ],
        "planned_fitments": FITMENTS,
    }


def apply_import() -> dict:
    backup_path = snapshot_database()
    created_at = datetime.now().isoformat(timespec="seconds")
    platform_ids: dict[str, int] = {}
    with connect(DB_PATH) as conn:
        conn.execute("begin immediate")
        for key, data in PLATFORMS.items():
            existing = find_platform(conn, data["match_name"])
            image_row = conn.execute(
                "select image_url from product_edits where upper(asin)=?",
                (data["image_from_asin"],),
            ).fetchone()
            image_url = str((image_row["image_url"] if image_row else "") or "").strip()
            values = (
                data["platform_type"],
                data["platform_name"],
                data["manufacturer"],
                data["platform_family"],
                data["platform_codes"],
                data["system_type"],
                data["representative_vehicles"],
                data["platform_description"],
                image_url,
                data["notes"],
                created_at,
            )
            if existing:
                platform_id = int(existing["id"])
                conn.execute(
                    """
                    update platforms
                    set platform_type=?,platform_name=?,manufacturer=?,platform_family=?,platform_codes=?,system_type=?,
                        representative_vehicles=?,platform_description=?,image_url=?,notes=?,updated_at=?
                    where id=?
                    """,
                    (*values, platform_id),
                )
            else:
                cur = conn.execute(
                    """
                    insert into platforms(
                        platform_type,platform_name,manufacturer,platform_family,platform_codes,system_type,
                        representative_vehicles,platform_description,image_url,notes,created_at,updated_at
                    ) values(?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (*values[:-1], created_at, created_at),
                )
                platform_id = int(cur.lastrowid)
            platform_ids[key] = platform_id
            for raw_text, link_note in data["vehicle_links"]:
                link = conn.execute(
                    """
                    select id from platform_vehicle_links
                    where platform_id=? and vehicle_id is null and lower(trim(coalesce(raw_vehicle_text,'')))=lower(trim(?))
                    limit 1
                    """,
                    (platform_id, raw_text),
                ).fetchone()
                if link:
                    conn.execute(
                        "update platform_vehicle_links set link_note=?,updated_at=? where id=?",
                        (link_note, created_at, link["id"]),
                    )
                else:
                    conn.execute(
                        """
                        insert into platform_vehicle_links(platform_id,vehicle_id,raw_vehicle_text,link_note,created_at,updated_at)
                        values(?,null,?,?,?,?)
                        """,
                        (platform_id, raw_text, link_note, created_at, created_at),
                    )

        for item in FITMENTS:
            platform_id = platform_ids[item["platform_key"]]
            platform = conn.execute("select * from platforms where id=?", (platform_id,)).fetchone()
            existing = conn.execute(
                "select id from asin_platform_fitments where upper(asin)=? and platform_id=? order by id limit 1",
                (item["asin"], platform_id),
            ).fetchone()
            fitment_values = (
                platform["platform_name"],
                platform["platform_type"],
                "High",
                f"Company AI fitment summary: {SOURCE_NAME}",
                item["note"],
                "Imported",
                created_at,
            )
            if existing:
                conn.execute(
                    """
                    update asin_platform_fitments
                    set platform_name=?,platform_type=?,fitment_confidence=?,fitment_source=?,fitment_note=?,verified_status=?,updated_at=?
                    where id=?
                    """,
                    (*fitment_values, existing["id"]),
                )
            else:
                conn.execute(
                    """
                    insert into asin_platform_fitments(
                        asin,platform_id,platform_name,platform_type,fitment_confidence,fitment_source,
                        fitment_note,verified_status,created_at,updated_at
                    ) values(?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        item["asin"], platform_id, platform["platform_name"], platform["platform_type"],
                        "High", f"Company AI fitment summary: {SOURCE_NAME}", item["note"], "Imported", created_at, created_at,
                    ),
                )
            conn.execute(
                """
                insert into product_edits(asin,vehicle_fitment,fitment_models,fitment_type,notes,updated_at)
                values(?,?,?,?,?,?)
                on conflict(asin) do update set
                    vehicle_fitment=excluded.vehicle_fitment,
                    fitment_models=excluded.fitment_models,
                    fitment_type=excluded.fitment_type,
                    notes=case
                        when trim(coalesce(product_edits.notes,''))='' then excluded.notes
                        when instr(product_edits.notes, ?) > 0 then product_edits.notes
                        else product_edits.notes || char(10) || excluded.notes
                    end,
                    updated_at=excluded.updated_at
                """,
                (
                    item["asin"], item["summary"], item["models"], "engine_platform",
                    f"适配来源：{SOURCE_NAME}。{item['note']}", created_at, SOURCE_NAME,
                ),
            )
        conn.commit()

    with connect(DB_PATH) as conn:
        asins = [item["asin"] for item in FITMENTS]
        marks = ",".join("?" for _ in asins)
        verified_fitments = [
            dict(row)
            for row in conn.execute(
                f"""
                select apf.asin,apf.fitment_confidence,apf.fitment_source,apf.verified_status,
                       p.id as platform_id,p.platform_name,p.platform_family,p.platform_codes
                from asin_platform_fitments apf join platforms p on p.id=apf.platform_id
                where upper(apf.asin) in ({marks}) order by p.id,apf.asin
                """,
                tuple(asins),
            )
        ]
        verified_products = [
            dict(row)
            for row in conn.execute(
                f"select asin,fitment_type,vehicle_fitment,fitment_models from product_edits where upper(asin) in ({marks}) order by asin",
                tuple(asins),
            )
        ]
        link_counts = [
            dict(row)
            for row in conn.execute(
                """
                select p.id,p.platform_name,count(pvl.id) as representative_link_count
                from platforms p left join platform_vehicle_links pvl on pvl.platform_id=p.id
                where p.id in (?,?) group by p.id,p.platform_name order by p.id
                """,
                (platform_ids["mini_bike"], platform_ids["ls_engine"]),
            )
        ]
    if len(verified_fitments) != 5 or len(verified_products) != 5:
        raise RuntimeError("Verification failed: expected five platform and product records.")
    return {
        "ok": True,
        "backup": str(backup_path),
        "platform_ids": platform_ids,
        "fitments": verified_fitments,
        "products": verified_products,
        "platform_link_counts": link_counts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Import five ASINs as two platform-level fitment groups.")
    parser.add_argument("--apply", action="store_true", help="Create a snapshot and write changes to production database.")
    args = parser.parse_args()
    if args.apply:
        result = apply_import()
    else:
        with connect(DB_PATH) as conn:
            result = preview(conn)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
