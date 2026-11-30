"""04V: read-only cross-export receipt identity evidence.

The saved Arrears Payment Reminders ID and the permanent KCB source-row ID
are independently meaningful. Matching metadata is not proof of identity.
This report deliberately does not create a database alias or post anything.
"""
from collections import Counter
from decimal import Decimal
from section04t_monthly_reconciliation import money

def assess_receipt_identities(diagnostics, saved_receipts):
    """Return independently auditable reconciliation observations.

    A single matching candidate with date, reference and amount is eligible
    for source-document verification, NOT authorized for a permanent link.
    Reused candidates and missing/invalid date evidence remain blocked.
    """
    receipt_by_id = {str(r["Saved bank row ID"]): r for r in saved_receipts}
    counts = Counter(
        str(c["Bank row ID"])
        for diagnostic in diagnostics
        for c in diagnostic.get("Candidate rows", [])
    )
    rows = []
    for diagnostic in diagnostics:
        old_id = str(diagnostic["Saved bank row ID"])
        receipt = receipt_by_id.get(old_id)
        if receipt is None:
            raise ValueError("Missing preserved saved-receipt identity: " + old_id)
        candidates = diagnostic.get("Candidate rows", [])
        saved_amount = money(diagnostic["Saved receipt (KSh)"])
        original_amount = money(receipt["Original receipt (KSh)"])
        if saved_amount != original_amount:
            raise ValueError("Saved receipt amount changed across evidence layers: " + old_id)
        for candidate in candidates:
            new_id = str(candidate["Bank row ID"])
            candidate_amount = money(candidate["Bank amount (KSh)"])
            if candidate_amount != saved_amount:
                raise ValueError("Candidate amount differs from saved receipt: " + old_id)
            date_match = (
                diagnostic["Saved bank date"] == candidate["Bank date"]
                and diagnostic["Saved bank date"] not in
                ("Not recorded", "Malformed saved date — source check required")
            )
            ref_match = (
                str(diagnostic["Saved bank reference"]).strip().upper()
                == str(candidate["Bank reference"]).strip().upper()
                and str(diagnostic["Saved bank reference"]) != "Not recorded"
            )
            unique_both_ways = len(candidates) == 1 and counts[new_id] == 1
            ready = date_match and ref_match and unique_both_ways and old_id != new_id
            if not date_match:
                reason = "Saved and candidate dates not both established and identical"
            elif not ref_match:
                reason = "Bank references not both established and identical"
            elif not unique_both_ways:
                reason = "Candidate ambiguous or reused by another saved receipt"
            elif old_id == new_id:
                reason = "Same source identity; not a cross-export link"
            else:
                reason = "All metadata align; original statement provenance still unverified"
            rows.append({
                "Tenant": receipt.get("Tenant", ""),
                "Unit": receipt.get("Unit", ""),
                "Saved bank row ID": old_id,
                "Stored source row ID": new_id,
                "Date": diagnostic["Saved bank date"],
                "Reference": diagnostic["Saved bank reference"],
                "Amount (KSh)": str(saved_amount),
                "Bank particulars": candidate.get("Bank particulars", ""),
                "Unique candidate": unique_both_ways,
                "Date agrees": date_match,
                "Reference agrees": ref_match,
                "Status": ("SOURCE DOCUMENT VERIFICATION REQUIRED"
                           if ready else "HOLD — IDENTITY EVIDENCE INCOMPLETE"),
                "Reason": reason,
                "Permanent identity link created": False,
                "Rent posted": False,
            })
        if not candidates:
            rows.append({
                "Tenant": receipt.get("Tenant", ""),
                "Unit": receipt.get("Unit", ""),
                "Saved bank row ID": old_id,
                "Stored source row ID": None,
                "Date": diagnostic.get("Saved bank date"),
                "Reference": diagnostic.get("Saved bank reference"),
                "Amount (KSh)": str(saved_amount),
                "Bank particulars": None,
                "Unique candidate": False,
                "Date agrees": False,
                "Reference agrees": False,
                "Status": "HOLD — SOURCE ROW NOT IDENTIFIED",
                "Reason": "No equivalent permanent source-row candidate",
                "Permanent identity link created": False,
                "Rent posted": False,
            })
    return {
        "rows": rows,
        "saved_receipts_examined": len(diagnostics),
        "unique_metadata_candidates": sum(
            r["Status"] == "SOURCE DOCUMENT VERIFICATION REQUIRED" for r in rows
        ),
        "held_cases": sum(r["Status"].startswith("HOLD") for r in rows),
        "durable_links_created": 0,
        "financial_postings_created": 0,
    }
