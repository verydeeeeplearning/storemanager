> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# AI Agent 쓰기 도구 경로 실측 (2026-08-27)

## 0. 측정 방법과 한계

- 계획서(`docs/plans/*.md`)는 판정 근거로 쓰지 않았다. 아래는 전부 `src/`·`test/` 코드
  읽기 + 포커스 pytest 실행 결과다. `docs/HARNESS_PROTOCOL.md`·`AGENTS.md`는 대조군으로만
  참조(코드와 다르면 코드가 이긴다).
- 파일 수정 없음(읽기·실행만).
- 돌린 테스트(전부 GREEN, 증거는 각 절에 인용):
  - `test/unit/agents/test_interrupt_becomes_an_approval_row.py` + `test/harness/test_approval_queue_producer.py` → 22 passed
  - `test/unit/infrastructure/test_capability_catalog_parity.py` + `test/harness/test_execute_tool_name_is_one_name.py` + `test/harness/test_agent_container_wiring.py` + `test/harness/test_prepared_decision_consumer.py` → 16 passed
  - `test/harness/test_agent_run_producer_wiring.py` → 7 passed
  - **라이브 PG**: `test/integration/test_approval_outbox_atomicity.py` + `test/integration/test_c3_delegation_chain_pg.py` + `test/integration/test_automation_to_graph_run_pg.py` → **20 passed in 221s** (환경에 이미 떠 있던 로컬 Postgres, port 5433, DSN 미지정 상태로 conftest 기본값 사용 — 어느 스키마/데이터 상태인지 사전에 확인하지 않았음. 다른 세션과 동시 실행 위험 때문에 이 이상의 라이브 DB 실행은 하지 않았다.)
- **한계(솔직히 못 본 것)**: `grant_api_fetch`(BizinfoDriver 결선), `.github/workflows/*.yml`·`scripts/*`의 전수 스캔, `web/app/notifications/*` 읽기모델과 `notification_deliveries`의 관계는 얕게만 확인했다. 표시는 아래 표에 "미확인"으로 명시.

---

## 1. 도구 카탈로그 — 이름 vs 실행체

### 1.1 핵심 발견 — "선언된 도구"와 "실제로 쥐어지는 도구"는 다른 목록이다

`src/domain/services/capability_catalog.py`의 `CAPABILITY_CATALOG[...].tool_names`는 19개
고유 도구 이름을 선언한다(mon03 9종·exe01 5종·peo01 6종·peo02 4종·lab01 3종, 중복 제외).
그런데 **실제로 LLM 에이전트에게 쥐어지는 도구 목록은 이 필드를 읽지 않는다.**

증거 — 실제 도구 목록 조립 경로를 끝까지 따라간 결과:

```
src/infrastructure/agents/config/container.py:90-91
    Container.online_tools = [*self.retrieval_tools, self.signal_tool]
    # retrieval_tools = retrieve_store_profile/criteria/owner_operations/
    #                   case_history/external_notice (5종, R0)
    # signal_tool     = emit_signal (1종, R2)

src/infrastructure/agents/apps.py:108-115
    patrol_tools(container)    = [*container.online_tools, build_draft_tool()]
    concierge_tools(container, executor) = [*container.online_tools, build_draft_tool(),
                                             build_execute_tool(executor)]

src/infrastructure/composition.py:3426-3454 (_default_agent_graph, = build_graph)
    executor is None  → build_patrol_agent(...)     (patrol_tools)
    executor is not None → build_concierge_agent(...) (concierge_tools)
```

`build_container`(config/container.py:94-205)는 **capability 인자를 받지 않는다** — mon03과
exe01이 완전히 같은 `Container`를 공유한다. 즉 **오늘 LLM이 실제로 호출 가능한 도구는
capability에 상관없이 정확히**:

- retrieve_store_profile / retrieve_criteria / retrieve_owner_operations /
  retrieve_case_history / retrieve_external_notice (읽기, R0)
- emit_signal (알림, R2 — 사람 승인 없음, 도너 `ReviewGate`만 통과하면 발화)
- draft (순수 계산, R1, 외부효과 없음)
- **agent_execute — `executor`가 주어질 때만(=`executes(capability)`가 참일 때만, 오늘은 exe01뿐)**

