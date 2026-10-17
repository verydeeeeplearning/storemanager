"""문서 삭제(purge) 뒤 그 문서를 근거로 한 기준 항목의 출처 연결이 무효로 표시되는가 (P71-F053).

purge가 `okf_ingest_jobs` 행을 지우면 `document_page_manifests`와 `standard_document_sources`가
연쇄로 사라진다. 흔적이 없으면 기준 항목은 근거를 잃고도 조용하고, 열린 재검토 목록은 문서가
없다는 이유로 통째로 읽히지 않는다.
"""

from __future__ import annotations

import pytest
from src.domain.entities.document_revision import DocumentRevisionConflict

from test.integration.test_document_revision_lifecycle_pg import (
    drain,
    submit,
)
from test.integration.test_document_revision_lifecycle_pg import (
    revision_setup as revision_setup,
)

pytestmark = pytest.mark.integration


def purge(admin_conn_factory, pg_admin, track):
    """삭제 요청 뒤 파기 워커가 행을 지우는 운영 순서 그대로."""
    from src.infrastructure.okf.ingest_worker import drain_purge_jobs

    pg_admin.execute(
        "UPDATE okf_ingest_jobs SET status='purge_pending' WHERE track_id=%s", (track,)
    )
    with admin_conn_factory() as conn:
        result = drain_purge_jobs(conn, purge=lambda job: None, worker_id="f053-purge")
    assert result.purged == 1


def test_purge_leaves_a_record_for_every_cited_item_and_page(
    revision_setup, admin_conn_factory, pg_admin
):
    identity, plan, service, _, old, _ = revision_setup
    assert service.withdrawn_sources(identity) == ()
    purge(admin_conn_factory, pg_admin, old[0])
    # 연쇄 삭제로 출처 연결 자체는 사라진다. 그래서 별도 기록이 있어야 한다.
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM standard_document_sources").fetchone()["n"] == 0
    )
    rows = service.withdrawn_sources(identity)
    assert [(r["itemId"], r["pageIndex"]) for r in rows] == [
        ("floor_clean", 1),
        ("fridge_temp", 0),
    ]
    first = next(r for r in rows if r["itemId"] == "fridge_temp")
    assert first["reason"] == "source_deleted"
    assert first["templateId"] == plan.template_id and first["templateVersion"] == 1
    assert first["manifestDigest"] == old[1].digest
    assert first["excerptHash"] == old[1].pages[0].digest
    assert first["itemLabel"] == "fridge_temp 확인"
    assert first["stillGrounded"] is False
    assert first["withdrawnAt"]


def test_an_item_with_another_surviving_source_is_marked_still_grounded(
    revision_setup, admin_conn_factory, pg_admin
):
    identity, plan, service, document, old, _ = revision_setup
    other, other_manifest = document({0: "other source"})
    service.link_source(
        identity,
        template_id=plan.template_id,
        template_version=1,
        item_id="fridge_temp",
        track_id=other,
        page_idx=0,
        manifest_digest=other_manifest.digest,
    )
    purge(admin_conn_factory, pg_admin, old[0])
    grounded = {r["itemId"]: r["stillGrounded"] for r in service.withdrawn_sources(identity)}
    assert grounded == {"fridge_temp": True, "floor_clean": False}


def test_deleting_a_document_nobody_cites_records_nothing(
    revision_setup, admin_conn_factory, pg_admin
):
    identity, _, service, document, _, _ = revision_setup
    unused, _ = document({0: "unused"})
    purge(admin_conn_factory, pg_admin, unused)
    assert service.withdrawn_sources(identity) == ()


def test_the_record_is_scoped_to_the_tenant_and_cannot_be_rewritten_by_the_app_role(
    revision_setup, admin_conn_factory, pg_admin, app_conn_factory
):
    import psycopg

    from test.conftest import DB_TENANT_B

    _, _, _, _, old, _ = revision_setup
    purge(admin_conn_factory, pg_admin, old[0])
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_B, actor_id="revision-owner", actor_role="owner").apply(conn)
        assert conn.execute("SELECT * FROM standard_source_withdrawals").fetchall() == []
    with app_conn_factory() as conn:
        for statement in (
            "DELETE FROM standard_source_withdrawals",
            "UPDATE standard_source_withdrawals SET doc_id='x'",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement)
            conn.rollback()


def test_open_review_stays_readable_when_its_old_document_is_deleted(
    revision_setup, admin_conn_factory, pg_admin
):
    identity, _, service, _, old, new = revision_setup
    submit(revision_setup)
    drain(admin_conn_factory)
    assert [r["sourceDeleted"] for r in service.reviews(identity)] == [False]
    purge(admin_conn_factory, pg_admin, old[0])
    reviews = service.reviews(identity)
    assert [r["itemId"] for r in reviews] == ["fridge_temp"]
    deleted = reviews[0]
    assert deleted["sourceDeleted"] is True
    assert deleted["state"] == "pending"
    # 화면 계약(문자열, digest)은 유지한다. 본문은 비고 digest는 개정 요청에 남은 값이다.
    assert deleted["oldText"] == "" and deleted["oldDigest"] == old[1].digest
    # 남은 새 문서의 쪽은 그대로 보인다.
    assert deleted["newText"] == "new rule" and deleted["newDigest"] == new[1].digest


def test_a_decision_cannot_be_recorded_against_a_deleted_source(
    revision_setup, admin_conn_factory, pg_admin
):
    from uuid import uuid4

    identity, _, service, _, old, _ = revision_setup
    submit(revision_setup)
    drain(admin_conn_factory)
    review = service.reviews(identity)[0]
    purge(admin_conn_factory, pg_admin, old[0])
    with pytest.raises(DocumentRevisionConflict):
        service.decide(
            identity,
            review_id=review["reviewId"],
            decision_id=str(uuid4()),
            decision="keep",
            reason="source is gone",
            publication_draft_id=None,
        )
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM standard_document_review_decisions").fetchone()[
            "n"
        ]
        == 0
    )


def test_an_already_recorded_decision_replays_after_the_source_is_deleted(
    revision_setup, admin_conn_factory, pg_admin
):
    from uuid import uuid4

    identity, _, service, _, old, _ = revision_setup
    submit(revision_setup)
    drain(admin_conn_factory)
    review = service.reviews(identity)[0]
    command = dict(
        review_id=review["reviewId"],
        decision_id=str(uuid4()),
        decision="keep",
        reason="rule is unchanged for this store",
        publication_draft_id=None,
    )
    first = service.decide(identity, **command)
    purge(admin_conn_factory, pg_admin, old[0])
    replay = service.decide(identity, **command)
    assert replay["decision"] == first["decision"] and replay["sourceDeleted"] is True
