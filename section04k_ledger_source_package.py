"""04K: source-preserving ledger foundation from EXISTING Streamlit workbooks.

Packages the tenancy master and every individual nonzero KCB movement. This
never creates, reclassifies, or posts a rent receipt. No JSON/Supabase writes.
A snapshot SHA-256 is NOT a raw-bank-file SHA-256.
"""
import hashlib
import json
from datetime import datetime
from decimal import Decimal, InvalidOperation
import pandas as pd

def _date(value, required=False):
    if pd.isna(value) or str(value).strip() in ("", "None", "NaT"):
        if required:
            raise ValueError("Required source date is blank")
        return None
    if isinstance(value, (pd.Timestamp, datetime)):
        stamp = pd.Timestamp(value)
    else:
        raw = str(value).strip()
        if len(raw) == 10 and raw[2] in "./" and raw[5] in "./":
            stamp = pd.to_datetime(raw.replace("/", "."), format="%d.%m.%Y", errors="coerce")
        else:
            stamp = pd.to_datetime(raw, errors="coerce")
    if pd.isna(stamp):
        raise ValueError(f"Unparseable source date: {value!s}")
    return str(stamp.date())

def _money(value):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"Invalid bank amount {value!s}") from exc
    if not number.is_finite():
        raise ValueError("Bank amount must be finite")
    return number.quantize(Decimal("0.01"))

def _canon(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))

def build_ledger_source_package(tenancy_register, bank_frame, bank_account_key):
    if not str(bank_account_key).strip():
        raise ValueError("Select and verify the KCB bank-account identity")
    if not isinstance(tenancy_register, pd.DataFrame) or not isinstance(bank_frame, pd.DataFrame):
        raise ValueError("The original tenancy and bank frames must be loaded")
    tenant_fields = {"Tenancy_ID","Shop #","Tenant Name","Lease_Date_Parsed",
                     "End_Actual","Tenancy_Status","Review_Required"}
    bank_fields = {"Bank_Row_ID","Transaction Date","Transaction Details",
                   "Ref_Clean","Money In Num","Money Out Num"}
    if not tenant_fields.issubset(tenancy_register.columns):
        raise ValueError("Existing tenancy-history register is missing identifying columns")
    if not bank_fields.issubset(bank_frame.columns):
        raise ValueError("Original bank frame is missing identifying columns")
    if len(tenancy_register) != 31:
        raise ValueError(f"Expected 31 historical tenancy records, got {len(tenancy_register)}")
    if tenancy_register["Tenancy_ID"].duplicated().any():
        raise ValueError("Duplicate original tenancy identities — import blocked")
    if bank_frame["Bank_Row_ID"].astype(str).duplicated().any():
        raise ValueError("Duplicate original bank row identities — import blocked")
    tenancies = []
    for _, r in tenancy_register.iterrows():
        if bool(r["Review_Required"]):
            raise ValueError("A tenancy in the historical register still requires identity review")
        status = str(r["Tenancy_Status"]).lower().strip()
        if status not in {"current","former","vacancy"}:
            raise ValueError(f"Unsupported tenancy status: {status}")
        unit = r["Shop #"]
        if pd.isna(unit) or float(unit) != int(float(unit)):
            raise ValueError("Historical tenancy unit code is missing or not an integer")
        record = {
            "tenancy_id": str(r["Tenancy_ID"]),
            "unit_code": str(int(unit)),
            "tenant_name": str(r["Tenant Name"]).strip(),
            "start_date": _date(r["Lease_Date_Parsed"]),
            "departure_date": _date(r["End_Actual"]),
            "status": status,
        }
        if not record["tenant_name"]:
            raise ValueError("Historical tenancy has blank name")
        record["source_fingerprint"] = hashlib.sha256(_canon(record).encode("utf-8")).hexdigest()
        tenancies.append(record)
    # Never discard outgoing transfers, charges, historical exclusions, or
    # returned original cheque credits in source import.
    movements, zeros = [], 0
    for _, r in bank_frame.iterrows():
        incoming = _money(r["Money In Num"])
        outgoing = _money(r["Money Out Num"])
        if incoming < 0 or outgoing > 0:
            raise ValueError("Unexpected bank sign convention: cannot stage movements")
        if incoming > 0 and outgoing < 0:
            raise ValueError("One bank row has both money-in and money-out")
        signed = incoming + outgoing
        if signed == 0:
            zeros += 1
            continue
        bank_id = str(r["Bank_Row_ID"]).strip()
        if not bank_id:
            raise ValueError("Bank movement missing original bank-row identity")
        record = {
            "bank_statement_row_id": bank_id,
            "transaction_date": _date(r["Transaction Date"], required=True),
            "bank_reference": str(r["Ref_Clean"] or "").strip(),
            "description": str(r["Transaction Details"]).strip(),
            "amount": str(signed),
            "bank_account_key": str(bank_account_key).strip(),
        }
        if not record["description"]:
            raise ValueError("Bank movement has no original particulars")
        # Stays stable on reupload of the same individually identified row.
        # Cannot automatically resolve truly identical repeated bank rows.
        record["movement_fingerprint"] = hashlib.sha256(
            f"{record['bank_account_key']}|{record['bank_statement_row_id']}".encode("utf-8")
        ).hexdigest()
        movements.append(record)
    if not movements:
        raise ValueError("No nonzero bank movements to stage")
    if len(set(x["movement_fingerprint"] for x in movements)) != len(movements):
        raise ValueError("Duplicate bank movement identities")
    data = {
        "package_version": 1,
        "purpose": "SOURCE_STAGING_ONLY_NO_RENT_POSTING",
        "bank_account_key": str(bank_account_key).strip(),
        "tenancies": sorted(tenancies, key=lambda x:x["tenancy_id"]),
        # Distinguish occupancy/vacancy source history from legal payers.
        # Never create a tenant financial account for UNALLOCATED/vacancy.
        "tenant_accounts_to_stage": sorted(
            [x for x in tenancies if x["status"] != "vacancy"],
            key=lambda x:x["tenancy_id"]
        ),
        "vacancy_history_only": sorted(
            [x for x in tenancies if x["status"] == "vacancy"],
            key=lambda x:x["tenancy_id"]
        ),
        "bank_movements": movements,
        "excluded_zero_value_rows": zeros,
        "historical_decisions_unchanged": True,
        "ledger_posting_allowed": False,
        "bank_identity_caution": (
            "Bank_Row_ID contains an ordinal for identical rows; a new statement "
            "with earlier identical rows requires manual collision checking."
        ),
    }
    fingerprint = hashlib.sha256(_canon(data).encode("utf-8")).hexdigest()
    data["snapshot_sha256"] = fingerprint
    data["snapshot_sha256_is_original_file_sha256"] = False
    return data

def ledger_source_summary(data):
    inbound = sum(Decimal(x["amount"]) for x in data["bank_movements"] if Decimal(x["amount"]) > 0)
    outbound = sum(Decimal(x["amount"]) for x in data["bank_movements"] if Decimal(x["amount"]) < 0)
    return {
        "tenancies":len(data["tenancies"]),
        "tenant_accounts_to_stage": len(data["tenant_accounts_to_stage"]),
        "vacancy_history_only": len(data["vacancy_history_only"]),
        "nonzero_movements":len(data["bank_movements"]),
        "zero_value_rows":data["excluded_zero_value_rows"],
        "bank_credits_ksh":str(inbound),
        "bank_debits_ksh":str(outbound),
        "net_bank_movement_ksh":str(inbound+outbound),
        "net_zero_requires_balance_verification": inbound > 0 and outbound < 0 and inbound + outbound == 0,
    }
