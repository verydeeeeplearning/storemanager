"""P71-F060/F061: 이견·직접 입력 근태·필요 인원이 이용 종료의 반환·보류·쓰기 차단을 실제로 지난다.

입력 API는 각 기능의 시험이 확인한다. 여기서는 반환과 파기 경로만 보므로 행을 직접 심는다. 부모 행이
필요한 이견 표는 외래키 검사를 끈 세션에서만 심고, 쓰기 차단 시험은 검사를 켠 세션에서 한다.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_governance_lifecycle_pg import _identity
from test.integration.test_governance_lifecycle_pg import governance as governance

pytestmark = pytest.mark.integration

_KINDS = (
    "schedule_participant_objections",
    "schedule_objection_responses",
    "store_staffing_demand_versions",
    "attendance_manual_entries",
)

_IDENTITY = {
    "schedule_participant_objections": "objection_id",
    "schedule_objection_responses": "response_id",
    "store_staffing_demand_versions": "version",
    "attendance_manual_entries": "attendance_id",
}


def _seed(admin, tenant: str, store: str, created_at: datetime) -> dict[str, str]:
    """네 표에 한 행씩 심고 각 행의 식별자를 돌려준다."""
    ids = {kind: str(uuid4()) for kind in _KINDS}
    attendance_id = str(uuid4())
    admin.execute(
        "INSERT INTO attendance_records(id,tenant_id,store_id,work_date,staff_id,status) "
        "VALUES (%s,%s,%s,'2026-07-01',%s,'present')",
        (attendance_id, tenant, store, f"staff-{uuid4()}"),
    )
    ids["attendance_manual_entries"] = attendance_id
    admin.execute(
        "INSERT INTO attendance_manual_entries(tenant_id,store_id,attendance_id,entry_kind,"
        "entered_by,reason,created_at) VALUES (%s,%s,%s,'forgotten_clock_out','owner-synthetic',"
        "'합성 사유',%s)",
        (tenant, store, attendance_id, created_at),
    )
    version = admin.execute(
        "SELECT coalesce(max(version),0)+1 AS v FROM store_staffing_demand_versions "
        "WHERE tenant_id=%s AND store_id=%s",
        (tenant, store),
    ).fetchone()["v"]
    admin.execute(
        "INSERT INTO store_staffing_demand_versions(tenant_id,store_id,version,slots,created_by,"
        "idempotency_key,created_at) VALUES (%s,%s,%s,%s::jsonb,'owner-synthetic',%s,%s)",
        (
            tenant,
            store,
            version,
            json.dumps([{"weekday": 1, "start": "09:00", "end": "13:00", "headcount": 2}]),
            f"demand-{uuid4()}",
            created_at,
        ),
    )
    ids["store_staffing_demand_versions"] = str(version)
    # 이견 표는 부모(확정본, 주기)가 필요하다. 합성 행은 외래키 검사를 끈 세션에서만 심는다.
    objection_id, response_id = str(uuid4()), str(uuid4())
    admin.execute("SET session_replication_role = replica")
    try:
        admin.execute(
            "INSERT INTO schedule_participant_objections(tenant_id,objection_id,store_id,cycle_id,"
            "confirmation_id,draft_version,actor_id,membership_id,assignment_id,reason,"
            "idempotency_key,created_at) VALUES (%s,%s,%s,%s,%s,1,'staff-synthetic',%s,'a-1',"
            "'합성 이견',%s,%s)",
            (
                tenant,
                objection_id,
                store,
                str(uuid4()),
                str(uuid4()),
                str(uuid4()),
                f"objection-{uuid4()}",
                created_at,
            ),
        )
        admin.execute(
            "INSERT INTO schedule_objection_responses(tenant_id,response_id,store_id,objection_id,"
            "responder_id,outcome,note,idempotency_key,created_at) VALUES (%s,%s,%s,%s,"
            "'owner-synthetic','noted_no_change','합성 답변',%s,%s)",
            (tenant, response_id, store, objection_id, f"response-{uuid4()}", created_at),
        )
    finally:
        admin.execute("SET session_replication_role = origin")
    ids["schedule_participant_objections"] = objection_id
    ids["schedule_objection_responses"] = response_id
    return ids


def test_return_file_lists_each_store_ledger_without_internal_keys(governance, pg_admin):
    cutoff = datetime.now(UTC) - timedelta(hours=1)
    mine = _seed(pg_admin, DB_TENANT_A, DB_STORE_A, cutoff - timedelta(hours=1))
    late = _seed(pg_admin, DB_TENANT_A, DB_STORE_A, cutoff + timedelta(minutes=5))
    foreign = _seed(pg_admin, DB_TENANT_B, DB_STORE_B, cutoff - timedelta(hours=1))

    item = governance.request_store_offboarding(
        _identity(),
        store_id=DB_STORE_A,
        effective_at=cutoff,
        return_cutoff_at=cutoff,
        return_kinds=_KINDS,
        authority_ref="synthetic://return-contract",
    )
    manifest = {row["resourceKind"]: row for row in item["items"]}
    assert all(manifest[kind]["included"] is True for kind in _KINDS), manifest
    governance.approve_store_offboarding(_identity(), item["requestId"])
    governance.activate_store_offboarding(_identity(), item["requestId"])
    artifact = governance.prepare_return_artifact(
        _identity(), item["requestId"], idempotency_key="labor-records-return"
    )
    data = governance.download_return_artifact(
        _identity(), item["requestId"], artifact["artifactId"]
    )
    text = data.decode()
    resources = json.loads(data)["resources"]
    for kind in _KINDS:
        # 필요 인원 이력의 식별자는 작은 정수라 본문 검색이 오탐한다. 행의 식별 열로 대조한다.
        key = _IDENTITY[kind]
        assert [str(row[key]) for row in resources[kind]["rows"]] == [mine[kind]], kind
        assert artifact["rowCounts"][kind] == 1, (
            f"{kind}: 반환 기준 시각 뒤나 다른 매장의 행이 들어갔다"
        )
        if kind != "store_staffing_demand_versions":
            assert late[kind] not in text and foreign[kind] not in text, kind
    assert "idempotency_key" not in text and "demand-" not in text and "objection-" not in text


def test_offboarding_blocks_new_ledger_rows(governance, pg_admin):
    cutoff = datetime.now(UTC) - timedelta(hours=1)
    item = governance.request_store_offboarding(
        _identity(),
        store_id=DB_STORE_A,
        effective_at=cutoff,
        return_cutoff_at=cutoff,
        return_kinds=_KINDS,
        authority_ref="synthetic://return-contract",
    )
    governance.approve_store_offboarding(_identity(), item["requestId"])
    governance.activate_store_offboarding(_identity(), item["requestId"])
    with pytest.raises(psycopg.Error, match="offboarding or closed"):
        pg_admin.execute(
            "INSERT INTO store_staffing_demand_versions(tenant_id,store_id,version,slots,"
            "created_by,idempotency_key) VALUES (%s,%s,1,%s::jsonb,'owner-synthetic','blocked')",
            (DB_TENANT_A, DB_STORE_A, json.dumps([{"weekday": 1}])),
        )
    with pytest.raises(psycopg.Error, match="offboarding or closed"):
        pg_admin.execute(
            "INSERT INTO attendance_manual_entries(tenant_id,store_id,attendance_id,entry_kind,"
            "entered_by) VALUES (%s,%s,%s,'direct_input','owner-synthetic')",
            (DB_TENANT_A, DB_STORE_A, str(uuid4())),
        )


def test_purge_holds_the_ledgers_for_retention_review_and_deletes_nothing(governance, pg_admin):
    created = datetime.now(UTC) - timedelta(days=1)
    mine = _seed(pg_admin, DB_TENANT_A, DB_STORE_A, created)
    plan = governance.plan_purge(
        _identity(),
        scope_kind="store",
        store_id=DB_STORE_A,
        legal_hold_state="clear",
        legal_hold_ref="review://hold-clear-1",
        resource_kinds=list(_KINDS),
        authority_ref="contract://purge-1",
    )
    planned = {(i["resourceKind"], i["resourceRef"]) for i in plan["items"]}
    assert planned == {(kind, mine[kind]) for kind in _KINDS}
    governance.approve_purge(
        _identity(),
        plan["requestId"],
        manifest_digest=plan["manifestDigest"],
        approval_ref="approval://reviewed-exact-manifest",
    )
    result = governance.execute_purge(_identity(), plan["requestId"])
    assert result["counts"]["held"] == len(_KINDS), result["counts"]
    assert result["counts"]["completed"] == 0
    for kind in _KINDS:
        assert pg_admin.execute(f"SELECT count(*) AS n FROM {kind}").fetchone()["n"] >= 1, kind


def test_manifest_counts_the_ledger_rows_that_are_not_returned(governance, pg_admin):
    """반환 범위에서 뺀 종류도 남는 건수를 보여 준다. 건수 질의가 다른 표를 세면 어긋난다."""
    created = datetime.now(UTC) - timedelta(hours=2)
    _seed(pg_admin, DB_TENANT_A, DB_STORE_A, created)
    _seed(pg_admin, DB_TENANT_A, DB_STORE_A, created + timedelta(minutes=1))
    _seed(pg_admin, DB_TENANT_B, DB_STORE_B, created)
    # 직접 입력이 없는 근태 행. 건수 질의가 근태 표를 세면 2가 아니라 3이 나온다.
    pg_admin.execute(
        "INSERT INTO attendance_records(id,tenant_id,store_id,work_date,staff_id,status) "
        "VALUES (%s,%s,%s,'2026-07-02',%s,'present')",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A, f"staff-{uuid4()}"),
    )
    cutoff = datetime.now(UTC) - timedelta(hours=1)
    item = governance.request_store_offboarding(
        _identity(),
        store_id=DB_STORE_A,
        effective_at=cutoff,
        return_cutoff_at=cutoff,
        return_kinds=("sales",),
        authority_ref="synthetic://return-contract",
    )
    manifest = {row["resourceKind"]: row for row in item["items"]}
    for kind in _KINDS:
        assert manifest[kind]["included"] is False
        assert manifest[kind]["rowCount"] == 2, kind
