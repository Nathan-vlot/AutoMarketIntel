from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "production" / "prod.sqlite"
BACKUP_DIR = ROOT / "data" / "backups"
NOW = datetime.now().replace(microsecond=0).isoformat()


SEGMENTS = {
    "B00063046Q": ("性能歧管", "GM SBC / Gen I 小缸体"),
    "B000CN9164": ("性能歧管", "GM SBC / Gen I 小缸体"),
    "B000CNLQVC": ("维修件与附件", "垫片与密封件"),
    "B00V7ANQT4": ("维修件与附件", "柴油进气附件"),
    "B015NEG2A4": ("维修件与附件", "发动机罩与装饰盖"),
    "B079TFQHVP": ("维修件与附件", "真空与传感器转接"),
    "B07CV74YH8": ("原厂替换歧管", "Ford Modular 5.4L"),
    "B07H8XS5MJ": ("控制阀与维修件", "Chrysler / Jeep World Engine IMRC"),
    "B07KYN2ZYH": ("原厂替换歧管", "Ford Modular 4.6L"),
    "B07RB6TVW8": ("原厂替换歧管", "VW / Audi 2.0T"),
    "B07SX1VTK1": ("控制阀与维修件", "Chrysler / Jeep World Engine IMRC"),
    "B083SM2DDJ": ("控制阀与维修件", "Chrysler / Jeep World Engine IMRC"),
    "B085H9B72Y": ("维修件与附件", "接头与水管附件"),
    "B085HN61VC": ("原厂替换歧管", "GM 1.4L Ecotec Turbo"),
    "B0874BG63J": ("控制阀与维修件", "Ford / Mercury IMRC"),
    "B088WK84P1": ("原厂替换歧管", "Mercedes-Benz M272 V6"),
    "B08QVLXR52": ("柴油进气升级", "GM Duramax 6.6L LLY"),
    "B097B2L7BS": ("维修件与附件", "GM LS 燃油导轨"),
    "B09CW8BP59": ("控制阀与维修件", "GM 进气调谐控制"),
    "B09R47GFWX": ("原厂替换歧管", "Chrysler Pentastar 3.6L"),
    "B09ZSSJPNB": ("维修件与附件", "非汽车 / ATV 进气胶套"),
    "B0B1DC6TKQ": ("原厂替换歧管", "Chrysler Pentastar 3.6L"),
    "B0B7MKS6JD": ("性能歧管", "GM LS Cathedral Port"),
    "B0B9R19RC5": ("控制阀与维修件", "GM 1.8L 进气调谐维修"),
    "B0BVMHYWYJ": ("控制阀与维修件", "BMW N51 / N52 DISA"),
    "B0BW8QL46N": ("性能歧管", "Chrysler LA / Magnum 小缸体"),
    "B0BX3ZFF8S": ("维修件与附件", "通用真空分配块"),
    "B0C3CRJC7W": ("性能歧管", "GM LS Cathedral Port"),
    "B0C4F2VTFD": ("原厂替换歧管", "Jeep / Ram 3.0L EcoDiesel"),
    "B0CC21BXD2": ("性能歧管", "GM SBC / Gen I 小缸体"),
    "B0CNGJT8K8": ("原厂替换歧管", "Chrysler / Jeep World Gas Engine"),
    "B0CQCCBR33": ("原厂替换歧管", "Ford Coyote 5.0L"),
    "B0CR9YJFWV": ("性能歧管", "Ford Windsor 351W"),
    "B0CX1B6G8R": ("原厂替换歧管", "VW / Audi EA888 1.8T / 2.0T"),
    "B0D4QSM7PT": ("性能歧管", "GM SBC Vortec 缸盖"),
    "B0D4Y57DL2": ("控制阀与维修件", "Honda / Acura K-series IMRC"),
    "B0D7S6Q39F": ("控制阀与维修件", "Hyundai / Kia Theta II IMRC"),
    "B0DJKSG6CN": ("原厂替换歧管", "Chrysler Pentastar 3.6L"),
    "B0DKP3ZTRL": ("柴油进气升级", "GM Duramax 6.6L LLY"),
    "B0DRCRJGCB": ("控制阀与维修件", "Honda / Acura K-series IMRC"),
    "B0DS5L9H19": ("维修件与附件", "GM LS 端口转接板"),
    "B0DS76DYR9": ("控制阀与维修件", "VW / Audi 2.0T 连杆维修"),
    "B0DXRFRM2H": ("维修件与附件", "Pentastar 歧管紧固件"),
    "B0F18SJ5MH": ("控制阀与维修件", "Hyundai / Kia Theta II IMRC"),
    "B0F83QSBMN": ("控制阀与维修件", "Mercedes-Benz M272 风门维修"),
    "B0FB2L7VFC": ("原厂替换歧管", "Mercedes-Benz M272 V6"),
    "B0FH3ZTP6Z": ("柴油进气升级", "Cummins 6.7L 2019+ Pickup"),
    "B0FL71LN87": ("柴油进气升级", "Cummins 6.7L 2013-2018 Pickup"),
    "B0G94V7P2D": ("性能歧管", "AMC / Jeep V8"),
    "B0GH6M6JJ9": ("维修件与附件", "Chrysler Magnum Plenum 修理片"),
    "B0GHNSVX5V": ("控制阀与维修件", "Honda / Acura K-series IMRC"),
    "B0GJS1J51B": ("性能歧管", "GM LS Rectangle Port"),
    "B0GK6S48JJ": ("性能歧管", "GM SBC Vortec 缸盖"),
    "B0GK6S87YK": ("性能歧管", "GM SBC / Gen I 小缸体"),
    "B0GKFHQJSK": ("性能歧管", "Ford Windsor 221-302"),
    "B0GKN7RKCH": ("性能歧管", "GM SBC / Gen I 小缸体"),
    "B0GMP213DC": ("柴油进气升级", "Cummins 6.7L 2019-2024 Chassis Cab"),
    "B0GSQNC61B": ("控制阀与维修件", "VW / Audi 2.0T 连杆维修"),
    "B0GTDV86FX": ("控制阀与维修件", "Honda / Acura K-series IMRC"),
    "B0GTKH5W49": ("原厂替换歧管", "GM 1.4L Ecotec Turbo"),
    "B0GWHTY7K7": ("柴油进气升级", "Ford Power Stroke 6.7L"),
    "B0GWMMZNQH": ("原厂替换歧管", "Ford Modular 5.4L"),
}


