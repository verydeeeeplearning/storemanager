# PLAN_70 Phase 2 등급 4 route 묶음 제거 명세 (`/v1/manager/*` 제외 13개 묶음)

상태: 작성 완료(정적 분석만 수행, 레포 수정과 시험 실행 없음)
기준: 브랜치 `codex/plan70-agent-manager`, HEAD `79001c46`, 2026-10-07
근거 자료: `docs/release/plan70/dead-code-inventory-20261007.md` §5(14개 묶음 중 `/v1/manager/*` 제외), 공통 작업 목록 §9.2, 증거 보고서 `docs/release/plan70/evidence/dc-b-endpoints.md`

## 이 문서의 용도

사용자는 묶음을 제거하기 직전에 묶음마다 다시 확인합니다. 따라서 각 묶음 절의 마지막 항목(N.6)이 그 확인 질문의 근거 문장입니다. 각 묶음 절은 같은 순서로 구성됩니다.

| 절 | 내용 |
|---|---|
| N.1 | route와 HEAD 기준 정의 위치(핸들러, 서비스 메서드, 요청·응답 모델의 파일과 줄 번호) |
| N.2 | 호출처 재검색 결과(웹 화면, BFF, `archive/mobile/`, e2e, 시드 스크립트, pytest, `docs/qa/*.json`) |
| N.3 | 이 묶음만 쓰는 코드와 시험(함수 단위), 다른 route와 공유라서 지우면 안 되는 것 |
| N.4 | 함께 고칠 것(BFF, `generated.ts` 재생성, e2e, `docs/qa`, `TESTING.md`, 계획 문서, 보안 기준선) |
| N.5 | 화면 없이도 필요한 이유(외부 시스템, 운영자 수동 호출, 시드, 보안 시험)와 `파일:줄` 근거. 근거가 없으면 '근거 없음'으로 적었습니다 |
| N.6 | 사용자에게 물을 한 줄 요약(무엇이 사라지고 무엇이 위험한가) |

공통 사항(재생성 명령, 보안 기준선 편차, 등재 사전, 인벤토리 정정 사항, 기존 고아)은 요약 표 뒤의 '공통 사항'에 모았고, 분석 한계는 문서 끝의 '한계와 확인되지 않은 것'에 적었습니다.

## 13개 묶음 요약

route 수는 묶음마다 다르며 합계는 87개입니다. 권고는 '제거'(9개), '조건부 제거'(9개), '유지'(69개)로 나뉩니다. 코드 규모는 해당 route 전용 코드(핸들러, 서비스 메서드, 요청 모델, 연쇄 고아 포함)의 줄 수입니다. 시험 규모는 함께 지우거나 고쳐야 하는 시험입니다.

| 묶음 | 대상 | route | 코드 규모 | 시험 규모 | 위험 | 권고 |
|---|---|---|---|---|---|---|
| 1 | `/v1/evals/*` 평가·승격 제어면 | 15 | 1,212줄 | 통합 시험 19개 전부(보안 3개 포함), 보안 시험 1개 수정, 단위 시험 약 13개 | 높음 | 유지 |
| 2 | `/v1/governance/*` 동의 약관·동의 이벤트·파기 | 12 | 약 1,150줄 | 시험 파일 6개, PLAN_68C 보존·purge 게이트 통합 시험 3개 | 높음 | 유지 |
| 3 | `/v1/growth/*` 리뷰·SNS·고객·입지 시나리오 | 10 | 665줄 | 보안 시험 1개, 등재 사전 항목 8개, 시연 시드 | 높음 | 유지 |
| 4 | `/v1/automations*`, `/v1/automation-inbox` | 6 | 222줄(서비스 전체 429줄) | 통합 시험 파일 1개(29건, 보안 1개), e2e 항목 1개, 보안 시험 1개 | 중간 | 조건부 제거 |
| 5 | `/v1/incidents/*`, `/v1/runbooks/*` | 5 | `assign`, `close`만 34줄(전체 221줄) | 시험 4개 파일, 보안 1개(전체 제거 시) | 낮음 2개, 중간 3개 | 일부 제거(`assign`, `close`) |
| 6 | `/v1/control/*` 정책·쿼터·매장 목록 | 4 | `control/stores`만 38줄(전체 224줄) | 도우미 3곳 수정, 보안 1개(전체 제거 시) | 낮음 1개, 높음 3개 | 일부 제거(`control/stores`) |
| 7 | `/v1/pos/*` 연결·이벤트·대조 | 4 | 조회 2개만 76줄(전체 약 597줄) | 보안 시험 1개 단언 수정, 대조 시험 11개(전체 제거 시) | 중간 2개, 높음 2개 | 일부 제거(`connections`, `events`) |
| 8 | 그 밖 TEST_ONLY(출근 세션, 급여명세서, 지식 문서 파기, 운영 지표, 온보딩, 결원) | 9 | 약 684줄 | 통합 시험 약 20개, 시연 시드 | 높음 | 유지(`staff-phone` 1개만 조건부 제거) |
| 9 | BFF 고아 grants `answers`, ops `demand-forecasts` POST | 2 | 약 180줄 | 보안 시험 4개, 비보안 시험 다수, 시연 시드 | 높음 | 유지 |
| 10 | BFF 고아 growth 캠페인·세그먼트 | 5 | 읽기 3개 127줄(전체 약 455줄) | 시험 5개 파일, 보안 시험 파일 1개 수정 | 낮음~높음 | 일부 제거(읽기 3개) |
| 11 | BFF 고아 customer-cases·incidents | 4 | 약 274줄 | 시험 줄 약 80줄, 센서 1개 | 중간~높음 | 유지 |
| 12 | BFF 고아 근무표·결원·운영 템플릿·알림 미리보기·결제수단 | 9 | route 1번 51줄, 7번 92줄 등 route별 | 시험 파일 최대 13개 | 낮음~높음 | route별(1번 제거, 3번과 7번 조건부 제거, 나머지 유지) |
| 13 | 모바일 전용 정정 `dispute`, `withdraw` | 2 | 158줄(모바일 약 100줄 별도) | 시험 줄 약 90줄(단위 시험 클래스 2개, 통합 시험 22줄), 모바일 시험 일부 | 중간 | 유지(보류) |

### 제거 권고 9개 route

| 묶음 | route |
|---|---|
| 5 | `POST /v1/incidents/{id}/assign`, `POST /v1/incidents/{id}/close` |
| 6 | `GET /v1/control/stores` |
| 7 | `GET /v1/pos/connections`, `GET /v1/pos/events` |
| 10 | `GET /v1/growth/customer-segments`, `GET /v1/growth/campaigns`, `GET /v1/growth/campaigns/{id}/dispatch-preview` |
| 12 | `GET /v1/schedules/drafts/{id}` |

### 조건부 제거 9개 route와 조건

| 묶음 | route | 조건 |
|---|---|---|
| 4 | 자동화 6개 | 이벤트 입구(`POST .../events`)를 쏘는 외부 시스템이 없다는 확인 |
| 8 | `POST /v1/onboarding/staff-phone` | 이 route의 데이터를 읽는 코드가 없다는 점을 소유자가 확인 |
| 12 | `GET /v1/vacancies/{id}`, `GET /v1/operations/templates/{kind}/versions` | 3번은 공정성 감사 단언을 `coordination`으로 옮기고, 7번은 시험 도우미를 바꾼 뒤 |

### 제거 시 권장 순서

각 제거는 `generated.ts` 재생성을 동반하므로 한 번에 한 묶음씩 처리합니다. 결합이 적고 위험이 낮은 순서는 다음과 같습니다.

1. 묶음 10 읽기 3개와 묶음 12 route 1번(시험 도우미 수정 중심)
2. 묶음 6 `control/stores`(도우미 3곳 수정)
3. 묶음 5 `assign`, `close`(시험 줄 수정)
4. 묶음 7 `connections`, `events`(보안 표시 시험 1개 단언 수정과 보안 기준선 조정이 필요)
5. 조건부 제거는 소유자 확인 뒤에 마지막에 처리합니다.

각 단계 뒤에 `cd web && pnpm api:check`, 해당 시험 파일의 집중 실행, 보안 기준선 시험을 차례로 실행합니다. 이 문서의 작성 중에는 시험을 실행하지 않았습니다.

---

## 공통 사항

### C.1 OpenAPI 계약 파일 재생성

route를 지우면 `web/lib/api/generated.ts`가 낡아지고, 이를 대조하는 시험이 실패합니다. 모든 묶음에 같은 절차를 적용합니다.

| 항목 | 내용 |
|---|---|
| 재생성 명령 | `cd web && pnpm api:generate`(= `python ../scripts/tools/generate_openapi_types.py`) |
| 확인 명령 | `cd web && pnpm api:check` |
| 대조 시험 | `test/unit/api/test_openapi_types_generation.py::test_generated_types_are_byte_current` |
| HEAD 기준 값 | `OPENAPI_PATH_COUNT = 262`, `OPENAPI_SCHEMA_COUNT = 446`(`web/lib/api/generated.ts:4-5`) |
| 계수 소비처 | `web/lib/api/contracts.test.ts:17-18`은 하한(100, 200)만 단언하므로 계수가 줄어도 이 시험은 실패하지 않습니다 |
| 같은 경로의 다른 method | 경로 하나에 method가 둘이면 method만 빠지고 경로 수는 줄지 않습니다(예: `/v1/growth/campaigns`는 `GET`이 빠져도 `POST`가 남음) |

권고 제거 9개 route를 모두 적용하면 경로 7개(`/v1/incidents/{incident_id}/assign`, `.../close`, `/v1/control/stores`, `/v1/pos/connections`, `/v1/pos/events`, `/v1/growth/campaigns/{campaign_id}/dispatch-preview`, `/v1/schedules/drafts/{draft_id}`)가 빠져 262에서 255가 됩니다. 이 값은 손으로 센 추정치이며 재생성으로 확인해야 합니다. 여러 묶음을 같은 브랜치에서 지우면 `generated.ts`의 같은 구역에서 충돌하므로 묶음마다 재생성하고 커밋을 나눕니다.

### C.2 route 등재 사전(제거 시 함께 고쳐야 하는 시험)

| 시험 | 방식 | 영향 |
|---|---|---|
| `test/unit/api/test_feature_gate_families.py`의 `_UNGATED_IN_A_GATED_FAMILY`(:36-63 부근) | 경로 정확 일치 목록 | 지운 경로의 항목이 남아 있으면 '없는 경로가 등재됨' 시험이 실패합니다. 같은 경로에 다른 method가 남는 경우(예: `/v1/growth/campaigns`)는 유지합니다. 이 묶음에서 해당하는 항목은 `/v1/growth/campaigns/{campaign_id}/dispatch-preview`(:50)입니다 |
| `test/unit/api/test_plan40_route_gate_coverage.py`의 `UNGATED_PREFIXES` | 접두사 목록 | 접두사 아래 route가 하나도 없으면 실패합니다. 이 묶음의 제거로 접두사가 비는 경우는 없었습니다(`/v1/control`, `/v1/pos`, `/v1/billing`은 다른 route가 남음) |
| `src/infrastructure/api/feature_flags.py`와 `test/unit/api/test_plan40_feature_flags.py` | 경로별 플래그 계산 | 플래그 계산은 route 존재를 확인하지 않아 route를 지워도 깨지지 않습니다. 시험 안의 명시 예시(묶음 10의 `manual-result-attestations`, 묶음 12의 `/v1/vacancies/detect`)만 route와 함께 정리합니다 |
| `test/harness/test_write_envelope_parity.py` | 쓰기 route의 봉투 계열 | 묶음 5의 `approval-request` 항목(`_ODD_ONE_OUT`)이 이 시험에 걸립니다 |
| `test/harness/test_bff_backend_path_parity.py` | BFF와 백엔드 경로 대조 | 묶음 12의 `/v1/operations/templates/${parts[1]}/versions`가 `_UNCHECKED_DYNAMIC`에 등재되어 있습니다 |
| `test/harness/test_case_action_callers.py` | 화면이 없는 조치를 이유와 함께 등재 | 묶음 11의 4개 route가 등재되어 있고, `min_declared` 하한을 함께 고쳐야 합니다 |

### C.3 보안 시험 기준선

| 항목 | 내용 |
|---|---|
| 시험 | `test/harness/test_security_gate_scope.py`(`_BASELINE_FILE_COUNT = 214`, `_BASELINE_TEST_COUNT = 846`, 허용 편차 10%) |
| HEAD 실측(정적 복제) | 보안 표시 파일 233개, 시험 978개. 시험 수 기준으로 기준선과 15.6% 벌어져 있어, HEAD에서 이 시험이 이미 실패 중일 수 있습니다(실행해 확인하지 않았습니다) |
| 영향 | 보안 표시 시험 함수를 지울 때마다 기준선을 다시 맞춰야 합니다. 이 문서의 권고(제거 9개 route)에서 줄어드는 보안 함수는 묶음 7에서 `test_webhook_and_connection_status_fail_closed` 한 개를 삭제하기로 선택하는 경우뿐입니다. 단언만 고치면 변동이 없습니다 |
| 권고 | 제거 작업을 시작하기 전에 기준선 시험의 현재 상태를 실행해 확인하고, 이미 빨갛다면 기준선 갱신을 별도 변경으로 먼저 처리합니다 |

### C.4 `docs/qa/*.json`

`docs/qa/endpoints.json`, `axis-coverage.json`, `idor-shapes.json`, `coverage-raw.json`, `matrix-backend.md`, `inventory.md`는 route 목록을 담고 있습니다. 다음 세 가지에 주의합니다.

1. 이 파일들은 HEAD보다 오래된 상태입니다. 예를 들어 `endpoints.json`에는 `/v1/pos/reconciliation`과 `/v1/vacancies/{id}/contact-preparations`가 없습니다. 지우는 route가 이 파일에 없으면 정리할 것이 없습니다.
2. PLAN68 증거 묶음(`docs/release/plan68/evidence/**/freeze.json`, `qualification.json`)이 `docs/qa` 파일의 해시를 기록합니다. 이 해시를 대조하는 시험은 찾지 못했지만, `docs/qa` 파일을 고치면 동결된 증거와 해시가 어긋나는 점을 소유자가 알고 있어야 합니다.
3. 따라서 `docs/qa` 정리는 route 제거와 같은 커밋에 넣지 않고, 소유자의 결정에 따라 별도 커밋이나 보류로 처리하기를 권합니다.

### C.5 위험 판단 기준

이 문서의 위험 수준은 다음 기준으로 정했습니다.

| 수준 | 기준 |
|---|---|
| 높음 | 그 route가 어떤 표의 유일한 운영 쓰기 경로이고, 그 표를 읽는 화면, 워커, 대시보드가 남아 있는 경우. 또는 보안 표시 시험이 직접 의존하는 경우. 또는 최근 인수한 기능인 경우 |
| 중간 | 쓰기 경로가 하나가 아니거나 읽는 쪽이 없지만 시험 도우미, 시드, 센서 등재가 얽혀 있는 경우 |
| 낮음 | 시험의 되읽기 단언만 호출하고 같은 정보를 다른 경로로 읽을 수 있는 경우 |

'읽는 곳은 있는데 쓰는 곳이 없어지는' 경우를 가장 먼저 확인했습니다. 쓰는 route를 지우면 읽는 화면이 항상 빈 값을 보게 되기 때문입니다. 반대로 읽는 route만 지우는 경우는 대개 시험 도우미 수정으로 끝납니다.

### C.6 분석 방법

| 항목 | 내용 |
|---|---|
| 정의 위치 | `ast`로 `src/infrastructure/api/*.py`의 데코레이터와 함수 줄 범위를 추출했습니다 |
| 호출처 | `git grep -nw`와 토큰 색인으로 `src`, `test`, `web`, `e2e`, `scripts`, `archive/mobile`, `docs`를 검색했습니다. `graft callers`는 Python 호출처를 놓치므로 쓰지 않았습니다. 경로 목록은 `git ls-files -z`로 얻었고 `archive/reference/`는 제외했습니다 |
| 연쇄 고아 | route 제거 뒤 같은 파일 안에서 참조가 없어지는 정의를 반복 계산했습니다. 시험만 참조하는 정의는 '시험 전용 고아'로 따로 표시했습니다 |
| 시험 영향 | 시험 함수 단위로 route 호출 줄과 보안 표시를 정적으로 확인했습니다. pytest, 서버, DB, pnpm 시험은 실행하지 않았습니다 |
| 편차 | 이름이 같은 다른 클래스의 메서드(`reopen`, `list_stores`, `get_policy` 등)를 구분했습니다 |

### C.7 인벤토리 정정 사항

작업 중 `dead-code-inventory-20261007.md`의 서술과 HEAD가 다른 곳을 찾았습니다. 제거 전에 인벤토리 본문도 고치기를 권합니다.

| 묶음 | 인벤토리 서술 또는 분류 | HEAD 실측 |
|---|---|---|
| 4 | route 6개를 TEST_ONLY로 분류 | 서비스 `create`, `set_enabled`는 서비스 직접 호출 시험 3개 파일이 쓰므로 route를 지워도 시험 보조로 남겨야 합니다 |
| 5 | `attest_closure`와 `ClosureAttestationBody`는 route 전용 | `close`와 웹이 호출하는 `manual-attestations` 핸들러가 함께 씁니다. 지우면 안 됩니다 |
| 8 | 급여명세서 적재는 HTTP가 아니라 `run_payroll`이 한다(§5, dc-b §3.3) | `run_payroll`(`application/use_cases/run_payroll.py:129-143`)은 `operations.py:1929`의 `create_payslip`(HTTP) 안에서만 호출됩니다. 급여명세서를 만드는 운영 경로는 이 route 하나입니다(묶음 8 §8.5) |
| 10 | 'CALLED-BFF고아 5'(UI는 POST만 호출) | 5개의 BFF가 모두 구현되어 있고 `dispatch-preview/route.ts`는 웹 묶음(`dc-c` §3, DEL-0)과 겹칩니다. `ManualCampaignResultBody` 등 모델 4개는 route 전용이 아니라 시험 전용 고아입니다 |
| 11 | 'CALLED-BFF고아 4' | `test/harness/test_case_action_callers.py`가 화면이 없는 이유와 함께 의도적으로 등재한 공백입니다 |
| 12 | 'CALLED-BFF고아 9' | `POST /v1/vacancies/detect`가 결원 표의 유일한 쓰기 경로이고 `contact-preparations`는 PLAN68 K09가 2026-10-06에 인수한 기능입니다 |

### C.8 이 묶음의 route와 무관하지만 발견한 기존 고아

route를 지워서 생긴 고아가 아니라 HEAD에서 이미 호출처가 0건인 정의입니다. 이 문서의 제거 범위에 넣지 않았고, 별도 후보로 소유자에게 알립니다.

| 정의 | 위치 | 규모 |
|---|---|---|
| `PostgresGrantService.attach_dossier_artifact` | `src/infrastructure/api/grants.py`:2001-2059 | 59줄 |
| `PostgresGrantService.record_dossier_result` | `grants.py`:2061-2112 | 52줄 |
| `PostgresOperationSessionService._load_template` | `src/infrastructure/api/operation_sessions.py`:643-669 | 27줄 |
| `PostgresWorkspaceProvisioningService._backfill_membership` | `src/infrastructure/api/onboarding.py`:1642-1649 | 8줄 |
| `PostgresOperationsService.enqueue_automation`(시험만 호출) | `src/infrastructure/api/operations.py`:2096-2113 | 18줄 |

### C.9 제거 뒤 집중 실행할 시험(이 문서 작성 중에는 실행하지 않았음)

| 대상 | 명령 |
|---|---|
| OpenAPI 계약 | `cd web && pnpm api:check` 와 `uv run pytest test/unit/api/test_openapi_types_generation.py -q` |
| 등재 사전 | `uv run pytest test/unit/api/test_feature_gate_families.py test/unit/api/test_plan40_route_gate_coverage.py test/unit/api/test_plan40_feature_flags.py -q` |
| 하네스 | `uv run pytest test/harness/test_security_gate_scope.py test/harness/test_write_envelope_parity.py test/harness/test_bff_backend_path_parity.py test/harness/test_case_action_callers.py -q` |
| 묶음별 | 각 묶음 N.3 표의 시험 파일(공용 PG 데이터베이스를 쓰므로 다른 세션이 쓰지 않을 때 실행) |
| 웹 | 지운 BFF 허용 항목의 시험 파일(`pnpm vitest run <파일>`) |

### 묶음 1. `/v1/evals/*` 평가·승격 제어면 (route 15개)

권고: **유지(제거 비권고)**. 위험 수준: **높음**.

#### 1.1 route와 HEAD 기준 정의 위치

모든 줄 번호가 목록 §5와 같습니다(`git diff codex/plan68-u05 HEAD -- src web test e2e scripts`가 비어 있음). 파일은 모두 `src/infrastructure/api/eval_promotion.py`입니다.

| # | route | 핸들러 | 같은 파일의 서비스 메서드(`PostgresEvalPromotionService`) | 요청 모델 |
|---|---|---|---|---|
| 1 | POST /v1/evals/model-versions | :2016-2029 | `register_model_version` :776-830 | `ModelVersionBody` :1794-1798 |
| 2 | GET /v1/evals/model-versions | :2031-2037 | `list_model_versions` :832-843 | 없음 |
| 3 | POST /v1/evals/attestations | :2039-2055 | `create_candidate_attestation` :493-576 | `EvalAttestationBody` :1807-1812 |
| 4 | POST /v1/evals/datasets | :2057-2071 | `create_dataset` :578-647 | `EvalDatasetBody` :1815-1828 |
| 5 | GET /v1/evals/datasets | :2073-2079 | `list_datasets` :649-660 | 없음 |
| 6 | POST /v1/evals/feedback-events | :2081-2097 | `record_runtime_feedback` :686-774 | `RuntimeFeedbackBody` :1831-1839 |
| 7 | POST /v1/evals/datasets/{dataset_id}/tombstone | :2099-2109 | `tombstone_dataset` :662-684 | `TombstoneBody` :1976-1977 |
| 8 | POST /v1/evals/runs | :2111-2122 | `enqueue_eval_run` :845-905 | `EvalRunBody` :1842-1845 |
| 9 | POST /v1/evals/datasets/{dataset_id}/cases | :2124-2139 | `curate_golden_case` :1028-1057 | `GoldenCaseBody` :1886-1890 |
| 10 | GET /v1/evals/runs/{job_id} | :2141-2147 | `get_eval_job` :907-920 | 없음 |
| 11 | POST /v1/evals/experiments | :2149-2166 | `create_experiment` :922-981 | `ExperimentBody` :1848-1873 |
| 12 | POST /v1/evals/experiments/{experiment_id}/evaluate | :2168-2183 | `evaluate_experiment` :983-1003 | `ExperimentEvaluationBody` :1876-1878 |
| 13 | POST /v1/evals/experiments/{experiment_id}/review | :2185-2200 | `review_experiment` :1005-1026 | `ExperimentReviewBody` :1881-1883 |
| 14 | POST /v1/evals/promotions | :2202-2222 | `propose` :1059-1208 | `PromotionProposalBody` :1957-1964 |
| 15 | POST /v1/evals/promotions/{proposal_id}/canary | :2250-2260 | `evaluate_canary` :1445-1459 | `CanaryBody` :1972-1973 |

