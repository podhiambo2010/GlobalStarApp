"""Read-only regression coverage for historical receipt evidence integration."""
import unittest
from copy import deepcopy
import pandas as pd
from section04u_saved_receipt_evidence import integrate_saved_receipts


def evidence():
    monthly = [
        {"Tenancy ID": "unit10", "Rent month": "2025-11-01", "Tenant": "Mowlem",
         "Provisional charge (KSh; not posted)": "25000.00"},
        {"Tenancy ID": "unit13", "Rent month": "2025-11-01", "Tenant": "Mowlem",
         "Provisional charge (KSh; not posted)": "20000.00"}
    ]
    splits = {
        "creditA": {"tenancy_id": "unit10", "original_amount_cents": 3100000,
                    "components": [
                        {"kind": "current_rent", "amount_cents": 2500000,
                         "period_start": "2025-11-01", "period_end": "2025-11-30"},
                        {"kind": "security_deposit", "amount_cents": 600000,
                         "period_start": None, "period_end": None}]},
        "creditB": {"tenancy_id": "unit13", "original_amount_cents": 2000000,
                    "components": [
                        {"kind": "advance_rent", "amount_cents": 2000000,
                         "period_start": "2025-11-01", "period_end": "2025-11-30"}]}
    }
    bank = pd.DataFrame([{"Bank_Row_ID": "creditA", "amount": 31000},
                         {"Bank_Row_ID": "creditB", "amount": 20000}])
    return monthly, splits, bank


