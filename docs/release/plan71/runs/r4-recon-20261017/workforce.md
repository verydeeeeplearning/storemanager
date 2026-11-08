# R4 인력 묶음 정찰 보고서 (P71-F018~F023)

질문: F018~F023에서 현재 코드가 작업표를 만족하지 못하는 공백과 구현 순서. 핵심은 정정, 급여 revision, 채용·복구.
경로 표기: 작업 트리 기준 상대경로. 읽기 전용 조사이며 시험은 실행하지 않았다.

## 절 목록
- [x] F018 근무표 생성·확정·공유
- [x] F019 결원 조율과 승인된 직원 연락
- [x] F020 출퇴근·근태 누락·정정
- [x] F021 노무 계산·급여 근거·전문가 검토 준비
- [x] F022 직원 오늘 할 일·매뉴얼·근무표·이견
- [x] F023 입사 준비·교육·장비·계정 인수인계
- [x] 구현 순서 권고 · 충돌 지점 · 조사 한계

### P71-F018 · 근무표 생성·검토·확정·공유
- 현재 구현
  - 있음: 주간 cycle 생성, 직원 가용시간 제출(버전·워터마크), draft 버전 CAS, 법정 제약(`check_labor_constraints`)·중복 배정 검사, 승인 준비본 → 공유 그래프 run → `schedule_shift_version_commit` → 확정본, 확정 후 개정, 직원 확인 영수증(`src/infrastructure/api/schedules.py:1635-1962, 3293-3526`, `src/infrastructure/runtime/schedule_approval.py`). PG 시험이 개정·이중 승인·옛 승인 차단까지 이미 있다(`test/integration/test_schedule_confirmed_revision_pg.py`, `test_schedule_single_owner_approval_pg.py`, `test_schedule_confirmation_visibility_pg.py`).
  - 없음: 제품 HTTP 경로에서 결정론 생성기(`generate_schedule`)를 부르는 곳. 생성기는 에이전트 도구 `_propose_schedule`(`src/infrastructure/runtime/tool_execution.py:639-727`)에서만 쓰이고 결과는 `pending_writes`에 들어가며 `schedule_draft_versions`로 이어지지 않는다.
- 작업표 대비 공백
  1. 부족 슬롯의 서버 정본이 없다. `uncovered_slots`는 요청 본문 값을 그대로 저장한다(`schedules.py:1697, 1889-1890`). 필요 인원(수요)을 저장하는 테이블·API가 `schedules.py`와 `0059_f03_schedule_versions.sql`에 없고, 웹은 항상 빈 목록을 보낸다(`web/lib/schedule-authoring.ts:184-187`). 따라서 필요 인원 2명인 시간에 1명만 배정한 초안도 `approval_ready=true`가 된다. 작업표의 '부족 슬롯을 숨기지 않음'을 만족할 수 없다.
  2. 초안 생성이 사람이 한 줄씩 입력하는 방식이다(`web/components/ScheduleAuthoring.tsx:304-337`). 작업표의 '결정론 schedule draft' 생성(선호·가용·제약 → 초안)이 제품 경로에 연결돼 있지 않다.
  3. `ruleset_version`을 서버가 검증하지 않는다. 코드 주석이 스스로 인정한다(`src/domain/services/labor_constraints.py:41-48`). 요청이 임의 문자열을 보내면 그대로 기록된다.
  4. `availability_basis="manager_attestation"`을 클라이언트가 지정하면 가용시간 검사를 건너뛴다(`schedules.py:1792-1794`). 점주 본인의 진술이라 의도된 설계일 수 있으나, 승인 화면에 '점주가 가용을 직접 보증한 배정' 수가 별도로 드러나는지는 확인하지 못했다.
  5. 카카오 채널은 준비 단계에서 `blocked`로 끝나고 대체 채널이 없다(`schedules.py:3535-3543`). 앱 알림만 실행된다. 이것은 외부 조건이며 F019와 공유한다.
- 첫 반례 시험 후보
  - `test_draft_with_unmet_staffing_demand_is_not_approval_ready`: 수요 2명 슬롯에 1명만 배정하면 `blocking_inputs`에 `uncovered_slots`가 있어야 한다. 현재는 클라이언트가 빈 목록을 주면 통과하므로 실패한다. 픽스처: 매장 수요 레코드(신규), 직원 2명의 가용 제출.
  - `test_draft_rejects_unknown_ruleset_version`: `ruleset_version="made-up"`이면 422여야 한다. 현재 저장되므로 실패한다. 픽스처: 기존 `test_schedule_api_pg.py`의 cycle·직원.
  - `test_product_draft_generation_matches_generate_schedule_oracle`: 같은 가용·수요로 API 생성 초안이 `generate_schedule` 결과와 일치해야 한다.
