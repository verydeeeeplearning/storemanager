"""도너 트리 도달성 센서 — 착지한 것이 실제로 배선됐는가 (PLAN_46 Phase 1).

**왜 필요한가.** PLAN_45가 도너 94파일을 착지시키고 614 tests를 GREEN으로 만들었다.
그런데 2026-08-15 전수 조사에서 **107개 중 53개가 production에서 도달 불가**였고,
그중 둘은 안전 속성이 꺼진 채로 도달 가능했다(`AlwaysGrounded`·`ConsoleNotifier`).
테스트 GREEN은 배선을 증명하지 않는다.

**무엇을 강제하는가.** composition root(`src/infrastructure/composition/`)가 도너 트리로
들어가는 **유일한 문**이다.
그 문에서 AST 전이 폐포를 계산해 미도달 집합을 구하고, **의도된 목록과 정확히 같은지**
본다. 두 방향 모두 실패시킨다:

- 목록에 없는 새 미도달 → 우발적 dead code. 배선을 잊었거나 필요 없는 것을 들여왔다.
- 목록에 있는데 도달 가능 → 배선이 끝났다. 목록에서 내려야 한다(그 자체가 진척의 기록).

**이 목록이 곧 처분 대장이다.** 각 항목에 소유 PLAN을 적는다 — "왜 안 쓰이는가"에
답이 없는 항목이 남아 있으면 그것이 다음 결정거리다.

실행: pytest test/harness/test_donor_reachability.py
"""

from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_COMPOSITION_PACKAGE = "src/infrastructure/composition/"
"""🔴 **문은 파일 하나가 아니라 패키지다** (2026-09-05, ARCH-5).

`composition.py` 는 6,148줄이라 호출 계층을 따라 `config`·`parts`·`runtime` 셋으로 갈렸다.
셋 다 조립을 하므로 셋 다 도너 트리로 들어가는 정당한 문이다. 여기를 파일 하나로 두면
나머지 둘이 *"새로 생긴 문"* 으로 잡혀 이 센서가 **설계상** 빨개진다.
"""
_DONOR_TREES = (
    "src/domain/agents",
    "src/application/agents",
    "src/infrastructure/agents",
)
# 🔴 **여기에 `use_cases` 나 `ports` 를 더하지 않는다** (2026-09-04 실측).
#    두 가지가 막는다. 첫째, 아래 `_donor_imports` 가 `".agents" in node.module` 로
#    하드코딩돼 있어서 다른 트리를 더하면 그 트리의 모듈이 전부 **거짓 미도달**로 잡힌다
#    (use case 를 더하면 미도달이 29 → 75 로 뛴다). 둘째, 이 파일의 규칙은
#    *"도너 트리로 들어가는 문은 composition 하나"* 인데, 같은 규칙을 use case 에 적용하면
#    라우터가 use case 를 부르는 것 자체가 위반이 된다 - 그것은 Clean Architecture 가
#    요구하는 정상 경로다.
#    도달성 질문은 `test/harness/test_declared_surface_has_a_runtime_path.py` 가 따로 본다.

# ---------------------------------------------------------------------------
# 의도된 미도달 — 각 항목은 **왜 안 쓰이는지**와 **누가 소유하는지**를 갖는다.
# 답이 없는 항목을 여기 넣지 않는다. 넣는 순간 그 항목은 검토를 벗어난다.
#
# 분류는 PLAN_46 조사(2026-08-15)의 (a)/(b)/(c)와 **1:1로 대응한다** — 플랜 본문의
# 판정이 어느 코드 묶음을 가리키는지 이름으로 찾을 수 있게 한다:
#
#   (a) 컷오버 대기  → `_AWAITING_CUTOVER`     — 배선 시점이 정해진 것. 소유 PLAN이 연다
#   (b) 검색축       → `_SEARCH_AXIS`          — 인가 판정 종속. PLAN_46 Phase 6.1
#   (c) 소스헬스축   → `_SOURCE_HEALTH_AXIS`   — ✅ 살리기로 판정. PLAN_46 Phase 6.2
#
# 나머지 셋은 분류가 아니라 성격이다: `_PACKAGE_MARKERS`(문법적 미도달)·
# `_PENDING_P0`(결함, 재분류 금지)·`_DELIBERATELY_UNUSED`(도달하면 그 자체가 사고).
# ---------------------------------------------------------------------------

