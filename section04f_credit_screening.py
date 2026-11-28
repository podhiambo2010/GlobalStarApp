"""Section 04F: evidence-based screening of unreviewed incoming KCB credits.

A screening classification is never a ledger posting or a completed review.
Original bank rows and prior reviewed decisions are immutable in this module.
"""
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
import re
import pandas as pd

from bank_review_v1 import bank_row_ids

ACTION = "Action required"
RESOLVED = "Resolved / History"
BANK = "Bank information"


def _cents(value):
    try:
        n = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not n.is_finite():
        return None
    return int((abs(n) * 100).quantize(Decimal("1")))


def _date(value):
    try:
        d = pd.to_datetime(value, dayfirst=True, errors="coerce")
    except (ValueError, TypeError):
        return None
    return None if pd.isna(d) else d.date()


def _memo(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _credit_direction(row):
    inc = _cents(row.get("Money In Num", 0)) or 0
    out = _cents(row.get("Money Out Num", 0)) or 0
    return inc, out


def screen_unreviewed_credits(bank_frame, recognized, cheque_events):
    """Read-only classification. Full statement must accompany 04E recognition.

    Prior approved cheque allocations are selected only by exact successful
    credit row ID. Returned original credits are *not* independently posted.
    A same-reference opposite debit is only a candidate, never automatically
    recognized as a full reversal.
    """
    if not isinstance(bank_frame, pd.DataFrame) or not isinstance(recognized, pd.DataFrame):
        raise ValueError("Bank and 04E recognition tables are required")
    if not isinstance(cheque_events, list):
        raise ValueError("Historical cheque evidence must be a list")
    bank = bank_frame.copy()
    if len(bank) != len(recognized):
        raise ValueError("Statement and recognition row counts differ")
    ids = bank_row_ids(bank)
    if "Bank_Row_ID" in bank and ids != bank["Bank_Row_ID"].astype(str).tolist():
        raise ValueError("Statement identity has changed since screening")
    if ids != recognized["Bank_Row_ID"].astype(str).tolist():
        raise ValueError("04E recognition belongs to a different statement")
    debit_by_ref_amount = defaultdict(list)
    for _, row in bank.iterrows():
        incoming, outgoing = _credit_direction(row)
        if incoming == 0 and outgoing > 0:
            ref = _memo(row.get("Ref_Clean", ""))
            if ref:
                debit_by_ref_amount[(ref, outgoing)].append(row)
    latest_cheques = {}
    original_returned = {}
    for event in cheque_events:
        if not isinstance(event, dict):
            raise ValueError("Invalid cheque event")
        kind = event.get("source_kind")
        if kind not in {"cheque_allocation", "cheque_clearance"}:
            continue
        payload = event.get("decision_payload")
        if not isinstance(payload, dict):
            raise ValueError("Missing original cheque evidence")
        original_id = payload.get("original_credit_row_id")
        returned_id = payload.get("returned_debit_row_id")
        successful = payload.get("successful_credit_row_id")
        if kind == "cheque_allocation":
            if not successful or not original_id or not returned_id:
                raise ValueError("Approved cheque allocation missing lifecycle identifiers")
            if event.get("posting_state") != "approved_ledger_pending" or payload.get("rent_posted") is not False:
                raise ValueError("Cheque status changed; do not infer posting")
            if str(successful) in latest_cheques:
                raise ValueError("Two allocations claim the same cleared cheque credit")
            latest_cheques[str(successful)] = payload
            original_returned[str(original_id)] = payload
    output = []
    for i, (_, row) in enumerate(bank.iterrows()):
        recog = recognized.iloc[i]
        rid = ids[i]
        incoming, outgoing = _credit_direction(row)
        if not str(recog["Recognition"]).startswith(ACTION):
            continue
        if incoming == 0:
            category, note = "Non-credit review", "No positive bank receipt: review only if an exceptional mixed-direction row"
        elif rid in original_returned:
            p = original_returned[rid]
            category, note = "Returned cheque — original credit (historical)", (
                f"Cheque {p.get('cheque_number', '')} was returned; "
                "later successful credit is separately approved. No new rental posting"
            )
        elif rid in latest_cheques:
            p = latest_cheques[rid]
            expected = _cents(p.get("amount_ksh"))
            if expected is None or expected != incoming:
                category, note = "Cheque identity discrepancy", "Cleared cheque amount does not match approved evidence"
            else:
                category, note = "Approved cheque — posting pending", (
                    f"Cheque {p.get('cheque_number', '')}; previously approved; ledger remains unposted"
                )
        else:
            ref = _memo(row.get("Ref_Clean", ""))
            same_value_debits = debit_by_ref_amount.get((ref, incoming), [])
            text = _memo(row.get("Transaction Details", "")).upper()
            if same_value_debits:
                category, note = "Possible reversal — verify pair", (
                    f"Found {len(same_value_debits)} same-reference debit(s) of matching amount; "
                    "verify timing and bank particulars, not rent"
                )
            elif re.search(r"\b(REVERSAL|REVERSED|REFUND|RETURNED|BOUNCED|UNPAID CHEQUE)\b", text):
                category, note = "Possible reversal — missing pair", "Bank particulars suggest reversal; corresponding debit not verified"
            elif re.search(r"\b(SECURITY DEPOSIT|RENT DEPOSIT|DEPOSIT REFUND)\b", text):
                category, note = "Deposit candidate — verify liability", "Narration suggests security deposit; confirm accounting treatment"
            elif re.search(r"\b(ADVANCE RENT|RENT ADVANCE|PREPAID RENT)\b", text):
                category, note = "Advance rent candidate — verify period", "Narration suggests an advance payment; confirm rental period"
            elif re.search(r"\b(OWNER|DIRECTOR|LOAN|CAPITAL INJECTION)\b", text):
                category, note = "Other-income candidate — verify", "Narration suggests a non-rental receipt; confirm evidence"
            elif str(recog["Recognition"]).endswith("previously pending"):
                category, note = "Previously pending — follow up", "Prior review remains pending; do not restart completed decisions"
            else:
                category, note = "Unclassified incoming credit", "No conclusive stored evidence; check source bank particulars"
        output.append({
            "Transaction Date": row.get("Transaction Date", ""),
            "Transaction Details": row.get("Transaction Details", ""),
            "Money In Num": row.get("Money In Num", 0),
            "Ref_Clean": row.get("Ref_Clean", ""),
            "Bank_Row_ID": rid,
            "Screening category": category,
            "Evidence / next check": note,
        })
    return pd.DataFrame(output, columns=[
        "Transaction Date", "Transaction Details", "Money In Num", "Ref_Clean",
        "Bank_Row_ID", "Screening category", "Evidence / next check"
    ])


def screen_groups(screened):
    if not isinstance(screened, pd.DataFrame) or "Screening category" not in screened:
        raise ValueError("Invalid screening result")
    return {name: screened[screened["Screening category"] == name] for name in [
        "Approved cheque — posting pending",
        "Returned cheque — original credit (historical)",
        "Possible reversal — verify pair",
        "Possible reversal — missing pair",
        "Deposit candidate — verify liability",
        "Advance rent candidate — verify period",
        "Other-income candidate — verify",
        "Previously pending — follow up",
        "Cheque identity discrepancy",
        "Non-credit review",
        "Unclassified incoming credit",
    ]}
