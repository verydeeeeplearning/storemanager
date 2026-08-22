"""capability별 에이전트 지시 — 무엇을 하라고 말하는가.

PLAN: PLAN_45 Phase 3.3 · HUMAN_ACTIONS §11.2a

**여기가 제품 표면이다.** 이 문자열이 매 tick 에이전트에게 실제로 전달되는 지시다.
코드 로직이 아니라 제품 결정이므로 한곳에 모아두고, 바꿀 때 무엇이 바뀌는지 보이게 한다.

**매핑 없는 capability는 `None`을 돌려준다** → driver가 fail-closed 한다. 기본 프롬프트를
두지 않는 이유: 두면 "무엇을 하라고 했는지 아무도 모르는" 실행이 실 tenant run으로 나간다.

**현재 mon03만 매핑돼 있다**(2026-08-14 결정). capability 카탈로그에서 deep agent 계약
(`bounded_inner_agent`·`async_deep_agent`)을 선언한 것이 mon03뿐이기 때문이다. 나머지
`exe01`·`lab01`·`peo01`·`peo02`는 `outer_graph`·`typed_model`만 선언하므로, 자유 텍스트
ReAct로 옮기려면 capability 계약을 먼저 바꿔야 한다. 특히 `lab01`은 노무사 Ed25519
독립 검수 게이트가 걸려 있어 검수 대상 자체가 바뀐다.

⚠️ **문구를 바꾸면 prompt 아티팩트 버전을 올려야 한다.** `RuntimeIdentity.prompt_version`이
run에 고정되므로, 같은 버전으로 다른 지시를 보내면 eval·replay가 두 run을 구별하지 못한다.
"""

from __future__ import annotations

from types import MappingProxyType

MON03_INSTRUCTION = """오늘 이 매장에 해당하는 지원금·정책 공고가 있는지 확인하십시오.

1. retrieve_store_profile 로 매장 정합정보를, retrieve_criteria 로 적용 기준을 확인합니다.
2. retrieve_external_notice 로 수집된 공고를 검색합니다. 결과가 비어도 "없다"고 단정하지
   마십시오 — best_effort 검색이라 없음을 증명하지 못합니다.
   결과에 `[수집 상태]` 항목이 있으면 그 소스의 수집이 멈춰 있다는 뜻입니다. 이때는
   "해당 공고 없음"이 아니라 "확인 불가"이며, 멈춘 동안의 공고는 애초에 들어오지 않았습니다.
3. retrieve_case_history 로 이미 처분한 건인지 확인합니다. 중복 알림을 내지 마십시오.
4. 매장이 실제로 해당하고 아직 알리지 않은 건에만 emit_signal 을 호출합니다.
   해당 여부가 불확실하면 알리지 않습니다 — 오적격 알림은 무시로 끝나지 않고 신뢰를 깎습니다.
   근거는 조회한 공고에서 인용하고, 지어내지 마십시오."""
