# AutoMarketIntel Version Log

## v0.5 Stable

Date: 2026-06-29

Scope:

- Restored and stabilized the project after moving to a new computer on 2026-06-26.
- Made local paths project-relative so the app no longer depends on the old Windows user folder.
- Updated install/start scripts to prefer Python 3.14 while supporting Python 3.12+.
- Split OCR dependencies into optional requirements so ONNX/OCR compatibility does not block the main system.
- Added sample CR3 metrics for category market analysis: effective-sample Top3 ASIN monthly revenue divided by effective-sample total monthly revenue.
- Added UI display for sample CR3, effective sample count, effective sample GMV, and Top3 ASIN details.
- Fixed SellerSprite importer encoding damage that caused Python syntax errors.
- Delayed OCR engine import so core app startup works even when OCR runtime DLLs are unavailable.

Compatibility:

- Existing startup flow remains `start.bat`.
- Existing SQLite data remains in `data/product_selection.sqlite`.
- OCR remains available when optional dependencies work, but the main system no longer depends on OCR at startup.

## v0.4 Stable

Date: 2026-06-25

Scope:

- Stable baseline before the 2026-06-26 computer transfer.
- Current `main` and the previous `v0.4-stable` ref pointed at the same commit before the v0.5 recovery work.

## v0.3 Stable

Date: 2026-06-11

Scope:

- Intermediate stable checkpoint for the local FastAPI + SQLite product-selection console.
- Continued category opportunity, product library, vehicle/platform fitment, and scoring workflow development.

## v0.2 Phase 1

Date: 2026-06-05

Scope:

- Created target v0.2 folder structure.
- Added documentation for project structure, data dictionary, and backup policy.
- Kept legacy `app.py`, static UI, and `data/product_selection.sqlite` in place.

Compatibility:

- Existing startup flow remains `start.bat` or `python app.py`.
- No legacy data was moved or deleted.

## v0.2 Backup Simplification

Date: 2026-06-05

Scope:

- Simplified backup structure to `data/database`, `data/exports`, and `data/uploads`.
- Removed the requirement to keep old backup archives after user confirmed they are not needed.
- Kept default workflow focused on Excel export; full project backups are manual date-named folder archives.

## v0.1 Stable

Baseline:

- FastAPI + SQLite + local static frontend.
- Upload/import flow for Excel, CSV, screenshot OCR, and pasted product text.
- ASIN product library, product detail page, trend analysis, profit estimation, forecast, scoring history, and backups.
