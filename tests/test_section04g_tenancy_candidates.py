"""04G read-only tenancy evidence tests."""
import unittest
import pandas as pd
from section04g_tenancy_candidates import match_tenancy_candidates, candidate_groups


class TenantEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tenancies = pd.DataFrame([
            {"Tenancy_ID": "3:20240916:mash", "Tenant Name": "Mash East Africa Limited",
             "Shop #": 3, "Lease_Date_Parsed": pd.Timestamp("2024-09-16"),
             "End_Actual": pd.NaT, "Tenancy_Status": "current", "Review_Required": False},
            {"Tenancy_ID": "7:20250701:mc", "Tenant Name": "MC Home Decor",
             "Shop #": 7, "Lease_Date_Parsed": pd.Timestamp("2025-07-01"),
             "End_Actual": pd.NaT, "Tenancy_Status": "current", "Review_Required": False},
            {"Tenancy_ID": "10:20250701:mowlem", "Tenant Name": "Mowlem Holdings Limited",
             "Shop #": 10, "Lease_Date_Parsed": pd.Timestamp("2025-07-01"),
             "End_Actual": pd.NaT, "Tenancy_Status": "current", "Review_Required": False},
            {"Tenancy_ID": "14:20250701:h", "Tenant Name": "Hiline Global Solutions Limited",
             "Shop #": 14, "Lease_Date_Parsed": pd.Timestamp("2025-07-01"),
             "End_Actual": pd.NaT, "Tenancy_Status": "current", "Review_Required": False},
            {"Tenancy_ID": "16:20240101:mowlem", "Tenant Name": "Mowlem Investments Limited",
             "Shop #": 16, "Lease_Date_Parsed": pd.Timestamp("2024-01-01"),
             "End_Actual": pd.Timestamp("2025-08-31"), "Tenancy_Status": "former", "Review_Required": False},
        ])

    @staticmethod
    def screened(details, date="06.10.2025", category="Unclassified incoming credit"):
        return pd.DataFrame([{
            "Bank_Row_ID": "unique-bank-row:1", "Transaction Date": date,
            "Transaction Details": details, "Money In Num": 25000,
            "Ref_Clean": "REF", "Screening category": category
        }])

    def test_unique_legal_name_and_date_becomes_candidate_not_rent(self):
        result = match_tenancy_candidates(self.screened("Transfer Rent Oct 2025 MOWLEM HOLDINGS LIMITED"), self.tenancies)
        row = result.iloc[0]
        self.assertIn("Strong tenant candidate", row["Candidate status"])
        self.assertEqual(row["Possible tenancy ID"], "10:20250701:mowlem")
        self.assertEqual(row["Accounting period"], "NOT VERIFIED")
        self.assertEqual(row["Decision"], "SUGGESTION ONLY — NOT ALLOCATED")

    def test_full_mc_home_decor_name(self):
        result = match_tenancy_candidates(self.screened("Agent Deposit Rent MC Home Decor"), self.tenancies)
        self.assertEqual(result.iloc[0]["Possible tenant"], "MC Home Decor")

    def test_ambiguous_tenants_are_not_silently_assigned(self):
        duplicated_name = self.tenancies.loc[self.tenancies["Tenant Name"] == "Mowlem Holdings Limited"].copy()
        duplicated_name.loc[:, "Tenancy_ID"] = "11:20250701:mowlem-other"
        duplicated_name.loc[:, "Shop #"] = 11
        both = pd.concat([self.tenancies, duplicated_name], ignore_index=True)
        result = match_tenancy_candidates(self.screened("Transfer MOWLEM HOLDINGS rent"), both)
        self.assertIn("Ambiguous", result.iloc[0]["Candidate status"])
        self.assertEqual(result.iloc[0]["Possible tenancy ID"], "")

    def test_unknown_payer_kept_visible(self):
        result = match_tenancy_candidates(self.screened("Pesalink mystery customer"), self.tenancies)
        self.assertIn("Unidentified", result.iloc[0]["Candidate status"])
        self.assertEqual(result.iloc[0]["Matched tenancies"], 0)

    def test_non_unclassified_cheque_not_rematched(self):
        result = match_tenancy_candidates(self.screened("MASH EAST AFRICA", category="Approved cheque — posting pending"), self.tenancies)
        self.assertTrue(result.empty)

    def test_no_mutations(self):
        screened = self.screened("MOWLEM HOLDINGS")
        original_t = self.tenancies.copy(deep=True)
        original_s = screened.copy(deep=True)
        match_tenancy_candidates(screened, self.tenancies)
        pd.testing.assert_frame_equal(self.tenancies, original_t)
        pd.testing.assert_frame_equal(screened, original_s)

    def test_date_outside_occupancy_not_strong(self):
        result = match_tenancy_candidates(self.screened("MOWLEM HOLDINGS LIMITED", date="06.10.2023"), self.tenancies)
        self.assertIn("Ambiguous", result.iloc[0]["Candidate status"])


if __name__ == "__main__":
    unittest.main()
