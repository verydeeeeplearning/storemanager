# Phase 4 사전 조사: 외부 효과 등록부(A6)와 승인 뒤 실행 경로 (4.11, 4.14, D-55)

기준: HEAD `3c74f1bd`, 브랜치 `codex/plan70-agent-manager`. 읽기 전용 조사이며 시험은 실행하지 않았습니다. 설치본 확인용으로 스크래치패드의 프로브 스크립트 2개(`p4_tools_probe.py`, `p4_tools_probe2.py`)를 `uv run --frozen --no-sync python`으로 실행했고, 레포 파일은 바꾸지 않았습니다. 표기는 '확인'(직접 읽거나 실행해서 본 것)과 '추정'(추론)으로 구분합니다.

## 요약

| 항목 | 현재 상태(한 줄) | 수정 위치(파일) | PG 필요 | 결정 필요 |
|---|---|---|---|---|
| 4.11 외부 효과 등록부 센서 | 효과 종류를 적은 표가 없습니다. 에이전트에 바인딩되는 도구 18개(patrol, concierge 각각) 중 9개는 deepagents 내장 도구라 `TOOL_SPECS`에 이름조차 없습니다. 승인 강제는 도구마다 달라서(HITL, ReviewGate, 게이트웨이 결정) 한 규칙으로 읽을 수 없습니다 | `src/domain/interfaces/ports/tool_execution.py`(ToolSpec), `src/infrastructure/kernel/policy_hook.py`(TOOL_SPECS), 새 센서 `test/harness/test_external_effect_registry.py` | 불필요(추정, 근거 7절) | 필요(분류 기준 D-A, 등록부 위치 D-C) |
| 4.11 부수 발견 | `KernelToolMiddleware`가 승인 필요 결정에 "검토함으로 갑니다"라고 답하지만 승인 행을 만드는 코드가 없습니다 | `src/infrastructure/agents/middleware/kernel_tools.py:104-123` | 불필요 | 필요(D-B) |
| 4.14 D-55 Outbox | 포트 `enqueue(job, key)`와 운영 `enqueue(*, idempotency_key, job_type, payload_ref, scope, run_id)`가 다릅니다. 더 근본적으로는 승인 뒤 outbox 행을 만드는 곳이 승인 트랜잭션(`approval_reader.py:853`)이라 에이전트 쪽 enqueue는 이중 적재 위험이 있습니다 | `work_engine.py`, `work_engine_cutover.py`, `runtime.py:2422`, `ports/tool_execution.py:149-153`, 시험 6개 | 불필요(읽기 어댑터를 새로 만들면 PG 시험 1개 추가) | 필요(D-D) |
| 4.14 PolicyProviderPort | 포트 `snapshot_for(identity)`, 운영 `snapshot_for(identity, *, capability)`. `src/`에서 이 포트를 타입으로 받는 곳이 0곳. 제품 SPEC이 이 포트를 MUST로 명시합니다 | `ports/state_runtime.py:178-182`, `kernel/capability_sensors.py:183`, 시험 지원 대역 | 불필요 | 필요(D-E) |

## 1. 요구사항 (확인)
- 계획서 `docs/plans/PLAN_70_autonomous_manager_agent.md`: `:59` A6, `:61` A8, `:302` D-55("실패 사실을 시험으로 고정하고, 외부 효과 등록부(A6)와 함께 고칩니다", Phase 3 시험, Phase 4~5 수정), `:339` 4.11(RED), `:349` 4.14(GREEN), `:373` 5.16(A8 시험), `:579` PolicyProviderPort 미결 사항.
- 설계 `docs/design/autonomous-manager-muse-alignment-20261008.md`: `:46` A6("사용자 결정 불필요, 기존 원칙의 시험화"), `:48` A8, `:63` D-13·D-55는 "A6의 등록부가 승인 뒤 실행 경로를 다시 정하므로 Phase 4~5에서 함께 정합니다", `:67-68` 매니저의 외부 효과는 직원 연락과 앱 안 게시로 한정, 지출 도구는 만들지 않고 등록부의 '지출' 칸만 남깁니다.
- 지시문은 xfail 시험이 `test/e2e`에 있다고 했으나 실제 위치는 `test/harness/test_work_engine_context_gaps.py:204-228`입니다(확인).

## 2. 에이전트에 바인딩되는 도구 (HEAD 실측)

### 2.1 실측 방법과 결과 (확인)
운영 조립 함수를 그대로 부르되 모델과 저장소만 대역으로 바꿔 컴파일된 그래프의 `tools` 노드(`graph.nodes[...].bound.tools_by_name`)를 읽었습니다. 운영 조립을 쓴 부분은 `build_agent_kernel_tools(lambda: None)`(PG 없이 호출 가능, 기존 시험 `test_kernel_tools_are_bound.py:329-348`이 같은 방식), `build_container`, `build_patrol_agent`, `build_concierge_agent`입니다. 지시문이 매핑된 capability는 `exe01`, `mon03` 두 개뿐이고(`mapped_capabilities()`), 집행 capability는 `exe01`뿐입니다(`instructions.py:193`).

