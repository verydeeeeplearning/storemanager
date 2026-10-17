# platform 흐름 보고서 (P71-F052, P71-F049)

작업 트리: C:/Users/aquap/.codex/worktrees/p71-platform / DB: storeos_p71_platform / migration 배정: 0204~0205 (과제 1은 사용하지 않음)
공통 환경 스크립트: scratchpad/platform-env.sh (UV_PROJECT_ENVIRONMENT, STOREOS_* DSN 설정)

## 과제 1. P71-F052 매장 등록 화면의 업종 전송 (완료)

### 목표
화면으로 만든 매장이 업종을 갖고 등록되어, 활성 매장이 된 뒤 주기 프로비저너가 업종 기본 구성(카페 8항목 임시 기준)을 심게 합니다. 업종을 고르지 않은 경우의 기존 동작은 바꾸지 않습니다.

### 설계 결정
1. A단계 요약의 사실을 코드로 다시 확인하니 요약보다 한 겹 더 깊은 결함이 있었습니다. 웹이 `bizType`을 보내지 않았을 뿐 아니라, 서버도 받은 `StoreCreateBody.biz_type`을 `stores`에 쓰지 않았습니다(`create_store`의 INSERT에 컬럼이 없었고 읽는 곳이 0). 따라서 웹만 고치면 PG 관통 시험이 계속 실패합니다. 서버 INSERT에 `biz_type`을 추가했습니다. 공백뿐인 값은 '고르지 않음'으로 보고 NULL로 둡니다.
2. 업종 어휘는 서버 카탈로그가 소유합니다. `JsonIndustryDefaults.options()`가 업종 JSON 파일마다 선택지 하나를 줍니다. `value`는 카탈로그 정본 이름(`cafe`), `label`은 데이터 파일의 `label`(없으면 첫 별칭, 그것도 없으면 정본 이름)입니다. `cafe.json`에 `"label": "카페"`를 추가했습니다. `cafe`는 카탈로그의 별칭 색인에 정본 이름으로 등록되어 있어 `load("cafe")`가 기본 구성을 찾습니다(기존 시험 `test_the_pilot_industry_loads_both_cycles`와 새 시험이 확인).
3. 선택지 전달은 새 읽기 경로 `GET /v1/onboarding/industries`입니다. 인증된 identity가 필요합니다. 웹은 `loadStoreHistory`와 같은 방식으로 서버 컴포넌트에서 직접 읽으므로 BFF 라우트를 새로 만들지 않았습니다(허용목록 확장과 BFF 경로 parity 등록부 변경이 필요 없습니다). 선택지를 받지 못하면(`[]`) 업종 칸을 그리지 않고 등록은 그대로 됩니다.
4. 화면은 `<select>`로 '선택 안 함'(기본값)과 서버 선택지를 보여 줍니다. 고르지 않으면 `bizType` 키 자체를 보내지 않습니다. '별도 매장' 재시도(`confirmedDistinct`)도 고른 업종을 보냅니다. 업종을 고르지 않으면 점검 기준을 직접 작성해야 한다는 사실을 화면에 적었습니다.
5. BFF 라우트(`web/app/api/onboarding/stores/[[...operation]]/route.ts`)는 본문을 그대로 통과시키므로 코드를 바꾸지 않았고, 통과를 고정하는 시험만 추가했습니다.
6. 서버는 `biz_type`을 카탈로그 어휘로 제한하지 않습니다(다른 호출자와 기존 자유 문자열 의미 유지). 제한은 화면 선택지가 합니다.
7. 업종 선택지에 값이 하나(카페)뿐입니다. 다른 업종의 점검 항목은 도메인 전문가 확인이 필요해 만들지 않았습니다(A단계 외부 조건).

### 변경 파일
수정
- `src/infrastructure/api/onboarding.py` (INSERT에 biz_type, `IndustryOptionDTO`·`IndustryOptionsDTO`, `GET /v1/onboarding/industries`, 카탈로그 import)
- `src/infrastructure/catalog/industry_defaults.py` (`IndustryOption`, `_options()`, `JsonIndustryDefaults.options()`)
- `src/infrastructure/data/industry_defaults/cafe.json` (`label` 한 줄)
- `web/components/StoreRegistrationBoard.tsx` (업종 select, bizType 전송, props `industries`)
- `web/app/onboarding/page.tsx` (선택지 로드 후 전달)
- `web/lib/onboarding-server.ts` (`loadIndustryOptions`)
- `web/app/globals.css` (`.reg-fields select` 스타일 두 줄)
- `web/lib/api/generated.ts` (공용 파일. `pnpm api:generate` 상당 실행 결과. 아래 통합 주의 참고)
- `test/unit/infrastructure/test_industry_defaults_adapter.py` (options 시험 2개와 캐시 초기화에 `_options` 추가)
신규
- `web/lib/onboarding-industries.ts`, `web/lib/onboarding-industries.test.ts`
- `web/components/StoreRegistrationBoard.industry.test.tsx`
- `web/app/api/onboarding/stores/[[...operation]]/route.test.ts`
- `test/integration/test_store_registration_industry_pg.py`

