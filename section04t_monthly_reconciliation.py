"""04T — monthly tenant ledger reconciliation preview, without postings.

Uses only the historical 04M/04N/04I evidence.  This is a staging view:
monthly rent is provisional, approved cheque components stay unposted, and
unverified opening balances/deposits/other receipts cannot yield arrears.
"""
import calendar
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


CENT = Decimal("0.01")


def money(value):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Invalid original monetary evidence") from exc
    if not result.is_finite():
        raise ValueError("Non-finite original monetary evidence")
    return result.quantize(CENT, rounding=ROUND_HALF_UP)


def day(value):
    # Optional dates in historical JSON and pandas rows may be missing as
    # None, NaN, NaT or their serialized text. None of these is a lease date.
    if value is None or str(value).strip().lower() in ("", "none", "nan", "nat", "<na>", "null"):
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as exc:
        raise ValueError("Invalid historical lease or period date") from exc


def reconcile_monthly_evidence(charges, openings, approved_months, stored_tenancy_count):
    """Build an immutable-in-effect monthly *preview* using the original evidence."""
    from section04s_ledger_foundation import ledger_foundation_review

    foundation = ledger_foundation_review(
        charges, openings, approved_months, stored_tenancy_count
    )
    source = charges["provisional_eligible_tenancies"]
    exceptions = charges["nonposting_exceptions"]
    approved = approved_months.to_dict("records")
    components = {}
    seen = set()
    for row in approved:
        identity = (str(row["Successful bank row ID"]),
                    str(row["Tenancy ID"]), str(row["Rent month"]))
        if identity in seen:
            raise ValueError("Duplicate already-approved posting identity")
        seen.add(identity)
        key = (identity[1], identity[2])
        components.setdefault(key, []).append({
            "bank_row_id": identity[0], "amount": money(row["Approved rent (KSh)"])
        })

    monthly = []
    differences = []
    for record in source:
        tenancy_id = str(record["tenancy_id"])
        rate = money(record["monthly_rate_ksh"])
        if rate <= 0:
            raise ValueError("Original monthly rent rate is invalid")
        report_start = day(record["period_start"])
        report_end = day(record["period_end"])
        lease_start = day(record["lease_start"])
        departure = day(record.get("actual_departure"))
        if None in (report_start, report_end, lease_start) or report_start > report_end:
            raise ValueError("Original rent period or lease start unavailable")
        first = max(report_start, lease_start)
        last = min(report_end, departure) if departure else report_end
        actual_total = Decimal("0.00")
        if first <= last:
            cursor = date(first.year, first.month, 1)
            while cursor <= last:
                days = calendar.monthrange(cursor.year, cursor.month)[1]
                end_month = date(cursor.year, cursor.month, days)
                occupied_start, occupied_end = max(cursor, first), min(end_month, last)
                occupied_days = (occupied_end - occupied_start).days + 1
                estimate = (rate * Decimal(occupied_days) / Decimal(days)).quantize(
                    CENT, rounding=ROUND_HALF_UP
                )
                period_key = cursor.isoformat()
                matched = components.get((tenancy_id, period_key), [])
                approved_total = sum((c["amount"] for c in matched), Decimal("0.00"))
                monthly.append({
                    "Tenancy ID": tenancy_id,
                    "Tenant": str(record["tenant"]),
                    "Unit": str(record["unit"]),
                    "Rent month": period_key,
                    "Occupied days": occupied_days,
                    "Month days": days,
                    "Provisional charge (KSh; not posted)": str(estimate),
                    "Approved cheque rent (KSh; not posted)": str(approved_total),
                    "Approved bank row IDs": ", ".join(c["bank_row_id"] for c in matched),
                    "Opening balance": "Unreconciled",
                    "Other historical receipts": "Unreconciled",
                    "Security deposits": "Unreconciled",
                    "Arrears": "NOT ESTABLISHED",
                    "Posting state": "NO WRITES",
                })
                actual_total += estimate
                cursor = (end_month + timedelta(days=1))
        source_total = money(record["provisional_period_rent_ksh"])
        # Original source sums per-month floats then rounds the period.
        # A one-cent rounding difference per month is not an independent charge.
        if abs(actual_total - source_total) > CENT * max(1, len(
            [r for r in monthly if r["Tenancy ID"] == tenancy_id]
        )):
            raise ValueError("Monthly charges materially differ from original 04M evidence")
        if actual_total != source_total:
            differences.append({
                "Tenancy ID": tenancy_id, "Tenant": record["tenant"],
                "Original 04M total": str(source_total),
                "Monthly display total": str(actual_total),
                "Difference": str(actual_total - source_total),
                "Action": "Rounding disclosure only — no charge adjustment",
            })
    month_keys = {(r["Tenancy ID"], r["Rent month"]) for r in monthly}
    outside = [
        {"Tenancy ID": tenant, "Rent month": period, "Approved bank row IDs":
         ", ".join(c["bank_row_id"] for c in rows),
         "Reason": "Approved period outside charge preview; retain original approval"}
        for (tenant, period), rows in components.items()
        if (tenant, period) not in month_keys
    ]
    total_components = sum(
        (c["amount"] for values in components.values() for c in values),
        Decimal("0.00")
    )
    if total_components != Decimal("90000.00"):
        raise ValueError("Previously approved cheques changed")
    return {
        "tenant_accounts": foundation["tenant_accounts"],
        "monthly_preview_rows": len(monthly),
        "charge_exception_tenancies": len(exceptions),
        "approved_cheque_components": foundation["approved_cheque_components"],
        "approved_cheque_total_ksh": str(total_components),
        "original_provisional_rent_ksh": foundation["provisional_rent_total_ksh"],
        "monthly_rows": monthly,
        "rounding_disclosures": differences,
        "outside_preview_approved_periods": outside,
        "missing_financial_evidence": [
            "Independent opening balance reconciliation (Stage 1B is assumed evidence)",
            "Historical bank receipts and tenant credits not yet financially reconciled",
            "Security-deposit liabilities and treatment not verified",
            "Financial posting table, unique posting keys and authorization not established",
        ],
        "posting_enabled": False,
        "new_rent_allocations": 0,
        "new_financial_postings": 0,
    }
