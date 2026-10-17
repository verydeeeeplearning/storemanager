# F03 결원 생애주기 구현 지도 (선정 제안 이후)

조사 대상: `C:\Users\aquap\.codex\worktrees\plan70-phase6\내 가게 매니저` (이하 W). 경로는 W 기준 상대 경로입니다.
성격: 읽기 전용 조사입니다. 코드와 문서를 수정하지 않았습니다.
줄 번호는 W의 현재 파일 기준입니다. `docs/release/plan70/**` 문서가 적은 줄 번호(예: schedules.py:4892)는 다른 시점의 줄이라 어긋납니다.
표기: '추측'이라고 적은 문장만 코드로 확인하지 못한 판단입니다. 나머지는 파일을 직접 읽거나 grep으로 확인한 사실입니다.

## 절 목록

1. 질문 1. 선정 제안 승인 뒤 근무표를 실제로 바꾸는 코드
2. 질문 2. 같은 결원에 대한 복수 후보 선정 제안 차단 규칙
3. 질문 3. 철회, 이의, 승인 거절의 상태 반영
4. 질문 4. 직원 회신이 매니저 Case를 깨우는 경로와 매니저 에이전트 도구
5. 구현 시 건드릴 곳 (R3-A)

## 먼저 알아 둘 구조

- 결원 하나에는 서로 다른 Case가 두 개 연결될 수 있습니다.
  - 결원 Case: `source_type=schedule_vacancy`, `source_ref=schedule-vacancy:{vacancy_id}`입니다. `detect_vacancies`가 만들고(`src/infrastructure/api/schedules.py:2533-2540`, 투영 정의 `:1044-1089`), 선정 제안, 철회, 이의, 공정성 검토가 이 Case의 생애주기를 움직입니다.
  - 에이전트 Case: `source_type=manager_intent`, `source_ref=accepted-intent:{snapshot_id}`입니다. 직원 회신 영수증이 깨우는 대상은 이 Case뿐입니다(`0187_plan70_operational_manager_wakeups.sql:169`, `0224_p71_native_contact_reply_targets.sql`).
  - 두 Case를 잇는 외래 키나 전이 코드는 찾지 못했습니다. 연결 고리는 vacancy_id와 연락 준비 행(preparation)뿐입니다.
- 결원 표 `schedule_vacancies`는 추가 전용이고 상태 칸이 `CHECK (state='detected')`, `CHECK (contact_state='not_prepared')`로 고정입니다(`0059_f03_schedule_versions.sql:80-84`, 트리거 `:160-162`). 따라서 결원의 진행 상태는 행에 저장되지 않고 `schedule_vacancy_artifacts` 행들을 읽어 계산합니다.

---

## 1. 질문 1. 선정 제안 승인 뒤 근무표를 실제로 바꾸는 코드

### 결론
결원 하나를 후보 한 명으로 메워 shift 배정을 바꾸는 코드는 '없음'입니다. `selection_proposal`은 승인 요청도 실행 단계도 만들지 않는 기록 행이며, 이 행을 읽는 코드는 상세 조회의 `coordination_state` 계산과 응답 DTO뿐입니다.

### 근거(파일:줄)
- 선정 제안 생성 함수는 `src/infrastructure/api/schedules.py:3130-3211` `propose_vacancy_selection`입니다. 하는 일은 다섯 가지입니다.
  1. 후보의 가장 최근 `candidate_response`가 `available`인지 확인합니다(`:3150-3158`).
  2. 그 응답 뒤에 같은 후보의 철회가 없는지 확인합니다(`:3159-3171`).
  3. `_rank_candidates`로 hard 제약을 다시 검증합니다(`:3172-3178`, 함수 본체 `:2226-2401`).
  4. `_insert_artifact(artifact_kind="selection_proposal", risk_tier="R3", approval_contract="A1", payload.state="approval_required")` 1행을 넣습니다(`:3179-3196`).
  5. 결원 Case를 `ASSESSING`으로 전이합니다(`:3199-3210`).
