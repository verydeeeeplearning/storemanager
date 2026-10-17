# field 흐름 보고서 (P71-F016, P71-F020)

작업 트리: C:/Users/aquap/.codex/worktrees/p71-field / DB: storeos_p71_field / 배정 migration: 0202~0203 (두 과제 모두 사용하지 않음)

상태: 과제 1과 과제 2 모두 구현과 시험 완료. 브라우저 시험(Playwright)과 화면 눈검수는 실행하지 않았다(공통 규칙). git commit은 하지 않았다.

공통 환경 명령(모든 pytest에 사용):
`cd C:/Users/aquap/.codex/worktrees/p71-field; export UV_PROJECT_ENVIRONMENT=".../plan70-phase6/내 가게 매니저/.venv" PYTHONUTF8=1 STOREOS_REQUIRE_PG=1 STOREOS_TEST_ADMIN_DSN=...55468/storeos_p71_field STOREOS_TEST_APP_DSN=... STOREOS_TEST_SANDBOX_CONTROL_DSN=...; uv run --frozen --no-sync pytest <파일> --tb=short`

---

## 과제 1. P71-F016 후보 1 (사진 원본 열람 + 재확인 사유 전달)

### 목표
- 점주가 판정 전에 사진 원본을 열람한다. 매장 범위와 역할 인가를 지키고 다른 매장·다른 테넌트 사진에는 접근할 수 없다.
- 재확인 사유(`note`)를 화면이 보내고, 직원 화면에서 읽을 수 있다.

### A단계 사실 재확인 (코드에서 직접 확인한 결과)
- 판정 API는 `operations.py`의 `judge_manual_check`와 `POST /v1/operations/manual-checks/{check_id}/judge`로 있었다. 확인됨.
- 일일 봉투(`_daily_operation_envelope`)에는 사진 참조도 판정 사유도 없었고, 사진을 읽는 라우트도 없었다. 확인됨.
- `ManualCheckJudge.tsx`는 `judgment`와 `idempotencyKey`만 보냈다. 확인됨.
- 부수 발견(고치지 않음): `_daily_operation_envelope`의 `manual_check_incomplete` 예외 판정이 `row["status"]`(증빙 행의 원본 상태, 항상 `received`)를 읽는다. 그래서 판정이 `FAIL`/`INVALID`인 증빙이 `owner_exceptions`에 오르지 않는 것으로 보인다(코드 읽기로만 확인, 시험으로 재현하지 않음). 이 과제 범위 밖이라 그대로 두었고 별도 과제 후보다.

