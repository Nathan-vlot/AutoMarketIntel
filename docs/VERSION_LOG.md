# AutoMarketIntel Version Log

## v1.0 Stable

Date: 2026-07-14

Scope:

- Established AutoMarketIntel as a North America automotive aftermarket product selection system.
- Added production/test database separation and fixed production service access through `172.21.24.25:8000`.
- Added Amazon Opportunity Score V1.0 and Hill scoring support.
- Standardized Market Analysis as the core category sample basis.
- Added ASIN product library enrichment, category sample image fallback, and background ASIN image backfill.
- Added vehicle/platform fitment workflows, Excel fitment imports, and background vehicle Wikipedia image/summary enrichment.
- Added V1.0 release notes and local release archive process.

Compatibility:

- Production database remains `data/production/prod.sqlite`.
- Test database remains `data/test/test.sqlite`.
- Existing V0.x tags are kept for historical rollback.

## Backup Export Cleanup

Date: 2026-06-30

Scope:

- Removed the master Excel export workflow from the active system.
- Removed Excel-generating backup endpoints.
- Kept Excel/CSV upload parsing for SellerSprite, Keepa, and category report imports.
- SQLite remains the source of truth; full backups are manual project-folder archives.
- Added timestamped SQLite database backup export, backup validation, and guarded full-database restore.

## v0.6 Stable Requirements Backlog

Date: 2026-06-29

Scope:

- Recorded the pending fixed-bucket monthly sales scoring standard for market demand.
- No runtime scoring logic was changed.
- See `docs/SCORING_STANDARDS.md` for the archived requirement and current-system comparison.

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

- Simplified backup structure to `data/database` and `data/uploads`.
- Removed the requirement to keep old backup archives after user confirmed they are not needed.
- Current workflow uses SQLite as the system source of truth; full project backups are manual date-named folder archives.

## v0.1 Stable

Baseline:

- FastAPI + SQLite + local static frontend.
- Upload/import flow for Excel, CSV, screenshot OCR, and pasted product text.
- ASIN product library, product detail page, trend analysis, profit estimation, forecast, scoring history, and backups.
