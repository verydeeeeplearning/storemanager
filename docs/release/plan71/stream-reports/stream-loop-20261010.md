# stream-loop 보고서: 무한 반복 방지 (D2-4)

작업 트리: `C:/Users/aquap/.codex/worktrees/p71-loop` (W 후보 m21 복사본), 전용 DB `storeos_p71_loop`.
상태: 완료. 구현과 검증을 마쳤고 미완료 항목은 '미완료·위험'에 적었습니다. 마이그레이션 0251은 쓰지 않았습니다.

## 목표
사용자 결정 D2-4(2026-10-10)는 모델·평가 예산을 작업마다 다르게 두되, 의미 없이 계속 도는 반복은 반드시 막으라는 것입니다.
이 흐름의 범위는 다음 네 가지입니다.
- 반복이 생길 수 있는 경로를 전수 조사해 표로 만듭니다.
- 상한이 없거나, 상한에 닿아도 같은 일을 다시 예약하는 경로를 RED 시험부터 쓰고 막습니다.
- 흩어진 상한 상수를 작업 종류별로 설정하는 한 곳으로 모으는 것을 검토합니다.
- 상한에 닿은 run의 이유가 trace와 활동 기록에서 보이게 합니다.
시스템 안전 상한만 다룹니다. 점주가 정하는 값(매장 월 비용 한도 등)은 `mset` 흐름의 범위입니다.
기존 결정(2026-08-19 비용 상한 해제, `test_no_self_imposed_token_caps.py`)을 유지하기 위해 토큰·비용 상한은 새로 만들지 않고 호출 횟수와 반복 횟수만 다룹니다.

## 반복 경로 전수표
조사 방법은 `src/` 전체에서 상한 이름(`max_*`, `*_LIMIT`, `attempt`, `retry`, `backoff`, `recursion_limit`, `budget_exhausted`)을 검색한 뒤, 반복을 일으키는 호출 고리마다 코드를 읽고 확인했습니다. 줄 번호는 이 작업 트리 기준입니다.
'조치' 열의 '신규'는 이번 흐름에서 RED 시험을 먼저 쓰고 막은 것이고, '충분'은 읽고 확인했으며 바꾸지 않은 것입니다.

### A. run 하나 안의 에이전트 루프

| # | 경로 (file:line) | 반복 단위 | 현재 상한 (값, 출처) | 상한에 닿았을 때 | 상한 없음? | 조치 |
|---|---|---|---|---|---|---|
| A1 | `src/infrastructure/agents/middleware/guardrails.py:47` `ModelCallBudget` | 부모 그래프의 모델 호출 | 400 (`agents/apps.py:58`). 매니저는 `min(400, max_turns=200)` (`composition/manager_agent.py:686`, `policy/postgres_policy_provider.py:53`). 체크포인트 메시지로 세므로 조각과 재개를 건너 누적 | `ModelCallLimitReachedError` → `tick_driver._limit_outcome`(`:429`)가 `budget_exhausted`로 종결. 운영 매니저 run은 `_handover_after_framework_limit`(`composition/manager_agent.py:262`)가 Case를 사람에게 인계 | 아니오 | 충분. 값은 `loop_limits.RUN_LIMITS`로 모았고 값은 그대로 |
| A2 | `middleware/runaway_brake.py:122` `RunawayBrakeMiddleware` | 같은 도구·같은 인자 연속 호출, 같은 호출·같은 결과 차례 | 30, 20 (`policy/postgres_policy_provider.py:74-75`) | `RepeatedToolCallLimitReachedError`, `NoProgressLimitReachedError` → `failed`, 운영 매니저는 인계 | 아니오 | 충분 |
| A3 | `agents/tick_driver.py:82` `AGENT_PIECE_MODEL_CALLS`, `_continue_after_piece:296` | 한 tick이 처리하는 조각 | 모델 호출 4회/조각 (`recursion_limit` 18~22) | 실패가 아니라 `agent.piece_limit` 대기로 돌려주고 다음 tick이 체크포인트에서 이어 감 | 조각 자체는 무한 재개이나 끝은 A1이 정함 | 충분 (A1이 끝을 보장) |
| A4 | `agents/apps.py:68` `SUBAGENT_MAX_MODEL_CALLS`, `agents/manager_agent.py:101` | 하위 에이전트 `task` 1회의 모델 호출 | 20 (사용자 결정 2026-10-08) | `GuardrailError`가 `task`를 지나 부모 `invoke`까지 올라와 run이 한도 초과로 끝남 | 아니오 | 충분 |
| A5 | 정책 `max_subagents=3` (`policy/postgres_policy_provider.py:408`), `application/run_context.py:168` | run 하나가 부르는 `task` 횟수 | 값은 있으나 **집행하는 코드가 `src/`에 없음** (`test_run_context_authority.py:430`도 같은 말을 함) | 해당 없음 | **예**. 부모 모델 호출 수(A1)와 하위 호출 수(A4)의 곱까지 열려 있음 | **신규**: `RunawayBrakeMiddleware`에 `task` 호출 수 상한 추가 (`subagent_calls`) |
| A6 | `kernel/policy_hook.py:899` `_quota_error` | 게이트웨이를 지나는 도구 호출 | run당 8, 테넌트 일당 1,000 (`policy/postgres_policy_provider.py:406-407`) | `tool quota exceeded` 거부 | 게이트웨이 밖 도구(`task` 등)는 해당 없음 | 충분 |
| A7 | `agents/manager_intelligence.py:226,252` (옛 해석·계획·재평가) | 짧은 모델 호출 | `min(max_turns, 4)`, `recursion_limit min(step_budget, 24)` | `ReassessmentStopped` 등으로 종료 | 아니오 | 충분. `MANAGER_AGENT_ENABLED`가 켜지면 조립되지 않음(C09 정리 대상) |
| A8 | `agents/dossier_graph_seam.py:85` `DOSSIER_MAX_MODEL_CALLS` | MON-03 dossier 초안의 모델 호출 | 40 (env `DEEP_AGENT_MAX_MODEL_CALLS` 1~400, `composition/runtime.py:2122`) | `budget_exhausted`로 job 종료 (`deep_agent_jobs.py:598`) | 아니오 | 충분 |