_AWAITING_CUTOVER = {  # (a) 컷오버 대기
    # ✅ `executor_seam`은 PLAN_54 C3 Phase 3·4에서 도달했다 — `build_run_executor`가
    #    `ApprovalBoundExecutor`를 승인 stager·상태·outbox 참조와 묶어 tick driver에
    #    주입한다. 도너 인터럽트는 Store OS에서 정지가 아니라 **승인 대기**다(검토함이
    #    비동기로 사람을 데려온다). ⚠️ 조립은 도달했지만 **집행하는 capability는 아직
    #    없다** — `instructions.EXECUTING_CAPABILITIES`가 비어 있고, 그 공백은
    #    `test_approval_queue_producer.py`가 따로 등재한다. 도달성과 가동은 다른 질문이다.
    # ✅ `subagent_authority`는 Phase 6.1에서 도달했다 — analyst/searcher를 만들 때
    #    `seal_subagent`가 위임 권한 상한(R1)을 봉인한다. 컷오버를 기다릴 일이 아니었다.
    # MCP는 PLAN_45 Phase 5 소유. 5.3 인가 모델 판정 대기.
    "src.infrastructure.agents.mcp_seam": "PLAN_45 Phase 5 (5.3 인가 판정 대기)",
    "src.infrastructure.agents.mcp_client": "PLAN_45 Phase 5",
    "src.infrastructure.agents.mcp.__init__": "PLAN_45 Phase 5",
    "src.infrastructure.agents.mcp.server": "PLAN_45 Phase 5",
    "src.infrastructure.agents.mcp.handlers": "PLAN_45 Phase 5",
    # ✅ `deep_agent_jobs`·`dossier_producer`는 Phase 5.2에서 도달했다 — tick이 선택자와
    #    생산자를 부른다(`build_dossier_research`). 이 센서가 그 순간 빨개져 삭제를
    #    강제했다: 목록에서 내려가는 것이 곧 진척의 기록이다.
    #
    # ✅ `dossier_runner`·`dossier_draft_seam`도 **2026-08-29에 도달했다**(PLAN_60 P1.3).
    #    러너는 tick 밖에서 돌지만 진입점이 생겼다 — `scripts/workers/run_dossier_worker.py` →
    #    `composition.build_dossier_worker` → `DossierJobRunner`. 이 센서가 그 순간
    #    빨개져 삭제를 강제했고, 그것이 **A2 가 실제로 배선됐다는 가장 좋은 증거**다
    #    (모듈이 production 코드에서 도달 가능해졌다).
    # ✅ **관측 투영도 2026-08-29에 도달했다**(PLAN_60 P2.6 · 진단 A7). 위 러너와 같은
    #    모양이다 — `scripts/workers/refresh_agent_observations.py` →
    #    `composition.build_observation_projection_worker` → `ObservationWorker` →
    #    `observation_refresh` → 투영기·읽기.
    #
    #    🔒 **이 자리에 적혀 있던 판단이 설계를 되돌렸다.** 처음엔 투영을 `/tick` 안에
    #    넣었는데, 여기 적힌 *"run 하나가 자기 사실을 만들어 자기가 읽으면 관측이 아니라
    #    자기충족"* 이 그것을 막았다. 실제로 tick 안에서 하면 `StoreObservations` 의
    #    `freshness_hours` 창과 `stale_sources`(*"수집이 3주 멈췄다"*)가 통째로 죽는다 —
    #    읽기 직전에 매번 새로 쓰면 관측은 결코 낡지 않기 때문이다.
    #    ⚠️ 산문 주석이 코드 결정을 되돌린 드문 사례다. 지우지 말고 남겨 둔다.
}

