"""04P: read-only historical KCB statement intake and overlap screening.

This does not import, allocate, amend Stage 1B, or imply source-to-row identity.
It identifies unique evidence-equivalent bank movements across overlapping exports,
with duplicate identical-row groups explicitly held for identity verification.
"""
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re
import pandas as pd

EARLIEST_REQUESTED = date(2023, 1, 1)
STAGE1B_CHECKPOINT = date(2025, 9, 1)
EXISTING_REPORT_START = date(2025, 9, 21)
DATE_COLUMNS = ("Transaction Date", "transaction_date")
DETAIL_COLUMNS = ("Transaction Details", "description")
REF_COLUMNS = ("Ref_Clean", "bank_reference", "Reference")
CREDIT_COLUMNS = ("Money In Num", "Money In", "credit")
DEBIT_COLUMNS = ("Money Out Num", "Money Out", "debit")
AMOUNT_COLUMNS = ("amount",)


def _column(df, names):
    return next((c for c in names if c in df.columns), None)


def _money(value):
    if pd.isna(value) or str(value).strip() in ("", "-"):
        return 0
    raw = str(value).replace(",", "").replace("KES", "").replace("KSh", "").strip()
    try:
        amount = Decimal(raw)
        if not amount.is_finite() or amount.as_tuple().exponent < -2:
            raise ValueError("Invalid money precision")
        return int(amount * 100)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid KCB money amount: {value!r}") from exc


def _date(value):
    if pd.isna(value):
        raise ValueError("Missing bank transaction date")
    if isinstance(value, str):
        text = value.strip()
        if re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", text):
            return pd.to_datetime(text, format="%d.%m.%Y", errors="raise").date()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return pd.to_datetime(text, format="%Y-%m-%d", errors="raise").date()
        raise ValueError(f"Unrecognized date format: {text!r}")
    return pd.Timestamp(value).date()


def extract_bank_movements(frame):
    date_col = _column(frame, DATE_COLUMNS)
    details_col = _column(frame, DETAIL_COLUMNS)
    ref_col = _column(frame, REF_COLUMNS)
    credit_col = _column(frame, CREDIT_COLUMNS)
    debit_col = _column(frame, DEBIT_COLUMNS)
    amount_col = _column(frame, AMOUNT_COLUMNS)
    if not date_col or not details_col or not ref_col or not (
        amount_col or (credit_col and debit_col)
    ):
        raise ValueError("Bank evidence needs Transaction Date, Transaction Details, "
                         "Ref_Clean, and Money In Num/Money Out Num (or normalized amount)")
    rows = []
    for position, (_, rec) in enumerate(frame.iterrows(), 1):
        d = _date(rec[date_col])
        details = str(rec[details_col]).strip()
        reference = str(rec[ref_col]).strip().upper()
        if reference.lower() in ("nan", "none"):
            reference = ""
        if amount_col:
            cents = _money(rec[amount_col])
        else:
            incoming = _money(rec[credit_col])
            outgoing = _money(rec[debit_col])
            # KCB debit exports may use a negative Money Out or a positive debit.
            if incoming != 0 and outgoing != 0:
                raise ValueError(f"Row {position}: both incoming and outgoing amounts")
            cents = incoming - abs(outgoing)
        if cents == 0 and ("BALANCE B/FWD" in details.upper() or "BALANCE B/F" in details.upper()):
            continue
        if cents == 0:
            continue
        if not details:
            raise ValueError(f"Row {position}: transaction particulars missing")
        evidence = [d.isoformat(), reference, " ".join(details.upper().split()), cents]
        fingerprint = hashlib.sha256(
            json.dumps(evidence, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        rows.append({"source_position": position, "date": d.isoformat(),
                     "reference": reference, "description": details,
                     "signed_amount_ksh": cents / 100,
                     "evidence_fingerprint": fingerprint})
    return rows


def historical_extension_preview(incoming_frame, existing_frame, from_date=EARLIEST_REQUESTED):
    start = pd.Timestamp(from_date).date()
    if start < EARLIEST_REQUESTED:
        raise ValueError("Historical scope begins 2023-01-01; earlier evidence needs separate approval")
    incoming = extract_bank_movements(incoming_frame)
    existing = extract_bank_movements(existing_frame)
    if not incoming:
        raise ValueError("New statement contains no nonzero bank movements")
    incoming_counts = Counter(r["evidence_fingerprint"] for r in incoming)
    existing_counts = Counter(r["evidence_fingerprint"] for r in existing)
    identified = []
    for row in incoming:
        fingerprint = row["evidence_fingerprint"]
        earlier = existing_counts[fingerprint]
        repeated = incoming_counts[fingerprint]
        if repeated > 1 or earlier > 1:
            category = "Identity verification — repeated identical evidence"
        elif earlier == 1:
            category = "Existing source evidence — no duplicate import"
        else:
            category = "New historical source candidate — NOT imported"
        identified.append({**row, "category": category})
    out_of_scope = [r for r in identified if r["date"] < start.isoformat()]
    in_scope = [r for r in identified if r["date"] >= start.isoformat()]
    return {
        "requested_start": start.isoformat(),
        "stage1b_checkpoint": STAGE1B_CHECKPOINT.isoformat(),
        "existing_report_start": EXISTING_REPORT_START.isoformat(),
        "statement_earliest_date": min(r["date"] for r in incoming),
        "statement_latest_date": max(r["date"] for r in incoming),
        "existing_rows_compared": len(existing),
        "incoming_nonzero_rows": len(incoming),
        "overlap_exact_unique_rows": sum(r["category"].startswith("Existing") for r in in_scope),
        "identity_verification_rows": sum(r["category"].startswith("Identity") for r in in_scope),
        "new_candidate_rows": sum(r["category"].startswith("New") for r in in_scope),
        "out_of_scope_rows": len(out_of_scope),
        "preview": in_scope,
        "financial_writes": 0,
        "warning": (
            "These are evidence fingerprints, NOT proven distinct bank transactions. "
            "Overlapping exports and repeated identical rows require controlled "
            "source-row identity checks before insertion. Prior JSON reviews, "
            "Stage 1B balances, cheque decisions and rent allocations remain unchanged."
        ),
    }
