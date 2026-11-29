"""Read-only Section 04L regression tests."""
import unittest
from section04l_permanent_ledger_reconciliation import summarize_linkage


def data():
    groups = [
        {"source_kind": "current_individual_review",
         "historical_events": 53, "exact_row_events": 37, "unmatched_events":16},
        {"source_kind":"individual_review_audit",
         "historical_events":65, "exact_row_events":46,"unmatched_events":19},
        {"source_kind":"current_receipt_split",
         "historical_events":6, "exact_row_events":3,"unmatched_events":3},
        {"source_kind":"cheque_clearance",
         "historical_events":4, "exact_row_events":4,"unmatched_events":0},
        {"source_kind":"cheque_allocation",
         "historical_events":2, "exact_row_events":2,"unmatched_events":0},
        {"source_kind":"legacy_reference_ignored",
         "historical_events":1, "exact_row_events":0,"unmatched_events":1},
    ]
    # 38 events refer to 19 absent bank rows; one legacy event is reference-only.
    missing = [
        {"event_id": i, "historical_bank_row_id":
         f"original-row-{i % 19}" if i < 38 else None}
        for i in range(39)
    ]
    cheques = [
        {"cheque":"4680", "successful_amount":"30000.00",
         "bank_amount":"30000.00","posting_state":"approved_ledger_pending",
         "cleared_movement_id":30,"cleared_reference":"FT25315DRWFX","cleared_date":"2025-11-11"},
        {"cheque":"4525", "successful_amount":"60000.00",
         "bank_amount":"60000.00","posting_state":"approved_ledger_pending",
         "cleared_movement_id":60,"cleared_reference":"FT25315X5FFZ","cleared_date":"2025-11-11"},
    ]
    counts = {"tenant_accounts":27,"bank_movements":455,
              "allocation_reviews":0,"movement_links":0}
    return groups,missing,cheques,counts


class LedgerReconciliationTests(unittest.TestCase):
    def test_exact_evidence_counts_and_no_posting(self):
        r=summarize_linkage(*data())
        self.assertEqual(r["historical_events"],131)
        self.assertEqual(r["exact_source_row_events"],92)
        self.assertEqual(r["unmatched_historical_events"],39)
        self.assertEqual(r["financial_ledger_status"],"NOT ESTABLISHED — NO RENT POSTED")
        self.assertFalse(r["identity_matches_are_postings"])

    def test_39_audit_events_consolidate_into_19_source_rows(self):
        args=data()
        # 38 historical bank-row audit events, 1 reference-only hint.
        for i, row in enumerate(args[1]):
            row["historical_bank_row_id"] = f"original-row-{i % 19}" if i < 38 else None
        groups=[]
        for i in range(19):
            groups.append({"historical_bank_row_id":f"original-row-{i}",
                           "event_count":2})
        output=summarize_linkage(*args, historical_groups=groups)
        self.assertEqual(output["distinct_absent_bank_rows"],19)
        self.assertEqual(output["reference_only_history_events"],1)
        self.assertEqual(output["unmatched_historical_events"],39)
        self.assertFalse(output["identity_matches_are_postings"])

    def test_missing_historical_case_blocks(self):
        args=data()
        for i, row in enumerate(args[1]):
            row["historical_bank_row_id"] = f"original-row-{i % 19}" if i < 38 else None
        groups=[{"historical_bank_row_id":f"original-row-{i}","event_count":2}
                for i in range(18)]
        with self.assertRaisesRegex(ValueError,"Consolidated historical rows"):
            summarize_linkage(*args,historical_groups=groups)

    def test_cheque_status_change_blocks(self):
        args=data()
        args[2][0]["posting_state"]="posted"
        with self.assertRaisesRegex(ValueError,"posting state changed"):
            summarize_linkage(*args)

    def test_missing_bank_cheque_link_blocks(self):
        args=data()
        args[2][0]["cleared_movement_id"]=None
        with self.assertRaisesRegex(ValueError,"Missing or duplicate"):
            summarize_linkage(*args)

    def test_event_count_inconsistency_blocks(self):
        args=data()
        args[1].pop()
        with self.assertRaisesRegex(ValueError,"event counts changed"):
            summarize_linkage(*args)

    def test_wrong_ledger_count_blocks(self):
        args=data()
        args[3]["bank_movements"]=454
        with self.assertRaisesRegex(ValueError,"Source ledger counts differ"):
            summarize_linkage(*args)


if __name__ == "__main__":
    unittest.main()
