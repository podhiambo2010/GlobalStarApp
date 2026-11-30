"""04S — evidence-only tenant ledger foundation, never a financial posting.

Combines established tenancy history, saved Stage 1B balances and existing
Stage 1H/1I cheque approvals. An evidence check is not debt recognition.
"""
from decimal import Decimal, InvalidOperation


def _money(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Invalid financial evidence amount") from exc
    if not amount.is_finite():
        raise ValueError("Non-finite financial evidence amount")
    return amount.quantize(Decimal("0.01"))


def ledger_foundation_review(charges, openings, approved_months, stored_tenancy_count):
    """Compare independently sourced evidence by exact tenancy ID, without writes."""
    if not isinstance(charges, dict) or not isinstance(openings, dict):
        raise ValueError("Original 04M and 04N evidence reports are required")
    if not isinstance(stored_tenancy_count, int) or stored_tenancy_count < 0:
        raise ValueError("Live tenant-account count is unavailable")
    if not hasattr(approved_months, "to_dict"):
        raise ValueError("Existing 04I approved-month evidence is required")

    eligible = charges["provisional_eligible_tenancies"]
    exceptions = charges["nonposting_exceptions"]
    opening_rows = openings["tenancy_evidence"]
    if not isinstance(eligible, list) or not isinstance(exceptions, list):
        raise ValueError("Malformed original charge evidence")
    source_ids = [str(r["tenancy_id"]) for r in eligible + exceptions]
    if len(source_ids) != len(set(source_ids)):
        raise ValueError("Repeated tenancy identity in charge evidence")
    if stored_tenancy_count != len(source_ids):
        raise ValueError("Stored tenant accounts do not agree with the existing non-vacancy tenancy register")
    opening_by_id = {}
    for entry in opening_rows:
        key = str(entry["tenancy_id"])
        if key in opening_by_id:
            raise ValueError("Duplicate Stage 1B opening evidence identity")
        opening_by_id[key] = entry
    if openings.get("unmatched_tenancy_identifiers"):
        raise ValueError("Opening evidence includes an absent tenancy identity")
    approved = approved_months.to_dict("records")
    if len(approved) != 4:
        raise ValueError("Expected four previously approved cheque rent components")
    approved_by_tenancy = {}
    seen_post_keys = set()
    seen_receipts = {}
    for row in approved:
        tenant_id = str(row["Tenancy ID"])
        credit = str(row["Successful bank row ID"])
        period = str(row["Rent month"])
        key = (credit, tenant_id, period)
        if key in seen_post_keys:
            raise ValueError("Duplicate original approved credit-tenancy-rent-month component")
        seen_post_keys.add(key)
        if tenant_id not in source_ids:
            raise ValueError("Approved cheque tenancy does not exist in preserved tenancy history")
        if str(row["Approval status"]) != "APPROVED — NOT POSTED":
            raise ValueError("Approved cheque posting state has changed")
        amount = _money(row["Approved rent (KSh)"])
        if amount <= 0:
            raise ValueError("Invalid approved cheque component amount")
        if credit in seen_receipts and seen_receipts[credit] != tenant_id:
            raise ValueError("One bank credit has conflicting tenant identities")
        seen_receipts[credit] = tenant_id
        approved_by_tenancy[tenant_id] = approved_by_tenancy.get(tenant_id, Decimal("0.00")) + amount

    if sum(approved_by_tenancy.values(), Decimal("0.00")) != Decimal("90000.00"):
        raise ValueError("Saved cheque components no longer total KSh 90,000")
    results = []
    issue_count = 0
    for row in eligible + exceptions:
        key = str(row["tenancy_id"])
        opening = opening_by_id.get(key)
        opening_saved = bool(opening and opening.get("source_recorded"))
        opening_amount = (opening.get("signed_balance_ksh") if opening_saved else None)
        issues = []
        if row in exceptions:
            issues.append(str(row.get("evidence_issue") or "Original rent charge evidence exception"))
        if not opening_saved:
            issues.append("No saved Stage 1B opening-balance evidence")
        else:
            if not opening.get("as_of"):
                issues.append("Opening balance evidence has no effective date")
            if opening_amount is None:
                issues.append("Opening balance amount is unavailable")
        # Even a signed zero is a saved assumption, not a reconciled rent balance.
        issues.append("Opening debt and historical receipts not independently reconciled")
        issues.append("Security-deposit liability not verified")
        issue_count += len(issues)
        results.append({
            "Tenancy ID": key,
            "Tenant": row["tenant"],
            "Unit": row["unit"],
            "Historical status": row["source_status"],
            "Monthly rate (KSh)": str(_money(row["monthly_rate_ksh"])),
            "Estimated period rent (KSh)": str(_money(row["provisional_period_rent_ksh"])),
            "Saved opening (KSh; unverified)": str(_money(opening_amount)) if opening_amount is not None else "Not established",
            "Opening as of": opening.get("as_of") if opening_saved else None,
            "Previously approved cheque rent (KSh; unposted)": str(approved_by_tenancy.get(key, Decimal("0.00"))),
            "Outstanding evidence": "; ".join(issues),
            "Financial posting": "NONE — evidence only",
        })
    return {
        "tenant_accounts": stored_tenancy_count,
        "charge_source_tenancies": len(eligible),
        "charge_exceptions": len(exceptions),
        "opening_source_records": openings["source_records"],
        "approved_cheque_components": len(approved),
        "approved_cheque_total_ksh": "90000.00",
        "provisional_rent_total_ksh": str(_money(charges["total_provisional_rent_ksh"])),
        "issues_count": issue_count,
        "rows": results,
        "posting_enabled": False,
        "financial_postings_created": 0,
        "warning": "This is an evidence cross-check, not a reconciled rent ledger. Do not create arrears demands or post credits until historical receipt, opening debt, deposit liability and duplicate-posting controls are verified.",
    }
