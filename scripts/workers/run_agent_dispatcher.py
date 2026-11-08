"""PLAN_76 P5: 접수·대사·결과 반영 한 차례. 실행을 기다리거나 모델을 재실행하지 않습니다."""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.infrastructure.composition.agent_dispatch import build_agent_dispatch_worker  # noqa: E402

_log = logging.getLogger("storeos.agent.dispatch")


def build_configured_worker() -> Any:
    import os

    from src.infrastructure.api.feature_flags import Plan40FeatureFlags
    from src.infrastructure.composition.remote_execution_runtime import (
        build_remote_execution_runtime,
    )

    flags = Plan40FeatureFlags.from_env(os.environ)
    if not flags.enabled("AGENT_REMOTE_DISPATCH"):
        return None
    runtime = build_remote_execution_runtime(flags=flags, purpose="dispatcher")
    if runtime is None:
        return None
    return build_agent_dispatch_worker(bindings=runtime.dispatch(), flags=flags)


def main(
    argv: Sequence[str] | None = None, *, build: Callable[[], Any] = build_configured_worker
) -> int:
    del argv
    try:
        worker = build()
    except Exception as exc:  # noqa: BLE001 -- do not log credentials from constructor errors
        _log.error("Agent dispatcher 조립 실패 (%s)", type(exc).__name__)
        return 2
    if worker is None:
        _log.error("Agent dispatcher가 꺼져 있거나 canonical 소유자가 연결되지 않았습니다")
        return 2
    try:
        report = worker.run_once()
    except Exception as exc:  # noqa: BLE001 -- partial source outages never look like an empty pass
        _log.error("Agent dispatcher 순회 실패 (%s)", type(exc).__name__)
        return 1
    _log.info("Agent dispatcher %s", json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 1 if report.get("errors") else 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
