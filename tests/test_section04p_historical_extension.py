"""04P historical KCB extension is read-only and overlap-aware."""
import unittest
import pandas as pd
from section04p_historical_extension import historical_extension_preview


def bank(rows):
    return pd.DataFrame(rows, columns=[
        "Transaction Date", "Transaction Details", "Ref_Clean",
        "Money In Num", "Money Out Num"
    ])


class HistoricalExtensionTests(unittest.TestCase):
    def test_overlap_and_new_2023_are_distinct_from_duplicate_import(self):
        existing = bank([("21.09.2025", "Rent from A", "REF1", 10000, 0)])
        incoming = bank([
            ("03.01.2023", "Rent from X", "REF2", 5000, 0),
            ("21.09.2025", "Rent from A", "REF1", 10000, 0),
        ])
        result = historical_extension_preview(incoming, existing)
        self.assertEqual(result["new_candidate_rows"], 1)
        self.assertEqual(result["overlap_exact_unique_rows"], 1)
        self.assertEqual(result["financial_writes"], 0)
        self.assertEqual(result["stage1b_checkpoint"], "2025-09-01")

    def test_identical_repeated_rows_are_held(self):
        old = bank([("02.01.2023", "Cash X", "R", 10000, 0)])
        incoming = bank([
            ("02.01.2023", "Cash X", "R", 10000, 0),
            ("02.01.2023", "Cash X", "R", 10000, 0),
        ])
        result = historical_extension_preview(incoming, old)
        self.assertEqual(result["identity_verification_rows"], 2)
        self.assertEqual(result["overlap_exact_unique_rows"], 0)

    def test_debit_and_credit_same_reference_are_not_collapsed(self):
        old = bank([])
        incoming = bank([
            ("01.11.2026", "Bank to mobile charge", "SAME", 0, -62.75),
            ("01.11.2026", "Bank to mobile reversal", "SAME", 62.75, 0),
        ])
        result = historical_extension_preview(incoming, old)
        self.assertEqual(result["new_candidate_rows"], 2)
        self.assertEqual(result["incoming_nonzero_rows"], 2)

    def test_missing_date_blocks(self):
        with self.assertRaisesRegex(ValueError, "Missing bank transaction date"):
            historical_extension_preview(bank([(None, "X", "R", 100, 0)]), bank([]))

if __name__ == "__main__":
    unittest.main()
