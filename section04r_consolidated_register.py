"""04R — consolidated permanent bank-source register, strictly read-only.

Reuses 04K/04Q sources and verified decision history; never rematches payer names,
changes historical decisions, assumes a rental allocation or posts rent.
"""
from collections import defaultdict
from decimal import Decimal
import pandas as pd

ACCOUNT = "1285399528"
CURRENT_KINDS = {"current_individual_review", "current_receipt_split"}
HISTORICAL_KINDS = {"individual_review_audit", "legacy_reference_ignored",
                    "cheque_clearance", "cheque_allocation"}


def consolidate_register(movements, evidence, expected_event_count=131):
    """Present all persisted movements without treating a reference as an identity."""
    required = {"Bank_Row_ID", "Transaction Date", "Transaction Details", "Ref_Clean", "amount"}
    if not required.issubset(movements.columns):
        raise ValueError("Permanent bank register is missing required source fields")
    if movements.empty:
        raise ValueError("Permanent bank source register is empty")
    bank = movements.copy()
    bank["Bank_Row_ID"] = bank["Bank_Row_ID"].astype(str)
    if bank["Bank_Row_ID"].duplicated().any():
        raise ValueError("Duplicate permanent bank-row identities")
    bank["amount"] = bank["amount"].map(lambda v: Decimal(str(v)))
    if bank["amount"].isna().any():
        raise ValueError("Missing bank amounts")
    if len(evidence) != expected_event_count:
        raise ValueError("Preserved historical decision event count changed")
    recent = defaultdict(dict)
    historical = set()
    cleared_cheques = set()
    for item in evidence:
        kind = item["source_kind"]
        rowid = item.get("historical_bank_row_id")
        if kind == "cheque_allocation":
            payload = item.get("decision_payload") or {}
            successful = payload.get("successful_credit_row_id")
            if successful:
                cleared_cheques.add(str(successful))
        if rowid is None:
            continue
        rowid = str(rowid)
        if kind in CURRENT_KINDS:
            # A split and an individual review are distinct evidence layers
            # of one bank movement, not conflicting source transactions.
            previous = recent[rowid].get(kind)
            if previous is not None:
                if previous != item:
                    raise ValueError("Conflicting records within " + kind + " for bank row " + rowid)
                raise ValueError("Duplicate record within " + kind + " for bank row " + rowid)
            recent[rowid][kind] = item
        elif kind in HISTORICAL_KINDS:
            historical.add(rowid)
    known = set(bank["Bank_Row_ID"])
    categories = []
    labels = []
    saved_layers = []
    for _, row in bank.iterrows():
        rowid = row["Bank_Row_ID"]
        if rowid in recent:
            categories.append("Reviewed / History")
            layers = recent[rowid]
            labels.append("; ".join(
                f"{kind}: {layers[kind].get('decision_class') or 'Saved review'}"
                for kind in sorted(layers)
            ))
        elif rowid in cleared_cheques:
            categories.append("Approved cheque — history")
            labels.append("Successful cleared cheque; prior rent approval retained, ledger pending")
        elif rowid in historical:
            categories.append("Historical evidence — inspect")
            labels.append("Earlier audit or cheque evidence; not a new decision")
        elif row["amount"] < 0:
            categories.append("Bank debit — information")
            labels.append("Not an incoming rental receipt")
        else:
            categories.append("No saved review")
            labels.append("Unreviewed source credit; rental purpose unconfirmed")
        saved_layers.append(", ".join(sorted(recent.get(rowid, {}))))
    bank["Register category"] = categories
    bank["Saved decision"] = labels
    bank["Saved review layers"] = saved_layers
    bank["Transaction Date"] = pd.to_datetime(bank["Transaction Date"]).dt.strftime("%Y-%m-%d")
    date_min, date_max = bank["Transaction Date"].min(), bank["Transaction Date"].max()
    months_seen = set(bank["Transaction Date"].str.slice(0, 7))
    all_months = pd.period_range(date_min[:7], date_max[:7], freq="M")
    missing_months = [str(m) for m in all_months if str(m) not in months_seen]
    incoming = sum((v for v in bank["amount"] if v > 0), Decimal("0"))
    outgoing = sum((v for v in bank["amount"] if v < 0), Decimal("0"))
    return {
        "bank_rows": len(bank),
        "historical_events": len(evidence),
        "reviewed_rows": sum(bank["Register category"] == "Reviewed / History"),
        "multi_layer_review_rows": sum(len(layers) > 1 for rid, layers in recent.items()
                                       if rid in known),
        "unreviewed_credit_rows": sum(bank["Register category"] == "No saved review"),
        "historical_only_rows": sum(bank["Register category"] == "Historical evidence — inspect"),
        "approved_cheque_rows": sum(bank["Register category"] == "Approved cheque — history"),
        "debit_info_rows": sum(bank["Register category"] == "Bank debit — information"),
        "historical_event_rows_absent": len((set(recent) | historical) - known),
        "observed_first": date_min,
        "observed_last": date_max,
        "months_without_movements": missing_months,
        "incoming_ksh": incoming,
        "outgoing_ksh": outgoing,
        "net_ksh": incoming + outgoing,
        "rows": bank,
        "financial_postings_created": 0,
    }


def read_04r_register(dsn):
    """Query one live snapshot via the existing credential-verified readers."""
    from section04p_live_bank_baseline import read_imported_bank_baseline
    from section04_live_database_status import read_review_evidence, read_cheque_evidence
    from section04_live_database_status import read_evidence_counts
    # Read independently; these SELECT-only snapshots may differ during an import.
    movements = read_imported_bank_baseline(dsn, ACCOUNT)
    reviews = read_review_evidence(dsn)
    cheque = read_cheque_evidence(dsn)
    counts = read_evidence_counts(dsn)
    if counts["counts"]["bank_movements"] != len(movements):
        raise ValueError("Bank register changed during read; refresh again")
    if counts["counts"]["reconciliation_decision_events"] != len(reviews) + len(cheque):
        raise ValueError("Decision evidence count differs; refresh again")
    report = consolidate_register(movements, reviews + cheque)
    report["cheque_records"] = cheque
    report["database_counts"] = counts["counts"]
    return report
