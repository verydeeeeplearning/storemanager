"""`PolicyProviderPort` 는 운영 시그니처를 가진다 (PLAN_70 Phase 4.14, 제품 SPEC 의 MUST).

종전 포트는 `snapshot_for(identity)` 였고 운영 구현 `PostgresPolicyProvider.snapshot_for(identity,
*, capability)` 는 필수 키워드 `capability` 를 받아 포트를 만족하지 않았다. 소비자
(`kernel/capability_sensors.py`)는 `Any` 로 받은 provider 에
`snapshot_for(identity, capability=...)` 를 불렀으므로, 둘의 어긋남을 mypy 도 런타임도 잡지
못했다.

mypy 는 운영 구현 옆의 `TYPE_CHECKING` 적합 확인 함수가 증명한다. 이 파일은 그 증명이 서 있는
시그니처 자체를 런타임에서 한 번 더 고정한다.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

from src.domain.interfaces.ports import PolicyProviderPort
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from test.builders import make_identity
from test.support.static_policy_provider import StaticPolicyProvider

_ROOT = Path(__file__).resolve().parents[3]


def _call_shape(function: object) -> list[tuple[str, inspect._ParameterKind, bool]]:
    parameters = list(inspect.signature(function).parameters.values())  # type: ignore[arg-type]
    return [
        (p.name, p.kind, p.default is inspect.Parameter.empty)
        for p in parameters
        if p.name != "self"
    ]


def test_the_port_declares_the_signature_the_production_provider_has() -> None:
    port = _call_shape(PolicyProviderPort.snapshot_for)
    production = _call_shape(PostgresPolicyProvider.snapshot_for)

    assert production == [
        ("identity", inspect.Parameter.POSITIONAL_OR_KEYWORD, True),
        ("capability", inspect.Parameter.KEYWORD_ONLY, True),
    ], "운영 시그니처가 바뀌었다. 포트와 이 기대값을 함께 고쳐라"
    assert port == production


def test_the_static_test_double_accepts_the_port_call_shape() -> None:
    identity = make_identity()
    provider = StaticPolicyProvider()

    with_capability = provider.snapshot_for(identity, capability="mon03")
    without_capability = provider.snapshot_for(identity)

    assert with_capability.tenant_id == identity.tenant_id
    assert without_capability.tenant_id == identity.tenant_id


def test_the_policy_bound_sensor_types_its_provider_by_the_port() -> None:
    """소비자가 `Any` 로 받으면 포트가 어긋나도 아무도 모른다. 포트 타입으로 받는다."""
    path = _ROOT / "src" / "infrastructure" / "kernel" / "capability_sensors.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    annotations = [
        ast.unparse(arg.annotation)
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "_RepositorySensor"
        for fn in node.body
        if isinstance(fn, ast.FunctionDef) and fn.name == "__init__"
        for arg in fn.args.kwonlyargs
        if arg.arg == "policy_provider" and arg.annotation is not None
    ]
    assert annotations, "`_RepositorySensor.__init__` 의 policy_provider 인자를 못 찾았다"
    assert all("PolicyProviderPort" in annotation for annotation in annotations), annotations