- 삽입 대상은 `schedule_vacancy_artifacts`뿐입니다. 이 표는 추가 전용입니다(`0063_f03_coordination_contracts.sql:119-121` 트리거, `:167-168` UPDATE/DELETE 권한 회수). `effect_capability`는 `PROPOSAL_ONLY`, `external_effect_count`는 0으로 CHECK 고정입니다(`0063:50-52`).
- `payload.state="approval_required"`는 고정 문자열입니다(`schedules.py:3191`). 이 값을 읽어 `approval_requests`, graph run, `approved_action_steps`, outbox로 넘기는 코드는 없습니다. `selection_proposal` 문자열이 나오는 곳은 `schedules.py:383, 410, 3184, 3750, 3779`, `0063:37`, web 생성 타입(`web/lib/api/generated.ts`), 부정 시험 `web/lib/staff-vacancy.test.ts:46`뿐입니다(`grep -rn selection_proposal src web`).
- 시험이 같은 사실을 고정합니다. 선정 제안 뒤 결원 Case는 `assessing`이며(`test/integration/test_schedule_api_pg.py:1006-1018`), 철회와 공정성 검토를 거친 뒤에도 `notification_deliveries`와 `outbox`는 0건입니다(`:1060-1064`). 부분 응답 시험은 응답 뒤 `shifts`, `approval_requests`, `outbox`, `graph_runs`, `graph_resumes`가 그대로임을 단언합니다(`test/integration/test_schedule_vacancy_partial_response_pg.py:51-53`).
- `create_vacancy_approval_preview`(`schedules.py:3213-3286`)도 `contact_bundle` artifact 1행만 만듭니다. 후보 연락 묶음 미리보기이며 shift를 바꾸지 않습니다. 실제 연락은 별도 경로(`manager_staff_contact_preparations`, 질문 4)로 갑니다.
- `shifts` 표를 쓰는 코드는 두 곳뿐입니다. 마이그레이션 SQL 중 `shifts`를 `INSERT/UPDATE/DELETE`하는 문장은 없고(`grep -n -i -E "(INSERT INTO|UPDATE|DELETE FROM)\s+(public\.)?shifts" migrations/*.sql` 결과 0건), `schedule_vacancy_artifacts`에 걸린 트리거도 추가 전용 트리거 하나뿐입니다(`0063:119-121`).
  1. `src/infrastructure/runtime/schedule_approval.py:429-549` `_ScheduleAggregateHandlers.commit`입니다. 승인된 주간 초안 한 버전 전체를 `INSERT INTO shifts(... status='committed', schedule_confirmation_id, schedule_assignment_id)`(`:504-529`)로 넣고, `schedule_confirmations` 1행을 만들고(`:470-486`), `schedule_cycles`를 `confirmed`로 CAS 갱신합니다(`:534-548`). 수정판이면 이전 버전의 F03 소유 shift를 `status='superseded'`로 바꿉니다(`_supersede_prior_shifts`, `:551-625`, UPDATE는 `:620`).
  2. `src/application/use_cases/confirm_schedule.py:42-108` `confirm_schedule`입니다(`repo.insert("shifts", ...)`, `:79`). 제품 API가 부르지 않는 구형 use case이며 `test/harness/test_declared_surface_has_a_runtime_path.py:55`가 "api/schedules.py 가 확정 전이를 소유한다"로 등재합니다. import하는 곳은 시험(`test/e2e/test_peo01_loop.py`, `test/integration/test_confirm_schedule.py`, `test/integration/test_peo01_real_repo.py`)뿐입니다.
- 결원 하나를 위한 shift 단위 변경 함수는 없습니다. 예를 들어 결근자 shift를 `superseded`로 돌리고 후보 shift를 `committed`로 넣는 함수가 없습니다.
- 가장 가까운 현존 경로는 '주간 초안 수정판 -> 승인 준비 -> 승인 -> 집계 saga 커밋'입니다.
  - `create_draft`(`schedules.py:1688-1962`)가 새 `schedule_draft_versions` 행(주 전체 assignment 목록)을 만듭니다. 이때 같은 주의 결원 회신을 읽고(`current_schedule_vacancy_replies`, `schedule_approval.py:58-78`), 회신한 직원을 배정하면 회신 가능 시간 안인지 검사해 위반 시 `availability_outside_current_reply`를 기록합니다(`schedules.py:1719-1775`). 회신이 있는 직원의 assignment는 `availability_basis="employee_submission"`, `availability_ref=state:schedule_vacancy_artifacts:{id}`로 정규화됩니다(`:1776-1790`).
  - `_prepare_schedule_approval`(`schedules.py:3288-`)이 `schedule_approval_preparations`와 집계 단계(`schedule_shift_version_commit` + 직원별 `schedule_staff_notify`)를 동결합니다.
  - 승인 뒤 `commit` 핸들러가 위 1번대로 shift를 넣습니다.
  - 이 경로에는 결원 id와 초안 assignment를 묶는 칸이 없습니다. 매칭 기준은 직원 id와 시간 겹침뿐입니다(`schedules.py:1733-1739`). `ScheduleAssignmentDTO`(`:122-152`)에 `vacancy_id` 칸이 없습니다.
  - 새 회신이나 철회가 생기면 입력 워터마크가 바뀌어(`schedule_approval.py:116-135`) 이미 동결된 주간 승인은 `ScheduleApprovalStale`로 거절됩니다(`:244-245`).
- 선정 제안과 승인 미리보기 엔드포인트(`POST /v1/vacancies/{id}/selection-proposals`, `/approval-previews`, `schedules.py:4709-4739`)는 `docs/release/plan70/evidence/dc-b-endpoints.md:327-328`에서 `TEST_ONLY`(소비처 없음, py 시험 2건)로 분류됩니다. web BFF에도 이 두 경로의 프록시가 없습니다(`web/app/api/vacancies/[[...operation]]/route.ts`는 coordination, fairness-reviews, responses, withdrawals, objections만 다룹니다). 에이전트 도구에도 없습니다(질문 4).

### 확인하지 못한 것
- 이 worktree 밖의 기본 폴더(`C:\Users\aquap\Desktop\내 가게 매니저`)와의 차이는 비교하지 않았습니다. AGENTS.md가 기본 폴더 코드는 W와 다르다고 적고 있습니다.
- 파이썬 쪽 `shifts` 쓰기는 `repo.insert/INSERT INTO shifts/UPDATE shifts` 문자열 검색으로 찾았습니다. 동적으로 만든 SQL 문자열이 있다면 놓쳤을 수 있습니다. `src/infrastructure/api/operations.py`는 `FROM shifts` 읽기 문자열만 나오고 쓰기 문자열은 찾지 못했습니다.

---

## 2. 질문 2. 같은 결원에 대한 복수 후보 선정 제안 차단 규칙

### 결론
애플리케이션 코드에도 DB 제약에도 트리거에도 같은 결원의 복수 `selection_proposal`을 막는 규칙이 '막지 않음'입니다. 서로 다른 후보에 대해서도, 같은 후보에 서로 다른 idempotency_key로도 여러 행이 만들어집니다.

