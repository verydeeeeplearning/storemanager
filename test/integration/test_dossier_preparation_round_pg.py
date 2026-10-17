"""A fresh preparation round preserves the original job and submission history."""

from datetime import UTC, datetime, timedelta

import pytest
from src.infrastructure.agents.dossier_producer import PostgresResearchReadyCases
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_dossier_transition_currency_pg import (
    _AUTH,
    _CONSENT,
    _JOB_WORKER,
    _enqueue_job,
    _open_case,
    _submitted_case,
    _withdraw_consent,
)
from test.integration.test_dossier_transition_currency_pg import env as env  # noqa: F401

pytestmark = [pytest.mark.integration, pytest.mark.security]


def parent_case(env, reason):
    if reason == "supplement":
        case_id = _submitted_case(env, "next-round")
        response = env.client.post(
            f"/v1/grants/dossiers/{case_id}/supplements",
            headers=_AUTH,
            json={
                "expected_version": env.case(case_id)["version"],
                "request_ref": "manual-supplement:agency-1",
                "missing_fact_fields": ["employee_count"],
                "recorded_at": env.clock().isoformat(),
            },
        )
        assert response.status_code == 200, response.text
        return case_id
    case_id = _open_case(env, "next-round", fields=[])
    job = _enqueue_job(env, case_id, link=True)
    assert job.store.claim_next(worker_id=_JOB_WORKER, scope=job.scope)
    assert job.store.fail(
        job_id=job.job_id,
        worker_id=_JOB_WORKER,
        status="failed",
        error_code="provider_failure",
        scope=job.scope,
    )
    return case_id


def round_body(env, parent):
    return {
        "expected_version": env.case(parent)["version"],
        "expected_source_version": env.source_version(),
        "consent_ref": f"consent:{_CONSENT}",
        "retention_until": (datetime.now(UTC) + timedelta(days=30)).isoformat(),
        "idempotency_key": "preparation-next-round",
    }


@pytest.mark.parametrize("reason", ["failed", "supplement"])
def test_a_fresh_round_is_idempotent_and_preserves_every_previous_record(env, reason):
    parent = parent_case(env, reason)
    before = env.case(parent), env.rows_written(parent)
    body = round_body(env, parent)
    url = f"/v1/grants/dossiers/{parent}/preparations"
    response = env.client.post(url, headers=_AUTH, json=body)
    assert response.status_code == 201, response.text
    child = response.json()["data"]
    assert child["case_id"] != parent and child["deep_agent_job_ref"] is None
    assert child["state"] == "matched_candidate" and child["version"] == 1
    assert child["artifacts"] == [] and child["manual_submission"] is None
    assert child["document_candidates"] == [] and child["questions"] == []
    assert child["parent_preparation"]["case_id"] == parent
    assert child["parent_preparation"]["reason"] == reason
    assert (env.case(parent), env.rows_written(parent)) == before
    replay = env.client.post(url, headers=_AUTH, json=body)
    assert replay.status_code == 201 and replay.json()["data"]["case_id"] == child["case_id"]
    other = env.client.post(url, headers=_AUTH, json={**body, "idempotency_key": "another-key"})
    assert other.status_code == 409
    selected = PostgresResearchReadyCases(env.factory, clock=env.clock)(
        env.identity.store_id, GucTenantScope(env.identity.tenant_id)
    )
    assert [item.case_id for item in selected] == [child["case_id"]]
    history = env.client.get(f"/v1/grants/dossiers/{parent}", headers=_AUTH).json()["data"]
    assert history["next_preparations"][0]["case_id"] == child["case_id"]


