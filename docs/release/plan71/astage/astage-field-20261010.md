# A단계 현장·직원 영역 조사 결과

담당 기능 8개의 A단계(현재 경로 대조) 절을 모두 작성했습니다. 이 조사만으로 기능 완료를 표시하지 않았으며, 모든 기능의 상태는 A단계 조사 완료입니다.

- [x] P71-F015 오픈·마감 체크리스트와 후속 확인 (A단계 절 작성)
- [x] P71-F016 사진 증빙 업로드·사람 판정·재요청 (A단계 절 작성)
- [x] P71-F017 사고·설비·안전 사건 대응과 복구 (A단계 절 작성)
- [x] P71-F018 근무표 생성·검토·확정·공유 (A단계 절 작성)
- [x] P71-F020 출퇴근·근태 누락·정정 (A단계 절 작성)
- [x] P71-F021 노무 계산·급여 근거·전문가 검토 준비 (A단계 절 작성)
- [x] P71-F022 직원 오늘 할 일·매뉴얼·근무표·이견 (A단계 절 작성)
- [x] P71-F023 입사 준비·교육·장비·계정 인수인계 (A단계 절 작성)

(제외: P71-F019 결원 조율과 승인된 직원 연락)

---

표기: 경로의 `W`는 `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`입니다. 모든 경로는 W 기준 상대 경로이며, 시험을 실행하지 않은 항목은 '정적 확인'입니다. PG 시험은 이번 조사에서 실행하지 않았습니다.

## P71-F015 · 오픈·마감 체크리스트와 후속 확인

사용자 결과: 점주가 선언된 기준 버전으로 오픈·마감 점검을 만들어 직원에게 배정하고, 직원이 수행한 근거와 면제·누락 처리 이력이 모두 맞을 때만 마감됩니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 기준 선언: `src/infrastructure/api/operation_sessions.py:1409`(`_scheduling_plan`이 고정된 선언과 내용 해시를 다시 읽음), `:1298`(`effective_declaration`). API `GET /v1/operations/declarations/effective`, `GET /v1/operations/templates/{kind}/versions`. 담당 후보 `GET /v1/operations/assignable-members`(`:2390`). 시험 `test/integration/test_operation_session_declaration_pg.py`, `test_operation_session_declaration_authority_pg.py`, `test_operation_session_assignees_pg.py` | 있음·연결됨(정적 확인) | 라우터는 `src/infrastructure/api/main.py:897`에서 조립되고 서비스는 `src/infrastructure/composition/parts.py:1666`이 만듭니다. 웹 BFF는 `web/app/api/operations/[...operation]/route.ts`이며 경로 허용 목록은 `web/lib/operation-routes`에 있습니다 |
| compute | 항목 상태 전이와 마감 판정은 도메인이 소유합니다. `src/domain/entities/operation_session.py:400`(`record_result`: 증빙 종류·최소 개수·선행 항목·확인 서명 검사), `:515`(`_require_complete_items`: 고정 항목 전체가 done 또는 waived여야 함), `:526`(`assess_completion`), `:539`(`close`). 시험 `test/unit/exe/test_operation_session.py`, `test_operation_session_close_assessment.py`, `test_operation_session_dependencies.py` | 있음·연결됨 | 단위 시험 3개 파일은 실행해 확인했습니다(아래 '실행 결과' 참고) |
| prepare | 세션 준비본: `operation_sessions.py:1503`(`schedule_session`: 매장·종류·영업일·템플릿 버전으로 중복을 접고, 선언 해시를 고정). `POST /v1/operations/sessions`(`:2579`). 알림 미리보기 `create_notification_preview`(`:2215`, `POST .../notification-previews`)는 승인 대기 준비본만 만듭니다 | 있음·연결됨(정적 확인) | 알림은 미리보기까지이며 발송 효과는 이 기능의 범위가 아닙니다 |
| act | 직원 수행: `submit_evidence`(`:1937`, `POST .../items/{item_id}/evidence`). 점주 면제 `waive_item`(`:2059`), 재배정 `reassign`(`:2127`), 개시 `open_session`(`:1610`), 마감 `close_session`(`:1631`). 마감은 면제 감사 기록이 없으면 거부하고(`:1654`~`:1667`), 예외 케이스가 있으면 해결 상태로 전환합니다(`:1676`~`:1700`) | 있음·연결됨 / 결함 2건 | 결함 1: 어떤 항목도 '면제 불가'로 선언할 수 없습니다. `OperationItemDefinition`(`operation_session.py:118`)과 `TemplateItemBody`(`operation_sessions.py:135`)에 면제 가능 여부 필드가 없고 `waive_item`은 심각도와 무관하게 면제를 허용합니다. 결함 2: 기한이 지난 항목을 누락으로 바꾸거나 후속 케이스를 만드는 코드가 없습니다. 케이스 투영(`_project_current_exception`, `:1906`)은 누군가 missing·uncertain·rejected를 제출해 EXCEPTION이 되었을 때만 동작합니다 |
| verify | 마감 확인: 마감 시 고정 선언 전체와 실제 항목 행을 비교(`_completion_plan` `:1707`, `close_session` `:1631`). 시험 `test/integration/test_operation_session_close_assessment_pg.py`(`test_manager_cannot_close_incomplete_items` `:154`, `test_unaudited_raw_waiver_cannot_satisfy_manager_close` `:237`, `test_missing_declared_result_cannot_be_mistaken_for_a_complete_collection` `:198`), `test_operation_session_http_pg.py:180`(`test_closing_before_the_work_is_done_is_refused`) | 있음·연결됨(정적 확인) / 평가 공백 | 기준 개정 뒤 종결을 막는 검사는 없습니다. 마감은 세션에 고정된 옛 선언(`entity.template_sha256`)만 기준으로 하므로, 새 버전이 발효돼도 옛 버전으로 마감됩니다. 이것이 계약 위반인지는 계획서 확인이 필요합니다(추정) |
| 화면 | 점주: `/ops/sessions/[sessionId]`(`web/app/ops/sessions/[sessionId]/page.tsx`) → `web/components/InspectionSession.tsx`, 목록·생성 `web/app/ops/checklist-status/page.tsx` → `InspectionSessionList.tsx`, `InspectionSessionCreate.tsx`. 직원: `/work`(`web/app/work/page.tsx`)와 `/work/inspections/[sessionId]` → `StaffInspections.tsx`. 시험 `web/components/InspectionSession.test.tsx`, `InspectionSessionLifecycle.test.tsx`, `InspectionSessionAuthority.test.tsx`, `InspectionSessionEvidenceAuthority.test.tsx`, `StaffInspections.test.tsx` | 있음·연결됨 / 결함 1건 | 결함: 화면은 '확인했습니다' 확인 서명 증빙(`InspectionSession.tsx:97`, 버튼 `:319`)만 보낼 수 있습니다. 사진이 필요한 항목은 `web/lib/operation-session.ts:209`의 `blockedReason`이 '파일을 올리는 기능이 아직 없습니다'라고 표시하며 끝낼 수 없습니다. 그 항목은 점주 면제로만 닫힙니다 |

실행 결과(단위 시험, 닫힌 포트 DSN): `test/unit/exe/test_operation_session.py` 9 passed EXIT=0, `test_operation_session_close_assessment.py` 12 passed EXIT=0, `test_operation_session_dependencies.py` 15 passed EXIT=0. 나머지 파일은 영역 요약 아래 '시험 실행 기록'에 정리합니다.

평가 공백
- 정상(view-015.normal)과 실패(view-015.edge)를 한 번에 확인하는 시험이 없습니다. `e2e/live/tests/09-checklist-and-inventory.spec.ts:123`은 세션 생성·개시·화면 열기까지만 확인합니다(정적 확인). 필수 항목 수행에서 마감까지의 전체 흐름과 '면제 불가 항목 누락' 시나리오는 없습니다.
- 기한 초과 항목의 누락 처리와 후속 케이스를 확인하는 시험이 없습니다(코드도 없음).
- 기준 개정 뒤 옛 세션 마감 동작을 고정하는 시험이 없습니다.

외부 조건
- 없음. 로컬 PG와 웹으로 확인할 수 있습니다. 알림 발송은 미리보기까지이며 외부 채널을 쓰지 않습니다.

다음 B단계 후보
1. 면제 불가 항목 계약(신규 계약 필드). 변경 파일: `src/domain/entities/operation_session.py`(항목 정의에 면제 가능 여부 추가, 기본값은 해시에 영향이 없게 처리), `src/infrastructure/api/operation_sessions.py`(`TemplateItemBody`, `waive_item`이 면제 불가 항목을 거부), 필요하면 `src/domain/entities/work_plan.py`의 정본 해시 규칙과 마이그레이션. 필요한 하위 계약: 기존 `content_sha256` 보존(기본값이면 정본 payload에서 제외하는 현재 규칙). 시험: `test/unit/exe/test_operation_session.py` 확장, `test/integration/test_operation_session_pg.py::test_f02_reassign_and_waive...` 확장. 끝난 뒤 확인할 실제 상태: critical 항목 면제 요청이 409/422이고 감사 행과 항목 행이 바뀌지 않음. 겹침: 선언 해시와 `work_plan*.py`는 다른 기준 기능과 겹칠 수 있습니다.
2. 기한 초과 누락 후속. 변경 파일: `operation_sessions.py`에 기한 초과 조회·누락 전환 서비스 메서드 추가, 호출 경로(런타임 소비자 또는 라우트)는 별도 결정이 필요합니다. 시험: 시계 주입(`self._clock`)을 이용한 PG 시험. 끝난 뒤 확인할 상태: 기한 후 미제출 항목이 missing으로 기록되고 케이스가 생성되며 직원이 그 항목을 볼 수 있음. 겹침: PLAN70 Phase 7·8의 케이스 투영/루프 파일과 겹칠 수 있어 확인이 필요합니다.
3. 사진 항목을 끝낼 수 있게 하는 연결은 F016의 후보 1과 같은 하위 계약이므로 F016에서 함께 정합니다.

## P71-F016 · 사진 증빙 업로드·사람 판정·재요청

사용자 결과: 직원이 점검 항목의 사진을 올리면 원본과 시각이 기록되고, 점주가 사진을 보고 통과·재확인·미이행을 판정하며, 흐린 사진은 사유와 함께 다시 요청되어 보완 이력이 남습니다. AI 판독을 제공한다고 표시하지 않습니다.

