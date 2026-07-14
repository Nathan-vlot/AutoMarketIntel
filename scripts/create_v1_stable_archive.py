import json
import os
import shutil
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VERSION = "v1.0-stable"
STAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
RELEASE_DIR = ROOT / "release_artifacts" / VERSION
BACKUP_DIR = ROOT / "data" / "production" / "database_backups"
ARCHIVE_PATH = RELEASE_DIR / f"AutoMarketIntel_{VERSION}_{STAMP}.zip"
MANIFEST_PATH = RELEASE_DIR / f"manifest_{VERSION}_{STAMP}.json"


INCLUDE_FILES = [
    "VERSION",
    "README.md",
    "CHANGELOG.md",
    "requirements.txt",
    "requirements-ocr.txt",
    "install.bat",
    "start.bat",
    "start_prod.py",
    "start_test.py",
    "stop.bat",
    "app.py",
    "config.py",
    "excel_store.py",
    "init_master.py",
    "score_engine.py",
    "seller_sprite_importer.py",
]

INCLUDE_DIRS = [
    "static",
    "docs",
    "scripts",
    "scoring_skills",
]

EXCLUDE_NAMES = {
    "__pycache__",
    ".git",
    ".venv",
    "venv",
    "env",
}

EXCLUDE_SUFFIXES = {
    ".pyc",
    ".pyo",
    ".log",
}


def count_table(db_path: Path, table: str) -> int | None:
    if not db_path.exists():
        return None
    try:
        conn = sqlite3.connect(db_path)
        try:
            return int(conn.execute(f"select count(1) from {table}").fetchone()[0])
        finally:
            conn.close()
    except sqlite3.Error:
        return None


def should_include(path: Path) -> bool:
    parts = set(path.relative_to(ROOT).parts)
    if parts & EXCLUDE_NAMES:
        return False
    if path.suffix.lower() in EXCLUDE_SUFFIXES:
        return False
    return True


def add_file(zf: zipfile.ZipFile, path: Path, arcname: str) -> None:
    if path.exists() and path.is_file() and should_include(path):
        zf.write(path, arcname)


def add_dir(zf: zipfile.ZipFile, folder: Path, arc_prefix: str) -> None:
    if not folder.exists():
        return
    for path in folder.rglob("*"):
        if path.is_file() and should_include(path):
            zf.write(path, f"{arc_prefix}/{path.relative_to(folder).as_posix()}")


def main() -> None:
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)

    prod_db = ROOT / "data" / "production" / "prod.sqlite"
    test_db = ROOT / "data" / "test" / "test.sqlite"
    prod_snapshot = BACKUP_DIR / f"prod_{VERSION}_{STAMP}.sqlite"
    test_snapshot = BACKUP_DIR / f"test_{VERSION}_{STAMP}.sqlite"
    if prod_db.exists():
        shutil.copy2(prod_db, prod_snapshot)
    if test_db.exists():
        shutil.copy2(test_db, test_snapshot)

    manifest = {
        "version": VERSION,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "archive": str(ARCHIVE_PATH),
        "root": str(ROOT),
        "database_snapshots": {
            "production": str(prod_snapshot) if prod_snapshot.exists() else None,
            "test": str(test_snapshot) if test_snapshot.exists() else None,
        },
        "counts": {
            "categories": count_table(prod_db, "category_market_library"),
            "category_related_asin": count_table(prod_db, "category_related_asin"),
            "product_edits": count_table(prod_db, "product_edits"),
            "vehicles": count_table(prod_db, "vehicles"),
            "asin_fitments": count_table(prod_db, "asin_fitments"),
            "platforms": count_table(prod_db, "platforms"),
        },
        "included": {
            "files": INCLUDE_FILES,
            "directories": INCLUDE_DIRS,
            "database_snapshots_inside_archive": True,
        },
        "excluded": [
            ".venv",
            ".git",
            "__pycache__",
            "raw upload caches",
            "historical backup folders",
        ],
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    with zipfile.ZipFile(ARCHIVE_PATH, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for rel in INCLUDE_FILES:
            add_file(zf, ROOT / rel, rel)
        for rel in INCLUDE_DIRS:
            add_dir(zf, ROOT / rel, rel)
        add_file(zf, MANIFEST_PATH, MANIFEST_PATH.name)
        if prod_snapshot.exists():
            add_file(zf, prod_snapshot, f"database_snapshots/{prod_snapshot.name}")
        if test_snapshot.exists():
            add_file(zf, test_snapshot, f"database_snapshots/{test_snapshot.name}")

    print(json.dumps({
        "version": VERSION,
        "archive": str(ARCHIVE_PATH),
        "manifest": str(MANIFEST_PATH),
        "prod_snapshot": str(prod_snapshot) if prod_snapshot.exists() else "",
        "test_snapshot": str(test_snapshot) if test_snapshot.exists() else "",
        "archive_size_mb": round(ARCHIVE_PATH.stat().st_size / 1024 / 1024, 2),
        "counts": manifest["counts"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
