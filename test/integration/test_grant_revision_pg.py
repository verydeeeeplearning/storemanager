"""공고 개정 반영을 실제 PG 와 읽기 API 위에서 확인한다 (P71-F030 후보 2, 과제 1).

같은 `external_id` 공고의 마감일이 바뀐 채 다시 수집되면 다음이 성립해야 한다.

1. 화면과 API 가 읽는 공고의 마감일과 `source_version` 이 바뀐다. 행 id 는 그대로다.
2. 옛 내용은 `grants_catalog_revisions` 에 보존된다.
3. 내용이 같은 재수집은 아무것도 바꾸지 않는다(행, 이력, 수집 시각).
4. 이미 열린 준비실(dossier)은 조용히 새 버전으로 넘어가지 않고 `source_changed` 로 드러나며, 상태를
   바꾸는 요청은 거절된다.
5. 이미 보낸 마감 알림은 옛 마감일을 현재 사실처럼 보이지 않고, 새 마감일 기준으로 새 알림이 나간다.
6. 감시 배치가 같은 공고의 개정을 감지 큐에 별도 이벤트로 쌓는다.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from src.application.agents.use_cases.detect_changes import DetectChangesUseCase
from src.application.use_cases.ingest_grants import ingest_grants
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.grant import ELIGIBILITY_AXES
from src.domain.value_objects.driver_data import GrantCatalog, GrantRequirements
from src.infrastructure.agents.batch.bizinfo_source import BizinfoWatchSource
from src.infrastructure.agents.persistence.watch_repo import (
    PostgresDetectionQueue,
    PostgresSourceHealth,
)
from src.infrastructure.api.grants import GrantDossierConflict, PostgresGrantService
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager_deadline_briefing import deadline_briefing_item
from src.infrastructure.persistence.grant_catalog_revisions import PostgresGrantCatalogRevisions
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.grant_deadline_sweep import PostgresGrantDeadlineSweeper

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 7, 14, 1, 0, tzinfo=UTC)  # 2026-07-14 10:00 KST
_TODAY = date(2026, 7, 14)
_OWNER = "revision-owner"
_CONSENT = "72000000-0000-0000-0000-0000000000a1"
_EXTERNAL_ID = "PBLN-REVISED"
_READ_ALL_AXES = GrantRequirements(extracted_axes=ELIGIBILITY_AXES)
_AUTH = {"Authorization": "Bearer owner"}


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
        requirements=_READ_ALL_AXES,
    )
    base.update(kw)
    return GrantCatalog(**base)


class RevisionEnv:
    def __init__(self, admin: Any, client: TestClient, repo: Any, scope: Any, factory: Any) -> None:
        self.admin = admin
        self.client = client
        self.repo = repo
        self.scope = scope
        self.factory = factory

    def ingest(self, catalog: GrantCatalog, *, at: str | None = None) -> Any:
        return ingest_grants(
            catalogs=[catalog],
            source="bizinfo",
            repo=self.repo,
            scope=self.scope,
            extracted_at=at or _NOW.isoformat(),
            revisions=PostgresGrantCatalogRevisions(self.factory),
        )

    def row(self) -> dict[str, Any]:
        return self.admin.execute(
            "SELECT * FROM grants_catalog WHERE external_id=%s", (_EXTERNAL_ID,)
        ).fetchone()

    def detail(self) -> dict[str, Any]:
        response = self.client.get(
            f"/v1/grants/opportunities/{self.row()['id']}",
            headers=_AUTH,
            params={"storeId": DB_STORE_A},
        )
        assert response.status_code == 200, response.text
        return response.json()["data"]


@pytest.fixture
def env(pg_admin, app_conn_factory, platform_repo, platform_scope, admin_conn_factory):
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,biz_type,region,annual_revenue_krw,"
        "employee_count,onboarding_state) VALUES (%s,%s,'A','음식점','서울',50000000,4,"
        "'STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state,plan_ref,billable_stores) "
        "VALUES (%s,%s,'PAYMENT_ACTIVE','grant-revision-test-contract',1)",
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
    identities = {"owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)}
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            grant_service=PostgresGrantService(app_conn_factory, clock=lambda: _NOW),
        )
    )
    return RevisionEnv(pg_admin, client, platform_repo, platform_scope, admin_conn_factory)


def test_a_revised_deadline_changes_what_the_screens_read(env: RevisionEnv) -> None:
    env.ingest(_catalog(apply_end="2026-07-30"))
    first = env.detail()
    first_id = env.row()["id"]

    env.ingest(_catalog(apply_end="2026-08-15"))

    second = env.detail()
    assert second["apply_end"] == "2026-08-15"
    assert second["source_version"] != first["source_version"]
    assert env.row()["id"] == first_id  # 같은 공고는 같은 id 로 열린다.
    assert env.admin.execute("SELECT count(*) AS n FROM grants_catalog").fetchone()["n"] == 1


def test_the_previous_content_is_preserved(env: RevisionEnv) -> None:
    env.ingest(_catalog(apply_end="2026-07-30"))
    original = env.row()

    env.ingest(_catalog(apply_end="2026-08-15"))

    kept = env.admin.execute(
        "SELECT catalog_id::text AS catalog_id, external_id, revision, snapshot, "
        "changed_fields FROM grants_catalog_revisions"
    ).fetchall()
    assert len(kept) == 1
    assert kept[0]["catalog_id"] == str(original["id"])
    assert kept[0]["revision"] == 1
    assert kept[0]["snapshot"]["apply_end"] == "2026-07-30"
    assert kept[0]["snapshot"]["title"] == original["title"]
    assert "apply_end" in kept[0]["changed_fields"]
    assert env.row()["revision"] == 2


def test_the_same_content_again_changes_nothing(env: RevisionEnv) -> None:
    env.ingest(_catalog(), at="2026-07-14T01:00:00+00:00")
    before = env.row()

    report = env.ingest(_catalog(), at="2026-07-14T05:00:00+00:00")

    assert env.row() == before  # extracted_at 도 그대로다.
    assert (report.inserted, report.skipped) == (0, 1)
    revisions = env.admin.execute("SELECT count(*) AS n FROM grants_catalog_revisions")
    assert revisions.fetchone()["n"] == 0


def test_two_revisions_keep_every_earlier_content(env: RevisionEnv) -> None:
    env.ingest(_catalog(apply_end="2026-07-30"))
    env.ingest(_catalog(apply_end="2026-08-15"))
    env.ingest(_catalog(apply_end="2026-09-01", title="소상공인 디지털 전환 지원 (연장)"))

    kept = env.admin.execute(
        "SELECT revision, snapshot->>'apply_end' AS apply_end FROM grants_catalog_revisions "
        "ORDER BY revision"
    ).fetchall()
    assert [(r["revision"], r["apply_end"]) for r in kept] == [(1, "2026-07-30"), (2, "2026-08-15")]
    assert env.row()["revision"] == 3
    assert env.row()["apply_end"] == "2026-09-01"


def _open_dossier(env: RevisionEnv) -> tuple[str, str]:
    opportunity_id = str(env.row()["id"])
    version = env.detail()["source_version"]
    response = env.client.post(
        f"/v1/grants/{opportunity_id}/dossiers",
        headers=_AUTH,
        json={
            "store_id": DB_STORE_A,
            "expected_source_version": version,
            "goal_ref": "goal:grant-preparation:revision",
            "consent_ref": f"consent:{_CONSENT}",
            "retention_until": (datetime.now(UTC) + timedelta(days=30)).isoformat(),
            "missing_fact_fields": ["employee_count"],
            "document_candidates": [
                {
                    "document_ref": "document:approved:business-registration",
                    "source_sha256": "b" * 64,
                }
            ],
            "idempotency_key": "dossier:revision:v1",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]["case_id"], version


def test_an_open_dossier_shows_that_its_notice_was_revised(env: RevisionEnv) -> None:
    env.ingest(_catalog(apply_end="2026-07-30"))
    case_id, original_version = _open_dossier(env)
    before = env.client.get(f"/v1/grants/dossiers/{case_id}", headers=_AUTH)
    assert before.json()["data"]["source_changed"] is False

    env.ingest(_catalog(apply_end="2026-08-15"))

    after = env.client.get(f"/v1/grants/dossiers/{case_id}", headers=_AUTH)
    data = after.json()["data"]
    assert data["source_changed"] is True
    assert data["source_version"] == original_version  # 준비실은 옛 버전에 묶인 채로 남는다.
    assert data["current_source_version"] == env.detail()["source_version"]
    assert data["current_source_version"] != original_version
    actions = after.json()["available_actions"]
    assert "answer_safe_facts" not in actions
    assert "select_approved_document" not in actions
    assert actions == ["cancel"]  # 개정된 공고의 준비실에는 취소만 남는다.


def test_application_source_context_is_stored_and_its_revision_invalidates_an_open_packet(
    env: RevisionEnv,
) -> None:
    env.ingest(_catalog())
    case_id, original_version = _open_dossier(env)
    env.ingest(
        _catalog(
            detail_url="https://www.bizinfo.go.kr/detail/2026-1",
            receiving_inst="지원사업 접수기관",
        )
    )
    current = env.row()
    assert current["detail_url"] == "https://www.bizinfo.go.kr/detail/2026-1"
    assert current["receiving_inst"] == "지원사업 접수기관"
    assert current["revision"] == 2
    previous = env.admin.execute(
        "SELECT snapshot FROM grants_catalog_revisions WHERE catalog_id=%s AND revision=1",
        (current["id"],),
    ).fetchone()["snapshot"]
    assert previous["detail_url"] is None and previous["receiving_inst"] is None
    view = env.client.get(f"/v1/grants/dossiers/{case_id}", headers=_AUTH).json()
    assert view["data"]["source_changed"] is True
    assert view["data"]["source_version"] == original_version
    assert view["data"]["current_source_version"] != original_version
    assert view["available_actions"] == ["cancel"]


def test_the_source_guard_that_protects_submission_steps_rejects_a_revised_notice(
    env: RevisionEnv, app_conn_factory
) -> None:
    """검토, 수기 제출, 조사 연결, 산출물 부착이 부르는 `_require_current_source` 의 거절."""
    env.ingest(_catalog(apply_end="2026-07-30"))
    case_id, _ = _open_dossier(env)
    case_row = env.admin.execute(
        "SELECT * FROM grant_dossier_cases WHERE case_id=%s", (case_id,)
    ).fetchone()
    service = PostgresGrantService(app_conn_factory, clock=lambda: _NOW)

    def guard() -> None:
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                service._require_current_source(cur, case_row, now=_NOW)

    guard()  # 개정 전에는 통과한다.
    env.ingest(_catalog(apply_end="2026-08-15"))
    with pytest.raises(GrantDossierConflict, match="source version changed"):
        guard()


def _briefing_row(env: RevisionEnv, *, now: datetime) -> dict[str, Any]:
    """`api/manager.py` 의 마감 알림 조회와 같은 조인으로 알림 한 건을 읽는다."""
    row = env.admin.execute(
        "SELECT note.id::text AS notification_id,alert.store_id::text AS store_id,"
        "'A' AS store_name,'STORE_ACTIVE' AS onboarding_state,'PAYMENT_ACTIVE' AS billing_state,"
        "alert.grant_id::text AS grant_id,alert.deadline,catalog.extracted_at,catalog.ttl_days,"
        "catalog.source,catalog.apply_end "
        "FROM grant_deadline_alerts alert JOIN grants_catalog catalog ON catalog.id=alert.grant_id "
        "JOIN notification_deliveries note ON note.tenant_id=alert.tenant_id "
        "AND note.idempotency_key LIKE 'grant-deadline:%%' "
        "WHERE alert.tenant_id=%s ORDER BY alert.alert_date DESC LIMIT 1",
        (DB_TENANT_A,),
    ).fetchone()
    assert row is not None
    result = dict(row)
    result["created_at"] = now  # 알림이 만들어진 시각을 시험 시계에 맞춘다.
    result["native_case_id"] = None
    return result


def test_a_deadline_alert_for_the_old_date_is_not_shown_as_current_after_a_revision(
    env: RevisionEnv,
) -> None:
    """알림은 보낸 순간의 사실이다. 공고 마감일이 바뀌면 옛 마감일을 현재 사실처럼 보이지 않는다."""
    env.ingest(_catalog(apply_end="2026-07-21"))  # 2026-07-14 기준 D-7
    PostgresGrantDeadlineSweeper(env.factory, clock=lambda: _NOW).sweep_tenant(DB_TENANT_A)
    assert deadline_briefing_item(_briefing_row(env, now=_NOW), now=_NOW) is not None

    env.ingest(_catalog(apply_end="2026-08-30"), at=_NOW.isoformat())

    assert deadline_briefing_item(_briefing_row(env, now=_NOW), now=_NOW) is None


def test_the_revised_deadline_gets_its_own_alert_on_its_own_alert_day(env: RevisionEnv) -> None:
    env.ingest(_catalog(apply_end="2026-07-21"))
    PostgresGrantDeadlineSweeper(env.factory, clock=lambda: _NOW).sweep_tenant(DB_TENANT_A)
    env.ingest(_catalog(apply_end="2026-08-30"), at=_NOW.isoformat())

    later = datetime(2026, 8, 23, 1, 0, tzinfo=UTC)  # 2026-08-23 10:00 KST, 새 마감일 D-7
    PostgresGrantDeadlineSweeper(env.factory, clock=lambda: later).sweep_tenant(DB_TENANT_A)

    alerts = env.admin.execute(
        "SELECT alert_date,days_left,deadline FROM grant_deadline_alerts ORDER BY alert_date"
    ).fetchall()
    assert [(a["alert_date"], a["days_left"], a["deadline"]) for a in alerts] == [
        (_TODAY, 7, date(2026, 7, 21)),
        (date(2026, 8, 23), 7, date(2026, 8, 30)),
    ]


class _FixedClock:
    def __init__(self, moment: datetime) -> None:
        self.moment = moment

    def now(self) -> datetime:
        return self.moment


def test_the_watch_batch_queues_a_revision_event_for_the_same_notice(env: RevisionEnv) -> None:
    feed = [_catalog(apply_end="2026-07-30")]
    source = BizinfoWatchSource(source_id="bizinfo", fetch=lambda: tuple(feed))
    use_case = DetectChangesUseCase(
        queue=PostgresDetectionQueue(env.factory),
        health=PostgresSourceHealth(env.factory),
        clock=_FixedClock(_NOW),
    )
    use_case.detect(source)
    assert use_case.detect(source) == []  # 내용이 같으면 이벤트가 없다.

    feed[0] = replace(feed[0], apply_end="2026-08-15")
    detected = use_case.detect(source)

    assert [(c.item_id, c.kind) for c in detected] == [(_EXTERNAL_ID, "revised")]
    queued = env.admin.execute(
        "SELECT sequence,change_kind,deadline FROM watch_detection_queue "
        "WHERE item_id=%s ORDER BY sequence",
        (_EXTERNAL_ID,),
    ).fetchall()
    assert [(q["sequence"], q["change_kind"], q["deadline"]) for q in queued] == [
        (0, "new", date(2026, 7, 30)),
        (1, "revised", date(2026, 8, 15)),
    ]
    assert use_case.detect(source) == []  # 같은 개정을 다시 쌓지 않는다.


def test_a_second_revision_against_the_same_base_is_refused(env: RevisionEnv) -> None:
    """두 수집 실행이 같은 개정 번호에서 동시에 출발하면 먼저 쓴 쪽만 반영된다."""
    env.ingest(_catalog(apply_end="2026-07-30"))
    row_id = str(env.row()["id"])
    revisions = PostgresGrantCatalogRevisions(env.factory)

    first = revisions.apply_revision(
        catalog_id=row_id,
        expected_revision=1,
        changes={"apply_end": "2026-08-15", "deadline": "2026-08-15"},
        changed_fields=("apply_end",),
        revised_at=_NOW.isoformat(),
    )
    second = revisions.apply_revision(
        catalog_id=row_id,
        expected_revision=1,
        changes={"apply_end": "2026-09-30", "deadline": "2026-09-30"},
        changed_fields=("apply_end",),
        revised_at=_NOW.isoformat(),
    )

    assert first is not None and first["revision"] == 2
    assert second is None
    assert env.row()["apply_end"] == "2026-08-15"
    count = env.admin.execute("SELECT count(*) AS n FROM grants_catalog_revisions").fetchone()
    assert count["n"] == 1


def test_a_revision_cannot_touch_the_identity_of_the_notice(env: RevisionEnv) -> None:
    env.ingest(_catalog())
    revisions = PostgresGrantCatalogRevisions(env.factory)

    for column in ("id", "external_id", "tenant_id", "source", "revision; DROP TABLE tenants"):
        with pytest.raises(ValueError):
            revisions.apply_revision(
                catalog_id=str(env.row()["id"]),
                expected_revision=1,
                changes={column: "x"},
                changed_fields=("title",),
                revised_at=_NOW.isoformat(),
            )
    assert env.row()["revision"] == 1


def test_rows_written_before_the_migration_start_at_revision_one(env: RevisionEnv) -> None:
    """옛 방식 INSERT(새 열을 모르는 행)는 개정 번호 1, 개정 시각 없음으로 읽힌다."""
    env.admin.execute(
        "INSERT INTO grants_catalog(id,tenant_id,external_id,title,source) "
        "VALUES (%s,NULL,'LEGACY-1','옛 공고','bizinfo')",
        (str(uuid4()),),
    )
    env.admin.execute(
        "INSERT INTO watch_detection_queue(source_id,item_id,deadline,promote) "
        "VALUES ('bizinfo','LEGACY-1',NULL,false)"
    )

    row = env.admin.execute(
        "SELECT revision,revised_at FROM grants_catalog WHERE external_id='LEGACY-1'"
    ).fetchone()
    queued = env.admin.execute(
        "SELECT sequence,change_kind,content_fingerprint FROM watch_detection_queue "
        "WHERE item_id='LEGACY-1'"
    ).fetchone()
    assert (row["revision"], row["revised_at"]) == (1, None)
    assert (queued["sequence"], queued["change_kind"], queued["content_fingerprint"]) == (
        0,
        "new",
        "",
    )


def test_a_queue_item_known_without_a_fingerprint_gets_a_baseline_event(
    env: RevisionEnv,
) -> None:
    env.admin.execute(
        "INSERT INTO watch_detection_queue(source_id,item_id,deadline,promote) "
        "VALUES ('bizinfo',%s,NULL,false)",
        (_EXTERNAL_ID,),
    )
    source = BizinfoWatchSource(source_id="bizinfo", fetch=lambda: (_catalog(),))
    use_case = DetectChangesUseCase(
        queue=PostgresDetectionQueue(env.factory),
        health=PostgresSourceHealth(env.factory),
        clock=_FixedClock(_NOW),
    )

    detected = use_case.detect(source)

    assert [(c.kind, c.sequence) for c in detected] == [("baseline", 1)]
    assert use_case.detect(source) == []


@pytest.mark.security
def test_the_app_role_cannot_write_or_see_beyond_the_revision_history_it_may_read(
    env: RevisionEnv, app_conn_factory
) -> None:
    env.ingest(_catalog(apply_end="2026-07-30"))
    env.ingest(_catalog(apply_end="2026-08-15"))

    with app_conn_factory() as conn:
        assert conn.execute("SELECT count(*) FROM grants_catalog_revisions").fetchone()[0] == 1
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM grants_catalog_revisions")
    with app_conn_factory() as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE grants_catalog_revisions SET revision = 9")


def test_a_notice_revised_back_to_its_old_content_has_a_new_version(env: RevisionEnv) -> None:
    """같은 수집 시각에 A -> B -> A 로 개정돼도 처음 버전으로 돌아가지 않는다."""
    env.ingest(_catalog(apply_end="2026-07-30"))
    first = env.detail()["source_version"]
    env.ingest(_catalog(apply_end="2026-08-15"))
    env.ingest(_catalog(apply_end="2026-07-30"))

    assert env.detail()["source_version"] != first
