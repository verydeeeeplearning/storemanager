# PLAN_68A — 자율형 운영 매니저 계약·지속 실행 구현 계획

**Status**: Accepted

2026-10-03 · 구현 착수 · 현재 증거는 [실행 대장](../release/plan68/implementation-status.json) 참조

2026-10-07 개정 · §1.1.1~§1.1.3의 mgr01 실행 구조 조항을 [PLAN_70](PLAN_70_autonomous_manager_agent.md)이 대체한다. 개정 내용은 §1.1.1 머리의 개정 문단에 있다.

## 0. 범위와 해석

이 문서는 [제품 설계 초안](../design/autonomous-manager-v1.md)의 지속 대화, 지속 책임, 실제 다음 확인, 검토된 개선을 기존 Store OS 실행 경계에 연결하는 백엔드 작업을 정의한다. `P68-K01`~`P68-K18`이 이 문서의 소유 범위다. 아래 **신규 파일·테이블·포트·API·테스트는 모두 제안**이며 현재 존재하거나 통과했다는 뜻이 아니다. 기존 코드 경로와 신규 제안 경로를 작업마다 분리한다.

선행 규약은 `AGENTS.md`, `docs/HARNESS_PROTOCOL.md`, `docs/agents/execution-status.md`, `docs/agents/playbook-routing.md`, `docs/agents/langchain-ecosystem.md`, `TESTING.md`다. 구현 우선순위·착수는 상위 PLAN_68과 `PLAN_00`/`PLAN_25`의 등록 상태를 따른다. 본 문서는 그 포인터나 기존 SPEC를 독자적으로 바꾸지 않는다. 제품 설계가 바꾸려는 화면 진입·질의형 대화 계약은 상위 계획에서 정본 개정을 완료한 후 해당 동작을 구현한다.

LangGraph runtime·checkpoint·승인 resume, LangChain 구조화 출력 경계, 기존 DB queue·outbox·예산·RLS·감사는 재사용한다. 새로운 orchestration framework, 범용 workflow VM, 두 번째 승인 엔진을 만들지 않는다. 프레임워크 API 코드는 제시하지 않는다. 구현 때 새 API 사용이 필요하면 설치본을 `uv run --frozen --no-sync`로 확인하고 공식 라이브 문서를 대조한다. 본 계획에서는 프레임워크 버전이나 신규 API 동작을 주장하지 않는다.

직원 외부 메시지는 특정 수신자·문구·기간·후속 횟수를 포함한 승인 묶음 경계를 유지한다. 지속 책임 등록은 불특정 미래 직원 연락의 포괄 승인이 아니다. LAB-01 검수, 외부 provider·GCP 작업·실 고객 도입에 관한 기존 보류는 유지한다. 현재 설계의 개인 선호·절차 개선도 **확인 후 적용**이며 묵시적 권한 확대는 포함하지 않는다.

후속 계획 PLAN_69(SMB 업무 확장·국내 업무 패키지)는 이 문서의 책임·wakeup·승인·완료·비용 계약을 재사용하되 K01~K18의 소유 범위와 완료 조건에 포함되지 않으며, 새 scheduler, 승인 엔진, 비용 원장을 만들지 않는다.

### 0.1 현물 근거와 확인 한계

행 번호는 2026-10-03 읽기 전용 조사 기준이다. 이후 변경 시 심볼로 다시 찾는다. 코드 존재는 운영 환경 실행 증거와 구분한다.

| 근거 ID | 현재 경로:행 / 심볼 | 확인한 사실과 계획에 미치는 영향 |
|---|---|---|
| E01 | `src/infrastructure/api/assistant.py:47`, `:185` — `ConversationBody`, `AssistantService.answer` | message/screenContext 기반 단발 조회. 새 UUID request scope를 만들며 지속 대화·업무 접수 계약은 별도 연결 필요 |
| E02 | `src/domain/entities/manager_case.py:166`, `:547` — `ManagerCase`, `transition_manager_case` | 담당·기한·next_check·run/approval/outbox/receipt 참조가 존재. 완료는 CompletionContract와 증거를 요구 |
| E03 | `src/domain/services/delegation_policy.py:30` — `DelegationPolicyVersion` | 목표·임계·보고 주기·허용/금지·기간·버전 존재. 책임 객체에서 권한을 복제하지 않음 |
| E04 | `src/infrastructure/api/automation.py:324` — `_validate_shape` | schedule/event 지원, goal 거절. goal 기능이 이미 활성화됐다고 전제하지 않음 |
| E05 | `src/infrastructure/runtime/automation_scheduler.py:68` — `AutomationScheduler`; `scripts/workers/run_automation_scheduler.py:76` — `main` | 등록 cron을 분 단위로 발화. arbitrary Case의 next_check 소비와 missed-occurrence 복구를 별도 검증해야 함 |
| E06 | `src/infrastructure/runtime/run_factory.py:152` — `PostgresAgentRunFactory.create`; `src/infrastructure/kernel/run_queue.py:132` — `claim_due` | frozen run 생성·queue claim 경계 재사용 |
| E07 | `src/infrastructure/outbox/worker.py:114`, `:300` — `approve_and_enqueue`, `dispatch` | 승인/적재·dispatch·재시도 경계 재사용. 새로운 외부-effect outbox 금지 |
| E08 | `src/infrastructure/runtime/manager_case_control.py:55` — `control` | 승인·run·outbox를 조정하고 취소 확인 여부로 Case 상태 전이. 책임 중지도 이 경계에 위임 |
| E09 | `src/infrastructure/composition/runtime.py:1607` — `build_work_engine_supplier` | 게이트 평가기와 승인 행 생산자 공백을 명시. 그 공백을 새 책임 기능으로 덮거나 임의 GREEN 처리하지 않음 |
| E10 | `src/infrastructure/agents/store_seam.py:67`; `src/infrastructure/composition/runtime.py:2009`; `src/infrastructure/agents/deep_agent_jobs.py:163` | tenant store는 실재. old soft-memory sweep은 제거된 상태이며 dossier는 memory_write_policy=never. 새 학습을 기존 완성품으로 가정하지 않음 |
| E11 | `src/domain/value_objects/maturity.py:23`; `src/application/use_cases/confirm_standard.py:57` | 기준 성숙도·사람 확인·철회 재사용. 선호 확인과 차단 가능한 기준 승격을 같은 행동으로 만들지 않음 |
| E12 | `src/infrastructure/api/product_approvals.py:46`, `:74`; `src/infrastructure/composition/parts.py:310` | 기존 preview hash와 product approval service의 실제 소비자를 사용 |
| E13 | `src/infrastructure/composition/runtime.py:173`, `:194`, `:1415`, `:1956` | assistant, automation event worker, scheduler, tick 조립 위치 |
| E14 | `src/infrastructure/api/main.py:635`, `:717`, `:749` | automation, manager, assistant 라우터의 실제 등록 위치. 새 router만 작성하고 등록하지 않는 공백 방지 |
| E15 | `src/infrastructure/model/monthly_budget.py:39`, `:174`; `src/infrastructure/observability/runtime_trace.py:809` | 예산 reserve/settle와 단일 trace publisher 재사용 |

`src/` 검색에서 Case의 `next_check_at`/고객 케이스 `follow_up_at`는 저장·수정·표시를 확인했으나 임의 due를 소비해 새 run을 만드는 생산자는 발견하지 못했다. 이는 연결 공백 가설이며 운영 전체 부재의 단정은 아니다. K05 시작 때 모든 writer/consumer를 재조사하고 이미 구현된 경로가 있으면 이식 대신 접합한다.

### 0.2 작업 표

노력은 **이상적인 개발자 1인의 dev-day 대략 범위**다. RED→GREEN·국소 검증·문서 반영을 포함하되 외부 업체 선정/심사, 사람 검토 대기, 실제 배포, 고객 파일럿은 제외한다. 캘린더 일정·확정 견적·병렬 합산 가능한 기간이 아니다. 관측·보안·플래그 계약은 M0부터 설계하고 각 작업에서 계측하며 K17/K18은 M6 통합 마감이다.

| ID | Phase | Dependencies | Effort low | Effort high | 산출물 |
|---|---|---|---:|---:|---|
| P68-K01 | M0 | P68-C01, P68-C02 | 2 | 4 | 도메인·포트·상태·이벤트 계약 |
| P68-K02 | M1 | P68-K01 | 3 | 5 | 저장·RLS·migration·감사 |
| P68-K03 | M1 | P68-K02 | 3 | 5 | 지속 대화·cursor API |
| P68-K04 | M1 | P68-K01, P68-K02, P68-K03 | 5 | 8 | 의도→검토·책임·Case 접수 |
| P68-K05 | M2 | P68-K01, P68-K02, P68-K04 | 2 | 4 | 재개 약속 원장·next_check 소유권 |
| P68-K06 | M2 | P68-K05 | 4 | 7 | due 소비·claim·복구 |
| P68-K07 | M2 | P68-K05, P68-K06 | 3 | 5 | 원천 이벤트 정규화·inbox |
| P68-K08 | M2 | P68-K04, P68-K06, P68-K07 | 5 | 8 | 동시 지시·충돌·CAS |
| P68-K09 | M3 | P68-K04, P68-K08 | 3 | 5 | 승인 미리보기·실행 결속 |
| P68-K10 | M3 | P68-K05, P68-K06, P68-K09 | 4 | 6 | 중지·재개·인계 |
| P68-K11 | M3 | P68-K07, P68-K09, P68-K10 | 3 | 5 | 증거·완료 권위 투영 |
| P68-K12 | M4 | P68-K03, P68-K11 | 3 | 5 | 선제 보고 집계·인앱 게시 |
| P68-K13 | M4 | P68-K09, P68-K12 | 2 | 4 | 채널 도달·결과 추상화 |
| P68-K14 | M4 | P68-K08, P68-K11, P68-K12 | 4 | 7 | 유형별 개선 적용·철회·재검토 |
| P68-K15 | M4 | P68-K02, P68-K14 | 3 | 5 | 개인정보·보존·파기 연결 |
| P68-K16 | M5 | P68-K03, P68-K04, P68-K15 | 3 | 5 | 음성 경계·어댑터·예산 |
| P68-K17 | M6 | P68-K06, P68-K11, P68-K13, P68-K14 | 3 | 5 | 관측·예산·평가 통합 증거 |
| P68-K18 | M6 | P68-K10, P68-K15, P68-K17 | 3 | 5 | 플래그·호환·롤백 인수 |

## 1. 객체·상태·포트 계약

### 1.1 권위 분리

- `Conversation`: 사용자의 발화와 서버 응답의 지속 기록. 개인 대화 기본 비공개. 조직 역할만으로 타인의 개인 대화를 읽지 않는다.
- `Responsibility`: 여러 회차/Case를 연결하는 상위 약속. 목적·관측 범위·성공/유지 조건·기간·정책 참조·보고 규칙·중지 상태를 보유. Case 결과나 승인·외부 성공을 직접 작성하지 않는다.
- `ManagerCase`: 구체 업무·완료 조건·도메인 증거의 기존 집계. 일회성 업무는 Responsibility 없이도 존재할 수 있다.
- `IntentDraft`: 모델이 해석한 후보. 대상·날짜·불확실성·근거 발화·검토 버전이 있고 권한 효과는 없다.
- `WakeupCommitment`: 실제 재확인 약속. 등록 성공해야 사용자에게 시각을 약속할 수 있다. 업무 판단용 graph checkpoint와 별개다.
- `ImprovementProposal`: 개인 선호/가게 사실/수행 절차/권한 변경을 구분한 검토 기록. 적용과 철회는 각 정본 writer로 연결한다.
- `ProactiveReport`: 여러 Case의 의미 있는 변화를 사람에게 묶어 보여주는 결과. 생성·인앱 게시·외부 전송·읽음은 각각의 증거다.

도메인/포트는 stdlib와 `src.domain`만 사용한다. 신규 포트는 `src/domain/interfaces/ports/manager_agent.py`, `.../conversation.py`, `.../wakeup.py`, `.../improvement.py`, `.../voice.py`로 주제별 분리하고 `ports/__init__.py`에서 재수출한다. 파일명은 K01 검토에서 최소 응집도로 확정한다. repository의 pagination·CAS·tenant scope DTO, 모델 분류·음성 변환 DTO, 기존 run 생성 adapter의 결과 참조를 계약으로 정의한다. 프레임워크 graph/model/client 객체는 포트 안쪽에 넣지 않는다.

### 1.1.1 다음 행동 판단 계약 — 단순 분류·cron 이상의 최소 범위

> **2026-10-07 개정([PLAN_70](PLAN_70_autonomous_manager_agent.md)).** §1.1.1~§1.1.3의 다음 조항은 PLAN_70과 [자율형 매니저 에이전트 설계](../design/autonomous-manager-agent-design-20261007.md)로 대체한다.
>
> - 첫째, '새 `while` 실행 루프·자체 parser·두 번째 orchestrator를 만들지 않는다' 가운데 orchestrator 조항은 mgr01에 적용하지 않는다. mgr01은 레포에 이미 있는 Deep Agents 경로에서 에이전트 1개로 실행한다. 자체 `while` 루프와 자체 parser를 만들지 않는다는 조항은 그대로 유지한다.
> - 둘째, 'mgr01은 외부 효과 도구를 갖지 않으며 candidate만 저장한다'는 'mgr01은 외부 효과 도구를 갖지 않으며, 허용된 쓰기 도구(답변, 업무 초안 제안, 다음 확인 예약, 결과 기록·완료, 인계, 직원 연락 준비)만 호출한다'로 바꾼다. 직원 연락 준비 도구는 준비본과 승인 요청을 만들 뿐 발송하지 않는다.
> - 셋째, `ManagerNextAction` typed 결정값과 §1.1.3의 결정 원장(`ManagerDecisionRepository`, head CAS, dispatch 링크)은 새 구조에서 쓰지 않으며 PLAN_70 Phase 8에서 제거한다. 결정 원장이 함께 확인하던 현재 권한과 중지 상태는 도구 사전 조건과 실행 확인 middleware가 확인한다.
> - 넷째, 허용 행동의 종류(관측, 조회, 계산, 누락 입력 요청, 제안, 대기, 재확인, 인계, 근거 있는 완료)와 '모델이 인가·산술·실제 효과·완료 권위를 대체하지 않는다'는 원칙은 유지한다. 반복 제안을 보류·인계하는 규칙과 사람 지시의 충돌을 모델이 해소하지 못한다는 규칙도 유지한다.
>
> PLAN_70의 해당 Phase가 끝나기 전까지는 기존 경로가 동작하므로, 아래 본문의 현재 사실 기술은 고치지 않는다.

`ManagerNextAction`은 **신규 제안하는 typed 결정값**이다. 초기 맡김(K04)과 새 사실/재개(K08)에 같은 계약을 쓴다. 입력은 목표·완료조건 ref, 현재 Case/책임 version, 확인된 관측·출처·신선도, 직원 응답 제약, 기존 계획·실행 결과, 현재 정책, 지원 capability/tool catalog, 남은 turn/cost/time budget이다. output은 `basis_refs`, `basis_versions`, `action_kind`, `capability_ref`, `tool_name?`, typed arguments, `expected_result`, `missing_inputs`, `wait_condition?`, `next_check_candidate?`, `reason_code`, `confidence_basis`, `supersedes_plan_ref?`를 갖는다.

