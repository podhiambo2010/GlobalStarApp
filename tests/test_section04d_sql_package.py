"""Section 04D private SQL package: transaction and idempotence contract tests."""
import json
import unittest
from section04d_sql_package import generate_sql


class Section04DPackageTests(unittest.TestCase):
    def setUp(self):
        self.preview = {
            "state": "VERIFIED_PREVIEW_NOT_IMPORTED",
            "import_authorized": False,
            "ledger_writes": 0,
            "bank_movement_writes": 0,
            "source_file_writes": 0,
            "source_files": [
                {"source_kind": "current_individual_review", "source_filename": "tenancy_bank_reviews_v1.json",
                 "sha256": "a" * 64, "record_count": 1, "import_state": "proposed"},
            ],
            "normalized_events": [{
                "source_kind": "current_individual_review",
                "source_record_key": "r1",
                "source_event_index": 0,
                "decision_class": "exclude",
                "historical_bank_row_id": "r1",
                "bank_reference": "FT26284R9HMB",
                "tenancy_id_as_reviewed": None,
                "decision_payload": {"decision": "exclude", "reason": "fee & transfer reversed"},
                "reviewer": None,
                "reviewed_at": None,
                "reason": "fee & transfer reversed",
                "identity_resolution_state": "unmatched",
                "posting_state": "evidence_only",
            }],
            "evidence_record_count": 1,
        }

    def test_atomic_retryable_and_no_ledger_tables(self):
        sql = generate_sql(self.preview)
        self.assertIn("BEGIN;", sql)
        self.assertIn("COMMIT;", sql)
        self.assertIn("ON CONFLICT (source_id, source_record_key, source_event_index) DO NOTHING", sql)
        self.assertIn("04D conflicting existing evidence detected: rolled back", sql)
        self.assertIn("pg_advisory_xact_lock", sql)
        self.assertNotIn("INSERT INTO gs_streamlit_v1.bank_movements", sql)
        self.assertNotIn("INSERT INTO gs_streamlit_v1.allocation_reviews", sql)
        self.assertNotIn("INSERT INTO gs_streamlit_v1.tenancies", sql)
        self.assertIn("FT26284R9HMB", sql)

    def test_generation_is_deterministic(self):
        self.assertEqual(generate_sql(self.preview), generate_sql(self.preview))

    def test_reject_auto_match_or_posted_events(self):
        self.preview["normalized_events"][0]["identity_resolution_state"] = "exact_row"
        with self.assertRaises(ValueError):
            generate_sql(self.preview)
        self.preview["normalized_events"][0]["identity_resolution_state"] = "unmatched"
        self.preview["normalized_events"][0]["posting_state"] = "posted_verified"
        with self.assertRaises(ValueError):
            generate_sql(self.preview)

    def test_reject_duplicate_event_keys(self):
        self.preview["normalized_events"].append(dict(self.preview["normalized_events"][0]))
        self.preview["evidence_record_count"] = 2
        self.preview["source_files"][0]["record_count"] = 2
        with self.assertRaisesRegex(ValueError, "Duplicate event identity"):
            generate_sql(self.preview)

    def test_reject_unverified_preview(self):
        self.preview["state"] = "UNVERIFIED"
        with self.assertRaises(ValueError):
            generate_sql(self.preview)


if __name__ == "__main__":
    unittest.main()
