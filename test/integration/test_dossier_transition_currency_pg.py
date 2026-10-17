"""dossier 전이별 현재 기준 재검증을 실제 PG 위에서 확인한다 (P71-F031 후보 2).

준비실(dossier)은 만든 시점의 공고 버전, 동의, 보존 기한, 마감 위에 서 있다. 그 기준이 바뀐 뒤에도
상태를 바꾸는 요청을 받으면, 점주는 화면이 숨긴 동작을 API로 계속할 수 있고 옛 기준의 준비가
쌓인다. 이 파일은 상태를 바꾸는 서비스 메서드마다 네 가지 기준이 깨졌을 때의 거절을 고정한다.

구성
1. `test_a_stale_basis_is_refused_and_a_restored_basis_is_accepted`: 여섯 개의 전이(사실 답변,
   문서 선택, 조사 연결, 산출물 부착, 검토, 수기 제출 기록)를 네 가지 깨짐(공고 개정, 마감 경과,
   보존 만료, 동의 철회)으로 각각 확인한다. 같은 준비실에서 기준을 깨뜨리면 거절되고(상태, 버전,
   기록 불변), 기준을 되돌린 같은 요청은 받아들여진다. 즉 거절 원인은 깨진 기준 하나뿐이다.
2. `test_cancel_stays_available_...`: 취소는 기준이 모두 깨진 뒤에도 가능해야 한다.
3. `test_after_submission_...`: 제출 뒤 기록(보완 요청, 결과 기록)은 공고 개정과 마감 경과에
   영향받지 않는다. 동의와 보존 기한은 보완 요청에서 계속 확인한다.
4. HTTP 시험: 개정된 공고의 준비실에서 화면이 숨긴 두 동작을 API도 거절한다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.grant_dossier import DossierArtifact
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ContextFact
from src.infrastructure.api.grants import (
    GrantDossierAnswersBody,
    GrantDossierConflict,
    GrantDossierManualSubmissionBody,
    GrantDossierReviewBody,
    GrantDossierSupplementBody,
    PostgresGrantService,
    SafeFactAnswerBody,
)
from src.infrastructure.api.main import create_app
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.builders import make_policy, make_run_context
from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)
_AFTER_DEADLINE = datetime(2026, 8, 1, 12, tzinfo=UTC)  # 마감 2026-07-30(KST) 뒤
_OWNER = "currency-owner"
_OPPORTUNITY = "62000000-0000-0000-0000-0000000000f1"
_CONSENT = "72000000-0000-0000-0000-0000000000f1"
_DOCUMENT = "document:approved:business-registration"
_TITLE = "지원 공고"
_REVISED_TITLE = "지원 공고 (개정)"
_TICK_LEASE = "currency-tick-1"
_JOB_WORKER = "currency-worker-1"
_BUDGET_CAPS = {
    "max_turns": 8,
    "step_budget": 40,
    "max_input_tokens": 100,
    "max_output_tokens": 100,
    "max_cost_krw": 100,
    "max_no_progress_turns": 3,
    "max_repeated_tool_calls": 4,
}
_USAGE = {
    "model_calls": 1,
    "tool_calls": 0,
    "subagent_calls": 0,
    "input_tokens": 10,
    "output_tokens": 10,
    "cost_krw": 1,
    "latency_ms": 10,
}


class _Clock:
    def __init__(self) -> None:
        self.now = _NOW

    def __call__(self) -> datetime:
        return self.now


@dataclass
class Env:
    client: TestClient
    admin: Any
    factory: Callable[[], Any]
    service: PostgresGrantService
    clock: _Clock
    identity: ProductIdentity
    run_store: Any

    def source_version(self) -> str:
        response = self.client.get(
            f"/v1/grants/opportunities/{_OPPORTUNITY}",
            headers=_AUTH,
            params={"storeId": DB_STORE_A},
        )
        assert response.status_code == 200, response.text
        return str(response.json()["data"]["source_version"])

    def case(self, case_id: str) -> dict[str, Any]:
        row = self.admin.execute(
            "SELECT state,version,deep_agent_job_id::text AS job_id,retention_until "
            "FROM grant_dossier_cases WHERE tenant_id=%s AND case_id=%s",
            (DB_TENANT_A, case_id),
        ).fetchone()
        assert row is not None
        return dict(row)

    def rows_written(self, case_id: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for table in (
            "grant_dossier_answers",
            "grant_dossier_document_selections",
            "grant_dossier_artifacts",
            "grant_dossier_reviews",
            "grant_dossier_manual_attestations",
            "grant_dossier_supplements",
        ):
            row = self.admin.execute(
                f"SELECT count(*) AS n FROM {table} WHERE tenant_id=%s AND case_id=%s",
                (DB_TENANT_A, case_id),
            ).fetchone()
            counts[table] = int(row["n"])
        return counts


_AUTH = {"Authorization": "Bearer owner"}


@pytest.fixture
def env(pg_admin, app_conn_factory, run_store) -> Env:
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,biz_type,region,annual_revenue_krw,"
        "employee_count,onboarding_state) "
        "VALUES (%s,%s,'A','음식점','서울',50000000,4,'STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state,plan_ref,billable_stores) "
        "VALUES (%s,%s,'PAYMENT_ACTIVE','dossier-currency-test-contract',1)",
        (str(uuid4()), DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, _OWNER, DB_STORE_A),
    )
    pg_admin.execute(
        "INSERT INTO consent_records(id,tenant_id,subject_id,purpose,channel,status,version) "
        "VALUES (%s,%s,%s,'grant_application_preparation','product','granted','v1')",
        (_CONSENT, DB_TENANT_A, _OWNER),
    )
    pg_admin.execute(
        "INSERT INTO grants_catalog(id,tenant_id,external_id,title,source,source_url,"
        "source_type,trust_level,injection_policy,confidence,ttl_days,extracted_at,"
        "biz_type,region,apply_end,requirement_axes_extracted) VALUES "
        "(%s,NULL,'dossier-currency',%s,"
        "'bizinfo','https://official.example/dossier-currency','official_api','official',"
        "'allow',0.95,30,%s,'음식점','서울','20260730',"
        "jsonb_build_array('biz_type','region','annual_revenue_krw','employee_count'))",
        (_OPPORTUNITY, _TITLE, _NOW),
    )
    identity = ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)
    clock = _Clock()
    service = PostgresGrantService(app_conn_factory, clock=clock)
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identity,
            grant_service=service,
        )
    )
    return Env(client, pg_admin, app_conn_factory, service, clock, identity, run_store)


# --------------------------------------------------------------------------- 상태 만들기


def _open_case(
    env: Env, idem: str, *, fields: list[str], retention_until: datetime | None = None
) -> str:
    response = env.client.post(
        f"/v1/grants/{_OPPORTUNITY}/dossiers",
        headers=_AUTH,
        json={
            "store_id": DB_STORE_A,
            "expected_source_version": env.source_version(),
            "goal_ref": f"goal:grant-preparation:{idem}",
            "consent_ref": f"consent:{_CONSENT}",
            # DB 보존 게이트는 실시간 now()를 쓴다. 서비스 시계와 무관하게 만료되지 않는 값이다.
            "retention_until": (
                retention_until or datetime.now(UTC) + timedelta(days=30)
            ).isoformat(),
            "missing_fact_fields": fields,
            "document_candidates": [{"document_ref": _DOCUMENT, "source_sha256": "b" * 64}],
            "idempotency_key": f"dossier:currency:{idem}",
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["data"]["case_id"])


@dataclass(frozen=True)
class _Job:
    job_id: str
    scope: GucTenantScope
    store: Any


def _enqueue_job(env: Env, case_id: str, *, link: bool) -> _Job:
    """운영과 같은 생산자로 조사 job을 올린다. `link=False`면 케이스에 결속하지 않는다."""
    from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
    from src.infrastructure.agents.dossier_link_seam import PostgresDossierJobLink
    from src.infrastructure.agents.dossier_producer import DossierResearchProducer

    scope = GucTenantScope(DB_TENANT_A)
    ctx = make_run_context(
        tenant_id=DB_TENANT_A,
        store_id=DB_STORE_A,
        run_id=str(uuid4()),
        capability="mon03",
        lease_owner=_TICK_LEASE,
        run_version=0,
    )
    ctx = replace(
        ctx,
        policy=make_policy(
            tenant_id=DB_TENANT_A, provider_allowlist=("openai",), budget_caps=_BUDGET_CAPS
        ),
    )
    env.run_store.create(ctx.identity, ctx.policy, scope, capability="mon03")
    with env.factory() as conn, conn.transaction():
        scope.apply(conn)
        conn.execute(
            "UPDATE graph_runs SET lease_owner=%s, lease_expires_at=now() + interval '10 minutes' "
            "WHERE tenant_id=%s AND run_id=%s",
            (_TICK_LEASE, DB_TENANT_A, ctx.identity.run_id),
        )
    state = env.run_store.load(ctx.identity.run_id, scope)
    assert state.policy is not None
    ctx = replace(ctx, identity=state.identity, policy=state.policy)
    store = PostgresDeepAgentJobStore(env.factory)
    producer = DossierResearchProducer(
        ctx=ctx,
        scope=scope,
        store=store,
        link_job=(
            PostgresDossierJobLink(env.factory, scope, lambda: _NOW)
            if link
            else (lambda case_id, job_id: None)
        ),
    )
    job_ref = producer.request(
        case_id=case_id,
        facts=(ContextFact("safe-fact:a", "연매출 1억", "https://x/1", "internal", "trusted"),),
    )
    return _Job(job_ref.removeprefix("deep-agent-job:"), scope, store)


def _complete_job(job: _Job) -> str:
    assert job.store.claim_next(worker_id=_JOB_WORKER, scope=job.scope) is not None
    result_ref = f"storage:dossier/{job.job_id}.json"
    job.store.complete(
        job_id=job.job_id,
        worker_id=_JOB_WORKER,
        result_ref=result_ref,
        output_schema_ref="schema:mon03-dossier.v1",
        output_digest="a" * 64,
        artifact_refs=(),
        provenance_refs=("safe-fact:a",),
        usage=_USAGE,
        scope=job.scope,
    )
    return result_ref


def _artifact() -> DossierArtifact:
    return DossierArtifact(
        version=1,
        content_ref="artifact:dossier:currency",
        schema_version="mon03-dossier.v1",
        field_evidence_map=(("employee_count", "safe-fact:employee-count"),),
        citations=("https://official.example/dossier-currency",),
        unresolved_conflicts=(),
        policy_snapshot_ref="policy-snapshot:currency",
    )


@dataclass
class Target:
    case_id: str
    act: Callable[[], Any]
    """깨진 기준 아래에서 호출하면 거절되어야 하는 상태 전이 한 번."""


def _version(env: Env, case_id: str) -> int:
    return int(env.case(case_id)["version"])


def _facts_needed(env: Env, action: str) -> Target:
    case_id = _open_case(env, f"facts-{action}", fields=["employee_count"])
    assert env.case(case_id)["state"] == "facts_needed"
    if action == "answer":

        def answer() -> Any:
            return env.service.answer_dossier(
                env.identity,
                case_id=case_id,
                body=GrantDossierAnswersBody(
                    expected_version=_version(env, case_id),
                    answers=(
                        SafeFactAnswerBody(
                            field="employee_count",
                            safe_fact_ref="safe-fact:employee-count:sha256",
                            source_sha256="c" * 64,
                        ),
                    ),
                ),
            )

        return Target(case_id, answer)

    def select() -> Any:
        return env.service.select_dossier_document(
            env.identity,
            case_id=case_id,
            document_ref=_DOCUMENT,
            expected_version=_version(env, case_id),
        )

    return Target(case_id, select)


def _link_target(env: Env) -> Target:
    case_id = _open_case(env, "link", fields=[])
    assert env.case(case_id)["state"] == "matched_candidate"
    job = _enqueue_job(env, case_id, link=False)
    assert env.case(case_id)["job_id"] is None

    def link() -> Any:
        return env.service.link_dossier_job(
            env.identity,
            case_id=case_id,
            expected_version=_version(env, case_id),
            job_id=job.job_id,
        )

    return Target(case_id, link)


def _researched_case(env: Env, idem: str) -> tuple[str, str]:
    """조사 job이 완료된 `dossier_researching` 케이스와 결과 참조."""
    case_id = _open_case(env, idem, fields=[])
    job = _enqueue_job(env, case_id, link=True)
    assert env.case(case_id)["state"] == "dossier_researching"
    return case_id, _complete_job(job)


def _attach(env: Env, case_id: str, result_ref: str) -> Any:
    return env.service.attach_dossier_artifact(
        env.identity,
        case_id=case_id,
        expected_version=_version(env, case_id),
        artifact=_artifact(),
        deep_agent_result_ref=result_ref,
    )


def _attach_target(env: Env) -> Target:
    case_id, result_ref = _researched_case(env, "attach")
    return Target(case_id, lambda: _attach(env, case_id, result_ref))


def _review(env: Env, case_id: str) -> Any:
    return env.service.review_dossier(
        env.identity,
        case_id=case_id,
        body=GrantDossierReviewBody(
            expected_version=_version(env, case_id),
            review_ref="review:currency",
            reviewed_at=env.clock.now,
        ),
    )


def _draft_ready_case(env: Env, idem: str) -> str:
    case_id, result_ref = _researched_case(env, idem)
    _attach(env, case_id, result_ref)
    assert env.case(case_id)["state"] == "draft_ready"
    return case_id


@pytest.mark.parametrize("action", ["review", "manual"])
@pytest.mark.parametrize("expired_basis", ["deadline", "retention"])
def test_backdated_human_record_cannot_bypass_current_preparation_authority(
    env, action, expired_basis
):
    case_id = (_draft_ready_case if action == "review" else _ready_case)(env, "backdated")
    recorded_at = env.clock.now
    if expired_basis == "deadline":
        deadline = env.admin.execute(
            "SELECT deadline FROM grant_dossier_cases WHERE case_id=%s", (case_id,)
        ).fetchone()["deadline"]
        env.clock.now = deadline + timedelta(seconds=1)
    else:
        env.clock.now = env.case(case_id)["retention_until"] + timedelta(seconds=1)
    before = env.case(case_id), env.rows_written(case_id)
    with pytest.raises(GrantDossierConflict, match="deadline|retention"):
        if action == "review":
            env.service.review_dossier(
                env.identity,
                case_id=case_id,
                body=GrantDossierReviewBody(
                    expected_version=_version(env, case_id),
                    review_ref="review:backdated",
                    reviewed_at=recorded_at,
                ),
            )
        else:
            env.service.attest_manual_submission(
                env.identity,
                case_id=case_id,
                body=GrantDossierManualSubmissionBody(
                    expected_version=_version(env, case_id),
                    portal="합성 포털",
                    receipt_or_reference="synthetic-receipt",
                    submitted_at=recorded_at,
                    attachment_refs=(),
                ),
            )
    assert (env.case(case_id), env.rows_written(case_id)) == before


def test_draft_attachment_uses_the_product_app_role_without_table_update_privileges(env: Env):
    with env.factory() as conn:
        permissions = conn.execute(
            "SELECT has_table_privilege(current_user,'deep_agent_results','UPDATE'),"
            "has_table_privilege(current_user,'deep_agent_results','DELETE')"
        ).fetchone()
    assert permissions == (False, False)
    case_id, result_ref = _researched_case(env, "app-attachment")
    result = env.service.attach_dossier_artifact(
        env.identity,
        case_id=case_id,
        expected_version=_version(env, case_id),
        artifact=_artifact(),
        deep_agent_result_ref=result_ref,
    )
    assert result.data.state == "draft_ready"
    assert env.case(case_id)["state"] == "draft_ready"


def _review_target(env: Env) -> Target:
    case_id = _draft_ready_case(env, "review")
    return Target(case_id, lambda: _review(env, case_id))


def _manual(env: Env, case_id: str) -> Any:
    return env.service.attest_manual_submission(
        env.identity,
        case_id=case_id,
        body=GrantDossierManualSubmissionBody(
            expected_version=_version(env, case_id),
            submitted_at=env.clock.now,
            portal="bizinfo",
            receipt_or_reference="manual-only",
        ),
    )


def _ready_case(env: Env, idem: str) -> str:
    case_id = _draft_ready_case(env, idem)
    _review(env, case_id)
    assert env.case(case_id)["state"] == "ready_for_user_submission"
    return case_id


def _manual_target(env: Env) -> Target:
    case_id = _ready_case(env, "manual")
    return Target(case_id, lambda: _manual(env, case_id))


def _submitted_case(env: Env, idem: str) -> str:
    case_id = _ready_case(env, idem)
    _manual(env, case_id)
    assert env.case(case_id)["state"] == "submitted_manually"
    return case_id


_TARGETS: dict[str, Callable[[Env], Target]] = {
    "answer_facts": lambda env: _facts_needed(env, "answer"),
    "select_document": lambda env: _facts_needed(env, "select"),
    "link_job": _link_target,
    "attach_artifact": _attach_target,
    "review": _review_target,
    "manual_submission": _manual_target,
}


# --------------------------------------------------------------------------- 기준 깨뜨리기


@dataclass(frozen=True)
class Break:
    apply: Callable[[Env, str], None]
    restore: Callable[[Env, str], None]
    error: type[Exception]
    message: str


def _revise_notice(env: Env, _case_id: str) -> None:
    env.admin.execute(
        "UPDATE grants_catalog SET title=%s WHERE id=%s", (_REVISED_TITLE, _OPPORTUNITY)
    )


def _unrevise_notice(env: Env, _case_id: str) -> None:
    env.admin.execute("UPDATE grants_catalog SET title=%s WHERE id=%s", (_TITLE, _OPPORTUNITY))


def _pass_deadline(env: Env, _case_id: str) -> None:
    env.clock.now = _AFTER_DEADLINE


def _reset_clock(env: Env, _case_id: str) -> None:
    env.clock.now = _NOW


def _expire_retention(env: Env, case_id: str) -> None:
    env.clock.now = env.case(case_id)["retention_until"] + timedelta(hours=1)


def _withdraw_consent(env: Env, _case_id: str) -> None:
    env.admin.execute("UPDATE consent_records SET status='revoked' WHERE id=%s", (_CONSENT,))


def _regrant_consent(env: Env, _case_id: str) -> None:
    env.admin.execute("UPDATE consent_records SET status='granted' WHERE id=%s", (_CONSENT,))


_BREAKS: dict[str, Break] = {
    "notice_revised": Break(
        _revise_notice, _unrevise_notice, GrantDossierConflict, "grant source version changed"
    ),
    "deadline_passed": Break(_pass_deadline, _reset_clock, GrantDossierConflict, "deadline passed"),
    "retention_expired": Break(
        _expire_retention, _reset_clock, GrantDossierConflict, "retention expired"
    ),
    "consent_withdrawn": Break(_withdraw_consent, _regrant_consent, PermissionDenied, "consent"),
}


@pytest.mark.parametrize("breaker", list(_BREAKS))
@pytest.mark.parametrize("transition", list(_TARGETS))
def test_a_stale_basis_is_refused_and_a_restored_basis_is_accepted(
    env: Env, transition: str, breaker: str
) -> None:
    target = _TARGETS[transition](env)
    broken = _BREAKS[breaker]
    before_case = env.case(target.case_id)
    before_rows = env.rows_written(target.case_id)

    broken.apply(env, target.case_id)
    with pytest.raises(broken.error, match=broken.message):
        target.act()
    # 거절된 요청은 아무것도 남기지 않는다.
    assert env.case(target.case_id) == before_case
    assert env.rows_written(target.case_id) == before_rows

    # 대조: 같은 케이스, 같은 요청이 기준을 되돌리면 받아들여진다. 거절 원인이 깨진 기준 하나뿐이다.
    broken.restore(env, target.case_id)
    target.act()
    assert _version(env, target.case_id) == int(before_case["version"]) + 1


# --------------------------------------------------------------------------- 취소는 막지 않는다


def _cancel_targets() -> dict[str, Callable[[Env], str]]:
    def researching(env: Env) -> str:
        case_id = _open_case(env, "cancel-researching", fields=[])
        _enqueue_job(env, case_id, link=True)
        assert env.case(case_id)["state"] == "dossier_researching"
        return case_id

    def facts_needed(env: Env) -> str:
        return _open_case(env, "cancel-facts", fields=["employee_count"])

    def matched(env: Env) -> str:
        return _open_case(env, "cancel-matched", fields=[])

    return {
        "facts_needed": facts_needed,
        "matched_candidate": matched,
        "dossier_researching": researching,
        "draft_ready": lambda env: _draft_ready_case(env, "cancel-draft"),
        "ready_for_user_submission": lambda env: _ready_case(env, "cancel-ready"),
    }


@pytest.mark.parametrize("state", list(_cancel_targets()))
def test_cancel_stays_available_after_every_basis_has_broken(env: Env, state: str) -> None:
    """개정, 마감 경과, 보존 만료, 동의 철회가 모두 겹쳐도 점주는 준비실을 닫을 수 있다.

    닫을 수 없으면 낡은 준비실이 조사 대상과 알림에 계속 남는다. 닫는 동작은 새 처리를 시작하지
    않으므로 현재 기준을 요구하지 않는다.
    """
    case_id = _cancel_targets()[state](env)
    job_id = env.case(case_id)["job_id"]
    for name in ("notice_revised", "retention_expired", "consent_withdrawn"):
        _BREAKS[name].apply(env, case_id)

    result = env.service.cancel_dossier(
        env.identity, case_id=case_id, expected_version=_version(env, case_id)
    )

    assert result.data.state.value == "cancelled"
    assert result.data.source_changed is True
    assert env.case(case_id)["state"] == "cancelled"
    if job_id is not None:
        job = env.admin.execute(
            "SELECT status FROM deep_agent_jobs WHERE tenant_id=%s AND job_id=%s",
            (DB_TENANT_A, job_id),
        ).fetchone()
        # 조사 중이던 job만 닫힌다. 이미 완료된 job과 그 결과는 취소가 건드리지 않는다.
        assert job["status"] == ("cancelled" if state == "dossier_researching" else "completed")


# --------------------------------------------------------------------------- 제출 뒤 기록


def _supplement(env: Env, case_id: str, ref: str) -> Any:
    return env.service.record_supplement(
        env.identity,
        case_id=case_id,
        body=GrantDossierSupplementBody(
            expected_version=_version(env, case_id),
            request_ref=f"manual-supplement:{ref}",
            missing_fact_fields=("employee_count",),
            recorded_at=env.clock.now,
        ),
    )


def test_after_submission_a_supplement_request_does_not_need_the_notice_to_be_current(
    env: Env,
) -> None:
    """보완 요청은 이미 낸 신청서에 대한 기관의 회신이다. 공고 개정과 마감 경과와 무관하다.

    화면 계약(`record_supplement_request`는 `usable`과 무관하게 제공)과 같다. 기록 시각은
    마감 뒤여도 받아들이고, 동의와 보존 기한은 계속 확인한다.
    """
    case_id = _submitted_case(env, "supplement")
    _revise_notice(env, case_id)
    _pass_deadline(env, case_id)

    result = _supplement(env, case_id, "after-revision")

    assert result.data.state.value == "supplement_requested"
    assert result.data.source_changed is True
    assert result.data.deadline_passed is True


@pytest.mark.parametrize("breaker", ["retention_expired", "consent_withdrawn"])
def test_after_submission_a_supplement_request_still_needs_consent_and_retention(
    env: Env, breaker: str
) -> None:
    case_id = _submitted_case(env, f"supplement-{breaker}")
    broken = _BREAKS[breaker]
    broken.apply(env, case_id)
    before = env.case(case_id)

    with pytest.raises(broken.error, match=broken.message):
        _supplement(env, case_id, breaker)

    assert env.case(case_id) == before


def test_after_submission_a_result_can_be_recorded_for_a_revised_notice(env: Env) -> None:
    """결과 통보는 마감 뒤에 온다. 훅은 공고 버전과 마감을 보지 않는다."""
    case_id = _submitted_case(env, "result")
    _revise_notice(env, case_id)
    _pass_deadline(env, case_id)

    result = env.service.record_dossier_result(
        env.identity,
        case_id=case_id,
        expected_version=_version(env, case_id),
        result_ref="grant-result:currency",
        outcome="unknown",
        source_basis="manual_attestation",
    )

    assert result.data.state.value == "result_recorded"


# --------------------------------------------------------------------------- 생성과 HTTP


def test_a_dossier_cannot_be_opened_against_a_notice_version_that_was_revised(env: Env) -> None:
    stale_version = env.source_version()
    _revise_notice(env, "")
    response = env.client.post(
        f"/v1/grants/{_OPPORTUNITY}/dossiers",
        headers=_AUTH,
        json={
            "store_id": DB_STORE_A,
            "expected_source_version": stale_version,
            "goal_ref": "goal:grant-preparation:stale",
            "consent_ref": f"consent:{_CONSENT}",
            "retention_until": (datetime.now(UTC) + timedelta(days=30)).isoformat(),
            "missing_fact_fields": [],
            "document_candidates": [],
            "idempotency_key": "dossier:currency:stale",
        },
    )
    assert response.status_code == 409, response.text


def test_the_api_refuses_what_the_screen_hides_for_a_revised_notice(env: Env) -> None:
    """화면은 개정된 공고의 준비실에 취소만 남긴다. API도 사실 답변과 문서 선택을 받지 않는다."""
    answer_case = _open_case(env, "http-answer", fields=["employee_count"])
    select_case = _open_case(env, "http-select", fields=["employee_count"])
    _revise_notice(env, "")

    detail = env.client.get(f"/v1/grants/dossiers/{answer_case}", headers=_AUTH)
    assert detail.json()["data"]["source_changed"] is True
    assert detail.json()["available_actions"] == ["cancel"]

    answered = env.client.post(
        f"/v1/grants/dossiers/{answer_case}/answers",
        headers=_AUTH,
        json={
            "expected_version": 1,
            "answers": [
                {
                    "field": "employee_count",
                    "safe_fact_ref": "safe-fact:employee-count:sha256",
                    "source_sha256": "c" * 64,
                }
            ],
        },
    )
    selected = env.client.post(
        f"/v1/grants/dossiers/{select_case}/documents/{_DOCUMENT}/select",
        headers=_AUTH,
        json={"expected_version": 1},
    )

    assert answered.status_code == 409, answered.text
    assert selected.status_code == 409, selected.text
    assert env.case(answer_case)["version"] == 1
    assert env.case(select_case)["version"] == 1


# --------------------------------------------------------------------------- tick 조사 대상 선별


def _research_ready(env: Env) -> list[str]:
    from src.infrastructure.agents.dossier_producer import PostgresResearchReadyCases

    selected = PostgresResearchReadyCases(env.factory, clock=env.clock)(
        DB_STORE_A, GucTenantScope(DB_TENANT_A)
    )
    return [item.case_id for item in selected]


@pytest.mark.parametrize("breaker", ["notice_revised", "consent_withdrawn", "deadline_passed"])
def test_the_tick_does_not_start_research_for_a_case_whose_basis_is_stale(
    env: Env, breaker: str
) -> None:
    """tick 은 제품 API 를 거치지 않고 조사 job 을 올린다. 같은 기준을 선별 단계에서 확인해야 한다.

    선별하지 않으면 개정된 공고나 철회된 동의에 대해 모델 예산을 쓰는 job 이 만들어지고, 그 결과는
    `attach_dossier_artifact` 의 현재 기준 확인에서 거절된다.
    """
    case_id = _open_case(env, f"tick-{breaker}", fields=[])
    assert _research_ready(env) == [case_id]  # 대조: 기준이 맞으면 선별된다.

    _BREAKS[breaker].apply(env, case_id)
    assert _research_ready(env) == []

    _BREAKS[breaker].restore(env, case_id)
    assert _research_ready(env) == [case_id]


def test_the_tick_does_not_start_research_for_a_case_past_its_retention(env: Env) -> None:
    kept = _open_case(env, "tick-kept", fields=[])
    # 같은 합성 시계에서 보존 기한을 지나며, 살아 있는 준비실의 마감은 아직 남아 있습니다.
    expired = _open_case(env, "tick-expired", fields=[], retention_until=_NOW + timedelta(days=1))
    env.clock.now = _NOW + timedelta(days=2)

    assert _research_ready(env) == [kept]
    assert expired not in _research_ready(env)


@pytest.mark.parametrize("days_until_deadline", [-1, 1])
def test_production_selector_uses_db_time_without_a_clock_override(
    env: Env, days_until_deadline: int
) -> None:
    from src.infrastructure.agents.dossier_producer import PostgresResearchReadyCases

    now = env.admin.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    env.clock.now = now - timedelta(days=3)
    env.admin.execute(
        "UPDATE grants_catalog SET apply_end=%s,extracted_at=%s WHERE id=%s",
        (
            (now + timedelta(days=days_until_deadline)).strftime("%Y%m%d"),
            env.clock.now,
            _OPPORTUNITY,
        ),
    )
    case_id = _open_case(
        env, f"db-time-{days_until_deadline}", fields=[], retention_until=now + timedelta(days=30)
    )
    ready = PostgresResearchReadyCases(env.factory)(DB_STORE_A, GucTenantScope(DB_TENANT_A))
    assert [case.case_id for case in ready] == ([case_id] if days_until_deadline > 0 else [])