2026-10-04 실제 계약에서는 `capability_ref`가 producer/runtime이고 mgr01의 `business_capability_ref`는 peo01/mon02/mon03의 업무 담당이다. private draft/Case의 업무 담당과 따로 비교하되 runtime·artifact·policy·tool validation은 mgr01 producer를 따른다. legacy non-manager에는 새 필드를 생략해 immutable payload와 publication hash를 보존한다. [판단 실행·업무 담당 분리와 실제 지시](../release/plan68/manager-business-instructions-implementation-20261004.md)를 따른다. actual mgr01 run admission/producer/consumer는 아직 미완이다.

허용 action 종류는 `read`, `compute`, `request_missing_input`, `propose_action`, `wait`, `recheck`, `escalate`, `completion_candidate`로 제한한다. 마지막 값은 완료 **후보**이며 K11 CompletionContract를 대체하지 않는다. 모델의 next_check 후보도 K05 영속 예약 성공 전에는 약속이 아니다. 모델이 고른 도구 이름·인자가 해당 capability catalog와 현재 정책에 없으면 실행하지 않고 명시 거절/보류로 기록한다.

이 판단은 기존 bounded agent/work engine의 모델 경계에 연결하고 명시적 ToolStrategy 구조화 출력 계약을 따른다. 새 `while` 실행 루프·자체 parser·두 번째 orchestrator를 만들지 않는다. 기존 `build_agent_tick_driver`와 work engine의 관측/판정/route 접합 위치를 K01에서 확정하며, mon03/exe01의 기존 지시를 다른 도메인에 임의 재사용하지 않는다. 지원되지 않는 도메인은 read-only evidence/사람 인계로 남기거나 명시한 capability adapter 계약을 먼저 확장한다. 이를 generic agent가 이미 가능한 것으로 처리하지 않는다.

모델은 자료를 비교하고 가능한 다음 행동·대기·상향 보고를 제안한다. 산술은 도구가, 인가·충돌 금지·예산·실제 실행은 기존 결정론 경계가 소유한다. source 본문은 근거 데이터이고 실행 지시가 아니다. turn/cost/deadline 상한과 no_progress/oscillation 종료를 기존 RuntimeControlKnobs·budget·progress 계약에 결속한다. 다음 행동을 계속 생성하는 것 자체를 진전으로 세지 않으며 동일 basis에서 반복 제안하면 보류/인계한다. 서로 다른 업무의 우선순위 제안은 가능하지만 정당한 사람 지시의 충돌을 모델이 해소하거나 다른 업무를 조용히 취소하지 못한다.

### 1.1.2 세 업무의 실행 결속 — M0 결정안과 M1/M2 검증

**현재 사실:** `capability_catalog.py:271`의 mon02는 `decision_modes=("deterministic",)`, `tool_names=()`이며 `require_agent_run_capability`(`:374`)와 `run_factory.py:178`이 agent run 생성을 거절한다. `composition/runtime.py:1070` 부근은 준비된 결정→WorkflowBinding→등록 instruction 순으로 driver를 고르고, 등록되지 않은 instruction은 `:1090`에서 거절한다. `policy_hook.py:298/:302`의 `draft_grant_match`·`propose_schedule`도 각각 mon03·peo01에 제한된다. 이름이 있는 도구를 다른 capability가 그대로 쓸 수 있다고 가정하지 않는다.

**권고 구현 및 현재 상태(2026-10-04):** 기존 계산·집행 capability의 의미를 바꾸지 않고, 읽기·계산 도구를 사용해 다음 행동 후보를 만드는 **명시적 bounded manager capability**를 추가한다. `mgr01`은 이제 catalog·bounded 모델 후보·네 개의 실제 조회/계산 도구에 **staged 등록**됐으며 outer run은 아직 허용하지 않는다. 실제 도구 이름·scope·source·미완 instruction/producer/consumer는 [현재 실행 결속](../release/plan68/capability-routing-contract.md)을 따른다. `business_capability_ref`로 peo01/mon02/mon03를 구분하되 실제 run capability는 mgr01이다. 기존 `build_agent_tick_driver`/bounded agent의 같은 graph·checkpoint·gateway 경계를 사용하고 typed context·instruction·tool adapter를 주입한다. mgr01은 외부 효과 도구를 갖지 않으며 candidate만 저장한다. domain preparation/기존 실행 run 생성은 후보 검증 뒤 application bridge가 수행한다. 새 framework나 별도 영구 planning loop를 만들지 않는다.

| 업무 | 현재 정본 경로·한계 | 권고 graph/capability·instruction | 허용 tool 계약 제안과 실제 재사용 대상 | artifact·sensor와 인수 |
|---|---|---|---|---|
| 근무 공백 조율 | peo01은 prepared decision 경로가 확정을 소유. `composition/runtime.py:1368` `build_prepared_decision_driver`; `api/schedules.py:3692`부터 응답/철회/이의 API 존재. peo01 자유 ReAct instruction은 의도적으로 없음 | 조율 판단은 신규 mgr01 + `manager.staffing.v1` 지시 후보. 확정은 기존 peo01 preparation/hash/approval 경로로 handoff. coordinator가 확정 결정을 재판정하지 않음 | 신규 `manager_schedule_context`는 기존 일정/공백/본인 응답 read 포트의 actor-scope 좁힌 adapter. `manager_schedule_compute`는 결정론 검증 포트. 실제 `propose_schedule`는 peo01 제한 유지; mgr01의 결과 후보를 검토된 preparation 요청으로 번역. `schedule_confirm`, 직원 발신은 mgr01 toolset에서 제외 | mgr01 bundle·sensor + peo01 기존 artifact·prepared decision 결속을 각각 검증. 17~21→18~21 응답 변경에서 실제 근거·다음 행동이 달라지고 확정 hash는 기존 정본에서 생성 |
| 마진 원인 조사 | mon02는 계산 전용·도구 0·agent sensor pending. `assistant/postgres_reader.py`, `application/use_cases/answer_store_query.py`, `domain/services/margin_calc.py`, `api/finance.py`의 현재 조회·계산 경계. 관리자 수기 observation API는 자동 호출 금지 | 조사는 신규 mgr01 + `manager.margin.v1` 지시 후보. mon02 계산은 read/compute adapter 내부의 기존 결정론 함수/포트로 재사용. **mon02를 그대로 graph run으로 만들지 않음** | 신규 `manager_margin_evidence`는 기간·출처·신선도·자료 coverage를 읽음. `manager_margin_compute`는 frozen store/기간의 정본 finance 계산 projection을 반환하며 모델이 임의 입력을 재지정하지 못한다. `source_entry/write_observation` 같은 인간 기록/수정 도구는 없음. 부족 자료 요청은 candidate이며 필요한 외부 발신은 K09 뒤 | mgr01 read-model sensor가 실제 매출·원가 coverage를 검증. 근거 없는 0 마진 금지. 자료 보완 뒤 계산 도구 결과→모델 설명/다음 행동→Case evidence로 이어지는 non-fake source 검증 |
| 지원사업 관찰·자료 준비 | mon03는 bounded patrol과 async dossier lifecycle가 존재. `instructions.py`의 MON03 지시, `capability_catalog.py` mon03, `composition/runtime.py:1250` dossier worker. 수집 공백은 해당 없음이 아님 | 책임 수준 우선순위/다음 행동은 mgr01 + `manager.grants.v1` 지시 후보. 실제 공고 patrol/dossier는 기존 mon03 경로로 명시 handoff. 같은 회차에서 mgr01과 mon03가 각각 동일 공고를 수집·발송하지 않도록 ownership 고정 | 신규 `manager_grant_context`는 공고·source health·기존 match/dossier 상태 read. `draft_grant_match`는 mon03 capability에서만 사용. mgr01은 start/review candidate ref만 만들고 신청·제출·개인정보 전송 tool 없음 | mgr01 판단 bundle과 기존 mon03/dossier manifest 각각 검증. 공고 개정·중복·source 중단에서 기존 dossier available_actions와 충돌하지 않고 동일 회차 중복 child run 없음 |

위 `manager_*` 이름과 지시는 **제안**이며 등록 전 사용 금지다. M0 K01 산출물 `capability-routing-contract`에 workload→run capability→graph selector→instruction version→정확 tool schemas/risk/category→observation source→policy/artifact refs→sensor를 한 행으로 기록한다. mgr01의 feature_ids, max risk, model purpose/data class는 capability·ToolSpec 검토에서 확정한다. 권고 상한은 읽기/계산에 필요한 기존 R0~R2 이내이며 `agent_execute`, `notify_send_staff`, sandbox/MCP effect, schedule_confirm은 열지 않는다. domain preparation을 tool로 직접 노출하려면 별도 범위 검토를 거친다.

K01에서 이 권고를 채택하면 K04가 catalog/instruction/tool registry/typed schemas/ModelGateway 목적/artifact manifest·resolver/active sensor/DI **전체 producer-consumer 등록**을 같은 변경 묶음으로 구현한다. K08은 새 사실에서 같은 경로를 재사용한다. 주요 기존 접점은 `src/domain/services/capability_catalog.py`, `src/infrastructure/agents/instructions.py`, `src/infrastructure/kernel/policy_hook.py`, `src/infrastructure/kernel/capability_sensors.py`, `src/infrastructure/runtime/tool_execution.py`, `src/infrastructure/composition/runtime.py:1504` `build_agent_kernel_tools`다. 현재 graph를 수정 없이 schema 후보만으로 재사용할 수 있는지는 K01 설치본/호출 경로 조사로 판정하고 필요한 기존 graph adapter 변경을 K04 소유에 포함한다.

대안으로 각 기존 capability를 확장할 수 있지만 mon02의 deterministic 계약·peo01 확정 경로를 조용히 바꾸지 않는다. 그 대안을 선택하면 catalog·port·registry·readiness·설계·테스트 개정을 명시하고 비용을 다시 산정한다. **M0 종료 조건:** 후보 capability의 실제 admission 가능성, production builder 선택, real read adapter의 scope, artifact/sensor 공급 계획과 RED 경로가 모두 결정돼야 한다. “구현할 때 적당한 agent로 보낸다”는 미해결 상태다. 지원 안 되는 경로는 안전하게 미지원으로 표시할 수 있지만 그것을 세 업무 인수 성공으로 세지 않는다.

### 1.1.3 다음 행동 결정의 내구 소유자

`ManagerNextAction`의 정본은 trace·대화 텍스트·checkpoint가 아니라 K02/K04가 공급하는 `ManagerDecisionRepository` 포트와 **제안** `src/infrastructure/persistence/manager_decision_repository.py`다. immutable 결정 payload와 별도 head CAS·dispatch 링크를 저장한다. K04 초기 판단, K08 재판단이 같은 writer를 사용하며 K06은 검증·선택된 decision만 받아 실행 결속을 만든다.

- 결정 입력 snapshot: 목표/완료조건·subject version·관측 refs와 versions/freshness·정책/version/hash·toolset digest·model/prompt/executable digest. 원문 전체 복제 대신 정제 ref와 content hash를 보존한다.
- 결정 output: typed next action, validation result/reason, decision_id/version, supersedes_decision_id, expected result, missing input/wait 조건. 모델 원문 설명은 authority가 아니다.
- `head`의 selected decision 변경은 subject version·stop_epoch CAS와 같은 권위 경계에서 수행한다. stale/rejected 판단도 감사 ref는 남기되 실행 가능한 head에 올리지 않는다.
- 업무 접수 전 초기 계획은 `subject_kind=intent_draft`로 저장하며 dispatch 대상이 아니다. confirm transaction은 검토 hash/basis를 다시 검증해 실제 Case/책임 subject의 새 결정을 만들고 원 draft decision을 supersedes/provenance로 연결한다. 아직 생성되지 않은 업무 FK를 요구하거나 draft 만료가 실행 중 결정의 근거를 파기하지 않도록 accepted snapshot/tombstone을 유지한다.
- decision→wakeup/run/preparation 연결은 action index와 dispatch key로 유일하다. 결정 저장 후 프로세스 종료 시 **저장된 결정부터** 이어가며 불필요한 새 모델 호출이나 새 effect를 만들지 않는다. 외부/모델 호출 후 저장 전에 종료됐으면 새 attempt로 판단할 수 있으나 아직 선택된 결정·실행 링크가 없으므로 효과는 0이다.
- 재시작 reader는 selected decision과 subject의 현재 version·policy·stop epoch를 대조한다. 불일치면 stale 처리 후 재평가를 예약하고 과거 결정을 자동 재실행하지 않는다. Case canonical ref는 이 결정의 opaque ref를 가리킨다. K11 완료 권위는 그대로 유지한다.

### 1.2 상태와 전이

책임 상태 제안: `PROPOSED -> ACTIVE -> PAUSED | STOP_REQUESTED -> STOPPED | COMPLETED`. PAUSED/STOPPED에서 ACTIVE로 갈 때 새 revision과 현재 정책 검증을 요구한다. COMPLETED는 유한 책임의 명시된 종료 조건 충족일 때만 사용하고 반복 책임 한 회차 성공으로 종료하지 않는다. 관측 불가·사람 결정 대기는 별도 reason이며 기존 업무가 사라지지 않는다.

Wakeup 상태 제안: `SCHEDULED -> CLAIMED -> LINKED`, 또는 `CANCELLED | SUPERSEDED | EXPIRED | NEEDS_ATTENTION`. lease 소진 후 동일 회차 재claim을 허용한다. run_id가 이미 있으면 새 run을 만들지 않고 기존 상태를 복구한다. 실패 attempt·업무 실패·효과 UNKNOWN을 별도 필드/enum으로 유지한다.

Case의 기존 enum은 교체하지 않는다. 사용자 상태는 명시적 projection 함수로 만든다. 완료 판정은 E02의 `CompletionContract`·정규화 receipt·인간 증명 등 해당 도메인의 요건을 통과해야 한다. 모델의 “완료했습니다”, outbox enqueue, HTTP 200, 메시지 전송 수락을 업무 완료와 동치로 취급하지 않는다.

## 2. 저장 스키마 제안

### 2.1 공통 규칙과 migration 순서

조사 당시 숫자 migration의 최대는 **0138**, 파일은 `src/infrastructure/persistence/migrations/0138_return_approved_selection.sql`이다. 동시 작업으로 다음 번호가 바뀔 수 있으므로 이 문서는 새 번호를 예약하지 않는다. 구현 시작 직전 목록을 다시 읽어 번호를 배정한다. 제안 stem: `agent_conversations_responsibilities`, `agent_wakeup_commitments`, `agent_source_events_reports`, `agent_improvement_proposals`, `agent_voice_sessions_retention`. 실제 파일은 `<next>_<stem>.sql`이며 지금 만들지 않는다.

모든 tenant 자원은 `tenant_id NOT NULL`, 생성/갱신 aware timestamp, 정수 `version >= 1`을 기본으로 한다. PK/FK는 `(tenant_id, id)`를 기준으로 교차 tenant 결속을 DB에서 차단한다. 기존 테이블이 복합 UNIQUE를 제공하지 않으면 안전한 추가 migration을 먼저 만들며 앱 검사만으로 대체하지 않는다. API의 tenant_id는 본문이 아니라 검증된 identity에서 온다. raw 대화·음성을 감사 JSON이나 trace에 중복 저장하지 않는다.

