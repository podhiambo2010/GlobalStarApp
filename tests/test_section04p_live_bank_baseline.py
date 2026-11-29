"""Regression checks: 04P reuses the main uploaded statement and DB baseline."""
import unittest
import pandas as pd
from section04p_historical_extension import historical_extension_preview
from section04p_live_bank_baseline import source_coverage_report


class HistoricalCoverageTests(unittest.TestCase):
    def test_existing_statement_is_not_marked_new(self):
        current = pd.DataFrame([{
            "Transaction Date": "21.09.2025",
            "Transaction Details": "Rent from tenant",
            "Ref_Clean": "FTTEST",
            "Money In Num": 20000,
            "Money Out Num": 0,
        }])
        preserved = pd.DataFrame([{
            "Transaction Date": "2025-09-21",
            "Transaction Details": "Rent from tenant",
            "Ref_Clean": "FTTEST",
            "amount": 20000,
            "Bank_Row_ID": "old-row-1",
        }])
        result = historical_extension_preview(current, preserved)
        self.assertEqual(result["overlap_exact_unique_rows"], 1)
        self.assertEqual(result["new_candidate_rows"], 0)
        coverage = source_coverage_report(result, preserved)
        self.assertEqual(coverage["stored_movement_count"], 1)
        self.assertFalse(coverage["complete_from_2023_verified"])

    def test_historical_source_without_overlap_is_candidate_only(self):
        current = pd.DataFrame([{
            "Transaction Date": "03.01.2023",
            "Transaction Details": "Earlier payment",
            "Ref_Clean": "FT2023",
            "Money In Num": 30000,
            "Money Out Num": 0,
        }])
        preserved = pd.DataFrame([{
            "Transaction Date": "2025-09-21",
            "Transaction Details": "Later rent",
            "Ref_Clean": "FT2025",
            "amount": 20000,
        }])
        result = historical_extension_preview(current, preserved)
        self.assertEqual(result["new_candidate_rows"], 1)
        self.assertEqual(result["financial_writes"], 0)


if __name__ == "__main__":
    unittest.main()