현재 코드에는 사진 경로가 서로 연결되지 않은 두 갈래로 존재합니다. 갈래 A는 `manual_checks`(사진 업로드와 사람 판정)이고, 갈래 B는 점검 세션 항목의 `operation_item_evidence`(사진 종류 증빙)입니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 갈래 A 업로드: `src/infrastructure/api/operations.py:1435`(`submit_manual_check`), `src/infrastructure/drivers/web_upload.py:67`(`UploadDriver.upload`: 확장자·content-type·매직바이트 3중 일치, 크기 상한, 마크업 거부, 내용 주소 키), `src/application/use_cases/receive_manual_photo.py:19`. API `POST /v1/operations/manual-checks`(`operations.py:3275`, base64 JSON). 웹 BFF `web/app/api/manual-checks/route.ts`. 저장 테이블 `manual_checks`(`0001_init.sql:34`), 판정 테이블 `manual_check_judgments`(`0092_manual_check_judgments.sql`). 갈래 B: `operation_sessions.py:1937`(`submit_evidence`)가 사진 종류의 증빙 참조·해시를 받지만 파일을 받는 경로는 없습니다 | 있음·연결됨(갈래 A, 정적 확인) / 신규(갈래 B 업로드) | 갈래 A의 `manual_id`는 직원이 입력하는 자유 텍스트이며 세션·항목·Case와 연결하는 열이 없습니다(`ManualCheckSubmitBody` `operations.py:215`, `web/components/ManualCheckSubmit.tsx:30`). 따라서 '다른 Case 사진 거절'을 판정할 기준 자체가 없습니다 |
| compute | 판정 전이: `src/domain/value_objects/manual_check.py`(`MANUAL_CHECK_JUDGMENT_TRANSITIONS`: received → PASS·INVALID·FAIL, INVALID → PASS·FAIL, 종결 후 변경 없음), `src/application/use_cases/judge_manual_check.py`(`effective_manual_check_status`, `judge_manual_check_evidence`). 시험 `test/unit/domain/test_manual_check_judgment.py`(19 passed EXIT=0) | 있음·연결됨 | 갈래 B의 사진 완료 규칙은 AI 판독을 전제로 합니다. `src/domain/entities/operation_session.py:454`~`:460`은 사진 항목을 done으로 바꾸려면 `vision_judgment_ref`와 0.8 이상의 `vision_confidence`를 요구합니다. 사람 판정으로 완료하는 경로가 없어 계약과 어긋납니다 |
| prepare | 갈래 A에서 판정 전 준비본은 `status='received'` 행입니다. 재요청(보완 요청) 준비본은 없습니다. `ManualCheckJudgeBody`(`operations.py:232`)에 `note`가 있으나 화면은 보내지 않습니다(`web/components/ManualCheckJudge.tsx`의 `judge()`는 `judgment`와 `idempotencyKey`만 전송) | 신규(재요청) / 결함(note 미사용) | INVALID는 '다시 보라'는 점주 내부 상태일 뿐 직원에게 전달되는 요청이 아닙니다 |
| act | 판정: `operations.py:1502`(`judge_manual_check`), `POST /v1/operations/manual-checks/{check_id}/judge`(`:3302`), 웹 `web/app/api/manual-checks/[checkId]/judge/route.ts`. 판정 행은 추가 전용이며 같은 멱등 키는 한 줄로 접힙니다. 직원은 판정할 수 없습니다. 시험 `test/integration/test_manual_check_judgment_pg.py`(`test_a_recheck_can_still_move_and_both_rows_survive` `:109`, `test_a_settled_check_refuses_a_second_judgment` `:139`, `test_the_same_request_twice_does_not_become_two_judgments` `:162`, `test_another_tenants_evidence_is_not_judgeable` `:185`), `test_manual_check_submission_pg.py:297`(직원 판정 거부) | 있음·연결됨(정적 확인) | 외부 발송 효과는 없고 DB 추가 기록만 합니다 |
| verify | 일일 판정 봉투: `operations.py:2891`~`:2910`이 `manual_checks`의 현재 판정과 `available_judgments`를 만듭니다. 점주 화면 `web/components/ChecklistJudgmentBoard.tsx:192`가 `ManualCheckJudge`를 그립니다. 시험 `test_manual_check_submission_pg.py:319`(`test_the_daily_envelope_shows_the_judgment_not_the_submission_status`) | 있음·연결됨 / 결함 1건 | 결함: 점주가 판정하기 전에 사진 원본을 열어 볼 경로가 없습니다. 봉투(`operations.py:2893`~`:2906`)는 `photo_object_path`·서명 URL을 싣지 않고, 사진을 읽어 주는 라우트가 없습니다(`signed_url`을 사용하는 곳은 저장소 어댑터와 `web_upload.py` 반환값뿐임을 Grep으로 확인). 점주는 사진을 보지 못한 채 판정하게 됩니다 |
| 화면 | 직원 업로드: `/work`의 `web/components/StaffToday.tsx:250` → `ManualCheckSubmit.tsx`(파일 선택, `manualId` 직접 입력). 점주 판정: `ChecklistJudgmentBoard.tsx` → `ManualCheckJudge.tsx`. 시험 `web/components/ManualCheckSubmit.test.tsx`, `ManualCheckJudge.test.tsx`, `ChecklistJudgmentBoard.test.tsx` | 있음·연결됨 / 신규 | 직원 화면에는 자기 제출의 판정·재요청 사유를 보여 주는 부분이 없습니다(`StaffToday.tsx`에서 manual 관련 코드는 업로드 컴포넌트 연결뿐). 점검 세션 화면(`InspectionSession.tsx`)의 사진 항목은 '파일을 올리는 기능이 아직 없습니다'(`web/lib/operation-session.ts:209`)로 막혀 두 갈래가 화면에서도 만나지 않습니다 |

평가 공백 및 계약 불일치
- 중복 업로드: 현재 시험 `test/integration/test_manual_check_submission_pg.py:230`(`test_the_same_photo_twice_does_not_store_twice`)은 같은 사진을 두 번 올리면 저장은 한 번, 제출 행은 두 개가 맞다고 고정합니다. 작업표의 '중복 업로드 거절'과 반대입니다. B단계에서 어느 쪽이 정본인지 결정하고 이 시험을 바꿔야 합니다.
- 만료·보존: `manual_checks`에는 보존 기한·동의 열이 없고 정책으로 보존 기한을 정하는 코드는 갈래 B(`operation_sessions.py:1889` `_retention_until`)에만 있습니다. 만료된 증빙을 거절하는 시험이 없습니다.
- 정상 시나리오(다중 증빙에 사람 판정과 보완 이력 저장)를 처음부터 끝까지 확인하는 시험이 없습니다. 갈래 A는 판정 이력이 남는 시험(`:109`)이 있으나 업로드와 판정을 한 항목에 이어서 확인하지 않습니다.
- 정적 확인으로 통과한 단위 시험: `test/unit/domain/test_manual_check_judgment.py` 19 passed EXIT=0, `test/harness/test_manual_check_write_path_is_wired.py` 3 passed EXIT=0. PG 시험은 실행하지 않았습니다.

외부 조건
- 사진 저장소는 로컬 파일 저장소(`src/infrastructure/storage/local_file_storage.py`)로 대역 없이 확인할 수 있습니다. 운영 저장소(GCS·Supabase)는 이 기능의 B단계 범위가 아닙니다. 외부 조건 해제는 하지 않았습니다.

다음 B단계 후보
1. 사진 원본 열람 경로(점주가 판정 전에 사진을 볼 수 있게 함). 변경 파일: `src/infrastructure/api/operations.py`(역할·매장 범위를 확인한 뒤 서명 URL 또는 바이트를 돌려주는 읽기 라우트 추가, 일일 봉투에는 참조만 포함), `web/app/api/manual-checks/[checkId]/...`(BFF), `web/components/ChecklistJudgmentBoard.tsx`. 필요한 하위 계약: 사진 열람 권한(점주·본사만, 직원은 본인 제출만)과 저장소 포트의 `signed_url`. 시험: `test/integration/test_manual_check_judgment_pg.py`에 열람 권한 시험 추가, 웹 컴포넌트 시험. 끝난 뒤 확인할 상태: 점주 계정은 사진을 열고, 다른 테넌트·다른 매장 계정과 감사 역할은 거부됨.
2. 재요청(보완 요청)과 직원 확인. 변경 파일: `ManualCheckJudge.tsx`(재확인 사유 `note` 전송), `operations.py`(직원 본인 제출 목록·판정·사유를 돌려주는 읽기), `StaffToday.tsx` 또는 새 직원 컴포넌트. 필요한 하위 계약: 사유 허용 형식(자유 텍스트 금지 규칙이 `InspectionSession.tsx`에 있으므로 정해진 사유 코드 사용 여부 결정). 시험: `test_manual_check_judgment_pg.py`, 직원 화면 시험. 끝난 뒤 확인할 상태: INVALID 판정 뒤 직원 화면에 사유와 재제출 안내가 보이고, 재제출 행이 판정 이력에 이어짐. F015·F022와 직원 화면 파일(`StaffToday.tsx`)이 겹칩니다.
3. 사람 판정을 점검 세션 항목 완료로 연결하는 하위 계약 결정(신규 계약). 두 안: (가) `manual_checks`에 세션·항목 참조를 추가하고 PASS 판정이 항목 증빙으로 이어짐, (나) 세션 항목 사진 증빙의 AI 판독 요구(`operation_session.py:454`)를 사람 판정 참조로 대체. 어느 쪽이든 마이그레이션과 `record_result` 변경이 필요하고 F015 완료 조건에 직접 걸리므로 B단계 착수 전에 사용자 확인이 필요합니다(추정: 안 (나)는 기존 해시·시험에 미치는 영향이 큼).

## P71-F017 · 사고·설비·안전 사건 대응과 복구