### 근거(파일:줄)
- 애플리케이션: `propose_vacancy_selection`(`schedules.py:3130-3211`)은 기존 `selection_proposal`을 조회하지 않습니다. 걸러내는 조건은 (1) 후보의 최신 응답이 `available`일 것(`:3157`), (2) 그 뒤 철회가 없을 것(`:3159-3171`), (3) hard 제약 재검증 통과(`:3177`) 세 가지뿐입니다. 같은 idempotency_key는 `_insert_artifact`가 동일 결합이면 기존 행을 돌려줍니다(`:1480-1489`). 다른 key는 새 행이 됩니다.
- 잠금: 자기 회신 쓰기들은 `_lock_vacancy_cycle`(`:2645-2661`)로 주 cycle 행을 잠급니다(`:2719`, `:2851`). `propose_vacancy_selection`은 이 잠금도 `FOR UPDATE`도 쓰지 않습니다. 직렬화는 idempotency_key 단위 advisory lock뿐입니다(`_artifact_for_key`, `:1425-1438`). 따라서 다른 key로 동시에 호출한 두 요청이 모두 성공합니다. 이 동시성 시나리오는 시험으로 실행하지 않았고 코드 읽기에서 나온 결론입니다.
- DB: `schedule_vacancy_artifacts`의 제약은 `UNIQUE(tenant_id,id)`, `UNIQUE(tenant_id,idempotency_key)`(`0063:55-56`), 종류별 CHECK(`0063:59-66`, 직원 3종과 `contact_bundle`만 규제)입니다. `(vacancy_id, artifact_kind)` 단위 UNIQUE나 부분 UNIQUE 색인은 없습니다. `0063:68-69` 색인은 비고유입니다. 이 표를 `ALTER TABLE`하는 마이그레이션은 0건이고(`grep -n -i "ALTER TABLE .*schedule_vacancy_artifacts" migrations/*.sql`), 0167은 RLS 정책만 추가합니다(`0167:31-47`). 0164, 0166, 0168, 0187, 0196, 0197은 이 표를 질의만 합니다.
- 읽기 쪽도 복수를 허용합니다. 상세 DTO의 `selection_proposals`는 튜플입니다(`schedules.py:410, 3779`). `coordination_state`는 선정 제안이 하나라도 있으면 `selection_proposed`입니다(`:3760-3761`). 어느 것이 유효한지 가리는 규칙이 없습니다.
- 선정 제안은 미해결 이의도 보지 않습니다. 함수가 `employee_objection`을 읽지 않으므로 `fairness_review_required` 상태에서도 제안이 만들어집니다(코드 읽기).
- 선정 제안은 Case 생애주기도 보지 않습니다. `_transition_path`(`src/infrastructure/persistence/manager_case_projector.py:251-312`)는 목표가 `ASSESSING`일 때 현재가 `DETECTED`, `NEEDS_TAKEOVER`, `RESOLVED`이면 전이하고 `ASSESSING`이면 아무 것도 하지 않으며, `PLANNED`, `AWAITING_APPROVAL`, `EXECUTING`, `MONITORING`, `FAILED`, `CANCELLED`이면 `ValueError`를 던집니다. 그런데 이 전이는 artifact 삽입 트랜잭션이 끝난 뒤에 별도 트랜잭션으로 실행됩니다(`schedules.py:3199`가 `with` 블록 밖, 철회와 이의는 `transition_in_transaction`으로 같은 트랜잭션에 묶음, `:2900`, `:2985`). 따라서 Case가 `PLANNED` 이후인 결원에 선정 제안을 보내면 artifact는 커밋되고 호출은 예외로 끝나는 부분 성공이 가능합니다(코드 읽기, 시험으로 재현하지 않음).
- 비교 대상인 연락 쪽 중복 방지는 있습니다. 선정 제안과는 별개입니다.
  - 직원 1명은 결원 하나당 native 앱 연락을 최대 1회 받습니다: `CREATE UNIQUE INDEX manager_staff_contact_published_once ... WHERE result='app_available'`(`0197_plan71_staff_contact_receipts.sql:54-55`).
  - 에이전트 run 하나는 연락 준비 1건만 만듭니다: `UNIQUE (tenant_id, run_id)`(`0196_plan71_staff_contact_native.sql:168`).
  - 이미 회신한 수신자에 대한 새 연락 준비는 거절됩니다(`src/infrastructure/persistence/manager_staff_contact.py:389-393`, 발송 단계는 `allow_replied=True`로 완화, `:883`). 발송 시점에도 `already_recorded`/`answered`면 건너뜁니다(`src/infrastructure/outbox/staff_contact_app.py:118-140`).
  - `create_vacancy_approval_preview`(`schedules.py:3213-3286`)에는 유일성 검사가 없습니다.
- 시험: 중복을 거절한다고 단언하는 시험이 없습니다. `selection-proposals`를 부르는 시험은 두 곳(`test/integration/test_schedule_api_pg.py:1006`, `test/integration/test_schedule_vacancy_partial_response_pg.py:79`)이고, 둘째는 부분 응답이 선정되지 않음(422)만 봅니다.

### 확인하지 못한 것
- 동시 호출로 실제 복수 행이 생기는지 PG 시험으로 돌려 보지 않았습니다.
- `agent_accepted_intent_snapshots` 쪽에 결원 단위 중복 방지가 있는지는 이 질문 범위 밖이라 읽지 않았습니다.

---

## 3. 질문 3. 철회, 이의, 승인 거절의 상태 반영

### 결론
철회와 이의는 새 artifact 행과 결원 Case 전이로 기록되고 기존 `selection_proposal` 행은 바꾸지 않으며 읽을 때 `coordination_state`로만 반영됩니다. 승인 거절은 선정 제안이나 결원 Case에 반영되지 않습니다.