### B. run 큐와 tick

| # | 경로 | 반복 단위 | 현재 상한 | 상한에 닿았을 때 | 상한 없음? | 조치 |
|---|---|---|---|---|---|---|
| B1 | `kernel/run_queue.py:36` `DEFAULT_OUTER_RETRY_POLICY`, `failure_disposition:67`, `_recover_expired_leases:231` | 외부 재시도 (공급자·저장소 오류, lease 만료) | 최대 3회, 30초 지수 백오프 상한 300초. lease 만료도 1회 소모 | `terminal`이면 종결 확정, `run_tick(on_run_failed)`로 trace 종결 (C04) | 아니오 | 충분 |
| B2 | `runtime/tick.py:289` 쿼터 거부 `queue.release` | 일일 run 한도에 막힌 run을 매 tick 다시 claim | 한 회차 스캔 `min(100, limit*10)` (`tick.py:215`). 정책 `max_runs_per_day`, **0이면 제한 없음** (`runtime/tenant_quota.py` 수정 전 `if max_runs == 0`) | 거부 run은 닫히지 않고 다음 한국 날짜에 구동 (보류) | **예**. 정책이 0(기본값, `0015_phase2_platform.sql:78`)이면 하루 run 수에 상한이 없었음 | **신규**: 시스템 천장 2,000/일 (`loop_limits.SYSTEM_TENANT_DAILY_RUN_CEILING`) |
| B3 | `runtime/tick.py:195` `limit` | 한 회차가 구동하는 run 수 | 0~100 | 초과분은 다음 회차 | 아니오 | 충분 |
| B4 | 승인 대기 (`runtime/tick_maintenance.py` 만료 처리, `tick_driver.py:233-256` 승인 분기) | 사람 승인 대기 | 승인 기한 72시간(기본, `domain/interfaces/ports/runtime_control.py:232`), 만료 처리 | 만료 처리 | 아니오 | 충분 (사람 게이트) |

### C. tick 재예약: wakeup, 회차, 아침 점검, 후속 확인

| # | 경로 | 반복 단위 | 현재 상한 | 상한에 닿았을 때 | 상한 없음? | 조치 |
|---|---|---|---|---|---|---|
| C1 | `persistence/manager_agent_followups.py:316` `schedule_check` → `CASE_AGENT_FOLLOWUP` 약속 → `manager_agent_case_wakeups.py:107` `ensure_due` → 새 run → 다시 `schedule_check` | **후속 확인이 스스로를 다시 예약하는 고리** | 보존 기간(env 최대 31,536,000초, 약속 지평 366일 `wakeup_commitment.py:41`), 최소 간격 300초(`:40`), 같은 행동 3연속(`domain/services/manager_action_repetition.py:5`, DB 트리거 0190) | 3연속 같은 서명이면 인계. **서명이 번갈아 나오면(읽기, 대기, 읽기, 대기) 잡히지 않음** | **사실상 예**. 하루 288회, 보존 기간 동안 계속 가능 | **신규**: 후속 확인 고리 판정 (24시간 안에 서명 순서열이 같은 후속 run 3회, 또는 한 Case에서 24시간에 48회) → 같은 트랜잭션에서 사람 인계, 예약 미생성 |
| C2 | `domain/entities/wakeup_claim.py:32` `DEFAULT_MAX_CLAIM_ATTEMPTS`, `consume_manager_agent_inputs.py:44,115` | 약속 claim 시도 | 3 | ATTENTION → `handover_due`(`:121`)로 사람 인계 | 아니오 | 충분 |
| C3 | `domain/entities/source_event_receipt.py:23` | 원천 수신 처리 | 3 | quarantine | 아니오 | 충분 |
| C4 | `domain/entities/manager_native_responsibility.py` `plan_native_round`, `manager_recurring_intent.py:30` | 반복 책임의 회차(매시간 등) | 사람이 접수한 검토 기간 ≤ 366일, 간격 ≥ 300초, 밀린 회차는 최신 1개로 합침, 중지 가능 | 기간이 끝나면 회차 없음 | 아니오 (접수한 값이 상한) | 충분. 정상 반복이라 막지 않음. 회차마다 새 Case |
| C5 | `domain/entities/manager_morning_check.py` | 아침 점검 | 매장·한국 날짜당 1건(`morning_day_id`), 월 비용 한도는 run 생성 전에 판단 | 한도면 run을 만들지 않고 `budget_exhausted` 기록 | 아니오 | 충분 |
| C6 | `runtime/automation_scheduler.py:126-138` | 사용자가 등록한 cron | 분 단위 멱등 키 | 같은 분은 run 1개 | cron 간격 하한 검증 없음(매분 가능) | B2 천장이 최종 방어 |
| C7 | `0187_plan70_operational_manager_wakeups.sql` `agent_manager_deadline_sources` | 지원사업 마감 알림 | `days_left ∈ {3,7}` | 각 1회 | 아니오 | 충분 |

