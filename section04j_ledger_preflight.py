"""Section 04J: read-only ledger destination and duplicate-posting preflight.

No financial posting, database migrations, bank linking, or rent-balance
modifications. Evidence approval is not a posted bank receipt.
"""
from decimal import Decimal
import pandas as pd

REQUIRED = ("tenancies", "bank_movements", "allocation_reviews",
            "reconciliation_movement_links", "reconciliation_decision_events",
            "reconciliation_evidence_sources")


def ledger_preflight(approved_months, live_counts):
    if not isinstance(approved_months, pd.DataFrame):
        raise ValueError("Stage 04I approved-month evidence must be a DataFrame")
    if not isinstance(live_counts, dict) or any(k not in live_counts for k in REQUIRED):
        raise ValueError("Verified live database counts are incomplete")
    if live_counts["reconciliation_decision_events"] != 131 or live_counts["reconciliation_evidence_sources"] != 6:
        raise ValueError("Historical audit evidence totals unexpectedly changed")
    cols = {"Tenant", "Cheque", "Successful bank row ID", "Tenancy ID", "Rent month",
            "Approved rent (KSh)", "Approval status"}
    if not cols.issubset(approved_months.columns):
        raise ValueError("Stage 04I approved-month evidence is incomplete")
    if len(approved_months) != 4:
        raise ValueError("Unexpected number of approved cheque month-components")
    keys = list(zip(approved_months["Successful bank row ID"].astype(str),
                    approved_months["Tenancy ID"].astype(str),
                    approved_months["Rent month"].astype(str)))
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate credit-tenancy-rent-month key; posting blocked")
    if approved_months["Approval status"].ne("APPROVED — NOT POSTED").any():
        raise ValueError("Cheque evidence posting state has changed")
    total = sum((Decimal(str(v)) for v in approved_months["Approved rent (KSh)"]), Decimal("0"))
    if total != Decimal("90000.00"):
        raise ValueError("Approved component total is not KSh 90,000")
    # There is no populated ledger or bank-movement relation to validate
    # against. Zero counts are informative, NOT positive confirmation that a
    # cheque has not been posted in some other accounting system.
    destination_present = (live_counts["tenancies"] > 0 and
                           live_counts["bank_movements"] > 0)
    can_check_allocations = (destination_present and live_counts["allocation_reviews"] > 0)
    preview = approved_months.loc[:, [
        "Tenant", "Cheque", "Successful bank row ID", "Tenancy ID",
        "Rent month", "Approved rent (KSh)"
    ]].copy()
    preview["Proposed operation"] = "RENT CREDIT — PREVIEW ONLY"
    preview["Posting status"] = "BLOCKED — destination/duplicate checks incomplete"
    checks = pd.DataFrame([
        {"Control": "Historical evidence", "Status": "Verified snapshot",
         "Evidence": "131 decision events from 6 sources"},
        {"Control": "Tenant financial destinations",
         "Status": "Present" if live_counts["tenancies"] else "BLOCKED",
         "Evidence": f"{live_counts['tenancies']} records in gs_streamlit_v1.tenancies"},
        {"Control": "Bank movement destinations",
         "Status": "Present" if live_counts["bank_movements"] else "BLOCKED",
         "Evidence": f"{live_counts['bank_movements']} rows in gs_streamlit_v1.bank_movements"},
        {"Control": "Existing allocation collision detection",
         "Status": "Not verified" if not can_check_allocations else "Needs exact key comparison",
         "Evidence": (
             f"{live_counts['allocation_reviews']} allocation reviews; "
             "counts alone cannot establish whether a payment is posted elsewhere"
         )},
        {"Control": "Bank-to-decision links",
         "Status": "Not verified",
         "Evidence": f"{live_counts['reconciliation_movement_links']} verified/unverified links; check individual linkage before posting"},
        {"Control": "Tenant rent charge schedule and opening balances",
         "Status": "BLOCKED",
         "Evidence": "Not independently reconciled in a persistent rent ledger"},
        {"Control": "Idempotent financial posting key",
         "Status": "BLOCKED",
         "Evidence": "Unique credit + tenancy + rent month requires verified enforced database constraint"},
    ])
    return {
        "approved_receipts": approved_months["Successful bank row ID"].nunique(),
        "approved_components": len(preview),
        "approved_amount_ksh": str(total),
        "posting_enabled": False,
        "balance_impact_verified": False,
        "checks": checks,
        "preview": preview,
    }