### RED 증거
- `uv run --frozen --no-sync pytest test/integration/test_store_registration_industry_pg.py test/unit/infrastructure/test_industry_defaults_adapter.py --tb=line` -> EXIT=1, 7 failed, 12 passed. 실패한 시험: 업종이 stores에 쓰이는가, 카페 등록 매장이 임시 기준을 받는가, 업종 선택지 3개(응답 내용, 인증, OpenAPI 등재), `options()` 시험 2개. (고르지 않은 매장 시험 3개는 기존 동작 고정이라 통과)
- `pnpm exec vitest run lib/onboarding-industries.test.ts components/StoreRegistrationBoard.industry.test.tsx app/api/onboarding/stores` -> EXIT=1, 모듈 없음 1개 파일 실패와 컴포넌트 시험 4개 실패(업종 칸 없음). BFF 본문 통과 시험은 기존 코드로 통과하는 특성 시험입니다.

### GREEN 증거
- `pytest test/integration/test_store_registration_industry_pg.py test/unit/infrastructure/test_industry_defaults_adapter.py` -> EXIT=0, 19 passed. 관통 시험은 등록 API(bizType=cafe) -> 결제 -> 지도 확정 -> commit -> 실제 `AutomationProvisioner.provision_once()`로 `standards == 8`, `stores_without_industry == 0`, `operation_template_items`에 해당 매장의 provisional 항목 8개를 확인합니다. 업종 없는 매장은 0건과 집계 1건으로 이전 동작과 같습니다.
- `vitest run lib/onboarding-industries.test.ts components/StoreRegistrationBoard.industry.test.tsx app/api/onboarding/stores` -> EXIT=0, 3 files 17 tests passed.
- 회귀 `pytest test/integration/test_store_registration_industry_pg.py test/integration/test_onboarding_api_pg.py test/integration/test_automation_provisioning_pg.py test/integration/test_bootstrap_standards_convergence_pg.py test/unit/infrastructure/test_industry_defaults_adapter.py test/unit/domain/test_industry_defaults.py test/harness/test_clean_arch_boundaries.py test/harness/test_domain_import_order.py test/harness/test_bff_backend_path_parity.py` -> EXIT=0, 207 passed.
- `pytest test/unit/api/test_openapi_types_generation.py test/unit/api/test_plan40_route_gate_coverage.py test/unit/api/test_user_scope_call_sites.py test/unit/api/test_paid_feature_enforcement.py test/unit/api/test_feature_gate_families.py test/unit/api/test_app_hardening.py test/unit/domain/test_onboarding_entities.py` -> EXIT=0, 99 passed.
- `vitest run lib/font-subset.test.ts lib/design-tokens.test.ts lib/style-classes.test.ts lib/pos-layout.test.ts lib/onboarding lib/map-confirmation-predicate.test.ts lib/grace-copy.test.ts lib/e2e-mock.test.ts lib/surfaces.test.ts` -> EXIT=0, 12 files 231 tests passed.
- `pnpm --dir web run typecheck` -> EXIT=0. `ruff check`, `ruff format --check`, `mypy`(onboarding.py, industry_defaults.py) 통과.
- 생성 타입: 변경 전 기준 `generate_openapi_types.py --check`가 나의 변경 때문에 drift로 실패하는 것을 확인하고 재생성했습니다(재생성 전 파일은 scratchpad/generated.before-platform.ts). 재생성 diff는 SHA, 스키마 수 463, 경로 수 261, `/v1/onboarding/industries` 경로, 두 스키마 줄뿐입니다.