- 구현 크기: L. 수요 정본(마이그레이션 0345대, 스키마·RLS), 생성 엔드포인트와 `generate_schedule` 연결, 화면 변경이 함께 필요하다. 확정·공유 쪽은 재작성하지 않는다.
- 사용자 결정 필요: 예. '매장의 시간대별 필요 인원은 점주가 화면에서 입력하는가, POS 피크에서 추정하는가?'

### P71-F019 · 결원 조율과 승인된 직원 연락
- 현재 구현
  - 있음: 확정 결근에서 결원 탐지, 후보 순위·공정성 감사, 직원 회신·철회·이견, 자리 점유 장부(`src/infrastructure/persistence/vacancy_seat.py`), 에이전트 도구 기반 native 연락 준비 → 정확한 승인 → 22~08시 보류 → 08시 1회 발송 → 회신이 같은 case를 깨움(`src/infrastructure/persistence/manager_staff_contact.py`, `src/infrastructure/outbox/staff_contact_app.py`). 시험: `test/integration/test_manager_staff_contact_native_pg.py`(야간 보류·08시 전 만료·승인 해시 결속·중지 시 취소), `test_manager_staff_contact_reply_wakeup_pg.py`, `test_manager_staff_contact_settlement_pg.py`.
  - 없음: 수락 이후 마지막 단계. 선택 제안(`selection_proposal`)은 읽기 전용 투영에서만 소비된다(`src/infrastructure/runtime/manager_work_sources.py:474, 519-540`, `effect_capability: PROPOSAL_ONLY`). 이 제안을 근무 변경으로 바꾸는 코드가 없다.
- 작업표 대비 공백
  1. 결원의 종결 상태가 없다. `schedule_vacancies.state`는 `CHECK (state='detected')`, `contact_state`는 `CHECK (contact_state='not_prepared')`이고 행은 append-only 트리거로 잠겨 있다(`src/infrastructure/persistence/migrations/0059_f03_schedule_versions.sql:82-84, 160-162`). 이후 마이그레이션에서도 해소·충원 상태를 쓰는 곳을 찾지 못했다. 따라서 '승인된 연락 뒤 실제 수락으로 배정 갱신'을 결원 단위로 확인할 수 없다.
  2. 수락 → 배정이 사람 손으로 이어진다. 화면은 '응답 기록은 확정된 근무표가 아닙니다. 새 초안을 승인해 주세요'라고만 안내한다(`web/components/VacancyCoordination.tsx:39`). 선택된 후보를 새 초안 배정으로 옮기는 경로가 없다. 또 `create_draft`는 자리 점유를 확인하지 않아, 후보 A가 점유한 자리에 회신한 다른 후보 B를 초안에 넣어도 통과한다(`schedules.py:1720-1791`는 회신 가능 시간만 본다).
  3. 화면 능력과 API 능력이 어긋난다. `POST /v1/vacancies/{id}/selection-proposals`와 `/approval-previews`는 있으나 웹 호출이 없다(`web`에서 `selection-proposals` 검색 결과 0건). 반대로 `approval-previews`가 만드는 `contact_bundle`은 옛 연락 준비 경로가 제거된 뒤 소비자가 없다(`src`에서 `contact_bundle` 참조는 `schedules.py` 안뿐). 쓰기만 있고 실행 경로가 없는 산출물이며, 채널 `kakao_alimtalk`도 받는다(`schedules.py:781`).
  4. 선택 제안이 승인 경계 밖에 있다. 제안은 `risk_tier=R3`, `approval_contract=A1`로 적히지만 승인 요청·run 연결이 없다. 이 점은 1번의 종결 상태와 함께 설계 결정이 필요하다.
  5. 직원 알림 외부 채널은 앱 안만 가능하다. 카카오는 보류이고 대체 채널이 없다(실행 대장 F019 외부 조건).
