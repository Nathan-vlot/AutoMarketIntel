# AutoMarketIntel Project Structure

AutoMarketIntel v0.2 keeps the current FastAPI + SQLite + static HTML/CSS/JS system lightweight while separating backend code into clearer modules over time.

## Current Compatibility Rule

The legacy root-level `app.py` remains the active entry point during Phase 1. Existing static files and the legacy database are not moved or deleted in this phase.

## Target Structure

```text
AutoMarketIntel/
├── backend/
│   ├── main.py
│   ├── database.py
│   ├── schema.py
│   ├── services/
│   ├── importers/
│   └── routes/
├── static/
├── data/
│   ├── database/
│   ├── uploads/
│   ├── exports/
│   ├── backups/
│   │   ├── sqlite/
│   │   ├── excel/
│   │   ├── json/
│   │   ├── legacy/
│   │   └── zip/
│   └── samples/
├── docs/
├── requirements.txt
├── start.bat
├── install.bat
├── README.md
└── .gitignore
```

## Phase Plan

1. Phase 1: create folders, docs, ignore rules, and dependency list.
2. Phase 2: add `backend/schema.py` and `backend/database.py`; keep legacy `app.py`.
3. Phase 3: add migration script and migration report.
4. Phase 4: keep old page usable while moving APIs into `backend/routes`.
5. Phase 5: add Excel export and light/full backup packages.

## Naming Rules

- Database tables and columns use English names only.
- Python files, functions, and directories use English names.
- Chinese is allowed in web labels, Excel explanations, README, and docs.