### 미완료·위험
- Playwright 브라우저 시험은 작성·실행하지 않았습니다. 화면 관통은 PG 시험(서버)과 vitest(화면 요청 본문)로 나누어 확인했습니다. 브라우저에서 select를 고르고 등록해 `/standards`에 임시 기준이 보이는 흐름은 통합 담당이 W에서 확인해야 합니다.
- 실제 워커 프로세스(`run_automation_scheduler`)는 실행하지 않았고, 같은 `provision_once()`를 PG 시험에서 직접 호출했습니다.
- 지원 업종이 카페 하나입니다. 다른 업종을 고르게 하려면 업종 JSON 파일과 도메인 전문가가 확인한 항목이 먼저 필요합니다.
- 이미 등록된 업종 없는 매장에는 소급 적용하지 않습니다. 매장 설정 화면에서 업종을 나중에 고르는 경로는 이번 범위 밖입니다.
- 업종 미선택 매장의 `/standards` 안내 문구(A단계 후보 2)와 `/onboarding/intro` 정적 목록 연결(후보 3)은 하지 않았습니다.

## 과제 2. P71-F049 연결 목록 화면과 읽기 모델 확장 (완료, 읽기 전용 범위)

### 목표
`GET /v1/manager/connections` 를 호출하는 화면을 만들고, 읽기 모델에 외부 조건 없이 원장에서 계산할 수 있는 사실(마지막 수신 시각, 수신 건수, 품질 기준 미달로 집계에서 제외된 건수)을 더합니다. 공급자 계정 연결 상태, 지원 표시, 의존 업무, 해제는 만들지 않았습니다.

### 설계 결정
1. 읽기 모델 필드 추가: `last_received_at`, `received_event_count`, `quarantined_event_count`. 출처는 `pos_webhook_events` 이며 `connection_id` 로 연결에 귀속된 행, 같은 매장, `signature_verified` 인 행만 셉니다. 수신 로직(`pos_webhooks.py`)은 서명 검증을 통과한 행만 INSERT 하고 `connection_id` 를 항상 채우므로 이 귀속이 결정적입니다. 연결을 알 수 없는 행(0021 이전 등)은 어느 연결의 사실로도 세지 않습니다. 격리는 `downstream_status = 'user_input_required'` (품질 기준 미달, 마진 집계 제외, `finance.py` 의 `_is_pos_quality_blocked` 와 같은 의미)입니다.
2. `data_evidence` 는 `connection_record_only` 한 값에서 `connection_record_only | webhook_event_ledger` 두 값으로 넓혔습니다. 수신 기록이 하나라도 있으면 원장 수준입니다. `delivery_evidence`, `effect_evidence` 는 `none` 그대로이고 `credential_configured` 는 `None` 그대로입니다(공급자 계정 상태를 지어내지 않음). DTO 에 자기모순 거부 검증을 넣었습니다(격리가 수신보다 많음, 건수 0인데 시각 있음 등).
3. 매장 범위와 역할 인가는 기존 `_case_scope` 를 그대로 씁니다(owner, hq_admin, store_manager 만 허용, 선택 매장은 멤버십 범위). 새 SQL 은 같은 `scope.apply(conn)` 아래의 app 롤이며 RLS 가 테넌트 경계를 지킵니다.
4. 성능: 연결마다 LATERAL 집계이며 `pos_webhook_events_store_received_idx (tenant_id, store_id, received_at)` 를 쓸 수 있도록 `store_id` 조건을 함께 둡니다. 새 index/migration 은 만들지 않았습니다(0204~0205 미사용). 이벤트가 매우 많은 매장에서 느려지면 `(tenant_id, connection_id, received_at)` index 를 0204 로 추가합니다.
5. 화면 위치: `/settings/connections` (설정 허브 `W-CONNECTIONS`)입니다. 이유 1) 연결은 매장마다 한 번 정하고 가끔 확인하는 설정 성격이고 매일 여는 업무 화면이 아닙니다. 2) 같은 성격의 `/settings/stores`, `/settings/policy` 가 `AppShell` 을 씁니다. 3) 진입 링크는 `settings-nav` 레지스트리가 소유하므로 허브 카드가 자동으로 생기고 고아 화면이 되지 않습니다. 매니저 업무 셸은 대화 입구 중심이라 쓰지 않았습니다. 묶음은 '매장과 사람', 아이콘은 `link` 입니다.
6. 화면은 기존 BFF(`/api/manager/connections`)를 클라이언트에서 부릅니다(이 BFF 를 부르는 화면이 처음 생김). 매장 이름은 서버에서 온보딩 상태로 넘깁니다. 이름을 모르는 매장도 숨기지 않습니다. 실패, 권한 없음(401/403), 빈 목록, 응답 모양 오류를 서로 다른 문장으로 말하며, 응답 모양이 틀리면 부분 렌더링 없이 '불러오지 못했습니다' 입니다.
7. 화면에는 '연결됨', '지원', '미연결' 같은 말을 쓰지 않고, 공급자 계정이 지금 연결되어 있는지는 확인하지 않는다는 문장을 고정으로 적습니다. 연결 상태 `active` 는 '사용 중'(연결 기록 사용 여부)으로만 번역합니다.
8. 제외한 것: 지원 표시 근거 대장(공급자별 검증 상태, 정의가 먼저 필요), 의존 업무, 연결 생성과 해제 API(A단계 후보 2는 이번 지시 범위 밖), F051 대사 화면 합치기.

