"""04S regression tests: evidence is reconciled without rental posting."""
import unittest
import pandas as pd

from section04s_ledger_foundation import ledger_foundation_review


def evidence():
    charges = {
        "provisional_eligible_tenancies": [
            {"tenancy_id":"mash","tenant":"Mash","unit":"3","source_status":"current",
             "monthly_rate_ksh":20000,"provisional_period_rent_ksh":240000},
            {"tenancy_id":"dream","tenant":"Dreamline","unit":"5","source_status":"current",
             "monthly_rate_ksh":30000,"provisional_period_rent_ksh":360000}
        ],
        "nonposting_exceptions": [],
        "total_provisional_rent_ksh": 600000
    }
    openings = {
        "source_records":2,
        "unmatched_tenancy_identifiers":[],
        "tenancy_evidence":[
            {"tenancy_id":"mash","source_recorded":True,"signed_balance_ksh":0,
             "as_of":"2025-09-01"},
            {"tenancy_id":"dream","source_recorded":True,"signed_balance_ksh":0,
             "as_of":"2025-09-01"}
        ]
    }
    months = pd.DataFrame([
        {"Tenancy ID":"mash","Successful bank row ID":"c1",
         "Rent month":"2025-11-01","Approved rent (KSh)":"20000",
         "Approval status":"APPROVED — NOT POSTED"},
        {"Tenancy ID":"mash","Successful bank row ID":"c1",
         "Rent month":"2025-12-01","Approved rent (KSh)":"20000",
         "Approval status":"APPROVED — NOT POSTED"},
        {"Tenancy ID":"mash","Successful bank row ID":"c1",
         "Rent month":"2026-01-01","Approved rent (KSh)":"20000",
         "Approval status":"APPROVED — NOT POSTED"},
        {"Tenancy ID":"dream","Successful bank row ID":"c2",
         "Rent month":"2025-11-01","Approved rent (KSh)":"30000",
         "Approval status":"APPROVED — NOT POSTED"}
    ])
    return charges, openings, months


class LedgerFoundationTests(unittest.TestCase):
    def test_preserve_approved_cheques_without_posting(self):
        r = ledger_foundation_review(*evidence(), 2)
        self.assertEqual(r["tenant_accounts"], 2)
        self.assertEqual(r["approved_cheque_components"], 4)
        self.assertEqual(r["approved_cheque_total_ksh"], "90000.00")
        self.assertEqual(r["financial_postings_created"], 0)
        self.assertFalse(r["posting_enabled"])
        self.assertEqual({x["Tenant"]:x["Previously approved cheque rent (KSh; unposted)"]
                          for x in r["rows"]},{"Mash":"60000.00","Dreamline":"30000.00"})
        self.assertTrue(all("not independently reconciled" in x["Outstanding evidence"]
                            for x in r["rows"]))

    def test_reject_duplicate_approved_period(self):
        c,o,m=evidence()
        m.iloc[1,m.columns.get_loc("Rent month")]="2025-11-01"
        with self.assertRaisesRegex(ValueError,"Duplicate original approved"):
            ledger_foundation_review(c,o,m,2)

    def test_reject_missing_ledger_tenancy(self):
        with self.assertRaisesRegex(ValueError,"Stored tenant accounts"):
            ledger_foundation_review(*evidence(),1)

    def test_reject_wrong_cheque_tenancy(self):
        c,o,m=evidence()
        m.loc[0,"Tenancy ID"]="unknown"
        with self.assertRaisesRegex(ValueError,"does not exist"):
            ledger_foundation_review(c,o,m,2)

    def test_bank_posted_status_not_assumed(self):
        c,o,m=evidence()
        m.loc[0,"Approval status"]="POSTED"
        with self.assertRaisesRegex(ValueError,"posting state"):
            ledger_foundation_review(c,o,m,2)


if __name__ == "__main__":
    unittest.main()