### D. outbox, saga, 작업 큐

| # | 경로 | 반복 단위 | 현재 상한 | 상한에 닿았을 때 | 상한 없음? | 조치 |
|---|---|---|---|---|---|---|
| D1 | `outbox/worker.py:34` `MAX_ATTEMPTS`, `:513` | 외부 발송 재시도 | 3 | `dead_letter` + `emit_outbox_dead_letter`(`:504`,`:528`). 영구 실패는 즉시 | 아니오 | 충분 |
| D2 | `outbox/worker.py:656` `_defer_dispatch` | 샌드박스 조정 대기(시도 횟수를 소모하지 않음, `attempts-1`) | 횟수 상한 없음. 승인 기한 `execute_before`가 claim 조건(`:414`) | 기한이 지나면 claim 제외, `expired_unexecuted` | 횟수는 예, 시각은 아니오 | 위험으로 기록 (`execute_before`는 승인 경로 행에 항상 채워짐) |
| D3 | `outbox/aggregate_saga.py:149-214`, `domain/value_objects/approval_saga.py:133` | saga step 재시도 | step마다 `max_attempts` 1~10 | `dead_letter` | 아니오 | 충분 |
| D4 | `agents/deep_agent_jobs.py:194`, `evaluation/golden_jobs.py:133`, `okf/ingest_worker.py:61` | 비동기 job 재시도 | 3 (dossier는 env 1~10), 마감 시각 | `failed`/`timed_out`/`budget_exhausted` | 아니오 | 충분 |
| D5 | `model/resilient_provider.py:47` | 모델 공급자 일시 오류 | 2회 + 지수 백오프 | 오류를 올려 B1이 받음 | 아니오 | 충분 |

### E. 점주 질문과 재개

| # | 경로 | 반복 단위 | 현재 상한 | 상한에 닿았을 때 | 상한 없음? | 조치 |
|---|---|---|---|---|---|---|
| E1 | `manager_agent_followups.py:565` `ask_owner` (terminal) | 질문 → 점주 답 → 새 run | 질문은 terminal이라 run이 끝나고, 다음 run은 점주 입력이 있어야 열림 | 사람이 게이트 | 아니오 | 충분 |
| E2 | `domain/entities/manager_conversation.py:263` `claim_message_processing` | 같은 메시지 재처리 | 3(조립에서 1~20). 메시지당 run 1개 바인딩(`bound_run`) | `FAILED` | 아니오 | 충분 |
| E3 | `domain/services/staff_contact_delivery.py:84` | 직원 연락 발송 | 3, 연락마다 점주 승인 | `dead_letter` | 아니오 | 충분 (사람 게이트) |

### F. 테넌트 한도

| # | 경로 | 현재 상한 | 비고 |
|---|---|---|---|
| F1 | `runtime/tenant_quota.py` 일일 run | 정책 값, 비어 있으면 시스템 천장 2,000 (신규) | B2 |
| F2 | `model/monthly_budget.py:84-86` 월 모델 예산 | 정책 0이면 **닫힘**(모델 호출 불가), run 비용 상한은 월 한도로 낮춤(`policy/postgres_policy_provider.py:281`) | 점주가 정하는 값은 `mset` 흐름 |
| F3 | run당 `max_cost_krw` | 사실상 해제(`UNCAPPED_COST_KRW`, `:70`) | 2026-08-19 사용자 결정. 건드리지 않음 |

## 설계 결정

### 1. 의미 없는 반복의 판단 기준
한 run 안의 반복은 이미 세 가지로 막혀 있습니다(모델 호출 상한, 같은 도구·같은 인자 연속 호출, 같은 호출·같은 결과 차례 반복). 이번에 새로 판단한 대상은 run을 건너 이어지는 반복입니다. 기준은 '진척이 없는 반복'이며, 다음 두 경우로 정의합니다.
- 입력이 같은 후속 run의 되풀이: 같은 Case에서 후속 run이 읽은 자료의 상태와 한 행동의 순서(서명 순서열)가 같고, 그 run이 24시간 안에 3번 이어지며, 매번 다음 확인을 다시 예약하는 경우입니다. 세 번째 예약을 막고 사람에게 넘깁니다. 읽기와 대기를 번갈아 하는 고리도 서명 순서열이 같아서 잡힙니다.
- 후속 확인 횟수: 입력이 달라 보여도 한 Case의 후속 확인 예약이 24시간에 48번을 넘는 경우입니다. 최소 간격이 300초이므로 막지 않으면 하루 288번까지 돌 수 있습니다.

