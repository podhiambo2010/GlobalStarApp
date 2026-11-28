"""Section 04D: validate private historical evidence for a future controlled DB import.

No network, database credentials, JSON source writes, or ledger updates.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from section04a_evidence_audit import FILES, BACKUP_REVIEWS
from section04b_staging_manifest import build_manifest

KINDS = {
    "current_individual_review": "live_reviews",
    "individual_review_audit": "audit_history",
    "current_receipt_split": "receipt_splits",
    "cheque_clearance": "clearances",
    "cheque_allocation": "allocations",
    "legacy_reference_ignored": "ignored",
    "legacy_reference_reassignment": "reassignments",
}
DECISIONS = {"assign", "exclude", "pending", "restore"}
AUDIT_ACTIONS = {"assign", "exclude", "pending", "restore", "split_receipt"}


def load_saved_manifest(path: Path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or data.get("mode") != "SECTION_04B_READ_ONLY_STAGING_MANIFEST":
        raise ValueError("Not a Section 04B staging manifest")
    if data.get("schema") != "gs_streamlit_v1" or data.get("state") != "PREVIEW_NOT_AUTHORIZED_FOR_IMPORT":
        raise ValueError("Unexpected schema or prior authorization state")
    if (data.get("import_approved") is not False or data.get("supabase_writes") != 0
            or data.get("rent_postings") != 0):
        raise ValueError("A saved manifest must remain a read-only, unposted preview")
    if not isinstance(data.get("staging_events"), list):
        raise ValueError("Staging manifest contains no evidence list")
    return data


def evidence_class(kind, payload):
    if kind == "current_individual_review":
        decision = payload.get("decision")
        if decision not in DECISIONS:
            raise ValueError(f"Unrecognized tenancy review decision: {decision!r}")
        return decision, "evidence_only"
    if kind == "individual_review_audit":
        action = payload.get("action")
        if action not in AUDIT_ACTIONS:
            raise ValueError(f"Unrecognized tenancy audit action: {action!r}")
        return ("split_receipt" if action == "split_receipt" else action), "evidence_only"
    if kind == "current_receipt_split":
        return "split_receipt", "evidence_only"
    if kind == "cheque_clearance":
        if "rent_posted" not in payload or payload["rent_posted"] is not False:
            raise ValueError("Historical cheque clearance must be explicitly unposted")
        return "cheque_clearance", "evidence_only"
    if kind == "cheque_allocation":
        if payload.get("rent_posted") is not False or payload.get("status") != "allocation_approved_ledger_pending":
            raise ValueError("Historical cheque allocation must be approved and explicitly unposted")
        return "cheque_rent_allocation", "approved_ledger_pending"
    if kind.startswith("legacy_reference_"):
        return "legacy_hint", "evidence_only"
    raise ValueError(f"Unknown source class {kind!r}")


def prepare_import_preview(root, backup, saved_path):
    root, backup = Path(root), Path(backup)
    saved = load_saved_manifest(saved_path)
    fresh = build_manifest(root, backup)
    # The saved preview can contain its original generation time; do not
    # compare non-deterministic timestamps. Compare every preserved event, hash
    # and allocation independently.
    for key in ("source_integrity", "staging_events",
                "staging_event_counts", "approved_allocations_still_unposted", "comparison"):
        if saved.get(key) != fresh[key]:
            raise ValueError(f"Original sources or staging evidence changed: {key}. Regenerate a new preview; do not import the old one.")
    if len(saved["staging_events"]) != sum(saved["staging_event_counts"].values()):
        raise ValueError("Staging counts do not match event records")
    if saved["comparison"]["unresolved_audit_ids"] or saved["comparison"]["review_conflicts"]:
        raise ValueError("Historical conflicts remain unresolved")
    sources = []
    for kind, integrity_key in KINDS.items():
        records = [e for e in saved["staging_events"] if e["source_kind"] == kind]
        info = saved["source_integrity"].get(integrity_key)
        if not records:
            continue
        if not isinstance(info, dict) or not info.get("present"):
            raise ValueError(f"Missing source fingerprint for {kind}")
        if not isinstance(info.get("sha256"), str) or len(info["sha256"]) != 64:
            raise ValueError(f"Invalid source fingerprint for {kind}")
        filename = FILES[integrity_key]
        sources.append({
            "source_kind": kind,
            "source_filename": filename,
            "sha256": info["sha256"],
            "record_count": len(records),
            "import_state": "proposed",
        })
    seen = set()
    events = []
    counts = Counter()
    for e in saved["staging_events"]:
        kind = e.get("source_kind")
        if kind not in KINDS or e.get("historical_evidence_only") is not True:
            raise ValueError("Unsupported or non-evidence-only record")
        key = (kind, e.get("source_record_key"), e.get("source_event_index"))
        if not isinstance(key[1], str) or not key[1] or not isinstance(key[2], int) or key[2] < 0:
            raise ValueError("Invalid staging identity")
        if key in seen:
            raise ValueError("Duplicate staging event identity")
        seen.add(key)
        payload = e.get("payload")
        if kind.startswith("legacy_reference_"):
            if e.get("reference_only_cannot_autopost") is not True:
                raise ValueError("Legacy reference-only hints must prohibit automatic postings")
            # Can be a boolean or historical unit mapping value
            original_payload = {"legacy_value": payload}
        elif isinstance(payload, dict):
            original_payload = payload
        else:
            raise ValueError("Unexpected original event body")
        decision, posting_state = evidence_class(kind, original_payload)
        reference = original_payload.get("bank_reference") or original_payload.get("reference") or (
            e["source_record_key"] if kind.startswith("legacy_reference_") else None)
        bank_row = None if kind.startswith("legacy_reference_") else (
            original_payload.get("bank_row_id") or
            original_payload.get("original_credit_row_id") or
            original_payload.get("successful_credit_row_id") or
            (e["source_record_key"] if kind.startswith("current_") else None)
        )
        events.append({
            "source_kind": kind,
            "source_record_key": key[1],
            "source_event_index": key[2],
            "decision_class": decision,
            "historical_bank_row_id": str(bank_row) if bank_row else None,
            "bank_reference": str(reference) if reference else None,
            "tenancy_id_as_reviewed": str(original_payload.get("tenancy_id")) if original_payload.get("tenancy_id") is not None else None,
            "decision_payload": original_payload,
            "reviewer": original_payload.get("actor") or original_payload.get("reviewer"),
            "reviewed_at": original_payload.get("timestamp_utc") or original_payload.get("reviewed_at_utc") or original_payload.get("recorded_at_utc"),
            "reason": original_payload.get("reason") or original_payload.get("explanation"),
            "identity_resolution_state": "unmatched",
            "posting_state": posting_state,
        })
        counts[decision] += 1
    if len(events) != len(saved["staging_events"]):
        raise ValueError("Incomplete normalization of staging evidence")
    if set(e["source_kind"] for e in events) != set(s["source_kind"] for s in sources):
        raise ValueError("Staging sources and events do not reconcile")
    return {
        "state": "VERIFIED_PREVIEW_NOT_IMPORTED",
        "target_schema": "gs_streamlit_v1",
        "source_count": len(sources),
        "evidence_record_count": len(events),
        "decision_classes": dict(sorted(counts.items())),
        "source_files": sources,
        "normalized_events": events,
        "pending_cheque_count": len(saved["approved_allocations_still_unposted"]),
        "import_authorized": False,
        "ledger_writes": 0,
        "bank_movement_writes": 0,
        "source_file_writes": 0,
        "note": "This is a proposed import plan only. No database write has occurred.",
    }
