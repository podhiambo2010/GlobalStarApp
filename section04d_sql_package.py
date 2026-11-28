"""04D: Generate a PRIVATE, atomic, evidence-only SQL import from the verified local sources.

Never reads or writes the database. Never modifies a JSON source. The output
contains financial particulars; keep it out of Git and public sharing.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from section04d_import_preview import prepare_import_preview

SOURCE_TABLE = "gs_streamlit_v1.reconciliation_evidence_sources"
EVENT_TABLE = "gs_streamlit_v1.reconciliation_decision_events"


def _json_block(data, label):
    """Use a deterministic collision-free PostgreSQL dollar-quoted literal."""
    content = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    tag = "gs04_" + label + "_" + sha256(content.encode("utf-8")).hexdigest()[:20]
    if "$" + tag + "$" in content:
        raise ValueError("Unsafe delimiter collision")
    return f"${tag}${content}${tag}$::jsonb"


def generate_sql(preview):
    if (preview.get("state") != "VERIFIED_PREVIEW_NOT_IMPORTED"
            or preview.get("import_authorized") is not False
            or preview.get("ledger_writes") != 0 or preview.get("bank_movement_writes") != 0
            or preview.get("source_file_writes") != 0):
        raise ValueError("Cannot generate import from unverified or posting-enabled preview")
    sources = preview["source_files"]
    events = preview["normalized_events"]
    if not sources or len(events) != preview["evidence_record_count"]:
        raise ValueError("Incomplete source/event totals")
    if sum(int(s["record_count"]) for s in sources) != len(events):
        raise ValueError("Source counts and event totals differ")
    pairs = [(s["source_kind"], s["sha256"]) for s in sources]
    if len(pairs) != len(set(pairs)):
        raise ValueError("Repeated source-kind/hash pair")
    source_kinds = {s["source_kind"] for s in sources}
    if len(source_kinds) != len(sources):
        raise ValueError("Unexpected multiple versions of a source kind")
    seen = set()
    for e in events:
        key = (e["source_kind"], e["source_record_key"], e["source_event_index"])
        if key in seen:
            raise ValueError("Duplicate event identity")
        seen.add(key)
        if e["source_kind"] not in source_kinds:
            raise ValueError("Missing source for decision event")
        if e["identity_resolution_state"] != "unmatched" or e["posting_state"] == "posted_verified":
            raise ValueError("No automatically verified bank matches or ledger posting allowed")
    sources_json = _json_block(sources, "sources")
    events_json = _json_block(events, "events")
    n_sources, n_events = len(sources), len(events)
    # psycopg, secrets, network access, and bank matching are intentionally absent.
    # The SQL itself is a single transaction: all-or-nothing with a session lock.
    return f"""-- GLOBAL STAR INVESTMENTS — SECTION 04D HISTORICAL EVIDENCE IMPORT
-- PRIVATE / CONFIDENTIAL. Generated from the independently verified 04B manifest.
-- This file contains original transaction evidence. Never commit to Git.
-- Scope: {SOURCE_TABLE} and {EVENT_TABLE} ONLY.
-- Zero inserts to bank_movements, allocation_reviews, tenancies or rent ledger.
-- Re-running identical import is idempotent. Conflicting existing values ABORT.
BEGIN;
SET LOCAL statement_timeout = '120s';
SELECT pg_advisory_xact_lock(hashtext('gs_streamlit_v1.section04d.import'));

CREATE TEMP TABLE gs04_source_input ON COMMIT DROP AS
 SELECT source_kind, source_filename, sha256, record_count
 FROM jsonb_to_recordset({sources_json})
 AS t(source_kind text, source_filename text, sha256 text, record_count integer);

CREATE TEMP TABLE gs04_event_input ON COMMIT DROP AS
 SELECT source_kind, source_record_key, source_event_index, decision_class,
        historical_bank_row_id, bank_reference, tenancy_id_as_reviewed,
        decision_payload, reviewer, reviewed_at, reason,
        identity_resolution_state, posting_state
 FROM jsonb_to_recordset({events_json})
 AS t(source_kind text, source_record_key text, source_event_index integer,
      decision_class text, historical_bank_row_id text, bank_reference text,
      tenancy_id_as_reviewed text, decision_payload jsonb, reviewer text,
      reviewed_at text, reason text, identity_resolution_state text,
      posting_state text);

DO $gs04_preflight$
BEGIN
 IF (SELECT count(*) FROM gs04_source_input) <> {n_sources} OR
    (SELECT count(*) FROM gs04_event_input) <> {n_events} THEN
   RAISE EXCEPTION '04D input record count mismatch';
 END IF;
 IF EXISTS (
   SELECT source_kind, sha256 FROM gs04_source_input
   GROUP BY 1,2 HAVING count(*) > 1
 ) OR EXISTS (
   SELECT source_kind, source_record_key, source_event_index FROM gs04_event_input
   GROUP BY 1,2,3 HAVING count(*) > 1
 ) THEN
   RAISE EXCEPTION '04D duplicate source or event identifiers';
 END IF;
 IF EXISTS (
   SELECT 1 FROM gs04_source_input s
   WHERE (SELECT count(*) FROM gs04_event_input e
          WHERE e.source_kind=s.source_kind) <> s.record_count
 ) THEN
   RAISE EXCEPTION '04D per-source evidence count mismatch';
 END IF;
 IF EXISTS (
   SELECT 1 FROM gs04_event_input e
   WHERE e.identity_resolution_state <> 'unmatched'
     OR e.posting_state = 'posted_verified'
     OR e.source_record_key IS NULL
     OR e.source_event_index < 0
 ) THEN
   RAISE EXCEPTION '04D evidence-only constraints failed';
 END IF;
 IF EXISTS (
   SELECT 1 FROM gs04_source_input t
   JOIN {SOURCE_TABLE} existing
     ON existing.source_kind=t.source_kind AND existing.sha256=t.sha256
   WHERE existing.source_filename IS DISTINCT FROM t.source_filename
      OR existing.record_count IS DISTINCT FROM t.record_count
 ) THEN
   RAISE EXCEPTION '04D existing source metadata differs: refusing overwrite';
 END IF;
