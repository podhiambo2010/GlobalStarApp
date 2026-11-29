"""04O — Stage 1B opening-date bridge to 04M reporting period, read-only.

The 1 September signed balance and 21 September reporting start are distinct.
No cash receipt, deposit, opening debt or rent posting is inferred.
"""
import pandas as pd

from opening_balance_review_v1 import load_openings
from tenancy_turnover_v1 import _months_rent


def preview_opening_bridge(register, source_path, report_start, report_end):
    required = {"Tenancy_ID", "Tenant Name", "Shop #", "Tenancy_Status",
                "Lease_Date_Parsed", "End_Actual", "Rent_Rate", "Review_Required"}
    missing = required - set(register.columns)
    if missing:
        raise ValueError(f"Missing existing tenancy-history columns: {sorted(missing)}")
    if register["Tenancy_ID"].isna().any() or register["Tenancy_ID"].duplicated().any():
        raise ValueError("Duplicate or missing tenancy identity — cannot build opening bridge")
    start = pd.Timestamp(report_start).normalize()
    end = pd.Timestamp(report_end).normalize()
    if end < start:
        raise ValueError("Invalid reporting window")
    data = load_openings(str(source_path))
    saved = data["balances"]
    records = []
    for _, r in register.iterrows():
        tid = str(r["Tenancy_ID"])
        status = str(r["Tenancy_Status"]).lower().strip()
        if status == "vacancy":
            continue
        opening = saved.get(tid)
        opening_date = pd.Timestamp(opening["as_of"]).normalize() if opening else None
        opening_amount = (round(int(opening["amount_cents"]) / 100, 2)
                          if opening else None)
        lease_start = pd.Timestamp(r["Lease_Date_Parsed"]).normalize() if pd.notna(r["Lease_Date_Parsed"]) else None
        departure = pd.Timestamp(r["End_Actual"]).normalize() if pd.notna(r["End_Actual"]) else None
        rate = float(r["Rent_Rate"]) if pd.notna(r["Rent_Rate"]) else 0.0
        valid = (opening is not None and opening_date <= start and lease_start is not None
                 and not bool(r["Review_Required"]) and rate > 0)
        bridge_from = (max(opening_date, lease_start) if valid else None)
        bridge_to = min(start - pd.Timedelta(days=1), departure) if valid and departure is not None else start - pd.Timedelta(days=1)
        bridge = (_months_rent(bridge_from, bridge_to, rate)
                  if valid and bridge_from <= bridge_to else (0.0 if valid else None))
        issue = (
            "Stage 1B opening record not supplied" if not opening else
            "Stage 1B opening date after reporting start" if opening_date > start else
            "Tenancy dates or rate require evidence" if not valid else
            "Between-date receipts and security deposits not verified"
        )
        records.append({
            "tenancy_id": tid,
            "tenant": str(r["Tenant Name"]),
            "unit": str(int(r["Shop #"])) if pd.notna(r["Shop #"]) else None,
            "opening_as_of": opening_date.date().isoformat() if opening else None,
            "signed_stage1b_opening_ksh": opening_amount,
            "stage1b_evidence": opening.get("evidence") if opening else None,
            "bridge_period_start": bridge_from.date().isoformat() if bridge_from is not None else None,
            "bridge_period_end": bridge_to.date().isoformat() if valid and bridge_from <= bridge_to else None,
            "provisional_unposted_bridge_rent_ksh": bridge,
            "between_date_receipts_verified": False,
            "security_deposit_liability_verified": False,
            "closing_opening_balance_at_report_start_ksh": None,
            "status": issue,
        })
    ids = set(register["Tenancy_ID"].astype(str))
    return {
        "opening_source_count": len(saved),
        "occupancy_rows": len(records),
        "bridge_calculable_rows": sum(x["provisional_unposted_bridge_rent_ksh"] is not None for x in records),
        "provisional_bridge_rent_ksh": round(sum(x["provisional_unposted_bridge_rent_ksh"] or 0 for x in records), 2),
        "opening_dates": sorted({x["opening_as_of"] for x in records if x["opening_as_of"]}),
        "report_start": start.date().isoformat(),
        "report_end": end.date().isoformat(),
        "orphan_opening_ids": sorted(set(saved) - ids),
        "rows": records,
        "verified_closing_balances": 0,
        "financial_postings_created": 0,
        "warning": "Bridge rent is an unposted estimate. Missing receipts and deposit liabilities block a signed opening balance at report start.",
    }