| 제안 표 | 핵심 필드 | 키·FK·인덱스·제약 | 보존·감사 |
|---|---|---|---|
| `agent_conversations` | id, tenant_id, owner_actor_id, store_scope_ref, visibility=`private`, status, version, created_at, updated_at, last_sequence | PK tenant/id; owner+updated_at/id 목록 인덱스; 명시 공유 범위는 별도 membership 모델 결정 전 비활성 | 원문 보존 정책 ref, expires_at. 종료와 파기는 구분 |
| `agent_conversation_messages` | conversation_id, message_id, sequence, role, body_ref, redaction_status, client_message_id, content_hash, created_at, supersedes_message_id | FK conversation; UNIQUE tenant/conversation/sequence 및 client_message_id; 정정은 새 행. tenant/message_id UNIQUE | 정제 본문 저장소 참조. 원문 삭제 후 tombstone·업무 참조만 최소 유지 |
| `agent_message_processing` | message_id, processor_kind, schema_version, state, lease_owner/until, claim_generation, attempts, next_attempt_at, accepted_intent_ref?, result_message_ref?, error_code | FK message; UNIQUE tenant/message/processor_kind/schema_version; pending/expired lease 인덱스. 메시지 append와 동일 transaction INSERT | 업무 접수 receipt와 다름. classify/answer 처리 상태와 복구 소유. 본문은 저장하지 않음 |
| `agent_responsibilities` | id, scope/store_id, title, objective_ref, success_contract_ref, observation_scope_ref, policy_id/version/hash, state, reason_code, version, starts_at, ends_at, created_by, accepted_by, accepted_at, stop_epoch | FK 정책 tenant/id/version; index tenant/state/due projection; 기간 CHECK; ACTIVE는 승인된 맡김 revision 필수 | 원문 목표는 정제 ref. 책임 변경 이벤트 append-only |
| `agent_responsibility_cases` | responsibility_id, responsibility_revision, case_id, occurrence_key, relationship_kind, created_at | FK 책임·기존 Case; UNIQUE tenant/responsibility/case; occurrence의 Case 중복 생성 방지 UNIQUE 별도 | 링크 삭제는 tombstone, Case 이력 cascade 삭제 금지 |
| `agent_intent_drafts` | id, conversation_id, source_message_ids, intent_kind, typed_payload, target_refs, draft_version, preview_hash, ambiguity_codes, state, expires_at | 메시지/대상 FK; 외부 실행 자유 JSON 금지; 버전별 hash 불변 | 만료·접수·거절 이유. 모델 해석과 인간 결정 별도 |
| `agent_command_receipts` | idempotency_key, actor_id, operation_kind, request_hash, target_ref, expected_version, result_ref, accepted_at | UNIQUE tenant/actor/operation/idempotency_key; hash 다르면 conflict | 접수 전후 결과 보존. 로그에는 본문 없음 |
| `agent_accepted_intent_links` | command_receipt_id, conversation_id, source_message_id, intent_id, intent_version, item_index, work_kind, responsibility_id?, case_id?, accepted_at | FK command/message와 정확히 하나의 work FK; UNIQUE tenant/intent/intent_version/item_index; accepted intent snapshot ref 유지 | 임시 draft 만료와 독립. 대화 본문 파기 뒤 message tombstone·최소 업무 연결 유지. 타인 private 원문 열람 권한은 전파하지 않음 |
| `agent_action_decisions` | decision_id, subject_kind, intent_draft_id? 또는 responsibility_id? 또는 case_id?, decision_version, subject_version, input_snapshot_ref/hash, basis_refs/versions, policy_ref/hash, toolset_digest, model/prompt/executable refs, typed_action, validation_result, supersedes_decision_id?, generated_by_run_ref?, created_at | 정확히 하나 subject FK, UNIQUE tenant/subject/decision_version; 이전 결정 복합 FK; immutable payload. intent_draft subject는 dispatch 불가, confirm 때 실제 업무 subject의 새 결정으로 결속 | 생성·기각·stale 근거 최소 보존, raw chain-of-thought 저장 금지. 원문은 정제 refs |
| `agent_action_heads` | subject_kind, subject_id, selected_decision_id, head_version, subject_version, stop_epoch, updated_at | PK tenant/subject; decision FK; CAS로 현재 선택만 변경 | head 변경 audit append, 과거 결정 삭제 없음 |
| `agent_decision_dispatches` | decision_id, action_index, dispatch_key, dispatch_kind, wakeup_ref?, run_ref?, preparation_ref?, command_ref?, state, updated_at | UNIQUE tenant/decision/action_index/dispatch_kind; 각 typed target FK; payload hash 충돌 거절 | decision 저장 후 전달 중단을 복구. 일반 effect outbox를 대체하지 않음 |
| `agent_wakeup_commitments` | id, subject_kind, responsibility_id?, case_id?, subject_version, purpose, occurrence_key, due_at, trigger_kind, source_event_id?, state, lease_owner, lease_until, claim_generation, attempts, run_id?, next_attempt_at, policy_ref, stop_epoch, catchup_policy, last_error_code | exactly-one subject FK; UNIQUE tenant/subject/purpose/subject_version/occurrence_key; partial due index state/due_at; 동일 subject/purpose 활성 약속 한 개 또는 명시 회차 다중성 | 약속 변경도 append event. raw 임의 cron과 단발 due를 혼합하지 않음 |
| `agent_source_event_inbox` | source, source_event_id, source_version, event_type, payload_ref/hash, occurred_at, observed_at, tenant_id, store_id, causal_ref, schema_version, processing_state, receipt_ref | UNIQUE tenant/source/source_event_id; 다른 hash 거절; 인증된 source와 tenant 매핑 | payload 보존 기간 분리, 개인정보 최소화. 원천 변조 감사 |
| `agent_manager_events` | event_id, aggregate_kind/id/version, event_type, causation_id, correlation_ref, actor_kind/ref, evidence_refs, redacted_payload, occurred_at, schema_version | UNIQUE tenant/aggregate/id/version; causation 중복키; immutable append | 권한 있는 앱 감사에 actor 보유 가능, 외부 trace에는 actor_id 금지 |
| `agent_reports` | report_id, recipient_actor_id, store_scope_ref, report_kind, window_key, basis_case_versions, priority, body_ref/hash, state, created_at, published_at | UNIQUE tenant/recipient/report_kind/window_key/basis_digest; Case version 결속 | 새 사실이면 수정본, 기존 보고 덮어쓰기 금지 |
| `agent_report_deliveries` | report_id, channel, recipient_ref, attempt_id, idempotency_key, outbox_ref?, provider_ref?, outcome, outcome_at, read_receipt_ref?, deadline | FK report; UNIQUE channel/idempotency_key; 실제 수신자는 승인 hash에 포함 | generated/published/accepted/delivered/read/failed/unknown 증거 분리 |
| `agent_improvement_proposals` | id, kind, scope_kind/ref, source_refs, previous_version/hash, candidate_ref/hash, impact_digest, proposer, reviewer?, state, reviewed_at, applied_ref?, expires_at | kind별 typed payload schema; tenant 대상 FK; UNIQUE source pattern/version 제안 멱등 | 승인·적용·철회 별도 사건, 삭제는 active retrieval 제외 |
| `agent_improvement_impacts` | proposal_id, case_id, case_version, dependency_ref, review_state, wakeup_ref | FK proposal/Case/wakeup; UNIQUE proposal/case/version | 영향 inventory가 바뀌면 재검토. 과거 완료 재작성 금지 |
| `agent_voice_sessions` | id, actor_id, conversation_id, status, consent_ref, provider_route_ref?, budget_reservation_ref?, media_ref?, transcript_message_ref?, started_at, expires_at, purged_at | session과 responsibility 직접 수명 FK 금지; 업로드 owner/scope·최대시간/크기 | 원음 비보존 기본 후보. 실제 정책 확정 전 media persist 경로 닫음 |

### 2.2 RLS·인가·보존

1. GUC tenant/actor/role 범위를 기존 `GucTenantScope`로 공급한다. NULL·미설정 tenant, 다른 tenant FK, revoked membership, 다른 매장 범위, private 대화 타인 조회를 각각 부정 테스트한다.
2. owner/hq_admin/store_manager의 기존 업무 권한을 재사용하되 대화 열람은 해당 대화 참여자/소유자 조건을 추가한다. HQ 권한이 개인 발화 원문 전역 열람을 자동으로 열지 않는다. 직원은 자기 발화·자기 업무 응답만 접근하며 다른 직원 개인 사유는 전달하지 않는다.
3. 자율 실행은 기존 서버 소유 서비스 주체를 사용한다. 사용자 actor는 접수·승인 감사에 남기고 agent requester와 분리한다. API가 service principal을 직접 발급하거나 본문으로 선택하지 못한다.
4. migration에 app/service 역할 GRANT, RLS policy, 인덱스, immutable trigger와 기존 test fixture table inventory 반영을 포함한다. `test/conftest.py`/공용 fixture의 실제 소유 파일은 구현 때 확인한다. 관리자 연결 테스트만으로 app-role RLS 통과를 주장하지 않는다.
5. `retention_policy_ref`, `expires_at`, `legal_hold_ref`가 필요한 대상은 정본 governance 정책에서 도출한다. 보존 일수를 본 문서가 임의 확정하지 않는다. 콘텐츠·학습 retrieval·첨부·모델 입력·감사 참조의 파기 범위를 구분한다.
6. 원문 파기가 참조 검증을 깨지 않도록 tombstone을 최소 보존하고 삭제 증거를 남긴다. 활성 책임의 운영 사실까지 몰래 삭제하지 않고 영향 업무를 관측 불가/재검토로 전환한다. 중지·삭제·오프보딩의 선후를 명시한다.

## 3. API 계약 제안

아래 경로는 **모두 제안**이다. 기존 `POST /v1/assistant/conversations`와 BFF `/api/assistant/conversation` 단발 조회를 무단 교체하지 않도록 지속 API는 `/v1/manager/...`, BFF는 `/api/manager/...`로 분리하는 안이다. PLAN_68B와 같은 suffix를 사용하며 K01에서 OpenAPI 소비자를 대조하고 확정한다. 기존 `/v1/manager/cases`·승인 경로는 재사용한다.

공통 mutation: identity에서 tenant/actor/scope 산출, `Idempotency-Key` 필수, 변경은 `expected_version` 필수, 승인 관련 `preview_hash`와 대상 version 필수. 같은 키·같은 canonical request는 기존 결과 반환(상태와 Location 동일), 같은 키·다른 내용은 `409 idempotency_conflict`. stale CAS는 `409 version_conflict`와 허용 범위의 현재 version 제공. 다른 tenant/보이지 않는 자원은 기존 존재 비노출 규칙으로 404; 인증 실패 401, 이미 보이는 자원에서 권한 부족 403, 문법/입력 오류 422, 중요 대상 미확정은 200 검토 초안(실행 효과 없음), 미구성 기능 503. 예산 거절은 기존 명시적 예산 오류 계약으로 전달하고 접수 성공으로 위장하지 않는다.

신규 backend DTO 필드는 **snake_case**를 제안한다. web component의 camelCase 모델은 BFF에서 명시 변환하고 요청·응답 왕복 parity를 K01/웹 계획의 계약 테스트로 고정한다. 기존 assistant의 `screenContext` 및 기존 API alias는 호환 유지하며 일괄 rename하지 않는다. 기존 API를 재사용하는 결정·Case 제어의 본문도 정본 계약을 그대로 따른다.

| Method / proposed path | Body/query와 응답 | Status / CAS | 인가·효과 |
|---|---|---|---|
| POST `/v1/manager/conversations` | title?, allowed store candidate refs; conversation id/version | 201, replay 201 | 현재 멤버십 범위 내 private 생성 |
| GET `/v1/manager/conversations` | signed opaque cursor, limit; items/next_cursor | 200 | 소유 대화만. cursor에 tenant/actor/filter digest 결속 |
| GET `/v1/manager/conversations/{id}/messages` | before/after cursor 중 하나, limit; immutable sequence 순서 | 200; 잘못된 cursor 422 | 매 요청 현재 인가. offset pagination 금지 |
| POST `/v1/manager/conversations/{id}/messages` | client_message_id, message 또는 consented transcript_ref, expected_version, explicit_target_refs? | 201 accepted message + processing status; replay same | 영속 저장 이후 접수. 업무 실행은 별도 의도 검토 단계 |
| POST `/v1/manager/intents/{id}/confirm` | draft_version, preview_hash, expected_version, resolved_target_refs | 202 command receipt + responsibility/case refs | 중요한 미확정 값이면 접수 거절. 질문은 책임 생성 0 |
| GET `/v1/manager/responsibilities[/{id}]` | current snapshot, linked Cases, registered next_check, policy summary | 200 | 접근 가능한 매장과 책임만 |
| POST `/v1/manager/responsibilities/{id}/revisions` | expected_version, typed change, change_reason_ref | 201 proposed revision | 정책 확대는 별도 정책 검토로 분기. 즉시 실행 변경 아님 |
| POST `/v1/manager/responsibilities/{id}/commands` | command=`activate|pause|stop|resume`, revision, expected_version, preview_hash, scope, policy refs?, reason_ref | 202 processing / 200 settled replay | activate는 예약 성공 필요; stop은 영향 Case 포함; resume은 현재 정책 재검증 |
| POST `/v1/manager/cases/{id}/takeover` | 기존 mutation 계약 재사용 | 기존 상태/응답 유지 | 신규 중복 endpoint를 만들지 않음; 사람 인수 ack 필요 시 별도 제안 |
| GET `/v1/manager/decisions/{id}/preview` | 기존 승인 service를 사용하는 읽기 projection | 200 exact hash/version/recipients/content/expiry | 원문·수신 범위 보이는 권한자만 |
| POST `/v1/manager/decisions/{id}/decision` | 기존 approval id, decision, preview_hash, expected_version | 기존 승인 결과/202 resume pending | 새 승인 service가 아니라 기존 승인 API facade 후보. 웹은 기존 `/api/approvals` 재사용 우선 |
| GET `/v1/manager/reports` | cursor, scope; generated/published/delivery/read states | 200 | recipient+scope 인가 |
| POST `/v1/manager/reports/{id}/acknowledgements` | report_version, acknowledgement_kind=`read`, client_observed_at | 201/동일 replay | 본인 확인만 기록. 게시·화면 mount로 자동 대체 금지 |
| POST `/v1/manager/learning-proposals/{id}/{apply|reject|revoke}` | expected_version, preview_hash, impact_digest, reason_ref | 202 accepted; applied ref는 완료 후 | kind별 역할·권한. 권한 변경은 기존 policy writer로 분기 |
| POST `/v1/manager/voice/sessions` | conversation_id, consent_ref, requested mode, max_duration | 201 bounded session 또는 503 unconfigured | provider 미정이면 실제 오디오 처리 불가를 명시 |
| POST `/v1/manager/voice/transcriptions` | session_id, final chunk sequence/hash 또는 uploaded_ref, expected_version | 202 transcript pending | transcript 생성은 자동 업무 접수/승인이 아님 |
| POST `/v1/manager/voice/sessions/{id}/cancel` | expected_version | 200/202 purge pending | 이미 접수된 업무는 취소하지 않음 |

