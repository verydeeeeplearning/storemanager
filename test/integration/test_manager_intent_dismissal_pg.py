"""초안 기각은 native 확정과 같은 쓰기 울타리 안에서 한 상태로만 수렴합니다."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.entities.manager_intent_acceptance import (
    IntentReviewState,
    ManagerIntentDismissRequest,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_autonomous_manager_intents_pg import count, propose, reviews
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration

_NO_WORK_TABLES = (
    "manager_cases",
    "manager_goals",
    "agent_accepted_intent_snapshots",
    "agent_intent_commands",
)


@pytest.fixture
def drafted(proposed_env):
    """제안 한 건과 그 정확한 검토 요청을 묶어 시험에 전달합니다."""
    repository, _, env, _, _ = proposed_env
    proposal = propose(proposed_env)
    return {
        "repository": repository,
        "env": env,
        "proposal": proposal,
        "draft": proposal.drafts[0],
        "access": env["access"],
        "other": env["other"],
    }


def request(value, **changes):
    d = value["draft"]
    args = dict(
        intent_id=d.intent_id,
        draft_version=d.version,
        expected_version=d.version,
        preview_hash=intent_preview_hash(d),
    )
    args.update(changes)
    return ManagerIntentDismissRequest(**args)


def dismiss(value, *, key="dismiss:synthetic-one", access=None, **changes):
    return value["repository"].dismiss(
        request(value, **changes), access or value["access"], idempotency_key=key
    )


def confirm(value, *, key="confirm:synthetic-one"):
    return value["repository"].confirm(
        reviews(value["proposal"]), value["access"], idempotency_key=key
    )


def per_intent(value, table):
    # 표 이름은 시험이 소유한 상수 식별자이며 모델이나 요청 값이 아니다.
    return (
        value["env"]["admin"]
        .execute(f"SELECT count(*) n FROM {table} WHERE intent_id=%s", (value["draft"].intent_id,))
        .fetchone()["n"]
    )


def test_dismiss_replays_same_key_with_original_record_and_one_row(drafted):
    first = dismiss(drafted)
    assert dismiss(drafted) == first
    assert first.intent_id == drafted["draft"].intent_id
    assert per_intent(drafted, "agent_intent_dismissals") == 1


def test_same_key_with_different_body_conflicts(drafted):
    dismiss(drafted)
    with pytest.raises(ManagerContractConflict):
        dismiss(drafted, preview_hash="f" * 64)
    assert per_intent(drafted, "agent_intent_dismissals") == 1


def test_a_new_key_for_the_same_draft_converges_on_the_first_dismissal(drafted):
    first = dismiss(drafted)
    assert dismiss(drafted, key="dismiss:synthetic-two") == first
    assert per_intent(drafted, "agent_intent_dismissals") == 1


@pytest.mark.parametrize("change", [dict(expected_version=2), dict(preview_hash="a" * 64)])
def test_stale_review_cannot_be_dismissed(drafted, change):
    with pytest.raises(ManagerContractConflict):
        dismiss(drafted, **change)
    assert per_intent(drafted, "agent_intent_dismissals") == 0


def test_dismissed_declaration_confirm_is_rejected_every_time_without_work(drafted):
    env = drafted["env"]
    dismiss(drafted)
    before = {table: count(env, table) for table in _NO_WORK_TABLES}
    # 같은 키 재생과 새 키 모두 영수증이 아니라 같은 충돌을 받아야 한다.
    for key in ("confirm:synthetic-one", "confirm:synthetic-one", "confirm:synthetic-two"):
        with pytest.raises(ManagerContractConflict, match="dismissed"):
            confirm(drafted, key=key)
    assert {table: count(env, table) for table in _NO_WORK_TABLES} == before
    assert per_intent(drafted, "agent_accepted_intent_snapshots") == 0


def test_accepted_declaration_cannot_be_dismissed(drafted):
    receipt = confirm(drafted)
    assert receipt.outcomes[0].snapshot_id is not None
    with pytest.raises(ManagerContractConflict, match="accepted work"):
        dismiss(drafted)
    assert per_intent(drafted, "agent_intent_dismissals") == 0


def test_other_owner_cannot_dismiss_or_see_the_dismissal(drafted):
    env = drafted["env"]
    with pytest.raises(PermissionDenied):
        dismiss(drafted, access=drafted["other"])
    assert per_intent(drafted, "agent_intent_dismissals") == 0
    dismiss(drafted)

    def visible(access):
        with env["app"]() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            return conn.execute("SELECT count(*) FROM agent_intent_dismissals").fetchone()[0]

    # 대조: 소유자의 app 세션은 다른 소유자가 볼 수 없는 행을 본다.
    assert (visible(drafted["access"]), visible(drafted["other"])) == (1, 0)


def test_dismissal_state_is_restored_by_a_fresh_review_read(drafted):
    draft = drafted["draft"]
    message_id = drafted["env"]["message"].message_id
    repository = drafted["repository"]
    (open_item,) = repository.review_drafts(message_id, drafted["access"], now=datetime.now(UTC))
    assert open_item.state is IntentReviewState.OPEN and open_item.dismissed_at is None
    assert open_item.draft == draft
    record = dismiss(drafted)
    (item,) = repository.review_drafts(message_id, drafted["access"], now=datetime.now(UTC))
    assert item.draft == open_item.draft
    assert item.state is IntentReviewState.DISMISSED
    assert item.dismissed_at == record.dismissed_at


def test_dismissal_rows_are_append_only(drafted):
    record = dismiss(drafted)
    for statement in (
        "UPDATE agent_intent_dismissals SET idempotency_key='rewritten' WHERE intent_id=%s",
        "DELETE FROM agent_intent_dismissals WHERE intent_id=%s",
    ):
        with pytest.raises(InsufficientPrivilege):
            drafted["env"]["admin"].execute(statement, (record.intent_id,))
    assert per_intent(drafted, "agent_intent_dismissals") == 1


def test_concurrent_confirm_and_dismiss_settle_to_exactly_one_state(drafted):
    def run_confirm():
        try:
            return confirm(drafted)
        except ManagerContractConflict:
            return "dismissed-first"

    def run_dismiss():
        try:
            return dismiss(drafted)
        except ManagerContractConflict:
            return "accepted-first"

    with ThreadPoolExecutor(max_workers=2) as pool:
        confirmed, dismissed = pool.submit(run_confirm), pool.submit(run_dismiss)
        accepted, dismissal = confirmed.result(), dismissed.result()
    snapshots = per_intent(drafted, "agent_accepted_intent_snapshots")
    dismissals = per_intent(drafted, "agent_intent_dismissals")
    assert (snapshots, dismissals) in {(1, 0), (0, 1)}
    if snapshots:
        assert accepted != "dismissed-first" and dismissal == "accepted-first"
        assert count(drafted["env"], "manager_cases") == 1
    else:
        assert accepted == "dismissed-first" and dismissal != "accepted-first"
        assert count(drafted["env"], "manager_cases") == 0


def test_app_role_cannot_snapshot_a_dismissed_intent_even_bypassing_the_repository(drafted):
    """0144 DEFINER 트리거: app 역할의 RLS가 기각 행을 숨겨도 snapshot 삽입을 막습니다."""
    env = drafted["env"]
    record = dismiss(drafted)
    tenant = drafted["access"].tenant_id
    assert per_intent(drafted, "agent_intent_dismissals") == 1

    def raw_snapshot(intent_id):
        with env["app"]() as conn, conn.transaction():
            # 소유자 JWT 없이 테넌트 범위만 둔다: 비공개 기각 행은 이 세션에 보이지 않는다.
            GucTenantScope(tenant).apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"{tenant}:intent-confirm",),
                )
                cur.execute(
                    "SELECT current_user,rolsuper,rolbypassrls,app.current_tenant_id()::text,"
                    "app.current_actor_id() FROM pg_roles WHERE rolname=current_user"
                )
                assert cur.fetchone() == ("app", False, False, tenant, None)
                cur.execute(
                    "SELECT count(*) FROM agent_intent_dismissals "
                    "WHERE tenant_id=%s AND intent_id=%s",
                    (tenant, record.intent_id),
                )
                assert cur.fetchone()[0] == 0
                cur.execute(
                    "INSERT INTO agent_accepted_intent_snapshots(tenant_id,intent_id) "
                    "VALUES (%s,%s)",
                    (tenant, intent_id),
                )

    with pytest.raises(InsufficientPrivilege, match="dismissed intent cannot become accepted"):
        raw_snapshot(record.intent_id)
    # 대조: 기각되지 않은 intent는 기각 방어가 아닌 다른 이유로 실패한다.
    with pytest.raises(Exception) as other:
        raw_snapshot(str(uuid4()))
    assert "dismissed intent" not in str(other.value)
    assert "intent writer requires its existing tenant fence" not in str(other.value)


@pytest.mark.parametrize(
    "change",
    [dict(preview_hash="f" * 64), dict(draft_version=2), dict(owner="other")],
)
def test_raw_dismissal_must_bind_the_owners_exact_current_review(drafted, change):
    env = drafted["env"]
    d = drafted["draft"]
    access = drafted["access"]
    row = dict(
        preview_hash=intent_preview_hash(d),
        draft_version=d.version,
        owner=access.actor_id,
    )
    if change.get("owner") == "other":
        change = dict(owner=drafted["other"].actor_id)
    row.update(change)

    def insert(values):
        with env["app"]() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"{access.tenant_id}:intent-confirm",),
                )
                cur.execute(
                    "INSERT INTO agent_intent_dismissals(tenant_id,intent_id,draft_version,"
                    "preview_hash,owner_actor_id,dismissal_id,idempotency_key,request_hash) "
                    "VALUES (%s,%s,%s,%s,%s,%s,'raw-key',%s)",
                    (
                        access.tenant_id,
                        d.intent_id,
                        values["draft_version"],
                        values["preview_hash"],
                        values["owner"],
                        str(uuid4()),
                        "e" * 64,
                    ),
                )

    with pytest.raises(
        InsufficientPrivilege, match="intent dismissal requires the exact current private review"
    ):
        insert(row)
    assert per_intent(drafted, "agent_intent_dismissals") == 0
    # 대조: 소유자의 정확한 현재 검토는 받아들여진다.
    insert(
        dict(preview_hash=intent_preview_hash(d), draft_version=d.version, owner=access.actor_id)
    )
    assert per_intent(drafted, "agent_intent_dismissals") == 1