END
$gs04_preflight$;

INSERT INTO {SOURCE_TABLE}
 (source_kind, source_filename, sha256, record_count, import_state, note)
SELECT source_kind, source_filename, sha256, record_count,
       'staged', 'Section 04D: verified historical evidence, no ledger posting'
FROM gs04_source_input
ON CONFLICT (source_kind, sha256) DO NOTHING;

INSERT INTO {EVENT_TABLE}
 (source_id, source_record_key, source_event_index, historical_bank_row_id,
  bank_reference, decision_class, tenancy_id_as_reviewed, decision_payload,
  reviewer, reviewed_at, reason, identity_resolution_state, posting_state)
SELECT s.id, e.source_record_key, e.source_event_index, e.historical_bank_row_id,
       e.bank_reference, e.decision_class, e.tenancy_id_as_reviewed,
       e.decision_payload, e.reviewer, NULLIF(e.reviewed_at, '')::timestamptz,
       e.reason, e.identity_resolution_state, e.posting_state
FROM gs04_event_input e
JOIN gs04_source_input input ON input.source_kind=e.source_kind
JOIN {SOURCE_TABLE} s
 ON s.source_kind=input.source_kind AND s.sha256=input.sha256
ON CONFLICT (source_id, source_record_key, source_event_index) DO NOTHING;

DO $gs04_verify$
DECLARE matched_sources integer;
DECLARE matched_events integer;
BEGIN
 SELECT count(*) INTO matched_sources
 FROM {SOURCE_TABLE} s JOIN gs04_source_input t
 ON t.source_kind=s.source_kind AND t.sha256=s.sha256;
 SELECT count(*) INTO matched_events
 FROM {EVENT_TABLE} e
 JOIN {SOURCE_TABLE} s ON s.id=e.source_id
 JOIN gs04_source_input inp ON inp.source_kind=s.source_kind AND inp.sha256=s.sha256;
 IF matched_sources <> {n_sources} OR matched_events <> {n_events} THEN
    RAISE EXCEPTION '04D post-import count discrepancy: sources %, events %',
       matched_sources, matched_events;
 END IF;
 IF EXISTS (
    SELECT 1 FROM gs04_event_input input
    JOIN gs04_source_input src ON src.source_kind=input.source_kind
    JOIN {SOURCE_TABLE} s ON s.source_kind=src.source_kind AND s.sha256=src.sha256
    LEFT JOIN {EVENT_TABLE} e
      ON e.source_id=s.id AND e.source_record_key=input.source_record_key
      AND e.source_event_index=input.source_event_index
    WHERE e.id IS NULL
       OR e.decision_class IS DISTINCT FROM input.decision_class
       OR e.historical_bank_row_id IS DISTINCT FROM input.historical_bank_row_id
       OR e.bank_reference IS DISTINCT FROM input.bank_reference
       OR e.tenancy_id_as_reviewed IS DISTINCT FROM input.tenancy_id_as_reviewed
       OR e.decision_payload IS DISTINCT FROM input.decision_payload
       OR e.reviewer IS DISTINCT FROM input.reviewer
       OR e.reviewed_at IS DISTINCT FROM NULLIF(input.reviewed_at,'')::timestamptz
       OR e.reason IS DISTINCT FROM input.reason
       OR e.identity_resolution_state IS DISTINCT FROM input.identity_resolution_state
       OR e.posting_state IS DISTINCT FROM input.posting_state
 ) THEN
    RAISE EXCEPTION '04D conflicting existing evidence detected: rolled back';
 END IF;
END
$gs04_verify$;

UPDATE {SOURCE_TABLE} s SET import_state='verified'
FROM gs04_source_input t
WHERE s.source_kind=t.source_kind AND s.sha256=t.sha256
  AND s.import_state <> 'verified';

COMMIT;

-- Post-import verification (read-only) can be performed separately.
-- This package CANNOT authorize rent posting or bank-row matching.
"""


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path(__file__).resolve().parent)
    p.add_argument("--backup", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args(argv)
    try:
        preview = prepare_import_preview(a.root, a.backup, a.manifest)
        sql = generate_sql(preview)
        with a.output.open("x", encoding="utf-8") as out:
            out.write(sql)
        print("PROTECTED SQL package generated; DATABASE WRITES: 0")
        print("Verified sources:", preview["source_count"])
        print("Evidence events:", preview["evidence_record_count"])
        print("Approved cheque allocations NOT posted:", preview["pending_cheque_count"])
        print("SQL package saved:", a.output)
        return 0
    except (ValueError, OSError, TypeError, KeyError) as exc:
        print("BLOCKED:", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
