"""capability별 에이전트 지시 — 무엇을 하라고 말하는가.

PLAN: PLAN_45 Phase 3.3 · HUMAN_ACTIONS §11.2a

**여기가 제품 표면이다.** 이 문자열이 매 tick 에이전트에게 실제로 전달되는 지시다.
코드 로직이 아니라 제품 결정이므로 한곳에 모아두고, 바꿀 때 무엇이 바뀌는지 보이게 한다.

**매핑 없는 capability는 `None`을 돌려준다** → driver가 fail-closed 한다. 기본 프롬프트를
두지 않는 이유: 두면 "무엇을 하라고 했는지 아무도 모르는" 실행이 실 tenant run으로 나간다.

**현재 `mon03`·`exe01` 이 매핑돼 있다**(2026-08-26, PLAN_58 Phase 6). 그전에는 mon03
뿐이었다 — capability 카탈로그에서 deep agent 계약(`bounded_inner_agent`·
`async_deep_agent`)을 선언한 것이 mon03뿐이었기 때문이다.

남은 셋은 이유가 **서로 다르다**:
- `peo02` — 문구는 있으나 **관측이 없다**(`STAGED_EXECUTING_INSTRUCTIONS` 참조)
- `lab01` — 노무사 Ed25519 독립 검수 게이트. 계약을 바꾸면 검수 대상 자체가 바뀐다
- `peo01` — **영원히 제외**. F03 확정은 결정론 경로가 소유한다
  (`test/harness/test_prepared_decision_consumer.py` 가 그 부재를 지킨다)

⚠️ **문구를 바꾸면 무엇이 그것을 구별하는가** (측정 2026-08-26, PLAN_58 Phase 6.8).

여기에는 *"문구를 바꾸면 prompt 아티팩트 버전을 올려야 한다 — 같은 버전으로 다른 지시를
보내면 eval·replay 가 두 run 을 구별하지 못한다"* 고 적혀 있었다. **그 이유는 사실이
아니다.** 구별은 `prompt_version` 이 아니라 `executable_digest` 가 한다:

- `EXECUTABLE_BUNDLE_TREES = ("src",)` 이므로 digest 는 **이 파일을 포함한** `src/`
  전체를 걷는다(`runtime/executable_digest.py`)
- 실측: 이 Phase 의 편집만으로 digest 가 `sha256:02ca7…` → `sha256:01d4a7…` 로 바뀌었다
- digest 는 `_BUNDLE_FIELDS` 의 원소라 run 에 함께 고정된다

`prompt_version` 은 **의도적으로 거친 라벨**이다 — 허용 목록의 이름이
`_COMPILED_IMPLEMENTATION_VERSIONS` 이고 위반 메시지가 *"has no implementation compiled
into this image"* 인 것이 그 뜻이다: *"이 이미지에 그 프롬프트 구현이 들어 있는가"*.

🔒 그래서 문구 편집마다 라벨을 올리지 않는다. 올리면 배포 허용 목록·`model_versions`
   재핀·운영 manifest 를 함께 움직여야 하는데, **얻는 구별은 digest 가 이미 준다.**
   라벨을 올릴 때는 프롬프트 *계약*이 바뀌어 옛 이미지와 호환되지 않을 때다.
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

EXE01_INSTRUCTION = """오늘 이 매장의 점검(오픈·마감 체크리스트) 상태를 확인하고, 빠진 것이
있으면 담당자에게 다시 요청하십시오.

1. retrieve_owner_operations 로 오늘 제출된 점검 기록을 확인합니다.
2. retrieve_criteria 로 이 매장에 적용되는 점검 기준(무엇을 언제까지 제출해야 하는지)을
   확인합니다. 기준에 없는 것을 요구하지 마십시오.
3. retrieve_case_history 로 같은 건을 이미 처분했는지 확인합니다. 오늘 이미 요청했다면
   다시 요청하지 마십시오 — 같은 사람에게 같은 말을 두 번 하면 다음부터 안 읽습니다.
