"""초대 토큰의 방어 3종 — user-scope 완화를 정당화하는 조건 (F0).

## 🔴 왜 이 파일이 필요한가

`test_user_scope_call_sites.py` 는 `invitations.py` 를 user-scope 허용 목록에 넣었다.
그 완화의 대가는 **토큰이 곧 인가 근거**라는 것이다 — tenant scope 도, 역할 게이트도 없이
토큰 하나가 매장 합류 자격을 준다.

그래서 그 예외는 **조건부**다. 방어가 셋 다 살아 있을 때만 정당하다:

1. **추측 불가** — 256비트 난수
2. **만료** — 무한히 유효한 자격증명이 아니다
3. **단회성** — 한 번 쓰면 끝, 경합에서도 한 번

그 허용 목록의 주석이 이 파일을 지목한다. 여기가 비면 그 예외는 근거를 잃는다.

🔒 **저장 형태도 함께 본다.** 토큰 원문이 DB 에 남으면 DB 유출이 곧 유효한 초대장 다발이다.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.workspace_provisioning import UserScopeIdentity
from src.infrastructure.api.invitations import (
    _TOKEN_BYTES,
    PostgresInvitationAcceptanceService,
    PostgresStaffInvitationService,
    _hash_token,
)
from src.infrastructure.api.main import create_app


def _anonymous_user_scope() -> UserScopeIdentity:
    """초대와 무관한 아무 사용자.

    🔒 `actor_id` 와 `subject` 에 **같은 값**을 넣는다 — Supabase 시절 공급자 계정 id 가
    `users.id` 와 같았던 사실의 정확한 표현이다. 둘을 따로 뽑으면 "다른 사람의 계정에
    소속을 쓰는" 상태를 시험이 정상으로 취급하게 된다.
    """
    value = str(uuid4())
    return UserScopeIdentity(actor_id=value, subject=value)


pytestmark = [pytest.mark.security, pytest.mark.integration]


class _Directory:
    def __init__(self) -> None:
        self.calls: list[dict[str, str | None]] = []

    def assign_tenant(
        self, *, subject: str, tenant_id: str, role: str, store_id: str | None = None
    ) -> None:
        self.calls.append(
            {"subject": subject, "tenant_id": tenant_id, "role": role, "store_id": store_id}
        )


@pytest.fixture
def seeded(pg_admin) -> tuple[str, str, str]:
    tenant_id, store_id, owner_id = str(uuid4()), str(uuid4()), str(uuid4())
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'토큰 테스트')", (tenant_id,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'1호점')", (store_id, tenant_id)
    )
    pg_admin.execute(
        "INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,'owner')", (owner_id, tenant_id)
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,NULL,'owner','active')",
        (str(uuid4()), tenant_id, owner_id),
    )
    return tenant_id, store_id, owner_id


def _issue_token(app_conn_factory, seeded: tuple[str, str, str]) -> str:
    tenant_id, store_id, owner_id = seeded
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda t: ProductIdentity(tenant_id, owner_id, "owner"),
            invitation_service=PostgresStaffInvitationService(app_conn_factory),
        )
    )
    response = client.post(
        "/v1/invitations",
        headers={"Authorization": "Bearer any"},
        json={"storeId": store_id, "role": "staff"},
    )
    assert response.status_code == 201, response.text
    return str(response.json()["token"])


# ------------------------------------------------------------------- 방어 1: 난수


def test_the_token_is_unguessable(app_conn_factory, seeded) -> None:
    """🔒 256비트. 이 토큰 하나가 매장 합류 자격이다."""
    assert _TOKEN_BYTES >= 32
    token = _issue_token(app_conn_factory, seeded)
    # url-safe base64 는 3바이트→4문자다. 32바이트면 최소 43문자.
    assert len(token) >= 43
    assert re.fullmatch(r"[A-Za-z0-9_-]+", token)


def test_two_invitations_never_share_a_token(app_conn_factory, seeded) -> None:
    """공허한 통과 방지 — 상수를 읽는 것만으로는 실제 발급이 난수인지 알 수 없다."""
    tokens = {_issue_token(app_conn_factory, seeded) for _ in range(5)}
    assert len(tokens) == 5


# --------------------------------------------------------------- 방어 2: 저장 형태


def test_the_raw_token_is_never_stored(app_conn_factory, pg_admin, seeded) -> None:
    """🔒 DB 가 유출되면 저장된 원문은 **그대로 유효한 초대장**이다."""
    token = _issue_token(app_conn_factory, seeded)

    rows = pg_admin.execute(
        "SELECT token_hash FROM staff_invitations WHERE tenant_id=%s", (seeded[0],)
    ).fetchall()

    assert rows, "발급된 초대가 없다 — 아래 단언이 공허해진다"
    stored = {str(row["token_hash"]) for row in rows}
    assert token not in stored
    assert _hash_token(token) in stored
    # 해시 형태까지 고정한다 — 컬럼 CHECK 와 같은 계약이다.
    assert all(re.fullmatch(r"[0-9a-f]{64}", value) for value in stored)


def test_a_wrong_token_does_not_reveal_whether_it_exists(app_conn_factory, seeded) -> None:
    """🔒 "틀린 토큰"과 "없는 초대"를 가르면 무차별 대입에 신호를 준다."""
    _issue_token(app_conn_factory, seeded)
    directory = _Directory()
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            invitation_acceptance=PostgresInvitationAcceptanceService(
                app_conn_factory, auth_directory=directory
            ),
        )
    )
    response = client.get("/v1/invitations/preview", params={"token": "z" * 43})
    assert response.status_code == 404
    assert response.json()["detail"] == "invitation_not_found"


# ----------------------------------------------------------- 방어 3: 만료 · 단회성


def test_an_expired_token_cannot_be_spent(app_conn_factory, admin_conn_factory, seeded) -> None:
    """🔒 만료가 없으면 잊힌 카카오톡 링크가 영원한 자격증명이 된다."""
    token = _issue_token(app_conn_factory, seeded)
    directory = _Directory()
    later = datetime.now(UTC) + timedelta(days=8)
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            user_scope_resolver=lambda t: _anonymous_user_scope(),
            invitation_acceptance=PostgresInvitationAcceptanceService(
                admin_conn_factory, auth_directory=directory, clock=lambda: later
            ),
        )
    )
    response = client.post(
        "/v1/invitations/accept",
        headers={"Authorization": "Bearer any"},
        params={"token": token},
        json={
            "name": "김직원",
            "selfConsentRef": "consent:x",
            "birthDate": "2000-01-01",
            "hireDate": "2026-08-01",
        },
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "expired"
    # 🔒 부작용이 **하나도** 없어야 한다 — 거부인데 디렉터리가 불렸다면 토큰은 이미 쓰였다.
    assert directory.calls == []


def test_a_spent_token_cannot_be_reused_by_someone_else(
    app_conn_factory, admin_conn_factory, pg_admin, seeded
) -> None:
    """🔒 **단회성**. 링크가 단톡방에 돌면 두 번째 사람도 같은 매장에 들어온다.

    첫 수락자와 **다른** 계정으로 시도한다 — 같은 계정으로만 확인하면 "멱등" 과 구분되지
    않고, 우리가 막아야 하는 것은 멱등이 아니라 **제3자 재사용**이다.
    """
    token = _issue_token(app_conn_factory, seeded)
    first, second = str(uuid4()), str(uuid4())
    body = {
        "name": "김직원",
        "selfConsentRef": "consent:x",
        "birthDate": "2000-01-01",
        "hireDate": "2026-08-01",
    }

    def _client(actor: str) -> TestClient:
        return TestClient(
            create_app(
                readiness_probe=lambda: [],
                tick_runner=lambda: {},
                user_scope_resolver=lambda t: UserScopeIdentity(actor_id=actor, subject=actor),
                invitation_acceptance=PostgresInvitationAcceptanceService(
                    admin_conn_factory, auth_directory=_Directory()
                ),
            )
        )

    assert (
        _client(first)
        .post(
            "/v1/invitations/accept",
            headers={"Authorization": "Bearer any"},
            params={"token": token},
            json=body,
        )
        .status_code
        == 200
    )
    replay = _client(second).post(
        "/v1/invitations/accept",
        headers={"Authorization": "Bearer any"},
        params={"token": token},
        json=body,
    )

    assert replay.status_code == 409
    assert replay.json()["detail"] == "already_accepted"
    # 두 번째 사람에게는 아무 근거도 생기지 않았다.
    leftovers = pg_admin.execute(
        "SELECT count(*) AS total FROM tenant_memberships WHERE user_id=%s", (second,)
    ).fetchone()
    assert int(leftovers["total"]) == 0