### 근거(파일:줄)
후보 철회 `withdraw_vacancy_response`(`schedules.py:2822-2928`, 라우트 `:4650-4664`)
- `available` 또는 `partially_available` 응답만 철회할 수 있습니다(`:2869-2872`).
- `withdrawal` artifact를 넣습니다. payload는 `vacancy_reopened = (target is ASSESSING)`, `review_required = (target is NEEDS_TAKEOVER)`, `fairness_penalty_applied=False`입니다(`:2881-2887`).
- 같은 주 cycle의 발송 대기 주간 알림을 취소합니다(`cancel_schedule_queued_notifications`, `:2892-2898`, 정의 `schedule_approval.py:138-156`).
- 결원 Case를 같은 트랜잭션에서 전이합니다(`:2900-2912`). 목표는 `_self_vacancy_command_target`(`:1092-1106`)가 정합니다. 철회는 Case가 없음, `DETECTED`, `ASSESSING`이면 `ASSESSING`, 그 밖의 비종결 상태이면 `NEEDS_TAKEOVER`입니다. `RESOLVED`/`CANCELLED`면 `None`이라 `ScheduleVersionConflict`(보정 경로 필요)입니다(`:2854-2857`).
- 선정 제안 행 자체는 그대로입니다. 반영은 읽는 쪽에서 합니다.
  - `vacancy_detail`은 철회가 하나라도 있으면 `coordination_state="reopened"`로 덮어씁니다(`:3762-3763`). 철회한 직원이 선정된 후보와 같은지는 보지 않습니다(코드 읽기).
  - `propose_vacancy_selection`은 같은 후보의 이후 재선정을 거절합니다(`:3159-3171`). `create_vacancy_approval_preview`는 철회 또는 `unavailable` 수신자를 거절합니다(`:3239-3255`).
  - 입력 워터마크가 철회 이력을 포함하므로(`schedule_approval.py:116-135`) 동결된 주간 승인은 `ScheduleApprovalStale`입니다.
- 시험: `test/integration/test_schedule_api_pg.py:1019-1025`(`vacancy_reopened` True), `:1053-1055`(`reopened`).

직원 이의 `create_vacancy_objection`(`schedules.py:2930-3006`, 라우트 `:4666-4680`)
- `employee_objection` artifact(R2, `review_required=True`)를 넣고(`:2968-2983`), 결원 Case를 같은 트랜잭션에서 `NEEDS_TAKEOVER`로 전이합니다(`:2985-2998`, 이의의 목표는 비종결이면 항상 `NEEDS_TAKEOVER`, `:1106`).
- 상세 조회에서 대응하는 `fairness_review`가 없는 이의가 있으면 `coordination_state="fairness_review_required"`로 최우선 표시됩니다(`:3764-3766`).
- 관리자 검토 `review_vacancy_fairness`(`:3008-3128`, 라우트 `:4693-4707`): `confirmed_fair`는 Case가 `detected/assessing/needs_takeover`일 때만 허용되고 `ASSESSING`으로, `adjustment_required`는 `NEEDS_TAKEOVER`로 전이합니다(`:3078-3083`, `:3119-3123`). 최신 이의가 아닌 것을 검토하거나(`:3099-3100`) 이미 검토된 이의를 다시 검토하면 거절합니다(`:3101-3108`).
- 이의는 `propose_vacancy_selection`을 막지 않습니다(질문 2).

직원 회신(`submit_vacancy_response`, `:2684-2820`)의 Case 반영
- `partially_available`일 때만 결원 Case를 전이합니다(`:2802-2819`, 목표 `ASSESSING` 또는 `NEEDS_TAKEOVER`). `available`, `unavailable`, `question`은 artifact와 영수증만 남기고 Case를 바꾸지 않습니다.

승인 거절과 만료
- 선정 제안에는 승인 요청 연결이 없으므로 거절할 대상이 없습니다. `payload.state`는 영구히 `"approval_required"`입니다(`:3191`).
- 승인 처리기 `PostgresApprovalProcessor.reject`(`src/infrastructure/kernel/approval_reader.py:704-722`, 본체 `_decide` `:724-1009`)는 `approval_requests.status='rejected'`로 바꿉니다(`:906-912`). 일반 승인은 이어서 `graph_runs.status='approval_rejected'`로 종료합니다(`:999-1009`). native 직원 연락 승인은 `graph_runs`를 건드리지 않고 `True`를 돌려줍니다(`:988-998`). 어느 쪽이든 결원 Case 전이, 영수증 발행, 에이전트 깨움은 없습니다. `approval_rejected`를 읽는 코드를 `src`에서 찾았으나(`grep`) 결원이나 Case 쪽 독자는 없고 표시용 문구(`src/domain/entities/manager_activity.py:39`)와 실행 상태 처리뿐입니다.
- 승인 만료(`execute_before` 경과): `approval_requests.status='expired'`로 바꾸고(`approval_reader.py:880-889`), native 연락은 `False`를 돌려줄 뿐 다른 효과가 없습니다.
- 유일한 F03 쪽 독자는 주간 근무표 승인 준비의 `runtime_linkage_status`입니다. `run_status in {"cancelled","approval_rejected"}`면 `"cancelled"`로 표시합니다(`schedules.py:3639-3641`). 결원과는 무관한 주간 근무표 경로입니다.
- 22:00~08:00 연락 보류는 재시도 가능 오류로 처리됩니다(`staff_contact_app.py:89-92`). 결원 상태에는 반영되지 않습니다.