이벤트 인입은 인증된 내부 source adapter가 소유한다. 웹 클라이언트에 일반 event inject API를 열지 않는다. external webhook의 인증·tenant 매핑·replay 정책을 기존 connector에 유지하고 K07이 normalized event만 받는다.

Cursor는 정렬 키 `(sequence, message_id)` 또는 `(updated_at, id)`와 filter/scope digest, snapshot high-watermark를 결속한다. 새 메시지 추가와 과거 읽기 경합 시 중복/누락 없이 이어지고 권한 철회 후 cursor가 데이터를 계속 열지 않는다. 읽음 표시는 사용자 실제 ACK API가 성공했을 때만 기록하며 화면 mount나 앱 게시로 추정하지 않는다.

## 4. 이벤트·트랜잭션·장애 계약

### 4.1 이벤트 공통 envelope

`event_id`, `tenant_id`, `store_id?`, `source`, `source_event_id`, `schema_version`, `event_type`, `aggregate_ref/version`, `causation_id`, `correlation_ref`, `occurred_at`, `observed_at`, `payload_ref/hash`, `actor_kind/ref`, `policy_ref?`, `evidence_refs`를 갖는다. actor_ref는 내부 권한 감사용이며 trace export 제외다. 장치 시각으로 실행 순서를 결정하지 않는다. 업무 version과 원천 causal/version으로 stale 여부를 판정한다.

제안 이벤트: `responsibility.accepted/revised/stop_requested/stopped/resumed`, `wakeup.scheduled/claimed/run_linked/attention_required`, `source.fact_changed/reply_received`, `decision.accepted/expired/superseded`, `effect.outcome_unknown/reconciled`, `case.reassessment_requested`, `report.prepared/published/delivery_changed`, `improvement.applied/revoked`, `voice.transcript_ready`. 기존 도메인 사건이 있으면 새 이름으로 복제 발행하지 말고 normalized mapping을 만든다.

### 4.2 접수와 due 전달

메시지 저장와 의도 접수는 두 사건이다. 메시지를 받았다는 201이 업무를 맡았다는 성공이 되지 않도록 아래 앞 단계를 추가한다. 처리 중인 발화도 조회 가능해야 하며 처리 실패를 빈 대화로 숨기지 않는다.

```text
POST conversation message
  -> DB transaction M
       client_message_id/hash 검증
       message + agent_message_processing(PENDING) + audit 저장
     COMMIT
  -> 201 message accepted, intent_processing=pending (업무 접수 아님)

message processor (동기 빠른 경로와 복구 worker가 같은 receipt를 사용)
  -> 짧은 transaction: processing claim + lease/generation
  -> 현재 대화/매장 인가 재검증, 모델 분류/답변/초기계획은 transaction 밖
  -> transaction I: generation/CAS 검증
       intent draft/answer message/초기 decision 저장 + processing DONE
     COMMIT
  -> GET messages로 실제 검토 카드/답변 및 상태 복구

HTTP 의도 확인
  -> 현재 identity + preview/CAS 검증
  -> DB transaction A
       command_receipt unique key 검사
       책임 revision 또는 기존 Case에 연결
       agent_accepted_intent_links를 item별로 저장
       검증된 selected decision/head + 필요한 dispatch receipt 저장
       필요한 wakeup + audit event 저장
       내구 실행 전달 레코드 저장
     COMMIT
  -> accepted + 실제 등록된 다음 확인 반환

due worker
  -> 짧은 transaction B: due row claim, lease + generation CAS
  -> 현재 stop_epoch/정책/권한/신선도 검증
  -> 기존 run factory에 stable occurrence idempotency key 전달
  -> transaction C: claim generation 재검사, run_id 결속, LINKED + audit
  -> 기존 run queue/tick 실행
```

run factory가 독립 transaction을 소유하므로 B/C 사이를 가짜 단일 transaction이라고 부르지 않는다. durable wakeup + stable key로 보상 가능한 전달을 구현한다. run 생성 후 C 전에 죽어도 같은 key로 같은 run을 회수한다. lease가 바뀐 오래된 worker는 C를 갱신할 수 없다. stop과 run 생성이 경합하면 run 생성/claim/dispatch 각 경계에서 stop_epoch 검증 또는 즉시 기존 cancel 경로에 결속한다. 새 run이 생겼다는 이유만으로 새 효과가 허용되지 않는다.

message processor의 제안 소유자는 `src/application/use_cases/process_manager_message.py`, `src/infrastructure/runtime/manager_message_worker.py`, `src/infrastructure/persistence/message_processing_repository.py`다. `composition/runtime.py`의 대화 service builder와 신규 복구 worker builder가 같은 포트·receipt를 사용하며 `scripts/workers/run_manager_messages.py`는 제안 진입점이다. 새 외부 효과 queue가 아니라 **영속 메시지의 내부 분류/검토 생성 소비자**다. K02가 schema, K03이 append producer, K04가 소비자·모델 adapter·retry를 소유한다. 환경에 소비자를 조립할 수 없으면 writable manager conversation을 실제 사용자에게 enable하지 않는다.

이는 **실사용 활성화 공동 gate**이며 K03의 개발 완료선행에 K04를 추가한다는 뜻이 아니다. K03은 durable enqueue·pagination·RLS와 명시된 stub/controlled processor 계약으로 국소 인수할 수 있고 그 증거는 producer 계약 증거로만 기록한다. K04 이후 실제 processor·복구·bounded 판단을 연결한 인수를 통과해야 사용자 입력을 받는다. stub 성공을 실제 답변 처리로 표시하거나 무한 pending 대화를 사용자에게 열지 않는다.

processing key는 `(tenant_id,message_id,processor_kind,schema_version)`으로 고정한다. 메시지 commit 후 응답 유실·worker kill은 같은 receipt로 복구, 모델 응답 저장 전 kill은 무효 attempt 뒤 재시도, 결과 commit 후 ACK 유실은 기존 intent/answer 반환이다. stale worker는 generation 불일치로 저장하지 못한다. MAX attempts/권한 철회/소스 파기는 `NEEDS_ATTENTION` 또는 명시 terminal reason으로 남기고 pending 무한 유지 금지. accepted intent 링크는 draft TTL과 독립하여 재방문 시 같은 업무를 찾을 수 있게 한다.

### 4.3 승인·정정·보고

```text
결정 미리보기(대상·문구·기한·후속 범위·payload/version/hash)
  -> 사람 decision + 동일 hash/version 검증
  -> 기존 approval CAS + linked outbox / resume 원자 경계
  -> commit 후 accepted(외부 완료 아님)
  -> 기존 dispatcher -> normalized receipt 또는 UNKNOWN
  -> 도메인 CompletionContract -> Case projection -> 보고 후보

개선 검토
  -> kind별 권한 + before/candidate/impact digest 검증
  -> 기존 preference/fact/standard/policy writer에 새 버전
  -> 동일 transaction 또는 내구 전달: affected-case 재평가 이벤트
  -> 현재 미실행 승인 무효 여부 재검토
  -> 이전 완료 이력 보존 + 새 근거 기반 현재 상태 투영

보고 후보
  -> recipient/scope/urgency/time-window 합치기
  -> report 저장 -> 멱등 인앱 게시
  -> 허용된 외부 채널만 기존 outbox -> delivery 상태
  -> 명시 read ACK 또는 provider read receipt가 있을 때만 읽음
```

### 4.4 장애 행렬

| 중단/충돌 | 내구 증거 | 복구·제품 표시 | 금지 |
|---|---|---|---|
| 저장 전 연결 끊김 | 없음 또는 client key | 같은 key 조회/재접수; 접수 미확인 | UI 선행 성공 |
| commit 후 응답 유실 | command receipt | 같은 결과 반환 | 새 책임 복제 |
| message commit 직후 processor 시작 전 종료 | message processing PENDING | 복구 worker가 같은 message를 claim, UI 처리중/실패 상태 | 메시지는 있지만 intent가 영원히 안 생기는 침묵 |
| 모델 결과 생성 후 intent commit 전 종료 | processing lease/generation·비용 attempt | bounded 재시도, 효과 0; 늦은 응답 CAS 거절 | 두 intent/두 업무 생성 |
| intent/answer commit 후 처리 ACK 유실 | processing DONE + result refs | 기존 결과 반환 | 다시 모델 호출해 새 결과로 덮기 |
| accepted intent draft TTL 만료 | accepted-intent-work link | 대화 원문 접근권과 별개로 같은 업무 참조 복원 | 맡긴 업무 연결 파기 |
| decision 저장 후 wake/run 전달 전 종료 | selected decision/head + dispatch receipt | 같은 decision/action key로 전달 복구 | 동일 판단의 중복 run/효과 |
| claim 후 프로세스 종료 | lease/generation | lease 만료 후 동일 회차 복구 | occurrence key 재발급 |
| run 생성 후 연결 저장 실패 | factory idempotency + wakeup | 같은 run 복구 후 결속 | 새 실행 복제 |
| 오래된 worker 뒤늦은 반환 | claim generation | stale 결과 거절·감사 | 새 lease 덮어쓰기 |
| scheduler 장기 중단 | due_at/last_attempt/catchup policy | 유한 보충/최신 병합/만료 중 명시 선택, missed count 보고 | 무한 회차 폭증·조용한 누락 |
| 동일 source event 재전달 | source key/hash | replay 처리 | 재연락·재과금 |
| 같은 source key 다른 payload | 충돌 감사 | 격리·운영 조정 | 마지막 값으로 덮기 |
| 승인 직전 내용·자료 변경 | preview hash·basis version | stale preview 409, 새 검토 | 옛 승인 이식 |
| 외부 요청 후 timeout | outbox + UNKNOWN | 조회/대사 우선, 기한별 인계 | 무조건 재전송·완료 선언 |
| 중지와 늦은 응답 경합 | stop_epoch·Case control 결과 | 결과 증거는 수용, 새 집행은 차단 | 사건 삭제·중지 자동 해제 |
| 정당한 권한의 상충 지시 | 두 intent·target version | 충돌 행동만 보류, 준비 유지 | 모델의 숨은 우선순위 |
| 정책 철회·멤버십 변경 | 현재 policy/revocation | 조회·재개·승인·dispatch에서 차단 | checkpoint 권한 신뢰 |
| 보고 채널 실패 | delivery attempt/outcome | 허용된 대체 경로 또는 미전달·기한 | 앱 게시=긴급 도달 |
| 개인정보 삭제와 재검토 경합 | tombstone/retention event | retrieval 제외, 영향 Case 재평가 | 삭제된 원문 재생성 |
| 음성 중단 | session/chunk/finalized marker | 미접수 발화 표시, 이미 접수된 업무 유지 | 통화 종료=업무 취소 |

## 5. 작업별 상세

### P68-K01 — 도메인·포트·이벤트 계약 (M0)

- **Dependencies:** P68-C01, P68-C02. **Effort:** 2~4 ideal dev-day, rough estimate.
- **기존 파일:** E01/E02/E03/E04, `src/domain/interfaces/ports/assistant.py`, `src/domain/interfaces/ports/eval_automation.py`, `test/unit/domain/test_runtime_contracts.py`, `TESTING.md`.
- **신규 제안:** `src/domain/entities/responsibility.py`, `conversation.py`, `manager_intent.py`, `src/domain/value_objects/agent_manager.py`; §1 포트 모듈; `src/domain/services/manager_event_contract.py`.
- **행동:** 질문/일회성 업무/지속 책임, 사용자 상태/Case·run 상태, 제안/승인/실행을 분리한다. 상태 전이, typed target, role scope, report outcomes, 개인정보 ref 규약, idempotency key·CAS 오류를 동결한다. K17 trace event 명칭과 K18 플래그 기본 닫힘을 이때 정의한다.
- **다음 행동:** §1.1.1의 `ManagerNextAction`·계획 version·observation basis·허용 action/tool 집합·no-progress 종료를 포트로 동결한다. `src/domain/entities/manager_next_action.py`는 신규 제안이다. 기존 `src/infrastructure/composition/runtime.py:977`의 `build_agent_tick_driver`, `src/infrastructure/agents/work_engine.py`, `src/domain/services/capability_catalog.py`에서 실제 접합 지점을 조사해 인수한다.
- **M0 필수 결정:** §1.1.2 세 업무 라우팅 표를 승인 가능한 구체 계약으로 확정한다. 권고 mgr01 채택 여부·instruction/tool/artifact/sensor·실제 graph selector를 결정하고 mon02 직접 run 거절/peo01 prepared decision 보존 반례를 RED에 포함한다. 판단 저장 포트·message 처리 receipt의 K02/K03/K04 소유권도 같이 동결한다.
- **RED 제안:** `test/unit/domain/test_responsibility_contracts.py`의 반복 회차 완료≠책임 종료, 초안≠권한, 개인 선호≠정책 변경, cross-tenant 링크 거절; `test/unit/domain/test_manager_event_contracts.py`의 버전/시각/참조. **기존 회귀:** `test/unit/domain/test_runtime_contracts.py`, `test/unit/domain/test_manager_case.py`, `test/harness/test_clean_arch_boundaries.py`.
- **GREEN·조립:** 우선 순수 계약과 fake. 실제 조립은 `composition/runtime.py:173` assistant와 `parts.py:601` manager 공급자에 포트를 연결할 수 있도록 경계를 확정한다. 새 framework DI 금지.
- **수용 관측:** 각 쓰기 필드에 단일 권위 표가 존재하고 권한 없는 전이가 생성자/도메인 함수에서 거절된다. 기존 Case/Policy schema를 복제하지 않는다.
- **롤백:** 새 포트 export/사용자가 없을 때 독립 철회 가능. 계약이 사용된 뒤 enum 의미를 재사용하지 않고 schema_version을 새로 발급한다.
- **추가 수용 조건(2026-10-04 조사 반영):** §1.1.2의 `capability-routing-contract` 각 행은 기존 열(workload부터 sensor까지)에 더해 시작·재개 조건, 필요한 자료와 신뢰 조건, 허용된 준비와 효과, 외부 서비스의 실제 지원 능력과 검증 상태, 필요한 사람 결정, 완료와 예외 조건, 보고·비용·보존 규칙의 열을 포함해야 한다. 다만 K01 완료 조건은 세 업무의 행만 요구하며, 세 업무 외의 행은 후속 계획이 채운다. 또한 후속 계획 PLAN_69가 추가하는 새 업무는 같은 등록 행 형식으로 이 표에 등록해야 하며, 업무별로 별도 scheduler, 승인, 비용 원장을 만들지 않는다. 근거: Gumloop 조사 §넓은 업무 범위를 지원하는 최소 설계 원칙(업무별로 명시할 7개 항목).

### P68-K02 — 저장·연결·RLS migration (M1)

