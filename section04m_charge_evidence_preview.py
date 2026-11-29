"""04M read-only rent-charge evidence preview from existing tenancy history.

Uses original tenancy_turnover_v1.tenancy_register calculation and its reported
proration convention. Does not create invoices, opening balances or rent postings.
"""
import pandas as pd


def summarize_charge_evidence(register, period_start, period_end):
    required = {
        "Tenancy_ID", "Shop #", "Tenant Name", "Tenancy_Status",
        "Lease_Date_Parsed", "End_Actual", "Rent_Rate", "Expected_Rent",
        "Review_Required", "Period_Start", "Period_End",
    }
    missing = required - set(register.columns)
    if missing:
        raise ValueError(f"Original tenancy-register fields missing: {sorted(missing)}")
    if register["Tenancy_ID"].isna().any() or register["Tenancy_ID"].duplicated().any():
        raise ValueError("Duplicate or absent established tenancy identity")
    rows, exceptions = [], []
    for _, r in register.iterrows():
        status = str(r["Tenancy_Status"]).strip().lower()
        future = (pd.notna(r["Lease_Date_Parsed"])
                  and pd.Timestamp(r["Lease_Date_Parsed"]).normalize()
                  > pd.Timestamp(period_end).normalize())
        if status == "vacancy":
            continue
        base = {
            "tenancy_id": str(r["Tenancy_ID"]),
            "unit": str(int(r["Shop #"])) if pd.notna(r["Shop #"]) else None,
            "tenant": str(r["Tenant Name"]),
            "source_status": status,
            "monthly_rate_ksh": round(float(r["Rent_Rate"]), 2),
            "lease_start": str(r["Lease_Date_Parsed"].date()) if pd.notna(r["Lease_Date_Parsed"]) else None,
            "actual_departure": str(r["End_Actual"].date()) if pd.notna(r["End_Actual"]) else None,
            "provisional_period_rent_ksh": round(float(r["Expected_Rent"]), 2),
            "period_start": str(pd.Timestamp(period_start).date()),
            "period_end": str(pd.Timestamp(period_end).date()),
            "posted": False,
            "opening_balance_verified": False,
            "security_deposit_verified": False,
        }
        if bool(r["Review_Required"]) or pd.isna(r["Rent_Rate"]) or float(r["Rent_Rate"]) <= 0:
            base["evidence_issue"] = "Tenancy history requires review or monthly rate is absent"
            exceptions.append(base)
        elif future:
            base["evidence_issue"] = "Future lease — zero rent for inspected period"
            base["provisional_period_rent_ksh"] = 0.0
            exceptions.append(base)
        else:
            rows.append(base)
    return {
        "provisional_eligible_tenancies": rows,
        "nonposting_exceptions": exceptions,
        "historical_vacancies_excluded": int(register["Tenancy_Status"].eq("vacancy").sum()),
        "total_provisional_rent_ksh": round(sum(x["provisional_period_rent_ksh"] for x in rows), 2),
        "calculation_rule": "Original tenancy_turnover_v1 daily calendar-month proration; not an approved charge schedule",
        "verified_opening_balances": 0,
        "verified_deposit_liabilities": 0,
        "financial_postings_created": 0,
    }