여기에 subagent 위임으로만 닿는 보조 도구 둘이 더 있다(`build_agent_subagents`,
composition.py:3391-3423):
- `analyst` subagent: `container.retrieval_tools`만(읽기 전용)
- `searcher` subagent: `web_search` — **Tavily API 키가 있을 때만 생성**

`mcp_search`·`mcp_notify`·`sandbox_execute`·`propose_x`·`draft_grant_match`·`grant_api_fetch`·
`okf_search`·`okf_view`·`state_query`(mon03 카탈로그) / `propose_manual`·`notify_in_app`·
`check_manual_submission`(exe01 카탈로그) / `schedule_validate`·`propose_schedule`·
`schedule_confirm`·`okf_search`·`okf_view`(peo01) / `notify_attendance`·`notify_in_app`·
`notify_send_staff`(peo02) / `review_labor_calculation`·`notify_in_app`(lab01) — **이 도구들은
`capability_catalog.tool_names`에는 있지만, 위 조립 경로 어디에도 등장하지 않는다.**
즉 카탈로그 선언과 실제 바인딩이 갈라져 있다(단, `agent_execute` 하나는 예외 — catalog·
바인딩·집합 셋이 일치하도록 센서로 고정돼 있다, §1.3).

### 1.2 그 도구들의 "실행체"를 실제로 찾아본 결과

`draft_grant_match`·`propose_schedule`·`notify_attendance`·`check_manual_submission`·
`review_labor_calculation`·`okf_search`의 실행체는 실재한다 — `src/infrastructure/runtime/
tool_execution.py`의 `ToolExecutionRegistry` 클래스(770줄, `LOCAL_SYNC_TOOL_NAMES` 6종)가
그것이다. 코드 품질도 높다(멱등·idempotency_key·sanitizer·okf 인용 등 전부 갖춤).

🔴 **그런데 `ToolExecutionRegistry`를 생성하는 코드가 `src/` 어디에도 없다.**

```
증거: grep "ToolExecutionRegistry" src/ 전체
  → src/infrastructure/runtime/tool_execution.py:254 (자기 정의)
  → src/infrastructure/runtime/tool_execution.py:683 (자기참조 staticmethod)
  그 외 0건.

grep "ToolExecutionRegistry(" 전체 레포
  → test/unit/runtime/test_tool_execution_authorization.py
  → test/unit/sandbox/test_tool_executor.py
  → test/unit/kernel/test_tool_execution.py
  → test/integration/test_tool_policy_audit_pg.py
  → test/integration/test_agent_tool_execution_pg.py
  → test/unit/mcp/test_integration.py
  (테스트 6개뿐 — production 조립 지점 0건)
```

이것은 이 레포가 반복해 겪은 "쓰는 함수는 있는데 부르는 곳이 0건"(memory:
`readers-without-a-writer`) 패턴과 **완전히 같은 모양**이지만, 방향이 다르다 — 여기서는
"쓰기 실행체는 있는데 그것을 부르는 driver가 0건"이다. AGENTS.md 자신의 서술과도
정합적이다: PLAN_44가 옛 "에이전트 실행 층"(`ToolExecutionRegistry`가 속한 outer_graph
capability-driver)을 삭제했고, PLAN_45(도너 이식)가 그 자리를 대신했는데, 도너 컨테이너의
`online_tools`(§1.1)는 이 여섯 도구를 포함하지 않는다 — 대체가 아니라 **공백**이다.

`sandbox_execute`·`mcp_search`·`mcp_notify`도 `ToolExecutionRegistry.supported_tools`
(tool_execution.py:268-275)에서만 조건부로 노출되는데, 그 레지스트리 자체가 안 만들어지니
이 셋도 도너 루프에는 결선돼 있지 않다. `propose_x`는 카탈로그 자체 주석이 명시적으로
"production의 실행 레지스트리는 의도적으로 이 범용 도구를 바인딩하지 않는다"고 말한다
(`capability_catalog.py:160-163`).

`schedule_confirm`(peo01)은 다른 경로로 실행된다 — LLM 툴 호출이 아니라 **결정론 코드**
(`PostgresSchedulePreparedDecisionResolver`, `composition.py:3015-3059`
`build_prepared_decision_driver`)가 소유한다. `instructions.py:115-124`가 "PEO-01 지시문은
의도적으로 없다"고 명시하고 `test/harness/test_prepared_decision_consumer.py`(GREEN, §0)가
그 부재를 고정한다 — 즉 peo01은 애초에 LLM 에이전트 루프를 타지 않는다.

