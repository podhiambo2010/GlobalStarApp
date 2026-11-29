"""04K package tests: source preservation, no rematching or DB mutations."""
import copy
import unittest
from datetime import datetime

import pandas as pd

from section04k_ledger_source_package import build_ledger_source_package, ledger_source_summary


def master():
    return pd.DataFrame([
        {
            "Tenancy_ID": f"{i}:20250101:stable{i:02d}",
            "Shop #": i,
            "Tenant Name": f"Tenant {i}",
            "Lease_Date_Parsed": pd.Timestamp("2025-01-01"),
            "End_Actual": pd.NaT,
            "Tenancy_Status": "current",
            "Review_Required": False,
        }
        for i in range(1, 32)
    ])


def bank():
    return pd.DataFrame([
        {"Bank_Row_ID": "row-credit:1", "Transaction Date": "10.11.2025",
         "Transaction Details": "Cheque deposit 4680", "Ref_Clean": "SHARED",
         "Money In Num": 30000, "Money Out Num": 0},
        {"Bank_Row_ID": "row-debit:1", "Transaction Date": pd.Timestamp("2025-11-10"),
         "Transaction Details": "Cheque returned", "Ref_Clean": "SHARED",
         "Money In Num": 0, "Money Out Num": -30000},
        {"Bank_Row_ID": "row-cleared:1", "Transaction Date": "2025-11-11",
         "Transaction Details": "Cheque 4680 cleared", "Ref_Clean": "SHARED",
         "Money In Num": 30000, "Money Out Num": 0},
        {"Bank_Row_ID": "row-zero:1", "Transaction Date": "2025-11-11",
         "Transaction Details": "BALANCE B/FWD", "Ref_Clean": "",
         "Money In Num": 0, "Money Out Num": 0},
    ])


class LedgerSourcePackageTests(unittest.TestCase):
    def test_preserves_original_cheque_and_reversal(self):
        x, b = master(), bank()
        x0, b0 = x.copy(deep=True), b.copy(deep=True)
        p = build_ledger_source_package(x, b, "KCB-verified")
        report = ledger_source_summary(p)
        self.assertEqual(report["tenancies"], 31)
        self.assertEqual(report["nonzero_movements"], 3)
        self.assertEqual(report["zero_value_rows"], 1)
        self.assertEqual(report["bank_credits_ksh"], "60000.00")
        self.assertEqual(report["bank_debits_ksh"], "-30000.00")
        self.assertEqual(report["net_bank_movement_ksh"], "30000.00")
        self.assertEqual({r["bank_reference"] for r in p["bank_movements"]}, {"SHARED"})
        self.assertFalse(p["ledger_posting_allowed"])
        self.assertFalse(p["snapshot_sha256_is_original_file_sha256"])
        pd.testing.assert_frame_equal(x, x0)
        pd.testing.assert_frame_equal(b, b0)

    def test_vacancy_remains_in_history_not_tenant_accounts(self):
        x = master()
        x.loc[0, "Tenant Name"] = "UNALLOCATED"
        x.loc[0, "Tenancy_Status"] = "vacancy"
        x.loc[0, "Lease_Date_Parsed"] = pd.NaT
        p = build_ledger_source_package(x, bank(), "KCB-verified")
        summary = ledger_source_summary(p)
        self.assertEqual(summary["tenancies"], 31)
        self.assertEqual(summary["tenant_accounts_to_stage"], 30)
        self.assertEqual(summary["vacancy_history_only"], 1)
        self.assertEqual(len(p["vacancy_history_only"]), 1)
        self.assertFalse(any(r["status"] == "vacancy" for r in p["tenant_accounts_to_stage"]))

    def test_zero_net_does_not_imply_zero_bank_balance(self):
        p = build_ledger_source_package(master(), bank(), "KCB-verified")
        self.assertFalse(ledger_source_summary(p)["net_zero_requires_balance_verification"])
        b = bank()
        b.loc[b["Bank_Row_ID"] == "row-cleared:1", "Money In Num"] = 0
        p = build_ledger_source_package(master(), b, "KCB-verified")
        self.assertTrue(ledger_source_summary(p)["net_zero_requires_balance_verification"])

    def test_reupload_same_source_package_is_identical(self):
        first = build_ledger_source_package(master(), bank(), "KCB-verified")
        second = build_ledger_source_package(master(), bank(), "KCB-verified")
        self.assertEqual(first, second)

    def test_duplicate_bank_row_identity_blocks(self):
        source = bank()
        source.loc[1, "Bank_Row_ID"] = "row-credit:1"
        with self.assertRaisesRegex(ValueError, "Duplicate original bank"):
            build_ledger_source_package(master(), source, "KCB-verified")

    def test_duplicate_tenancy_identity_blocks(self):
        tenants = master()
        tenants.loc[5, "Tenancy_ID"] = tenants.loc[0, "Tenancy_ID"]
        with self.assertRaisesRegex(ValueError, "Duplicate original tenancy"):
            build_ledger_source_package(tenants, bank(), "KCB-verified")

    def test_review_required_blocks_without_rematching(self):
        tenants = master()
        tenants.loc[2, "Review_Required"] = True
        with self.assertRaisesRegex(ValueError, "identity review"):
            build_ledger_source_package(tenants, bank(), "KCB-verified")

    def test_source_account_must_be_confirmed(self):
        with self.assertRaisesRegex(ValueError, "Select and verify"):
            build_ledger_source_package(master(), bank(), "")

    def test_bad_amount_and_sign_block(self):
        frame = bank()
        frame.loc[1, "Money Out Num"] = 30000
        with self.assertRaisesRegex(ValueError, "sign convention"):
            build_ledger_source_package(master(), frame, "KCB-verified")

if __name__ == "__main__":
    unittest.main()