- **Dependencies:** P68-K01. **Effort:** 3~5 ideal dev-day, rough estimate.
- **기존 파일:** `src/infrastructure/persistence/tenant_scope.py`, `manager_case_repository.py`, `delegation_policy_repository.py`, `scripts/db/migrate_storeos.py`; migration 최대 0138(E02/E03).
- **신규 제안:** `conversation_repository.py`, `responsibility_repository.py`, `manager_command_repository.py`(모두 `src/infrastructure/persistence/`), `agent_conversations_responsibilities` migration stem.
- **행동:** §2의 conversation/messages/message_processing, responsibilities/case links, intent drafts/command receipts/accepted-intent links, action_decisions/action_heads/decision_dispatches와 audit 이벤트 기반을 구현한다. 복합 FK, RLS, private 대화, CAS/unique를 포함한다. active 책임의 기존 정책 참조를 검증한다. 마이그레이션에 대량 기존 데이터 추정 backfill을 넣지 않는다.
- **초기 privacy gate:** K15를 기다리지 않는다. M1부터 원문 최소 수집, 정제 본문 ref, 보존 정책/만료 필드, 개인 대화 접근 제한, 로그/trace 본문 미포함을 필수로 한다. K15는 governance 반환·실제 파기·retrieval 제외의 전체 연결 인수다.
- **RED 제안:** `test/integration/test_agent_manager_persistence_pg.py`, `test/security/test_agent_manager_rls_pg.py`: tenant A→B FK, manager→타인 private 대화, 서비스 계정→개인 원문, CAS 경합, 응답 유실 replay. **기존:** `test/security/test_manager_case_persistence_security.py`, `test/integration/test_delegation_policy_pg.py`.
- **GREEN·조립:** app-role repository는 `parts.py` 신규 builder에서 기존 conn/scope를 주입. `composition/__init__.py` 재수출과 API 호출자 등록을 같은 묶음에 포함. 테스트 table inventory에 모든 새 표 반영.
- **수용 관측:** fresh DB와 기존 스키마 upgrade에서 app-role 경계가 동일하게 작동한다. 독립 프로세스에서 재조회돼야 하며 in-memory만 통과한 결과는 부족하다.
- **롤백:** additive migration 유지, 새 writer/reader flag off. 데이터 있는 테이블 DROP 금지. 호환 reader가 미지원 schema를 명시 거절하고 기존 기능은 유지.

### P68-K03 — 지속 대화 repository·API·cursor (M1)

- **Dependencies:** P68-K02. **Effort:** 3~5 ideal dev-day, rough estimate.
- **기존 파일:** E01/E13/E14, `src/application/use_cases/answer_store_query.py`, `src/infrastructure/assistant/postgres_reader.py`, `src/domain/entities/assistant.py`.
- **신규 제안:** `src/application/use_cases/manager_conversations.py`, `src/infrastructure/api/manager_conversations.py`, `src/domain/services/conversation_cursor.py`.
- **행동:** 대화 생성·목록·발화 append·재방문을 §3 계약으로 구현. 질문의 기존 근거 기반 query use case를 재사용하고 지속 메시지와 업무 링크를 함께 반환. cursor에 scope/filter/high-watermark 결속. 원문 수정은 교정 메시지와 supersedes 참조.
- **durable producer:** message와 processing receipt를 같은 DB transaction으로 append하고 상태/결과 ref를 API에 투영한다. K03은 stub/controlled processor 계약으로 독립 국소 인수할 수 있다. K04 소비자가 미구성이면 **실사용 message intake**는 활성화하지 않으며 이것은 K03 개발 의존을 역전시키지 않는 공동 활성화 gate다. 오래된 draft를 삭제해도 accepted-intent-work 링크로 현재 업무를 복원한다.
- **RED 제안:** `test/integration/test_manager_conversations_api_pg.py`의 앱 재시작·페이지 이동 중 새 메시지·재전송·권한 철회·cursor tamper; `test/security/test_manager_conversation_scope.py`. **기존:** `test/security/test_assistant_scope.py`, `test/unit/infrastructure/test_assistant_service_ports.py`, `test/unit/domain/test_numeric_citation.py`.
- **GREEN·조립:** `build_assistant_service`와 분리된 신규 builder를 `composition/runtime.py`에 추가하고 `api/main.py:749` 인접 위치에서 새 router 등록. 기존 단발 endpoint는 compatibility facade로 보존하거나 명시 deprecation 시점까지 병존.
- **수용 관측:** 서버 재시작 후 같은 conversation/messages/업무 refs를 읽는다. 페이지 경계 메시지 중복·누락 0을 ID 목록으로 확인. 기존 숫자 근거 검사 유지.
- **롤백:** persistent UI를 끄고 기존 단발 질문으로 복귀. 저장된 대화는 read-only로 남고 추가 ingest 중지. 대화 삭제로 rollback하지 않는다.
- **M1 범위 조정(D68-16, 2026-10-04):** 원문 수정의 교정 메시지와 supersedes 참조는 K08 revision과 함께 구현한다. 따라서 M1의 수정은 해당 초안을 '접수하지 않음'으로 표시한 뒤 새 발화로 처리한다(PLAN_68B U04). 교정 연결이 없다는 사실은 M1 게이트 기록에 남긴다.

### P68-K04 — intent→검토·책임·Case 멱등 접수 (M1)

- **Dependencies:** P68-K01, P68-K02, P68-K03. **Effort:** 5~8 ideal dev-day, rough estimate. 다음 행동 adapter·capability 등록·message 복구 소비자까지 포함해 초기 3~5일 추정을 상향했다.
- **기존 파일:** `src/infrastructure/assistant/model_classifier.py`, E02/E03/E06, `src/application/use_cases/product_actions.py`, `src/domain/services/capability_catalog.py`.
- **신규 제안:** `src/application/use_cases/accept_manager_intent.py`, `src/domain/services/manager_intent_routing.py`, `src/infrastructure/assistant/manager_intent_classifier.py`, `src/infrastructure/api/manager_intents.py`.
- **행동:** 질문·이번 업무·지속 책임·변경·중지를 typed intent로 구분. 명시 target 우선, 모호하면 후보만 반환. 매장/사람/금액/날짜를 질문으로 좁힌 후 검토 hash에 결속. multi-intent 한 발화는 item별 접수 상태와 공유 command receipt를 반환하며 한 item 실패로 다른 업무를 잃지 않는다. 지원되지 않는 capability는 대안/미지원으로 남기고 자유 agent prompt로 우회하지 않는다.
- **초기 계획:** 의도 분류 뒤 기존 bounded 모델 경로에 목표·관측·도구 카탈로그를 주고 최초 다음 행동/자료 요청/대기 후보를 얻는다. 검토된 맡김과 이 후보를 별도 버전으로 저장한다. 계획은 “조사한다” 문자열만이 아니라 어떤 근거를 어느 허용 도구로 확인하며 어떤 자료가 없으면 기다릴지를 포함해야 한다. `src/infrastructure/agents/manager_next_action_adapter.py`는 기존 runtime 안에 넣는 신규 adapter 후보이며 독립 실행 엔진이 아니다.
- **실제 결속·저장·소비:** §1.1.2 M0 결정에 따라 mgr01 후보의 catalog/instruction/tools/artifact/sensor/runtime selector를 등록하고 §1.1.3 decision repository에 최초 결과를 저장한다. §4.2 message worker가 receipt lease를 받아 분류·초기 계획을 만들고 결과를 commit한다. intent confirm은 command receipt·accepted-intent links·업무/selected decision을 원자 저장한다. application service·worker·API builder를 모두 composition root에 등록한다.
- **RED 제안:** `test/unit/application/test_accept_manager_intent.py`, `test/integration/test_manager_intent_acceptance_pg.py`: 세 업무, 모호한 “그 일”, 질문의 책임 생성 0, replay, 같은 키 다른 payload, 등록 실패 후 접수 미표시. **기존:** `test/unit/infrastructure/test_assistant_model_classifier.py`, `test/unit/domain/test_default_automations.py`.
- **모델 RED 추가:** `test/unit/agents/test_manager_next_action_contract.py`에서 controlled model이 미지원 tool·무근거 사실·임의 산술·한도 초과 계획을 내면 거절되는지 확인한다. 자료 충족/부족 두 입력은 서로 다른 허용 행동으로 이어져야 한다. 고정 문구 echo를 초기 계획 성공으로 보지 않는다.
- **내구 RED 추가:** 제안 `test/integration/test_manager_message_recovery_pg.py`, `test/integration/test_manager_decision_persistence_pg.py`에서 message commit/모델 반환/intent commit/confirm commit 각 지점 hard exit, 두 소비자 경합, stale lease, draft TTL 뒤 대화→업무 링크, decision commit 뒤 전달 복구를 새 프로세스로 검증한다. intent/answer/work ID와 effect count로 멱등을 판정하고 문장 일치만 확인하지 않는다.
- **GREEN·조립:** 기존 gateway/policy/budget 아래 분류기 공급, 기존 product/case ports로 초안·Case 접수. 신규 `/v1/manager/intents` router를 `api/main.py`에 등록. ACTIVE 전환 및 다음 확인 약속은 K05 예약 성공에 종속; M1에서는 초안/접수까지만 표시.
- **수용 관측:** 재전송 때 responsibility/case/command IDs가 동일. 아직 예약하지 않은 시각을 확정 약속으로 반환하지 않음. 접수한 각 item의 독립 상태가 유지됨.
- **도메인 adapter 제한:** 마진의 `web/lib/margin-observation.ts`가 사용하는 기존 observation 저장은 관리자 수기 행위 계약이다. 자동 조사에서 관리자를 사칭해 이 API를 호출하지 않는다. 기본은 읽기+Case evidence 기록이며, service principal과 새 source kind를 지원하는 도메인 계약 확대는 상위 계획의 D68 결정 뒤 별도 검증한다.
- **롤백:** 새 intent accept flag off, 기존 읽기 대화 유지. 이미 접수된 업무의 due/stop/read 경로는 유지.
- **M1 범위 조정(D68-16, 2026-10-04):** 모호한 대상은 M1에서 확인 질문(target_required 등)으로 처리하고, 후보 목록 반환은 초안 revision(v2 이상)이 생기는 K08에서 구현한다. 반면 모호한 상태로 업무를 만들지 않는다는 규칙은 M1에도 그대로 적용한다.
- **관측 원천 정정(D68-17, 2026-10-04):** 위 '실제 결속·저장·소비'의 active sensor 등록 요구는 업무 근거 경로로 충족한다. mgr01 메시지 처리는 커널 SensorPort를 거치지 않고, `PostgresManagerWorkEvidence`가 `PostgresManagerWorkSources`를 직접 읽어 비공개 근거로 저장하며, 확정 시점에 같은 원천을 다시 읽어 비교한다. 따라서 K04에서 `capability_sensors.py`에 mgr01을 등록하지 않는다. 다만 일반 run admission을 열 때 커널 센서가 필요하면 그 센서는 같은 source 객체에 위임해야 하며 별도 쿼리를 만들지 않는다. 메시지 worker liveness heartbeat는 K06이, ToolPolicyGateway 감사 기록 차이는 K15·Q06이 소유한다.

### P68-K05 — wakeup 원장·next_check 단일 소유 (M2)

- **Dependencies:** P68-K01, P68-K02, P68-K04. **Effort:** 2~4 ideal dev-day, rough estimate.
- **기존 파일:** E02/E04/E05, `src/infrastructure/api/manager.py:1380` 부근 `resume_case_monitoring`, `src/infrastructure/api/incidents.py`, `customer_cases.py`, `src/domain/services/manager_authority.py`.
- **신규 제안:** `src/domain/entities/wakeup_commitment.py`, `src/application/use_cases/schedule_manager_recheck.py`, `src/infrastructure/persistence/wakeup_repository.py`, `agent_wakeup_commitments` migration stem.
- **행동:** next_check의 모든 writer를 inventorize해 책임/Case/purpose별 단일 scheduling port로 유입. 기존 Case의 next_check는 업무 의도/표시 projection이고 실제 due의 권위는 wakeup record. 날짜 변경·중지·자료 도착은 이전 commitment를 supersede/cancel하며 CAS로 경쟁. incident/customer 자동 재개는 각 도메인 계약 검증 후 adapter 등록.
- **RED 제안:** `test/unit/domain/test_wakeup_commitment.py`, `test/integration/test_manager_next_check_owner_pg.py`: 직접 next_check 수정과 ledger 불일치 검출, 같은 purpose 동시 예약, UTC/KST 경계, 단발/반복 구분. **기존:** `test/unit/domain/test_manager_case.py`, `test/unit/runtime/test_automation_scheduler.py`.
- **GREEN·조립:** manager service의 resume-monitoring writer에 scheduling port 주입. 새 책임 activate도 같은 포트 사용. 기존 cron scheduler가 같은 commitment를 다시 생성하지 않도록 execution ownership 표를 둔다.
- **수용 관측:** 화면의 next_check는 존재하는 active commitment ID로 역조회 가능. 예약 실패 시 “등록하지 못함”, 오래된 due에는 지연 이유가 보임.
- **롤백:** 새 예약 중지 후 기존 commit 처리/취소는 유지. legacy next_check를 숨겨 정상처럼 만들지 않고 미등록 상태로 표시. 이중 소비 모드 금지.

### P68-K06 — due worker atomic claim·중단 복구 (M2)

- **Dependencies:** P68-K05. **Effort:** 4~7 ideal dev-day, rough estimate.
- **기존 파일:** E05/E06/E13, `src/application/automations/create_automation_run.py`, `src/infrastructure/runtime/automation_worker.py`, `src/infrastructure/api/worker_main.py`.
- **신규 제안:** `src/infrastructure/runtime/manager_wakeup_worker.py`, `src/application/use_cases/consume_manager_wakeup.py`, `scripts/workers/run_manager_wakeups.py`.
- **행동:** §4.2 lease/generation·stable key·run link protocol. bounded batch/fair tenant limits, stop epoch, 현재 권한·policy·신선도 확인, 유한 catch-up 정책(최신 병합/회차별 상한/만료)을 책임에 고정. MAX attempts 뒤 attention state. side-effect retry와 recheck를 분리.
- **RED 제안:** `test/integration/test_manager_wakeup_recovery_pg.py`: claim 직후 hard exit, run 생성 직후 kill, 두 worker 경합, 오래된 lease 반환, 장기 scheduler 중단, 같은 run 회수. **기존:** `test/integration/test_agent_recovery_pg.py`, `test/integration/test_automation_to_graph_run_pg.py`, `test/security/test_automation_service_identity.py`.
- **GREEN·조립:** `composition/runtime.py` 신규 worker builder에서 기존 `PostgresAgentRunFactory`·service principal resolver를 공급. worker entrypoint는 실제 builder를 호출. 배포 선언/실행은 별도 승인된 lane에서 연결하며 계획 단계에 cloud job을 만들지 않음.
- **수용 관측:** 새 프로세스 복구에서 회차→run 1개, 승인·발송 중복 없음. due backlog age/claimed/linked/error/missed가 각각 측정됨. `APP_ENV=prod` 미구성은 exit 2/503 등 기존 convention으로 닫힘.
- **롤백:** claim intake 중지·lease drain·linked run 계속 관측. 같은 commitment를 legacy cron으로 재생하지 않음. run 미결은 인계/조정 목록에 남김.
- **추가 수용 조건(2026-10-04 조사 반영):** 책임의 첫 회차는 이전 기준과 비교하지 않고 현재 자료 자체를 평가해야 하며, 변화 감지는 비교할 이전 기준이 확보된 다음 회차부터 적용한다. 따라서 첫 자료가 이미 위험한 경우를 '변화 없음'으로 처리하지 않는다. 또한 각 회차의 조회 결과는 K07이 정의하는 4가지 상태 중 하나로 기록해야 한다. 재확인 회차의 상한은 Gumloop의 횟수·시간 상한을 복사하지 않고 Store OS의 처리 창과 비용 실측으로 정한다. 근거: Gumloop 조사 A1·B2.

