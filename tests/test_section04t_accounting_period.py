"""04T accounting period stays independent of KCB workbook coverage."""
import unittest
from datetime import date, datetime
from section04t_accounting_period import STAGE1B_START, accounting_window


class IndependentLedgerWindowTests(unittest.TestCase):
    def test_original_stage1b_anchor_and_inclusive_end(self):
        self.assertEqual(accounting_window(date(2026, 11, 30)),
                         (date(2025, 9, 1), date(2026, 11, 30)))
        self.assertEqual(accounting_window(date(2025, 9, 1)),
                         (STAGE1B_START, STAGE1B_START))

    def test_accepts_iso_and_datetime(self):
        self.assertEqual(accounting_window("2026-11-30")[1], date(2026, 11, 30))
        self.assertEqual(accounting_window(datetime(2026, 11, 30, 9))[1],
                         date(2026, 11, 30))

    def test_pre_checkpoint_rejected(self):
        with self.assertRaisesRegex(ValueError, "cannot precede"):
            accounting_window(date(2025, 8, 31))

    def test_invalid_date_rejected(self):
        with self.assertRaisesRegex(ValueError, "Invalid ledger"):
            accounting_window("2026-02-30")

    def test_ui_uses_ledger_dates_not_bank_dates_for_04t(self):
        from pathlib import Path
        ui = Path(__file__).resolve().parents[1].joinpath(
            "section04_streamlit_ui.py").read_text(encoding="utf-8")
        tab = ui.split("    with tab_t:", 1)[1]
        self.assertIn("tenancy_register(tenancy_frame, ledger_start, ledger_end)", tab)
        self.assertIn("summarize_charge_evidence(register, ledger_start, ledger_end)", tab)
        self.assertIn('root / "opening_balances_v1.json", STAGE1B_START', tab)
        self.assertIn('result.get("ledger_window_end") != ledger_end.isoformat()', tab)
        self.assertNotIn("tenancy_register(tenancy_frame, period_start, period_end)", tab)


if __name__ == "__main__":
    unittest.main()