### 1.3 도구 카탈로그 표

| 도구 | R/W | 선언 capability | LLM 도구 목록에 실제로 있나 | 실행체 | 증거 |
|---|---|---|---|---|---|
| retrieve_store_profile/criteria/owner_operations/case_history/external_notice (5종) | 읽기 R0 | mon03,exe01(암묵) | **예** — `container.online_tools`/`analyst` subagent | 실재 | container.py:90-91, 199 |
| emit_signal | 알림 R2 (승인 없음, ReviewGate만) | mon03 | **예** — `container.online_tools` | 실재 — `EmitSignalUseCase`, 인앱=`notification_deliveries` 직접, 외부채널=outbox | container.py:58,200; instructions.py:69-79 |
| draft | 순수계산 R1 | mon03/exe01(암묵) | **예** — patrol·concierge 공통 | 실재, 외부효과 없음 | apps.py:110,115 |
| **agent_execute** | 커밋 R3, HITL+승인 | exe01 | **예 — exe01(concierge)만**, patrol엔 없음 | **실재, 완결** — §2 참조 | tools/execute.py, executor_seam.py, composition.py:2864-2887 |
| web_search | 드라이버 R1 | (카탈로그 미소유) | subagent `searcher`만, **Tavily 키 있을 때만** | 실재(`search_seam.py` + `StaticToolPolicyGateway` 래핑) | composition.py:3315-3423 |
| draft_grant_match | 도메인 R2(=사실상 초안, 되돌릴 수 있음) | mon03 | **아니오** | 코드는 실재(`ToolExecutionRegistry._draft_grant_match`)하나 **생성자 호출 0건** | tool_execution.py:497; 위 grep |
| propose_schedule | 도메인 R2(staged 제안) | peo01 | **아니오**(peo01은 LLM 루프 자체를 안 탐) | 코드 실재, 호출자 0건 | tool_execution.py:587 |
| notify_attendance | 알림 R2 | peo02 | **아니오**(peo02는 `_INSTRUCTIONS`에 없음, §3) | 코드 실재, 호출자 0건 | tool_execution.py:712 |
| check_manual_submission | 읽기 R1 | exe01 | **아니오** | 코드 실재, 호출자 0건 | tool_execution.py:429 |
| review_labor_calculation | 읽기 R1 | lab01 | **아니오**(lab01 노무사 게이트로 애초에 제외) | 코드 실재, 호출자 0건 | tool_execution.py:464 |
| okf_search/okf_view | 컨텍스트 R1 | mon03,peo01 | **아니오** | okf_search 실행체 실재(호출자 0), okf_view 실행체 자체 미확인 | tool_execution.py:338-427 |
| state_query | 읽기 R0 | 5개 capability 전부 | **아니오** — 실제로는 retrieve_* 5종이 그 역할을 대신함 | 실행체 미확인 | policy_hook.py:290 (spec만) |
| sandbox_execute | 커밋 R3 | mon03 | **아니오** | `ToolExecutionRegistry`에 조건부 지원 코드는 있으나 그 레지스트리가 안 만들어짐 + `SANDBOX_ENABLED` 기본 꺼짐(비-prod) | tool_execution.py:271; composition.py:1790-1799 |
| mcp_search/mcp_notify | 컨텍스트/알림 R1·R2 | mon03 | **아니오** | "카탈로그 전용 원격 계약… 로컬 실행 레지스트리엔 절대 안 실린다"(코드 주석) + `MCP_ENABLED` 기본 꺼짐(비-prod) | policy_hook.py:245-249; composition.py:1744-1750 |
| propose_x | 제안 R2 | mon03 | **아니오 — 코드 주석이 명시적으로 "바인딩 안 함"** | 없음(의도적) | capability_catalog.py:160-163 |
| propose_manual | 제안 R2 | exe01 | **아니오** | 실행체 미확인(호출자도 0) | policy_hook.py:300 (spec만) |
| notify_in_app | 알림 R2 | exe01,peo02,lab01 | **아니오**(단, emit_signal의 인앱 착지가 사실상 같은 효과를 냄) | 실행체 미확인 | policy_hook.py:305 |
| schedule_validate | 도메인 R2 | peo01 | **아니오**(peo01 LLM 루프 없음) | 미확인 | policy_hook.py:297 |
| schedule_confirm | 커밋 R3 | peo01 | **LLM 툴로는 아니오** — 결정론 코드(`PostgresSchedulePreparedDecisionResolver`)가 대신 소유 | 실재하나 다른 경로 | composition.py:3015-3059 |
| notify_send_staff | 커밋급 알림 R3 | peo02 | **아니오**(peo02 미배선, §3) | 미확인 | policy_hook.py:320 |
| grant_api_fetch | 드라이버 R1 | mon03 | **미확인** — MON03_INSTRUCTION 프롬프트 문구엔 등장 안 함 | AGENTS.md는 "BizinfoDriver 실배선"이라 주장하나 이번 조사에서 직접 확인 못함 | 미확인 |
| commit_grant, notify_send, session_search | — | **카탈로그 어디에도 없음(고아 스펙)** | 해당 없음 | `TOOL_SPECS`엔 있으나 어떤 capability도 선언 안 함 | policy_hook.py:288-346 |