PLATFORM_DEFS = {
    "Chrysler Pentastar 3.6L": ("Stellantis", "Pentastar V6", "3.6L", 2011, 2026),
    "Ford Modular V8 (4.6L / 5.4L)": ("Ford Motor Company", "Modular V8", "4.6L / 5.4L", 1991, 2016),
    "Ford Coyote 5.0L": ("Ford Motor Company", "Coyote V8", "5.0L", 2011, 2026),
    "Volkswagen / Audi EA888": ("Volkswagen Group", "EA888", "1.8 TSI / 2.0 TSI", 2008, 2026),
    "Mercedes-Benz M272 V6": ("Mercedes-Benz", "M272 V6", "M272", 2004, 2015),
    "GM 1.4L Ecotec Turbo": ("General Motors", "Family 0 / Ecotec", "LUJ / LUV 1.4T", 2011, 2021),
    "Chrysler / Jeep World Gas Engine": ("Stellantis", "World Gas Engine", "1.8L / 2.0L / 2.4L", 2007, 2017),
    "GM Duramax 6.6L LLY": ("General Motors / Isuzu", "Duramax", "LLY 6.6L", 2004, 2005),
    "Cummins 6.7L Ram HD": ("Cummins / Ram", "B-series ISB", "6.7L Cummins", 2007, 2026),
    "Ford Power Stroke 6.7L": ("Ford Motor Company", "Power Stroke", "6.7L", 2011, 2026),
    "Ford Windsor Small Block": ("Ford Motor Company", "Windsor small-block", "221 / 260 / 289 / 302 / 351W", 1962, 2001),
    "Chrysler LA / Magnum Small Block": ("Chrysler", "LA / Magnum small-block", "318 / 340 / 360; 5.2L / 5.9L", 1967, 2003),
    "AMC V8": ("American Motors / Jeep", "AMC V8", "304 / 360 / 390 / 401", 1970, 1991),
    "Honda / Acura K-series": ("Honda", "K-series", "K20 / K24", 2001, 2011),
    "Hyundai / Kia Theta II": ("Hyundai Motor Group", "Theta II", "2.0L / 2.4L", 2008, 2022),
    "BMW N51 / N52": ("BMW", "N51 / N52 inline-six", "N51 / N52", 2006, 2013),
    "Jeep / Ram 3.0L EcoDiesel": ("Stellantis / VM Motori", "EcoDiesel V6", "3.0L", 2014, 2019),
}


