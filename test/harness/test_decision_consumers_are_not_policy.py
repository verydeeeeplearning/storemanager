"""Decision 모델은 정책 판단을 하지 않는다 - 소비자 목록을 닫아 둔다 (P71-DM2, SPEC §5.1).

## 무엇을 막는가

Decisions API는 분류, 라우팅, 채점에 쓰라고 만든 도구입니다. 사람 승인, 권한, 격리, 위험 등급,
예산 같은 정책 판단까지 모델의 확률로 넘기면 확률이 조금만 달라져도 허용 경계가 움직입니다.
프롬프트 규칙은 이 경계를 지키지 못하므로 코드가 지킵니다.

## 어떻게 막는가

1. `RuntimeDecisionPort`를 import하는 모듈은 이 파일의 목록에 사유와 함께 있어야 합니다.
   새 소비자를 만들면 이 목록을 고치게 되고, 그때 정책 판단인지 먼저 묻게 됩니다.
2. 이름으로 정책 모듈임이 드러나는 파일(권한, 승인, 위험 등급, 예산, 게이트 등)은
   Decision 관련 모듈을 import할 수 없습니다.
3. 소비자 모듈은 임계값 숫자를 직접 비교에 쓰지 못합니다.
   임계값은 `DecisionThresholds` 한 곳에 있습니다.

## 센서 자체의 검증

아래 `_scan_*` 함수가 위반을 실제로 잡는지 합성 소스로 확인합니다.
발화하지 못하는 센서는 센서가 아니기 때문입니다.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
_PORT_MODULE = "src.domain.interfaces.ports.runtime_decision"
_DECISION_MODULE = re.compile(
    r"(^|\.)(runtime_decision|runtime_decision_port|decision_circuit_breaker|"
    r"decision_routing|decision_grounding|decision_classifier)$"
)

#: `RuntimeDecisionPort`(또는 같은 모듈의 값)를 import해도 되는 파일과 그 사유.
_ALLOWED_PORT_IMPORTERS: dict[str, str] = {
    "src/domain/services/decision_routing.py": (
        "응답 해석과 임계값. 행동을 고르지 않고 확률을 구간으로 나눌 뿐이다"
    ),
    "src/infrastructure/agents/external/decision_grounding.py": (
        "근거 대조(평가). 임계값 사이는 기존 review 모델로 위임한다"
    ),
    "src/infrastructure/composition/decision_routing.py": (
        "포트 공급 지점. 키와 모드를 확인하고 dm1 게이트웨이를 지나는 어댑터를 꽂는 단 하나의 자리"
    ),
    "src/infrastructure/model/runtime_decision_port.py": (
        "소비자 포트를 dm1 게이트웨이로 옮기는 어댑터. "
        "정책, privacy, 예산 판정은 게이트웨이가 하고 이 파일은 질문과 답의 모양만 바꾼다"
    ),
    "src/infrastructure/composition/parts.py": "근거 대조 조립",
    "src/domain/entities/manager_decision_request.py": (
        "매니저가 runtime에 구성하는 질문의 모양과, 답을 질문에 대조해 읽는 규칙. 확률에 업무 기준 "
        "임계값을 붙이지 않고 행동도 고르지 않는다. 결과는 참고 자료이다"
    ),
    "src/infrastructure/runtime/store_workflow_engine.py": (
        "업무 흐름 Decision 분기(PLAN_72). 확률은 앱 안의 다음 단계만 고르고, 답을 받지 못하거나 "
        "두 임계값 사이이면 결과를 보류한다. 승인, 권한, 예산, 외부 효과를 정하지 않고 임계값은 "
        "DecisionThresholds를 쓴다"
    ),
    "src/infrastructure/composition/manager_agent.py": (
        "업무 흐름 Decision 분기의 포트 조립(PLAN_72). 분기는 답으로 다음 단계를 고르므로 모드가 "
        "on일 때만 포트를 넘기고, shadow와 off에서는 결과를 보류한다. 임계값과 정책 판단이 없다"
    ),
    "src/application/use_cases/manager_decision_evaluations.py": (
        "동적 질문 호출 흐름. 근거 대조, 기록, 상한, 켜는 방식을 맡고 결과로 승인, 권한, "
        "예산, 완료 판정을 정하지 않는다. 임계값 숫자가 없다"
    ),
}

#: 파일 이름만으로 정책 판단임이 드러나는 모듈. Decision 관련 모듈을 import하면 안 된다.
_POLICY_NAME = re.compile(
    r"(policy|authority|rbac|permission|approval|gate|incident|risk|escalat|triage|"
    r"loop_limits|budget|delegation|governance|isolation|tenant|consent)"
)
#: 위 이름 규칙에 잡히지 않지만 정책 판단을 하는 것이 확인된 파일.
_POLICY_EXTRA = (
    "src/application/use_cases/incidents.py",
    "src/application/use_cases/phase2_foundations.py",
    "src/application/automations/run_rule_policy.py",
    "src/application/rbac.py",
    "src/domain/services/automation.py",
    "src/domain/services/incident_signal.py",
)

_CONSUMERS = (
    "src/infrastructure/agents/external/decision_grounding.py",
    "src/application/use_cases/manager_decision_evaluations.py",
)


def _imports(tree: ast.AST) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            for alias in node.names:
                found.add(f"{node.module}.{alias.name}")
        elif isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
    return found


def _scan_decision_importers(source: str) -> bool:
    """이 소스가 Decision 관련 모듈을 import하는가."""
    return any(_DECISION_MODULE.search(name) for name in _imports(ast.parse(source)))


def _scan_port_importers(source: str) -> bool:
    return any(
        name == _PORT_MODULE or name.startswith(_PORT_MODULE + ".")
        for name in _imports(ast.parse(source))
    )


def _scan_float_comparisons(source: str) -> list[int]:
    """비교식에 직접 쓰인 실수 상수의 줄 번호."""
    lines: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Compare):
            operands = [node.left, *node.comparators]
            if any(isinstance(o, ast.Constant) and isinstance(o.value, float) for o in operands):
                lines.append(node.lineno)
    return lines


def _python_files() -> list[Path]:
    return sorted(p for p in _SRC.rglob("*.py") if "__pycache__" not in p.parts)


def _rel(path: Path) -> str:
    return path.relative_to(_ROOT).as_posix()


# ── 센서 자체가 발화하는가 ────────────────────────────────────────────────────


def test_the_scanners_fire_on_violating_sources() -> None:
    assert _scan_port_importers(f"from {_PORT_MODULE} import RuntimeDecisionPort\n")
    assert _scan_port_importers("from src.domain.interfaces.ports.runtime_decision import X as Y\n")
    assert _scan_decision_importers(
        "from src.domain.services.decision_routing import route_predicate\n"
    )
    assert _scan_decision_importers("import src.infrastructure.assistant.decision_classifier\n")
    assert _scan_decision_importers(
        "from src.infrastructure.model.runtime_decision_port import GatewayRuntimeDecisionPort\n"
    )
    assert _scan_decision_importers(
        "from src.infrastructure.model.decision_circuit_breaker import DecisionCircuitBreaker\n"
    )
    assert _scan_float_comparisons("def f(p):\n    return p >= 0.9\n") == [2]
    assert _scan_float_comparisons("def f(p, t):\n    return p >= t\n") == []
    assert not _scan_port_importers("from src.domain.errors import InvalidValue\n")


# ── 소비자 목록은 닫혀 있다 ────────────────────────────────────────────────────


def test_every_decision_port_importer_is_registered_with_a_reason() -> None:
    importers = {
        _rel(path)
        for path in _python_files()
        if _scan_port_importers(path.read_text(encoding="utf-8"))
    }
    # 포트 모듈 자신은 자기 이름으로 import하지 않으므로 목록에 포함되지 않는다.
    unregistered = importers - set(_ALLOWED_PORT_IMPORTERS)
    assert not unregistered, (
        "RuntimeDecisionPort 를 새로 import한 파일이 있다: "
        f"{sorted(unregistered)}. 이 파일이 정책 판단(승인, 권한, 격리, 위험 등급, 예산)이 "
        "아니라 분류, 라우팅, 채점인지 확인하고 사유와 함께 목록에 등록하라."
    )


def test_the_registry_has_no_stale_entries() -> None:
    missing = [path for path in _ALLOWED_PORT_IMPORTERS if not (_ROOT / path).exists()]
    assert not missing, f"등록된 파일이 없다: {missing}"


# ── 정책 모듈은 Decision에 닿지 않는다 ────────────────────────────────────────


def _policy_files() -> list[Path]:
    named = [p for p in _python_files() if _POLICY_NAME.search(p.stem) and "decision" not in p.stem]
    extra = [_ROOT / rel for rel in _POLICY_EXTRA]
    return sorted({*named, *extra})


def test_policy_modules_exist_so_the_scan_is_not_empty() -> None:
    files = _policy_files()
    assert len(files) >= 20, "정책 모듈 탐색이 비어 간다 - 이름 규칙을 확인하라"
    assert all(path.exists() for path in files)


def test_policy_modules_do_not_import_any_decision_module() -> None:
    offenders = [
        _rel(path)
        for path in _policy_files()
        if _scan_decision_importers(path.read_text(encoding="utf-8"))
    ]
    assert not offenders, (
        f"정책 판단을 하는 모듈이 Decision 모듈을 import한다: {offenders}. "
        "승인, 권한, 격리, 위험 등급, 예산은 코드 규칙으로 남긴다(SPEC §5.1)."
    )


# ── 임계값은 한 곳에만 있다 ─────────────────────────────────────────────────


def test_consumers_hold_no_threshold_literals() -> None:
    for rel in _CONSUMERS:
        source = (_ROOT / rel).read_text(encoding="utf-8")
        assert _scan_float_comparisons(source) == [], (
            f"{rel} 가 임계값 숫자를 비교식에 직접 쓴다. 임계값은 DecisionThresholds 에서 읽는다."
        )


def test_decision_thresholds_have_exactly_one_definition() -> None:
    definitions = [
        _rel(path)
        for path in _python_files()
        if re.search(r"^class DecisionThresholds\b", path.read_text(encoding="utf-8"), re.M)
    ]
    assert definitions == ["src/domain/services/decision_routing.py"]