사용자 결과: 직원이나 점주가 사고를 접수하면 위험도에 맞는 사람 연결 안내가 즉시 나오고, 책임자가 정해지며, 복구 근거를 남겨야 종결됩니다. 시스템은 안전을 확정하거나 119·기관에 자동으로 신고하거나 설비를 원격으로 제어하지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 사고 접수 `src/infrastructure/api/incidents.py:491`(`PostgresIncidentService.intake`), `POST /v1/incidents`. 직원·점주·본사가 접수할 수 있고(`_REPORT_ROLES` `:73`), 읽기·관리는 점주 계열입니다. 신호 원천: `src/infrastructure/runtime/incident_signals.py`(`PostgresIncidentSignalWorker`, 서버가 보관한 상태에서만 신호를 재구성), `src/domain/services/incident_signal.py:86`(`correlate_incident_signal`), 런타임 조립 `src/infrastructure/composition/runtime.py:3020`·`:3450`. 점주 신호 확인 `POST /v1/incidents/manual-signal-attestations`(`incidents.py:1037`). 웹 직원 접수 `/work/incident` → `web/components/StaffIncidentIntake.tsx`, `web/lib/incident-intake.ts` | 있음·연결됨(정적 확인) | 라우터는 `src/infrastructure/api/main.py:792`, 서비스는 `src/infrastructure/composition/parts.py:1458`에서 조립됩니다. 시험 `test/unit/incident/test_incident_signal.py`(7 passed), `test/unit/runtime/test_incident_signal_composition.py`, `test/integration/test_incident_pg.py:259` |
| compute | 심각도·확신도 정책 `src/application/use_cases/incidents.py:20`(`classify_incident_severity`: 안전·의료, 개인정보·보안은 항상 S3, 위험 미확인이면 낮은 확신도), 상태기계와 불변식 `src/domain/entities/incident.py`(`open_incident` `:337`, `acknowledge_incident` `:410`, `attest_runbook_step` `:437`, `take_over_incident` `:468`, `close_incident` `:498`, `reopen_incident` `:527`; 종결은 사람의 종결 증빙 필수 `:265`). 사람 먼저 안내 `src/domain/services/incident_case_projection.py:41`(`incident_human_first_cta`: 안전·의료는 유형만으로 `call_112_or_119_directly`). 시험 `test/unit/incident/test_incident_state.py`(4 passed), `test_runbook_policy.py`(2 passed), `test/unit/incident/test_incident_case_projection.py` | 있음·연결됨 | 단위 시험은 실행해 통과했습니다(EXIT=0). 접수가 승인 대기를 거치지 않습니다: `intake`는 승인 단계 없이 저장 후 케이스를 투영합니다(`incidents.py:491`~`:543`) |
| prepare | 연락 준비본 `src/domain/services/incident_contact.py:65`(`prepare_incident_contact_preview`: 대상 1~20명, 동의 근거, 기한, 해시 고정, 승인 계약 A1, 위험 등급 R3, `external_effect_performed`는 항상 False), API `POST /v1/incidents/{id}/approval-request`(`incidents.py:1182`, 이름과 달리 승인함에 올리지 않고 준비본만 돌려줌). 시험 `test/unit/incident/test_incident_contact.py`(2 passed), `test/unit/api/test_incidents_api.py:117`(5 passed 중) | 있음·연결됨(API까지) / 미배선(웹) | 웹 BFF 허용 목록(`web/lib/manager-catchall-routes.ts:115` `INCIDENT_ACTIONS`)에 approval-request가 없고, 어느 화면도 호출하지 않습니다. 준비본이 승인함·발송 큐로 이어지는 코드도 없습니다(`incident_contact.py` docstring: 'without staging approval or outbox rows'). 외부 연락은 PLAN70 범위입니다(작업표 '외부연락만070') |
| act | 책임자 확인 `acknowledge`(`incidents.py:739`), 사실 추가 `add_fact`(`:707`), 인수 `take_over`(`:882`), 대응 단계 기록 `complete_step`(`:771`, 검토된 런북 필수), 종결 증빙 `attest_closure`(`:809`, `POST /v1/incidents/{id}/manual-attestations`), 재개 `reopen`(`:848`). 케이스 상태 투영은 각 메서드의 `_case_projector` 호출입니다. 금지 행동 시험 `test/security/test_incident_forbidden_actions.py`(4 passed), `test/integration/test_incident_pg.py:222`(긴급 실행 라우트 부재) | 있음·연결됨 / 결함 1건 | 결함: 검토된 런북을 운영 경로로 등록하는 코드가 없습니다. `incident_runbook_versions`에 INSERT하는 곳은 시험(`test/security/test_incident_rbac_rls.py:63`)뿐입니다(migrations·src Grep 확인). 따라서 실제 사고는 모두 `runbookStatus='blocked_unreviewed'`이고 `complete_step`은 항상 409입니다(`test_incident_pg.py` 단계 시험이 이를 고정). 복구 단계 추적이 실제로는 쓰이지 못합니다 |
| verify | 복구 근거: 종결 시 `resolution_code`, `evidence_refs`, `residual_risk_ref`를 가진 사람의 증빙이 필요합니다(`incident.py:162`, `:265`). 시험 `test/integration/test_incident_pg.py:91`(`test_manual_incident_loop_is_durable_human_first_and_external_effect_free`: 접수 → 직원 확인 거부 → 점주 확인 → 단계 409 → 종결 → 재개 → 목록 → 케이스 상태), `test/security/test_incident_rbac_rls.py:36` | 있음·연결됨(정적 확인) / 평가 공백 | 위 통합 시험은 하나의 긴 시나리오이며 '긴급 상황에서 승인 대기로 지연되지 않음'을 지연 시간이나 승인 단계 부재로 직접 확인하는 항목은 없습니다(승인 부재는 코드 구조로 보임, 추정) |
| 화면 | 직원: `/work/incident`(`web/app/work/incident/page.tsx`) → `StaffIncidentIntake.tsx:167`('먼저 안전을 확보하고 119·점주에게 연락'). 점주: `/store/incidents`와 `/store/incidents/[incidentId]`(`CaseDetailShell` + `IncidentCloseForm.tsx`: 확인·종결·재개 버튼만). BFF `web/app/api/incidents/route.ts`, `web/app/api/incidents/[incidentId]/[...action]/route.ts`. 사실 표시 `web/lib/case-detail.ts:136`('사람이 먼저'), `:156`('외부로 연락하지 않습니다'). 시험 `web/components/IncidentCloseForm.test.tsx`, `web/lib/incident-closure.test.ts`, `web/lib/incident-intake.test.ts` | 있음·연결됨 / 미배선 3건 | 미배선: (1) 사실 추가(`facts`), (2) 인수(`take-over`)는 BFF에는 있으나 화면 버튼이 없습니다(`IncidentCloseForm.tsx`에서 acknowledge·close·reopen만 확인), (3) 연락 준비본은 BFF·화면 모두 없습니다. 직원은 자기가 접수한 사고의 진행 상태를 볼 수 없습니다(직원 목록 조회는 403, `test_incident_pg.py` 확인) |

평가 공백
- 복구까지의 전체 흐름(접수 → 책임자 → 단계 → 복구 증빙 → 종결)은 검토된 런북이 없는 상태에서만 시험됩니다. 검토된 런북이 있는 상태의 단계 기록 정상 경로는 `test/unit/incident/test_runbook_policy.py`와 도메인 수준에서만 확인됩니다.
- 위험 과소평가(예: current_danger를 모름으로 접수한 안전 사건)가 S3와 human-first로 처리되는 점은 정책 코드로 보이나, 화면에서 점주에게 같은 안내가 즉시 도달하는지를 확인하는 시험은 없습니다.
- 웹 화면에서 사실 추가·인수·연락 준비본을 시험하는 항목이 없습니다.

외부 조건
- 112/119/기관 신고, 업체 연락, 시설 제어는 의도적으로 제공하지 않습니다(`INCIDENT_LIMITATIONS` `incidents.py:367`). 연락 발송은 PLAN70 승인된 외부 효과 범위이며 이 조사에서 해제하지 않았습니다. 이 기능의 B단계는 로컬 PG와 웹으로 대역 없이 확인할 수 있습니다.

다음 B단계 후보
1. 검토된 런북 등록 경로. 변경 파일: 런북 등재를 맡을 서비스와 라우트(예: `src/infrastructure/api/incidents.py` 또는 별도 모듈), `incident_repository.py`, 마이그레이션 필요 여부 확인. 필요한 하위 계약: 검토 서명 참조, 유효 기간, 금지 행동 목록(`incident_runbook_versions` 열 기준). 중요: 런북 내용을 임의로 만들면 '검토되지 않은 런북을 검토됨으로 표시'하게 되므로, 등록 주체와 검토 서명의 출처를 사용자와 정해야 합니다. 시험: `test/integration/test_incident_pg.py` 확장. 끝난 뒤 확인할 상태: 실제 접수 사고가 `reviewed_frozen`이 되고 단계 기록이 200.
2. 점주 화면에 사실 추가·인수·단계 기록 버튼 연결. 변경 파일: `web/components/IncidentCloseForm.tsx`(또는 분리), `web/lib/incident-closure.ts`, `web/lib/case-detail.ts`. 하위 계약은 이미 BFF·API에 있습니다. 시험: `web/components/IncidentCloseForm.test.tsx` 확장. 끝난 뒤 확인할 상태: 점주가 화면에서 인수하면 사고 상태가 needs_takeover로 바뀌고 타임라인이 늘어남. F022와 직원 화면 파일은 겹치지 않으나 PLAN70 Phase 7·8이 케이스 상세 화면(`CaseDetailShell`)을 바꿀 수 있어 확인이 필요합니다.
3. 직원 본인 접수 사고의 진행 상태 열람(직원 범위 읽기 API와 화면). 변경 파일: `incidents.py`(본인 접수분만 반환하는 읽기), `web/app/work/incident/page.tsx`. 시험: `test/security/test_incident_rbac_rls.py` 확장. 끝난 뒤 확인할 상태: 직원은 본인 접수분만 보고 타인 접수분은 보이지 않음.

## P71-F018 · 근무표 생성·검토·확정·공유

