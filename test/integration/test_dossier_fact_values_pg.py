"""Grouped missing questions capture actual immutable preparation values."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from src.domain.interfaces.ports import ModelToolCall
from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
from src.infrastructure.agents.dossier_link_seam import PostgresDossierJobLink
from src.infrastructure.agents.dossier_producer import (
    DossierResearchProducer,
    PostgresResearchReadyCases,
)
from src.infrastructure.composition import config, parts
from src.infrastructure.composition.runtime import build_dossier_worker
from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.builders import make_model_usage
from test.integration.test_dossier_entry_context_pg import open_web_case
from test.integration.test_dossier_runner_pg import _seed_budgeted_parent
from test.integration.test_dossier_transition_currency_pg import _AUTH, _OPPORTUNITY
from test.integration.test_dossier_transition_currency_pg import env as currency_env  # noqa: F401

pytestmark = [pytest.mark.integration, pytest.mark.security]


@pytest.fixture
def env(currency_env):  # noqa: F811 - imported fixture is resolved by pytest
    from datetime import UTC, datetime, timedelta

    # The new guidance DB guard checks actual time, independently of the API test clock.
    currency_env.admin.execute(
        "UPDATE grants_catalog SET apply_end=%s WHERE id=%s",
        ((datetime.now(UTC) + timedelta(days=60)).strftime("%Y%m%d"), _OPPORTUNITY),
    )
    return currency_env


@pytest.mark.parametrize("stale", ["consent", "source", "deadline"])
def test_lost_answer_response_cannot_recreate_guidance_after_its_basis_ends(env, stale):
    from datetime import timedelta

    from src.infrastructure.api.grants import GrantDossierAnswersBody

    from test.integration.test_dossier_transition_currency_pg import _withdraw_consent

    env.admin.execute("UPDATE stores SET employee_count=NULL WHERE id=%s", (env.identity.store_id,))
    case_id = open_web_case(env)
    body = GrantDossierAnswersBody(
        **answer_body(env, case_id, [{"field": "employee_count", "value": 4}])
    )
    original = env.service._case_projector
    env.service._case_projector = SimpleNamespace(
        project_in_transaction=lambda *a, **kw: (_ for _ in ()).throw(
            RuntimeError("lost projection")
        )
    )
    with pytest.raises(RuntimeError, match="lost projection"):
        env.service.answer_dossier(env.identity, case_id=case_id, body=body)
    env.service._case_projector = original
    if stale == "consent":
        _withdraw_consent(env, case_id)
    elif stale == "source":
        env.admin.execute("UPDATE grants_catalog SET title='revised' WHERE id=%s", (_OPPORTUNITY,))
    else:
        env.clock.now += timedelta(days=180)
    before = env.admin.execute(
        "SELECT version,next_user_action FROM manager_cases WHERE source_ref=%s",
        (f"grant-dossier:{case_id}",),
    ).fetchone()
    if stale == "consent":
        from src.domain.errors import PermissionDenied

        with pytest.raises(PermissionDenied):
            env.service.answer_dossier(env.identity, case_id=case_id, body=body)
    else:
        replay = env.service.answer_dossier(env.identity, case_id=case_id, body=body)
        assert "review_for_manual_submission" not in replay.available_actions
    after = env.admin.execute(
        "SELECT version,next_user_action FROM manager_cases WHERE source_ref=%s",
        (f"grant-dossier:{case_id}",),
    ).fetchone()
    assert after == before
    assert env.rows_written(case_id)["grant_dossier_answers"] == 1


def answer_body(env, case_id, answers, *, key="answers:validation"):
    return {
        "expected_version": env.case(case_id)["version"],
        "idempotency_key": key,
        "answers": answers,
    }


def test_value_rows_are_append_only_and_hidden_after_consent_withdrawal(env):
    from psycopg.errors import InsufficientPrivilege

    from test.conftest import DB_TENANT_B
    from test.integration.test_dossier_transition_currency_pg import _withdraw_consent

    env.admin.execute("UPDATE stores SET employee_count=NULL WHERE id=%s", (env.identity.store_id,))
    case_id = open_web_case(env)
    saved = env.client.post(
        f"/v1/grants/dossiers/{case_id}/answers",
        headers=_AUTH,
        json=answer_body(env, case_id, [{"field": "employee_count", "value": 4}]),
    )
    assert saved.status_code == 200, saved.text
    for mutation in [
        "UPDATE grant_dossier_fact_values SET fact_text='{}'",
        "DELETE FROM grant_dossier_fact_values",
    ]:
        with env.factory() as conn, conn.transaction():
            env.service._scope(env.identity).apply(conn)
            with pytest.raises(InsufficientPrivilege), conn.transaction():
                conn.execute(mutation)
            assert conn.execute("SELECT count(*) FROM grant_dossier_fact_values").fetchone()[0] == 1
    with env.factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_B).apply(conn)
        assert conn.execute("SELECT count(*) FROM grant_dossier_fact_values").fetchone()[0] == 0
    _withdraw_consent(env, case_id)
    with env.factory() as conn, conn.transaction():
        env.service._scope(env.identity).apply(conn)
        assert conn.execute("SELECT count(*) FROM grant_dossier_fact_values").fetchone()[0] == 0


def test_parallel_identical_answer_posts_create_one_value_and_one_refresh_event(env):
    from concurrent.futures import ThreadPoolExecutor

    from src.infrastructure.api.grants import GrantDossierAnswersBody

    env.admin.execute("UPDATE stores SET employee_count=NULL WHERE id=%s", (env.identity.store_id,))
    case_id = open_web_case(env)
    body = GrantDossierAnswersBody(
        **answer_body(env, case_id, [{"field": "employee_count", "value": 4}])
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(env.service.answer_dossier, env.identity, case_id=case_id, body=body)
            for _ in range(2)
        ]
        responses = [future.result() for future in futures]
    assert responses[0].data.version == responses[1].data.version == 2
    assert env.rows_written(case_id)["grant_dossier_answers"] == 1
    assert (
        env.admin.execute("SELECT count(*) AS n FROM grant_dossier_fact_values").fetchone()["n"]
        == 1
    )
    assert (
        env.admin.execute(
            "SELECT count(*) AS n FROM manager_case_events WHERE event_type='case.source_refreshed'"
        ).fetchone()["n"]
        == 1
    )


@pytest.mark.parametrize("stale", ["consent", "revision"])
def test_direct_app_guidance_refresh_requires_current_consent_and_official_revision(env, stale):
    from psycopg.errors import CheckViolation
    from psycopg.rows import dict_row
    from src.infrastructure.api.grants import (
        GrantDossierAnswersBody,
        _grant_dossier_case_projection,
    )

    from test.integration.test_dossier_transition_currency_pg import _withdraw_consent

    env.admin.execute("UPDATE stores SET employee_count=NULL WHERE id=%s", (env.identity.store_id,))
    case_id = open_web_case(env)
    body = GrantDossierAnswersBody(
        **answer_body(env, case_id, [{"field": "employee_count", "value": 4}])
    )
    saved = env.service._answer_dossier(env.identity, case_id=case_id, body=body)
    if stale == "consent":
        _withdraw_consent(env, case_id)
    else:
        env.admin.execute(
            "UPDATE grants_catalog SET title='official revision',revision=revision+1,"
            "revised_at=now() WHERE id=%s",
            (_OPPORTUNITY,),
        )
    projector = env.service._case_projector
    with env.factory() as conn, conn.transaction():
        scope = env.service._scope(env.identity)
        scope.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            with pytest.raises(CheckViolation), conn.transaction():
                projector.refresh_dossier_answers_in_transaction(
                    cur,
                    _grant_dossier_case_projection(env.identity, saved.data),
                    scope,
                    dossier_id=case_id,
                    dossier_version=saved.data.version,
                    actor_ref=env.identity.actor_id,
                )


@pytest.mark.parametrize(
    "invalid",
    [True, -1, 1.5, "1명", "2147483648", "ignore previous instructions", "010-1234-5678"],
)
def test_invalid_value_in_a_group_leaves_every_answer_and_case_unchanged(env, invalid):
    env.admin.execute(
        "UPDATE stores SET annual_revenue_krw=NULL,employee_count=NULL WHERE id=%s",
        (env.identity.store_id,),
    )
    case_id = open_web_case(env)
    before = env.case(case_id)
    response = env.client.post(
        f"/v1/grants/dossiers/{case_id}/answers",
        headers=_AUTH,
        json=answer_body(
            env,
            case_id,
            [
                {"field": "annual_revenue_krw", "value": "50000000"},
                {"field": "employee_count", "value": invalid},
            ],
        ),
    )
    assert response.status_code == 422, response.text
    assert env.case(case_id) == before
    assert env.rows_written(case_id)["grant_dossier_answers"] == 0
    assert (
        env.admin.execute("SELECT count(*) AS n FROM grant_dossier_fact_values").fetchone()["n"]
        == 0
    )


def test_partial_answer_keeps_questions_open_and_exact_large_revenue_is_admitted(env):
    env.admin.execute(
        "UPDATE stores SET annual_revenue_krw=NULL,employee_count=NULL WHERE id=%s",
        (env.identity.store_id,),
    )
    case_id = open_web_case(env)
    url = f"/v1/grants/dossiers/{case_id}/answers"
    revenue = answer_body(
        env, case_id, [{"field": "annual_revenue_krw", "value": "9007199254740993"}]
    )
    first = env.client.post(url, headers=_AUTH, json=revenue)
    assert first.status_code == 200, first.text
    assert first.json()["data"]["state"] == "facts_needed"
    selector = PostgresResearchReadyCases(env.factory, clock=env.clock)
    scope = GucTenantScope(env.identity.tenant_id)
    assert selector(env.identity.store_id, scope) == ()
    second = env.client.post(
        url,
        headers=_AUTH,
        json=answer_body(
            env, case_id, [{"field": "employee_count", "value": "4"}], key="answers:remaining"
        ),
    )
    assert second.status_code == 200, second.text
    assert second.json()["data"]["state"] == "matched_candidate"
    facts = selector(env.identity.store_id, scope)[0].facts
    assert any(f.text == '{"annual_revenue_krw":9007199254740993}' for f in facts)
    collision = env.client.post(
        url,
        headers=_AUTH,
        json={**revenue, "answers": [{"field": "annual_revenue_krw", "value": "1"}]},
    )
    assert collision.status_code == 409
    replay = env.client.post(url, headers=_AUTH, json=revenue)
    assert replay.status_code == 200, replay.text
    assert replay.json()["data"]["version"] == second.json()["data"]["version"]
    assert env.rows_written(case_id)["grant_dossier_answers"] == 2


def test_answer_replay_recovers_failed_common_case_projection_without_new_writes(env):
    from src.infrastructure.api.grants import GrantDossierAnswersBody

    env.admin.execute("UPDATE stores SET employee_count=NULL WHERE id=%s", (env.identity.store_id,))
    case_id = open_web_case(env)
    body = GrantDossierAnswersBody(
        **answer_body(env, case_id, [{"field": "employee_count", "value": 4}])
    )
    original = env.service._case_projector
    calls = []

    def unavailable(*args, **kwargs):
        calls.append(True)
        raise RuntimeError("synthetic postcommit projector failure")

    env.service._case_projector = SimpleNamespace(project_in_transaction=unavailable)
    with pytest.raises(RuntimeError, match="synthetic postcommit"):
        env.service.answer_dossier(env.identity, case_id=case_id, body=body)
    after_commit = env.case(case_id)
    assert after_commit["state"] == "matched_candidate"
    env.service._case_projector = original
    recovered = env.service.answer_dossier(env.identity, case_id=case_id, body=body)
    assert recovered.data.version == after_commit["version"]
    assert env.rows_written(case_id)["grant_dossier_answers"] == 1
    assert calls == [True]
    common = env.admin.execute(
        "SELECT next_user_action FROM manager_cases WHERE tenant_id=%s AND source_ref=%s "
        "ORDER BY created_at DESC LIMIT 1",
        (env.identity.tenant_id, f"grant-dossier:{case_id}"),
    ).fetchone()
    assert common is not None and common["next_user_action"]["kind"] == "REVIEW"


def test_revoked_creator_keeps_other_manager_read_but_closes_actions_and_selection(env):
    from uuid import uuid4

    from src.domain.errors import PermissionDenied
    from src.infrastructure.api.grants import GrantDossierAnswersBody

    env.admin.execute("UPDATE stores SET employee_count=NULL WHERE id=%s", (env.identity.store_id,))
    case_id = open_web_case(env)
    other = replace(env.identity, actor_id="current-manager", role="store_manager")
    env.admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES(%s,%s,%s,%s,'store_manager','active')",
        (str(uuid4()), other.tenant_id, other.actor_id, other.store_id),
    )
    body = GrantDossierAnswersBody(
        **answer_body(env, case_id, [{"field": "employee_count", "value": 4}])
    )
    env.admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (env.identity.actor_id,),
    )
    retained = env.service.dossier(other, case_id=case_id)
    assert retained.data.case_id == case_id
    assert "answer_safe_facts" not in retained.available_actions
    with pytest.raises(PermissionDenied):
        env.service.answer_dossier(other, case_id=case_id, body=body)
    env.admin.execute(
        "UPDATE tenant_memberships SET status='active' WHERE user_id=%s",
        (env.identity.actor_id,),
    )
    env.service.answer_dossier(other, case_id=case_id, body=body)
    selector = PostgresResearchReadyCases(env.factory, clock=env.clock)
    scope = GucTenantScope(env.identity.tenant_id)
    assert len(selector(env.identity.store_id, scope)) == 1
    env.admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (env.identity.actor_id,),
    )
    assert selector(env.identity.store_id, scope) == ()


def test_web_preparation_groups_missing_values_and_passes_answers_to_research(env):
    env.admin.execute(
        "UPDATE stores SET annual_revenue_krw=NULL,employee_count=NULL WHERE id=%s",
        (env.identity.store_id,),
    )
    case_id = open_web_case(env)
    detail = env.client.get(f"/v1/grants/dossiers/{case_id}", headers=_AUTH).json()
    assert detail["data"]["state"] == "facts_needed"
    assert {item["field"] for item in detail["data"]["questions"]} == {
        "annual_revenue_krw",
        "employee_count",
    }
    scope = GucTenantScope(env.identity.tenant_id)
    selector = PostgresResearchReadyCases(env.factory, clock=env.clock)
    assert selector(env.identity.store_id, scope) == ()
    body = {
        "expected_version": detail["data"]["version"],
        "idempotency_key": "answers:web:1",
        "answers": [
            {"field": "annual_revenue_krw", "value": 50000000},
            {"field": "employee_count", "value": 4},
        ],
    }
    response = env.client.post(f"/v1/grants/dossiers/{case_id}/answers", headers=_AUTH, json=body)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["state"] == "matched_candidate"
    assert all(item["answered"] for item in response.json()["data"]["questions"])
    ready = selector(env.identity.store_id, scope)
    assert len(ready) == 1
    answers = [
        fact for fact in ready[0].facts if fact.fact_ref.startswith("safe-fact:dossier-answer:")
    ]
    assert {fact.text for fact in answers} == {
        '{"annual_revenue_krw":50000000}',
        '{"employee_count":4}',
    }
    assert env.rows_written(case_id)["grant_dossier_answers"] == 2
    replay = env.client.post(f"/v1/grants/dossiers/{case_id}/answers", headers=_AUTH, json=body)
    assert replay.status_code == 200, replay.text
    assert replay.json()["data"]["version"] == response.json()["data"]["version"]
    assert env.rows_written(case_id)["grant_dossier_answers"] == 2


def test_known_notice_with_unknown_store_fact_can_prepare_but_a_failing_answer_cannot_research(env):
    env.admin.execute("UPDATE stores SET employee_count=NULL WHERE id=%s", (env.identity.store_id,))
    env.admin.execute(
        "UPDATE grants_catalog SET min_employee_count=1,max_employee_count=10 WHERE id=%s",
        (_OPPORTUNITY,),
    )
    opportunity = env.client.get(
        f"/v1/grants/opportunities/{_OPPORTUNITY}",
        headers=_AUTH,
        params={"storeId": env.identity.store_id},
    )
    assert opportunity.status_code == 200, opportunity.text
    assert opportunity.json()["data"]["preparation_allowed"] is True
    case_id = open_web_case(env)
    response = env.client.post(
        f"/v1/grants/dossiers/{case_id}/answers",
        headers=_AUTH,
        json={
            "expected_version": env.case(case_id)["version"],
            "idempotency_key": "answer:outside-notice",
            "answers": [{"field": "employee_count", "value": 99}],
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["fact_eligibility_status"] == "fail"
    assert (
        PostgresResearchReadyCases(env.factory, clock=env.clock)(
            env.identity.store_id, GucTenantScope(env.identity.tenant_id)
        )
        == ()
    )


@pytest.mark.parametrize("revoked", [None, "membership", "consent"])
def test_answer_values_reach_native_worker_and_the_human_draft_preview(env, monkeypatch, revoked):
    env.admin.execute("UPDATE stores SET employee_count=NULL WHERE id=%s", (env.identity.store_id,))
    env.admin.execute("UPDATE grants_catalog SET max_employee_count=5 WHERE id=%s", (_OPPORTUNITY,))
    case_id = open_web_case(env)
    answer = env.client.post(
        f"/v1/grants/dossiers/{case_id}/answers",
        headers=_AUTH,
        json={
            "expected_version": 1,
            "idempotency_key": "native-answer-1",
            "answers": [{"field": "employee_count", "value": 4}],
        },
    )
    assert answer.status_code == 200, answer.text
    scope = GucTenantScope(env.identity.tenant_id)
    selected = PostgresResearchReadyCases(env.factory, clock=env.clock)(
        env.identity.store_id, scope
    )[0]
    fact = next(f for f in selected.facts if f.fact_ref.startswith("safe-fact:dossier-answer:"))
    parent = _seed_budgeted_parent(env.run_store, scope, env.admin, env.identity.store_id)
    job_ref = DossierResearchProducer(
        ctx=parent,
        scope=scope,
        store=PostgresDeepAgentJobStore(env.factory),
        link_job=PostgresDossierJobLink(env.factory, scope, env.clock),
    ).request(case_id=case_id, facts=selected.facts, citation_refs=selected.citation_refs)
    env.admin.execute("UPDATE stores SET employee_count=9 WHERE id=%s", (env.identity.store_id,))
    if revoked == "membership":
        env.admin.execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (env.identity.actor_id,),
        )
    elif revoked == "consent":
        from test.integration.test_dossier_transition_currency_pg import _withdraw_consent

        _withdraw_consent(env, case_id)
    calls, objects = [], {}

    def provider(payload):
        calls.append(payload)
        return (
            "",
            make_model_usage(
                input_tokens=10, output_tokens=20, model_name=parent.identity.model_name
            ),
            (
                ModelToolCall(
                    "MON03DossierDraft",
                    {
                        "field_evidence_map": [
                            {"field": "employee_count", "evidence_ref": fact.fact_ref}
                        ],
                        "citations": list(selected.citation_refs),
                        "unresolved_conflicts": [],
                    },
                    "value-draft",
                ),
            ),
        )

    monkeypatch.setattr(config, "_list_tenant_ids", lambda _factory: [scope.tenant_id])
    monkeypatch.setattr(parts, "build_runtime_artifact_resolver", lambda: None)
    worker = build_dossier_worker(
        app_factory=env.factory,
        admin_factory=env.factory,
        storage=SimpleNamespace(
            put=lambda key, body, **kw: objects.__setitem__(key, body), get=objects.__getitem__
        ),
        gateway=StaticModelGateway(
            provider=provider,
            provider_name=parent.policy.provider_allowlist[0],
            model_name=parent.identity.model_name,
            budget_ledger=PostgresModelBudgetLedger(env.factory),
        ),
        worker_id="value-worker",
        clock=env.clock,
    )
    assert worker is not None
    worker = replace(worker, result_projection=replace(worker.result_projection, clock=env.clock))
    result = worker.run_once()
    if revoked:
        assert calls == [] and objects == {}
        assert result["projected_cases"] == []
        assert (
            env.admin.execute(
                "SELECT count(*) AS n FROM model_budget_reservations WHERE deep_agent_job_id=%s",
                (job_ref.removeprefix("deep-agent-job:"),),
            ).fetchone()["n"]
            == 0
        )
        return
    assert result["projected_cases"] == [case_id], result
    assert len(calls) == len(objects) == 1
    detail = env.client.get(f"/v1/grants/dossiers/{case_id}", headers=_AUTH).json()
    preview = detail["data"]["artifacts"][0]["field_previews"][0]
    assert preview["value"] == "4" and preview["source_kind"] == "answer"
    assert detail["data"]["fact_eligibility_status"] == "pass"
    frozen = env.admin.execute(
        "SELECT context_projection FROM deep_agent_jobs WHERE job_id=%s",
        (job_ref.removeprefix("deep-agent-job:"),),
    ).fetchone()["context_projection"]
    assert any(f["text"] == '{"employee_count":4}' for f in frozen["facts"])
