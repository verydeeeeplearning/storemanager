"""Rejected completed output can recover without rewriting its settled investigation."""

from types import SimpleNamespace

import pytest
from src.infrastructure.agents.dossier_result_projection import PostgresDossierResultProjection

from test.integration.test_dossier_preparation_round_pg import round_body
from test.integration.test_dossier_result_projection_pg import completed_result
from test.integration.test_dossier_transition_currency_pg import (
    _AUTH,
    _OWNER,
    _expire_retention,
    _withdraw_consent,
)
from test.integration.test_dossier_transition_currency_pg import env as env  # noqa: F401

pytestmark = [pytest.mark.integration, pytest.mark.security]


def test_rejected_completed_result_offers_one_new_preparation_and_preserves_job_result_usage(env):
    case_id, job, key, body = completed_result(env)
    storage = SimpleNamespace(get=lambda requested: body + b" ")
    env.service._result_storage = storage
    before = env.admin.execute(
        "SELECT j.status,j.context_projection,r.result_ref,r.output_digest,r.usage "
        "FROM deep_agent_jobs j JOIN deep_agent_results r ON r.tenant_id=j.tenant_id "
        "AND r.job_id=j.job_id WHERE j.job_id=%s",
        (job.job_id,),
    ).fetchone()
    projector = PostgresDossierResultProjection(env.factory, storage, clock=env.clock)
    report = projector.run_once(job.scope)
    assert report.errors == (case_id,) and report.projected == ()
    detail = env.client.get(f"/v1/grants/dossiers/{case_id}", headers=_AUTH)
    assert detail.status_code == 200, detail.text
    assert "prepare_next_round" in detail.json()["available_actions"]
    assert detail.json()["data"]["rejected_result"]["reason"] == "content_digest_mismatch"
    request = round_body(env, case_id)
    response = env.client.post(
        f"/v1/grants/dossiers/{case_id}/preparations", headers=_AUTH, json=request
    )
    assert response.status_code == 201, response.text
    assert response.json()["data"]["parent_preparation"]["reason"] == "rejected_result"
    after = env.admin.execute(
        "SELECT j.status,j.context_projection,r.result_ref,r.output_digest,r.usage "
        "FROM deep_agent_jobs j JOIN deep_agent_results r ON r.tenant_id=j.tenant_id "
        "AND r.job_id=j.job_id WHERE j.job_id=%s",
        (job.job_id,),
    ).fetchone()
    assert before == after and after["status"] == "completed"
    assert env.case(case_id)["job_id"] == job.job_id
    replay = env.client.post(
        f"/v1/grants/dossiers/{case_id}/preparations", headers=_AUTH, json=request
    )
    assert (
        replay.status_code == 201
        and replay.json()["data"]["case_id"] == response.json()["data"]["case_id"]
    )


def test_repaired_old_result_closes_new_research_and_is_projected_without_a_new_job(env):
    case_id, job, key, body = completed_result(env)
    objects = {key: body + b" "}
    storage = SimpleNamespace(get=objects.__getitem__)
    env.service._result_storage = storage
    projector = PostgresDossierResultProjection(env.factory, storage, clock=env.clock)
    assert projector.run_once(job.scope).errors == (case_id,)
    objects[key] = body
    response = env.client.post(
        f"/v1/grants/dossiers/{case_id}/preparations", headers=_AUTH, json=round_body(env, case_id)
    )
    assert response.status_code == 409
    assert projector.run_once(job.scope).projected == (case_id,)
    assert env.case(case_id)["state"] == "draft_ready"
    assert env.admin.execute("SELECT count(*) AS n FROM deep_agent_jobs").fetchone()["n"] == 1


def test_storage_outage_does_not_authorize_new_research_or_record_a_permanent_rejection(env):
    case_id, job, key, body = completed_result(env)

    def unavailable(_key):
        raise LookupError("temporary storage outage")

    storage = SimpleNamespace(get=unavailable)
    env.service._result_storage = storage
    projector = PostgresDossierResultProjection(env.factory, storage, clock=env.clock)
    assert projector.run_once(job.scope).errors == (case_id,)
    assert (
        env.admin.execute("SELECT count(*) AS n FROM grant_dossier_result_rejections").fetchone()[
            "n"
        ]
        == 0
    )
    response = env.client.post(
        f"/v1/grants/dossiers/{case_id}/preparations", headers=_AUTH, json=round_body(env, case_id)
    )
    assert response.status_code == 409
    env.service._result_storage = SimpleNamespace(get=lambda _key: body + b" ")
    assert PostgresDossierResultProjection(
        env.factory, env.service._result_storage, clock=env.clock
    ).run_once(job.scope).errors == (case_id,)
    env.service._result_storage = storage
    detail = env.client.get(f"/v1/grants/dossiers/{case_id}", headers=_AUTH)
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["rejected_result"]["connection_status"] == "unavailable"
    assert "prepare_next_round" not in detail.json()["available_actions"]
    response = env.client.post(
        f"/v1/grants/dossiers/{case_id}/preparations", headers=_AUTH, json=round_body(env, case_id)
    )
    assert response.status_code == 409
    assert env.admin.execute("SELECT count(*) AS n FROM grant_dossier_cases").fetchone()["n"] == 1