이 묶음에 들지 않고 남는 같은 파일의 route는 `GET /v1/evals/promotions`(:2224)와 `POST /v1/evals/promotions/{proposal_id}/decision`(:2235) 2개입니다. 둘 다 웹 BFF가 부릅니다.

#### 1.2 호출처 재검색 결과 (HEAD)

| 영역 | 결과 | 근거 |
|---|---|---|
| 웹 UI `fetch('/api/...')` | 15개 모두 없음. UI가 부르는 것은 목록 조회와 결정뿐입니다 | `web/components/PromotionReview.tsx:58`(GET `/api/promotions`), `:81`(`/api/promotions/{id}/decision`) |
| BFF | 15개 모두 없음. `web/app/api/promotions/route.ts:19`는 GET만, `.../decision/route.ts:17`은 POST(결정)만 내보냅니다. catch-all 허용목록 `web/lib/manager-catchall-routes.ts`에 `evals`가 없습니다 | `git grep evals -- web/lib web/components web/app` 결과 |
| `archive/mobile/` | 없음 | 토큰 색인 검색 |
| e2e | `/v1/evals` 문자열 없음. `e2e/qa/api/01-idor.spec.ts`에 항목 없음. `e2e/tests/promotions.spec.ts`는 BFF 모의(`web/lib/promotions-e2e.ts`)만 씁니다 | `git grep` |
| 시드 스크립트 `scripts/seed/**` | `/v1/evals` 호출 없음. 다만 `model_versions`를 SQL로 직접 넣는 스크립트가 3개 있습니다(`scripts/db/bootstrap_storeos_runtime.py:397`, `scripts/seed/seed_local_dev.py:163`, `scripts/seed/seed_manager_demo.py:177`) | `git grep 'INSERT INTO model_versions'` |
| `.github`, `deploy`, `infra` | `/v1/evals` 없음 | `git grep` |
| pytest | `test/integration/test_eval_promotion_api_pg.py`(76건), `test/unit/api/test_golden_eval_api.py`(4건). 접두사만 쓰는 시험은 `test/harness/test_promotion_surface_is_ungated.py:66`, `test/unit/api/test_plan40_route_gate_coverage.py:43` | `testrefs` 검색 |
| `docs/qa/*.json` | `endpoints.json` 17건, `coverage-raw.json` 14건, `axis-coverage.json` 13건. `idor-shapes.json`은 0건 | `grep -c` |

#### 1.3 이 묶음만 쓰는 코드와 시험

공유 코드는 지우지 않습니다. 아래 줄 수는 `orphans.py` 정적 분석(같은 파일 안 참조와 다른 파일의 이름 참조를 모두 봄) 결과입니다.

| 구분 | 대상 | 규모 |
|---|---|---|
| 핸들러 | 위 표 15개 | 205줄 |
| 서비스 메서드 | 위 표 15개. 호출처가 해당 핸들러 1곳뿐입니다 | 718줄 |
| 요청 모델 | 위 표 12개 | 87줄 |
| 연쇄 고아(다른 호출처가 없어지는 것) | `_metrics_from_json` :220-238, `_canonical_digest` :118-125, `_attestation_item` :260-273, `_feedback_item` :276-293, `_version_item` :296-306, `_run_item` :309-324, `_require_artifact` :394-408, `_require_store_member` :436-449, `_capability_slug` :94-96, `_CapabilityBody` :1770-1776, `AttestationCandidateBody` :1801-1804, `RuntimeEvidenceBody` :1893-1927, `PolicySnapshotBody` :1930-1954, `VersionBundleBody` :1779-1791 | 202줄 |
| 시험 전용 고아 | `_attested_candidates` :451-491(시험은 `test/unit/api/test_attested_candidate_manifest.py` 7개뿐) | 41줄 |
| 합계(`eval_promotion.py` 2,262줄 중) | 핸들러 205 + 서비스 718 + 요청 모델 87 + 연쇄 고아 202 | 1,212줄(시험 전용 고아 41줄을 더하면 1,253줄) |
| 후속 고아 후보(다른 파일) | `build_eval_dataset`(`src/application/use_cases/phase2_foundations.py:331-366`)와 `propose_promotion`(`:389-457`)은 삭제 후 `src/` 호출처가 0건이 됩니다. 시험이 이름으로 부르므로 시험까지 같이 정리해야 합니다 | 약 105줄 |

**공유라서 지우지 않는 것**: `evaluate_canary_system`(:1461-1478, `composition/runtime.py:962`가 사용), `_evaluate_canary`(:1480-1763, `evaluate_canary`와 `evaluate_canary_system`이 공유, `runtime/canary.py`도 참조), `decide`(:1254-1443), `list_proposals`(:1210-1233), `_dataset_item`(:241-257, `evaluation/langfuse_dataset.py`가 사용), `_proposal_item`·`_runtime_from_json`·`_policy_from_json`·`_ApiBody`·`PromotionDecisionBody`(`decide`와 `list_proposals`가 사용, :1248-1249), `approve_promotion`·`evaluate_canary` 유스케이스(`phase2_foundations.py:460,494`). `_opaque_ref`(:128-131)는 시험 전용 고아 `_attested_candidates`가 같이 지워지면 함께 고아가 됩니다. `evaluation/golden_jobs.py`와 `experiment_gate.py`는 같은 이름의 자체 함수를 가지고 있어 이 파일의 `_canonical_digest`, `_opaque_ref`를 쓰지 않습니다.

**함께 지울 시험(함수 단위, 정적 분석)**

| 시험 파일 | 함수 수와 규모 | 판단 |
|---|---|---|
| `test/integration/test_eval_promotion_api_pg.py` | 19개 전부(2,068줄). 보안 표시 3개(`test_app_cannot_mutate_or_delete_pending_promotion_envelope`, `test_golden_eval_request_is_server_owned_idempotent_and_tenant_scoped`, `test_golden_curation_supports_live_canary_and_global_admin_store_scope`) | 19개 모두 삭제 대상 route를 1번 이상 부릅니다. 남기려는 `decision`과 `canary`(시스템 조정기) 시험도 제안·모델 버전·데이터셋 생성에 삭제 대상 route를 씁니다(`_create_eligible_proposal` :423, `_seed_eligible_run` :435). 따라서 route를 지우면 남는 route의 HTTP 시험도 함께 사라지고, SQL 직접 시드로 다시 써야 합니다 |
| `test/unit/api/test_golden_eval_api.py` | 2개(107줄) | 삭제 |
| `test/unit/api/test_eval_trust_boundary.py` | 2개(55줄). `EvalDatasetBody`, `EvalAttestationBody`를 import | 삭제 |
| `test/unit/api/test_attested_candidate_manifest.py` | 7개(66줄). `_attested_candidates` 전용 | 삭제 |
| `test/unit/phase2/test_foundations.py` | `test_eval_dataset_requires_three_gates_and_tenant_partition`(:513), `test_wilson_and_promotion_thresholds_are_tenant_scoped`(:575) 일부, 후속 고아 후보 유스케이스 시험 | 유스케이스를 같이 지울 때만 함수 단위로 정리 |
| `test/evals/capability/test_phase2_dataset.py` | 1개. `build_eval_dataset`·`snapshot_bytes` 사용 | 유스케이스를 같이 지울 때만 삭제 |

#### 1.4 함께 고칠 것

| 자리 | 내용 |
|---|---|
| `web/lib/api/generated.ts` | 재생성 명령 `cd web && pnpm api:generate`(= `python ../scripts/tools/generate_openapi_types.py`). 확인 명령 `pnpm api:check`. 시험 `test/unit/api/test_openapi_types_generation.py::test_generated_types_are_byte_current`가 바이트 단위로 대조합니다. 경로 12개(`/v1/evals/promotions` 하나는 GET이 남음)가 빠져 `OPENAPI_PATH_COUNT`가 262에서 250으로 줄고 모델 12개가 사라집니다 |
| 보안 시험(수정 필수) | `test/security/test_promotion_gate_single_owner.py::test_only_the_plan11_control_plane_writes_promotion_records`(모듈 전체가 `security` 표시, 6개 중 1개). `INSERT INTO promotion_proposals(`를 쓰는 모듈이 `eval_promotion.py` 하나라고 단언합니다. `propose`를 지우면 쓰는 모듈이 0개가 되어 실패합니다 |
| 보안 시험 기준선 `test/harness/test_security_gate_scope.py` | `test_eval_promotion_api_pg.py`의 보안 표시 3개와 파일 1개가 줄어듭니다(`_BASELINE_TEST_COUNT` 846에서 3, `_BASELINE_FILE_COUNT` 214에서 1). 아래 §1 공통 사항의 표류 문제를 같이 봐야 합니다 |
| 게이트 범위 시험 | `test/unit/api/test_plan40_route_gate_coverage.py:43`의 `/v1/evals` 면제는 남는 GET·결정 route 때문에 계속 유효합니다. 변경 없음 |
| `docs/qa/*.json` | `endpoints.json`, `coverage-raw.json`, `axis-coverage.json`의 `/v1/evals` 항목을 지워야 목록이 현재와 맞습니다. 시험이 읽지 않으므로 지우지 않아도 실패하지 않습니다 |
| `TESTING.md` | :324(PLAN_11 행, `test_eval_promotion_api_pg.py`를 `active_green_local_api` 증거로 적음)와 :353(승급 관련 설명) |
| 계획 문서 | `docs/plans/PLAN_11_eval_promotion.md`(Status Partial), `docs/plans/PLAN_39_agent_system_evolution.md:27,87`(M2 eval/canary와 시험 목록), `docs/plans/PLAN_61_workflow_engine.md:112,1691-1693`(승급 API가 실재한다고 적은 줄과 8.4 완료 표시), `docs/plans/PLAN_07_phase2.md:27`(시험 목록) |

#### 1.5 화면 없이도 필요한 이유와 근거

| 이유 | 근거 |
|---|---|
| 승급 제안을 만드는 유일한 입구입니다. `promotion_proposals`에 쓰는 SQL은 `eval_promotion.py:1179` 하나뿐이고, 점주가 누르는 승인 화면과 홈 대시보드가 이 표를 읽습니다 | `src/infrastructure/api/eval_promotion.py:1179`, `src/infrastructure/api/dashboard.py:153-179,247-250`(`eval_runs`, `model_versions`, `promotion_proposals`를 읽어 `eval_canary` 패널 구성), `test/harness/test_promotion_surface_is_ungated.py:5-22`("그 표의 writer 는 이 파일 하나뿐이다") |
| 평가 데이터셋, 증명서, 런타임 피드백, 실험의 쓰기 경로도 이 묶음뿐입니다. 읽는 쪽(`runtime_eval.py:300`, `experiment_gate.py:188,396`, `curation.py:150`)은 남고 쓰는 쪽만 사라집니다 | `eval_promotion.py:541,617,735` (INSERT), `git grep INSERT INTO` 결과에서 다른 쓰기 경로 없음 |
| 테넌트 관리자가 운영하는 HTTP 제어면으로 설계되었습니다. 인가는 활성 멤버십 확인이며 화면이 없는 것은 계획 문서가 인정한 상태입니다 | `docs/plans/PLAN_61_workflow_engine.md:112`("승급 API 실재, BFF·화면 0건"), `docs/plans/PLAN_39_agent_system_evolution.md:27`, `TESTING.md:324` |
| 외부 호출 가능성: `POST /v1/evals/runs`, `POST /v1/evals/feedback-events`는 평가 작업 대기열 입구라 CI나 운영자가 부를 수 있습니다. 저장소에서 CI 호출은 찾지 못했습니다 | 근거 없음(저장소 안). 확인 대상은 레포 밖 운영 절차 |

#### 1.6 사용자에게 물을 한 줄 요약

이 묶음을 지우면 평가 데이터 등록, 실험 평가, 승급 제안 생성이 모두 사라져 점주 승인 화면에 올릴 제안을 만들 방법이 없어지고, 보안 시험 1개가 실패하며, 남기려는 결정 route의 통합 시험 19개도 함께 못 씁니다.

### 묶음 2. `/v1/governance/*` 동의 약관·동의 이벤트·파기(purge) (route 12개)

권고: **유지(제거 비권고)**. 위험 수준: **높음**.

#### 2.1 route와 HEAD 기준 정의 위치

핸들러는 `src/infrastructure/api/governance.py`, 서비스 메서드는 `src/infrastructure/governance/store.py`의 `PostgresGovernanceService`입니다. 줄 번호는 목록 §5와 같습니다. 모듈 독스트링 `api/governance.py:1`이 이 파일을 'PLAN_66 GOV-01~03 governance ledgers의 HTTP 제어면'이라고 적습니다.

| # | route | 분류 | 핸들러 | 서비스 메서드 | 요청 모델 |
|---|---|---|---|---|---|
| 1 | POST /v1/governance/consent-terms | TEST_ONLY | :130-146 | `create_consent_term` :401-465 | `ConsentTermBody` :34-44 |
| 2 | GET /v1/governance/consent-terms | TEST_ONLY | :148-160 | `list_consent_terms` :467-493 | 없음 |
| 3 | POST /v1/governance/consent-events | TEST_ONLY | :162-178 | `append_consent_event` :495-520 | `ConsentEventBody` :47-57 |
| 4 | GET /v1/governance/consent-events | TEST_ONLY | :180-189 | `list_consent_events` :532-558 | 없음 |
| 5 | GET /v1/governance/consent-current | NONE | :191-204 | `current_consent` :560-583 | 없음 |
| 6 | POST /v1/governance/purge | TEST_ONLY | :297-311 | `plan_purge` :958-1099 | `PurgePlanBody` :68-74 |
| 7 | GET /v1/governance/purge/{request_id} | TEST_ONLY | :313-319 | `get_purge` :1490-1504 | 없음 |
| 8 | POST /v1/governance/purge/{request_id}/approve | TEST_ONLY | :321-334 | `approve_purge` :1225-1259 | `PurgeApprovalBody` :82-84 |
| 9 | POST /v1/governance/purge/{request_id}/execute | TEST_ONLY | :336-346 | `execute_purge` :1268-1317 | `PurgeExecuteBody` :87-88 |
| 10 | POST /v1/governance/purge/{request_id}/items/{item_id} | TEST_ONLY | :348-362 | `record_purge_outcome` :1506-1557 | `PurgeOutcomeBody` :77-79 |
| 11 | POST /v1/governance/purge/{request_id}/reconcile | NONE | :364-370 | `reconcile_purge` :1559-1667 | 없음 |
| 12 | POST /v1/governance/purge/{request_id}/retry | NONE | :372-378 | `retry_purge` :1669-1702 | 없음 |

같은 파일의 반출(offboarding) route 9개(:206-285)는 웹이 부르므로 이 묶음이 아닙니다. 서비스의 `request_store_offboarding` 등과 `store.py:586-957`은 남깁니다.

#### 2.2 호출처 재검색 결과 (HEAD)

| 영역 | 결과 | 근거 |
|---|---|---|
| 웹 UI, BFF | 12개 모두 없음. `web/app/api/data-return/[...operation]/route.ts:12`는 offboarding 경로만 허용합니다 | `git grep governance/` 결과 |
| `archive/mobile/` | 없음 | 토큰 색인 검색 |
| e2e | 없음. `e2e/hq/data-return.spec.ts`는 offboarding만 다룹니다 | `testrefs` |
| 시드 스크립트 `scripts/seed/**` | 없음 | `testrefs` |
| `.github`, `deploy`, `infra`, `docs/qa/*.json` | 없음. `docs/qa/` JSON 4개에 `governance` 문자열이 0건입니다 | `grep -c` |
| pytest | HTTP 호출 `test/unit/api/test_governance_api.py`(:155-175에서 경로를 조합). 서비스 직접 호출 `test/integration/test_governance_lifecycle_pg.py`, `test_governance_purge_effects_pg.py`, `test_governance_return_artifact_pg.py`, `test_purge_parent_scope_pg.py`, `test_purge_admission_pg.py`(`_hold`가 `plan_purge` 사용) | `testrefs`, `testmap` |
| 같은 이름의 오탐 | `test/integration/test_consent_upgrade_consumers_pg.py:203`, `test/security/test_campaign_consent_recheck.py`는 DB 뷰 `current_consent_records` 이름만 같고 이 묶음과 무관합니다 | 코드 확인 |

#### 2.3 이 묶음만 쓰는 코드와 시험

| 구분 | 대상 | 규모 |
|---|---|---|
| 핸들러와 모델 | `api/governance.py`의 핸들러 12개, `*Body` 6개 | 184줄(파일 약 380줄 중) |
| 서비스 메서드 | 위 표 12개. `src/` 안 참조가 `api/governance.py`와 `store.py` 정의뿐입니다 | 606줄 |
| 연쇄 고아 | `_term_item` :80-94, `_consent_event_item` :97-109, `_projection_item` :112-124, `_require_purge_scope` :154-168, `_require_member` :523-530, `_tenant_query_for_kind` :1101-1125, `_read_purge` :1127-1223, `_require_executable` :1261-1266, `_execute_item` :1319-1440, `_persist_effect` :1442-1488 | 362줄 |
| 시험 전용 고아 | `is_purged` :1704-1733(`src/` 호출처 0건, `test_governance_lifecycle_pg.py`만 호출) | 30줄 |
| 합계 | `store.py` 968줄 + `api/governance.py` 184줄 | 약 1,150줄 |

**공유라서 지우지 않는 것**: `domain/services/governance.py`(`fold_consent_events` 등, `governance/consent.py:15`, `return_artifact.py:26`, `store.py:27`이 사용), `PostgresConsentStore`(`governance/consent.py`, `api/control_plane.py:27`), `store.py:586-957`(반출), `build_governance_service`(`composition/parts.py:439`).

> **2026-10-08 PLAN_70 개정.** 위 문장 중 `domain/services/governance.py`의 `fold_consent_events`, `ConsentEvent`, `ConsentProjection`, `validate_consent_transition`은 공유가 아니었습니다. `src/infrastructure/governance`의 3개 파일이 이 이름들을 import하지 않아 Phase 2 C1c(`24eedb10`)에서 지웠습니다. 나머지(`PostgresConsentStore`, `store.py`의 반출 부분, `build_governance_service`)는 그대로 남아 있습니다. 근거는 `docs/release/plan70/phase2-runs/p2-run-pb.md`의 남은 문제 항목과 `p2-followups.md`입니다.

**함께 지울 시험(함수 단위)**

| 시험 파일 | 지울 함수 | 남길 함수 |
|---|---|---|
| `test/unit/api/test_governance_api.py`(199줄) | `test_consent_term_and_event_routes_preserve_explicit_approval_inputs`, `test_purge_api_only_accepts_manifest_approval_and_bounded_execution`, `test_unconfigured_purge_execution_returns_503_before_database_access` | `test_offboarding_and_purge_routes_expose_separate_reviewable_steps`(offboarding와 purge가 섞여 있어 purge 부분만 고침). 가짜 서비스 클래스의 purge·consent 메서드도 정리 |
| `test/integration/test_governance_lifecycle_pg.py`(239줄) | `test_consent_history_is_immutable_and_projection_is_replayable`(75줄), `test_purge_reconciliation_retry_and_restore_tombstone`(44줄), `test_legal_hold_is_explicit_and_blocks_retry`(13줄) | `test_store_offboarding_manifest_is_store_scoped_and_write_fence_works` |
| `test/integration/test_governance_purge_effects_pg.py`(290줄) | 8개(약 203줄) | `test_offboarding_allows_existing_reconciliation_but_blocks_new_dispatch`(24줄) |
| `test/integration/test_governance_return_artifact_pg.py`(297줄) | `test_purge_commands_recheck_verified_store_scope`, `test_store_bound_identity_cannot_plan_tenant_purge`(44줄) | offboarding 시험 7개 |
| `test/integration/test_purge_parent_scope_pg.py`(193줄) | 4개 전부. 단 `test_direct_unscoped_document_retains_existing_non_governance_rule`(:172-193)은 purge 계획 없이 OKF 큐 규칙을 보는지 확인 필요 | 확인 후 결정 |
| `test/integration/test_purge_admission_pg.py`(155줄) | 5개 전부. 단 DB 승인(admission) 규칙 시험이므로 `plan_purge` 호출을 SQL 시드로 바꾸면 남길 수 있음 | 판단 필요 |

보안 표시(`security`) 시험은 위 파일에 없습니다(정적 계수 0건). 보안 기준선 영향은 없습니다.

#### 2.4 함께 고칠 것

| 자리 | 내용 |
|---|---|
| `web/lib/api/generated.ts` | `cd web && pnpm api:generate`. 경로 10개(`consent-terms`, `consent-events`, `consent-current`, `purge`, `purge/{request_id}`, `approve`, `execute`, `items/{item_id}`, `reconcile`, `retry`)가 빠져 `OPENAPI_PATH_COUNT`가 262에서 252로 줄고 모델 6개가 사라집니다. 대조 시험은 `test_openapi_types_generation.py::test_generated_types_are_byte_current` |
| 게이트 범위 시험 | `test_plan40_route_gate_coverage.py:42`의 `/v1/governance` 면제는 반출 route 9개가 남으므로 유효합니다. 변경 없음 |
| `api/feature_flags.py` | `/v1/governance` 접두사 매핑 없음. 변경 없음 |
| `e2e/qa/api/01-idor.spec.ts` | 이 묶음 항목 없음 |
| 계획 문서 | `docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md:209,610,632`(GOV-01, GOV-03와 제안 시험 목록), `docs/plans/PLAN_68C_agent_manager_verification.md:369,386`(P68-Q06 검증 명령이 `test_governance_purge_effects_pg.py`, `test_governance_return_artifact_pg.py`, `test_purge_parent_scope_pg.py`를 실행), `docs/release/plan66/implementation-status.json:1639-1640`, `docs/release/plan66/completion-claim-audit.md:15`, `docs/release/plan66/local-continuation-20260911.md:73` |
| DB | `governance_purge_requests`, `governance_purge_items`, `governance_purge_effects`, `governance_purge_tombstones`, `governance_purge_reconciliations`와 마이그레이션 0117, 0120, 0126은 남습니다. 읽는 쪽 `okf/ingest_queue.py:149`, `okf/ingest_processor.py:51-60,115-140`(legal hold 확인)은 행이 생기지 않는 표를 읽게 됩니다 |

#### 2.5 화면 없이도 필요한 이유와 근거

