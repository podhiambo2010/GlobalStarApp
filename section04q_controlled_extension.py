"""04Q: deterministic, reviewable KCB source extension (bank evidence only).

Builds a candidate manifest against the read-only permanent source baseline.
No income classification, tenancy matching, allocations, JSON mutation or DB writes.
A separately authorized SQL package is fail-closed and re-runnable.
"""
from collections import Counter
from decimal import Decimal
import hashlib
import json

from section04p_historical_extension import extract_bank_movements, historical_extension_preview

ACCOUNT = "1285399528"
SCHEMA = "gs_streamlit_v1"

def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))

def build_extension_manifest(uploaded, stored, account_key=ACCOUNT):
    if str(account_key).strip() != ACCOUNT:
        raise ValueError("The extension must use verified KCB account 1285399528")
    checked = historical_extension_preview(uploaded, stored)
    if checked["identity_verification_rows"]:
        raise ValueError("Repeated identical bank evidence requires source-row identity verification")
    prior = extract_bank_movements(stored)
    incoming = extract_bank_movements(uploaded)
    if len(prior) < 455:
        raise ValueError("Permanent 04K baseline is unexpectedly incomplete")
    prior_counts = Counter(r["evidence_fingerprint"] for r in prior)
    incoming_counts = Counter(r["evidence_fingerprint"] for r in incoming)
    if any(n > 1 for n in prior_counts.values()):
        raise ValueError("Repeated permanent bank evidence requires identity verification")
    new = [r for r in incoming if r["date"] >= "2023-01-01"
           and prior_counts[r["evidence_fingerprint"]] == 0]
    if any(incoming_counts[r["evidence_fingerprint"]] != 1 for r in new):
        raise ValueError("Candidate bank movements are not individually identifiable")
    if len(new) != checked["new_candidate_rows"]:
        raise ValueError("Candidate count changed during verification")
    records = []
    for r in sorted(new, key=lambda x: (x["date"], x["evidence_fingerprint"])):
        fp = r["evidence_fingerprint"]
        rowid = "historical_v1:" + hashlib.sha256((ACCOUNT+"|"+fp).encode()).hexdigest()
        records.append({
            "bank_statement_row_id": rowid,
            "bank_account_key": ACCOUNT,
            "transaction_date": r["date"],
            "bank_reference": r["reference"],
            "description": r["description"],
            "amount": str(Decimal(str(r["signed_amount_ksh"])).quantize(Decimal("0.01"))),
            "movement_fingerprint": hashlib.sha256((ACCOUNT+"|"+rowid).encode()).hexdigest(),
            "source_evidence_sha256": fp,
            "source_position": r["source_position"],
        })
    payload = {
        "version": 1,
        "purpose": "BANK_SOURCE_EXTENSION_ONLY_NO_RENT_POSTING",
        "account": ACCOUNT,
        "existing_04k_source_rows": len(prior),
        "overlap_already_preserved": checked["overlap_exact_unique_rows"],
        "source_identity_conflicts": checked["identity_verification_rows"],
        "new_source_rows": len(records),
        "new_source_total_ksh": str(sum((Decimal(r["amount"]) for r in records), Decimal("0.00"))),
        "financial_postings": 0,
        "source_records": records,
    }
    payload["manifest_sha256"] = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()
    return payload

def _sql_str(v):
    return "'" + str(v).replace("'", "''") + "'"