**요약**: `TOOL_SPECS`엔 30개 도구가 등록돼 있고 그중 19개는 어느 capability엔가 "선언"돼
있지만, **오늘 실제로 LLM이 발화할 수 있는 것은 5개(retrieve_*) + emit_signal + draft +
agent_execute(exe01만) + web_search(subagent, Tavily 키 있을 때만)** 뿐이다. 나머지 다수는
실행체가 있어도(6종) 부르는 곳이 없거나, 실행체 자체를 이번 조사에서 못 찾았다.

---

## 2. 쓰기 호출의 생애 (호출 → 정책 → 승인 → outbox → 부작용)

이 절은 **실제로 발화 가능한 유일한 커밋급 쓰기 도구, `agent_execute`(exe01)** 를 기준으로
전 구간을 추적한 결과다.

### 2.1 도구 등록·정책 결속

- `TOOL_SPECS["agent_execute"]` = category `"commit"`, tier `R3`, capabilities=`("exe01",)`,
  sanitizer=`"sanitize:notify"` (`policy_hook.py:362-368`).
- **단, 이 등록은 `StaticToolPolicyGateway.authorize()`/`.prepare()` 파이프라인과 직접
  연결돼 있지 않다.** `agent_execute`는 LangChain `StructuredTool`로 직접 만들어져
  (`tools/execute.py:45-51`) 도너 에이전트 루프에 바인딩되고, 게이트웨이 쪽 `authorize`는
  **호출되지 않는다.**
  - 증거: `grep "\.authorize(\|\.prepare(\|StaticToolPolicyGateway(" src/infrastructure/agents/*.py` → **0건**.
  - `StaticToolPolicyGateway`가 실제로 생성되는 6곳(composition.py:679,2215,3050,3336 /
    mcp/secure_runtime.py:766)은 각각: 골든평가 센서, (2215는 미확인), **peo01의
    `PreparedDecisionDriver`**, **`web_search` 전용 seam**, MCP 원격 실행 — `agent_execute`는
    이 목록에 없다.
  - 즉 `agent_execute`는 `ToolPolicyGateway`의 "테넌트별 도구 allowlist·quota·deny-list·서명
    영수증" 전부를 **거치지 않고**, 아래 §2.2의 **별도로 설계된, 더 좁은 승인 경계**
    (`ApprovalBoundExecutor`)만 거친다. 이것은 사용자가 전제한 "ToolPolicyGateway가 경계를
    소유한다"는 그림과 **정확히 일치하지 않는다** — ToolPolicyGateway는 실재하고 잘 만들어져
    있지만, 오늘 production에서 발화하는 유일한 쓰기 도구의 실제 문지기는 아니다.

### 2.2 승인(HITL) — 실재, 종단 확인됨

- `apps.py:98-105` — `agent_execute`만 `HumanInTheLoopMiddleware(interrupt_on={EXECUTE_TOOL: …})`로
  감싼다. patrol(무인)은 이 도구 자체가 없다(§1.1) — "사람 없는 배치에서 인터럽트는 정지일
  뿐"이라는 설계를 도구를 아예 안 주는 방식으로 강제.
- 모델이 `agent_execute(action, detail)`를 호출하면 LangChain이 인터럽트 → run 이
  `waiting_approval`.