### 확인하지 못한 것
- 승인 거절 뒤 에이전트가 자기 Case에서 거절 사실을 어떻게 알게 되는지(예: `schedule_check` 후속 확인에서 승인 상태를 읽는지)는 추적하지 않았습니다.
- 결원 Case(`schedule_vacancy`)와 에이전트 Case(`manager_intent`)의 소유자 종류(`owner_kind`)가 서로 어떻게 달라지는지는 `case_ownership.py:20-57`만 읽었습니다. 직원 행위로 생긴 전이의 소유는 `role:store_manager`입니다(`case_ownership.py:56`).

---

## 4. 질문 4. 직원 회신이 매니저 Case를 깨우는 경로와 매니저 에이전트 도구

### 결론
회신 저장부터 영수증 발행, inbox claim, 원천 대조, 에이전트 Case 매칭, `source_receipt` 깨움 생성까지는 구현돼 있습니다. 그러나 깨어난 에이전트가 쓸 수 있는 도구에는 회신 내용(누가 가능한지)을 읽는 도구도, 후보를 선정하거나 근무표를 바꾸는 도구도 없습니다.

### 근거(파일:줄)
깨우는 경로 (구현됨)
1. 회신 저장과 같은 트랜잭션에서 영수증을 남깁니다. `_record_staff_reply_source`(`schedules.py:2664-2682`)가 `insert_source_receipt`(`src/infrastructure/persistence/source_event_receipts.py:112-149`, 상태 `pending`)를 호출합니다. 호출 위치는 회신 `:2794`, 철회 `:2913`, 이의 `:2999`입니다. 정확한 명령 재전송(replay)은 영수증을 다시 만들지 않습니다(`:2667-2668` 주석, replay 조기 반환 `:2710-2718`).
2. 영수증 payload는 `vacancy_reply_receipt_payload`가 판정 필드만 정규화합니다(`source_event_receipts.py:48-87`). 포함: vacancy_id, artifact_kind, 응답 종류, 부분 가능 시간 창, 철회한 응답 id. 제외: 직원 식별, 사유, 순위. 해시는 `source_payload_hash`입니다(`src/domain/entities/source_event_receipt.py:65`). 출처 문자열은 `schedule.vacancy_replies`입니다(`:27`).
3. inbox 소비: `consume_manager_agent_sources`(`src/application/use_cases/consume_manager_agent_inputs.py:34-102`)가 `claim_due`(`src/infrastructure/persistence/manager_source_receipts.py:210-243`) -> `source_mismatch_in_transaction`(`:99-201`, 결원 분기 `:134-164`: 표 대조, 행위자 대조, payload 재해시) -> `ensure_source`(`src/infrastructure/persistence/manager_agent_case_wakeups.py:346-444`) 순으로 갑니다.
4. 대상 Case 조회: `app.manager_agent_receipt_targets`(`0187:154-179`)는 `manager_cases.source_type='manager_intent'`이고 수락된 에이전트 스냅샷에 묶인 Case 중 `lifecycle IN (detected, assessing, planned, executing, monitoring, needs_takeover)`만 고르고, 각 Case를 `app.manager_agent_receipt_matches_case`로 다시 거릅니다.
   - 매처의 현재 정의는 `0187:114-152`(원본), `0188:296-322`(확인 영수증 분기를 감싸는 래퍼, 원본은 `..._without_confirmation`으로 이름 변경), `0224:19-56`(제자리 재작성)입니다.
   - F03 분기 조건: 회신 artifact의 주체가 영수증 행위자와 같고, 종류가 `candidate_response/withdrawal/employee_objection`이며, 결원 shift의 KST 날짜가 영수증 business_date와 같고, 검토 날짜가 cycle 주 안에 있고, 그 직원이 이 Case의 이전 연락 수신자일 것입니다. 수신자 증거는 PLAN68 표 `manager_vacancy_contact_preparations`(`0164`) 또는 native `manager_staff_contact_preparations` + `manager_staff_contact_grants` + `manager_staff_contact_receipts(result='app_available', published_at<=회신 created_at)`입니다(`0224:26-43`).
   - 결과적으로 연락을 받지 않은 후보가 스스로 낸 회신은 깨울 Case가 없어 `no_run`입니다(`consume_manager_agent_inputs.py:82-84`).
5. 깨움 생성 조건: `ensure_source`는 대상 `owner_kind='agent'`이고 `lifecycle in (detected, assessing, planned, executing, monitoring)`일 때만 `_allocate(kind=SOURCE_RECEIPT)`로 run을 만듭니다(`manager_agent_case_wakeups.py:396-440`). `needs_takeover` Case는 대상으로 조회돼도 건너뜁니다(`:397-404`). 운영 깨움 트리거는 `app.require_operational_manager_wakeup`(`0187:185-`)이며 지원 출처에 `schedule.vacancy_replies`가 들어 있습니다(`0187:236`).
6. `0168_manager_staff_reply_targets.sql`의 `app.manager_schedule_reply_targets`는 PLAN68 시절 함수입니다. `0277_p71_drop_stage_functions.sql:35`가 삭제하며 W의 Python 코드에는 호출처가 없습니다(`grep`은 마이그레이션 두 개와 `test/support/removed_stage_objects.py`만 반환). 현재 살아 있는 경로는 0187/0188/0224입니다.
7. 결원 Case와 에이전트 Case 분리: 회신 엔드포인트는 결원 Case만 전이시키고(질문 3), 깨움은 에이전트 Case만 대상으로 합니다. 회신이 에이전트 Case의 lifecycle을 직접 바꾸는 코드는 없습니다.