| 조립 | 바인딩된 도구(전수) | 개수 |
|---|---|---|
| exe01 concierge (`apps.py:117`) | agent_execute, check_manual_submission, draft, emit_signal, retrieve_case_history, retrieve_criteria, retrieve_external_notice, retrieve_owner_operations, retrieve_store_profile, 내장 9종(ls, read_file, write_file, edit_file, delete, glob, grep, execute, task) | 18 |
| mon03 patrol (`apps.py:84`) | okf_search, draft_grant_match, draft, emit_signal, retrieve_* 5종, 내장 9종 | 18 |
| searcher 하위 에이전트 | web_search(Tavily 키가 있을 때만, `runtime.py:2693-2730`) + 내장 일부 | 추정 |
| analyst 하위 에이전트 | retrieve_* 5종 (`runtime.py` build_agent_subagents) | 5 |
| MON-03 dossier (`dossier_graph_seam.py:243`) | 없음(`tools=[]`) | 0 |
| 매니저 intake/plan/round/reassess (`manager_intelligence.py:230`) | reassess만 `ManagerReassessToolMiddleware`로 `manager_*` 읽기 도구를 받음 | R0 읽기 3종과 R2 계산 1종 |

주의: 커널 도구는 `ToolExecutionRegistry.supported_tools`에 있는 것만 광고됩니다. 그래서 카탈로그가 선언한 `notify_in_app`은 exe01에도 바인딩되지 않았습니다(실측). 선언과 바인딩이 다릅니다.

### 2.2 도구별 외부 효과와 현재 승인 강제 (확인)

| 도구 | 만드는 곳(파일:줄) | 실제 효과 | 현재 승인 강제 |
|---|---|---|---|
| `retrieve_*` 5종 | `tools/retrieval.py:96`, `container.py:236` | 없음(읽기) | 없음(불필요). `TOOL_SPECS` read/R0 |
| `draft` | `tools/draft.py:21`, `apps.py:76,81` | 없음(문자열 반환) | 없음. domain/R1 |
| `emit_signal` | `tools/signal.py:93`, `container.py:237` | 점주 대상 앱 안 알림. 채널이 `app`이 아니거나 인앱 전달이 실패, 거부, 수신거부이면 `OutboxService.enqueue`로 승인 행 없이 outbox 적재(`notifier_seam.py:116-150`, `drivers/notify.py:134-141`) | `ReviewGate`(근거, 중복, 시점 검토). 승인 기록 없음. `policy_hook.py:366-369`가 이중 승인을 일부러 안 건다고 명시 |
| `agent_execute` | `tools/execute.py:45`, concierge만(`apps.py:81`) | 자유 텍스트 집행(게시, 직원 전달). `ApprovalBoundExecutor`는 효과를 내지 않고 승인 행만 만듦(`executor_seam.py:125`) | HITL(`apps.py:64-71,133`) + 승인 행 stage(`tick_driver.py:231`) + 승인 시 outbox 적재(`approval_reader.py:853`) |
| `web_search` | `tools/search.py:35`, searcher 한정 | 쿼리 외부 송신(읽기, 데이터 유출 경로) | 마스킹, 예산, 출처등급 middleware. 승인 아님 |
| `check_manual_submission`, `okf_search` | `tools/kernel.py:68` 스텁 + `kernel_tools.py` | 없음(읽기) | 게이트웨이 EXECUTE_SYNC |
| `draft_grant_match` | 같음 | `grant_applications`에 status='draft' 행 저장(`tool_execution.py:539-628`). 내부 되돌릴 수 있는 초안 | 게이트웨이 domain/R2 EXECUTE_SYNC |
| 내장 `ls, read_file, glob, grep` | `create_deep_agent` 자동(`deepagents/graph.py:291-299`) | 없음(읽기) | 없음 |
| 내장 `write_file, edit_file, delete` | 같음 | 에이전트 저장소 쓰기만. `/ledger/`, `/shared/` 쓰기는 deny(`persistence/backend.py:53-56`) | `FilesystemPermission` |
| 내장 `execute` | 같음 | 셸 실행. 기본 백엔드 `StateBackend`가 샌드박스가 아니라 실행 불가(`composite.py:749-808`)이고 요청 시점에 모델 목록에서도 빠짐(`filesystem.py:2698-2711`) | 백엔드 능력 부재가 유일한 방어. 우리 코드에는 등록도 차단도 없음 |
| 내장 `task` | 같음 | 하위 에이전트 호출 | 4.7(general-purpose 끄기), 4.12가 맡음 |

### 2.3 `TOOL_SPECS` 36개의 현재 결정 종류 (확인, 실행 출력)
`policy_hook.py:294-394`의 표가 36개입니다(문서 곳곳의 "31개"는 낡은 숫자). `_decide_kind`(`policy_hook.py:765-775`)는 category와 tier로만 결정합니다.
- 읽기, 계산(EXECUTE_SYNC, 효과 없음 후보): okf_search, okf_view, state_query, manager_schedule_context, manager_margin_evidence, manager_grant_context, manager_margin_compute, session_search, grant_api_fetch, web_search, check_manual_submission, review_labor_calculation, schedule_validate, retrieve_* 5종, draft, mcp_search, propose_schedule, draft_grant_match.
- 승인 종류를 받는 것(STAGE_AND_INTERRUPT): schedule_draft_generate, propose_manual, propose_x. (ENQUEUE_OUTBOX_AFTER_APPROVAL): schedule_confirm, schedule_vacancy_inquire, commit_grant, notify_send, notify_send_staff, sandbox_execute, agent_execute.
- 효과가 있어 보이는데 동기 실행인 칸(notify R2 → EXECUTE_SYNC): emit_signal, notify_in_app, notify_attendance, mcp_notify. 앞의 셋은 점주 또는 매장 관리자 대상 앱 안 알림이고(`tool_execution.py:754-808`은 `_ADMIN_ROLES` 대상), mcp_notify는 외부 MCP 서버로 나가는 통지입니다.
- 표에서 '외부 효과 종류'를 직접 나타내는 필드는 없습니다.

