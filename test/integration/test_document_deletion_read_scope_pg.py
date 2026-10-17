"""문서 삭제 뒤 개정 요청, 재승인 대기, 철회 기록의 읽기 범위 (P71-F053 보안 수정).

삭제된 문서를 가리키는 행은 계속 읽혀야 하지만, 삭제 전에 읽지 못하던 사람이 삭제 뒤에 읽게 되면
안 된다. 그래서 같은 사람들이 삭제 전과 후에 같은 것을 보는지 `app`과 `authenticated` 두 역할로
비교한다.
"""

from __future__ import annotations

import json
from dataclasses import replace
from uuid import uuid4

import psycopg
import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.document_revision import DocumentManifest
from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A, DB_TENANT_B
from test.integration.test_document_revision_lifecycle_pg import _plan, drain

pytestmark = pytest.mark.integration

OWNER = "scope-owner"
HQ = "scope-hq"
MANAGER_A = "scope-manager-a"
MANAGER_B = "scope-manager-b"
STAFF_A = "scope-staff-a"
FOREIGN_OWNER = "scope-foreign-owner"
SECOND_STORE = "cccccccc-1111-1111-1111-111111111111"

# (행위자, 역할, 테넌트) -> 문서가 살아 있을 때 읽을 수 있어야 하는가
ACTORS = {
    "owner": (OWNER, "owner", DB_TENANT_A, True),
    "hq_admin": (HQ, "hq_admin", DB_TENANT_A, True),
    "manager_of_the_document_store": (MANAGER_A, "store_manager", DB_TENANT_A, True),
    "manager_of_another_store": (MANAGER_B, "store_manager", DB_TENANT_A, False),
    "staff": (STAFF_A, "staff", DB_TENANT_A, False),
    "owner_of_another_tenant": (FOREIGN_OWNER, "owner", DB_TENANT_B, False),
}


@pytest.fixture
def world(seed_tenants, pg_admin, admin_conn_factory, app_conn_factory):
    from src.infrastructure.persistence.document_revisions import (
        PostgresDocumentRevisions,
        capture_document_manifest,
    )

    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,'A2')", (SECOND_STORE, DB_TENANT_A)
    )
    for tenant, actor, role, store in (
        (DB_TENANT_A, OWNER, "owner", None),
        (DB_TENANT_A, HQ, "hq_admin", None),
        (DB_TENANT_A, MANAGER_A, "store_manager", DB_STORE_A),
        (DB_TENANT_A, MANAGER_B, "store_manager", SECOND_STORE),
        (DB_TENANT_A, STAFF_A, "staff", DB_STORE_A),
        (DB_TENANT_B, FOREIGN_OWNER, "owner", None),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status,store_id) "
            "VALUES(%s,%s,%s,%s,'active',%s)",
            (str(uuid4()), tenant, actor, role, store),
        )
    plan = replace(_plan(DB_TENANT_A), template_id=str(uuid4()), store_id=DB_STORE_A)
    PostgresStandardsWriter(admin_conn_factory).plant(plan)

    def document(pages):
        track = str(uuid4())
        manifest = DocumentManifest.from_pages(pages)
        pg_admin.execute(
            "INSERT INTO okf_ingest_jobs(track_id,tenant_id,doc_id,workspace,scope,storage_key,"
            "content_type,content_hash,source_type,trust_level,review_status,sensitivity,"
            "idempotency_key,status,store_id) "
            "VALUES(%s,%s,%s,%s,'tenant','synthetic.txt','text/plain',%s,'manual',"
            "'L1','pending','internal',%s,'processed',%s)",
            (track, DB_TENANT_A, manifest.digest, DB_TENANT_A, manifest.digest, track, DB_STORE_A),
        )
        with admin_conn_factory() as conn:
            capture_document_manifest(conn, track_id=track, manifest=manifest)
        return track, manifest

    service = PostgresDocumentRevisions(app_conn_factory)
    owner = ProductIdentity(DB_TENANT_A, OWNER, "owner")
    old, new = document({0: "old rule", 1: "unchanged"}), document({0: "new rule", 1: "unchanged"})
    for item, page in (("fridge_temp", 0), ("floor_clean", 1)):
        service.link_source(
            owner,
            template_id=plan.template_id,
            template_version=1,
            item_id=item,
            track_id=old[0],
            page_idx=page,
            manifest_digest=old[1].digest,
        )
    service.submit(
        owner,
        revision_id=str(uuid4()),
        old_track_id=old[0],
        new_track_id=new[0],
        old_digest=old[1].digest,
        new_digest=new[1].digest,
        page_mapping=((0, 0), (1, 1)),
    )
    assert drain(admin_conn_factory) == 1
    return plan, old, new


