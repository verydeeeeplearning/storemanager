# fixops 흐름 보고서

작업 트리: C:/Users/aquap/.codex/worktrees/p71-fixops (W 미커밋 후보 m9 복사본)
전용 DB: storeos_p71_fixops (migration 0223은 사용하지 않았습니다. SQL 변경 없음)
실행 환경 스크립트: C:/Users/aquap/AppData/Local/Temp/claude/C--Users-aquap-Desktop---------/2260707d-6b80-414f-9dee-74b5e8e68e76/scratchpad/fixops-env.sh

## 1. 과제별 목표
- 과제 1: 일일 봉투 `_daily_operation_envelope`의 `manual_check_incomplete` 예외가 증빙 원본 상태(`row["status"]`, 항상 `received`)를 읽어 FAIL/INVALID 판정을 놓친다는 보고를 PG 시험으로 재현합니다. 재현되면 정본(`latest_manual_check_judgment`, `effective_manual_check_status`)을 쓰도록 고치고, 같은 모양의 다른 자리를 찾아 판단합니다.
- 과제 2: 브리핑(`manager.py`), 대시보드(`dashboard.py`), 내부 운영 지점 비교(`internal_operations.py`, F044 기간 고정 규칙)가 같은 질문(같은 기간의 지점별 지표)에 다른 답을 내는지 시험으로 확인하고, 재현되면 규칙 하나로 맞춥니다.

## 2. 사실 확인
### 과제 1
- 보고된 결함이 코드 읽기와 시험 모두에서 확인됩니다. `operations.py` `_daily_operation_envelope`의 예외 목록은 `row["status"] in {"FAIL","INVALID"}`로 판정했습니다. `manual_checks` 테이블은 append-only(`REVOKE UPDATE`, migration 0004)이고 판정은 `manual_check_judgments`에 따로 쌓이므로 `row["status"]`는 언제나 `received`입니다. 따라서 어떤 판정을 내려도 `owner_exceptions`와 `manager_notification_required`가 바뀌지 않았습니다.
- 같은 봉투의 `manual_checks[].status`는 이미 정본 함수를 써서 FAIL을 보였습니다. 즉 한 응답 안에서 두 칸이 같은 점검에 대해 다른 답을 냈습니다. 그래서 다른 흐름의 시험(점검 목록만 보는 시험)으로는 재현되지 않았던 것으로 보입니다.
- 같은 모양(증빙 원본 상태를 읽고 판정을 무시)의 다른 자리를 `manual_checks` 읽기 전부에서 찾았습니다.
  1. `_daily_operation_envelope`의 근거 워터마크 `f"{row['status']}:{row['received_at']}"`. 판정이 바뀌어도 워터마크가 같았습니다. RED 재현 후 수리했습니다.
  2. `src/infrastructure/kernel/capability_sensors.py`의 exe01 센서(`_manual_facts`). 에이전트 컨텍스트 사실에 `상태=received`를 싣고 있어, 점주가 FAIL로 판정해도 에이전트는 미판정으로 읽었습니다. RED 재현 후 수리했습니다.
  3. `src/infrastructure/runtime/tool_execution.py`의 `check_manual_submission` 도구. 모델 투영의 `check.status`가 같은 이유로 `received`였습니다. RED 재현 후 수리했습니다.
  4. 확인했고 문제가 없는 자리: `operations.py`의 `list_my_manual_checks`(정본 함수 사용), `judge_manual_check`와 `read_manual_check_photo`(증빙 존재 확인만 함), `observation_source.py`(판정 표를 LEFT JOIN으로 합침), `work_engine.py` 410행(판정 결과 verdict 처리로 다른 질문).
### 과제 2
- 세 곳의 질의는 실제로 다른 규칙을 씁니다.
  - F044 지점 비교(`internal_operations.monitor_snapshot`): 권한 범위에서 지표가 있는 가장 최근 기간 하나를 고르고, 그 기간 행만 매장·지표별로 읽습니다. 기간이 다른 값이 섞이지 않고, 자료가 없는 매장은 '자료 없음'으로 남깁니다.
  - 브리핑(`manager.py`)과 대시보드(`dashboard.py`): `DISTINCT ON (store_id, metric) ... ORDER BY measured_at DESC`로 매장·지표별 최신 행을 따로 골랐습니다. 기간 개념이 없습니다.