막지 않는 것은 다음과 같습니다. 반복 책임의 회차(매시간 등)는 회차마다 새 Case이고 사람이 접수한 기간이 상한이므로 대상이 아닙니다. 하루에 한 번 도는 정상 주기와, 입력이 바뀌며 진행되는 후속 확인도 막지 않습니다. 시험(`test_followups_whose_input_changed_are_not_a_loop`, `test_a_daily_cadence_is_not_a_loop`, `test_the_48th_followup_check_in_a_day_is_still_allowed`, `test_followup_checks_older_than_a_day_do_not_count`)이 이 경계를 고정합니다.
3, 24시간, 48은 판단 값입니다. 사용자 결정이 아니므로 `loop_limits.FOLLOWUP_LOOP_LIMITS` 한 곳에서 조정합니다.

### 2. 후속 확인 고리 판정은 마이그레이션 없이 `schedule_check` 안에서 한다
처음에는 기존 행동 선택 장치(`agent_manager_action_choices`)에 판정을 얹으려 했습니다. 그러나 DB 트리거 `require_manager_action_choice`가 `handed_over` 행을 '같은 서명 3번째'에만 허용합니다. 후속 확인 고리는 서명이 번갈아 나올 수 있어 이 트리거와 맞지 않습니다. 트리거를 고치면 마이그레이션 0251이 필요하고, 기존 반복 행동 센서가 함께 흔들립니다. 그래서 `schedule_check`가 이미 쓰는 단일 트랜잭션 안에서 이력을 읽어 판정하고, 고리면 같은 트랜잭션에서 `_hold_in_transaction(action="handover")`를 호출합니다. 인계 영수증, 감사 기록, Case 상태 전이는 기존 인계 경로를 그대로 쓰고, 예약 약속은 만들지 않습니다. 이 결정으로 예약된 마이그레이션 0251은 쓰지 않았습니다.
인계 영수증의 `tool_call_id` 접두사(`repeated-followup:`, `followup-rate:`)가 이유를 담습니다. 감사 기록의 `diff_ref.reason_code`에도 같은 이유가 남습니다.

### 3. 상한을 한 곳에 모은다 (`src/domain/services/loop_limits.py`)
- `RUN_LIMITS`는 작업 종류(`WorkKind`: 온라인 에이전트, 매니저 대화, 매니저 운영, dossier, 매니저 지능)별로 모델 호출 수, 하위 에이전트 모델 호출 수, 하위 에이전트 `task` 호출 수를 둡니다.
- 값은 모으기 전의 코드 상수와 같습니다(400/20/3, dossier 40, 매니저 지능 4). 동작은 바꾸지 않았고, 종류별로 다르게 두려면 표의 행만 고치면 됩니다.
- 기존 이름(`DEFAULT_MAX_MODEL_CALLS`, `SUBAGENT_MAX_MODEL_CALLS`, `DOSSIER_MAX_MODEL_CALLS`)은 표에서 읽는 별칭으로 남겼습니다. 센서 `test_run_limit_registry.py`가 세 가지를 지킵니다. 별칭 값이 표와 같다, `ModelCallBudget`을 숫자 리터럴로 만들지 않는다, 표의 모든 행을 읽는 조립이 있다.
- 시스템 안전 상한만 둡니다. 토큰·비용 상한은 두지 않습니다(2026-08-19 결정, `test_no_self_imposed_token_caps.py`). 매장 월 비용 한도는 `mset` 흐름의 범위라서 건드리지 않았습니다.

### 4. 정책 `max_runs_per_day`가 0일 때의 시스템 천장
기본 정책 값이 0이고, 이전에는 0이 '제한 없음'이었습니다. 스스로를 다시 예약하는 고리가 하루에 무한히 run을 만들 수 있었습니다. 이제 0이면 시스템 천장 2,000건/한국 날짜를 적용하고, 0보다 큰 값이면 그 값을 따릅니다. 2,000은 정상 사용량(매장 10곳에서 하루 수백 건)의 몇 배이고, 5분 간격 고리 하나(하루 288건)를 여러 개 겹쳐도 후속 확인 횟수 상한이 먼저 걸립니다. 천장에 닿은 run은 닫지 않고 기존 쿼터 거부와 같이 풀어 두어 다음 한국 날짜에 구동됩니다. tick은 거부된 run 수를 경고 로그로 남깁니다.