### 설계 결정
- 서명 URL이 아니라 백엔드가 바이트를 직접 내보낸다: `GET /v1/operations/manual-checks/{check_id}/photo`. 로컬 저장소 대역의 `signed_url`은 `file://` 경로라 브라우저로 새면 안 되고, 운영 서명 URL은 만료 전까지 다른 곳으로 전달될 수 있다. 기존 `StoragePort.get`만 쓰므로 새 포트도 외부 계정도 필요 없다(시험은 메모리 저장소 대역).
- 역할: `MANUAL_CHECK_PHOTO_ROLES = owner, hq_admin, store_manager, staff`. 감사자(auditor)는 제외했다(사진 원본에 매장 안쪽과 직원이 찍힐 수 있다고 보고 열람 범위를 좁힘). 감사자 열람을 허용할지는 사용자 결정이며, 허용하려면 이 상수 한 줄과 점주 화면의 `judgeable` 조건을 함께 바꾼다.
- 인가는 세 겹이다: 역할, 매장 범위(`_require_store_access`), 직원은 `submitted_by == actor_id`인 본인 제출만. 테넌트 격리는 RLS(남의 기록은 없는 것으로 보여 404).
- 방어: 저장된 경로가 테넌트 접두사로 시작하지 않으면 열지 않는다(404). 읽은 바이트를 매직바이트로 다시 판정해 이미지가 아니거나 마크업이면 422로 거부한다(`web_upload.sniff_image_media_type`, 업로드와 같은 판정을 재사용). 응답은 `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff`, `Content-Disposition: inline`.
- 일일 봉투에는 `has_photo`(있는지 여부)와 `judgment_note`(최신 판정의 사유)만 추가했다. 저장소 경로와 URL은 싣지 않는다(PG 시험이 응답 본문에 키 문자열이 없음을 확인). 최신 판정을 고르는 규칙은 `latest_manual_check_judgment` 한 곳에 모아 상태와 사유가 같은 행에서 나온다.
- 재확인 사유 전달 경로: 재확인은 제출 다음 날 이후에 붙는 일이 많아 하루 단위 봉투로는 직원에게 전달되지 않는다. 그래서 직원 본인 제출 목록 `GET /v1/operations/manual-checks/mine?storeId=`를 새로 두었다(최근 14일, 최대 50건, 현재 판정과 최신 사유, 경로 없음, 감사자 거부). 직원 화면에는 `StaffManualCheckResults`를 `StaffToday`에 한 줄로 붙였다. 불러오지 못함(장애)과 제출 없음(정상)을 구별한다.
- 재확인(`INVALID`)에는 사유를 필수로 하는 규칙을 화면에만 두었다. 서버는 기존 시험이 사유 없는 `INVALID`를 허용하므로 선택 항목 그대로다. 서버에서도 필수로 할지는 사용자 결정이 필요하다(필수로 바꾸면 `test_manual_check_submission_pg.py`의 `INVALID` 판정 시험 몇 건을 함께 고쳐야 한다).
- 점주 화면의 '사진 보기' 버튼은 `judgeable`일 때만 그린다(백엔드가 감사자를 거부하므로 눌러도 실패하는 버튼을 만들지 않음). 사진은 누를 때만 불러오고, 불러오지 못하면 깨진 이미지 대신 안내 문장을 보인다.
- BFF: 사진은 일반 JSON 프록시(`proxyManager`)가 JSON만 받으므로 전용 라우트 `web/app/api/manual-checks/[checkId]/photo/route.ts`로 바이트를 전달한다. UUID 검증, 로그인 확인, 이미지 3종(jpeg/png/webp)만 통과, 12MB 상한, 상류 오류 본문 폐기, 상태 코드 403/404/503만 그대로 전달한다. 직원 목록은 `mine/route.ts`(`proxyManagerGet`).
- 범위 밖으로 남긴 것(사용자 결정 필요): 사람 판정을 점검 세션 항목 완료로 연결하는 방식, 중복 업로드 정본(`test_the_same_photo_twice_does_not_store_twice`는 그대로 두었다).

### 변경 파일
백엔드
- `src/infrastructure/api/operations.py` (공용·대형 파일, 아래 '통합 시 주의' 참고)
- `src/application/use_cases/judge_manual_check.py` (`latest_manual_check_judgment` 추가, `effective_manual_check_status`가 이를 사용)
- `src/infrastructure/drivers/web_upload.py` (`sniff_image_media_type` 추가)
- `test/integration/test_manual_check_photo_view_pg.py` (신규 20건)
웹
- 신규: `web/app/api/manual-checks/[checkId]/photo/route.ts`(+`route.test.ts`), `web/app/api/manual-checks/mine/route.ts`, `web/components/ManualCheckPhoto.tsx`(+test), `web/components/StaffManualCheckResults.tsx`(+test), `web/lib/manual-check-mine.ts`(+test)
- 수정: `web/components/ManualCheckJudge.tsx`(사유 입력칸, 재확인 필수), `web/components/ChecklistJudgmentBoard.tsx`(사진 보기·사유 표시), `web/lib/ops-deep.ts`(`hasPhoto`, `judgmentNote`), `web/components/StaffToday.tsx`(import 1줄과 렌더 1줄), `web/app/globals.css`(8줄 추가), `web/lib/api/generated.ts`(생성 갱신)
- 시험 수정: `ManualCheckJudge.test.tsx`(추가), `ChecklistJudgmentBoard.test.tsx`(추가 및 기존 2건 수정), `ops-deep.test.ts`(추가)

### RED 증거
- `pytest test/integration/test_manual_check_photo_view_pg.py --tb=line` -> `16 failed, 4 passed` (구현 전). 통과한 4건은 구현 전에도 404나 403이 나오는 거부 시험이라 공허하게 통과했다. 그 뒤에 허용 역할 대조 호출(200 확인)을 붙여 구현 전에 실패하도록 고쳤고, 고친 뒤의 RED는 다시 실행하지 않았다.
- `pnpm exec vitest run <새 시험 4개 + ManualCheckJudge.test.tsx + ops-deep.test.ts>` -> 구현 전 `Test Files 6 failed` (새 시험 4개 파일은 모듈 없음, `ops-deep` 2건과 `ManualCheckJudge` 2건은 단언 실패).

