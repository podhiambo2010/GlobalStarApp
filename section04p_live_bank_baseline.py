"""Read-only, account-scoped 04P bank-source comparison.

The application startup upload is the only statement input. The saved bank
movements are the comparison baseline; never reinterpret decisions or post rent.
"""
import pandas as pd
from section04_live_database_status import SCHEMA, EXPECTED_ROLE, PROJECT_REF, POOLER_HOST, DIRECT_HOST

ACCOUNT = "1285399528"


def read_imported_bank_baseline(dsn, account_key=ACCOUNT):
    if not dsn:
        raise ValueError("Restricted read-only database connection is not configured")
    if account_key != ACCOUNT:
        raise ValueError("Unexpected bank account for historical comparison")
    import psycopg2
    parsed = psycopg2.extensions.parse_dsn(dsn)
    host, username = parsed.get("host"), parsed.get("user")
    if not ((host == POOLER_HOST and username == f"{EXPECTED_ROLE}.{PROJECT_REF}")
            or (host == DIRECT_HOST and username == EXPECTED_ROLE)):
        raise PermissionError("Only GlobalStarApp's restricted reader is allowed")
    with psycopg2.connect(dsn=dsn, sslmode="require", connect_timeout=8,
                          options="-c statement_timeout=10000") as conn:
        conn.set_session(readonly=True, autocommit=False)
        with conn.cursor() as cur:
            cur.execute("select current_user,current_database()")
            if cur.fetchone() != (EXPECTED_ROLE, "postgres"):
                raise PermissionError("Unexpected database identity")
            cur.execute(f'''
                select transaction_date, description, bank_reference, amount,
                       bank_statement_row_id
                from "{SCHEMA}"."bank_movements"
                where bank_account_key=%s
                order by transaction_date,bank_statement_row_id
            ''', (account_key,))
            rows = cur.fetchall()
    if not rows:
        raise ValueError("No preserved bank movements found; import/verify 04K first")
    if len(rows) != len({str(row[4]) for row in rows}):
        raise ValueError("Repeated stored bank row IDs require investigation")
    return pd.DataFrame([{
        "Transaction Date": row[0],
        "Transaction Details": row[1],
        "Ref_Clean": row[2] or "",
        "amount": row[3],
        "Bank_Row_ID": row[4],
    } for row in rows])


def source_coverage_report(preview, stored_frame):
    """Coverage describes observed transaction dates, not proved continuity."""
    from section04p_historical_extension import extract_bank_movements
    movements = extract_bank_movements(stored_frame)
    dates = [r["date"] for r in movements]
    return {
        "stored_movement_count": len(movements),
        "stored_earliest_date": min(dates),
        "stored_latest_date": max(dates),
        "new_earliest_date": preview["statement_earliest_date"],
        "new_latest_date": preview["statement_latest_date"],
        "complete_from_2023_verified": False,
        "gap_warning": (
            "These are observed transaction-date bounds, not proof of continuous "
            "statement coverage. Confirm original statement periods and opening/closing "
            "balances before treating 2023 onward as complete."
        ),
    }
