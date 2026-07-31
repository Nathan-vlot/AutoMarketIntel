from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "production" / "prod.sqlite"
BACKUP_DIR = DB_PATH.parent / "database_backups"
CATEGORY_ID = 20
NOW = datetime.now().replace(microsecond=0).isoformat()


SEGMENTS = {
    "B000630I6C": {
        "segment": "GM SBC/BBC/90° V6 · 168齿错位孔启动机",
        "confidence": "High",
        "reason": "PROFORM 66268 官方说明明确为 GM small-block / big-block V8、90° V6，14英寸168齿飞轮及错位安装孔。",
        "url": "https://www.proformparts.com/images/ePIM/original/66268-Gear-Reduction-Starter-Instructions-072122.pdf",
        "overview": "GM 传统小缸体/大缸体 V8 与 90° V6 高扭减速启动机；必须核对 168 齿飞轮和错位孔位。",
    },
    "B003O8DNEU": {
        "segment": "GM SBC/BBC · 153/168齿可调高扭启动机",
        "confidence": "High",
        "reason": "CVR 5323M 官方页明确适配 Chevrolet 153/168齿飞轮；直孔安装要求缸体具有对应钻孔。",
        "url": "https://www.cvrproducts.com/product/chevy-153-168-tooth-flywheel-maximum/",
        "overview": "Chevrolet 传统发动机高扭启动机，覆盖 153/168 齿；安装前需核对缸体直孔/错位孔和钟罩空间。",
    },
    "B003TPHPH4": {
        "segment": "Ford Windsor/Cleveland · 157/164齿启动机",
        "confidence": "High",
        "reason": "Ford Performance M-11000-B51 官方页明确覆盖多数 289/302/351W/351C，并列出157/164齿及变速箱条件。",
        "url": "https://performanceparts.ford.com/part/M-11000-B51",
        "overview": "Ford 289/302/351W/351C 1.4kW 高扭迷你启动机；手动/自动变速箱对应齿数条件不同。",
    },
    "B001AH3JPK": {
        "segment": "Chrysler LA/B/RB · 318-440高扭启动机",
        "confidence": "High",
        "reason": "Holley/MSD 5098 官方页明确为 Chrysler small/big block 318–440，Denso式、4.4:1减速。",
        "url": "https://www.holley.com/products/electrical/starters/parts/5098",
        "overview": "Chrysler LA 小缸体及 B/RB 大缸体 318–440 高扭启动机；不应映射到现代 HEMI 车型。",
    },
    "B078WGYF94": {
        "segment": "Ford FE · 390/427/428高扭启动机",
        "confidence": "High",
        "reason": "现有商品标题明确限定 Ford FE 390/427/428、4.4:1减速；保持发动机平台级归类，不新建单ASIN平台。",
        "url": "https://www.amazon.com/dp/B078WGYF94",
        "overview": "Ford FE 390/427/428 高扭启动机；属于经典 FE 发动机应用，不等同于 Ford Windsor/Cleveland。",
    },
}

UNRESOLVED = {
    "B099X4DX6P",
    "B099X5HYTK",
    "B000VVVJWQ",
    "B00202HYJQ",
    "B000CCFK1U",
}

PLATFORM_LINKS = [
    (
        "B000630I6C", 9, "High", "PROFORM 66268 official instructions",
        "关联 GM SBC 子集；产品同时覆盖 BBC 与 90° V6，但必须使用14英寸168齿飞轮和错位孔位。",
    ),
    (
        "B003O8DNEU", 9, "High", "CVR 5323M official product page",
        "关联 GM SBC 子集；产品也覆盖传统 Chevy BBC。153/168齿与直孔/错位孔条件需逐车核对。",
    ),
    (
        "B003TPHPH4", 26, "High", "Ford Performance M-11000-B51 official page",
        "适配多数 Ford 289/302/351W Windsor；官方同时列出351C。157/164齿需按变速箱核对。",
    ),
    (
        "B001AH3JPK", 27, "High", "Holley/MSD 5098 official page",
        "关联 Chrysler LA 318/340/360 子集；产品范围还包括 B/RB 大缸体直至440，不代表现代 HEMI。",
    ),
]

PLATFORM_URLS = [
    (9, SEGMENTS["B000630I6C"]["url"], "PROFORM 66268 官方安装说明", "168齿、错位孔、GM SBC/BBC/90° V6"),
    (9, SEGMENTS["B003O8DNEU"]["url"], "CVR 5323M 官方产品页", "Chevy 153/168齿高扭启动机"),
    (26, SEGMENTS["B003TPHPH4"]["url"], "Ford Performance B51 官方页", "289/302/351W/351C及飞轮齿数条件"),
    (27, SEGMENTS["B001AH3JPK"]["url"], "Holley/MSD 5098 官方页", "Chrysler 318–440应用范围"),
]