사용자 결과: 점주가 직원 근무 가능 입력을 바탕으로 법정 제약을 지키는 근무표 초안을 만들고, 공석과 위반을 숨김없이 검토한 뒤 정확한 승인으로 확정하고 직원에게 공유합니다. 입력이 바뀌면 옛 승인은 쓰이지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 주기 `POST /v1/schedules/cycles`(`src/infrastructure/api/schedules.py:4578`, 서비스 `:1698`), 직원 근무 가능 `PUT /v1/schedules/cycles/{id}/availability/me`(`:4668`, 서비스 `:1581`; 주체는 검증된 직원 신원에서만 도출), 읽기 `GET /v1/schedules`(`:4560`), `GET /v1/schedules/cycles/{id}`(`:4586`). 입력 변경 감지는 `_current_input_watermark`입니다. 웹 BFF `web/app/api/schedules/[[...operation]]/route.ts`. 시험 `test/integration/test_schedule_api_pg.py:1101`(`test_availability_subject_is_always_derived_from_verified_staff_identity`), `test/integration/test_schedule_input.py`(4 passed) | 있음·연결됨(정적 확인) | 라우터는 `src/infrastructure/api/main.py:873`에서, 서비스는 `src/infrastructure/composition/parts.py:1609`(`build_schedule_service`)에서 조립됩니다 |
| compute | 결정론 생성 `src/application/use_cases/generate_schedule.py`(`generate_schedule`: 각 배정 전에 `check_labor_constraints`, 미충족 슬롯 `UnfilledSlot`, 대체 인력 추천, 기본 자율성 L1), 제약 `src/domain/services/labor_constraints.py`. 시험 `test/integration/test_generate_schedule.py`(9 passed EXIT=0: 위반 0건, 미충족 표시, 연소자 제외, 입력 부족 시 예외). 제품 초안 검증 `schedules.py:2085`~`:2127`(서버가 제출된 배정에 `check_labor_constraints`와 `detect_conflicts`를 적용) | 있음·연결됨 / 미배선 1건 | 미배선: `generate_schedule`의 호출처는 에이전트 도구 `propose_schedule`(`src/infrastructure/runtime/tool_execution.py:664`)뿐이고 결과는 `pending_writes`의 `schedule_draft`에 저장됩니다. 제품 초안 라우트(`POST /v1/schedules/cycles/{id}/drafts`, `schedules.py:1752`)는 클라이언트가 보낸 배정(`CreateScheduleDraftBody.assignments`)을 받아 검증만 하며, 생성기 결과를 이 초안 버전으로 옮기는 코드는 `schedules.py`에서 찾지 못했습니다(Grep, 추정: 연결 없음). 점주 화면(`web/components/ScheduleAuthoring.tsx`)은 직원·시각을 직접 입력합니다 |
| prepare | 초안 버전 `schedule_draft_versions`(불변, 입력 해시 `input_watermark`, `approval_ready`, `blocking_inputs`). 승인 준비본 `prepare_schedule_approval`(`schedules.py:3638`, `POST /v1/schedules/drafts/{draft_id}/approval-request` `:4695`)은 최신 버전이 아니거나(`:3473`), 입력이 바뀌었거나(`:3474`), 공석·위반 같은 차단 사유가 있으면(`:3476`) 거부합니다. 채널이 `kakao`이면 연결 없음으로 막습니다(`:3664`). 시험 `test_schedule_api_pg.py:608`(`test_schedule_cycle_and_draft_are_immutable_proposals_with_exact_diff`), `:662`(`test_employee_availability_invalidates_old_draft_and_prepares_exact_fail_closed_saga`) | 있음·연결됨(정적 확인) | 공석과 위반을 확정 전에 막는 규칙은 코드에 있습니다 |
| act | 승인과 확정: 준비본이 공유 그래프 실행(`peo01`)으로 이어지고(`schedules.py:3652`~`:3720`), 승인되면 집계 작업기(`src/infrastructure/runtime/schedule_approval.py`)만 근무 버전을 기록(`schedule_shift_version_commit`)하고 앱 안내를 큐에 넣습니다(`schedule_staff_notify`, 확정 행 INSERT `:471`). 시험 `test/integration/test_schedule_single_owner_approval_pg.py`(`:208` 단독 점주 승인과 실제 재개, `:237`, `:250`), `test/integration/test_schedule_confirmed_revision_pg.py`(개정은 승인 전 기존 공개본 유지 `:145`, 이중 승인은 한 번만 반영 `:337`) | 있음·연결됨(정적 확인) | 외부 발송 대역: 앱 내 안내만 실제 경로이고 카카오는 '커넥터 미연결'로 차단됩니다(`schedules.py:3664`). 평가 시 시험 어댑터로 외부 효과를 막는 요구는 현재 구조(앱 채널만 실행)와 맞습니다 |
| verify | 확정 확인: 직원 공개본 열람 `GET /v1/schedules/confirmations/me`(`schedules.py:4624`), 열람 확인 `POST .../confirmations/{id}/acknowledgements/me`(`:4646`; 포트 `src/infrastructure/persistence/schedule_acknowledgements.py`). 점주 쪽 실행 상태는 `runtime_linkage_status`(`schedules.py:3720` 이후: awaiting_approval, approved, executing, completed, stale, cancelled, failed). 시험 `test/integration/test_schedule_confirmation_visibility_pg.py`, `test_schedule_participant_acknowledgement_pg.py`, `test/integration/test_confirm_schedule.py`(5 passed EXIT=0) | 있음·연결됨 | 마지막 단계의 '직원이 실제로 봤는가'는 F022의 열람 확인이 맡습니다 |
| 화면 | 점주 `/ops/schedule`(`web/app/ops/schedule/page.tsx`) → `ScheduleAuthoring.tsx`(주기·초안 만들기·개정), `ScheduleApprovalBoard.tsx`(공석 있는 날 표시 `:86`, 위반 건수 `:229`), `ScheduleApprovalRequest.tsx`(승인 요청). 직원 `/work/schedule` → `StaffSchedule.tsx`. 시험 `web/components/ScheduleAuthoring.test.tsx`, `ScheduleAuthoring.revision.test.tsx`, `ScheduleApprovalRequest.test.tsx`, `web/lib/schedule-approval.test.ts`, `web/lib/schedule-authoring.test.ts` | 있음·연결됨 | `ScheduleAuthoring`의 안내문('법정 위반 여부는 초안을 만든 뒤 확인됩니다. 이 화면은 미리 판정하지 않습니다')은 서버가 검증하는 현재 구조와 맞습니다 |

실행 결과(닫힌 포트 DSN): `test/integration/test_generate_schedule.py` 9 passed, `test_confirm_schedule.py` 5 passed, `test/unit/api/test_schedule_api.py` 3 passed, `test/security/test_schedule_subject_scope.py` 4 passed, `test/unit/deploy/test_f03_schedule_migration.py` 2 passed, `test/integration/test_schedule_input.py` 4 passed, 모두 EXIT=0. 위 시험은 메모리 대역 또는 정적 검사이며 PG 시험은 실행하지 않았습니다.

평가 공백
- 생성기(`generate_schedule`)와 제품 초안 라우트 사이의 연결을 확인하는 시험이 없습니다. 생성기 시험은 메모리 대역에서 도메인 함수만 확인합니다.
- 정상 시나리오(제약을 지키는 초안 → 검토 → 확정 → 공유)는 PG 시험이 부분별로 있으나, 직원 근무 가능 입력 → 초안 → 승인 → 직원 열람 확인을 한 번에 이어서 확인하는 시험은 이번 조사에서 찾지 못했습니다. `e2e/live/tests/08-schedule-and-payroll.spec.ts`와 `e2e/demo/tests/09-ops-hub-and-schedule.spec.ts`가 있으나 내용을 이번에 확인하지 않았습니다.
- 부족 인력 슬롯이 승인 요청 화면에서 사용자 눈에 보이는지(공석을 숨기지 않음)는 `ScheduleApprovalBoard`의 표시 코드로만 확인했고 화면 시험은 확인하지 않았습니다.

외부 조건
- 카카오 알림톡 채널은 커넥터 미연결 상태로 코드가 차단합니다. 앱 채널은 외부 계정 없이 확인할 수 있습니다. 해제하지 않았습니다.

다음 B단계 후보
1. 생성기 결과를 제품 초안으로 연결. 변경 파일: `src/infrastructure/api/schedules.py`(생성기 호출을 서버 쪽 초안 생성 경로로 추가 또는 `propose_schedule` 제안을 초안 버전으로 가져오는 경로), `web/components/ScheduleAuthoring.tsx`(자동 초안 버튼). 필요한 하위 계약: 직원 프로필(`staff`, 연소자·입사일)과 근무 가능 입력에서 `SchedulingInput`을 만드는 서버 로직과 수요 입력(`demands`)의 출처. 수요 입력의 정본이 현재 어디인지 이번에 확인하지 못했으므로 B단계 전에 정해야 합니다. 시험: 신규 PG 시험(생성기 초안이 `blocking_inputs`와 정확히 일치), 기존 `test_generate_schedule.py` 유지. 끝난 뒤 확인할 상태: 부족 슬롯이 `uncovered_slots`로 저장되고 승인 준비가 거부됨. 겹침: `schedules.py`는 F019와 같은 파일입니다(담당 흐름이 다르므로 변경 구간 분리 필요).
2. 근무표 한 사이클을 이어서 확인하는 통합 시험. 변경 파일: `test/integration/test_schedule_api_pg.py` 확장. 끝난 뒤 확인할 상태: 입력 변경으로 옛 승인이 거부되고(409), 새 초안 승인 후 `schedule_confirmations`와 직원 열람 행이 생성됨.

## P71-F020 · 출퇴근·근태 누락·정정

