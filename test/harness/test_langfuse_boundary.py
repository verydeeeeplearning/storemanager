"""Langfuse는 **평가 어댑터**로만 들어온다 — 트레이스 콜백이 아니다 (PLAN_46 Phase 8.2).

## 왜 센서가 필요한가

Langfuse SDK는 LangChain 콜백 핸들러(`CallbackHandler`)를 제공한다. 그것을 도너 그래프에
달면 한 줄로 트레이스가 켜진다 — 그래서 유혹이 크다. 그런데 그 한 줄이 두 가지를 깬다:

1. **redaction 이전 원문이 나간다.** 콜백은 그래프 내부에서 발화하므로
   `ModelGatewayPort`의 privacy 판정(`trace_policy`: `metrics_only`/`redacted_trace`/
   `debug_trace`/`eval_trace`)을 지나지 않는다. 그 계약이 이미 있는데 우회하게 된다.
2. **싱크가 둘이 된다.** 트레이스 정본은 PLAN_29(LangSmith)다. Langfuse가 트레이스도
   내보내면 같은 데이터가 두 곳으로 가고, 국외이전 표면이 두 배가 된다
   (AGENTS.md가 명시적으로 경고한 항목).

그래서 Langfuse는 **평가 경로에서만** 쓴다. 관측은 기존 경계(ModelGateway)가 소유한다.

이 센서는 그 경계를 코드로 고정한다 — 누군가 "트레이스도 켜자"며 콜백을 달면 빨개진다.
정말 켜야 한다면 그때 `trace_policy` 계약을 통과하는 경로를 설계하고 이 센서를 함께 고친다.
"""

from __future__ import annotations

from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]

_FORBIDDEN_IN_AGENT_TREE = (
    "langfuse",
    "CallbackHandler",
)
"""에이전트 트리에 나타나면 안 되는 토큰. 평가 어댑터는 `src/infrastructure/evaluation/`에 산다."""

_AGENT_TREES = (
    "src/domain/agents",
    "src/application/agents",
    "src/infrastructure/agents",
)

_EVAL_HOME = "src/infrastructure/evaluation"
"""Langfuse가 살아도 되는 유일한 곳."""


def _python_files(relative: str) -> list[Path]:
    root = _REPO_ROOT / relative
    return [p for p in root.rglob("*.py") if "__pycache__" not in p.parts]


def test_langfuse_never_appears_in_the_agent_tree() -> None:
    """🔒 도너 그래프 근처에 Langfuse가 없다 — 콜백을 달 자리 자체를 만들지 않는다."""
    offenders: list[str] = []
    for tree in _AGENT_TREES:
        for path in _python_files(tree):
            text = path.read_text(encoding="utf-8")
            for token in _FORBIDDEN_IN_AGENT_TREE:
                if token in text:
                    offenders.append(f"{path.relative_to(_REPO_ROOT).as_posix()} :: {token}")

    assert offenders == [], (
        "에이전트 트리에서 Langfuse 흔적이 발견됐습니다:\n  "
        + "\n  ".join(offenders)
        + "\n\n콜백을 그래프에 달면 redaction 이전 원문이 나가고(ModelGateway의 trace_policy를"
        " 우회), 트레이스 싱크가 둘이 됩니다(국외이전 표면 2배). Langfuse는 평가 경로"
        f"({_EVAL_HOME})에서만 씁니다 — PLAN_46 Phase 8.2."
    )


def test_langfuse_lives_only_under_the_evaluation_package() -> None:
    """🔒 import 표면이 하나다. 여러 곳에서 들여오면 경계가 흐려진다."""
    importers: list[str] = []
    for path in _python_files("src"):
        rel = path.relative_to(_REPO_ROOT).as_posix()
        if rel.startswith(_EVAL_HOME):
            continue
        text = path.read_text(encoding="utf-8")
        if "import langfuse" in text or "from langfuse" in text:
            importers.append(rel)

    assert importers == [], (
        f"`{_EVAL_HOME}` 밖에서 langfuse를 import합니다:\n  "
        + "\n  ".join(importers)
        + "\n평가 어댑터만 이 SDK를 압니다(PLAN_46 Phase 8.1)."
    )


def test_the_evaluation_adapter_does_not_import_the_agent_tree() -> None:
    """🔒 반대 방향도 막는다 — 평가가 도너 그래프를 직접 만지면 경계가 무너진다.

    평가는 `eval_automation` 포트 계약(`EvalBacktestRun`·`JudgeVerdict`)으로만 말한다.
    """
    offenders: list[str] = []
    for path in _python_files(_EVAL_HOME):
        text = path.read_text(encoding="utf-8")
        for tree in _AGENT_TREES:
            module = tree.replace("/", ".")
            if f"from {module}" in text or f"import {module}" in text:
                offenders.append(f"{path.relative_to(_REPO_ROOT).as_posix()} -> {module}")

    assert offenders == [], (
        "평가 어댑터가 에이전트 트리를 직접 import합니다:\n  "
        + "\n  ".join(offenders)
        + "\n평가는 포트 계약으로만 말합니다 — 그래야 승격 게이트 소유자가 PLAN_11 하나로 남습니다."
    )