def build_controlled_sql(manifest):
    """Creates review-only SQL, not executed by Streamlit.

    Re-running must not add rows. Abort if existing row identities have
    different particulars. Verify every staged row after the insertion.
    """
    if manifest.get("purpose") != "BANK_SOURCE_EXTENSION_ONLY_NO_RENT_POSTING":
        raise ValueError("Invalid historical extension manifest")
    source = manifest.get("source_records", [])
    if len(source) != manifest.get("new_source_rows") or not source:
        raise ValueError("No verified candidate rows in manifest")
    if manifest.get("account") != ACCOUNT or manifest.get("source_identity_conflicts"):
        raise ValueError("Wrong account or ambiguous source identity")
    unique = {r["bank_statement_row_id"] for r in source}
    if len(unique) != len(source):
        raise ValueError("Repeated candidate bank-row ID")
    if any(r.get("bank_account_key") != ACCOUNT or not str(r["bank_statement_row_id"]).startswith("historical_v1:")
           for r in source):
        raise ValueError("Noncanonical source bank-row identity")
    rows = ",\n".join("(" + ", ".join(_sql_str(r[k]) for k in
                ("bank_account_key", "bank_statement_row_id", "transaction_date",
                 "bank_reference", "description", "amount", "movement_fingerprint")) + ")"
                for r in source)
    expected_total = str(sum((Decimal(r["amount"]) for r in source), Decimal("0.00")))
    n = len(source)
    first_date = min(r["transaction_date"] for r in source)
    last_date = max(r["transaction_date"] for r in source)
    return f"""-- 04Q source-only import; inspect and authorize independently.
-- Manifest SHA256: {manifest["manifest_sha256"]}
-- Source provenance: normalized source manifest, NOT an original XLSX byte hash.
-- No tenancy updates, rent charges, payment allocations or postings.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';
SELECT pg_advisory_xact_lock(hashtext('GSIL_KCB_1285399528_source_extension'));
CREATE TEMP TABLE gs04q_stage (
 bank_account_key text not null, bank_statement_row_id text not null,
 transaction_date date not null, bank_reference text,
 description text not null, amount numeric(18,2) not null,
 movement_fingerprint text not null
) ON COMMIT DROP;
INSERT INTO gs04q_stage VALUES
{rows};
DO $gs04q$
BEGIN
 IF (SELECT count(*) FROM gs04q_stage) <> {n}
    OR (SELECT count(DISTINCT bank_statement_row_id) FROM gs04q_stage) <> {n}
    OR (SELECT count(DISTINCT movement_fingerprint) FROM gs04q_stage) <> {n}
    OR (SELECT coalesce(sum(amount),0) FROM gs04q_stage) <> {expected_total}
    OR EXISTS (SELECT 1 FROM gs04q_stage WHERE bank_account_key <> '{ACCOUNT}'
               OR amount = 0) THEN
   RAISE EXCEPTION '04Q staging count, amount, identity or account mismatch';
 END IF;
 IF EXISTS (
   SELECT 1 FROM gs04q_stage s
   JOIN "{SCHEMA}".bank_movements b
      ON b.bank_account_key=s.bank_account_key
     AND (b.bank_statement_row_id=s.bank_statement_row_id
          OR b.movement_fingerprint=s.movement_fingerprint)
   WHERE b.bank_statement_row_id IS DISTINCT FROM s.bank_statement_row_id
      OR b.transaction_date IS DISTINCT FROM s.transaction_date
      OR b.bank_reference IS DISTINCT FROM s.bank_reference
      OR b.description IS DISTINCT FROM s.description
      OR b.amount IS DISTINCT FROM s.amount
      OR b.movement_fingerprint IS DISTINCT FROM s.movement_fingerprint
 ) THEN
   RAISE EXCEPTION '04Q existing source identity collision';
 END IF;
 -- An identical movement under a different ID may be an overlapping export.
 IF EXISTS (
   SELECT 1 FROM gs04q_stage s
   JOIN "{SCHEMA}".bank_movements b
      ON b.bank_account_key=s.bank_account_key
     AND b.transaction_date=s.transaction_date
     AND b.bank_reference IS NOT DISTINCT FROM s.bank_reference
     AND b.description=s.description AND b.amount=s.amount
   WHERE b.bank_statement_row_id IS DISTINCT FROM s.bank_statement_row_id
 ) THEN
   RAISE EXCEPTION '04Q equivalent source movement already exists under another identity';
 END IF;
END $gs04q$;
-- The permanent bank table has a mandatory first_batch_id FK. Register a
-- source-manifest batch in the same transaction before inserting movements.
-- Do not manufacture an original-file SHA256.
INSERT INTO "{SCHEMA}".import_batches
 (bank_account_key, snapshot_sha256, provenance_kind, state, period_start, period_end)
VALUES ('{ACCOUNT}', '{manifest["manifest_sha256"]}', 'SOURCE_MANIFEST',
        'staged', '{first_date}'::date, '{last_date}'::date)
ON CONFLICT DO NOTHING;
CREATE TEMP TABLE gs04q_batch ON COMMIT DROP AS
SELECT id FROM "{SCHEMA}".import_batches
WHERE bank_account_key='{ACCOUNT}'
  AND snapshot_sha256='{manifest["manifest_sha256"]}'
  AND provenance_kind='SOURCE_MANIFEST'
  AND file_sha256 IS NULL;
DO $gs04q_batch_check$
BEGIN
 IF (SELECT count(*) FROM gs04q_batch) <> 1 THEN
   RAISE EXCEPTION '04Q missing or conflicting source-manifest import batch';
 END IF;
END $gs04q_batch_check$;
INSERT INTO "{SCHEMA}".bank_movements
 (bank_account_key, bank_statement_row_id, transaction_date,
  bank_reference, description, amount, movement_fingerprint, first_batch_id)
SELECT s.bank_account_key, s.bank_statement_row_id, s.transaction_date,
       s.bank_reference, s.description, s.amount, s.movement_fingerprint,
       (SELECT id FROM gs04q_batch)
FROM gs04q_stage s
WHERE NOT EXISTS (
 SELECT 1 FROM "{SCHEMA}".bank_movements b
 WHERE b.bank_account_key=s.bank_account_key
   AND b.bank_statement_row_id=s.bank_statement_row_id
);
INSERT INTO "{SCHEMA}".batch_movements (batch_id, movement_id)
SELECT (SELECT id FROM gs04q_batch), b.id
FROM gs04q_stage s
JOIN "{SCHEMA}".bank_movements b
  ON b.bank_account_key=s.bank_account_key
 AND b.bank_statement_row_id=s.bank_statement_row_id
ON CONFLICT DO NOTHING;
DO $gs04q_check$
BEGIN
 IF (SELECT count(*) FROM gs04q_stage s
     JOIN "{SCHEMA}".bank_movements b
       ON b.bank_account_key=s.bank_account_key
      AND b.bank_statement_row_id=s.bank_statement_row_id
     WHERE b.transaction_date=s.transaction_date AND b.description=s.description
       AND b.bank_reference IS NOT DISTINCT FROM s.bank_reference
       AND b.amount=s.amount AND b.movement_fingerprint=s.movement_fingerprint) <> {n}
    OR (SELECT count(*) FROM gs04q_stage s
        JOIN "{SCHEMA}".bank_movements b
          ON b.bank_account_key=s.bank_account_key
         AND b.bank_statement_row_id=s.bank_statement_row_id
        JOIN "{SCHEMA}".batch_movements bm ON bm.movement_id=b.id
        WHERE bm.batch_id=(SELECT id FROM gs04q_batch)) <> {n}
 THEN RAISE EXCEPTION '04Q post-insert source record verification failed'; END IF;
END $gs04q_check$;
-- No financial ledger table is written.
COMMIT;
"""