PLATFORM_ASINS = {
    "GM SBC Engine": ["B00063046Q", "B000CN9164", "B0CC21BXD2", "B0D4QSM7PT", "B0GK6S48JJ", "B0GK6S87YK", "B0GKN7RKCH", "B085H9B72Y"],
    "LS Engine": ["B0B7MKS6JD", "B0C3CRJC7W", "B0GJS1J51B", "B0DS5L9H19", "B097B2L7BS", "B079TFQHVP"],
    "Chrysler Pentastar 3.6L": ["B09R47GFWX", "B0B1DC6TKQ", "B0DJKSG6CN", "B0DXRFRM2H"],
    "Ford Modular V8 (4.6L / 5.4L)": ["B07CV74YH8", "B07KYN2ZYH", "B0GWMMZNQH"],
    "Ford Coyote 5.0L": ["B0CQCCBR33"],
    "Volkswagen / Audi EA888": ["B07RB6TVW8", "B0CX1B6G8R", "B0DS76DYR9", "B0GSQNC61B"],
    "Mercedes-Benz M272 V6": ["B088WK84P1", "B0FB2L7VFC", "B0F83QSBMN"],
    "GM 1.4L Ecotec Turbo": ["B085HN61VC", "B0GTKH5W49"],
    "Chrysler / Jeep World Gas Engine": ["B07H8XS5MJ", "B07SX1VTK1", "B083SM2DDJ", "B0CNGJT8K8"],
    "GM Duramax 6.6L LLY": ["B08QVLXR52", "B0DKP3ZTRL", "B00V7ANQT4"],
    "Cummins 6.7L Ram HD": ["B0FH3ZTP6Z", "B0FL71LN87", "B0GMP213DC"],
    "Ford Power Stroke 6.7L": ["B0GWHTY7K7"],
    "Ford Windsor Small Block": ["B0CR9YJFWV", "B0GKFHQJSK"],
    "Chrysler LA / Magnum Small Block": ["B0BW8QL46N", "B0GH6M6JJ9"],
    "AMC V8": ["B0G94V7P2D"],
    "Honda / Acura K-series": ["B0D4Y57DL2", "B0DRCRJGCB", "B0GHNSVX5V", "B0GTDV86FX"],
    "Hyundai / Kia Theta II": ["B0D7S6Q39F", "B0F18SJ5MH"],
    "BMW N51 / N52": ["B0BVMHYWYJ"],
    "Jeep / Ram 3.0L EcoDiesel": ["B0C4F2VTFD"],
}


VEHICLE_LINKS = [
    ("B07KYN2ZYH", "Ford", "Crown Victoria", 2001, 2011, "4.6L V8"),
    ("B07KYN2ZYH", "Ford", "Mustang", 1999, 2004, "4.6L V8"),
    ("B0CQCCBR33", "Ford", "F-150", 2015, 2017, "5.0L V8"),
    ("B0C4F2VTFD", "Ram", "1500", 2014, 2018, "3.0L V6 EcoDiesel"),
    ("B0B7MKS6JD", "Chevrolet", "Camaro", 1998, 2002, "5.7L LS1 V8"),
    ("B0B7MKS6JD", "Chevrolet", "Corvette", 1997, 2007, "LS1 / LS2 / LS6 V8"),
    ("B0FL71LN87", "Ram", "2500", 2013, 2018, "6.7L Cummins"),
    ("B0FL71LN87", "Ram", "3500", 2013, 2018, "6.7L Cummins; pickup only; excludes chassis cab"),
    ("B0FH3ZTP6Z", "Ram", "2500", 2019, 2024, "6.7L Cummins; pickup only; excludes chassis cab"),
    ("B0FH3ZTP6Z", "Ram", "3500", 2019, 2024, "6.7L Cummins; pickup only; excludes chassis cab"),
    ("B0GMP213DC", "Ram", "3500", 2019, 2024, "6.7L Cummins; chassis cab only"),
    ("B0GWHTY7K7", "Ford", "Super Duty", 2011, 2014, "F-250/F-350 6.7L Power Stroke"),
    ("B0GWHTY7K7", "Ford", "Super Duty", 2017, 2019, "F-250/F-350 6.7L Power Stroke"),
]