_SEARCH_AXIS = {  # (b) 검색축 — 툴·미들웨어·경계는 배선 완료, subagent 결선만 남음
    # ✅ 2026-08-15 **Phase 6.1 절반 배선**. `search_seam`·`tools.search`·미들웨어 3종과
    # 그것이 끌어오는 도메인 값객체(`search`·`search_budget`·`search_result`·`source_tier`)가
    # 도달 가능해져 이 목록에서 내려갔다(`composition.build_search_axis`).
    # 외부 검색은 이제 `PolicyBoundExecutor` 단일 sync 경계를 지난다 — frozen 인자로
    # 실행되고 결과가 감사에 1건 남는다.
    #
    # 🔵 남은 것은 **subagent 결선**이다. `build_search_axis`가 (툴, 미들웨어)를 만들지만
    # `_default_agent_graph`가 아직 `subagents=`를 넘기지 않는다 — analyst/searcher가
    # patrol에 붙는 순간 아래 넷이 함께 내려간다.
    "src.infrastructure.agents.external.search_cache": "PLAN_46 Phase 6.1 (5.3 종속)",
}

_SOURCE_HEALTH_AXIS = {  # (c) 소스헬스축 — 감시 절반은 배선 완료, 학습 절반은 Phase 8
    # ✅ 2026-08-15 **Phase 6.2a·6.2b 배선 완료**. `detect_changes`·`check_source_health`·
    # `watcher`·`detection`·`source_health`는 도달 가능해져 이 목록에서 내려갔다
    # (`composition.run_source_watch`·`run_source_health_check`). MON-03 지시문의
    # "결과가 비어도 '없다'고 단정하지 마십시오"가 이제 프롬프트가 아니라 코드에 있다.
    #
    # 🔵 남은 넷은 **학습/복기 절반**이다(6.2d 처분). 이것은 dead code가 아니라
    # **Store OS가 이미 다른 곳에 배정한 개념의 두 번째 구현**이다:
    #   - `review_metrics` = 처분 분포·오적격률·사후 후회 → 평가 지표
    #   - `refresh_criteria` = 기각/강등 패턴 → 기준 갱신 제안 → 승격 후보
    # AGENTS.md는 "평가 = Langfuse, 단 `eval_automation` 포트 **뒤의 어댑터**로 들어간다 —
    # 평가·승격 개념을 복제하지 않는다(승격 게이트 소유자는 PLAN_11)"고 못박는다.
    # 그래서 지금 배선하면 평가 경로가 둘이 된다. Phase 8이 Langfuse를 그 포트 뒤에
    # 넣을 때, 이 넷이 그 어댑터에 흡수되는지 남는지가 함께 결정된다.
    "src.application.agents.use_cases.refresh_criteria": "PLAN_46 Phase 8 (eval 포트 통합 판정)",
    "src.application.agents.use_cases.review_metrics": "PLAN_46 Phase 8 (eval 포트 통합 판정)",
    "src.domain.agents.interfaces.criteria": "PLAN_46 Phase 8 (eval 포트 통합 판정)",
    "src.domain.agents.interfaces.audit": "PLAN_46 Phase 8 (eval 포트 통합 판정)",
    "src.domain.agents.value_objects.criteria_feedback": "PLAN_46 Phase 8 (eval 포트 통합 판정)",
    "src.domain.agents.value_objects.metrics": "PLAN_46 Phase 8 (eval 포트 통합 판정)",
    "src.infrastructure.agents.persistence.audit_repo": "PLAN_46 Phase 8 (eval 포트 통합 판정)",
}