- 첫 반례 시험 후보
  - `test_accepted_vacancy_reply_after_approved_contact_reaches_a_revised_confirmed_shift`: 승인된 연락 → 회신 available → 선택 → 개정 초안 → 확정 후 `shifts`에 후보가 있고 결원이 '충원'으로 읽혀야 한다. 현재는 충원 상태를 읽을 곳이 없어 실패한다. 픽스처: 확정 근무표·결원·후보 2명·native 연락 승인 완료 상태(기존 `test_manager_staff_contact_e2e_fixture_pg.py` 재사용).
  - `test_draft_cannot_place_a_candidate_who_does_not_hold_the_vacancy_seat`: 점유한 후보와 다른 후보를 배정한 초안은 거절되거나 차단 사유가 붙어야 한다.
  - `test_selection_proposal_without_approval_is_not_a_filled_vacancy`: 선택만으로는 충원으로 읽히지 않아야 한다(수락과 배정의 구별).
- 구현 크기: M~L. 결원 해소 원장(마이그레이션 신규), 선택 → 개정 초안 연결, 웹 화면, 죽은 `contact_bundle` 경로 정리를 포함한다. 연락 발송 자체는 재작성하지 않는다.
- 사용자 결정 필요: 예. '후보가 수락하면 점주 승인 한 번으로 근무표 개정까지 끝내는가, 아니면 선택 후 개정 초안을 점주가 따로 승인하는가?'

### P71-F020 · 출퇴근·근태 누락·정정
- 현재 구현
  - 있음: 직원 본인 출근·퇴근(서버 시각, 확정 근무 연결, 당일·진행 중 세션 유일 제약), 퇴근 시 결정론 분류, 월별 기록 조회, 예외 목록(정상 기록은 접음), 확정 근무인데 기록이 전혀 없는 날의 '기록 없음' 후보(`src/infrastructure/api/operations.py:685-851, 929-1043, 2652-2679`), A2 정정 원장(요청·승인·거절·철회·이의, append-only 트리거·maker-checker, `src/infrastructure/persistence/migrations/0054_f04_attendance_corrections.sql`).
  - 없음: 승인된 정정이 기록에 반영되는 경로, 기록이 전혀 없는 날을 사람이 확인하는 경로.
- 작업표 대비 공백
  1. 승인된 정정이 어떤 사실도 바꾸지 않는다. `decide_attendance_correction`은 이벤트 한 줄과 case 종결만 쓴다(`operations.py:1306-1369`). `work_sessions`·`attendance_records`를 갱신하는 코드가 없고, 급여 초안은 원본 `work_sessions`만 읽는다(`operations.py:2021-2051`). 정정의 `proposed_change`를 읽는 곳은 결원 탐지의 `status` 비교 하나뿐이다(`schedules.py:2445-2464`). 마이그레이션 주석은 '읽기 투영에서만 소비'라고 적었으나 그 투영이 급여에는 없다.
  2. '기록 없음' 후보를 정정으로 이을 수 없다. 정정 요청은 `attendance_records` 행을 FK로 요구하는데, 후보에는 그 행이 없다(`operations.py:2652-2653` 주석, `0054...sql`의 FK). 그런데 응답은 후보가 있는 목록에도 `available_actions=("request_a2_correction",)`를 준다(`operations.py:2707`). 화면 능력과 API 능력이 어긋난다.
  3. 결근 확정이 도달 불가에 가깝다. 분류기는 `CONFIRMED_ABSENCE`를 만들지 않는다(`src/domain/services/attendance_classifier.py:63`은 `RECORD_MISSING`만). 결원 탐지는 `attendance_records` 조인이 필수다(`schedules.py:2437-2441`). 따라서 아예 출근하지 않고 기록도 없는 직원은 정정도 결원도 만들어지지 않아 F019가 시작되지 않는다. 우회로는 점주가 5번의 직접 입력 경로로 계획만 있는 행(`record_missing`)을 만든 뒤 정정을 요청하는 것 하나뿐이며, 이것은 설계된 경로가 아니다.
  4. 퇴근을 누르지 않은 세션이 보이지 않는다. 진행 중 세션이 남으면 다음 날 출근이 `work_sessions_clock_staff_active_unique`에 막히고(`0022_attendance_clock_lifecycle.sql`), 예외 목록은 근태 행이 있는 날만, 후보 질의는 `work_sessions`가 하나라도 있는 날을 제외하므로 어느 쪽에도 나타나지 않는다(`operations.py:947-1010`).
  5. 점주가 직원의 출퇴근 시각을 직접 입력할 수 있다. `POST /v1/attendance/sessions`는 `owner/hq_admin/store_manager` 권한이면 임의 직원의 `actualIn/actualOut`을 받고, 출처를 항상 `self_report`로 기록한다(`operations.py:184-198, 664-681`). 정정의 maker-checker와 증빙을 거치지 않고 급여 입력이 바뀌며, 출처 표시도 직원 본인 입력으로 오해된다. 기존 시험이 이 경로를 정상 경로처럼 쓴다(`test/integration/test_employee_operations_api_pg.py:720-735`).
  6. 직원이 자기 정정 요청 목록을 볼 수 없다. 단건 조회만 있다(`web/components/StaffAttendance.tsx:23` 주석, 라우트 목록). 이의 제기에는 정정 id가 필요하다.
  7. `attendance_records`가 DB에서 불변이라는 보장을 찾지 못했다. 정정 테이블에는 트리거가 있으나 원본 테이블에는 없다(`grep` 결과 0건). 확인이 필요하다.
