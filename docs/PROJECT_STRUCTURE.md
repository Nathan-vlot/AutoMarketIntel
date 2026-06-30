# AutoMarketIntel Project Structure

AutoMarketIntel keeps the current FastAPI + SQLite + static HTML/CSS/JS system lightweight while preserving the active workflow.

## Current Compatibility Rule

The root-level `app.py` remains the active entry point. Existing static files and SQLite data are not moved or deleted.

## Current Structure

```text
AutoMarketIntel/
├── app.py
├── static/
├── data/
│   ├── database/
│   ├── uploads/
│   ├── outputs/
│   ├── category_reports/
│   └── samples/
├── docs/
├── requirements.txt
├── start.bat
├── install.bat
├── README.md
└── .gitignore
```

## Backup Rule

- SQLite is the system source of truth.
- Raw uploads stay in `data/uploads/`.
- The app no longer generates Excel backup workbooks or master Excel exports.
- Full backups are manual project-folder archives.

## Naming Rules

- Database tables and columns use English names only.
- Python files, functions, and directories use English names.
- Chinese is allowed in web labels, README, and docs.
