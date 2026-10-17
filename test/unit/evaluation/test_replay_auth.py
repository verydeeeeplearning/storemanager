"""P71-C07: 읽기 전용 replay 신원 검사는 위조 신원과 과거 권한 재사용을 거부합니다."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.evaluation.application_scenarios import AuthenticatedEvalPrincipal
from src.infrastructure.evaluation.replay_auth import (
    InMemoryReplayGrantLedger,
    ReplayAuthorizer,
    ReplayGrant,
    ReplaySource,
    decode_grant,
    encode_grant,
    sign_grant,
)

KEY = b"k" * 32
OTHER_KEY = b"o" * 32
TENANT = "11111111-1111-4111-8111-111111111111"
OTHER_TENANT = "99999999-9999-4999-8999-999999999999"
OWNER = "22222222-2222-4222-8222-222222222222"
OTHER_ACTOR = "55555555-5555-4555-8555-555555555555"
STORE = "44444444-4444-4444-8444-444444444444"
OTHER_STORE = "66666666-6666-4666-8666-666666666666"
RUN = "run-source-1"
NOW = datetime(2026, 10, 11, 9, 0, tzinfo=UTC)


class Access:
    """현재 멤버십을 돌려주는 대역입니다. 회수하면 PermissionDenied를 냅니다."""

    def __init__(self, role: str = "owner", stores: frozenset[str] = frozenset({STORE})) -> None:
        self.role, self.stores, self.revoked = role, stores, False
        self.asked: list[Any] = []

    def resolve(self, identity: Any) -> ConversationAccess:
        self.asked.append(identity)
        if self.revoked:
            raise PermissionDenied("membership revoked")
        return ConversationAccess(identity.tenant_id, identity.actor_id, self.stores, self.role)


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


def grant(**changes: Any) -> ReplayGrant:
    base = ReplayGrant(
        grant_id="grant-1",
        source_run_id=RUN,
        tenant_id=TENANT,
        store_id=STORE,
        actor_id=OWNER,
        issued_at=NOW,
        expires_at=NOW + timedelta(seconds=120),
    )
    return sign_grant(KEY, replace(base, **changes))


def source(**changes: Any) -> ReplaySource:
    return replace(
        ReplaySource(run_id=RUN, tenant_id=TENANT, store_id=STORE, actor_id=OWNER, role="owner"),
        **changes,
    )


def principal(tenant: str = TENANT) -> AuthenticatedEvalPrincipal:
    return AuthenticatedEvalPrincipal(
        principal_ref="principal:eval-server", tenant_id=tenant, authentication_ref="auth:server-1"
    )


def build(access: Access | None = None) -> tuple[ReplayAuthorizer, Access, Clock]:
    access = access or Access()
    clock = Clock()
    return (
        ReplayAuthorizer(key=KEY, access=access, ledger=InMemoryReplayGrantLedger(), clock=clock),
        access,
        clock,
    )


def test_authority_comes_from_current_membership_not_from_the_request() -> None:
    authorizer, access, _ = build(Access(role="store_manager"))
    authority = authorizer.authorize(grant(), principal(), source())
    # 원래 실행의 owner 권한이 아니라 지금의 store_manager 권한을 쓴다.
    assert (authority.role, authority.store_id, authority.actor_id) == (
        "store_manager",
        STORE,
        OWNER,
    )
    assert authority.tenant_id == TENANT and authority.source_run_id == RUN
    assert access.asked[0].tenant_id == TENANT and access.asked[0].actor_id == OWNER


def test_a_grant_signed_with_another_key_is_forged() -> None:
    authorizer, _, _ = build()
    forged = sign_grant(OTHER_KEY, replace(grant(), signature=""))
    with pytest.raises(PermissionDenied, match="forged"):
        authorizer.authorize(forged, principal(), source())


@pytest.mark.parametrize(
    "field,value",
    [("actor_id", OTHER_ACTOR), ("tenant_id", OTHER_TENANT), ("store_id", OTHER_STORE)],
)
def test_changing_a_signed_field_after_signing_is_rejected(field: str, value: str) -> None:
    authorizer, _, _ = build()
    with pytest.raises(PermissionDenied, match="forged"):
        authorizer.authorize(replace(grant(), **{field: value}), principal(), source())


@pytest.mark.parametrize(
    "changes",
    [
        {"actor_id": OTHER_ACTOR},
        {"tenant_id": OTHER_TENANT},
        {"store_id": OTHER_STORE},
        {"run_id": "run-other"},
    ],
)
def test_a_validly_signed_grant_for_another_identity_does_not_match_the_source(
    changes: dict[str, str],
) -> None:
    authorizer, _, _ = build()
    with pytest.raises(PermissionDenied, match="source"):
        authorizer.authorize(grant(), principal(), source(**changes))


def test_the_authenticated_principal_must_belong_to_the_grant_tenant() -> None:
    authorizer, _, _ = build()
    with pytest.raises(PermissionDenied, match="principal"):
        authorizer.authorize(grant(), principal(OTHER_TENANT), source())


def test_expired_and_future_and_overlong_grants_are_rejected() -> None:
    authorizer, _, clock = build()
    clock.now = NOW + timedelta(seconds=121)
    with pytest.raises(PermissionDenied, match="expired"):
        authorizer.authorize(grant(), principal(), source())
    clock.now = NOW - timedelta(seconds=1)
    with pytest.raises(PermissionDenied, match="not yet valid"):
        authorizer.authorize(grant(), principal(), source())
    clock.now = NOW
    with pytest.raises(PermissionDenied, match="lifetime"):
        authorizer.authorize(grant(expires_at=NOW + timedelta(hours=1)), principal(), source())


def test_a_grant_is_single_use() -> None:
    authorizer, _, _ = build()
    authorizer.authorize(grant(), principal(), source())
    with pytest.raises(PermissionDenied, match="already used"):
        authorizer.authorize(grant(), principal(), source())


def test_a_rejected_request_does_not_burn_the_grant() -> None:
    authorizer, access, _ = build()
    access.revoked = True
    with pytest.raises(PermissionDenied):
        authorizer.authorize(grant(), principal(), source())
    access.revoked = False
    assert authorizer.authorize(grant(), principal(), source()).grant_id == "grant-1"


@pytest.mark.parametrize("role", ["staff", "auditor"])
def test_a_role_that_lost_manager_read_authority_is_rejected_even_if_the_run_had_it(
    role: str,
) -> None:
    authorizer, _, _ = build(Access(role=role))
    with pytest.raises(PermissionDenied, match="role"):
        authorizer.authorize(grant(), principal(), source(role="owner"))


def test_a_store_removed_from_current_membership_is_rejected() -> None:
    authorizer, _, _ = build(Access(stores=frozenset({OTHER_STORE})))
    with pytest.raises(PermissionDenied, match="store"):
        authorizer.authorize(grant(), principal(), source())


def test_authority_is_rechecked_when_it_expires_or_the_membership_is_revoked() -> None:
    authorizer, access, clock = build()
    authority = authorizer.authorize(grant(), principal(), source())
    authorizer.assert_current(authority)
    access.revoked = True
    with pytest.raises(PermissionDenied):
        authorizer.assert_current(authority)
    access.revoked = False
    clock.now = NOW + timedelta(seconds=121)
    with pytest.raises(PermissionDenied, match="expired"):
        authorizer.assert_current(authority)


def test_the_signing_key_must_be_long_enough() -> None:
    with pytest.raises(InvalidValue):
        ReplayAuthorizer(
            key=b"short", access=Access(), ledger=InMemoryReplayGrantLedger(), clock=Clock()
        )
    with pytest.raises(InvalidValue):
        sign_grant(b"short", grant())


def test_a_grant_round_trips_through_its_header_form_and_bad_text_is_invalid() -> None:
    original = grant()
    assert decode_grant(encode_grant(original)) == original
    for text in ("", "not-base64!", "e30", encode_grant(original)[:-4]):
        with pytest.raises(InvalidValue):
            decode_grant(text)


def test_naive_times_are_not_accepted() -> None:
    with pytest.raises(InvalidValue):
        grant(issued_at=datetime(2026, 10, 11, 9, 0))


def test_the_replay_source_is_read_from_a_frozen_run_identity() -> None:
    identity = SimpleNamespace(
        run_id=RUN,
        tenant_id=TENANT,
        store_id=STORE,
        authority_context={"acting_for_actor_id": OWNER, "acting_for_role": "owner"},
    )
    assert ReplaySource.from_run_identity(identity) == source()
    with pytest.raises(PermissionDenied):
        ReplaySource.from_run_identity(SimpleNamespace(**{**identity.__dict__, "store_id": None}))