def row_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None


def upsert_platform_fitment(
    conn: sqlite3.Connection,
    asin: str,
    platform_id: int,
    confidence: str,
    source: str,
    note: str,
) -> None:
    platform = conn.execute(
        "select platform_name, platform_type from platforms where id=?", (platform_id,)
    ).fetchone()
    if platform is None:
        raise RuntimeError(f"Missing platform id={platform_id}")
    existing = conn.execute(
        "select id from asin_platform_fitments where upper(asin)=? and platform_id=? order by id limit 1",
        (asin.upper(), platform_id),
    ).fetchone()
    values = (
        platform["platform_name"], platform["platform_type"], confidence, source, note,
        "Verified", NOW,
    )
    if existing:
        conn.execute(
            """
            update asin_platform_fitments
               set platform_name=?, platform_type=?, fitment_confidence=?, fitment_source=?,
                   fitment_note=?, verified_status=?, updated_at=?
             where id=?
            """,
            values + (existing["id"],),
        )
    else:
        conn.execute(
            """
            insert into asin_platform_fitments(
                asin, platform_id, platform_name, platform_type, fitment_confidence,
                fitment_source, fitment_note, verified_status, created_at, updated_at
            ) values(?,?,?,?,?,?,?,?,?,?)
            """,
            (asin, platform_id) + values[:-1] + (NOW, NOW),
        )


def upsert_platform_url(
    conn: sqlite3.Connection, platform_id: int, url: str, label: str, notes: str
) -> None:
    existing = conn.execute(
        "select id from platform_urls where platform_id=? and url=? order by id limit 1",
        (platform_id, url),
    ).fetchone()
    if existing:
        conn.execute(
            "update platform_urls set label=?, notes=?, updated_at=? where id=?",
            (label, notes, NOW, existing["id"]),
        )
    else:
        conn.execute(
            "insert into platform_urls(platform_id,url,label,notes,created_at,updated_at) values(?,?,?,?,?,?)",
            (platform_id, url, label, notes, NOW, NOW),
        )


