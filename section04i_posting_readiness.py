"""Stage 04I: verify previously approved cheque rent allocation evidence.

Read-only. Never creates a ledger posting or mutates bank/import records.
"""
from decimal import Decimal, InvalidOperation
from collections import Counter
import pandas as pd


def _money(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Invalid cheque allocation monetary evidence") from exc
    if not amount.is_finite() or amount <= 0:
        raise ValueError("Cheque allocation must be a finite positive amount")
    return amount.quantize(Decimal("0.01"))


def cheque_posting_readiness(evidence):
    if not isinstance(evidence, list):
        raise ValueError("Expected historical cheque evidence list")
    allocations = [e for e in evidence if e.get("source_kind") == "cheque_allocation"]
    clearance = [e for e in evidence if e.get("source_kind") == "cheque_clearance"]
    by_success = {}
    for e in clearance:
        payload = e.get("decision_payload") or {}
        rid = str(payload.get("successful_credit_row_id") or "")
        if rid:
            by_success.setdefault(rid, []).append(payload)
    if len(allocations) != 2:
        raise ValueError("Expected two historical approved cheque allocations; no posting permitted")
    seen_credit = set()
    seen_period = set()
    results = []
    for entry in allocations:
        p = entry.get("decision_payload") or {}
        credit_id = str(p.get("successful_credit_row_id") or "")
        cheque = str(p.get("cheque_number") or "")
        if not credit_id or credit_id in seen_credit:
            raise ValueError("Missing or duplicate successful bank credit identity")
        seen_credit.add(credit_id)
        if entry.get("posting_state") != "approved_ledger_pending" or p.get("rent_posted") is not False:
            raise ValueError("Cheque posting status is not independently verified")
        if p.get("status") != "allocation_approved_ledger_pending":
            raise ValueError("Cheque lacks existing Stage 1I approval")
        matches = by_success.get(credit_id, [])
        if not any(x.get("status") == "bank_cleared_pending_allocation"
                   and str(x.get("cheque_number")) == cheque
                   and x.get("verified_bank_posting") is True
                   and x.get("checked_no_later_reversal") is True for x in matches):
            raise ValueError("Cleared cheque lacks matching original Stage 1H verification")
        if p.get("successful_credit_date") != "2025-11-11":
            raise ValueError("Cleared cheque posting date differs from 11 November 2025")
        amount = _money(p.get("amount_ksh"))
        periods = p.get("allocations") or [
            {"rent_period": p.get("rent_period"), "amount_ksh": p.get("amount_ksh")}
        ]
        total = Decimal("0.00")
        for part in periods:
            period = str(part.get("rent_period"))
            date = pd.to_datetime(period, errors="coerce")
            if pd.isna(date) or date.day != 1 or str(date.date()) != period:
                raise ValueError("Invalid approved rent-period month")
            component = _money(part.get("amount_ksh"))
            key = (credit_id, period)
            if key in seen_period:
                raise ValueError("Duplicate monthly rent component")
            seen_period.add(key)
            total += component
            results.append({
                "Tenant": p.get("tenant_name", ""),
                "Cheque": cheque, "Cleared date": "2025-11-11",
                "Cleared bank reference": p.get("successful_credit_reference", ""),
                "Successful bank row ID": credit_id,
                "Tenancy ID": p.get("tenancy_id", ""),
                "Rent month": period, "Approved rent (KSh)": str(component),
                "Approval status": "APPROVED — NOT POSTED",
                "Ledger status": "BLOCKED — pending controlled posting design",
            })
        if total != amount:
            raise ValueError("Approved month components differ from cleared credit")
    by_cheque = Counter(x["Cheque"] for x in results)
    if by_cheque != Counter({"4680": 1, "4525": 3}):
        raise ValueError("Unexpected cheque allocation breakdown")
    amounts = {c:sum(Decimal(x["Approved rent (KSh)"]) for x in results if x["Cheque"] == c)
               for c in ("4680","4525")}
    if amounts != {"4680":Decimal("30000.00"), "4525":Decimal("60000.00")}:
        raise ValueError("Approved cheque amounts do not match verified rental allocation")
    return pd.DataFrame(results)
