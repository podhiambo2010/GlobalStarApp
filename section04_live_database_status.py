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


def read_review_evidence(dsn):
    """Only current decision snapshots and bank-reference audit hints.

    Keeps historical audit information separate from the latest review state.
    Read-only under the existing restricted database role.
    """
    if not dsn:
        raise ValueError("Restricted reader connection is not configured")
    import psycopg2
    parsed = psycopg2.extensions.parse_dsn(dsn)
    host, username = parsed.get("host"), parsed.get("user")
    if not ((host == POOLER_HOST and username == f"{EXPECTED_ROLE}.{PROJECT_REF}")
            or (host == DIRECT_HOST and username == EXPECTED_ROLE)):
        raise PermissionError("Only the established restricted reader is allowed")
    with psycopg2.connect(dsn=dsn, sslmode="require", connect_timeout=8,
                          options="-c statement_timeout=8000") as conn:
        conn.set_session(readonly=True, autocommit=False)
        with conn.cursor() as cur:
            cur.execute("select current_user,current_database()")
            if cur.fetchone() != (EXPECTED_ROLE, "postgres"):
                raise PermissionError("Unexpected database identity")
            cur.execute(f"""
                select s.source_kind,e.historical_bank_row_id,e.bank_reference,
                       e.decision_class,e.tenancy_id_as_reviewed,e.reason
                from "{SCHEMA}"."reconciliation_decision_events" e
                join "{SCHEMA}"."reconciliation_evidence_sources" s on s.id=e.source_id
                where s.import_state='verified'
                  and s.source_kind in (
                    'current_individual_review', 'current_receipt_split',
                    'individual_review_audit', 'legacy_reference_ignored'
                  )
                order by s.source_kind,e.source_event_index,e.source_record_key
            """)
            records = [{
                "source_kind": row[0],
                "historical_bank_row_id": row[1],
                "bank_reference": row[2],
                "decision_class": row[3],
                "tenancy_id_as_reviewed": row[4],
                "reason": row[5],
            } for row in cur.fetchall()]
    # The imported current review snapshots are unique per bank-row identity.
    return records


def read_cheque_evidence(dsn):
    """Fetch approved cheque evidence without changing or posting it."""
    if not dsn:
        raise ValueError("Restricted reader connection is not configured")
    import psycopg2
    parsed = psycopg2.extensions.parse_dsn(dsn)
    host, username = parsed.get("host"), parsed.get("user")
    if not ((host == POOLER_HOST and username == f"{EXPECTED_ROLE}.{PROJECT_REF}")
            or (host == DIRECT_HOST and username == EXPECTED_ROLE)):
        raise PermissionError("Only the established restricted reader is allowed")
    with psycopg2.connect(dsn=dsn, sslmode="require", connect_timeout=8,
                          options="-c statement_timeout=8000") as conn:
        conn.set_session(readonly=True, autocommit=False)
        with conn.cursor() as cur:
            cur.execute("select current_user,current_database()")
            if cur.fetchone() != (EXPECTED_ROLE, "postgres"):
                raise PermissionError("Unexpected database identity")
            cur.execute(f"""
                select s.source_kind,e.source_record_key,e.source_event_index,
                       e.posting_state,e.decision_payload
                from "{SCHEMA}"."reconciliation_decision_events" e
                join "{SCHEMA}"."reconciliation_evidence_sources" s on s.id=e.source_id
                where s.import_state='verified'
                  and s.source_kind in ('cheque_clearance','cheque_allocation')
                order by s.source_kind,e.source_event_index
            """)
            rows = cur.fetchall()
    return [
        {"source_kind": r[0], "source_record_key": r[1],
         "source_event_index": int(r[2]), "posting_state": r[3],
         "decision_payload": r[4]}
        for r in rows
    ]