### GREEN 증거
- `pytest test/integration/test_manual_check_photo_view_pg.py` -> `20 passed` EXIT=0.
- 웹 8개 파일(새 시험 + ManualCheckJudge + ops-deep + ChecklistJudgmentBoard + ManualCheckSubmit) -> `Test Files 8 passed, Tests 101 passed` EXIT=0.
- 전체 웹 `pnpm exec vitest run` 1회차: `285 passed, 1 failed (289 files)`; 실패는 `lib/style-classes.test.ts`(내가 쓴 `chk-photo`, `chk-photo-img` 클래스가 globals.css에 없음). `globals.css`에 정의를 추가해 고쳤고, `style-classes`·`ManualCheckJudge`·`ChecklistJudgmentBoard` 3개 파일 재실행 `50 passed`. 전체 웹 시험은 이 수정 뒤에 다시 돌리지 않았다.
- `pnpm --dir web run typecheck` EXIT=0 (두 번 확인). `generate_openapi_types.py --check`는 새 라우트 때문에 어긋나 `generate`로 갱신한 뒤 `current`.
- ruff check/ruff format --check/mypy(`operations.py`, `judge_manual_check.py`, `web_upload.py`) 통과. eslint 변경 파일 오류 0(StaffToday.tsx 80행의 `set-state-in-effect` 경고 1건은 기존 코드).
- 기존 시험 한 건을 고쳤다: `ChecklistJudgmentBoard.test.tsx`의 판정 칸 시험 2건이 '표 안에 버튼이 없다/버튼 텍스트 목록'을 단언했는데 사진 보기 버튼이 정당하게 생겼다. 판정 이름(통과, 재확인, 미이행)으로만 세도록 바꿨다. 판정 버튼에 대한 단언 강도는 같다.

### 미완료·위험
- 감사자 열람 거부, 직원 본인만 열람, 서버 사유 선택/화면 필수는 위 설계 결정대로이며 사용자 확인이 필요하다.
- 사진 보기 버튼과 사유 입력칸의 실제 레이아웃은 눈으로 확인하지 못했다(브라우저 시험 금지). 판정 열이 sticky right 열이라 사유 입력칸(최소 180px)이 열 폭을 키울 수 있다. 통합 담당이 W에서 `/ops` 체크리스트 화면을 열어 확인해야 한다(clipped layout 위험).
- 직원 `/work` 화면이 `/api/manual-checks/mine`을 새로 호출한다. 기존 Playwright 시험 중 `/work`를 라우트 목으로 막아 둔 것이 있으면 이 호출이 목에 없어 '불러오지 못했습니다' 문구가 보일 수 있다. 시험은 실행하지 않았다(미실행). 관련 spec이 있으면 통합 시 확인한다.
- 목록 14일 창 밖에서 아직 재확인 상태인 제출은 직원 목록에 나오지 않는다. 창 길이는 상수(`MANUAL_CHECK_MINE_WINDOW`)이며 사용자 결정 대상이다.
- 운영 저장소(GCS, Supabase)에 대한 `get` 동작은 이 흐름에서 확인하지 않았다(포트 계약만 사용, 시험은 메모리 저장소 대역).

---

## 과제 2. P71-F020 후보 1 ('기록 없음' 후보 표시)

### 목표
확정 근무(`shifts.status='committed'`)가 끝났는데 출퇴근 기록이 전혀 없는 날을 근태 이상 후보 목록에 '기록 없음'(기존 `record_missing`)으로 보인다. 직원 잘못으로 단정하지 않는다.