- **설계 결정(D68-18, 2026-10-04):** 소비자는 /tick 안의 새 단계(claim과 run 생성만)이고, 위 신규 제안 진입점은 1회 실행용 수동·시험 진입점으로 둔다. 원천 재조회는 접수자 대리 권한으로 하며 권한을 잃으면 업무를 needs_takeover로 보낸다. K06 재확인 run은 모델을 호출하지 않고 원천 재조회와 자료 상태·신선도 기록만 한다. 결과 반영은 monitoring 유지와 다음 약속, needs_takeover, 그리고 `CompletionContract.unmet`이 빈 경우의 resolved로 제한하며 failed는 자동으로 만들지 않는다. 약속 claim에는 0145 close-only 원장을 바꾸지 않는 별도 claim 표를 둔다.
- **heartbeat 센서(D68-17, 2026-10-04):** 이 작업이 메시지 worker와 wakeup 소비자의 liveness heartbeat 센서를 소유한다. 그 이유는 두 소비자 모두 주기 실행이 멈추면 접수된 일이 조용히 대기하기 때문이다. 마지막 성공 tick 시각, 처리 중 lease 수, 가장 오래된 due 대기 시간을 기록하고, 기한을 넘기면 접수 화면과 운영 신호가 '처리 지연'을 표시해야 한다. 설정이 있다는 사실(`manager_message_worker_configured`)을 liveness로 취급하지 않는다.

### P68-K07 — source event 정규화·inbox (M2)

- **Dependencies:** P68-K05, P68-K06. **Effort:** 3~5 ideal dev-day, rough estimate.
- **기존 파일:** `src/infrastructure/api/pos_webhooks.py`, `review_webhooks.py`, `operations.py`, `document_revisions.py`, E04, `src/infrastructure/agents/persistence/observation_worker.py`.
- **신규 제안:** `src/domain/services/manager_event_mapping.py`, `src/infrastructure/persistence/manager_event_inbox.py`, `src/infrastructure/runtime/manager_event_worker.py`, `agent_source_events_reports` stem의 inbox 부분.
- **행동:** 직원 회신·자료 수정·업무 상태·provider receipt를 인증된 source별 adapter로 정규화. source key/hash 충돌 격리, out-of-order event 보존 및 현재 version 재조회. 원문 webhook을 모델 지시로 실행하지 않음. 미지원 source는 이벤트를 받는다고 약속하지 않음.
- **첫 자료 보완 producer 확정:** M2 첫 시연은 **오늘 동일 매장·영업일의 누락 메뉴 원가/판매량 보완**이다. 인간 `MarginEntryForm`→`POST /api/finance/menu-costs`→`/v1/finance/menu-costs`(`api/finance.py:2006`, writer `record_menu_cost:1619`)와 `/api/finance/sales-entries`→`/v1/finance/sales-entries`(`:2047`, writer `record_sales_entry:1796`)를 재사용한다. 저장 표는 `menu_costs`·`sales`; `source=user_input`과 기존 sales idempotency_key를 유지한다. 에이전트가 사람으로 이 경로를 호출하거나 source를 바꾸지 않는다. (줄 번호는 K07 반영 후 2026-10-05 기준이다.)
- **첫 source→event 신규 배선:** 기존 두 writer의 성공 DB commit과 normalized source event 전달 사이의 원자성/복구는 아직 입증되지 않았다. **K07 신규 소유**로 해당 writer transaction에 durable event receipt를 함께 넣거나 정확 source row/version을 recovery scan으로 회수하는 검증 가능한 방식을 선택한다. stable key는 tenant/store/business_date/source row/version/event kind를 결속한다. event를 받으면 최신 cost·sales coverage를 다시 읽고 동일 Case에 K08 재판단을 예약한다. 원가만 성공하고 판매량 저장이 실패한 부분 상태는 여전히 자료 대기이며 조사 완료로 올리지 않는다.
- **RED 제안:** `test/integration/test_manager_source_inbox_pg.py`: duplicate/out-of-order/different hash/cross-tenant/unknown schema/삭제된 원천. **기존:** `test/integration/test_pos_webhook_api_pg.py`, `test/unit/agents/test_observation_freshness.py`.
- **첫 producer RED 추가:** 제안 `test/integration/test_margin_entry_manager_events_pg.py`에서 실제 인간 API로 입력, 원가만 성공/판매량 실패, commit 직후 event delivery 전 crash, 두 입력의 역순·중복 전달을 재현한다. source=user_input 보존·Case ID 동일·누락이면 wait·모두 충족하면 실제 계산/판단으로 이어짐을 검증한다. fixture가 완료 projection을 직접 만들면 인수 증거가 아니다.
- **GREEN·조립:** 기존 source transaction 뒤 내구 normalized event 전달; source commit과 event 누락을 막는 transaction adapter 또는 recovery scan을 문서화. inbox worker→K05 schedule port→K06 run 경로로 연결.
- **수용 관측:** 같은 회신 3회가 업무 재개 1회로 수렴하고 늦은 불가 응답이 다음 미발송 연락을 차단한다. malformed event가 다음 정상 event를 막지 않음.
- **롤백:** source별 mapping flag off, inbox 보존·격리. 기존 source 기능 유지. 재활성화 시 동일 key replay 가능.
- **추가 수용 조건(2026-10-04 조사 반영):** 원천 조회 결과는 '조회 성공·변화 없음', '조회 실패', '자료 오래됨', '초기 기준 미확보'의 4가지 상태로 구분해 기록해야 한다. 조회 실패와 초기 기준 미확보는 '변화 없음'으로 집계하지 않는다. 또한 국내 공급자를 source adapter 목록에 올리려면 PLAN_69 연동 확인 대장(P69-C01)에서 해당 공급자가 '제품 검증' 상태여야 하며, 공식 문서 확인만으로는 source adapter를 등록하지 않는다. 근거: Gumloop 조사 A1·B2, 국내화 조사 §국내 연동의 확인 결과·§연결이 부족해도 업무를 이어가는 방식 1번.

### P68-K08 — 동시 지시·우선순위·충돌·CAS (M2)

- **Dependencies:** P68-K04, P68-K06, P68-K07. **Effort:** 5~8 ideal dev-day, rough estimate. 실제 재판단·decision CAS·dispatch 복구를 포함해 초기 3~5일 추정을 상향했다.
- **기존 파일:** `src/domain/services/delegation_policy.py`, `manager_authority.py`, `attention_policy.py`, `src/infrastructure/persistence/manager_case_repository.py`.
- **신규 제안:** `src/domain/services/manager_instruction_conflicts.py`, `src/application/use_cases/revise_manager_responsibility.py`, `src/infrastructure/persistence/manager_conflict_repository.py`.
- **행동:** target aggregate/version 기준 동시 지시 CAS. 정당한 HQ/점주 충돌은 두 요청과 authority refs를 보존하며 해당 action만 HOLD. 자료 수집/대안 준비는 계속. 담당자 부재를 모델 임의 결정으로 메우지 않음. 직원 불가·이의는 제약이며 개인 사유 공유 최소화.
- **새 사실 후 판단:** K07 event→현재 사실/계획 조회→기존 bounded agent/work engine의 `ManagerNextAction` 판단→catalog·policy·conflict·budget의 결정론 검증→허용 read/compute 실행 또는 제안/대기/재확인/인계로 이어지는 production caller를 만든다. 직원 불가·누락 자료 도착·새 공고 요건 변경에서 이전 계획을 유지/수정/보류할지를 근거로 고른다. CAS로 stale 판단을 폐기하고 최신 basis로 재평가한다. 모델의 효과 tool은 K09 승인/outbox 뒤에서만 가능하며 M2에서는 그 경로 미완 시 제안/읽기까지만 인수한다.
- **판단 lifecycle:** K04의 같은 decision repository에 supersedes/basis 버전을 저장하고 subject version·policy·stop_epoch CAS를 통과한 결정만 head로 선택한다. K05/K06은 `decision_id+action_index+dispatch_kind`의 내구 연결을 소비한다. 재시작 후 저장된 선택을 복원하며 이전 판단을 다시 생성해 중복 회차를 만들지 않는다. 새 사실이 head 선택 전에 오면 stale 거절→bounded 재판단, 선택 뒤 오면 명시 superseding event→기존 미실행 제안/예약 재검토다.
- **RED 제안:** `test/unit/domain/test_manager_instruction_conflicts.py`, `test/integration/test_manager_instruction_cas_pg.py`: 같은 시간 양쪽 변경, 낮은 권한 override, 두 관리자 충돌, 개인 선호로 조직 기준 변경. **기존:** `test/unit/domain/test_delegation_policy_compiler.py`, `test/unit/application/test_manager_authority_matrix.py`.
- **판단·통합 RED 추가:** `test/integration/test_manager_adaptive_next_action_pg.py`에서 controlled model과 실 PG·실 tools adapter로 새 사실에 따른 도구/대기/인계 선택, stale basis, no_progress, oscillation, budget exhaustion을 검증한다. Q04/Q08은 pinned 모델·프롬프트·도구·자료 버전으로 실제 모델의 다중 턴 tool call과 다음 행동 분기 evidence를 별도 L2 gate로 받는다. live 미실행을 controlled-model pass로 대체하지 않는다.
- **GREEN·조립:** intent accept/revision service에서 deterministic conflict port 호출, existing policy compiler로 최종 제약 산출. conflict resolver는 사람의 명시 resolution API adapter이며 LLM auto winner 금지.
- **수용 관측:** 충돌하는 효과만 block, 준비 run은 허용 범위에서 지속. 양쪽 요청·조정 담당·기한이 동일 conflict ref로 대화와 업무 상세에 표시.
- **R68-19 수용:** 같은 책임에 다른 근거 사건을 주었을 때 실제 tool 사용·다음 행동·대기 조건이 적절히 달라지고 모델 판단 ref→검증 결과→예약/제안 ref가 추적된다. cron이 고정 업무를 재호출하거나 모델이 상태 설명만 바꾼 경우는 이 수용조건을 충족하지 않는다.
- **롤백:** revision/자동합치기 flag off, 조회와 기존 case control 유지. pending conflicts를 삭제하거나 하나로 압축하지 않음.

### P68-K09 — 승인 preview·payload/version 결속 (M3)

- **Dependencies:** P68-K04, P68-K08. **Effort:** 3~5 ideal dev-day, rough estimate.
- **기존 파일:** E07/E12, `src/infrastructure/agents/executor_seam.py`, `src/infrastructure/kernel/approval_reader.py`, `src/infrastructure/api/schedules.py`.
- **신규 제안:** `src/application/use_cases/prepare_manager_decision.py`, `src/infrastructure/api/manager_decisions.py`, `src/domain/services/manager_decision_preview.py`.
- **행동:** 정확 수신자·문구·기한·후속 횟수·대상 version·basis refs를 preview hash에 포함. 자연어 “응”은 유일한 열린 결정과 명시 version이 있을 때만 decision 후보. 기존 직무분리·requester/caller 기록 유지. 근무 문의/확정/급여 변경은 별개 권위. 변경 후 옛 승인 취소/재검토.
- **RED 제안:** `test/integration/test_manager_decision_bridge_pg.py`: 동일 인원수 다른 수신자, approval 후 문구/기한 변경, 음성 긍정의 다중 target, rollback 중 재승인. **기존:** `test/integration/test_approval_outbox_atomicity.py`, `test/integration/test_product_approval_bridge.py`, `test/harness/test_approval_says_what_goes_out.py`.
- **GREEN·조립:** `parts.py:310` product approval service adapter를 재사용해 `api/main.py` 신규 projection/router에 주입. 신규 direct dispatcher 없음. work_engine의 기존 approval producer gap은 별도 계약 검증 없이 채웠다고 주장하지 않음.
- **수용 관측:** 실제 outbox envelope가 preview hash와 일치. 중복 승인에서 linked outbox 1개. UI 성공 응답은 승인 접수이며 외부 완료 아님.
- **롤백:** 대화 승인 진입 off, 기존 검토함 deep link로 복귀. 이미 승인된 outbox/resume은 기존 경계로 계속 관측·취소.
- **추가 수용 조건(2026-10-04 조사 반영):** preview hash에는 연락 목적(거래 안내, 광고)을 포함해야 한다. 목적, 대상, 채널, 내용, 기간, 횟수, 발신 주체 중 하나라도 바뀌면 기존 승인을 재사용하지 않고 새 승인을 요구한다. 예를 들어 정보 안내 초안에 할인 홍보를 추가하면 목적이 광고로 바뀌므로 기존 승인을 재사용하지 않는다. 이 목적 구분은 현재 지원하는 직원 연락에도 적용할 수 있지만, 외부 고객 발송을 활성화하는 근거가 아니며 카카오 보류(D68-12)를 유지한다. 근거: 국내화 조사 §한국형 데이터와 대화 계약 '연락 목적' 행·§국내화 인수 시나리오 '정보 안내 초안에 할인 홍보 추가' 행.

### P68-K10 — 중지·재개·인계 (M3)

- **Dependencies:** P68-K05, P68-K06, P68-K09. **Effort:** 4~6 ideal dev-day, rough estimate.
- **기존 파일:** E08, `src/domain/services/manager_authority.py`, `src/infrastructure/kernel/run_queue.py`, `src/infrastructure/outbox/worker.py`.
- **신규 제안:** `src/application/use_cases/control_manager_responsibility.py`, `src/infrastructure/runtime/responsibility_control.py`, `src/infrastructure/api/responsibilities.py` control endpoints.
- **행동:** 기본 중지 범위=이번 Case. 책임 전체 중지는 영향 목록/hash를 확인하고 부모 stop_epoch를 먼저 증가시켜 새 회차 차단, 각 자식 기존 control을 내구하게 순회. 진행 중 외부 결과 조회는 허용하되 새 효과 금지. 인계 요청/실제 인수 ACK 분리. 재개는 신규 epoch/revision에서 current authorization·freshness 확인하고 과거 승인 부활 금지.
- **책임 전체 인계:** 새 부모 takeover 권위 API를 만들지 않는다. 부모 pause/stop barrier와 영향받는 자식 Case의 기존 takeover/인수 ACK를 조합한다. 부분 인계·미응답을 자식별로 보존하며 모든 필요한 인수 확인 전 부모를 인계완료라 하지 않는다.
- **RED 제안:** `test/integration/test_responsibility_stop_races_pg.py`: stop/claim/dispatch/late event 경합, 중간 자식 취소 실패, 재시작 복구, 인수 미응답, 권한 철회 후 resume. **기존:** `test/security/test_manager_case_control_authority.py`, `test/integration/test_outbox_cancel_race_pg.py`.
- **GREEN·조립:** 기존 `PostgresManagerCaseControlCoordinator.control`을 감싼 상위 coordinator만 추가. `parts.py:601` manager service builder에 주입. 다수 Case 제어는 가짜 단일 원자 transaction 대신 stop barrier+내구 진행표로 복구.
- **수용 관측:** 취소 확인 전 “중지 요청됨”, 미발송 효과의 차단 확인 뒤 “중지됨”. 이미 발신한 이력 보존. 한 자식 실패가 다른 자식 상태를 성공으로 위장하지 않음.
- **롤백:** 신규 control UI를 숨겨도 진행 중 stop 작업의 복구 worker 유지. 안전상 중지된 책임을 flag rollback으로 자동 활성화하지 않음.
- **추가 수용 조건(2026-10-04 조사 반영):** 사람 인계 요청은 PLAN66 SUP-03과 같은 인계 기록 필드를 사용해야 한다. 인계 기록 필드는 문제, 영향 매장, 시급성, 확인한 근거, 이미 시도한 조치, 남은 결정, 담당자, 다음 확인 시점이다. 다만 운영지원 사건(PLAN66)과 매장 업무 인계(PLAN68)는 같은 필드 형식을 사용하되 사건 원장은 분리한다. 근거: Gumloop 조사 A8·B9.

