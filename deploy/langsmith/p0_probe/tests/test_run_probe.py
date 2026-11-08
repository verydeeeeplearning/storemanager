"""Runner boundaries, independent of paid deployment access."""

import secrets
import sys

import pytest
from run_probe import main, measure, validate_options


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "https://user:pass@example.com",
        "https://example.com?key=value",
        "https://example.com/#token",
        "file:///local",
    ],
)
def test_rejects_unsafe_or_credential_bearing_urls(url):
    with pytest.raises(ValueError):
        validate_options(url=url, runs=20, steps=5, mode="new-thread")


@pytest.mark.parametrize(
    "url", ["http://127.0.0.1:2024", "http://localhost:2024", "https://example.com"]
)
def test_accepts_local_or_https_endpoint(url):
    validate_options(url=url, runs=20, steps=5, mode="same-thread")


@pytest.mark.parametrize(
    "runs,steps,mode",
    [
        (19, 5, "new-thread"),
        (True, 5, "new-thread"),
        (20, 0, "new-thread"),
        (20, 51, "new-thread"),
        (20, True, "new-thread"),
        (20, 5, "invalid"),
    ],
)
def test_invalid_measurement_options_are_rejected(runs, steps, mode):
    with pytest.raises(ValueError):
        validate_options(url="http://127.0.0.1:2024", runs=runs, steps=steps, mode=mode)


async def test_missing_client_token_fails_before_connecting():
    with pytest.raises(ValueError, match="P0_PROBE_CLIENT_TOKEN"):
        await measure(url="http://127.0.0.1:1", runs=20, steps=5, mode="same-thread", token="")


def test_cli_error_does_not_print_credentials(monkeypatch, tmp_path, capsys):
    token = secrets.token_urlsafe(32)
    monkeypatch.setenv("P0_PROBE_CLIENT_TOKEN", token)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_probe.py",
            "--url",
            "https://example.com?secret=" + token,
            "--out",
            str(tmp_path / "result.json"),
        ],
    )
    assert main() == 1
    message = capsys.readouterr().err
    assert "ValueError" in message
    assert token not in message
    assert not (tmp_path / "result.json").exists()


def test_cli_preserves_existing_measurement(monkeypatch, tmp_path, capsys):
    path = tmp_path / "result.json"
    path.write_text("existing evidence", encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_probe.py",
            "--url",
            "http://127.0.0.1:1",
            "--out",
            str(path),
        ],
    )
    assert main() == 1
    assert "FileExistsError" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == "existing evidence"