- 첫 반례 시험 후보
  - `test_approved_correction_changes_the_payroll_input`: 퇴근 기록이 10:12인 날에 `actualIn=10:00` 정정을 승인하면, 그 달 급여 입력의 근무 시간이 정정값으로 읽혀야 한다. 현재는 원본이 쓰여 실패한다. 픽스처: 직원 1명, 확정 근무, 퇴근 완료 기록, 승인된 정정.
  - `test_no_show_without_any_record_can_be_confirmed_only_by_a_person_with_evidence`: 기록이 없는 후보에서 사람이 증빙과 함께 결근을 확정하면 결원이 탐지돼야 한다. 현재는 확정 경로가 없어 실패한다. 단, 기록 부재만으로 결근이 되면 안 된다는 반대 시험을 함께 둔다.
  - `test_forgotten_clock_out_is_visible_and_does_not_block_next_day`: 전날 출근만 있고 퇴근이 없으면 예외 후보로 보이고 다음 날 출근이 가능해야 한다(또는 명시적 차단 사유가 보여야 한다).
- 구현 크기: L. 정정 반영(유효 근태 투영 또는 보정 행 도입), 후보에서의 확정 경로, 미퇴근 후보, 직원 정정 목록, 점주 입력 경로 정리가 얽혀 있고 F021·F019가 의존한다.
- 사용자 결정 필요: 예. '정정이 승인되면 원본 기록은 그대로 두고 보정 결과를 별도 투영으로 계산하는가, 새 기록 행을 만들어 대체하는가?' 그리고 '점주의 직접 입력은 폐기하고 정정만 허용하는가?'

### P71-F021 · 노무 계산·급여 근거·전문가 검토 준비
- 현재 구현
  - 있음: 결정론 급여 계산(`src/domain/services/labor_payroll.py`), 승인된 요율·공휴일 로드, 급여 초안 영속(`src/application/use_cases/run_payroll.py`), 서명된 검수 번들과 영속 규칙 해시 대조로 금액 노출을 막는 마감 투영(`src/domain/services/payroll_close_gate.py`, `operations.py:2125-2243, 2746-3037`), 정정 미해결·승인 정정 경고.
  - 없음: 급여 초안의 입력 근거 영속, 정정 후 재계산, 자격 판정과 전문가 위임의 호출 경로.
