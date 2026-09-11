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
