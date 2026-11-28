"""04H concentrates on existing unresolved reviews, never re-matching credits."""
import unittest
import pandas as pd
from section04h_focus_cases import pending_case_review


class FocusCaseTests(unittest.TestCase):
    def setUp(self):
        self.rows = pd.DataFrame([
            {"Bank_Row_ID": "a:1", "Transaction Date": "15.10.2025",
             "Transaction Details": "Payer uncertain", "Money In Num": 5000,
             "Ref_Clean": "RA", "Arrears review classification": "Needs manual review",
             "Original allocation status": "Pending (reviewed)",
             "Existing tenancy ID": "", "Existing tenant": "",
             "Existing evidence / next action": "Previously pending"},
            {"Bank_Row_ID": "b:1", "Transaction Date": "16.10.2025",
             "Transaction Details": "Transfer reversals", "Money In Num": 10000,
             "Ref_Clean": "RB", "Arrears review classification": "Outside existing arrears credit set",
             "Original allocation status": "Not present in arrears eligible-credit table",
             "Existing tenancy ID": "", "Existing tenant": "",
             "Existing evidence / next action": "Check validity"},
            {"Bank_Row_ID": "c:1", "Transaction Date": "17.10.2025",
             "Transaction Details": "MC Home Decor rent", "Money In Num": 15000,
             "Ref_Clean": "RC", "Arrears review classification": "Automatically identified — not approved",
             "Original allocation status": "Identified (verify before notice)",
             "Existing tenancy ID": "7:mc", "Existing tenant": "MC Home Decor",
             "Existing evidence / next action": "Preserve identified"},
        ])
        self.bank = pd.DataFrame([{"Bank_Row_ID": "a:1", "Valid_Credit": True},
                                  {"Bank_Row_ID": "c:1", "Valid_Credit": True}])

    def test_only_two_unresolved_and_prior_classification_retained(self):
        result = pending_case_review(self.rows, self.bank)
        self.assertEqual(len(result), 2)
        self.assertEqual(result.iloc[0]["Earlier review status"], "Pending (reviewed)")
        self.assertIn("Removed before", result.iloc[1]["Bank validity evidence"])
        self.assertFalse(result["Bank row ID"].eq("c:1").any())
        self.assertTrue(result["Decision"].eq("UNRESOLVED — NO WRITES").all())

    def test_mutation_protection(self):
        rows, bank = self.rows.copy(deep=True), self.bank.copy(deep=True)
        pending_case_review(self.rows, self.bank)
        pd.testing.assert_frame_equal(self.rows, rows)
        pd.testing.assert_frame_equal(self.bank, bank)

    def test_duplicate_bank_rows_block(self):
        duplicate = pd.concat([self.bank, self.bank.iloc[[0]]], ignore_index=True)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            pending_case_review(self.rows, duplicate)


if __name__ == "__main__":
    unittest.main()