- 작업표 대비 공백
  1. 급여 revision이 불가능하다. `payslips`는 `(tenant,store,staff,month)` 유일 인덱스이고 본문은 items/deductions/gross/net/rule_ref뿐이다(`0017_employee_operations.sql`, `run_payroll.py:_payslip_row`). 입력 근태 id, 정정 id, 요율 행, 시급, 입력 해시, 버전이 없다. 정정이 승인되면 마감 투영은 `approved_correction_unproven`으로 금액을 영구히 숨기고 `approved_corrections_applied_to_draft=False`를 고정한다(`payroll_close_gate.py` 'has_payslips and any approved', `operations.py:2999`). 재생성은 `OperationsConflict`로 막히므로 이 상태를 벗어날 길이 없다.
  2. 급여 입력 일부를 요청자가 정한다. `hourlyWage`와 `rateSetRef`를 본문에서 받는다(`operations.py:286-293, 3652-3662`). `staff.hourly_wage_krw`가 있는데도 대조하지 않는다(`0091_staff_hourly_wage.sql`). 그 열을 쓰는 코드는 `src` 어디에도 없고 읽는 곳만 있어(`schedules.py:1358-1384`), 서버가 시급을 정하려면 쓰기 경로(F023의 채용 조건)가 먼저 필요하다. `rateSetRef`는 `effective_from` 문자열 일치만 보고 대상 월이 그 요율의 효력 기간에 드는지 확인하지 않는다(`run_payroll.py:load_rate_set`, `labor_payroll.py`에 월 대조 없음). 반면 마감 투영은 월과 겹치는 요율 행을 따로 고른다(`operations.py:2188-2195`). 같은 달에 두 선택 규칙이 있어 초안과 마감 화면의 요율 버전이 달라질 수 있다.
  3. 노출 게이트가 한 경로에만 있다. 금액은 `/v1/labor/close`에서만 숨겨지고, `POST /v1/labor/payslips` 응답과 `GET /v1/labor/payslips`는 gross/net을 그대로 돌려준다(`operations.py:2342-2367, 3651-3682`). 웹 BFF는 `labor/close`만 있어 브라우저에서는 닿지 않지만 API 직접 호출은 전문가 검수 전에 금액을 얻는다. 직원은 자기 명세서를 읽을 수 있다(`list_payslips`의 `_READ_ROLES`).
  4. 정정 미해결 상태에서도 초안이 만들어진다. `create_payslip`은 마감 투영의 차단 조건(미해결 정정)을 보지 않는다.
  5. 자격 판정과 전문가 위임이 연결돼 있지 않다. `run_labor_eligibility`·`escalate_eligibility_dispute`는 API 호출자가 없고 `LaborerOutsourcingPort`의 구현도 없다(`src`에서 정의 외 참조 0건). 작업표의 '자료 패키지'와 '자격 경계' 시나리오를 현재 코드로 만들 수 없다.
  6. 외부 조건이 걸려 있다. 독립 노무 전문가 서명(LAB-01)은 보류이고 `release_claim_allowed=false`다(실행 대장 F021 외부 조건). 로컬 시험은 시험용 키링으로 서명 번들을 만들어야 한다.
- 첫 반례 시험 후보
  - `test_payslip_is_recomputed_as_a_new_revision_after_an_approved_correction`: 정정 승인 뒤 같은 월 명세서가 새 revision으로 생기고 이전 revision이 보존되며, 마감 투영이 `approved_corrections_applied_to_draft=True`를 근거 id와 함께 보여줘야 한다. 현재는 유일 인덱스와 고정 False 때문에 실패한다. 픽스처: F020의 정정 반영 투영, 승인된 요율·공휴일, 서명된 시험 번들.
  - `test_payslip_wage_and_rate_set_are_derived_not_requested`: `hourlyWage`가 `staff.hourly_wage_krw`와 다르거나 `rateSetRef`가 대상 월을 덮지 않으면 거절돼야 한다.
  - `test_payslip_amounts_are_hidden_on_every_route_until_expert_review`: 번들이 없을 때 `GET/POST /v1/labor/payslips`가 gross/net을 주지 않아야 한다.
- 구현 크기: L. 명세서 revision 스키마(근거 id·해시·시급·요율 행), 계산 입력 재구성, 노출 게이트의 경로 통일, 자격·위임 연결이 필요하다. 계산식 자체는 재작성하지 않는다.
- 사용자 결정 필요: 예. '명세서는 revision 체인으로 보존하는가, 월당 한 건을 대체하는가? 그리고 전문가 위임은 우선 자료 패키지 파일 생성까지만 하는가?'

### P71-F022 · 직원 오늘 할 일·매뉴얼·근무표·이견
- 현재 구현
  - 있음: 업무 완료 기록(요청과 수행 구별, `completed_at/by`, 타인·타 매장·퇴사 직원 거절, `src/infrastructure/api/operations.py:1964-2001`, `0231_p71_staff_task_completion_record.sql`, 시험 `test/integration/test_staff_task_completion_pg.py`), 본사 기준 수신함과 수신 확인(`web/app/work/standards/page.tsx`), 확정 근무표 열람과 정확한 내용 확인 영수증(재확인 포함, `0161_schedule_participant_acknowledgements.sql`, `test_schedule_participant_acknowledgement*_pg.py`), 결원 회신·철회·이견(`schedules.py:2685-3008`).
  - 없음: 확정 근무표 자체에 대한 이견, 업무 거절·문제 제기.