def upsert_mustang_fitment(conn: sqlite3.Connection) -> None:
    asin = "B003TPHPH4"
    vehicle = conn.execute("select * from vehicles where id=199").fetchone()
    if vehicle is None or vehicle["brand"] != "Ford" or "Mustang" not in (vehicle["model"] or ""):
        raise RuntimeError("Expected company-library Ford Mustang vehicle id=199 is unavailable")
    existing = conn.execute(
        "select id from asin_fitments where upper(asin)=? and vehicle_id=199 order by id limit 1",
        (asin,),
    ).fetchone()
    values = (
        vehicle["brand"], vehicle["model"], vehicle["generation"], vehicle["chassis_code"],
        1983, 1993, "5.0L 302 Windsor V8", "5.0L V8 only",
        "Medium", "Ford Performance B51 official engine fitment + company vehicle library",
        "仅关联 Fox Body 5.0L/302 子集；157齿手动或157/164齿自动需核对，2.3L等其他发动机不适配。",
        "Needs vehicle-level verification", NOW,
    )
    if existing:
        conn.execute(
            """
            update asin_fitments set brand=?,model=?,generation=?,chassis_code=?,year_start=?,year_end=?,
                engine_code=?,trim=?,fitment_confidence=?,fitment_source=?,fitment_note=?,verified_status=?,updated_at=?
            where id=?
            """,
            values + (existing["id"],),
        )
    else:
        conn.execute(
            """
            insert into asin_fitments(
                asin,vehicle_id,brand,model,generation,chassis_code,year_start,year_end,engine_code,trim,
                fitment_confidence,fitment_source,fitment_note,verified_status,created_at,updated_at
            ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (asin, 199) + values[:-1] + (NOW, NOW),
        )


def main() -> None:
    if not DB_PATH.exists():
        raise FileNotFoundError(DB_PATH)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = BACKUP_DIR / f"prod-before-cat16-starter-fitment-{stamp}.sqlite"
    shutil.copy2(DB_PATH, backup_path)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            category = conn.execute(
                "select id,category_code from category_market_library where id=?", (CATEGORY_ID,)
            ).fetchone()
            if category is None or category["category_code"] != "cat16":
                raise RuntimeError("Category 20 is not cat16; refusing to write")

            found = {
                row["asin"].upper()
                for row in conn.execute(
                    "select asin from category_related_asin where category_id=?", (CATEGORY_ID,)
                )
            }
            expected = set(SEGMENTS) | UNRESOLVED
            if found != expected:
                raise RuntimeError(f"CAT16 sample set changed: found={sorted(found)}")

            conn.execute(
                """
                update category_market_library
                   set category_name_en=?, category_keywords=?, analysis_period=?,
                       market_evaluation=?, market_evaluated_at=?, updated_at=?
                 where id=?
                """,
                (
                    "High-Performance Starters",
                    "high torque starter, mini starter, gear reduction starter, SBC starter, BBC starter, Ford starter, Mopar starter, 153 tooth, 168 tooth",
                    "Modification-only sample + engine/flywheel-interface segmentation 2026-07-17",
                    "该市场按发动机家族、飞轮齿数、安装孔位及变速箱接口判断，不能仅按车型名称合并。当前10个样品中5个已有可靠型号证据，5个仍缺标题/料号。优先研究GM传统SBC/BBC的153/168齿高扭启动机；Ford与Mopar属于更分散的经典车长尾。开品前必须核验飞轮齿数、孔位、钟罩/排气头段间隙及压缩比需求。",
                    NOW, NOW, CATEGORY_ID,
                ),
            )

            for asin, data in SEGMENTS.items():
                conn.execute(
                    """
                    update category_related_asin
                       set market_segment=?, market_segment_group=?, classification_confidence=?,
                           classification_reason=?, classified_at=?, source_url=?,
                           product_overview=case when coalesce(trim(product_overview),'')='' then ? else product_overview end
                     where category_id=? and upper(asin)=?
                    """,
                    (
                        data["segment"], "车型/平台专用改装", data["confidence"], data["reason"],
                        NOW, data["url"], data["overview"], CATEGORY_ID, asin,
                    ),
                )

            for asin in UNRESOLVED:
                conn.execute(
                    """
                    update category_related_asin
                       set market_segment=?, market_segment_group=?, classification_confidence=?,
                           classification_reason=?, classified_at=?, source_url=coalesce(source_url,?)
                     where category_id=? and upper(asin)=?
                    """,
                    (
                        "待核验型号/发动机接口", "车型/平台专用改装", "Pending",
                        "当前样品只有ASIN、品牌或价格，缺少可核验标题/厂商料号；暂不写入车型或发动机平台，防止误配。",
                        NOW, f"https://www.amazon.com/dp/{asin}", CATEGORY_ID, asin,
                    ),
                )

            for args in PLATFORM_LINKS:
                upsert_platform_fitment(conn, *args)
            for args in PLATFORM_URLS:
                upsert_platform_url(conn, *args)
            upsert_mustang_fitment(conn)

        verification = {
            "backup": str(backup_path),
            "category": row_dict(conn.execute(
                "select id,category_code,category_name_en,analysis_period,product_count,monthly_sales,monthly_revenue,market_evaluation from category_market_library where id=?",
                (CATEGORY_ID,),
            ).fetchone()),
            "segments": [
                dict(row) for row in conn.execute(
                    """
                    select market_segment,classification_confidence,count(*) as asin_count
                      from category_related_asin where category_id=?
                     group by market_segment,classification_confidence
                     order by asin_count desc,market_segment
                    """,
                    (CATEGORY_ID,),
                )
            ],
            "platform_fitments": [
                dict(row) for row in conn.execute(
                    """
                    select f.asin,f.platform_id,p.platform_name,f.fitment_confidence,f.verified_status
                      from asin_platform_fitments f join platforms p on p.id=f.platform_id
                     where f.asin in (?,?,?,?) order by f.asin,f.platform_id
                    """,
                    tuple(item[0] for item in PLATFORM_LINKS),
                )
            ],
            "vehicle_fitment": row_dict(conn.execute(
                "select asin,vehicle_id,brand,model,year_start,year_end,engine_code,trim,fitment_confidence from asin_fitments where asin=? and vehicle_id=199",
                ("B003TPHPH4",),
            ).fetchone()),
            "unresolved_links": {
                "platform": conn.execute(
                    f"select count(*) from asin_platform_fitments where asin in ({','.join('?' for _ in UNRESOLVED)})",
                    tuple(sorted(UNRESOLVED)),
                ).fetchone()[0],
                "vehicle": conn.execute(
                    f"select count(*) from asin_fitments where asin in ({','.join('?' for _ in UNRESOLVED)})",
                    tuple(sorted(UNRESOLVED)),
                ).fetchone()[0],
            },
        }
        print(json.dumps(verification, ensure_ascii=False, indent=2))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
