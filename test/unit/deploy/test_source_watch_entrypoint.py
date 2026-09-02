"""소스 감시 배치를 **부를 수 있는가** — 진입점 계약 (PLAN_47 B7).

## 왜 이 테스트가 생겼나 (실측 2026-08-16)

`composition.run_source_watch`(쓰는 축)와 `run_source_health_check`(읽는 축)는 둘 다
구현·테스트가 완비돼 있었다. 그런데 **읽는 축만 배선돼 있었다**:

    composition.py:2311   stale_sources_for=lambda: run_source_health_check(...)   ← 배선됨
    composition.py:846    run_source_watch(...)                                    ← 호출자 0건

판정만 돌고 갱신이 안 도니 모든 소스가 `_SOURCE_STALE_AFTER=48h`를 넘겨 **영구 stale**이
된다. "수집이 멈췄다"는 경보가 상시 참이 되고, 상시 참인 경보는 곧 무시된다.

`test_source_watch_assembly.py`가 **함수는** 검증한다. 이 파일이 검증하는 것은 그 위 —
**Cloud Run Job이 실제로 칠 수 있는 명령이 존재하는가**다. 문서는 "PLAN_34가 주기 호출을
소유한다"고 적었지만, 칠 명령이 없으면 스케줄러를 만들어도 부를 대상이 없다
(`[[red-gate-hides-defects]]`: 문서에 적은 실행 명령은 한 번은 그대로 쳐본다).

## 이 파일이 고정하는 것

| 계약 | 왜 |
|---|---|
| service-role DSN이 없으면 **거부하고 종료** | app role은 `watch_*`에 SELECT만 있다(0073 GRANT).
  폴백하면 조용히 아무것도 안 쓰거나 거절된다 |
| 🔒 app DSN으로 **폴백하지 않는다** | 폴백이 있으면 "설정 누락"이 "동작"이 된다
  (`[[hard-fail-default-needs-a-supplier]]`) |
| 소스가 하나라도 실패하면 **비정상 종료** | 초록으로 끝나면 Job은 성공인데 stale은 계속된다 —
  지금 상태와 똑같아진다 |
| 전부 성공하면 정상 종료 | — |

**이음매를 직접 잰다** — 스크립트가 `run_source_watch`를 *실제로* 부르는지, 그리고
넘기는 팩토리가 **service DSN**으로 만들어졌는지 확인한다. 빌더와 호출자를 각각 검증하는
것으로는 그 사이가 비는 것을 못 본다(`[[seam-verification-both-sides]]`).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[3]
_SCRIPT = _ROOT / "scripts/workers/run_source_watch.py"

_SERVICE_DSN = "postgresql://svc:svc@127.0.0.1:5433/storeos"
_APP_DSN = "postgresql://app:app@127.0.0.1:5433/storeos"

_DSN_ENV = (
    "STOREOS_SERVICE_DSN",
    "STOREOS_MIGRATION_DSN",
    "DATABASE_URL",
    "STOREOS_APP_DSN",
)


def _load() -> Any:
    """`python scripts/workers/run_source_watch.py` 와 같은 조건으로 모듈을 얻는다."""
    spec = importlib.util.spec_from_file_location("_run_source_watch_probe", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class _Outcome:
    def __init__(self, source_id: str, error: str | None) -> None:
        self.source_id = source_id
        self.error = error
        self.detected = 0


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in _DSN_ENV:
        monkeypatch.delenv(key, raising=False)


def test_the_entrypoint_file_exists() -> None:
    """공허한 통과 방지 — 아래 테스트 전부가 이 파일의 존재에 매달려 있다."""
    assert _SCRIPT.exists(), (
        f"{_SCRIPT} 가 없다. Cloud Run Job이 칠 명령이 없으면 스케줄러를 만들어도 부를 대상이 없다."
    )


def test_it_refuses_to_run_without_a_service_dsn(clean_env: None) -> None:
    """설정 누락은 **거부**여야 한다 — 조용한 무동작이 아니라."""
    module = _load()
    code = module.main([])
    assert code != 0, "service DSN 없이도 0을 반환했다 — 무설정이 성공으로 보인다"


def test_it_never_falls_back_to_the_app_dsn(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """🔒 app role은 `watch_*`에 SELECT만 있다(0073). 폴백하면 조용히 실패한다."""
    monkeypatch.setenv("DATABASE_URL", _APP_DSN)
    monkeypatch.setenv("STOREOS_APP_DSN", _APP_DSN)
    module = _load()

    called: list[str] = []
    monkeypatch.setattr(module, "_run_watch", lambda **kw: called.append("ran") or ())

    code = module.main([])

    assert not called, "app DSN만 있는데 배치를 실행했다 — service-role 경계가 뚫렸다"
    assert code != 0


def test_it_passes_a_factory_built_from_the_service_dsn(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """이음매 — 스크립트가 배치를 실제로 부르고, **service DSN**으로 만든 팩토리를 넘긴다."""
    monkeypatch.setenv("STOREOS_SERVICE_DSN", _SERVICE_DSN)
    module = _load()

    seen: dict[str, Any] = {}

    def _spy(*, service_conn_factory: Any, **kwargs: Any) -> tuple[Any, ...]:
        seen["dsn"] = getattr(service_conn_factory, "dsn", None)
        seen["kwargs"] = kwargs
        return (_Outcome("bizinfo", None),)

    monkeypatch.setattr(module, "_run_watch", _spy)

    code = module.main([])

    assert seen.get("dsn") == _SERVICE_DSN, (
        f"배치에 넘긴 팩토리가 service DSN으로 만들어지지 않았다: {seen!r}"
    )
    assert code == 0


def test_migration_dsn_is_accepted_as_the_service_path(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """실제로 배포된 소유자 롤 시크릿은 `STOREOS_MIGRATION_DSN`이다(backend-deploy.yml)."""
    monkeypatch.setenv("STOREOS_MIGRATION_DSN", _SERVICE_DSN)
    module = _load()
    seen: dict[str, Any] = {}
    monkeypatch.setattr(
        module,
        "_run_watch",
        lambda *, service_conn_factory, **kw: (
            seen.update(dsn=getattr(service_conn_factory, "dsn", None)),
            (_Outcome("bizinfo", None),),
        )[1],
    )

    assert module.main([]) == 0
    assert seen["dsn"] == _SERVICE_DSN


def test_a_failing_source_makes_the_job_fail(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """🔒 초록으로 끝나면 Job은 성공인데 stale은 계속된다 — 지금 상태와 똑같아진다."""
    monkeypatch.setenv("STOREOS_SERVICE_DSN", _SERVICE_DSN)
    module = _load()
    monkeypatch.setattr(
        module,
        "_run_watch",
        lambda **kw: (_Outcome("bizinfo", "HTTP 503"),),
    )

    assert module.main([]) != 0


def test_an_empty_result_makes_the_job_fail(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """소스를 하나도 돌리지 못한 것은 성공이 아니다 — 빈 목록이 초록으로 읽히면 안 된다."""
    monkeypatch.setenv("STOREOS_SERVICE_DSN", _SERVICE_DSN)
    module = _load()
    monkeypatch.setattr(module, "_run_watch", lambda **kw: ())

    assert module.main([]) != 0