| 이유 | 근거 |
|---|---|
| 제품 동의 화면이 읽는 약관 개정본을 만드는 유일한 입구입니다. `consent_term_revisions`에 쓰는 SQL은 `store.py:445`뿐이고, 읽는 쪽 `governance/consent.py:96`은 제품 route `GET /v1/control/consents/terms`(`web/lib/consent-server.ts:81`)가 부릅니다. 시드나 마이그레이션에 INSERT가 없습니다 | `git grep 'INSERT INTO consent_term_revisions'` 결과(`store.py:445`와 시험 4곳뿐) |
| 파기 실행의 유일한 경로입니다. 계획 수립, 승인, 실행, 대조, 재시도가 모두 이 route에만 있고 별도 작업자(worker)가 없습니다 | `store.py:1066,1084`(INSERT), `docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md:48,610`(GOV-03 파기 요청 증명, 완료·보존·실패 목록 합계 일치) |
| 계획 문서와 현재 검증 게이트가 이 시험을 요구합니다 | `docs/plans/PLAN_68C_agent_manager_verification.md:365-386`(P68-Q06 보존·purge·export 게이트) |
| 운영자 수동 호출 가능성: 파기 승인과 실행은 owner 또는 hq_admin이 호출하는 절차입니다. `docs/`, `deploy/`, `infra/`, `scripts/`에 절차서가 없어 레포 밖에 있는지 확인이 필요합니다 | `store.py:127-131`(`_ADMIN_ROLES` 확인), 절차서는 근거 없음 |

#### 2.6 사용자에게 물을 한 줄 요약

이 묶음을 지우면 제품 동의 화면이 읽는 약관 개정본을 새로 발행할 수 없고, 개인정보 파기를 계획·승인·실행하는 경로가 없어지며, PLAN_68C 보존·purge 검증 게이트의 통합 시험 3개와 서비스 직접 시험이 함께 사라집니다.

### 묶음 3. `/v1/growth/*` 리뷰·SNS·고객·입지 시나리오 (route 10개)

권고: **유지(제거 비권고)**. 위험 수준: **높음**.

#### 3.1 route와 HEAD 기준 정의 위치

핸들러와 서비스 메서드(`PostgresGrowthService`)가 모두 `src/infrastructure/api/growth.py`(2,657줄)에 있습니다. 줄 번호는 목록 §5와 같습니다.

| # | route | 핸들러 | 서비스 메서드 | 요청 모델 |
|---|---|---|---|---|
| 1 | POST /v1/growth/reviews | :2361-2367 | `ingest_review_batch` :672-720 | `ReviewIngestBody` :157-160, `ReviewInputBody` :138-154 |
| 2 | GET /v1/growth/reviews | :2369-2377 | `list_reviews` :722-734 | 없음 |
| 3 | POST /v1/growth/reviews/{review_id}/draft-reply | :2379-2392 | `create_review_reply` :736-772 | `BrandVoiceBody` :131-135 |
| 4 | GET /v1/growth/review-replies | :2394-2402 | `list_review_replies` :774-788 | 없음 |
| 5 | POST /v1/growth/social-posts/drafts | :2404-2419 | `create_social_draft` :790-838 | `SocialDraftBody` :163-168 |
| 6 | POST /v1/growth/social-posts/{post_id}/schedule | :2421-2435 | `schedule_social_draft` :840-894 | `SocialScheduleBody` :171-183 |
| 7 | PUT /v1/growth/customers | :2447-2461 | `save_customer` :912-961 | `CustomerBody` :186-194 |
| 8 | POST /v1/growth/location-briefs | :2590-2612 | `create_location_brief` :2005-2031 | `LocationBriefBody` :501-505, `LocationFactBody` :490-498 |
| 9 | POST /v1/growth/location-briefs/{location_id}/scenarios | :2624-2639 | `create_location_scenario` :2049-2112 | `LocationScenarioBody` :508-514 |
| 10 | GET /v1/growth/location-scenarios | :2641-2655 | `list_location_scenarios` :2114-2135 | 없음 |

같은 파일의 `GET /v1/growth/social-posts`(:2437)와 `GET /v1/growth/location-briefs`(:2614)는 웹 BFF가 부르므로 이 묶음이 아니고 남습니다.

#### 3.2 호출처 재검색 결과 (HEAD)

| 영역 | 결과 | 근거 |
|---|---|---|
| 웹 UI `fetch('/api/...')` | 10개 모두 없음. 다만 '사회관계망'과 '입지' 화면은 같은 표를 읽는 GET을 부릅니다 | `web/components/LiveFeatureSurface.tsx:49-50`(`/api/growth/social-posts`, `/api/growth/location-briefs`) |
| BFF | `web/app/api/growth/social-posts/route.ts:19`, `.../location-briefs/route.ts:19`는 GET만 내보냅니다. 10개에 해당하는 BFF 경로 없음 | `git ls-files -z web/app/api` |
| `archive/mobile/` | 없음 | 토큰 색인 검색 |
| e2e | `e2e/qa/api/01-idor.spec.ts`에 이 묶음 항목 없음(:167은 `POST /v1/growth/campaigns`) | `grep v1/ e2e/qa/api/01-idor.spec.ts` |
| 시드 스크립트 | `PUT /v1/growth/customers`를 `scripts/seed/seed_franchise_demo.py:2583`(`seed_consented_customers`)이 호출합니다 | `testrefs` |
| pytest | `test/integration/test_growth_api_pg.py`(18건). 웹훅 시험 3개 파일은 `/v1/growth/reviews/webhooks/...`(EXTERNAL, 이 묶음 아님)만 부릅니다 | `testrefs`, `testmap` |
| `docs/qa/*.json` | `endpoints.json` 10개 route 모두, `axis-coverage.json`과 `idor-shapes.json`과 `matrix-backend.md`에 POST·PUT 8개, `coverage-raw.json` 전부 | `qacount.py` |

#### 3.3 이 묶음만 쓰는 코드와 시험

| 구분 | 대상 | 규모 |
|---|---|---|
| 핸들러, 서비스, 요청 모델 | 위 표. 서비스 메서드는 호출처가 해당 핸들러 1곳뿐입니다 | 569줄 |
| 연쇄 고아 | `ReviewInputBody`, `LocationFactBody`, `_review_from_row` :611-620, `_review_item` :2138-2149, `_review_reply_item` :2152-2162, `_customer_item` :2184-2192, `_location_brief_payload` :2286-2295, `_location_scenario_payload` :2309-2316, `_location_scenario_item` :2319-2328 | 96줄 |
| 합계(`growth.py` 2,657줄 중) | 569 + 96 | 665줄 |
| 후속 고아 후보(다른 파일) | `src/application/use_cases/phase2_growth.py`의 `draft_sns_content`, `schedule_instagram`, `simulate_location_scenario`는 `growth.py` 호출처가 사라져 시험(`test/unit/phase2/test_growth.py`)만 남습니다. `draft_review_reply`는 `use_cases/customer_cases.py`도 쓰므로 남깁니다. `ingest_reviews`는 웹훅 경로가 쓰는지 확인 필요 | 확인 필요 |

**공유라서 지우지 않는 것**: `list_social_posts`, `list_location_briefs`, `list_customer_segments` 등 같은 서비스의 다른 메서드, `BrandVoice`(`use_cases/customer_cases.py`가 사용), 웹훅 인입 `api/review_webhooks.py`.

**함께 지울 시험(함수 단위)**

| 시험 | 판단 |
|---|---|
| `test/integration/test_growth_api_pg.py`(390줄, 함수 2개) | `test_growth_drafts_are_durable_and_never_publish_or_send`(232줄)는 리뷰, SNS, 입지 단계와 남는 캠페인 단계가 한 함수에 섞여 있어 단계 단위로 고칩니다. `test_growth_enforces_active_membership_store_and_tenant_scope`(61줄, **보안 표시**)는 고객, 입지, 리뷰 route를 부릅니다 |
| `test/unit/api/test_feature_gate_families.py:36-63` | 아래 §3.4 |
| `test/unit/phase2/test_growth.py` | 후속 고아 후보 유스케이스를 같이 지울 때만 함수 단위로 정리 |

#### 3.4 함께 고칠 것

| 자리 | 내용 |
|---|---|
| `web/lib/api/generated.ts` | `cd web && pnpm api:generate`. 경로 8개(`reviews`, `reviews/{review_id}/draft-reply`, `review-replies`, `social-posts/drafts`, `social-posts/{post_id}/schedule`, `customers`, `location-briefs/{location_id}/scenarios`, `location-scenarios`)가 완전히 빠져 `OPENAPI_PATH_COUNT`가 262에서 254로 줄고, `location-briefs`는 GET만 남습니다. 요청 모델 7개도 사라집니다. 대조 시험은 `test_openapi_types_generation.py::test_generated_types_are_byte_current` |
| `test/unit/api/test_feature_gate_families.py` `_UNGATED_IN_A_GATED_FAMILY` (:36-63) | 경로 항목 단위 등재 사전입니다. 실재하지 않는 항목이 있으면 `stale`과 `test_every_registered_path_still_exists`가 실패합니다. 지울 항목: `/v1/growth/customers`, `/v1/growth/location-briefs/{location_id}/scenarios`, `/v1/growth/location-scenarios`, `/v1/growth/review-replies`, `/v1/growth/reviews`, `/v1/growth/reviews/{review_id}/draft-reply`, `/v1/growth/social-posts/drafts`, `/v1/growth/social-posts/{post_id}/schedule`. GET이 남는 `/v1/growth/location-briefs`, `/v1/growth/social-posts`는 유지합니다. 머리 주석의 '아래 14개'도 고칩니다 |
| 보안 시험 기준선 `test/harness/test_security_gate_scope.py` | `test_growth_enforces_active_membership_store_and_tenant_scope` 1개를 지우면 `_BASELINE_TEST_COUNT`에서 1을 뺍니다. 파일은 함수 1개가 남으므로 파일 수는 유지됩니다 |
| `api/feature_flags.py:54-55` | `_CAMPAIGN_RESULT_RE`는 캠페인 route용이라 이 묶음과 무관합니다. 변경 없음 |
| `docs/qa/*.json`, `matrix-backend.md` | 위 §3.2 표의 항목 정리(시험이 읽지 않음) |
| `TESTING.md` | :325(PLAN_12~17 행의 `test_growth_api_pg.py`) |
| 계획 문서 | `docs/plans/PLAN_47_app_delivery.md:595-596`(location, social '배선 완료'), `docs/plans/PLAN_60_production_transition.md:1513,1584-1585`, `docs/plans/PLAN_07_phase2.md:27` |
| 시드 스크립트 | `scripts/seed/seed_franchise_demo.py:2583` 호출을 SQL 시드나 다른 입구로 바꿔야 시연이 유지됩니다 |

#### 3.5 화면 없이도 필요한 이유와 근거

| 이유 | 근거 |
|---|---|
| 화면이 읽는 목록을 채우는 유일한 쓰기 경로입니다. SNS 초안과 예약은 `social_posts`에 쓰는 SQL이 `growth.py:816,855`뿐이고, 입지 브리프와 시나리오는 `growth.py:2017,2099`뿐입니다. 화면은 GET으로 이 표를 읽습니다 | `web/components/LiveFeatureSurface.tsx:49-50`, `src/infrastructure/api/growth.py:816,2017,2099` |
| 고객 입력의 유일한 입구입니다. `customer_profiles`에 쓰는 SQL이 `growth.py:941`뿐이고, 캠페인 구성(남는 route)이 읽습니다 | `growth.py:656,941`, `scripts/seed/seed_franchise_demo.py:2583` |
| 웹훅이 적재한 리뷰를 읽는 HTTP 경로는 `GET /v1/growth/reviews`뿐입니다 | `src/infrastructure/api/review_webhooks.py:285`(적재), `growth.py:730`(조회) |
| 계획 문서가 배선 완료로 적었습니다 | `docs/plans/PLAN_47_app_delivery.md:595-596` |
| 외부 시스템 호출 | 근거 없음 |

#### 3.6 사용자에게 물을 한 줄 요약

이 묶음을 지우면 화면이 읽는 SNS 초안, 입지 브리프 목록과 캠페인 대상 고객을 채울 경로가 없어지고, 시연 시드 스크립트가 멈추며, 보안 표시 시험 1개와 등재 사전 항목 8개를 같이 지워야 합니다.

### 묶음 4. `/v1/automations*`, `/v1/automation-inbox` 자동화 등록·이벤트·검토함 (route 6개)

권고: **조건부 제거**. 이벤트 입구(`POST .../events`)를 쏘는 외부 시스템이 없다는 확인이 있을 때만 제거합니다. 위험 수준: **중간**.

#### 4.1 route와 HEAD 기준 정의 위치

핸들러는 `src/infrastructure/api/automation.py`(682줄)와 `src/infrastructure/api/operations.py`에 있습니다. 줄 번호는 목록 §5와 같습니다. 모듈 독스트링 `automation.py:1-7`이 이 파일을 'PLAN_07 로컬 자동화 등록부와, 검토함 항목을 쓰는 인증된 이벤트 입구'라고 정의합니다.

| # | route | 핸들러 | 서비스 메서드 | 요청 모델 |
|---|---|---|---|---|
| 1 | POST /v1/automations | `automation.py`:613-627 | `PostgresAutomationService.create` :397-471 | `AutomationCreateBody` :567-573 |
| 2 | GET /v1/automations | :629-635 | `list` :473-491 | 없음 |
| 3 | POST /v1/automations/{automation_id}/enable | :637-645 | `set_enabled` :493-509(4번과 공유) | 없음 |
| 4 | POST /v1/automations/{automation_id}/disable | :647-655 | `set_enabled` :493-509 | 없음 |
| 5 | POST /v1/automations/{automation_id}/events | :657-680 | `trigger_event` :511-560 | `AutomationEventBody` :576-578 |
| 6 | GET /v1/automation-inbox | `operations.py`:3452-3460 | `PostgresOperationsService.list_automation_inbox` :2115-2127 | 없음 |

#### 4.2 호출처 재검색 결과 (HEAD)

| 영역 | 결과 | 근거 |
|---|---|---|
| 웹 UI, BFF | 없음. `web/app/api/`에 `automations` 경로가 없습니다 | `git ls-files -z web/app/api` |
| `archive/mobile/` | 없음 | 토큰 색인 검색 |
| e2e | `e2e/qa/api/01-idor.spec.ts:140-153`(`POST-AUTOMATIONS-Z-01`)이 `POST /v1/automations`에 교차 매장 쓰기 가능 여부를 찌릅니다 | 직접 확인 |
| 시드 스크립트 | route 호출 없음. `scripts/seed/seed_franchise_demo.py:2218`은 `INSERT INTO automation_registry` SQL을 직접 실행합니다 | `git grep` |
| 운영 코드의 등록 경로 | 운영의 등록부 채움은 HTTP가 아니라 스케줄러가 매분 실행하는 `build_automation_provisioner()`입니다 | `scripts/workers/run_automation_scheduler.py:37-45`, `src/domain/services/default_automations.py:5-11`("`POST /v1/automations` 웹 BFF에 부르는 라우트 0건") |
| pytest | HTTP: `test/integration/test_automation_registry_api_pg.py`(29건, 함수 4개), `test/integration/test_employee_operations_api_pg.py`의 `/v1/automation-inbox` 2곳(:231, :277). 서비스 직접 호출: `test/integration/test_automation_to_graph_run_pg.py`(`service.create` :67,311,331, `service.set_enabled` :291,296), `test/integration/test_automation_creates_a_bound_run_pg.py:132`(`self.service.create`). 구조 시험: `test/security/test_automation_service_identity.py:32-37` | `testrefs`, `testmap` |
| `docs/qa/*.json` | `endpoints.json` 6개 모두, `axis-coverage.json`과 `idor-shapes.json`과 `matrix-backend.md`에 POST 4개, `docs/qa/report-20260824.md`에 `POST /v1/automations` 1건 | `qacount.py` |

#### 4.3 이 묶음만 쓰는 코드와 시험

| 구분 | 대상 | 규모 |
|---|---|---|
| 핸들러, 모델, 서비스(`automation.py`) | 5개 핸들러, `AutomationCreateBody`, `AutomationEventBody`, `trigger_event`, `list` | 103줄(`trigger_event`와 `list`까지만 지울 때) |
| 연쇄 고아 | `_automation_from_row` :170-192, `_review_run_id` :215-219, `_persist_inbox` :347-395, `_runtime_from_json` :92-133 | 119줄 |
| `automation.py` 합계(682줄 중) | 위 둘 | 222줄 |
| 서비스를 모두 지울 때 추가분 | `create`(:397-471), `set_enabled`(:493-509), `_required_text`, `_automation_item`, `_frozen_snapshots`, `_find_visible`, `_validate_catalog_binding`, `_ApiBody` 등 | 합계 429줄 |
| `operations.py` | `list_automation_inbox` + 핸들러 | 22줄 |
| 시험 전용 고아 | `_policy_from_json` :136-167(`test/unit/api/test_policy_snapshot_carriers.py`가 호출), `PostgresOperationsService.enqueue_automation` :2096-2113(`src/` 호출처가 이미 0건이고 시험만 호출) | 50줄 |

**지우면 안 되는 것(시험 보조로 남음)**: `PostgresAutomationService.create`와 `set_enabled`는 운영 호출처가 route뿐이지만 서비스 직접 호출 시험 3개 파일(`test_automation_to_graph_run_pg.py`, `test_automation_creates_a_bound_run_pg.py`가 `create`, `set_enabled`로 자동화를 만든 뒤 실제 실행 경로를 시험)이 씁니다. 이 시험은 지우지 않는 경로(`create_automation_run`, 작업자)를 검증하므로 `create`와 `set_enabled`는 `test/` 보조 모듈로 옮기거나 남깁니다. 그러면 위 103줄 안쪽만 지웁니다.

**함께 지울 시험(함수 단위)**

| 시험 | 판단 |
|---|---|
| `test/integration/test_automation_registry_api_pg.py`(291줄, 함수 4개) | 4개 모두 route 경유입니다. 보안 표시 1개(`test_automation_registry_enforces_active_role_store_and_tenant_scope`, 57줄). 파일 전체 삭제 대상 |
| `test/integration/test_employee_operations_api_pg.py`(1,168줄) | `test_employee_operations_happy_path_persists_and_queries`(:138-242)의 :216-242 검토함 단계, `test_employee_operations_enforces_role_store_and_self_scope`(:245-281)의 :276-281 검토함 403 단계만 지웁니다. 이 함수들은 보안 표시가 아닙니다 |
| `test/security/test_automation_service_identity.py`(보안 4개, 모듈 표시) | `test_trusted_automation_run_creation_is_not_an_http_route`(:32-37)가 `/v1/automations/{automation_id}/events`가 라우터에 있다고 단언하므로 이 route를 지우면 실패합니다. 단언을 '라우터에 run 경로가 없다'로 바꾸거나 함수를 지웁니다(지우면 보안 기준선 -1) |
| `test/unit/domain/test_default_automations.py`, `test/unit/phase2/test_foundations.py:715,772` | route와 무관(도메인 규칙). 변경 없음 |

#### 4.4 함께 고칠 것

| 자리 | 내용 |
|---|---|
| `web/lib/api/generated.ts` | `cd web && pnpm api:generate`. 경로 5개(`/v1/automations`, `.../enable`, `.../disable`, `.../events`, `/v1/automation-inbox`)가 빠져 `OPENAPI_PATH_COUNT`가 262에서 257로 줄고 모델 2개가 사라집니다. 대조 시험은 `test_openapi_types_generation.py::test_generated_types_are_byte_current` |
| `e2e/qa/api/01-idor.spec.ts:140-153` | `POST-AUTOMATIONS-Z-01` 항목 삭제. 이 목록은 e2e 교차 매장 시험 표라 보안 시험 성격이 있어 소유자 확인이 필요합니다 |
| 보안 기준선 `test/harness/test_security_gate_scope.py` | `test_automation_registry_api_pg.py` 삭제로 보안 함수 1개와 파일 1개, `test_automation_service_identity.py` 함수를 지우면 1개 더 줄어듭니다. 기준선을 실측값으로 다시 맞춥니다 |
| `api/feature_flags.py:96-99` | `/v1/agent-runs`, `/v1/automations`, `/v1/automation-inbox` 접두사 매핑은 route를 지워도 깨지지 않습니다. 다만 `test_plan40_route_gate_coverage.py:112`(`test_the_automation_family_is_gated_as_one_unit`)와 `test_plan40_feature_flags.py:53`은 매핑만 보므로 매핑을 남기면 변경이 없습니다. 매핑까지 지우려면 두 시험을 함께 고칩니다 |
| `api/main.py` | `create_automation_router` 포함(:667), `automation_service` 인자(:249,326), `composition/parts.py:415`의 `build_automation_service`는 route가 모두 사라지면 빈 라우터가 됩니다. 후속 정리 후보 |
| DB | `automation_registry`, `automation_inbox`와 마이그레이션은 남습니다. 대시보드 `dashboard.py:222`가 `automation_inbox`를 읽습니다(운영 쓰기 경로가 `trigger_event`뿐이어서 이후 항상 0이 됩니다) |
| `docs/qa/*.json`, `matrix-backend.md`, `report-20260824.md` | §4.2 표의 항목 정리 |
| `TESTING.md` | :320(PLAN_07/33 행, `test_automation_registry_api_pg.py`를 `active_green_local_api`로 적음), :900-901(WP2) |
| 계획 문서 | `docs/plans/PLAN_07_phase2.md:133`(event idempotency를 검토함으로 보낸다) |

#### 4.5 화면 없이도 필요한 이유와 근거

| 이유 | 근거 |
|---|---|
| `POST .../events`는 요청 본문이 `event_id`, `summary_ref`뿐인 이벤트 수신 모양이라 외부 시스템이 쏠 수 있습니다. 저장소 안에서 이 입구에 쏘는 곳은 찾지 못했습니다 | `automation.py:576-578`, `docs/plans/PLAN_07_phase2.md:133`. 외부 호출처는 근거 없음 |
| 레포 스스로 `POST /v1/automations`의 웹 BFF 호출자가 0건이라고 적었고, 운영의 등록은 스케줄러가 합니다 | `src/domain/services/default_automations.py:11`, `scripts/workers/run_automation_scheduler.py:37-38` |
| `GET /v1/automation-inbox`는 소비자가 없다고 시험 문서가 적었습니다 | `test/unit/api/test_plan40_route_gate_coverage.py:118` |
| 검토함의 운영 쓰기 경로는 `trigger_event` 하나입니다(`enqueue_automation`은 `src/` 호출처 0건). 이 route를 지우면 검토함 표는 읽는 대시보드 집계만 남습니다 | `automation.py:357`, `operations.py:554,2096`, `dashboard.py:222` |

