"""채용 조건은 점주가 정하고, 수락은 개인정보만 채운다 (P71-F023).

초대를 받은 사람이 입사일을 직접 적으면 계속근로기간·연차·퇴직금 판정의 입력이 본인 진술이 된다.
같은 사람이 새 초대를 다시 수락하면 기존 입사일과 연소자 표시가 새로 적은 값으로 바뀌어, 연소자
야간근로 금지 판정이 조용히 꺼질 수 있다. 이 파일은 두 경로를 PG에서 시험한다.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.workspace_provisioning import UserScopeIdentity

from test.integration.test_staff_invitations_pg import (
    _accept_body,
    _auth,
    _client,
    _issue,
    _RecordingDirectory,
)
from test.integration.test_staff_invitations_pg import owner as owner  # noqa: F401
from test.integration.test_staff_invitations_pg import store as store  # noqa: F401
from test.integration.test_staff_invitations_pg import tenant as tenant  # noqa: F401

pytestmark = pytest.mark.integration


def _issue_with_terms(
    app_conn_factory,
    admin_conn_factory,
    directory,
    *,
    tenant: str,
    owner: str,
    store: str,
    issuer_role: str = "owner",
    **terms: object,
):
    client = _client(
        app_conn_factory,
        admin_conn_factory,
        directory,
        identity=ProductIdentity(tenant, owner, issuer_role),  # type: ignore[arg-type]
    )
    return client.post(
        "/v1/invitations",
        headers=_auth(),
        json={"storeId": store, "role": "staff", "inviteeLabel": "새 직원", **terms},
    )


def _accept(app_conn_factory, admin_conn_factory, directory, token, invitee_id, body):
    return _client(
        app_conn_factory,
        admin_conn_factory,
        directory,
        user=UserScopeIdentity(actor_id=invitee_id, subject=invitee_id),
    ).post("/v1/invitations/accept", headers=_auth(), params={"token": token}, json=body)


def _staff_row(pg_admin, invitee_id: str) -> dict:
    return pg_admin.execute(
        "SELECT hire_date, is_minor, hourly_wage_krw FROM staff WHERE staff_id=%s", (invitee_id,)
    ).fetchone()


class TestTheOwnerConfirmsTheHiringTerms:
    def test_the_invitation_carries_the_confirmed_hire_date_and_wage_into_the_staff_row(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, store, owner
    ) -> None:
        directory = _RecordingDirectory()
        issued = _issue_with_terms(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
            hireDate="2026-07-01",
            hourlyWageKrw=11000,
        )
        assert issued.status_code == 201, issued.text
        invitee_id = str(uuid4())
        body = {k: v for k, v in _accept_body().items() if k != "hireDate"}
        accepted = _accept(
            app_conn_factory,
            admin_conn_factory,
            directory,
            issued.json()["token"],
            invitee_id,
            body,
        )
        assert accepted.status_code == 200, accepted.text
        row = _staff_row(pg_admin, invitee_id)
        assert str(row["hire_date"]) == "2026-07-01"
        assert row["hourly_wage_krw"] == 11000

    def test_the_invitee_cannot_replace_the_confirmed_hire_date(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, store, owner
    ) -> None:
        directory = _RecordingDirectory()
        issued = _issue_with_terms(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
            hireDate="2026-07-01",
        )
        token = issued.json()["token"]
        invitee_id = str(uuid4())
        different = {**_accept_body(), "hireDate": "2026-05-01"}
        refused = _accept(
            app_conn_factory, admin_conn_factory, directory, token, invitee_id, different
        )
        assert refused.status_code == 422, refused.text
        assert (
            pg_admin.execute(
                "SELECT count(*) AS n FROM staff WHERE staff_id=%s", (invitee_id,)
            ).fetchone()["n"]
            == 0
        )
        # Control: the same token accepts once the invitee agrees with the confirmed date.
        same = {**_accept_body(), "hireDate": "2026-07-01"}
        assert (
            _accept(
                app_conn_factory, admin_conn_factory, directory, token, invitee_id, same
            ).status_code
            == 200
        )

    def test_an_invitation_without_a_confirmed_hire_date_still_needs_the_invitee_date(
        self, app_conn_factory, admin_conn_factory, tenant, store, owner
    ) -> None:
        directory = _RecordingDirectory()
        token, _ = _issue(
            app_conn_factory, admin_conn_factory, directory, tenant=tenant, owner=owner, store=store
        )
        body = {k: v for k, v in _accept_body().items() if k != "hireDate"}
        refused = _accept(
            app_conn_factory, admin_conn_factory, directory, token, str(uuid4()), body
        )
        assert refused.status_code == 422, refused.text

    def test_a_store_manager_cannot_set_the_wage_or_the_hire_date(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, store, owner
    ) -> None:
        # The manager belongs to this store, so scope is not what refuses the terms.
        manager = str(uuid4())
        pg_admin.execute(
            "INSERT INTO users(id,tenant_id,store_id,role) VALUES (%s,%s,%s,'store_manager')",
            (manager, tenant, store),
        )
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'store_manager','active')",
            (str(uuid4()), tenant, manager, store),
        )
        directory = _RecordingDirectory()
        plain = _issue_with_terms(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=manager,
            store=store,
            issuer_role="store_manager",
        )
        assert plain.status_code == 201, plain.text
        for terms in ({"hourlyWageKrw": 15000}, {"hireDate": "2026-07-01"}):
            response = _issue_with_terms(
                app_conn_factory,
                admin_conn_factory,
                directory,
                tenant=tenant,
                owner=manager,
                store=store,
                issuer_role="store_manager",
                **terms,
            )
            assert response.status_code == 403, response.text

    def test_the_preview_shows_the_confirmed_hire_date_but_not_the_wage(
        self, app_conn_factory, admin_conn_factory, tenant, store, owner
    ) -> None:
        directory = _RecordingDirectory()
        issued = _issue_with_terms(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
            hireDate="2026-07-01",
            hourlyWageKrw=11000,
        )
        preview = _client(app_conn_factory, admin_conn_factory, directory).get(
            "/v1/invitations/preview", params={"token": issued.json()["token"]}
        )
        assert preview.status_code == 200, preview.text
        assert preview.json()["hireDate"] == "2026-07-01"
        assert "11000" not in preview.text and "hourly" not in preview.text.lower()


class TestReacceptingDoesNotRewriteTheEmploymentRecord:
    def _first_acceptance(
        self, app_conn_factory, admin_conn_factory, directory, *, tenant, owner, store, body
    ) -> str:
        token, _ = _issue(
            app_conn_factory, admin_conn_factory, directory, tenant=tenant, owner=owner, store=store
        )
        invitee_id = str(uuid4())
        assert (
            _accept(
                app_conn_factory, admin_conn_factory, directory, token, invitee_id, body
            ).status_code
            == 200
        )
        return invitee_id

    def test_a_second_invitation_keeps_the_first_hire_date(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, store, owner
    ) -> None:
        directory = _RecordingDirectory()
        invitee_id = self._first_acceptance(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
            body=_accept_body(),
        )
        token, _ = _issue(
            app_conn_factory, admin_conn_factory, directory, tenant=tenant, owner=owner, store=store
        )
        again = {**_accept_body(), "hireDate": "2026-09-10"}
        assert (
            _accept(
                app_conn_factory, admin_conn_factory, directory, token, invitee_id, again
            ).status_code
            == 200
        )
        assert str(_staff_row(pg_admin, invitee_id)["hire_date"]) == "2026-08-01"

    def test_a_second_invitation_cannot_clear_the_minor_flag(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, store, owner
    ) -> None:
        directory = _RecordingDirectory()
        invitee_id = self._first_acceptance(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
            body={**_accept_body(), "birthDate": "2012-03-05"},
        )
        assert _staff_row(pg_admin, invitee_id)["is_minor"] is True
        token, _ = _issue(
            app_conn_factory, admin_conn_factory, directory, tenant=tenant, owner=owner, store=store
        )
        adult_claim = {**_accept_body(), "birthDate": "1990-03-05"}
        assert (
            _accept(
                app_conn_factory, admin_conn_factory, directory, token, invitee_id, adult_claim
            ).status_code
            == 200
        )
        assert _staff_row(pg_admin, invitee_id)["is_minor"] is True

    def test_a_second_invitation_keeps_the_confirmed_wage_unless_the_owner_sets_a_new_one(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, store, owner
    ) -> None:
        directory = _RecordingDirectory()
        first = _issue_with_terms(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
            hireDate="2026-07-01",
            hourlyWageKrw=11000,
        )
        invitee_id = str(uuid4())
        body = {k: v for k, v in _accept_body().items() if k != "hireDate"}
        _accept(
            app_conn_factory, admin_conn_factory, directory, first.json()["token"], invitee_id, body
        )
        # A later invitation without a wage must not erase the wage the owner already set.
        token, _ = _issue(
            app_conn_factory, admin_conn_factory, directory, tenant=tenant, owner=owner, store=store
        )
        _accept(app_conn_factory, admin_conn_factory, directory, token, invitee_id, _accept_body())
        assert _staff_row(pg_admin, invitee_id)["hourly_wage_krw"] == 11000
        # An owner-confirmed new wage replaces it.
        third = _issue_with_terms(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
            hourlyWageKrw=12000,
        )
        _accept(
            app_conn_factory,
            admin_conn_factory,
            directory,
            third.json()["token"],
            invitee_id,
            _accept_body(),
        )
        assert _staff_row(pg_admin, invitee_id)["hourly_wage_krw"] == 12000
