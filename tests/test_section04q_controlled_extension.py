"""Section 04Q regression: preserve original identities and block ambiguities."""
import unittest
import pandas as pd
from section04q_controlled_extension import build_extension_manifest, build_controlled_sql, verify_imported_extension

def bank(rows):
    return pd.DataFrame(rows, columns=[
        "Transaction Date", "Transaction Details", "Ref_Clean",
        "Money In Num", "Money Out Num"
    ])

class ControlledExtensionTests(unittest.TestCase):
    def setUp(self):
        self.old = bank([
            ("21.09.2025", "Original rent evidence " + str(i),
             "ORIG" + str(i), 10000, 0)
            for i in range(455)
        ])

    def test_new_bank_movements_and_existing_overlap(self):
        extra = bank([
            ("02.01.2023", "Prior historic bank row", "OLD2023", 500, 0),
            ("11.11.2026", "Bank charge", "CHARGE", 0, -62.75),
            ("21.09.2025", "Original rent evidence 1", "ORIG1", 10000, 0),
        ])
        manifest = build_extension_manifest(extra, self.old)
        self.assertEqual(manifest["new_source_rows"], 2)
        self.assertEqual(manifest["overlap_already_preserved"], 1)
        self.assertEqual(manifest["new_source_total_ksh"], "437.25")
        self.assertEqual(manifest["financial_postings"], 0)
        sql = build_controlled_sql(manifest)
        self.assertIn("existing source identity collision", sql)
        self.assertIn("equivalent source movement already exists", sql)
        self.assertIn("post-insert source record verification failed", sql)
        self.assertIn('"gs_streamlit_v1".import_batches', sql)
        self.assertIn('"gs_streamlit_v1".batch_movements', sql)
        self.assertIn("first_batch_id", sql)
        self.assertIn("'SOURCE_MANIFEST'", sql)
        self.assertIn("snapshot_sha256", sql)
        self.assertIn("ON CONFLICT DO NOTHING", sql)
        self.assertNotIn("file_sha256)", sql)
        self.assertIn("COMMIT;", sql)
        self.assertNotIn("allocation_reviews", sql)
        self.assertNotIn("rent_charges", sql)

    def test_repeat_same_candidate_is_blocked(self):
        repeated = bank([
            ("02.01.2023", "Same cash", "REF", 10000, 0),
            ("02.01.2023", "Same cash", "REF", 10000, 0),
        ])
        with self.assertRaisesRegex(ValueError, "Repeated identical"):
            build_extension_manifest(repeated, self.old)

    def test_same_reference_different_movements_survive(self):
        new = bank([
            ("10.10.2026", "Bank mobile transfer", "SAME", 0, -6500),
            ("10.10.2026", "Reversal", "SAME", 6500, 0),
        ])
        m = build_extension_manifest(new, self.old)
        self.assertEqual(m["new_source_rows"], 2)
        self.assertEqual(m["new_source_total_ksh"], "0.00")

    def test_live_manifest_verification_before_and_after_import(self):
        new = bank([("03.01.2023", "Historical extra", "EARLY", 2500, 0)])
        m = build_extension_manifest(new, self.old)
        stored = pd.DataFrame([{
            "Transaction Date": "2023-01-03", "Transaction Details": "Historical extra",
            "Ref_Clean": "EARLY", "amount": 2500,
            "Bank_Row_ID": m["source_records"][0]["bank_statement_row_id"],
        }])
        self.assertTrue(verify_imported_extension(m, stored)["all_imported"])
        stored.loc[0, "amount"] = 3500
        with self.assertRaisesRegex(ValueError, "differs"):
            verify_imported_extension(m, stored)
        stored = stored.iloc[:0]
        self.assertEqual(verify_imported_extension(m, stored)["missing_rows"], 1)

    def test_wrong_account_fails(self):
        with self.assertRaisesRegex(ValueError, "verified KCB"):
            build_extension_manifest(bank([]), self.old, "OTHER")

    def test_unchanged_existing_is_not_duplicated(self):
        incoming = bank([
            ("21.09.2025", "Original rent evidence 1", "ORIG1", 10000, 0)
        ])
        m = build_extension_manifest(incoming, self.old)
        self.assertEqual(m["new_source_rows"], 0)
        with self.assertRaisesRegex(ValueError, "No verified candidate"):
            build_controlled_sql(m)

if __name__ == "__main__":
    unittest.main()