- PG 시험으로 확인한 불일치: A1은 7월 13일에 세 지표를, 7월 14일에는 매출만 보고했고 A2는 13일에만 자료가 있는 경우입니다. 지점 비교는 14일 하나만 써서 A1의 매출 300000만 보입니다. 브리핑과 대시보드는 A1에 13일의 이행률 0.9와 클레임 1을 14일 매출 300000 옆에 함께 보이고, A2의 13일 값도 현재 값처럼 보였습니다.
- 의도적으로 다른 질문인지 판단: 대시보드는 매장별 `measured_at`을 싣지만 그것은 지표들의 최댓값이라 한 매장 안의 기간 혼합을 가립니다. 브리핑 정상 요약(`NormalStoreMetricsDTO`)에는 기간이나 시각이 없습니다. 어느 쪽도 '마지막으로 알려진 값'이라는 표시가 없어서, 읽는 사람은 지점 간 현재 값으로 읽게 됩니다. 따라서 의도적으로 다른 질문으로 보기 어렵다고 판단해 맞췄습니다.
- 대시보드 `latest_store_metrics`를 읽는 web 코드는 없습니다(web 검색 0건). 브리핑 `normal_summary.stores`는 web 타입에 있으나 DTO 모양은 바꾸지 않았습니다.

## 3. 설계 결정
### 과제 1
- 예외 목록, 예외 항목의 `status`, 근거 워터마크가 같은 점검별 지금 판정(`manual_status` 딕셔너리, `effective_manual_check_status` 결과)을 읽도록 했습니다. 봉투의 `manual_checks[].status`와 한 값에서 나옵니다.
- 센서와 도구는 `StateRepository`로 읽으므로 새 함수 `overlay_manual_check_judgments`(application `judge_manual_check.py`)를 추가했습니다. 증빙 행 사본의 `status`만 지금 판정으로 바꾸고 원본은 건드리지 않습니다. 판정은 `judgment_filters`로 좁힌 판정 로그에서 읽은 증빙 id의 것만 씁니다. 이 함수는 ports에만 의존합니다(Clean Architecture 유지).
- 센서는 `table == "manual_checks"`일 때만 덧씌웁니다. 센서의 정책 판단(ToolPolicyGateway)과 시그널(`row_count`)은 바꾸지 않았습니다.
### 과제 2
- 새 모듈 `src/infrastructure/api/store_metric_period.py`에 기간 선택(`latest_metric_period`)과 기간 행 읽기(`read_period_metrics`)를 두었고, 규칙은 F044와 같습니다(지표가 있는 가장 최근 기간 하나, 기간 안에서 매장·지표별 최신 행).
- 브리핑과 대시보드는 지표 이름을 가리지 않으므로(기존 시험이 `metric_00`~`metric_19` 20개를 씁니다) 세 지표 비교 가능 여부(`build_store_comparison`)는 쓰지 않고 기간만 고정했습니다. 비교 가능 여부와 '자료 없음' 표시는 지점 비교 응답이 계속 맡습니다.
- `internal_operations.py`는 수정하지 않았습니다(공용 파일 충돌 최소화). 대신 기간 표현식 문자열이 `internal_operations._METRIC_PERIOD_START/END`와 같은지 확인하는 시험을 두어 두 곳이 따로 자라지 않게 했습니다. 통합 담당이 원하면 `internal_operations`가 새 모듈의 `period_bounds_sql`을 쓰게 합칠 수 있습니다.
- 대시보드 응답(dict)에 `latest_store_metrics_period`({start, end} 또는 null)를 추가했습니다. 브리핑 DTO는 모양을 바꾸지 않았습니다(생성 타입 재생성 불필요).

## 4. 변경 파일
수정:
- src/infrastructure/api/operations.py
- src/infrastructure/api/manager.py
- src/infrastructure/api/dashboard.py
- src/application/use_cases/judge_manual_check.py
- src/infrastructure/kernel/capability_sensors.py
- src/infrastructure/runtime/tool_execution.py
신규:
- src/infrastructure/api/store_metric_period.py
- test/integration/test_daily_status_manual_check_exceptions_pg.py
- test/integration/test_store_metric_period_parity_pg.py
- test/unit/kernel/test_manual_status_follows_the_judgment.py
migration, web, 생성 타입, 기존 시험 파일은 수정하지 않았습니다.