## 3. 현재 승인 강제 위치 (확인)
1. 커널 도구 경로 `KernelToolMiddleware._handle`(`middleware/kernel_tools.py:104-123`): 게이트웨이 결정이 `STAGE_AND_INTERRUPT` 또는 `ENQUEUE_OUTBOX_AFTER_APPROVAL`이면 "승인 요청이 검토함으로 갑니다"(`:43-46`)라고만 답하고 아무것도 만들지 않습니다. `git grep STAGE_AND_INTERRUPT -- src`로 이 결정을 소비해 승인 행을 만드는 곳을 찾았으나 없었습니다(소비처는 거절 분기인 `authorized_dispatcher.py:213`, `tool_execution.py:240`뿐). 즉 R2 propose, R3 commit, R3 notify 커널 도구를 모델이 부르면 승인 행도 outbox 행도 생기지 않는데 모델에게는 검토함으로 갔다고 말합니다. 지금은 효과 커널 도구가 도달하지 않아(위 2.1) 사고가 없습니다. 기존 시험 `test_kernel_tools_are_bound.py:198-211`이 '승인 대기를 성공으로 말하지 않는다'만 확인하고 승인 행 생성은 재지 않습니다.
2. 집행 경로는 `agent_execute` 한 곳에만 실제 사슬이 있습니다: HITL 인터럽트(`apps.py:64-71`) → `AgentGraphDriver._stage_pending`(`tick_driver.py:231-258`) → `ApprovalBoundExecutor.stage` → 점주 승인 → `approval_reader.py:853`이 승인 CAS와 outbox INSERT를 한 트랜잭션으로 처리(봉투 필드 `payload_ref`, `outbox_job_type`, `outbox_idempotency_key`는 승인 행의 불변 값, `:753-756`) → 재개한 도구가 outbox 참조를 조회만 함(`executor_seam.py`). 요청자는 승인자가 될 수 없음(`approval_reader.py:744`). 제약 둘: 승인 도구 이름이 `EXECUTE_TOOL` 하나로 고정(`tick_driver.py:292`)이고, run당 승인이 1건입니다(`tick_driver.py:244`, 2건 이상이면 `multiple_requests`로 실패).
3. 앱 안 알림 경로: `emit_signal`은 `ReviewGate`가 게이트하고 승인 행은 만들지 않습니다. 인앱이 거부, 실패, 수신거부(`skipped_opt_out`)이면 승인 행 없는 outbox 행이 생깁니다. 이 갈래의 도착지가 없다는 점과 운영이 `channel="app"` 기본값에만 기대고 있다는 점은 이미 `test/unit/agents/test_agent_notify_channel_binding.py`(머리말)가 등재했습니다.
4. 업무 엔진 `_act`(`work_engine.py:444-470`): `decision == ENQUEUE_OUTBOX_AFTER_APPROVAL`이고 `approval_ref`가 있을 때만 `outbox.enqueue(job, key)`. 운영 바인딩은 `ActionBinding(notify_in_app, category notify, R2)`(`runtime.py:2480-2486`)인데 notify R2는 `EXECUTE_SYNC`로 결정되므로(`policy_hook.py:773-774`), 승인 참조가 있어도 `_act`의 첫 조건(`decision != ENQUEUE_OUTBOX_AFTER_APPROVAL`)에서 먼저 막힙니다. 즉 운영에서 enqueue에는 두 겹으로 닿지 않습니다(추정: 설계 의도가 R3 바인딩이었다면 이 R2 바인딩이 별도 불일치).
5. 정책 계층 `StaticToolPolicyGateway`(`policy_hook.py:450`)는 허용목록, 티어 일치, 그래프 핀(R2 이상), 스키마, 쿼터, 서명 영수증, `required_approval_role`을 강제합니다. 승인 행의 존재를 확인하는 코드는 게이트웨이에 없고 승인 사슬이 따로 소유합니다.
6. 하위 에이전트 봉인 `seal_subagent`(`subagent_authority.py:71`)의 이름 차단 `EFFECT_BEARING_TOOLS = {agent_execute, emit_signal, notify_send, commit_grant}`(`:48`)은 손으로 적은 4개 이름 목록입니다. 4.12와 겹치는 A6의 첫 소비자 후보입니다.
7. DB: `outbox.approval_request_id`는 NULL을 허용합니다(`0003_durable.sql:67`). 효과가 있는 job_type에 승인 행을 강제하는 제약은 마이그레이션에서 찾지 못했습니다(`approval_request_id`와 CHECK 검색 결과 없음). 즉 DB 수준에서는 승인 없는 발송 행을 막지 않고, 막는 것은 코드 경로뿐입니다.