사용자 결과: 직원이 본인 출퇴근을 기록하고, 계획 근무와 실제 기록이 다르면 점주가 이상 후보로 보며, 기록이 없는 경우를 결근으로 단정하지 않은 채 사람이 확인해 정정하고 그 이력이 감사 기록으로 남습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 직원 출근 `clock_in`(`src/infrastructure/api/operations.py:679`, `POST /v1/attendance/clock-in` `:3112`: 서버 시각, 당일 확정(committed) 근무 `shifts`에서 계획 도출, 타 매장·타 사용자·모호한 일정 거절), 퇴근 `clock_out`(`:746`, 조기퇴근 사유 필수, 퇴근 시점에 한 번 분류), 오늘 상태 `get_today_clock`(`:847`, `GET /v1/attendance/today` `:3133`). 점주 직접 입력 `submit_attendance`(`:658`, `POST /v1/attendance/sessions` `:3086`). 기록 조회 `list_attendance`(`:890`, 직원은 본인만). 웹 BFF `web/app/api/attendance/{clock-in,clock-out,today,corrections,exceptions}`. 시험 `test/integration/test_employee_operations_api_pg.py:332`(`test_staff_clock_lifecycle_is_durable_and_classifies_only_at_clock_out`), `:423`(KST 영업일 경계), `:447`, `:497` | 있음·연결됨(정적 확인) / 신규 1건 | 신규: 확정 근무(`shifts`)는 있는데 출근 기록이 전혀 없는 날을 찾아 후보를 만드는 코드가 없습니다. `FROM shifts`를 읽는 곳은 출근 처리(`operations.py:694`)와 근무표 계열(`schedules.py`, `schedule_acknowledgements.py`, `schedule_approval.py`)뿐이며 근태 집계는 `work_sessions`·`attendance_records`에 행이 있는 경우만 다룹니다(Grep). 따라서 한 번도 출근하지 않은 날은 이상 후보 목록에도 나타나지 않는다고 추정됩니다 |
| compute | 결정론 분류 `src/domain/services/attendance_classifier.py:29`(`classify`: 미배정 → 병결 → 기록 누락 → 조기퇴근(사유 필수) → 지각 → 정시), 상태 어휘 `src/domain/value_objects/attendance.py:11`(`RECORD_MISSING`과 `CONFIRMED_ABSENCE` 분리). 급여 영향 `attendance_exception_affects_payroll`(`src/domain/services/attendance_exception.py`). 시험 `test/unit/peo02/test_attendance_classifier.py`, `test_attendance_correction.py`, `test/unit/domain/test_attendance_exception.py` | 있음·연결됨 | `classify`는 출근 기록 부재를 `record_missing`(중립)으로만 분류하고 결근 확정은 사람 정정 절차만 만든다는 계약이 도메인에 있습니다. 단위 시험 결과는 아래 '시험 실행 기록'에 적습니다 |
| prepare | 이상 후보 `get_attendance_exceptions`(`operations.py:923`, `GET /v1/attendance/exceptions` `:3162`): 정상(on_time)은 접고 이상만 반환, 항목마다 `deterministic_basis`, `employee_fault_confirmed: False`(`_attendance_exception_envelope` `:2417`), `payroll_impact`, 진행 중 정정 상태를 포함합니다. 정정 요청 `create_attendance_correction`(`:1072`, `POST /v1/attendance/corrections` `:3180`): 직원은 본인 건만, 변경안·사유·증빙 참조를 담은 해시 고정 준비본(승인 계약 A2). 결근 확정은 사람이 입력한 사유가 필수(`AttendanceCorrectionChangeDTO` `:323`) | 있음·연결됨(정적 확인) | 시험 `test_employee_operations_api_pg.py:638`(`test_daily_status_keeps_record_missing_distinct_from_confirmed_absence`), `:855`(`test_f04_manager_views_and_subject_corrections_are_scoped`) |
| act | 정정 결정 `decide_attendance_correction`(`operations.py:1263`, `POST .../decision`): 요청자 본인은 결정할 수 없고(제작자-검토자 분리 `:1292`), 버전과 준비본 해시가 맞아야 하며, 승인·반려 이벤트를 추가 전용으로 기록하고 케이스를 해결 처리합니다. 이의 `dispute`(`:1328`), 철회 `withdraw`(`:1382`). 시험 `test_employee_operations_api_pg.py:720`(`test_f04_correction_dispute_and_payroll_close_remain_review_only`) | 있음·연결됨(정적 확인) / 결함 확인 필요 1건 | 승인된 정정은 이벤트로만 남고 원본 `attendance_records`를 바꾸지 않으며(`0054_f04_attendance_corrections.sql` 머리말: 'consumed only by read projections'), `attendance_records`에 INSERT하는 곳은 퇴근 처리 하나뿐입니다(`operations.py:823`). 정정이 반영되어 읽히는 곳은 급여 마감 봉투(`operations.py:2013` 이후 정정 JOIN), 결원 감지(`schedules.py:2508`, `:2659`), 사고 신호(`runtime/incident_signals.py:68`)입니다. 월 기록부 조회 `list_attendance`와 직원 근태 이력은 정정 전 원본을 보여 줍니다. 이것이 의도인지(감사용 원본 유지) 결함인지는 계획서 확인이 필요합니다(추정: 읽기 투영 설계라 의도, 단 직원 화면에서 승인된 정정이 이력에 보이지 않을 수 있음) |
| verify | 감사: 정정 이벤트는 `attendance_correction_events`(추가 전용, 이전 이벤트 참조 `supersedes_event_id`)에 행위자·역할·사유·증빙을 보존합니다(`operations.py:_append_correction_event`). 시험 `test/integration/test_employee_operations_api_pg.py:245`(역할·매장·본인 범위), `:681` | 있음·연결됨(정적 확인) / 평가 공백 | 동의 기록(개인정보 처리 동의)을 확인하거나 요구하는 코드가 근태 경로에서 보이지 않습니다(`operations.py`, `StaffAttendance.tsx` Grep). 작업표의 '동의'가 근태 입력에 별도 동의 기록을 뜻하는지는 확인이 필요합니다 |
| 화면 | 직원 `/work/attendance`(`web/app/work/attendance/page.tsx`) → `web/components/StaffAttendance.tsx`(근태 이력과 정정 신청, 이미 열린 정정을 미리 잠그지 못하고 409 분기로 방어), 오늘 출퇴근은 `/work`의 `StaffToday.tsx`. 점주 `/ops/attendance`(`web/app/ops/attendance/page.tsx`) → `StoreAttendanceLedger.tsx`(이상 후보), `LaborCorrectionSection.tsx`(정정 결정). 시험 `web/components/StoreAttendanceLedger.test.tsx`, `LaborCorrectionSection.test.tsx`, `e2e/tests/staff-attendance.spec.ts`, `e2e/tests/labor-correction.spec.ts` | 있음·연결됨 / 신규 1건 | 신규: 직원이 자기 정정 요청의 진행 상태(승인·반려)를 볼 목록 API가 없고 단건 조회만 있습니다(`StaffAttendance.tsx` 머리 주석 '내 정정 요청 목록 엔드포인트가 없다') |

평가 공백
- 정상 시나리오 '계획과 사실의 차이를 후보로 표시'는 기록이 있는 지각·조기퇴근·누락 상태에서만 확인되고, 기록이 전혀 없는 날은 확인되지 않습니다(코드도 없음).
- 실패 시나리오 '기록 부재를 결근 확정으로 전환하지 않음'은 `test_daily_status_keeps_record_missing_distinct_from_confirmed_absence`(`:638`)와 단위 분류 시험이 직접 확인합니다(정적 확인).
- 정정 승인 후 직원 화면의 이력과 점주 기록부가 어떻게 보이는지 확인하는 시험이 없습니다.

외부 조건
- 없음. 로컬 PG와 웹으로 대역 없이 확인할 수 있습니다(위치·생체 등 외부 입력을 쓰지 않음).

다음 B단계 후보
1. 출근 기록이 없는 확정 근무일을 후보로 만드는 읽기 경로(신규). 변경 파일: `src/infrastructure/api/operations.py`(`get_attendance_exceptions`에 `shifts`와 `work_sessions` 대조를 추가하거나 별도 읽기), `_attendance_exception_envelope`, `web/components/StoreAttendanceLedger.tsx`. 필요한 하위 계약: 기록 부재는 `record_missing`과 같은 중립 어휘로만 표시하고 `employee_fault_confirmed`는 False 유지. 시험: `test_employee_operations_api_pg.py` 확장. 끝난 뒤 확인할 상태: 확정 근무가 지났는데 출근 기록이 없는 직원이 '확인 필요(기록 없음)'로 보이고 결근으로 표시되지 않음. 겹침: 근무표 개정(`shifts`)과 F019 결원 감지(`schedules.py:2656`)가 같은 사실을 쓰므로 정의 충돌 확인이 필요합니다.
2. 직원 본인 정정 요청 목록과 승인 결과 표시. 변경 파일: `operations.py`(본인 정정 목록 읽기), `web/app/api/attendance/corrections/[[...operation]]/route.ts`, `StaffAttendance.tsx`. 시험: `test_employee_operations_api_pg.py:855` 확장. 끝난 뒤 확인할 상태: 직원이 본인 요청의 상태를 보고 다른 직원 요청은 보이지 않음. F022와 직원 화면이 겹칩니다.
3. 근태 동의 요건 확인(질문). 코드 변경 전에 사용자와 '동의'의 대상(위치·사진 등 개인정보를 쓰는지)을 정해야 하므로 B단계 후보가 아니라 선결 확인 항목입니다.

## P71-F021 · 노무 계산·급여 근거·전문가 검토 준비

사용자 결과: 점주가 확정된 근태와 검수된 요율, 적용일로 결정론 급여 계산 초안을 만들고, 정정이 있으면 재계산이 필요하다는 표시가 나오며, 독립 노무 전문가가 서명하기 전에는 금액과 법적 판단이 출시되지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 근태 원천: `work_sessions`(출퇴근 모두 있는 행)와 `attendance_records`. 요율·공휴일 원천: 검수된 규칙 번들 `src/infrastructure/persistence/lab01_rules.py`(`load_reviewed_lab01_bundle` `:260`, `provision_reviewed_lab01_rules` `:376`, 서명 검증 `_verify_approval_signature` `:163`). 번들 위치 `docs/release/lab01/`(`2026-review-package.json`, `README.md`, `2026-approval.json.example`). 적재 경로는 마이그레이션 스크립트 `scripts/db/migrate_storeos.py:181`이며 서비스 생성자의 번들 로더 주입은 `operations.py:618` | 있음·연결됨(정적 확인) | 시험 `test/integration/test_lab01_reviewed_rules_loader.py`는 PG가 필요해 이번 실행에서 3 skipped(EXIT=0)였고 증거가 아닙니다 |
| compute | 결정론 계산 `src/domain/services/labor_payroll.py:105`(`compute_payslip`: 상시근로자 수 미상이면 예외, 5인 미만 가산 면제, 최저임금 하한, 주휴, 공휴일·근로자의 날, 공제 요율 미적재 시 예외), 유스케이스 `src/application/use_cases/run_payroll.py`(`load_rate_set`은 `review_status='approved'` 행만, 휴일 캘린더 미적재 시 예외). 서비스 `create_payslip`(`operations.py:1854`, `POST /v1/labor/payslips` `:3406`). 시험 `test/unit/lab01/test_labor_payroll.py`(15 passed), `test_labor_payroll_headcount.py`(6 passed), `test_labor_payroll_holiday.py`(5 passed), 모두 EXIT=0 | 있음·연결됨 / 결함 확인 필요 1건 | 계산 입력은 `work_sessions`의 원본이며 승인된 근태 정정을 반영하지 않습니다(`operations.py:1872`~`:1880`). 정정 반영 없음은 게이트가 '재계산 필요'로 노출을 막는 설계입니다(아래 verify). 급여 입력의 시급과 요율 참조는 요청 본문에서 받습니다(`PayslipBody`). 시급이 어디서 검증되는지는 확인하지 못했습니다 |
| prepare | 준비본(검토용 초안): `get_payroll_close`(`operations.py:1976`, `GET /v1/labor/close` `:3439`)가 월별 근태, 정정, 명세서 초안, 요율 행, 서명 요건을 모아 `_payroll_close_envelope`(`:2553`)로 만듭니다. 초안은 `draft: True`, `external_effect: False`, `calculation_scope: deterministic_payroll_review_draft`로 표시됩니다. 웹 BFF `web/app/api/labor/close/route.ts` | 있음·연결됨(정적 확인) | 전문가 검토용 자료 패키지는 `docs/release/lab01/2026-review-package.json`과 `LAB01_REVIEW_PATHS`(`lab01_rules.py`)이며, 서명 대상 해시를 `scripts/checks/check_readiness_manifest.py --print-lab01-review-target`로 출력합니다. 화면에서 자료 패키지를 내려받거나 검토 요청을 보내는 기능은 없습니다 |
| act | 승인 효과는 없습니다. 이 기능에는 외부로 나가는 행위(신고·제출)가 없고, 자격 분쟁은 노무사 포트로만 위임하도록 `src/application/use_cases/run_labor_eligibility.py:54`(`escalate_eligibility_dispute`)에 정의되어 있습니다 | 미배선(고위험 인계) | `run_labor_eligibility`와 `escalate_eligibility_dispute`의 호출처는 제품 코드에서 찾지 못했습니다(Grep: `schedules.py:2080`의 주석과 `lab01_rules.py`의 경로 목록뿐). 자격 경계(퇴직급여·연차 등)를 판정하거나 노무사에게 넘기는 제품 경로가 없습니다 |
| verify | 노출 게이트 `src/domain/services/payroll_close_gate.py:108`(`evaluate_payroll_close_gate`): 서명 요건이 모두 충족되고 영속 규칙이 서명 번들과 정확히 일치해야 `expert_ready`, 승인된 정정이 있는 달에 명세서가 있으면 `blocked_correction_recalculation_required`, 미해결 정정(pending·disputed)은 경고. 금액 필드(gross, net 등)는 `amounts_exposable`일 때만 응답에 포함됩니다(`operations.py:2654`). 시험 `test_employee_operations_api_pg.py:720`(`test_f04_correction_dispute_and_payroll_close_remain_review_only`), `test/unit/lab01/` 계열 | 있음·연결됨(정적 확인) / 신규 2건 | 신규 1: 정정 후 재계산 경로가 없습니다. 게이트는 승인된 정정이 초안에 묶였음을 증명할 방법이 없어(`WARNING_APPROVED_CORRECTION_UNBOUND`) 영구히 노출을 막습니다. 신규 2: 실제 전문가 서명 파일이 없습니다. `docs/release/lab01/`에는 `2026-approval.json.example`만 있고 `2026-approval.json`은 없습니다(디렉터리 확인) |
| 화면 | 점주 급여 마감: 구 표면 키 `labor`의 `web/app/[surface]/page.tsx` → `web/components/LiveFeatureSurface.tsx:26`(`/api/labor/close` 읽기)과 `LaborCorrectionSection`(`:118`). 명세서 생성(`POST /v1/labor/payslips`)과 목록(`GET /v1/labor/payslips`)을 부르는 웹 BFF·화면은 없습니다(Grep: `web/app/api/labor`에는 `close`만 있음). 직원 본인 명세서 열람 화면도 없습니다 | 있음·연결됨(읽기만) / 미배선 1건 | 미배선: 명세서 생성·열람 API는 있으나 웹 연결이 없어 초안이 만들어지는 제품 경로가 화면에는 없습니다. 급여 표면이 남은 `[surface]` 키 8개 중 하나(`labor`)에 있다는 점은 AGENTS.md 개요에 근거해 알려 둡니다 |