"""MON-03 지원금 모니터링(F06, grant_match).

문구 3곳은 창작이 아니라 코드에서 왔다:
- "비어도 없다고 단정하지 마십시오" — `external_notice`만 `QueryMode.BEST_EFFORT`이고
  카탈로그가 "비어도 없다고 단정하지 않는다"고 명시한다
- "`[수집 상태]` 항목" — 창작이 아니라 실제로 결과에 실린다. `StoreObservations`가
  소스 헬스(0073)를 읽어 SLO 위반 소스마다 근거 한 조각을 합류시킨다(PLAN_46 Phase 6.2c).
  `BEST_EFFORT`는 "비었다"의 **정적** 절반만 말한다 — 언제나 같은 답이라 "3주 멈춤"과
  "공고 없음"을 가르지 못한다. 그 차이를 만드는 것이 이 표시다
- "불확실하면 알리지 않는다" — 도너 `eligibility.py`가 오적격률을 가장 치명적인 지표로
  두고 약한 기준만으로 적격 단정을 막는다
- 툴 이름 5종 — 실제 등록된 이름 그대로

`emit_signal`은 도너 `ReviewGate`가 게이트하고 골격 `notifier_seam`이 채널로 가른다:
인앱(`web`·`app`·`magiclink`)은 `notification_deliveries`에 직접 착지하고, 그 밖의 채널
(카카오·SMS)은 **항상 outbox**를 지난다 — 외부 발신은 되돌릴 수 없으므로 승인·감사·재시도
경계를 건너뛰지 않는다.

⚠️ **2026-08-15 이전 이 주석은 사실이 아니었다.** "검토함에 쌓인다"고 적혀 있었지만
`notifier_seam`이 production에 꽂혀 있지 않아 알림이 `print()`로 stdout에 나가고
사라졌다(PLAN_46 F-2). 존재하지 않는 안전 속성을 주석이 주장하고 있었다 — 읽는 사람은
그것을 믿는다. Phase 2에서 배선했고, 이제 위 서술은 참이다. 배선 여부는
`test/harness/test_agent_container_wiring.py`가 지킨다.
"""

_INSTRUCTIONS = MappingProxyType({"mon03": MON03_INSTRUCTION})


EXECUTING_CAPABILITIES: frozenset[str] = frozenset()
"""집행 도구(`execute`)를 **가지는** capability — 승인 대기열의 생산자 (PLAN_54 C3 Phase 3·4).

여기 이름이 있으면 그 capability 의 run 은 patrol 이 아니라 **concierge** 로 조립된다:
`execute` 툴이 붙고, 그 툴은 `ApprovalBoundExecutor` 라 **효과를 내지 않고 승인 행을
만든다**. 그 행이 검토함에 뜨고, 점주가 승인하면 outbox 가 실제 발신을 맡는다.

🔴 **지금은 비어 있다 — 그래서 `approval_requests` 는 운영에서 0행이다.** 배선은 전부
   서 있다(`build_run_executor` → `ApprovalBoundExecutor` → `PostgresApprovalStager`).
   비어 있는 이유는 배선이 아니라 **권위 계약**이다:

   · `execute` 는 어느 capability 의 `tool_names` 에도 없다(`capability_catalog`).
     이름을 여기 넣으면서 카탈로그를 안 고치면, 카탈로그가 선언하지 않은 도구가
     에이전트에게 쥐어진다 — 도너 경로는 `ToolPolicyGateway` 를 지나지 않으므로
     **아무도 그것을 막지 않는다.**
   · 지시가 매핑된 capability 는 `mon03` 하나인데, MON-03 지시는 `emit_signal`(알림)
     까지만 시킨다. 집행을 시키려면 지시문 자체가 달라진다 — 그것은 제품 문구다.
   · `PLAN_54` M4 는 늘릴 대상을 `exe01`·`peo01`·`peo02` 로 지목하고 `lab01` 을
     명시적으로 제외한다(노무사 Ed25519 검수 게이트).

🔒 **비어 있음을 센서로 등재했다** — `test/harness/test_approval_queue_producer.py`.
   이름을 하나 넣는 순간 그 센서가 빨개지고, 그때 카탈로그·지시문을 함께 고치는 것이
   그 작업의 일부가 된다. 문서에 적으면 잊히지만 단언은 잊히지 않는다.
"""


def instruction_for(capability_id: str) -> str | None:
    """capability의 최초 지시. 매핑이 없으면 `None` — driver가 구동을 거부한다."""
    return _INSTRUCTIONS.get(capability_id)


def executes(capability_id: str) -> bool:
    """이 capability 가 집행 도구를 갖는가. 🔒 기본은 **아니오** 다."""
    return capability_id in EXECUTING_CAPABILITIES


def mapped_capabilities() -> frozenset[str]:
    """지시가 매핑된 capability 집합. 관측·readiness가 무엇이 살아있는지 읽는 표면."""
    return frozenset(_INSTRUCTIONS)
