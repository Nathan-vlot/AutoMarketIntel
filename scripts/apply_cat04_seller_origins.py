from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "production" / "prod.sqlite"

SELLERS = {
    "Amazon": {
        "country_code": "US", "country_name": "United States", "business_name": "Amazon",
        "business_address": "United States", "source_url": "https://www.amazon.com/",
    },
    "KAX-AUTO Direct": {
        "country_code": "CN", "country_name": "China", "business_name": "KAX-AUTO Direct",
        "business_address": "民治街道樟坑社区青创城C栋1A1, 深圳市, 龙华区, 广东省, 518131, CN",
        "source_url": "https://www.cherrypicksreviews.com/sellers/amazon/mt-auto",
    },
    "PTNHZ": {
        "country_code": "CN", "country_name": "China", "business_name": "PTNHZ",
        "business_address": "瑞安市莘塍街道富池路5号C幢第二层, 温州市, 浙江, 325200, CN",
        "source_url": "https://www.cherrypicksreviews.com/sellers/amazon/ptnhz",
    },
    "MOCARACING": {
        "country_code": "CN", "country_name": "China", "business_name": "Li Chen / MOCARACING",
        "business_address": "No. 605, Gaowang Road, Jintang Village, Zonghan Street, Cixi, Zhejiang 315300, China",
        "source_url": "https://ttabvue.uspto.gov/ttabvue/v?eno=2&mode=frame&pno=91291079&pty=OPP",
    },
    "POCADOM": {
        "country_code": "CN", "country_name": "China", "business_name": "shenzhenshiqianqianjiedianzishangwuyouxiangongsi",
        "business_address": "新桥街道万丰社区大朗山东宝小区16号源兴大厦1003, 深圳市, 宝安区, 广东省, 518000, CN",
        "source_url": "https://www.cherrypicksreviews.com/sellers/amazon/pocadom",
    },
    "Karsewl": {
        "country_code": "CN", "country_name": "China", "business_name": "Karsewl",
        "business_address": "大浪街道新石社区, 石凹村一区73号B104, 深圳市, 龙华区, 广东省, 518000, CN",
        "source_url": "https://www.cherrypicksreviews.com/sellers/amazon/karsewl",
    },
    "Suplander": {
        "country_code": "CN", "country_name": "China", "business_name": "BoZhouYouTeBeiKeJiYouXianGongSi",
        "business_address": "谯城区牛集镇, 大王行政村赵阳庄村27号, 亳州市, 安徽, 236800, CN",
        "source_url": "https://www.sellersnooper.com/seller-profiles/Suplander",
    },
    "xipoqix": {
        "country_code": "CN", "country_name": "China", "business_name": "Changzhouhaozhihaidianzishangwuyouxiangongsi",
        "business_address": "Room 802, Unit A, Building 7, Phoenix Lake Beiyuan, Changzhou, Jiangsu, China",
        "source_url": "https://shop.tiktok.com/us/pdp/xipoqix-5-7ft-side-bed-molle-panel-for-dodge-ram-1500-2019-2026/1732293658014880006",
    },
    "uxcell": {
        "country_code": "HK", "country_name": "Hong Kong", "business_name": "Dragonmarts Company Limited",
        "business_address": "Room 2601 & 12, 26/F, Metroplaza, Tower 2, 223 Hing Fong Road, Kwai Fong, New Territories, 0000, HK",
        "source_url": "https://www.cherrypicksreviews.com/sellers/amazon/uxcell",
    },
    "TIFFAND GOODS": {
        "country_code": "US", "country_name": "United States", "business_name": "TIFFAND GOODS",
        "business_address": "1333 Argonne Dr, Green Bay, WI, 54304, US",
        "source_url": "https://www.cherrypicksreviews.com/sellers/amazon/tiffand-goods",
    },
}


def main() -> int:
    stamp = datetime.now().isoformat(timespec="seconds")
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        select distinct upper(r.asin) asin, r.seller
        from category_related_asin r
        join category_market_library c on c.id=r.category_id
        where lower(c.category_code)='cat04'
          and not exists(select 1 from global_excluded_asin e where upper(e.asin)=upper(r.asin))
        """
    ).fetchall()
    applied = []
    for row in rows:
        info = SELLERS.get(str(row["seller"] or "").strip())
        if not info:
            continue
        conn.execute(
            """
            insert into asin_seller_origin(
                asin,seller_name,business_name,business_address,country_code,country_name,
                product_url,seller_url,source,status,attempts,last_checked_at,last_error
            ) values(?,?,?,?,?,?,?,?,?,?,?,?,?)
            on conflict(asin) do update set seller_name=excluded.seller_name,business_name=excluded.business_name,
                business_address=excluded.business_address,country_code=excluded.country_code,country_name=excluded.country_name,
                product_url=excluded.product_url,seller_url=excluded.seller_url,source=excluded.source,status='ok',
                last_checked_at=excluded.last_checked_at,last_error=''
            """,
            (
                row["asin"], row["seller"], info["business_name"], info["business_address"],
                info["country_code"], info["country_name"], f"https://www.amazon.com/dp/{row['asin']}",
                info["source_url"], "public_seller_address_research", "ok", 1, stamp, "",
            ),
        )
        applied.append((row["asin"], row["seller"], info["country_code"]))
    conn.commit()
    summary = conn.execute(
        """
        select count(distinct r.asin) total,
               count(distinct case when length(coalesce(o.country_code,''))>0 then r.asin end) identified,
               count(distinct case when o.country_code='CN' then r.asin end) china
        from category_related_asin r
        join category_market_library c on c.id=r.category_id
        left join asin_seller_origin o on upper(o.asin)=upper(r.asin)
        where lower(c.category_code)='cat04'
        """
    ).fetchone()
    print(f"applied={len(applied)} total={summary['total']} identified={summary['identified']} china={summary['china']}")
    for item in applied:
        print(" | ".join(item))
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
