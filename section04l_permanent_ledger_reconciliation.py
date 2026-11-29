"""Section 04L: read-only exact-source historical reconciliation and ledger gaps.

No bank reference inference, decision writes, rental charges or payments.
The historical ledger is distinct from the 04K source movement register.
"""
from section04_live_database_status import read_evidence_counts
from supabase_compare_v1_readonly import (
    SCHEMA, EXPECTED_ROLE, PROJECT_REF, POOLER_HOST, DIRECT_HOST
)

GROUP_SQL = f"""
select s.source_kind, count(*) as historical_events,
       count(*) filter(where b.id is not null) as exact_row_events,
       count(*) filter(where b.id is null) as unmatched_events
from "{SCHEMA}"."reconciliation_decision_events" e
join "{SCHEMA}"."reconciliation_evidence_sources" s on s.id=e.source_id
left join "{SCHEMA}"."bank_movements" b
 on b.bank_account_key=%s and b.bank_statement_row_id=e.historical_bank_row_id
group by s.source_kind order by s.source_kind
"""

DETAIL_SQL = f"""
select s.source_kind,e.id,e.source_event_index,e.historical_bank_row_id,
       e.bank_reference,e.decision_class,e.tenancy_id_as_reviewed,
       case when e.historical_bank_row_id is null then 'No original bank row ID'
            else 'Bank row absent from imported statement' end as reason,
       e.decision_payload->>'successful_credit_row_id' as successful_credit_row_id
from "{SCHEMA}"."reconciliation_decision_events" e
join "{SCHEMA}"."reconciliation_evidence_sources" s on s.id=e.source_id
left join "{SCHEMA}"."bank_movements" b
 on b.bank_account_key=%s and b.bank_statement_row_id=e.historical_bank_row_id
where b.id is null
order by s.source_kind,e.source_event_index,e.id
"""

CHEQUE_SQL = f"""
select e.id, e.decision_payload->>'cheque_number',
       e.decision_payload->>'successful_credit_row_id',
       e.decision_payload->>'amount_ksh',
       e.posting_state,
       b.id,
       b.bank_reference,b.transaction_date,b.amount
from "{SCHEMA}"."reconciliation_decision_events" e
join "{SCHEMA}"."reconciliation_evidence_sources" s on s.id=e.source_id
left join "{SCHEMA}"."bank_movements" b
 on b.bank_account_key=%s and b.bank_statement_row_id=e.decision_payload->>'successful_credit_row_id'
where s.source_kind='cheque_allocation'
order by e.id
"""

# Group audit/review/split evidence by the exact historical source row. This is
# strictly an explanatory read-only view: absence is not a new review task.
HISTORY_GROUP_SQL = f"""
with absent as (
 select s.source_kind,e.id as event_id,e.historical_bank_row_id,
        e.bank_reference,e.decision_class,e.tenancy_id_as_reviewed,
        e.reason
 from "{SCHEMA}"."reconciliation_decision_events" e
 join "{SCHEMA}"."reconciliation_evidence_sources" s on s.id=e.source_id
 left join "{SCHEMA}"."bank_movements" b
   on b.bank_account_key=%s and b.bank_statement_row_id=e.historical_bank_row_id
 where b.id is null
)
select historical_bank_row_id,
       count(*) as event_count,
       count(*) filter(where source_kind='current_individual_review') as current_reviews,
       count(*) filter(where source_kind='current_receipt_split') as current_splits,
       count(*) filter(where source_kind='individual_review_audit') as historical_audits,
       string_agg(distinct source_kind, ', ' order by source_kind) as evidence_layers,
       string_agg(distinct nullif(bank_reference,''), ', ') as bank_references,
       string_agg(distinct nullif(decision_class,''), ', ') as historical_decision_classes,
       string_agg(distinct nullif(reason,''), ' | ') as stored_reasons
from absent where historical_bank_row_id is not null
group by historical_bank_row_id order by historical_bank_row_id
"""

LEDGER_SQL = f"""
select (select count(*) from "{SCHEMA}"."allocation_reviews"),
       (select count(*) from "{SCHEMA}"."reconciliation_movement_links"),
       (select count(*) from "{SCHEMA}"."tenancies"),
       (select count(*) from "{SCHEMA}"."bank_movements")
"""