- 작업표 대비 공백
  1. 확정 근무표에 대한 이견 경로가 없다. 확인 영수증 표는 `(confirmation, actor)`당 1건이고 변경 불가이며 '이견' 상태가 없다(`0161...sql`). 이견 artifact(`employee_objection`)는 결원 후보 선택의 공정성 전용이다(`schedules.py:2931-3008`). 따라서 view-022의 '이견'은 결원 밖에서 도달할 수 없다.
  2. 확인 현황을 점주가 읽을 수 없다. 영수증을 읽는 코드는 본인 조회뿐이고(`src/infrastructure/persistence/schedule_acknowledgements.py`), 점주용 집계·API·화면을 찾지 못했다(`schedules.py`·`manager_work_sources.py`에서 영수증 참조 0건). F018의 '공유 확인'도 이 때문에 점주 쪽에서 확인되지 않는다. 쓰기만 있고 읽기가 없는 구조다.
  3. 업무에 대한 직원 응답이 완료 표시뿐이다. 상태가 `todo/in_progress/done`이고 거절·불가 사유·증빙 제출 경로가 없다(`operations.py:1964`, `StaffTaskStatusBody`). 요청(배정)과 수행(완료)은 구별되나, 수행하지 않은 이유는 남길 수 없다.
  4. 정정 요청 목록이 없어 직원이 자기 정정 상태를 찾을 수 없다. F020의 6번과 같은 공백이다.
  5. 매장 이동 시 이전 매장의 멤버십이 자동으로 끝나지 않는다. 재초대는 `users.store_id`를 새 매장으로 바꾸지만 이전 `tenant_memberships`는 그대로 active이다(`invitations.py:581-596`, 멤버십 종료는 별도 `control_plane.py:544`). '이동' 시험(`test_schedule_participant_acknowledgement_pg.py`의 wrong-scope)은 활성 멤버십 기준이라 통과하지만, 이동 후 이전 매장 정보 차단은 확인되지 않았다.
- 첫 반례 시험 후보
  - `test_employee_can_object_to_a_published_shift_and_the_manager_sees_it`: 확정 근무 1건에 직원이 이견을 남기면 점주 조회에 뜨고 확인 영수증과 별개 기록이어야 한다. 현재는 경로가 없어 실패한다. 픽스처: `test_schedule_participant_acknowledgement_pg.py`의 확정본.
  - `test_manager_can_list_who_acknowledged_the_current_publication`: 확정본별 확인·미확인 직원 목록. 구버전 영수증은 현재 본으로 세지 않아야 한다.
  - `test_transferred_staff_loses_old_store_reads_after_move`: 매장 A→B 재초대 뒤 A의 업무·근무표·정정 조회가 거절돼야 한다(또는 이동이 허용 조합이 아니라는 결정이 먼저 필요).
- 구현 크기: M. 이견 원장(신규 테이블·RLS), 점주 조회·화면, 직원 화면 연결. 업무 완료 기록은 재작성하지 않는다.
- 사용자 결정 필요: 예. '확정 근무에 대한 직원 이견은 점주 응답이 필요한 사건(case)으로 올리는가, 기록만 남기는가? 매장 이동 시 이전 매장 멤버십은 자동 종료하는가?'

### P71-F023 · 입사 준비·교육·장비·계정 인수인계
- 현재 구현
  - 있음: 초대 발급·목록·취소·미리보기·수락(256비트 토큰 해시, 단회성, 만료, 매니저는 직원만 초대, `src/infrastructure/api/invitations.py`), 수락 시 `users/staff/membership/토큰 claim`을 한 트랜잭션으로 만듦(`invitations.py:465-524`), 멤버십 종료·역할 변경과 감사(`src/infrastructure/api/control_plane.py:500-600`), 종료 후 옛 토큰으로 복구 방지(`invitations.py:542-578`).
  - 없음: 교육·장비·계정 항목, 항목별 사람 증거, 확정 채용 조건, 퇴사 인수인계. 실행 대장도 이 기능을 `new_contract`로 분류한다.
