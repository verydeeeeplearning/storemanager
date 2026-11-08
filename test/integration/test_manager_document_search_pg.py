"""업로드 문서 검색: 실제 PostgreSQL에서 테넌트·매장·권한·삭제·버전 경계를 확인한다."""

from __future__ import annotations

from uuid import uuid4

import pytest
from src.application.use_cases.manager_document_search import ManagerDocumentSearch
from src.application.use_cases.okf_retrieval import RetrieveKnowledgeUseCase
from src.domain.entities.document_revision import DocumentManifest
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import CrossTenantAccess, PermissionDenied
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

OWNER = "aaaaaaaa-0000-0000-0000-00000000000a"
MANAGER = "aaaaaaaa-0000-0000-0000-00000000000b"
OUTSIDER = "aaaaaaaa-0000-0000-0000-00000000000c"
SECOND_STORE_A = "cccccccc-1111-1111-1111-111111111111"

_REVISION_SQL = (
    "INSERT INTO document_revision_requests(tenant_id,revision_id,old_track_id,new_track_id,"
    "old_digest,new_digest,page_mapping,command_digest,submitted_by,submitted_role,state) "
    "VALUES(%s,%s,%s,%s,%s,%s,'[[0,0]]',%s,%s,'owner',%s)"
)


@pytest.fixture
def world(seed_tenants, pg_admin, admin_conn_factory, app_conn_factory):
    from src.infrastructure.okf.uploaded_document_search import PostgresUploadedDocumentSearch
    from src.infrastructure.persistence.document_revisions import capture_document_manifest

    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,'A2')", (SECOND_STORE_A, DB_TENANT_A)
    )
    for actor, role, store in (
        (OWNER, "owner", None),
        (MANAGER, "store_manager", DB_STORE_A),
        (OUTSIDER, "store_manager", SECOND_STORE_A),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status,store_id) "
            "VALUES(%s,%s,%s,%s,'active',%s)",
            (str(uuid4()), DB_TENANT_A, actor, role, store),
        )

    def document(pages, *, tenant=DB_TENANT_A, store=None, status="processed", doc_id=None):
        track = str(uuid4())
        manifest = DocumentManifest.from_pages(pages)
        pg_admin.execute(
            "INSERT INTO okf_ingest_jobs(track_id,tenant_id,doc_id,workspace,scope,storage_key,"
            "content_type,content_hash,source_type,trust_level,review_status,sensitivity,"
            "idempotency_key,status,store_id,uploader_context) "
            "VALUES(%s,%s,%s,%s,'tenant','synthetic.txt','text/plain',%s,'manual',"
            "'tenant_admin','approved','internal',%s,%s,%s,%s)",
            (
                track,
                tenant,
                doc_id or manifest.digest,
                tenant,
                manifest.digest,
                track,
                status,
                store,
                "위생 매뉴얼",
            ),
        )
        with admin_conn_factory() as conn:
            capture_document_manifest(conn, track_id=track, manifest=manifest)
        return track, manifest

    def search(actor=OWNER, role="owner", store=DB_STORE_A, authorized=None, tenant=DB_TENANT_A):
        access = ConversationAccess(
            tenant, actor, frozenset(authorized if authorized is not None else {store}), role
        )
        adapter = PostgresUploadedDocumentSearch(app_conn_factory, access=access, store_id=store)
        scope = GucTenantScope(tenant, actor_id=actor, actor_role=role)

        def run(query):
            return ManagerDocumentSearch(RetrieveKnowledgeUseCase(adapter), scope).search(query)

        return run

    return document, search


def refs(outcome):
    return [page.citation.track_id for page in outcome.citations]


def test_tenant_document_page_comes_back_with_document_version_and_page(world):
    document, search = world
    track, manifest = document(
        {0: "표지", 1: "냉장고 온도는 5도 이하로 유지한다"}, doc_id="doc-hygiene"
    )
    outcome = search()("냉장고 온도")
    assert outcome.status == "found"
    page = outcome.citations[0]
    assert page.citation.track_id == track
    assert (page.citation.doc_id, page.citation.page_index) == ("doc-hygiene", 1)
    assert page.citation.manifest_digest == manifest.digest
    assert page.citation.excerpt_hash == manifest.pages[1].digest
    assert "냉장고 온도" in page.snippet and page.title == "위생 매뉴얼"
    assert [p.citation.page_index for p in outcome.citations] == [1]


def test_document_of_the_current_store_is_found_and_another_store_or_tenant_is_not(world):
    document, search = world
    own, _ = document({0: "영업 규칙 공통"}, store=DB_STORE_A)
    tenant_level, _ = document({0: "영업 규칙 본사"}, store=None)
    document({0: "영업 규칙 다른 매장"}, store=SECOND_STORE_A)
    document({0: "영업 규칙 다른 테넌트"}, tenant=DB_TENANT_B, store=DB_STORE_B)
    found = refs(search()("영업 규칙"))
    assert sorted(found) == sorted([own, tenant_level])


