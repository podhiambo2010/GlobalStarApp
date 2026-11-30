"""04T monthly reconciliation: strict source reuse and zero financial writes."""
import unittest
from copy import deepcopy
from datetime import date
import pandas as pd

from section04t_monthly_reconciliation import reconcile_monthly_evidence


def sources():
    charges = {
        "provisional_eligible_tenancies": [
            {"tenancy_id": "mash", "tenant": "Mash", "unit": "3",
             "source_status": "current", "monthly_rate_ksh": 20000,
             "provisional_period_rent_ksh": 40000,
             "lease_start": "2024-09-16", "actual_departure": None,
             "period_start": "2025-11-01", "period_end": "2025-12-31"},
            {"tenancy_id": "dream", "tenant": "Dreamline", "unit": "5",
             "source_status": "current", "monthly_rate_ksh": 30000,
             "provisional_period_rent_ksh": 60000,
             "lease_start": "2022-10-05", "actual_departure": None,
             "period_start": "2025-11-01", "period_end": "2025-12-31"}
        ],
        "nonposting_exceptions": [],
        "total_provisional_rent_ksh": 100000,
    }
    openings = {
        "source_records": 2, "unmatched_tenancy_identifiers": [],
        "tenancy_evidence": [
            {"tenancy_id": "mash", "source_recorded": True,
             "signed_balance_ksh": 0, "as_of": "2025-09-01"},
            {"tenancy_id": "dream", "source_recorded": True,
             "signed_balance_ksh": 0, "as_of": "2025-09-01"}
        ]
    }
    approvals = pd.DataFrame([
        {"Tenancy ID": "mash", "Successful bank row ID": "c1",
         "Rent month": "2025-11-01", "Approved rent (KSh)": "20000",
         "Approval status": "APPROVED — NOT POSTED"},
        {"Tenancy ID": "mash", "Successful bank row ID": "c1",
         "Rent month": "2025-12-01", "Approved rent (KSh)": "20000",
         "Approval status": "APPROVED — NOT POSTED"},
        {"Tenancy ID": "mash", "Successful bank row ID": "c1",
         "Rent month": "2026-01-01", "Approved rent (KSh)": "20000",
         "Approval status": "APPROVED — NOT POSTED"},
        {"Tenancy ID": "dream", "Successful bank row ID": "c2",
         "Rent month": "2025-11-01", "Approved rent (KSh)": "30000",
         "Approval status": "APPROVED — NOT POSTED"}
    ])
    return charges, openings, approvals


class MonthlyEvidenceTests(unittest.TestCase):
    def test_approved_receipts_not_reallocated_or_posted(self):
        charges, openings, approvals = sources()
        original = deepcopy(charges)
        result = reconcile_monthly_evidence(charges, openings, approvals, 2)
        self.assertEqual(result["tenant_accounts"], 2)
        self.assertEqual(result["monthly_preview_rows"], 4)
        self.assertEqual(result["approved_cheque_total_ksh"], "90000.00")
        self.assertEqual(result["new_rent_allocations"], 0)
        self.assertEqual(result["new_financial_postings"], 0)
        self.assertFalse(result["posting_enabled"])
        self.assertEqual(len(result["outside_preview_approved_periods"]), 1)
        self.assertEqual(charges, original)
        self.assertEqual([r["Approved cheque rent (KSh; not posted)"]
                          for r in result["monthly_rows"]],
                         ["20000.00", "20000.00", "30000.00", "0.00"])
        self.assertTrue(all(r["Arrears"] == "NOT ESTABLISHED" for r in result["monthly_rows"]))

    def test_reject_changed_tenant_identity(self):
        charges, openings, approvals = sources()
        approvals.loc[0, "Tenancy ID"] = "missing"
        with self.assertRaisesRegex(ValueError, "does not exist"):
            reconcile_monthly_evidence(charges, openings, approvals, 2)

    def test_no_duplicate_cheque_components(self):
        charges, openings, approvals = sources()
        approvals.loc[1, "Rent month"] = "2025-11-01"
        with self.assertRaisesRegex(ValueError, "Duplicate original approved"):
            reconcile_monthly_evidence(charges, openings, approvals, 2)

    def test_prorates_occupied_partial_month(self):
        charges, openings, approvals = sources()
        charges["provisional_eligible_tenancies"][0]["lease_start"] = "2025-11-16"
        charges["provisional_eligible_tenancies"][0]["provisional_period_rent_ksh"] = 30000
        charges["total_provisional_rent_ksh"] = 90000
        result = reconcile_monthly_evidence(charges, openings, approvals, 2)
        self.assertEqual(result["monthly_rows"][0]["Occupied days"], 15)
        self.assertEqual(result["monthly_rows"][0]["Provisional charge (KSh; not posted)"], "10000.00")

    def test_blocks_inconsistent_rent_source(self):
        charges, openings, approvals = sources()
        charges["provisional_eligible_tenancies"][0]["provisional_period_rent_ksh"] = 90000
        with self.assertRaisesRegex(ValueError, "materially differ"):
            reconcile_monthly_evidence(charges, openings, approvals, 2)


if __name__ == "__main__":
    unittest.main()