### F019 결원 감지와의 정의 충돌 확인 결과 (`schedules.py`는 읽기만 했고 고치지 않음)
- F019 `detect_vacancies`(`schedules.py` 2493행 부근)는 `attendance_records`와 `shifts`를 조인하고, 조건은 `attendance.status='confirmed_absence'`이거나 최신 정정이 `approved`이고 `proposed_change.status='confirmed_absence'`인 행뿐이다. 즉 사람이 확정한 결근 행에서만 결원이 생긴다.
- 같은 함수의 `neutral_record_missing_ignored`는 `attendance_records.status='record_missing'`인 DB 행의 개수일 뿐이며 이번 후보와는 다른 집합이다.
- 이번 후보는 `attendance_records`에도 `work_sessions`에도 행이 없는 날을 읽기 전용으로 계산하고 아무 행도 쓰지 않는다. 따라서 F019의 입력(확정 결근 행)이 되지 않고, 두 정의는 겹치지 않는다. PG 시험 `test_the_candidate_read_writes_nothing_and_never_makes_a_confirmed_absence`가 읽기 전후 `attendance_records`, `work_sessions`, `attendance_corrections` 행 수 불변과 `confirmed_absence` 0건을 확인한다.
- 근무일 계산도 F019와 같은 기준이다(`shift.start_at`의 한국 날짜). 다만 SQL에 시간대 이름을 적지 않고 `KST.key`를 매개변수로 넘겼다(harness 센서 `test_korea_timezone_single_source`가 새 SQL 자리를 잡았고, 매개변수 방식으로 고쳐 센서를 수정하지 않고 통과시켰다).

### 설계 결정
- 대상: `GET /v1/attendance/exceptions`(기존 플래그 게이트와 `_WRITE_ROLES` 인가 그대로). 후보 항목은 기존 어휘 `type: missing_in_or_record`, `status: record_missing`, `employee_fault_confirmed: False`를 쓰고, 봉투의 `employee_fault_inference: False`도 유지한다. 추가 필드는 `candidate_basis: "committed_shift_without_record"`, `shift_ref`, `record_ref: "state:shifts:<shift id>"`다.
- 후보 조건: 확정 근무, 직원이 지정됨(`staff_id` 또는 `user_id`), `end_at <= as_of`(끝난 근무만; 진행 중 근무는 후보가 아님), 같은 매장·직원·한국 근무일에 `work_sessions`(출근해서 아직 퇴근 전 포함)와 `attendance_records`가 모두 없음. 기록 행이 이미 있는 날은 기존 경로로 한 번만 보이고 후보로 다시 나오지 않는다.
- 급여 영향은 도메인 정본 `attendance_exception_affects_payroll(RECORD_MISSING)`를 그대로 쓴다(True).
- 원본 기록 행이 없어서 정정 요청(`original_attendance_id` 필요)이 이어지지 않는다. 항목의 `correction`은 None이고 점주 화면에 정정 버튼이 서지 않는다. 사실 확인 뒤에는 기존 점주 직접 입력(`POST /v1/attendance/sessions`)으로 기록을 만들면 그 날은 후보에서 빠진다.
- 일일 운영 요약(`daily-status`)과 월 근태 기록부(`StoreAttendanceLedger`)는 바꾸지 않았다. 후보는 이상 후보 목록(`LaborCorrectionSection`)과 이를 읽는 허브 지표(`attendanceMetrics`의 '확인 필요 N건')에 반영된다.
- 한 직원이 같은 날 확정 근무가 둘이고 하나만 기록이 있으면 그 날은 후보가 되지 않는다(날짜 단위로 판단하는 보수적 규칙).
- 웹: `labor-correction-types.ts`가 `candidate_basis`를 읽어 문구를 '확정 근무가 있었는데 출퇴근 기록이 없어요 · 사실 확인이 필요해요'로 보이고(결근 표현 없음), 기록 행이 있는 기록 누락 예외의 기존 문구는 바꾸지 않았다.

### 변경 파일
- `src/infrastructure/api/operations.py` (`get_attendance_exceptions` 후보 질의, `_attendance_exception_envelope`, `MISSING_RECORD_CANDIDATE_BASIS` 상수)
- `test/integration/test_attendance_missing_candidate_pg.py` (신규 13건)
- `web/lib/labor-correction-types.ts`, `web/lib/labor-correction-types.test.ts`(신규), `web/components/LaborCorrectionSection.test.tsx`(1건 추가)

### RED 증거
- `pytest test/integration/test_attendance_missing_candidate_pg.py --tb=line` -> `11 failed, 2 passed` (구현 전; 통과 2건은 기존 동작을 지키는 '정상 기록 접힘'과 '역할·매장 범위' 시험).
- `pnpm exec vitest run lib/labor-correction-types.test.ts components/LaborCorrectionSection.test.tsx` -> 구현 전 `3 failed, 5 passed`.