깨어난 에이전트의 도구 (`src/domain/services/manager_workload_catalog.py:15-86`)
- 업무별 읽기 도구 `MANAGER_TOOL_NAMES`: `manager_schedule_context`(F03), `manager_margin_evidence`/`manager_margin_compute`(F05), `manager_grant_context`(F06)(`:15-37`).
- `MANAGER_AGENT_CASE_TOOL_NAMES`: `schedule_check`, `record_result`, `complete_case`, `ask_owner`, `handover`(`:38-44`).
- `MANAGER_AGENT_CONTACT_TOOL_NAMES`: `manager_prepare_staff_contact`(`:45`).
- `MANAGER_AGENT_DOCUMENT_TOOL_NAMES`: `manager_document_search`(`:47`).
- `MANAGER_AGENT_STORE_QUERY_TOOL_NAMES`: `manager_store_query`(`:50`).
- `MANAGER_AGENT_DELEGATION_TOOL_NAMES`: `manager_record_delegation`(`:53`). 대화 run 전용입니다.
- `MANAGER_AGENT_DERIVED_TASK_TOOL_NAMES`: `manager_open_task`(`:55`).
- `MANAGER_AGENT_GOAL_STATE_TOOL_NAMES`: `manager_set_goal_outcome`(`:58`). 대화 run의 owner/hq_admin 전용입니다.
- `MANAGER_AGENT_GOAL_REFINE_TOOL_NAMES`: `manager_refine_goal_outcome`(`:59`).
- `MANAGER_AGENT_PLAN_TOOL_NAMES`: `manager_read_plan`, `manager_revise_plan`(`:62`).
- `MANAGER_AGENT_DECISION_TOOL_NAMES`: `manager_evaluate_decision`(`:65`).
- 나머지 고정 이름: `manager_answer`, `manager_propose_intents`, `memory_write`, `memory_query`, `memory_edit`, `memory_forget`(`:78-85`).
- 운영(깨움) run에 실제로 붙는 도구 조합은 `src/infrastructure/composition/manager_agent.py:612-790+`가 정합니다. 운영 run은 운영 답변 도구와 Case 도구 5종, 연락 준비 도구(`staff_contacts`가 설정된 경우, `:719-731`), 파생 업무 도구(파생 업무 run 제외, `:734-747`), 목표 정제 도구(`:766-775`), 계획 도구(`:778-783`), Decision 도구(공급자가 있을 때, `:786-`)를 받습니다. 대화 전용 도구(`manager_propose_intents`, `manager_set_goal_outcome`)는 운영 run에 붙지 않습니다(`:702-718`, `:751-765`).

깨어난 뒤 에이전트가 볼 수 있는 회신 정보
- `manager_schedule_context` -> `PostgresManagerWorkSources._staffing`(`src/infrastructure/runtime/manager_work_sources.py:171-246`)은 cycle 상태, 초안/확정 버전, 미충원 수, 위반 수, blocking_inputs, 가용시간 제출 수(`response_count`)와 결원 회신의 `vacancy_reply_artifact_count`, `vacancy_reply_watermark`, `latest_vacancy_reply_at`을 돌려줍니다(`:199-217`, `:236-238`). 직원 식별, 응답 종류, 가능 시간 창은 없습니다. 날짜가 없으면 `unknown`입니다(`:94-95`).
- 관리자용 `/v1/vacancies/{id}/coordination`(직원별 응답 상태와 부분 가능 창, `schedules.py:4150-4221`)과 후보 순위 스냅샷은 에이전트 도구로 노출되지 않았습니다. `src/infrastructure/assistant/manager_store_query.py`와 `src/application/use_cases/manager_store_query.py`에는 `vacancy`, `schedule`, `candidate` 문자열이 없습니다(`grep -n -i`, 결과 0건). 따라서 에이전트는 '회신이 몇 건 있다'는 알 수 있어도 '누가 가능하다고 답했는지'는 도구로 알 수 없습니다.

깨어난 뒤 에이전트가 할 수 있는 행동
- 새 연락: `manager_prepare_staff_contact`(`src/infrastructure/agents/tools/manager_staff_contact.py:28-78`)는 vacancy_id, 수신자 1~10명, 문구, 기간만 받습니다. run당 1회이고(`manager_staff_contact.py` 영속 `prepare` `:134-187`, `UNIQUE(tenant_id, run_id)`), 수신자는 아직 회신하지 않은 eligible 후보여야 하며(`:353-394`), 기간 종료는 결원 shift 시작 이전이어야 하고(`:236-237`), 후속 연락 단계는 없습니다(`src/domain/services/staff_contact_delivery.py:88-97`). 발송은 점주 승인 뒤 saga가 앱 알림으로만 합니다(`staff_contact_app.py:36-205`).
- 상태 기록과 인계: `schedule_check`(대기), `record_result`(비공개 결과), `complete_case`(서버 검사 후 종료), `ask_owner`, `handover`(`manager_case_followups.py:32-100`). 종류 분류는 WAIT/REPORT/COMPLETION_CANDIDATE/REQUEST_MISSING_INPUT/ESCALATE입니다(`src/domain/entities/manager_agent_action_choice.py:17-29`).
- 후보 선정, 선정 제안 기록, 근무표 배정에 해당하는 도구는 없습니다.