def test_a_store_manager_without_a_membership_for_the_store_sees_nothing(world):
    document, search = world
    document({0: "영업 규칙 공통"}, store=DB_STORE_A)
    assert search(OUTSIDER, "store_manager", DB_STORE_A)("영업 규칙").status == "absent"
    assert search(MANAGER, "store_manager", DB_STORE_A)("영업 규칙").status == "found"


def test_the_adapter_refuses_a_store_the_access_does_not_cover_and_a_foreign_tenant_scope(world):
    from src.infrastructure.okf.uploaded_document_search import PostgresUploadedDocumentSearch

    _, search = world
    with pytest.raises(PermissionDenied):
        search(store=DB_STORE_A, authorized={DB_STORE_B})("x")
    access = ConversationAccess(DB_TENANT_A, OWNER, frozenset({DB_STORE_A}), "owner")
    adapter = PostgresUploadedDocumentSearch(lambda: None, access=access, store_id=DB_STORE_A)
    with pytest.raises(CrossTenantAccess):
        adapter.search("x", None, None, GucTenantScope(DB_TENANT_B))


@pytest.mark.parametrize("status", ["pending", "processing", "failed", "purge_pending"])
def test_documents_that_are_not_processed_or_are_being_deleted_are_not_cited(world, status):
    document, search = world
    document({0: "삭제 대상 규칙"}, status=status)
    assert search()("삭제 대상").status == "absent"


def test_a_purged_document_disappears_from_search(world, pg_admin, admin_conn_factory):
    from src.infrastructure.okf.ingest_worker import drain_purge_jobs

    document, search = world
    track, _ = document({0: "파기될 규칙"})
    assert search()("파기될 규칙").status == "found"
    pg_admin.execute(
        "UPDATE okf_ingest_jobs SET status='purge_pending' WHERE track_id=%s", (track,)
    )
    assert search()("파기될 규칙").status == "absent"
    with admin_conn_factory() as conn:
        result = drain_purge_jobs(conn, purge=lambda job: None, worker_id="f053")
    assert result.purged == 1
    assert search()("파기될 규칙").status == "absent"


def _revision(pg_admin, old, new, state):
    pg_admin.execute(
        _REVISION_SQL,
        (
            DB_TENANT_A,
            str(uuid4()),
            old[0],
            new[0],
            old[1].digest,
            new[1].digest,
            "0" * 64,
            OWNER,
            state,
        ),
    )


def test_only_the_current_version_is_cited_after_a_processed_revision(world, pg_admin):
    document, search = world
    old = document({0: "환불 기간은 7일이다"})
    new = document({0: "환불 기간은 14일이다"})
    assert sorted(refs(search()("환불 기간"))) == sorted([old[0], new[0]])
    _revision(pg_admin, old, new, "processed")
    outcome = search()("환불 기간")
    assert refs(outcome) == [new[0]]
    assert outcome.citations[0].citation.manifest_digest == new[1].digest


def test_a_pending_revision_does_not_hide_the_still_current_document(world, pg_admin):
    document, search = world
    old = document({0: "환불 기간은 7일이다"})
    new = document({0: "환불 기간은 14일이다"})
    _revision(pg_admin, old, new, "pending")
    assert old[0] in refs(search()("환불 기간"))


def test_a_manifest_whose_digest_no_longer_matches_is_not_cited(world, pg_admin):
    document, search = world
    track, _ = document({0: "변조된 규칙"})
    pg_admin.execute(
        "UPDATE document_page_manifests SET manifest=jsonb_set(manifest,'{pages,0,text}',"
        "to_jsonb('변조된 규칙 다른 본문'::text)) WHERE track_id=%s",
        (track,),
    )
    assert search()("변조된").status == "absent"


def test_like_metacharacters_in_the_query_are_literal(world):
    document, search = world
    document({0: "평범한 본문"})
    assert search()("%%").status == "absent"
    assert search()("__").status == "absent"


def test_the_page_matching_more_query_words_ranks_first(world):
    document, search = world
    document({0: "마감 점검 목록", 1: "마감 점검 시 냉장고 온도 기록", 2: "냉장고 이야기"})
    pages = [p.citation.page_index for p in search()("냉장고 온도 마감").citations]
    assert pages[0] == 1


def test_the_best_matching_old_document_is_not_dropped_behind_many_newer_partial_matches(world):
    """The search reads a bounded number of documents. Which ones it reads must follow how well
    they match, not only how recent they are, or a newer pile of weak matches hides the answer
    without any error."""
    document, search = world
    best, _ = document({0: "냉장고 온도 점검 기록은 매일 작성한다"})
    for number in range(55):
        document({0: f"냉장고 청소 안내 {number}"})
    outcome = search()("냉장고 온도 점검 기록")
    assert outcome.status == "found"
    assert refs(outcome) == [best]


def test_documents_that_match_fewer_tokens_than_the_rule_requires_are_never_returned(world):
    document, search = world
    document({0: "냉장고 청소 안내"})
    assert search()("냉장고 온도 점검 기록").status != "found"
