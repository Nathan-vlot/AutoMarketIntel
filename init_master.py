"""One-time init: create or补全 Product Master.xlsx sheets."""
from excel_store import ensure_master_file
from config import PRODUCT_MASTER_PATH

if __name__ == "__main__":
    ensure_master_file()
    print(f"Done. Master file: {PRODUCT_MASTER_PATH}")
    print(f"Exists: {PRODUCT_MASTER_PATH.exists()}")