#### 4.6 사용자에게 물을 한 줄 요약

이 묶음을 지우면 자동화 등록부 HTTP 관리와 이벤트로 검토함 항목을 만드는 입구가 사라지고(운영 등록은 스케줄러가 계속함), 보안 표시 시험 1개 파일과 교차 매장 e2e 항목 1개가 함께 없어지며, 이벤트를 쏘는 외부 시스템이 없는지는 레포 밖에서 확인해야 합니다.

### 묶음 5. `/v1/incidents/*`, `/v1/runbooks/*` (route 5개)

권고: **일부 제거**. `assign`, `close` 2개는 제거 가능하고 나머지 3개(`manual-signal-attestations`, `approval-request`, `runbooks/.../versions`)는 유지를 권합니다. 위험 수준: 2개는 **낮음**, 3개는 **중간**.

#### 5.1 route와 HEAD 기준 정의 위치

모두 `src/infrastructure/api/incidents.py`(1,263줄)입니다. 줄 번호는 목록 §5와 같습니다. 목록은 서비스 메서드 `attest_closure`와 `ClosureAttestationBody`를 '라우트 전용'으로 적었지만 HEAD에서는 `close`와 웹이 부르는 `manual-attestations` 핸들러(:1156-1171)가 같은 서비스 메서드와 모델을 함께 씁니다. 따라서 이 둘은 지우지 않습니다.

| # | route | 핸들러 | 서비스 메서드 | 요청·응답 모델 | 전용 여부 |
|---|---|---|---|---|---|
| 1 | POST /v1/incidents/manual-signal-attestations | :1047-1059 | `ingest_manager_signal_attestations` :639-676 | `IncidentSignalIntakeBody` :121-124, `IncidentSignalBody` :109-118 | 전용. 내부 `_ingest_signal_set` :544-637과 응답 `IncidentSignalIntakeDTO`는 작업자 경로 `ingest_trusted_signals` :678-705가 공유 |
| 2 | POST /v1/incidents/{incident_id}/assign | :1115-1132 | `acknowledge` :739-769(CALLED인 `acknowledge` 핸들러 :1101-1113과 공유) | `AcknowledgeBody` :139-142(공유) | 핸들러만 전용(18줄) |
| 3 | POST /v1/incidents/{incident_id}/close | :1173-1188 | `attest_closure` :809-846(CALLED인 `manual-attestations` 핸들러 :1156-1171과 공유) | `ClosureAttestationBody` :152-157(공유) | 핸들러만 전용(16줄) |
| 4 | POST /v1/incidents/{incident_id}/approval-request | :1218-1238 | `prepare_contact_preview` :916-951 | `IncidentContactPreviewBody` :181-188, `IncidentContactTargetBody` :174-178, `IncidentContactPreviewDTO` :299-316 | 전용 |
| 5 | GET /v1/runbooks/{runbook_id}/versions/{version} | :1240-1258 | `get_runbook` :953-985 | `ReviewedRunbookDTO` :319-333 | 전용 |

#### 5.2 호출처 재검색 결과 (HEAD)

| 영역 | 결과 | 근거 |
|---|---|---|
| 웹 UI, BFF | 5개 모두 없음. 사고 화면의 POST는 `facts`, `acknowledge`, `take-over`, `manual-attestations`, `reopen`만 매핑합니다. `assign`, `close`, `approval-request`는 목록에 없습니다 | `web/lib/manager-catchall-routes.ts:113-133` |
| 웹이 표시하는 런북 | 런북 본문이 아니라 `IncidentDTO.runbookStatus` 값만 표시합니다 | `web/components/IncidentOwnerSurface.tsx:109`, `web/lib/case-detail.ts:133`, `web/lib/incident-closure.ts:12-16` |
| `archive/mobile/` | 없음 | 토큰 색인 검색 |
| e2e | `e2e/qa/api/01-idor.spec.ts`에 항목 없음 | `grep` |
| 시드 스크립트 | 없음 | `testrefs` |
| pytest | `test/unit/api/test_incidents_api.py`(:31-58, :80-102, :115-128), `test/integration/test_incident_pg.py:233-256`, `test/security/test_incident_forbidden_actions.py`(:56-112, :115-124), `test/readiness/test_plan40_connector_boundaries.py:60`, `test/harness/test_write_envelope_parity.py:104-110` | `testrefs`, `testmap` |
| `docs/qa/*.json`, `matrix-backend.md` | `endpoints.json` 5개 모두, `axis-coverage.json` 4개, `idor-shapes.json`과 `matrix-backend.md`에 `manual-signal-attestations`만 | `qacount.py` |
| 계획 문서의 경로 인용 | 없음(`docs/plans`, `docs/specs`, `docs/operations`에서 4개 route 경로를 인용한 곳 없음) | `git grep` |

#### 5.3 이 묶음만 쓰는 코드와 시험

| 구분 | 대상 | 규모 |
|---|---|---|
| 핸들러 | 5개 | 87줄 |
| 서비스 메서드 | `ingest_manager_signal_attestations` 38줄, `prepare_contact_preview` 36줄, `get_runbook` 33줄 | 107줄 |
| 요청 모델 | `IncidentSignalIntakeBody`, `IncidentContactPreviewBody` | 12줄 |
| 연쇄 고아 | `IncidentSignalBody` :109-118, `IncidentContactTargetBody` :174-178 | 15줄 |
| 시험 전용 고아 | `IncidentContactPreviewDTO`(`test_write_envelope_parity.py`, `test_incidents_api.py`가 import), `ReviewedRunbookDTO`(`test_incident_forbidden_actions.py`가 import) | 33줄 |
| 합계(`incidents.py` 1,263줄 중) | | 221줄(시험 전용 포함 254줄) |
| `assign`과 `close`만 지울 때 | 핸들러 2개 | 34줄 |

**함께 지울 시험(함수 단위)**

| 시험 | 판단 |
|---|---|
| `test/unit/api/test_incidents_api.py`(128줄, 5개) | `test_incident_router_exposes_only_bounded_local_lifecycle`(:31-58)은 route 집합을 등식으로 단언하므로 지우는 route의 줄을 같이 고칩니다. `test_manual_signal_attestation_rejects_raw_summary_and_contact_fields`(:80-102, 23줄), `test_incident_contact_contract_is_preview_only_exact_a1`(:115-128, 14줄)은 삭제 |
| `test/integration/test_incident_pg.py:233-256` | `test_public_manual_signal_route_cannot_forge_runtime_telemetry`(24줄) 삭제. 나머지 3개는 유지 |
| `test/security/test_incident_forbidden_actions.py`(4개 모두 보안, 모듈 표시) | `test_forbidden_actions_reaches_display_but_never_enforcement`(:56-112, 57줄)는 마지막 단언이 `"forbiddenActions=tuple(row["`가 `incidents.py`에 있는지 확인합니다. 런북 조회 route를 지우면 실패하고, 이 시험이 지키는 결정 '금지 행동은 감사 기록 전용(b)'의 표시 경로가 사라집니다. 지우면 보안 기준선 -1 |
| `test/readiness/test_plan40_connector_boundaries.py:60` | `assert "/v1/incidents/{incident_id}/approval-request" in paths`를 지워야 합니다 |

#### 5.4 함께 고칠 것

| 자리 | 내용 |
|---|---|
| `web/lib/api/generated.ts` | `cd web && pnpm api:generate`. 5개 route를 모두 지우면 경로 5개가 빠져 `OPENAPI_PATH_COUNT`가 262에서 257로 줄고 모델 `IncidentSignalIntakeBody`, `IncidentContactPreviewBody`, `IncidentContactPreviewDTO`, `ReviewedRunbookDTO` 등이 사라집니다. `assign`과 `close`만 지우면 경로 2개(260)입니다 |
| `test/harness/test_write_envelope_parity.py:104-110` | `_ODD_ONE_OUT`의 `/v1/incidents/{incident_id}/approval-request` 항목(부르는 화면 0장 등재)을 `approval-request`를 지울 때 함께 지웁니다 |
| 보안 기준선 `test/harness/test_security_gate_scope.py` | `approval-request`와 런북을 모두 지우면 보안 함수 1개(`test_forbidden_actions...`)가 줄어 `_BASELINE_TEST_COUNT`를 같이 고칩니다. `assign`과 `close`만 지우면 변경 없음 |
| `docs/qa/*.json`, `matrix-backend.md` | §5.2 표의 항목 정리 |
| `test/unit/api/test_feature_gate_families.py`, `test_plan40_route_gate_coverage.py` | `/v1/incidents`, `/v1/runbooks` 항목 없음. 변경 없음 |

#### 5.5 화면 없이도 필요한 이유와 근거

| 이유 | 근거 |
|---|---|
| `approval-request`는 사고 연락 미리보기(A1)를 만드는 입구이고 승인과 발송 기록은 기존 런타임이 맡는다고 코드가 적습니다. 화면이 없는 상태는 시험이 의도적으로 등재했습니다 | `src/infrastructure/api/incidents.py:1222`(독스트링 'Freeze an A1 preview'), `test/harness/test_write_envelope_parity.py:104-110`(부르는 화면 0장), `test/readiness/test_plan40_connector_boundaries.py:60` |
| 런북 조회 route가 금지 행동의 유일한 표시 경로이고, 결정 (b)가 이를 전제로 합니다 | `test/security/test_incident_forbidden_actions.py:56-112` |
| `manual-signal-attestations`는 외부 시스템이 아닌 점주가 직접 신호를 입력하는 입구입니다. 위조 방지 시험이 있습니다 | `test/integration/test_incident_pg.py:233-256` |
| `assign`과 `close`: 화면 없이 필요한 이유는 근거 없음. 두 route 모두 CALLED route의 서비스를 그대로 부르는 별칭입니다 | `incidents.py:1115-1132`, `:1173-1188` |

#### 5.6 사용자에게 물을 한 줄 요약

`assign`과 `close`를 지우면 웹이 쓰는 `acknowledge`와 `manual-attestations`의 별칭 핸들러 34줄만 사라져 안전하고, 나머지 3개를 지우면 사고 연락 미리보기, 점주 신호 입력, 런북 금지 행동 표시가 사라지며 보안 표시 시험 1개와 준비 시험 1줄이 함께 깨집니다.

### 묶음 6. `/v1/control/*` 테넌트 정책·쿼터·매장 목록 (route 4개)

권고: **일부 제거**. `GET /v1/control/stores` 1개는 제거 가능하고, `tenant-policy` GET·PUT과 `quota-status` 3개는 유지를 권합니다. 위험 수준: 매장 목록 **낮음**, 나머지 3개 **높음**.

#### 6.1 route와 HEAD 기준 정의 위치

모두 `src/infrastructure/api/control_plane.py`(1,033줄)입니다. 줄 번호는 목록 §5와 같습니다.

| # | route | 핸들러 | 서비스 메서드(`PostgresControlPlaneService`) | 요청 모델 |
|---|---|---|---|---|
| 1 | GET /v1/control/tenant-policy | :868-874 | `get_policy` :205-217 | 없음 |
| 2 | PUT /v1/control/tenant-policy | :876-890 | `update_policy` :219-259 | `TenantPolicyBody` :72-101 |
| 3 | GET /v1/control/quota-status | :892-898 | `quota_status` :261-292 | 없음 |
| 4 | GET /v1/control/stores | :960-966 | `list_stores` :377-407 | 없음 |

`get_policy`는 `billing/policy.py:233`에 같은 이름의 다른 메서드가 있고, `list_stores`는 `api/main.py:560`, `api/onboarding.py:1798`에 같은 이름의 다른 메서드가 있습니다. 모두 다른 클래스이며 이 묶음과 무관합니다.

#### 6.2 호출처 재검색 결과 (HEAD)

| 영역 | 결과 | 근거 |
|---|---|---|
| 웹 UI, BFF | 4개 모두 없음. 웹의 매장 목록은 `GET /v1/stores`(CALLED, `web/app/api/stores/route.ts:20`)를 씁니다 | `testrefs`, `docs/release/plan70/evidence/dc-b-endpoints.md` 71행 |
| `archive/mobile/` | 없음 | 토큰 색인 검색 |
| e2e | `e2e/qa/api/01-idor.spec.ts:314-330`(`PUT-TENANT-POLICY-Z-01`, 테넌트 A의 정책 변경이 테넌트 B 정책을 바꾸지 않는지 확인) | 직접 확인 |
| 시드 스크립트 | route 호출은 없습니다. 같은 표 `tenant_policies`에 SQL로 직접 씁니다(`scripts/seed/seed_local_dev.py:150`, `scripts/seed/seed_manager_demo.py:158`) | `git grep tenant_policies` |
| pytest | `test/integration/test_control_plane_api_pg.py`(`test_tenant_policy_is_durable_and_owner_hq_only` :91-118, `test_store_and_membership_scope_is_durable_role_and_tenant_scoped` :190-209), `test/integration/test_tenant_quota.py:241-288`, `test/integration/test_member_lifecycle_pg.py:114`, `test/integration/test_member_roster_pg.py:124-129,232`(`_stores` 도우미) | `testrefs`, `testmap` |
| `docs/qa/*.json` | `endpoints.json` 4개 모두, `axis-coverage.json`과 `idor-shapes.json`과 `matrix-backend.md`에 `PUT tenant-policy`, `matrix-backend.md`와 `inventory.md`에 `quota-status` | `qacount.py` |

#### 6.3 이 묶음만 쓰는 코드와 시험

| 구분 | 대상 | 규모 |
|---|---|---|
| 4개 모두 지울 때 | 핸들러 4, 서비스 4, `TenantPolicyBody`, 연쇄 고아 `_policy_item` :123-136, `_quota_status_item` :156-178, `_require_tenant_admin` :200-203 | 224줄(파일 1,033줄 중) |
| `GET /v1/control/stores`만 지울 때 | 핸들러 :960-966, `list_stores` :377-407 | 38줄 |

**함께 지울 시험(함수 단위)**

| 시험 | 판단 |
|---|---|
| `test_control_plane_api_pg.py::test_store_and_membership_scope_is_durable_role_and_tenant_scoped`(:190-209, 20줄) | `control/stores` 단언만 지우거나 함수 삭제. `control/memberships` 단언은 남는 route라 유지 |
| `test_member_lifecycle_pg.py::test_end_revokes_duplicate_grant_but_preserves_other_store_and_role`(:100-123) | `_stores`로 부르는 매장 목록 단언만 지웁니다 |
| `test_member_roster_pg.py`(369줄) | `_stores` 도우미(:124-129)와 :232의 사용. 함수 `test_scope_partition_is_explicit_for_hq_owner_manager_staff_and_auditor`(:214-241)는 `control/members`와 섞여 있어 매장 단언만 지웁니다 |
| `test_control_plane_api_pg.py::test_tenant_policy_is_durable_and_owner_hq_only`(:91-118, 28줄) | tenant-policy를 지울 때만 삭제 |
| `test/integration/test_tenant_quota.py`(보안 4개, 모듈 표시) | `test_quota_status_is_tenant_admin_only_and_cost_observation_is_unavailable`(:241-288, 48줄)이 `quota-status`를 지울 때 삭제 대상입니다. 보안 기준선 -1 |

#### 6.4 함께 고칠 것

| 자리 | 내용 |
|---|---|
| `web/lib/api/generated.ts` | `cd web && pnpm api:generate`. `control/stores`만 지우면 경로 1개(262에서 261), 4개를 모두 지우면 경로 3개(`tenant-policy`, `quota-status`, `stores`)가 빠져 259, 모델 `TenantPolicyBody` 삭제. 대조 시험은 `test_openapi_types_generation.py::test_generated_types_are_byte_current` |
| `e2e/qa/api/01-idor.spec.ts:314-345` | `tenant-policy`를 지울 때만 `PUT-TENANT-POLICY-Z-01` 삭제(교차 테넌트 쓰기 시험) |
| 보안 기준선 `test/harness/test_security_gate_scope.py` | `quota-status`를 지우면 `_BASELINE_TEST_COUNT`에서 1을 뺍니다. 파일은 보안 3개가 남아 유지됩니다 |
| `test/unit/api/test_plan40_route_gate_coverage.py:40` | `/v1/control` 면제는 다른 route(`consents`, `members`, `memberships`)가 남아 유효. 변경 없음 |
| `docs/qa/*.json`, `matrix-backend.md`, `inventory.md`, `test-plan.md` | §6.2 표의 항목 정리 |
| `TESTING.md` | :321(PLAN_08 행, 'tenant control/quota API'와 `test_control_plane_api_pg.py`, `test_tenant_quota.py`) |
| 계획 문서 | `docs/plans/PLAN_07_phase2.md:27`(시험 목록), `docs/operations/AGENT_RUNTIME_PRODUCTION_ROLLOUT.md:170-172`(첫 배포 전에 `tenant_policies`가 있어야 한다고 적음) |

#### 6.5 화면 없이도 필요한 이유와 근거

| 이유 | 근거 |
|---|---|
| `PUT /v1/control/tenant-policy`가 운영에서 `tenant_policies`를 쓰는 유일한 코드입니다. 마이그레이션과 시드 스크립트(개발용)에도 운영 INSERT가 없습니다. 모델 실행의 월 예산과 허용 모델, 도구 목록을 런타임이 이 표에서 읽습니다 | 쓰기 `src/infrastructure/api/control_plane.py:237`, 읽기 `src/infrastructure/model/monthly_budget.py:78`, `src/infrastructure/policy/postgres_policy_provider.py:231`, `src/infrastructure/api/dashboard.py:182`, `git grep 'INTO tenant_policies'`(src에서 1곳) |
| 운영 배포 절차가 이 표가 있어야 한다고 요구합니다 | `docs/operations/AGENT_RUNTIME_PRODUCTION_ROLLOUT.md:170-172` |
| `GET /v1/control/quota-status`는 테넌트 관리자가 일일 실행 한도 사용량을 보는 입구이고 보안 시험이 관리자 한정 접근을 지킵니다 | `test/integration/test_tenant_quota.py:241-288` |
| `GET /v1/control/stores`: 화면 없이 필요한 이유는 근거 없음. 웹은 `GET /v1/stores`를 쓰고 이 route는 시험 도우미(`test_member_roster_pg.py:124`)만 호출합니다 | `web/app/api/stores/route.ts:20`, `test_member_roster_pg.py:124-129` |

#### 6.6 사용자에게 물을 한 줄 요약

`GET /v1/control/stores`는 웹이 쓰지 않는 중복 목록이라 지우면 시험 도우미 3곳만 고치면 되고, 나머지 3개를 지우면 운영에서 테넌트 예산과 허용 모델을 바꿀 방법이 없어지고(런타임이 읽는 `tenant_policies`의 유일한 운영 쓰기 경로) 교차 테넌트 e2e 항목과 보안 시험 1개도 함께 사라집니다.

### 묶음 7. `/v1/pos/*` POS 연결·이벤트·대조 (route 4개)

권고: **일부 제거**. `GET /v1/pos/connections`, `GET /v1/pos/events` 2개는 보안 시험 1개를 고친 뒤 제거 가능하고, `/v1/pos/reconciliation` GET·POST 2개는 PLAN_66 POS-04 운영자 표면이라 유지를 권합니다. 위험 수준: 조회 2개 **중간**, 대조 2개 **높음**.

같은 파일의 POS 웹훅 수신 `POST /v1/pos/webhooks/{tenant_id}/{connection_id}`(EXTERNAL)는 이 묶음이 아니고 남습니다.

#### 7.1 route와 HEAD 기준 정의 위치

줄 번호는 목록 §5와 같습니다.

| # | route | 핸들러 | 서비스 메서드 | 요청·응답 모델 |
|---|---|---|---|---|
| 1 | GET /v1/pos/connections | `api/pos_webhooks.py`:997-1005 | `PostgresPosWebhookService.list_connections` :546-574 | 없음 |
| 2 | GET /v1/pos/events | `pos_webhooks.py`:1007-1019 | `list_event_markers` :576-593 | 없음 |
| 3 | GET /v1/pos/reconciliation | `api/pos_reconciliation.py`:720-748 | `PostgresPosReconciliationService.list_events` :582-682 | `PosReconciliationItemDTO` :85-107 |
| 4 | POST /v1/pos/reconciliation | `pos_reconciliation.py`:750-759 | `submit` :359-580 | `PosReconciliationRequest` :68-82, `PosReconciliationWriteDTO` :110-119 |

`pos_reconciliation.py`(761줄)는 모듈 전체가 이 두 route를 위한 파일입니다. 독스트링 `:1-6`이 'POS-04 operator reconciliation'이라고 정의합니다. `list_events`와 `submit`은 이름이 흔해 `manager_case_repository.py:626`, `document_revisions.py:137` 등 다른 클래스의 메서드와 구분해서 봤고, 이 묶음의 두 메서드는 `src/` 안 호출처가 해당 핸들러뿐입니다.

#### 7.2 호출처 재검색 결과 (HEAD)

| 영역 | 결과 | 근거 |
|---|---|---|
| 웹 UI, BFF | 4개 모두 없음 | `testrefs`, `git ls-files -z web/app/api` |
| `archive/mobile/` | 없음 | 토큰 색인 검색 |
| e2e | 없음. `e2e/qa/api/01-idor.spec.ts:273,288`은 웹훅 수신(EXTERNAL) 시험입니다 | 직접 확인 |
| 시드 스크립트 | 없음 | `testrefs` |
| pytest | 조회: `test/integration/test_pos_webhook_api_pg.py`의 :140-214, :218-290. 대조: `test/integration/test_pos_reconciliation_pg.py`(6개), `test/unit/api/test_pos_reconciliation.py`(5개) | `testmap` |
| `docs/qa/*.json` | `endpoints.json`에 `connections`, `events`만 있고 `reconciliation`은 없음(이 인벤토리가 현재보다 오래됨) | `qacount.py` |

#### 7.3 이 묶음만 쓰는 코드와 시험

| 구분 | 대상 | 규모 |
|---|---|---|
| `pos_webhooks.py` | 핸들러 2, `list_connections`, `list_event_markers`, 연쇄 고아 `_require_status_role` :530-533, `_require_store_access` :535-537 | 76줄(1,076줄 중) |
| `pos_reconciliation.py` | 핸들러 2, `submit`, `list_events`, `PosReconciliationRequest`, 연쇄 고아 `PosReconciliationItemDTO`, `PosReconciliationWriteDTO`, `_normalized_text`, `_request_hash`, `_require_read`, `_source_sales`, `_existing_operation`, `_write_result`, `_link_ids` | 약 521줄(761줄 중) |
| 시험 전용 고아 | `_classify_reconciliation` :151-175, `_validate_correction_rows` :178-201(`test/unit/api/test_pos_reconciliation.py`가 호출) | 49줄 |
| DB | `0114_pos_reconciliation.sql`과 대조 원장은 남습니다 | |

**함께 지울 시험(함수 단위)**

