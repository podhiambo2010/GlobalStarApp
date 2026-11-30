"""04R source-only classification regressions."""
import unittest
import pandas as pd
from section04r_consolidated_register import consolidate_register


class RegisterTests(unittest.TestCase):
    def setUp(self):
        self.bank = pd.DataFrame([
            {"Bank_Row_ID":"a","Transaction Date":"2025-09-22","Transaction Details":"Rent A","Ref_Clean":"SHARED","amount":"25000.00"},
            {"Bank_Row_ID":"b","Transaction Date":"2025-09-22","Transaction Details":"Bank charge","Ref_Clean":"SHARED","amount":"-75.00"},
            {"Bank_Row_ID":"c","Transaction Date":"2025-10-01","Transaction Details":"Rent C","Ref_Clean":"C","amount":"10000.00"},
            {"Bank_Row_ID":"d","Transaction Date":"2025-10-01","Transaction Details":"Cheque clearing","Ref_Clean":"D","amount":"30000.00"},
        ])
        self.events=[
            {"source_kind":"current_individual_review","historical_bank_row_id":"a","decision_class":"assign"},
            {"source_kind":"individual_review_audit","historical_bank_row_id":"a","decision_class":"assign"},
            {"source_kind":"cheque_allocation","historical_bank_row_id":"d","decision_class":"cheque_rent_allocation"},
        ]

    def test_exact_row_only_and_no_posting(self):
        result=consolidate_register(self.bank,self.events,3)
        by_id=result["rows"].set_index("Bank_Row_ID")["Register category"].to_dict()
        self.assertEqual(by_id["a"],"Reviewed / History")
        self.assertEqual(by_id["b"],"Bank debit — information")
        self.assertEqual(by_id["c"],"No saved review")
        self.assertEqual(by_id["d"],"Historical evidence — inspect")
        self.assertEqual(result["financial_postings_created"],0)
        self.assertEqual(result["incoming_ksh"],65000)
        self.assertEqual(result["outgoing_ksh"],-75)
        self.assertEqual(result["historical_events"],3)

    def test_identity_collision_fails(self):
        with self.assertRaisesRegex(ValueError,"Duplicate permanent"):
            consolidate_register(pd.concat([self.bank,self.bank.iloc[[0]]]),self.events,3)

    def test_decision_history_count_fails(self):
        with self.assertRaisesRegex(ValueError,"decision event count"):
            consolidate_register(self.bank,self.events,131)

    def test_individual_review_and_receipt_split_same_row_are_preserved(self):
        events = self.events + [
            {"source_kind": "current_receipt_split",
             "historical_bank_row_id": "a", "decision_class": "split_receipt"},
        ]
        result = consolidate_register(self.bank, events, 4)
        self.assertEqual(result["reviewed_rows"], 1)
        self.assertEqual(result["multi_layer_review_rows"], 1)
        row = result["rows"].set_index("Bank_Row_ID").loc["a"]
        self.assertIn("current_individual_review: assign", row["Saved decision"])
        self.assertIn("current_receipt_split: split_receipt", row["Saved decision"])
        self.assertEqual(result["financial_postings_created"], 0)

    def test_conflicting_same_layer_still_blocks(self):
        events = self.events + [
            {"source_kind": "current_individual_review",
             "historical_bank_row_id": "a", "decision_class": "exclude"},
        ]
        with self.assertRaisesRegex(ValueError, "Conflicting records within"):
            consolidate_register(self.bank, events, 4)

    def test_same_bank_reference_never_duplicates_decision(self):
        report=consolidate_register(self.bank,self.events,3)
        self.assertEqual(report["reviewed_rows"],1)
        self.assertEqual(report["unreviewed_credit_rows"],1)


if __name__=="__main__":
    unittest.main()
