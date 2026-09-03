"""PLAN_61 Phase 0.2 (V2) — `RunContext` 에 필드를 더하면 진행 중 run 이 죽는가.

🔴 **깨지면 배포 시점에 진행 중 run 이 전부 죽고, 증상("재개 실패")이 원인(계약 변경)을
닮지 않는다.** 그래서 Phase 4 가 `WorkflowBinding` 을 얹기 **전에** 잰다.

측정 결과(2026-08-31): `RunContext` 는 **어디에도 직렬화되지 않는다.**
`RunContextResolver` 가 `RunStateStore.load()` 의 frozen identity/policy 에서 **매번 다시
세운다**(`src/application/run_context.py:42`). 그래서 필드 추가는 checkpoint 를 깨지 않는다 —
**단 조건이 하나 있다: 새 필드에 기본값이 있어야 한다.** 없으면 기존 생성자 호출이 전부 깨진다.

이 파일은 그 조건을 **센서로 고정**한다. Phase 4 가 필드를 더할 때 이 단언들이 계속 초록이어야
한다 — 특히 `test_optional_fields_keep_their_defaults`.
"""

from __future__ import annotations

import ast
import dataclasses
import uuid
from pathlib import Path
from typing import Any

import pytest
from src.application.run_context import RunContextResolver
from src.domain.interfaces.ports import RunContext
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore

from test.builders import make_identity, make_policy

pytestmark = pytest.mark.integration

_SRC = Path(__file__).resolve().parents[2] / "src"

#: `capability` 까지가 필수, 그 뒤는 전부 선택이어야 한다.
_REQUIRED = ("identity", "policy", "control", "capability")


def test_optional_fields_keep_their_defaults() -> None:
    """🔒 `capability` 뒤 필드는 **전부 기본값을 갖는다**.

    이것이 하위호환의 전부다. Phase 4 가 `workflow` 를 필수로 만들면 이 단언이 빨개지고,
    그때 깨지는 것은 테스트가 아니라 **이미 떠 있는 run 들**이다.
    """
    fields = dataclasses.fields(RunContext)
    names = [f.name for f in fields]
    assert names[: len(_REQUIRED)] == list(_REQUIRED), f"필수 필드 순서가 바뀌었다: {names}"

    optional = fields[len(_REQUIRED) :]
    assert optional, "선택 필드가 하나도 없다 — 이 센서가 무의미해졌다"
    missing = [
        f.name
        for f in optional
        if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING
    ]
    assert not missing, f"기본값 없는 선택 필드: {missing} — 기존 생성자 호출이 전부 깨진다"


def test_run_context_is_never_serialized() -> None:
    """🔒 `RunContext` 를 통째로 직렬화하는 production 코드가 **없다**.

    없어야 필드 추가가 저장된 형태와 무관하다. 누가 `asdict(ctx)` 를 checkpoint 에 넣는 순간
    이 단언이 빨개진다 — 그 시점이 계약이 바뀌는 시점이다.
    """
    offenders: list[str] = []
    for path in _SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", None)
            if name not in {"asdict", "astuple"}:
                continue
            arg = node.args[0]
            target = arg.id if isinstance(arg, ast.Name) else getattr(arg, "attr", "")
            if target in {"ctx", "run", "run_context", "context"}:
                offenders.append(f"{path.relative_to(_SRC.parent)}:{node.lineno} {name}({target})")
    assert not offenders, "RunContext 를 직렬화하는 코드가 생겼다:\n  " + "\n  ".join(offenders)


def test_resolver_rebuilds_context_from_durable_state(
    app_conn_factory: Any, scope_a: Any, seed_tenants: dict[str, str]
) -> None:
    """실 PG 왕복 — `create` 한 run 을 `resolve` 가 다시 세운다.

    🥇 모킹하지 않는다. 이 경로가 실제로 도는 것을 봐야 *"재구성된다"* 는 측정이 성립한다.
    """
    run_id = str(uuid.uuid4())
    identity = make_identity(
        tenant_id=seed_tenants["tenant_a"],
        store_id=seed_tenants["store_a"],
        run_id=run_id,
        actor_id=str(uuid.uuid4()),
        actor_role="tenant",
        auth_type="platform_service_account",
    )
    policy = make_policy(
        tenant_id=seed_tenants["tenant_a"],
        allowed_tools={"noop": "R0"},
        budget_caps={
            "max_turns": 4,
            "step_budget": 8,
            "max_input_tokens": 100,
            "max_output_tokens": 100,
            "max_cost_krw": 100,
            "max_no_progress_turns": 2,
            "max_repeated_tool_calls": 2,
        },
    )
    runs = PostgresRunStateStore(app_conn_factory)
    runs.create(identity, policy, scope_a, RunStatus.RUNNING, capability="exe01")

    ctx = RunContextResolver(run_store=runs).resolve(run_id, scope_a)

    assert ctx.identity.run_id == run_id
    assert ctx.capability == "exe01"
    # 🔒 새 선택 필드가 생기면 여기서 None 으로 나온다 — 그것이 하위호환의 모양이다.
    for field in dataclasses.fields(RunContext)[len(_REQUIRED) :]:
        value = getattr(ctx, field.name)
        assert value is None or value == field.default, (
            f"{field.name} 이 durable state 에 없는데 기본값이 아니다: {value!r}"
        )
