"""Section 04E: match KCB bank rows with permanent reviewed evidence.

Read-only. No financial posting, JSON writes, or auto-links. Exact stable
content row identities qualify only when the digest occurs once in the current
statement. Historical audit events never override latest approved snapshots.
"""
from __future__ import annotations
from collections import Counter, defaultdict
import pandas as pd

from bank_review_v1 import bank_row_ids

DECISION_LABELS = {
    "assign": "Previously assigned (reviewed)",
    "exclude": "Previously excluded (reviewed)",
    "pending": "Pending from earlier review",
    "restore": "Previously restored",
    "split_receipt": "Previously split (reviewed)",
}
SNAPSHOTS = {"current_individual_review", "current_receipt_split"}
REFERENCE_CLASS = {"assign", "exclude", "pending", "split_receipt"}


def _reference(row):
    val = row.get("Ref_Clean", row.get("Bank Reference Number", ""))
    return str(val).strip() if not pd.isna(val) else ""


def _identity(row):
    val = row.get("Bank_Row_ID", "")
    return str(val).strip() if not pd.isna(val) else ""


def recognize_prior_evidence(frame, evidence):
    """Classify every uploaded bank row against stored historical decisions.

    The output is a display-only DataFrame; never change financial treatment.
    A unique bank row must match the stable content fingerprint as computed
    from the uploaded file, not a spoofed Bank_Row_ID column.
    """
    if not isinstance(frame, pd.DataFrame):
        raise ValueError("Expected uploaded KCB bank DataFrame")
    if not isinstance(evidence, list):
        raise ValueError("Expected database evidence list")
    bank = frame.copy()
    if bank.empty:
        return pd.DataFrame(columns=[
            "Transaction Date", "Transaction Details", "Money In Num",
            "Money Out Num", "Ref_Clean", "Bank_Row_ID", "Recognition",
            "Prior decision", "Previously reviewed tenancy", "Reason",
        ])
    generated = bank_row_ids(bank)
    if "Bank_Row_ID" in bank and bank["Bank_Row_ID"].astype(str).tolist() != generated:
        raise ValueError("Uploaded statement row identities differ from their content fingerprint")
    bank["Bank_Row_ID"] = generated
    known = defaultdict(list)
    refs = defaultdict(set)
    for record in evidence:
        if not isinstance(record, dict):
            raise ValueError("Malformed database evidence")
        kind = str(record.get("source_kind", ""))
        action = str(record.get("decision_class", ""))
        row_id = str(record.get("historical_bank_row_id") or "")
        ref = str(record.get("bank_reference") or "").strip()
        if kind in SNAPSHOTS and action not in set(DECISION_LABELS):
            raise ValueError("Unexpected snapshot decision")
        if row_id and kind in SNAPSHOTS:
            known[row_id].append(record)
        if ref and action in REFERENCE_CLASS:
            refs[ref].add(action)
    ordinals = Counter(str(v).split(":")[0] for v in generated)
    rows = []
    for _, bank_row in bank.iterrows():
        rid = _identity(bank_row)
        ref = _reference(bank_row)
        same = known.get(rid, [])
        # Prevent a duplicated value from masquerading as an unambiguous
        # one-to-one match, even if an occurrence suffix happens to align.
        duplicated = ordinals[rid.split(":")[0]] > 1
        incoming_raw = pd.to_numeric(bank_row.get("Money In Num", 0), errors="coerce")
        outgoing_raw = pd.to_numeric(bank_row.get("Money Out Num", 0), errors="coerce")
        incoming = float(incoming_raw) if pd.notna(incoming_raw) else 0.0
        outgoing = float(outgoing_raw) if pd.notna(outgoing_raw) else 0.0
        # Debit-only rows and zero-value opening entries are not rental receipts.
        # Preserve them as visible evidence, never auto-exclude or auto-post.
        if incoming == 0 and outgoing == 0:
            recognition = "Bank information — zero-value / opening balance"
        elif incoming == 0 and outgoing != 0:
            recognition = "Bank information — outflow / charge, not a rental receipt"
        elif incoming != 0 and outgoing != 0:
            recognition = "Action required — mixed-direction bank row"
        else:
            recognition = "Action required — incoming credit without saved decision"
        prior = ""
        tenancy = ""
        reason = ""
        if duplicated and same:
            recognition = "Identity verification — repeated identical bank rows"
        elif same:
            split = [r for r in same if r["source_kind"] == "current_receipt_split"]
            normal = [r for r in same if r["source_kind"] == "current_individual_review"]
            # A split receipt supersedes a previous PENDING review. A conflicting
            # assigned/excluded decision is NOT silently overridden.
            if split and normal and any(r["decision_class"] not in {"pending", "restore"} for r in normal):
                recognition = "Action required — conflicting saved decisions"
            else:
                chosen = split[0] if split else normal[0]
                action = chosen["decision_class"]
                prior = DECISION_LABELS.get(action, "")
                tenancy = str(chosen.get("tenancy_id_as_reviewed") or "")
                reason = str(chosen.get("reason") or "")
                if action in {"assign", "exclude", "split_receipt"}:
                    recognition = "Resolved / History — exact bank-row evidence"
                elif action == "pending":
                    recognition = "Action required — previously pending"
                else:
                    recognition = "Action required — restored"
        elif ref in refs and incoming > 0:
            recognition = "Reference candidate only — verify date, amount and particulars"
        rows.append({
            "Transaction Date": bank_row.get("Transaction Date", ""),
            "Transaction Details": bank_row.get("Transaction Details", ""),
            "Money In Num": bank_row.get("Money In Num", 0),
            "Money Out Num": bank_row.get("Money Out Num", 0),
            "Ref_Clean": ref,
            "Bank_Row_ID": rid,
            "Recognition": recognition,
            "Prior decision": prior,
            "Previously reviewed tenancy": tenancy,
            "Reason": reason,
        })
    return pd.DataFrame(rows)


def recognition_groups(recognized):
    categories = {
        "Action required": recognized[recognized["Recognition"].str.startswith("Action required")],
        "Identity verification": recognized[recognized["Recognition"].str.startswith("Identity verification")],
        "Reference candidates": recognized[recognized["Recognition"].str.startswith("Reference candidate")],
        "Resolved / History": recognized[recognized["Recognition"].str.startswith("Resolved / History")],
        "Bank information": recognized[recognized["Recognition"].str.startswith("Bank information")],
    }
    return categories