4. 기준상 제출돼야 하는데 기록이 없거나 늦은 건에만 agent_execute 를 호출해 재제출을
   요청합니다.
   action 에는 무엇을 하는지, detail 에는 누구에게 무엇을 언제까지 요청하는지 씁니다.

이 조회들은 전수 확인입니다 — 기록이 비어 있으면 실제로 제출되지 않은 것입니다. 다만
"제출 안 됨"과 "기준이 없어서 판단 못 함"은 다릅니다. 기준을 못 찾으면 요청하지 말고
그대로 두십시오.

사진이나 수치를 지어내지 마십시오. 판단 근거는 조회한 기록에서 인용합니다."""
"""EXE-01 점검 판정(F02, manual_check).

집행 대상 = **담당 직원에게 재제출 요청**. 행동 자체는 되돌릴 수 있지만 도구는 **R3** 다 —
효과가 위험해서가 아니라 **위임 상한** 때문이다(자식에게 내려가면 안 된다).

🔒 `agent_execute` 는 효과를 내지 않는다 — `ApprovalBoundExecutor` 가 승인 행을 만들고, 점주가
검토함에서 승인해야 실제 전달이 나간다. 지시문이 "요청합니다"라고 쓴 것은 *승인 요청을
만든다*는 뜻이고, 모델에게는 그 구별을 시키지 않는다(툴 설명이 이미 말한다).

문구 근거:
- "전수 확인" — `owner_operations`·`criteria`·`case_history` 셋 다 `QueryMode.EXHAUSTIVE`
  다(`catalog.py`). MON-03 의 "비어도 단정하지 마십시오"는 `external_notice`(BEST_EFFORT)
  전용 규범이라 **여기 그대로 옮기면 틀린다** — 여기서는 빈 결과가 곧 `absent` 다
- "같은 말을 두 번" — 중복 처분 금지는 MON-03 과 같은 규범
"""


# 🔴 **PEO-01 지시문은 의도적으로 없다** (정정 2026-08-24, PLAN_55 Phase 5.A).
#
# PLAN_54 M4 는 집행 대상으로 `exe01`·`peo01`·`peo02` 를 지목했지만, 그 문장은 F03 확정
# 집행이 **결정론 경로**로 배선되기 *전에* 쓰였다. 지금은 `PostgresSchedulePreparedDecision
# Resolver` 가 얼려 둔 preparation 을 복원해 집행하고, 그 판단은 `aggregate_payload_hash`
# 로 결속돼 있다. 여기에 자유 텍스트 ReAct 를 얹으면 **두 경로가 같은 결정을 따로 판단**
# 하게 되고, 갈라짐은 점주가 승인을 누른 뒤에야 드러난다.
#
# 🔒 `test/harness/test_prepared_decision_consumer.py` 가 이 부재를 단언으로 지킨다.
#    지시문을 여기 추가하면 그 센서가 막는다 — 막히면 이 주석을 먼저 읽어라.


PEO02_INSTRUCTION = """오늘 이 매장의 출퇴근 기록에 이상이 있는지 확인하고, 확인이 필요한
건은 해당 직원에게 물어보십시오.

1. retrieve_owner_operations 로 오늘 근무 예정과 실제 출퇴근 기록을 대조합니다.
2. retrieve_case_history 로 같은 건을 이미 물어봤는지 확인합니다.
3. 예정에 있는데 기록이 없거나, 기록이 예정과 크게 어긋나는 건에만 agent_execute 로
   직원에게 확인을 요청합니다.

🔒 근태 기록을 고치지 마십시오. 지각·결근으로 판정하지도 마십시오. 기록 변경과 판정은
점주의 결정이고, 그 결정은 급여로 이어져 되돌리기 어렵습니다. 당신이 하는 일은 **어긋난
지점을 찾아 물어보는 것**까지입니다.

