"""04M source-only charge evidence regression tests."""
import unittest
import pandas as pd
from section04m_charge_evidence_preview import summarize_charge_evidence


class ChargePreviewTests(unittest.TestCase):
    def dataset(self):
        return pd.DataFrame([
            {"Tenancy_ID":"1:old", "Shop #":1,"Tenant Name":"Tenant One",
             "Tenancy_Status":"current","Lease_Date_Parsed":pd.Timestamp("2025-01-01"),
             "End_Actual":pd.NaT,"Rent_Rate":25000,"Expected_Rent":25000,
             "Review_Required":False,"Period_Start":pd.Timestamp("2025-10-01"),"Period_End":pd.Timestamp("2025-10-31")},
            {"Tenancy_ID":"2:vacant","Shop #":2,"Tenant Name":"UNALLOCATED",
             "Tenancy_Status":"vacancy","Lease_Date_Parsed":pd.NaT,
             "End_Actual":pd.NaT,"Rent_Rate":0,"Expected_Rent":0,
             "Review_Required":False,"Period_Start":pd.NaT,"Period_End":pd.Timestamp("2025-10-31")},
            {"Tenancy_ID":"3:future","Shop #":3,"Tenant Name":"Tenant Future",
             "Tenancy_Status":"current","Lease_Date_Parsed":pd.Timestamp("2026-12-01"),
             "End_Actual":pd.NaT,"Rent_Rate":20000,"Expected_Rent":0,
             "Review_Required":False,"Period_Start":pd.Timestamp("2026-12-01"),"Period_End":pd.Timestamp("2025-10-31")}
        ])

    def test_preserves_vacancy_future_and_provisional_status(self):
        before=self.dataset()
        result=summarize_charge_evidence(before,"2025-10-01","2025-10-31")
        self.assertEqual(len(result["provisional_eligible_tenancies"]),1)
        self.assertEqual(result["total_provisional_rent_ksh"],25000)
        self.assertEqual(len(result["nonposting_exceptions"]),1)
        self.assertEqual(result["historical_vacancies_excluded"],1)
        self.assertEqual(result["financial_postings_created"],0)
        self.assertFalse(result["provisional_eligible_tenancies"][0]["posted"])
        self.assertEqual(result["verified_opening_balances"],0)
        pd.testing.assert_frame_equal(before,self.dataset())

    def test_unknown_rate_is_not_treated_as_debt(self):
        x=self.dataset()
        x.loc[0,"Rent_Rate"]=0
        result=summarize_charge_evidence(x,"2025-10-01","2025-10-31")
        self.assertEqual(result["total_provisional_rent_ksh"],0)
        self.assertEqual(len(result["nonposting_exceptions"]),2)

    def test_duplicate_tenancy_blocks(self):
        x=self.dataset()
        x.loc[2,"Tenancy_ID"]="1:old"
        with self.assertRaisesRegex(ValueError,"Duplicate or absent"):
            summarize_charge_evidence(x,"2025-10-01","2025-10-31")

if __name__=="__main__":
    unittest.main()