### 5. 하위 에이전트 `task` 호출 수 집행
정책 `max_subagents`(3)는 값만 있고 집행하는 코드가 없었습니다. 인자를 조금씩 바꿔 `task`를 부르면 '같은 호출 반복' 제동도 피해 가므로 횟수 자체를 셉니다. `RunawayBrakeMiddleware`가 `task` 도구 호출을 현재 호출까지 세고(한 메시지의 병렬 호출 포함), 상한을 넘는 요청에서 `SubagentCallLimitReachedError`(`limit_kind="subagent_calls"`)를 냅니다. 정책 값이 0이면 '값 없음'으로 읽어 작업 종류의 기본값을 쓰며 무제한으로 읽지 않습니다. 이 오류는 `RunLimitReachedError`의 하위라서 기존 경로가 그대로 처리합니다: 일반 run은 `budget_exhausted`로 종결하고, 운영 매니저 run은 `_handover_after_framework_limit`로 사람에게 인계합니다.

### 6. 한도에 닿은 이유를 trace와 활동 기록에 보이게 한다
인계로 끝난 run은 `cancelled`로 닫히고, `cancelled`는 `guardrail.block`을 내는 종료 사유(`_GUARDRAIL_TERMINATIONS`)가 아닙니다. 그래서 한도 때문에 멈췄는데 trace에는 그냥 취소로만 보였습니다. `_record_loop_guard_block`이 인계 영수증의 호출 id 접두사에서 이유(`loop_guard_reason`)를 읽어 C04 경로로 `guardrail.block`을 냅니다. `payload_ref`는 `loop-guard:<이유>`, 종료 사유는 이유별로 `LOOP_GUARD_TERMINATION`(모델 호출·하위 호출·후속 확인 횟수는 `budget_exhausted`, 같은 것의 반복은 `stalled`, 진척 없음은 `no_progress`)을 씁니다. 일반 인계(사람이 판단해야 하는 경우)는 한도가 아니므로 내지 않습니다. 영수증 읽기 실패는 run을 죽이지 않고 예외 종류만 로그에 남깁니다. 활동 기록은 인계 감사 행(`manager.agent.handover`)의 `diff_ref.reason_code`가 같은 이유를 담습니다.
매니저 대화 run과 일반 에이전트 run은 한도에 닿으면 `failed`나 `budget_exhausted`로 끝나므로 기존 C04 경로가 이미 `guardrail.block`을 냅니다.

## 변경 파일
신규 6개, 수정 19개이며 모두 25개입니다. 마이그레이션은 없습니다.

| 파일 | 구분 | 내용 |
|---|---|---|
| `src/domain/services/loop_limits.py` | 신규 | `WorkKind`, `RunLimits`, `RUN_LIMITS`, `run_limits`, 일일 천장, 후속 확인 고리 판정(`assess_followup_chain`), 인계 호출 id와 이유 변환, `LOOP_GUARD_TERMINATION` |
| `src/domain/errors/__init__.py` | 수정 | `FollowupLoopStopped` 추가 |
| `src/domain/agents/errors.py` | 수정 | `SubagentCallLimitReachedError` 추가 |
| `src/application/use_cases/manager_agent_followups.py` | 수정 | `handover_after_limit`이 `FRAMEWORK_LIMIT_KINDS`를 받음 |
| `src/infrastructure/persistence/manager_agent_followups.py` | 수정 | `schedule_check` 고리 판정과 인계, `_followup_loop_reason`, `_audit`·`_hold_in_transaction`의 `reason_code`, 인계 이유 집합 |
| `src/infrastructure/agents/tools/manager_case_followups.py` | 수정 | `schedule_check` 도구가 `FollowupLoopStopped`를 `needs_takeover` 응답으로 변환 |
| `src/infrastructure/agents/middleware/runaway_brake.py` | 수정 | `task` 호출 수 상한, `from_control(kind=)` |
| `src/infrastructure/agents/tick_driver.py` | 수정 | `_LIMIT_TERMINATION["subagent_calls"]` |
| `src/infrastructure/agents/apps.py` | 수정 | 상한 상수를 `RUN_LIMITS`에서 읽음 |
| `src/infrastructure/agents/dossier_graph_seam.py` | 수정 | 같은 방식 |
| `src/infrastructure/agents/manager_intelligence.py` | 수정 | 리터럴 4를 `MANAGER_INTELLIGENCE` 행으로 교체 |
| `src/infrastructure/composition/manager_agent.py` | 수정 | 작업 종류별 상한 연결, `subagent_calls` 인계, `_record_loop_guard_block` |
| `src/infrastructure/runtime/tenant_quota.py` | 수정 | 정책 0이면 시스템 천장 적용 |
| `src/infrastructure/runtime/tick.py` | 수정 | 천장·쿼터 거부 경고 로그 |
| `test/unit/domain/test_loop_limits.py` | 신규 | 33개 |
| `test/unit/agents/test_run_limit_registry.py` | 신규 | 센서 3개 |
| `test/unit/infrastructure/test_manager_agent_loop_guard_trace.py` | 신규 | 13개 |
| `test/integration/test_manager_followup_loop_guard_pg.py` | 신규 | 7개 (실 PG, 실 그래프 포함) |
| `test/integration/test_tenant_run_ceiling_pg.py` | 신규 | 5개 (실 PG) |
| `test/unit/agents/test_runaway_brake.py` | 수정 | `task` 상한 시험 추가 |
| `test/unit/agents/test_run_limits.py` | 수정 | 한도 종류 집합에 `subagent_calls` |
| `test/unit/agents/test_manager_case_followup_tools.py` | 수정 | 고리 인계 JSON 시험 |
| `test/unit/application/test_manager_agent_followups.py` | 수정 | 모든 한도 종류를 받는지 시험 |
| `test/unit/infrastructure/test_manager_agent_limit_handover.py` | 수정 | `subagent_calls` 인계 |
| `test/unit/infrastructure/test_manager_agent_followups.py` | 수정 | 가짜 커서에 `fetchall`과 `count(*)` 응답 추가 (고리 판정이 이력을 읽기 때문) |