실행 결과: `test/unit/lab01/test_labor_payroll.py` 15 passed, `test_labor_payroll_headcount.py` 6 passed, `test_labor_payroll_holiday.py` 5 passed, EXIT=0. `test/integration/test_lab01_reviewed_rules_loader.py`는 3 skipped로 PG 연결이 필요합니다(닫힌 포트 DSN에서는 스킵되므로 통과 증거가 아닙니다).

평가 공백
- 서명 요건과 요율 일치가 실제 상태에서 맞을 때와 어긋날 때의 응답(금액 노출 여부)을 비교하는 PG 시험은 `test_employee_operations_api_pg.py:720` 계열에 있으나 이번에 실행하지 못했습니다.
- 요율 적용일(효력일)에 따라 서로 다른 요율이 선택되는 경계 시험이 계산 단위 시험에는 있는지 이번에 확인하지 못했습니다(`load_rate_set`은 `effective_from` 정확 일치로 조회).
- 자격 경계 판정(`labor_eligibility`)을 제품 입력에서 끝까지 확인하는 시험이 없습니다(호출처가 없음).

외부 조건
- 독립 노무 전문가의 Ed25519 서명 승인 파일과 신뢰 키링(`lab01-trusted-reviewer-keys` Secret Manager)이 필요합니다. 로컬에서는 시험용 키로 서명 검증 경로만 확인할 수 있고(`test_lab01_reviewed_rules_loader.py`가 임시 키를 만듦) 실제 전문가 검토 결과를 대신할 수 없습니다. 이 조사에서 해제하거나 서명을 만들지 않았습니다. 출시 차단은 의도된 상태입니다.

다음 B단계 후보
1. 정정 후 재계산 경로(신규 계약). 변경 파일: `src/infrastructure/api/operations.py`(`create_payslip`이 승인된 정정이 있으면 그 변경을 적용한 근태로 계산하고 명세서 초안이 사용한 정정 참조를 저장), `src/domain/services/payroll_close_gate.py`(초안이 정정에 묶였는지 판단하는 입력), 마이그레이션(명세서에 정정 참조 열). 필요한 하위 계약: 승인된 정정의 반영 규칙(원본 불변 유지, 읽기 투영). 시험: `test_employee_operations_api_pg.py:720` 확장, 단위 시험은 게이트 입력 조합. 끝난 뒤 확인할 상태: 정정 승인 후 재계산한 초안이 `correction_refs`를 갖고 `blocked_correction_recalculation_required`가 해제되며, 서명이 없으면 금액은 계속 노출되지 않음. 겹침: F020 후보 2(직원 정정 목록)와 `operations.py` 같은 파일이므로 변경 구간을 나눠야 합니다.
2. 명세서 초안 생성·목록의 웹 연결(미배선). 변경 파일: `web/app/api/labor/payslips/route.ts` 신규, `LaborCorrectionSection.tsx` 또는 새 점주 컴포넌트. 필요한 하위 계약: 시급과 요율 참조의 출처 결정(요청 본문 입력인지 직원 프로필 값인지). 시험: 웹 컴포넌트·BFF 시험. 끝난 뒤 확인할 상태: 점주 화면에서 초안을 만들면 `payslips` 행이 생기고 전문가 서명이 없으면 금액 대신 검토 대기 표시. 겹침: `[surface]` 표면 정리(PLAN70 Phase 7·8 가능성)와 겹치는지 확인이 필요합니다.
3. 자격 경계와 고위험 인계 연결. 변경 파일: `run_labor_eligibility`를 호출하는 제품 경로 신규. 외부 노무사 포트(`LaborerOutsourcingPort`)의 실제 어댑터가 없으면 인계는 준비본 상태에서 멈춰야 하므로 B단계 범위를 사용자와 정해야 합니다(`LaborerOutsourcingPort`는 포트 정의와 도메인·유스케이스에서만 참조되고 `src/infrastructure`에는 구현이 없음을 Grep으로 확인했으므로 어댑터 부재로 추정).

## P71-F022 · 직원 오늘 할 일·매뉴얼·근무표·이견

사용자 결과: 직원이 웹 한 곳에서 본인에게 배정된 오늘의 점검과 할 일, 본사 기준 문서, 확정된 근무표와 변경본을 보고 각각 확인(읽음)하며, 다른 직원의 정보는 보지 못하고, 요청받은 일과 실제 수행한 일이 구별되어 표시됩니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 오늘 할 일: `GET /api/operations/daily-status`(직원 범위, `src/infrastructure/api/operations.py:1733` 부근의 `manual_staff_clause`), 점검 `GET /v1/operations/sessions`(직원은 본인 배정만 `operation_sessions.py:1742`), 근무표 `GET /v1/schedules/me`(`schedules.py:4594`, 서비스 `:4025`), 확정 공개본 `GET /v1/schedules/confirmations/me`(`:4624`; 포트 `src/infrastructure/persistence/schedule_acknowledgements.py:172`), 기준 문서 수신함(`web/app/work/standards/page.tsx` → `OperationDistributionInbox`). 시험 `test/integration/test_schedule_self_pg.py`, `test/integration/test_operation_session_list_pg.py`, `web/components/InspectionSessionListStaff.test.tsx` | 있음·연결됨(정적 확인) | 직원 범위를 좁은 창으로 따로 낸 설계입니다(`/work/schedule` 페이지 머리 주석: 직원에게 초안·후보 순위를 보이지 않음) |
| compute | 본인 범위 판정은 서버가 검증된 신원에서 도출합니다. 근무표 열람 확인의 내용 해시 `_view`(`schedule_acknowledgements.py:80`), 퇴사·권한 회수 후 차단 시험 `test_schedule_participant_acknowledgement_pg.py:201`, 타인 공개본 접근 차단 `:150`, `:160`. 시험 `test/security/test_schedule_subject_scope.py`(4 passed EXIT=0) | 있음·연결됨 | 직원이 다른 매장 대상을 가리키면 웹이 빈 근무로 바꾸지 않고 거절합니다(`StaffSchedule.acknowledgement.test.tsx` 'refuses cross-store targets') |
| prepare | 변경본 공개 시 새 확인 요구: `test/integration/test_schedule_participant_acknowledgement_revision_pg.py:23`(`test_revision_pending_keeps_old_receipt_then_new_publication_requires_new_explicit_ack`). 확인 명령은 `expected_draft_version`, `expected_content_sha256`, 멱등 키를 포함합니다(`web/components/ScheduleParticipantAcknowledgement.tsx:12`) | 있음·연결됨(정적 확인) | 서버가 시각·행위자를 위조하지 못하게 막는 시험 `:183` |
| act | 열람 확인 `POST /v1/schedules/confirmations/{id}/acknowledgements/me`(`schedules.py:4646`): GET은 확인을 기록하지 않고 명시적 클릭 후 POST만 영수증을 만듭니다(`:102` 시험). 점검 수행 `POST .../items/{item_id}/evidence`(F015와 같은 경로, 직원은 본인 항목만). 출퇴근은 F020. 직원 할 일 상태 변경 `PATCH /v1/staff-tasks/{task_id}`(`operations.py:3394`, 서비스 `:1822`, 직원은 본인 건만) | 있음·연결됨(정적 확인) / 미배선 1건 | 미배선: 직원 '오늘 할 일' 카드(`StaffToday.tsx:214`~`:236`)는 제목·본문·상태를 읽기 전용으로 그리며 완료 처리 버튼이 없습니다. `StaffTaskBoard`는 점주 화면 `/ops/tasks`에서만 사용됩니다(Grep). 따라서 요청(배정)은 보이나 직원이 수행했다고 기록하는 웹 경로가 일부 항목에서 없습니다 |
| verify | 열람 확인의 불변 영수증 RLS `test_schedule_participant_acknowledgement_pg.py:226`, 응답 유실 후 재시도가 같은 영수증 복원 `:127`, 병렬 순서 `:289`. 웹 시험 `StaffSchedule.acknowledgement.test.tsx`(8개 시나리오: 구버전 충돌 후 재조회와 재클릭, 서버 영수증이 바인딩되지 않으면 성공으로 보지 않음 등), `ScheduleParticipantAcknowledgement.context.test.tsx`(매장 전환 후 늦게 온 응답 무시), `web/app/work/hq03-work-entry.test.tsx` | 있음·연결됨(정적 확인) | '이견'은 근무표 자체에 대한 것이 아니라 공석 후보 응답·철회·이의(`POST /v1/vacancies/{id}/objections/me`, F019 소관)와 근무 가능 입력에만 있습니다. 확정 근무표에 대한 이견을 남기는 경로는 찾지 못했습니다(Grep: `StaffSchedule.tsx`, `ScheduleParticipantAcknowledgement.tsx`에 이의 관련 코드 없음) |
| 화면 | `/work`(`web/app/work/page.tsx`: `StaffToday` + `StaffInspections`), `/work/inspections/[sessionId]`, `/work/schedule`(`StaffSchedule.tsx`, `ScheduleParticipantAcknowledgement.tsx`), `/work/standards`, `/work/attendance`, `/work/incident`, `/work/vacancies/[vacancyId]`, `/work/more`, `/work/account`, `/work/support`. 셸 `web/components/StaffShell.tsx`. 시험 `web/components/StaffToday`(별도 시험 파일 없음), `StaffInspections.test.tsx`, `StaffSchedule.calendar.test.tsx` | 있음·연결됨 / 평가 공백 | '오늘 할 일'은 `daily-status`의 카드이고 점검 세션은 그 아래 별도 목록으로 두 흐름이 분리되어 있습니다. 한 화면에서 요청과 수행 근거를 이어 보여 주는지는 정적으로 확인하지 못했습니다 |