## 5. RED 증거
### 과제 1 (일일 봉투)
- 시험: test/integration/test_daily_status_manual_check_exceptions_pg.py (4개 함수, 파라미터 포함 5건)
- 명령: `uv run --frozen --no-sync pytest test/integration/test_daily_status_manual_check_exceptions_pg.py --tb=short` (수정 전, DB storeos_p71_fixops, 환경은 fixops-env.sh)
- 결과: EXIT=1, 4 failed, 1 passed. 실패 4건은 FAIL 판정, INVALID 판정, 재확인 INVALID 잔존, 워터마크 불변이며 통과 1건은 PASS 대조(예외 없음)입니다.
- 대표 메시지: `점주가 판정한 점검이 owner_exceptions 에 없다 - 증빙 원본 상태(received)를 읽고 있다`, `assert 'received:2026-06-25 09:58:00+00:00' != 'received:2026-06-25 09:58:00+00:00'`.
### 과제 1 (센서와 도구)
- 시험: test/unit/kernel/test_manual_status_follows_the_judgment.py
- 명령: `uv run --frozen --no-sync pytest test/unit/kernel/test_manual_status_follows_the_judgment.py --tb=short` (수정 전)
- 결과: EXIT=1, 3 failed, 2 passed. 실패는 센서 INVALID, 센서 최신 판정 선택, 도구 FAIL이며 통과 2건은 판정 없음 대조입니다. 예: `assert '상태=INVALID' in '매뉴얼=opening; 상태=received; ...'`, `assert 'received' == 'FAIL'`.
### 과제 2
- 시험: test/integration/test_store_metric_period_parity_pg.py
- 명령: `uv run --frozen --no-sync pytest test/integration/test_store_metric_period_parity_pg.py --tb=short` (수정 전, 기간 표현식 시험과 기간 표시 시험은 이 시점에 아직 없었음)
- 결과: EXIT=1, 2 failed, 2 passed. 실패는 브리핑 대 지점 비교, 대시보드 대 지점 비교이고, 통과는 전제(지점 비교는 14일 하나)와 기간이 갈리지 않는 자료에서 세 응답 일치 대조입니다.
- 대표 메시지: 브리핑 `{'claims': 1.0, 'fulfillment_rate': 0.9, 'sales_krw': 300000.0}` != 지점 비교 `{'sales_krw': 300000}`, A2 값이 브리핑에만 존재.

## 6. GREEN 증거
모든 명령은 fixops-env.sh의 환경(트리 루트, STOREOS_REQUIRE_PG=1, 전용 DB)에서 `uv run --frozen --no-sync pytest ... --tb=short`로 실행했습니다.
- 과제 1 봉투 시험: 수정 후 EXIT=0, 5 passed. 이후 PG 센서·도구 시험을 추가해 6 passed.
- 과제 1 센서·도구 단위: 5 passed. 기존 test_capability_sensors.py, test_tool_execution.py와 함께 21 passed.
- 과제 2 시험: 기간 표현식 일치 시험과 대시보드 기간 표시 시험을 추가해 6 passed.
- 영향 PG 묶음: test_employee_operations_api_pg, test_daily_status_manual_check_exceptions_pg, test_manual_check_judgment_pg, test_manual_check_photo_view_pg, test_manual_check_submission_pg, test_dashboard_api_pg, test_briefing_projection_pg, test_briefing_agent_notification_pg, test_briefing_auto_closed_pg, test_internal_operations_api_pg, test_f044_branch_comparison_pg, test_store_metric_period_parity_pg, test_agent_tool_execution_pg, test_manager_business_capability_pg. EXIT=0, 111 passed (213초).
- 단위 묶음: test/unit/kernel, test/unit/api, test/unit/application, test/unit/infrastructure. EXIT=0, 1993 passed, 1 skipped.
- 하네스: test/harness 전체. EXIT=0, 834 passed, 2 skipped (288초).
- 정적 검사(변경·신규 파일 10개): `ruff check` All checks passed, `ruff format --check` 10 files already formatted, `mypy`(src 7개) Success: no issues found in 7 source files.
- 마지막 주석 정리 뒤에는 변경 시험 3개 파일(17 passed)과 test_employee_operations_api_pg를 포함한 24 passed를 다시 실행했습니다. 영향 PG 묶음과 단위·하네스 전체는 주석 정리 전 상태에서 실행했고, 이후 변경은 주석과 E501 줄바꿈뿐입니다.
- 웹은 고치지 않아 vitest와 typecheck를 실행하지 않았습니다. Playwright, 외부 호출, hosted DB, commit도 하지 않았습니다.

