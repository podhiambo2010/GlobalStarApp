"""04G bridge: reuse the EXACT Arrears Payment Reminders classification.

This function never matches tenants independently. It reports existing
classify_credits() results, linked by stable individual Bank_Row_ID.
"""
from __future__ import annotations
import pandas as pd

from dashboard_bank_groups_v1 import GROUPS, group_bank_credits


def compare_existing_arrears_classification(screened, review_register, review_credits):
    """Explain 04F credits using already-produced arrears classifications.

    A credit excluded by existing Valid_Credit/statement-period filtering
    is reported separately, not silently reclassified or called new rent.
    """
    if not all(isinstance(x, pd.DataFrame) for x in (screened, review_register, review_credits)):
        raise ValueError("Screened bank rows and existing arrears tables must be DataFrames")
    required = {"Bank_Row_ID", "Transaction Date", "Transaction Details", "Money In Num", "Ref_Clean", "Screening category"}
    if not required.issubset(screened.columns):
        raise ValueError("04F screening lacks original bank-row identity or particulars")
    if not {"Bank_Row_ID", "Allocation_Status", "Tenancy_ID"}.issubset(review_credits.columns):
        raise ValueError("Existing arrears credits lack tenancy/allocation evidence")
    if not {"Tenancy_ID", "Tenant Name", "Shop #"}.issubset(review_register.columns):
        raise ValueError("Existing tenancy register lacks tenant identity")
    if screened["Bank_Row_ID"].duplicated().any() or review_credits["Bank_Row_ID"].duplicated().any():
        raise ValueError("Duplicate bank row IDs: cannot safely reuse prior classification")
    if review_register["Tenancy_ID"].duplicated().any():
        raise ValueError("Duplicate tenancy identities must be resolved")
    # Raises for unknown statuses, rather than silently inventing categories.
    group_bank_credits(review_credits)
    status_to_group = {status: label for label, statuses in GROUPS.items() for status in statuses}
    existing = review_credits.set_index("Bank_Row_ID", drop=False)
    tenants = review_register.set_index("Tenancy_ID", drop=False)
    output = []
    for _, row in screened.iterrows():
        rid = str(row["Bank_Row_ID"])
        if rid in existing.index:
            prior = existing.loc[rid]
            status = str(prior["Allocation_Status"])
            group = status_to_group[status]
            tenancy_id = str(prior["Tenancy_ID"]) if pd.notna(prior["Tenancy_ID"]) else ""
            if tenancy_id in {"None", "nan", "<NA>"}:
                tenancy_id = ""
            if tenancy_id and tenancy_id not in tenants.index:
                group = "Needs identity verification"
                note = "Arrears script points to an unknown tenancy ID; preserve original evidence"
                tenant, unit = "", ""
            else:
                info = tenants.loc[tenancy_id] if tenancy_id else None
                tenant = str(info["Tenant Name"]) if info is not None else ""
                unit = info["Shop #"] if info is not None else ""
                note = {
                    "Automatically identified — not approved": "Previously identified by Arrears Payment Reminders; verify, do not rematch or post",
                    "Approved tenancy allocations": "Existing reviewed allocation; should not require another approval",
                    "Split deposits / advance rent": "Existing reviewed split; preserve deposit and advance components",
                    "Excluded transactions": "Existing exclusion decision; not an outstanding rental review",
                    "Needs manual review": "The original Arrears Payment Reminders workflow still requires verification",
                }[group]
        else:
            status = "Not present in arrears eligible-credit table"
            group = "Outside existing arrears credit set"
            tenancy_id = tenant = unit = ""
            note = ("Not included by the existing period/Valid_Credit filters; "
                    "inspect the original bank validity evidence before assigning rent")
        output.append({
            "Transaction Date": row["Transaction Date"],
            "Transaction Details": row["Transaction Details"],
            "Money In Num": row["Money In Num"],
            "Ref_Clean": row["Ref_Clean"],
            "Bank_Row_ID": rid,
            "04F screening": row["Screening category"],
            "Arrears review classification": group,
            "Original allocation status": status,
            "Existing tenancy ID": tenancy_id,
            "Existing tenant": tenant,
            "Unit": unit,
            "Existing evidence / next action": note,
            "New allocation created": False,
        })
    columns = ["Transaction Date", "Transaction Details", "Money In Num", "Ref_Clean",
               "Bank_Row_ID", "04F screening", "Arrears review classification",
               "Original allocation status", "Existing tenancy ID", "Existing tenant",
               "Unit", "Existing evidence / next action", "New allocation created"]
    return pd.DataFrame(output, columns=columns)


def arrears_bridge_groups(rows):
    values = list(GROUPS) + ["Outside existing arrears credit set", "Needs identity verification"]
    return {name: rows[rows["Arrears review classification"] == name] for name in values}