### 변경 파일
수정
- `src/infrastructure/api/manager.py` (`connections()` 의 SQL 과 DTO 조립, 약 1692~1745행)
- `src/infrastructure/api/manager_contracts.py` (`ManagerConnectionDTO` 필드 3개, `data_evidence` 두 값, 검증 2개, 약 544~585행)
- `web/lib/api/generated.ts` (공용. 재생성. `ManagerConnectionDTO` 한 줄과 SHA 한 줄)
- `web/lib/settings-nav.ts` (항목 1개 추가, `consents` 앞)
- `e2e/qa/screens.manifest.ts` (`/settings/connections` 한 줄. 공용)
- `test/integration/test_manager_case_api_pg.py` (기존 정확 비교에 신규 필드 3개 기대값)
신규
- `web/app/settings/connections/page.tsx`
- `web/components/ConnectionsBoard.tsx`, `web/components/ConnectionsBoard.test.tsx`
- `web/lib/manager-connections.ts`, `web/lib/manager-connections.test.ts`
- `test/integration/test_manager_connections_read_model_pg.py`
- `test/unit/api/test_manager_connection_contract.py`

### RED 증거
- `pytest test/integration/test_manager_connections_read_model_pg.py test/integration/test_manager_case_api_pg.py::test_manager_connections_and_receipts_are_scoped_and_redacted --tb=line` -> EXIT=1, 7 failed, 2 passed. 실패는 `KeyError: 'last_received_at'`, `KeyError: 'received_event_count'`, 기존 정확 비교 불일치입니다. 통과한 2개는 변경 전에도 성립하는 시험(직원 403, 비밀값 비노출)입니다.
- `vitest run lib/manager-connections.test.ts components/ConnectionsBoard.test.tsx` -> EXIT=1, 두 파일 모두 모듈 없음으로 실행 불가.
- DTO 모순 거부 시험(`test_manager_connection_contract.py`)은 구현 뒤에 작성되어 RED 를 확인하지 않았습니다. 대신 PG 시험에 변이 확인을 했습니다(아래).

