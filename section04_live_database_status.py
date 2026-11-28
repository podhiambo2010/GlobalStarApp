"""Read-only Section 04C/04D reconciliation evidence counts for Streamlit.

Uses the already configured GS_V1_READONLY_DSN; never logs credentials,
modifies Supabase, resolves unmatched bank rows, or posts ledger entries.
"""
from supabase_compare_v1_readonly import (
    SCHEMA, EXPECTED_ROLE, PROJECT_REF, POOLER_HOST, DIRECT_HOST
)

TABLES = ("reconciliation_evidence_sources",
          "reconciliation_decision_events",
          "reconciliation_movement_links",
          "bank_movements", "allocation_reviews", "tenancies")


def read_evidence_counts(dsn):
    if not dsn:
        raise ValueError("Restricted reader connection has not been configured")
    import psycopg2
    parsed = psycopg2.extensions.parse_dsn(dsn)
    host, username = parsed.get("host"), parsed.get("user")
    if not ((host == POOLER_HOST and username == f"{EXPECTED_ROLE}.{PROJECT_REF}")
            or (host == DIRECT_HOST and username == EXPECTED_ROLE)):
        raise PermissionError("Only the established GlobalStarApp restricted reader is permitted")
    with psycopg2.connect(dsn=dsn, sslmode="require", connect_timeout=8,
                          options="-c statement_timeout=8000") as conn:
        conn.set_session(readonly=True, autocommit=False)
        with conn.cursor() as cur:
            cur.execute("select current_user,current_database()")
            if cur.fetchone() != (EXPECTED_ROLE, "postgres"):
                raise PermissionError("Unexpected database login; status not read")
            counts = {}
            for table in TABLES:
                cur.execute(f'select count(*) from "{SCHEMA}"."{table}"')
                counts[table] = int(cur.fetchone()[0])
            cur.execute(f"""
                select source_kind, record_count, sha256, import_state
                from "{SCHEMA}"."reconciliation_evidence_sources"
                order by source_kind
            """)
            sources = [{"source_kind": r[0], "record_count": int(r[1]),
                        "sha256": r[2], "import_state": r[3]} for r in cur.fetchall()]
            cur.execute(f"""
                select decision_class, posting_state, count(*)
                from "{SCHEMA}"."reconciliation_decision_events"
                group by decision_class, posting_state order by 1,2
            """)
            classifications = [{"decision_class": r[0], "posting_state": r[1],
                                "records": int(r[2])} for r in cur.fetchall()]
    if counts["reconciliation_decision_events"] != sum(s["record_count"] for s in sources):
        raise ValueError("Database source counts disagree with decision rows")
    return {"counts": counts, "sources": sources, "classifications": classifications}