@pytest.mark.parametrize(
    "change", ["stale_version", "stale_source", "revoked", "deadline", "not_terminal"]
)
def test_a_new_round_rejects_stale_or_unapproved_requests_without_creating_a_child(env, change):
    parent = (
        parent_case(env, "failed")
        if change != "not_terminal"
        else _open_case(env, "unfinished", fields=[])
    )
    body = round_body(env, parent)
    if change == "stale_version":
        body["expected_version"] += 1
    if change == "stale_source":
        body["expected_source_version"] = "0" * 64
    if change == "revoked":
        _withdraw_consent(env, parent)
    if change == "deadline":
        from test.integration.test_dossier_transition_currency_pg import _pass_deadline

        _pass_deadline(env, parent)
    before = env.case(parent), env.rows_written(parent)
    count = env.admin.execute("SELECT count(*) AS n FROM grant_dossier_cases").fetchone()["n"]
    response = env.client.post(
        f"/v1/grants/dossiers/{parent}/preparations", headers=_AUTH, json=body
    )
    assert response.status_code in {403, 409, 422}, response.text
    assert (
        env.admin.execute("SELECT count(*) AS n FROM grant_dossier_cases").fetchone()["n"] == count
    )
    assert (env.case(parent), env.rows_written(parent)) == before


@pytest.mark.parametrize("change", ["source", "revoked", "deadline", "retention"])
def test_same_request_recovers_created_round_after_its_mutable_basis_changes(env, change):
    from test.integration.test_dossier_transition_currency_pg import (
        _expire_retention,
        _pass_deadline,
        _revise_notice,
    )

    parent = parent_case(env, "failed")
    body = round_body(env, parent)
    url = f"/v1/grants/dossiers/{parent}/preparations"
    first = env.client.post(url, headers=_AUTH, json=body)
    assert first.status_code == 201, first.text
    child = first.json()["data"]["case_id"]
    if change == "source":
        _revise_notice(env, child)
    elif change == "revoked":
        _withdraw_consent(env, child)
    elif change == "deadline":
        _pass_deadline(env, child)
    else:
        _expire_retention(env, child)
    replay = env.client.post(url, headers=_AUTH, json=body)
    assert replay.status_code == 201, replay.text
    assert replay.json()["data"]["case_id"] == child
    assert env.admin.execute("SELECT count(*) AS n FROM grant_dossier_cases").fetchone()["n"] == 2
    assert (
        env.admin.execute("SELECT count(*) AS n FROM grant_dossier_preparations").fetchone()["n"]
        == 1
    )


@pytest.mark.parametrize("status", ["queued", "running", "completed"])
def test_legacy_empty_input_is_retained_and_replaced_with_fresh_admitted_input(env, status):
    from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
    from src.infrastructure.agents.dossier_link_seam import PostgresDossierJobLink
    from src.infrastructure.agents.dossier_producer import (
        build_dossier_projection,
        dossier_specialist,
    )
    from src.infrastructure.agents.model_seam import build_agent_model_request

    from test.integration.test_dossier_runner_pg import _seed_budgeted_parent
    from test.integration.test_dossier_transition_currency_pg import _USAGE

    parent = _open_case(env, "legacy-empty", fields=[])
    scope = GucTenantScope(env.identity.tenant_id)
    ctx = _seed_budgeted_parent(env.run_store, scope, env.admin, env.identity.store_id)
    projection = build_dossier_projection(case_id=parent, facts=(), citation_refs=())
    store = PostgresDeepAgentJobStore(env.factory)
    job_id = store.enqueue(
        run=ctx,
        request=build_agent_model_request(
            ctx,
            purpose="store_monitor",
            data_class="internal",
            prompt_ref="dossier-prompt:legacy",
            context_projection=projection,
            output_schema_ref="schema:mon03-dossier-draft.v1",
        ),
        projection=projection,
        specialists=(dossier_specialist(),),
        parent_step_id=f"dossier:{parent}",
        task_ref="task:mon03-grant-dossier",
        input_ref="dossier-input:legacy",
        idempotency_key="legacy-empty",
        scope=scope,
    )
    PostgresDossierJobLink(env.factory, scope, env.clock)(parent, job_id)
    if status != "queued":
        assert store.claim_next(worker_id=_JOB_WORKER, scope=scope)
    if status == "completed":
        store.complete(
            job_id=job_id,
            worker_id=_JOB_WORKER,
            result_ref="storage:legacy-empty.json",
            output_schema_ref="schema:mon03-dossier.v1",
            output_digest="a" * 64,
            artifact_refs=(),
            provenance_refs=("legacy:unusable-output",),
            usage=_USAGE,
            scope=scope,
        )
    frozen = env.admin.execute(
        "SELECT context_projection,model_request,specialist_manifest "
        "FROM deep_agent_jobs WHERE job_id=%s",
        (job_id,),
    ).fetchone()
    response = env.client.post(
        f"/v1/grants/dossiers/{parent}/preparations", headers=_AUTH, json=round_body(env, parent)
    )
    assert response.status_code == 201, response.text
    assert response.json()["data"]["parent_preparation"]["reason"] == "legacy_input"
    after = env.admin.execute(
        "SELECT context_projection,model_request,specialist_manifest,status "
        "FROM deep_agent_jobs WHERE job_id=%s",
        (job_id,),
    ).fetchone()
    assert {key: after[key] for key in frozen} == dict(frozen)
    assert after["status"] == ("completed" if status == "completed" else "cancelled")
    assert env.case(parent)["job_id"] == job_id
    ready = PostgresResearchReadyCases(env.factory, clock=env.clock)(env.identity.store_id, scope)
    assert len(ready) == 1 and len(ready[0].facts) == 4