- **승인 행을 만드는 것은 도구 실행이 아니라 `tick_driver.AgentGraphDriver._stage_pending`
  이다** (`tick_driver.py:153-176`). 이 다리(`stage_for`)가 없던 상태가 이 레포가 2026-08-26에
  직접 겪은 결함이었다("승인 대기라는데 approval_requests 0행") — **지금은 고쳐져 있다**:
  `composition.py:2880-2886`에서 `stage_for=lambda …: executor.stage(action=action, detail=detail)`로
  실배선. **`test/unit/agents/test_interrupt_becomes_an_approval_row.py`(22 passed 중 일부,
  §0)로 재확인.**
- `executor.stage()`(`executor_seam.py:124-160`)가 `approval_requests` 행을 실제로 만든다 —
  `stage_approval=PostgresApprovalStager(app_factory)`(`composition.py:2999,3007`, 실
  Postgres 어댑터, fake 아님).
- 점주가 `/v1/approvals`(`product_approvals.py:280-366` `decide()` →`_decide_runtime()`)에서
  승인/거부하면 `PostgresApprovalProcessor.approve()/reject()`가 처리한다.
- **원자성**: "승인 CAS + outbox insert가 한 트랜잭션"이라는 설계 주장을
  `test/integration/test_approval_outbox_atomicity.py`로 **라이브 Postgres에 대해 직접
  실행해 확인**했다 — GREEN(§0, 20 passed 묶음의 일부).
- 승인 후 재개된 `agent_execute` 호출은 **enqueue하지 않고 이미 결속된 outbox job을
  조회만** 한다(`executor_seam.py:105-122`) — 에이전트가 자기 행동을 승인하는 경로를
  구조적으로 차단.

### 2.3 outbox → 실제 부작용

- `notification_deliveries`(인앱)와 `outbox`(카카오·SMS 등 외부채널)로 갈라진다
  (`instructions.py:69-72`).
- outbox 워커(`src/infrastructure/outbox/worker.py`, `authorized_dispatcher.py`,
  `http_dispatcher.py`)는 실재하고 재시도·dead_letter·HMAC 서명까지 갖춘, 코드 품질이 높은
  구현이다.
- **미확인**: 실제 카카오 알림톡 provider 연동이 지금 라이브인지는 이번 조사에서 provider
  자격증명·엔드포인트까지 추적하지 않았다. AGENTS.md 자체가 "카카오·POS 실배선"을 여전히
  "남은 구현 묶음"으로 분류하고 있어(대조 정보로만 인용), 카카오 채널의 실제 도달은 **낮은
  확신**으로 남겨둔다.
- **인앱 알림의 최종 소비자(웹 UI)를 못 찾았다** — `grep "notification_deliveries"
  src/infrastructure/api/*.py` → **0건**. `web/app/notifications/page.tsx`는
  `notification_deliveries`가 아니라 별도의 "브리핑"(`loadTodayBriefing`) 읽기모델을 읽는다.
  즉 `emit_signal`이 인앱으로 착지시킨 행을 사람이 실제로 어디서 보는지는 **이번 조사로
  확인하지 못했다** — 화면과 테이블 사이에 읽기모델이 하나 더 있을 수 있고, 그것을
  추적하지 않았다.

### 2.4 구간 요약표