## 4. 기존 위험 등급 표의 재사용 가능성 (판단)
- `ActionRiskTier`(R0~R4, `ports/runtime_control.py:16-21`)와 `ToolSpec`(`ports/tool_execution.py:15-26`)은 재사용할 수 있는 기반입니다. `TOOL_SPECS`는 이미 "canonical server registry"이고(`policy_hook.py:397-431`), 게이트웨이와 `bind_executables`(`:420`), 하위 에이전트 봉인이 모두 읽습니다.
- 그대로는 등록부가 못 됩니다. 이유 셋: (1) 효과 종류 필드가 없습니다. category와 tier 조합은 종류를 구분하지 못합니다(commit 하나에 schedule_confirm=게시, commit_grant=제출, agent_execute=자유 텍스트, sandbox_execute=코드 실행이 섞임). (2) 이름이 없는 도구가 있습니다(deepagents 내장 9종). (3) 동기 실행 칸에 효과가 있는 도구 4개가 있어 규칙 '효과가 있으면 승인 없이 실행되지 않는다'와 충돌합니다.
- 권고: `ToolSpec`에 효과 필드를 필수로 추가하는 방식이 가장 적게 새 개념을 만듭니다. 기본값을 두면 '조용한 기본값' 문제(이 레포가 여러 번 겪은 유형)가 되므로 필드는 기본값 없이 필수로 하고, 생성하는 `_tool_spec` 도우미(`policy_hook.py:264`)가 인자로 강제합니다. 생성자 호출 지점은 src 2곳(`policy_hook.py:274`, `mcp/secure_runtime.py:751`)과 시험 5곳(`test/unit/kernel/test_tool_policy_enforcement.py:126,265`, `test/unit/mcp/test_integration.py:26`, `test/unit/policy/test_postgres_policy_provider.py:19`, `test/unit/test_composition.py:523`)입니다.
- MCP에는 이미 비슷한 어휘가 있습니다. `MCPToolPin.side_effects: none|reversible`(`secure_runtime.py:167,243-262`)이며 notify 범주는 반드시 reversible, reversible은 R2 idempotent domain/notify만 허용합니다. 이 도구들은 동기 실행입니다. A6의 4종 어휘와 직접 대응되지 않으므로 pin 변환 규칙(notify → 발송)이 필요합니다.
- 프레임워크 내장 도구(9종)는 `TOOL_SPECS`에 넣을 수 없습니다(게이트웨이 경로를 타지 않고 스키마 해시가 없음). 별도의 작은 표가 필요합니다(권고 위치는 `src/infrastructure/agents/` 아래).

## 5. 4.14 / D-55: Outbox 시그니처 차이 (확인)
### 5.1 무엇이 다른가
- 포트 `Outbox.enqueue(self, job: SideEffectJob, idempotency_key: str) -> None`(`ports/tool_execution.py:149-153`). 소비자는 `work_engine.py:468` 한 곳, 주입 인자 `build_work_engine(outbox: Outbox)`(`:282`), `build_product_work_engine(outbox: Any)`(`work_engine_cutover.py:81`, Any라 mypy가 못 잡음).
- 운영 `OutboxService.enqueue(self, *, idempotency_key, job_type, payload_ref, scope, run_id=None) -> str | None`(`outbox/worker.py:194-215`). `approval_request_id` 열 없이 INSERT합니다. 같은 서비스 인스턴스가 업무 엔진 공급자(`runtime.py:2422`)와 알림 접합부(`parts.py:2871`)에 꽂힙니다.
- 이름이 같은 호출이 둘입니다. 알림 접합부는 운영 시그니처로 부르고(`notifier_seam.py:144`) 업무 엔진은 포트 시그니처로 부릅니다(`work_engine.py:468`). 포트를 운영 시그니처에 맞춘다 해도 `scope`(포트에는 없음)를 누가 주는지가 남습니다.
- 시험 `test/harness/test_work_engine_context_gaps.py:204-228`(`a4c4926e`)이 `TypeError: OutboxService.enqueue() takes 1 positional argument but 3 were given`을 `xfail(strict=True, raises=TypeError)`로 고정했습니다. 양성 대조 `:190-201`은 포트 모양 대역으로 같은 조립이 act까지 가는 것을 확인합니다. 등재는 `test_declared_surface_has_a_runtime_path.py:237-268`(`_PORTS_WITHOUT_AN_ADAPTER`의 `Outbox`, `PolicyProviderPort`)과 `:320`(`_PORTS_NEEDING_A_TYPE_CHECKED_PROOF = {"Outbox"}`)입니다. 사유 문장의 파일 존재를 `:599-625`가 검사하고, `:613-614`가 두 항목을 키로 직접 읽습니다. 따라서 항목을 지우면 이 두 줄도 함께 고쳐야 합니다.

### 5.2 맞추는 방법 세 가지
승인 뒤 outbox 행의 정본 생성 지점은 점주 승인 트랜잭션입니다. `approval_reader.py:848-880`이 승인 행에 얼려 둔 `payload_ref`, `outbox_job_type`, `outbox_idempotency_key`로 outbox를 만들고, 에이전트 도구는 그 행을 조회만 합니다(`executor_seam.py` 머리말과 `PostgresApprovalOutboxRef` 머리말 `approval_reader.py:111-122`가 "에이전트 경로에 enqueue 권한을 주면 에이전트가 자기 행동을 승인하는 구멍이 된다"고 적음). 이 전제로 보면:

