# AutoMarketIntel Version Log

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
