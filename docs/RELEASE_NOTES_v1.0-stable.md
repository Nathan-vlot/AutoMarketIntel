# v1.0-stable Release Notes

Date: 2026-07-14

## Summary

`v1.0-stable` is the first stable delivery checkpoint for AutoMarketIntel as a North America automotive aftermarket product selection system.

The system now supports a usable workflow from category discovery, Market Analysis import, ASIN review, vehicle/platform fitment, scoring, and review presentation.

## Core Workflow

1. Import or create category opportunity records.
2. Use Market Analysis ASIN samples as the main sample pool.
3. Review and exclude irrelevant samples.
4. Add or enrich ASIN product records.
5. Link ASINs to vehicle or engine/platform fitment.
6. Compare category opportunity with Amazon Opportunity Score V1.0 and Hill scoring.
7. Use system pages and generated slides for review meetings.

## Important Features

- Category opportunity pool with retained-sample sales and revenue metrics.
- ASIN product library with text paste, ASIN input, Amazon URL support, and image/title caching.
- Vehicle library and engine/platform library.
- Excel fitment import for vehicle-specific accessories.
- Semi-automatic fitment evidence flow.
- Production/test database separation.
- Background enrichment for category ASIN images and vehicle Wikipedia images/summaries.
- Hill scoring standard stored as a skill-style scoring document.
- V1.0 stage review deck.

## Known Notes

- Amazon page image scraping can be limited by robot check pages. The system now runs it slowly in the background and pauses on robot-check responses.
- Vehicle Wikipedia enrichment is supporting evidence only; it must not replace final user fitment confirmation for high-risk fitment decisions.
- Some historical records may still contain earlier imported naming variants. V1.0 keeps these records instead of destructive cleanup.

## Backup Assets

The local V1.0 archive should include:

- Source code and static frontend.
- Documentation and scoring skill files.
- Scripts used for data repair/import.
- `prod.sqlite` snapshot.
- `test.sqlite` snapshot when present.
- Release manifest.

The archive intentionally excludes:

- `.venv`
- Python cache folders
- raw upload caches
- repeated historical backup folders
