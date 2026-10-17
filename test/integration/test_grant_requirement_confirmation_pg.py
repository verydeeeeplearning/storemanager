"""점주의 '공고 요건 확인' 을 실제 PG 와 읽기·쓰기 API 위에서 확인한다 (PLAN_71 P71-F030 후보 3).

## 배경

후보 1 이후 요건 정보가 없는 공고는 모두 '확인 필요'이고 서류 준비가 막힌다. 공고 본문에서
요건을 자동으로 읽는 단계 전에, 점주가 원문을 읽고 결과를 기록하는 경로를 둔다.

## 고정하는 것

1. 확인이 없으면 이전처럼 '확인 필요' 이고 서류 준비가 막힌다.
2. 현재 공고 개정에 대한 점주 확인이 있으면 그 결과로 판정되고(충족 또는 해당 없음은 통과, 불충족은
   탈락) 서류 준비가 열린다.
3. 공고가 개정되면 이전 확인은 판정에 쓰이지 않고, 이력으로 남는다. 옛 버전을 근거로 한 기록은
   거절된다.
4. 다른 매장, 다른 테넌트의 확인은 쓰이지 않는다. owner 와 hq_admin 만 기록할 수 있다.
5. 확인 기록은 추가 전용이다. 정정은 새 기록이고, 지우거나 고칠 수 없다.
6. 마감 알림 점검도 같은 판정을 쓴다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.ingest_grants import ingest_grants
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.grant import ELIGIBILITY_AXES
from src.domain.value_objects.driver_data import GrantCatalog, GrantRequirements
from src.infrastructure.api.grants import PostgresGrantService
from src.infrastructure.api.main import create_app
from src.infrastructure.persistence.grant_catalog_revisions import PostgresGrantCatalogRevisions
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.grant_deadline_sweep import PostgresDeadlineCandidates

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 7, 14, 1, 0, tzinfo=UTC)  # 2026-07-14 10:00 KST
_TODAY = date(2026, 7, 14)
_STORE_A2 = "aaaaaaaa-2222-2222-2222-222222222222"
_EXTERNAL_ID = "PBLN-CONFIRM"
_CONSENT = "73000000-0000-0000-0000-0000000000a1"
_AXES = list(ELIGIBILITY_AXES)

_IDENTITIES = {
    "owner": ProductIdentity(DB_TENANT_A, "confirm-owner", "owner", DB_STORE_A),
    "hq": ProductIdentity(DB_TENANT_A, "confirm-hq", "hq_admin", None),
    "manager": ProductIdentity(DB_TENANT_A, "confirm-manager", "store_manager", DB_STORE_A),
    "staff": ProductIdentity(DB_TENANT_A, "confirm-staff", "staff", DB_STORE_A),
    "auditor": ProductIdentity(DB_TENANT_A, "confirm-auditor", "auditor", DB_STORE_A),
    "owner_b": ProductIdentity(DB_TENANT_B, "confirm-owner-b", "owner", DB_STORE_B),
}


def _catalog(*, apply_end: str = "2026-07-30", **kw: Any) -> GrantCatalog:
    base: dict[str, Any] = dict(
        external_id=_EXTERNAL_ID,
        title="소상공인 디지털 전환 지원",
        field="기술",
        apply_start="2026-07-01",
        apply_end=apply_end,
        supervising_inst=None,
        operating_inst=None,
        receiving_inst=None,
        registered_at=None,
        detail_url=None,
        source_url="https://www.bizinfo.go.kr/uss/rss/bizinfoApi.do",
    )
    base.update(kw)
    return GrantCatalog(**base)


class ConfirmEnv:
    def __init__(
        self,
        admin: Any,
        client: TestClient,
        repo: Any,
        scope: Any,
        admin_factory: Any,
        app_factory: Any,
    ) -> None:
        self.admin = admin
        self.client = client
        self.repo = repo
        self.scope = scope
        self.admin_factory = admin_factory
        self.app_factory = app_factory

    def ingest(self, catalog: GrantCatalog, *, at: str | None = None) -> None:
        ingest_grants(
            catalogs=[catalog],
            source="bizinfo",
            repo=self.repo,
            scope=self.scope,
            extracted_at=at or _NOW.isoformat(),
            revisions=PostgresGrantCatalogRevisions(self.admin_factory),
        )

    def row(self) -> dict[str, Any]:
        return self.admin.execute(
            "SELECT * FROM grants_catalog WHERE external_id=%s", (_EXTERNAL_ID,)
        ).fetchone()

    def get(self, token: str, path: str, **params: Any) -> Any:
        return self.client.get(path, headers={"Authorization": f"Bearer {token}"}, params=params)

    def detail(self, token: str = "owner", store: str = DB_STORE_A) -> dict[str, Any]:
        response = self.get(token, f"/v1/grants/opportunities/{self.row()['id']}", storeId=store)
        assert response.status_code == 200, response.text
        return response.json()

    def listed(self, token: str = "owner", store: str = DB_STORE_A) -> dict[str, Any]:
        response = self.get(token, "/v1/grants/matches", store_id=store)
        assert response.status_code == 200, response.text
        items = response.json()["data"]["items"]
        assert len(items) == 1
        return items[0]

    def confirm(
        self,
        token: str = "owner",
        *,
        outcome: str = "met",
        store: str = DB_STORE_A,
        version: str | None = None,
        key: str | None = None,
    ) -> Any:
        return self.client.post(
            f"/v1/grants/{self.row()['id']}/requirement-confirmations",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "store_id": store,
                "expected_source_version": version
                or self.detail("hq", store=store)["data"]["source_version"],
                "outcome": outcome,
                "idempotency_key": key or f"confirm:{uuid4()}",
            },
        )

    def create_dossier(self, version: str, *, key: str = "dossier:confirm:v1") -> Any:
        return self.client.post(
            f"/v1/grants/{self.row()['id']}/dossiers",
            headers={"Authorization": "Bearer owner"},
            json={
                "store_id": DB_STORE_A,
                "expected_source_version": version,
                "goal_ref": "goal:grant-preparation:confirm",
                "consent_ref": f"consent:{_CONSENT}",
                "retention_until": (datetime.now(UTC) + timedelta(days=30)).isoformat(),
                "missing_fact_fields": [],
                "document_candidates": [],
                "idempotency_key": key,
            },
        )

    def stored(self) -> list[dict[str, Any]]:
        return self.admin.execute(
            "SELECT * FROM grant_requirement_confirmations ORDER BY confirmation_seq"
        ).fetchall()


@pytest.fixture
def env(pg_admin, app_conn_factory, platform_repo, platform_scope, admin_conn_factory):
    for tenant in (DB_TENANT_A, DB_TENANT_B):
        pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'T')", (tenant,))
        pg_admin.execute(
            "INSERT INTO billing_subscriptions(id,tenant_id,state,plan_ref,billable_stores) "
            "VALUES (%s,%s,'PAYMENT_ACTIVE','grant-confirm-test-contract',2)",
            (str(uuid4()), tenant),
        )
    stores = (
        (DB_STORE_A, DB_TENANT_A),
        (_STORE_A2, DB_TENANT_A),
        (DB_STORE_B, DB_TENANT_B),
    )
    for store, tenant in stores:
        pg_admin.execute(
            "INSERT INTO stores(id,tenant_id,name,biz_type,region,annual_revenue_krw,"
            "employee_count,onboarding_state) VALUES (%s,%s,'S','음식점','서울',50000000,4,"
            "'STORE_ACTIVE')",
            (store, tenant),
        )
    members = (
        ("confirm-owner", DB_TENANT_A, DB_STORE_A, "owner"),
        ("confirm-hq", DB_TENANT_A, None, "hq_admin"),
        ("confirm-manager", DB_TENANT_A, DB_STORE_A, "store_manager"),
        ("confirm-staff", DB_TENANT_A, DB_STORE_A, "staff"),
        ("confirm-auditor", DB_TENANT_A, DB_STORE_A, "auditor"),
        ("confirm-owner-b", DB_TENANT_B, DB_STORE_B, "owner"),
    )
    for user, tenant, store, role in members:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant, user, store, role),
        )
    pg_admin.execute(
        "INSERT INTO consent_records(id,tenant_id,subject_id,purpose,channel,status,version) "
        "VALUES (%s,%s,'confirm-owner','grant_application_preparation','product','granted','v1')",
        (_CONSENT, DB_TENANT_A),
    )
    tokens = {name: identity for name, identity in _IDENTITIES.items()}
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: tokens[token],
            grant_service=PostgresGrantService(app_conn_factory, clock=lambda: _NOW),
        )
    )
    return ConfirmEnv(
        pg_admin, client, platform_repo, platform_scope, admin_conn_factory, app_conn_factory
    )


def test_without_a_confirmation_the_notice_stays_unconfirmed_and_preparation_blocked(
    env: ConfirmEnv,
) -> None:
    env.ingest(_catalog())

    body = env.detail()
    data = body["data"]
    assert data["preparation_allowed"] is False
    assert "grant_requirements_unconfirmed" in data["preparation_block_reasons"]
    assert sorted(data["unconfirmed_requirement_fields"]) == sorted(_AXES)
    assert data["requirement_confirmation"] is None
    assert data["revision"] == 1
    assert env.listed()["eligibility_status"] == "unknown"
    assert env.listed()["draft_allowed"] is False
    # 점주에게는 확인을 기록하는 동작이 열려 있다.
    assert body["available_actions"] == ["confirm_grant_requirements"]
    # 서류 준비는 여전히 열리지 않는다.
    assert env.create_dossier(data["source_version"]).status_code == 422


def test_an_owner_confirmation_of_the_current_revision_opens_preparation_with_an_audit_trail(
    env: ConfirmEnv,
) -> None:
    env.ingest(_catalog())
    version = env.detail()["data"]["source_version"]

    response = env.confirm("owner", outcome="met", version=version, key="confirm:met:1")
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    assert data["preparation_allowed"] is True
    assert data["preparation_block_reasons"] == []
    assert data["unconfirmed_requirement_fields"] == []
    shown = data["requirement_confirmation"]
    assert shown["outcome"] == "met"
    assert shown["applies_to_current_revision"] is True
    assert shown["opportunity_revision"] == 1
    assert shown["confirmed_by"] == "confirm-owner"
    assert shown["confirmed_role"] == "owner"
    assert sorted(shown["covered_axes"]) == sorted(_AXES)

    # 목록과 상세가 같은 결과를 말한다.
    listed = env.listed()
    assert listed["eligibility_status"] == "pass"
    assert listed["draft_allowed"] is True
    assert all(rule["owner_confirmed"] and rule["requirement_known"] for rule in listed["rules"])

    # 서류 준비가 열린다.
    assert env.create_dossier(version).status_code == 201

    # 감사 기록: 누가, 언제, 어느 개정에 대해, 무엇을 골랐는가.
    [row] = env.stored()
    assert str(row["tenant_id"]) == DB_TENANT_A and str(row["store_id"]) == DB_STORE_A
    assert str(row["opportunity_id"]) == str(env.row()["id"])
    assert row["opportunity_revision"] == 1
    assert row["opportunity_version"] == version
    assert row["outcome"] == "met"
    assert sorted(row["covered_axes"]) == sorted(_AXES)
    assert (row["confirmed_by"], row["confirmed_role"]) == ("confirm-owner", "owner")
    assert row["confirmed_at"] == _NOW


def test_not_applicable_opens_and_not_met_blocks_and_a_correction_keeps_the_history(
    env: ConfirmEnv, app_conn_factory
) -> None:
    env.ingest(_catalog())

    assert env.confirm("owner", outcome="not_met").status_code == 201
    assert env.listed()["eligibility_status"] == "fail"
    blocked = env.detail()["data"]
    assert blocked["preparation_allowed"] is False
    assert "eligibility_fail" in blocked["preparation_block_reasons"]
    assert env.create_dossier(blocked["source_version"]).status_code == 422

    # 정정은 새 기록이다. 가장 나중 기록이 현재 확인이다(같은 시각이어도 순서로 가른다).
    assert env.confirm("owner", outcome="not_applicable").status_code == 201
    assert env.listed()["eligibility_status"] == "pass"
    assert env.detail()["data"]["requirement_confirmation"]["outcome"] == "not_applicable"
    assert [row["outcome"] for row in env.stored()] == ["not_met", "not_applicable"]

    # 이력은 앱 역할이 고치거나 지울 수 없다.
    with app_conn_factory() as conn:
        GucTenantScope(DB_TENANT_A, "confirm-owner", "owner").apply(conn)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE grant_requirement_confirmations SET outcome='met'")
    with app_conn_factory() as conn:
        GucTenantScope(DB_TENANT_A, "confirm-owner", "owner").apply(conn)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM grant_requirement_confirmations")
    # 권한을 우회하는 경로도 트리거가 막는다.
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="append-only"):
        env.admin.execute("DELETE FROM grant_requirement_confirmations")
    assert len(env.stored()) == 2


def test_a_revision_retires_the_earlier_confirmation_but_keeps_it_as_history(
    env: ConfirmEnv,
) -> None:
    env.ingest(_catalog(apply_end="2026-07-30"))
    old_version = env.detail()["data"]["source_version"]
    assert env.confirm("owner", outcome="met", version=old_version).status_code == 201
    assert env.detail()["data"]["preparation_allowed"] is True

    env.ingest(_catalog(apply_end="2026-08-15"))  # 개정 2

    data = env.detail()["data"]
    assert data["revision"] == 2
    assert data["preparation_allowed"] is False
    assert sorted(data["unconfirmed_requirement_fields"]) == sorted(_AXES)
    earlier = data["requirement_confirmation"]
    assert earlier["opportunity_revision"] == 1
    assert earlier["applies_to_current_revision"] is False
    assert env.listed()["eligibility_status"] == "unknown"
    assert env.create_dossier(data["source_version"]).status_code == 422

    # 옛 버전을 보고 한 확인은 거절된다.
    stale = env.confirm("owner", outcome="met", version=old_version)
    assert stale.status_code == 409
    assert len(env.stored()) == 1

    # 새 개정을 보고 다시 확인하면 열린다. 이전 기록은 그대로 남는다.
    assert env.confirm("owner", outcome="met", version=data["source_version"]).status_code == 201
    renewed = env.detail()["data"]
    assert renewed["preparation_allowed"] is True
    assert renewed["requirement_confirmation"]["opportunity_revision"] == 2
    assert [row["opportunity_revision"] for row in env.stored()] == [1, 2]


def test_only_the_same_store_and_only_owner_or_hq_admin_can_record_or_borrow(
    env: ConfirmEnv, app_conn_factory
) -> None:
    env.ingest(_catalog())
    assert env.confirm("owner", outcome="met").status_code == 201

    # 같은 테넌트의 다른 매장은 이 확인을 쓰지 않는다.
    other = env.detail("hq", store=_STORE_A2)["data"]
    assert other["requirement_confirmation"] is None
    assert other["preparation_allowed"] is False
    assert env.listed("hq", store=_STORE_A2)["eligibility_status"] == "unknown"

    # 직원, 매니저, 감사자는 기록할 수 없다.
    for role in ("staff", "manager", "auditor"):
        assert env.confirm(role, outcome="met").status_code == 403, role
    # 점주라도 자기 멤버십 밖의 매장에는 기록할 수 없다.
    assert env.confirm("owner", outcome="met", store=_STORE_A2).status_code == 403
    assert len(env.stored()) == 1

    # hq_admin 은 다른 매장에 기록할 수 있고, 그 기록은 그 매장에만 적용된다.
    assert env.confirm("hq", outcome="not_met", store=_STORE_A2).status_code == 201
    assert env.listed("hq", store=_STORE_A2)["eligibility_status"] == "fail"
    assert env.listed("owner", store=DB_STORE_A)["eligibility_status"] == "pass"

    # 다른 테넌트의 점주는 이 확인을 보거나 쓰지 못한다.
    foreign = env.detail("owner_b", store=DB_STORE_B)["data"]
    assert foreign["requirement_confirmation"] is None
    assert env.confirm("owner_b", outcome="met", store=DB_STORE_A).status_code == 403
    with app_conn_factory() as conn:
        GucTenantScope(DB_TENANT_B, "confirm-owner-b", "owner").apply(conn)
        seen = conn.execute("SELECT count(*) FROM grant_requirement_confirmations").fetchone()
        assert seen[0] == 0  # 행 단위 보안이 테넌트를 가른다.

    # 직원 역할은 DB 에서도 막힌다(API 를 거치지 않는 경로).
    with app_conn_factory() as conn:
        GucTenantScope(DB_TENANT_A, "confirm-staff", "staff").apply(conn)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO grant_requirement_confirmations(confirmation_id,tenant_id,store_id,"
                "opportunity_id,opportunity_revision,opportunity_version,outcome,covered_axes,"
                "confirmed_by,confirmed_role,confirmed_at,idempotency_key,request_hash) "
                "VALUES (%s,%s,%s,%s,1,%s,'met','[\"region\"]','confirm-staff','staff',now(),"
                "'direct-staff',%s)",
                (str(uuid4()), DB_TENANT_A, DB_STORE_A, env.row()["id"], "a" * 64, "b" * 64),
            )


def test_requests_that_do_not_fit_are_refused_and_replays_do_not_double_record(
    env: ConfirmEnv, app_conn_factory
) -> None:
    env.ingest(_catalog())
    version = env.detail()["data"]["source_version"]

    first = env.confirm("owner", outcome="met", version=version, key="confirm:replay")
    replay = env.confirm("owner", outcome="met", version=version, key="confirm:replay")
    assert first.status_code == replay.status_code == 201
    assert (
        replay.json()["data"]["requirement_confirmation"]
        == first.json()["data"]["requirement_confirmation"]
    )
    assert len(env.stored()) == 1
    # 같은 키에 다른 결과는 충돌이다.
    clash = env.confirm("owner", outcome="not_met", version=version, key="confirm:replay")
    assert clash.status_code == 409
    assert len(env.stored()) == 1

    # 알 수 없는 결과, 없는 공고, 잘못된 버전.
    bad_outcome = env.confirm("owner", outcome="maybe")
    assert bad_outcome.status_code == 422
    missing = env.client.post(
        f"/v1/grants/{uuid4()}/requirement-confirmations",
        headers={"Authorization": "Bearer owner"},
        json={
            "store_id": DB_STORE_A,
            "expected_source_version": version,
            "outcome": "met",
            "idempotency_key": "confirm:none",
        },
    )
    assert missing.status_code == 404
    assert env.confirm("owner", outcome="met", version="0" * 64).status_code == 409

    # DB 도 현재 개정이 아닌 확인을 거절한다(API 를 거치지 않는 경로).
    with app_conn_factory() as conn:
        GucTenantScope(DB_TENANT_A, "confirm-owner", "owner").apply(conn)
        with pytest.raises(psycopg.errors.SerializationFailure):
            conn.execute(
                "INSERT INTO grant_requirement_confirmations(confirmation_id,tenant_id,store_id,"
                "opportunity_id,opportunity_revision,opportunity_version,outcome,covered_axes,"
                "confirmed_by,confirmed_role,confirmed_at,idempotency_key,request_hash) "
                "VALUES (%s,%s,%s,%s,7,%s,'met','[\"region\"]','confirm-owner','owner',now(),"
                "'direct-stale',%s)",
                (str(uuid4()), DB_TENANT_A, DB_STORE_A, env.row()["id"], "a" * 64, "b" * 64),
            )


def test_a_notice_whose_requirements_were_all_read_has_nothing_to_confirm(
    env: ConfirmEnv,
) -> None:
    env.ingest(_catalog(requirements=GrantRequirements(extracted_axes=ELIGIBILITY_AXES)))

    body = env.detail()
    assert body["data"]["unconfirmed_requirement_fields"] == []
    assert body["available_actions"] == []
    assert env.confirm("owner", outcome="not_met").status_code == 422
    assert env.stored() == []
    # 시스템이 읽은 요건으로 판정한다.
    assert env.listed()["eligibility_status"] == "pass"


def test_the_deadline_sweep_reads_the_same_confirmation(env: ConfirmEnv) -> None:
    """마감 알림 후보도 목록과 같은 판정을 쓴다 - 불충족으로 확인한 공고는 알리지 않는다."""
    env.ingest(_catalog(apply_end=(_TODAY + timedelta(days=7)).isoformat()))
    candidates = PostgresDeadlineCandidates(env.app_factory)

    def seen_for_store_a() -> list[str]:
        found = candidates.candidates(DB_TENANT_A, today=_TODAY)
        return [item.eligibility for item in found if item.store_id == DB_STORE_A]

    assert seen_for_store_a() == ["unknown"]
    assert env.confirm("owner", outcome="not_met").status_code == 201
    assert seen_for_store_a() == []
    assert env.confirm("owner", outcome="met").status_code == 201
    assert seen_for_store_a() == ["pass"]