def verify_imported_extension(manifest, permanent_bank_frame):
    """Read-only exact-value confirmation against the current permanent baseline."""
    if manifest.get("account") != ACCOUNT or manifest.get("purpose") != "BANK_SOURCE_EXTENSION_ONLY_NO_RENT_POSTING":
        raise ValueError("Invalid extension manifest")
    rows = manifest.get("source_records", [])
    if len(rows) != manifest.get("new_source_rows"):
        raise ValueError("Manifest count changed")
    fields = ("Transaction Date", "Transaction Details", "Ref_Clean", "amount", "Bank_Row_ID")
    if not all(x in permanent_bank_frame.columns for x in fields):
        raise ValueError("Stored bank register is missing required evidence columns")
    by_id = {}
    for _, r in permanent_bank_frame.iterrows():
        key = str(r["Bank_Row_ID"])
        if key in by_id:
            raise ValueError("Duplicate permanent bank row ID")
        by_id[key] = r
    confirmed = 0
    for src in rows:
        rec = by_id.get(src["bank_statement_row_id"])
        if rec is None:
            continue
        from section04p_historical_extension import _date
        actual_date = _date(rec["Transaction Date"]).isoformat()
        actual_amount = Decimal(str(rec["amount"])).quantize(Decimal("0.01"))
        expected_amount = Decimal(src["amount"])
        if (actual_date != src["transaction_date"]
                or str(rec["Transaction Details"]).strip() != src["description"]
                or str(rec["Ref_Clean"] or "").strip().upper() != src["bank_reference"]
                or actual_amount != expected_amount):
            raise ValueError("Imported bank movement differs from 04Q manifest: " +
                             src["bank_statement_row_id"])
        confirmed += 1
    return {
        "manifest_rows": len(rows),
        "verified_exact_rows": confirmed,
        "missing_rows": len(rows) - confirmed,
        "all_imported": confirmed == len(rows),
        "financial_postings_verified": False,
    }