직원에게 보내는 말은 추궁이 아니라 확인입니다. 이유를 단정하지 말고 사실만 적으십시오
— "9시 출근인데 기록이 없습니다. 확인 부탁드립니다"까지."""
"""PEO-02 근태(F02·F03·F04, schedule_explain).

집행 대상 = **직원에게 확인 요청**. 기록 수정·판정은 하지 않는다.

🔒 "판정하지 마십시오"가 실질 규범이다. 지각·결근 판정은 급여 계산의 입력이 되고
(`PLAN_35` PEO-02 → `LAB-01`), 그 경로는 노무 검수 게이트 뒤에 있다. 에이전트가 판정을
말하면 검수받지 않은 값이 사람의 판단에 앵커로 박힌다.

🔒 "추궁이 아니라 확인" — 직원에게 나가는 문장은 `notifier_seam` 이 채널로 가르고 승인
경계를 지나지만, **문구 자체의 톤은 지시문이 소유한다.** 이것은 제품 결정이다.
"""


_INSTRUCTIONS = MappingProxyType(
    {
        "mon03": MON03_INSTRUCTION,
        # ✅ **집행 개시** (PLAN_58 Phase 6.7, 2026-08-26). 합류가 곧 개시다 —
        #    매핑이 없으면 driver 가 fail-closed 하므로, 집합에 이름만 넣으면
        #    "집행형인데 한 번도 안 도는" 죽은 권한이 된다.
        "exe01": EXE01_INSTRUCTION,
    }
)


STAGED_EXECUTING_INSTRUCTIONS = MappingProxyType(
    {
        "peo02": PEO02_INSTRUCTION,
    }
)
"""**문구는 썼고 배선은 아직이다** (PLAN_55 T4).

🔒 지시문을 지우지 않고 여기 세워 두는 이유: 이것은 제품 문구라 다시 쓰는 비용이 크고,
   *"쓰지 않았다"* 와 *"쓸 수 없다"* 를 구별해 두어야 T4 착수 때 무엇이 남았는지가
   한눈에 보인다. `_INSTRUCTIONS` 에 합류하는 순간이 곧 집행 개시다.

✅ `exe01` 은 2026-08-26 에 합류했다(PLAN_58 Phase 6).

🔴 **`peo02` 는 관측이 없어서 남는다 — 문구가 없어서가 아니다.** 그 지시문은
   *"retrieve_owner_operations 로 오늘 **근무 예정과 실제 출퇴근 기록**을 대조합니다"*
   로 시작하는데, PLAN_58 Phase 5 의 투영은 `/store/operations/` 에 **점검 기록만**
   싣는다. 근무 예정은 실려 있지도 않다(`schedule_assignments` 표가 아예 없다 — 실측
   2026-08-26; `attendance_records` 7행 · `schedule_cycles` 1행).

   ⚠️ 그 상태로 켜면 근태 조회가 점검 기록을 받는다. 카탈로그가 `EXHAUSTIVE` 라
      **"출퇴근 기록이 없다"** 로 읽히고, 지시문 3번이 *"예정에 있는데 기록이 없는 건"*
      에 확인 요청을 보내라고 한다 — 즉 **멀쩡히 출근한 직원에게 확인 요청이 나간다.**
      집행 권한을 관측 없이 켜면 fail-closed 가 아니라 **fail-loud-and-wrong** 이다.

   👉 선행: 근무 예정·출퇴근을 `/store/operations/` 로 투영(Phase 5 확장).
"""


EXECUTING_CAPABILITIES: frozenset[str] = frozenset({"exe01"})
"""집행 도구(`agent_execute`)를 **가지는** capability — 승인 대기열의 생산자.

여기 이름이 있으면 그 capability 의 run 은 patrol 이 아니라 **concierge** 로 조립된다:
`execute` 툴이 붙고, 그 툴은 `ApprovalBoundExecutor` 라 **효과를 내지 않고 승인 행을
만든다**. 그 행이 검토함에 뜨고, 점주가 승인하면 outbox 가 실제 발신을 맡는다.

