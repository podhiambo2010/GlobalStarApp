"""04N Stage 1B opening evidence remains a nonposting identity register."""
import json
import tempfile
import unittest
from pathlib import Path
import pandas as pd

from section04n_opening_evidence import opening_balance_inventory


class OpeningEvidenceTests(unittest.TestCase):
    def source(self):
        return pd.DataFrame([
            {"Tenancy_ID":"1:known","Tenant Name":"Known Tenant","Shop #":1},
            {"Tenancy_ID":"2:other","Tenant Name":"Other Tenant","Shop #":2},
        ])

    def test_existing_evidence_preserves_sign_and_no_postings(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/"opening_balances_v1.json"
            content={"schema":1,"balances":{
                "1:known":{"tenancy_id":"1:known","as_of":"2025-09-21",
                           "amount_cents":-1000000,"evidence":"Prior credit source"},
                "99:old":{"tenancy_id":"99:old","as_of":"2025-09-21",
                          "amount_cents":50000,"evidence":"Archived former tenancy"},
            },"history":[{"action":"opening_recorded"}]}
            p.write_text(json.dumps(content), encoding="utf-8")
            before=p.read_bytes()
            report=opening_balance_inventory(self.source(),p,"2025-09-21")
            self.assertEqual(report["source_records"],2)
            self.assertEqual(report["date_aligned_evidence"],1)
            self.assertEqual(report["tenancy_evidence"][0]["signed_balance_ksh"],-10000)
            self.assertEqual(report["tenancy_evidence"][1]["signed_balance_ksh"],None)
            self.assertEqual(len(report["unmatched_tenancy_identifiers"]),1)
            self.assertEqual(report["financial_postings_created"],0)
            self.assertEqual(before,p.read_bytes())

    def test_missing_file_does_not_imply_zero_opening_balances(self):
        with tempfile.TemporaryDirectory() as directory:
            report=opening_balance_inventory(
                self.source(), Path(directory)/"opening_balances_v1.json", "2025-09-21"
            )
            self.assertFalse(report["source_file_exists"])
            self.assertEqual(report["source_records"],0)
            self.assertEqual(report["verified_ledger_opening_balances"],0)
            self.assertFalse(report["tenancy_evidence"][0]["source_recorded"])

if __name__=="__main__":
    unittest.main()
