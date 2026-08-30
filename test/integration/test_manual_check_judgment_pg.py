"""점검 판정이 **증빙을 건드리지 않는다** — 실 Postgres (PLAN_57 Phase 2).

## 🔴 이 파일이 지키는 것

`manual_checks` 는 감사 대상 증빙이라 `receive_manual_photo` 가
*"insert만 한다(append-only)"* 라고 계약을 적어 뒀다. 판정을 붙이면서 그 계약을 깨는 것이
가장 쉬운 실수다 — `UPDATE manual_checks SET status=...` 한 줄이면 되고, **화면은 똑같이
보인다.** 잃은 것(원래 무엇이 제출됐나)은 잃은 뒤에야 필요해진다.

🥇 그래서 판정 전후로 증빙 행을 **통째로 되읽어 비교**한다. 컬럼 하나를 지목해 비교하면
   다음에 컬럼이 늘 때 그 비교가 조용히 좁아진다([[refactor-blinds-the-sensor]]).

## 🔒 함께 고정하는 것

- 판정 로그도 append-only 다 — 재확인이 통과로 바뀐 **사실 자체**가 기록되어야 한다.
- 최신 판정을 고르는 순서는 `judged_at` 단독이 아니다. 같은 트랜잭션에서 두 줄이 들어가면
  `now()` 가 같아 순서가 비결정적이 된다.
- 남의 테넌트 증빙에는 판정을 붙일 수 없다 — 그리고 그 거부가 **500 이 아니어야** 한다.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege, UniqueViolation
from src.application.use_cases.judge_manual_check import (
    JUDGMENT_ENTITY,
    effective_manual_check_status,
    judge_manual_check_evidence,
)
from src.domain.errors import IllegalTransition, InvalidValue
from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_CHECK_A = "11111111-aaaa-4aaa-8aaa-000000000001"
_CHECK_B = "22222222-bbbb-4bbb-8bbb-000000000002"
_JUDGE = "99999999-9999-4999-8999-000000000009"


@pytest.fixture
def repo(app_conn_factory: Any) -> PostgresStateRepository:
    return PostgresStateRepository(app_conn_factory)


@pytest.fixture
def _evidence(seed_tenants: Any, pg_admin: Any) -> None:
    """두 테넌트에 증빙 하나씩. 🔒 남의 것이 **있어야** 격리 단언이 공허하지 않다."""
    for check_id, tenant_id, store_id in (
        (_CHECK_A, DB_TENANT_A, DB_STORE_A),
        (_CHECK_B, DB_TENANT_B, DB_STORE_B),
    ):
        pg_admin.execute(
            "INSERT INTO manual_checks"
            "(id, tenant_id, store_id, manual_id, submitted_by, photo_object_path,"
            " captured_at, content_sha256, status) "
            "VALUES (%s,%s,%s,'마감 사진',%s,%s, now(), %s, 'received')",
            (check_id, tenant_id, store_id, _JUDGE, f"{tenant_id}/{store_id}/x.jpg", "0" * 64),
        )


def _evidence_row(pg_admin: Any, check_id: str) -> dict[str, Any]:
    return dict(pg_admin.execute("SELECT * FROM manual_checks WHERE id=%s", (check_id,)).fetchone())


def test_judging_leaves_the_evidence_row_untouched(
    _evidence: None, pg_admin: Any, repo: PostgresStateRepository
) -> None:
    before = _evidence_row(pg_admin, _CHECK_A)

    judge_manual_check_evidence(
        check_id=_CHECK_A,
        judgment="INVALID",
        judged_by=_JUDGE,
        idempotency_key="j-1",
        note="사진이 흐려 판독이 어렵다",
        repo=repo,
        scope=GucTenantScope(DB_TENANT_A),
    )

    # 🥇 컬럼을 지목하지 않고 **행 전체**를 비교한다.
    assert _evidence_row(pg_admin, _CHECK_A) == before, (
        "판정이 증빙 행을 바꿨다 — append-only 계약이 깨졌다"
    )


def test_the_judgment_lands_with_the_store_read_from_the_evidence(
    _evidence: None, repo: PostgresStateRepository
) -> None:
    """🔒 호출자가 매장을 못 정한다 — 증빙이 이미 자기 매장을 안다."""
    row = judge_manual_check_evidence(
        check_id=_CHECK_A,
        judgment="PASS",
        judged_by=_JUDGE,
        idempotency_key="j-store",
        repo=repo,
        scope=GucTenantScope(DB_TENANT_A),
    )
    assert str(row["store_id"]) == DB_STORE_A
    assert row["previous_status"] == "received"
    assert row["judgment"] == "PASS"


def test_a_recheck_can_still_move_and_both_rows_survive(
    _evidence: None, repo: PostgresStateRepository
) -> None:
    """🔒 판정 로그도 append-only — *재확인이었다가 통과가 된 사실*이 남아야 한다."""
    scope = GucTenantScope(DB_TENANT_A)
    judge_manual_check_evidence(
        check_id=_CHECK_A,
        judgment="INVALID",
        judged_by=_JUDGE,
        idempotency_key="j-a",
        repo=repo,
        scope=scope,
    )
    judge_manual_check_evidence(
        check_id=_CHECK_A,
        judgment="PASS",
        judged_by=_JUDGE,
        idempotency_key="j-b",
        repo=repo,
        scope=scope,
    )

    rows = repo.query(JUDGMENT_ENTITY, {"manual_check_id": _CHECK_A}, scope)
    assert len(rows) == 2, "판정 로그가 덮어써졌다 — 재확인의 흔적이 사라진다"
    assert {row["judgment"] for row in rows} == {"INVALID", "PASS"}

    evidence = repo.query("manual_checks", {"id": _CHECK_A}, scope)[0]
    assert effective_manual_check_status(evidence, rows) == "PASS"


def test_a_settled_check_refuses_a_second_judgment(
    _evidence: None, repo: PostgresStateRepository
) -> None:
    scope = GucTenantScope(DB_TENANT_A)
    judge_manual_check_evidence(
        check_id=_CHECK_A,
        judgment="PASS",
        judged_by=_JUDGE,
        idempotency_key="j-settle",
        repo=repo,
        scope=scope,
    )
    with pytest.raises(IllegalTransition):
        judge_manual_check_evidence(
            check_id=_CHECK_A,
            judgment="FAIL",
            judged_by=_JUDGE,
            idempotency_key="j-again",
            repo=repo,
            scope=scope,
        )


def test_the_same_request_twice_does_not_become_two_judgments(
    _evidence: None, repo: PostgresStateRepository
) -> None:
    """🔒 멱등키가 없으면 재시도 한 번이 판정을 두 줄로 만든다.

    ⚠️ 두 번째 시도는 **전이 규칙에 먼저** 걸릴 수도 있다(이미 `PASS` 라서). 그래서
       전이가 허용되는 `INVALID` 로 두 번 시도해 **저장 계층이** 막는 것을 확인한다.
    """
    scope = GucTenantScope(DB_TENANT_A)
    kwargs: dict[str, Any] = {
        "check_id": _CHECK_A,
        "judgment": "INVALID",
        "judged_by": _JUDGE,
        "idempotency_key": "j-same",
        "repo": repo,
        "scope": scope,
    }
    judge_manual_check_evidence(**kwargs)
    with pytest.raises((UniqueViolation, IllegalTransition)):
        judge_manual_check_evidence(**kwargs)
    assert len(repo.query(JUDGMENT_ENTITY, {"manual_check_id": _CHECK_A}, scope)) == 1


def test_another_tenants_evidence_is_not_judgeable(
    _evidence: None, repo: PostgresStateRepository
) -> None:
    """🔒 RLS 가 남의 증빙을 **없는 것으로** 보여 준다.

    🥇 대조 호출을 단언의 일부로 둔다 — 자기 것이 되는 것을 함께 확인하지 않으면
       *"둘 다 안 된다"* 와 *"격리가 된다"* 가 구별되지 않는다([[4xx-without-reaching-authz]]).
    """
    own = judge_manual_check_evidence(
        check_id=_CHECK_A,
        judgment="PASS",
        judged_by=_JUDGE,
        idempotency_key="j-own",
        repo=repo,
        scope=GucTenantScope(DB_TENANT_A),
    )
    assert own["judgment"] == "PASS"

    with pytest.raises(InvalidValue):
        judge_manual_check_evidence(
            check_id=_CHECK_B,
            judgment="PASS",
            judged_by=_JUDGE,
            idempotency_key="j-foreign",
            repo=repo,
            scope=GucTenantScope(DB_TENANT_A),
        )
    # 🔒 거부는 **기록도 남기지 않는다** — 거부와 미기록은 다른 사실이므로 되읽어 센다.
    assert (
        repo.query(JUDGMENT_ENTITY, {"manual_check_id": _CHECK_B}, GucTenantScope(DB_TENANT_B))
        == []
    )


def test_the_latest_judgment_is_stable_when_the_clock_ties(
    _evidence: None, repo: PostgresStateRepository
) -> None:
    """⚠️ `judged_at` 만으로 고르면 같은 시각의 두 줄에서 **순서가 뒤집힌다**.

    로컬에서는 대개 마이크로초가 달라 우연히 통과한다 — 그러니 시각을 **같게 못박아**
    조건을 직접 만든다([[ambient-state-makes-local-green-lie]]).
    """
    tie = "2026-08-25T12:00:00+00:00"
    rows = [
        {"id": str(uuid4()), "judged_at": tie, "judgment": "INVALID"},
        {"id": str(uuid4()), "judged_at": tie, "judgment": "PASS"},
    ]
    expected = max(rows, key=lambda row: str(row["id"]))["judgment"]
    evidence = {"status": "received"}
    assert effective_manual_check_status(evidence, rows) == expected
    assert effective_manual_check_status(evidence, list(reversed(rows))) == expected


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE manual_check_judgments SET judgment='PASS'",
        "DELETE FROM manual_check_judgments",
    ],
)
def test_the_app_role_cannot_rewrite_history(
    _evidence: None, repo: PostgresStateRepository, app_conn_factory: Any, statement: str
) -> None:
    """🥇 **append-only 를 주석이 아니라 권한으로 강제한다.**

    `GRANT SELECT, INSERT` 만 줬으므로 판정을 고치거나 지우는 코드는 *리뷰에서 걸리는 것*이
    아니라 **아예 돌지 못한다**. 주석은 다음 사람이 지나칠 수 있지만 권한은 그렇지 않다.

    ⚠️ 이 테스트가 빨개지면 누군가 마이그레이션에서 `UPDATE`/`DELETE` 를 열어 준 것이다 —
       그때가 *"판정을 고칠 수 있어야 하는가"* 를 결정하는 시점이다. 조용히 통과시키지 마라.
    """
    judge_manual_check_evidence(
        check_id=_CHECK_A,
        judgment="INVALID",
        judged_by=_JUDGE,
        idempotency_key="j-immutable",
        repo=repo,
        scope=GucTenantScope(DB_TENANT_A),
    )
    with pytest.raises(InsufficientPrivilege):
        with app_conn_factory() as conn:
            GucTenantScope(DB_TENANT_A).apply(conn)
            conn.execute(statement)
