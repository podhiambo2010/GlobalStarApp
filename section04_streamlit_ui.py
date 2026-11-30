"""Streamlit Section 04: source-preserving evidence and import readiness.

No JSON writes, database writes, reconciliation approvals or ledger posting.
"""
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from section04a_evidence_audit import summarize
from section04b_staging_manifest import build_manifest
from section04d_import_preview import prepare_import_preview
from section04d_sql_package import generate_sql

DEFAULT_BACKUP = Path(r"D:\Projects\GlobalStarApp_Backup_20261126")
MANIFEST_FILE = "GSIL_Section04B_staging_manifest.json"


def _show_table_rows(rows, empty_message):
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    else:
        st.success(empty_message)


def render_section_04(root=".", original_bank_frame=None, tenancy_frame=None, period_start=None, period_end=None, arrears_report=None, processed_bank_frame=None):
    st.header("Section 04 — Permanent Reconciliation Register")
    st.caption(
        "Read-only visibility into earlier work. Existing tenancy decisions, "
        "receipt splits, cheque approvals and source JSON remain unchanged. "
        "This page does not import to Supabase or post rent."
    )
    backup = Path(st.text_input(
        "Protected JSON backup folder", value=str(DEFAULT_BACKUP), key="gs04_backup"
    )).expanduser()
    root = Path(root)
    tab_a, tab_b, tab_c, tab_d, tab_e, tab_f, tab_g, tab_h, tab_i, tab_j, tab_k, tab_l, tab_m, tab_n, tab_o, tab_p, tab_q, tab_r, tab_s, tab_t = st.tabs([
        "04A · Evidence verification", "04B · Consolidated staging",
        "04C · Database readiness", "04D · Import preview",
        "04E · Recognize prior bank reviews", "04F · Credit screening",
        "04G · Existing arrears matches", "04H · Focus cases",
        "04I · Posting readiness", "04J · Ledger preflight",
        "04K · Ledger sources", "04L · Ledger reconciliation",
        "04M · Rent charge evidence", "04N · Opening evidence",
        "04O · Opening-date bridge", "04P · Historical KCB extension",
        "04Q · Source extension package", "04R · Consolidated bank register",
        "04S · Tenant ledger foundation", "04T · Monthly reconciliation"
    ])
    with tab_a:
        st.subheader("04A · Verify prior reviews and source audit")
        try:
            report = summarize(root, backup)
        except (ValueError, OSError, TypeError, KeyError) as exc:
            st.error(f"Source evidence unavailable or invalid: {exc}")
            st.info("Nothing has been reset, migrated or posted.")
        else:
            cols = st.columns(4)
            cols[0].metric("Individual review decisions", report["live_decisions"])
            cols[1].metric("Historical audit events", report["audit_events"])
            cols[2].metric("Verified split receipts", report["split_receipt_audit_ids_verified_in_split_register"])
            cols[3].metric("Approved cheques pending posting", report["latest_unposted_allocation_count"])
            if report["status"] == "EVIDENCE_INVENTORIED_NOT_AUTHORIZED_FOR_MIGRATION":
                st.success("Evidence inventory verified. No decision conflicts or missing audit identities.")
            else:
                st.warning("The evidence inventory requires investigation before any database import.")
            st.caption("The archived and live decisions are compared by bank-row identity and exact stored contents, not by reference alone.")
            st.dataframe(pd.DataFrame([
                {"Check": "Live review IDs", "Result": report["live_decisions"]},
                {"Check": "Archived review IDs", "Result": report["archived_decisions"]},
                {"Check": "Conflicting reviews", "Result": len(report["content_conflicts_for_shared_ids"])},
                {"Check": "Missing review audit identities", "Result": len(report["audit_ids_not_in_live_register"])},
                {"Check": "Split register entries", "Result": report["receipt_split_records"]},
                {"Check": "Split audit IDs not in split register", "Result": len(report["split_receipt_audit_ids_missing_split_register"])},
                {"Check": "Cheque clearance history events", "Result": report["cheque_clearance_history_events"]},
                {"Check": "Cheque allocation history events", "Result": report["cheque_allocation_history_events"]},
            ]), hide_index=True, width="stretch")
            with st.expander("Inspect discrepancies (read-only)"):
                for label, key in [
                    ("Review content conflicts", "content_conflicts_for_shared_ids"),
                    ("Reviews only in live register", "only_in_live"),
                    ("Reviews only in archive", "only_in_archive"),
                    ("Non-split audit IDs not in review register", "audit_ids_not_in_live_register"),
                    ("Split audits not in split register", "split_receipt_audit_ids_missing_split_register"),
                    ("Split rows without audit", "split_register_ids_without_split_audit"),
                ]:
                    values = report[key]
                    st.write(f"**{label}:** {len(values)}")
                    if values:
                        st.code("\n".join(str(v) for v in values))
    with tab_b:
        st.subheader("04B · Historical decisions consolidated")
        existing = backup / MANIFEST_FILE
        if existing.is_file():
            try:
                document = json.loads(existing.read_text(encoding="utf-8-sig"))
                if document.get("mode") != "SECTION_04B_READ_ONLY_STAGING_MANIFEST":
                    raise ValueError("Unexpected manifest type")
                if not isinstance(document.get("staging_events"), list):
                    raise ValueError("Manifest lacks evidence events")
                counts = document.get("staging_event_counts", {})
                st.info(f"Previously saved staging preview: {existing.name}")
                st.metric("Staged evidence records (not yet imported)", len(document["staging_events"]))
                st.dataframe(pd.DataFrame([
                    {"Evidence class": k.replace("_", " ").title(), "Records": v}
                    for k, v in sorted(counts.items())
                ]), hide_index=True, width="stretch")
                st.caption(
                    "Current review snapshots and their audit-history events are different evidence layers. "
                    "They are not duplicate bank payments."
                )
                allocations = document.get("approved_allocations_still_unposted", [])
                st.markdown("**Approved cheque allocations — ledger posting pending**")
                _show_table_rows([{
                    "Cheque": e.get("cheque_number"),
                    "Amount (KSh)": e.get("approved_allocation_ksh"),
                    "Status": e.get("posting_state"),
                    "Periods": ", ".join(str(p.get("rent_period")) for p in e.get("periods", [])),
                } for e in allocations], "No unposted cheque approvals reported.")
            except (ValueError, OSError, TypeError, KeyError) as exc:
                st.error(f"Saved staging preview cannot be trusted: {exc}")
        else:
            st.info("No Section 04B manifest found in the selected backup folder.")
        if st.button("Recheck current evidence (preview only)", key="gs04_preview"):
            try:
                fresh = build_manifest(root, backup)
                st.success(f"Verified {len(fresh['staging_events'])} evidence records. No files or database rows changed.")
                st.dataframe(pd.DataFrame([
                    {"Evidence class": k.replace("_", " ").title(), "Records": v}
                    for k, v in sorted(fresh["staging_event_counts"].items())
                ]), hide_index=True, width="stretch")
            except (ValueError, OSError, TypeError, KeyError) as exc:
                st.error(f"Preview blocked: {exc}")
        st.caption("No save, import, allocation or posting action is available on this page.")
    with tab_c:
        st.subheader("04C · Supabase evidence register")
        st.info("Three restricted evidence tables are available in gs_streamlit_v1. Use the live count check below for current import status.")
        st.dataframe(pd.DataFrame([
            {"Table": "reconciliation_evidence_sources", "Purpose": "Original source fingerprints"},
            {"Table": "reconciliation_decision_events", "Purpose": "Historical decisions and amendments"},
            {"Table": "reconciliation_movement_links", "Purpose": "Verified bank-row links"},
        ]), hide_index=True, width="stretch")
        st.warning("Database status shown here is the verified Section 04C setup, not a live connection test. Do not interpret it as evidence import completion.")
        st.markdown("**Live restricted database verification**")
        if st.button("Refresh actual database counts (read-only)", key="gs04_live_counts"):
            try:
                from section04_live_database_status import read_evidence_counts
                dsn = st.secrets.get("GS_V1_READONLY_DSN", "")
                state = read_evidence_counts(dsn)
                st.session_state["gs04_live_db_status"] = state
            except Exception as exc:
                st.session_state.pop("gs04_live_db_status", None)
                st.error(f"Read-only database verification failed ({type(exc).__name__}).")
        current = st.session_state.get("gs04_live_db_status")
        if current:
            counts = current["counts"]
            c1, c2, c3 = st.columns(3)
            c1.metric("Verified source registers", counts["reconciliation_evidence_sources"])
            c2.metric("Stored evidence events", counts["reconciliation_decision_events"])
            c3.metric("Verified movement links", counts["reconciliation_movement_links"])
            if (counts["reconciliation_evidence_sources"] == 6
                    and counts["reconciliation_decision_events"] == 131
                    and all(s["import_state"] == "verified" for s in current["sources"])):
                st.success("Section 04D historical evidence import verified in the live database.")
            st.dataframe(pd.DataFrame(current["classifications"]), hide_index=True, width="stretch")
            st.caption(
                f"Bank movements: {counts['bank_movements']}; "
                f"financial allocations: {counts['allocation_reviews']}; "
                f"tenancies: {counts['tenancies']}. Database query is SELECT-only."
            )
        st.caption("Import preview and controls are available under the separate 04D tab.")

    with tab_d:
        st.subheader("04D · Controlled historical import — verification only")
        st.warning(
            "No database import is enabled. This checks all preserved records "
            "against their original source file hashes and converts them into "
            "a proposed, non-posting import plan."
        )
        manifest_path = backup / MANIFEST_FILE
        st.caption(f"Protected manifest: {manifest_path.name}")
        if st.button("Verify 131 records for controlled import (NO WRITES)",
                     key="gs04d_verify_import"):
            try:
                preview = prepare_import_preview(root, backup, manifest_path)
            except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
                st.session_state.pop("gs04d_verified_preview", None)
                st.error(f"Import preview blocked: {exc}")
            else:
                st.session_state["gs04d_verified_preview"] = {
                    "source_count": preview["source_count"],
                    "evidence_record_count": preview["evidence_record_count"],
                    "pending_cheque_count": preview["pending_cheque_count"],
                    "decision_classes": preview["decision_classes"],
                    "source_files": preview["source_files"],
                    "state": preview["state"],
                }
        summary = st.session_state.get("gs04d_verified_preview")
        if summary:
            st.success("Source fingerprints and decision histories agree with the saved manifest.")
            c1, c2, c3 = st.columns(3)
            c1.metric("Verified source registers", summary["source_count"])
            c2.metric("Evidence records proposed", summary["evidence_record_count"])
            c3.metric("Cheque allocations unposted", summary["pending_cheque_count"])
            st.markdown("**Decision classes — historical evidence only**")
            st.dataframe(pd.DataFrame([
                {"Decision category": kind.replace("_", " ").title(), "Evidence records": count}
                for kind, count in sorted(summary["decision_classes"].items())
            ]), hide_index=True, width="stretch")
            st.markdown("**Sources with verified SHA-256 fingerprints**")
            st.dataframe(pd.DataFrame(summary["source_files"])[
                ["source_kind", "source_filename", "record_count", "sha256"]
            ], hide_index=True, width="stretch")
        st.markdown("**Prepare the protected, transaction-safe SQL package**")
        st.caption(
            "This operation recomputes verification from the original local files. "
            "The SQL package is private financial evidence; it is never uploaded "
            "or executed automatically. Save it only in your protected backup folder."
        )
        if st.button("Prepare downloadable 04D SQL package (NO DATABASE WRITES)",
                     key="gs04d_prepare_sql"):
            try:
                checked = prepare_import_preview(root, backup, manifest_path)
                st.session_state["gs04d_sql_package"] = generate_sql(checked)
                st.success("Verified import SQL package generated locally. No database writes.")
            except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
                st.session_state.pop("gs04d_sql_package", None)
                st.error(f"SQL package generation blocked: {exc}")
        package = st.session_state.get("gs04d_sql_package")
        if package:
            st.download_button(
                "Download private 04D import SQL (NOT EXECUTED)",
                data=package,
                file_name="GSIL_Section04D_verified_evidence_import.sql",
                mime="text/plain",
                key="gs04d_download_sql",
            )
            st.warning(
                "The file contains sensitive financial particulars. Keep it private; "
                "do not commit it to GitHub. Database import and rent posting have NOT occurred."
            )
        st.caption(
            "No database import button is provided. The SQL is prepared for separate "
            "review and controlled execution; no bank transactions or rent-ledger balances are written."
        )

    with tab_e:
        st.subheader("04E · Recognize reviewed bank transactions")
        st.info("Only unmatched incoming credits are candidates for rental review. Outgoing transfers, bank charges and zero-value opening entries appear under Bank information, not Action required.")
        st.caption(
            "Compare the currently uploaded KCB statement with permanent Supabase "
            "history. Exact row identities can be marked resolved. A bank reference "
            "on its own is only a candidate; it cannot automatically assign or exclude a payment."
        )
        if original_bank_frame is None:
            st.warning("Upload a KCB statement before comparing previous bank decisions.")
        elif st.button("Compare current statement with permanent register (READ ONLY)",
                       key="gs04e_compare"):
            try:
                from section04_live_database_status import read_review_evidence
                from section04e_bank_recognition import recognize_prior_evidence
                dsn = st.secrets.get("GS_V1_READONLY_DSN", "")
                decisions = read_review_evidence(dsn)
                results = recognize_prior_evidence(original_bank_frame, decisions)
                st.session_state["gs04e_results"] = results
                st.session_state["gs04e_statement_ids"] = original_bank_frame["Bank_Row_ID"].astype(str).tolist()
            except Exception as exc:
                st.session_state.pop("gs04e_results", None)
                st.session_state.pop("gs04e_statement_ids", None)
                st.error(f"Read-only comparison blocked ({type(exc).__name__}): {exc}")
        if original_bank_frame is not None and "gs04e_results" in st.session_state:
            current_ids = original_bank_frame["Bank_Row_ID"].astype(str).tolist()
            if current_ids != st.session_state.get("gs04e_statement_ids", []):
                st.warning("The loaded statement has changed. Compare again to refresh the results.")
            else:
                from section04e_bank_recognition import recognition_groups
                results = st.session_state["gs04e_results"]
                groups = recognition_groups(results)
                counts = st.columns(len(groups))
                for col, (name, subset) in zip(counts, groups.items()):
                    col.metric(name, len(subset))
                status = st.selectbox(
                    "Show reconciliation category",
                    ["Action required", "Identity verification", "Reference candidates", "Resolved / History", "Bank information", "All rows"],
                    key="gs04e_show_category",
                )
                selected = results if status == "All rows" else groups[status]
                if selected.empty:
                    st.info("No bank transactions in this category for the uploaded statement.")
                else:
                    st.dataframe(selected, hide_index=True, width="stretch")
                st.caption(
                    "This comparison does not update uploaded bank data, JSON decisions, "
                    "database links or rent accounts. Identical repeated bank rows require "
                    "identity verification before they can be treated as resolved."
                )

    with tab_f:
        st.subheader("04F · Incoming credit evidence screening")
        st.caption(
            "Screen unmatched incoming bank credits for cheque history, "
            "reversals and deposit/advance clues before any new human review. "
            "All suggestions are non-binding and read-only."
        )
        if original_bank_frame is None:
            st.warning("Load a KCB statement to screen incoming credits.")
        elif st.button("Screen unmatched incoming credits (READ ONLY)", key="gs04f_screen"):
            try:
                from section04_live_database_status import read_review_evidence, read_cheque_evidence
                from section04e_bank_recognition import recognize_prior_evidence
                from section04f_credit_screening import screen_unreviewed_credits
                dsn = st.secrets.get("GS_V1_READONLY_DSN", "")
                historical = read_review_evidence(dsn)
                cheques = read_cheque_evidence(dsn)
                recognized = recognize_prior_evidence(original_bank_frame, historical)
                screened = screen_unreviewed_credits(original_bank_frame, recognized, cheques)
                st.session_state["gs04f_screened"] = screened
                st.session_state["gs04f_statement_ids"] = original_bank_frame["Bank_Row_ID"].astype(str).tolist()
                st.session_state["gs04f_original_action_count"] = int(
                    recognized["Recognition"].str.startswith("Action required").sum()
                )
            except Exception as exc:
                st.session_state.pop("gs04f_screened", None)
                st.session_state.pop("gs04f_statement_ids", None)
                st.error(f"Credit screening blocked ({type(exc).__name__}): {exc}")
        if original_bank_frame is not None and "gs04f_screened" in st.session_state:
            current_ids = original_bank_frame["Bank_Row_ID"].astype(str).tolist()
            if current_ids != st.session_state.get("gs04f_statement_ids", []):
                st.warning("Bank statement has changed. Run the screening again.")
            else:
                from section04f_credit_screening import screen_groups
                screened = st.session_state["gs04f_screened"]
                groups = screen_groups(screened)
                cols = st.columns(3)
                cols[0].metric("Incoming credit cases screened", len(screened))
                cols[1].metric("Approved cheques still unposted",
                               len(groups["Approved cheque — posting pending"]))
                cols[2].metric("Unclassified incoming credits",
                               len(groups["Unclassified incoming credit"]))
                st.info(
                    "Screening is NOT financial approval. A possible reversal, "
                    "deposit, advance rent or owner transfer requires supporting evidence; "
                    "the app does not assign a tenancy, exclude a credit or post rent."
                )
                available = ["All screening results"] + [
                    name for name, subset in groups.items() if len(subset)
                ]
                chosen = st.selectbox("Review screening category", available, key="gs04f_category")
                selected = screened if chosen == "All screening results" else groups[chosen]
                if selected.empty:
                    st.info("No rows in this category.")
                else:
                    st.dataframe(selected, hide_index=True, width="stretch")
                st.caption(
                    "The Section 04E action count includes possible non-rent credits. "
                    "Only original KCB evidence and existing Supabase history were consulted. "
                    "No data or ledger records were altered."
                )

    with tab_g:
        st.subheader("04G · Existing Arrears Payment Reminders classifications")
        st.caption(
            "Reuse earlier Python-script matching and prior review decisions from "
            "Arrears Payment Reminders, without running a different name matcher. "
            "Already identified but unapproved receipts remain provisional."
        )
        if original_bank_frame is None or arrears_report is None:
            st.warning("The KCB statement and existing arrears-review report are both required.")
        elif st.button("Reuse existing arrears classifications (READ ONLY)", key="gs04g_match"):
            try:
                from section04_live_database_status import read_review_evidence, read_cheque_evidence
                from section04e_bank_recognition import recognize_prior_evidence
                from section04f_credit_screening import screen_unreviewed_credits
                from section04g_arrears_bridge import compare_existing_arrears_classification
                dsn = st.secrets.get("GS_V1_READONLY_DSN", "")
                decisions = read_review_evidence(dsn)
                cheques = read_cheque_evidence(dsn)
                recognized = recognize_prior_evidence(original_bank_frame, decisions)
                screened = screen_unreviewed_credits(original_bank_frame, recognized, cheques)
                if arrears_report is None:
                    raise ValueError("Existing Arrears Payment Reminders report is not connected")
                register, credits = arrears_report()
                suggestions = compare_existing_arrears_classification(screened, register, credits)
                st.session_state["gs04g_arrears_results"] = suggestions
                st.session_state["gs04g_arrears_statement_ids"] = original_bank_frame["Bank_Row_ID"].astype(str).tolist()
            except Exception as exc:
                st.session_state.pop("gs04g_arrears_results", None)
                st.session_state.pop("gs04g_arrears_statement_ids", None)
                st.error(f"Read-only tenancy matching blocked ({type(exc).__name__}): {exc}")
        if original_bank_frame is not None and "gs04g_arrears_results" in st.session_state:
            current_ids = original_bank_frame["Bank_Row_ID"].astype(str).tolist()
            if current_ids != st.session_state.get("gs04g_arrears_statement_ids", []):
                st.warning("The bank statement has changed; match again before using these results.")
            else:
                from section04g_arrears_bridge import arrears_bridge_groups
                results = st.session_state["gs04g_arrears_results"]
                groups = arrears_bridge_groups(results)
                cols = st.columns(3)
                cols[0].metric("Credits linked to earlier classifications",
                    len(results) - len(groups["Outside existing arrears credit set"]))
                cols[1].metric("Previously identified — not approved",
                    len(groups["Automatically identified — not approved"]))
                cols[2].metric("Still needs manual review",
                    len(groups["Needs manual review"]))
                st.info(
                    "The older Arrears Payment Reminders mapping is reused unchanged. "
                    "Provisional identifications are NOT approved rent allocations, "
                    "and no receipt is reassigned or posted by this comparison."
                )
                chosen = st.selectbox(
                    "Show existing arrears-review classification",
                    ["All unclassified credits"] + list(groups),
                    key="gs04g_filter",
                )
                selected = results if chosen == "All unclassified credits" else groups[chosen]
                if selected.empty:
                    st.info("No entries in this category.")
                else:
                    st.dataframe(selected, hide_index=True, width="stretch")
                st.caption(
                    "This view reuses backend.tenancy_turnover_report(), the same "
                    "script run by Arrears Payment Reminders. It does not create "
                    "new tenant matches, save JSON changes or post rent."
                )

    with tab_h:
        st.subheader("04H · Outstanding cases from existing arrears reviews")
        st.caption(
            "Show only cases not already identified by Arrears Payment Reminders. "
            "Use bank dates, amounts and original particulars; no new tenant matching "
            "or review decisions are created here."
        )
        if original_bank_frame is None or arrears_report is None or processed_bank_frame is None:
            st.warning("Existing bank and arrears evidence is required.")
        elif st.button("Inspect unresolved cases (READ ONLY)", key="gs04h_focus"):
            try:
                from section04_live_database_status import read_review_evidence, read_cheque_evidence
                from section04e_bank_recognition import recognize_prior_evidence
                from section04f_credit_screening import screen_unreviewed_credits
                from section04g_arrears_bridge import compare_existing_arrears_classification
                from section04h_focus_cases import pending_case_review
                dsn = st.secrets.get("GS_V1_READONLY_DSN", "")
                history = read_review_evidence(dsn)
                cheques = read_cheque_evidence(dsn)
                recognized = recognize_prior_evidence(original_bank_frame, history)
                screened = screen_unreviewed_credits(original_bank_frame, recognized, cheques)
                register, credits = arrears_report()
                previous = compare_existing_arrears_classification(screened, register, credits)
                focus = pending_case_review(previous, processed_bank_frame, cheques)
                st.session_state["gs04h_focus_results"] = focus
                st.session_state["gs04h_focus_ids"] = original_bank_frame["Bank_Row_ID"].astype(str).tolist()
            except Exception as exc:
                st.session_state.pop("gs04h_focus_results", None)
                st.session_state.pop("gs04h_focus_ids", None)
                st.error(f"Cannot inspect existing exceptions ({type(exc).__name__}): {exc}")
        if original_bank_frame is not None and "gs04h_focus_results" in st.session_state:
            if original_bank_frame["Bank_Row_ID"].astype(str).tolist() != st.session_state.get("gs04h_focus_ids"):
                st.warning("Statement changed; re-run read-only inspection.")
            else:
                result = st.session_state["gs04h_focus_results"]
                from section04h_payer_confirmations import (
                    checked_identifications, save_identifications, status_rows, read_confirmations
                )
                pending = result[~result["Case type"].str.startswith("Resolved / History")]
                historical = result[result["Case type"].str.startswith("Resolved / History")]
                try:
                    confirmed = checked_identifications(result)
                    existing = read_confirmations()["records"]
                    already = all(rid in existing for rid in confirmed)
                    displayed = status_rows(pending)
                except (ValueError, OSError, KeyError, TypeError) as exc:
                    confirmed = None
                    already = False
                    displayed = pending
                    st.error(f"Owner-confirmed receipt identity check blocked: {exc}")
                c1, c2, c3 = st.columns(3)
                c1.metric("Payer identity records awaiting save", 0 if already else len(pending))
                c2.metric("Returned cheques in history", len(historical))
                c3.metric("New rent postings", 0)
                st.markdown("**Payer identities — only records still needing storage**")
                open_rows = displayed[displayed["Identity status"] != "RESOLVED / HISTORY"] if "Identity status" in displayed.columns else displayed
                closed_rows = displayed[displayed["Identity status"] == "RESOLVED / HISTORY"] if "Identity status" in displayed.columns else displayed.iloc[0:0]
                if len(open_rows):
                    st.dataframe(open_rows, hide_index=True, width="stretch")
                else:
                    st.success("No outstanding payer identity confirmations.")
                if len(closed_rows):
                    with st.expander("Resolved / History — owner-confirmed payers", expanded=False):
                        st.dataframe(closed_rows, hide_index=True, width="stretch")
                if confirmed is not None:
                    st.caption(
                        "Linet: 14 Oct and 10 Nov 2025, KSh 25,000 each. "
                        "Patricia: 13 Nov 2025, KSh 25,000. "
                        "Payer identity only; rent period and allocation NOT approved."
                    )
                    if already:
                        st.success("Three payer identities recorded in local evidence. No more action or duplicate save.")
                    elif st.button(
                        "Save three confirmed payer identities (no rent posting)",
                        key="gs04h_save_confirmed_identities"
                    ):
                        try:
                            n = save_identifications(confirmed)
                        except (ValueError, OSError) as exc:
                            st.error(f"Identity evidence not saved: {exc}")
                        else:
                            st.success(f"Recorded {n} owner-confirmed payer identities. No rental allocations created.")
                            st.rerun()
                with st.expander("Resolved / History — returned original cheques", expanded=False):
                    if len(historical):
                        st.dataframe(historical, hide_index=True, width="stretch")
                    else:
                        st.info("No original returned cheques in the uploaded statement.")
                st.caption(
                    "Prior provisional matching remains intact. Neither the KCB "
                    "workbook nor the JSON registers nor Supabase/ledger records are modified."
                )

    with tab_i:
        st.subheader("04I · Previously approved cheque-rent posting readiness")
        st.caption(
            "Checks the Stage 1H/1I evidence already preserved in Supabase. "
            "This is NOT a new allocation and does not post rent."
        )
        if st.button("Verify existing cheque allocations (READ ONLY)", key="gs04i_verify"):
            try:
                from section04_live_database_status import read_cheque_evidence
                from section04i_posting_readiness import cheque_posting_readiness
                dsn = st.secrets.get("GS_V1_READONLY_DSN", "")
                audit = read_cheque_evidence(dsn)
                rows = cheque_posting_readiness(audit)
                st.session_state["gs04i_checked"] = rows
            except Exception as exc:
                st.session_state.pop("gs04i_checked", None)
                st.error(f"Posting readiness check blocked: {type(exc).__name__}: {exc}")
        if "gs04i_checked" in st.session_state:
            rows = st.session_state["gs04i_checked"]
            c1, c2, c3 = st.columns(3)
            c1.metric("Previously approved cheque receipts", 2)
            c2.metric("Approved monthly rent components", len(rows))
            c3.metric("New ledger postings", 0)
            st.dataframe(rows, hide_index=True, width="stretch")
            st.warning(
                "Existing rental periods are approved but not posted. "
                "The permanent evidence tables do not themselves constitute a "
                "tenant rent ledger. No financial posting will be enabled without "
                "verified destination tables and duplicate-posting controls."
            )

    with tab_j:
        st.subheader("04J · Financial-ledger integration preflight")
        st.caption(
            "Read-only audit of the actual financial destination and duplicate-posting "
            "safeguards. Existing Mash/Dreamline approvals are reused unchanged."
        )
        if st.button("Audit financial ledger destinations (READ ONLY)", key="gs04j_audit_button"):
            try:
                from section04_live_database_status import read_cheque_evidence, read_evidence_counts
                from section04i_posting_readiness import cheque_posting_readiness
                from section04j_ledger_preflight import ledger_preflight
                dsn = st.secrets.get("GS_V1_READONLY_DSN", "")
                audit = read_cheque_evidence(dsn)
                months = cheque_posting_readiness(audit)
                live = read_evidence_counts(dsn)
                report = ledger_preflight(months, live["counts"])
                st.session_state["gs04j_preflight"] = report
            except Exception as exc:
                st.session_state.pop("gs04j_preflight", None)
                st.error(f"Posting preflight blocked ({type(exc).__name__}): {exc}")
        report = st.session_state.get("gs04j_preflight")
        if report:
            c1, c2, c3 = st.columns(3)
            c1.metric("Previously approved cheques", report["approved_receipts"])
            c2.metric("Approved rent (KSh)", f"{float(report['approved_amount_ksh']):,.0f}")
            c3.metric("New postings", 0)
            st.markdown("**Ledger readiness and duplicate-posting controls**")
            st.dataframe(report["checks"], hide_index=True, width="stretch")
            st.markdown("**Four previously approved rental components — no new allocations**")
            st.dataframe(report["preview"], hide_index=True, width="stretch")
            st.warning(
                "Financial posting remains blocked. Source evidence is not equivalent "
                "to a validated tenant ledger; unpopulated local tables do not establish "
                "that another financial system has no prior posting."
            )

    with tab_k:
        st.subheader("04K · Establish ledger source records")
        st.caption(
            "Reuses the existing 31 tenancy-history identities and original uploaded "
            "KCB bank movements. Includes outgoing movements and historically "
            "excluded transactions. No repeat matching, no allocation decisions, "
            "and no writes by this preparation screen."
        )
        st.info(
            "The 04K source manifest has been imported to the permanent ledger source "
            "tables. Use the live verification below to check Supabase counts. "
            "Source import does not post rent; the snapshot hash is not the original Excel file hash."
        )
        if st.button("Verify imported source records (READ ONLY)", key="gs04k_live_verify"):
            try:
                from section04_live_database_status import read_evidence_counts
                state = read_evidence_counts(st.secrets.get("GS_V1_READONLY_DSN", ""))
                counts = state["counts"]
                st.session_state["gs04k_verified_counts"] = counts
            except Exception as exc:
                st.session_state.pop("gs04k_verified_counts", None)
                st.error(f"Database source verification blocked ({type(exc).__name__}): {exc}")
        saved_counts = st.session_state.get("gs04k_verified_counts")
        if saved_counts:
            a, b, c = st.columns(3)
            a.metric("Tenant accounts stored", saved_counts["tenancies"])
            b.metric("Bank movements stored", saved_counts["bank_movements"])
            c.metric("Historical decisions preserved", saved_counts["reconciliation_decision_events"])
            if (saved_counts["tenancies"] == 27
                    and saved_counts["bank_movements"] == 455
                    and saved_counts["reconciliation_decision_events"] == 131):
                st.success("04K imported source counts agree with the approved manifest. No rent was posted.")
            else:
                st.warning("Imported source counts differ from the 04K baseline; investigate before posting.")
        account_key = st.text_input(
            "Confirmed bank account identifier for this source package",
            value="",
            placeholder="KCB account number shown on the uploaded statement",
            key="gs04k_bank_account_key",
        )
        if st.button("Prepare tenancy and bank ledger sources (NO WRITES)",
                     key="gs04k_build"):
            try:
                from tenancy_turnover_v1 import tenancy_register
                from section04k_ledger_source_package import (
                    build_ledger_source_package, ledger_source_summary
                )
                if original_bank_frame is None or tenancy_frame is None:
                    raise ValueError("Original KCB statement and tenancy master must both be loaded")
                if period_start is None or period_end is None:
                    raise ValueError("Statement date range is missing")
                register = tenancy_register(tenancy_frame, period_start, period_end)
                package = build_ledger_source_package(
                    register, original_bank_frame, account_key
                )
                summary = ledger_source_summary(package)
                st.session_state["gs04k_source_result"] = (package, summary)
            except Exception as exc:
                st.session_state.pop("gs04k_source_result", None)
                st.error(f"Ledger source validation blocked: {type(exc).__name__}: {exc}")
        report = st.session_state.get("gs04k_source_result")
        if report:
            package, summary = report
            if str(account_key).strip() != package["bank_account_key"]:
                st.warning("Bank account identifier changed; regenerate package.")
            else:
                c1, c2, c3 = st.columns(3)
                c1.metric("Historical tenancy records", summary["tenancies"])
                c2.metric("Individual nonzero bank movements", summary["nonzero_movements"])
                c3.metric("Zero-value bank rows left out", summary["zero_value_rows"])
                st.caption(
                    f"Bank credits: KSh {summary['bank_credits_ksh']}; "
                    f"bank debits: KSh {summary['bank_debits_ksh']}; "
                    f"net source movement: KSh {summary['net_bank_movement_ksh']}"
                )
                st.info(
                    f"Historical source: {summary['tenancies']} tenancy-history rows, "
                    f"including {summary['vacancy_history_only']} vacancy record(s). "
                    f"Only {summary['tenant_accounts_to_stage']} occupied/former "
                    "tenancy rows are eligible for tenant-account staging. "
                    "Vacancies remain in historical evidence only."
                )
                if summary["net_zero_requires_balance_verification"]:
                    st.warning(
                        "All source bank credits and debits offset to KSh 0.00. "
                        "This is a calculated movement total, NOT proof of a zero "
                        "closing bank balance. Verify the statement opening/closing "
                        "balances and export conventions before database import."
                    )
                st.write("Snapshot fingerprint (SHA-256):", package["snapshot_sha256"])
                st.markdown("**Tenant-account source records (vacancies excluded)**")
                st.dataframe(pd.DataFrame(package["tenant_accounts_to_stage"]), hide_index=True, width="stretch")
                if package["vacancy_history_only"]:
                    with st.expander("Historical vacancy source rows — not tenant accounts"):
                        st.dataframe(pd.DataFrame(package["vacancy_history_only"]), hide_index=True, width="stretch")
                with st.expander("Inspect preserved individual bank movements"):
                    st.dataframe(pd.DataFrame(package["bank_movements"]), hide_index=True, width="stretch")
                st.download_button(
                    "Download validated source manifest (JSON — NO DATABASE WRITES)",
                    data=json.dumps(package, ensure_ascii=False, indent=2),
                    file_name="GSIL_04K_ledger_source_manifest.json",
                    mime="application/json",
                    key="gs04k_download",
                )
                st.warning(
                    "04K source import is completed and separately verified. The snapshot "
                    "fingerprint is not the original Excel file-byte hash. Rent charges, "
                    "opening balances, deposits and approved payments still require independent "
                    "financial-ledger controls before any rent posting or arrears demand."
                )

    with tab_l:
        st.subheader("04L · Permanent source-to-decision reconciliation")
        st.caption(
            "Uses the previously imported 04K bank movements and the preserved "
            "131 decision-history events. Exact bank-row identity only; no rematching "
            "by bank reference, no new allocations, and no rent posting."
        )
        if st.button("Inspect existing bank-to-review identities (READ ONLY)",
                     key="gs04l_inspect_button"):
            try:
                from section04l_permanent_ledger_reconciliation import read_04l_reconciliation
                data = read_04l_reconciliation(st.secrets.get("GS_V1_READONLY_DSN", ""))
                st.session_state["gs04l_reconciliation_result"] = data
            except Exception as exc:
                st.session_state.pop("gs04l_reconciliation_result", None)
                st.error(f"04L reconciliation blocked ({type(exc).__name__}): {exc}")
        data = st.session_state.get("gs04l_reconciliation_result")
        if data:
            c1, c2, c3 = st.columns(3)
            c1.metric("Historical evidence events", data["historical_events"])
            c2.metric("Exact bank-row evidence matches", data["exact_source_row_events"])
            c3.metric("Historical events not in 04K source", data["unmatched_historical_events"])
            st.dataframe(pd.DataFrame(data["source_kinds"]), hide_index=True, width="stretch")
            if data.get("historical_source_cases") is not None:
                st.info(
                    f"{data['unmatched_historical_events']} unmatched historical events "
                    f"represent {data['distinct_absent_bank_rows']} distinct absent "
                    f"source-bank rows, plus {data['reference_only_history_events']} "
                    "reference-only historical hint(s). Neither is a new rent review."
                )
                st.markdown("**Consolidated absent source-row identities — History only**")
                st.dataframe(pd.DataFrame(data["historical_source_cases"]),
                             hide_index=True, width="stretch")
            with st.expander("Inspect underlying historical events — not new review tasks"):
                st.dataframe(pd.DataFrame(data["unmatched"]), hide_index=True, width="stretch")
            st.markdown("**Already-approved cleared cheques — identity verified**")
            st.dataframe(pd.DataFrame(data["cleared_cheques"]), hide_index=True, width="stretch")
            st.warning(
                "The 04K database is a preserved bank movement and tenancy source register. "
                "No verified historical rent charges, deposit balances, opening balances or "
                "tenant rent postings have been established in the financial ledger. "
                "Do not interpret event matches as posted rental income."
            )

    with tab_m:
        st.subheader("04M · Rental charge and opening-balance evidence")
        st.caption(
            "Reuses the existing Arrears Payment Reminders tenancy history and "
            "its original monthly-rate/proration calculation. The figures are "
            "provisional, not posted charges or established tenant debts."
        )
        if st.button("Inspect existing rent-charge evidence (NO WRITES)", key="gs04m_preview_button"):
            try:
                from tenancy_turnover_v1 import tenancy_register
                from section04m_charge_evidence_preview import summarize_charge_evidence
                if tenancy_frame is None or period_start is None or period_end is None:
                    raise ValueError("Existing tenancy-history file and report dates are required")
                register = tenancy_register(tenancy_frame, period_start, period_end)
                st.session_state["gs04m_charge_result"] = summarize_charge_evidence(
                    register, period_start, period_end
                )
            except Exception as exc:
                st.session_state.pop("gs04m_charge_result", None)
                st.error(f"Provisional charge evidence blocked ({type(exc).__name__}): {exc}")
        charge_result = st.session_state.get("gs04m_charge_result")
        if charge_result:
            c1, c2, c3 = st.columns(3)
            c1.metric("Provisional charge source tenancies",
                      len(charge_result["provisional_eligible_tenancies"]))
            c2.metric("Tenancy charge evidence exceptions",
                      len(charge_result["nonposting_exceptions"]))
            c3.metric("Financial postings created", 0)
            st.caption(charge_result["calculation_rule"])
            st.metric("Provisional period rent (KSh; NOT debt)",
                      f"{charge_result['total_provisional_rent_ksh']:,.2f}")
            st.dataframe(pd.DataFrame(charge_result["provisional_eligible_tenancies"]),
                         hide_index=True, width="stretch")
            with st.expander("Exceptions, future tenancies and missing rent-rate evidence"):
                if charge_result["nonposting_exceptions"]:
                    st.dataframe(pd.DataFrame(charge_result["nonposting_exceptions"]),
                                 hide_index=True, width="stretch")
                else:
                    st.write("No exception in the selected source window")
            st.warning(
                "Verified historical opening balances and security-deposit liabilities "
                "are not yet established in the permanent tenant ledger. "
                "Do not issue arrears demands or automatically post these estimates."
            )

    with tab_n:
        st.subheader("04N · Existing Stage 1B opening-balance evidence")
        st.caption(
            "Reads the same opening_balances_v1.json maintained under Arrears "
            "Payment Reminders. A saved signed opening balance is not proof of "
            "a reconciled tenant debt, and no entries are posted here."
        )
        if st.button("Inspect saved opening evidence (NO WRITES)", key="gs04n_opening_button"):
            try:
                from tenancy_turnover_v1 import tenancy_register
                from section04n_opening_evidence import opening_balance_inventory
                if tenancy_frame is None or period_start is None or period_end is None:
                    raise ValueError("Original tenancy master and statement dates are required")
                register = tenancy_register(tenancy_frame, period_start, period_end)
                st.session_state["gs04n_opening_report"] = opening_balance_inventory(
                    register, root / "opening_balances_v1.json", period_start
                )
            except Exception as exc:
                st.session_state.pop("gs04n_opening_report", None)
                st.error(f"Opening evidence inspection blocked ({type(exc).__name__}): {exc}")
        opening = st.session_state.get("gs04n_opening_report")
        if opening:
            if not opening["source_file_exists"]:
                st.info("Stage 1B opening file not present in app directory. No zero balances assumed.")
            c1, c2, c3 = st.columns(3)
            c1.metric("Stage 1B saved evidence records", opening["source_records"])
            c2.metric("Date-aligned evidence records", opening["date_aligned_evidence"])
            c3.metric("Verified financial postings", 0)
            st.caption(f"Existing Stage 1B audit history: {opening['historical_audit_events']} events")
            st.dataframe(pd.DataFrame(opening["tenancy_evidence"]), hide_index=True, width="stretch")
            if opening["unmatched_tenancy_identifiers"]:
                with st.expander("Saved opening evidence with absent current tenancy identity"):
                    st.dataframe(pd.DataFrame(opening["unmatched_tenancy_identifiers"]),
                                 hide_index=True, width="stretch")
            st.warning(
                "Signed opening evidence is not applied to rent; opening dates, "
                "historical receipts, credits and security-deposit liabilities must "
                "be reconciled before the financial ledger can establish a debt."
            )

    with tab_o:
        st.subheader("04O · Opening-date bridge — Stage 1B to report start")
        st.caption(
            "Preserves 1 September 2025 Stage 1B evidence and separately estimates "
            "rent before the 21 September reporting start using existing daily proration. "
            "No bank receipt is reapplied and no ledger charge, deposit or balance is posted."
        )
        if st.button("Inspect opening-date bridge (NO WRITES)", key="gs04o_bridge_button"):
            try:
                from tenancy_turnover_v1 import tenancy_register
                from section04o_opening_bridge import preview_opening_bridge
                if tenancy_frame is None or period_start is None or period_end is None:
                    raise ValueError("Existing tenancy-history file and statement dates are required")
                register = tenancy_register(tenancy_frame, period_start, period_end)
                st.session_state["gs04o_bridge_report"] = preview_opening_bridge(
                    register, root / "opening_balances_v1.json",
                    period_start, period_end
                )
            except Exception as exc:
                st.session_state.pop("gs04o_bridge_report", None)
                st.error(f"Opening-date bridge blocked ({type(exc).__name__}): {exc}")
        bridge = st.session_state.get("gs04o_bridge_report")
        if bridge:
            c1, c2, c3 = st.columns(3)
            c1.metric("Saved Stage 1B balances", bridge["opening_source_count"])
            c2.metric("Bridge-calculable tenancies", bridge["bridge_calculable_rows"])
            c3.metric("New financial postings", bridge["financial_postings_created"])
            st.caption("Opening evidence dates: " + (", ".join(bridge["opening_dates"]) or "Not supplied")
                       + " | Report starts: " + bridge["report_start"])
            st.metric("Provisional unposted intervening rent (KSh; NOT debt)",
                      f"{bridge['provisional_bridge_rent_ksh']:,.2f}")
            st.dataframe(pd.DataFrame(bridge["rows"]), hide_index=True, width="stretch")
            if bridge["orphan_opening_ids"]:
                st.warning("Some saved opening evidence uses tenancy IDs absent from the current master.")
                st.write(bridge["orphan_opening_ids"])
            st.warning(bridge["warning"])

    with tab_p:
        st.subheader("04P · Historical KCB coverage and overlap — 2023 onward")
        st.caption(
            "Uses the same KCB statement already loaded through Data Upload & Portal Setup. "
            "Compares its original bank movements with the permanent 04K Supabase source "
            "register. No second upload, no repeated tenant identification, no "
            "reclassification, no allocation or financial writes."
        )
        st.info(
            "To extend the history, replace the bank statement in the main sidebar "
            "with the newly obtained KCB export. Return here to compare it with "
            "the records already preserved in the permanent source register."
        )
        st.caption(
            "Confirmed account: KCB 1285399528. The 1 September 2025 Stage 1B "
            "checkpoint and all existing reviews and approved cheque allocations "
            "remain unchanged. Verify the account on every new source statement."
        )
        if st.button("Compare loaded bank statement with preserved records (NO WRITES)",
                     key="gs04p_preview_button"):
            try:
                from section04p_historical_extension import historical_extension_preview
                from section04p_live_bank_baseline import (
                    read_imported_bank_baseline, source_coverage_report,
                )
                if original_bank_frame is None:
                    raise ValueError("Load the KCB bank statement through the main sidebar first")
                existing = read_imported_bank_baseline(
                    st.secrets.get("GS_V1_READONLY_DSN", "")
                )
                report = historical_extension_preview(original_bank_frame, existing)
                coverage = source_coverage_report(report, existing)
                st.session_state["gs04p_preview"] = (report, coverage)
                st.session_state["gs04p_loaded_ids"] = (
                    original_bank_frame["Bank_Row_ID"].astype(str).tolist()
                )
            except Exception as exc:
                st.session_state.pop("gs04p_preview", None)
                st.session_state.pop("gs04p_loaded_ids", None)
                st.error(f"Historical source comparison blocked ({type(exc).__name__}): {exc}")
        report_pair = st.session_state.get("gs04p_preview")
        if report_pair:
            current_ids = (
                original_bank_frame["Bank_Row_ID"].astype(str).tolist()
                if original_bank_frame is not None else []
            )
            if current_ids != st.session_state.get("gs04p_loaded_ids", []):
                st.warning("The loaded statement changed; compare again to refresh.")
            else:
                historical, coverage = report_pair
                st.markdown("**Observed statement date coverage — not a continuity guarantee**")
                st.caption(
                    f"Stored source transactions: {coverage['stored_earliest_date']} "
                    f"through {coverage['stored_latest_date']} "
                    f"({coverage['stored_movement_count']} bank movements). "
                    f"Currently loaded statement: {coverage['new_earliest_date']} "
                    f"through {coverage['new_latest_date']}."
                )
                c1, c2, c3 = st.columns(3)
                c1.metric("New source candidates — not imported",
                          historical["new_candidate_rows"])
                c2.metric("Already preserved — no duplicate import",
                          historical["overlap_exact_unique_rows"])
                c3.metric("Repeated-row identity checks",
                          historical["identity_verification_rows"])
                st.caption(
                    f"Outside 2023-onward scope: {historical['out_of_scope_rows']} | "
                    "New financial postings: 0"
                )
                status = st.selectbox(
                    "Show historical comparison",
                    ["All", "New historical source candidate — NOT imported",
                     "Existing source evidence — no duplicate import",
                     "Identity verification — repeated identical evidence"],
                    key="gs04p_category",
                )
                rows = historical["preview"] if status == "All" else [
                    r for r in historical["preview"] if r["category"] == status
                ]
                _show_table_rows(rows, "No source movements in this comparison category.")
                st.warning(coverage["gap_warning"])
                st.caption(historical["warning"])

    with tab_q:
        st.subheader("04Q · Controlled bank-source extension — review package")
        st.caption(
            "Reuses the main uploaded KCB statement and permanent 04K bank register. "
            "Does not re-identify tenants, re-review cheques, allocate payments or post rent."
        )
        st.warning(
            "This screen generates a proposed SQL import package, but never executes it. "
            "An authorized database operator must independently verify source account, "
            "original file, overlap, schema and proposed movements before execution."
        )
        if st.button("Validate source extension manifest (NO WRITES)", key="gs04q_validate"):
            try:
                from section04p_live_bank_baseline import read_imported_bank_baseline
                from section04q_controlled_extension import build_extension_manifest
                if original_bank_frame is None:
                    raise ValueError("Upload a KCB statement using the main portal sidebar first")
                baseline = read_imported_bank_baseline(
                    st.secrets.get("GS_V1_READONLY_DSN", "")
                )
                manifest = build_extension_manifest(original_bank_frame, baseline)
                st.session_state["gs04q_manifest"] = manifest
                st.session_state["gs04q_ids"] = original_bank_frame["Bank_Row_ID"].astype(str).tolist()
            except Exception as exc:
                st.session_state.pop("gs04q_manifest", None)
                st.session_state.pop("gs04q_ids", None)
                st.error(f"Extension preparation blocked ({type(exc).__name__}): {exc}")
        manifest = st.session_state.get("gs04q_manifest")
        if manifest:
            incoming_ids = (
                original_bank_frame["Bank_Row_ID"].astype(str).tolist()
                if original_bank_frame is not None else []
            )
            if incoming_ids != st.session_state.get("gs04q_ids"):
                st.warning("The uploaded statement has changed. Validate the extension again.")
            else:
                a, b, c = st.columns(3)
                a.metric("Candidate movements — not yet imported", manifest["new_source_rows"])
                b.metric("Previously stored — excluded", manifest["overlap_already_preserved"])
                c.metric("Identity conflicts", manifest["source_identity_conflicts"])
                st.write("Candidate signed bank-movement total (KSh):", manifest["new_source_total_ksh"])
                st.write("Extension manifest fingerprint:", manifest["manifest_sha256"])
                if manifest["new_source_rows"]:
                    st.dataframe(pd.DataFrame(manifest["source_records"]), hide_index=True, width="stretch")
                    st.download_button(
                        "Download 04Q source manifest (JSON — NO WRITES)",
                        data=json.dumps(manifest, ensure_ascii=False, indent=2),
                        file_name="GSIL_04Q_bank_source_extension_manifest.json",
                        mime="application/json", key="gs04q_manifest_download"
                    )
                    from section04q_controlled_extension import build_controlled_sql
                    try:
                        sql_package = build_controlled_sql(manifest)
                    except (ValueError, KeyError, TypeError) as exc:
                        st.error(f"Controlled SQL preparation blocked: {exc}")
                    else:
                        st.download_button(
                            "Download controlled 04Q SQL (NOT EXECUTED)",
                            data=sql_package,
                            file_name="GSIL_04Q_bank_source_extension_REVIEW_ONLY.sql",
                            mime="text/plain", key="gs04q_sql_download"
                        )
                        st.info(
                            "SQL is prepared for independent, separately authorized execution; "
                            "downloading it does not import bank movements. "
                            "A follow-up live verification is required after any import."
                        )
                else:
                    st.success("No new distinct movements to stage; existing source register is unchanged.")
                if st.button("Verify imported 04Q rows against manifest (READ ONLY)",
                             key="gs04q_verify_live"):
                    try:
                        from section04p_live_bank_baseline import read_imported_bank_baseline
                        from section04q_controlled_extension import verify_imported_extension
                        latest = read_imported_bank_baseline(
                            st.secrets.get("GS_V1_READONLY_DSN", "")
                        )
                        result = verify_imported_extension(manifest, latest)
                        st.session_state["gs04q_import_verification"] = result
                    except Exception as exc:
                        st.session_state.pop("gs04q_import_verification", None)
                        st.error(f"04Q live verification failed ({type(exc).__name__}): {exc}")
                confirmation = st.session_state.get("gs04q_import_verification")
                if confirmation:
                    st.write(
                        f"Manifest rows: {confirmation['manifest_rows']} | "
                        f"Verified exact imported movements: {confirmation['verified_exact_rows']} | "
                        f"Missing: {confirmation['missing_rows']}"
                    )
                    if confirmation["all_imported"]:
                        st.success(
                            "All 04Q source movements match the permanent register by exact identity "
                            "and financial fields. This is not rent posting."
                        )
                    else:
                        st.warning(
                            "Import is incomplete or not yet performed. Keep this historical "
                            "extension out of rental balances until independently verified."
                        )
                st.caption(
                    "The 1 September 2025 Stage 1B checkpoint, 131 historical decision events, "
                    "cheque clearance and approved monthly allocations are unaffected."
                )

    with tab_r:
        st.subheader("04R · Consolidated permanent KCB bank register")
        st.caption(
            "Reads every stored bank movement and the preserved historical decision "
            "events directly from Supabase. Classification is by exact bank-row "
            "identity, never by shared bank reference. No new approvals or financial postings."
        )
        if st.button("Refresh permanent register (READ ONLY)", key="gs04r_refresh"):
            try:
                from section04r_consolidated_register import read_04r_register
                st.session_state["gs04r_report"] = read_04r_register(
                    st.secrets.get("GS_V1_READONLY_DSN", "")
                )
            except Exception as exc:
                st.session_state.pop("gs04r_report", None)
                st.error(f"Consolidated register could not be verified ({type(exc).__name__}): {exc}")
        report_r = st.session_state.get("gs04r_report")
        if report_r:
            cols = st.columns(4)
            cols[0].metric("Stored bank movements", report_r["bank_rows"])
            cols[1].metric("Historical decision events", report_r["historical_events"])
            cols[2].metric("Saved reviewed bank rows", report_r["reviewed_rows"])
            cols[3].metric("Unreviewed incoming credits", report_r["unreviewed_credit_rows"])
            st.caption(
                f"Bank account 1285399528 | Observed dates: {report_r['observed_first']} "
                f"to {report_r['observed_last']}. These dates do NOT prove continuous coverage."
            )
            st.write(
                f"Bank credits KSh {report_r['incoming_ksh']:,.2f}; "
                f"debits KSh {report_r['outgoing_ksh']:,.2f}; "
                f"net movement KSh {report_r['net_ksh']:,.2f}. "
                "Net movement is not a verified closing bank balance."
            )
            st.info(
                f"Approved cleared cheques: {report_r['approved_cheque_rows']}; "
                f"Historical-only rows: {report_r['historical_only_rows']}; "
                f"bank debit information: {report_r['debit_info_rows']}; "
                f"review/audit identities not present in this stored bank source: "
                f"{report_r['historical_event_rows_absent']}. "
                "Absent historical rows remain historical evidence, not new rent tasks."
            )
            if report_r["months_without_movements"]:
                st.warning(
                    "No recorded movement for these calendar months between observed "
                    "bounds: " + ", ".join(report_r["months_without_movements"]) +
                    ". Verify actual statement continuity separately."
                )
            st.markdown("**Permanent movements and saved review status**")
            categories = ["All movements", "Reviewed / History",
                          "Approved cheque — history", "Historical evidence — inspect", "No saved review",
                          "Bank debit — information"]
            chosen = st.selectbox("Show stored movement category", categories,
                                  key="gs04r_filter")
            stored_rows = report_r["rows"]
            if chosen != "All movements":
                stored_rows = stored_rows[stored_rows["Register category"] == chosen]
            _show_table_rows(stored_rows.to_dict("records"),
                             "No movements in this stored category.")
            st.warning(
                "Source preservation is not rent posting. Previously approved Mash and "
                "Dreamline cheque-rent allocations remain approved but unposted. "
                "Tenant charges, opening balances and security deposits must be reconciled "
                "before financial balances or arrears are established."
            )

    with tab_s:
        st.subheader("04S · Tenant financial-ledger foundation — existing evidence")
        st.caption(
            "Combines the existing 04M charge estimates, Stage 1B opening evidence and "
            "approved Stage 1H/1I cleared-cheque rent periods. No new payer identification, "
            "review decisions, rent allocations or database writes are performed."
        )
        if st.button("Cross-check preserved tenant ledger evidence (READ ONLY)",
                     key="gs04s_review_button"):
            try:
                from tenancy_turnover_v1 import tenancy_register
                from section04m_charge_evidence_preview import summarize_charge_evidence
                from section04n_opening_evidence import opening_balance_inventory
                from section04i_posting_readiness import cheque_posting_readiness
                from section04_live_database_status import read_cheque_evidence, read_evidence_counts
                from section04s_ledger_foundation import ledger_foundation_review
                if tenancy_frame is None or period_start is None or period_end is None:
                    raise ValueError("Original tenancy master and reporting dates are required")
                register = tenancy_register(tenancy_frame, period_start, period_end)
                charges = summarize_charge_evidence(register, period_start, period_end)
                openings = opening_balance_inventory(
                    register, root / "opening_balances_v1.json", period_start
                )
                dsn = st.secrets.get("GS_V1_READONLY_DSN", "")
                approvals = cheque_posting_readiness(read_cheque_evidence(dsn))
                stored = read_evidence_counts(dsn)["counts"]["tenancies"]
                st.session_state["gs04s_ledger_evidence"] = ledger_foundation_review(
                    charges, openings, approvals, int(stored)
                )
            except Exception as exc:
                st.session_state.pop("gs04s_ledger_evidence", None)
                st.error(f"Ledger foundation blocked ({type(exc).__name__}): {exc}")
        foundation = st.session_state.get("gs04s_ledger_evidence")
        if foundation:
            c1, c2, c3 = st.columns(3)
            c1.metric("Preserved tenant accounts", foundation["tenant_accounts"])
            c2.metric("Approved cheque components — unposted",
                      foundation["approved_cheque_components"])
            c3.metric("Financial postings", foundation["financial_postings_created"])
            st.caption(
                f"Provisional period rent: KSh {foundation['provisional_rent_total_ksh']} "
                f"(NOT established debt). Previously approved cheques: "
                f"KSh {foundation['approved_cheque_total_ksh']} (NOT posted)."
            )
            st.dataframe(pd.DataFrame(foundation["rows"]),
                         hide_index=True, width="stretch")
            st.warning(foundation["warning"])

    with tab_t:
        st.subheader("04T · Monthly tenant financial-ledger reconciliation preview")
        st.caption(
            "Reuses existing monthly rent, Stage 1B opening, 1H/1I cheques "
            "and saved Arrears Payment Reminders receipt splits. No new "
            "rent allocation, invoices or financial posting."
        )
        from datetime import date as _date
        from section04t_accounting_period import STAGE1B_START, accounting_window
        st.info(
            "Ledger accounting starts at the preserved 1 September 2025 Stage 1B "
            "checkpoint, independently of the uploaded KCB statement. "
            "The ledger preview ending date can be selected below; bank uploads "
            "do not change it. This does not verify missing bank coverage."
        )
        accounting_end = st.date_input(
            "Ledger preview through (inclusive; independent of bank statement)",
            value=_date.today(), min_value=STAGE1B_START,
            key="gs04t_accounting_end",
        )
        ledger_start, ledger_end = accounting_window(accounting_end)
        st.caption(
            f"Ledger preview: {ledger_start:%d %b %Y} — {ledger_end:%d %b %Y}. "
            "Stage 1B opening evidence remains dated 1 September 2025."
        )
        if st.button("Prepare monthly tenant ledger preview (NO WRITES)",
                     key="gs04t_monthly_preview_button"):
            try:
                from tenancy_turnover_v1 import tenancy_register
                from section04m_charge_evidence_preview import summarize_charge_evidence
                from section04n_opening_evidence import opening_balance_inventory
                from section04i_posting_readiness import cheque_posting_readiness
                from section04_live_database_status import read_cheque_evidence, read_evidence_counts
                from section04t_monthly_reconciliation import reconcile_monthly_evidence
                if tenancy_frame is None:
                    raise ValueError("Original tenancy history is required")
                # 04T never uses the uploaded bank statement's date bounds.
                register = tenancy_register(tenancy_frame, ledger_start, ledger_end)
                charges = summarize_charge_evidence(register, ledger_start, ledger_end)
                openings = opening_balance_inventory(
                    register, root / "opening_balances_v1.json", STAGE1B_START
                )
                dsn = st.secrets.get("GS_V1_READONLY_DSN", "")
                approvals = cheque_posting_readiness(read_cheque_evidence(dsn))
                count = int(read_evidence_counts(dsn)["counts"]["tenancies"])
                preview = reconcile_monthly_evidence(
                    charges, openings, approvals, count
                )
                # Reuse the original Arrears Payment Reminders split register.
                # The permanent bank source verifies exact row IDs; historical
                # review decisions are never edited or regenerated.
                from receipt_split_v1 import load_splits
                from deposit_reconciliation_v1 import load_records
                from section04p_live_bank_baseline import read_imported_bank_baseline
                from section04u_saved_receipt_evidence import integrate_saved_receipts
                split_path = root / "tenancy_receipt_splits_v1.json"
                saved_splits = load_splits(split_path)
                source_bank = read_imported_bank_baseline(dsn, "1285399528")
                deposit_path = root / "mowlem_deposit_review.local.json"
                # An absent local deposit file is a default template, NOT an
                # owner-verified deposit. Never display defaults as confirmed.
                deposit_doc = load_records(deposit_path) if deposit_path.exists() else None
                all_charge_records = (
                    charges["provisional_eligible_tenancies"]
                    + charges["nonposting_exceptions"]
                )
                all_tenancy_evidence = {
                    str(item["tenancy_id"]): item
                    for item in all_charge_records
                }
                bridge = integrate_saved_receipts(
                    preview["monthly_rows"], saved_splits, source_bank, deposit_doc,
                    tenancy_evidence=all_tenancy_evidence,
                    as_of=ledger_end,
                )
                preview.update(bridge)
                preview["ledger_window_start"] = ledger_start.isoformat()
                preview["ledger_window_end"] = ledger_end.isoformat()
                st.session_state["gs04t_preview_result"] = preview
            except Exception as exc:
                st.session_state.pop("gs04t_preview_result", None)
                st.error(f"Monthly reconciliation preview blocked ({type(exc).__name__}): {exc}")
        result = st.session_state.get("gs04t_preview_result")
        if result and (
            result.get("ledger_window_start") != ledger_start.isoformat()
            or result.get("ledger_window_end") != ledger_end.isoformat()
        ):
            st.info(
                "The ledger accounting end date changed, or this is an older "
                "preview. Use Prepare to refresh the evidence for these dates."
            )
            result = None
        if result:
            st.caption(
                "Accounting period used: "
                f"{result['ledger_window_start']} through "
                f"{result['ledger_window_end']}. "
                "Not determined by the uploaded KCB statement."
            )
            c1, c2, c3 = st.columns(3)
            c1.metric("Preserved tenant accounts", result["tenant_accounts"])
            c2.metric("Monthly rent evidence rows", result["monthly_preview_rows"])
            c3.metric("Financial postings", result["new_financial_postings"])
            st.caption(
                f"Original provisional rent: KSh {result['original_provisional_rent_ksh']} "
                f"(NOT debt). Four existing approved cheque components: "
                f"KSh {result['approved_cheque_total_ksh']} (NOT posted)."
            )
            st.dataframe(pd.DataFrame(result["monthly_rows"]), hide_index=True,
                         width="stretch")
            st.markdown("**Future tenancies — saved deposits and payments before rent starts**")
            st.caption(
                "Future lease dates do not erase historical bank receipts. "
                "Rent is zero until the lease starts; saved security deposits "
                "and advance payments are shown without reassignment or posting."
            )
            if result.get("future_tenancy_evidence"):
                st.dataframe(pd.DataFrame(result["future_tenancy_evidence"]),
                             hide_index=True, width="stretch")
            else:
                st.info("No future tenancies in the preserved tenancy history for this date.")
            st.markdown("**Saved receipts — consolidated earlier decisions**")
            st.caption(
                "One row per already-saved bank receipt, showing the original "
                "current-rent, advance-rent and refundable-deposit split. "
                "A potential bank match remains unverified until exact source "
                "identity is established. No fresh allocation or posting."
            )
            if result.get("saved_receipt_register"):
                receipt_view = pd.DataFrame(result["saved_receipt_register"])
                st.dataframe(receipt_view, hide_index=True, width="stretch")
            else:
                st.info("No saved receipt splits found in the existing review register.")
            st.markdown("**Previously reviewed receipt splits — not new allocations**")
            st.caption(
                "Saved from Arrears Payment Reminders. Current rent, advance rent "
                "and refundable security deposits remain distinct. Nothing is posted."
            )
            c_split, c_verified = st.columns(2)
            c_split.metric("Saved split bank receipts", result["saved_split_receipt_count"])
            c_verified.metric("Exact-source verified split components",
                              result["matched_split_components"])
            if result["receipt_split_evidence"]:
                with st.expander("Inspect previously approved split components", expanded=False):
                    st.dataframe(pd.DataFrame(result["receipt_split_evidence"]),
                                 hide_index=True, width="stretch")
            if result.get("receipt_component_status"):
                with st.expander("Saved payment status by component — evidence only"):
                    st.dataframe(pd.DataFrame(result["receipt_component_status"]),
                                 hide_index=True, width="stretch")
            if result["receipt_split_exceptions"]:
                status_rows = result.get("receipt_component_status", [])
                missing_bank_rows = {
                    x["Bank row ID"] for x in status_rows
                    if not x["Bank source matched"]
                }
                st.warning(
                    f'{len(missing_bank_rows)} saved receipt(s) lack an exact '
                    "bank-source match. Other entries below may be valid deposits "
                    "or advance rents that do not belong in a single month. "
                    "Previously saved decisions are preserved; no new review is "
                    "requested and nothing is posted."
                )
                with st.expander("Preserved evidence outside monthly charges / source pending"):
                    st.dataframe(pd.DataFrame(result["receipt_split_exceptions"]),
                                 hide_index=True, width="stretch")
            missing_diagnostics = result.get("absent_source_diagnostics", [])
            if missing_diagnostics:
                st.markdown("**Saved receipt IDs absent from the permanent bank register**")
                st.caption(
                    "Read-only comparison using the saved bank reference and amount, "
                    "plus the date when it is available. Missing dates are shown "
                    "as weaker diagnostic evidence, not inferred dates. "
                    "A candidate is NOT an identity match or permission to post. "
                    "No saved splits, tenancy identities or bank rows are changed."
                )
                diagnostic_summary = [
                    {key: val for key, val in entry.items() if key != "Candidate rows"}
                    for entry in missing_diagnostics
                ]
                st.dataframe(pd.DataFrame(diagnostic_summary),
                             hide_index=True, width="stretch")
                candidates = [
                    {"Saved bank row ID": entry["Saved bank row ID"], **candidate,
                     "Verification": "CANDIDATE ONLY — identity not established"}
                    for entry in missing_diagnostics
                    for candidate in entry["Candidate rows"]
                ]
                if candidates:
                    with st.expander("Inspect possible bank-row candidates (NOT verified)"):
                        st.dataframe(pd.DataFrame(candidates),
                                     hide_index=True, width="stretch")
                else:
                    st.info("No matching reference/amount candidates in the "
                            "currently preserved source rows. Saved receipt decisions "
                            "remain available for comparison with future bank statements.")
            if missing_diagnostics:
                from section04v_receipt_identity_reconciliation import assess_receipt_identities
                identity_review = assess_receipt_identities(
                    missing_diagnostics, result.get("saved_receipt_register", [])
                )
                st.markdown("**04V · Saved-receipt cross-export identity reconciliation (READ ONLY)**")
                st.caption(
                    "Shows old and permanent bank row IDs side by side, the original "
                    "tenant/receipt evidence and any conflicting metadata. Even one "
                    "date/reference/amount candidate is NOT a durable identity "
                    "link: original KCB statement provenance still requires "
                    "independent verification. No saved decisions or source IDs "
                    "are changed."
                )
                v1, v2, v3 = st.columns(3)
                v1.metric("Unique metadata candidates", identity_review["unique_metadata_candidates"])
                v2.metric("Identity cases held", identity_review["held_cases"])
                v3.metric("Permanent links created", identity_review["durable_links_created"])
                st.dataframe(pd.DataFrame(identity_review["rows"]),
                             hide_index=True, width="stretch")
                st.info(
                    "Identity links remain pending original-export verification. "
                    "This report neither authorizes a bank-row alias nor posts rent."
                )
            st.markdown("**Mowlem Unit 10 and Unit 13 — saved deposit evidence**")
            if result["owner_deposit_evidence"]:
                st.dataframe(pd.DataFrame(result["owner_deposit_evidence"]),
                             hide_index=True, width="stretch")
                st.caption(
                    "Unit-level deposit attestations are shown separately; they "
                    "are not added to monthly rent, split receipt totals or arrears."
                )
            else:
                st.info("No saved Mowlem deposit review file found. No owner deposit "
                        "confirmation is inferred from the default template.")
            if result["charge_exception_tenancies"]:
                st.warning(
                    f"{result['charge_exception_tenancies']} tenancy charge-evidence "
                    "exceptions are excluded from the monthly charge preview."
                )
            if result["rounding_disclosures"]:
                with st.expander("Original 04M versus per-month rounding disclosures"):
                    st.dataframe(pd.DataFrame(result["rounding_disclosures"]),
                                 hide_index=True, width="stretch")
            if result["outside_preview_approved_periods"]:
                st.warning(
                    "Some previously approved cheque periods fall outside this report "
                    "window. They remain saved and approved, not deleted or reapplied."
                )
                st.dataframe(pd.DataFrame(result["outside_preview_approved_periods"]),
                             hide_index=True, width="stretch")
            st.markdown("**Evidence still required before a financial ledger can post**")
            for issue in result["missing_financial_evidence"]:
                st.write("• " + issue)
            st.warning(
                "This is an evidence-only monthly preview. No confirmed tenant arrears, "
                "deposit liability, opening debt or ledger posting has been established."
            )