- 작업표 대비 공백
  1. 확정 채용 조건의 정본이 없다. 초대는 매장·역할·별칭·만료일만 가진다(`IssueInvitationBody`, `invitations.py:146-165`). 시급·계약 시간·시작일·교육 필요 항목이 어디에도 저장되지 않는다. `staff.hourly_wage_krw`는 있으나 채우는 쓰기 경로를 찾지 못했다(`schedules.py:1358-1384`은 읽기뿐이고 쓰기 `UPDATE staff` 검색 결과는 `onboarding.py:1619`의 전화 해시 하나).
  2. 입사일을 초대받은 사람이 직접 적는다. 수락 본문의 `hireDate`는 '미래 날짜 금지' 외 검증이 없고(`invitations.py:196-218`) 곧바로 `staff.hire_date`가 된다(`:599-628`). 이 값은 계속근로기간·연차·퇴직금 자격(F021)과 근무표 자격 검사(`schedules.py:2019-2030`)의 입력이다. 점주가 확정한 조건이 아니라 본인 진술이 정본이 된다. 클라이언트가 권한 값을 정하는 모양이다.
  3. 재초대가 기존 인사 정보를 덮어쓴다. `_insert_staff`의 `ON CONFLICT DO UPDATE`가 `name, role, employment_status, self_consent_ref, is_minor, hire_date`를 새 수락 값으로 바꾼다(`invitations.py:599-628`). 퇴사 후 복귀나 매장 이동 때 새로 입력한 입사일이 기존 계속근로기간을 지우고, 새로 입력한 생년월일이 `is_minor`를 바꿔 연소자 야간근로 금지 판정을 끌 수 있다. 복구(재채용) 항목의 핵심 결함이다.
  4. 퇴사·회수 경로가 부분적이다. 멤버십 종료는 있으나(`control_plane.py:544`) `staff.employment_status`는 `employed/applicant`뿐이라 퇴사 상태가 없고(`src/domain/entities/shift.py:96-100`), 종료 시 미래 확정 근무, 배정된 업무, 진행 중 출퇴근 세션을 어떻게 하는지 처리하는 코드를 찾지 못했다. 계정 회수가 외부 서비스에 필요한지는 대장에 지정돼 있지 않다.
  5. 교육 이수·장비 수령·계정 활성을 기록하는 표가 없다. 초대 발송(링크 생성)과 수락은 있으나 '안내를 보냄', '교육을 이수함', '장비를 받음'은 서로 다른 사람 증거로 분리돼 있지 않다. 작업표 edge('발송을 이수로, 초대를 외부 권한 승인으로 오인하지 않음')를 시험할 대상 자체가 없다.
- 첫 반례 시험 후보
  - `test_reaccepting_an_invitation_does_not_overwrite_hire_date_or_minor_flag`: 이미 `hire_date`가 있는 직원이 새 초대를 수락하며 다른 입사일·생년월일을 보내면 기존 값이 유지되거나 점주 확인 없이는 거절돼야 한다. 현재는 덮어써서 실패한다. 픽스처: `test/integration/test_staff_invitations_pg.py`의 수락 흐름을 두 번 실행.
  - `test_hire_date_comes_from_the_owner_confirmed_terms_not_the_invitee`: 초대에 점주가 확정한 입사일이 있고 수락 본문의 입사일은 무시되거나 불일치 시 거절돼야 한다(채용 조건 신규 계약 필요).
  - `test_sent_training_material_is_not_a_completed_training`: 교육 안내 발송 뒤에도 이수 항목은 '미확인'이고, 직원의 확인 또는 점주의 증빙 입력으로만 '이수'가 돼야 한다.
- 구현 크기: L. 채용 조건·준비 항목 스키마와 항목별 증거 계약(신규), 수락 경로 수정, 퇴사 인수인계, 화면이 필요하다. 계정 활성·회수 대상 서비스가 정해지기 전에는 외부 부분을 만들 수 없다.
- 사용자 결정 필요: 예. '입사일과 시급 같은 채용 조건은 점주가 초대 때 확정하는가, 수락 때 본인이 입력하는가? 계정 활성·회수는 어느 외부 서비스인가?'