| 시험 | 판단 |
|---|---|
| `test_pos_reconciliation_pg.py`(396줄, 6개)와 `test_pos_reconciliation.py`(125줄, 5개) | 대조 2개를 지울 때 파일 전체 삭제. 둘 다 보안 표시 아님(정적 계수 0건) |
| `test_pos_webhook_api_pg.py`(317줄) | `test_signed_webhook_is_normalized_idempotent_and_marks_local_downstream`(:140-214, 75줄)은 연결·이벤트 조회 단언만 지웁니다. `test_webhook_and_connection_status_fail_closed`(:218-290, 73줄, **보안 표시**)는 :271-279에서 `/v1/pos/connections`와 `/v1/pos/events` 조회로 연결 상태를 단언하므로, 조회를 지우면 이 함수는 단언 자체를 바꾸거나 삭제해야 합니다(삭제하면 보안 기준선 -1) |
| `test_pos_signed_envelope.py`, `test_pos_webhook_normalization.py` | 웹훅 수신만 부릅니다. 변경 없음 |

#### 7.4 함께 고칠 것

| 자리 | 내용 |
|---|---|
| `web/lib/api/generated.ts` | `cd web && pnpm api:generate`. 4개 모두 지우면 경로 3개(`connections`, `events`, `reconciliation`)가 빠져 262에서 259. 조회 2개만 지우면 260. 대조 모델 3개가 사라집니다. 대조 시험은 `test_openapi_types_generation.py::test_generated_types_are_byte_current` |
| `test/unit/api/test_plan40_route_gate_coverage.py:52` | `/v1/pos` 면제는 웹훅 수신이 남아 유효. 변경 없음 |
| 보안 기준선 `test/harness/test_security_gate_scope.py` | `test_webhook_and_connection_status_fail_closed`를 지울 때만 -1 |
| `api/main.py:277,395-396,727-729`, `composition/parts.py:579` | 대조 route를 모두 지우면 `create_pos_reconciliation_router`와 `build_pos_reconciliation_service` 연결이 빈 라우터가 됩니다. 후속 정리 후보 |
| 계획 문서 | `docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md:191,397-412,1067,1134`(E04, POS-04), `docs/release/plan66/implementation-status.json:641,1279`, `docs/release/plan66/execution-log.jsonl:19`(`pos04_reconciliation_verified`), `docs/release/plan66/session-assignment-20260910.md:95` |
| `TESTING.md` | `test_pos_webhook_api_pg.py`를 적은 줄(:41) |

#### 7.5 화면 없이도 필요한 이유와 근거

| 이유 | 근거 |
|---|---|
| 대조 route는 수신 창 이후 장애를 복구하는 운영자 도구입니다. PLAN_66이 POS-04로 정의했고 구현 검증 기록이 있습니다. 원천 웹훅과 정규화 매출은 고치지 않고 정정·보충 이력을 덧붙이는 유일한 입구입니다 | `src/infrastructure/api/pos_reconciliation.py:1-6`, `docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md:191,404`, `docs/release/plan66/execution-log.jsonl:19` |
| 쓰기 권한은 owner와 hq_admin으로 제한됩니다. 레포 안에서 호출하는 곳은 없으므로 운영자의 수동 호출입니다 | `pos_reconciliation.py:36-37`(`_READ_ROLES`, `_WRITE_ROLES`) |
| `connections`, `events`: 화면 없이 필요한 이유는 근거 없음. 연결 상태와 이벤트 표식 조회는 시험만 호출합니다 | `test_pos_webhook_api_pg.py:140-290` |

#### 7.6 사용자에게 물을 한 줄 요약

조회 2개(`connections`, `events`)를 지우면 읽기 전용 상태 조회만 사라지고 보안 표시 시험 1개의 단언을 바꿔야 하며, 대조 2개(`reconciliation`)를 지우면 POS 장애 후 매출을 정정·보충하는 운영자 도구(PLAN_66 POS-04) 약 520줄과 시험 11개가 함께 사라집니다.

### 묶음 8. 그 밖 TEST_ONLY 9개 (출근 세션, 급여명세서, 지식 문서 파기, 운영 지표, 온보딩, 결원)

권고: **유지(제거 비권고)**. 9개 route 모두 지우는 쪽을 권하지 않습니다. 위험 수준: **높음**. 예외로 `POST /v1/onboarding/staff-phone`은 쓰는 곳이 이 route뿐이어도 읽는 곳이 없어 영향이 작으므로 '조건부 제거'로 따로 묻는 것이 좋습니다.

이 묶음은 서로 관련 없는 route의 모음이어서 route마다 판단을 나눠 적습니다.

#### 8.1 route와 HEAD 기준 정의 위치

줄 번호는 목록 §5와 같습니다.

| # | route | 핸들러 | 서비스 메서드 | 요청 모델 | 이 route만 쓰는 코드 |
|---|---|---|---|---|---|
| 1 | POST /v1/attendance/sessions | `api/operations.py`:3086-3110 | `PostgresOperationsService.submit_attendance` :658-677 | `AttendanceSessionBody` :178-198 | 66줄 |
| 2 | POST /v1/labor/payslips | `operations.py`:3406-3419 | `create_payslip` :1854-1938 | `PayslipBody` :280-287 | 약 120줄(`_payslip_item` :2193-2205 포함) |
| 3 | GET /v1/labor/payslips | `operations.py`:3421-3437 | `list_payslips` :1940-1974 | 없음 | 52줄(`_decode_payslip_rows`는 :2637이 공유) |
| 4 | DELETE /v1/knowledge/documents/{doc_id} | `api/knowledge.py`:385-392 | `PostgresKnowledgeUploadService.request_purge` :304-317 | 없음 | 22줄 |
| 5 | POST /v1/ops/store-metrics | `api/internal_operations.py`:2355-2373 | `PostgresInternalOperationsService.save_store_metrics` :708-746 | `StoreMetricsBody` :92-106 | 73줄 |
| 6 | POST /v1/ops/franchise-roadmaps | `internal_operations.py`:2655-2673 | `create_franchise_roadmap` :1518-1570 | `FranchiseRoadmapBody` :284-291, `RoadmapStageBody` :269-273, `ChecklistRuleBody` :276-281 | 111줄(`_roadmap_item` :2302-2321 포함) |
| 7 | POST /v1/onboarding/staff-phone | `api/onboarding.py`:1914-1919 | `PostgresOnboardingService.record_staff_phone` :1525-1540 | `StaffPhoneBody` :389-391, `StaffPhoneDTO` :394-397 | 29줄 |
| 8 | POST /v1/vacancies/{vacancy_id}/selection-proposals | `api/schedules.py`:4892-4906 | `PostgresScheduleService.propose_vacancy_selection` :3241-3322 | `VacancySelectionProposalBody` :820-822 | 100줄 |
| 9 | POST /v1/vacancies/{vacancy_id}/approval-previews | `schedules.py`:4908-4922 | `create_vacancy_approval_preview` :3389-3462 | `VacancyApprovalPreviewBody` :800-817 | 107줄 |

공유라서 지우지 않는 것: `VacancyArtifactDTO`(`schedules.py:396-414`, 다른 결원 route가 14곳에서 사용), `_attendance_item`(:843도 사용), `_decode_payslip_rows`, `AttendanceCorrectionDTO` 등. 합계는 `operations.py` 242줄(3,462줄 중), `knowledge.py` 22줄, `internal_operations.py` 184줄, `onboarding.py` 약 29줄, `schedules.py` 207줄입니다.

#### 8.2 호출처 재검색 결과 (HEAD)

| 영역 | 결과 | 근거 |
|---|---|---|
| 웹 UI, BFF | 9개 모두 없음. 다만 `GET /v1/ops/franchise-roadmaps`는 UI가 부릅니다(`web/components/LiveFeatureSurface.tsx:48`) | `testrefs` |
| `archive/mobile/` | 없음 | 토큰 색인 검색 |
| e2e | 이 9개를 부르는 e2e 없음 | `testrefs` |
| 시드 스크립트 | `POST /v1/attendance/sessions`를 `scripts/seed/seed_franchise_demo.py:1815-1890`(`seed_attendance`)이 호출합니다 | 직접 확인 |
| 문서가 알리는 호출 | `web/lib/attendance-clock.ts:10-12`가 `POST /v1/attendance/sessions`를 '세션 전체 제출(점주·매니저 전용)'이라고 적습니다. `docs/plans/PLAN_47_app_delivery.md:418`이 `/v1/onboarding/staff-phone`을 설계 항목으로 적습니다 | 직접 확인 |
| pytest | route별 시험은 §8.3 표 | `testmap` |
| `docs/qa/*.json` | 9개 모두 `endpoints.json`과 `coverage-raw.json`에 있고, `axis-coverage.json`에는 `GET payslips`를 뺀 8개 | `qacount.py` |

#### 8.3 route별 읽는 곳과 쓰는 곳, 함께 지울 시험

| # | 지우면 생기는 상태 | 함께 지울 시험(함수 단위) |
|---|---|---|
| 1 | `work_sessions`에 쓰는 SQL이 `operations.py:724`뿐입니다. 읽는 곳은 급여 마감, 예외, 일일 상태 등 :765,858,948,1238,1613,1776,1874,1998 입니다. 시연 시드가 이 route로 근무 기록을 만듭니다 | `test_employee_operations_api_pg.py`의 8개(`test_employee_operations_happy_path_persists_and_queries` :138-242, `test_employee_operations_enforces_role_store_and_self_scope` :245-281, `test_invalid_attendance_rolls_back_whole_session` :320-329, `test_f04_correction_dispute_and_payroll_close_remain_review_only` :720-851, `test_the_month_filter_returns_only_that_month` :932-952, `test_the_exception_range_returns_only_that_window` :954-986, `test_the_payslip_list_carries_only_the_month_that_was_asked_for` :1130-1145, `test_the_close_screen_lists_only_that_months_drafts` :1147-1168)가 이 route로 데이터를 만든 뒤 남는 route를 시험합니다. 지우면 8개 모두 SQL 시드로 다시 써야 합니다 |
| 2 | 급여명세서를 만드는 production 경로가 이 route뿐입니다. `run_payroll`(`application/use_cases/run_payroll.py:129-143`)은 `operations.py:1929`(`create_payslip` 안)에서만 호출됩니다. 목록 §5와 dc-b §3.3의 '급여명세서 적재는 HTTP가 아니라 run_payroll.py:142가 한다(확실)'는 HEAD에서 맞지 않습니다. 그 유스케이스를 부르는 코드가 이 route의 서비스뿐입니다 | `test_employee_operations_api_pg.py`의 :1130-1168 두 함수. `test_the_payslip_endpoint_bypasses_the_gate_and_has_no_web_consumer`(`test/unit/api/test_payslip_disclosure_boundary.py:59-96`)는 route 존재를 전제로 하는 등재 센서 |
| 3 | 직원 본인이 자기 급여명세서를 볼 수 있는 유일한 입구입니다(`identity.role == "staff"` 분기). 화면이 없다는 사실은 센서가 의도적으로 등재했습니다 | `test_payslip_disclosure_boundary.py` 센서 2개, `test_employee_operations_api_pg.py`의 :138-242 일부 |
| 4 | 문서 파기 요청의 유일한 생산자입니다. 실제 인덱스 파기는 `scripts/workers/run_okf_purge_worker.py`가 `purge_pending` 작업을 소비합니다(`knowledge.py:304-313` 독스트링, 워커 `:1-9`) | `test/integration/test_knowledge_upload_pg.py`의 9개(:288-331, :419-434, :436-445, :447-465, :467-486, :507-529, :531-553, :555-567, :642-657). 서비스와 작업자 상호작용까지 시험하므로 서비스 직접 호출로 바꿔야 합니다 |
| 5 | `store_metrics`에 쓰는 SQL이 `internal_operations.py:732`뿐이고, 읽는 곳이 3곳(`api/dashboard.py:144`, `internal_operations.py:761`의 `GET /v1/ops/monitor`, `api/manager.py:1885`의 매니저 브리핑)입니다 | `test_internal_operations_api_pg.py`의 `test_internal_operations_persist_deterministic_read_models_and_proposals`(:87-248, 162줄)와 `test_internal_operations_enforce_role_store_and_tenant_scope`(:251-307, 57줄)가 모니터 조회의 입력으로 이 route를 부릅니다 |
| 6 | `franchise_roadmaps`에 쓰는 SQL이 `internal_operations.py:1558`뿐이고 읽는 곳은 UI가 부르는 `GET /v1/ops/franchise-roadmaps`입니다 | 위 `test_internal_operations_api_pg.py` 두 함수 |
| 7 | `staff.phone_hash`에 쓰는 SQL이 `onboarding.py:1532`뿐입니다. 읽는 곳은 같은 함수의 후보 조회(:1536)뿐이라 지워도 다른 기능이 읽는 값은 사라지지 않습니다 | `test_onboarding_api_pg.py`의 :346-370, :372-382, :384-394, :396-402(4개, 51줄)와 :406-417의 경로 목록 단언 1줄 |
| 8 | 결원 흐름의 단계 하나이고 `available_actions`에 `propose_selection`으로 노출됩니다(`schedules.py:3971`) | `test_schedule_api_pg.py::test_vacancy_detection_uses_only_confirmed_absence_and_never_contacts`(:772-1075, 304줄)의 해당 단계, `test_schedule_vacancy_partial_response_pg.py:72-91`(20줄), `test_schedule_api.py:49-84`의 route 집합 단언 |
| 9 | 같은 흐름의 다음 단계(발송 승인 미리보기)입니다. 같은 시험 3곳이 부릅니다 | 위와 같음 |

#### 8.4 함께 고칠 것

| 자리 | 내용 |
|---|---|
| `web/lib/api/generated.ts` | `cd web && pnpm api:generate`. 9개를 모두 지우면 경로 7개(`/v1/attendance/sessions`, `/v1/labor/payslips`, `/v1/knowledge/documents/{doc_id}`, `/v1/ops/store-metrics`, `/v1/onboarding/staff-phone`, `/v1/vacancies/{vacancy_id}/selection-proposals`, `/v1/vacancies/{vacancy_id}/approval-previews`)가 빠져 `OPENAPI_PATH_COUNT`가 262에서 255로 줄고, `/v1/ops/franchise-roadmaps`는 GET이 남아 유지됩니다. 대조 시험은 `test_openapi_types_generation.py::test_generated_types_are_byte_current` |
| `test/unit/api/test_feature_gate_families.py:36-63` | `_UNGATED_IN_A_GATED_FAMILY`에서 `/v1/attendance/sessions`, `/v1/ops/store-metrics` 항목을 지웁니다. `/v1/ops/franchise-roadmaps`는 GET이 남아 유지 |
| `test/unit/api/test_plan40_feature_flags.py:63-75`, `test_feature_gate_families.py:144-154` | `/v1/labor/payslips` 매핑 줄은 경로 문자열로 플래그를 계산할 뿐 route 존재를 보지 않으므로 변경 없음 |
| `test/integration/test_onboarding_api_pg.py:406-417` | `test_every_planned_path_is_in_the_openapi_document`의 기대 경로 집합 6개 중 `/v1/onboarding/staff-phone`(:416)이 있어 이 route를 지우면 실패합니다. 그 한 줄을 지웁니다 |
| 보안 기준선 `test/harness/test_security_gate_scope.py` | 이 묶음이 지우는 시험 중 보안 표시 함수는 정적 계수로 0건입니다. 변경 없음 |
| `docs/qa/*.json` | §8.2 표의 항목 정리 |
| 시드 스크립트 | `seed_franchise_demo.py:1815-1890`을 SQL 시드로 바꿔야 시연이 유지됩니다 |
| 계획 문서 | `docs/plans/PLAN_47_app_delivery.md:389,418,597`(`staff-phone`, franchise 배선 완료), `docs/plans/PLAN_60_production_transition.md:1583`, `docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md:610`(개별 문서 삭제) |

#### 8.5 화면 없이도 필요한 이유와 근거

| 이유 | 근거 |
|---|---|
| 1, 5, 6은 읽는 화면이나 집계가 이미 있는데 쓰는 곳이 이 route뿐입니다 | `operations.py:724`, `internal_operations.py:732,1558`, `api/dashboard.py:144`, `api/manager.py:1885`, `web/components/LiveFeatureSurface.tsx:48` |
| 2는 급여 계산 유스케이스의 유일한 호출처이고 금액 노출은 LAB-01 노무 검수 서명 전까지 점주 화면에서 막혀 있습니다 | `operations.py:1929`, `test/unit/api/test_payslip_disclosure_boundary.py:1-40` |
| 4는 개인정보 파기(GDPR) 요청의 생산자이고 소비하는 작업자가 있습니다 | `knowledge.py:304-313`, `scripts/workers/run_okf_purge_worker.py` |
| 3, 7, 8, 9의 화면 없는 필요성: 3은 직원 본인 조회 입구라는 점 외에 근거 없음, 7은 `docs/plans/PLAN_47_app_delivery.md:418` 설계 항목, 8과 9는 결원 상태 기계의 단계라는 점(`schedules.py:3971`) 외에 근거 없음 | 위 근거 |
| 외부 시스템 호출 | `POST /v1/ops/store-metrics`는 본사 배치가 부를 수 있다는 추정(`docs/release/plan70/evidence/dc-b-endpoints.md` §4.1). 레포 안 근거 없음 |

#### 8.6 사용자에게 물을 한 줄 요약

이 9개를 지우면 근무 세션, 급여명세서, 문서 파기 요청, 매장 지표, 로드맵을 쓰는 입구가 사라져 이미 화면과 집계가 읽는 표가 채워지지 않고, 시연 시드 스크립트가 멈추며, 남기려는 route를 검증하는 통합 시험 약 20개가 함께 못 쓰게 됩니다.

### 묶음 9. BFF 고아 `/v1/grants/dossiers/{case_id}/answers`, `/v1/ops/demand-forecasts` POST (route 2개)

권고: **2개 모두 유지**. 위험 수준: 두 route 모두 **높음**. 두 route는 각각 표 하나(`grant_dossier_answers`, `forecasts`)의 유일한 쓰기 경로이고, 그 표를 읽는 코드가 운영에 남아 있습니다. 제거하면 읽는 쪽에 데이터를 넣을 방법이 없어집니다.

목록은 이 묶음을 'BFF 고아'로 분류했습니다. 정확히는 두 route의 사정이 다릅니다. answers는 BFF 허용 목록에는 있지만 화면이 호출하지 않고(생산자가 없어 일부러 막음), demand-forecasts는 BFF가 GET만 구현하고 POST는 BFF에도 없습니다. demand-forecasts의 같은 경로 GET은 웹이 호출하는 CALLED route이므로 이 묶음에서 제거 대상이 아닙니다.

#### 9.1 route와 HEAD 기준 정의 위치

| # | route | 핸들러 | 서비스 메서드 | 요청 모델 |
|---|---|---|---|---|
| 1 | POST /v1/grants/dossiers/{case_id}/answers | `src/infrastructure/api/grants.py`:2208-2218 | `PostgresGrantService.answer_dossier` :1640-1683 | `GrantDossierAnswersBody` :221-223, `SafeFactAnswerBody` :215-218 |
| 2 | POST /v1/ops/demand-forecasts | `src/infrastructure/api/internal_operations.py`:2388-2423 | `PostgresInternalOperationsService.create_demand_forecast` :783-827 | `DemandForecastBody` :117-129, `DemandSampleBody` :109-116 |

#### 9.2 호출처 재검색 결과 (HEAD)

| 영역 | answers | demand-forecasts POST |
|---|---|---|
| 웹 UI | 없음. 화면이 부를 수 있는 조치 목록 `SUPPORTED_ACTIONS`에 `answer_safe_facts`가 의도적으로 빠져 있습니다 | 없음. 화면은 GET만 부릅니다(`web/components/DemandForecastSection.tsx:23`, `web/components/LiveFeatureSurface.tsx:47`) |
| BFF | 허용 목록에 있음: `web/lib/manager-catchall-routes.ts:50`(`answers: 'dossier-answers'`), `web/lib/manager-bff.ts:508`(종류 합집합), `:588-591`(`safeAnswer` 검사기), `:850-851`. 단위 시험 `web/lib/manager-catchall-routes.test.ts:69-71,163` | 없음. `web/app/api/ops/demand-forecasts/route.ts`는 GET 하나만 내보냅니다(`:4`) |
| `archive/mobile/` | 없음 | 없음 |
| e2e | 없음 | 없음 |
| 시드 스크립트 | 없음 | `scripts/seed/seed_franchise_demo.py:2600-2650`(`seed_demand_forecast`, 호출 :3069)이 12개 매장에 `POST /v1/ops/demand-forecasts`를 부릅니다 |
| pytest | `test/integration/test_dossier_case_pg.py`(:157, :274, :313, :350), `test/security/test_dossier_safe_fact_extraction.py`(모델만), `test/unit/api/test_grants_api.py:36` | `test/integration/test_internal_operations_api_pg.py:119, :260`(POST), :141(GET으로 되읽기) |
| `docs/qa/*.json` | `endpoints.json:100`, `axis-coverage.json:121`, `idor-shapes.json:156-165`, `matrix-backend.md:92` | `endpoints.json:232`, `axis-coverage.json:83`, `coverage-raw.json:153,285` |
| 계획 문서의 경로 인용 | 없음 | `docs/plans/PLAN_47_app_delivery.md:594,629`와 `PLAN_60_production_transition.md:1582`는 GET 배선을 적은 것입니다 |

#### 9.3 이 묶음만 쓰는 코드와 시험

**answers**

| 구분 | 대상 | 규모 |
|---|---|---|
| `grants.py` | 핸들러 11줄, `answer_dossier` 44줄, `GrantDossierAnswersBody` 3줄, 연쇄 고아 `SafeFactAnswerBody` 4줄 | 약 62줄(2,298줄 중) |
| 이 묶음이 아닌 것 | `attach_dossier_artifact` :2001-2059, `record_dossier_result` :2061-2112는 HEAD에서 `src`, `test`, `web`, `scripts`, `docs` 어디에서도 호출되지 않는 별도의 죽은 서비스 메서드입니다. 이 route를 지워서 생기는 고아가 아니므로 이 묶음에 넣지 않습니다. 별도 후보로 남깁니다 | 111줄 |
| 도메인 | `DossierCase.answer_facts` (`src/domain/entities/grant_dossier.py:245`)는 `answer_dossier`만 부릅니다. 시험 `test/unit/mon/test_dossier_case.py:209,218`이 직접 쓰므로 시험 전용 고아가 됩니다 | |

**함께 고치거나 지울 시험(함수 단위)**