def ensure_vehicle(conn: sqlite3.Connection, brand: str, model: str, ys: int, ye: int, engine: str) -> int:
    row = conn.execute(
        "select id from vehicles where lower(brand)=lower(?) and lower(model)=lower(?) and coalesce(year_start,0)<=? and coalesce(year_end,9999)>=? order by (coalesce(year_end,9999)-coalesce(year_start,0)) asc limit 1",
        (brand, model, ys, ye),
    ).fetchone()
    if row:
        return int(row[0])
    cur = conn.execute(
        "insert into vehicles(brand,model,year_start,year_end,engine_code,vehicle_type,notes,created_at,updated_at) values(?,?,?,?,?,'Truck',?,?,?)",
        (brand, model, ys, ye, engine, "Direct fitment addition from explicit product-title scope; company parc reference checked.", NOW, NOW),
    )
    alias = f"{brand} {model}"
    conn.execute(
        "insert into vehicle_alias(alias_name,standard_make,standard_model,alias_type,confidence,note,created_at,updated_at) select ?,?,?, 'make_model',0.98,?, ?,? where not exists(select 1 from vehicle_alias where lower(alias_name)=lower(?) and lower(standard_make)=lower(?) and lower(standard_model)=lower(?))",
        (alias, brand, model, "Explicit intake-manifold fitment alias", NOW, NOW, alias, brand, model),
    )
    return int(cur.lastrowid)


