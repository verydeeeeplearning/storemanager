"""공고 인입 배치가 K-Startup 을 두 번째 원천으로 돌린다 (연동 백로그 L6 / F030).

기업마당 인입은 그대로 먼저 돈다. K-Startup 은 `DATA_GO_KR_API_KEY` 가 있을 때만 돌고, 없으면
건너뛴 사실을 출력한다. 실패는 일시 장애와 영구 차단을 출력에서 구분하고 Job 을 실패로 끝낸다.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest
from src.domain.errors.open_data import OpenDataBlockedError, OpenDataTransientError

_SCRIPT = Path(__file__).resolve().parents[3] / "scripts/workers/run_grants_ingest.py"
_SERVICE_DSN = "postgresql://svc:svc@127.0.0.1:5433/storeos"
_DSN_ENV = ("STOREOS_SERVICE_DSN", "STOREOS_MIGRATION_DSN", "DATABASE_URL", "STOREOS_APP_DSN")


def _load() -> Any:
    spec = importlib.util.spec_from_file_location("_run_grants_ingest_kstartup_probe", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch) -> Any:
    for key in _DSN_ENV:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
    monkeypatch.setenv("STOREOS_SERVICE_DSN", _SERVICE_DSN)
    loaded = _load()
    monkeypatch.setattr(loaded, "_ingest", lambda **kw: "bizinfo-ok")
    return loaded


def test_without_a_key_kstartup_is_skipped_visibly(
    module: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    called: list[str] = []
    monkeypatch.setattr(module, "_ingest_kstartup", lambda **kw: called.append("ran"))
    assert module.main([]) == 0
    assert not called
    assert "kstartup 건너뜀" in capsys.readouterr().out  # 조용히 빠지지 않는다


def test_with_a_key_kstartup_runs_on_the_same_service_role_objects(
    module: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATA_GO_KR_API_KEY", "dummy")
    first: dict[str, Any] = {}
    second: dict[str, Any] = {}
    monkeypatch.setattr(module, "_ingest", lambda **kw: first.update(kw) or "bizinfo-ok")
    monkeypatch.setattr(module, "_ingest_kstartup", lambda **kw: second.update(kw) or "ks-ok")
    assert module.main([]) == 0
    assert second["repo"] is first["repo"]
    assert second["revisions"] is first["revisions"]
    assert type(second["scope"]).__name__ == "NoTenantScope"
    assert second["extracted_at"] == first["extracted_at"]


def test_a_blocked_kstartup_fails_the_job_and_says_permanent(
    module: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATA_GO_KR_API_KEY", "dummy")

    def blocked(**kw: Any) -> None:
        raise OpenDataBlockedError(
            "serviceKey=SECRET123 거부", code="30", reason="key_not_registered"
        )

    monkeypatch.setattr(module, "_ingest_kstartup", blocked)
    assert module.main([]) == 1
    err = capsys.readouterr().err
    assert "영구 차단" in err
    assert "key_not_registered" in err
    assert "SECRET123" not in err  # 상류 메시지 원문을 싣지 않는다


def test_a_transient_kstartup_fails_the_job_and_says_transient(
    module: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATA_GO_KR_API_KEY", "dummy")

    def transient(**kw: Any) -> None:
        raise OpenDataTransientError(
            "한도", code="22", reason="daily_quota_exceeded", retry_scope="next_day"
        )

    monkeypatch.setattr(module, "_ingest_kstartup", transient)
    assert module.main([]) == 1
    err = capsys.readouterr().err
    assert "일시 장애" in err
    assert "next_day" in err
    assert "영구 차단" not in err


def test_an_unexpected_kstartup_error_prints_only_the_type(
    module: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATA_GO_KR_API_KEY", "dummy")

    def boom(**kw: Any) -> None:
        raise RuntimeError("serviceKey=SECRET123 store=성수점")

    monkeypatch.setattr(module, "_ingest_kstartup", boom)
    assert module.main([]) == 1
    captured = capsys.readouterr()
    assert "RuntimeError" in captured.err
    assert "SECRET123" not in captured.err + captured.out
    assert "성수점" not in captured.err + captured.out


def test_a_bizinfo_failure_stops_before_kstartup(
    module: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATA_GO_KR_API_KEY", "dummy")
    called: list[str] = []

    def boom(**kw: Any) -> None:
        raise RuntimeError("상류 500")

    monkeypatch.setattr(module, "_ingest", boom)
    monkeypatch.setattr(module, "_ingest_kstartup", lambda **kw: called.append("ran"))
    assert module.main([]) == 1
    assert not called