| 시험 | 판단 |
|---|---|
| `test/integration/test_dossier_case_pg.py`(함수 5개) | `test_only_cases_with_every_fact_answered_are_research_ready`(:258), `test_research_ready_selection_stays_within_the_tenant`(:300, **보안 표시**), `test_a_cancelled_case_is_never_research_ready`(:332, **보안 표시**)는 이 route로 답변을 넣은 뒤 조사 착수 대상 선정을 단언합니다. `test_dossier_preparation_is_ref_only_cas_and_has_zero_external_effect`(:112)도 :157에서 부릅니다. 지우면 `grant_dossier_answers`에 SQL로 직접 넣는 도우미로 바꿔야 하고, 바꾸지 않고 삭제하면 보안 기준선이 2 줄어듭니다 |
| `test/security/test_dossier_safe_fact_extraction.py`(2개, 모듈 표시 보안) | `GrantDossierAnswersBody`를 import해 '원문 사실 거부' 계약을 단언합니다. 모델을 지우면 파일 전체 삭제 대상이고 보안 기준선이 파일 1개와 함수 2개 줄어듭니다 |
| `test/unit/api/test_grants_api.py:36` | `test_grant_read_routes_are_mounted_and_fail_closed`의 route 목록에서 answers 한 줄만 지웁니다 |
| `web/lib/manager-catchall-routes.test.ts:69-71,163` | answers 단언만 지웁니다 |

**demand-forecasts POST**

| 구분 | 대상 | 규모 |
|---|---|---|
| `internal_operations.py` | 핸들러 36줄, `create_demand_forecast` 45줄, `DemandForecastBody` 13줄, 연쇄 고아 `DemandSampleBody` :109-116 8줄, 연쇄 고아 `_forecast_item` :2234-2249 16줄 | 약 118줄(2,803줄 중) |
| import | `DemandForecast`, `DemandSample`(:35-36), `run_demand_forecast`(:25)는 이 파일에서 더 쓰이지 않습니다 | |
| 공유라서 지우면 안 되는 것 | `list_demand_forecasts` :829-(GET 서비스이고 `growth.py:1235`의 캠페인 기회 계산도 부릅니다), GET 핸들러 :2425- | |
| 시험 전용 고아 | `run_demand_forecast`(`src/application/use_cases/phase2_growth.py:337`)는 `test/unit/phase2/test_growth.py:327,337,341`만 부르게 됩니다 | |

**함께 고칠 시험(함수 단위)**

| 시험 | 판단 |
|---|---|
| `test/integration/test_internal_operations_api_pg.py`(307줄) | `test_internal_operations_persist_deterministic_read_models_and_proposals`(:87)의 :119-148(POST 후 GET으로 되읽기)과 `test_internal_operations_enforce_role_store_and_tenant_scope`(:251)의 :260-265(auditor의 POST 403)만 고칩니다. 두 함수 모두 보안 표시가 아닙니다. GET 되읽기는 `forecasts`에 SQL로 넣는 단계로 바꿔야 합니다 |
| `test_campaign_opportunity_api_pg.py:102`, `scripts/seed/live_e2e_seed_campaign_opportunity.py:91` | 이미 SQL로 `forecasts`를 채웁니다. 변경 없음 |

#### 9.4 함께 고칠 것

| 자리 | answers | demand-forecasts POST |
|---|---|---|
| `web/lib/api/generated.ts` | `cd web && pnpm api:generate`. 경로 1개(:94)가 빠져 `OPENAPI_PATH_COUNT` 262에서 261, 모델 `GrantDossierAnswersBody`(:431), `SafeFactAnswerBody`(:625)가 빠져 스키마 2개 감소 | 경로 `/v1/ops/demand-forecasts`(:223)는 GET이 남아 유지되고 `["get","post"]`가 `["get"]`이 됩니다. 모델 `DemandForecastBody`(:372), `DemandSampleBody`(:373)가 빠져 스키마 2개 감소. 대조 시험은 `test_openapi_types_generation.py::test_generated_types_are_byte_current` |
| BFF | `manager-catchall-routes.ts:50`, `manager-bff.ts:508,588-591,850-851`을 지웁니다. `safeAnswer`는 :590에서만 쓰입니다 | 변경 없음 |
| `test/unit/api/test_feature_gate_families.py:65` | 변경 없음. 이 항목은 경로 단위 면제이고 GET이 남기 때문에 계속 유효합니다 | 같은 이유로 변경 없음 |
| `test/harness/test_dossier_action_coverage.py:35,190-194,220-231` | `_UNSUPPORTED["answer_safe_facts"]` 등재와 '조사 단계 전제' 센서가 이 route와 짝입니다. route를 지우면 `grants.py:1389`가 계속 `answer_safe_facts`를 노출하므로 그 노출도 함께 지워야 하고, 센서 3곳을 같이 고칩니다 | 해당 없음 |
| `test/unit/api/test_grants_entitlements.py:267`, `web/lib/feature-vocab.ts:116`, `web/lib/dossier-actions.ts:158-172` | `answer_safe_facts` 노출을 지우면 같이 고칩니다 | 해당 없음 |
| `scripts/seed/seed_franchise_demo.py:2600-2650` | 해당 없음 | `seed_demand_forecast`가 404를 받으므로 SQL `INSERT INTO forecasts`로 바꿔야 합니다(같은 스크립트가 다른 표에는 SQL을 직접 씁니다) |
| `docs/qa/*.json`, `matrix-backend.md` | §9.2 표의 항목 정리 | `endpoints.json:232`, `axis-coverage.json:83`, `coverage-raw.json:153,285` 정리 |
| `TESTING.md` | 변경 없음(해당 시험 파일을 적은 줄이 없음) | `:325-326`의 `test_internal_operations_api_pg.py` 줄은 파일이 남아 변경 없음 |

#### 9.5 화면 없이도 필요한 이유와 근거

| 이유 | 근거 |
|---|---|
| answers는 `grant_dossier_answers`의 유일한 쓰기 경로입니다. 이 표를 읽는 코드가 조사 착수 대상 선정 워커(`dossier_producer.py`)와 준비실 봉투 두 곳입니다. 미답변 질문이 하나라도 있으면 사례가 조사 착수 대상이 되지 못하므로, route를 지우면 질문이 있는 사례는 영원히 조사 단계로 넘어가지 못합니다 | 쓰기 `src/infrastructure/api/grants.py:1665`, 읽기 `src/infrastructure/agents/dossier_producer.py:221,233`, `grants.py:826,1256`, 센서 `test/harness/test_dossier_action_coverage.py:220-231` |
| 화면이 이 route를 막은 이유는 쓸모가 없어서가 아니라 `safe-fact:` 참조를 만드는 생산자가 아직 없어서입니다. 생산자가 생기면 열도록 설계돼 있습니다 | `web/lib/dossier-actions.ts:158-165`, `test/harness/test_dossier_action_coverage.py:190-194`, `test/e2e/test_grant_dossier_completion.py:145,205` |
| 이 route의 요청 계약(원문 사실 거부)을 보안 시험이 지킵니다 | `test/security/test_dossier_safe_fact_extraction.py:9-50` |
| demand-forecasts POST는 `forecasts` 표의 유일한 운영 쓰기 경로입니다. `src`에서 `INSERT INTO forecasts`는 `internal_operations.py:813` 한 곳이고 나머지는 시드와 시험입니다. 이 표를 읽는 코드가 수요 예측 화면(GET), 캠페인 기회 계산, 반출 증빙 계수입니다 | 쓰기 `internal_operations.py:813`, 읽기 `internal_operations.py:839`, `src/infrastructure/api/growth.py:1235`, `src/infrastructure/governance/store.py:206-207`, `src/infrastructure/governance/return_artifact.py:87` |
| 데모 시드가 이 route를 부릅니다. 시드 스크립트가 이 입구를 쓰는 이유는 캠페인 화면이 열리려면 POS 표본으로 만든 예측이 필요해서입니다(수기 입력은 신뢰도 0.5로 고정되어 캠페인이 열리지 않음) | `scripts/seed/seed_franchise_demo.py:2600-2650` |
| 레포 안에서 이 POST를 쏘는 운영 호출처는 시드 말고 근거 없음. 운영의 예측 입력 주체가 누구인지는 레포 밖(운영자 수동 호출)에서 확인해야 합니다 | `git grep` 결과 호출처 없음 |

#### 9.6 사용자에게 물을 한 줄 요약

answers를 지우면 `grant_dossier_answers`에 쓰는 유일한 경로와 보안 시험 4개(`test_dossier_case_pg.py` 2개, `test_dossier_safe_fact_extraction.py` 2개)가 사라지고 조사 착수 대상 선정이 영원히 비어, 안전 사실 생산자를 만들기 전에는 지우지 않기를 권합니다. demand-forecasts POST를 지우면 `forecasts` 표에 값을 넣는 유일한 운영 경로가 사라져 수요 예측 화면, 캠페인 기회 계산이 빈 입력을 읽게 되고 데모 시드가 404를 받으므로 지우지 않기를 권합니다.

### 묶음 10. BFF 고아 `/v1/growth/customer-segments`·`campaigns*` (route 5개)

권고: **일부 제거**. 읽기 3개(`GET customer-segments`, `GET campaigns`, `GET campaigns/{id}/dispatch-preview`)는 제거 가능하고, 쓰기·읽기 한 쌍(`POST .../manual-result-attestations`, `GET .../observations`)은 유지를 권합니다. 위험 수준: `customer-segments`·`campaigns` GET은 **낮음**, `dispatch-preview`는 **중간**, 한 쌍은 **높음**.

이 묶음의 BFF는 대부분 있습니다. 화면이 호출하지 않을 뿐입니다. 웹 화면 `CampaignPlanForm.tsx:112,124`는 같은 BFF 경로의 POST(세그먼트 만들기, 캠페인 초안 만들기)만 부르므로, 이 묶음의 route는 같은 경로의 다른 method이거나 같은 계열의 다른 경로입니다.

#### 10.1 route와 HEAD 기준 정의 위치

모두 `src/infrastructure/api/growth.py`(2,657줄)입니다. 줄 번호는 목록 §5와 같습니다.

| # | route | 핸들러 | 서비스 메서드(`PostgresGrowthService`) | 요청·응답 모델 |
|---|---|---|---|---|
| 1 | GET /v1/growth/customer-segments | :2478-2486 | `list_customer_segments` :1046-1060 | 없음 |
| 2 | GET /v1/growth/campaigns | :2506-2514 | `list_campaigns` :1125-1137 | 없음 |
| 3 | GET /v1/growth/campaigns/{campaign_id}/dispatch-preview | :2516-2524 | `campaign_dispatch_preview` :1139-1210 | 없음 |
| 4 | POST /v1/growth/campaigns/{campaign_id}/manual-result-attestations | :2561-2576 | `attest_manual_campaign_result` :1847-1979 | `ManualCampaignResultBody` :378-424, `ManualCampaignResultDTO` :427-451 |
| 5 | GET /v1/growth/campaigns/{campaign_id}/observations | :2578-2588 | `campaign_observations` :1981-2003 | `CampaignObservationListDTO` :477-487, `CampaignObservationDTO` :454-476 |

같은 경로의 `POST /v1/growth/customer-segments`(:2463), `POST /v1/growth/campaigns`(:2488)는 웹이 호출하는 CALLED route이므로 이 묶음이 아닙니다. 경로 `/v1/growth/customer-segments`와 `/v1/growth/campaigns`는 POST가 남아 경로 자체는 유지됩니다.

#### 10.2 호출처 재검색 결과 (HEAD)

| 영역 | 결과 | 근거 |
|---|---|---|
| 웹 화면 | 5개 모두 없음. 화면은 `POST /api/growth/customer-segments`, `POST /api/growth/campaigns`, `POST /api/growth/campaign-opportunities/{id}/plans`만 순서대로 부릅니다 | `web/components/CampaignPlanForm.tsx:112,124,149`, `web/components/CampaignPlanForm.test.tsx:128-130` |
| BFF | 5개 모두 구현되어 있으나 호출하는 화면이 없습니다. 1번은 `web/app/api/growth/customer-segments/route.ts`의 GET 분기, 2번은 `web/app/api/growth/campaigns/route.ts`의 GET 분기, 3번은 `web/app/api/growth/campaigns/[campaignId]/dispatch-preview/route.ts`, 4·5번은 `web/app/api/growth/campaigns/[campaignId]/[action]/route.ts`가 허용 목록 `web/lib/manager-catchall-routes.ts:144-162`로 연결합니다 | `git ls-files -z web/app/api` |
| `archive/mobile/` | 없음 | 토큰 색인 검색 |
| e2e | 없음. `e2e/qa/api/01-idor.spec.ts:166-`의 `POST-GROWTH-CAMPAIGN-Z-01`은 `POST /v1/growth/campaigns`(이 묶음 밖)입니다 | 직접 확인 |
| 시드 스크립트 | 없음 | `git grep` |
| pytest | 아래 §10.3 표 | `testrefs`, `testmap` |
| `docs/qa/*.json` | 1번과 2번은 `endpoints.json`, `axis-coverage.json`, `idor-shapes.json`, `matrix-backend.md`에 있고(2번은 `report-20260824.md`에도), 3번과 5번은 `endpoints.json`, `coverage-raw.json`, 4번은 `endpoints.json`, `coverage-raw.json`, `axis-coverage.json`, `idor-shapes.json`, `matrix-backend.md` | `qacount.py` |
| 계획·진단 문서 | `docs/audits/diagnosis_20260827_원본/04_spec_gap.md:113`(GRO-03을 '설계대로 preview까지만 구현됨'으로 평가), `01_capability.md:117`(API 있음, 화면 연결 언급 없음). 계획서에서 BFF를 쓰겠다는 언급은 찾지 못했습니다 | `git grep` |

#### 10.3 이 묶음만 쓰는 코드와 시험

| 구분 | 대상 | 규모 |
|---|---|---|
| 핸들러 | 5개 | 54줄 |
| 서비스 메서드 | `list_customer_segments` 15줄, `list_campaigns` 13줄, `campaign_dispatch_preview` 72줄, `attest_manual_campaign_result` 133줄, `campaign_observations` 23줄 | 256줄 |
| 연쇄 고아(도우미) | `_manual_campaign_result_item` :2243-2262, `_campaign_observation_item` :2265-2283 | 39줄 |
| 시험 전용 고아(모델) | `ManualCampaignResultBody` 47줄, `ManualCampaignResultDTO` 25줄, `CampaignObservationListDTO` 11줄, `CampaignObservationDTO` 23줄 | 106줄 |
| 합계(`growth.py` 2,657줄 중) | | 약 455줄 |
| 읽기 3개만 지울 때 | 핸들러 27줄, 서비스 100줄(`list_customer_segments` 15, `list_campaigns` 13, `campaign_dispatch_preview` 72) | 127줄 |

**지우면 안 되는 것(다른 route와 공유)**: `_segment_item` :2195, `_campaign_item` :2207은 `POST` 쪽 서비스(`create_customer_segment` :1044, `create_campaign` :1121)가 씁니다. `campaign_dispatch_preview`가 쓰는 `_active_customer_rows`, `_customer_from_row`, `build_customer_segment`는 캠페인 기회 계산이 쓰므로 남습니다. 표 `customer_segments`, `campaigns`, `manual_campaign_result_attestations`, `campaign_observations`와 마이그레이션 `0061_f10_campaign_opportunities.sql`도 남습니다.

**함께 고치거나 지울 시험(함수 단위)**

| 시험 | 판단 |
|---|---|
| `test/integration/test_growth_api_pg.py::test_growth_drafts_are_durable_and_never_publish_or_send`(:95-328) | :221-253의 `dispatch-preview` 2회(동의 철회 전후), `GET campaigns`, `GET customer-segments` 단계 4곳을 지웁니다. 이 함수는 보안 표시가 아닙니다. 동의를 철회하면 후보가 0이 되는 단언(:240-244)은 이 route가 유일한 검증이므로, 지울 때 대체 시험을 둘지 정해야 합니다 |
| `test/integration/test_campaign_opportunity_api_pg.py::test_campaign_preview_manual_result_loop_rechecks_consent`(:202-329) | 맨 끝 :302-329(수기 결과 POST 2회와 관찰 GET)만 지웁니다. 같은 함수의 앞부분(기회 계획 동의 재확인)은 남깁니다. 보안 표시 아님 |
| `test/unit/api/test_campaign_opportunity_api.py`(2개) | `test_f10_router_methods_are_bounded_to_read_preview_and_manual_result`(:18)는 4번과 5번 route를 등식으로 단언하고, `test_manual_result_contract_never_renames_observed_sales_as_incremental`(:23)은 4개 모델을 import합니다. 한 쌍을 지우면 파일 전체 삭제 대상입니다. 보안 표시 아님 |
| `test/security/test_campaign_direct_dispatch_forbidden.py`(2개, 모듈 표시 보안) | `test_f10_exposes_preview_and_manual_routes_but_no_effect_route`(:39-)의 허용 경로 3줄(`manual-result-attestations`, `observations`, `dispatch-preview`)만 지웁니다. 금지 경로 5개 단언은 그대로 둡니다. `test_f10_schema_is_force_rls_append_only_and_non_causal`(:20)은 마이그레이션 파일만 읽으므로 변경 없음. 보안 함수 개수 변동 없음 |
| `test/e2e/test_plan40_local_feature_loops.py::test_f10_opportunity_and_manual_observation_never_claim_causal_delivery`(:745-830) | 한 쌍을 지우면 :761-825의 모델 3개 사용 단락이 깨져 모델을 쓰는 부분을 지웁니다. 보안 표시 아님 |
| `test/unit/api/test_plan40_feature_flags.py:74-77` | 한 쌍을 지울 때 `manual-result-attestations`, `observations` 두 매핑 항목을 지웁니다 |
| `test/unit/api/test_feature_gate_families.py:50` | `dispatch-preview`를 지우면 이 항목(면제 등재)을 지워야 합니다. 안 지우면 '없는 경로가 등재됨' 시험이 실패합니다. 같은 파일의 `:49`(`/v1/growth/campaigns`), `:51`(`/v1/growth/customer-segments`)은 POST가 남아 유지합니다 |
| `web/lib/manager-catchall-routes.test.ts:143-157,169-170` | 한 쌍을 지우면 '캠페인(campaign) 경로' 블록과 '공허한 통과 방지' 목록의 두 줄을 지웁니다 |

#### 10.4 함께 고칠 것

| 자리 | 내용 |
|---|---|
| `web/lib/api/generated.ts` | `cd web && pnpm api:generate`. 읽기 3개만 지우면 :106 경로가 빠져 `OPENAPI_PATH_COUNT` 262에서 261이고 :105, :109는 `["get","post"]`가 `["post"]`가 됩니다. 한 쌍까지 지우면 경로 3개(:106-108)가 빠져 259이고 모델 4개(`CampaignObservationDTO` :312, `CampaignObservationListDTO` :313, `ManualCampaignResultBody` :519, `ManualCampaignResultDTO` :520)가 빠져 스키마 446에서 442입니다. 대조 시험은 `test_openapi_types_generation.py::test_generated_types_are_byte_current` |
| BFF 파일 | `customer-segments/route.ts`의 GET 분기, `campaigns/route.ts`의 GET 분기를 지웁니다. `campaigns/[campaignId]/dispatch-preview/route.ts` 파일은 통째로 지웁니다. 한 쌍까지 지우면 `campaigns/[campaignId]/[action]/route.ts` 파일, `manager-catchall-routes.ts:144-162`(`campaignGetTarget`, `campaignPostTarget`), `manager-bff.ts:531`과 `:1022-1027`(`campaign-manual-result` 종류와 검사기)을 지웁니다. `dispatch-preview/route.ts`는 웹 묶음(`dc-c` §3, DEL-0)과 겹치므로 어느 한쪽에서만 지웁니다 |
| `api/feature_flags.py:54-56,176-178` | 한 쌍을 지우면 `_CAMPAIGN_RESULT_RE`와 이를 쓰는 조건이 쓸모없어집니다. 남겨도 시험은 깨지지 않습니다. 지울 때 `test_plan40_feature_flags.py:74-77`을 함께 고칩니다 |
| 보안 기준선 `test/harness/test_security_gate_scope.py` | 변경 없음. 지우는 시험 중 보안 표시 함수가 없고 `test_campaign_direct_dispatch_forbidden.py`는 함수가 그대로 남습니다 |
| `test/harness/test_write_envelope_parity.py:96,282-283` | 변경 없음. 경로 `/v1/growth/campaigns$`는 POST 기준이고, :282-283은 4번 route 경로를 예로 든 설명 글입니다 |
| `docs/qa/*.json`, `matrix-backend.md`, `report-20260824.md` | §10.2 표의 항목 정리 |
| `TESTING.md` | :325의 PLAN_12~17 행은 시험 파일이 남아 변경 없음 |

#### 10.5 화면 없이도 필요한 이유와 근거

| 이유 | 근거 |
|---|---|
| 4번과 5번은 한 쌍입니다. `attest_manual_campaign_result`가 `manual_campaign_result_attestations`와 `campaign_observations`의 유일한 쓰기 경로이고, `campaign_observations`의 유일한 읽기 경로가 5번입니다. 한 쪽만 지우면 쓰기만 있거나 읽기만 있는 route가 남고, 둘 다 지우면 두 표가 쓰는 코드도 읽는 코드도 없는 죽은 표가 됩니다 | 쓰기 `src/infrastructure/api/growth.py:1918,1951`, 읽기 `growth.py:1998` |
| 점주가 직접 입력하는 수기 결과를 받는 입구입니다. 인과 주장 금지, 증빙 참조, 멱등 재전송 같은 계약을 시험이 지킵니다. BFF는 이 route를 위해 요청 검증기까지 만들어 두었으므로 화면을 붙일 의도가 남아 있습니다 | `web/lib/manager-bff.ts:1022-1027`, `test/integration/test_campaign_opportunity_api_pg.py:302-329`, `test/unit/api/test_campaign_opportunity_api.py:23-` |
| 이 표들이 `FORCE ROW LEVEL SECURITY`와 추가 전용으로 설계되었다는 보안 시험이 있습니다 | `test/security/test_campaign_direct_dispatch_forbidden.py:20-36` |
| `dispatch-preview`는 동의·철회·빈도 제한을 반영한 '미발송 미리보기'로, 후보 수를 돌려주는 읽기 전용입니다. 외부 호출처, 운영자 수동 호출의 근거는 찾지 못했습니다. 다만 동의 철회 후 후보가 0이 된다는 점을 HTTP로 확인하는 유일한 시험이 있습니다 | `test/integration/test_growth_api_pg.py:221-244` |
| `GET customer-segments`, `GET campaigns`: 화면 없이 필요한 이유는 근거 없음. 시험의 되읽기 단언(`test_growth_api_pg.py:229-253`)만 호출합니다. 다만 `CampaignPlanForm`이 매번 새 세그먼트와 초안을 만드는 구조(`CampaignPlanForm.tsx:107-142`)라서, 나중에 기존 항목을 재사용하는 화면을 만들 때 이 목록이 필요해질 수 있습니다 | `web/components/CampaignPlanForm.tsx:107-142` |

