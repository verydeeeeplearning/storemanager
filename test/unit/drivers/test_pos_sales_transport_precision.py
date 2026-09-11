"""PLAN_66 POS-01: preserve source numeric tokens through the production transport stack."""

from decimal import Decimal

import httpx
import pytest
from src.domain.errors import DriverError
from src.infrastructure.drivers.base import BaseDriver, DriverRequest, HttpxTransport
from src.infrastructure.drivers.credential_transport import CredentialInjectingTransport
from src.infrastructure.drivers.pos_sales import (
    CODEF_HOST,
    TOSSPLACE_HOST,
    CodefCardSalesDriver,
    PosSalesNormalizationError,
    TossPlaceSalesDriver,
)

from test.builders import make_policy


def _fetch(raw: bytes, *, provider: str):
    host = TOSSPLACE_HOST if provider == "tossplace" else CODEF_HOST
    method = "GET" if provider == "tossplace" else "POST"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == host
        assert request.method == method
        assert request.url.params["access_token"] == "local-test-access-token"
        return httpx.Response(200, content=raw, headers={"Content-Type": "application/json"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        transport = CredentialInjectingTransport(
            HttpxTransport(client=client),
            resolver=lambda _: "local-test-access-token",
            arg_key="access_token",
            param_name="access_token",
        )
        base = BaseDriver(transport=transport, sleeper=lambda _: None)
        driver_type = TossPlaceSalesDriver if provider == "tossplace" else CodefCardSalesDriver
        snapshot = driver_type(base).fetch(
            tenant_id="tenant-1",
            period_start="2026-09-09",
            period_end="2026-09-09",
            credential_ref="cred://pos/access-token",
            policy=make_policy(provider_allowlist=(host,)),
        )
        return snapshot, base


def _payload(number: bytes, provider: str) -> bytes:
    if provider == "tossplace":
        return b'{"items":[{"quantity":1,"amount":' + number + b"}]}"
    return b'{"data":{"resTotalAmount":' + number + b"}}"


@pytest.mark.parametrize("provider", ["tossplace", "codef"])
@pytest.mark.parametrize("number", [b"1000000000000000.01", b"1.0000000000000000001", b"1e-1000"])
def test_provider_fractional_token_is_rejected_before_float_rounding(provider, number):
    with pytest.raises(PosSalesNormalizationError, match="fractional"):
        _fetch(_payload(number, provider), provider=provider)


@pytest.mark.parametrize("provider", ["tossplace", "codef"])
@pytest.mark.parametrize(
    "number,expected",
    [
        (b"0", 0),
        (b"0.0", 0),
        (b'"1,500"', 1500),
        (b"9007199254740993", 9007199254740993),
        (b"9007199254740993.0", 9007199254740993),
        (b"123456789012345678901234567890.0", 123456789012345678901234567890),
    ],
)
def test_provider_zero_and_large_integer_tokens_remain_exact(provider, number, expected):
    snapshot, base = _fetch(_payload(number, provider), provider=provider)
    assert snapshot.total_sales_krw == expected
    assert base.observations[-1].status == "ok"


def test_quantity_token_is_not_rounded_into_valid_integer():
    with pytest.raises(PosSalesNormalizationError, match="quantity.*fractional"):
        _fetch(
            b'{"items":[{"quantity":1.0000000000000000001,"amount":0}]}',
            provider="tossplace",
        )


@pytest.mark.parametrize("provider", ["tossplace", "codef"])
@pytest.mark.parametrize(
    "number",
    [
        pytest.param(b"1e5000", id="large-exponent"),
        pytest.param(b"1e999999999999999999999999", id="invalid-exponent"),
        pytest.param(b"9" * 4301, id="oversized-integer"),
    ],
)
def test_provider_numeric_overflow_is_classified_without_raw_value(provider, number):
    with pytest.raises(DriverError) as caught:
        _fetch(_payload(number, provider), provider=provider)
    assert number.decode() not in str(caught.value)
    assert "local-test-access-token" not in str(caught.value)


@pytest.mark.parametrize("provider", ["tossplace", "codef"])
def test_provider_invalid_json_remains_a_classified_driver_error(provider):
    with pytest.raises(DriverError) as caught:
        _fetch(b'{"items":private-invalid-json}', provider=provider)
    assert "private-invalid-json" not in str(caught.value)


@pytest.mark.parametrize("raw", [b'"items"', b"null", b"false", b"123"])
@pytest.mark.parametrize("provider", ["tossplace", "codef"])
def test_provider_json_root_must_be_an_object(provider, raw):
    with pytest.raises(DriverError):
        _fetch(raw, provider=provider)


def test_non_pos_transport_keeps_ordinary_json_float_types_and_text_fallback():
    bodies = iter([b'{"value":1.25}', b"<html>response</html>"])
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, content=next(bodies)))
    ) as client:
        transport = HttpxTransport(client=client)
        request = DriverRequest(target_host="api.odcloud.kr")
        decoded = transport(request).body
        assert isinstance(decoded["value"], float)
        assert not isinstance(decoded["value"], Decimal)
        assert transport(request).body == "<html>response</html>"