| 단계 | 서 있나 | 증거 |
|---|---|---|
| 도구 등록(TOOL_SPECS) | ✅ | policy_hook.py:362-368 |
| ToolPolicyGateway per-call 인가 | ⚠️ **agent_execute엔 안 걸린다** — 별도 경로 | grep 0건, §2.1 |
| HITL 인터럽트 | ✅ | apps.py:98-105 |
| 인터럽트→승인 행 생성 | ✅ (2026-08-26에 고쳐짐) | tick_driver.py, composition.py:2880-2886, 테스트 22 passed |
| 승인 CAS + outbox insert 원자성 | ✅ 라이브 PG로 확인 | test_approval_outbox_atomicity.py GREEN |
| outbox 워커 dispatch 메커니즘 | ✅ (메커니즘) / ⚠️ 카카오 provider 실연동 | worker.py 등 실재, provider는 미확인 |
| 인앱 알림의 사람쪽 소비자 | ❓ 미확인 | api/*.py grep 0건 |

---

## 3. 지금 켜져 있는가 (플래그·/tick·run 생산자)

### 3.1 플래그 기본값

- `MCP_ENABLED`, `SANDBOX_ENABLED` 둘 다 **기본 꺼짐**. `APP_ENV=prod`일 때만 강제로 켜야
  하며 안 켜면 기동 시 `RuntimeError`(fail-closed) — `composition.py:1744-1799`.
- 꺼진 상태에서 `mcp_*`·`sandbox_execute`는 `build_runtime_tool_registry`가 바인딩할
  대상에서 아예 빠진다(`composition.py:410-424`). 단, §1에서 확인했듯 도너 에이전트 루프의
  실제 도구 목록(`container.online_tools`)에는 애초에 이 도구들이 없으므로, 이 플래그들은
  현재 "에이전트가 MCP/샌드박스를 쓰는가"보다는 **outbox 디스패처가 그 종류의 job을 내보낼
  수 있는가**에 더 가까운 스위치다 — 그리고 그 job을 만드는 생산자(`ToolExecutionRegistry`)
  자체가 §1.2에서 확인했듯 호출되지 않는다.

### 3.2 `/tick` 현재 상태

- 라우트 실재(`main.py:477-495`): 내부 인증 필요(401) → drain 체크(503 `draining`) →
  `tick_runner is None`이면 **503 `tick_not_configured`** → 있으면 실행, 에러 있으면 500.
- `tick_runner = build_tick_runtime(...)`이 앱 조립 시 무조건 시도되므로(`main.py:357-363`),
  DSN 등 필수 설정만 있으면 `tick_runner`는 채워진다 — 즉 **로컬/설정된 환경에서 수동으로
  `POST /tick`을 치면 오늘도 실제로 동작한다.** 다만 이것을 주기적으로 호출하는 Cloud
  Scheduler는 `docs/operations/HANDOFF_20260819_GCP배포.md`(대조 정보) 기준 아직 배포되지
  않았다 — 배포 워크플로(`.github/workflows/backend-deploy.yml`)에 `store-os-tick` Cloud Run
  대상은 정의돼 있으나(대조 정보, 코드로 직접 확인 안 함), 실제 배포·스케줄러 결선은 별도
  외부 인프라 작업이 필요하다.
- `driver_kind`는 `agent_driver`가 만들어지면 `"agent"`로 보고된다(`composition.py:3700-3706`) —
  `_build_default_agent_driver`가 실제로 도너 그래프·승인 체인·outbox까지 전부 실배선한
  것을 §2에서 코드로 확인했다.

### 3.3 `graph_runs` 생산자 — 핵심 공백

`/tick`이 아무리 잘 배선돼 있어도 **claim할 run이 큐에 없으면 아무 일도 안 일어난다.**
`graph_runs`에 행을 넣는 production 경로를 전수 추적했다:

1. **`schedules.py:2852-2859`** — `runtime.create_product_workflow(identity, capability="peo01", …)`.
   `grep 'capability=' src/infrastructure/api/*.py` 전체에서 **이것이 유일하게 실제로
   agent-run을 만드는 호출**이다. 그리고 **peo01은 애초에 LLM 에이전트 루프를 타지
   않는다**(§1.2, 결정론 경로 소유). 즉 오늘 production에서 유일하게 살아있는 "run 생성
   → 실행"의 완전한 체인은 **agent_execute/emit_signal과 무관하다.**
2. **`AutomationEventWorker`**(`create_automation_run.py:146-163`)는 `mon03`/`exe01`을 포함해
   임의 capability의 run을 만들 수 있는, 스케줄·이벤트 트리거용으로 설계된 워커다. 하지만:
   - 모듈 자체 docstring: *"Minimal scheduler/event-worker adapter; **intentionally not an
     HTTP surface**."*
   - `grep "build_automation_event_worker" 전체 레포` → 정의 자신 + `scripts/seed_
     retired-customer_demo.py`(데모 시드, 1회성 수동 호출) + 계획서 2건 + 보안 테스트 1건.
     **API 라우트·`/tick`·Cloud Scheduler 어디에서도 호출되지 않는다.**
   - `test/integration/test_automation_to_graph_run_pg.py`(§0, GREEN)는 이 메커니즘이
     **작동은 한다**는 것을 라이브 PG로 증명하지만, **누가 그것을 부르는지는 증명하지
     않는다** — 부르는 프로덕션 코드가 없으니 지금은 아무도 안 부른다.
3. **`/v1/automations`**(`automation.py`)는 registry CRUD + "review-only event trigger"만
   제공한다. 모듈 docstring이 스스로 못박는다: *"This module deliberately does not host
   schedules, subscribe to an external event bus, or invoke a capability driver."*
   `trigger_event()`는 `routed.route == "auto_execute"`면 오히려
   `PermissionDenied("automation execution is not enabled")`를 던지고, API 응답도
   `"external_effect": False, "execution_performed": False`를 명시한다(`automation.py:588-
   589, 704-710`). **이 표면은 graph_runs를 절대 만들지 않는다(설계상 의도).**

**결론**: `mon03`(bounded_inner_agent 결정모드) · `exe01`은 오늘 production에서 **run을
만드는 어떤 트리거도 없다.** 유일하게 도는 것은 로컬 개발 스크립트
(`scripts/dev/run_local_dev_api.py`의 `enable_local_run_producer`)와 데모 시드 스크립트뿐이다
(둘 다 `src/` 밖, 사람이 수동으로 실행).

*(참고 — MON-03에는 이것과 별개인 **async_deep_agent "dossier" 파이프라인**이 있고
AGENTS.md는 이것을 "active"라고 부른다. `grants.py:1956`에 `job_kind='mon03_grant_dossier'`
조회가 실재해 이 파이프라인 자체는 살아있는 것으로 보이나, 이번 조사는 그 파이프라인이
`agent_execute`류 쓰기 도구를 호출하는지까지는 추적하지 않았다 — MON03_INSTRUCTION이 실제로
쥐는 도구가 `emit_signal`(알림)뿐이라는 것은 §1에서 확인했다.)*

---

## 4. 쓰기까지 열려면 없는 것 (목록 + 증거 + 왜 막는지)

1. **`mon03`/`exe01` 에이전트 run을 만드는 production 트리거가 없다.**
   증거: §3.3. 왜 막나 — HITL·승인·outbox 체인이 완벽해도 애초에 run이 생성되지 않으면
   그 체인에 도달할 방법이 없다. **이것이 "쓰기 도구 호출"을 막는 가장 앞단의 공백이다.**
   후보 경로 둘 다 있지만 둘 다 안 이어져 있다: (a) `create_product_workflow`를
   mon03/exe01에도 열기(현재 peo01 전용), (b) `AutomationEventWorker`를 실제 스케줄러/이벤트
   소스에 연결(현재 코드가 존재하는 것 자체가 목적이 아니라 "연결"이 목적이라고 파일
   docstring이 스스로 말하고 있다).

2. **`/tick`을 주기적으로 부르는 실제 인프라(Cloud Scheduler)가 배포돼 있지 않다** (대조
   정보, HANDOFF 문서 기준 — 코드가 아니라 외부 인프라 상태라 이번 조사로 직접 확인
   불가). 1번이 풀려도 이것 없이는 큐가 안 드레인된다.

3. **`ToolExecutionRegistry`(draft_grant_match·propose_schedule·notify_attendance·
   check_manual_submission·review_labor_calculation·okf_search 6종의 실행체)가 어떤
   production driver에도 물려 있지 않다.** 증거: §1.2. 왜 막나 — capability_catalog가
   이 도구들을 mon03/exe01/peo01/peo02/lab01에 "선언"하지만, 도너 에이전트의 실제 도구
   목록(`container.online_tools`)에는 없다. 이 여섯은 코드·테스트 모두 존재하는데 **자리를
   못 찾은 상태**다.

4. **`mcp_search`/`mcp_notify`/`sandbox_execute`가 도너 에이전트의 도구 목록에 전혀
   결선돼 있지 않다** — `MCP_ENABLED`/`SANDBOX_ENABLED`를 켜도 마찬가지다(그 플래그들은
   `build_runtime_tool_registry`/outbox 디스패치 쪽 스위치이지, `container.online_tools`에
   그 도구들을 추가하는 스위치가 아니다). 증거: §1.1, `_default_agent_graph`/`apps.py`에
   mcp/sandbox 바인딩 코드 없음.

5. **`peo02`(근태 확인 요청)는 지시문은 써 뒀지만 `_INSTRUCTIONS`에 합류되지 않았다** —
   근무 예정 데이터가 아직 읽기모델에 안 실려서라는 이유가 코드 주석에 명시돼 있다
   (`instructions.py:178-190`). 이건 "가짜 완료"가 아니라 레포가 스스로 센서로 등재해 둔
   정직한 대기 상태다(`test_approval_queue_producer.py`, §0에서 GREEN으로 확인 — "대기"가
   맞다는 것 자체가 테스트로 고정돼 있다).

6. **`emit_signal`(mon03)이 인앱으로 착지한 뒤 사람이 실제로 보는 화면을 확인하지
   못했다** — `notification_deliveries`를 읽는 API 엔드포인트가 `src/infrastructure/api/`에
   0건이다(§2.3). 쓰기 자체(DB insert)는 일어나지만 그 효과가 **사람에게 도달하는지는
   미확인**이다.

7. **카카오 등 외부 채널 provider의 실제 연동 여부는 이번 조사로 확인하지 못했다.**
   outbox 워커 메커니즘은 실재하지만 provider 자격증명·엔드포인트까지는 추적하지 않았다.

---

## 5. 내가 틀렸을 수 있는 자리

- **`grant_api_fetch`(BizinfoDriver)**: AGENTS.md는 "MON-03 BizinfoDriver 실배선·live 검증
  완료"라고 적고 있고, 이것이 사실이라면 mon03에 도구가 하나 더 있을 수 있다. 이번 조사는
  `container.online_tools`/`build_container`까지는 확실히 확인했지만, `retrieve_external_
  notice` 내부 구현이 BizinfoDriver를 호출하는 경로일 가능성(즉 별도 "도구"가 아니라
  기존 read tool 안에 드라이버가 숨어 있는 구조)을 배제하지 않았다 — 그렇다면 §1.1의
  "도구 5종+emit_signal+draft" 목록 자체는 맞고, grant_api_fetch는애초에 독립 도구가
  아닐 수 있다. 확인 안 함.

- **"ToolPolicyGateway가 agent_execute에 안 걸린다"(§2.1)는 제가 가장 확신 있게 쓴
  문장 중 하나지만, 동시에 가장 뒤집히기 쉬운 문장이기도 하다.** `grep`으로 6개 인스턴스화
  지점을 다 열거했다고 믿지만, 데코레이터·미들웨어 체인 안에서 간접적으로
  `StaticToolPolicyGateway`의 로직 일부(스키마 해시·sanitizer)만 재사용하는 코드가 있다면
  놓쳤을 수 있다. `_AGENT_EXECUTE_SCHEMA`가 policy_hook.py에 정의돼 있다는 사실 자체가
  "완전히 무관하다"와는 살짝 긴장한다 — schema 정의는 재사용되지만 `authorize()` 호출은
  없다는 것이 제 결론인데, 이건 "無" 증명이라 grep 범위 밖에 무언가 있으면 틀린다.

- **`AutomationEventWorker`를 부르는 코드가 `src/` 안에 진짜 0건인지**: `scripts/`나
  `.github/workflows/*.yml`은 전수로 열어보지 않았다. Cloud Run Job 정의(YAML)가 컨테이너
  기동 시 이 워커를 도는 엔트리포인트 스크립트를 별도로 호출할 가능성을 완전히
  배제하지 못했다 — 다만 `build_automation_event_worker` 자체가 `src/infrastructure/
  composition.py`에서만 참조되고 그 호출자도 못 찾았으므로, 있다 해도 매우 찾기 어려운
  자리에 있다는 뜻이다.

- **라이브 PG 테스트 20건을 돌린 DB가 정확히 어떤 상태였는지 모른다.** 포트 5433에 이미
  떠 있던 로컬 Postgres를 그대로 썼다 — 이것이 "깨끗한" 테스트 DB인지, 다른 세션이 만든
  데이터가 섞여 있었는지 확인하지 않았다. 20 passed라는 결과 자체는 실측이지만, 그 DB가
  이 레포의 정상적인 로컬 개발 DB라는 전제가 깔려 있다.

- **"peo02는 근태 데이터가 없어서 대기 중"이라는 코드 주석의 사실 여부**는 인용만 했고
  `attendance_records`/`schedule_assignments` 테이블 상태를 직접 조회해 재확인하지는
  않았다(코드 주석과 테스트 단언은 확인했지만, 그 밑바탕 데이터 상태는 라이브 조회 안 함).

- **인앱 알림 소비자 미발견(§2.3, §4-6)은 "없다"가 아니라 "이번 조사로 못 찾았다"다.**
  `web/lib/manager-server.ts`나 브리핑 읽기모델 내부에서 `notification_deliveries`를
  다른 이름의 뷰/조인으로 읽고 있을 가능성이 있다 — 짧게 찾아보고 못 찾았다는 수준이지,
  전체 `web/lib/`를 뒤진 것은 아니다.