실행 결과: `test/security/test_schedule_subject_scope.py` 4 passed EXIT=0(닫힌 포트 DSN). 나머지 PG 시험과 웹 vitest는 이번에 실행하지 않았습니다.

평가 공백
- 정상(view-022.normal): 직원 본인에게 배정된 항목과 변경본 확인을 한 번에 이어서 확인하는 시험이 없습니다. 근무표 확인과 점검 수행, 기준 문서 확인이 각각 별도 시험입니다.
- 실패(view-022.edge): 매장 이동은 매장 전환 컨텍스트 시험(웹)이 있고 퇴사·권한 회수는 근무표 확인에서만 PG 시험이 있습니다. 점검 수행·할 일·기준 문서에서 퇴사 직원 차단을 확인하는 시험은 이번에 찾지 못했습니다(추정: 공통 `_require_active_store_member` 계열이 막지만 기능별 시험 없음).
- 이견 유실 확인: 이견을 제출하는 대상별(근무표/점검/할 일) 경로가 하나뿐이어서 유실 시나리오 시험 자체가 없습니다.

외부 조건
- 없음. 앱 안 확인은 로컬에서 대역 없이 확인할 수 있습니다. 푸시·카카오 알림은 이 기능의 범위가 아닙니다(`archive/mobile/`은 동결).

다음 B단계 후보
1. 직원 할 일 완료 연결. 변경 파일: `web/components/StaffToday.tsx`(카드의 완료 처리), `web/app/api/staff-tasks/[taskId]/route.ts`(이미 있음, 허용 상태 확인), `src/infrastructure/api/operations.py`는 변경 없음(서비스 기존). 필요한 하위 계약: daily-status 카드와 `staff_tasks`의 id 대응(카드 `id`가 task id인지 확인 필요). 시험: `web/components/StaffTaskBoard.test.tsx` 패턴으로 컴포넌트 시험 신규, `test_employee_operations_api_pg.py:284` 유지. 끝난 뒤 확인할 상태: 직원이 완료를 누르면 `staff_tasks.status`가 바뀌고 점주 화면에 반영되며 타인 task는 403. 겹침: F020 후보 2와 `StaffAttendance.tsx`는 다르지만 `StaffToday.tsx`를 F016 후보 2도 건드릴 수 있습니다.
2. 확정 근무표에 대한 직원 이견 경로(신규 계약). 먼저 이견이 무엇을 만드는지(점주 케이스 생성인지, 다음 근무표 입력인지) 정해야 하므로 사용자 확인이 필요한 후보입니다. 변경 파일 후보: `schedules.py`(직원 이견 기록, 불변 행), 마이그레이션, `ScheduleParticipantAcknowledgement.tsx`. 시험: `test_schedule_participant_acknowledgement_pg.py` 패턴. 끝난 뒤 확인할 상태: 이견이 불변 행으로 저장되고 점주 케이스에 도달하며 본인 외에는 읽지 못함. 겹침: F018·F019와 `schedules.py` 같은 파일입니다.
3. 직원 범위 통합 시험. 변경 파일: `test/integration/` 신규 PG 시험 1개. 끝난 뒤 확인할 상태: 같은 직원 신원으로 점검, 할 일, 근무표 확인 API가 모두 본인 범위만 반환하고, 권한 회수 직후 세 경로가 모두 거절됨.

## P71-F023 · 입사 준비·교육·장비·계정 인수인계

사용자 결과: 점주가 채용이 확정된 직원에게 입사 준비 항목(안내 자료, 교육, 장비, 계정)을 항목별로 배정하고, 직원이 수령·이수를 직접 확인하며, 자료를 보낸 것과 실제 이수·수령·계정 활성을 구별해 누락을 후속으로 이어갑니다.

작업표의 현재 범위는 `new_contract`입니다. 현재 코드는 '계정 합류(초대 발급·수락)'만 있고, 입사 준비 항목은 모두 코드가 없습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 확정 채용 조건의 원천은 없습니다. 인접 경로로 초대 발급 `PostgresStaffInvitationService.issue`(`src/infrastructure/api/invitations.py:302`, `POST /v1/invitations` `:737`: 역할은 staff·store_manager만, 점주 역할 발급 불가, 매니저는 자기 매장·staff만), 초대 목록 `GET /v1/invitations`(`:754`), 취소(`:763`)가 있습니다. 채용 조건(시급·계약·직무)을 기록하는 테이블이나 API는 Grep으로 찾지 못했습니다(`hire_date`는 수락 시 직원이 입력, `invitations.py:196` `AcceptInvitationBody`) | 신규 | 초대 토큰은 해시만 저장하고 원문은 발급 응답에 한 번만 나옵니다(`:232` `IssuedInvitationDTO`). 링크 발송은 시스템이 하지 않고 점주가 직접 전달합니다(발송 채널 코드 없음) |
| compute | 도메인 `src/domain/entities/staff_invitation.py`(상태 pending·accepted·revoked, 만료·단회성 `rejection()` `:76`)와 수락 시 연소자 판정(`invitations.py:664` `_is_minor`). 교육 이수·장비 수령·계정 활성을 계산하는 규칙은 없습니다 | 있음·연결됨(초대만) / 신규(준비 항목) | 시험 `test/unit/domain/test_staff_invitation.py`(15 passed EXIT=0), `test/unit/api/test_invitation_accept_dates.py`(KST 영업일 기준, 이번에는 실행하지 않음) |
| prepare | 수락 화면 미리보기 `GET /v1/invitations/preview`(`:772`)가 매장 이름·역할·만료·거절 사유만 보여 주고 테넌트 이름·발급자는 숨깁니다. 입사 준비 항목 준비본(교육 자료 발송 이력, 장비 목록, 계정 활성 요청)은 없습니다 | 있음·연결됨(미리보기만) / 신규 | |
| act | 수락 `PostgresInvitationAcceptanceService.accept`(`invitations.py:465`, `POST /v1/invitations/accept` `:786`): 한 트랜잭션에서 users, staff, tenant_memberships, 인증 디렉터리 app_metadata를 만들고 개인정보 동의 참조(`selfConsentRef`)와 생년월일이 없으면 거절합니다. 계정 회수는 `POST /members/{membership_id}/end`(`src/infrastructure/api/control_plane.py:948`, 서비스 `end_membership` `:464`)가 있습니다. 교육 이수 기록·장비 수령 확인·교육/장비 후속 요청은 없습니다 | 있음·연결됨(계정 합류·회수) / 신규(교육·장비) | 시험 `test/integration/test_staff_invitations_pg.py`(수락 후 직원 전용 엔드포인트 접근 `:165`, 중복 수락 거절 `:525`, 만료 `:561`, 취소 `:590`, 디렉터리 실패 시 멤버십 롤백 `:659`, 타 테넌트 계정 충돌 `:696`, 동의 누락 거절 `:800`, 연소자 표시 `:822`), `test/security/test_invitation_token.py`(6 skipped, PG 필요로 이번 실행은 증거가 아님) |
| verify | 계정 활성 확인: 수락 후 직원 범위 엔드포인트 접근이 열리는지를 확인하는 시험 `test_staff_invitations_pg.py:165`, 초대 없이 같은 계정은 거부 `:220`. 교육 이수·장비 수령의 증거 확인은 없습니다 | 있음·연결됨(계정) / 신규 | '발송을 이수로, 초대를 외부 권한 승인으로 오인하지 않음'의 후자는 현재 초대가 앱 내 멤버십만 만들고 외부 시스템 권한을 부여하지 않으므로 코드상 충족으로 보입니다(정적 확인). 전자는 비교할 대상이 아직 없습니다 |
| 화면 | 점주 `/settings/members`(`web/app/settings/members/page.tsx` → `web/components/MemberInvites.tsx`, 멤버 종료 BFF `web/app/api/members/[membershipId]`), 수락 `/invite/[token]`(`web/components/InviteAccept.tsx`), BFF `web/app/api/invitations/{route,start,accept,[id]/revoke}`. 시험 `web/components/InviteAccept.test.tsx`, E2E `e2e/live/tests/05-invitation-completion.spec.ts`. 입사 준비 항목 화면은 없습니다 | 있음·연결됨(초대) / 신규 | |

평가 공백
- 정상(view-023.normal)과 실패(view-023.edge) 시나리오는 설계 전용(`fixture_status: design_only`)이며 입사 준비 항목에 대한 시험이 없습니다.
- 초대 경로의 PG 시험은 이번에 실행하지 못했습니다(닫힌 포트 DSN에서는 스킵되므로 통과 증거로 쓰지 않음).
- 계정 회수 후 입사 준비 항목의 정리(회수 시 미완료 항목 처리)를 확인하는 시험은 개념 자체가 없습니다.

외부 조건
- 이메일·카카오 등 초대 링크 자동 발송 채널과 외부 업무 계정(이메일·POS·메신저 계정) 발급은 이 조사에서 확인한 코드에 없습니다. 이번 기능의 계정은 앱 내 멤버십만 뜻합니다. 외부 계정 발급을 포함할지는 사용자 확인이 필요하며 임의로 포함하지 않았습니다.
- 교육 콘텐츠·장비 재고의 원천(점주가 직접 입력할지 업로드할지)은 정해져 있지 않습니다.

다음 B단계 후보
1. 입사 준비 항목 계약 최소 모델(신규 계약, 사용자 확인 필요). 항목 종류는 안내 자료·교육·장비·계정 네 가지이고 각 항목은 '배정됨 → 직원 확인 → 점주 확인'을 별도 증거 행으로 남겨 발송과 이수를 구별합니다. 변경 파일 후보: 신규 마이그레이션(`onboarding_prep_items`, 추가 전용 증거 테이블), 신규 `src/domain/entities/`와 API 모듈, `src/infrastructure/api/main.py` 라우터 등록(신규 라우트는 등록부 네 곳을 지나야 한다는 규약 `new-route-must-enter-four-registries` 확인 필요), 웹 점주·직원 화면. 필요한 하위 계약: F047의 초대·동의·역할 진입과 문서 권한. 시험: 신규 PG 시험(직원 본인 항목만, 점주 확인 없이 완료 불가, 계정 회수 후 거절). 끝난 뒤 확인할 상태: 점주가 항목을 배정하면 직원 화면에 나타나고, 직원이 이수를 확인하기 전에는 '이수'로 표시되지 않음. 겹침: 점검 세션(F015)의 항목·증빙 구조를 재사용할지 새로 만들지 결정이 필요합니다. 재사용하면 `operation_sessions.py`와 같은 파일을 건드립니다.
2. 초대에 입사 준비 항목 묶음을 연결(수락 직후 자동 배정). 후보 1 이후에만 가능하며 `invitations.py`와 F047 B단계가 같은 파일을 바꿀 수 있습니다.
3. 계정 회수 시 미완료 입사 준비 항목을 후속으로 남기는 연결. `control_plane.py`의 `end_membership`과 겹칩니다.

