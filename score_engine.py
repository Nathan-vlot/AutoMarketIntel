"""Score engine placeholder — enable after enough data is accumulated."""

from __future__ import annotations

from config import SHEETS
from excel_store import read_sheet


def preview_score_status() -> dict:
    monthly = read_sheet(SHEETS["sales_monthly"])
    bsr = read_sheet(SHEETS["bsr"])
    scorecard = read_sheet(SHEETS["scorecard"])

    return {
        "enabled": False,
        "message": "Scoring not enabled. Need more Sales/BSR snapshots first.",
        "monthly_rows": len(monthly),
        "bsr_rows": len(bsr),
        "scorecard_rows": len(scorecard),
    }