| 안 | 내용 | 평가 |
|---|---|---|
| 1. 포트를 운영에 맞춤 | 포트를 키워드 전용 `(idempotency_key, job_type, payload_ref, scope, run_id)`로 바꿈 | 위험. 엔진이 만드는 job은 `payload_ref=work:{template}:{version}`, 키는 `identity.idempotency_key`라 승인 행에 얼린 값과 다릅니다. 승인 시점에 이미 outbox 행이 있으므로 같은 효과의 행이 두 개(다른 키)가 되어 이중 발송 위험(추정, 승인 행을 엔진 경로가 만드는 곳이 아직 없어 실측 불가) |
| 2. 어댑터를 둠 | `ApprovedJobOutbox(service, scope)`가 `enqueue(job, key)`를 받아 `service`에 위임. 승인 행의 봉투를 읽어 INSERT | 어댑터가 승인 봉투를 읽어 쓰려면 사실상 `approve_and_enqueue` 일부를 재구현합니다. 에이전트 도달 가능한 outbox 쓰기 경로가 남는 것도 A6 취지와 어긋납니다 |
| 3. 포트를 읽기 전용으로 바꿈(권고) | `Outbox.enqueue`를 없애고 `ApprovedEffectRef.ref_for(run_id, scope) -> str | None`(승인에 결속된 outbox job id 조회)로 대체. `_act`는 enqueue 대신 그 참조를 `effects`에 기록하고, 승인됐는데 참조가 없으면 `ApprovalSettlementBroken`(`executor_seam.py`)과 같은 방식으로 실패 | 이미 있는 읽기 구현 `OutboxService.approval_outbox_ref(run_id, scope)`(`worker.py:217-232`, src 호출처 0, 시험 0)와 `PostgresApprovalOutboxRef`(`approval_reader.py:111`)를 재사용합니다. 포트 이름과 시그니처가 운영 구현과 일치하고, 에이전트가 outbox를 쓰지 못한다는 A6의 구조적 보증이 됩니다 |

### 5.3 3안을 택할 때 영향받는 곳 (확인)
- 소스: `ports/tool_execution.py:94-107`(SideEffectJob), `:149-153`(Outbox 교체), `ports/__init__.py:200,349`(재수출), `domain/services/async_handoff.py:66-100`(`build_side_effect_job`, 이후 src 소비자 0이 되어 삭제 또는 보존 판단 필요), `agents/work_engine.py:49,56,282,444-470`, `agents/work_engine_cutover.py:81,93`, `composition/runtime.py:2422,2478,2503`(컨텍스트의 `approval_ref`와 함께 읽기 참조 공급). `PostgresRunApprovalRef`(`parts.py:2797`)가 이미 승인 id를 읽으므로 `approval_outbox_ref` 또는 `PostgresApprovalOutboxRef`를 이어 붙이면 됩니다.
- 시험(호출처 전수): `test/harness/test_work_engine_context_gaps.py`(xfail 해제 후 재작성), `test/harness/test_declared_surface_has_a_runtime_path.py`(`Outbox` 두 곳 삭제, `:613-614` 수정), `test/harness/test_harness_selfcheck.py:31`(이름 목록), `test/security/test_work_engine_authority.py:143-244`(`_Outbox` 대역과 `test_no_outbox_row_without_an_approval`, `test_outbox_row_appears_once_a_human_approved`), `test/security/test_work_engine_checkpoint_safety.py`, `test/e2e/test_work_engine_live.py`, `test_work_engine_three_patterns.py`, `test_work_engine_unevaluated_gates.py`(`build_work_engine(... outbox=...)` 호출), `test/integration/test_async_identity_handoff.py`와 `test/unit/domain/test_runtime_contracts.py:37,418,735,814-818`(SideEffectJob 계약), `test/fakes.py:243`(FakeOutbox).
- `OutboxService.enqueue`는 알림 접합부가 계속 씁니다(`notifier_seam.py:144`). 그 승인 없는 적재는 U8 등재(`test_agent_notify_channel_binding.py`)가 이미 소유합니다.

## 6. 4.14 / PolicyProviderPort (확인)
- 포트 `PolicyProviderPort.snapshot_for(self, identity: RuntimeIdentity) -> PolicySnapshot`(`ports/state_runtime.py:178-182`). 운영 `PostgresPolicyProvider`(`policy/postgres_policy_provider.py:88`)에는 `snapshot_for(identity, *, capability)`(`:114`), `platform_snapshot_for(identity, *, purpose)`(`:124`), `snapshot_from_cursor(cur, identity, *, capability, feature_id, observe_now)`(`:135`), `platform_snapshot_from_cursor`가 있습니다.
- 소비자는 전부 `Any` 타입입니다: `kernel/capability_sensors.py:183,195-197`(`snapshot_for(identity, capability=...)`), `runtime/run_factory.py:144-149,455,459,638`(`snapshot_from_cursor`), `evaluation/tenant_runtime.py:48`(전달만), `composition/runtime.py:149`(`platform_snapshot_for`), `persistence/manager_decision_repository.py:55`(구체 클래스 import). `src/`에서 이 포트를 타입으로 받는 곳은 없습니다. `ports/sense.py:46`은 docstring에서만 언급합니다.
- 포트 시그니처를 만족하는 구현은 시험 대역 `test/support/static_policy_provider.py`의 `StaticPolicyProvider.snapshot_for(identity)` 하나이고 시험 13개 파일이 씁니다(`test_agent_recovery_pg.py` 등).
- 제약: 제품 SPEC `docs/specs/내가게매니저_제품SPEC_v1.0.md:455`가 "runtime 계약은 `PolicyProviderPort` 하나로 고정한다(MUST)"고 적습니다. 문서 위계상 SPEC이 이기므로(`AGENTS.md` 충돌 위계) 포트를 지우려면 SPEC 개정 문단이 필요합니다. `PLAN_27`에도 포트 정의가 있습니다(`:177`, `:756`, `:860`, `:1262`, `:1307`).
- 선택지:
  - 고침(권고): 포트를 `snapshot_for(self, identity, *, capability: str) -> PolicySnapshot`로 맞추고, 시험 대역을 `capability: str | None = None`을 받게 확장(포트 호환 유지, 13개 시험 파일 호출은 그대로), `capability_sensors.py:183`의 `policy_provider: Any | None`을 `PolicyProviderPort | None`으로 타입 지정, 적합 확인을 `if TYPE_CHECKING:` 함수로 `PostgresPolicyProvider` 옆에 둡니다(선례 `persistence/document_revisions.py`의 `StandardRevisionReviewPort`, 증명 스캔은 `test_declared_surface_has_a_runtime_path.py:348-381`). 커서 변형(`snapshot_from_cursor`)은 psycopg 커서가 도메인으로 새므로 포트에 넣지 않고 구체 클래스에 남겨 사유를 등재합니다. 그러면 `_PORTS_WITHOUT_AN_ADAPTER`에서 `PolicyProviderPort`가 빠지고 `_PORTS_NEEDING_A_TYPE_CHECKED_PROOF`에 올라갑니다.
  - 지움: 포트, 재수출(`ports/__init__.py:191,357`), `test_harness_selfcheck.py:35`, `sense.py:46` docstring, `_PORTS_WITHOUT_AN_ADAPTER` 항목과 `:613` 단언, SPEC `:455`와 PLAN_27 개정. 선례(`ApprovalGate`, `InquiryPort`, `Checkpointer`)와 같은 처리지만 이번에는 SPEC MUST가 걸려 있습니다.
