"""Both exact synthetic lanes keep their own connection target; no broad dev DB admission."""

import pytest
from scripts.e2e import manager_test_profile

APP = "postgresql://app:app@127.0.0.1:55468/storeos_dev_plan70_e2e"


def test_native_profile_pins_the_database_named_in_the_validated_dsn(monkeypatch):
    calls = []
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setattr(
        manager_test_profile.psycopg,
        "connect",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )
    manager_test_profile.connect(APP)
    assert calls[0][1]["dbname"] == "storeos_dev_plan70_e2e"
    assert calls[0][1]["hostaddr"] == "127.0.0.1"
    assert calls[0][1]["options"] == ""


@pytest.mark.parametrize(
    "dsn",
    [
        APP.replace("127.0.0.1", "db.example"),
        APP.replace("plan70_e2e", "live"),
        APP + "?dbname=storeos",
    ],
)
def test_native_profile_rejects_another_target_or_libpq_override(monkeypatch, dsn):
    monkeypatch.setenv("APP_ENV", "dev")
    with pytest.raises(SystemExit):
        manager_test_profile.guard(dsn)
