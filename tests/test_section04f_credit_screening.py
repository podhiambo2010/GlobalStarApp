"""Section 04F tests: evidence-only credit screening, no financial posting."""
import unittest
import pandas as pd

from bank_review_v1 import bank_row_ids
from section04e_bank_recognition import recognize_prior_evidence
from section04f_credit_screening import screen_unreviewed_credits, screen_groups


def example_bank():
    return pd.DataFrame({
        "Transaction Date": ["10.11.2025", "10.11.2025", "11.11.2025", "13.11.2025", "14.11.2025"],
        "Value Date": ["10.11.2025", "10.11.2025", "11.11.2025", "13.11.2025", "14.11.2025"],
        "Ref_Clean": ["CHK", "CHK", "CLEARED", "TRANSFER", "TRANSFER"],
        "Transaction Details": ["Original cheque credit", "Returned cheque", "Cleared cheque", "Transfer fee reversal", "Transfer fee"],
        "Money In Num": [30000, 0, 30000, 62.75, 0],
        "Money Out Num": [0, -30000, 0, 0, -62.75],
    })


def cheque_events(bank):
    ids = bank_row_ids(bank)
    payload = {
        "original_credit_row_id": ids[0],
        "returned_debit_row_id": ids[1],
        "successful_credit_row_id": ids[2],
        "cheque_number": "4680",
        "amount_ksh": "30000.00",
        "rent_posted": False,
    }
    return [{
        "source_kind": "cheque_allocation", "posting_state": "approved_ledger_pending",
        "decision_payload": payload,
    }]


class ScreeningTests(unittest.TestCase):
    def test_cheque_and_reversal_are_not_new_rental_reviews(self):
        bank = example_bank()
        recognized = recognize_prior_evidence(bank, [])
        screened = screen_unreviewed_credits(bank, recognized, cheque_events(bank))
        actual = dict(zip(screened["Bank_Row_ID"], screened["Screening category"]))
        ids = bank_row_ids(bank)
        self.assertEqual(actual[ids[0]], "Returned cheque — original credit (historical)")
        self.assertEqual(actual[ids[2]], "Approved cheque — posting pending")
        self.assertEqual(actual[ids[3]], "Possible reversal — verify pair")
        self.assertNotIn(ids[1], actual)
        self.assertNotIn(ids[4], actual)

    def test_unreviewed_rent_remains_unclassified(self):
        bank = example_bank().iloc[:1].copy()
        bank.loc[0, "Ref_Clean"] = "OTHER"
        recognized = recognize_prior_evidence(bank, [])
        screened = screen_unreviewed_credits(bank, recognized, [])
        self.assertEqual(screened.iloc[0]["Screening category"], "Unclassified incoming credit")

    def test_amount_mismatch_never_approves_cheque(self):
        bank = example_bank()
        events = cheque_events(bank)
        events[0]["decision_payload"]["amount_ksh"] = "29000.00"
        recognized = recognize_prior_evidence(bank, [])
        screened = screen_unreviewed_credits(bank, recognized, events)
        cleared_id = bank_row_ids(bank)[2]
        matching = screened.loc[screened["Bank_Row_ID"] == cleared_id, "Screening category"]
        self.assertEqual(matching.tolist(), ["Cheque identity discrepancy"])

    def test_previously_resolved_receipt_not_rescreened(self):
        bank = example_bank()
        rid = bank_row_ids(bank)[2]
        recognized = recognize_prior_evidence(bank, [{
            "source_kind": "current_individual_review",
            "historical_bank_row_id": rid, "decision_class": "assign",
        }])
        screened = screen_unreviewed_credits(bank, recognized, cheque_events(bank))
        self.assertNotIn(rid, screened["Bank_Row_ID"].tolist())

    def test_statement_mutation_blocks(self):
        bank = example_bank()
        recognized = recognize_prior_evidence(bank, [])
        bank.loc[0, "Money In Num"] = 29000
        with self.assertRaises(ValueError):
            screen_unreviewed_credits(bank, recognized, [])

    def test_financial_data_unchanged(self):
        bank = example_bank()
        original = bank.copy(deep=True)
        recognized = recognize_prior_evidence(bank, [])
        screen_unreviewed_credits(bank, recognized, cheque_events(bank))
        pd.testing.assert_frame_equal(bank, original)

    def test_no_new_bank_reference_autoclassified(self):
        bank = example_bank().iloc[[3, 4]].copy()
        recognized = recognize_prior_evidence(bank, [])
        screened = screen_unreviewed_credits(bank, recognized, [])
        self.assertEqual(len(screen_groups(screened)["Possible reversal — verify pair"]), 1)


if __name__ == "__main__":
    unittest.main()
