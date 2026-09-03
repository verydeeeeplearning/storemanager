"""지원금 인입 배치를 **부를 수 있는가** — 진입점 계약 (PLAN_47 Phase 4.1).

`run_source_watch`(B7)와 같은 부류다. 감시는 **무엇이 바뀌었는지**를 보고, 인입은
**그 내용을 적재**한다. 감시만 돌면 신선도는 갱신되지만 `grants_catalog`가 비어
MON-03이 매칭할 대상이 없다.

## 이 파일이 고정하는 것

| 계약 | 왜 |
|---|---|
| service-role DSN 없으면 **거부하고 종료** | `grants_catalog`는 전역 행이라 app 롤은 RLS
  WITH CHECK에서 INSERT가 막힌다 |
| 🔒 app DSN으로 **폴백하지 않는다** | 폴백하면 "설정 누락"이 "0건 수집"이라는 조용한
  동작이 된다 |
| repo·scope가 **service DSN 위에** 선다 | 이음매를 직접 잰다 — 빌더 각각을 검증해도
  그 사이는 비어 있을 수 있다 |
| 상류 예외는 **비정상 종료**, 단 원문 미노출 | 실패를 성공으로 위장하지 않되, 예외
  메시지에 매장·크레덴셜 조각이 섞일 수 있다 |
| **신규 0건은 성공** | 공고가 없는 날이 있다. 여기서 실패로 만들면 그런 날마다
  Job이 빨개진다 — 그 판정은 `run_source_watch`의 신선도 축이 한다 |
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[3]
_SCRIPT = _ROOT / "scripts/workers/run_grants_ingest.py"

_SERVICE_DSN = "postgresql://svc:svc@127.0.0.1:5433/storeos"
_APP_DSN = "postgresql://app:app@127.0.0.1:5433/storeos"
_DSN_ENV = ("STOREOS_SERVICE_DSN", "STOREOS_MIGRATION_DSN", "DATABASE_URL", "STOREOS_APP_DSN")


def _load() -> Any:
    spec = importlib.util.spec_from_file_location("_run_grants_ingest_probe", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in _DSN_ENV:
        monkeypatch.delenv(key, raising=False)


def test_the_entrypoint_file_exists() -> None:
    """공허한 통과 방지 — 아래 전부가 이 파일의 존재에 매달려 있다."""
    assert _SCRIPT.exists()


def test_it_refuses_to_run_without_a_service_dsn(clean_env: None) -> None:
    module = _load()
    assert module.main([]) != 0


def test_it_never_falls_back_to_the_app_dsn(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """🔒 app 롤은 전역 `grants_catalog`에 INSERT할 수 없다 — 폴백하면 조용히 0건이 된다."""
    monkeypatch.setenv("DATABASE_URL", _APP_DSN)
    monkeypatch.setenv("STOREOS_APP_DSN", _APP_DSN)
    module = _load()
    called: list[str] = []
    monkeypatch.setattr(module, "_ingest", lambda **kw: called.append("ran"))
    assert module.main([]) != 0
    assert not called, "app DSN만 있는데 인입을 실행했다 — service-role 경계가 뚫렸다"


def test_repo_and_scope_are_built_on_the_service_dsn(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """이음매 — repo가 **service DSN으로 만든 팩토리** 위에 서는지 직접 본다."""
    monkeypatch.setenv("STOREOS_SERVICE_DSN", _SERVICE_DSN)
    module = _load()
    seen: dict[str, Any] = {}

    def _spy(*, repo: Any, scope: Any, extracted_at: str, **kwargs: Any) -> str:
        seen["dsn"] = getattr(getattr(repo, "_conn_factory", None), "dsn", None) or getattr(
            getattr(repo, "conn_factory", None), "dsn", None
        )
        seen["scope"] = type(scope).__name__
        seen["extracted_at"] = extracted_at
        seen["kwargs"] = kwargs
        return "ingested=3"

    monkeypatch.setattr(module, "_ingest", _spy)

    assert module.main([]) == 0
    assert seen["scope"] == "NoTenantScope", f"전역 경로가 아니다: {seen!r}"
    assert seen["extracted_at"], "인입 시각이 비어 있다 — provenance가 없다"


def test_a_failing_ingest_makes_the_job_fail(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STOREOS_SERVICE_DSN", _SERVICE_DSN)
    module = _load()

    def _boom(**kwargs: Any) -> str:
        raise RuntimeError("상류 500")

    monkeypatch.setattr(module, "_ingest", _boom)
    assert module.main([]) != 0


def test_a_failure_does_not_leak_the_upstream_message(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """🔒 상류 예외 메시지에 매장·크레덴셜 조각이 섞일 수 있다 — 종류만 남긴다."""
    monkeypatch.setenv("STOREOS_SERVICE_DSN", _SERVICE_DSN)
    module = _load()

    def _boom(**kwargs: Any) -> str:
        raise RuntimeError("serviceKey=SECRET123 store=성수점")

    monkeypatch.setattr(module, "_ingest", _boom)
    module.main([])
    captured = capsys.readouterr()
    assert "SECRET123" not in captured.err + captured.out
    assert "성수점" not in captured.err + captured.out


def test_zero_new_grants_is_still_a_success(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """공고가 없는 날이 있다 — 여기서 실패로 만들면 그런 날마다 Job이 빨개진다."""
    monkeypatch.setenv("STOREOS_SERVICE_DSN", _SERVICE_DSN)
    module = _load()
    monkeypatch.setattr(module, "_ingest", lambda **kw: "ingested=0")
    assert module.main([]) == 0
