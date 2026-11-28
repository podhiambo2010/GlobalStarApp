"""04H: read-only, five-case operational exception view from prior 04G output.

Do not rematch 157 identified receipts, mark exclusions, or post rent.
"""
import pandas as pd


FOCUS = ("Needs manual review", "Needs identity verification", "Outside existing arrears credit set")


def pending_case_review(existing_results, processed_bank):
    if not isinstance(existing_results, pd.DataFrame) or not isinstance(processed_bank, pd.DataFrame):
        raise ValueError("Expected prior 04G results and processed bank data")
    required = {"Bank_Row_ID", "Transaction Date", "Transaction Details", "Money In Num",
                "Ref_Clean", "Arrears review classification", "Original allocation status",
                "Existing tenancy ID", "Existing tenant", "Existing evidence / next action"}
    if not required.issubset(existing_results.columns):
        raise ValueError("Prior 04G classifications are missing")
    if "Bank_Row_ID" not in processed_bank.columns or "Valid_Credit" not in processed_bank.columns:
        raise ValueError("Original arrears bank validity evidence is unavailable")
    if existing_results["Bank_Row_ID"].duplicated().any() or processed_bank["Bank_Row_ID"].duplicated().any():
        raise ValueError("Duplicate bank row identities require verification")
    current = processed_bank.set_index("Bank_Row_ID", drop=False)
    focus = existing_results[existing_results["Arrears review classification"].isin(FOCUS)].copy()
    cases = []
    for _, row in focus.iterrows():
        rid = str(row["Bank_Row_ID"])
        classification = str(row["Arrears review classification"])
        if rid not in current.index:
            validity = "Removed before validity evaluation / historical filter"
            next_step = "Check existing reference exclusions and narrative filters; do not restore or assign automatically"
        else:
            val = current.loc[rid]["Valid_Credit"]
            if pd.isna(val):
                validity = "Unknown in existing bank parser"
            else:
                validity = "Valid under existing bank parser" if bool(val) else "Invalid under existing bank parser"
            next_step = ("Inspect same-reference and amount reversal evidence; do not restore or assign automatically"
                         if not bool(val) else "Check reporting period and the existing arrears eligibility rule")
        if classification == "Needs manual review":
            next_step = "Open existing Arrears Payment Reminders review and check the stored pending classification"
        elif classification == "Needs identity verification":
            next_step = "Resolve the stale tenancy identifier using tenancy-history evidence, not name matching"
        cases.append({
            "Case type": classification,
            "Transaction date": row["Transaction Date"],
            "Bank particulars": row["Transaction Details"],
            "Money in (KSh)": row["Money In Num"],
            "Bank reference": row["Ref_Clean"],
            "Bank row ID": rid,
            "Earlier review status": row["Original allocation status"],
            "Earlier tenancy ID": row["Existing tenancy ID"],
            "Earlier tenant": row["Existing tenant"],
            "Bank validity evidence": validity,
            "Next evidence check": next_step,
            "Decision": "UNRESOLVED — NO WRITES",
        })
    return pd.DataFrame(cases, columns=[
        "Case type", "Transaction date", "Bank particulars", "Money in (KSh)",
        "Bank reference", "Bank row ID", "Earlier review status",
        "Earlier tenancy ID", "Earlier tenant", "Bank validity evidence",
        "Next evidence check", "Decision",
    ])