_PACKAGE_MARKERS = {
    # 재수출 없는 빈 `__init__.py`. import 대상이 아니라 패키지 표식이다.
    # `batch.__init__`는 Phase 6.2 전까지 "러너 미작성"의 표시였다. 러너가 생긴 지금은
    # 성격이 바뀌었다 — 빈 표식일 뿐이다(러너는 형제 모듈로 도달한다).
    "src.infrastructure.agents.batch.__init__": "패키지 표식",
    # Phase 6.1 전까지 "검색축 미배선"의 표시였다. 이제 형제 모듈이 도달하므로 빈 표식일 뿐이다.
    "src.infrastructure.agents.tools.__init__": "패키지 표식",
    "src.infrastructure.agents.subagents.__init__": "패키지 표식",
    "src.domain.agents.__init__": "패키지 표식",
    "src.domain.agents.entities.__init__": "패키지 표식",
    "src.domain.agents.interfaces.__init__": "패키지 표식",
    "src.domain.agents.value_objects.__init__": "패키지 표식",
    "src.application.agents.__init__": "패키지 표식",
    "src.application.agents.dtos.__init__": "패키지 표식",
    "src.application.agents.services.__init__": "패키지 표식",
    "src.application.agents.use_cases.__init__": "패키지 표식",
    "src.infrastructure.agents.__init__": "패키지 표식",
    "src.infrastructure.agents.config.__init__": "패키지 표식",
    "src.infrastructure.agents.external.__init__": "패키지 표식",
    "src.infrastructure.agents.middleware.__init__": "패키지 표식",
}

_PENDING_P0: dict[str, str] = {
    # 🔴 "의도된 미도달"이 아니라 **결함**인 항목이 여기 온다. 배선하면 도달 가능해지고,
    # 그때 여기서 삭제한다. **현재 비어 있다** — P0 두 건 모두 닫혔다(2026-08-15).
    #
    # ✅ `notifier_seam` — Phase 2에서 배선. `build_agent_notifier`가 인앱·outbox로 가른다.
    # ✅ F-1(근거 대조) — Phase 3에서 배선. 다만 도너 `external/models`를 쓰지 **않았다**
    #    (아래 `_DELIBERATELY_UNUSED` 참조) — 그 빌더가 게이트웨이를 우회하기 때문이다.
}

_DELIBERATELY_UNUSED = {
    # 🔒 **의도적으로 쓰지 않는다.** 도너 `build_model_grounding`/`resolve_chat_model`은
    # `init_chat_model`을 직접 호출한다 — privacy 판정도, 예산도, 감사도 없는 경로다.
    # Phase 3은 같은 `ModelGrounding`을 쓰되 모델만 `GatewayBoundModelFactory`로 꽂았다.
    # 이 모듈이 다시 도달 가능해지면 그것은 **게이트웨이 우회가 생겼다는 신호**다.
    "src.infrastructure.agents.external.models": (
        "🔒 PLAN_46 Phase 3 — ModelGateway 우회 경로라 의도적 미사용. 도달하면 우회 발생 신호"
    ),
}

_AWAITING_ENGINE_CUTOVER: dict[str, str] = {
    # ✅ **비었다 — 2026-09-01, PLAN_61 Phase 9.6.** 두 모듈이 제품 경로에서 도달 가능해졌다:
    #
    #    work_engine         `build_work_engine_supplier` → `build_product_work_engine`
    #    work_engine_judges  `standard_check_judge` 가 Phase 5 판정을 엔진에 꽂는다
    #
    # 🔒 **이 dict 를 지우지 않고 비워 둔다.** 다음 사람이 같은 자리(엔진을 세우고 아무도
    #    안 부르는 상태)에 다시 서면 여기가 그 자리다 — 이름이 있는 빈 목록이 산문보다
    #    오래 산다([[readers-without-a-writer]]).
}

_MISC: dict[str, str] = {
    # ✅ `schemas`는 Phase 6.1에서 도달했다 — MCP가 아니라 subagent의 `response_format`
    #    (`JUDGMENT_SCHEMA`·`SEARCH_RESULT_SCHEMA`)이 먼저 끌어왔다. "MCP 종속"이라는
    #    당초 분류가 틀렸던 것이다.
}

INTENDED_UNREACHABLE: dict[str, str] = {
    **_AWAITING_CUTOVER,
    **_SEARCH_AXIS,
    **_SOURCE_HEALTH_AXIS,
    **_PACKAGE_MARKERS,
    **_PENDING_P0,
    **_DELIBERATELY_UNUSED,
    **_AWAITING_ENGINE_CUTOVER,
    **_MISC,
}


