"""외부 게시 대역 어댑터와 토큰 보관 포트 계약 (P71-F037, F039).

대역은 고정 응답을 돌려준다. 이 시험은 두 가지를 지킨다.
1. 대역이 포트 계약(토큰 값 비노출, 테넌트 분리, 영수증 모양)을 어기지 않는다.
2. 대역이 운영에서 조립되지 않는다. 대역이 운영에서 돌면 게시하지 않은 글을 게시했다고 믿게 된다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.channel_publication import ProviderNotReached
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.channel_publishing import (
    ChannelTokenVaultPort,
    GoogleReviewReplyPort,
    MetaPublishingPort,
    ProviderPublishRequest,
    ProviderWithdrawRequest,
    PublicationLedgerPort,
)
from src.infrastructure.drivers.channel_publishing_stub import (
    InMemoryChannelTokenVault,
    InMemoryPublicationLedger,
    MockPublishingAdapterInProduction,
    StubGoogleReviewReplyAdapter,
    StubMetaPublishingAdapter,
    StubResponse,
)

NOW = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)
PROD = {"APP_ENV": "prod"}
DEV = {"APP_ENV": "dev"}


def _publish_request(channel: str = "google_review_reply") -> ProviderPublishRequest:
    return ProviderPublishRequest(
        channel=channel,  # type: ignore[arg-type]
        connection_id="conn-1",
        credential_ref="cred://t/conn-1",
        target_ref="reviews/r1",
        body="감사합니다.",
        hashtags=(),
        media_refs=(),
        content_hash="a" * 64,
        client_token="pub-1",
        publish_at=None,
        existing_external_ref=None,
    )


def _withdraw_request(channel: str = "google_review_reply") -> ProviderWithdrawRequest:
    return ProviderWithdrawRequest(
        channel=channel,  # type: ignore[arg-type]
        connection_id="conn-1",
        credential_ref="cred://t/conn-1",
        target_ref="reviews/r1",
        external_ref="ext-1",
        client_token="pub-1",
    )


# ── 운영에서는 조립되지 않는다 ───────────────────────────────────────────────


@pytest.mark.parametrize(
    "factory",
    [
        StubGoogleReviewReplyAdapter,
        StubMetaPublishingAdapter,
        InMemoryChannelTokenVault,
        InMemoryPublicationLedger,
    ],
)
def test_the_stubs_refuse_to_be_built_in_production(factory: type) -> None:
    with pytest.raises(MockPublishingAdapterInProduction):
        factory(env=PROD)
    factory(env=DEV)  # 개발 환경에서는 만들어진다


def test_the_stubs_satisfy_the_port_shapes() -> None:
    google, meta = StubGoogleReviewReplyAdapter(env=DEV), StubMetaPublishingAdapter(env=DEV)
    vault, ledger = InMemoryChannelTokenVault(env=DEV), InMemoryPublicationLedger(env=DEV)
    for method in ("publish_reply", "update_reply", "delete_reply"):
        assert callable(getattr(google, method))
    for method in ("publish", "cancel"):
        assert callable(getattr(meta, method))
    ports: tuple[tuple[object, type], ...] = (
        (google, GoogleReviewReplyPort),
        (meta, MetaPublishingPort),
        (vault, ChannelTokenVaultPort),
        (ledger, PublicationLedgerPort),
    )
    for stub, port in ports:
        for name in (n for n in vars(port) if not n.startswith("_")):
            assert callable(getattr(stub, name)), (type(stub).__name__, name)


# ── 고정 응답 ────────────────────────────────────────────────────────────────


def test_the_google_stub_answers_with_a_receipt_that_echoes_the_request() -> None:
    adapter = StubGoogleReviewReplyAdapter(env=DEV)
    receipt = adapter.publish_reply(_publish_request())
    assert receipt.outcome == "published"
    assert receipt.external_ref
    assert receipt.content_hash == "a" * 64
    assert receipt.client_token == "pub-1"
    assert adapter.calls[0][0] == "publish_reply"


def test_the_stub_gives_each_publication_its_own_reference() -> None:
    adapter = StubGoogleReviewReplyAdapter(env=DEV)
    refs = {adapter.publish_reply(_publish_request()).external_ref for _ in range(3)}
    assert len(refs) == 3


def test_a_scheduled_request_gets_a_scheduled_receipt() -> None:
    adapter = StubMetaPublishingAdapter(env=DEV)
    request = _publish_request("facebook_post")
    from dataclasses import replace

    receipt = adapter.publish(replace(request, publish_at=NOW + timedelta(hours=1)))
    assert receipt.outcome == "scheduled"


def test_a_script_is_consumed_in_order_and_then_the_default_returns() -> None:
    adapter = StubGoogleReviewReplyAdapter(
        env=DEV, script=[StubResponse("rejected", reason_code="policy"), StubResponse("unknown")]
    )
    outcomes = [adapter.publish_reply(_publish_request()).outcome for _ in range(3)]
    assert outcomes == ["rejected", "unknown", "published"]


def test_a_scripted_exception_is_raised_from_the_call() -> None:
    adapter = StubGoogleReviewReplyAdapter(env=DEV, script=[ProviderNotReached("no credential")])
    with pytest.raises(ProviderNotReached):
        adapter.publish_reply(_publish_request())
    assert len(adapter.calls) == 1  # 실패한 호출도 호출로 센다


def test_delete_and_cancel_stubs_answer_with_the_matching_outcome() -> None:
    assert (
        StubGoogleReviewReplyAdapter(env=DEV).delete_reply(_withdraw_request()).outcome == "deleted"
    )
    assert StubMetaPublishingAdapter(env=DEV).cancel(_withdraw_request()).outcome == "cancelled"


# ── 토큰 보관 포트 ───────────────────────────────────────────────────────────


def _record(
    vault: InMemoryChannelTokenVault, tenant: str = "t1", ref: str = "cred://t1/c1"
) -> None:
    vault.record_grant(
        tenant,
        connection_id="c1",
        credential_ref=ref,
        scopes=frozenset({"post_publish"}),
        granted_at=NOW,
        expires_at=NOW + timedelta(days=60),
    )


def test_the_vault_keeps_a_reference_and_scopes_never_a_token_value() -> None:
    vault = InMemoryChannelTokenVault(env=DEV)
    _record(vault)
    grant = vault.find("t1", "c1")
    assert grant is not None
    assert grant.credential_ref == "cred://t1/c1"
    assert grant.scopes == frozenset({"post_publish"})
    assert grant.state == "valid"
    assert not any("token" in name and name != "credential_ref" for name in _field_names(grant))


def _field_names(obj: object) -> set[str]:
    return set(getattr(type(obj), "__dataclass_fields__", {}))


@pytest.mark.parametrize("raw", ["ya29.a0AfH6SMBxxxxxxxx", "EAABsbCS1iHgBO", "Bearer abc", "x"])
def test_the_vault_refuses_anything_that_is_not_a_credential_reference(raw: str) -> None:
    vault = InMemoryChannelTokenVault(env=DEV)
    with pytest.raises(InvalidValue):
        _record(vault, ref=raw)
    assert vault.find("t1", "c1") is None


def test_the_vault_does_not_show_a_grant_to_another_tenant() -> None:
    vault = InMemoryChannelTokenVault(env=DEV)
    _record(vault)
    assert vault.find("t2", "c1") is None


def test_revoking_keeps_the_record_and_marks_it_revoked() -> None:
    vault = InMemoryChannelTokenVault(env=DEV)
    _record(vault)
    revoked = vault.revoke("t1", connection_id="c1", reason_code="owner_revoked", at=NOW)
    assert revoked.state == "revoked"
    assert revoked.revoked_at == NOW
    stored = vault.find("t1", "c1")
    assert stored is not None
    assert stored.state == "revoked"
    # 회수한 뒤에도 참조는 남지만, 사용할 수 없는 상태로 읽힌다.
    assert stored.credential_ref == "cred://t1/c1"


def test_revoking_twice_keeps_the_first_revocation_time() -> None:
    vault = InMemoryChannelTokenVault(env=DEV)
    _record(vault)
    vault.revoke("t1", connection_id="c1", reason_code="owner_revoked", at=NOW)
    again = vault.revoke(
        "t1", connection_id="c1", reason_code="owner_revoked", at=NOW + timedelta(hours=1)
    )
    assert again.revoked_at == NOW


def test_revoking_a_missing_grant_is_not_found() -> None:
    from src.domain.entities.channel_publication import TokenGrantNotFound

    with pytest.raises(TokenGrantNotFound):
        InMemoryChannelTokenVault(env=DEV).revoke(
            "t1", connection_id="nope", reason_code="owner_revoked", at=NOW
        )


def test_a_grant_after_a_revocation_replaces_it_with_a_valid_one() -> None:
    vault = InMemoryChannelTokenVault(env=DEV)
    _record(vault)
    vault.revoke("t1", connection_id="c1", reason_code="owner_revoked", at=NOW)
    _record(vault)
    again = vault.find("t1", "c1")
    assert again is not None
    assert again.state == "valid"
    assert again.revoked_at is None
