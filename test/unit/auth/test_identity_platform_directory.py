"""Identity Platform 소속 쓰기 (PLAN_63 Phase B · D63-03).

가입·초대 수락 직후 서버가 **커스텀 클레임**을 적어야, 다음 토큰부터 tenant-scope API 가
열린다. 그 쓰기는 Identity Toolkit `accounts:update` 이고 `localId` 와 `customAttributes`
를 요구한다(2026-09-04 공식 문서 확인).

🔒 **쓰기 실패는 예외로 올린다.** 호출자가 트랜잭션 **안에서** 부르므로, 조용히 넘기면
테넌트는 존재하는데 토큰은 영원히 그것을 모르는 계정이 남는다.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from src.infrastructure.auth.directory_errors import AuthDirectoryUnavailable
from src.infrastructure.auth.identity_claims import (
    CLAIM_NAMESPACE,
    ClaimContractError,
    Membership,
    read_membership,
)
from src.infrastructure.auth.identity_platform_directory import (
    ACCOUNTS_UPDATE_URL,
    IDENTITY_TOOLKIT_SCOPES,
    IdentityPlatformAuthDirectory,
)

_PROJECT = "store-os-prod"
_SUBJECT = "kR3nQ0pLm9XcVb2As5Df7Gh1Jk4Z"
_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "22222222-2222-2222-2222-222222222222"


class _Response:
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        # 🔒 본문에는 사용자 레코드가 통째로 담긴다. 대역이 그것을 흉내 내야 "본문을
        #    싣지 않는다" 는 단언이 공허하지 않다.
        self.text = json.dumps({"localId": _SUBJECT, "email": "owner@example.com"})


class _Session:
    def __init__(self, status_code: int = 200, raises: Exception | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self._status = status_code
        self._raises = raises

    def post(self, url: str, **kwargs: Any) -> _Response:
        self.calls.append({"url": url, **kwargs})
        if self._raises is not None:
            raise self._raises
        return _Response(self._status)


def _directory(session: _Session) -> IdentityPlatformAuthDirectory:
    return IdentityPlatformAuthDirectory(project_id=_PROJECT, session=session)


# ── 요청 모양 ─────────────────────────────────────────────────────────────────


def test_it_posts_the_documented_accounts_update_request() -> None:
    session = _Session()
    _directory(session).assign_tenant(
        subject=_SUBJECT, tenant_id=_TENANT, role="owner", store_id=_STORE
    )

    assert len(session.calls) == 1
    call = session.calls[0]
    assert call["url"] == ACCOUNTS_UPDATE_URL.format(project_id=_PROJECT)
    assert call["json"]["localId"] == _SUBJECT
    assert call["timeout"] == pytest.approx(5.0)


def test_the_written_claims_are_the_shared_contract() -> None:
    """🥇 **왕복** — 쓰는 쪽이 읽는 쪽의 계약을 그대로 쓴다.

    두 어댑터가 각자 키 모양을 적으면 한쪽만 바뀌었을 때 역할이 빈 토큰이 돌고, 그 실패는
    만료가 아니라 권한 부족으로 나타난다(D63-03).
    """
    session = _Session()
    _directory(session).assign_tenant(
        subject=_SUBJECT, tenant_id=_TENANT, role="store_manager", store_id=_STORE
    )
    written = json.loads(session.calls[0]["json"]["customAttributes"])
    assert read_membership(written) == Membership(
        tenant_id=_TENANT, role="store_manager", store_id=_STORE
    )


def test_an_absent_store_is_written_as_an_explicit_null() -> None:
    """🔒 명시적 `null` 이 곧 *"이 계정은 매장에 묶여 있지 않다"* 는 선언이다."""
    session = _Session()
    _directory(session).assign_tenant(subject=_SUBJECT, tenant_id=_TENANT, role="owner")
    written = json.loads(session.calls[0]["json"]["customAttributes"])
    assert written[CLAIM_NAMESPACE]["store_id"] is None


# ── 나가지 않는 경우 ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("subject", ["", "   "])
def test_an_empty_subject_never_reaches_the_vendor(subject: str) -> None:
    """🔒 빈 `localId` 로 나가면 벤더가 400 을 주고, 그 실패는 "가입 실패" 로만 보인다."""
    session = _Session()
    with pytest.raises(AuthDirectoryUnavailable):
        _directory(session).assign_tenant(subject=subject, tenant_id=_TENANT, role="owner")
    assert session.calls == []


def test_a_role_outside_the_contract_never_becomes_a_claim() -> None:
    """🔒 모양 검사는 **쓰기 전에** 한다 — 읽는 자리에서만 하면 이미 토큰에 실린 뒤다."""
    session = _Session()
    with pytest.raises(ClaimContractError):
        _directory(session).assign_tenant(subject=_SUBJECT, tenant_id=_TENANT, role="root")
    assert session.calls == []


# ── 실패 ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("status", [400, 401, 403, 404, 429, 500, 503])
def test_a_refused_write_is_reported_without_the_response_body(status: int) -> None:
    """🔒 본문을 싣지 않는다 — Identity Toolkit 오류 본문에는 사용자 레코드가 통째로 담긴다."""
    session = _Session(status_code=status)
    with pytest.raises(AuthDirectoryUnavailable) as caught:
        _directory(session).assign_tenant(subject=_SUBJECT, tenant_id=_TENANT, role="owner")
    message = str(caught.value)
    assert str(status) in message
    assert "owner@example.com" not in message
    assert _SUBJECT not in message


def test_a_transport_failure_is_reported_as_unavailable() -> None:
    """🔒 예외 문장을 그대로 옮기지 않는다 — URL·본문 조각이 섞인다."""
    session = _Session(raises=RuntimeError(f"connection to {_SUBJECT} failed"))
    with pytest.raises(AuthDirectoryUnavailable) as caught:
        _directory(session).assign_tenant(subject=_SUBJECT, tenant_id=_TENANT, role="owner")
    assert _SUBJECT not in str(caught.value)


# ── 설정 ──────────────────────────────────────────────────────────────────────


def test_a_directory_without_a_project_refuses_to_exist() -> None:
    for empty in ("", "   "):
        with pytest.raises(ValueError):
            IdentityPlatformAuthDirectory(project_id=empty, session=_Session())


def test_the_scope_is_the_documented_one() -> None:
    """`accounts:update` 는 `identitytoolkit` 또는 `cloud-platform` 스코프를 요구한다."""
    assert IDENTITY_TOOLKIT_SCOPES == ("https://www.googleapis.com/auth/cloud-platform",)


def test_credentials_are_not_fetched_until_a_write_happens() -> None:
    """🔒 조립 시점에 ADC 를 요구하면 **자격증명이 없는 개발 기계에서 앱이 뜨지 않는다.**

    세션을 주입하지 않고 만들어도 생성 자체는 성립해야 한다.
    """
    directory = IdentityPlatformAuthDirectory(project_id=_PROJECT)
    assert directory.session is None