### GREEN 증거
- `pytest test/integration/test_attendance_missing_candidate_pg.py --tb=short` -> `13 passed` EXIT=0 (SQL 매개변수화 뒤에도 재실행해 통과).
- `pnpm exec vitest run lib/labor-correction-types.test.ts components/LaborCorrectionSection.test.tsx lib/ops-hub-metrics.test.ts components/StoreAttendanceLedger.test.tsx` -> `Test Files 4 passed, Tests 28 passed`.
- 회귀 묶음: `pytest test/integration/test_manual_check_judgment_pg.py test/integration/test_manual_check_photo_view_pg.py test/integration/test_manual_check_submission_pg.py test/integration/test_attendance_missing_candidate_pg.py test/integration/test_employee_operations_api_pg.py test/unit/domain/test_attendance_exception.py test/unit/domain/test_manual_check_judgment.py test/unit/peo02 test/unit/phase2/test_operations.py test/unit/test_operations_storage_is_wired.py test/unit/api` -> `992 passed, 1 error`. 오류 1건은 `clean_db`의 `TRUNCATE`에서 PG `out of shared memory`(max_locks_per_transaction)로 난 환경 문제이고, 해당 새 시험 파일을 다시 실행해 `33 passed`(photo_view + missing_candidate)를 확인했다.
- harness: `pytest test/harness test/unit/domain/test_manual_check_judgment.py` -> `841 passed, 2 failed`. 실패 2건 중 `test_korea_timezone_single_source`는 내 변경이 원인이라 고쳤고(위 참고), 다른 하나 `test_connection_factory_contract.py::test_factory_results_are_only_used_as_context_managers`(`infrastructure/evaluation/manager_admission_scenario.py:76`)는 이 파일이 W에서 이미 고쳐진 사본이 아닌 cand4 사본이라 생긴 기존 실패이며 내 변경과 무관하다(이 흐름에서 그 파일을 수정하지 않음). 고친 뒤 `test_korea_timezone_single_source`, `test_bff_backend_path_parity`, `test_manual_check_write_path_is_wired`, `test_clean_arch_boundaries`와 PG 시험 2개 파일을 묶어 `171 passed` EXIT=0. 전체 harness는 마지막 수정 뒤에 다시 돌리지 않았다.

### 미완료·위험
- 후보는 정정 요청으로 이어지는 경로가 없다. 사실 확인 뒤 기록을 남기는 방식(예: 점주가 직접 기록 입력)은 기존 경로를 그대로 쓰며, 후보 행에서 그 입력으로 바로 가는 화면 연결은 만들지 않았다.
- 근무 시작 후 일정 시간(유예)이 지나면 알리는 방식은 만들지 않았다. 끝난 근무만 후보로 본다. 더 이른 알림이 필요한지는 사용자 결정이다.
- 직원에게 알리는 기능은 없다(별도 흐름 p7c의 영역).
- 근태 입력에 별도 동의 기록이 필요한지(A단계의 선결 질문)는 이 과제에서 다루지 않았다.
- 후보 질의는 날짜 범위(최대 366일)만큼의 확정 근무를 읽는다. 큰 매장·긴 기간의 성능은 측정하지 않았다(색인 `shifts` 조회 계획 미확인).

---

## 통합 시 주의

### 변경·추가 파일 전체 목록 (경로는 트리 루트 기준)
수정(공용 또는 기존 파일)
1. `src/infrastructure/api/operations.py` (공용 대형 파일)
2. `src/application/use_cases/judge_manual_check.py`
3. `src/infrastructure/drivers/web_upload.py`
4. `web/components/ManualCheckJudge.tsx`
5. `web/components/ChecklistJudgmentBoard.tsx`
6. `web/components/StaffToday.tsx` (공용: F016·F020·F022 후보가 겹치는 파일)
7. `web/lib/ops-deep.ts`
8. `web/lib/labor-correction-types.ts`
9. `web/app/globals.css`
10. `web/lib/api/generated.ts` (생성 파일)
11. 시험: `web/components/ManualCheckJudge.test.tsx`, `web/components/ChecklistJudgmentBoard.test.tsx`, `web/lib/ops-deep.test.ts`, `web/components/LaborCorrectionSection.test.tsx`
신규
- `test/integration/test_manual_check_photo_view_pg.py`, `test/integration/test_attendance_missing_candidate_pg.py`
- `web/app/api/manual-checks/[checkId]/photo/route.ts`, `.../photo/route.test.ts`, `web/app/api/manual-checks/mine/route.ts`
- `web/components/ManualCheckPhoto.tsx`, `ManualCheckPhoto.test.tsx`, `StaffManualCheckResults.tsx`, `StaffManualCheckResults.test.tsx`
- `web/lib/manual-check-mine.ts`, `manual-check-mine.test.ts`, `web/lib/labor-correction-types.test.ts`

