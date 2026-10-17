"""Langfuse는 **평가 어댑터**로만 들어온다 — 트레이스 콜백이 아니다 (PLAN_46 Phase 8.2).

## 왜 센서가 필요한가

Langfuse SDK는 LangChain 콜백 핸들러(`CallbackHandler`)를 제공한다. 그것을 도너 그래프에
달면 한 줄로 트레이스가 켜진다 — 그래서 유혹이 크다. 그런데 그 한 줄이 두 가지를 깬다:

1. **redaction 이전 원문이 나간다.** 콜백은 그래프 내부에서 발화하므로
   `ModelGatewayPort`의 privacy 판정(`trace_policy`: `metrics_only`/`redacted_trace`/
   `debug_trace`/`eval_trace`)을 지나지 않는다. 그 계약이 이미 있는데 우회하게 된다.
2. **경계가 둘이 된다.** 트레이스는 `ModelGateway` 경계가 소유하고 OTLP로 나간다.
   콜백을 그래프에 달면 같은 데이터가 **두 경로**로 나가고, 한쪽만 redaction을 지난다.

⚠️ **개정(2026-08-15)**: 이 파일의 2번은 원래 "트레이스 정본은 PLAN_29(LangSmith)이므로
Langfuse가 트레이스를 내보내면 싱크가 둘이 된다"였다. 그 뒤 **LangSmith를 제거하고
트레이스 싱크도 self-host Langfuse로 단일화**했다(AGENTS.md §5). 그래도 이 센서는
그대로 유효하다 — 금지 대상은 *목적지*가 아니라 **redaction을 우회하는 경로**다.
같은 Langfuse로 가더라도 콜백 경로는 `trace_policy`를 지나지 않는다.

그래서 Langfuse로 나가는 트레이스는 **`ModelGateway` 경계의 OTLP 경로 하나**여야 한다.

⚠️ **개정(2026-10-10, PLAN_71 C08)**: 운영 sink 를 LangSmith 로 고를 수 있게 됐다(결정 D2-1).
이 센서의 금지 대상(redaction 을 우회하는 콜백 경로)은 그대로 유효하다. LangSmith 쪽의 같은
금지는 `test_langsmith_boundary.py` 가 고정한다.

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


def test_every_scanned_tree_actually_has_files() -> None:
    """🔒 양성 대조 — 이 파일의 단언 **넷 전부**가 `_python_files` 의 결과에 얹혀 있다.

    트리 이름이 바뀌거나 패키지가 옮겨 가면 `rglob` 이 빈 목록을 주고, 그 순간 아래
    `offenders == []` · `importers == []` · `sites == []` 는 **아무것도 검사하지 않으면서**
    전부 통과한다. 위반이 없는 것과 검사를 못 한 것이 같은 초록으로 보인다
    ([[register-gaps-as-sensors]]).
    """
    for tree in (*_AGENT_TREES, _EVAL_HOME, "src"):
        assert _python_files(tree), (
            f"`{tree}` 에서 파이썬 파일을 하나도 못 찾았다 — 경로가 바뀌었을 것이다. "
            "이 상태에서 아래 경계 검사의 초록은 무의미하다"
        )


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


# ---------------------------------------------------------------------------
# 도달성 — 착지 ≠ 활성화 (PLAN_46이 스스로에게 적용하는 규칙)
# ---------------------------------------------------------------------------

_LANGFUSE_ADAPTERS = ("LangfuseEvalRunner", "LangfuseExperimentClient")

_NO_PRODUCTION_CONSUMER_YET = """\
2026-08-15 실측: 두 어댑터 모두 `src/` 생성 지점이 **0건**이다(테스트만 만든다).

이것은 결함이 아니라 **등재된 공백**이다. 이유:

- 승격 경로는 `PostgresGoldenEvalRunner`(서버 궤적 러너)를 쓴다. Phase 8.4가 승격 판정의
  **단일 소유자를 PLAN_11로 고정**했으므로, Langfuse를 그 경로에 꽂으면 게이트가 두 벌이 된다.
- Langfuse 어댑터가 담당하는 것은 **실험/백테스트** 실행인데, 그것을 **주기적으로 돌리는
  소비자가 아직 없다**(스케줄러 배선은 PLAN_34 rollout 소유).

그래서 지금 composition에 조립하면 호출자 없는 조립이 되어 공허함이 한 층 내려갈 뿐이다.

소유: PLAN_46 Phase 8 잔여 → 실험 스케줄러가 생길 때 배선한다.
"""


def test_the_langfuse_adapters_have_no_production_construction_site_yet() -> None:
    """🔒 공백을 **등재된 상태**로 유지한다 — 배선되면 이 센서가 빨개진다.

    PLAN_46의 주제가 "착지 ≠ 활성화"인데, Phase 8이 만든 것도 같은 상태다.
    그 사실을 문서가 아니라 **코드로** 붙잡아 둔다. 누군가 배선하면 여기가 실패하고,
    그때 이 항목을 내리면서 플랜의 잔여도 함께 닫히도록 강제한다
    (`INTENDED_UNREACHABLE`이 도너 트리에 대해 하는 일과 같은 규칙).
    """
    sites: list[str] = []
    for path in _python_files("src"):
        text = path.read_text(encoding="utf-8")
        for adapter in _LANGFUSE_ADAPTERS:
            # 정의(`class X`)가 아니라 **생성**(`X(`)만 센다.
            if f"{adapter}(" in text and f"class {adapter}" not in text:
                sites.append(f"{path.relative_to(_REPO_ROOT).as_posix()} :: {adapter}")

    assert sites == [], (
        "Langfuse 어댑터가 production에서 조립되기 시작했습니다:\n  "
        + "\n  ".join(sites)
        + "\n\n좋은 소식입니다 — 다만 함께 해야 할 일이 있습니다:\n"
        "  1. 이 센서(등재된 공백)를 내리세요\n"
        "  2. PLAN_46 Phase 8 잔여를 닫으세요\n"
        "  3. 🔒 승격 경로에 꽂은 것이 아닌지 확인하세요 — 승격 판정의 단일 소유자는\n"
        "     PLAN_11입니다(`test/security/test_promotion_gate_single_owner.py`)\n\n"
        f"등재 사유:\n{_NO_PRODUCTION_CONSUMER_YET}"
    )