def visible(pg_admin, db_role, actor, *, jwt_only=False):
    """해당 역할 세션에서 보이는 (개정 요청, 재승인 대기, 철회 기록) 행 수."""
    who, role, tenant, _ = ACTORS[actor]
    counts = {}
    with pg_admin.transaction():
        if jwt_only:
            claims = {"sub": who, "app_metadata": {"tenant_id": tenant, "role": role}}
            pg_admin.execute(
                "SELECT set_config('request.jwt.claims', %s, true)", (json.dumps(claims),)
            )
        else:
            GucTenantScope(tenant, actor_id=who, actor_role=role).apply(pg_admin)
        pg_admin.execute(f"SET LOCAL ROLE {db_role}")
        for name, table in (
            ("requests", "document_revision_requests"),
            ("reviews", "standard_revision_reviews"),
            ("withdrawals", "standard_source_withdrawals"),
        ):
            counts[name] = pg_admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
    return counts


def purge(admin_conn_factory, pg_admin, track):
    from src.infrastructure.okf.ingest_worker import drain_purge_jobs

    pg_admin.execute(
        "UPDATE okf_ingest_jobs SET status='purge_pending' WHERE track_id=%s", (track,)
    )
    with admin_conn_factory() as conn:
        assert drain_purge_jobs(conn, purge=lambda job: None, worker_id="scope").purged == 1


@pytest.mark.parametrize("db_role", ["app", "authenticated"])
@pytest.mark.parametrize("purged", ["old", "both"])
@pytest.mark.parametrize("actor", list(ACTORS))
def test_purge_never_lets_anyone_read_what_they_could_not_read_before(
    world, pg_admin, admin_conn_factory, db_role, purged, actor
):
    """`both`는 요청이 가리키는 두 문서가 모두 삭제된 경우다. 한쪽만 삭제되면 남은 문서의 역할·매장
    검사가 이미 막아 주므로, 삭제 가지에 검사가 없을 때 새는 것은 이 경우뿐이다."""
    _, old, new = world
    allowed = ACTORS[actor][3]
    before = visible(pg_admin, db_role, actor)
    assert (before["requests"], before["reviews"]) == ((1, 1) if allowed else (0, 0))
    purge(admin_conn_factory, pg_admin, old[0])
    if purged == "both":
        purge(admin_conn_factory, pg_admin, new[0])
    after = visible(pg_admin, db_role, actor)
    # 삭제 뒤에도 권한 있는 사람은 요청과 재승인 대기를 계속 보고, 없던 사람은 여전히 못 본다.
    assert (after["requests"], after["reviews"]) == ((1, 1) if allowed else (0, 0))
    # 철회 기록은 삭제 뒤에 생기고 같은 사람들에게만 보인다. 항목이 둘이다.
    assert after["withdrawals"] == (2 if allowed else 0)


@pytest.mark.parametrize("db_role", ["app", "authenticated"])
@pytest.mark.parametrize("actor", list(ACTORS))
def test_documents_waiting_for_purge_are_read_by_the_same_people(world, pg_admin, db_role, actor):
    _, old, new = world
    allowed = ACTORS[actor][3]
    pg_admin.execute(
        "UPDATE okf_ingest_jobs SET status='purge_pending' WHERE track_id IN (%s,%s)",
        (old[0], new[0]),
    )
    seen = visible(pg_admin, db_role, actor)
    assert (seen["requests"], seen["reviews"]) == ((1, 1) if allowed else (0, 0))


