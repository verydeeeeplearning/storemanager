"""LangSmith 라이브 확인 스크립트 (PLAN_71 P71-C08). 합성 자료만 쓰고 격리 project 하나에만 보낸다.

## 무엇을 확인하는가

운영과 같은 sink(`build_langsmith_span_sink`: 투영, 전선 방어, 단일 목적지)로 합성 run 을 보내고,
LangSmith 가 실제로 받았는지를 읽어 확인한다.

- run 수와 trace 수
- 계층: root 하나, 나머지의 `parent_run_id` 가 root
- 사용량: `model.turn` 의 `usage_metadata` 토큰 수
- `actor_id`(합성 canary 값)가 어느 run 에도 0건

## 실행

```
uv run --frozen --no-sync python -m scripts.dev.langsmith_live_check \\
    --project storeos-live-check-<이름> [--runs 2] [--dry-run] [--delete-project]
```

- `.env`(또는 환경)에 `LANGSMITH_API_KEY`, `LANGSMITH_ENDPOINT` 가 있어야 한다.
  project 는 `.env` 값이 아니라 `--project` 로만 정한다(운영 project 에 합성 자료가 섞이지 않게).
- `--project` 는 `storeos-live-check-` 로 시작해야 한다.
- `--dry-run` 은 네트워크 없이 합성 전송 대역으로 같은 검사를 한다.
  키 없이 스크립트 자체를 점검한다.
- `--delete-project` 는 확인이 끝난 뒤 이 격리 project 를 지운다(개별 삭제 확인용).
- 운영(`APP_ENV=prod`)에서는 실행하지 않는다.

종료 코드 0 은 기대한 run 수가 전부 전송됐고(라이브면 읽기로 확인됐고) 계층, 사용량, actor_id 0 이
맞았다는 뜻이다. 출력에는 키와 URL 값을 싣지 않는다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.domain.interfaces.ports import ObservabilityEnvelope  # noqa: E402
from src.infrastructure.app_env import is_prod  # noqa: E402
from src.infrastructure.composition.config import load_local_env  # noqa: E402
from src.infrastructure.observability.langsmith_sink import (  # noqa: E402
    build_langsmith_span_sink,
)
from src.infrastructure.observability.trace_sink_selection import (  # noqa: E402
    LangSmithSettings,
    langsmith_settings_from_env,
)

PROJECT_PREFIX = "storeos-live-check-"
ACTOR_CANARY = "actor-synthetic-canary-0001"
_USAGE = {
    "input_tokens": 120,
    "output_tokens": 30,
    "model_name": "synthetic-model",
    "latency_ms": 5,
    "estimated_cost_krw": 77,
    "usage_provenance": "measured",
    "usage_estimator_version": "synthetic-v1",
}
_EVENTS = ("agent.run", "privacy.policy_decision", "model.turn", "trace.persist")


def _envelope(run: int, seq: int, name: str, base: datetime) -> ObservabilityEnvelope:
    run_id = f"live-check-run-{run}"
    root_span = f"live-check-span-{run}-0"
    span = root_span if seq == 0 else f"live-check-span-{run}-{seq}"
    moment = (base + timedelta(milliseconds=10 * seq)).isoformat()
    return ObservabilityEnvelope(
        trace_id=f"trace:{run_id}",
        span_id=span,
        parent_span_id=None if seq == 0 else root_span,
        traceparent=None,
        run_id=run_id,
        session_id=f"live-check-session-{run}",
        tenant_id="live-check-tenant",
        store_id=None,
        actor_id=ACTOR_CANARY,
        actor_role="owner",
        capability="live_check",
        event_seq=seq + 1,
        event_name=name,
        span_kind=name,
        started_at=moment,
        ended_at=moment,
        service_name="store-os",
        service_version="live-check",
        deployment_env="dev",
        graph_version="g-1",
        prompt_version="p-1",
        agent_version="a-1",
        model_name="synthetic-model" if name == "model.turn" else None,
        tool_registry_version="t-1",
        model_policy_version="m-1",
        policy_snapshot_hash="synthetic-policy-hash",
        data_class="internal",
        redaction_profile="default",
        redaction_policy_ref="redact-contact-v1",
        trace_policy_ref="trace-redacted-v1",
        retention_class="trace_standard",
        payload_ref=None,
        payload_ref_acl=None,
        cost_ref=f"model-budget:live-check-{run}" if name == "model.turn" else None,
        eval_ref=None,
    )


def _send(settings: LangSmithSettings, runs: int, transport: Any | None) -> tuple[Any, int]:
    sink = build_langsmith_span_sink(settings, worker=False, transport=transport)
    base = datetime.now(UTC)
    sent = 0
    for run in range(runs):
        for seq, name in enumerate(_EVENTS):
            envelope = _envelope(run, seq, name, base)
            usage = _USAGE if name == "model.turn" else None
            if sink.export(envelope, None, usage=usage):
                sent += 1
    sink.force_flush(10_000)
    return sink, sent


def _check_bodies(bodies: list[dict[str, Any]], runs: int) -> list[str]:
    """보낸 본문(dry-run) 또는 읽어 온 run(라이브)이 같은 모양인지 본다. 실패 사유를 돌려준다."""
    problems: list[str] = []
    roots = [b for b in bodies if not b.get("parent_run_id")]
    if len(bodies) != runs * len(_EVENTS):
        problems.append(f"run_count_{len(bodies)}_expected_{runs * len(_EVENTS)}")
    if len(roots) != runs:
        problems.append(f"root_count_{len(roots)}_expected_{runs}")
    root_ids = {str(b["id"]) for b in roots}
    for body in bodies:
        if body.get("parent_run_id") and str(body["parent_run_id"]) not in root_ids:
            problems.append("parent_is_not_a_root")
            break
    turns = [b for b in bodies if b.get("name") == "model.turn"]
    for turn in turns:
        usage = ((turn.get("extra") or {}).get("metadata") or {}).get("usage_metadata") or {}
        if usage.get("total_tokens") != 150:
            problems.append("usage_total_tokens_mismatch")
            break
    if not turns:
        problems.append("no_model_turn")
    if ACTOR_CANARY in json.dumps(bodies, default=str):
        problems.append("actor_id_present")
    return problems


def _read_back(settings: LangSmithSettings, runs: int) -> tuple[list[dict[str, Any]], str | None]:
    """LangSmith 에서 격리 project 의 run 을 읽는다. 수신은 비동기라서 잠시 기다린다."""
    from langsmith import Client  # 스크립트 전용 읽기 Client. 운영 경로(src)와 무관하다.

    client = Client(api_url=settings.api_url, api_key=settings.api_key)
    wanted = runs * len(_EVENTS)
    found: list[dict[str, Any]] = []
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        found = [
            {
                "id": r.id,
                "name": r.name,
                "parent_run_id": r.parent_run_id,
                "extra": r.extra,
                "trace_id": r.trace_id,
            }
            for r in client.list_runs(project_name=settings.project)
        ]
        if len(found) >= wanted:
            break
        time.sleep(3)
    return found, None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--project", required=True)
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--delete-project", action="store_true")
    args = parser.parse_args(argv)

    if is_prod(os.environ):
        print("refused: APP_ENV=prod")
        return 2
    if not args.project.startswith(PROJECT_PREFIX):
        print(f"refused: --project must start with {PROJECT_PREFIX}")
        return 2
    if not 1 <= args.runs <= 20:
        print("refused: --runs must be 1..20")
        return 2

    load_local_env()
    env = dict(os.environ)
    env["LANGSMITH_PROJECT"] = args.project
    if args.dry_run:
        env.setdefault("LANGSMITH_API_KEY", "dry-run-key")
        env.setdefault("LANGSMITH_ENDPOINT", "https://langsmith.dry-run.example.com")
    settings, diagnostics = langsmith_settings_from_env(env)
    if settings is None:
        print("closed: " + ",".join(diagnostics))
        return 2

    transport = None
    captured: list[dict[str, Any]] = []
    if args.dry_run:
        transport = _DryRunTransport(captured)
    sink, sent = _send(settings, args.runs, transport)
    stats = sink.stats()
    print(f"sent={sent} succeeded={stats.succeeded} blocked={stats.blocked} failed={stats.failed}")
    print(f"flat={stats.flat} dropped={stats.dropped} reasons={dict(stats.reasons)}")

    if args.dry_run:
        bodies = captured
        mode = "dry-run (no network)"
    else:
        bodies, _ = _read_back(settings, args.runs)
        mode = "live read-back"
    problems = _check_bodies(bodies, args.runs)
    traces = len({str(b.get("trace_id")) for b in bodies})
    print(f"mode={mode} runs={len(bodies)} traces={traces}")
    print(f"actor_id_occurrences={json.dumps(bodies, default=str).count(ACTOR_CANARY)}")
    print("problems=" + (",".join(problems) if problems else "none"))

    if args.delete_project and not args.dry_run:
        from langsmith import Client

        Client(api_url=settings.api_url, api_key=settings.api_key).delete_project(
            project_name=settings.project
        )
        print("project_deleted=true")
    ok = not problems and stats.succeeded == sent == args.runs * len(_EVENTS)
    print("RESULT=" + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


class _DryRunTransport:
    """네트워크 없이 요청 본문만 기록하는 합성 전송 대역."""

    def __init__(self, captured: list[dict[str, Any]]) -> None:
        self._captured = captured

    def __call__(self, method: str, url: str, **kwargs: Any) -> Any:
        import requests

        data = kwargs.get("data")
        text = data.decode("utf-8") if isinstance(data, bytes) else (data or "")
        self._captured.append(json.loads(text))
        response = requests.Response()
        response.status_code = 200
        response._content = b"{}"
        response.url = url
        return response


if __name__ == "__main__":
    raise SystemExit(main())
