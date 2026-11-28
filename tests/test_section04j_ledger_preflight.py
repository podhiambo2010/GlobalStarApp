import unittest
import pandas as pd
from section04j_ledger_preflight import ledger_preflight

def approval_rows():
    return pd.DataFrame([
        {"Tenant":"Dreamline", "Cheque":"4680","Successful bank row ID":"dream:1",
         "Tenancy ID":"5:dream","Rent month":"2025-11-01","Approved rent (KSh)":"30000.00",
         "Approval status":"APPROVED — NOT POSTED"},
        *[{"Tenant":"Mash", "Cheque":"4525","Successful bank row ID":"mash:1",
            "Tenancy ID":"3:mash","Rent month":month,"Approved rent (KSh)":"20000.00",
            "Approval status":"APPROVED — NOT POSTED"}
          for month in ("2025-11-01","2025-12-01","2026-01-01")],
    ])

def counts():
    return {"tenancies":0,"bank_movements":0,"allocation_reviews":0,
            "reconciliation_movement_links":0,
            "reconciliation_decision_events":131,"reconciliation_evidence_sources":6}

class PreflightTests(unittest.TestCase):
    def test_actual_empty_destinations_block_posting(self):
        report = ledger_preflight(approval_rows(), counts())
        self.assertFalse(report["posting_enabled"])
        self.assertFalse(report["balance_impact_verified"])
        self.assertEqual(report["approved_receipts"],2)
        self.assertEqual(report["approved_components"],4)
        self.assertEqual(report["approved_amount_ksh"],"90000.00")
        self.assertEqual(len(report["preview"]),4)

    def test_even_populated_tables_do_not_authorize_posting(self):
        n=counts()
        n.update(tenancies=31,bank_movements=456,allocation_reviews=120)
        report=ledger_preflight(approval_rows(),n)
        self.assertFalse(report["posting_enabled"])

    def test_duplicate_component_blocks(self):
        rows=approval_rows()
        rows.loc[2,"Rent month"]="2025-11-01"
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            ledger_preflight(rows,counts())

    def test_incorrect_amount_blocks(self):
        rows=approval_rows()
        rows.loc[0,"Approved rent (KSh)"]="31000.00"
        with self.assertRaisesRegex(ValueError,"KSh 90,000"):
            ledger_preflight(rows,counts())

    def test_read_only_inputs(self):
        rows=approval_rows()
        original=rows.copy(deep=True)
        n=counts()
        before=dict(n)
        ledger_preflight(rows,n)
        pd.testing.assert_frame_equal(rows,original)
        self.assertEqual(n,before)

if __name__=="__main__":
    unittest.main()