@pytest.mark.parametrize("db_role", ["app", "authenticated"])
@pytest.mark.parametrize("jwt_only", [False, True])
@pytest.mark.parametrize("actor", list(ACTORS))
def test_a_document_that_still_exists_but_cannot_be_read_stays_hidden(
    world, pg_admin, db_role, jwt_only, actor
):
    """job 행이 남은 실패 문서는 '삭제됨'이 아니다. 부재가 아니라 삭제의 양성 증거만 허용한다.

    `jwt_only`는 `app.tenant_id` 설정 없이 JWT 클레임만 있는 세션이다. 이 경로에서 job 행이
    보이지 않아도 문서가 삭제된 것으로 취급되면 안 된다.
    """
    _, old, _ = world
    pg_admin.execute("UPDATE okf_ingest_jobs SET status='failed' WHERE track_id=%s", (old[0],))
    seen = visible(pg_admin, db_role, actor, jwt_only=jwt_only)
    assert (seen["requests"], seen["reviews"]) == (0, 0)


@pytest.mark.parametrize("db_role", ["app", "authenticated"])
def test_a_document_of_another_store_that_still_exists_stays_hidden_from_other_managers(
    world, pg_admin, db_role
):
    _, old, new = world
    # 두 문서가 다른 매장 것으로 바뀌어도(job은 남음) 해당 매장 관리자만 읽는다.
    pg_admin.execute(
        "UPDATE okf_ingest_jobs SET store_id=%s WHERE track_id IN (%s,%s)",
        (SECOND_STORE, old[0], new[0]),
    )
    assert visible(pg_admin, db_role, "manager_of_the_document_store")["requests"] == 0
    assert visible(pg_admin, db_role, "manager_of_another_store")["requests"] == 1


@pytest.mark.parametrize("db_role", ["app", "authenticated"])
@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO standard_source_withdrawals(tenant_id,template_id,template_version,item_id,"
        "track_id,doc_id,page_idx,manifest_digest,excerpt_hash) SELECT tenant_id,template_id,"
        "template_version,item_id,gen_random_uuid(),doc_id,page_idx,manifest_digest,excerpt_hash "
        "FROM standard_source_withdrawals",
        "UPDATE standard_source_withdrawals SET doc_id='forged'",
        "DELETE FROM standard_source_withdrawals",
        "TRUNCATE standard_source_withdrawals",
    ],
)
def test_withdrawal_records_cannot_be_written_by_the_request_roles(
    world, pg_admin, admin_conn_factory, db_role, statement
):
    _, old, _ = world
    purge(admin_conn_factory, pg_admin, old[0])
    with pytest.raises(psycopg.errors.InsufficientPrivilege), pg_admin.transaction():
        GucTenantScope(DB_TENANT_A, actor_id=OWNER, actor_role="owner").apply(pg_admin)
        pg_admin.execute(f"SET LOCAL ROLE {db_role}")
        pg_admin.execute(statement)
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM standard_source_withdrawals").fetchone()["n"]
        == 2
    )


def test_a_delete_issued_by_the_app_role_is_still_recorded(world, pg_admin):
    """파기 워커가 아니라 NOBYPASSRLS인 `app` 세션이 지워도 트리거가 철회를 남긴다."""
    _, old, _ = world
    with pg_admin.transaction():
        GucTenantScope(DB_TENANT_A, actor_id=OWNER, actor_role="owner").apply(pg_admin)
        pg_admin.execute("SET LOCAL ROLE app")
        pg_admin.execute("DELETE FROM okf_ingest_jobs WHERE track_id=%s", (old[0],))
    rows = pg_admin.execute(
        "SELECT item_id FROM standard_source_withdrawals WHERE track_id=%s ORDER BY item_id",
        (old[0],),
    ).fetchall()
    assert [r["item_id"] for r in rows] == ["floor_clean", "fridge_temp"]


def test_the_definer_functions_are_owned_by_one_scoped_non_login_role(pg_admin):
    rows = pg_admin.execute(
        "SELECT p.proname,p.prosecdef,r.rolname,r.rolcanlogin,r.rolsuper,r.rolbypassrls "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
        "JOIN pg_roles r ON r.oid=p.proowner WHERE n.nspname='app' AND p.proname IN "
        "('record_withdrawn_document_sources','document_deleted','deleted_document_store')"
    ).fetchall()
    assert {r["proname"] for r in rows} == {
        "record_withdrawn_document_sources",
        "document_deleted",
        "deleted_document_store",
    }
    for row in rows:
        assert row["prosecdef"] is True
        assert row["rolname"] == "document_source_witness"
        assert not (row["rolcanlogin"] or row["rolsuper"] or row["rolbypassrls"])