## 7. 미완료·위험
- 브리핑 정상 요약은 기간 필드가 없어서, 가장 최근 기간에 자료가 없는 매장은 `normal_summary.stores`에서 빠집니다(이전에는 오래된 값으로 보였습니다). '자료 없음' 표시는 지점 비교 응답만 합니다. 브리핑에 기간과 누락 표시를 추가하려면 `NormalSummaryDTO` 변경과 `web/lib/api/generated.ts` 재생성(`pnpm run api:check`)이 필요하므로 이번 범위에서 제외했습니다.
- `normal_summary.metric_count`는 이제 가장 최근 기간의 행 수입니다. 기존 시험은 모든 행이 같은 시각이라 영향이 없었습니다. 실데이터에서 여러 기간 자료가 있으면 숫자가 줄어듭니다.
- 센서의 기간 표현식은 `internal_operations`와 별도 상수입니다. 일치 시험이 있으나 합치는 편이 더 안전합니다(통합 시 판단).
- 센서는 이제 점검 증빙 조회마다 `manual_check_judgments`를 한 번 더 읽습니다(매장 필터, 증빙 id로 후거름). 증빙이 많은 매장에서 판정 행이 많아질 수 있으나 센서 읽기는 어차피 매장 전체를 조회하는 기존 구조입니다.
- 일일 봉투의 예외 항목 `status`는 이제 `FAIL`/`INVALID`만 나옵니다(이전에는 도달 불가였던 값). 화면 라벨(`ChecklistJudgmentBoard.KIND_LABEL` 등)은 kind 기준이라 변경이 없습니다. web 시험은 실행하지 않았습니다.
- 위 수리로 이제 점주가 FAIL/INVALID 판정을 내리면 `manager_notification_required`가 True가 됩니다. 이 값을 읽는 알림 경로의 실행 시험은 하지 않았습니다(전용 시험 범위 밖).

## 8. 통합 시 주의
### 변경·신규 파일 전체 목록
수정(6): src/infrastructure/api/operations.py, src/infrastructure/api/manager.py, src/infrastructure/api/dashboard.py, src/application/use_cases/judge_manual_check.py, src/infrastructure/kernel/capability_sensors.py, src/infrastructure/runtime/tool_execution.py
신규(4): src/infrastructure/api/store_metric_period.py, test/integration/test_daily_status_manual_check_exceptions_pg.py, test/integration/test_store_metric_period_parity_pg.py, test/unit/kernel/test_manual_status_follows_the_judgment.py
(W 후보와의 `diff`로 변경 줄 수를 확인했습니다. internal_operations.py는 W와 동일합니다.)
### 공용 파일의 변경 구간
- operations.py (W 대비 10줄): `_daily_operation_envelope` 안, `manual_items = []` 직전에 `manual_status` 딕셔너리 선언 3줄과 루프 안 대입 1줄, 예외 생성부의 `"status"`와 `if` 조건 2곳, 근거 워터마크 1곳. 약 3081~3171행.
- manager.py (14줄): import 1줄(`store_metric_period.read_period_metrics`, `manager_deadline_briefing` import 바로 아래), 브리핑 지표 SQL 구간(약 1934~1943행)을 `read_period_metrics` 호출로 교체. 아래 `metric_rows` 사용부(약 2107행)는 열 이름이 같아 수정하지 않았습니다.
- dashboard.py (18줄): import 1줄, 지표 SQL 구간(약 144~149행)을 `read_period_metrics` 호출로 교체, 응답 dict에 `latest_store_metrics_period` 키 추가(약 246행).
- internal_operations.py: 변경 없음.
- judge_manual_check.py: `Mapping` import 추가와 새 함수 `overlay_manual_check_judgments`(`judge_manual_check_evidence` 앞). 기존 함수는 수정하지 않았습니다.
- capability_sensors.py: import 2줄과 `_read` 안 덧씌우기 4줄.
- tool_execution.py: import 1줄과 `_check_manual_submission` 안 덧씌우기 4줄.
### 기존 시험 수정 내역
없습니다. 기존 시험 파일은 하나도 수정하지 않았고 신규 시험 3개 파일만 추가했습니다. 기존 시험 기대값을 바꾸거나 skip으로 처리한 곳이 없습니다.
### 병합 시 확인할 것
- 다른 흐름이 `_daily_operation_envelope`, 브리핑 지표 SQL, 대시보드 지표 SQL을 건드렸다면 위 구간과 겹칩니다.
- 새 라우트·화면·migration이 없으므로 등록부(feature_flags, BFF parity, screens.manifest, 폰트 서브셋, 생성 타입)는 건드리지 않았습니다.
- 통합 후 `test/integration/test_store_metric_period_parity_pg.py`의 일치 시험은 `internal_operations`가 새 모듈을 쓰도록 바뀌면 의미가 달라지므로, 합칠 경우 이 시험을 제거하거나 정리해야 합니다.
