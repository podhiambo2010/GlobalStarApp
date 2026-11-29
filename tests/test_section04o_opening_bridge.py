"""04O opening date bridge regression tests; no financial writes."""
import json
import tempfile
import unittest
from pathlib import Path
import pandas as pd
from section04o_opening_bridge import preview_opening_bridge


def source():
    return pd.DataFrame([
        {"Tenancy_ID":"1:one", "Tenant Name":"One", "Shop #":1,
         "Tenancy_Status":"current", "Lease_Date_Parsed":pd.Timestamp("2025-01-01"),
         "End_Actual":pd.NaT, "Rent_Rate":30000, "Review_Required":False},
        {"Tenancy_ID":"2:two", "Tenant Name":"Two", "Shop #":2,
         "Tenancy_Status":"former", "Lease_Date_Parsed":pd.Timestamp("2025-01-01"),
         "End_Actual":pd.Timestamp("2025-09-10"), "Rent_Rate":30000,
         "Review_Required":False},
        {"Tenancy_ID":"3:three", "Tenant Name":"Three", "Shop #":3,
         "Tenancy_Status":"current", "Lease_Date_Parsed":pd.Timestamp("2025-09-01"),
         "End_Actual":pd.NaT, "Rent_Rate":20000, "Review_Required":False},
        {"Tenancy_ID":"100:empty", "Tenant Name":"UNALLOCATED", "Shop #":100,
         "Tenancy_Status":"vacancy", "Lease_Date_Parsed":pd.NaT,
         "End_Actual":pd.NaT, "Rent_Rate":0, "Review_Required":False},
    ])


class OpeningBridgeTests(unittest.TestCase):
    def test_bridge_preserves_stage1b_and_prorates_until_day_before_report(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"opening_balances_v1.json"
            p.write_text(json.dumps({"schema":1,"balances":{
                "1:one":{"as_of":"2025-09-01","amount_cents":0,"evidence":"Owner assumed zero"},
                "2:two":{"as_of":"2025-09-01","amount_cents":-500000,"evidence":"Prior tenant credit"},
                "3:three":{"as_of":"2025-09-01","amount_cents":0,"evidence":"Owner assumed zero"},
            },"history":[]}),encoding="utf-8")
            unchanged=p.read_bytes()
            result=preview_opening_bridge(source(),p,"2025-09-21","2026-09-21")
            self.assertEqual(result["opening_source_count"],3)
            self.assertEqual(result["bridge_calculable_rows"],3)
            self.assertEqual(result["provisional_bridge_rent_ksh"], 20000+10000+round(20000*20/30,2))
            self.assertEqual(result["rows"][0]["bridge_period_end"],"2025-09-20")
            self.assertEqual(result["rows"][1]["bridge_period_end"],"2025-09-10")
            self.assertEqual(result["rows"][1]["signed_stage1b_opening_ksh"],-5000)
            self.assertIsNone(result["rows"][0]["closing_opening_balance_at_report_start_ksh"])
            self.assertEqual(result["financial_postings_created"],0)
            self.assertEqual(p.read_bytes(),unchanged)

    def test_missing_source_does_not_assume_zero(self):
        with tempfile.TemporaryDirectory() as d:
            result=preview_opening_bridge(source(),Path(d)/"none.json",
                                          "2025-09-21","2026-09-21")
            self.assertEqual(result["bridge_calculable_rows"],0)
            self.assertIsNone(result["rows"][0]["signed_stage1b_opening_ksh"])
            self.assertIsNone(result["rows"][0]["provisional_unposted_bridge_rent_ksh"])

    def test_duplicate_tenancy_identity_blocks(self):
        duplicated=pd.concat([source(),source().iloc[[0]]],ignore_index=True)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,"Duplicate"):
                preview_opening_bridge(duplicated,Path(d)/"none.json",
                                       "2025-09-21","2026-09-21")


if __name__=="__main__":
    unittest.main()
