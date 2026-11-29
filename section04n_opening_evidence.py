"""Section 04N — read-only opening-balance evidence carried from Stage 1B.

No entry is posted, reclassified or assumed to be a verified debt.
"""
from datetime import date
from pathlib import Path
import pandas as pd

from opening_balance_review_v1 import load_openings, evidence_view


def opening_balance_inventory(register, source_path, reporting_start):
    path = Path(source_path)
    start = pd.Timestamp(reporting_start).date()
    data = load_openings(str(path))
    balances = data["balances"]
    ids = set(register["Tenancy_ID"].astype(str))
    frame = evidence_view(register, data, start)
    out = []
    for _, row in frame.iterrows():
        tenancy_id = str(row["Tenancy_ID"])
        source = balances.get(tenancy_id, {})
        state = str(row["Opening_Status"])
        out.append({
            "tenancy_id": tenancy_id,
            "tenant": str(row["Tenant Name"]),
            "unit": str(int(row["Shop #"])) if pd.notna(row["Shop #"]) else None,
            "source_recorded": tenancy_id in balances,
            "as_of": source.get("as_of"),
            "signed_balance_ksh": (
                round(int(source["amount_cents"]) / 100, 2)
                if "amount_cents" in source else None
            ),
            "evidence": source.get("evidence"),
            "stage1b_status": state,
            "date_matches_statement_start": source.get("as_of") == start.isoformat(),
            "financially_posted": False,
            "reconciled_debt": False,
        })
    orphans = [
        {"tenancy_id": k, "as_of": v.get("as_of"),
         "signed_balance_ksh": (round(int(v["amount_cents"]) / 100, 2)
                                if "amount_cents" in v else None),
         "evidence": v.get("evidence"),
         "issue": "Saved Stage 1B identity absent from current tenancy history"}
        for k, v in balances.items() if k not in ids
    ]
    return {
        "source_file_exists": path.is_file(),
        "source_file": path.name,
        "source_records": len(balances),
        "historical_audit_events": len(data["history"]),
        "date_aligned_evidence": sum(x["date_matches_statement_start"] for x in out),
        "unmatched_tenancy_identifiers": orphans,
        "tenancy_evidence": out,
        "financial_postings_created": 0,
        "verified_ledger_opening_balances": 0,
        "verification_note": "Stage 1B records are preserved evidence only; no debt inferred or posted.",
    }
