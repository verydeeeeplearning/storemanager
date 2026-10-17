"""실제 매니저 조립에서 모델이 업로드 문서를 검색하고 인용을 받는 경로 (P71-F053).

모델 응답만 스크립트이고 그래프, 정책, 쿼터, 감사, 문서 검색은 운영 조립 그대로다.
"""

import json
from uuid import uuid4

import pytest
from src.domain.entities.document_revision import DocumentManifest
from src.domain.interfaces.ports import ModelToolCall

from test.conftest import DB_STORE_B, DB_TENANT_B
from test.integration.test_manager_agent_composition_pg import (
    assert_policy_and_budget,
    drive,
    gateway_for,
)
from test.integration.test_manager_agent_composition_pg import (
    checkpoint_schema as checkpoint_schema,
)
from test.integration.test_manager_agent_composition_pg import (
    observed_graphs as observed_graphs,
)
from test.integration.test_manager_agent_composition_pg import (
    production as production,
)
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


def _document(admin, admin_conn_factory, pages, *, tenant, store):
    from src.infrastructure.persistence.document_revisions import capture_document_manifest

    track = str(uuid4())
    manifest = DocumentManifest.from_pages(pages)
    admin.execute(
        "INSERT INTO okf_ingest_jobs(track_id,tenant_id,doc_id,workspace,scope,storage_key,"
        "content_type,content_hash,source_type,trust_level,review_status,sensitivity,"
        "idempotency_key,status,store_id,uploader_context) "
        "VALUES(%s,%s,%s,%s,'tenant','synthetic.txt','text/plain',%s,'manual',"
        "'tenant_admin','approved','internal',%s,'processed',%s,'위생 매뉴얼')",
        (track, tenant, f"doc-{track[:8]}", tenant, manifest.digest, track, store),
    )
    with admin_conn_factory() as conn:
        capture_document_manifest(conn, track_id=track, manifest=manifest)
    return track, manifest


def test_manager_run_cites_own_store_document_and_never_sees_other_scopes(
    production, admin_conn_factory
):
    _, _, _, _, _, context, env = production
    admin, tenant, store = env["admin"], context.identity.tenant_id, context.identity.store_id
    other_store = str(uuid4())
    admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,'다른 지점')", (other_store, tenant)
    )
    own, manifest = _document(
        admin,
        admin_conn_factory,
        {0: "표지", 1: "냉장고 온도는 5도 이하로 유지한다"},
        tenant=tenant,
        store=store,
    )
    _document(
        admin, admin_conn_factory, {0: "냉장고 온도 다른지점비밀"}, tenant=tenant, store=other_store
    )
    _document(
        admin,
        admin_conn_factory,
        {0: "냉장고 온도 다른테넌트비밀"},
        tenant=DB_TENANT_B,
        store=DB_STORE_B,
    )
    cite = f"doc:doc-{own[:8]}@{manifest.digest[:12]}#p1"
    gateway, calls = gateway_for(
        production,
        [
            (
                "",
                (ModelToolCall("manager_document_search", {"query": "냉장고 온도"}, "doc-search"),),
            ),
            (
                "",
                (
                    ModelToolCall(
                        "manager_answer",
                        {"text": f"냉장고 온도는 5도 이하입니다. 근거 {cite}"},
                        "answer-one",
                    ),
                ),
            ),
            ("문서 근거와 함께 답했습니다.", ()),
        ],
    )
    assert drive(production, gateway).termination_reason == "completed"
    second_request = json.dumps(calls[1], ensure_ascii=False)
    assert cite in second_request and "냉장고 온도는 5도 이하로 유지한다" in second_request
    assert "다른지점비밀" not in second_request and "다른테넌트비밀" not in second_request
    assert_policy_and_budget(
        production, gateway, calls, {"manager_document_search", "manager_answer"}
    )
    audit = json.dumps(
        admin.execute(
            "SELECT diff_ref FROM audit_log WHERE action LIKE 'tool_policy.%'"
        ).fetchall(),
        ensure_ascii=False,
    )
    assert "냉장고 온도는 5도" not in audit and "manager_document_search" in audit


def test_a_document_deleted_before_the_run_is_not_cited(production, admin_conn_factory):
    _, _, _, _, _, context, env = production
    admin, tenant, store = env["admin"], context.identity.tenant_id, context.identity.store_id
    track, _ = _document(
        admin, admin_conn_factory, {0: "삭제될문서 규칙"}, tenant=tenant, store=store
    )
    admin.execute("UPDATE okf_ingest_jobs SET status='purge_pending' WHERE track_id=%s", (track,))
    gateway, calls = gateway_for(
        production,
        [
            (
                "",
                (ModelToolCall("manager_document_search", {"query": "삭제될문서"}, "doc-search"),),
            ),
            (
                "",
                (
                    ModelToolCall(
                        "manager_answer", {"text": "관련 문서를 찾지 못했습니다."}, "answer-one"
                    ),
                ),
            ),
            ("근거 문서가 없다고 답했습니다.", ()),
        ],
    )
    assert drive(production, gateway).termination_reason == "completed"
    second_request = json.dumps(calls[1], ensure_ascii=False)
    assert "absent" in second_request and "삭제될문서 규칙" not in second_request