- 권고 근거: 지우면 SPEC 개정이 따라오고, 고치면 파일 4곳(포트 1줄, 대역 1줄, 소비자 타입 1줄, 적합 확인 함수)이면 끝납니다.

## 7. 4.11 RED 센서 안
위치 제안: `test/harness/test_external_effect_registry.py`(형제 센서 `test_agent_write_openings.py`, `test_capability_tool_binding.py`가 같은 디렉터리). PG 불필요(추정 근거: `build_agent_kernel_tools(lambda: None)`와 `build_container(store=InMemoryStore())`가 기존 시험에서 PG 없이 돌고, 내가 같은 호출로 프로브를 PG 없이 실행했음. 환경변수 `TOOL_RECEIPT_KEY`만 필요).

기존 센서의 한계(확인): `test_agent_write_openings.py:49-86`은 `카탈로그 tool_names ∩ TOOL_SPECS 중 commit/notify`를 도출합니다. 그래서 (a) `emit_signal`, `draft`, `retrieve_*`처럼 카탈로그가 아니라 `Container.online_tools`로 바인딩되는 도구, (b) deepagents 내장 도구, (c) category가 domain인 `draft_grant_match`(DB 행 저장)를 보지 못합니다. 새 센서는 카탈로그가 아니라 조립된 그래프에서 도구 목록을 모읍니다.

도구 목록을 운영 조립에서 모으는 방법(확인, 프로브로 검증):
1. 지시문이 매핑된 capability마다 `ctx = SimpleNamespace(capability=cap, policy=SimpleNamespace(allowed_tools={이름: 티어 for TOOL_SPECS}), identity=None)`를 만들고 `build_agent_kernel_tools(lambda: None)(ctx, object())`로 커널 도구와 미들웨어를 받습니다.
2. `build_container(store=InMemoryStore(), kernel_tools=..., kernel_middleware=...)`로 컨테이너를 만들고, `executes(cap)`이면 `build_concierge_agent`, 아니면 `build_patrol_agent`를 가짜 모델(`bind_tools`가 self를 돌려주는 `GenericFakeChatModel`)로 만듭니다.
3. `graph.nodes`를 돌며 `node.bound.tools_by_name`의 키를 모읍니다. 이 방법이 deepagents 내장 도구까지 잡습니다(프로브 결과 18개).
4. 하위 에이전트는 `build_analyst(model, tools=container.retrieval_tools)`와 `build_web_search_tool`로 만든 searcher의 `tools`를 `seal_subagent` 통과 전후로 확인합니다.