## 권장 구현 순서
1. F020 정정 반영 계약. 승인된 정정을 읽는 유효 근태 투영을 먼저 정한다. 이후의 급여, 결원, 후보 확정이 모두 이 값에 의존한다. 같은 묶음에서 점주 직접 입력 경로(`submit_attendance`) 처리와 미퇴근 후보를 닫는다.
2. F020 '기록 없음' 후보의 사람 확정 경로. 이것이 닫혀야 F019의 결원 탐지가 실제 무단 결근에서 시작한다.
3. F021 급여 revision. 명세서에 입력 근거(근태·정정·요율 행·시급)와 revision을 저장하고, 시급과 요율을 요청 본문이 아니라 서버가 정하며, 금액 노출 게이트를 `GET/POST /v1/labor/payslips`에도 적용한다. 1번이 선행이다. 자격 판정과 전문가 위임 자료 패키지는 그 뒤에 둔다. 독립 노무 전문가 서명은 외부 조건이라 로컬 검증만 가능하다.
4. F023 채용 조건·복구. 초대에 확정 채용 조건을 싣고, 재수락이 인사 정보를 덮어쓰지 않게 고친 뒤 준비 항목 원장을 추가한다. 3번과 독립이나 입사일이 F021의 입력이므로 함께 정리한다.
5. F018 수요 정본과 서버 측 부족 슬롯 판단, 생성기 연결. 필요 인원 모델은 사용자 결정이 선행한다.
6. F019 결원 종결 원장과 선택 → 개정 초안 연결. 5번의 개정 경로와 1~2번이 선행이다.
7. F022 이견 원장과 점주용 확인 현황. 5번의 확정본 모델을 따른다. 작은 작업이라 5번과 병행할 수 있다.

사용자 결정이 먼저 필요한 항목은 F020(정정 반영 방식, 점주 직접 입력 폐기 여부), F021(revision 보존 방식), F023(채용 조건 확정 주체, 외부 서비스), F018(필요 인원 입력 방식)이다. 이 네 가지가 정해지기 전에는 해당 구현을 시작하지 않는 편이 안전하다.

## 서로 같은 파일을 건드리는 충돌 지점
- `src/infrastructure/api/operations.py`(3,707줄): F020 정정·세션·후보, F021 명세서·마감 투영, F022 업무 갱신이 모두 이 한 파일에 있다. 같은 시기에 병렬로 고치면 충돌한다. F020 → F021 → F022 순으로 직렬화하거나, 먼저 근태·급여를 별도 모듈로 나누는 정리 작업을 한 번 하는 것이 낫다.
- `src/infrastructure/api/schedules.py`(4,759줄): F018 초안·승인 준비, F019 결원·선택, F022 확인 영수증 라우트가 한 파일이다. F018과 F019를 병렬로 두지 않는다.
- `src/infrastructure/api/invitations.py`와 `src/infrastructure/persistence/migrations`: F023은 초대 수락을 바꾸고 F021의 입사일 입력과 `staff` 표를 공유한다. `staff` 표를 바꾸는 마이그레이션(시급·입사일 출처)은 F021과 F023이 같은 열을 건드릴 수 있다.
- 마이그레이션 번호: 작업 트리의 최신은 0344이다. 인계 문서가 0343 재이동을 인수 전이라고 적었으므로, 새 마이그레이션을 만들기 직전에 번호를 다시 확인한다.
- 시험 파일: `test/integration/test_employee_operations_api_pg.py`는 점주 직접 입력 경로를 정상 경로로 쓴다(720-735줄 부근). F020에서 그 경로를 바꾸면 이 파일과 `test/integration/test_attendance_missing_candidate_pg.py`의 픽스처가 함께 바뀐다.
- 웹: `web/lib/schedule-authoring.ts`와 `web/components/ScheduleAuthoring.tsx`(F018), `web/components/StaffAttendance.tsx`·`LaborCorrectionSection.tsx`(F020·F022)는 각각 한 기능이 소유한다. `web/lib/api/generated.ts`는 작업 트리에 이미 수정 중인 변경이 있어(R3 쪽 산출) 생성 순서를 맞춰야 한다.

## 조사 한계
- 시험을 실행하지 않았고 DB에 접속하지 않았다. 위 공백은 소스와 마이그레이션 읽기로 확인했다.
- F019의 native 연락(준비·승인·야간 보류·회신)은 시험 이름까지 확인했으나 내부 상태 전이를 모두 따라가지는 않았다.
- `attendance_records`의 DB 수준 불변 여부, 이전 매장 멤버십 차단, 점주용 확인 현황의 부재는 검색 결과가 0건이라는 근거다. 착수 때 한 번 더 확인한다.
