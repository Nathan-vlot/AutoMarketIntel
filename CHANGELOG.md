# Changelog

## v1.1-stable - 2026-07-31

V1.1-stable is the dual-platform migration and market-data consolidation release.

### Added

- Independent Windows and Intel Mac runtime environments: `.venv-win` and `.venv-mac`.
- One-click Intel Mac installation, startup, and shutdown scripts.
- Unified Windows / Intel Mac operating and migration guide.
- Vehicle and engine-platform fitment normalization tools.
- Category secondary-market classification and fitment maintenance tools.
- Seller-origin enrichment, category sales export, and project review data outputs.

### Changed

- Local access now defaults to `127.0.0.1:8000` so network changes do not break startup.
- Category opportunity metrics, concentration, price bands, and market-share displays use the retained effective sample set.
- Product-library display and ASIN fitment presentation were simplified.
- Engine platforms were consolidated into clearer SBC, LT, LS, and GM cylinder-deactivation families.
- Runtime data and virtual environments are excluded from source control and kept in the migration package.

### Data Safety

- Production database remains `data/production/prod.sqlite`.
- A verified migration snapshot is stored at `data/migration_snapshot/prod_mac_intel_migration_20260731.sqlite`.
- The migration folder is intended for transfer and stopped-system backup; run a local copy on the active computer.
- Windows and Mac must not write to the same OneDrive-hosted SQLite database at the same time.

## v1.0-stable - 2026-07-14

V1.0-stable marks the first stable operating version of the North America automotive aftermarket product selection system.

### Added

- Production/test environment split with independent database paths.
- Fixed production entry at `172.21.24.25:8000`.
- Amazon Opportunity Score V1.0 category ranking.
- Hill scoring system as an alternate scoring standard.
- Category opportunity pool based on Market Analysis ASIN samples.
- Incremental category data update flow by ASIN.
- Product library with ASIN text import, Amazon URL import, notes, images, sales, price, rating, and profit-related fields.
- Vehicle library, engine/platform library, and ASIN fitment links.
- Excel-based fitment imports for hood deflector vehicle variants.
- Background category ASIN image backfill.
- Background vehicle Wikipedia image and summary enrichment.
- V1.0 review presentation output.

### Changed

- Market data is treated as the core category sample basis.
- BSR data is retained as reference rather than the primary category ranking basis.
- CR4 uses valid retained sample sales/revenue logic instead of raw BSR order.
- Category sample image display now falls back to product library image data when available.
- Startup scripts now use production configuration instead of hard-coded localhost.

### Data Safety

- SQLite remains the system source of truth.
- Production database: `data/production/prod.sqlite`.
- Test database: `data/test/test.sqlite`.
- Release backup archives include database snapshots but exclude virtual environments and transient cache folders.

## v0.6-stable - 2026-06-30

- Amazon scoring V1.0 checkpoint.
- Scoring requirements and category opportunity ranking work.

## v0.5-stable - 2026-06-29

- Project recovery after moving to a new computer.
- Startup dependency stabilization.
- Sample CR3 display and SellerSprite importer fixes.

## v0.4-stable - 2026-06-25

- Vehicle and platform library backup checkpoint.

## v0.3-stable - 2026-06-11

- Category opportunity pool and sample cleaning checkpoint.

## v0.2-stable - 2026-06-05

- Project structure and backup policy checkpoint.

## v0.1-stable

- Initial local FastAPI + SQLite product selection console baseline.