## RED 증거
시험을 먼저 쓰고 구현 전에 실패하는 것을 확인했습니다. 로그는 `scratchpad`에 있습니다.

| 대상 | 로그 | 결과 |
|---|---|---|
| 후속 확인 고리 (`test_manager_followup_loop_guard_pg.py`) | `loop_red_followup_pg.log` | EXIT=1, 2 failed, 4 passed. `test_three_identical_followup_runs_in_a_day_end_in_a_human_handover`와 `test_48_followup_checks_in_a_day_end_in_a_human_handover`가 `DID NOT RAISE` (세 번째와 48번째 이후에도 그냥 예약됨) |
| 일일 run 천장 (`test_tenant_run_ceiling_pg.py`) | `loop_red_ceiling_pg.log` | EXIT=1, 3 failed, 2 passed. 정책 0에서 `runs_started=2001`도 허용, tick이 천장 초과 run을 구동 |
| `task` 호출 수 상한 (`test_runaway_brake.py`) | 로그 미보관 | 상한 시험이 `SubagentCallLimitReachedError` 없이 모두 실행되어 실패 (구현 전에는 오류 클래스와 생성자 인자가 없음) |
| 상한 레지스트리 (`test_run_limit_registry.py`) | 로그 미보관 | 2 failed, 1 passed. `manager_intelligence.py`의 리터럴 4, 쓰는 곳이 없는 `WorkKind` 4개 |
| trace 가시성 (`test_manager_agent_loop_guard_trace.py` 등) | `loop_red_trace.log` | 수집 단계 ImportError (`_record_loop_guard_block` 없음). `test_manager_agent_limit_handover.py[subagent_calls]`와 `test_automatic_limit_handoff_accepts_every_framework_limit_kind`는 2 failed, 12 passed |

## GREEN 증거
모든 명령은 `source scratchpad/loop_env.sh` 후 작업 트리 `C:/Users/aquap/.codex/worktrees/p71-loop`에서 `uv run --frozen --no-sync`로 실행했습니다(`STOREOS_REQUIRE_PG=1`, DB `storeos_p71_loop`). 파이프로 종료 코드를 잃지 않도록 로그에 `EXIT=`를 남겼습니다.

| 검증 | 명령 범위 | 결과 | 로그 |
|---|---|---|---|
| 새 시험 | `test_loop_limits.py`, `test_run_limit_registry.py`, `test_manager_agent_loop_guard_trace.py` | 49 passed | (터미널) |
| 단위 시험 | `test/unit/{agents,domain,application,infrastructure,observability,runtime,model,policy}` | 4586 passed, 2 skipped, 1 xfailed, EXIT=0 | `loop_green_unit2.log` |
| PG 시험 1차 | 아래 15개 파일 | 98 passed, 1 failed, 2 errors, EXIT=1 (1001초) | `loop_green_pg.log` |
| PG 재실행 | 위 3건 | 3 passed 1 failed, 이어서 해당 파일 전체 2 passed | `loop_green_pg_rerun.log`, `loop_green_pg_rerun2.log` |
| harness | `test/harness` 전체 | 840 passed, 2 skipped, 5 failed, EXIT=1 (아래 설명) | `loop_green_harness.log` |
| ruff | 변경 25개 파일 `ruff check`, `ruff format --check` | 모두 통과, EXIT=0 | (터미널) |
| mypy | 변경한 `src` 14개 파일 | Success: no issues found in 14 source files, EXIT=0 | `loop_mypy.log` |

PG 시험 파일: `test_agent_piece_limit_pg`, `test_manager_agent_action_choice_graph_pg`, `test_manager_agent_action_choices_pg`, `test_manager_agent_composition_pg`, `test_manager_agent_followups_pg`, `test_manager_agent_operational_recovery_pg`, `test_manager_agent_repeated_action_graph_pg`, `test_manager_agent_trace_cost_pg`, `test_manager_followup_loop_guard_pg`(7), `test_tenant_quota`, `test_tenant_run_ceiling_pg`(5), `test_tick_runtime`, `test_manager_morning_check_graph_pg`, `test_manager_native_round_graph_pg`, `test_manager_deadline_native_graph_pg`.

### 실패와 오류의 원인 (모두 확인함)
1. 단위 시험 첫 실행에서 2건이 실패했고 이번 변경이 원인이었습니다. 둘 다 시험 대역을 고쳐 해결했습니다. 재실행 결과는 위 표의 4586 passed입니다.
   - `test_manager_agent_followups.py`의 가짜 커서에 `fetchall`이 없었습니다. 후속 확인 고리 판정이 이력을 읽기 때문입니다. 이력이 없는 응답을 하는 `fetchall`과 `count(*)` 분기를 가짜에 추가했습니다.
   - `test_trace_record_is_not_fatal.py`의 대역 센서가 새 tracer 대역(`_Tracer`)에 `record_many_guarded`가 없다고 알렸습니다. 대역에 해당 메서드를 추가했습니다.