def summarize_linkage(rows, missing, cheques, ledger_counts, historical_groups=None):
    """Strictly interpret event-level evidence, never count it as posted payments."""
    historical = sum(int(r["historical_events"]) for r in rows)
    exact = sum(int(r["exact_row_events"]) for r in rows)
    unmatched = sum(int(r["unmatched_events"]) for r in rows)
    if historical != 131 or exact + unmatched != historical or len(missing) != unmatched:
        raise ValueError("Historical reconciliation event counts changed")
    if len(cheques) != 2:
        raise ValueError("Expected two historically approved cleared cheques")
    values = {}
    for item in cheques:
        number = str(item["cheque"])
        if number in values or not item["cleared_movement_id"]:
            raise ValueError("Missing or duplicate successful cheque bank movement")
        if item["posting_state"] != "approved_ledger_pending":
            raise ValueError("Previously approved cheque posting state changed")
        if (str(item["successful_amount"]) != str(item["bank_amount"])
                or item["cleared_reference"] != {"4525": "FT25315X5FFZ",
                                                  "4680": "FT25315DRWFX"}.get(number)
                or item["cleared_date"] != "2025-11-11"):
            raise ValueError("Successful cheque credit evidence differs from original approval")
        values[number] = item
    if set(values) != {"4525", "4680"}:
        raise ValueError("Historical cheque identifiers changed")
    if ledger_counts["bank_movements"] != 455 or ledger_counts["tenant_accounts"] != 27:
        raise ValueError("Source ledger counts differ from verified 04K import")
    if historical_groups is not None:
        ids = {x["historical_bank_row_id"] for x in historical_groups}
        source_ids = {x["historical_bank_row_id"] for x in missing
                      if x["historical_bank_row_id"] is not None}
        if len(ids) != len(historical_groups) or ids != source_ids:
            raise ValueError("Consolidated historical rows do not match unmatched evidence")
        if sum(int(x["event_count"]) for x in historical_groups) != sum(
                x["historical_bank_row_id"] is not None for x in missing):
            raise ValueError("Historical consolidated event count differs")
    return {
        "historical_source_cases": historical_groups,
        "distinct_absent_bank_rows": len(historical_groups) if historical_groups is not None else None,
        "reference_only_history_events": sum(x["historical_bank_row_id"] is None for x in missing),
        "historical_events": historical,
        "exact_source_row_events": exact,
        "unmatched_historical_events": unmatched,
        "source_kinds": rows,
        "unmatched": missing,
        "cleared_cheques": cheques,
        "ledger": ledger_counts,
        "financial_ledger_status": "NOT ESTABLISHED — NO RENT POSTED",
        "identity_matches_are_postings": False,
    }


def read_04l_reconciliation(dsn, account_key="1285399528"):
    """Use only verified restricted database reader, not a privileged session."""
    if not dsn:
        raise ValueError("Restricted read-only Supabase connection is not configured")
    if account_key != "1285399528":
        raise ValueError("Unexpected bank account")
    import psycopg2
    parsed = psycopg2.extensions.parse_dsn(dsn)
    host, username = parsed.get("host"), parsed.get("user")
    if not ((host == POOLER_HOST and username == f"{EXPECTED_ROLE}.{PROJECT_REF}")
            or (host == DIRECT_HOST and username == EXPECTED_ROLE)):
        raise PermissionError("Unexpected database connection user or host")
    with psycopg2.connect(dsn=dsn, sslmode="require", connect_timeout=8,
                          options="-c statement_timeout=10000") as conn:
        conn.set_session(readonly=True, autocommit=False)
        with conn.cursor() as cur:
            cur.execute("select current_user,current_database()")
            if cur.fetchone() != (EXPECTED_ROLE, "postgres"):
                raise PermissionError("Unexpected database role")
            cur.execute(GROUP_SQL, (account_key,))
            grouped = [
                {"source_kind": a, "historical_events": int(b),
                 "exact_row_events": int(c), "unmatched_events": int(d)}
                for a,b,c,d in cur.fetchall()
            ]
            cur.execute(DETAIL_SQL, (account_key,))
            missing = [
                {"source_kind": a, "event_id": b, "source_event_index": c,
                 "historical_bank_row_id": d, "bank_reference": e,
                 "decision_class": f, "tenancy_id_as_reviewed": g,
                 "reason": h, "successful_credit_row_id": i}
                for a,b,c,d,e,f,g,h,i in cur.fetchall()
            ]
            cur.execute(HISTORY_GROUP_SQL, (account_key,))
            history_groups = [
                {"historical_bank_row_id": row[0], "event_count": int(row[1]),
                 "current_reviews": int(row[2]), "current_splits": int(row[3]),
                 "historical_audits": int(row[4]), "evidence_layers": row[5],
                 "bank_references": row[6], "historical_decision_classes": row[7],
                 "stored_reasons": row[8]}
                for row in cur.fetchall()
            ]
            cur.execute(CHEQUE_SQL, (account_key,))
            cheques = [
                {"event_id": a, "cheque": b, "successful_credit_row_id": c,
                 "successful_amount": d, "posting_state": e,
                 "cleared_movement_id": f, "cleared_reference": g,
                 "cleared_date": h.isoformat() if h else None,
                 "bank_amount": str(i) if i is not None else None}
                for a,b,c,d,e,f,g,h,i in cur.fetchall()
            ]
            cur.execute(LEDGER_SQL)
            allocations, links, tenants, movements = cur.fetchone()
    return summarize_linkage(grouped, missing, cheques, {
        "allocation_reviews": allocations, "movement_links": links,
        "tenant_accounts": tenants, "bank_movements": movements
    }, historical_groups=history_groups)