#### 10.6 사용자에게 물을 한 줄 요약

읽기 3개(`customer-segments` GET, `campaigns` GET, `dispatch-preview`)를 지우면 약 127줄과 BFF 파일 1개가 사라지고 동의 철회 후 후보 0 확인 단계 1곳을 대체해야 하며, 수기 결과 입력과 관찰 조회 한 쌍을 지우면 점주가 직접 쓴 캠페인 결과를 저장하고 읽는 입구 약 330줄과 모델 4개, 추가 전용 표 2개의 유일한 쓰기 경로가 함께 없어지므로 이 한 쌍은 유지를 권합니다.

### 묶음 11. BFF 고아 `/v1/customer-cases/{id}/customer-response`, `/v1/incidents/{id}/facts·take-over·steps/{code}/complete` (route 4개)

권고: **4개 모두 유지**. 위험 수준: `customer-response` **높음**, 나머지 3개 **중간**. 4개 모두 백엔드, BFF 허용목록, 본문 검증이 완성되어 있고, 화면이 없는 이유를 `test/harness/test_case_action_callers.py`가 '아직 열 수 없는 전제 조건'으로 이유와 함께 등재했습니다. 이 등재는 포기가 아니라 대기 상태입니다. 화면 계획을 접기로 소유자가 결정할 때만 제거합니다.

#### 11.1 route와 HEAD 기준 정의 위치

| # | route | 핸들러 | 서비스 메서드 | 요청 모델 | 화면이 없는 이유(센서 등재문) |
|---|---|---|---|---|---|
| 1 | POST /v1/customer-cases/{case_id}/customer-response | `src/infrastructure/api/customer_cases.py`:1098-1116 | `PostgresCustomerCaseService.reopen` :861-904 | `ReopenBody` :189-205 | 고객 재연락은 인입이므로 화면이 대신 만들지 않고 커넥터가 생길 때 함께 연다 |
| 2 | POST /v1/incidents/{incident_id}/facts | `src/infrastructure/api/incidents.py`:1087-1099 | `PostgresIncidentService.add_fact` :707-737 | `FactBody` :127-136 | 누가 무엇을 확인했는지 고를 구성원 명부가 화면에 없다 |
| 3 | POST /v1/incidents/{incident_id}/steps/{step_code}/complete | `incidents.py`:1134-1154 | `complete_step` :771-807 | `RunbookStepBody` :145-149 | 검토된 런북이 없으면 도메인이 409로 막는다 |
| 4 | POST /v1/incidents/{incident_id}/take-over | `incidents.py`:1204-1216 | `take_over` :882-914 | `TakeoverBody` :167-171 | 인계 대상 사람 목록이 없다 |

근거: `test/harness/test_case_action_callers.py:11-22,70-96`. 같은 계열의 `acknowledge`, `manual-attestations`, `reopen`(사고)과 `drafts`, `fact-requests`, `fact-responses`, `manual-publish-attestations`, `resolve`(문의)는 화면이 부르는 CALLED route이므로 이 묶음이 아닙니다. `incidents.py`에도 `ReopenBody` :160-164가 따로 있는데 이것은 CALLED인 사고 재개가 쓰므로 지우지 않습니다.

#### 11.2 호출처 재검색 결과 (HEAD)

| 영역 | 결과 | 근거 |
|---|---|---|
| 웹 화면 | 4개 모두 없음. 화면이 만드는 URL은 사고 `acknowledge`, `manual-attestations`, `reopen`, 문의 `drafts`, `fact-requests`, `fact-responses`, `manual-publish-attestations`, `resolve`뿐입니다 | `web/components/IncidentCloseForm.tsx:115,135,179`, `CustomerReplyForm.tsx:139,158,284`, `CustomerFactCheck.tsx:116,143` |
| BFF | 4개 모두 허용목록에 있습니다. 사고 3개는 `web/lib/manager-catchall-routes.ts:114-139`(`INCIDENT_ACTIONS`의 `facts`, `take-over`와 `steps/{code}/complete` 분기), 문의는 `web/app/api/customer-cases/[caseId]/[action]/route.ts:15`(`'customer-response': 'customer-reopen'`). 본문 검증기는 `web/lib/manager-bff.ts:930`(`customer-reopen`), `:983-994`(`incident-fact`, `incident-takeover`, `incident-step`) | `git grep` |
| `archive/mobile/` | 없음. 모바일이 부르는 사고 경로는 `POST /v1/incidents`뿐입니다(`archive/mobile/app/index.tsx:815`) | `git grep` |
| e2e | 없음 | `git grep` |
| 시드 스크립트 | 없음 | `git grep` |
| pytest | 경로 존재 확인: `test/unit/api/test_incidents_api.py:39,42,46`, `test/unit/api/test_customer_cases_api.py:38`. HTTP 호출: `test/integration/test_customer_case_api_pg.py:183-228`(재오픈), `test/integration/test_incident_pg.py:140-153`(단계 기록, 409 단언). `facts`와 `take-over`를 HTTP로 부르는 시험은 없습니다 | `testrefs`, `testmap` |
| `docs/qa/*.json` | 4개 모두 `endpoints.json`, `coverage-raw.json`, `axis-coverage.json`에 있고, `customer-response`는 `idor-shapes.json:55`, `matrix-backend.md`에도 있습니다 | `qacount.py` |

#### 11.3 이 묶음만 쓰는 코드와 시험

| 구분 | 대상 | 규모 |
|---|---|---|
| `customer_cases.py`(1,146줄) | 핸들러 19줄, `reopen` 44줄, `ReopenBody` 17줄 | 80줄 |
| `incidents.py`(1,263줄) | 핸들러 3개 47줄, `add_fact` 31줄, `complete_step` 37줄, `take_over` 33줄, `FactBody` 10줄, `RunbookStepBody` 5줄, `TakeoverBody` 5줄 | 168줄 |
| 도메인(시험 없는 고아) | `add_incident_fact`(`src/domain/entities/incident.py`:384-409)는 `add_fact`만 부르고 시험 호출처가 0건입니다 | 26줄 |
| 도메인·응용(시험 전용 고아) | `take_over_incident`(`incident.py:468`, 시험 `test_incident_state.py:106`, `test_plan40_local_feature_loops.py:711`), `attest_runbook_step`(`incident.py:437`, 시험 `test_runbook_policy.py:52-95`), `record_customer_response`(`src/application/use_cases/customer_cases.py:398`, 시험 `test_customer_case.py:453,491`, `test_plan40_local_feature_loops.py:639`) | |
| 합계 | | 약 274줄 |

**지우면 안 되는 것(공유)**: `IncidentMutationDTO`와 `CustomerCaseMutationDTO`, `_scope`, `_expected`, `_stored`, `_incident_case_projection`, `_manager_projection`은 CALLED route도 씁니다.

**함께 고치거나 지울 시험(함수 단위)**

| 시험 | 판단 |
|---|---|
| `test/harness/test_case_action_callers.py`(함수 6개, 보안 표시 아님) | 사고 표(:70-80)에서 `not_yet`의 `facts`, `take-over`, `steps`와 `extra=("steps",)`를 지우고, 문의 표(:95)에서 `customer-response`를 지웁니다. 사고 허용목록이 6개에서 3개로 줄어 `Surface.min_declared`의 기본값 5(:62)를 사고 표에서 3으로 낮춰야 `test_the_allowlists_have_no_action_we_forgot_to_classify`가 통과합니다. 머리말(:11-22)의 이유 설명도 고칩니다 |
| `test/unit/api/test_incidents_api.py:39,42,46` | 경로 단언 3줄을 지웁니다 |
| `test/unit/api/test_customer_cases_api.py:38` | 경로 단언 1줄을 지웁니다 |
| `test/integration/test_incident_pg.py::test_manual_incident_loop_is_durable_human_first_and_external_effect_free`(:91-220) | :140-152의 단계 기록 단계(409 `reviewed_runbook_required` 단언)를 지웁니다. 이 규칙은 도메인 시험 `test/unit/incident/test_runbook_policy.py`가 따로 지킵니다. 보안 표시 아님 |
| `test/integration/test_customer_case_api_pg.py::test_manual_customer_case_full_loop_is_durable_and_has_no_external_effect`(:82-236) | :183-228의 재오픈 단계와 이에 딸린 단언(`customer_case_quarantine_refs == 2` :211, `manager_cases.lifecycle == 'assessing'` :215)을 지웁니다. 금지 경로 404 확인 반복문(:229-)은 남깁니다. 보안 표시 아님 |
| `web/lib/manager-catchall-routes.test.ts:127-141` | 사고 `절차 완료는 세그먼트 모양을 지킨다` 블록을 지웁니다 |

#### 11.4 함께 고칠 것

| 자리 | 내용 |
|---|---|
| `web/lib/api/generated.ts` | `cd web && pnpm api:generate`. 경로 4개(:48, :128, :131, :132)가 빠져 `OPENAPI_PATH_COUNT` 262에서 258이고 모델 `FactBody`(:421), `RunbookStepBody`(:621), `TakeoverBody`(:680), `src__infrastructure__api__customer_cases__ReopenBody`(:721)가 빠져 스키마 4개 감소입니다. 같은 이름 충돌이 사라져 `src__infrastructure__api__incidents__ReopenBody`(:722)의 이름이 `ReopenBody`로 바뀌지만, 이 이름을 쓰는 코드는 없습니다. 대조 시험은 `test_openapi_types_generation.py::test_generated_types_are_byte_current` |
| BFF | `manager-catchall-routes.ts:116,118`(`facts`, `take-over`)와 :133-139(steps 분기), `web/app/api/customer-cases/[caseId]/[action]/route.ts:15`, `manager-bff.ts:513`(`customer-reopen`), `:529-530`(`incident-fact`, `incident-takeover`, `incident-step`), `:930`, `:983-994`를 지웁니다 |
| 웹 설명 주석 | `web/lib/incident-closure.ts:3-30`, `web/lib/customer-reply.ts:7`의 설명이 지운 route를 언급하므로 문구를 고칩니다. `incident-closure.ts`의 `runbookBlocker`(런북 없음 안내)는 별도 화면 코드이므로 지우지 않습니다 |
| 보안 기준선 `test/harness/test_security_gate_scope.py` | 변경 없음. 지우는 시험 중 보안 표시 함수가 없습니다 |
| `docs/qa/*.json`, `matrix-backend.md` | §11.2 표의 항목 정리 |
| `TESTING.md`, `docs/plans` | 이 route 경로를 인용한 줄을 찾지 못했습니다 |

#### 11.5 화면 없이도 필요한 이유와 근거

| 이유 | 근거 |
|---|---|
| 4개 모두 '아직 부를 수 없는 전제'가 따로 있습니다. 이 전제가 갖춰지면 화면이 붙도록 센서가 짜여 있고, 화면이 생기는 순간 등재를 지우도록 설계되었습니다 | `test/harness/test_case_action_callers.py:11-22,184-195` |
| `customer-response`는 해결된 문의를 고객의 재연락으로 다시 여는 유일한 HTTP 입구입니다. 격리 참조 저장과 매니저 케이스 `assessing` 전이를 함께 수행합니다. 화면이 대신 만들지 않는다는 원칙(고객의 말을 점주가 지어내지 않음) 때문에 커넥터를 기다립니다. 외부 커넥터가 호출할 입구로 설계된 근거는 있으나 커넥터 호출처는 근거 없음 | `src/infrastructure/api/customer_cases.py:861-904`, `test/harness/test_case_action_callers.py:91-96`, `test/integration/test_customer_case_api_pg.py:183-228` |
| `steps/{code}/complete`는 검토된 런북이 생기면 열립니다. 런북 조회 route(묶음 5의 `GET /v1/runbooks/...`)가 같은 전제에 속합니다. 현재는 항상 409이며 화면을 만들면 틀린 안내가 나갈 수 있어 의도적으로 닫혀 있습니다 | `web/lib/incident-closure.ts:13-26`, `test/integration/test_incident_pg.py:140-153` |
| `facts`, `take-over`는 구성원 명부 화면이 생기면 열립니다. `take-over`는 매니저 케이스의 `needs_takeover` 전이를 일으킵니다 | `incidents.py:882-914`, `test/harness/test_case_action_callers.py:70-76` |
| 운영자 수동 호출, 시드, 보안 시험의 근거는 없음 | `git grep` 결과 호출처 없음 |

#### 11.6 사용자에게 물을 한 줄 요약

이 4개를 지우면 사고 사실 추가, 담당 인계, 런북 단계 기록, 고객 재연락으로 문의 재오픈 기능 약 274줄과 BFF 허용 항목 4개, 시험 줄 약 80줄이 사라지고 이를 연결할 화면 계획(구성원 명부, 런북, 고객 커넥터)을 접는 결정이 되므로, 해당 전제가 이미 폐기된 경우에만 지우기를 권합니다.

### 묶음 12. BFF 고아 근무표·결원·운영 템플릿·알림 미리보기·결제수단 (route 9개)

권고: **대부분 유지, 일부 조건부 제거**. 9개 route의 사정이 모두 달라서 route별로 판단합니다. 위험 수준과 권고는 다음 표와 같습니다.

| # | route | 위험 | 권고 | 핵심 이유 |
|---|---|---|---|---|
| 1 | GET /v1/schedules/drafts/{draft_id} | 낮음 | 제거 가능 | 시험 2곳만 호출합니다 |
| 2 | GET /v1/vacancies | 중간 | 유지 | 보안 표시 시험 1개가 매장 격리를 이 route로 단언합니다 |
| 3 | GET /v1/vacancies/{vacancy_id} | 중간 | 조건부 제거 | 공정성 감사 단언 1곳을 다른 route로 옮겨야 합니다 |
| 4 | POST /v1/vacancies/detect | 높음 | 유지 | 결원 표 `schedule_vacancies`의 유일한 쓰기 경로입니다 |
| 5 | POST /v1/vacancies/{vacancy_id}/contact-preparations | 높음 | 유지 | PLAN68 K09가 2026-10-06에 인수한 기능이고 보안 시험 7개가 있습니다 |
| 6 | POST /v1/operations/templates | 중간 | 유지(시험 도우미를 바꾼 뒤 제거 검토) | 시험 파일 13개, e2e 3개가 템플릿 생성 도우미로 씁니다 |
| 7 | GET /v1/operations/templates/{kind}/versions | 낮음 | 조건부 제거 | 시험 도우미 1곳만 호출합니다 |
| 8 | POST /v1/operations/sessions/{id}/notification-previews | 중간 | 유지 | 세션 상세가 이 route가 쓴 표를 읽습니다 |
| 9 | POST /v1/billing/payment-methods | 높음 | 유지 | 결제수단 교체와 해지 후 복구의 유일한 경로입니다 |

#### 12.1 route와 HEAD 기준 정의 위치

| # | 핸들러 | 서비스 메서드 | 요청·응답 모델 |
|---|---|---|---|
| 1 | `src/infrastructure/api/schedules.py`:4739-4745 | `PostgresScheduleService.draft_detail` :2294-2335 | `ScheduleDraftEnvelopeDTO` :298-299 |
| 2 | `schedules.py`:4761-4777 | `vacancies` :2659-2753(4번이 같은 메서드를 부름) | `VacancyEnvelopeDTO` :335-336 |
| 3 | `schedules.py`:4787-4793 | `vacancy_detail` :3875-3976 | `VacancyDetailEnvelopeDTO` :436-437, `VacancyDetailDTO` :417-433, `VacancyCandidateSnapshotDTO` :388-393, `VacancyCandidateDTO` :378-385, `CandidateEvidenceDTO` :371-375 |
| 4 | `schedules.py`:4779-4785 | `detect_vacancies` :2536-2657 | `DetectVacanciesBody` :739-752 |
| 5 | `schedules.py`:4924-4937 | `prepare_vacancy_contact` :3324-3387 | `VacancyContactPreparationBody` :825-853, `VacancyContactPreparationDTO` :856-866 |
| 6 | `src/infrastructure/api/operation_sessions.py`:2418-2429 | `PostgresOperationSessionService.create_template` :726-813 | `TemplateCreateBody` :147-158, `TemplateItemBody` :135-144 |
| 7 | `operation_sessions.py`:2431-2447 | `template_versions` :815-873 | `OperationTemplateVersionsFeatureEnvelopeDTO` :468-469 |
| 8 | `operation_sessions.py`:2549-2568 | `create_notification_preview` :2215-2342 | `NotificationPreviewBody` :275-288, `OperationNotificationPreviewFeatureEnvelopeDTO` :512-513 |
| 9 | `src/infrastructure/api/onboarding.py`:1902-1912 | `PostgresOnboardingService.register_payment_method` :1477-1523 | `PaymentMethodBody` :259-262, `PaymentMethodDTO` :265-274 |

#### 12.2 호출처 재검색 결과 (HEAD)

| 영역 | 결과 | 근거 |
|---|---|---|
| 웹 화면 | 9개 모두 없음. 화면은 근무표 `me`, `confirmations/me`, `cycles/*`, `drafts/{id}/approval-request`, 결원 `{id}/me`, `coordination`, `fairness-reviews`, 점검 세션 `sessions*`, `declarations/effective`, `assignable-members`, 결제 `subscriptions*`만 부릅니다 | `web/components/ScheduleAuthoring.tsx`, `StaffAvailabilityReply.tsx`, `VacancyCoordination.tsx`, `VacancyFairnessReview.tsx`, `InspectionSession*.tsx`, `BillingPanel.tsx`, `TossBillingReturn.tsx` |
| BFF | 9개 모두 허용되어 있으나 호출 화면이 없습니다: `web/app/api/schedules/[[...operation]]/route.ts:22-24`(`drafts` GET), `web/app/api/vacancies/[[...operation]]/route.ts`(목록 :11-16, 상세 마지막 분기, `detect` :43, `contact-preparations` :51-57), `web/lib/operation-routes.ts:44-48`(versions), `:67-68`(templates), `:105-108`(notification-previews), `web/lib/onboarding-routes.ts:44`(payment-methods) | `git grep` |
| `archive/mobile/` | 이 9개는 없음. 모바일은 `/v1/vacancies/{id}/responses·withdrawals·objections/me`만 부릅니다 | `archive/mobile/lib/staff-actions.ts:155-236` |
| e2e | 6번(`POST /v1/operations/templates`)을 시드로 부릅니다: `e2e/live/tests/07-operations-and-tasks.spec.ts:57`, `e2e/live/tests/09-checklist-and-inventory.spec.ts:97`, `e2e/demo/rehearsal/relay.spec.ts:336`. 나머지는 없음 | `git grep` |
| 시드 스크립트 | 없음 | `git grep` |
| pytest | 아래 §12.3 표 | `testrefs`, `testmap` |
| `docs/qa/*.json` | 5번만 없고 나머지 8개는 `endpoints.json`에 있으며 4번, 6번, 8번, 9번은 `axis-coverage.json`에도 있습니다 | `qacount.py` |
| 계획 문서 | `docs/plans/PLAN_61_workflow_engine.md:1671`(8.1: 저작 화면이 `POST /v1/operations/templates`를 부른다, 미완료), `docs/release/plan68/k09-contact-preparation-20261006-macmini.md:9`(5번 인수 기록) | `git grep` |

#### 12.3 이 묶음만 쓰는 코드와 시험

| # | 코드 규모(해당 파일 기준) | 함께 지울 시험 |
|---|---|---|
| 1 | 51줄(핸들러 7, `draft_detail` 42, DTO 2) | `test/integration/test_schedule_api_pg.py:737-739`(`test_employee_availability_invalidates_old_draft_and_prepares_exact_fail_closed_saga`의 `input_stale` 단언 3줄), `test/integration/test_schedule_vacancy_draft_binding_pg.py:93`(`test_withdrawal_makes_the_old_adjusted_draft_stale_and_blocks_a_fresh_assignment`의 이전 초안 되읽기). 둘 다 보안 표시 아님. 대체: 같은 값을 SQL로 읽습니다 |
| 2 | 17줄(핸들러만. `vacancies` 서비스는 4번이 씀) | `test_schedule_api_pg.py:1434-1445`(`_board` 도우미, 보안 표시 `test_the_vacancy_board_never_mixes_the_two_stores` :1447가 사용), `test/integration/test_schedule_self_pg.py:221-228`(직원에게 닫혀 있는지 확인하는 403 반복), `test/unit/api/test_schedule_api.py:37`(응답 스키마 단언) |
| 3 | 147줄(핸들러 7, `vacancy_detail` 102, DTO 5개 38) | `test_schedule_api_pg.py:968,1052-1058`(비보안 함수 `test_vacancy_detection_uses_only_confirmed_absence_and_never_contacts` :772-1077 안). :1055-1058은 `candidate_snapshot.fairness_audit.response_penalty_applied is False`를 이 route로만 단언하므로 대체 단언이 필요합니다 |
| 4 | 143줄(핸들러 7, `detect_vacancies` 122, `DetectVacanciesBody` 14). `vacancies`(95줄), `_vacancy_from_row`(36줄)가 연쇄 고아 | `test_schedule_api_pg.py:877,1066,1373,1422`(보안 표시 `test_another_stores_employee_is_never_offered_this_stores_vacancy` :1357 포함), `test/integration/test_schedule_artifact_privacy_pg.py:36`(서비스 직접 호출) |
| 5 | 118줄(핸들러 14, `prepare_vacancy_contact` 64, Body 29, DTO 11) | `test/integration/test_manager_contact_preparation_api_pg.py`(7개, **모듈 표시 보안**), `test/unit/api/test_schedule_api.py:51` |
| 6 | 143줄(핸들러 12, `create_template` 88, `TemplateCreateBody` 12, `TemplateItemBody` 10, `_template_envelope` 21) | 시험 파일 13개: `test_operation_session_pg.py`(3곳), `test_operation_session_list_pg.py`(3곳), `test_operation_session_legacy_order_pg.py`(2곳), `test_operation_session_http_pg.py`, `test_operation_session_assignees_pg.py`, `test_operation_session_reassign_lifecycle_pg.py`, `test_operation_evidence_retention_pg.py`, `test_hq_work_plan_authoring_pg.py`, `test/unit/api/test_operation_sessions_api.py`(2곳), `test/security/test_operation_evidence_scope.py`(**보안**, `TemplateCreateBody` 직접 사용), `test/harness/test_bff_backend_path_parity.py:239`, `test/harness/test_write_envelope_parity.py:69`, `test/harness/test_operation_authoring_surface_gap.py:100-110` |
| 7 | 92줄(핸들러 17, `template_versions` 59, `_template_from_rows` 16) | `test_operation_session_list_pg.py:472`(`_versions` 도우미), `web/lib/operation-routes.test.ts` |
| 8 | 164줄(핸들러 20, `create_notification_preview` 128, Body 14, DTO 2) | `test/integration/test_operation_session_pg.py:107-274`의 `test_f02_template_evidence_preview_and_normal_close_loop`(:187-211 미리보기 단계), `test/unit/api/test_operation_sessions_api.py:33,63`, `web/lib/operation-routes.test.ts:61-62` |
| 9 | 70줄(핸들러 11, `register_payment_method` 47, Body 4, `_payment_method_dto` 8) | `test/integration/test_billing_methods_pg.py`(16개 중 11곳이 `_register_method` 도우미 사용, 비보안), `test/integration/test_paid_feature_enforcement_pg.py:192`(`test_same_jwt_cancellation_blocks_direct_reads_writes_and_replay_without_erasing_data`), `test/unit/api/test_billing_cancellation_serialization.py:45` |

