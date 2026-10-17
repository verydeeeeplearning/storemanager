"""Official source bytes are durable and scoped; capture never completes a submission packet."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import httpx
import pytest
from psycopg import errors as pg_errors
from psycopg import sql
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import IllegalTransition, PermissionDenied
from src.infrastructure.api.grants import GrantApplicationSourceCaptureBody, GrantDossierNotFound
from src.infrastructure.drivers.grant_application_source import OfficialGrantApplicationSource
from src.infrastructure.governance.store import PostgresGovernanceService
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.builders import make_policy
from test.conftest import DB_STORE_B, DB_TENANT_B
from test.integration.test_dossier_entry_context_pg import open_web_case
from test.integration.test_dossier_transition_currency_pg import (
    _AUTH,
    _OPPORTUNITY,
    _withdraw_consent,
)
from test.integration.test_dossier_transition_currency_pg import env as env  # noqa: F401

pytestmark = [pytest.mark.integration, pytest.mark.security]
NOTICE = "PBLN_000000000117819"
URL = f"https://www.bizinfo.go.kr/sii/siia/selectSIIA200Detail.do?pblancId={NOTICE}"
BODY = "<html><h1>공식 공고 원문</h1><p>신청서와 제출 방법을 확인합니다.</p></html>".encode()


def setup(env, admin_conn_factory, *, response=None):
    env.admin.execute(
        "UPDATE grants_catalog SET external_id=%s, detail_url=%s WHERE id=%s",
        (NOTICE, URL, _OPPORTUNITY),
    )
    requests = []

    def fetch(req):
        requests.append(req)
        return (
            response()
            if response
            else httpx.Response(200, headers={"content-type": "text/html"}, content=BODY)
        )

    env.service._source_capture = OfficialGrantApplicationSource(
        policy=make_policy(provider_allowlist=("www.bizinfo.go.kr",)),
        client=httpx.Client(transport=httpx.MockTransport(fetch)),
        clock=env.clock,
    )
    env.service._source_service_connect = admin_conn_factory
    return open_web_case(env), requests


def command(env, case_id):
    return {
        "expected_version": env.case(case_id)["version"],
        "idempotency_key": "official-source:first",
    }


def test_source_capture_persists_exact_bytes_and_replay_does_not_fetch_again(
    env, admin_conn_factory
):
    case_id, requests = setup(env, admin_conn_factory)
    before = env.case(case_id), env.rows_written(case_id)
    path = f"/v1/grants/dossiers/{case_id}/source-captures"
    response = env.client.post(path, headers=_AUTH, json=command(env, case_id))
    assert response.status_code == 200, response.text
    envelope = response.json()
    data = envelope["data"]
    assert envelope["primary_capability_id"] == "mon03"
    assert envelope["available_actions"] == []
    assert data["content_sha256"] == sha256(BODY).hexdigest() and data["size_bytes"] == len(BODY)
    assert data["source_ref"].startswith("application-source:")
    assert data["requirements_available"] is False and data["official_form_completed"] is False
    assert not {"body", "created_by", "actor_id", "storage_key"} & data.keys()
    stored = env.admin.execute(
        "SELECT * FROM grant_application_sources WHERE case_id=%s", (case_id,)
    ).fetchone()
    assert bytes(stored["body"]) == BODY and stored["content_sha256"] == sha256(BODY).hexdigest()
    assert (env.case(case_id), env.rows_written(case_id)) == before
    replay = env.client.post(path, headers=_AUTH, json=command(env, case_id))
    assert replay.status_code == 200 and replay.json() == envelope and len(requests) == 1


@pytest.mark.parametrize(
    "change", ["version", "consent", "injected_url", "injected_authority", "unavailable"]
)
def test_failed_capture_does_not_publish_any_source_bytes(env, admin_conn_factory, change):
    case_id, requests = setup(
        env,
        admin_conn_factory,
        response=(lambda: httpx.Response(503)) if change == "unavailable" else None,
    )
    body = command(env, case_id)
    if change == "version":
        body["expected_version"] += 1
    if change == "consent":
        _withdraw_consent(env, case_id)
    if change == "injected_url":
        body["source_url"] = "https://evil.example"
    if change == "injected_authority":
        body["provenance"] = "official_source"
    response = env.client.post(
        f"/v1/grants/dossiers/{case_id}/source-captures", headers=_AUTH, json=body
    )
    assert response.status_code in {403, 409, 422, 503}, response.text
    assert (
        env.admin.execute("SELECT count(*) AS n FROM grant_application_sources").fetchone()["n"]
        == 0
    )
    assert requests == [] if change != "unavailable" else len(requests) == 3


@pytest.mark.parametrize("scope_kind", ["store", "tenant"])
def test_approved_scope_purge_deletes_original_bytes_without_deleting_the_case(
    env, admin_conn_factory, scope_kind
):
    case_id, _ = setup(env, admin_conn_factory)
    response = env.client.post(
        f"/v1/grants/dossiers/{case_id}/source-captures", headers=_AUTH, json=command(env, case_id)
    )
    assert response.status_code == 200, response.text
    original = dict(
        env.admin.execute(
            "SELECT * FROM grant_application_sources WHERE case_id=%s", (case_id,)
        ).fetchone()
    )
    if scope_kind == "tenant":
        env.admin.execute(
            "UPDATE tenant_memberships SET store_id=NULL WHERE tenant_id=%s AND user_id=%s",
            (env.identity.tenant_id, env.identity.actor_id),
        )
    governance = PostgresGovernanceService(env.factory, admin_conn_factory)
    identity = replace(env.identity, store_id=None) if scope_kind == "tenant" else env.identity
    plan = governance.plan_purge(
        identity,
        scope_kind=scope_kind,
        store_id=env.identity.store_id if scope_kind == "store" else None,
        legal_hold_state="clear",
        legal_hold_ref="review://source-hold-clear",
        resource_kinds=["grant_application_sources"],
        authority_ref="contract://source-purge",
    )
    assert len(plan["items"]) == 1
    governance.approve_purge(
        identity,
        plan["requestId"],
        manifest_digest=plan["manifestDigest"],
        approval_ref="approval://source-reviewed",
    )
    result = governance.execute_purge(identity, plan["requestId"])
    assert result["counts"]["completed"] == 1, result
    assert (
        env.admin.execute(
            "SELECT 1 FROM grant_application_sources WHERE case_id=%s", (case_id,)
        ).fetchone()
        is None
    )
    assert (
        env.admin.execute(
            "SELECT 1 FROM grant_dossier_cases WHERE case_id=%s", (case_id,)
        ).fetchone()
        is not None
    )
    # This uses the trusted writer, so app's INSERT denial cannot hide a broken fence.
    with pytest.raises(pg_errors.RestrictViolation, match="previously purged"):
        with env.admin.transaction():
            columns = ",".join(original)
            placeholders = ",".join("%s" for _ in original)
            env.admin.execute(
                f"INSERT INTO grant_application_sources({columns}) VALUES({placeholders})",
                tuple(original.values()),
            )


def test_raw_source_is_immutable_and_app_sql_cannot_assert_an_official_capture(
    env, admin_conn_factory
):
    case_id, _ = setup(env, admin_conn_factory)
    response = env.client.post(
        f"/v1/grants/dossiers/{case_id}/source-captures", headers=_AUTH, json=command(env, case_id)
    )
    assert response.status_code == 200, response.text
    with pytest.raises(pg_errors.InsufficientPrivilege):
        with env.admin.transaction():
            env.admin.execute(
                "UPDATE grant_application_sources SET body=%s WHERE case_id=%s",
                (b"forged", case_id),
            )
    with env.factory() as conn, conn.transaction():
        GucTenantScope(env.identity.tenant_id).apply(conn)
        with pytest.raises(pg_errors.InsufficientPrivilege):
            with conn.transaction():
                conn.execute(
                    "INSERT INTO grant_application_sources SELECT * FROM grant_application_sources "
                    "WHERE case_id=%s",
                    (case_id,),
                )
        with pytest.raises(pg_errors.InsufficientPrivilege):
            with conn.transaction():
                conn.execute("DELETE FROM grant_application_sources WHERE case_id=%s", (case_id,))


def test_current_requester_authorization_serializes_capture_before_revocation(
    env, admin_conn_factory
):
    case_id, _ = setup(env, admin_conn_factory)
    actor = "source-reader-hq"
    env.admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES(%s,%s,%s,'hq_admin','active')",
        (str(uuid4()), env.identity.tenant_id, actor),
    )
    requester = ProductIdentity(env.identity.tenant_id, actor, "hq_admin", None)
    blocked = []

    def revoke(_):
        with pytest.raises(pg_errors.LockNotAvailable):
            with env.admin.transaction():
                env.admin.execute("SET LOCAL lock_timeout='150ms'")
                env.admin.execute(
                    "UPDATE tenant_memberships SET status='revoked' "
                    "WHERE tenant_id=%s AND user_id=%s",
                    (env.identity.tenant_id, actor),
                )
        blocked.append(True)
        return httpx.Response(200, headers={"content-type": "text/html"}, content=BODY)

    env.service._source_capture = OfficialGrantApplicationSource(
        policy=make_policy(provider_allowlist=("www.bizinfo.go.kr",)),
        client=httpx.Client(transport=httpx.MockTransport(revoke)),
        clock=env.clock,
    )
    result = env.service.capture_application_source(
        requester, case_id=case_id, body=GrantApplicationSourceCaptureBody(**command(env, case_id))
    )
    assert result.content_sha256 == sha256(BODY).hexdigest() and blocked == [True]
    env.admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (env.identity.tenant_id, actor),
    )
    with pytest.raises(PermissionDenied):
        env.service.capture_application_source(
            requester,
            case_id=case_id,
            body=GrantApplicationSourceCaptureBody(**command(env, case_id)),
        )
    assert (
        env.admin.execute("SELECT count(*) AS n FROM grant_application_sources").fetchone()["n"]
        == 1
    )


def test_legal_hold_prevents_source_bytes_from_being_deleted(env, admin_conn_factory):
    case_id, _ = setup(env, admin_conn_factory)
    response = env.client.post(
        f"/v1/grants/dossiers/{case_id}/source-captures", headers=_AUTH, json=command(env, case_id)
    )
    assert response.status_code == 200, response.text
    governance = PostgresGovernanceService(env.factory, admin_conn_factory)
    plan = governance.plan_purge(
        env.identity,
        scope_kind="store",
        store_id=env.identity.store_id,
        legal_hold_state="held",
        legal_hold_ref="review://source-held",
        resource_kinds=["grant_application_sources"],
        authority_ref="contract://source-purge",
    )
    with pytest.raises(IllegalTransition):
        governance.approve_purge(
            env.identity,
            plan["requestId"],
            manifest_digest=plan["manifestDigest"],
            approval_ref="approval://must-not-clear-hold",
        )
    assert (
        env.admin.execute(
            "SELECT body FROM grant_application_sources WHERE case_id=%s", (case_id,)
        ).fetchone()["body"]
        == BODY
    )


def test_app_writer_is_refused_before_any_http_request(env, admin_conn_factory):
    case_id, requests = setup(env, admin_conn_factory)
    env.service._source_service_connect = env.factory
    response = env.client.post(
        f"/v1/grants/dossiers/{case_id}/source-captures", headers=_AUTH, json=command(env, case_id)
    )
    assert response.status_code == 503, response.text
    assert response.json()["detail"] == "application_source_writer_unavailable"
    assert requests == []


def test_insert_permission_without_rls_bypass_is_refused_before_http(env, admin_conn_factory):
    case_id, requests = setup(env, admin_conn_factory)
    role = "source_writer_" + uuid4().hex
    env.admin.execute(sql.SQL("CREATE ROLE {} NOLOGIN NOBYPASSRLS").format(sql.Identifier(role)))
    env.admin.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role)))
    env.admin.execute(
        sql.SQL("GRANT INSERT ON grant_application_sources TO {}").format(sql.Identifier(role))
    )

    def no_bypass():
        conn = admin_conn_factory()
        conn.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(role)))
        return conn

    env.service._source_service_connect = no_bypass
    try:
        response = env.client.post(
            f"/v1/grants/dossiers/{case_id}/source-captures",
            headers=_AUTH,
            json=command(env, case_id),
        )
        assert response.status_code == 503, response.text
        assert response.json()["detail"] == "application_source_writer_unavailable"
        assert requests == []
    finally:
        env.admin.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
        env.admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))


def test_notice_revision_during_http_read_does_not_publish_old_bytes(env, admin_conn_factory):
    def revise():
        env.admin.execute(
            "UPDATE grants_catalog SET title=title || ' revised' WHERE id=%s", (_OPPORTUNITY,)
        )
        return httpx.Response(200, headers={"content-type": "text/html"}, content=BODY)

    case_id, requests = setup(env, admin_conn_factory, response=revise)
    before = env.case(case_id), env.rows_written(case_id)
    response = env.client.post(
        f"/v1/grants/dossiers/{case_id}/source-captures", headers=_AUTH, json=command(env, case_id)
    )
    assert response.status_code == 409, response.text
    assert len(requests) == 1
    assert env.admin.execute("SELECT 1 FROM grant_application_sources").fetchone() is None
    assert (env.case(case_id), env.rows_written(case_id)) == before


@pytest.mark.parametrize("foreign", ["tenant", "store"])
def test_foreign_case_scope_cannot_fetch_or_read_source_bytes(env, admin_conn_factory, foreign):
    case_id, requests = setup(env, admin_conn_factory)
    identity = replace(
        env.identity,
        tenant_id=DB_TENANT_B if foreign == "tenant" else env.identity.tenant_id,
        store_id=DB_STORE_B,
    )
    expected_error = GrantDossierNotFound if foreign == "tenant" else PermissionDenied
    with pytest.raises(expected_error):
        env.service.capture_application_source(
            identity,
            case_id=case_id,
            body=GrantApplicationSourceCaptureBody(**command(env, case_id)),
        )
    assert requests == []
    env.service.capture_application_source(
        env.identity,
        case_id=case_id,
        body=GrantApplicationSourceCaptureBody(**command(env, case_id)),
    )
    with env.factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_B).apply(conn)
        assert conn.execute("SELECT 1 FROM grant_application_sources").fetchone() is None


def test_return_contains_only_source_metadata_captured_before_cutoff(env, admin_conn_factory):
    case_id, _ = setup(env, admin_conn_factory)
    captured = env.service.capture_application_source(
        env.identity,
        case_id=case_id,
        body=GrantApplicationSourceCaptureBody(**command(env, case_id)),
    )
    now = datetime.now(UTC)
    with env.admin.transaction():
        env.admin.execute(
            "INSERT INTO grant_application_sources(tenant_id,store_id,case_id,opportunity_id,"
            "source_version,source_url,content_type,body,content_sha256,observed_at,"
            "retention_until,created_by,idempotency_key,request_hash) "
            "SELECT tenant_id,store_id,case_id,opportunity_id,source_version,source_url,"
            "content_type,body,content_sha256,%s,%s,created_by,'after-cutoff',request_hash "
            "FROM grant_application_sources WHERE case_id=%s",
            (now + timedelta(minutes=5), now + timedelta(days=1), case_id),
        )
    governance = PostgresGovernanceService(env.factory, admin_conn_factory)
    item = governance.request_store_offboarding(
        env.identity,
        store_id=env.identity.store_id,
        effective_at=now - timedelta(seconds=1),
        return_cutoff_at=now - timedelta(seconds=2),
        return_kinds=["grant_application_sources"],
        authority_ref="synthetic://source-return",
    )
    governance.approve_store_offboarding(env.identity, item["requestId"])
    governance.activate_store_offboarding(env.identity, item["requestId"])
    artifact = governance.prepare_return_artifact(
        env.identity, item["requestId"], idempotency_key="source-return"
    )
    body = governance.download_return_artifact(
        env.identity, item["requestId"], artifact["artifactId"]
    )
    rows = json.loads(body)["resources"]["grant_application_sources"]["rows"]
    assert len(rows) == 1 and rows[0]["content_sha256"] == captured.content_sha256
    assert not {"body", "created_by", "request_hash", "idempotency_key"} & rows[0].keys()
    assert BODY not in body
