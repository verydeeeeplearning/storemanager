"""PLAN_70 Phase 3 D-44: 운영자 긴급 정지 도구가 쓴 행이 실제 발송을 막는다.

## 무엇을 지키는가

`scripts/ops/emergency_stop.py` 는 `delegation_policy_revocations` 에 다음 epoch 행을 넣는다.
이 파일은 실제 PG 에서 다음을 확인한다.

1. 기본 실행(dry-run)은 아무것도 쓰지 않고, 영향 범위를 보여 준다. 그 뒤에도 승인된 발송은 나간다
   (양성 대조: 이 대조가 없으면 아래 '막힘'이 원래부터 막혀 있던 것과 구별되지 않는다).
2. `--apply` 로 넣은 뒤에는 **승인은 났지만 아직 나가지 않은 발송**이 효과 없이 끝난다. 금지 목록에
   그 도구를 적은 경우, 와일드카드로 전체를 막은 경우, 다른 도구만 적은 경우(epoch 가 달라져
   막힌다) 모두 그렇다.
3. 금지 목록은 누적된다. 해제는 새 epoch 에 빈 목록을 쓰는 행이다.
4. `app` 역할은 이 표에 쓸 수 없고, 도구도 `app` 연결로는 쓰지 못한다.
5. 다른 테넌트의 행은 생기지 않는다.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from psycopg.errors import InsufficientPrivilege
from scripts.ops import emergency_stop

from test.conftest import _ADMIN_DSN, _APP_DSN
from test.security.test_dispatch_revoked_membership import _TOOL, _authorized_saga, _dispatch

pytestmark = [pytest.mark.security, pytest.mark.integration]

_REASON = "incident:2026-10-08-001"
_OPERATOR = "ops:alice"


def _run(capsys: pytest.CaptureFixture[str], tenant_id: str, *args: str, dsn: str = _ADMIN_DSN):
    code = emergency_stop.main(
        [
            "--tenant-id",
            tenant_id,
            "--reason-ref",
            _REASON,
            "--created-by",
            _OPERATOR,
            *args,
        ],
        environ={"STOREOS_SERVICE_DSN": dsn},
    )
    return code, json.loads(capsys.readouterr().out)


def _rows(admin: Any, tenant_id: str | None = None) -> list[dict[str, Any]]:
    sql = (
        "SELECT tenant_id::text AS tenant_id, revocation_epoch, forbidden_actions, "
        "reason_ref, created_by FROM delegation_policy_revocations"
    )
    params: tuple[str, ...] = ()
    if tenant_id is not None:
        sql += " WHERE tenant_id=%s"
        params = (tenant_id,)
    return list(admin.execute(sql + " ORDER BY tenant_id, revocation_epoch", params).fetchall())


def test_a_dry_run_writes_nothing_and_the_approved_send_still_goes_out(
    pg_admin, app_conn_factory, seed_tenants, capsys
):
    setup = _authorized_saga(pg_admin, app_conn_factory, seed_tenants)
    tenant_id = setup["tenant_id"]

    code, report = _run(capsys, tenant_id, "--forbid", _TOOL)

    assert code == 0
    assert report["mode"] == "dry_run"
    assert report["changed"] is True
    assert report["planned"]["epoch"] == 1
    assert report["planned"]["forbidden_actions"] == [_TOOL]
    assert report["impact"]["unsent_approved_steps"] == 1
    assert _rows(pg_admin) == []
    effects: list[str] = []
    assert _dispatch(app_conn_factory, setup, effects) == 1
    assert effects == ["effect"]


@pytest.mark.parametrize(
    "stop",
    [
        pytest.param(["--forbid", _TOOL], id="the-tool-itself"),
        pytest.param(["--all"], id="everything"),
        pytest.param(["--forbid", "some_other_tool"], id="another-tool-drifts-the-epoch"),
    ],
)
def test_after_the_stop_the_approved_but_unsent_send_has_zero_effect(
    stop, pg_admin, app_conn_factory, seed_tenants, capsys
):
    setup = _authorized_saga(pg_admin, app_conn_factory, seed_tenants)
    tenant_id = setup["tenant_id"]

    code, report = _run(capsys, tenant_id, *stop, "--apply")

    assert code == 0, report
    assert report["mode"] == "applied"
    assert report["written"]["epoch"] == 1
    assert [r["revocation_epoch"] for r in _rows(pg_admin, tenant_id)] == [1]
    effects: list[str] = []
    assert _dispatch(app_conn_factory, setup, effects) == 0
    assert effects == []
    assert (
        pg_admin.execute(
            "SELECT status FROM outbox WHERE approval_request_id=%s", (setup["approval_id"],)
        ).fetchone()["status"]
        == "dead_letter"
    )


def test_the_row_records_who_stopped_what_and_why(pg_admin, app_conn_factory, seed_tenants, capsys):
    tenant_id = seed_tenants["tenant_a"]

    code, _ = _run(capsys, tenant_id, "--forbid", _TOOL, "--apply")

    assert code == 0
    (row,) = _rows(pg_admin, tenant_id)
    assert row == {
        "tenant_id": tenant_id,
        "revocation_epoch": 1,
        "forbidden_actions": [_TOOL],
        "reason_ref": _REASON,
        "created_by": _OPERATOR,
    }


def test_forbidden_actions_accumulate_and_release_clears_them(
    pg_admin, app_conn_factory, seed_tenants, capsys
):
    tenant_id = seed_tenants["tenant_a"]

    _run(capsys, tenant_id, "--forbid", "reviewed_notify", "--apply")
    code, report = _run(capsys, tenant_id, "--forbid", "mgr01", "--apply")
    assert code == 0 and report["planned"]["forbidden_actions"] == ["mgr01", "reviewed_notify"]

    code, report = _run(capsys, tenant_id, "--release", "--apply")
    assert code == 0 and report["planned"]["forbidden_actions"] == []

    assert [
        (r["revocation_epoch"], r["forbidden_actions"]) for r in _rows(pg_admin, tenant_id)
    ] == [
        (1, ["reviewed_notify"]),
        (2, ["mgr01", "reviewed_notify"]),
        (3, []),
    ]


def test_a_stop_that_changes_nothing_writes_nothing(
    pg_admin, app_conn_factory, seed_tenants, capsys
):
    tenant_id = seed_tenants["tenant_a"]
    _run(capsys, tenant_id, "--forbid", _TOOL, "--apply")

    code, report = _run(capsys, tenant_id, "--forbid", _TOOL, "--apply")

    assert code == 0
    assert report["status"] == "no_change"
    assert [r["revocation_epoch"] for r in _rows(pg_admin, tenant_id)] == [1]


def test_releasing_when_nothing_is_forbidden_writes_nothing(
    pg_admin, app_conn_factory, seed_tenants, capsys
):
    tenant_id = seed_tenants["tenant_a"]

    code, report = _run(capsys, tenant_id, "--release", "--apply")

    assert code == 0 and report["status"] == "no_change"
    assert _rows(pg_admin) == []


def test_a_stop_for_one_tenant_creates_no_row_for_another(
    pg_admin, app_conn_factory, seed_tenants, capsys
):
    _run(capsys, seed_tenants["tenant_a"], "--all", "--apply")

    assert {r["tenant_id"] for r in _rows(pg_admin)} == {seed_tenants["tenant_a"]}
    assert _rows(pg_admin, seed_tenants["tenant_b"]) == []


def test_an_unknown_tenant_is_refused_and_nothing_is_written(
    pg_admin, app_conn_factory, seed_tenants, capsys
):
    code, report = _run(capsys, "99999999-9999-9999-9999-999999999999", "--all", "--apply")

    assert code == 2
    assert report == {"error": "tenant_not_found"}
    assert _rows(pg_admin) == []


def test_the_app_role_connection_cannot_use_the_tool(
    pg_admin, app_conn_factory, seed_tenants, capsys
):
    """도구가 `app` 연결로 돌아도 표는 쓰이지 않는다. 쓰기 권한은 소유자 역할에만 있다."""
    code, report = _run(capsys, seed_tenants["tenant_a"], "--all", "--apply", dsn=_APP_DSN)

    assert code == 2
    assert report == {"error": "permission_denied"}
    assert _rows(pg_admin) == []


def test_the_app_role_has_select_but_no_write_privilege_on_the_table(pg_admin):
    granted = {
        privilege: pg_admin.execute(
            "SELECT has_table_privilege('app','delegation_policy_revocations',%s) AS granted",
            (privilege,),
        ).fetchone()["granted"]
        for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE")
    }

    assert granted == {
        "SELECT": True,
        "INSERT": False,
        "UPDATE": False,
        "DELETE": False,
        "TRUNCATE": False,
    }


def test_an_app_connection_cannot_insert_a_revocation_row_directly(
    pg_admin, app_conn_factory, seed_tenants
):
    with app_conn_factory() as conn:
        with pytest.raises(InsufficientPrivilege):
            with conn.transaction():
                conn.execute(
                    "SELECT set_config('app.tenant_id', %s, true)", (seed_tenants["tenant_a"],)
                )
                conn.execute(
                    "INSERT INTO delegation_policy_revocations("
                    "id,tenant_id,revocation_epoch,forbidden_actions,reason_ref,created_by) "
                    "VALUES (gen_random_uuid(),%s,1,'{*}','reason:x','app')",
                    (seed_tenants["tenant_a"],),
                )
    assert _rows(pg_admin) == []


def test_a_stale_epoch_is_rejected_by_the_database_not_overwritten(
    pg_admin, app_conn_factory, seed_tenants, capsys, monkeypatch
):
    """계획을 읽은 뒤 다른 운영자가 먼저 썼다면 도구는 덮어쓰지 않고 실패한다(epoch CAS)."""
    tenant_id = seed_tenants["tenant_a"]
    _run(capsys, tenant_id, "--forbid", "first", "--apply")
    real_next = emergency_stop.next_epoch
    monkeypatch.setattr(emergency_stop, "next_epoch", lambda _current: real_next(0))

    code, report = _run(capsys, tenant_id, "--forbid", "second", "--apply")

    assert code == 2
    assert report == {"error": "epoch_conflict"}
    assert [r["forbidden_actions"] for r in _rows(pg_admin, tenant_id)] == [["first"]]