센서 목록:
- T1 `test_every_tool_bound_to_an_assembled_agent_has_a_registered_effect`: 위 방식으로 모은 이름 집합이 등록부 이름 집합의 부분집합. 양성 대조: 집합에 `agent_execute`, `emit_signal`, `ls` 세 개가 모두 있음(내장 경로와 직접 바인딩 경로를 둘 다 지나갔음을 보증). 음성 대조: 등록부에 없는 `StructuredTool("rogue_post")`를 `kernel_tools`에 넣으면 실패함을 같은 테스트 파일에서 확인(그리고 deepagents 업그레이드로 내장 도구가 늘면 이 테스트가 빨개짐).
- T2 `test_a_tool_with_an_effect_is_never_decided_as_execute_sync`: 등록부 항목 중 효과가 '없음'이 아닌 것의 `StaticToolPolicyGateway._decide_kind(category, tier)`가 승인 종류(`STAGE_AND_INTERRUPT`, `ENQUEUE_OUTBOX_AFTER_APPROVAL`)여야 함. 현재 분류안 D-A를 쓰면 `mcp_notify`(발송, notify R2 동기)가 RED입니다. D-A에서 점주 대상 알림을 '없음'으로 정하면 `emit_signal`, `notify_in_app`, `notify_attendance`는 통과하고 `mcp_notify`만 남음.
- T3 `test_an_effect_tool_called_through_the_middleware_never_reaches_the_registry`: 효과가 있는 커널 도구마다 실제 `StaticToolPolicyGateway`와 호출을 기록하는 레지스트리로 `KernelToolMiddleware`를 구동. 단언: (a) `registry.execute` 호출 0회, (b) 응답이 '승인 대기'라고만 말하지 않고 사실을 말함(D-B 선택에 따라 '이 경로에서 실행되지 않음' 또는 승인 stage 1회). 지금은 (b)가 거짓 문구라 RED.
- T4 `test_framework_tools_are_registered_and_execute_cannot_run`: 내장 9종이 프레임워크 표에 있고, `build_backend().default`가 `SandboxBackendProtocol`이 아님(그래야 `execute`가 '없음'으로 읽힘). `HarnessProfile.excluded_tools`는 deepagents가 가시성 제어일 뿐 강제가 아니라고 적고 있으므로(`harness_profiles.py:77`) 제외했더라도 이 단언은 유지.
- T5 `test_subagents_receive_only_tools_without_an_effect`: `seal_subagent`가 등록부에서 효과가 있는 이름을 파생해 거절. `EFFECT_BEARING_TOOLS` 리터럴(`subagent_authority.py:48`)은 하한으로 남기고 파생 집합이 그것을 포함하는지 확인. 4.12와 한 쌍입니다.
- T6 `test_every_registry_row_declares_an_effect_and_spend_has_no_tool_yet`: 모든 항목이 효과 필드를 선언(기본값 없음), '지출' 값을 쓰는 도구는 0개(설계 `:68` 고정). 지출 도구가 생기면 이 테스트가 말하게 함.
- 뮤테이션 확인(기존 커밋들이 해 온 방식): (1) `agent_execute`의 효과를 '없음'으로 바꾸면 T2나 T5가 빨개지는지, (2) 새 도구를 등록 없이 바인딩하면 T1이 빨개지는지, (3) 미들웨어가 `registry.execute`를 부르게 바꾸면 T3이 빨개지는지.

4.14 쪽 시험: xfail을 풀고 `test_act_records_the_approved_job_reference_and_never_writes_the_outbox`(AST로 `work_engine.py`에 `.enqueue(` 호출이 없음을 확인하고, 읽기 참조가 있으면 `effects`에 그 참조, 승인됐으나 참조가 없으면 실패). `OutboxService.approval_outbox_ref`는 시험이 0개이므로 PG 시험 1개(`test/integration/test_approval_outbox_atomicity.py` 곁)가 필요합니다. PolicyProviderPort: 대역과 운영 구현이 포트 적합 확인을 통과(mypy)하고 `_PORTS_NEEDING_A_TYPE_CHECKED_PROOF`에 올림.

## 8. 결정이 필요한 것과 권고

- D-A. 외부 효과 분류 기준.
  - 선택지: (a) 도구가 닿는 대상 기준(점주나 점주 매장 관리자에게 보이는 앱 안 알림은 '없음', 직원이나 외부가 받는 것은 '게시'/'발송', 금전은 '지출'), (b) 채널 기준(앱 안은 전부 '게시').
  - 권고: (a). 표기 우선순위는 지출 > 발송 > 게시 > 없음, 자유 텍스트 집행 도구는 가장 넓은 값으로 등록합니다. 안 그러면 patrol(무인 배치, 승인할 사람이 없음, `apps.py:94-99`)이 알림마다 정지합니다. 적용하면: emit_signal, notify_in_app, notify_attendance, draft_grant_match, 읽기 전부 = 없음. schedule_confirm = 게시, schedule_vacancy_inquire, notify_send, notify_send_staff, commit_grant, mcp_notify = 발송, agent_execute = 발송, sandbox_execute = 발송(네트워크 허용 목록이 있으면. 없으면 없음으로 둘 수 있으나 보수적으로 발송), 지출 = 해당 도구 없음.
  - 근거: 설계 `:67`이 매니저의 외부 효과를 직원 연락과 앱 안 게시로 한정하고, A8이 "매장 내부 일(조회, 분석, 초안, 다음 확인 예약)은 항상 스스로 한다"고 적습니다. 점주에게 돌아오는 알림은 M3(변화가 있을 때 돌아옴)의 기본 출력 경로입니다.
  - 근거 한계: 설계는 A6를 "사용자 결정 불필요"로 두었지만 '앱 안 게시'의 대상 범위가 문서에 정의돼 있지 않아 기준은 사용자 확인이 안전합니다.
- D-B. `KernelToolMiddleware`의 승인 필요 응답.
  - 선택지: (1) 문구를 사실대로 고치고(실행되지 않음) 효과가 있는 커널 도구는 광고에서 제외, (2) 범용 승인 stager를 연결.
  - 권고: 4.11/4.14에서는 (1). 현재 승인 stager와 `pending_executions`가 `agent_execute` 하나와 run당 1건에 묶여 있어(`tick_driver.py:244,292`) 범용화는 매니저의 효과 도구가 확정되는 Phase 5 범위입니다. 4.14에서 하는 일은 `EXECUTE_INTERRUPT_CONFIG`(`apps.py:64-66`)를 등록부에서 파생하는 것까지(동작 동일).
