"""PLAN68 K15: actual DB denies private candidate/reviewer payload to staff."""

from dataclasses import replace
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from psycopg.rows import dict_row
from src.domain.services.korea_time import KST
from src.infrastructure.api.schedules import (
    DetectVacanciesBody,
    VacancyFairnessReviewBody,
    VacancyObjectionBody,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_contact_preparation_pg import inquiry as inquiry
from test.integration.test_manager_contact_source_transaction_pg import (
    contact_source as contact_source,
)
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker

pytestmark = [pytest.mark.integration, pytest.mark.security]


def detect(item):
    day = (
        item.admin.execute(
            "SELECT shift_start_at FROM schedule_vacancies WHERE id=%s", (item.vacancy,)
        )
        .fetchone()["shift_start_at"]
        .astimezone(KST)
        .date()
    )
    item.service.detect_vacancies(
        item.owner,
        DetectVacanciesBody(
            store_id=item.owner.store_id, date_from=day, date_to=day, timezone="Asia/Seoul"
        ),
    )


def staff(item, recipient=None):
    return replace(item.owner, actor_id=recipient or item.recipients[0], role="staff")


def private_rows(item, admin_conn_factory, *, role="app", identity=None):
    identity = identity or staff(item)
    factory = item.source.env["app"] if role == "app" else admin_conn_factory
    with factory() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        if role == "authenticated":
            cur.execute("SET LOCAL ROLE authenticated")
        GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
        cur.execute("SELECT id,artifact_kind,payload FROM schedule_vacancy_artifacts ORDER BY id")
        return cur.fetchall()


@pytest.mark.parametrize("db_role", ["app", "authenticated"])
def test_actual_staff_role_cannot_select_private_candidate_snapshot(
    inquiry, db_role, admin_conn_factory
):
    item = inquiry
    detect(item)
    raw = item.admin.execute(
        "SELECT payload FROM schedule_vacancy_artifacts WHERE artifact_kind='candidate_snapshot'"
    ).fetchone()["payload"]
    assert len(raw["candidates"]) >= 2 and "fairness_audit" in raw
    assert private_rows(item, admin_conn_factory, role=db_role) == []
    assert (
        item.admin.execute(
            "SELECT payload FROM schedule_vacancy_artifacts WHERE "
            "artifact_kind='candidate_snapshot'"
        ).fetchone()["payload"]
        == raw
    )


@pytest.mark.parametrize("db_role", ["app", "authenticated"])
def test_own_review_outcome_does_not_grant_private_reviewer_payload(
    inquiry, db_role, admin_conn_factory
):
    item = inquiry
    detect(item)
    mine = staff(item)
    objection = item.service.create_vacancy_objection(
        mine,
        vacancy_id=item.vacancy,
        body=VacancyObjectionBody(reason="own synthetic request", idempotency_key="privacy:own"),
    )
    item.service.review_vacancy_fairness(
        item.owner,
        vacancy_id=item.vacancy,
        body=VacancyFairnessReviewBody(
            objection_id=objection.id,
            outcome="confirmed_fair",
            reason="private reviewer reasoning",
            idempotency_key="privacy:review",
        ),
    )
    rows = private_rows(item, admin_conn_factory, role=db_role)
    assert len(rows) == 1 and rows[0]["artifact_kind"] == "employee_objection"
    assert "private reviewer reasoning" not in str(rows)
    assert (
        item.service.vacancy_self_status(mine, vacancy_id=item.vacancy).data.latest_review_outcome
        == "confirmed_fair"
    )


def projection(item, identity, *, tenant=None, vacancy=None, reviews=False):
    function = "schedule_vacancy_own_reviews" if reviews else "schedule_vacancy_own_candidate"
    with (
        item.source.env["app"]() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
        cur.execute(
            f"SELECT * FROM app.{function}(%s::uuid,%s::uuid)",
            (tenant or identity.tenant_id, vacancy or item.vacancy),
        )
        return cur.fetchall()


def test_actual_own_candidate_projection_has_only_id_and_eligibility(inquiry):
    item = inquiry
    detect(item)
    (mine,) = projection(item, staff(item))
    assert set(mine) == {"snapshot_id", "candidate_eligible"}
    assert mine["candidate_eligible"] is True
    assert (
        item.service.vacancy_self_status(
            staff(item), vacancy_id=item.vacancy
        ).data.candidate_eligible
        is True
    )
    assert projection(item, item.owner) == []
    assert projection(item, staff(item), tenant=str(uuid4())) == []
    assert projection(item, staff(item), vacancy=str(uuid4())) == []


@pytest.mark.parametrize("change", ["revoked", "resigned", "wrong_role", "wrong_store"])
def test_raw_artifact_and_minimal_functions_recheck_current_staff_authority(
    inquiry, admin_conn_factory, change
):
    item = inquiry
    detect(item)
    mine = staff(item)
    item.service.create_vacancy_objection(
        mine,
        vacancy_id=item.vacancy,
        body=VacancyObjectionBody(reason="own", idempotency_key="privacy:authority"),
    )
    assert len(private_rows(item, admin_conn_factory)) == 1
    assert len(projection(item, mine)) == 1
    if change == "revoked":
        item.admin.execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (mine.actor_id,)
        )
    elif change == "resigned":
        item.admin.execute(
            "UPDATE staff SET employment_status='resigned' WHERE staff_id=%s", (mine.actor_id,)
        )
    elif change == "wrong_role":
        item.admin.execute(
            "UPDATE tenant_memberships SET role='store_manager' WHERE user_id=%s", (mine.actor_id,)
        )
    else:
        item.admin.execute(
            "UPDATE tenant_memberships SET store_id=NULL WHERE user_id=%s", (mine.actor_id,)
        )
    for role in ("app", "authenticated"):
        assert private_rows(item, admin_conn_factory, role=role) == []
    assert projection(item, mine) == [] and projection(item, mine, reviews=True) == []


def test_permissive_policy_cannot_reopen_private_rows_or_cross_tenant(inquiry, admin_conn_factory):
    item = inquiry
    detect(item)
    item.admin.execute(
        "CREATE POLICY privacy_test_permissive ON schedule_vacancy_artifacts "
        "FOR SELECT TO app,authenticated USING (true)"
    )
    try:
        for role in ("app", "authenticated"):
            assert private_rows(item, admin_conn_factory, role=role) == []
            assert (
                private_rows(
                    item,
                    admin_conn_factory,
                    role=role,
                    identity=replace(staff(item), tenant_id=str(uuid4())),
                )
                == []
            )
    finally:
        item.admin.execute("DROP POLICY privacy_test_permissive ON schedule_vacancy_artifacts")


def test_staff_cannot_insert_a_private_snapshot_even_with_exact_existing_shape(inquiry):
    item = inquiry
    detect(item)
    with (
        item.source.env["app"]() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        GucTenantScope(item.owner.tenant_id, item.recipients[0], "staff").apply(conn)
        with pytest.raises(InsufficientPrivilege):
            cur.execute(
                "INSERT INTO schedule_vacancy_artifacts(id,tenant_id,store_id,vacancy_id,"
                "artifact_kind,subject_staff_id,actor_id,actor_role,payload,payload_hash,"
                "risk_tier,approval_contract,idempotency_key) VALUES (%s,%s,%s,%s,"
                "'candidate_snapshot',%s,%s,'staff','{}'::jsonb,%s,'R1','NONE','privacy:forged')",
                (
                    str(uuid4()),
                    item.owner.tenant_id,
                    item.owner.store_id,
                    item.vacancy,
                    item.recipients[0],
                    item.recipients[0],
                    "a" * 64,
                ),
            )


def test_definer_projection_ignores_untrusted_temporary_relation(inquiry):
    item = inquiry
    detect(item)
    with (
        item.source.env["app"]() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        GucTenantScope(item.owner.tenant_id, item.recipients[0], "staff").apply(conn)
        cur.execute("CREATE TEMP TABLE schedule_vacancy_artifacts (payload text)")
        cur.execute(
            "INSERT INTO pg_temp.schedule_vacancy_artifacts VALUES ('forged private payload')"
        )
        cur.execute(
            "SELECT * FROM app.schedule_vacancy_own_candidate(%s::uuid,%s::uuid)",
            (item.owner.tenant_id, item.vacancy),
        )
        (mine,) = cur.fetchall()
        assert (
            set(mine) == {"snapshot_id", "candidate_eligible"}
            and mine["candidate_eligible"] is True
        )