### GREEN 증거
- `pytest test/integration/test_manager_connections_read_model_pg.py test/integration/test_manager_case_api_pg.py` -> EXIT=0, 15 passed. `test/unit/api/test_manager_api.py` 포함 첫 실행은 20 passed. 신규 PG 시험 8개: 수신 없음(None, 0), 원장 값(최신 시각, 수신 4, 격리 2), 다른 연결 비귀속(같은 매장 다른 공급자, 다른 매장 같은 공급자), 연결 없는 행과 서명 미검증 행 제외, 매장 매니저 범위(다른 매장 비노출), 다른 테넌트 비노출, 직원 403, 비밀값 비노출(`credential_ref`, `merchant-secret`, `payload://`, `cred://`).
- 변이 확인: SQL 에서 `AND e.signature_verified` 를 지우면 `test_an_unattributed_or_unverified_event_is_not_counted` 가 실패(1 failed, 7 passed), 복원 뒤 8 passed.
- `vitest run lib/manager-connections.test.ts components/ConnectionsBoard.test.tsx lib/settings-nav.test.ts` -> EXIT=0, 3 files 43 tests passed.
- `test/unit/api/test_manager_connection_contract.py` -> 10 passed.
- 생성 타입 `generate_openapi_types.py --check` -> current. `pnpm --dir web run typecheck` -> EXIT=0. eslint(변경한 web 파일) -> EXIT=0. `ruff check`, `ruff format --check`, `mypy`(manager.py, manager_contracts.py) 통과.
- 회귀 묶음 1(PG): `test_onboarding_api_pg`, `test_onboarding_map_pg`, `test_onboarding_store_billing_schema`, `test_pos_margin_eligibility_pg`, `test_pos_reconciliation_pg`, `test_pos_webhook_api_pg`, `test_workspace_provisioning_pg`, `test_automation_provisioning_pg`, `test_store_registration_industry_pg` -> EXIT=0, 109 passed.
- 회귀 묶음 2(PG 아님): `test_pos_signed_envelope`, `test_manager_connection_contract`, `test_pos_*`(unit), `test_pos_signed_envelope_migration`, `test_onboarding_*`, `test_workspace_provisioning_composition`, `test_manager_api`, `test_openapi_types_generation`, `test_plan40_route_gate_coverage`, `test_qa_screen_manifest`, `test_bff_backend_path_parity`, `test_contract_enum_label_parity`, `test_clean_arch_boundaries`, `test_domain_import_order`, `test_connection_factory_contract` -> 422 passed, 1 failed. 실패 1개는 `test_connection_factory_contract.py::test_factory_results_are_only_used_as_context_managers` 이며 원인은 이번 변경이 아니라 후보 트리의 추적되지 않은 파일 `src/infrastructure/evaluation/manager_admission_scenario.py:76` 입니다(통합 시 주의 참조).
- 웹 `vitest run lib components/ConnectionsBoard.test.tsx components/StoreRegistrationBoard.industry.test.tsx app/api/onboarding app/api/manager app/settings` -> 처음 1건 실패(`assistant-surfaces.test.ts`: 새 페이지 주석에 매니저 셸 컴포넌트 이름 문자열이 있어 문자열 센서가 오분류). 주석 문구를 고친 뒤 `assistant-surfaces`, `settings-nav` 21 passed. 처음 실행의 나머지 2393 tests 는 통과했습니다.
- 중간에 한 번 PG 시험 124건이 `out of shared memory (max_locks_per_transaction)` 로 setup 오류가 났습니다. 같은 서버의 다른 흐름과 겹친 주변 상태로 보이며, 같은 파일을 다시 돌리자 통과했습니다(원인 미확정).

### 미완료·위험
- 320px 넘침: jsdom 에는 레이아웃이 없어, 시험은 쓰는 CSS 규칙(`.reg-list` 의 `minmax(min(340px,100%),1fr)`)과 인라인 고정 폭 부재를 확인하는 대리 검사입니다. 실제 320px 렌더 확인(예: `scrollWidth - clientWidth <= 0`)은 하지 않았습니다. Playwright 시험을 작성하지 않았고 실행하지도 않았습니다. 통합 담당이 W 에서 `/settings/connections` 를 320px 로 열어 확인해야 합니다.
- BFF 는 `MANAGER_CASES_READ` 플래그 뒤에 있습니다. 플래그가 닫힌 환경에서도 설정 허브 카드는 '열림' 으로 보이고 화면은 '불러오지 못했습니다' 를 말합니다. 플래그 상태에 따른 허브 표시는 하지 않았습니다.
- 연결 생성과 해제 API 가 없어 이 화면은 읽기 전용입니다. 해제 뒤 접근 차단, 의존 업무, 지원 표시는 구현하지 않았습니다.
- 시각 표시는 `displayDateTime`(KST 표기)을 씁니다. 시간대 경계 시험은 따로 만들지 않았습니다.
- 연결별 집계 쿼리의 대용량 성능은 측정하지 않았습니다.

## 통합 시 주의

### migration 사용 여부
사용하지 않았습니다. 0204~0205 는 그대로 비어 있습니다.

### 변경 파일 전체 목록
과제 1
- 수정: `src/infrastructure/api/onboarding.py`, `src/infrastructure/catalog/industry_defaults.py`, `src/infrastructure/data/industry_defaults/cafe.json`, `web/components/StoreRegistrationBoard.tsx`, `web/app/onboarding/page.tsx`, `web/lib/onboarding-server.ts`, `web/app/globals.css`, `web/lib/api/generated.ts`, `test/unit/infrastructure/test_industry_defaults_adapter.py`
- 신규: `web/lib/onboarding-industries.ts`, `web/lib/onboarding-industries.test.ts`, `web/components/StoreRegistrationBoard.industry.test.tsx`, `web/app/api/onboarding/stores/[[...operation]]/route.test.ts`, `test/integration/test_store_registration_industry_pg.py`
과제 2
- 수정: `src/infrastructure/api/manager.py`, `src/infrastructure/api/manager_contracts.py`, `web/lib/api/generated.ts`, `web/lib/settings-nav.ts`, `e2e/qa/screens.manifest.ts`, `test/integration/test_manager_case_api_pg.py`
- 신규: `web/app/settings/connections/page.tsx`, `web/components/ConnectionsBoard.tsx`, `web/components/ConnectionsBoard.test.tsx`, `web/lib/manager-connections.ts`, `web/lib/manager-connections.test.ts`, `test/integration/test_manager_connections_read_model_pg.py`, `test/unit/api/test_manager_connection_contract.py`

