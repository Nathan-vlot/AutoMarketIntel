# AutoMarketIntel Backup Policy

Backups must preserve local work and make recovery simple without requiring cloud services. The default workflow stays intentionally simple.

## Default Strategy

- GitHub stores code and documentation.
- SQLite stores the system data.
- Excel Export stores the human-readable report view.
- Full project backups are created manually by compressing the whole project folder and naming the archive by date.

## Active Data Locations

```text
data/database/automarketintel.sqlite
data/exports/AutoMarketIntel_Master_YYYYMMDD_HHMMSS.xlsx
data/uploads/
```

The current stable app may still use the legacy SQLite path during migration:

```text
data/product_selection.sqlite
```

Do not delete either database file during migration.

## Full Project Backup

For complete backups, manually compress the whole project folder and name the archive by date.

For normal daily use, click "导出主控表 Excel". The system writes the readable workbook to `data/exports/`.

The web app does not create or list advanced ZIP backups.

## GitHub Rule

Do not commit generated ZIP files, exported Excel files, `.venv`, cache folders, or raw uploads.
