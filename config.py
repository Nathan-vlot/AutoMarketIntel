from pathlib import Path

# Master workbook path — all data flows through this file
PRODUCT_MASTER_PATH = Path(r"C:\Users\suncent\Documents\Product Master.xlsx")

# Default folder for SellerSprite exports (optional path import)
DEFAULT_IMPORT_DIR = Path(
    r"C:\Users\suncent\AppData\Roaming\ziniaobrowserdatas\ziniao browser\精品产品--卖家精灵子账号01"
)

SHEETS = {
    "master": "ASIN_Master",
    "sales_monthly": "Sales_Monthly",
    "sales_yearly": "Sales_Yearly",
    "sales_yoy": "Sales_YoY",
    "bsr": "BSR_History",
    "manual": "Manual_Extra",
    "import_log": "Import_Log",
    "scorecard": "Scorecard",
}

HEADERS = {
    "ASIN_Master": [
        "asin",
        "marketplace",
        "title",
        "category",
        "compliance",
        "fitment_hint",
        "status",
        "notes",
        "created_at",
        "updated_at",
    ],
    "Sales_Monthly": [
        "asin",
        "marketplace",
        "period_month",
        "units",
        "revenue",
        "export_date",
        "source_file",
        "imported_at",
    ],
    "Sales_Yearly": [
        "asin",
        "marketplace",
        "year",
        "units",
        "revenue",
        "export_date",
        "source_file",
        "imported_at",
    ],
    "Sales_YoY": [
        "asin",
        "marketplace",
        "month_num",
        "year",
        "units",
        "export_date",
        "source_file",
        "imported_at",
    ],
    "BSR_History": [
        "asin",
        "marketplace",
        "datetime",
        "bsr_automotive",
        "bsr_shifters",
        "export_date",
        "source_file",
        "imported_at",
    ],
    "Manual_Extra": [
        "asin",
        "snapshot_date",
        "price",
        "rating_avg",
        "rating_count",
        "seller_count",
        "risk_notes",
        "imported_at",
    ],
    "Import_Log": [
        "import_id",
        "source_file",
        "asin",
        "marketplace",
        "export_date",
        "sheets_parsed",
        "rows_written",
        "status",
        "message",
        "imported_at",
    ],
    "Scorecard": [
        "asin",
        "score_date",
        "demand_score",
        "market_score",
        "competition_score",
        "quality_score",
        "feasibility_score",
        "risk_score",
        "total_score",
        "rank",
        "score_version",
        "notes",
    ],
}