- D-C. 등록부 위치.
  - 선택지: `ToolSpec` 필수 필드(권고) vs 별도 표.
  - 권고: 도메인 포트의 `ToolSpec`에 열거형 필드(효과 종류 4값)를 두고 `TOOL_SPECS`가 값을 채우며, 프레임워크 내장 도구는 `src/infrastructure/agents/` 아래 작은 표에 둡니다. 근거: 효과 종류는 승인 여부를 정하는 업무 규칙이라 도메인에 있어야 하고(클린 아키텍처 규칙), 이미 게이트웨이와 봉인이 `TOOL_SPECS`를 읽으므로 표가 두 벌이 되지 않습니다. 별도 표는 생성자 호출 7곳을 건드리지 않는 장점이 있으나 두 목록의 동기화 문제가 생깁니다.
- D-D. D-55 방향. 권고 3안(읽기 전용 참조 포트). 대안 1, 2는 5.2 표의 이유로 비권고. 3안은 `SideEffectJob`과 `build_side_effect_job`의 src 소비자를 0으로 만들므로 삭제 여부(Phase 2의 죽은 코드 정리 방식)를 같이 정해야 합니다.
- D-E. PolicyProviderPort. 권고 '고침'. SPEC MUST와 충돌하지 않는 쪽입니다.
- D-F. deepagents 내장 `execute` 처리. 권고: '없음'으로 등록하되 4.7과 같은 묶음으로 `HarnessProfile.excluded_tools`에 넣고, T4로 백엔드가 샌드박스가 아님을 고정합니다.
- D-G. 승인 없는 outbox 적재(`agent_notify`) 처리. 권고: 이번 Phase에서는 U8 등재를 유지하고 새 DB 제약은 두지 않습니다(PG 마이그레이션이 필요하고 도착지 부재라는 별도 결정에 걸림). T6 곁에 '`OutboxService.enqueue` 호출처 허용 목록 = notifier_seam 1곳' 단언만 추가할 수 있습니다.

## 9. 다른 Phase 4 항목과 겹치는 파일
| 파일 | 겹치는 항목 | 비고 |
|---|---|---|
| `src/infrastructure/agents/apps.py` | 4.2/4.7(HarnessProfile), 4.4/4.9(middleware), 4.5/4.10(DEFAULT_MAX_MODEL_CALLS), 4.11/4.14(HITL 파생) | `create_deep_agent` 호출 2곳(`:104`, `:135`)과 `online_middleware`를 모두 만짐. 같은 커밋 묶음 또는 순서 고정 필요 |
| `src/infrastructure/agents/config/container.py` | 4.9(middleware 순서), 4.11(조립 시 등록 검사) | `online_middleware`(`:97-111`)와 `build_container`(`:118`) |
| `src/infrastructure/agents/subagent_authority.py` | 4.12, 4.11(T5) | `EFFECT_BEARING_TOOLS`를 등록부 파생으로 바꿈. 4.11 다음에 4.12 |
| `src/infrastructure/composition/runtime.py` | 4.1/4.6(driver 모델 게이트웨이), 4.14(`build_work_engine_supplier` `:2395-2505`) | 서로 다른 함수. 4.14는 `:2422`, `:2478`, `:2503` 주변만 |
| `src/infrastructure/agents/middleware/kernel_tools.py` | 4.11(D-B 문구), 4.9가 새 middleware를 추가할 때 인접 | 파일 충돌 가능성 낮음 |
| `src/domain/interfaces/ports/tool_execution.py`, `ports/__init__.py` | 4.11(ToolSpec 필드), 4.14(Outbox) | 같은 파일. 4.11과 4.14를 한 묶음으로 |
| `test/harness/test_declared_surface_has_a_runtime_path.py` | 4.14(Outbox, PolicyProviderPort 두 항목) | 한 커밋에서 같이 고쳐야 함(`:613-614`가 키를 직접 읽음) |

실행 묶음 권고: (A) 4.11 등록부 + T1~T6 → 4.12(하위 에이전트 상속). (B) 4.14의 Outbox와 PolicyProviderPort는 에이전트 그래프와 독립이라 (A)와 병렬 가능하나 `ports/__init__.py`와 `tool_execution.py`를 (A)와 공유하므로 (A)의 ToolSpec 변경 뒤에 순서대로 하는 편이 충돌이 적습니다. (C) `apps.py`는 4.7, 4.9, 4.10, 4.11이 모두 만지므로 이 네 항목은 한 사람이 순서대로 하거나 파일 단위로 직렬화해야 합니다.

## 10. 확인과 추정의 구분
- 확인: 1~6절의 파일:줄 전부(직접 읽음), 바인딩 도구 18개 두 조립(프로브 실행), `TOOL_SPECS` 36개와 결정 종류(실행 출력), `outbox.approval_request_id` NULL 허용(`0003_durable.sql:67`), 승인 트랜잭션이 봉투를 승인 행에서 읽음(`approval_reader.py:753-756`), `approval_outbox_ref` src와 시험 호출처 0, SPEC `:455`의 MUST 문구.
- 추정: 새 센서가 PG 없이 돈다는 점(기존 시험과 프로브가 같은 호출을 PG 없이 실행한 것에 근거), 이중 발송 위험(승인 행을 엔진이 만드는 곳이 아직 없어 실측 불가), 업무 엔진 R2 바인딩이 설계 의도인지, searcher 하위 에이전트의 내장 도구 구성, 운영에 효과 커널 도구가 지금 도달하지 않는다는 판단(MCP, 샌드박스 런타임이 붙으면 달라짐), `propose_schedule`의 저장 여부.
