"""Official bytes are captured without sending a tenant principal or following redirects."""

from datetime import UTC, datetime
from hashlib import sha256

import httpx
import pytest
from src.domain.errors import DriverError, PermissionDenied
from src.domain.interfaces.ports import ApplicationSourceRequest
from src.infrastructure.drivers.grant_application_source import OfficialGrantApplicationSource

from test.builders import make_policy
from test.fakes import FakeTenantScope

TENANT = "11111111-1111-1111-1111-111111111111"
NOW = datetime(2026, 10, 14, tzinfo=UTC)
NOTICE = "PBLN_000000000117819"
URL = f"https://www.bizinfo.go.kr/sii/siia/selectSIIA200Detail.do?pblancId={NOTICE}"


def request(url=URL):
    return ApplicationSourceRequest(
        tenant_id=TENANT,
        store_id="22222222-2222-4222-8222-222222222222",
        case_id="33333333-3333-4333-8333-333333333333",
        opportunity_id="44444444-4444-4444-8444-444444444444",
        source_version="a" * 64,
        external_id=NOTICE,
        source_url=url,
    )


def reader(handler, *, hosts=("www.bizinfo.go.kr",)):
    return OfficialGrantApplicationSource(
        policy=make_policy(provider_allowlist=hosts),
        client=httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True),
        clock=lambda: NOW,
    )


def test_exact_original_bytes_and_server_observation_are_preserved():
    body = "<html>지원사업 신청서 안내</html>".encode()
    sent = []

    def respond(req):
        sent.append(req)
        return httpx.Response(
            200, headers={"content-type": "text/html; charset=utf-8"}, content=body
        )

    result = reader(respond).fetch(request(), FakeTenantScope(TENANT))
    assert result.body == body and result.content_sha256 == sha256(body).hexdigest()
    assert result.source_url == URL and result.observed_at == NOW
    assert result.content_type == "text/html"
    assert str(sent[0].url) == URL
    assert not sent[0].headers.get("authorization") and not sent[0].headers.get("cookie")
    assert TENANT not in str(sent[0])


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/notice",
        "https://www.bizinfo.go.kr/sii/siia/selectSIIA200Detail.do?pblancId=another",
        f"https://www.bizinfo.go.kr/sii/siia/selectSIIA200Detail.do?pblancId={NOTICE}&token=private",
        f"https://www.bizinfo.go.kr/other.do?pblancId={NOTICE}",
    ],
)
def test_unapproved_origin_or_notice_binding_is_rejected_before_network(url):
    sent = []
    with pytest.raises(PermissionDenied):
        reader(lambda req: sent.append(req)).fetch(request(url), FakeTenantScope(TENANT))
    assert sent == []


def test_current_policy_and_tenant_scope_are_required_before_network():
    sent = []
    source = reader(lambda req: sent.append(req), hosts=())
    with pytest.raises(DriverError):
        source.fetch(request(), FakeTenantScope(TENANT))
    with pytest.raises(PermissionDenied):
        reader(lambda req: sent.append(req)).fetch(request(), FakeTenantScope("other-tenant"))
    assert sent == []


def test_slow_progress_does_not_hold_the_case_transaction_indefinitely(monkeypatch):
    from src.infrastructure.drivers import grant_application_source as module

    elapsed = iter((0.0, 6.0))
    monkeypatch.setattr(module, "monotonic", lambda: next(elapsed))
    source = reader(
        lambda req: httpx.Response(
            200, headers={"content-type": "text/html"}, content=b"<html>slow response</html>"
        )
    )
    with pytest.raises(DriverError, match="time limit"):
        source.fetch(request(), FakeTenantScope(TENANT))


def test_redirect_is_never_followed_even_when_injected_client_normally_follows():
    sent = []

    def respond(req):
        sent.append(req)
        return httpx.Response(302, headers={"location": "https://evil.example/steal"})

    with pytest.raises(DriverError):
        reader(respond).fetch(request(), FakeTenantScope(TENANT))
    assert len(sent) == 1 and sent[0].url.host == "www.bizinfo.go.kr"


@pytest.mark.parametrize("kind", ["oversized", "empty", "unsupported", "json", "plain"])
def test_unusable_source_bytes_do_not_become_a_capture(kind):
    body = (
        b"x" * (2 * 1024 * 1024 + 1) if kind == "oversized" else (b"" if kind == "empty" else b"x")
    )
    mime = {"unsupported": "image/png", "json": "application/json", "plain": "text/plain"}.get(
        kind, "text/html"
    )
    with pytest.raises(DriverError):
        reader(lambda _: httpx.Response(200, headers={"content-type": mime}, content=body)).fetch(
            request(), FakeTenantScope(TENANT)
        )


def test_transient_error_retries_without_using_a_stale_memory_result():
    calls = []

    def respond(req):
        calls.append(req)
        if len(calls) == 1:
            return httpx.Response(503)
        return httpx.Response(
            200, headers={"content-type": "text/html"}, content=b"<html>source</html>"
        )

    source = reader(respond)
    assert source.fetch(request(), FakeTenantScope(TENANT)).body == b"<html>source</html>"
    assert len(calls) == 2