### 확인하지 못한 것
- 깨어난 run에게 주는 프롬프트 본문이 회신 정보를 요약해 넣는지는 읽지 않았습니다. `manager_instruction("agent")`는 빈 프롬프트와 도구 목록만 돌려줍니다(`src/infrastructure/runtime/manager_instructions.py:214-220`). F03 계획 단계 지침에는 "실제 확정은 기존 peo01 검토 경로에 맡깁니다"라는 문장이 있습니다(`:243-245`). 이 문장은 `plan`/`reassess` 단계 지침에 속하고 운영 run의 `agent` 단계에 그대로 적용되는지는 확인하지 못했습니다.
- `_allocate`(`manager_agent_case_wakeups.py`)가 만드는 run의 입력 payload 전체와 `0187:185-` 트리거의 나머지 검증(`:239-`)은 끝까지 읽지 않았습니다.
- 이 경로를 다루는 시험 파일은 grep으로 찾았지만 내용은 읽지 않았고 실행하지도 않았습니다: `test/integration/test_manager_staff_contact_reply_wakeup_pg.py`(native 연락 후 회신 깨움), `test/integration/test_schedule_reply_receipts_pg.py`(회신 영수증), `test/unit/api/test_schedule_vacancy_self.py`, `test/unit/domain/test_source_event_receipt.py`. 위 경로가 실제로 동작한다는 근거는 코드 읽기이며 시험 통과 확인이 아닙니다.

---

## 5. 구현 시 건드릴 곳 (R3-A)

R3-A는 '에이전트가 회신을 읽고 후보를 선정하고 근무표에 배정하는 단계'입니다. 아래는 W 기준으로 수정 또는 추가가 필요한 파일입니다. '추측'이 붙은 줄은 설계 판단이며 코드로 확인하지 못했습니다.

읽기와 도구 표면
- `src/infrastructure/runtime/manager_work_sources.py` (`_staffing`, `:171-246`): 현재는 회신 건수와 워터마크만 줍니다. 후보별 응답 상태(가능, 부분 가능 + 시간 창, 불가, 질문, 철회)와 선정 제안 현황을 정제된 필드로 추가해야 에이전트가 판단할 수 있습니다. 개인 사유와 순위는 계속 제외해야 합니다(`source_event_receipts.py:51` 원칙).
- `src/infrastructure/agents/tools/` 아래 새 도구 모듈(예: 후보 선정 제안 도구): `manager_staff_contact.py:28-78`를 본보기로 인자는 vacancy_id와 candidate_id 정도로 닫아야 합니다.
- `src/domain/services/manager_workload_catalog.py` (`:45`, `:66-86`): 새 도구 이름 묶음을 정의하고 `MANAGER_AGENT_TOOL_NAMES`에 포함해야 합니다.
- `src/infrastructure/agents/middleware/manager_tool_policy.py` (`MANAGER_SERVICE_TOOLS`, `:33-51`, 인자 정리 `:126`): 새 서비스 도구를 허용 목록에 넣어야 합니다.
- `src/infrastructure/composition/manager_agent.py` (`:719-731` 연락 도구 등록 위치): 새 도구를 운영 run에 붙이는 조건을 추가해야 합니다.
- `src/infrastructure/kernel/policy_hook.py` (도구 spec `:515-560`, 스키마 `:265`): 새 도구의 spec, 위험 등급, 스키마 해시를 등록해야 합니다.
- `src/domain/entities/manager_agent_action_choice.py` (`:17-29`): 새 도구가 사업 행동 종류로 분류돼야 하면 항목을 추가해야 합니다. 추측: 분류가 필요 없는 서비스 도구라면 건드리지 않아도 됩니다.
- `src/infrastructure/runtime/manager_instructions.py` (`manager_instruction`, `:214-220`, F03 지침 `:243-245`): 지침이 실제 확정을 기존 peo01 경로에 맡긴다고 적고 있어 R3-A에서 문구를 바꿔야 할 수 있습니다(확인하지 못한 부분 참조).

선정과 배정의 쓰기 경로
- `src/infrastructure/api/schedules.py` `propose_vacancy_selection`(`:3130-3211`): (1) 같은 결원의 활성 선정 제안 중복 차단과 잠금(`_lock_vacancy_cycle` `:2645-2661` 재사용), (2) Case 전이를 `transition_in_transaction`으로 같은 트랜잭션에 넣기, (3) Case가 `PLANNED` 이후일 때의 처리, (4) 미해결 이의 확인이 필요합니다. 에이전트가 쓰려면 행위자를 `ProductIdentity(acting_for_actor_id, acting_for_role)`로 바꿔 부르는 기존 관례를 따라야 합니다(`manager_staff_contact.py:228`, `staff_contact_app.py:149-154`). `actor_role` CHECK가 5개 역할만 허용해 `platform_service_account`를 넣으면 거절되기 때문입니다(`0063:43-45`).
- `src/infrastructure/api/schedules.py` `vacancy_detail`(`:3699-3799`): `coordination_state` 계산(`:3751-3766`)이 철회를 후보 구분 없이 `reopened`로 덮어쓰고 선정 제안의 유효 여부를 모릅니다. 선정, 배정 완료, 취소를 표현하도록 바꿔야 합니다. 같은 응답의 `available_actions`(`:3794-3798`)도 상태를 보지 않습니다.
- `src/infrastructure/persistence/migrations/` 새 파일(W 기준 최신이 `0314_p71_demand_allocations.sql`이므로 그 다음 번호): (1) 선정 취소 또는 대체와 배정 결과를 기록할 artifact 종류가 필요하면 `artifact_kind` CHECK(`0063:35-38`) 확장, 표가 추가 전용(`0063:119-121`)이라 '현재 유효한 선정'을 부분 UNIQUE 색인으로 표현하려면 취소 행이나 별도 상태 표가 필요합니다(추측: 부분 UNIQUE 색인만으로는 철회 뒤 재선정을 막습니다). (2) CHECK 제약 이름은 확인하지 않았습니다.
- `src/infrastructure/runtime/schedule_approval.py`: 질문 1의 결론대로 shift 단위 교체 함수가 없습니다. 선택지는 두 가지입니다.
  - 주간 초안 수정판 경로를 재사용하는 방식입니다. `create_draft`(`schedules.py:1688-1962`) 입력에 vacancy_id와 assignment를 묶는 칸이 없어 추가해야 하고, `schedule_confirmation_version_once_idx`(`0160`)와 cycle CAS 트리거(`0160`의 `validate_schedule_cycle_update`)가 주 단위 버전을 전제합니다. 한 shift 교체도 새 주 버전 전체를 만들어 `_supersede_prior_shifts`(`:551-625`)로 이전 버전을 대체하게 됩니다.
  - 새 집계 단계 도구를 만드는 방식입니다. `build_schedule_aggregate_registry`(`:748-774`)에 새 `AggregateSagaToolSpec`과 스키마 해시를 등록하고, `src/infrastructure/composition/parts.py:2085-2125`처럼 saga 워커 레지스트리에 연결하고, `shifts` 쓰기에 `shifts_schedule_provenance_paired` CHECK(`0160`: 확정 id와 assignment id가 함께 있거나 함께 없어야 함)를 맞출 방법이 필요합니다. 추측: 이 경우 `schedule_confirmations` 유일성(`tenant_id, cycle_id, draft_version`)과 충돌하므로 새 provenance 표 또는 제약 완화가 따릅니다.
  - 어느 쪽이든 `current_schedule_input_watermark`(`:81-135`)가 결원 회신을 포함하므로 새 쓰기가 기존 승인 준비를 stale로 만들지 확인해야 합니다.
