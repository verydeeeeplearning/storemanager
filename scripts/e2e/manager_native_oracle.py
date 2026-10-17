"""Read-only native browser oracle; no source/run/receipt/Case fabrication."""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.dev.run_local_dev_api import DEV_STORE_ID, DEV_TENANT_ID  # noqa: E402
from src.domain.interfaces.ports import RuntimeIdentity, TenantScope  # noqa: E402
from src.infrastructure.agents.middleware.manager_privacy import (  # noqa: E402
    sanitize_manager_text_data,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope  # noqa: E402
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources  # noqa: E402


def native_work(conn: Any, case_id: str) -> dict[str, Any]:
    scope = (DEV_TENANT_ID, DEV_STORE_ID, case_id)
    case = conn.execute(
        "SELECT case_id,lifecycle,version,source_ref,owner_kind FROM manager_cases "
        "WHERE tenant_id=%s AND store_id=%s AND case_id=%s",
        scope,
    ).fetchone()
    commitments = conn.execute(
        "SELECT commitment_id,status,due_at,purpose,reason_code FROM agent_wakeup_commitments "
        "WHERE tenant_id=%s AND store_id=%s AND subject_kind='manager_case' AND subject_id=%s "
        "ORDER BY created_at,commitment_id",
        scope,
    ).fetchall()
    runs = conn.execute(
        "SELECT r.run_id,r.status,w.kind,b.business_date FROM agent_manager_case_run_bindings b "
        "JOIN graph_runs r ON r.tenant_id=b.tenant_id AND r.run_id=b.run_id "
        "JOIN agent_manager_wakeups w ON w.tenant_id=b.tenant_id AND w.run_id=b.run_id "
        "WHERE b.tenant_id=%s AND b.store_id=%s AND b.case_id=%s ORDER BY r.created_at,r.run_id",
        scope,
    ).fetchall()
    receipts = conn.execute(
        "SELECT receipt_id,run_id,action,before_version,after_version,terminal,result_ref "
        "FROM agent_manager_case_tool_receipts WHERE tenant_id=%s AND store_id=%s AND case_id=%s "
        "ORDER BY created_at,receipt_id",
        scope,
    ).fetchall()
    contract = conn.execute(
        "SELECT (payload->'reviewed_payload'->'completion_contract'->>"
        "'human_attestation_required')::boolean AS required "
        "FROM agent_accepted_intent_snapshots WHERE tenant_id=%s AND store_id=%s AND case_id=%s "
        "AND producer_kind='agent'",
        scope,
    ).fetchone()
    confirmations = conn.execute(
        "SELECT count(*) AS count FROM agent_manager_human_attestations "
        "WHERE tenant_id=%s AND store_id=%s AND case_id=%s",
        scope,
    ).fetchone()
    return {
        "case": case,
        "commitments": commitments,
        "runs": runs,
        "tool_receipts": receipts,
        "human_confirmation_required": contract["required"] if contract else None,
        "human_confirmation_count": confirmations["count"],
    }


def native_margin(conn: Any, case_id: str, day: str) -> dict[str, Any]:
    """Match real read audit refs to bound source runs and compute current finance coverage."""
    work = native_work(conn, case_id)
    cur = conn.cursor()
    cur.execute(
        "SELECT s.accepted_by,r.runtime_identity FROM agent_accepted_intent_snapshots s "
        "JOIN graph_runs r ON r.tenant_id=s.tenant_id AND r.run_id=s.producer_run_id "
        "WHERE s.tenant_id=%s AND s.store_id=%s AND s.case_id=%s AND s.producer_kind='agent'",
        (DEV_TENANT_ID, DEV_STORE_ID, case_id),
    )
    origin = cur.fetchone()
    if origin is None:
        raise RuntimeError("native browser oracle requires the real accepted producer")
    producer = RuntimeIdentity(**origin["runtime_identity"])
    role = producer.authority_context["acting_for_role"]
    human = str(origin["accepted_by"])
    identity = replace(
        producer,
        actor_id=human,
        actor_role=str(role),
        auth_type="on_behalf_of",
        caller_actor_id=human,
        authority_context={
            **producer.authority_context,
            "manager_feature_id": "F05",
            "manager_business_date": day,
        },
    )
    scope = GucTenantScope(DEV_TENANT_ID, human, str(role))
    # Roll back the source read's role/GUCs and any accidental writes before audit reads.
    with conn.transaction(force_rollback=True):
        conn.execute("SET LOCAL ROLE app")
        scope.apply(conn)
        projection = PostgresManagerWorkSources(
            lambda: conn, expected_grant_sources=("bizinfo",)
        ).read_from_cursor(cur, identity, cast(TenantScope, scope))
    encoded = json.dumps(
        sanitize_manager_text_data(projection),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    digest = sha256(f"{DEV_TENANT_ID}\0{DEV_STORE_ID}\0{encoded}".encode()).hexdigest()
    reads = conn.execute(
        "SELECT b.run_id,d.metadata->>'result_ref' AS result_ref,"
        "r.status,b.business_date,w.source_id FROM agent_manager_case_run_bindings b "
        "JOIN graph_runs r ON r.tenant_id=b.tenant_id AND r.run_id=b.run_id "
        "JOIN agent_manager_wakeups w ON w.tenant_id=b.tenant_id AND w.run_id=b.run_id "
        "JOIN audit_log a ON a.tenant_id=b.tenant_id "
        "JOIN LATERAL (SELECT CASE WHEN a.action='tool_policy.record_result' "
        "THEN a.diff_ref::jsonb ELSE '{}'::jsonb END AS metadata) d "
        "ON d.metadata->>'run_id'=b.run_id::text "
        "WHERE b.tenant_id=%s AND b.store_id=%s AND b.case_id=%s AND b.business_date=%s "
        "AND a.action='tool_policy.record_result' "
        "AND d.metadata->>'tool_name'='manager_margin_evidence' "
        "AND d.metadata->>'success'='True' ORDER BY r.created_at,r.run_id,a.id",
        (DEV_TENANT_ID, DEV_STORE_ID, case_id, day),
    ).fetchall()
    return {
        **work,
        "read_observations": reads,
        "current_source": {
            "coverage": projection["coverage"],
            "missing_inputs": projection["missing_inputs"],
            "input_completeness_ratio": projection["data"].get("input_completeness_ratio"),
            "expected_read_ref": f"state:manager-work-context:{digest}",
        },
    }