class ExistingReceiptTests(unittest.TestCase):
    def test_historical_kcb_day_month_year_dates_are_valid_metadata(self):
        from section04u_saved_receipt_evidence import optional_evidence_date
        from datetime import date
        for raw, expected in [
            ("29.09.2026", date(2026, 9, 29)),
            ("07.11.2026", date(2026, 11, 7)),
            ("23.11.2026", date(2026, 11, 23)),
            ("2026-11-23", date(2026, 11, 23)),
        ]:
            self.assertEqual(optional_evidence_date(raw), (expected, False))
        self.assertEqual(optional_evidence_date("31.02.2026"), (None, True))
        self.assertEqual(optional_evidence_date("nan"), (None, False))

    def test_saved_receipt_ddmmyyyy_date_can_identify_diagnostic_candidate_only(self):
        monthly, splits, bank = evidence()
        splits["saved_prior_export"] = {
            "tenancy_id": "unit10", "original_amount_cents": 2500000,
            "transaction_date": "29.09.2026", "bank_reference": "KCB987",
            "components": [{"kind": "security_deposit", "amount_cents": 2500000}],
        }
        bank = pd.concat([bank, pd.DataFrame([{
            "Bank_Row_ID": "different_bank_row", "amount": 25000,
            "Ref_Clean": "KCB987", "Transaction Date": "2026-09-29",
        }])], ignore_index=True)
        result = integrate_saved_receipts(monthly, splits, bank, None)
        diag = result["absent_source_diagnostics"][0]
        self.assertEqual(diag["Saved bank date"], "2026-09-29")
        self.assertEqual(diag["Possible source rows"], 1)
        self.assertIn("NOT identity verified", diag["Candidate rows"][0]["Diagnostic strength"])
        self.assertEqual(result["matched_split_components"], 3)
        self.assertEqual(result["financial_postings_created"], 0)

    def test_split_categories_not_merged_into_rent_or_posted(self):
        monthly, splits, bank = evidence()
        before_splits = deepcopy(splits)
        result = integrate_saved_receipts(monthly, splits, bank, None)
        self.assertEqual(monthly[0]["Saved split current rent (KSh; unposted)"], "25000.00")
        self.assertEqual(monthly[0]["Saved split advance rent (KSh; held)"], "0.00")
        self.assertEqual(monthly[1]["Saved split advance rent (KSh; held)"], "20000.00")
        self.assertEqual(monthly[0]["Provisional charge (KSh; not posted)"], "25000.00")
        self.assertEqual(splits, before_splits)
        self.assertEqual(result["financial_postings_created"], 0)
        self.assertEqual(result["matched_split_components"], 3)

    def test_saved_receipt_register_preserves_one_row_per_prior_decision(self):
        monthly, splits, bank = evidence()
        untouched = deepcopy(splits)
        result = integrate_saved_receipts(monthly, splits, bank, None)
        rows = result["saved_receipt_register"]
        self.assertEqual(len(rows), 2)
        by_id = {row["Saved bank row ID"]: row for row in rows}
        self.assertEqual(by_id["creditA"]["Original receipt (KSh)"], "31000.00")
        self.assertEqual(by_id["creditA"]["Saved current rent (KSh)"], "25000.00")
        self.assertEqual(by_id["creditA"]["Saved refundable deposit (KSh)"], "6000.00")
        self.assertEqual(by_id["creditA"]["Saved advance rent (KSh)"], "0.00")
        self.assertIn("verified", by_id["creditA"]["Source status"])
        self.assertEqual(splits, untouched)
        self.assertEqual(result["financial_postings_created"], 0)

    def test_candidate_is_displayed_but_not_verified_on_saved_register(self):
        monthly, splits, bank = evidence()
        splits["old_id"] = {
            "tenancy_id": "unit10", "original_amount_cents": 2500000,
            "bank_reference": "SAME",
            "components": [{"kind": "security_deposit", "amount_cents": 2500000}],
        }
        bank = pd.concat([bank, pd.DataFrame([{
            "Bank_Row_ID": "new_id", "amount": 25000,
            "Ref_Clean": "SAME", "Transaction Date": "2026-10-01",
        }])], ignore_index=True)
        result = integrate_saved_receipts(monthly, splits, bank, None)
        old = next(row for row in result["saved_receipt_register"]
                   if row["Saved bank row ID"] == "old_id")
        self.assertEqual(old["Candidate rows"], 1)
        self.assertIn("NOT verified", old["Source status"])
        self.assertEqual(old["Saved refundable deposit (KSh)"], "25000.00")
        self.assertEqual(result["matched_split_components"], 3)
        self.assertEqual(result["financial_postings_created"], 0)

    def test_absent_source_is_not_financially_verified(self):
        monthly, splits, bank = evidence()
        result = integrate_saved_receipts(monthly, splits, bank.iloc[:1], None)
        self.assertEqual(monthly[1]["Saved split advance rent (KSh; held)"], "0.00")
        self.assertTrue(result["receipt_split_exceptions"])
        self.assertEqual(result["matched_split_components"], 2)

    def test_source_amount_conflict_fails_without_overwriting(self):
        monthly, splits, bank = evidence()
        bank.loc[0, "amount"] = 31001
        with self.assertRaisesRegex(ValueError, "conflicts"):
            integrate_saved_receipts(monthly, splits, bank, None)

    def test_saved_split_total_must_match_original(self):
        monthly, splits, bank = evidence()
        splits["creditA"]["components"][1]["amount_cents"] = 700000
        with self.assertRaisesRegex(ValueError, "does not sum"):
            integrate_saved_receipts(monthly, splits, bank, None)

    def test_multimonth_advance_is_held_not_arbitrarily_split(self):
        monthly, splits, bank = evidence()
        splits["creditB"]["components"][0]["period_end"] = "2025-12-31"
        result = integrate_saved_receipts(monthly, splits, bank, None)
        self.assertEqual(monthly[1]["Saved split advance rent (KSh; held)"], "0.00")
        self.assertIn("spans months", result["receipt_split_exceptions"][0]["Reason"])

    def test_future_tenant_security_deposit_is_visible_before_rent_begins(self):
        monthly, splits, bank = evidence()
        splits["arnoda"] = {
            "tenancy_id": "future12",
            "original_amount_cents": 4500000,
            "components": [
                {"kind": "security_deposit", "amount_cents": 3000000,
                 "period_start": None, "period_end": None},
                {"kind": "advance_rent", "amount_cents": 1500000,
                 "period_start": "2026-12-01", "period_end": "2026-12-31"},
            ],
        }
        bank = pd.concat([bank, pd.DataFrame([
            {"Bank_Row_ID": "arnoda", "amount": 45000}
        ])], ignore_index=True)
        result = integrate_saved_receipts(
            monthly, splits, bank, None,
            tenancy_evidence={"future12": {
                "tenant": "Arnoda", "unit": "12", "lease_start": "2026-12-01"
            }},
            as_of="2026-11-30",
        )
        future = result["future_tenancy_evidence"]
        self.assertEqual(len(future), 1)
        self.assertEqual(future[0]["Rent through preview"], "0.00 — lease not begun")
        self.assertEqual(future[0]["Saved deposit (KSh; evidence only)"], "30000.00")
        self.assertEqual(future[0]["Saved advance rent (KSh; held)"], "15000.00")
        self.assertEqual(future[0]["Source-verified components"], 2)
        self.assertEqual(result["financial_postings_created"], 0)

    def test_future_security_deposit_retained_when_bank_row_is_absent(self):
        monthly, splits, bank = evidence()
        splits["arnoda"] = {
            "tenancy_id": "future12",
            "original_amount_cents": 1000000,
            "components": [{"kind": "security_deposit",
                            "amount_cents": 1000000}],
        }
        result = integrate_saved_receipts(
            monthly, splits, bank, None,
            tenancy_evidence={"future12": {"tenant": "Arnoda", "unit": "12",
                                           "lease_start": "2026-12-01"}},
            as_of="2026-11-30",
        )
        future = result["future_tenancy_evidence"][0]
        self.assertEqual(future["Saved deposit (KSh; evidence only)"], "10000.00")
        self.assertEqual(future["Source-verified components"], 0)
        self.assertTrue(any(r.get("Bank row ID") == "arnoda"
                            for r in result["receipt_split_exceptions"]))

    def test_absent_saved_id_has_diagnostic_only_not_identity_approval(self):
        monthly, splits, bank = evidence()
        splits["arnoda_old_id"] = {
            "tenancy_id": "future12", "original_amount_cents": 2500000,
            "transaction_date": "2026-11-20",
            "bank_reference": "FTSAME",
            "components": [{"kind": "security_deposit", "amount_cents": 2500000}],
        }
        bank = pd.concat([bank, pd.DataFrame([{
            "Bank_Row_ID": "other_export_id",
            "Transaction Date": "2026-11-20",
            "Ref_Clean": "FTSAME",
            "Transaction Details": "Bank deposit for future tenancy",
            "amount": 25000,
        }])], ignore_index=True)
        result = integrate_saved_receipts(
            monthly, splits, bank, None,
            tenancy_evidence={"future12": {
                "tenant": "Arnoda", "unit": "12", "lease_start": "2026-12-01"}},
            as_of="2026-11-30",
        )
        diagnostic = result["absent_source_diagnostics"][0]
        self.assertEqual(diagnostic["Possible source rows"], 1)
        self.assertIn("NOT VERIFIED", diagnostic["Status"])
        self.assertEqual(result["matched_split_components"], 3)
        self.assertEqual(result["future_tenancy_evidence"][0]["Source-verified components"], 0)
        self.assertEqual(result["financial_postings_created"], 0)

    def test_invalid_optional_date_is_held_without_blocking_preview(self):
        monthly, splits, bank = evidence()
        original = deepcopy(splits)
        splits["creditA"]["components"][0]["period_start"] = "bad historic date"
        original = deepcopy(splits)
        result = integrate_saved_receipts(monthly, splits, bank, None)
        self.assertEqual(monthly[0]["Saved split current rent (KSh; unposted)"], "0.00")
        self.assertTrue(any("Invalid saved period date" in row["Reason"]
                            for row in result["receipt_split_exceptions"]))
        self.assertEqual(splits, original)
        self.assertEqual(result["financial_postings_created"], 0)

    def test_invalid_candidate_date_is_not_a_source_identity_match(self):
        monthly, splits, bank = evidence()
        splits["historical_id"] = {
            "tenancy_id": "unit10", "original_amount_cents": 2500000,
            "transaction_date": "2025-11-01", "bank_reference": "SAME",
            "components": [{"kind": "security_deposit", "amount_cents": 2500000}],
        }
        bank = pd.concat([bank, pd.DataFrame([{
            "Bank_Row_ID": "different_id", "amount": 25000,
            "Ref_Clean": "SAME", "Transaction Date": "invalid",
        }])], ignore_index=True)
        result = integrate_saved_receipts(monthly, splits, bank, None)
        self.assertEqual(result["absent_source_diagnostics"][0]["Possible source rows"], 0)
        self.assertEqual(result["financial_postings_created"], 0)

    def test_missing_saved_date_uses_reference_amount_as_diagnostic_only(self):
        monthly, splits, bank = evidence()
        splits["prior_export"] = {
            "tenancy_id": "unit10", "original_amount_cents": 2500000,
            "transaction_date": "nan", "bank_reference": "FT26311VG8BC",
            "components": [{"kind": "security_deposit",
                            "amount_cents": 2500000}],
        }
        bank = pd.concat([bank, pd.DataFrame([{
            "Bank_Row_ID": "other_export",
            "amount": 25000,
            "Ref_Clean": "FT26311VG8BC",
            "Transaction Date": "2026-10-01",
            "Transaction Details": "Historical bank receipt",
        }])], ignore_index=True)
        result = integrate_saved_receipts(monthly, splits, bank, None)
        diag = result["absent_source_diagnostics"][0]
        self.assertEqual(diag["Possible source rows"], 1)
        self.assertEqual(diag["Saved bank date"], "Not recorded")
        self.assertIn("date unverified", diag["Candidate rows"][0]["Diagnostic strength"])
        self.assertFalse(next(x for x in result["receipt_component_status"]
                              if x["Bank row ID"] == "prior_export")["Bank source matched"])
        self.assertEqual(result["matched_split_components"], 3)
        self.assertEqual(result["financial_postings_created"], 0)

    def test_same_ref_wrong_amount_is_not_a_diagnostic_candidate(self):
        monthly, splits, bank = evidence()
        splits["prior_export"] = {
            "tenancy_id": "unit10", "original_amount_cents": 2500000,
            "bank_reference": "REPEATED",
            "components": [{"kind": "security_deposit",
                            "amount_cents": 2500000}],
        }
        bank = pd.concat([bank, pd.DataFrame([{
            "Bank_Row_ID": "other_export", "amount": 30000,
            "Ref_Clean": "REPEATED", "Transaction Date": "2026-10-01",
        }])], ignore_index=True)
        result = integrate_saved_receipts(monthly, splits, bank, None)
        self.assertEqual(result["absent_source_diagnostics"][0]["Possible source rows"], 0)
        self.assertEqual(result["financial_postings_created"], 0)

    def test_missing_saved_bank_identity_without_metadata_is_not_guessed(self):
        monthly, splits, bank = evidence()
        splits["old_id"] = {
            "tenancy_id": "unit10", "original_amount_cents": 2500000,
            "components": [{"kind": "security_deposit", "amount_cents": 2500000}],
        }
        result = integrate_saved_receipts(monthly, splits, bank, None)
        self.assertEqual(result["absent_source_diagnostics"][0]["Possible source rows"], 0)
        self.assertEqual(result["financial_postings_created"], 0)

    def test_mowlem_unit_deposits_remain_separate_from_receipt_splits(self):
        monthly, splits, bank = evidence()
        deposits = {"records": {
            "10": {"unit": 10, "expected": 75000.0, "owner_reported_paid": 75000,
                   "status": "Owner-confirmed paid; bank evidence pending", "evidence": "Owner note"},
            "13": {"unit": 13, "expected": 60000.0, "owner_reported_paid": 0,
                   "status": "Owner-confirmed unpaid", "evidence": "Owner note"}},
                    "history": []}
        result = integrate_saved_receipts(monthly, splits, bank, deposits)
        self.assertEqual(len(result["owner_deposit_evidence"]), 2)
        self.assertEqual(monthly[0]["Saved split current rent (KSh; unposted)"], "25000.00")
        self.assertEqual(result["financial_postings_created"], 0)


if __name__ == "__main__":
    unittest.main()