def test_valid_completed_result_is_projected_instead_of_starting_another_paid_investigation(env):
    from test.integration.test_dossier_result_projection_pg import completed_result

    parent, _, _, _ = completed_result(env, idem="valid-completed")
    response = env.client.post(
        f"/v1/grants/dossiers/{parent}/preparations", headers=_AUTH, json=round_body(env, parent)
    )
    assert response.status_code == 409
    assert (
        env.admin.execute("SELECT count(*) AS n FROM grant_dossier_preparations").fetchone()["n"]
        == 0
    )


def test_concurrent_different_keys_create_only_one_next_round(env):
    from concurrent.futures import ThreadPoolExecutor

    from src.infrastructure.api.grants import GrantDossierConflict, GrantDossierPreparationBody

    parent = parent_case(env, "failed")
    body = round_body(env, parent)

    def start(key):
        try:
            return env.service.prepare_next_dossier(
                env.identity,
                case_id=parent,
                body=GrantDossierPreparationBody(**{**body, "idempotency_key": key}),
            ).data.case_id
        except GrantDossierConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(start, ["parallel-a", "parallel-b"]))
    assert sum(result is not None for result in results) == 1
    assert env.admin.execute("SELECT count(*) AS n FROM grant_dossier_cases").fetchone()["n"] == 2
    assert (
        env.admin.execute("SELECT count(*) AS n FROM grant_dossier_preparations").fetchone()["n"]
        == 1
    )


def test_replay_keeps_current_membership_and_store_authority_checks(env):
    parent = parent_case(env, "failed")
    body = round_body(env, parent)
    url = f"/v1/grants/dossiers/{parent}/preparations"
    assert env.client.post(url, headers=_AUTH, json=body).status_code == 201
    env.admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (env.identity.tenant_id, env.identity.actor_id),
    )
    denied = env.client.post(url, headers=_AUTH, json=body)
    assert denied.status_code == 403, denied.text


def test_preparation_links_are_append_only_and_tenant_isolated_in_postgres(env):
    import psycopg

    from test.conftest import DB_TENANT_B

    parent = parent_case(env, "failed")
    response = env.client.post(
        f"/v1/grants/dossiers/{parent}/preparations",
        headers=_AUTH,
        json=round_body(env, parent),
    )
    assert response.status_code == 201, response.text
    with env.factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_B).apply(conn)
        assert conn.execute("SELECT count(*) FROM grant_dossier_preparations").fetchone() == (0,)
    with env.factory() as conn, conn.transaction():
        GucTenantScope(env.identity.tenant_id).apply(conn)
        assert conn.execute("SELECT count(*) FROM grant_dossier_preparations").fetchone() == (1,)
        for sql in (
            "UPDATE grant_dossier_preparations SET reason='failed'",
            "DELETE FROM grant_dossier_preparations",
            "TRUNCATE grant_dossier_preparations",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
                conn.execute(sql)