2. PG 1차의 오류 2건(`test_driving_the_same_run_again_adds_no_trace_event_and_no_ledger_row`, `test_tick_skips_checkpoint_and_report_when_lease_reclaimed_during_driver`)은 `psycopg.errors.OutOfMemory: out of shared memory, increase max_locks_per_transaction`이었습니다. 같은 PG 서버를 다른 흐름의 시험도 쓰는 환경 문제이고, 재실행에서 통과했습니다.
3. PG 1차의 실패 1건(`test_full_manager_parent_witnesses_exclude_real_research_child_reads[margin-research]`)은 `PermissionDenied: operational source scope or retention changed`였습니다. 시험 준비가 47초 걸리는 부하 상태에서 입력 유효 시간(`value.expires_at`)이 지나 생긴 시간 의존 실패입니다. 재실행에서 다른 매개변수가 같은 이유로 한 번 더 실패했고, 부하가 줄어든 뒤 파일 전체 2건이 통과했습니다. 이번 변경 경로(`schedule_check`, 상한 연결)와 무관합니다.
4. harness의 5건 실패는 모두 `test_memory_citations_resolve.py`이며 원인은 `FileNotFoundError: .../src/application/use_cases/manager_instruction_conflicts.py`입니다. 이 작업 트리는 W 후보 m21의 복사본이고 그 파일은 정리(삭제)되었는데 git 추적 목록에는 남아 있어서 생긴 것입니다. 이번 흐름이 건드린 파일이 아니며 다른 harness 시험(`TESTING.md` 개수 센서 포함)은 통과했습니다. 통합할 때 정리 커밋이 들어오면 사라집니다.

### 핵심 시험이 실제로 보여 주는 것
- `test_a_looping_followup_ends_the_whole_run_through_the_real_graph`(실 PG, 실 그래프): 모델이 `schedule_check`를 부르면 고리 판정, 사람 인계, 그래프 종료까지 이어지고 모델 호출은 1번뿐이며 예약 약속은 0건입니다. 인계 영수증 접두사는 `followup-rate:`, 감사 행 이유는 `followup_rate`, Case 상태는 `NEEDS_TAKEOVER`입니다. 같은 시험이 실제 영수증으로 `_record_loop_guard_block`을 호출해 `guardrail.block`(`payload_ref=loop-guard:followup_rate`, 종료 사유 `budget_exhausted`)이 나오는 것까지 확인합니다.
- 정책 값이 0인 테넌트가 2,000번째 run까지는 허용되고 2,001번째는 거부되며, 정책이 2,500이면 그 값을 따릅니다.

## 미완료·위험
아래는 알고 남긴 것입니다. 모두 이번 범위 안에서 새로 만든 위험이 아니라 기존 경로의 한계이거나 판단 값입니다.

1. outbox 지연(`outbox/worker.py` `_defer_dispatch`)은 횟수 상한이 없고 승인 기한(`execute_before`)이라는 시각 상한만 있습니다. 승인 경로 행에는 항상 값이 채워진다고 읽어서 막지 않았습니다. 기한이 비어 있는 행이 생기는 경로가 있으면 무한 지연이 가능합니다.
2. 판단 값은 사용자 결정이 아닙니다. 일일 천장 2,000, 같은 입력 후속 run 3회, 판정 창 24시간, 후속 확인 48회는 `loop_limits.py`의 값 한 곳에서 조정합니다. 값을 바꾸면 `test_loop_limits.py`와 PG 시험의 경계 값이 함께 바뀝니다.
3. 대시보드는 정책 값을 그대로 보여 줍니다. 정책이 0이면 시스템 천장 2,000이 적용되지만 화면에는 0으로 보입니다.
4. 일일 천장에 닿은 run은 닫히지 않고 풀려서 다음 한국 날짜까지 매 tick에 다시 claim됩니다(기존 쿼터 거부와 같은 동작). tick이 경고 로그를 남기지만 점주에게 알리는 경로는 없습니다.
5. 사용자가 등록한 cron(`automation_scheduler.py`)은 간격 하한을 검증하지 않아 매분도 등록할 수 있습니다. 일일 천장이 마지막 방어입니다.
6. 후속 확인 고리 판정은 24시간 안의 행동 선택 행을 최대 600행까지 읽습니다. 행동이 매우 잦은 Case는 오래된 쪽이 잘리지만, 그 경우도 48회 상한이 먼저 걸립니다.
7. `guardrail.block`의 한도 이유는 운영 매니저 run(인계로 끝나는 경로)에서 새로 보입니다. 이유를 점주 화면의 활동 기록 문구로 번역하는 것은 하지 않았습니다. 감사 행의 `reason_code`로만 남습니다.
8. 실제 모델을 쓰는 장기 실행으로 `task` 상한 3이 정상 조사를 막는지는 측정하지 못했습니다. 정책 `max_subagents`가 3이고 그 값을 그대로 집행한 것입니다. 정상 조사가 3번을 넘는 업무가 있으면 정책 값을 올립니다.
9. 전체 `test/integration` 스위트와 Playwright는 이 흐름의 규칙상 돌리지 않았습니다. 영향받는 PG 시험만 실행했습니다(GREEN 증거 참조).