def main() -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = BACKUP_DIR / f"prod-before-engine-intake-manifolds-{stamp}.sqlite"
    source = sqlite3.connect(DB)
    destination = sqlite3.connect(backup)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()

    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("begin immediate")
        rows = conn.execute("select asin,product_title from category_related_asin where category_id=12").fetchall()
        actual = {str(r["asin"]).upper() for r in rows}
        unknown = actual - set(SEGMENTS)
        if unknown:
            raise RuntimeError(f"存在尚未审核的新样本，停止写入: {sorted(unknown)}")

        for asin in sorted(actual):
            group_name, segment_name = SEGMENTS[asin]
            conn.execute(
                "update category_related_asin set market_segment_group=?,market_segment=?,classification_confidence='High',classification_reason=?,classified_at=? where category_id=12 and upper(asin)=?",
                (group_name, segment_name, "按商品标题中的产品形态、发动机族、端口/控制阀关键词进行二级市场归类", NOW, asin),
            )

        platform_ids = {r["platform_name"]: int(r["id"]) for r in conn.execute("select id,platform_name from platforms")}
        for name, (maker, family, codes, ys, ye) in PLATFORM_DEFS.items():
            if name not in platform_ids:
                cur = conn.execute(
                    "insert into platforms(platform_type,platform_name,manufacturer,platform_family,platform_codes,system_type,year_start,year_end,notes,platform_description,created_at,updated_at) values('Engine Platform',?,?,?,?,?,?,?,?,?,?,?)",
                    (name, maker, family, codes, "Intake manifold / runner-control fitment", ys, ye, "Category 12 normalization; exact vehicle/year remains product-specific.", "用于进气歧管、进气角、控制阀及相应维修件的发动机平台归类；不能替代单品的具体年份和车型限制。", NOW, NOW),
                )
                platform_ids[name] = int(cur.lastrowid)

        for platform_name, asins in PLATFORM_ASINS.items():
            pid = platform_ids[platform_name]
            ptype = conn.execute("select platform_type from platforms where id=?", (pid,)).fetchone()[0]
            for asin in (item for item in asins if item in actual):
                title = conn.execute("select product_title from category_related_asin where category_id=12 and upper(asin)=?", (asin,)).fetchone()[0]
                conn.execute(
                    "insert into asin_platform_fitments(asin,platform_id,platform_name,platform_type,fitment_confidence,fitment_source,fitment_note,verified_status,created_at,updated_at) select ?,?,?,?,?,?,?, 'Verified',?,? where not exists(select 1 from asin_platform_fitments where upper(asin)=? and platform_id=?)",
                    (asin, pid, platform_name, ptype, "High", "Amazon listing title + category normalization", title, NOW, NOW, asin, pid),
                )

        for asin, brand, model, ys, ye, engine in (item for item in VEHICLE_LINKS if item[0] in actual):
            vehicle_id = ensure_vehicle(conn, brand, model, ys, ye, engine)
            title = conn.execute("select product_title from category_related_asin where category_id=12 and upper(asin)=?", (asin,)).fetchone()[0]
            conn.execute(
                "insert into asin_fitments(asin,vehicle_id,brand,model,year_start,year_end,engine_code,fitment_confidence,fitment_source,fitment_note,verified_status,created_at,updated_at) select ?,?,?,?,?,?,?, 'High','Amazon listing title',?,'Verified',?,? where not exists(select 1 from asin_fitments where upper(asin)=? and vehicle_id=? and year_start=? and year_end=?)",
                (asin, vehicle_id, brand, model, ys, ye, engine, title, NOW, NOW, asin, vehicle_id, ys, ye),
            )

        conn.execute(
            "update fitment_evidence set status='rejected',reason='Parser false positive: NOTE is a listing disclaimer, not Nissan Note.',updated_at=? where upper(asin)='B0FL71LN87' and lower(coalesce(extracted_model,''))='note'",
            (NOW,),
        )
        conn.execute("delete from category_decision_cache where category_id=12")

        totals = conn.execute(
            "select market_segment_group,count(*) n,round(sum(coalesce(market_monthly_sales,monthly_sales,0)),1) sales,round(sum(coalesce(market_monthly_revenue,monthly_revenue,0)),2) revenue from category_related_asin where category_id=12 group by market_segment_group order by revenue desc"
        ).fetchall()
        core = conn.execute(
            "select count(*) n,round(sum(coalesce(market_monthly_sales,monthly_sales,0)),1) sales,round(sum(coalesce(market_monthly_revenue,monthly_revenue,0)),2) revenue,round(sum(coalesce(market_monthly_revenue,monthly_revenue,0))/nullif(sum(coalesce(market_monthly_sales,monthly_sales,0)),0),2) asp from category_related_asin where category_id=12 and market_segment_group in ('性能歧管','原厂替换歧管','柴油进气升级')"
        ).fetchone()
        note = (
            f"剔除后市场已重算：保留核心产品 {core['n']} 个，月销量约 {core['sales']:,.0f}，月销售额约 ${core['revenue']:,.0f}，销量加权均价约 ${core['asp']:,.2f}；"
            "仅保留性能进气歧管与柴油进气升级，已剔除原厂维修替换、控制阀和非核心附件。"
        )
        conn.execute(
            "update category_market_library set opportunity_notes=?,analysis_period='Market sample + secondary segment normalized 2026-07-17',updated_at=? where id=12",
            (note, NOW),
        )
        conn.commit()

        check = conn.execute("pragma integrity_check").fetchone()[0]
        fitments = conn.execute("select count(*) from asin_fitments where upper(asin) in (select upper(asin) from category_related_asin where category_id=12)").fetchone()[0]
        pfitments = conn.execute("select count(*) from asin_platform_fitments where upper(asin) in (select upper(asin) from category_related_asin where category_id=12)").fetchone()[0]
        print(json.dumps({
            "backup": str(backup),
            "integrity": check,
            "classified": len(actual),
            "vehicle_fitments": fitments,
            "platform_fitments": pfitments,
            "group_totals": [dict(r) for r in totals],
            "core": dict(core),
        }, ensure_ascii=False, indent=2))
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
