"""Read-only bridge from saved Stage 1 receipt splits to the 04T monthly preview.

Only exact bank-row IDs establish source identity. Saved splits and owner
deposit attestations are evidence; they do not post rent or create liabilities.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal
import pandas as pd
from section04t_monthly_reconciliation import money, day

ZERO = Decimal("0.00")
KINDS = {"current_rent", "advance_rent", "security_deposit"}


def optional_evidence_date(value):
    """Parse a saved bank/lease date without modifying underlying evidence.

    Historical KCB receipt metadata uses DD.MM.YYYY, while the tenancy
    calendar and other sources use YYYY-MM-DD. Never guess a date from an
    ambiguous slash-separated value or use a parsed date to change row IDs.
    Blank/NaN/None dates are missing evidence, not malformed dates.
    """
    if value is None:
        return None, False
    if pd.isna(value):
        return None, False
    raw = str(value).strip()
    if not raw or raw.lower() in {"nan", "nat", "none", "null", "n/a"}:
        return None, False
    if len(raw) == 10 and raw[2] == "." and raw[5] == ".":
        parts = raw.split(".")
        if all(part.isdigit() for part in parts):
            try:
                return date(int(parts[2]), int(parts[1]), int(parts[0])), False
            except ValueError:
                return None, True
    try:
        return day(value), False
    except (ValueError, TypeError):
        return None, True


def integrate_saved_receipts(monthly_rows, saved_splits, bank_movements, deposit_doc, tenancy_evidence=None, as_of=None):
    if not isinstance(saved_splits, dict):
        raise ValueError("Saved receipt-split register is invalid")
    if not hasattr(bank_movements, "iterrows"):
        raise ValueError("Permanent bank movements must be supplied")
    rows_by_id = {}
    for _, entry in bank_movements.iterrows():
        identity = str(entry["Bank_Row_ID"])
        if identity in rows_by_id:
            raise ValueError("Duplicate permanent bank-row identity")
        rows_by_id[identity] = entry
    monthly_keys = {(str(r["Tenancy ID"]), str(r["Rent month"])) for r in monthly_rows}
    known_tenants = {k[0] for k in monthly_keys}
    tenancy_evidence = tenancy_evidence or {}
    report_end = day(as_of) if as_of is not None else None
    known_tenants.update(str(x) for x in tenancy_evidence)
    future_cases = {}
    for identity, info in tenancy_evidence.items():
        lease_start, invalid_lease_start = optional_evidence_date(info.get("lease_start"))
        # Invalid dates in excluded/future source records are not proof of
        # tenancy commencement; their original evidence remains unchanged.
        if report_end and lease_start and lease_start > report_end:
            future_cases[str(identity)] = {
                "Tenancy ID": str(identity),
                "Tenant": str(info.get("tenant", "")),
                "Unit": str(info.get("unit", "")),
                "Lease starts": lease_start.isoformat(),
                "Rent through preview": "0.00 — lease not begun",
                "Saved split receipts": 0,
                "Saved deposit (KSh; evidence only)": "0.00",
                "Saved advance rent (KSh; held)": "0.00",
                "Saved current rent (KSh; requires date check)": "0.00",
                "Source-verified components": 0,
                "Posting state": "NO WRITES",
            }
    totals = defaultdict(lambda: defaultdict(lambda: ZERO))
    linked = []
    held = []
    evidence_status = []
    receipt_register = []
    absent_source_diagnostics = []
    seen_components = set()
    for bank_id, split in saved_splits.items():
        bank_id = str(bank_id)
        tenancy = str(split.get("tenancy_id", ""))
        absent_tenancy = tenancy not in known_tenants
        if absent_tenancy:
            held.append({"Bank row ID": bank_id, "Tenancy ID": tenancy,
                         "Reason": "Saved tenancy ID absent from preserved history; no reallocation"})
        items = split.get("components")
        original = split.get("original_amount_cents")
        if not isinstance(items, list) or not items or type(original) is not int or original <= 0:
            raise ValueError("Malformed saved receipt split: " + bank_id)
        if any(type(c.get("amount_cents")) is not int or c["amount_cents"] <= 0
               or c.get("kind") not in KINDS for c in items):
            raise ValueError("Malformed split component for " + bank_id)
        if sum(c["amount_cents"] for c in items) != original:
            raise ValueError("Saved receipt split does not sum to original credit: " + bank_id)
        source = rows_by_id.get(bank_id)
        verified = source is not None and money(source["amount"]) == money(Decimal(original) / 100)
        if tenancy in future_cases:
            future_cases[tenancy]["Saved split receipts"] += 1
        if source is not None and not verified:
            raise ValueError("Saved split conflicts with permanent bank amount: " + bank_id)
        candidates = []
        if source is None:
            # A historical review may use an ID from a later statement export.
            # This is *only* a diagnostic comparison, never an ID migration.
            # Even all three matching fields do not prove that two exports refer
            # to the same physical bank row (identical transactions can recur).
            saved_ref = str(split.get("bank_reference") or "").strip().upper()
            saved_raw_date = split.get("transaction_date")
            saved_date, saved_date_invalid = optional_evidence_date(saved_raw_date)
            saved_amount = money(Decimal(original) / 100)
            # Historical split JSON sometimes has no usable bank date. Search
            # reference + amount in that case, but label the weaker evidence:
            # neither a partial nor complete metadata match is an identity link.
            # The original bank-row ID remains the only verified source key.
            if saved_ref:
                for candidate_id, candidate in rows_by_id.items():
                    candidate_ref = str(candidate.get("Ref_Clean") or "").strip().upper()
                    if candidate_ref != saved_ref:
                        continue
                    if money(candidate["amount"]) != saved_amount:
                        continue
                    raw_candidate_date = candidate.get("Transaction Date")
                    candidate_date = None
                    if not pd.isna(raw_candidate_date):
                        candidate_date, _ = optional_evidence_date(raw_candidate_date)
                    if saved_date and candidate_date != saved_date:
                        continue
                    date_confirmed = saved_date is not None and candidate_date == saved_date
                    candidates.append({
                        "Bank row ID": candidate_id,
                        "Bank date": candidate_date.isoformat() if candidate_date else "Not established",
                        "Bank reference": candidate_ref,
                        "Bank amount (KSh)": str(saved_amount),
                        "Bank particulars": str(candidate.get("Transaction Details") or ""),
                        "Diagnostic strength": (
                            "Date + reference + amount; NOT identity verified"
                            if date_confirmed else
                            "Reference + amount only; date unverified; NOT identity verified"
                        ),
                    })
            candidates.sort(key=lambda row: (row["Bank date"], row["Bank row ID"]))
            absent_source_diagnostics.append({
                "Saved bank row ID": bank_id,
                "Tenancy ID": tenancy,
                "Saved bank date": (saved_date.isoformat() if saved_date else
                                    "Malformed saved date — source check required"
                                    if saved_date_invalid else "Not recorded"),
                "Saved bank reference": saved_ref or "Not recorded",
                "Saved receipt (KSh)": str(saved_amount),
                "Possible source rows": len(candidates),
                "Candidate rows": candidates,
                "Status": (
                    "Metadata candidate(s) only — NOT VERIFIED"
                    if candidates else "No candidate in permanent bank register"
                ),
                "Date evidence": (
                    "Saved transaction date malformed"
                    if saved_date_invalid else
                    "Saved transaction date not recorded"
                    if saved_date is None else "Saved transaction date recorded"
                ),
            })
        tenant_info = tenancy_evidence.get(tenancy, {})
        if not isinstance(tenant_info, dict):
            tenant_info = {}
        receipt_register.append({
            "Tenant": str(tenant_info.get("tenant") or
                          next((r.get("Tenant", "") for r in monthly_rows
                                if str(r.get("Tenancy ID")) == tenancy), "")),
            "Unit": str(tenant_info.get("unit") or
                        next((r.get("Unit", "") for r in monthly_rows
                              if str(r.get("Tenancy ID")) == tenancy), "")),
            "Tenancy ID": tenancy,
            "Saved bank row ID": bank_id,
            "Bank reference": str(split.get("bank_reference") or "Not recorded"),
            "Recorded bank date": str(split.get("transaction_date") or "Not recorded"),
            "Original receipt (KSh)": str(money(Decimal(original) / 100)),
            "Saved current rent (KSh)": str(money(
                Decimal(sum(x["amount_cents"] for x in items
                            if x["kind"] == "current_rent")) / 100)),
            "Saved advance rent (KSh)": str(money(
                Decimal(sum(x["amount_cents"] for x in items
                            if x["kind"] == "advance_rent")) / 100)),
            "Saved refundable deposit (KSh)": str(money(
                Decimal(sum(x["amount_cents"] for x in items
                            if x["kind"] == "security_deposit")) / 100)),
            "Source status": (
                "Exact bank-row ID and amount verified" if verified else
                "Possible source candidate — identity NOT verified" if candidates else
                "Saved decision; source bank row not found"),
            "Candidate rows": len(candidates),
            "Tenancy status": (
                "Future lease — rent not begun" if tenancy in future_cases else
                "Tenancy evidence incomplete" if absent_tenancy else
                "Existing tenancy evidence"),
            "Original review reason": str(split.get("evidence") or ""),
            "Financial posting": "NONE — preserved evidence only",
        })
        for index, item in enumerate(items):
            identity = (bank_id, index)
            if identity in seen_components:
                raise ValueError("Repeated saved split component")
            seen_components.add(identity)
            kind = item["kind"]
            amount = money(Decimal(item["amount_cents"]) / 100)
            period_start, invalid_period_start = optional_evidence_date(item.get("period_start"))
            period_end, invalid_period_end = optional_evidence_date(item.get("period_end"))
            month = (period_start.replace(day=1).isoformat()
                     if period_start else None)
            single_month = (period_start is not None and period_end is not None
                            and period_start <= period_end
                            and (period_start.year, period_start.month) ==
                            (period_end.year, period_end.month))
            reason = None
            if invalid_period_start or invalid_period_end:
                reason = "Invalid saved period date; original split retained without monthly application"
            elif absent_tenancy:
                reason = "Tenancy identity absent from preserved source; decision retained"
            elif not verified:
                reason = "Exact bank row absent from permanent register; saved evidence only"
            elif kind != "security_deposit" and not single_month:
                reason = "Rental component spans months or lacks period; retain without monthly apportionment"
            elif kind != "security_deposit" and (tenancy, month) not in monthly_keys:
                reason = ("Future tenancy: receipt held before lease begins; no rent charge yet"
                          if tenancy in future_cases else "Saved period outside charge preview")
            if reason:
                held.append({"Bank row ID": bank_id, "Tenancy ID": tenancy,
                             "Component": kind, "Amount (KSh)": str(amount),
                             "Reason": reason})
            else:
                # Deposits remain separately classified; never enter rent totals.
                key = (tenancy, month) if kind != "security_deposit" else None
                if key is not None:
                    totals[key][kind] += amount
            # A saved security deposit never belongs in the monthly rent
            # allocation exceptions merely for having no rental month.
            if absent_tenancy:
                display_status = "Tenancy identity needs source check"
            elif not verified:
                display_status = "Bank-source row not present — evidence retained"
            elif kind == "security_deposit":
                display_status = "Saved security deposit — separate from rent"
            elif reason:
                display_status = "Saved rental period requires schedule reconciliation"
            else:
                display_status = "Saved component linked — not posted"
            evidence_status.append({
                "Bank row ID": bank_id, "Tenancy ID": tenancy,
                "Component": kind, "Amount (KSh)": str(amount),
                "Status": display_status,
                "Bank source matched": verified,
            })
            if tenancy in future_cases:
                future = future_cases[tenancy]
                column = {
                    "security_deposit": "Saved deposit (KSh; evidence only)",
                    "advance_rent": "Saved advance rent (KSh; held)",
                    "current_rent": "Saved current rent (KSh; requires date check)",
                }[kind]
                future[column] = str(money(future[column]) + amount)
                if verified:
                    future["Source-verified components"] += 1
            linked.append({"Bank row ID": bank_id, "Tenancy ID": tenancy,
                           "Component": kind, "Amount (KSh)": str(amount),
                           "Period start": item.get("period_start"),
                           "Period end": item.get("period_end"),
                           "Bank source matched": verified,
                           "Tenancy stage": ("Future — rent not started" if tenancy in future_cases
                                             else "Outside monthly charge preview"
                                             if (tenancy, month) not in monthly_keys
                                             else "In monthly preview"),
                           "Posting state": "EVIDENCE ONLY — NO WRITES"})
    for row in monthly_rows:
        key = (str(row["Tenancy ID"]), str(row["Rent month"]))
        row["Saved split current rent (KSh; unposted)"] = str(totals[key]["current_rent"])
        row["Saved split advance rent (KSh; held)"] = str(totals[key]["advance_rent"])
        row["Saved security deposit"] = "Separate liability evidence — not rent"
        row["Other historical receipts"] = "Only saved exact-row splits shown; other receipts unreconciled"
    deposits = []
    if deposit_doc is not None:
        from deposit_reconciliation_v1 import overview_rows
        deposits = overview_rows(deposit_doc)
    # Unit attestations are a separate evidence layer. They must not be added
    # to receipt-split totals, nor be copied into monthly rent charges.
    return {"saved_receipt_register": receipt_register,
            "receipt_split_evidence": linked,
            "receipt_split_exceptions": held,
            "receipt_component_status": evidence_status,
            "absent_source_diagnostics": absent_source_diagnostics,
            "owner_deposit_evidence": deposits,
            "future_tenancy_evidence": list(future_cases.values()),
            "saved_split_receipt_count": len(saved_splits),
            "matched_split_components": sum(x["Bank source matched"] for x in linked),
            "financial_postings_created": 0}