### P68-K11 — 증거 투영·완료 권위 (M3)

- **Dependencies:** P68-K07, P68-K09, P68-K10. **Effort:** 3~5 ideal dev-day, rough estimate.
- **기존 파일:** E02, `src/domain/services/manager_case_decisions.py`, `manager_case_projection.py`, `src/infrastructure/persistence/manager_case_projector.py`, `src/infrastructure/outbox/aggregate_dispatch.py`.
- **신규 제안:** `src/domain/services/manager_work_projection.py`, `src/infrastructure/persistence/responsibility_projection.py`.
- **행동:** attempt status/effect outcome/business completion을 분리 projection. UNKNOWN은 보류·대사, 자료 없음은 ABSENT와 UNKNOWN 구분. run success만으로 Case 완료 금지. 유한 책임 성공은 연결된 필수 Case의 완료 계약 충족을 읽고 도출, 반복 책임은 유지.
- **RED 제안:** `test/unit/domain/test_manager_work_projection.py`, `test/integration/test_manager_completion_evidence_pg.py`: enqueue/accepted/receipt별 단계, 지연 receipt, 수동 주장, 모델 허위 완료, 부분 완료. **기존:** `test/unit/domain/test_manager_case.py`, `test/unit/infrastructure/test_manager_case_projector.py`, `test/integration/test_manager_case_approval_outbox_pg.py`.
- **GREEN·조립:** manager read model과 conversation task card가 같은 projection을 사용. 도메인 완료 event→existing projector→responsibility projection 순서를 `parts.py:601` builder에 연결.
- **수용 관측:** 같은 업무가 대화/목록/상세에서 동일 결과·다음 확인·증거 수준. provider 결과불명은 완료 수에 포함되지 않음.
- **롤백:** 새 projection version off, 기존 ManagerCase read 유지. canonical status를 과거 UI enum으로 역쓰기하지 않음.
- **추가 수용 조건(2026-10-04 조사 반영):** 업무 결과물에는 결과물 버전, 사용한 자료의 기준시각, 부족한 자료, 다음 행동을 결속해야 한다. 결과물의 새 버전은 이전 버전에 근거한 승인과 완료 기록을 덮어쓰지 않으며, 과거 이력은 그대로 보존한다. 또한 완료 projection은 '조치안 준비', '사용자 완료 보고', '공급자 확인'을 서로 다른 증거 수준으로 표시해야 하며, 사용자 완료 보고를 공급자 확인으로 승격하지 않는다. 나중에 연결이 생기면 같은 업무에 공급자 확인 증거를 추가한다. 같은 방식으로 '입금 예정'과 '입금 확인', '자료 전달'과 '전문가 검토 완료'를 서로 다른 증거 수준으로 표시하며, 입금 확인을 회계상 매출·이익 판단과 같은 상태로 표시하지 않는다. 다만 입금과 전문가 검토의 증거 수준은 PLAN_69 업무가 사용하는 projection 값이며, K11 인수에 실제 입금·세무 자료 처리를 포함하지 않는다. 근거: Gumloop 조사 A7·B6, 국내화 조사 §연결이 부족해도 업무를 이어가는 방식 3번·§제품 화면 제안 '확인된 결과'·§한국형 데이터와 대화 계약 '전문가 협업' 행.

### P68-K12 — 선제 보고 집계·인앱 게시 (M4)

- **Dependencies:** P68-K03, P68-K11. **Effort:** 3~5 ideal dev-day, rough estimate.
- **기존 파일:** `src/domain/services/attention_policy.py`, `src/infrastructure/api/manager.py`, `src/infrastructure/agents/notifier_seam.py`, `src/infrastructure/drivers/notify.py`, `src/infrastructure/api/notification_preferences.py`.
- **신규 제안:** `src/application/use_cases/prepare_manager_report.py`, `src/domain/services/manager_report_policy.py`, `src/infrastructure/persistence/manager_report_repository.py`; K07 migration stem의 report 부분.
- **행동:** 동일 원인 경고 묶기, recipient·scope·urgency·window를 기준으로 immediate/digest/log-only 선택. 침묵을 동의로 학습하지 않음. source Case version·facts freshness를 report에 결속. 게시 멱등키로 인앱 중복 방지. 준비됨/게시됨/읽음 분리.
- **RED 제안:** `test/unit/domain/test_manager_report_policy.py`, `test/integration/test_manager_report_publish_pg.py`: 같은 원인 다수 Case, 새 버전 중요한 변화, 비긴급 묶기·긴급 유지, publish 응답 유실. **기존:** `test/unit/infrastructure/test_plan40_feature_case_projections.py`, `test/unit/api/test_manager_api.py`.
- **GREEN·조립:** manager service의 briefing projection에 report reader, 신규 report worker에 기존 in-app driver 주입. 대화에도 동일 report_ref를 연결하고 두 표면에서 별도 생성하지 않음.
- **수용 관측:** 변경 없는 반복 run은 보고 spam을 만들지 않으며 중요한 결정·실패는 예정된 window/기한 안에 게시. 생성·게시 실패 수가 분리됨.
- **롤백:** 새 aggregate reporting off, 기존 briefing 유지. 이미 게시된 report를 숨겨 미결 결정이 사라지지 않게 read 유지.
- **추가 수용 조건(2026-10-04 조사 반영):** 같은 원인과 같은 원천 버전의 이상은 하나의 보고로 유지해야 하며, 재알림은 시급성 상향, 기한 접근, 새 원천 버전 중 하나가 있을 때만 생성한다. 재알림 간격과 상한은 Gumloop의 값을 복사하지 않고 Store OS의 처리 창과 비용 실측으로 정한다. 근거: Gumloop 조사 B2.

### P68-K13 — 채널 도달·결과 추상화 (M4)

- **Dependencies:** P68-K09, P68-K12. **Effort:** 2~4 ideal dev-day, rough estimate.
- **기존 파일:** `src/domain/services/notification_channel_policy.py`, `src/infrastructure/agents/notifier_seam.py`, E07, `src/infrastructure/outbox/authorized_dispatcher.py`, `src/infrastructure/drivers/notify.py`.
- **신규 제안:** `src/domain/interfaces/ports/report_delivery.py`, `src/domain/services/report_delivery_outcome.py`, `src/infrastructure/persistence/report_delivery_repository.py`, `src/infrastructure/runtime/report_delivery_reconciler.py`.
- **행동:** 채널 capability(accepted/delivery/read/reconcile/cancel 가능 여부)를 명시. 공급자 미선정이면 인앱만 실제 가능하며 외부는 unconfigured. 읽음 추론 금지. 기한 내 전달 실패 시 승인된 대체 채널/담당자만 사용, 없으면 delivery failure+다음 결정 표시.
- **RED 제안:** `test/unit/domain/test_report_delivery_outcomes.py`, `test/integration/test_report_delivery_reconciliation_pg.py`: accepted≠delivered/read, timeout UNKNOWN, callback duplicate/out-of-order, fallback 미승인. **기존:** `test/integration/test_outbox_retry.py`, `test/integration/test_outbox_idempotency.py`, `test/unit/outbox/test_authorized_dispatcher.py`.
- **GREEN·조립:** 기존 dispatcher를 port adapter로 연결. provider-specific 구현은 공급자·승인·credential·정책 결정 뒤 별도 작업. fake contract를 실 provider 검증으로 합산하지 않음.
- **수용 관측:** 앱에 게시됨과 앱 밖 도달 실패를 동시에 정확히 표현. 설정 없는 채널은 전송 완료를 반환하지 않음.
- **롤백:** 채널별 intake off, 기존 UNKNOWN 조정과 receipt 수신 유지. 실패 채널을 다른 외부 채널로 자동 우회하지 않음.
- **추가 수용 조건(2026-10-04 조사 반영):** 알림톡 공급자의 발송 수락을 고객 도달이나 고객 회신으로 기록하지 않는다. 또한 템플릿 심사 통과는 수신 관계와 발송 적정성을 보증하지 않으므로, 실행 계약은 템플릿 심사 결과를 수신 관계와 발송 적정성 검증으로 대체하지 않는다. 이 조건은 카카오 채널을 활성화하는 근거가 아니며, 카카오 보류(D68-12)는 그대로 유지한다. 근거: 국내화 조사 §국내 연동의 확인 결과 '카카오 알림톡' 행·§한국형 데이터와 대화 계약 표 뒤 문단(알림톡 심사 가이드).

### P68-K14 — 유형별 개선 제안·적용·철회·영향 재검토 (M4)

- **Dependencies:** P68-K08, P68-K11, P68-K12. **Effort:** 4~7 ideal dev-day, rough estimate.
- **M4 선행 조건(2026-10-08 PLAN_70 개정):** M4 착수 전에 PLAN_70 결정 6(soft memory DB 객체를 남기고 매니저 기억 저장소로 다시 쓸지)을 확정합니다. 재사용으로 정하면 PLAN_70 3.0 표의 D-43과 D-46을 함께 만듭니다. D-43은 보존 청소 훅의 구현체와 운영 주입입니다. 즉 `src/infrastructure/runtime/tick_maintenance.py`의 `retention_sweeper` 분기에 연결할 구현체를 만들고, `build_tick_runtime(memory_sweeper=…)`에 운영 호출자가 넘기며, `soft_memory_retention_ready`를 호출합니다. D-46은 동의 `purpose='agent_soft_memory'`를 쓰는 writer입니다. 삭제로 정하면 트리거 3개(`restrict_soft_memory_approval`, `restrict_soft_memory_consent_update`, `initialize_soft_memory_retention_health`), 함수 10개, 표 3개를 트리거, 함수, 표 순서의 DROP migration으로 지웁니다. 이 migration에 앞서 hosted DB의 행 수를 사람이 확인합니다. 현재 청소 훅은 운영에 구현체가 없어 항상 꺼져 있고(`/tick` 응답의 `soft_memory_retention_configured`가 false), K15는 이 훅이 살아 있다고 가정하지 않습니다.
- **시점 변경(2026-10-08 PLAN_70 0.4 A1):** 사용자가 매장 기억을 PLAN_70 Phase 5에서 구현하기로 정했습니다. 따라서 위 선행 조건(결정 6 확정, 재사용이면 D-43과 D-46 구현)은 M4가 아니라 PLAN_70 Phase 5 착수 전에 처리합니다.
- **기존 파일:** E03/E11, `src/infrastructure/api/notification_preferences.py`, `src/application/use_cases/flag_revised_standards.py`, `src/infrastructure/persistence/standard_confirmations.py`, `src/infrastructure/persistence/document_revisions.py`.
- **신규 제안:** `src/domain/entities/improvement_proposal.py`, `src/application/use_cases/review_manager_improvement.py`, `src/infrastructure/persistence/improvement_repository.py`, `src/infrastructure/api/manager_improvements.py`, `agent_improvement_proposals` stem.
- **행동:** kind별 writer/권한/유효기간/철회 의미 표 동결. preference는 본인 보고, fact는 출처/시점/충돌, procedure는 범위/버전, authority는 기존 정책 변경 승인. 모든 변경안에 before/after/impact digest. apply/revoke 후 영향받는 활성 Case 재검토를 K05/K07 경로에 멱등 예약. 후속 변경이 있으면 revoke가 단순 옛값 덮어쓰기가 되지 않게 expected-current-version 검증.
- **RED 제안:** `test/unit/domain/test_improvement_type_authority.py`, `test/integration/test_improvement_apply_revoke_pg.py`: 기준 M1→M2 권한, pending approval invalidation, 되돌리기 경합, 삭제 사실 재유입, 과거 완료 보존. **기존:** `test/integration/test_observation_to_grounding.py`, `test/unit/domain/test_observed_range.py`, `test/unit/domain/test_delegation_policy_compiler.py`.
- **GREEN·조립:** 신규 review service에 기존 preference/standard/policy writer를 주입. 각 type adapter가 적용 결과 ref와 affected-case inventory를 반환. 범용 agent_store.put을 authority writer로 사용하지 않음.
- **수용 관측:** 비긴급 18시 보고 선호 apply/revoke가 실제 report timing에 반영되고 긴급 보고는 유지. 사실 정정 후 영향 Case의 basis version이 새 버전으로 재검토되며 옛 승인 자동 재사용 없음.
- **롤백:** 제안 생성/apply off, 이미 적용된 변경 read/revoke 유지. 일괄 메모리 삭제나 기준 성숙도 강제 하향 대신 정본 철회 경로 사용.
- **추가 수용 조건(2026-10-04 조사 반영):** 적용한 개선안에는 근거 사건, 원인 분류, 적용 버전, 관찰 기간을 결속해야 하며, 적용 뒤 상태는 '관찰 중', '재발 확인', '효과 판단 자료 부족'으로 구분한다. 관찰 기간 안에 같은 원인 분류의 사건이 다시 발생하면 상태를 '재발 확인'으로 전환하고 새 사건을 연결한다. 또한 거절한 개선안과 같은 근거 집합으로 같은 변경안을 다시 생성하지 않으며, 새 근거가 추가된 경우에만 추가된 근거를 표시해 다시 제안할 수 있다. 개선 후보는 같은 원인 분류의 사건이 최소 건수 이상일 때만 생성하고, 기준에 못 미치면 생성을 생략하고 생략 사유를 기록한다. 최소 건수와 검토 주기는 계획 단계에서 임의로 정하지 않고 K17 비용 실측 뒤 정한다. 마지막으로 권한·절차 변경안의 검토 화면에는 고정된 합성 사례 집합(Q05 fixture와 같은 자료)에 대한 변경 전후 정책 판단 결과와 차이 원인을 현재 영향 업무 목록과 함께 표시해야 하며, 과거 사례에서 차이가 없다는 결과를 미래 입력의 안전 보장으로 표시하지 않는다. 이 조건은 자동 적용을 허용하지 않으며, 반복 승인을 권한 확대 근거로 사용하지 않는다. 근거: Gumloop 조사 A3·B3·B5.

