"""직원 시급의 **읽기 경계** (PLAN_56 Phase 7 항목 7.5b · §0.5.2).

## 🔴 컬럼을 더하는 것으로 끝내지 않는다

`staff.hourly_wage_krw` 는 개인 임금 정보다. 이 넷이 없으면 그 값이 경계 없이 눕는다:

1. **응답 경계** — 근무표 응답에 **개인 시급이 실리지 않는다**. 화면이 필요로 하는 것은
   *"이 주 인건비"* 라는 합계이고, 합계는 개인 값을 내보내지 않고도 낼 수 있다.
   한 번 내보내면 그 뒤로 누가 보는지 통제할 수 없다.
2. **테넌트 격리(RLS)** — 남의 테넌트 직원의 시급은 조회되지 않는다.
3. **트레이스** — 금액이 트레이스로 새면 국외이전 표면이 된다.
4. **파기** — 직원 행을 지우면 시급도 함께 사라진다(사본이 남지 않는다).

## 🥇 대조를 단언의 일부로 쓴다

*"응답에 없다"* 는 **값이 실제로 DB 에 있을 때만** 의미가 있다. 시급이 0행인 채로
`'hourly_wage' not in body` 를 확인하면 그 단언은 공허하다 — 심어 놓고 확인한다.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.schedules import PostgresScheduleService
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = [pytest.mark.integration, pytest.mark.security]

_NOW = datetime(2026, 8, 25, 3, tzinfo=UTC)
_WEEK_START = date(2026, 8, 24)
_OWNER = "wage-owner"

#: 🥇 **이 값이 응답에 나타나면 안 된다.** 눈에 띄게 특이한 수로 둔다 — 흔한 수를 쓰면
#:    다른 필드의 값과 우연히 같아져 검사가 헛통과할 수 있다.
_WAGE = 13_570
_MINUTES = 8 * 60


@pytest.fixture
def wired(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A'),(%s,%s,'B')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, _OWNER, DB_STORE_A),
    )
    for tenant_id, staff_id, name in (
        (DB_TENANT_A, "staff-a", "김민수"),
        (DB_TENANT_B, "staff-b", "남의 직원"),
    ):
        pg_admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,role,employment_status,"
            "hourly_wage_krw,created_at) VALUES (%s,%s,%s,%s,'barista','active',%s,%s)",
            (str(uuid4()), tenant_id, staff_id, name, _WAGE, _NOW),
        )

    cycle_id = str(uuid4())
    # ⚠️ **주기는 `planning`/0 으로만 태어난다** — `validate_schedule_cycle_update` 트리거가
    #    그것을 강제한다. 시드가 완성된 상태를 곧바로 꽂으려다 막혔는데, 그 벽은 옳다:
    #    "초안이 있다" 는 사실이 초안 없이도 적힐 수 있으면 화면이 거짓말을 하게 된다.
    pg_admin.execute(
        "INSERT INTO schedule_cycles(id,tenant_id,store_id,week_start,timezone,"
        "idempotency_key,created_by,created_at,updated_at) "
        "VALUES (%s,%s,%s,%s,'Asia/Seoul',%s,'seed',%s,%s)",
        (cycle_id, DB_TENANT_A, DB_STORE_A, _WEEK_START, f"wage:{cycle_id}", _NOW, _NOW),
    )
    start = datetime(2026, 8, 25, 0, tzinfo=UTC)
    assignment = {
        "assignment_id": "a1",
        "staff_id": "staff-a",
        "start_at": start.isoformat(),
        "end_at": (start + timedelta(minutes=_MINUTES)).isoformat(),
        "break_minutes": 0,
        "role": "barista",
        "availability_basis": "manager_attestation",
        "availability_ref": "att:1",
    }
    pg_admin.execute(
        "INSERT INTO schedule_draft_versions(id,tenant_id,store_id,cycle_id,version,"
        "base_version,assignments,uncovered_slots,hard_violations,soft_tradeoffs,diff,"
        "input_watermark,ruleset_version,blocking_inputs,approval_ready,source_mode,"
        "effect_capability,approval_contract,execution_status,payload_hash,idempotency_key,"
        "created_by,created_at) VALUES (%s,%s,%s,%s,1,0,%s,'[]','[]','[]','{}',"
        "'w1','labor.v1','{}',true,'USER_INPUT','PROPOSAL_ONLY','A1','approval_required',"
        "%s,%s,'seed',%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            cycle_id,
            json.dumps([assignment]),
            "f" * 64,
            f"wage-draft:{cycle_id}",
            _NOW,
        ),
    )
    pg_admin.execute(
        "UPDATE schedule_cycles SET status='draft_ready',current_draft_version=1,"
        "updated_at=%s WHERE id=%s",
        (_NOW, cycle_id),
    )

    identity = ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _token: identity,
            schedule_service=PostgresScheduleService(app_conn_factory, clock=lambda: _NOW),
        )
    )
    return client, pg_admin


def _board(client: TestClient) -> dict:
    response = client.get(
        "/v1/schedules",
        params={
            "store_id": DB_STORE_A,
            "date_from": _WEEK_START.isoformat(),
            "date_to": (_WEEK_START + timedelta(days=6)).isoformat(),
        },
        headers={"Authorization": "Bearer owner"},
    )
    assert response.status_code == 200, response.text
    return response.json()


# ── ① 응답 경계 ───────────────────────────────────────────────────────────────


def test_the_schedule_response_never_carries_an_individual_wage(wired) -> None:
    """🔴 **개인 시급은 응답에 실리지 않는다.**

    🥇 대조: 같은 응답이 그 시급으로 계산한 **합계**를 실제로 싣는다. 둘을 함께 단언해야
       *"값이 아예 없어서 안 새는"* 공허한 통과와 구별된다.
    """
    client, _ = wired
    body = _board(client)
    raw = json.dumps(body, ensure_ascii=False)

    assert str(_WAGE) not in raw, "개인 시급이 응답에 실렸다"
    assert "hourly_wage" not in raw, "시급 필드 이름이 응답에 실렸다"

    draft = body["data"]["current_drafts"][0]
    assert draft["estimated_labor_cost_krw"] == _WAGE * (_MINUTES // 60)
    assert draft["labor_cost_missing_staff_count"] == 0


def test_the_response_carries_the_name_instead_of_the_raw_id(wired) -> None:
    """🔴 화면이 `staff_id` 를 그대로 그리고 있었다 — 점주는 그것으로 누구인지 모른다."""
    client, _ = wired
    assignment = _board(client)["data"]["current_drafts"][0]["assignments"][0]
    assert assignment["staff_name"] == "김민수"
    assert assignment["staff_role"] == "barista"


def test_a_missing_wage_is_counted_not_assumed_zero(wired) -> None:
    """🔴 **시급 미상은 0원이 아니다.** 0으로 채우면 추정이 실제보다 작아진다."""
    client, pg_admin = wired
    pg_admin.execute(
        "UPDATE staff SET hourly_wage_krw=NULL WHERE tenant_id=%s AND staff_id='staff-a'",
        (DB_TENANT_A,),
    )
    draft = _board(client)["data"]["current_drafts"][0]
    assert draft["estimated_labor_cost_krw"] is None
    assert draft["labor_cost_missing_staff_count"] == 1


# ── ② 테넌트 격리 ─────────────────────────────────────────────────────────────


def test_rls_hides_another_tenants_wage(app_conn_factory, wired) -> None:
    """🔒 RLS 는 **행**을 막는다 — 컬럼을 더한다고 새 구멍이 생기지 않음을 확인한다.

    🥇 대조: 자기 테넌트에서는 같은 질의가 값을 돌려준다. 그렇지 않으면 이 단언은
       *"질의가 애초에 아무것도 못 읽는다"* 와 구별되지 않는다.
    """
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A).apply(conn)
        own = conn.execute("SELECT hourly_wage_krw FROM staff WHERE staff_id='staff-a'").fetchone()
        foreign = conn.execute(
            "SELECT hourly_wage_krw FROM staff WHERE staff_id='staff-b'"
        ).fetchone()
    assert own is not None and own[0] == _WAGE
    assert foreign is None


def test_the_column_refuses_a_negative_wage(pg_admin) -> None:
    """🔒 음수 시급은 임금이 아니다 — DB 가 마지막 방어선이다."""
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'A')", (DB_TENANT_A,))
    with pytest.raises(psycopg.errors.CheckViolation):
        pg_admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,hourly_wage_krw,created_at) "
            "VALUES (%s,%s,'neg','x',-1,now())",
            (str(uuid4()), DB_TENANT_A),
        )


# ── ③ 트레이스 ────────────────────────────────────────────────────────────────


def test_a_wage_never_survives_the_trace_redaction_boundary() -> None:
    """🔒 개인 임금이 트레이스로 새면 **국외이전 표면**이 된다.

    🔴 이 검사를 쓰려다 진짜 구멍을 찾았다(2026-08-25). redaction 은 키 이름의 조각
       (`_SENSITIVE_KEY_PARTS`)으로 판정하는데 거기에 `wage`·`salary` 가 **없었다** —
       즉 `hourly_wage_krw` 는 그대로 나갔을 것이다. 컬럼을 더하기 전부터 열려 있던
       구멍이다: `/v1/operations` 의 `hourlyWage` 가 이미 그 길을 지나고 있었다.

    ⚠️ 처음엔 *"허용 목록에 임금이 없음"* 을 확인하려 했는데 **그런 목록이 없었다**.
       닿지 못하는 센서를 약속할 뻔했다(`[[sensor-cannot-reach-across-the-boundary]]`) —
       그래서 실제 함수에 실제 payload 를 넣어 되읽는 형태로 바꿨다.

    🥇 대조: **합계는 살아남는다.** 둘을 함께 단언해야 *"전부 다 지운다"* 는 무딘 통과와
       구별된다 — 화면이 필요로 하는 숫자까지 지우면 그것대로 결함이다.
    """
    from src.domain.interfaces.ports import ObservabilityEnvelope
    from src.domain.services.observability import prepare_trace_export

    from test.security.test_trace_redaction import _envelope

    envelope: ObservabilityEnvelope = _envelope()
    export = prepare_trace_export(
        envelope,
        {
            "hourly_wage_krw": _WAGE,
            "confirmed_hourly_wage_krw": _WAGE,
            "hourlyWage": _WAGE,
            "monthly_salary_krw": 2_400_000,
            "estimated_labor_cost_krw": 1_085_600,
            "assignment_count": 12,
        },
    )
    payload = export["payload"]
    assert payload["hourly_wage_krw"] == "[REDACTED]"
    assert payload["confirmed_hourly_wage_krw"] == "[REDACTED]"
    assert payload["hourlyWage"] == "[REDACTED]"
    assert payload["monthly_salary_krw"] == "[REDACTED]"
    # 🥇 양성 대조 — 합계와 건수는 개인을 가리키지 않으므로 지우지 않는다.
    assert payload["estimated_labor_cost_krw"] == 1_085_600
    assert payload["assignment_count"] == 12


# ── ④ 파기 ────────────────────────────────────────────────────────────────────


def _wage_staff(pg_admin, tenant, subject):
    row_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO staff(id,tenant_id,staff_id,name,hourly_wage_krw,created_at) "
        "VALUES (%s,%s,%s,'합성 직원',%s,now())",
        (row_id, tenant, subject, _WAGE),
    )
    return row_id


def _wage_invitation(pg_admin, tenant, store, subject=None):
    return pg_admin.execute(
        "INSERT INTO staff_invitations(id,tenant_id,store_id,role,token_hash,invited_by,"
        "invitee_label,expires_at,status,accepted_by,accepted_at,confirmed_hire_date,"
        "confirmed_hourly_wage_krw) VALUES(%s,%s,%s,'staff',%s,'issuer','합성 초대',"
        "now()+interval '7 days',%s,%s,%s,'2026-07-01',%s) RETURNING *",
        (
            str(uuid4()),
            tenant,
            store,
            uuid4().hex * 2,
            "accepted" if subject else "pending",
            subject,
            datetime.now(UTC) if subject else None,
            _WAGE,
        ),
    ).fetchone()


def _wage_copy_scope(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    extra_store = str(uuid4())
    for tenant, store in (
        (DB_TENANT_A, DB_STORE_A),
        (DB_TENANT_A, extra_store),
        (DB_TENANT_B, DB_STORE_B),
    ):
        pg_admin.execute(
            "INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,'합성 매장')", (store, tenant)
        )
    target = _wage_staff(pg_admin, DB_TENANT_A, "gone")
    _wage_staff(pg_admin, DB_TENANT_A, "other-person")
    _wage_staff(pg_admin, DB_TENANT_B, "gone")
    copies = [
        _wage_invitation(pg_admin, DB_TENANT_A, store, "gone")
        for store in (DB_STORE_A, extra_store)
    ]
    preserved = [
        _wage_invitation(pg_admin, DB_TENANT_A, extra_store, "other-person"),
        _wage_invitation(pg_admin, DB_TENANT_B, DB_STORE_B, "gone"),
        _wage_invitation(pg_admin, DB_TENANT_A, DB_STORE_A),
    ]
    return {"target": target, "copies": copies, "preserved": preserved, "extra_store": extra_store}


def test_deleting_the_staff_row_takes_the_wage_with_it(pg_admin, app_conn_factory) -> None:
    """개인 임금의 저장 위치를 확인하고, 삭제 대상자의 실제 사본만 지웁니다."""
    scope = _wage_copy_scope(pg_admin)
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A).apply(conn)
        conn.execute("DELETE FROM staff WHERE id=%s", (scope["target"],))

    columns = pg_admin.execute(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema='public' AND (column_name LIKE %s OR column_name LIKE %s)",
        ("%wage%", "%salary%"),
    ).fetchall()
    # 초대의 확정 시급도 개인정보입니다. 미수락 조건은 필요하며, 수락된 사본은 함께 지웁니다.
    _NOT_PERSONAL = {("labor_rate_set", "minimum_wage_hourly")}  # 공표된 법정 요율
    personal = {
        (row["table_name"], row["column_name"])
        for row in columns
        if (row["table_name"], row["column_name"]) not in _NOT_PERSONAL
    }
    assert personal == {
        ("staff", "hourly_wage_krw"),
        ("staff_invitations", "confirmed_hourly_wage_krw"),
    }, personal
    assert (
        pg_admin.execute("SELECT id FROM staff WHERE id=%s", (scope["target"],)).fetchone() is None
    )
    for before in scope["copies"]:
        after = pg_admin.execute(
            "SELECT * FROM staff_invitations WHERE id=%s", (before["id"],)
        ).fetchone()
        assert after == {**before, "confirmed_hourly_wage_krw": None}
    for before in scope["preserved"]:
        after = pg_admin.execute(
            "SELECT * FROM staff_invitations WHERE id=%s", (before["id"],)
        ).fetchone()
        assert after == before
