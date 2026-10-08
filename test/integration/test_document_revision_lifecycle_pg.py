"""Real PostgreSQL provenance, affected-page processing and human review boundaries."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_DNS, uuid4, uuid5

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.document_revision import DocumentManifest
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import WorkPlan
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)
_KIND = "open"


def _item(item_id: str) -> OperationItemDefinition:
    return OperationItemDefinition(
        item_id=item_id,
        label=f"{item_id} 확인",
        required_role="staff",
        due_offset_minutes=30,
        severity_on_miss="warning",
        evidence_rule=OperationEvidenceRule(allowed_kinds=(EvidenceKind.CHECK,), minimum_count=1),
        privacy_class="internal",
    )


def _plan(tenant: str) -> WorkPlan:
    """두 항목이 **같은 문서의 다른 쪽**을 인용한다 — 개정이 지목하는 쪽과 지목하지 않는 쪽.

    PLAN_70 Phase 2(B7m): 시험만 쓰던 재승인 대기 어댑터의 시험 파일에서 이 보조 함수를 옮겨 왔다.
    """
    return WorkPlan(
        template_id=str(uuid5(NAMESPACE_DNS, f"{tenant}:brand:{_KIND}")),
        tenant_id=tenant,
        store_id=None,
        operation_kind=_KIND,
        version=1,
        effective_from=_NOW - timedelta(days=30),
        timezone="Asia/Seoul",
        calendar_rule="daily",
        items=(_item("fridge_temp"), _item("floor_clean")),
        created_by="hq-1",
    )


@pytest.fixture
def revision_setup(seed_tenants, pg_admin, admin_conn_factory, app_conn_factory):
    from src.infrastructure.persistence.document_revisions import (
        PostgresDocumentRevisions,
        capture_document_manifest,
    )

    identity = ProductIdentity(DB_TENANT_A, "revision-owner", "owner")
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES(%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, identity.actor_id),
    )
    plan = _plan(DB_TENANT_A)
    PostgresStandardsWriter(admin_conn_factory).plant(plan)

    def document(pages, *, tenant=DB_TENANT_A, store=None, status="processed"):
        track = str(uuid4())
        manifest = DocumentManifest.from_pages(pages)
        pg_admin.execute(
            "INSERT INTO okf_ingest_jobs(track_id,tenant_id,doc_id,workspace,scope,storage_key,"
            "content_type,content_hash,source_type,trust_level,review_status,sensitivity,"
            "idempotency_key,status,store_id) "
            "VALUES(%s,%s,%s,%s,'tenant','synthetic.txt','text/plain',%s,'manual',"
            "'L1','pending','internal',%s,%s,%s)",
            (track, tenant, manifest.digest, tenant, manifest.digest, track, status, store),
        )
        with admin_conn_factory() as conn:
            capture_document_manifest(conn, track_id=track, manifest=manifest)
        return track, manifest

    service = PostgresDocumentRevisions(app_conn_factory)
    old = document({0: "old rule", 1: "unchanged"})
    new = document({0: "new rule", 1: "unchanged"})
    for item, page in (("fridge_temp", 0), ("floor_clean", 1)):
        service.link_source(
            identity,
            template_id=plan.template_id,
            template_version=1,
            item_id=item,
            track_id=old[0],
            page_idx=page,
            manifest_digest=old[1].digest,
        )
    return identity, plan, service, document, old, new


def submit(setup, **changes):
    identity, _, service, _, old, new = setup
    values = dict(
        revision_id=str(uuid4()),
        old_track_id=old[0],
        new_track_id=new[0],
        old_digest=old[1].digest,
        new_digest=new[1].digest,
        page_mapping=((0, 0), (1, 1)),
    )
    values.update(changes)
    return service.submit(identity, **values)


def drain(admin_conn_factory):
    from src.infrastructure.persistence.document_revisions import drain_document_revisions

    with admin_conn_factory() as conn:
        return drain_document_revisions(conn, max_jobs=10)


def test_revision_only_flags_changed_cited_page_and_repeated_worker_is_quiet(
    revision_setup,
    admin_conn_factory,
    pg_admin,
):
    identity, _, service, _, _, _ = revision_setup
    result = submit(revision_setup)
    assert result["state"] == "pending"
    assert drain(admin_conn_factory) == 1
    assert drain(admin_conn_factory) == 0
    reviews = service.reviews(identity)
    assert [r["itemId"] for r in reviews] == ["fridge_temp"]
    assert reviews[0]["oldText"] == "old rule"
    assert reviews[0]["newText"] == "new rule"
    assert pg_admin.execute("SELECT count(*) AS n FROM work_item_groundings").fetchone()["n"] == 0


def test_retry_with_changed_relation_is_conflict(revision_setup):
    from src.domain.entities.document_revision import DocumentRevisionConflict

    request = str(uuid4())
    first = submit(revision_setup, revision_id=request)
    assert submit(revision_setup, revision_id=request) == first
    with pytest.raises(DocumentRevisionConflict):
        submit(revision_setup, revision_id=request, page_mapping=((0, 1), (1, 0)))


def test_failed_or_foreign_document_cannot_be_attached(revision_setup):
    from src.domain.entities.document_revision import DocumentRevisionConflict

    identity, plan, service, document, _, _ = revision_setup
    for options in ({"tenant": DB_TENANT_B}, {"status": "failed"}, {"store": DB_STORE_B}):
        track, manifest = document({0: "hidden"}, **options)
        with pytest.raises((KeyError, PermissionDenied, DocumentRevisionConflict)):
            service.link_source(
                identity,
                template_id=plan.template_id,
                template_version=1,
                item_id="fridge_temp",
                track_id=track,
                page_idx=0,
                manifest_digest=manifest.digest,
            )


def test_keep_decision_is_audited_and_exact_retry_preserves_first_time(
    revision_setup,
    admin_conn_factory,
    pg_admin,
):
    from src.domain.entities.document_revision import DocumentRevisionConflict

    identity, _, service, _, _, _ = revision_setup
    submit(revision_setup)
    drain(admin_conn_factory)
    review = service.reviews(identity)[0]
    command = dict(
        review_id=review["reviewId"],
        decision_id=str(uuid4()),
        decision="keep",
        reason="This source change does not change the store rule.",
        publication_draft_id=None,
    )
    first = service.decide(identity, **command)
    assert service.decide(identity, **command) == first
    assert first["state"] == "rejected"
    assert first["decision"]["reason"] == command["reason"]
    with pytest.raises(DocumentRevisionConflict):
        service.decide(identity, **dict(command, reason="different"))
    pg_admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (identity.actor_id,)
    )
    with pytest.raises(PermissionDenied):
        service.decide(identity, **command)


def test_replace_cannot_accept_an_unrelated_publication(revision_setup, admin_conn_factory):
    from src.domain.entities.document_revision import DocumentRevisionConflict

    identity, _, service, _, _, _ = revision_setup
    submit(revision_setup)
    drain(admin_conn_factory)
    review = service.reviews(identity)[0]
    with pytest.raises(DocumentRevisionConflict):
        service.decide(
            identity,
            review_id=review["reviewId"],
            decision_id=str(uuid4()),
            decision="replace",
            reason="Updated rule",
            publication_draft_id=str(uuid4()),
        )


def test_manager_cannot_read_a_different_stores_document(revision_setup, pg_admin):
    identity, _, service, document, _, _ = revision_setup
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES(%s,%s,'revision-manager',%s,'store_manager','active')",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A),
    )
    private, _ = document({0: "private A2"}, store=DB_STORE_B)
    manager = ProductIdentity(identity.tenant_id, "revision-manager", "store_manager", DB_STORE_A)
    assert private not in {row["trackId"] for row in service.documents(manager)}


def test_store_bound_hq_revision_does_not_flag_brand_or_another_store(
    revision_setup,
    pg_admin,
    admin_conn_factory,
):
    from dataclasses import replace

    identity, plan, service, _, old, new = revision_setup
    other_store = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,'Other')",
        (other_store, identity.tenant_id),
    )
    plans = [
        replace(plan, template_id=str(uuid4()), store_id=store)
        for store in (DB_STORE_A, other_store)
    ]
    for value in plans:
        PostgresStandardsWriter(admin_conn_factory).plant(value)
        service.link_source(
            identity,
            template_id=value.template_id,
            template_version=1,
            item_id="fridge_temp",
            track_id=old[0],
            page_idx=0,
            manifest_digest=old[1].digest,
        )
    bound = ProductIdentity(identity.tenant_id, "bound-revision-hq", "hq_admin", DB_STORE_A)
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES(%s,%s,%s,%s,'hq_admin','active')",
        (str(uuid4()), identity.tenant_id, bound.actor_id, DB_STORE_A),
    )
    service.submit(
        bound,
        revision_id=str(uuid4()),
        old_track_id=old[0],
        new_track_id=new[0],
        old_digest=old[1].digest,
        new_digest=new[1].digest,
        page_mapping=((0, 0), (1, 1)),
    )
    drain(admin_conn_factory)
    assert {row["templateId"] for row in service.reviews(identity)} == {plans[0].template_id}
    assert len(service.requests(bound)) == 1
    assert not service.requests(replace(bound, store_id=other_store))


def test_corrupt_mapping_is_a_visible_failed_request_and_does_not_block_next_tenant_work(
    revision_setup,
    pg_admin,
    admin_conn_factory,
):
    failed = submit(revision_setup)
    pg_admin.execute(
        "UPDATE document_revision_requests SET page_mapping='[1]'::jsonb WHERE revision_id=%s",
        (failed["revisionId"],),
    )
    good = submit(revision_setup)
    assert drain(admin_conn_factory) == 2
    states = {
        str(row["revision_id"]): row["state"]
        for row in pg_admin.execute(
            "SELECT revision_id,state FROM document_revision_requests"
        ).fetchall()
    }
    assert states == {failed["revisionId"]: "failed", good["revisionId"]: "processed"}


def test_worker_failure_rolls_back_both_reviews_and_request_completion(
    revision_setup,
    admin_conn_factory,
    pg_admin,
    monkeypatch,
):
    from src.infrastructure.persistence.document_revisions import _RevisionTransaction

    submit(revision_setup)
    original = _RevisionTransaction.open_reviews

    def fail_after_write(self, reviews):
        original(self, reviews)
        raise RuntimeError("simulated worker termination")

    with monkeypatch.context() as patch:
        patch.setattr(_RevisionTransaction, "open_reviews", fail_after_write)
        with pytest.raises(RuntimeError):
            drain(admin_conn_factory)
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM standard_revision_reviews").fetchone()["n"] == 0
    )
    assert (
        pg_admin.execute("SELECT state FROM document_revision_requests").fetchone()["state"]
        == "pending"
    )
    assert drain(admin_conn_factory) == 1


def test_new_source_cannot_silently_miss_an_already_processed_revision(
    revision_setup,
    admin_conn_factory,
):
    from src.domain.entities.document_revision import DocumentRevisionConflict

    identity, plan, service, _, old, _ = revision_setup
    submit(revision_setup)
    drain(admin_conn_factory)
    with pytest.raises(DocumentRevisionConflict):
        service.link_source(
            identity,
            template_id=plan.template_id,
            template_version=1,
            item_id="floor_clean",
            track_id=old[0],
            page_idx=0,
            manifest_digest=old[1].digest,
        )


def test_finished_ingestion_cannot_resurrect_a_document_pending_purge(
    revision_setup,
    admin_conn_factory,
    pg_admin,
):
    from src.domain.errors import IllegalTransition
    from src.infrastructure.okf.ingest_processor import mark_ingest_processed

    _, _, _, document, _, _ = revision_setup
    track, manifest = document({0: "being removed"}, status="purge_pending")
    with admin_conn_factory() as conn, pytest.raises(IllegalTransition):
        mark_ingest_processed(conn, track, manifest=manifest)
    assert (
        pg_admin.execute(
            "SELECT status FROM okf_ingest_jobs WHERE track_id=%s", (track,)
        ).fetchone()["status"]
        == "purge_pending"
    )


def test_source_scope_is_enforced_for_raw_authenticated_reads(revision_setup, pg_admin):
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    _, _, _, document, _, _ = revision_setup
    foreign, _ = document({0: "foreign"}, tenant=DB_TENANT_B, store=DB_STORE_B)
    with pg_admin.transaction():
        GucTenantScope(DB_TENANT_A, actor_id="revision-owner", actor_role="owner").apply(pg_admin)
        pg_admin.execute("SET LOCAL ROLE authenticated")
        rows = pg_admin.execute("SELECT track_id::text FROM document_page_manifests").fetchall()
        assert foreign not in {row["track_id"] for row in rows}
        assert len(rows) == 2


@pytest.mark.parametrize("role", ["store_manager", "auditor"])
def test_raw_document_review_reads_inherit_parent_store_isolation(
    revision_setup, pg_admin, admin_conn_factory, role
):
    from dataclasses import replace

    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    identity, brand, service, _, old, _ = revision_setup
    other_store = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,'Other')", (other_store, DB_TENANT_A)
    )
    own = replace(brand, template_id=str(uuid4()), store_id=DB_STORE_A)
    foreign = replace(brand, template_id=str(uuid4()), store_id=other_store)
    for plan in (own, foreign):
        PostgresStandardsWriter(admin_conn_factory).plant(plan)
        service.link_source(
            identity,
            template_id=plan.template_id,
            template_version=1,
            item_id="fridge_temp",
            track_id=old[0],
            page_idx=0,
            manifest_digest=old[1].digest,
        )
    submit(revision_setup)
    drain(admin_conn_factory)
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status,store_id) "
        "VALUES(%s,%s,'scope-reader',%s,'active',%s)",
        (str(uuid4()), DB_TENANT_A, role, DB_STORE_A),
    )
    with pg_admin.transaction():
        GucTenantScope(DB_TENANT_A, actor_id="scope-reader", actor_role=role).apply(pg_admin)
        pg_admin.execute("SET LOCAL ROLE authenticated")
        for table in ("standard_document_sources", "standard_revision_reviews"):
            from psycopg import sql

            rows = pg_admin.execute(
                sql.SQL("SELECT template_id::text FROM {}").format(sql.Identifier(table))
            ).fetchall()
            assert {row["template_id"] for row in rows} == {brand.template_id, own.template_id}


def test_manifest_write_and_processed_marker_share_one_transaction(
    revision_setup,
    admin_conn_factory,
    pg_admin,
    monkeypatch,
):
    from src.infrastructure.okf.ingest_processor import mark_ingest_processed
    from src.infrastructure.persistence import document_revisions

    _, _, _, document, _, _ = revision_setup
    track, manifest = document({0: "next"}, status="processing")
    pg_admin.execute("DELETE FROM document_page_manifests WHERE track_id=%s", (track,))
    original = document_revisions.capture_document_manifest

    def fail(conn, **kwargs):
        original(conn, **kwargs)
        raise RuntimeError("state write failed")

    with monkeypatch.context() as patch:
        patch.setattr(document_revisions, "capture_document_manifest", fail)
        with admin_conn_factory() as conn, pytest.raises(RuntimeError):
            mark_ingest_processed(conn, track, manifest=manifest)
    assert (
        pg_admin.execute(
            "SELECT status FROM okf_ingest_jobs WHERE track_id=%s", (track,)
        ).fetchone()["status"]
        == "processing"
    )
    assert (
        pg_admin.execute(
            "SELECT 1 FROM document_page_manifests WHERE track_id=%s", (track,)
        ).fetchone()
        is None
    )
    with admin_conn_factory() as conn:
        mark_ingest_processed(conn, track, manifest=manifest)
    assert (
        pg_admin.execute(
            "SELECT status FROM okf_ingest_jobs WHERE track_id=%s", (track,)
        ).fetchone()["status"]
        == "processed"
    )


def test_replacement_acceptance_requires_exact_published_successor_and_new_source(
    revision_setup,
    admin_conn_factory,
    app_conn_factory,
    pg_admin,
):
    from datetime import UTC, datetime

    from src.domain.entities.document_revision import DocumentRevisionConflict
    from src.infrastructure.api.operation_standards import ManualPlanBody
    from src.infrastructure.persistence.work_plan_authoring import PostgresWorkPlanAuthoringService

    from test.integration.test_hq_work_plan_authoring_pg import _body

    identity, _, service, _, _, new = revision_setup
    submit(revision_setup)
    drain(admin_conn_factory)
    impact = service.reviews(identity)[0]
    body = _body("Revised fridge procedure")
    body["operationKind"] = "open"
    body["items"][0]["itemId"] = "fridge_temp"
    author = PostgresWorkPlanAuthoringService(app_conn_factory)
    draft = author.create(
        identity,
        draft_id=str(uuid4()),
        store_id=None,
        body=ManualPlanBody.model_validate(body).domain(),
        expected_base_version=1,
    )
    review = author.review(
        identity,
        draft_id=draft.draft_id,
        expected_revision=draft.revision,
        expected_body_digest=draft.body.body_digest,
        effective_from=datetime.now(UTC),
        notification_store_ids=(DB_STORE_A,),
    )
    published = author.publish(
        identity,
        draft_id=draft.draft_id,
        review_id=review["reviewId"],
        expected_draft_revision=draft.revision,
        expected_review_digest=review["reviewDigest"],
        expected_base_version=1,
    )
    command = dict(
        review_id=impact["reviewId"],
        decision_id=str(uuid4()),
        decision="replace",
        reason="Revised and published the affected rule.",
        publication_draft_id=draft.draft_id,
    )
    with pytest.raises(DocumentRevisionConflict):
        service.decide(identity, **command)
    service.link_source(
        identity,
        template_id=published["templateId"],
        template_version=published["templateVersion"],
        item_id="fridge_temp",
        track_id=new[0],
        page_idx=0,
        manifest_digest=new[1].digest,
    )
    accepted = service.decide(identity, **command)
    assert accepted["state"] == "accepted"
    assert accepted["decision"]["publicationDraftId"] == draft.draft_id
    assert service.successor(identity, review_id=impact["reviewId"])["draftId"] == draft.draft_id
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM work_item_groundings WHERE kind='document'"
        ).fetchone()["n"]
        == 0
    )


# ─────────────────────────────────────────────────────────────────────────────
# 다른 테넌트의 같은 인용 (PLAN_70 Phase 3 · D-54)
#
# `_RevisionTransaction.spans_for_documents` 는 service-role 연결에서 돌아 RLS 가 지켜 주지
# 않는다. 쿼리의 `s.tenant_id=%s` 가 테넌트 격리의 유일한 방어인데, 이 조건을 재는 시험이
# 없었다. 공개 경로는 `okf_ingest_jobs.track_id` 가 전역 PK 라는 점과 `_document` 의 테넌트
# 조건이 먼저 걸러 주므로 그 조건을 지워도 통과한다. 그래서 두 시험으로 나눈다.
# 이 묶음은 이미 맞는 코드를 고정하는 특성화 시험이고, 감도는 변이로 확인한다.
# ─────────────────────────────────────────────────────────────────────────────


def _tenant_b_cites_the_same_document(revision_setup, pg_admin, admin_conn_factory):
    """테넌트 B 가 테넌트 A 와 **같은 내용**(같은 doc_id)의 문서 0쪽을 인용하게 만든다."""
    _, _, service, document, old, _ = revision_setup
    owner_b = ProductIdentity(DB_TENANT_B, "revision-owner-b", "owner")
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES(%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_B, owner_b.actor_id),
    )
    plan_b = _plan(DB_TENANT_B)
    PostgresStandardsWriter(admin_conn_factory).plant(plan_b)
    old_b = document({0: "old rule", 1: "unchanged"}, tenant=DB_TENANT_B)
    # 전제: 같은 내용이라 doc_id(매니페스트 digest)가 같다. 다르면 아래 시험은 공허하게 통과한다.
    assert old_b[1].digest == old[1].digest
    service.link_source(
        owner_b,
        template_id=plan_b.template_id,
        template_version=1,
        item_id="fridge_temp",
        track_id=old_b[0],
        page_idx=0,
        manifest_digest=old_b[1].digest,
    )
    return owner_b, plan_b, old_b


@pytest.mark.security
def test_another_tenants_identical_citation_is_never_flagged(
    revision_setup,
    admin_conn_factory,
    pg_admin,
):
    """🔒 같은 문서 같은 쪽을 인용한 다른 테넌트의 항목은 재승인 대기로 오르지 않는다."""
    identity, _, service, _, _, _ = revision_setup
    owner_b, _, _ = _tenant_b_cites_the_same_document(revision_setup, pg_admin, admin_conn_factory)

    submit(revision_setup)
    assert drain(admin_conn_factory) == 1

    assert [r["itemId"] for r in service.reviews(identity)] == ["fridge_temp"]
    assert tuple(service.reviews(owner_b)) == ()
    counts = {
        str(row["tenant_id"]): row["n"]
        for row in pg_admin.execute(
            "SELECT tenant_id,count(*) AS n FROM standard_revision_reviews GROUP BY tenant_id"
        ).fetchall()
    }
    assert counts == {DB_TENANT_A: 1}


@pytest.mark.security
def test_spans_for_documents_never_returns_another_tenants_rows_even_for_that_tenants_track(
    revision_setup,
    admin_conn_factory,
    pg_admin,
):
    """🔒 쿼리가 다른 테넌트의 track 을 가리켜도 호출한 테넌트의 행만 돌려준다(안쪽 벽).

    공개 경로 시험은 `track_id` 전역 PK 와 `_document` 의 테넌트 조건에 가려 이 조건을 못 잰다.
    그래서 service-role 연결에서 쿼리를 직접 부른다.
    """
    from psycopg.rows import dict_row
    from src.infrastructure.persistence.document_revisions import _RevisionTransaction

    _, plan_b, old_b = _tenant_b_cites_the_same_document(
        revision_setup, pg_admin, admin_conn_factory
    )
    request = {"old_track_id": old_b[0], "submitted_store_id": None}

    with admin_conn_factory() as conn, conn.cursor(row_factory=dict_row) as cur:
        transaction = _RevisionTransaction(cur, request, {})
        # 대조: 테넌트 B 로 부르면 B 의 인용이 나온다. 이 줄이 없으면 요청 구성이 틀려서
        # 빈 결과가 나온 것과 테넌트 조건이 걸러 낸 것을 구별하지 못한다.
        own = transaction.spans_for_documents(tenant_id=DB_TENANT_B, doc_ids=[old_b[1].digest])
        foreign = transaction.spans_for_documents(tenant_id=DB_TENANT_A, doc_ids=[old_b[1].digest])

    assert [(g.template_id, g.item_id, g.span.page_idx) for g in own] == [
        (plan_b.template_id, "fridge_temp", 0)
    ]
    assert foreign == ()