**이 묶음과 무관한 기존 고아(별도 후보)**: `PostgresOperationSessionService._load_template`(`operation_sessions.py`:643-669, 27줄)와 `PostgresWorkspaceProvisioningService._backfill_membership`(`onboarding.py`:1642-1649, 8줄)는 HEAD에서 호출처가 0건입니다. 이 묶음의 route를 지워서 생긴 고아가 아니므로 포함하지 않습니다.

**지우면 안 되는 것(공유)**: `_template_dto` :688-702, `_item_dto` :524-533는 6번과 7번이 함께 쓰므로 둘 중 하나만 지우면 남기고, 둘 다 지울 때만 지웁니다. `_complete_registration`과 `PaymentMethodDTO`는 9번을 지워도 `create_subscription` 경로가 씁니다.

#### 12.4 함께 고칠 것

| 자리 | 내용 |
|---|---|
| `web/lib/api/generated.ts` | `cd web && pnpm api:generate`. 경로: 9개 route 모두 자기 경로를 단독으로 가지므로(1번 :247, 2번 :258, 3번 :260, 4번 :259, 5번 :262, 6번 :221, 7번 :222, 8번 :204, 9번 :30) route 하나를 지울 때마다 `OPENAPI_PATH_COUNT`가 1씩 줄어 262에서 시작합니다. 권고대로 1번, 3번, 7번만 지우면 259입니다. 모델은 §12.1 표의 모델이 route별로 빠집니다. 대조 시험은 `test_openapi_types_generation.py::test_generated_types_are_byte_current` |
| `test/harness/test_operation_authoring_surface_gap.py:100-110` | 6번을 지우면 `'"/v1/operations/templates": ["post"]' in generated`를 단언하는 `test_existing_template_and_session_api_contracts_remain_available`이 실패하므로 이 함수를 고칩니다. :36-37의 '점검 템플릿 작성' 센서 등재도 함께 정리합니다 |
| `test/harness/test_bff_backend_path_parity.py:239` | 7번을 지우면 `_UNCHECKED_DYNAMIC`에서 `/v1/operations/templates/${parts[1]}/versions`를 지웁니다 |
| `test/unit/api/test_plan40_feature_flags.py:57` | 4번을 지울 때만 `("POST", "/v1/vacancies/detect")` 매핑 항목을 지웁니다 |
| `test/unit/api/test_feature_gate_families.py`, `test_plan40_route_gate_coverage.py` | `/v1/vacancies`, `/v1/schedules`, `/v1/operations`, `/v1/billing`를 면제하는 경로 항목은 없거나 다른 route가 남아 변경 없음. `/v1/billing`은 `test_plan40_route_gate_coverage.py:39`에 있고 `subscriptions` route가 남아 유효합니다 |
| BFF | 1번: `schedules/[[...operation]]/route.ts:22-24`의 `drafts` 분기(`cycles`는 CALLED라 유지). 3번: `vacancies/[[...operation]]/route.ts` 마지막 상세 분기. 7번, 8번: `operation-routes.ts`의 해당 분기와 `operation-routes.test.ts`. 6번: `operation-routes.ts:67-68`, `web/app/api/operations/[...operation]/route.test.ts`(2개). 9번: `onboarding-routes.ts:44`와 `onboarding-routes.test.ts` |
| 보안 기준선 `test/harness/test_security_gate_scope.py` | 권고대로 1번, 3번, 7번만 지우면 보안 함수는 줄지 않습니다. 2번, 4번, 5번, 6번을 지우면 각각 보안 표시 시험이 영향을 받습니다 |
| e2e | 6번을 지우면 `e2e/live/tests/07-operations-and-tasks.spec.ts:57`, `09-checklist-and-inventory.spec.ts:97`, `e2e/demo/rehearsal/relay.spec.ts:336`의 시드를 SQL이나 본사 기준 발행 경로(`/v1/operations/standards/*`)로 바꿉니다 |
| `docs/qa/*.json`, `matrix-backend.md` | §12.2 표의 항목 정리 |
| 계획 문서 | `PLAN_61_workflow_engine.md:1671`(8.1), `docs/release/plan68/k09-contact-preparation-20261006-macmini.md`, `TESTING.md:770` |

#### 12.5 화면 없이도 필요한 이유와 근거

| # | 이유 | 근거 |
|---|---|---|
| 1 | 근거 없음. 시험의 되읽기 단언 2곳만 호출합니다 | `test_schedule_api_pg.py:737`, `test_schedule_vacancy_draft_binding_pg.py:93` |
| 2 | 결원 보드의 매장 격리를 보안 시험이 이 route로 단언합니다. 화면은 없습니다 | `test_schedule_api_pg.py:1447-1480` |
| 3 | 매니저가 후보 스냅샷과 공정성 감사를 한 번에 읽는 상세입니다. 화면은 `coordination`을 쓰지만 이 route의 단언이 유일한 공정성 감사 확인입니다 | `test_schedule_api_pg.py:1052-1058`, `src/infrastructure/api/schedules.py:417-433` |
| 4 | `schedule_vacancies`에 INSERT하는 코드가 `src`에서 `schedules.py:2608` 한 곳입니다. 직원 응답, 조정, 공정성 검토, 선정 제안, 승인 미리보기, 문의 준비, 출력 작업이 모두 이 표의 행에서 시작합니다. 지우면 운영에서 결원이 생길 방법이 없습니다. 호출 주체(외부 스케줄러, 운영자 수동 호출)는 레포 안에서 근거 없음 | `schedules.py:2608`, `src/infrastructure/outbox/manager_contact_app.py:209`, `src/infrastructure/runtime/schedule_approval.py:66` |
| 5 | PLAN68 K09가 2026-10-06에 인수한 문의 준비 입구입니다. `contact_preparations.prepare`를 부르는 `src` 코드가 이 route 하나이고, 결과 표 `manager_vacancy_contact_preparations`를 승인 읽기와 발송 큐가 읽습니다 | `docs/release/plan68/k09-contact-preparation-20261006-macmini.md:9`, `schedules.py:3361`, `src/infrastructure/kernel/run_queue.py:168` |
| 6 | 템플릿은 `standards_writer.py`(본사 기준 발행)로도 만들어지므로 유일한 쓰기 경로는 아닙니다. 그러나 시험과 e2e가 도우미로 쓰고, 센서가 계약 존재를 단언하며, PLAN_61 8.1이 저작 화면을 계획으로 남겨 두었습니다 | `src/infrastructure/persistence/standards_writer.py:73`, `test_operation_authoring_surface_gap.py:100-110`, `PLAN_61_workflow_engine.md:1671` |
| 7 | 근거 없음. 시험 도우미 1곳만 호출합니다 | `test_operation_session_list_pg.py:472` |
| 8 | 점검 세션 상세가 `operation_notification_previews`를 읽습니다. 쓰는 코드가 이 route 하나여서 지우면 상세의 미리보기 목록이 항상 비게 됩니다. 이 route는 승인 계약 A1, 위험 R3의 제안 전용 미리보기입니다 | `operation_sessions.py:1120`(읽기), `:2289`(쓰기), `test_operation_session_pg.py:188-211` |
| 9 | 결제수단을 구독 활성화와 분리해 등록·교체하는 입구입니다. 해지 뒤에도 같은 토큰으로 호출할 수 있어야 한다고 시험이 정했습니다(복구 경로). 구독을 다시 만들지 않고 카드를 바꾸는 유일한 방법입니다. 결제 연동의 외부 호출처는 근거 없음 | `onboarding.py:1477-1523`, `test_paid_feature_enforcement_pg.py:190-196`, `test_billing_methods_pg.py:218-222` |

#### 12.6 사용자에게 물을 한 줄 요약

권고대로 1번(근무표 초안 상세)과 7번(템플릿 버전 목록)만 지우면 약 143줄과 시험 도우미 3곳이 사라지고, 3번(결원 상세)은 공정성 감사 단언을 `coordination`으로 옮겨야 하며, 4번(결원 탐지)과 5번(문의 준비)과 9번(결제수단)은 각각 결원 표, 2026-10-06에 인수한 PLAN68 K09 기능(보안 시험 7개), 해지 후 카드 복구의 유일한 경로이므로 지우지 않기를 권합니다.

### 묶음 13. 모바일 전용 `/v1/attendance/corrections/{id}/dispute`, `/withdraw` (route 2개)

권고: **유지(보류)**. 위험 수준: **중간**. 두 route를 호출하는 곳은 동결된 모바일 앱(`archive/mobile/`)뿐이고 웹 화면은 없습니다. 그러나 직원 웹 화면의 설계 정본이 아직 없어서 '웹이 안 쓴다'가 곧 '더 쓸 곳이 없다'는 뜻은 아닙니다. 또한 서버가 두 조치를 정정 상세의 `available_actions`로 계속 노출하고 있어서, route만 지우면 '보이지만 실행되지 않는 조치'가 생깁니다. 모바일 앱을 배포하지 않기로 소유자가 확정할 때만 제거합니다.

#### 13.1 route와 HEAD 기준 정의 위치

모두 `src/infrastructure/api/operations.py`(3,462줄)입니다. 줄 번호는 목록 §5와 같습니다.

| # | route | 핸들러 | 서비스 메서드(`PostgresOperationsService`) | 요청 모델 |
|---|---|---|---|---|
| 1 | POST /v1/attendance/corrections/{correction_id}/dispute | :3236-3254 | `dispute_attendance_correction` :1328-1380(53줄) | `AttendanceCorrectionDisputeBody` :363-373 |
| 2 | POST /v1/attendance/corrections/{correction_id}/withdraw | :3256-3273 | `withdraw_attendance_correction` :1382-1433(52줄) | `AttendanceCorrectionWithdrawBody` :376-380 |

`AttendanceCorrectionDTO` :399-417은 CALLED route(정정 생성, 상세, 결정)가 함께 쓰므로 지우지 않습니다. 같은 파일의 `enqueue_automation` :2096-2113은 묶음 4에서 다룬 별도 시험 전용 고아이며 이 묶음이 아닙니다.

#### 13.2 호출처 재검색 결과 (HEAD)

| 영역 | 결과 | 근거 |
|---|---|---|
| 웹 화면 | 없음. 정정 관련 화면은 생성과 점주 결정만 부릅니다. 정정 상세의 `available_actions`를 읽는 코드(`web/lib/labor-correction-types.ts:142-143`)는 있으나 `dispute`, `withdraw` 버튼을 그리는 컴포넌트는 없습니다 | `git grep` |
| BFF | 허용되어 있으나 호출 화면이 없습니다: `web/app/api/attendance/corrections/[[...operation]]/route.ts:67-68`(`dispute`, `withdraw` 종류 맵), `web/lib/manager-bff.ts:506-507`(종류), `:832-835`(본문 검증기) | `git grep` |
| `archive/mobile/` | **있음. 유일한 호출처입니다.** `archive/mobile/app/index.tsx:779-800`(`followUpCorrection`), :1264-1283(두 버튼 '정정 요청 철회', '결정 이의 제기'), `archive/mobile/lib/staff-actions.ts:6,21-22,45,286-327`(요청 조립), `archive/mobile/lib/secure-offline-queue.ts:10-11,92-99`(오프라인 큐 허용 경로), `archive/mobile/lib/local-telemetry.ts:8-9` | `git grep` |
| 모바일 시험 | `archive/mobile/lib/staff-actions.test.mjs:65-72,113-115`, `archive/mobile/lib/secure-offline-queue.test.mjs:155-167`. 이 시험은 요청 경로 문자열만 조립하고 백엔드를 부르지 않으므로 백엔드 route를 지워도 통과합니다 | `testrefs` |
| e2e | 없음 | `git grep` |
| 시드 스크립트 | 없음 | `git grep` |
| pytest | `test/integration/test_employee_operations_api_pg.py::test_f04_correction_dispute_and_payroll_close_remain_review_only`(:720-853, 비보안)의 :809-830(`dispute` 호출). `withdraw`를 HTTP로 부르는 시험은 없습니다. `test/unit/peo02/test_correction_action_capability.py`(18개)는 도메인 술어만 시험합니다 | `testrefs` |
| `docs/qa/*.json` | 2개 모두 `endpoints.json`, `axis-coverage.json`에 있고 `coverage-raw.json`에도 있습니다 | `qacount.py` |

#### 13.3 이 묶음만 쓰는 코드와 시험

| 구분 | 대상 | 규모 |
|---|---|---|
| `operations.py` | 핸들러 2개 37줄, 서비스 2개 105줄, 요청 모델 2개 16줄 | 158줄 |
| 도메인 | `can_dispute_correction`, `can_withdraw_correction`, `ACTION_DISPUTE`, `ACTION_WITHDRAW`(`src/domain/services/attendance_correction.py`:83-161)는 `available_correction_actions`가 정정 상세의 `available_actions`를 만드는 데 씁니다. route만 지우면 이 노출이 그대로 남으므로 노출도 함께 지워야 합니다 | |
| 모바일(동결) | `index.tsx` 약 41줄, `staff-actions.ts` 약 45줄, `secure-offline-queue.ts` 약 10줄, `local-telemetry.ts` 2줄 | 약 100줄 |

**함께 고치거나 지울 시험(함수 단위)**

| 시험 | 판단 |
|---|---|
| `test_employee_operations_api_pg.py:809-830` | 비보안 함수의 이의 제기 단계(이후 `manager_cases.lifecycle == 'assessing'`, `attendance_records.status` 불변 단언 포함)만 지웁니다. 같은 함수의 급여 마감 검토 단계는 유지합니다 |
| `test/unit/peo02/test_correction_action_capability.py`(18개) | `TestDispute` :29, `TestWithdraw` :63(`can_dispute_correction`, `can_withdraw_correction`)을 지우고, `TestAvailableActions` :138은 `dispute`, `withdraw` 항목을 기대하는 단언만 고칩니다. 도메인 술어를 남기기로 하면 시험을 그대로 둡니다 |
| `archive/mobile/lib/staff-actions.test.mjs:65-72,113-115`, `secure-offline-queue.test.mjs:155-167` | 모바일 코드를 고칠 때 같은 변경에서 고칩니다. 모바일 시험 61개는 회귀 센서로 계속 실행되므로 코드만 지우고 시험을 남기면 빨갛게 됩니다 |
| 보안 기준선 | 변경 없음. 지우는 시험 중 보안 표시 함수가 없습니다 |

#### 13.4 함께 고칠 것

| 자리 | 내용 |
|---|---|
| `web/lib/api/generated.ts` | `cd web && pnpm api:generate`. 경로 2개(:20-21)가 빠져 `OPENAPI_PATH_COUNT` 262에서 260이고 모델 `AttendanceCorrectionDisputeBody`(:291), `AttendanceCorrectionWithdrawBody`(:296)가 빠져 스키마 2개 감소입니다. 대조 시험은 `test_openapi_types_generation.py::test_generated_types_are_byte_current` |
| BFF | `corrections/[[...operation]]/route.ts:67-68`에서 `dispute`, `withdraw` 두 줄, `manager-bff.ts:506-507,832-835`를 지웁니다. `test/harness/test_bff_backend_path_parity.py:225`의 동적 경로 등재는 `decision` route가 남아 유지합니다 |
| 도메인 노출 | `available_correction_actions`(`attendance_correction.py`:133-165)에서 `dispute`, `withdraw` 항목을 지우고, `AttendanceCorrectionDTO.available_actions`의 값 목록과 모바일 `CORRECTION_ACTIONS`(`staff-actions.ts:6`)를 같이 맞춥니다 |
| 모바일 | 위 §13.2의 5개 파일에서 해당 줄을 지웁니다. 모바일은 동결되어 있어도 `test/harness/test_legacy_inventory.py:32`가 '삭제가 아니고 시험 61개가 회귀 센서'라고 보호하므로 시험 개수 변동을 같은 변경에서 정리합니다 |
| `docs/qa/*.json`, `matrix-backend.md` | §13.2 표의 항목 정리 |
| `TESTING.md`, 계획 문서 | 이 route 경로를 인용한 줄을 찾지 못했습니다 |

#### 13.5 화면 없이도 필요한 이유와 근거

| 이유 | 근거 |
|---|---|
| 직원이 이미 결정된 정정에 이의를 제기하고 대기 중인 요청을 스스로 철회하는 자기 서비스 경로입니다. 현재 호출하는 클라이언트는 모바일 앱뿐이고, 모바일은 동결(삭제 아님)로 '더 만들지 않는다'가 방침입니다. 모바일 앱의 실제 배포 여부는 레포 안에서 근거 없음 | `archive/mobile/app/index.tsx:779-800`, `test/harness/test_legacy_inventory.py:32-34`, `AGENTS.md` 프로젝트 개요(웹 하나가 프론트) |
| 직원 웹 화면의 설계 정본이 없습니다. 직원 정정 follow-up을 웹으로 옮길 때 이 두 route와 BFF 허용 항목, 본문 검증기가 그대로 쓰이도록 이미 갖춰져 있습니다 | `AGENTS.md`('직원 웹 화면의 설계 정본은 여전히 없다'), `web/lib/manager-bff.ts:832-835` |
| 서버가 정정 상세에서 이 두 조치를 계속 제시합니다. route를 지우면 조치는 보이는데 실행은 404인 상태가 되어 '화면의 능력과 백엔드의 권한이 어긋난다'는 진단 #21이 다시 생깁니다 | `test/unit/peo02/test_correction_action_capability.py:1-9`, `attendance_correction.py:133-165` |
| 운영자 수동 호출, 시드, 보안 시험의 근거는 없음 | `git grep` 결과 호출처 없음 |

#### 13.6 사용자에게 물을 한 줄 요약

이 두 route를 지우면 직원이 정정 결정에 이의를 제기하거나 요청을 철회하는 기능 158줄과 정정 상세의 두 조치 노출, 모바일 앱 코드 약 100줄과 모바일 시험 일부가 함께 사라지고, 호출하는 곳이 동결된 모바일 앱뿐이므로 모바일을 배포하지 않기로 확정한 경우에만 지우기를 권합니다.

## 한계와 확인되지 않은 것

이 명세는 정적 분석만으로 작성했습니다. 사용자가 제거 직전에 다시 확인할 때 다음 한계를 함께 고려해야 합니다.

| 번호 | 한계 | 영향 |
|---|---|---|
| L1 | pytest, 서버, DB, pnpm 시험을 실행하지 않았습니다(공용 PG 데이터베이스를 다른 세션이 사용 중이라는 제약). 시험이 보안 표시인지, 어떤 줄이 route를 부르는지는 소스를 읽어 확인한 결과입니다 | 시험 영향 수치(보안 기준선 증감 포함)는 실제 수집 결과와 다를 수 있습니다. 제거 직후 C.9의 명령으로 확인해야 합니다 |
| L2 | 호출처 검색은 이름과 문자열 일치에 기반합니다. 경로를 조립해 만드는 코드(`f"/v1/.../{x}"`, 템플릿 문자열, `getattr`)는 `git grep`의 정규식 변형으로 보완했지만, 완전한 동적 참조까지는 보증하지 못합니다 | 예외적인 호출처가 있을 수 있습니다 |
| L3 | 외부 시스템과 운영자 수동 호출은 레포에서 볼 수 없습니다. '화면 없이도 필요한 이유'의 '근거 없음'은 레포 안에서 근거가 없다는 뜻이며 외부에서 호출하지 않는다는 보증이 아닙니다. 묶음 4의 이벤트 입구, 묶음 9의 `demand-forecasts` POST, 묶음 12의 `detect`, 묶음 13의 모바일 앱 배포 여부가 특히 그렇습니다 | 이 항목은 소유자가 레포 밖에서 확인해야 합니다 |
| L4 | 연쇄 고아(route 제거 뒤 참조가 없어지는 정의) 계산은 같은 파일 안에서만 반복했습니다. 다른 파일(도메인, 응용 계층의 유스케이스, 어댑터)에서 생기는 후속 고아는 표에 '후속 후보'로 적었고 전수 확인하지 않았습니다 | 제거 뒤 `ruff`와 호출처 재검색으로 후속 고아를 한 번 더 찾아야 합니다 |
| L5 | `__all__` 목록, 데코레이터가 붙은 검사 함수, 같은 이름의 서로 다른 클래스 메서드는 도구가 오판하기 쉬워 수동으로 보정했습니다. 줄 수는 ±수 줄의 오차가 있을 수 있습니다 | 줄 수는 규모 파악용이며 정확한 삭제 범위는 제거 직전에 다시 계산해야 합니다 |
| L6 | 보안 시험 기준선(`test_security_gate_scope.py`)은 정적 복제로 HEAD에서 이미 15.6% 벌어진 것으로 계산되었습니다. 이 시험의 실제 통과 여부를 실행해 확인하지 않았습니다 | 기준선 증감은 현재 값이 아니라 '지우는 보안 함수 개수'로만 적었습니다 |
| L7 | `docs/qa/*.json`은 HEAD보다 오래된 목록이며 동결된 증거 해시와 얽혀 있습니다. 각 묶음의 `docs/qa` 항목 수는 문자열 검색 결과입니다 | `docs/qa` 정리 여부는 소유자 결정이 필요합니다(C.4) |
| L8 | `generated.ts`의 경로와 스키마 감소 수는 `generated.ts`의 현재 내용과 route 정의를 대조해 손으로 센 값입니다. 모델이 다른 route에서도 쓰이는 경우(예: 공유 DTO)는 줄이지 않았습니다 | 재생성 결과가 다르면 재생성 결과를 따릅니다 |
| L9 | 브랜치 `codex/plan70-agent-manager`의 HEAD `79001c46` 기준입니다. 이후 커밋과 다른 세션의 작업 트리 변경은 반영하지 않았습니다 | 제거 직전에 `git log`로 HEAD 이후 변경이 이 route들을 건드렸는지 확인해야 합니다 |
| L10 | `/v1/manager/*` 묶음은 이 명세에서 제외했습니다. 등급 5(REDESIGN), §8 재사용 후보, 결함 의심 D-xx 항목은 제거 대상으로 보지 않았습니다 | 해당 항목은 별도 명세에서 다룹니다 |
