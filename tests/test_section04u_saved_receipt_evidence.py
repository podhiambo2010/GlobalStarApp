"""Read-only regression coverage for historical receipt evidence integration."""
import unittest
from copy import deepcopy
import pandas as pd
from section04u_saved_receipt_evidence import integrate_saved_receipts


def evidence():
    monthly = [
        {"Tenancy ID": "unit10", "Rent month": "2025-11-01", "Tenant": "Mowlem",
         "Provisional charge (KSh; not posted)": "25000.00"},
        {"Tenancy ID": "unit13", "Rent month": "2025-11-01", "Tenant": "Mowlem",
         "Provisional charge (KSh; not posted)": "20000.00"}
    ]
    splits = {
        "creditA": {"tenancy_id": "unit10", "original_amount_cents": 3100000,
                    "components": [
                        {"kind": "current_rent", "amount_cents": 2500000,
                         "period_start": "2025-11-01", "period_end": "2025-11-30"},
                        {"kind": "security_deposit", "amount_cents": 600000,
                         "period_start": None, "period_end": None}]},
        "creditB": {"tenancy_id": "unit13", "original_amount_cents": 2000000,
                    "components": [
                        {"kind": "advance_rent", "amount_cents": 2000000,
                         "period_start": "2025-11-01", "period_end": "2025-11-30"}]}
    }
    bank = pd.DataFrame([{"Bank_Row_ID": "creditA", "amount": 31000},
                         {"Bank_Row_ID": "creditB", "amount": 20000}])
    return monthly, splits, bank


class ExistingReceiptTests(unittest.TestCase):
    def test_split_categories_not_merged_into_rent_or_posted(self):
        monthly, splits, bank = evidence()
        before_splits = deepcopy(splits)
        result = integrate_saved_receipts(monthly, splits, bank, None)
        self.assertEqual(monthly[0]["Saved split current rent (KSh; unposted)"], "25000.00")
        self.assertEqual(monthly[0]["Saved split advance rent (KSh; held)"], "0.00")
        self.assertEqual(monthly[1]["Saved split advance rent (KSh; held)"], "20000.00")
        self.assertEqual(monthly[0]["Provisional charge (KSh; not posted)"], "25000.00")
        self.assertEqual(splits, before_splits)
        self.assertEqual(result["financial_postings_created"], 0)
        self.assertEqual(result["matched_split_components"], 3)

    def test_absent_source_is_not_financially_verified(self):
        monthly, splits, bank = evidence()
        result = integrate_saved_receipts(monthly, splits, bank.iloc[:1], None)
        self.assertEqual(monthly[1]["Saved split advance rent (KSh; held)"], "0.00")
        self.assertTrue(result["receipt_split_exceptions"])
        self.assertEqual(result["matched_split_components"], 2)

    def test_source_amount_conflict_fails_without_overwriting(self):
        monthly, splits, bank = evidence()
        bank.loc[0, "amount"] = 31001
        with self.assertRaisesRegex(ValueError, "conflicts"):
            integrate_saved_receipts(monthly, splits, bank, None)

    def test_saved_split_total_must_match_original(self):
        monthly, splits, bank = evidence()
        splits["creditA"]["components"][1]["amount_cents"] = 700000
        with self.assertRaisesRegex(ValueError, "does not sum"):
            integrate_saved_receipts(monthly, splits, bank, None)

    def test_multimonth_advance_is_held_not_arbitrarily_split(self):
        monthly, splits, bank = evidence()
        splits["creditB"]["components"][0]["period_end"] = "2025-12-31"
        result = integrate_saved_receipts(monthly, splits, bank, None)
        self.assertEqual(monthly[1]["Saved split advance rent (KSh; held)"], "0.00")
        self.assertIn("spans months", result["receipt_split_exceptions"][0]["Reason"])

    def test_mowlem_unit_deposits_remain_separate_from_receipt_splits(self):
        monthly, splits, bank = evidence()
        deposits = {"records": {
            "10": {"unit": 10, "expected": 75000.0, "owner_reported_paid": 75000,
                   "status": "Owner-confirmed paid; bank evidence pending", "evidence": "Owner note"},
            "13": {"unit": 13, "expected": 60000.0, "owner_reported_paid": 0,
                   "status": "Owner-confirmed unpaid", "evidence": "Owner note"}},
                    "history": []}
        result = integrate_saved_receipts(monthly, splits, bank, deposits)
        self.assertEqual(len(result["owner_deposit_evidence"]), 2)
        self.assertEqual(monthly[0]["Saved split current rent (KSh; unposted)"], "25000.00")
        self.assertEqual(result["financial_postings_created"], 0)


if __name__ == "__main__":
    unittest.main()