- 연락과 승인 본보기: `src/infrastructure/persistence/manager_staff_contact.py`(`prepare` `:134-187`, `_insert` `:196-325`, 승인 검증 `:552-`, 발송 검증 `:645-`), `src/infrastructure/outbox/staff_contact_app.py`(발송 단계), `src/domain/services/staff_contact_delivery.py`, `0196_plan71_staff_contact_native.sql`, `0197_plan71_staff_contact_receipts.sql`이 '준비 -> 점주 승인 -> saga -> 영수증' 패턴의 완성된 본보기입니다. R3-A의 선정과 배정은 같은 패턴을 따르는 것이 자연스럽습니다(추측).
- `src/infrastructure/kernel/approval_reader.py` (`PostgresApprovalProcessor`, `:657-1009`): native 승인 분기(`:776-781`, `:875-877`, `:988-998`)가 직원 연락 전용 소유자만 압니다. 새 승인 종류는 이 분기와 `product_approvals.py:320` 부근 조건에 등록해야 합니다. 거절과 만료가 Case나 결원에 반영되도록 하려면(질문 3) 이 처리기 또는 새 영수증 출처가 필요합니다.

깨움 경로
- `src/domain/entities/source_event_receipt.py` (`SUPPORTED_RECEIPT_SOURCES`, `:30-38`)와 `src/infrastructure/persistence/source_event_receipts.py`, `manager_source_receipts.py:99-201`: 승인 거절, 만료, 배정 완료처럼 에이전트가 반응해야 하는 새 사건을 영수증으로 발행하려면 출처를 추가하고 `source_mismatch_in_transaction`에 분기를 더해야 합니다.
- 새 마이그레이션에서 `app.manager_agent_receipt_matches_case`와 `app.require_operational_manager_wakeup`(`0187:114-152`, `0187:236`, `0188:296-322`, `0224:19-56`)의 출처 목록과 매칭 분기를 확장해야 합니다. 이 함수들은 이미 제자리 재작성을 두 번 거쳤습니다(0188 래퍼, 0224 치환). 같은 방식으로 재작성하면 0224의 `old_join` 일치 검사에 걸리므로 설치된 정의를 먼저 확인해야 합니다.
- `src/infrastructure/persistence/manager_case_projector.py` (`_transition_path`, `:251-312`)와 `src/domain/entities/manager_case.py` (`_ALLOWED_TRANSITIONS`, `:356-404`): 결원 Case를 `PLANNED/AWAITING_APPROVAL/EXECUTING/RESOLVED`로 진행시키려면 `ASSESSING` 목표의 경로 표가 `ValueError`를 던지는 구간(질문 2)을 메워야 합니다.

시험과 표면 점검
- `test/integration/test_schedule_api_pg.py`(`:880-1076` 결원 전 과정), `test/integration/test_schedule_vacancy_partial_response_pg.py`: 선정 후 상태, 중복 거절, 배정 결과를 추가해야 합니다.
- `test/harness/test_sensor_tables_have_a_writer.py:234-237`(쓰기 주체 스캔의 `shifts` 양성 대조가 `confirm_schedule` 이름을 기대함)와 `test/harness/test_declared_surface_has_a_runtime_path.py:55`: `shifts`의 새 쓰기 주체 추가 시 센서가 깨질 수 있습니다. 추측: 양성 대조는 `confirm_schedule`이 남아 있는 한 통과합니다.
- 두 TEST_ONLY 엔드포인트(`docs/release/plan70/evidence/dc-b-endpoints.md:327-328`)를 에이전트 경로가 소비하게 되면 분류 문서와 `docs/release/plan70/phase2-manifests/p2-manifest-routes.md:748-749, 776`의 삭제 후보 항목도 갱신 대상입니다.

웹
- `web/app/api/vacancies/[[...operation]]/route.ts`, `web/components/VacancyCoordination.tsx`, `web/lib/api/generated.ts`(`cd web && pnpm api:generate`): 점주가 선정과 배정 승인을 보려면 BFF 프록시와 화면이 필요합니다. 현재 BFF는 선정 제안과 승인 미리보기를 프록시하지 않습니다.
