"""04G must reuse Arrears Payment Reminders classifications, never rematch names."""
import unittest
import pandas as pd
from section04g_arrears_bridge import compare_existing_arrears_classification, arrears_bridge_groups


class ExistingArrearsBridgeTests(unittest.TestCase):
    def setUp(self):
        self.register = pd.DataFrame([
            {"Tenancy_ID": "7:mc", "Tenant Name": "MC Home Decor", "Shop #": 7},
            {"Tenancy_ID": "10:mowlem", "Tenant Name": "Mowlem Holdings Limited", "Shop #": 10},
        ])
        self.screened = pd.DataFrame([
            {"Bank_Row_ID": "bank-row-mc:1", "Transaction Date": "06.10.2025",
             "Transaction Details": "Agent Deposit Rent MC Home Decor",
             "Money In Num": 15000, "Ref_Clean": "FT1",
             "Screening category": "Unclassified incoming credit"},
            {"Bank_Row_ID": "bank-row-mowlem:1", "Transaction Date": "09.10.2025",
             "Transaction Details": "Rent Oct 2025 MOWLEM HOLDINGS",
             "Money In Num": 25000, "Ref_Clean": "FT2",
             "Screening category": "Unclassified incoming credit"},
            {"Bank_Row_ID": "excluded-original:1", "Transaction Date": "10.10.2025",
             "Transaction Details": "Excluded by bank validity",
             "Money In Num": 8000, "Ref_Clean": "FT3",
             "Screening category": "Unclassified incoming credit"},
        ])
        self.credits = pd.DataFrame([
            {"Bank_Row_ID": "bank-row-mc:1", "Tenancy_ID": "7:mc",
             "Allocation_Status": "Identified (verify before notice)"},
            {"Bank_Row_ID": "bank-row-mowlem:1", "Tenancy_ID": "10:mowlem",
             "Allocation_Status": "Assigned (reviewed)"},
        ])

    def test_reuses_identified_alias_without_rematching(self):
        original = self.credits.copy(deep=True)
        out = compare_existing_arrears_classification(self.screened, self.register, self.credits)
        self.assertEqual(out.iloc[0]["Existing tenant"], "MC Home Decor")
        self.assertEqual(out.iloc[0]["Original allocation status"], "Identified (verify before notice)")
        self.assertEqual(out.iloc[0]["Arrears review classification"], "Automatically identified — not approved")
        self.assertEqual(out.iloc[1]["Arrears review classification"], "Approved tenancy allocations")
        self.assertEqual(out.iloc[2]["Arrears review classification"], "Outside existing arrears credit set")
        self.assertFalse(out["New allocation created"].any())
        pd.testing.assert_frame_equal(original, self.credits)

    def test_previously_pending_remains_pending(self):
        self.credits.loc[1, "Allocation_Status"] = "Pending (reviewed)"
        self.credits.loc[1, "Tenancy_ID"] = None
        out = compare_existing_arrears_classification(self.screened, self.register, self.credits)
        self.assertEqual(out.iloc[1]["Arrears review classification"], "Needs manual review")

    def test_no_guess_for_stale_tenancy_id(self):
        self.credits.loc[0, "Tenancy_ID"] = "unknown-id"
        out = compare_existing_arrears_classification(self.screened, self.register, self.credits)
        self.assertEqual(out.iloc[0]["Arrears review classification"], "Needs identity verification")
        self.assertEqual(out.iloc[0]["Existing tenant"], "")

    def test_preserves_original_classification_without_mutation(self):
        before_screened = self.screened.copy(deep=True)
        before_tenants = self.register.copy(deep=True)
        out = compare_existing_arrears_classification(self.screened, self.register, self.credits)
        self.assertEqual(sum(len(x) for x in arrears_bridge_groups(out).values()), len(out))
        pd.testing.assert_frame_equal(before_screened, self.screened)
        pd.testing.assert_frame_equal(before_tenants, self.register)

    def test_duplicate_bank_identity_rejected(self):
        duplicate = pd.concat([self.credits, self.credits.iloc[[0]]], ignore_index=True)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            compare_existing_arrears_classification(self.screened, self.register, duplicate)


if __name__ == "__main__":
    unittest.main()
