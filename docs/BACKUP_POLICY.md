# AutoMarketIntel Backup Policy

Backups must preserve the local system without creating large Excel workbooks.

## Default Strategy

- GitHub stores code and documentation.
- SQLite stores system data.
- Raw uploads stay in `data/uploads/`.
- Full project backups are created manually by compressing the whole project folder and naming the archive by date.

## Active Data Locations

```text
data/product_selection.sqlite
data/database/automarketintel.sqlite
data/uploads/
```

Do not delete either SQLite database during migration.

## Removed Workflow

The system no longer creates Excel backup workbooks or master Excel exports.

Removed from the active app:

- `导出主控表 Excel` button
- `/api/export`
- `/api/export/build`
- Excel-generating backup flow

Excel files are still supported as import sources when parsing SellerSprite, Keepa, category reports, CSV, and related source files.

## SQLite Backup Export / Restore

The active backup format is SQLite.

The Files page provides:

- Export SQLite database backup: downloads a timestamped `.sqlite` snapshot.
- Check backup file: validates SQLite format, integrity, required core tables, and table counts without modifying current data.
- Import and restore database: replaces the current SQLite database after two confirmations.

Restore behavior:

- The restore is a full database replacement, not a merge.
- The system creates a `Before_Restore_DB_YYYYMMDD_HHMMSS.sqlite` snapshot before replacing the current database.
- Required core tables are checked before restore.
- This avoids mixing backup rows into current data, which is the main way data pollution would happen.

## Full Project Backup

For complete recovery, manually compress the whole project folder and name the archive by date.

## GitHub Rule

Do not commit generated ZIP files, exported Excel files, `.venv`, cache folders, or raw uploads.