### P68-K15 — 메모리 privacy·retention·purge (M4)

- **Dependencies:** P68-K02, P68-K14. **Effort:** 3~5 ideal dev-day, rough estimate.
- **기존 파일:** E10, `src/infrastructure/governance/store.py`, `src/infrastructure/api/governance.py`, `src/infrastructure/governance/return_artifact.py`, `src/infrastructure/composition/parts.py:379`, `src/infrastructure/runtime/checkpoint_retention.py`.
- **신규 제안:** `src/domain/services/agent_content_retention.py`, `src/infrastructure/governance/agent_content_scope.py`; `agent_voice_sessions_retention` stem의 retention 부분.
- **행동:** 원문 대화/전사/첨부/개인선호/사실/근거 ref/agent_store/checkpoint/trace의 실 데이터 흐름 inventory. 삭제 권한·보존·법정감사 예외를 기존 governance contract로 연결. 철회 즉시 retrieval 제외, 실제 bytes 파기와 검증은 job 결과로 따로 기록. old soft-memory retention sweeper를 살아있다고 가정하거나 이름만 복구하지 않음.
- **RED 제안:** `test/security/test_agent_content_retention_scope.py`, `test/integration/test_agent_content_purge_pg.py`: 타인/타매장 파기 차단, 정확 승인 selection, 삭제 후 검색·요약 재노출, 실패 재시도, tombstone 참조. **기존:** `test/integration/test_operation_evidence_retention_pg.py`, `test/security/test_checkpoint_retention_pg.py`, `test/security/test_model_gateway_privacy.py`.
- **GREEN·조립:** `parts.py:379` governance service에 새 data-class scope/adapter를 등록하고 기존 return/purge orchestration으로 전달. retention 상태를 책임 projection/재검토와 연결. 독립 스케줄러를 무작정 추가하지 않음.
- **수용 관측:** “잊기 요청 접수”와 “활성 검색 제외”와 “실제 파기 확인”을 구분. 감사 최소 ref 유지 이유를 읽을 수 있고 원문이 trace/재생 요약에 남지 않음.
- **롤백:** 신규 content ingestion off, 만료·파기·철회 작업은 유지. rollback으로 삭제 데이터 복원/재인입 금지.
- **추가 수용 조건(2026-10-04 조사 반영):** 연결된 외부 원천에서 접근 권한이 회수된 문서는 다음 동기화를 기다리지 않고 현재 소속 재검증 시점에 검색 대상에서 제외해야 한다. 원천 ACL을 즉시 확인할 수 없는 공급자의 문서는 '확인 필요' 상태로 표시한다. 다만 현재 PLAN68 범위에는 외부 문서 저장소 연결이 없으므로, 이 조건은 연결이 생길 때 적용하며 K15 완료 조건으로 실제 공급자 검증을 요구하지 않는다. 근거: Gumloop 조사 B4·D5.

- **감사 방식 차이 검토(D68-17, 2026-10-04):** mgr01 업무 근거 경로는 권한을 직접 확인하고 읽은 내용을 비공개 근거 행으로 남기지만, 다른 capability의 센서처럼 ToolPolicyGateway 사전 판단과 결과 감사 기록을 남기지 않는다. 따라서 이 작업은 근거 행의 보존 기간과 파기 범위를 감사 기록과 같은 기준으로 정하고, 감사 기록을 추가로 남겨야 하는지 판단해 결정 기록에 적어야 한다.

### P68-K16 — 음성 경계·어댑터·예산 (M5)

- **Dependencies:** P68-K03, P68-K04, P68-K15. **Effort:** 3~5 ideal dev-day, rough estimate.
- **기존 파일:** `src/domain/interfaces/ports/model_gateway.py`, E15, `src/infrastructure/composition/runtime.py:77` assistant model context, `src/infrastructure/storage/` 기존 adapter.
- **신규 제안:** `src/domain/entities/voice_session.py`, `src/infrastructure/api/manager_voice.py`, `src/application/use_cases/finalize_voice_input.py`, `src/infrastructure/voice/` provider-neutral adapter boundary; §1 voice port.
- **행동:** voice session↔conversation↔message 연결, bounded duration/size/sequence, cancel/finalize race, transcript version/confidence, 민감 숫자·이름·기한 확인. 미확정 transcription은 intent accept/approval 근거로 못 씀. raw media 보존/동의/provider 미결이면 실제 route 닫힘. text 경로는 계속 가능. provider 선정 강요 없이 fake+contract 단계와 실제 provider acceptance를 구분.
- **RED 제안:** `test/unit/application/test_voice_finalize_contract.py`, `test/integration/test_voice_session_api_pg.py`: partial chunk duplicate, 네트워크 중단, 취소 후 결과 도착, budget exhausted, 전사 수정 후 stale preview, 통화 종료 후 업무 존속. **기존:** `test/unit/test_assistant_call_ceiling.py`, `test/unit/observability/test_cost_budget.py`.
- **GREEN·조립:** API router→voice port→기존 conversation message 저장→intent 검토. 새 음성 provider client는 infra에서만 주입. 비용 reserve/reconcile/settle에 음성 사용량 carrier를 추가할 필요는 K01 budget 계약 확장으로 동기화.
- **수용 관측:** 음성 끊김이 기존 업무를 취소하지 않고 final transcript만 message로 수렴. 키/공급자 없으면 fake 성공 금지. user tap 없이 민감 응답 자동 음성 재생 없음(웹 lane와 교차 확인).
- **롤백:** 음성 flag off, 텍스트와 이미 접수된 책임 유지. 진행 session 취소/파기·예산 정산을 마친 뒤 adapter 제거.

### P68-K17 — 관측·예산·평가 통합 (M6)

- **Dependencies:** P68-K06, P68-K11, P68-K13, P68-K14. **Effort:** 3~5 ideal dev-day, rough estimate. event/metric contract는 K01, 계측은 각 작업에서 선행.
- **조건부 인수:** 실제 음성을 활성화하는 cohort는 P68-K16과 웹 음성·QA lane의 추가 인수를 요구한다. provider 미확정이면 텍스트 범위만 관측·예산 통합 및 제한된 cohort 인수를 진행할 수 있다. 그 결과를 음성을 포함한 PLAN_68 전체 완료로 표시하지 않는다.
- **기존 파일:** E15, `src/infrastructure/observability/`, `src/domain/interfaces/ports/eval_automation.py`, `src/infrastructure/model/budget_ledger.py`, `budget_reconciliation.py`, `monthly_budget.py`.
- **신규 제안:** `src/infrastructure/observability/manager_metrics.py`, `src/domain/services/manager_outcome_metrics.py`, `test/evals/manager_responsibility_cases.jsonl`(비식별 평가 fixture).
- **행동:** conversation→responsibility→case→wakeup→run→approval→outbox→receipt→report correlation을 opaque refs로 연결. due lag, 재개 성공/누락, 중복 effect 방지, UNKNOWN age, wrong completion, owner intervention, staff response burden, 완료당 비용, 개선 적용/철회 후 결과를 측정. trace actor_id/원문/전화번호 제외. self-host Langfuse 단일 sink; 평가 승격은 기존 PLAN_11 소유. 모델/음성/장기 재확인 budget ceiling, 무진전/반복연락 상한 포함.
- **RED 제안:** `test/unit/observability/test_manager_trace_links.py`, `test/security/test_manager_trace_privacy.py`, `test/integration/test_manager_budget_recovery_pg.py`: 누락 span, 원문·actor 유출, reserve 후 hard exit, UNKNOWN 비용 정산. **기존:** `test/unit/observability/test_trace_schema.py`, `test/security/test_trace_ref_opacity.py`, `test/security/test_trace_sink_destination.py`, `test/unit/observability/test_trace_delivery_guarantees.py`.
- **GREEN·조립:** 기존 `RuntimeTracePublisher`와 gateway budget 공급자에 carrier 추가. 신규 workflow 전용 sink/LLM evaluator 없음. M0 정의한 metric dimensions에 고카디널리티 개인정보를 넣지 않음.
- **수용 관측:** 흐름별 terminal event와 budget settlement가 조인 가능. export 장애는 사업 실행 성공으로 위장되지 않고 별도 delivery evidence에 남음. 효과 수치는 동일 업무 baseline·기간·분모·불확실성 포함, 본 계획에 미리 달성치를 쓰지 않음.
- **롤백:** 추가 exporter 경로 없음. 신규 metric만 비활성 가능하되 필수 authority audit와 budget enforcement 유지. 이벤트 schema를 삭제하지 않음.
- **추가 수용 조건(2026-10-04 조사 반영):** 업무 비용은 감지, 판단, 도구, 보고, 개선 검토의 5가지 항목으로 배분해야 하며, 같은 공급자 호출을 두 항목에 중복 계산하지 않는다. 변화가 없는 감지 회차의 비용도 누락하지 않으며, 재시도와 결과불명 호출의 비용은 해당 업무에 남긴다. 또한 실행 성공 수와 업무 완료 수는 별도 분모로 집계해야 한다. 점주 화면은 진행·대기·필요한 결정·결과를, 본사 운영 화면은 지연·미확정 효과·재발·비용을 같은 업무 ref에서 읽어 표시하며, 화면별로 별도 집계를 만들지 않는다. 근거: Gumloop 조사 A1·A4·B8.

### P68-K18 — 플래그·호환·schema rollback (M6)

- **Dependencies:** P68-K10, P68-K15, P68-K17. **Effort:** 3~5 ideal dev-day, rough estimate. flag 기본값·소유권은 M0부터 적용.
- **기존 파일:** `src/infrastructure/app_env.py`, `src/infrastructure/composition/config.py`, `runtime.py`, `parts.py`, `src/infrastructure/api/main.py`, `src/infrastructure/api/worker_main.py`, `scripts/db/migrate_storeos.py`.
- **신규 제안:** `src/domain/services/agent_manager_availability.py`, `src/infrastructure/runtime/agent_manager_flags.py`, `docs/release/plan68/backend-rollback.md`.
- **행동:** persistence/read, intent intake, autonomous wakeups, reports, improvement apply, voice의 독립 flag 제안. tenant allowlist·기존 entitlement·role·schema readiness를 모두 만족해야 활성. 최소한 intake off와 recovery/read/stop을 분리. 구버전 API/worker가 새 row를 처리하지 않도록 schema version gate. rollout은 expand→compatible reader→writer→consumer→pilot 순서, 실제 실행은 별도 승인된 작업.
- **RED 제안:** `test/integration/test_manager_compatibility_rollback_pg.py`, `test/unit/deploy/test_manager_worker_readiness.py`: old/new 혼합 프로세스, flag 변경 중 due, intake off 후 stop·receipt reconcile, unknown schema, rollback 후 재활성 replay. **기존:** `test/unit/deploy/test_automation_scheduler_entrypoint.py`, `test/readiness/test_trace_sink_gate.py`, `test/integration/test_outbox_cancel_race_pg.py`.
- **GREEN·조립:** API와 모든 worker builder가 동일 availability resolver를 읽음. schema 없는 prod에서 조용한 0건 성공 금지. 기존 assistant endpoint·manager read/control contract의 호환 inventory를 정리.
- **수용 관측:** 새 맡김 차단 뒤 기존 업무 조회·중지·UNKNOWN 조정·보존/파기는 계속 가능. 한 flag rollback이 paused/stopped 책임을 재활성화하지 않는다. 실제 provider·cloud·pilot 미검증은 분리된 잔여로 표시.
- **롤백:** 데이터는 보존한 채 writer/consumer admission을 순차 차단, lease drain과 outcome reconcile, 필요시 compatible 이전 image로 복귀. schema DROP·정책 자동복원·외부 효과 재실행은 rollback 수단이 아니다.

## 6. 구현 시 검증과 인수

현재 문서 작업에서는 어떤 RED 파일·migration·제품 코드도 만들거나 실행하지 않았다. 위 테스트명은 제안명이다. 구현할 때 각 K 작업의 RED를 먼저 재현하고 GREEN의 실제 composition caller를 함께 검증한다. helper 단독 초록은 제품 연결 증거가 아니다.

- 국소 변경은 해당 unit/integration/security와 static gate를 수행한다. ports·migration·공유 enum·새 route의 계약 변경은 `docs/HARNESS_PROTOCOL.md`의 full gate를 따른다. 각 작은 단계마다 같은 전체 suite를 중복 실행하지 않는다.
- PostgreSQL이 필요한 인수는 `STOREOS_REQUIRE_PG=1` 등 기존 테스트 규칙으로 skip을 성공과 구분한다. 환경 구성은 `docs/agents/e2e-control.md` 해당 절을 먼저 읽는다. hosted `.env` DSN을 전체 테스트에 주입하지 않는다.
- DB 저장·재개는 새 프로세스에서, RLS는 실제 app-role에서, concurrency는 두 worker에서, timeout/결과불명은 effect acceptance 후 응답 유실 위치에서 검증한다.
- 기존 테스트 수·과거 pass 수를 이번 계획의 증거로 가져오지 않는다. 각 실행에는 commit, 환경, command, exit code, collected/pass/fail/skip, logs, source→UI 관측, 미검증 external boundary를 남긴다.
- 웹 E2E는 별도 웹 lane의 설계 시나리오와 교차 연결한다. K04 접수, K06 재개, K09 승인, K10 중지, K11 완료 증거, K12 보고, K14 apply/revoke, K16 voice interruption을 UI mocking만으로 인수하지 않는다.
- 인수 기준은 설계 §13의 16개 시나리오다. 특히 “앱 종료 뒤에도 실제 이어짐”, “다음 확인 실패를 드러냄”, “결과불명 상태의 무중복 복구”, “직원 부담 증가 여부”, “범위가 같은 baseline 대비 비용/개입”을 독립 검증한다. 수치 통과선은 파일럿 결과를 보기 전에 정하고 임의 성과를 선언하지 않는다.

## 7. 외부 결정과 계획 리스크

| 항목 | 로컬 구현 가능 범위 | 보류가 막는 범위 |
|---|---|---|
| 첫 고객·첫 업무 조합 | typed 계약·세 업무 합성 fixture·기존 capability adapter | 실제 제품 우선순위/운영 효과 인수 |
| 직원 메시지·앱 밖 보고 provider | K09/K13 계약·fake·기존 outbox 접합 | 실제 발신·delivery/read 증거·비용·대체 책임자 |
| 음성 provider·동의·보존 | K16 port/session/text fallback·contract tests | 실제 오디오 전송·원음 보존·공급자 비용 인수 |
| 일반 work engine 게이트 평가/승인 생산자 | 기존 공백 표시·지원된 경로만 연결 | 미지원 업무를 일반 실행으로 확대 |
| LAB-01 사람 검수 | 기존 gate 유지·조회/준비 연결 | 노무 판단·실서비스 노출 확대 |
| 운영 배포·secret·pilot | 로컬 process/PG/adversarial gates | hosted readiness·실 고객 효과·출시 선언 |

가장 큰 위험은 새 기록 구조를 만든 뒤 소비자·재개·보고 caller가 빠져 “한가한 매니저”처럼 보이는 것이다. 각 작업의 GREEN 완료에는 writer, durable state, consumer, 실제 composition caller, 사용자에게 보이는 결과를 한 줄로 역추적할 수 있어야 한다.
