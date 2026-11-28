"""04E bank recognition: test exact identity and reference-only precautions."""
import unittest
import pandas as pd

from bank_review_v1 import bank_row_ids
from section04e_bank_recognition import recognize_prior_evidence, recognition_groups


def frame(details=("Rent client A", "Bank refund"), refs=("SHARED", "SHARED"), values=(30000, 30000)):
    return pd.DataFrame({
        "Transaction Date": ["20.11.2026", "21.11.2026"],
        "Value Date": ["20.11.2026", "21.11.2026"],
        "Ref_Clean": list(refs),
        "Transaction Details": list(details),
        "Money In Num": list(values),
        "Money Out Num": [0, 0],
    })


class RecognitionTests(unittest.TestCase):
    def test_exact_review_and_same_reference_other_row(self):
        bank = frame()
        rid = bank_row_ids(bank)[0]
        evidence = [
            {"source_kind": "current_individual_review",
             "historical_bank_row_id": rid,
             "decision_class": "assign",
             "tenancy_id_as_reviewed": "tenancy123",
             "reason": "reviewed"},
            {"source_kind": "individual_review_audit", "historical_bank_row_id": rid,
             "bank_reference": "SHARED", "decision_class": "assign"},
        ]
        result = recognize_prior_evidence(bank, evidence)
        self.assertTrue(result.iloc[0]["Recognition"].startswith("Resolved / History"))
        self.assertEqual(result.iloc[0]["Previously reviewed tenancy"], "tenancy123")
        self.assertTrue(result.iloc[1]["Recognition"].startswith("Reference candidate"))
        self.assertEqual(len(recognition_groups(result)["Resolved / History"]), 1)

    def test_split_supersedes_pending_review_without_posting(self):
        bank = frame()
        rid = bank_row_ids(bank)[0]
        evidence = [
            {"source_kind": "current_individual_review",
             "historical_bank_row_id": rid, "decision_class": "pending"},
            {"source_kind": "current_receipt_split",
             "historical_bank_row_id": rid, "decision_class": "split_receipt",
             "tenancy_id_as_reviewed": "specific-tenancy"},
        ]
        result = recognize_prior_evidence(bank, evidence)
        self.assertIn("Resolved / History", result.iloc[0]["Recognition"])
        self.assertIn("split", result.iloc[0]["Prior decision"].lower())

    def test_conflicting_saved_split_and_assignment_requires_review(self):
        bank = frame()
        rid = bank_row_ids(bank)[0]
        evidence = [
            {"source_kind": "current_individual_review",
             "historical_bank_row_id": rid, "decision_class": "assign"},
            {"source_kind": "current_receipt_split",
             "historical_bank_row_id": rid, "decision_class": "split_receipt"},
        ]
        result = recognize_prior_evidence(bank, evidence)
        self.assertIn("conflicting", result.iloc[0]["Recognition"])

    def test_identical_rows_not_automatically_resolved(self):
        bank = frame(details=("Same", "Same"), refs=("REPEAT", "REPEAT"), values=(250, 250))
        bank["Transaction Date"] = "22.11.2026"
        bank["Value Date"] = "22.11.2026"
        rid = bank_row_ids(bank)[0]
        result = recognize_prior_evidence(bank, [{
            "source_kind": "current_individual_review",
            "historical_bank_row_id": rid, "decision_class": "exclude",
        }])
        self.assertTrue(result.iloc[0]["Recognition"].startswith("Identity verification"))
        self.assertFalse(result["Recognition"].str.startswith("Resolved / History").any())

    def test_reference_only_legacy_hint_does_not_resolve(self):
        bank = frame(refs=("LEGACY", "LEGACY"))
        result = recognize_prior_evidence(bank, [{
            "source_kind": "legacy_reference_ignored",
            "historical_bank_row_id": None,
            "bank_reference": "LEGACY",
            "decision_class": "legacy_hint",
        }])
        self.assertFalse(result["Recognition"].str.startswith("Resolved / History").any())

    def test_forged_bank_row_id_blocks(self):
        bank = frame()
        bank["Bank_Row_ID"] = ["faked", "faked2"]
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            recognize_prior_evidence(bank, [])

    def test_debits_and_opening_balance_not_rental_action(self):
        bank = pd.DataFrame({
            "Transaction Date": ["21.09.2025", "22.09.2025", "23.09.2025"],
            "Value Date": ["21.09.2025", "22.09.2025", "23.09.2025"],
            "Ref_Clean": ["", "BANKFEE", "RENTREF"],
            "Transaction Details": ["BALANCE B/FWD", "Bank to mobile charge", "Tenant rent"],
            "Money In Num": [0, 0, 20000],
            "Money Out Num": [0, -76.25, 0],
        })
        result = recognize_prior_evidence(bank, [])
        groups = recognition_groups(result)
        self.assertEqual(len(groups["Bank information"]), 2)
        self.assertEqual(len(groups["Action required"]), 1)
        self.assertEqual(result.iloc[2]["Recognition"], "Action required — incoming credit without saved decision")

    def test_shared_reference_on_outflow_not_candidate(self):
        bank = pd.DataFrame({
            "Transaction Date": ["20.11.2026", "21.11.2026"],
            "Value Date": ["20.11.2026", "21.11.2026"],
            "Ref_Clean": ["SHARED", "SHARED"],
            "Transaction Details": ["Bank transfer fee", "Incoming transfer"],
            "Money In Num": [0, 5000],
            "Money Out Num": [-60, 0],
        })
        evidence = [{"source_kind": "individual_review_audit",
                     "bank_reference": "SHARED", "decision_class": "exclude",
                     "historical_bank_row_id": "older-row"}]
        result = recognize_prior_evidence(bank, evidence)
        self.assertIn("Bank information", result.iloc[0]["Recognition"])
        self.assertIn("Reference candidate", result.iloc[1]["Recognition"])

    def test_no_local_source_changes(self):
        bank = frame()
        before = bank.copy(deep=True)
        recognize_prior_evidence(bank, [])
        pd.testing.assert_frame_equal(bank, before)


if __name__ == "__main__":
    unittest.main()
