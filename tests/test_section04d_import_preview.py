"""Section 04D source verification and import normalization contract tests."""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from section04d_import_preview import prepare_import_preview


class ImportPreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "manifest.json"
        self.manifest = {
            "mode": "SECTION_04B_READ_ONLY_STAGING_MANIFEST",
            "schema": "gs_streamlit_v1",
            "state": "PREVIEW_NOT_AUTHORIZED_FOR_IMPORT",
            "import_approved": False,
            "supabase_writes": 0,
            "rent_postings": 0,
            "comparison": {"unresolved_audit_ids": [], "review_conflicts": []},
            "source_integrity": {
                "live_reviews": {"present": True, "sha256": "a" * 64}
            },
            "staging_event_counts": {"current_individual_review": 1},
            "staging_events": [{
                "source_kind": "current_individual_review",
                "source_record_key": "original-row-123",
                "source_event_index": 0,
                "historical_evidence_only": True,
                "payload": {"decision": "exclude", "bank_reference": "REF1", "reason": "returned transaction"},
            }],
            "approved_allocations_still_unposted": [],
        }
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.manifest), encoding="utf-8")

    def preview(self, fresh=None):
        with patch("section04d_import_preview.build_manifest", return_value=fresh or copy.deepcopy(self.manifest)):
            return prepare_import_preview(Path(self.tmp.name), Path(self.tmp.name), self.path)

    def test_preview_has_no_financial_writes(self):
        result = self.preview()
        self.assertEqual(result["evidence_record_count"], 1)
        self.assertEqual(result["source_count"], 1)
        self.assertFalse(result["import_authorized"])
        self.assertEqual(result["bank_movement_writes"], 0)
        self.assertEqual(result["ledger_writes"], 0)
        self.assertEqual(result["normalized_events"][0]["decision_class"], "exclude")
        self.assertEqual(result["normalized_events"][0]["identity_resolution_state"], "unmatched")

    def test_changed_original_payload_blocks(self):
        fresh = copy.deepcopy(self.manifest)
        fresh["staging_events"][0]["payload"]["reason"] = "changed"
        with self.assertRaisesRegex(ValueError, "changed"):
            self.preview(fresh)

    def test_no_autopost_legacy_reference_only(self):
        self.manifest["staging_events"] = [{
            "source_kind": "legacy_reference_ignored",
            "source_record_key": "SHAREDREF",
            "source_event_index": 0,
            "historical_evidence_only": True,
            "reference_only_cannot_autopost": True,
            "payload": True,
        }]
        self.manifest["staging_event_counts"] = {"legacy_reference_ignored": 1}
        self.manifest["source_integrity"] = {
            "ignored": {"present": True, "sha256": "b" * 64}
        }
        self.save()
        result = self.preview()
        record = result["normalized_events"][0]
        self.assertEqual(record["decision_class"], "legacy_hint")
        self.assertIsNone(record["historical_bank_row_id"])
        self.assertEqual(record["identity_resolution_state"], "unmatched")

    def test_duplicate_event_identity_blocks(self):
        self.manifest["staging_events"].append(copy.deepcopy(self.manifest["staging_events"][0]))
        self.manifest["staging_event_counts"]["current_individual_review"] = 2
        self.save()
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.preview()

    def test_unknown_decision_blocks(self):
        self.manifest["staging_events"][0]["payload"]["decision"] = "banking_magic"
        self.save()
        with self.assertRaisesRegex(ValueError, "Unrecognized"):
            self.preview()

    def test_posted_cheque_allocation_blocks(self):
        self.manifest["staging_events"] = [{
            "source_kind": "cheque_allocation",
            "source_record_key": "good-credit",
            "source_event_index": 0,
            "historical_evidence_only": True,
            "payload": {"status": "allocation_approved_ledger_pending", "rent_posted": True},
        }]
        self.manifest["staging_event_counts"] = {"cheque_allocation": 1}
        self.manifest["source_integrity"] = {
            "allocations": {"present": True, "sha256": "c" * 64}
        }
        self.save()
        with self.assertRaisesRegex(ValueError, "unposted"):
            self.preview()


if __name__ == "__main__":
    unittest.main()
