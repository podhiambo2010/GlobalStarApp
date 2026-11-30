"""Static integration checks for visible Section 04 Streamlit navigation.

Avoid importing app_frontend: it is a top-level Streamlit application that
would request bank/tenant Excel files during test collection.
"""
import ast
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class StreamlitSection04Tests(unittest.TestCase):
    def test_navigation_and_rendering_connected(self):
        source = (ROOT / "app_frontend.py").read_text(encoding="utf-8")
        self.assertIn('"Section 04 · Permanent Reconciliation Register",', source)
        self.assertIn('elif module == "Section 04 · Permanent Reconciliation Register":', source)
        self.assertIn('from section04_streamlit_ui import render_section_04', source)
        self.assertIn('original_bank_frame=backend.df_bank_unfiltered', source)
        self.assertIn('tenancy_frame=backend.df_tenants', source)
        self.assertIn('period_start=backend.statement_start_date', source)
        self.assertIn('arrears_report=backend.tenancy_turnover_report', source)
        self.assertIn('processed_bank_frame=backend.df_bank', source)
        ast.parse(source)

    def test_tabs_and_read_only_contract(self):
        source = (ROOT / "section04_streamlit_ui.py").read_text(encoding="utf-8")
        ast.parse(source)
        self.assertIn('"04A · Evidence verification"', source)
        self.assertIn('"04B · Consolidated staging"', source)
        self.assertIn('"04C · Database readiness"', source)
        self.assertIn('"04D · Import preview"', source)
        self.assertIn('"04E · Recognize prior bank reviews"', source)
        self.assertIn('"04F · Credit screening"', source)
        self.assertIn('"04G · Existing arrears matches"', source)
        self.assertIn('"04H · Focus cases"', source)
        self.assertIn('"04I · Posting readiness"', source)
        self.assertIn('"04J · Ledger preflight"', source)
        self.assertIn('"04K · Ledger sources"', source)
        self.assertIn('"04L · Ledger reconciliation"', source)
        self.assertIn('"04M · Rent charge evidence"', source)
        self.assertIn('"04N · Opening evidence"', source)
        self.assertIn('"04O · Opening-date bridge"', source)
        self.assertIn('"04P · Historical KCB extension"', source)
        self.assertIn('"04R · Consolidated bank register"', source)
        self.assertIn('"04T · Monthly reconciliation"', source)
        self.assertIn("reconcile_monthly_evidence(", source)
        self.assertIn('key="gs04t_monthly_preview_button"', source)
        self.assertIn("read_04r_register", source)
        self.assertIn("historical_extension_preview(original_bank_frame, existing)", source)
        self.assertIn("read_imported_bank_baseline(", source)
        self.assertNotIn("gs04p_historical_upload", source)
        self.assertNotIn("Additional KCB bank statement (.xlsx)", source)
        self.assertIn('preview_opening_bridge(', source)
        self.assertIn('read_04l_reconciliation(', source)
        self.assertNotIn('key="gs04l_reconciliation_result"', source)
        self.assertIn('build_ledger_source_package(', source)
        self.assertIn('key="gs04j_audit_button"', source)
        self.assertNotIn('key="gs04j_preflight"', source)
        self.assertIn('st.session_state["gs04j_preflight"] = report', source)
        self.assertIn('ledger_preflight(months, live["counts"])', source)
        self.assertIn('cheque_posting_readiness(audit)', source)
        self.assertIn('pending_case_review(previous, processed_bank_frame, cheques)', source)
        self.assertIn('compare_existing_arrears_classification(screened, register, credits)', source)
        self.assertIn('screen_unreviewed_credits(original_bank_frame, recognized, cheques)', source)
        self.assertIn("prepare_import_preview(root, backup, manifest_path)", source)
        self.assertIn('summarize(root, backup)', source)
        self.assertIn('build_manifest(root, backup)', source)
        self.assertNotIn('apply_migration(', source)
        self.assertNotIn('execute_sql(', source)
        self.assertNotIn('st.button("Import', source)

    def test_diagnostic_does_not_require_write_access(self):
        source = (ROOT / "section04_streamlit_ui.py").read_text(encoding="utf-8")
        self.assertNotIn('psycopg.connect', source)
        self.assertNotIn('postgresql://', source)
        self.assertNotIn('save_splits(', source)
        self.assertNotIn('save_review(', source)


if __name__ == "__main__":
    unittest.main()