✅ **`exe01` 이 2026-08-26 에 켜졌다** (PLAN_58 Phase 6). 그전까지 이 집합은 비어 있었고,
   그래서 `approval_requests` 는 운영에서 0행이었다 — 배선이 아니라 **권위 계약**이
   비어 있었던 것이다.

⚠️ **2026-08-24 에 한 번 채웠다가 2026-08-25 에 되돌렸다.** 그때 이 문서가 지목한 두
   곳(이 집합 · `capability_catalog.tool_names`)은 고쳤는데 **세 번째 곳을 놓쳤다** —
   도구 실물 등록부인 `TOOL_SPECS`(`src/infrastructure/kernel/policy_hook.py`)에
   `execute` 라는 이름이 없었다. 그래서 카탈로그가 **실재하지 않는 도구를 선언한**
   상태가 됐고, `test/unit/infrastructure/test_capability_catalog_parity.py` 가 잡았다
   (⚠️ `test/harness` 만 돌렸을 때는 초록이었다 — 좁은 실행이 가린 전형이다).

**넷이 함께 움직인다 — `exe01` 은 1~3 을 마쳤고 4 는 Phase 7 이다:**
   1. `TOOL_SPECS` + `TOOL_SCHEMAS` — 도구 실물(이름·인자 스키마·해시·risk tier·sanitizer).
      🔒 이름은 `execute` 가 아니라 **`agent_execute`** 다 — `executor_seam` 이 승인 봉투에
      기록하는 이름이 그것이고, 둘이 다르면 검토함이 도구 이름을 못 되짚는다.
   2. `capability_catalog.tool_names` — 그 capability 가 그 도구를 갖는다는 선언.
   3. 이 집합 + `_INSTRUCTIONS` — `STAGED_EXECUTING_INSTRUCTIONS` 를 합류시킨다.
   4. **A+C 승인 사슬**(PLAN_55 Phase 5.A2) — 요청자를 에이전트로 기록하고
      `caller_actor_id` 를 저장한다. 이것 없이 켜면 요청자와 승인자가 같은 값이라
      `product_approvals.py:266`(`requester_actor_id <> %s`)이 그 행을 **점주 본인의
      검토함에서 제외**한다 — 승인 행이 생기는데 아무에게도 안 보인다.

✅ **"시킬 일이 없다" 는 이제 거짓이다** — 여기 *"`manual_checks` 0행 · `attendance_records`
   0행 · `staff` 0행 (2026-08-25 실측)"* 이라고 적혀 있었다. PLAN_57 이 그 표들을 채웠고
   (2026-08-26 실측: `manual_checks` 5 · `attendance_records` 7 · `tenant_memberships` 7),
   PLAN_58 Phase 5 가 그것을 `agent_store` 로 투영했다.

   🔒 지우지 않고 **닫힌 날짜와 함께 고쳐 적는다.** 그냥 지우면 다음 사람이 *"원래 선행이
      없었다"* 로 읽고, 표가 다시 비었을 때 왜 에이전트가 조용한지 모른다.

   🔴 그리고 그 문장이 남아 있는 동안 **미구현이 정책 노릇을 하고 있었다** —
      "데이터가 없어서 못 켠다" 는 사실이 아니라 **낡은 사실**이었다
      ([[red-gate-hides-defects]] 세 번째 얼굴).

   · `PLAN_54` M4 는 늘릴 대상을 `exe01`·`peo01`·`peo02` 로 지목하고 `lab01` 을
     명시적으로 제외한다(노무사 Ed25519 검수 게이트). 🔴 그중 `peo01` 은 **영원히
     제외**다 — F03 확정은 결정론 경로가 소유한다(2026-08-24 배선, `capability_catalog`).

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