### 공용 파일과 변경 줄
- `web/lib/api/generated.ts`: 재생성 결과입니다. 병합 시 직접 합치지 말고 모든 흐름의 변경을 합친 뒤 `uv run --frozen --no-sync python scripts/tools/generate_openapi_types.py` 로 다시 생성합니다. 내 변경분은 2행 SHA, 4~5행 스키마·경로 수, `/v1/onboarding/industries` 경로 1줄, `IndustryOptionDTO`·`IndustryOptionsDTO` 2줄, `ManagerConnectionDTO` 1줄(필드 3개 추가와 `data_evidence` 두 값)입니다. 변경 전 파일은 `scratchpad/generated.before-platform.ts` 입니다.
- `src/infrastructure/api/manager.py` 약 1692~1745행(`connections()` 만). `manager_contracts.py` 약 544~585행(`ManagerConnectionDTO` 만). 다른 흐름이 `ManagerConnectionDTO` 를 건드리면 충돌합니다.
- `src/infrastructure/api/onboarding.py`: DTO 2개(약 198~206행), `create_store` INSERT(약 604~620행), 라우트 1개(약 1819행), import 1줄.
- `web/app/globals.css` 1154~1155행(`.reg-fields select`, 2줄).
- `web/lib/settings-nav.ts` 86~100행 부근 항목 1개, `e2e/qa/screens.manifest.ts` 154행 1줄.
- 아래 공용 파일은 건드리지 않았습니다: `src/domain/interfaces/ports/__init__.py`, `src/infrastructure/composition/*`, `runtime.py`, `feature_flags.py`.
- 새 BFF 라우트는 만들지 않았습니다. 새 백엔드 라우트 `GET /v1/onboarding/industries` 는 웹이 서버 컴포넌트에서 직접 읽어 BFF parity 등록부(`test_bff_backend_path_parity.py`)와 `required_plan40_flag` 가 필요 없었습니다. `/v1/onboarding` 은 플래그 매핑이 없는 접두사입니다. 두 시험은 통과했습니다.

### 알아 둘 사항
1. 과제 1은 서버 결함(받은 `bizType` 을 저장하지 않음)을 함께 고쳤습니다. A단계 요약에는 웹 쪽 공백만 있었습니다. 다른 흐름이 `create_store` 의 INSERT 를 고치면 `biz_type` 컬럼 보존에 주의합니다.
2. `src/infrastructure/data/industry_defaults/cafe.json` 은 실행체 digest 에 들어가는 `src/` 파일입니다(`industry_defaults.py` 도 변경). 로컬 데모·리허설의 실행체 digest 핀 갱신이 필요할 수 있습니다. digest 핀을 쓰는 시험(`test_agent_run_factory_pg` 등)은 이번에 실행하지 않았으므로 통합 때 확인이 필요합니다.
3. 후보 트리의 `src/infrastructure/evaluation/manager_admission_scenario.py:76` 이 `test/harness/test_connection_factory_contract.py` 를 실패시킵니다. 이번 변경과 무관하며 후보 트리를 복사한 상태에서 이미 있던 결함입니다(해당 파일은 git 에 추적되지 않음). 통합 담당이 확인해야 합니다.
4. 실행하지 않은 것: Playwright 시험 전부(작성도 안 함), 실제 워커 프로세스, `pnpm build`, 전체 pytest 와 전체 vitest. 화면 관통(브라우저에서 업종 선택, 등록, `/standards` 임시 기준 확인)과 `/settings/connections` 320px 확인은 통합 담당이 W 에서 해야 합니다.
5. `web/app/fonts/subset` 은 건드리지 않았습니다. `font-subset.test.ts` 가 새 문자열에서도 통과했습니다.
6. 새 사용자 문구 중 기획 확인이 필요한 것: 등록 폼의 '업종을 고르면 그 업종의 기본 점검 기준을 임시 기준으로 만들어 드립니다 ... 직접 작성해야 합니다', 연결 현황의 '집계 제외 N건 (품질 기준에 못 미쳐 마진 집계에서 뺀 수신)', 업종 라벨 '카페'.
