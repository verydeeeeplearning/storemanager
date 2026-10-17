"""공고 인입 배치가 개정 쓰기를 service-role 팩토리 위에 연결한다 (P71-F030 후보 2).

`ingest_grants` 는 개정 포트가 없으면 내용이 바뀐 공고를 반영하지 못한다. 배치 진입점이 그 포트를
빠뜨리면 마감일 연장 같은 개정이 다시 조용히 무시되므로, 진입점이 포트를 넘기는지와 그 포트가 인입과
같은 service DSN 위에 서는지를 이음매에서 직접 확인한다.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

_SCRIPT = Path(__file__).resolve().parents[3] / "scripts/workers/run_grants_ingest.py"
_SERVICE_DSN = "postgresql://svc:svc@127.0.0.1:5433/storeos"
_DSN_ENV = ("STOREOS_SERVICE_DSN", "STOREOS_MIGRATION_DSN", "DATABASE_URL", "STOREOS_APP_DSN")


def _load() -> Any:
    spec = importlib.util.spec_from_file_location("_run_grants_ingest_revisions_probe", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_the_entrypoint_hands_the_ingest_a_revision_port_on_the_service_dsn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key in _DSN_ENV:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("STOREOS_SERVICE_DSN", _SERVICE_DSN)
    module = _load()
    seen: dict[str, Any] = {}

    def _spy(**kwargs: Any) -> str:
        seen.update(kwargs)
        return "ingested"

    monkeypatch.setattr(module, "_ingest", _spy)

    assert module.main([]) == 0

    revisions = seen.get("revisions")
    assert revisions is not None, "개정 포트 없이 인입을 실행했다 - 공고 개정이 조용히 무시된다"
    assert type(revisions).__name__ == "PostgresGrantCatalogRevisions"
    repo_factory = seen["repo"]._connect
    assert revisions._connect is repo_factory, "개정 쓰기가 인입과 다른 연결 위에 서 있다"
    assert getattr(repo_factory, "dsn", None) == _SERVICE_DSN