### 공용 파일의 변경 줄 (W의 같은 파일과 diff 한 결과)
- `src/infrastructure/api/operations.py`: 순증 약 234줄. 구간(W 기준 줄 번호): import 17·34·110행(Response, `latest_manual_check_judgment`, `sniff_image_media_type`), 142~148행(`MANUAL_CHECK_PHOTO_ROLES`, `MANUAL_CHECK_MINE_*` 상수), 181~184행(`OperationsNotFound`), 982~1017행(`get_attendance_exceptions`의 후보 질의), 1048행(`missing_record_candidates` 인자), 1586~1681행(새 서비스 메서드 `read_manual_check_photo`, `list_my_manual_checks`), 1936·1950행(일일 봉투 SELECT에 `has_photo`, 판정 SELECT에 `note`), 2489~2492행(`MISSING_RECORD_CANDIDATE_BASIS`), 2576행, 2649~2687행(`_attendance_exception_envelope` 후보 루프), 3083~3097행(봉투 항목에 `has_photo`, `judgment_note`), 3498~3533행(라우트 2개: `/manual-checks/mine`, `/manual-checks/{check_id}/photo`). 다른 흐름이 `operations.py`의 직원 연락/근태/급여 영역을 고치면 위 구간과 가까운 곳에서 충돌할 수 있다. 라우트 두 개는 judge 라우트 바로 앞에 있다.
- `web/components/StaffToday.tsx`: 2줄(import 1, `{storeId ? <StaffManualCheckResults .../> : null}` 1). 다른 흐름이 이 파일을 고치면 `ManualCheckSubmit` 아래 줄만 확인한다.
- `web/app/globals.css`: 8줄 추가(`.chk-judge` 규칙 다음).
- `web/lib/api/generated.ts`: 병합하지 말고 통합 트리에서 `pnpm run api:generate`로 다시 만든다. 이 트리의 변화는 경로 2개(`/v1/operations/manual-checks/mine`, `/v1/operations/manual-checks/{check_id}/photo`)와 해시·개수 갱신뿐이다.
- 공용 composition 파일(`src/infrastructure/composition/*.py`, `runtime.py`, `ports/__init__.py`)은 건드리지 않았다. 새 포트도 없다.

### migration
- 사용하지 않았다(0202, 0203 모두 미사용). 기존 열(`manual_check_judgments.note`, `manual_checks.photo_object_path`, `shifts`, `work_sessions`, `attendance_records`)만 쓴다.

### 센서·등록부
- `required_plan40_flag`: `/v1/operations/` 전체가 이미 F02 게이트라 새 라우트는 기본 잠김이며 등록부를 바꾸지 않았다. `/v1/attendance/exceptions`는 기존 `F04_ATTENDANCE_CORRECTIONS` 게이트 그대로다.
- `test_bff_backend_path_parity`: 통과. `e2e/qa/screens.manifest.ts`, `assistant-surfaces`, 폰트 서브셋: 새 화면(페이지)이 없어 바꾸지 않았다. 폰트 서브셋 관련 vitest는 전체 실행에서 통과했다.
- `test_korea_timezone_single_source`: `operations.py`의 새 SQL이 시간대 이름을 적으면 이 센서가 `_SQL_SITES` 등재를 요구한다. 이 흐름은 `KST.key`를 매개변수로 넘기는 방식으로 등재 없이 통과시켰다.
- 기존 실패(내 변경 아님): `test/harness/test_connection_factory_contract.py::test_factory_results_are_only_used_as_context_managers`, 원인은 `manager_admission_scenario.py`의 cand4 사본.

### 통합 담당이 W에서 실행할 것
- Playwright는 하나도 실행하지 않았다. 확인 후보: `/ops` 체크리스트(사진 보기, 사유 입력칸 레이아웃), `/work`(내가 올린 점검 사진 구획과 `/api/manual-checks/mine` 목), `/ops/attendance`(기록 없음 후보 문구와 정정 버튼 없음).
- 전체 웹 vitest와 전체 harness를 병합 뒤에 다시 돌린다(이 흐름에서는 마지막 수정 뒤 일부만 재실행).