## 통합 시 주의
공유 파일의 변경 범위입니다. 다른 흐름이 같은 파일을 고쳤으면 아래 함수만 겹치는지 확인하면 됩니다. 신규 파일 6개(`loop_limits.py`와 시험 5개)는 충돌하지 않습니다.

| 파일 | 변경한 함수·위치 |
|---|---|
| `src/infrastructure/composition/manager_agent.py` | 모듈 상단 import(`logging`, `loop_limits`)와 `_log`. `_handover_after_framework_limit`의 `reasons` 사전에 `agent.limit.subagent_calls` 한 줄. 새 함수 `_record_loop_guard_block`(`_merge_consumption` 바로 앞). `_drive_manager_agent` 안: `DEFAULT_MAX_MODEL_CALLS` import 삭제, `operational` 아래에 `kind` 변수 추가, `RunawayBrakeMiddleware.from_control(context.control, kind=kind)`, `max_model_calls=min(run_limits(kind).model_calls, ...)`, 인계 직후 `_record_loop_guard_block` 호출 |
| `src/infrastructure/persistence/manager_agent_followups.py` | `schedule_check`(고리 판정과 인계, 트랜잭션 바깥에서 `FollowupLoopStopped`를 올림), 새 메서드 `_followup_loop_reason`, `_audit`와 `_hold_in_transaction`의 `reason_code` 매개변수, 상수 `_HANDOVER_REASONS`, `handover_after_limit`의 허용 집합. `handover`와 사전 검증의 이유 집합은 `_HANDOVER_REASONS`로 통일 |
| `src/application/use_cases/manager_agent_followups.py` | `handover_after_limit`의 허용 집합과 import 한 줄 |
| `src/infrastructure/agents/middleware/runaway_brake.py` | 생성자(`max_subagent_calls`), `from_control(kind=)`, 속성 `max_subagent_calls`, `_check`와 새 메서드 `_check_subagents`, 상수 `SUBAGENT_TOOL`, 머리말 문서 |
| `src/infrastructure/agents/tools/manager_case_followups.py` | `schedule_check` 도구 본문의 `FollowupLoopStopped` 처리 |
| `src/infrastructure/agents/tick_driver.py` | `_LIMIT_TERMINATION` 사전 항목과 머리말 문서 두 줄 |
| `src/infrastructure/agents/apps.py` | `DEFAULT_MAX_MODEL_CALLS`, `SUBAGENT_MAX_MODEL_CALLS` 정의 두 줄과 import 한 줄 |
| `src/infrastructure/agents/dossier_graph_seam.py` | `DOSSIER_MAX_MODEL_CALLS` 정의 한 줄과 import 한 줄 |
| `src/infrastructure/agents/manager_intelligence.py` | `ModelCallBudget(...)` 호출 한 곳과 import 한 줄 |
| `src/infrastructure/runtime/tenant_quota.py` | 쿼터 예약 함수의 상한 계산(`policy_cap`, `max_runs`)과 단일 upsert, `RunQuotaReservation.system_ceiling` 필드 |
| `src/infrastructure/runtime/tick.py` | 구동 루프 뒤의 `quota_denied` 경고 로그 한 블록 |
| `src/domain/errors/__init__.py` | `FollowupLoopStopped` 클래스와 `__all__` 항목 |
| `src/domain/agents/errors.py` | 파일 끝에 `SubagentCallLimitReachedError` 추가 |

통합할 때 확인할 점은 다음과 같습니다.
- 다른 흐름이 `_drive_manager_agent`나 `schedule_check`를 고쳤다면 위 호출 순서(인계, 그다음 `_record_loop_guard_block`, 그다음 `_record_terminal_events`)와 `schedule_check`의 '예외를 트랜잭션 밖에서 올린다' 구조를 유지해야 합니다. 예외를 트랜잭션 안에서 올리면 인계 기록이 롤백됩니다.
- 새 `WorkKind`나 새 한도 종류를 추가하는 흐름은 `loop_limits.RUN_LIMITS`와 `FRAMEWORK_LIMIT_KINDS`, `tick_driver._LIMIT_TERMINATION`, `_handover_after_framework_limit`의 사전을 함께 고쳐야 합니다. 앞의 둘과 `_LIMIT_TERMINATION`은 센서 시험이 불일치를 잡고, `_handover_after_framework_limit`의 사전은 `test_manager_agent_limit_handover.py`의 매개변수 목록으로 확인합니다.
- `TESTING.md`의 시험 개수 센서가 새 시험 파일 때문에 실패하면 개수를 갱신해야 합니다(GREEN 증거의 harness 결과 참조).
- 마이그레이션 번호 0251은 쓰지 않았으므로 다른 흐름이 그대로 쓸 수 있습니다.
