"""PLAN_70 Phase 3 D-44: 운영자 긴급 정지 도구의 입력 검증과 병합 규칙 (DB 없음).

실제 표에 쓰고 발송이 막히는지는 `test/security/test_emergency_stop_pg.py` 가 확인한다.
여기서는 DB 에 닿기 전에 걸러야 하는 입력, 금지 목록 병합, 파일 진입점만 본다.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from scripts.ops import emergency_stop

_TENANT = "11111111-1111-1111-1111-111111111111"
_BASE = [
    "--tenant-id",
    _TENANT,
    "--reason-ref",
    "incident:2026-10-08-001",
    "--created-by",
    "ops:alice",
]


def test_forbidden_actions_accumulate_across_stops() -> None:
    """읽는 쪽은 가장 최근 행 하나만 본다. 새 행이 앞선 금지를 지우면 정지가 조용히 약해진다."""
    first = emergency_stop.merge_forbidden((), add=("reviewed_notify",), release=False)
    second = emergency_stop.merge_forbidden(first, add=("mgr01",), release=False)

    assert first == ("reviewed_notify",)
    assert second == ("mgr01", "reviewed_notify")


def test_merging_the_same_action_again_changes_nothing() -> None:
    current = ("mgr01", "reviewed_notify")
    assert emergency_stop.merge_forbidden(current, add=("mgr01",), release=False) == current


def test_stopping_everything_adds_the_wildcard_and_keeps_the_rest() -> None:
    merged = emergency_stop.merge_forbidden(("mgr01",), add=("*",), release=False)
    assert merged == ("*", "mgr01")


def test_release_clears_the_forbidden_list() -> None:
    assert emergency_stop.merge_forbidden(("*", "mgr01"), add=(), release=True) == ()


def test_a_missing_service_dsn_is_refused_before_any_connection(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = emergency_stop.main([*_BASE, "--all"], environ={})

    assert code == 2
    assert json.loads(capsys.readouterr().out) == {"error": "dsn_required"}


def test_the_migration_dsn_is_the_documented_fallback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[str] = []

    def fake_connect(dsn: str, **_kwargs: object) -> object:
        seen.append(dsn)
        raise OSError("no database in this test")

    monkeypatch.setattr(emergency_stop.psycopg, "connect", fake_connect)

    code = emergency_stop.main([*_BASE, "--all"], environ={"STOREOS_MIGRATION_DSN": "dsn://m"})

    assert code == 2
    assert seen == ["dsn://m"]
    capsys.readouterr()


def test_a_connection_failure_never_prints_the_dsn(capsys: pytest.CaptureFixture[str]) -> None:
    secret = "postgresql://operator:very-secret-pw@127.0.0.1:1/none"

    code = emergency_stop.main([*_BASE, "--all"], environ={"STOREOS_SERVICE_DSN": secret})

    out = capsys.readouterr().out
    assert code == 2
    assert json.loads(out)["error"] == "connection_failed"
    assert "very-secret-pw" not in out and "127.0.0.1" not in out


@pytest.mark.parametrize(
    "argv",
    [
        # 정지 방식을 하나도 안 골랐다.
        _BASE,
        # 정지 방식을 둘 골랐다.
        [*_BASE, "--all", "--release"],
        [*_BASE, "--forbid", "mgr01", "--all"],
        # 와일드카드는 --all 로만 쓴다.
        [*_BASE, "--forbid", "*"],
        # 형식이 틀린 입력.
        ["--tenant-id", "not-a-uuid", "--reason-ref", "incident:1", "--created-by", "ops", "--all"],
        ["--tenant-id", _TENANT, "--reason-ref", "  ", "--created-by", "ops", "--all"],
        ["--tenant-id", _TENANT, "--reason-ref", "incident 1", "--created-by", "ops", "--all"],
        ["--tenant-id", _TENANT, "--reason-ref", "incident:1", "--created-by", "", "--all"],
        [*_BASE, "--forbid", "bad action"],
    ],
)
def test_malformed_requests_are_refused_by_the_parser(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        emergency_stop.main(argv, environ={"STOREOS_SERVICE_DSN": "dsn://unused"})

    assert raised.value.code == 2


def test_the_documented_file_entrypoint_works_outside_the_repository(tmp_path: Path) -> None:
    entry = Path("scripts/ops/emergency_stop.py").resolve()

    result = subprocess.run(
        [sys.executable, str(entry), "--help"],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": ""},
        capture_output=True,
        text=True,
        timeout=20,
        encoding="utf-8",
    )

    assert result.returncode == 0, result.stderr
    for token in ("--apply", "--reason-ref", "--forbid", "--all", "--release"):
        assert token in result.stdout