# ---------------------------------------------------------------------------
# 도달성 계산
# ---------------------------------------------------------------------------


def _module_name(path: Path) -> str:
    return ".".join(path.relative_to(_REPO_ROOT).with_suffix("").parts)


def _donor_modules() -> dict[str, Path]:
    out: dict[str, Path] = {}
    for tree in _DONOR_TREES:
        for path in sorted((_REPO_ROOT / tree).rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            out[_module_name(path)] = path
    return out


def _donor_imports(path: Path, known: set[str]) -> set[str]:
    """파일이 import하는 **도너 내부** 모듈들. 함수 내부 import도 잡는다.

    `from pkg import name`은 `pkg.name`이 모듈일 수도, 패키지 안의 심볼일 수도 있다.
    둘 다 후보로 넣고 실재하는 것만 남긴다.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and ".agents" in node.module:
            for candidate in (node.module, f"{node.module}.__init__"):
                if candidate in known:
                    found.add(candidate)
            for alias in node.names:
                candidate = f"{node.module}.{alias.name}"
                if candidate in known:
                    found.add(candidate)
        elif isinstance(node, ast.Import):
            found.update(a.name for a in node.names if a.name in known)
    return found


def _composition_files() -> list[Path]:
    """composition root 를 이루는 파일들. 판정을 함수로 뽑아 둔다."""
    package = _REPO_ROOT / _COMPOSITION_PACKAGE
    return sorted(p for p in package.rglob("*.py") if "__pycache__" not in p.parts)


def _entry_points(known: set[str]) -> set[str]:
    """composition root 가 도너 트리로 들어가는 문. **여기가 유일한 진입점이다.**

    하드코딩하지 않는다 — 새 문이 생기면 자동으로 진입점에 포함돼야 한다.
    """
    found: set[str] = set()
    for path in _composition_files():
        found |= _donor_imports(path, known)
    return found


def _reachable(known: dict[str, Path]) -> set[str]:
    edges: dict[str, set[str]] = defaultdict(set)
    for module, path in known.items():
        edges[module] = _donor_imports(path, set(known))

    seen: set[str] = set()
    stack = list(_entry_points(set(known)))
    while stack:
        module = stack.pop()
        if module in seen:
            continue
        seen.add(module)
        stack.extend(edges[module] - seen)
    return seen


# ---------------------------------------------------------------------------
# 센서
# ---------------------------------------------------------------------------


def test_composition_is_the_only_door_into_the_donor_tree() -> None:
    """🔒 도너 트리로 들어가는 문은 composition root 하나다.

    문이 늘면 도달성 계산의 진입점이 늘고, 이 센서가 보는 그림이 실제와 어긋난다.
    도너를 다른 곳에서 직접 import하기 시작했다면 그 자체가 검토 대상이다 —
    조립은 composition root의 몫이다(Clean Architecture).
    """
    known = set(_donor_modules())
    doors: list[str] = []
    for path in sorted((_REPO_ROOT / "src").rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(_REPO_ROOT).as_posix()
        if any(rel.startswith(tree) for tree in _DONOR_TREES):
            continue  # 도너 내부끼리는 자유
        if not rel.startswith(_COMPOSITION_PACKAGE) and _donor_imports(path, known):
            doors.append(rel)

    assert doors == [], (
        "도너 트리로 들어가는 문이 composition root 외에 생겼습니다: "
        f"{doors}. 조립은 composition root에서만 합니다."
    )


def test_unreachable_donor_modules_match_the_intended_list() -> None:
    """🔒 미도달 집합 == 의도된 목록. 양방향으로 실패시킨다.

    - 목록에 없는 새 미도달 → 우발적 dead code
    - 목록에 있는데 도달 가능 → 배선 완료. 목록에서 내려야 한다
    """
    known = _donor_modules()
    unreachable = set(known) - _reachable(known)
    intended = set(INTENDED_UNREACHABLE)

    unexpected = sorted(unreachable - intended)
    now_reachable = sorted(intended - unreachable)

    assert not unexpected, (
        "의도 목록에 없는 미도달 모듈이 있습니다(우발적 dead code):\n  "
        + "\n  ".join(unexpected)
        + "\n배선하거나, 사유·소유 PLAN과 함께 INTENDED_UNREACHABLE에 등록하십시오."
    )
    assert not now_reachable, (
        "의도 목록에 있으나 이제 도달 가능합니다(배선이 끝났습니다):\n  "
        + "\n  ".join(now_reachable)
        + "\nINTENDED_UNREACHABLE에서 삭제하십시오 — 그것이 진척의 기록입니다."
    )


def test_no_donor_module_is_unreachable_without_a_recorded_owner() -> None:
    """🔒 "왜 안 쓰이는가"에 답이 없는 항목을 목록에 넣지 않는다.

    사유가 빈 문자열이면 그것은 등록이 아니라 은폐다.
    """
    ownerless = sorted(name for name, why in INTENDED_UNREACHABLE.items() if not why.strip())
    assert ownerless == [], f"사유·소유 PLAN이 비어 있는 항목: {ownerless}"


def test_every_unreachable_module_names_the_plan_that_will_decide_it() -> None:
    """🔒 사유는 **소유 PLAN을 지목**해야 한다 (PLAN_46 Phase 4.2).

    "나중에 봅니다"류의 사유는 항목을 목록에서 영원히 살게 한다. 소유 PLAN이 적혀 있으면
    그 PLAN이 닫힐 때 이 항목도 함께 판정된다 — 목록이 **처분 대장**으로 기능하는 조건이다.

    유일한 예외는 `_PACKAGE_MARKERS`다. 빈 `__init__.py`는 판정할 결정이 없는
    **문법적** 미도달이라 소유자가 없다.
    """
    undecided = sorted(
        name
        for name, why in INTENDED_UNREACHABLE.items()
        if name not in _PACKAGE_MARKERS and "PLAN_" not in why
    )
    assert undecided == [], (
        "소유 PLAN이 적히지 않은 미도달 항목입니다:\n  "
        + "\n  ".join(undecided)
        + "\n어느 PLAN이 이 항목을 판정하는지 사유에 적으십시오 — "
        "소유자가 없으면 목록에서 영원히 살게 됩니다."
    )


def test_open_p0_defects_stay_marked_as_defects() -> None:
    """🚨 미해결 P0는 "의도된 미도달"로 재분류될 수 없다.

    배선이 답이지 재분류가 답이 아니다. 누군가 사유에서 🔴를 지우고 조용히 "의도됨"으로
    바꾸는 것을 막는다. (2026-08-15 현재 `_PENDING_P0`는 비어 있다 — 둘 다 닫혔다.)
    """
    for module, why in _PENDING_P0.items():
        assert why.startswith("🔴"), (
            f"{module}은 의도된 미도달이 아니라 P0 결함입니다. "
            "사유에서 🔴 표시를 지우지 마십시오 — 배선이 답이지 재분류가 답이 아닙니다."
        )


@pytest.mark.security
def test_the_gateway_bypassing_donor_model_builder_stays_unreachable() -> None:
    """🔒 도너 `external/models`가 다시 도달 가능해지면 **게이트웨이 우회**가 생긴 것이다.

    그 모듈의 `resolve_chat_model`/`build_model_grounding`은 `init_chat_model`을 직접
    부른다 — privacy 판정도 예산도 감사도 없는 경로다. Phase 3은 같은 `ModelGrounding`을
    쓰되 모델만 `GatewayBoundModelFactory`로 꽂았다. 이 센서는 그 선택이 조용히 뒤집히는
    것을 막는다.
    """
    known = _donor_modules()
    reachable = _reachable(known)
    bypass = sorted(m for m in _DELIBERATELY_UNUSED if m in reachable)
    assert bypass == [], (
        f"ModelGateway를 우회하는 도너 모듈이 production에서 도달 가능해졌습니다: {bypass}. "
        "모든 모델 호출은 게이트웨이를 지나야 합니다."
    )