@pytest.mark.parametrize("withdraw", ["consent", "creator", "retention"])
def test_withdrawn_authority_is_checked_before_reading_rejected_body(env, withdraw):
    case_id, job, key, body = completed_result(env)
    storage = SimpleNamespace(get=lambda _key: body + b" ")
    env.service._result_storage = storage
    projector = PostgresDossierResultProjection(env.factory, storage, clock=env.clock)
    assert projector.run_once(job.scope).errors == (case_id,)
    request = round_body(env, case_id)
    if withdraw == "consent":
        _withdraw_consent(env, case_id)
    elif withdraw == "retention":
        _expire_retention(env, case_id)
    else:
        env.admin.execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (_OWNER,)
        )
    reads = []
    env.service._result_storage = SimpleNamespace(
        get=lambda requested: reads.append(requested) or body
    )
    detail = env.client.get(f"/v1/grants/dossiers/{case_id}", headers=_AUTH)
    assert detail.status_code in {200, 403}, detail.text
    if detail.status_code == 200:
        assert detail.json()["data"]["rejected_result"]["connection_status"] == "blocked"
        assert "prepare_next_round" not in detail.json()["available_actions"]
    response = env.client.post(
        f"/v1/grants/dossiers/{case_id}/preparations", headers=_AUTH, json=request
    )
    assert response.status_code in {403, 409}, response.text
    assert reads == []
    assert env.admin.execute("SELECT count(*) AS n FROM grant_dossier_cases").fetchone()["n"] == 1


def test_repeated_observation_and_concurrent_fresh_requests_create_one_record_and_one_child(env):
    from concurrent.futures import ThreadPoolExecutor

    case_id, job, key, body = completed_result(env)
    storage = SimpleNamespace(get=lambda _key: body + b" ")
    env.service._result_storage = storage
    projector = PostgresDossierResultProjection(env.factory, storage, clock=env.clock)
    assert projector.run_once(job.scope).errors == (case_id,)
    assert projector.run_once(job.scope).errors == (case_id,)
    assert (
        env.admin.execute("SELECT count(*) AS n FROM grant_dossier_result_rejections").fetchone()[
            "n"
        ]
        == 1
    )
    request = round_body(env, case_id)
    url = f"/v1/grants/dossiers/{case_id}/preparations"
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(
            executor.map(
                lambda key: env.client.post(
                    url, headers=_AUTH, json={**request, "idempotency_key": key}
                ),
                ["rejected-round-a", "rejected-round-b"],
            )
        )
    assert sorted(response.status_code for response in responses) == [201, 409]
    winner = next(response for response in responses if response.status_code == 201)
    winner_key = "rejected-round-a" if responses[0].status_code == 201 else "rejected-round-b"
    replay = env.client.post(url, headers=_AUTH, json={**request, "idempotency_key": winner_key})
    assert (
        replay.status_code == 201
        and replay.json()["data"]["case_id"] == winner.json()["data"]["case_id"]
    )
    assert (
        env.admin.execute("SELECT count(*) AS n FROM grant_dossier_preparations").fetchone()["n"]
        == 1
    )
    assert env.admin.execute("SELECT count(*) AS n FROM deep_agent_jobs").fetchone()["n"] == 1


def test_rejection_audit_is_tenant_isolated_and_append_only(env):
    import psycopg
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    case_id, job, key, body = completed_result(env)
    projector = PostgresDossierResultProjection(
        env.factory, SimpleNamespace(get=lambda _key: body + b" "), clock=env.clock
    )
    assert projector.run_once(job.scope).errors == (case_id,)
    with env.factory() as conn, conn.transaction():
        GucTenantScope("11111111-1111-1111-1111-111111111112").apply(conn)
        assert (
            conn.execute("SELECT count(*) FROM grant_dossier_result_rejections").fetchone()[0] == 0
        )
    for statement in (
        "UPDATE grant_dossier_result_rejections SET observed_digest=repeat('0',64)",
        "DELETE FROM grant_dossier_result_rejections",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with env.factory() as conn, conn.transaction():
                job.scope.apply(conn)
                conn.execute(statement)
    assert (
        env.admin.execute("SELECT count(*) AS n FROM grant_dossier_result_rejections").fetchone()[
            "n"
        ]
        == 1
    )