---

## 영역 요약

### 기능별 분류 개수

칸 단위가 아니라 발견 항목 단위로 셉니다. '있음·연결됨'은 해당 칸에 제품 경로가 조립되어 있는 칸의 수입니다(6칸 만점). 한 칸에 있음과 결함이 함께 적힌 경우 칸은 '있음'으로 세고 결함은 따로 셉니다. 모든 판단은 정적 확인이며, 닫힌 포트 DSN에서 실행한 단위 시험만 실행 확인입니다.

| 기능 | 있음·연결됨(칸) | 미배선 | 결함 | 신규 | 평가 공백 |
|---|---|---|---|---|---|
| F015 체크리스트 | 6 | 0 | 3 (면제 불가 계약 없음, 기한 초과 후속 없음, 사진 항목 화면 완료 불가) | 0 | 3 |
| F016 사진 증빙 | 5 (준비본 칸 제외) | 0 | 3 (사진 항목 완료가 AI 판독 전제, 판정 메모 미전송, 사진 열람 경로 없음) | 3 (세션 항목 사진 업로드, 재요청 전달, 직원 본인 판정 열람) | 3 (중복 업로드 계약 불일치 포함) |
| F017 사고 대응 | 6 | 3 (연락 준비본 웹 연결, 사실 추가 버튼, 인수 버튼) | 1 (검토된 런북 등록 경로 없음) | 1 (직원 본인 접수 상태 열람) | 3 |
| F018 근무표 | 6 | 1 (결정론 생성기와 제품 초안 라우트 분리) | 0 | 0 | 3 |
| F020 근태 | 6 | 0 | 1 확인 필요 (승인된 정정이 원본 기록부에 반영되지 않음) | 2 (기록 없는 근무일 후보, 직원 정정 목록) | 3 |
| F021 노무 계산 | 5 | 2 (자격 판정·노무사 인계 호출처 없음, 명세서 생성·열람 웹 연결 없음) | 1 확인 필요 (계산이 승인된 정정을 반영하지 않음) | 2 (정정 후 재계산, 실제 전문가 서명 파일) | 3 |
| F022 직원 표면 | 6 | 1 (직원 할 일 완료 처리) | 0 | 1 (확정 근무표에 대한 이견 경로) | 3 |
| F023 입사 준비 | 5 (초대 한정) | 0 | 0 | 6 (채용 조건 원천, 준비 항목 계산·준비본·승인 행위·확인·화면) | 3 |

### 영역 안에서 먼저 할 B단계 후보 3개

1. F016 후보 1: 점주가 판정 전에 사진 원본을 열람하는 경로와 재확인 사유 전송. 근거: 판정 API는 완성되어 있으나(`operations.py:1502`, `test_manual_check_judgment_pg.py`) 일일 봉투에 사진 참조가 없고 사진을 읽는 라우트가 없습니다. 점주는 사진을 보지 못한 채 판정하게 되고, 사유(`note`)도 화면이 보내지 않아 직원은 무엇을 다시 찍어야 하는지 알 수 없습니다. 새 계약이나 외부 조건이 필요 없고 변경 범위가 API 읽기 1개, BFF 1개, 컴포넌트 2개로 좁습니다. F015의 사진 항목 완료(후보 3)와 F016 후보 3의 선행 조건이기도 합니다.
2. F020 후보 1: 확정 근무가 있었는데 출근 기록이 없는 날을 '기록 없음' 후보로 표시. 근거: view-020.normal(계획과 사실의 차이를 후보로 표시)이 현재 기록이 있는 지각·조기퇴근·누락 상태에서만 성립하고, 한 번도 출근하지 않은 날은 이상 후보에 나타나지 않는다고 추정됩니다(`shifts`를 근태 쪽에서 읽는 코드를 Grep으로 찾지 못함). 기존 `record_missing`과 `employee_fault_confirmed: False` 어휘를 그대로 쓰므로 새 상태 정의가 필요 없습니다. F019 결원 감지(`schedules.py:2656`)와 정의가 충돌하지 않는지 먼저 확인해야 합니다.
3. F015 후보 1: 면제 불가 항목 계약. 근거: view-015.edge의 '면제 불가 항목 누락 방지'가 현재 코드에 개념 자체가 없고(`waive_item`이 모든 항목을 면제 허용) 점주가 critical 항목도 면제할 수 있습니다. 다만 항목 정의를 바꾸면 선언 해시(`content_sha256`)와 기존 매장 행 FK에 영향이 있으므로 기본값일 때 정본 payload에서 빼는 현재 규칙을 지켜야 하고, 선언 정본을 다루는 다른 기능(F047, 기준 개정)과 파일이 겹칩니다. 위험이 크므로 1·2번 뒤에 하고, 하위 계약 설계를 먼저 사용자와 확인하는 편이 안전합니다.

다음 순위 후보(근거는 각 기능 절 참고): F017 후보 2(점주 화면 인수·사실 추가 버튼, 하위 계약은 이미 BFF·API에 있음), F022 후보 1(직원 할 일 완료, daily-status 카드와 `staff_tasks` id 대응을 먼저 확인), F021 후보 1(정정 후 재계산, 신규 계약).

### 사용자 확인이 필요한 결정 (B단계 착수 전)

- F016 후보 3: 사람 판정을 점검 세션 항목 완료로 연결하는 방식(`manual_checks`에 세션·항목 참조를 추가할지, 세션 항목의 AI 판독 요구를 사람 판정 참조로 대체할지).
- F016: 같은 사진을 두 번 올릴 때 '거절'(작업표)과 현재 시험이 고정한 '제출 행 2개'(`test_manual_check_submission_pg.py:230`) 중 정본.
- F017 후보 1: 검토된 런북을 등재하는 주체와 검토 서명의 출처(임의로 만들면 미검토를 검토됨으로 표시하게 됨).
- F018 후보 1: 결정론 생성기가 쓸 수요(`demands`) 입력의 정본.
- F020: 작업표의 '동의'가 근태 입력에 대한 별도 동의 기록을 뜻하는지.
- F021: 실제 전문가 서명 승인 파일과 신뢰 키링은 외부 조건이며 출시 차단이 의도된 상태입니다. 해제하지 않았습니다.
- F022 후보 2: 확정 근무표에 대한 직원 이견이 만드는 결과(점주 케이스 또는 다음 근무표 입력).
- F023: 입사 준비 항목 계약 전체(항목 종류, 증거 모델, 외부 업무 계정 포함 여부, 점검 세션 구조 재사용 여부).

### 공통 주의

- 파일 겹침: `src/infrastructure/api/operations.py`는 F016, F020, F021, F022가 함께 바꿉니다. `src/infrastructure/api/schedules.py`는 F018, F022와 담당이 다른 F019가 함께 바꿉니다. `src/infrastructure/api/operation_sessions.py`는 F015와 F023(재사용 시)이 겹칩니다. `web/components/StaffToday.tsx`는 F016, F020, F022 후보가 겹칩니다. PLAN70 Phase 7·8이 케이스 상세 화면(`CaseDetailShell`)과 `[surface]` 표면 정리를 건드릴 수 있어 F017 후보 2와 F021 후보 2는 착수 전 확인이 필요합니다(추정).
- 실행하지 않은 것: PG 시험, 웹 vitest, Playwright, 브라우저. 경로·줄 번호는 W의 현재 작업 트리 기준입니다(W는 미커밋 변경이 있는 상태이며 `git status`에 미커밋 파일이 많이 표시됨).
- 닫힌 포트 DSN에서는 PG 시험이 모두 skip되며 EXIT=0이어도 통과 증거가 아닙니다. 해당 사례: `test/security/test_invitation_token.py` 6 skipped, `test/integration/test_lab01_reviewed_rules_loader.py` 3 skipped.

### 시험 실행 기록

명령 형식은 공통 명세 그대로이며(`-q` 없음) 파일마다 하나씩 실행했습니다. 가상 환경은 `C:/Users/aquap/Desktop/내 가게 매니저/.venv`를 쓰지만 `import src`는 W의 `src`로 해석됨을 확인했습니다.

| 파일 | 결과 | EXIT |
|---|---|---|
| test/unit/exe/test_operation_session.py | 9 passed | 0 |
| test/unit/exe/test_operation_session_close_assessment.py | 12 passed | 0 |
| test/unit/exe/test_operation_session_dependencies.py | 15 passed | 0 |
| test/unit/api/test_operation_sessions_api.py | 2 passed | 0 |
| test/harness/test_operation_session_router_completeness.py | 3 passed | 0 |
| test/unit/domain/test_manual_check_judgment.py | 19 passed | 0 |
| test/harness/test_manual_check_write_path_is_wired.py | 3 passed | 0 |
| test/unit/incident/test_incident_state.py | 4 passed | 0 |
| test/unit/incident/test_runbook_policy.py | 2 passed | 0 |
| test/unit/incident/test_incident_contact.py | 2 passed | 0 |
| test/unit/incident/test_incident_signal.py | 7 passed | 0 |
| test/unit/api/test_incidents_api.py | 5 passed | 0 |
| test/security/test_incident_forbidden_actions.py | 4 passed | 0 |
| test/integration/test_generate_schedule.py (메모리 대역) | 9 passed | 0 |
| test/integration/test_confirm_schedule.py (메모리 대역) | 5 passed | 0 |
| test/unit/api/test_schedule_api.py | 3 passed | 0 |
| test/security/test_schedule_subject_scope.py | 4 passed | 0 |
| test/unit/deploy/test_f03_schedule_migration.py | 2 passed | 0 |
| test/integration/test_schedule_input.py | 4 passed | 0 |
| test/unit/peo02/test_attendance_classifier.py | 10 passed | 0 |
| test/unit/peo02/test_attendance_correction.py | 6 passed | 0 |
| test/unit/peo02/test_attendance_entities.py | 7 passed | 0 |
| test/unit/domain/test_attendance_exception.py | 19 passed | 0 |
| test/unit/peo02/test_notify_attendance.py | 8 passed | 0 |
| test/unit/lab01/test_labor_payroll.py | 15 passed | 0 |
| test/unit/lab01/test_labor_payroll_headcount.py | 6 passed | 0 |
| test/unit/lab01/test_labor_payroll_holiday.py | 5 passed | 0 |
| test/unit/domain/test_staff_invitation.py | 15 passed | 0 |
| test/security/test_invitation_token.py | 6 skipped (PG 필요) | 0 |
| test/integration/test_lab01_reviewed_rules_loader.py | 3 skipped (PG 필요) | 0 |

실행한 단위 시험에 실패한 항목은 없었고, 이 결과는 도메인 규칙과 라우트 표면이 정적으로 일치함을 보일 뿐 제품 경로가 실제 DB 상태에서 동작함을 증명하지 않습니다.
