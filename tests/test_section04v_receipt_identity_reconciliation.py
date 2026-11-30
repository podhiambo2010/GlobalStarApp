"""Safety tests for 04V's non-posting cross-export identity comparison."""
import unittest
from copy import deepcopy
from section04v_receipt_identity_reconciliation import assess_receipt_identities

def saved():
    return [{"Saved bank row ID": "historic-one", "Tenant": "Arnoda", "Unit": "12",
             "Original receipt (KSh)": "25000.00"}]

def diag():
    return [{"Saved bank row ID": "historic-one", "Saved bank date": "2026-11-07",
             "Saved bank reference": "FT26311VG8BC", "Saved receipt (KSh)": "25000.00",
             "Candidate rows": [{"Bank row ID": "permanent-one",
                                 "Bank date": "2026-11-07",
                                 "Bank reference": "FT26311VG8BC",
                                 "Bank amount (KSh)": "25000.00",
                                 "Bank particulars": "KCB incoming transfer"}]}]

class CrossExportIdentityTests(unittest.TestCase):
    def test_unique_metadata_match_requires_source_verification_not_link(self):
        d, s = diag(), saved()
        d0, s0 = deepcopy(d), deepcopy(s)
        r = assess_receipt_identities(d, s)
        self.assertEqual(r["unique_metadata_candidates"], 1)
        self.assertEqual(r["durable_links_created"], 0)
        self.assertEqual(r["financial_postings_created"], 0)
        self.assertFalse(r["rows"][0]["Permanent identity link created"])
        self.assertIn("SOURCE DOCUMENT", r["rows"][0]["Status"])
        self.assertEqual(d, d0)
        self.assertEqual(s, s0)

    def test_duplicate_candidate_is_not_unique(self):
        d = diag()
        second = deepcopy(d[0])
        second["Saved bank row ID"] = "historic-two"
        d.append(second)
        s = saved() + [{"Saved bank row ID": "historic-two", "Tenant": "Other",
                        "Unit": "20", "Original receipt (KSh)": "25000.00"}]
        r = assess_receipt_identities(d, s)
        self.assertEqual(r["unique_metadata_candidates"], 0)
        self.assertEqual(r["held_cases"], 2)

    def test_missing_date_remains_held(self):
        d = diag()
        d[0]["Saved bank date"] = "Not recorded"
        r = assess_receipt_identities(d, saved())
        self.assertEqual(r["held_cases"], 1)

    def test_no_candidate_remains_visible(self):
        d = diag()
        d[0]["Candidate rows"] = []
        r = assess_receipt_identities(d, saved())
        self.assertEqual(len(r["rows"]), 1)
        self.assertIsNone(r["rows"][0]["Stored source row ID"])

    def test_conflicting_saved_amount_blocks(self):
        d = diag()
        d[0]["Saved receipt (KSh)"] = "30000.00"
        with self.assertRaisesRegex(ValueError, "amount changed"):
            assess_receipt_identities(d, saved())

if __name__ == "__main__":
    unittest.main()
