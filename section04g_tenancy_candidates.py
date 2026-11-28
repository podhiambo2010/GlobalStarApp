"""Section 04G: conservative, read-only tenancy candidate matching.

Does not mark a payment reviewed, exclude a receipt, infer an accounting
period, or write back to JSON/Supabase. Suggestions are not rent allocations.
"""
from __future__ import annotations

from collections import defaultdict
import re
import unicodedata

import pandas as pd

EXCLUDE_WORDS = frozenset({
    "LIMITED", "LTD", "COMPANY", "CO", "INC", "THE", "AND",
    "KENYA", "AFRICA", "EAST", "HOLDINGS", "INVESTMENTS", "GROUP",
    "ENTERPRISES", "ENTERPRISE", "GLOBAL", "SERVICES", "SERVICE",
    "SOLUTIONS", "TRADING", "BUSINESS", "BANK", "PAYMENT", "PAYMENTS",
    "TRANSFER", "TRANSACTION", "MOBILE", "MPESA", "PESALINK",
    "CASH", "RENT", "OCT", "NOV", "DEC", "JAN", "FEB", "MAR", "APR",
    "MAY", "JUN", "JUL", "AUG", "SEP", "SEPT", "KCB", "DIRECT",
    "CREDITS", "AGENT", "DEPOSIT", "ACCOUNT",
})


def _tokens(text):
    normalized = unicodedata.normalize("NFKD", str(text or ""))
    normalized = "".join(c for c in normalized if not unicodedata.combining(c)).upper()
    return re.findall(r"[A-Z]{3,}", normalized)


def _distinctive(text):
    return tuple(dict.fromkeys(
        x for x in _tokens(text) if x not in EXCLUDE_WORDS and len(x) >= 4
    ))


def _transaction_date(value):
    if isinstance(value, str) and re.fullmatch(r"\d{2}[./]\d{2}[./]\d{4}", value.strip()):
        return pd.to_datetime(value.strip().replace(".", "/"), format="%d/%m/%Y", errors="coerce")
    return pd.to_datetime(value, dayfirst=True, errors="coerce")


def _find_candidates(particulars, tenants, transaction_date):
    words = set(_tokens(particulars))
    found = []
    for _, tenant in tenants.iterrows():
        if str(tenant.get("Tenancy_Status", "")).lower() == "vacancy":
            continue
        if bool(tenant.get("Review_Required", False)):
            continue
        tid = str(tenant.get("Tenancy_ID") or "")
        name = str(tenant.get("Tenant Name") or "")
        key = _distinctive(name)
        if not key or not tid:
            continue
        present = [t for t in key if t in words]
        if not present:
            continue
        lease_start = tenant.get("Lease_Date_Parsed", pd.NaT)
        lease_end = tenant.get("End_Actual", pd.NaT)
        active_at_date = (
            pd.notna(transaction_date)
            and pd.notna(lease_start)
            and pd.Timestamp(lease_start).normalize() <= pd.Timestamp(transaction_date).normalize()
            and (pd.isna(lease_end) or pd.Timestamp(lease_end).normalize() >= pd.Timestamp(transaction_date).normalize())
        )
        # Entire distinctive legal name in bank narration: high textual
        # confidence, not proof that funds are rent or which period is paid.
        full = len(present) == len(key)
        if not full and len(present) < 2:
            continue
        found.append({
            "Tenancy ID": tid,
            "Tenant": name,
            "Unit": tenant.get("Shop #", ""),
            "Match evidence": " ".join(present),
            "Name evidence": "All distinctive name tokens" if full else "Multiple distinctive name tokens",
            "Date fits known occupancy": bool(active_at_date),
            "Confidence": "strong" if full and active_at_date else "possible",
        })
    return found


def match_tenancy_candidates(screened, tenancy_register):
    if not isinstance(screened, pd.DataFrame) or not isinstance(tenancy_register, pd.DataFrame):
        raise ValueError("04F screening and the tenancy register are required")
    required_screen = {"Bank_Row_ID", "Transaction Details", "Screening category",
                       "Transaction Date", "Money In Num", "Ref_Clean"}
    required_tenancies = {"Tenancy_ID", "Tenant Name", "Shop #",
                          "Lease_Date_Parsed", "End_Actual", "Tenancy_Status", "Review_Required"}
    if not required_screen.issubset(screened.columns):
        raise ValueError("Screening rows lack required bank evidence")
    if not required_tenancies.issubset(tenancy_register.columns):
        raise ValueError("Tenancy register is missing required identity or occupancy data")
    if screened["Bank_Row_ID"].duplicated().any() or tenancy_register["Tenancy_ID"].duplicated().any():
        raise ValueError("Duplicate identity in bank screening or tenancy register")
    output = []
    for _, receipt in screened.iterrows():
        category = str(receipt["Screening category"])
        if category != "Unclassified incoming credit":
            continue
        particulars = str(receipt["Transaction Details"] or "")
        candidates = _find_candidates(particulars, tenancy_register, _transaction_date(receipt["Transaction Date"]))
        strong = [x for x in candidates if x["Confidence"] == "strong"]
        if len(candidates) == 1 and len(strong) == 1:
            label = "Strong tenant candidate — verify payment purpose and period"
        elif candidates:
            label = "Ambiguous tenant candidate — review identity"
        else:
            label = "Unidentified receipt — examine payer evidence"
        if len(candidates) == 1:
            tenant, tenancy_id, unit = candidates[0]["Tenant"], candidates[0]["Tenancy ID"], candidates[0]["Unit"]
            evidence = candidates[0]["Name evidence"] + ": " + candidates[0]["Match evidence"]
        elif candidates:
            tenant, tenancy_id, unit = "; ".join(x["Tenant"] for x in candidates[:5]), "", ""
            evidence = f"{len(candidates)} candidate tenancies; no unique assignment"
        else:
            tenant = tenancy_id = unit = ""
            evidence = "No sufficiently distinctive legal tenant-name match"
        output.append({
            "Transaction Date": receipt["Transaction Date"],
            "Transaction Details": particulars,
            "Money In Num": receipt["Money In Num"],
            "Ref_Clean": receipt["Ref_Clean"],
            "Bank_Row_ID": receipt["Bank_Row_ID"],
            "Screening category": category,
            "Candidate status": label,
            "Possible tenant": tenant,
            "Possible tenancy ID": tenancy_id,
            "Unit": unit,
            "Supporting name evidence": evidence,
            "Matched tenancies": len(candidates),
            "Accounting period": "NOT VERIFIED",
            "Decision": "SUGGESTION ONLY — NOT ALLOCATED",
        })
    return pd.DataFrame(output, columns=[
        "Transaction Date", "Transaction Details", "Money In Num", "Ref_Clean",
        "Bank_Row_ID", "Screening category", "Candidate status", "Possible tenant",
        "Possible tenancy ID", "Unit", "Supporting name evidence",
        "Matched tenancies", "Accounting period", "Decision",
    ])


def candidate_groups(results):
    return {
        "Strong tenant candidates": results[results["Candidate status"].str.startswith("Strong tenant candidate")],
        "Ambiguous tenant candidates": results[results["Candidate status"].str.startswith("Ambiguous tenant candidate")],
        "Unidentified receipts": results[results["Candidate status"].str.startswith("Unidentified receipt")],
    }
