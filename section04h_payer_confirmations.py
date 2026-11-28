"""04H payer-identity confirmations: narrowly scoped, local audited evidence.

This is *not* a rent assignment or financial posting. Never writes existing
tenancy reviews, receipt splits, original KCB statements or Supabase.
"""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
import json
import os
import tempfile
import pandas as pd

# Explicit owner confirmation, 28 Nov 2026, in the reconciliation conversation.
CONFIRMED = {
    "FT2528767DPJ": {"name": "Linet", "day": "14.10.2025", "amount": 25000},
    "FT25314KHJG3": {"name": "Linet", "day": "10.11.2025", "amount": 25000},
    "FT25317KYGTV": {"name": "Patricia", "day": "13.11.2025", "amount": 25000},
}
DEFAULT_PATH = "section04h_payer_identity_history.json"


def read_confirmations(path=DEFAULT_PATH):
    target = Path(path)
    if not target.exists():
        return {"version": 1, "records": {}}
    obj = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(obj, dict) or obj.get("version") != 1 or not isinstance(obj.get("records"), dict):
        raise ValueError("Prior 04H identity register has unexpected format: blocked")
    return obj


def checked_identifications(focus):
    """Only exact owner-confirmed bank particulars; no fuzzy matching."""
    if focus is None or len(focus) != 5:
        raise ValueError("Expected five reviewed historical focus rows")
    if focus["Bank row ID"].duplicated().any():
        raise ValueError("Duplicate bank identities")
    matched = {}
    for _, row in focus.iterrows():
        if str(row["Case type"]).startswith("Resolved / History"):
            continue
        reference = str(row["Bank reference"]).strip().upper()
        item = CONFIRMED.get(reference)
        if item is None:
            raise ValueError(f"Unrecognized owner-confirmed bank reference: {reference}")
        original_date = row["Transaction date"]
        # The arrears backend may return pandas Timestamp or datetime rather
        # than the DD.MM.YYYY string Streamlit displays in its table.
        if isinstance(original_date, (pd.Timestamp, datetime)):
            normalized_date = pd.Timestamp(original_date)
        else:
            date_text = str(original_date).strip()
            if len(date_text) == 10 and date_text[2] in "./" and date_text[5] in "./":
                normalized_date = pd.to_datetime(
                    date_text.replace("/", "."), format="%d.%m.%Y", errors="coerce"
                )
            else:
                # ISO date/timestamps are year-first: dayfirst=True would
                # misread 2025-11-10 as October 11.
                normalized_date = pd.to_datetime(date_text, errors="coerce")
        expected_date = pd.to_datetime(item["day"], format="%d.%m.%Y")
        if pd.isna(normalized_date) or normalized_date.date() != expected_date.date():
            raise ValueError(
                f"{reference}: transaction date differs: {original_date!s}; "
                f"expected {item['day']}"
            )
        actual_amount = float(row["Money in (KSh)"])
        if actual_amount != item["amount"]:
            raise ValueError(
                f"{reference}: bank amount {actual_amount:g} differs from "
                f"confirmed KSh {item['amount']:g}"
            )
        particulars = str(row["Bank particulars"]).upper()
        if item["name"] == "Linet" and "LINE" not in particulars:
            raise ValueError("LINE narration is absent")
        if item["name"] == "Patricia" and "AGENT DEPOSIT" not in particulars:
            raise ValueError("Agent deposit narration is absent")
        rid = str(row["Bank row ID"])
        matched[rid] = {
            "bank_row_id": rid,
            "bank_reference": reference,
            "transaction_date": item["day"],
            "amount_ksh": item["amount"],
            "bank_particulars": str(row["Bank particulars"]),
            "payer_name_confirmed": item["name"],
            "source": "Owner clarification 28 November 2026",
            "status": "payer_identity_confirmed_only",
            "rental_period": None,
            "rent_posted": False,
            "tenancy_allocation_approved": False,
        }
    if len(matched) != 3:
        raise ValueError("Expected exactly three owner-confirmed payer receipts")
    return matched


def save_identifications(records, path=DEFAULT_PATH):
    """Idempotent; detect conflicting changes rather than rewriting evidence."""
    if len(records) != 3:
        raise ValueError("Three identity confirmations are required")
    target = Path(path)
    stored = read_confirmations(target)
    current = stored["records"]
    new = {}
    for rid, payload in records.items():
        old = current.get(rid)
        if old is not None:
            if any(old.get(k) != v for k, v in payload.items()):
                raise ValueError("Previously saved confirmation conflicts: nothing written")
        else:
            new[rid] = dict(payload, recorded_at_utc=datetime.now(timezone.utc).isoformat())
    if not new:
        return 0
    current.update(new)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=target.parent, delete=False,
                                     prefix=".04h-", suffix=".tmp") as handle:
        json.dump(stored, handle, indent=2, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
        temp = handle.name
    os.replace(temp, target)
    return len(new)


def status_rows(focus, path=DEFAULT_PATH):
    saved = read_confirmations(path)["records"]
    result = focus.copy()
    result["Identity status"] = result["Bank row ID"].map(
        lambda rid: ("RESOLVED / HISTORY" if str(rid) in saved else "Awaiting identity record")
    )
    result["Confirmed payer"] = result["Bank row ID"].map(
        lambda rid: saved.get(str(rid), {}).get("payer_name_confirmed", "")
    )
    resolved = result["Identity status"] == "RESOLVED / HISTORY"
    if "Case type" in result.columns:
        result.loc[resolved, "Case type"] = "Identity confirmed — history"
    if "Decision" in result.columns:
        result.loc[resolved, "Decision"] = "PAYER CONFIRMED — NO RENT POSTING"
    if "Next evidence check" in result.columns:
        result.loc[resolved, "Next evidence check"] = (
            "Payer confirmed; rent period and ledger allocation remain separate"
        )
    return result
