"""Job activation and secret-safe configuration guards."""

import pytest
from scripts.workers.run_recurring_billing import main


@pytest.mark.parametrize(
    "env",
    [
        {},
        {
            "STOREOS_SERVICE_DSN": "private-dsn",
            "PAYMENT_GATEWAY_API_KEY": "live_sk_secret",
            "BILLING_PROVIDER_MODE": "test",
        },
        {
            "STOREOS_SERVICE_DSN": "private-dsn",
            "PAYMENT_GATEWAY_API_KEY": "test_sk_secret",
            "BILLING_PROVIDER_MODE": "live",
        },
        {
            "STOREOS_SERVICE_DSN": "private-dsn",
            "PAYMENT_GATEWAY_API_KEY": "test_sk_secret",
            "BILLING_PROVIDER_MODE": "test",
            "BILLING_COLLECTION_ENABLED": "true",
        },
    ],
)
def test_missing_or_mismatched_config_cannot_dispatch(env, capsys):
    assert main(["run-once"], environ=env) == 2
    output = capsys.readouterr().out
    assert "private-dsn" not in output and "sk_secret" not in output


@pytest.mark.parametrize(
    ("mode", "raw", "expected"),
    [
        ("test", "", None),
        ("live", "", None),
        ("test", "http://127.0.0.1:18080", "http://127.0.0.1:18080"),
        ("test", "http://localhost:18080/", "http://localhost:18080"),
        ("test", "http://[::1]:18080", "http://[::1]:18080"),
    ],
)
def test_provider_base_url_override_accepts_only_loopback_in_test_mode(mode, raw, expected):
    from scripts.workers.run_recurring_billing import resolve_provider_base_url

    assert resolve_provider_base_url(mode, raw) == expected


@pytest.mark.parametrize(
    ("mode", "raw"),
    [
        ("live", "http://127.0.0.1:18080"),  # live 키는 로컬 모의 서버로 보내지 않는다.
        ("", "http://127.0.0.1:18080"),
        ("test", "https://api.tosspayments.com"),
        ("test", "http://127.0.0.1.evil.example"),  # 접두사만 같은 외부 호스트
        ("test", "http://evil.example:80"),
        ("test", "http://user:pass@127.0.0.1:18080"),  # 자격 정보가 든 주소
        ("test", "ftp://127.0.0.1:18080"),
        ("test", "http://127.0.0.1:18080/v1?token=1"),  # 경로와 쿼리는 허용하지 않는다.
        ("test", "not a url"),
    ],
)
def test_provider_base_url_override_refuses_anything_else(mode, raw):
    from scripts.workers.run_recurring_billing import resolve_provider_base_url

    with pytest.raises(ValueError, match="provider_base_url_not_allowed"):
        resolve_provider_base_url(mode, raw)


def test_a_refused_base_url_stops_the_job_before_any_provider_call(capsys):
    env = {
        "STOREOS_SERVICE_DSN": "private-dsn",
        "PAYMENT_GATEWAY_API_KEY": "live_sk_secretsecret",
        "BILLING_PROVIDER_MODE": "live",
        "BILLING_PROVIDER_BASE_URL": "http://127.0.0.1:18080",
    }
    assert main(["run-once"], environ=env) == 2
    output = capsys.readouterr().out
    assert '"kind": "ValueError"' in output
    assert "private-dsn" not in output and "sk_secret" not in output
