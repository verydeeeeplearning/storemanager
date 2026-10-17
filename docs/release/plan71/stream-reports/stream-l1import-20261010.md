# l1import 작업 보고서 (P71-F050 파일 가져오기 계약, P71-F051 판매 원천 의미·대사 계약)

상태: 완료, 남은 범위는 7절 (2026-10-10). 작업 트리 `C:/Users/aquap/.codex/worktrees/p71-l1import`, 전용 DB `storeos_p71_l1import`, migration 0254~0256.
환경 스크립트: `scratchpad/l1import-env.sh` (preamble 환경 변수 그대로).

## 1. 목표

- F050: 점주가 공급자 내보내기 파일(CSV)을 올려 매출 자료를 가져오는 공통 계약. 형식 판별, 열 매핑, 검증, 미리보기, 확정 가져오기(멱등), 이력, 원본 보존.
- F051: 같은 날짜·매장의 매출이 여러 원천(수기, POS, 파일)에서 올 때 원천별 의미를 표시하고, 이중 집계를 막고, 대사 결과(일치, 차이, 원천 누락)를 계산해 보여 줌.
- 웹: 설정 아래 '매출 파일 가져오기' 화면(업로드, 열 매핑, 미리보기, 확정, 이력)과 원천 대사 표시.
- 범위 판단은 7절에 적었습니다.

## 2. 현재 상태 확인 (코드와 문서에서 확인한 사실)

1. 파일 입력은 운영 스크립트 `scripts/ops/import_manual_sales_csv.py`뿐입니다. 형식 `storeos-manual-sales-v1`, 열 4개(`business_date, menu_id, units_sold, source_row_id`), 1MiB, 1000행, 엄격 UTF-8, 승인 digest, 행별 `/v1/finance/sales-entries` 호출. 원본 보관·금액 열·열 매핑·화면은 없음. 이 스크립트는 건드리지 않았습니다(통합 시 같은 키 계산을 공유하지 않으므로 이름공간이 다름).
2. `sales` 표 열: `id, tenant_id, store_id, sold_at, menu_id, qty, amount, units_sold, source, source_row_id, business_date, raw_payload_ref, idempotency_key, ingested_at`. 유일 인덱스 `(tenant_id, source, source_row_id)`, `(tenant_id, idempotency_key)`. `UNIQUE (tenant_id, id)`.
3. `source` 값: `user_input`(직접 입력), POS 값 집합 `_POS_SOURCE_VALUES`(`finance.py:85`), `csv`(마진 계산의 `DataSourceMode.CSV`가 이미 있음), `manual_attestation`(POS 정정). 파일 가져오기는 `source='csv'`를 씁니다.
4. 마진 계산의 유일한 매출 입력 함수는 `PostgresFinanceService._read_inputs`(`finance.py:575` 부근)입니다. 날짜·매장의 모든 `sales` 행을 합산하며 원천 간 중복을 걸러내지 않습니다. 따라서 같은 날 같은 메뉴가 POS와 수기(또는 파일)로 모두 들어오면 이중 집계됩니다(A단계 조사의 '추정'이 맞는 구조). 기존 시험 `test_pos_margin_eligibility_pg.py`는 서로 다른 메뉴만 섞으므로 이 구조를 확인하지 못합니다.
5. 파일 형식 근거: 스마트스토어 정산 내보내기와 토스플레이스 내보내기 파일의 실제 열 이름은 레포 어디에도 없습니다(검색: `smartstore|스마트스토어`는 계획·조사 문서뿐, fixture·매퍼 없음). 토스플레이스는 API용 매퍼 `map_tossplace_sales`의 키(menuId, quantity/units, amount, businessDate/soldAt, saleId/id)만 있고 이것도 'DRAFT 로컬 계약'입니다. PLAN_69 P69-I01은 정산 내보내기 파일 형식을 '대표 파일을 받은 뒤' 정하도록 정했습니다.
6. 거버넌스(반환·파기): 종류 목록은 `src/domain/services/governance.py`의 `ALLOWED_MANIFEST_KINDS`/`ALLOWED_PURGE_KINDS`, 실행은 `src/infrastructure/governance/store.py`(`_MANIFEST_QUERIES`, 열거 쿼리, `_LOCAL_PURGE_TABLES`)와 `return_artifact.py`(`RETURN_SOURCES`), 웹 라벨 `web/lib/data-return.ts`. `sales`는 종류로 등재되어 있고 파기는 `sales` 행을 id로 지웁니다.
7. 등록부: `/v1/finance/` 전체가 `F05_MARGIN_GUARD`로 이미 잠겨 있어 `feature_flags.py`는 고치지 않아도 됩니다.
8. 기준선: `pytest test/integration/test_manual_sales_csv_pg.py test/integration/test_pos_margin_eligibility_pg.py` = 5 passed (50.75s, exit 0, 이 작업 트리, 변경 전).

## 3. 설계 결정

1. 마진 계산과의 관계(먼저 조사한 결과). 마진 입력 함수 `_read_inputs`는 날짜·매장의 모든 `sales` 행을 합산하므로, 같은 날 같은 메뉴가 POS와 파일(또는 수기)로 들어오면 이중 집계됩니다. 이를 시험으로 재현했고(RED), 마진 입력 읽기에 공유 규칙 `select_counted_rows`를 연결해 고쳤습니다. 규칙은 (날짜, 메뉴)마다 가장 높은 순위 원천 하나만 셉니다. 기본 순위는 POS, 파일, 수기 순입니다. 격리된 POS 행은 활성 원천으로 보지 않으며, 정정(`manual_attestation`)은 항상 더합니다. 낮은 순위 행은 지우지 않고 대사용으로 남깁니다. 순위는 상수이고 함수가 순서를 인자로 받으므로 매장별 설정으로 넓힐 수 있습니다.
2. 원천 분류. `pos`(POS 값 집합), `file_import`(`source='csv'`), `manual_entry`(`user_input`과 모르는 값), `correction`(`manual_attestation`). POS 값 집합은 `finance._POS_SOURCE_VALUES`와 같아야 하며 시험이 같은 값인지 대조합니다.
3. 미리보기는 상태가 없습니다. 미리보기는 아무것도 쓰지 않습니다. 확정은 파일 바이트와 `approval_digest`(파일, 매장, 원천 이름, 열 매핑, 행에 대한 sha256)를 다시 받아 일치할 때만 처리합니다. 원본 바이트는 확정 때만 저장합니다. 권한 확인(`find_batch`)이 내용 오류보다 먼저 일어납니다.
4. 멱등. 행 키는 `file-import:` 접두에 sha256(KEY_VERSION, store_id, 원천 이름 키, 행 식별자)입니다. 행 식별자는 `source_row_id` 열이 매핑돼 있으면 그 값이고, 없으면 내용 해시와 같은 내용의 등장 순번입니다. 배치 유일 키는 `(tenant, store, file_sha256, source_label_key)`이며, 같은 파일을 다시 확정하면 `deduplicated=true`로 기존 배치를 돌려주고 새 행은 0입니다. 동시에 같은 확정이 오면 pg advisory lock으로 직렬화하고, 삽입은 `INSERT ... ON CONFLICT DO NOTHING RETURNING`입니다.
5. 형식은 근거가 있는 것만. `storeos-sales-csv-v1`(운영 스크립트 형식과 같은 열, verified), `tossplace-local-contract-draft-v1`(draft, 열 이름은 `map_tossplace_sales`의 키만), `smartstore-payout-export`(needs_sample, 정산 기준, 별칭 없음, 가져오기 불가), `custom-mapping-v1`(점주가 열을 직접 지정). 제공자 열 이름을 지어내지 않았습니다. 정산(지급) 파일은 판매 원장에 들어가지 않습니다(PLAN_69 §0.1).
6. 한계. 1MiB, 1000행, UTF-8(BOM 허용)에 cp949 대체, 날짜는 엄격한 `YYYY-MM-DD`이고 미래 날짜(KST 기준 오늘 이후)는 거절, 수량은 양의 정수, 금액은 0 이상 정수 원화(쉼표 허용). XLSX와 PDF는 보안 검토 전이라 받지 않습니다.
7. 대사 상태. 날짜: `no_data/single_source/match/difference/missing_source`. 메뉴: `single_source/match/difference/missing_in_source`. 금액: 모든 활성 원천이 금액을 줄 때만 비교하고 아니면 `not_comparable`. 대사 기간은 최대 62일입니다.
8. 거버넌스 분류. 새 종류 `sales_file_import_batches`(매니페스트와 파기). 행 표는 `ON DELETE CASCADE`로 함께 지워집니다. 종류 이름이 표 이름과 같아야 하는 이유는 `app.reject_purged_resource_restore`가 종류를 `TG_TABLE_NAME`에서 얻기 때문입니다. 원본 바이트는 반환 파일에서 제외합니다(`original_file` 열 제외). `sales` 행은 기존 `sales` 종류가 따로 파기하며, 가져오기 행에서 `sales`로 외래 키는 두지 않았습니다. 해지(offboarding) 쓰기 차단 트리거와 복원 차단 트리거를 0256에 넣었습니다.
9. RLS. `tenant_isolation` 정책(`app.current_tenant_id()`), 권한은 SELECT/INSERT/DELETE만 주고 UPDATE는 주지 않으며, 갱신 거절 트리거를 추가했습니다. 읽기 역할은 owner, hq_admin, store_manager, auditor이고 쓰기는 앞의 세 역할입니다. 매장 범위(`require_store_in_scope`)와 기능 게이트(F05)를 확인합니다.
10. 웹. 설정 아래 `/settings/sales-import`(파일 올리기, 열 매핑, 미리보기, 확정, 이력, 원천별 대사). BFF는 data-return 방식의 자기 완결 전달 도우미이고 경로는 이름 있는 `path:` 리터럴이라 `test_bff_backend_path_parity.py`가 검사합니다. 라벨 표는 `test_sales_import_vocab_parity.py`가 백엔드 열거형과 맞대며 라벨 센서의 상한 27을 올리지 않았습니다. 날짜 도우미는 기존 `business-date.ts`의 `seoulDate`를 재사용합니다(`display-date` 단일 출처 센서 때문).
11. K07 사건. 가져온 행은 영수증(source-receipt) 사건을 내보내지 않으므로, 가져오기 직후 매니저 에이전트가 마진을 다시 관찰하지 않습니다(7절).

## 4. 변경 파일

새 파일(작업 트리 `C:/Users/aquap/.codex/worktrees/p71-l1import`):
- 도메인: `src/domain/value_objects/sales_import.py`, `src/domain/services/sales_source_reconciliation.py`, `src/domain/interfaces/ports/sales_import.py`
- 응용: `src/application/use_cases/sales_import.py`
- 인프라: `src/infrastructure/persistence/sales_import_repository.py`, `src/infrastructure/composition/sales_import.py`, `src/infrastructure/api/sales_imports.py`
- 마이그레이션: `src/infrastructure/persistence/migrations/0254_p71_sales_file_import_batches.sql`, `0255_p71_sales_file_import_rows.sql`, `0256_p71_sales_file_import_governance.sql`
- 시험: `test/unit/domain/test_sales_import.py`, `test/unit/domain/test_sales_source_reconciliation.py`, `test/unit/application/test_sales_import_service.py`, `test/integration/test_sales_import_pg.py`, `test/integration/test_sales_import_governance_pg.py`, `test/harness/test_sales_import_governance_registration.py`, `test/harness/test_sales_import_vocab_parity.py`
- 웹: `web/lib/sales-import.ts`(+`.test.ts`), `web/lib/sales-import-bff.ts`(+`.test.ts`), `web/app/api/finance/sales-imports/route.ts`, `.../preview/route.ts`, `.../formats/route.ts`, `.../[batchId]/route.ts`, `web/app/api/finance/sales-reconciliation/route.ts`, `web/components/SalesImportWorkspace.tsx`(+`.module.css`, `.test.tsx`), `web/app/settings/sales-import/page.tsx`
- E2E(작성만, 미실행): `e2e/tests/sales-import.spec.ts`

공용 파일 변경은 8절에 함수 단위로 적었습니다.

## 5. RED 증거

- 도메인 단위: `scratchpad/l1import_red_unit_domain.log` - 구현 모듈이 없어 수집 오류 2건(`2 errors in 0.47s`, Interrupted).
- PG: `scratchpad/l1import_red_pg1.log` - `3 failed, 9 passed, 1 error in 181.62s`. 실패에는 같은 메뉴를 POS와 파일로 넣은 마진 이중 집계 시험 2건(규칙을 `_read_inputs`에 연결하기 전)이 들어 있습니다.
- 웹 컴포넌트: `scratchpad/l1import_vitest_red_component.log` - 컴포넌트 없음으로 실패(tests 0).
- 거버넌스 PG의 RED는 따로 저장하지 않았습니다(7절).

## 6. GREEN 증거

모든 PG 명령은 `source scratchpad/l1import-env.sh` 뒤 `uv run --frozen --no-sync pytest`로 실행했습니다(`-q` 미사용).
- 도메인: `56 passed` (`l1import_green_unit_domain1.log`). 응용: `11 passed` (`l1import_green_unit_app1.log`).
- PG 가져오기: `13 passed in 136.79s` (`l1import_green_pg1.log`). 거버넌스 PG: `2 passed` (`l1import_gov_pg2.log`).
- 마지막 단위·하네스 묶음(도메인 2, 응용 1, 거버넌스 등재, 어휘 대조, finance API): `83 passed`, exit 0 (`l1import_final_unit.log`).
- 마진·POS 회귀 묶음: `156 passed, 1 failed` (`l1import_regress_fin1.log`). 실패 1건은 `test_finance_api.py`의 `/v1/finance/sales-imports` 부재 단언이었고, 의도한 변경이라 단언을 긍정 확인으로 바꿨습니다. 이후 해당 파일은 위 `83 passed`에 포함되어 통과합니다.
- 하네스: `167 passed in 49.40s` (`l1import_harness1.log`, 경계 센서 포함).
- 웹: 신규 vitest 라이브러리 11, BFF 6, 컴포넌트 11 통과. 전체 vitest 마지막 실행 `305 passed | 3 skipped (308 files), 3704 passed | 6 skipped`, exit 0 (`l1import_vitest_full2.log`). 첫 전체 실행의 3건 실패(`display-date` 단일 출처, `icon-vocab` 중복, `live-region` aria-busy)는 `business-date` 재사용, 아이콘 `sync`, 로딩 문구의 `role="status" aria-busy`로 고쳤습니다.
- `pnpm --dir web run typecheck` exit 0, ESLint exit 0, e2e `tsc --noEmit` exit 0, 폰트 서브셋 `--check` exit 0 (`web`에서 실행).
- 정적 검사: `ruff check`와 `ruff format --check`는 변경 파일 전부 통과(마지막 서식 보정 후 재확인), `mypy` 12개 소스 `Success: no issues found`.
- 예외: 마지막 PG 묶음(`l1import_final_pg.log`)에서 `16 passed, 2 failed`입니다. 실패 2건은 `test_db_isolation_covers_every_table.py`이며, 목록에 없다고 지적된 표는 `agent_manager_morning_*`, `agent_manager_native_*`, `manager_staff_contact_*` 8개입니다. 이 작업의 표(`sales_file_import_*`)는 포함되지 않습니다. 해당 표는 0196~0224 마이그레이션에서 왔으며 작업 트리 기반의 `test/conftest.py`가 아직 등재하지 않은 것입니다. 이 작업이 만든 실패가 아니라 기반의 기존 실패로 판단하지만, 기반 트리에서 별도로 재현하지는 않았습니다.

## 7. 미완료·위험

- 정산(지급) 파일 가져오기와 입금 대사는 하지 않았습니다. 대표 파일이 필요합니다(PLAN_69 P69-W01). 스마트스토어 형식은 `needs_sample`로 등재만 했습니다.
- 어떤 공급자의 실제 내보내기 형식도 검증하지 못했습니다. 토스플레이스 형식은 draft이며 점주가 열을 직접 지정하는 경로가 현재의 실사용 경로입니다.
- 원천 우선순위는 상수입니다. 매장별 설정은 없습니다(함수는 순서 인자를 받음).
- 가져온 행이 K07 영수증 사건을 내지 않아 매니저 에이전트가 가져오기 직후 마진을 자동 재관찰하지 않습니다.
- XLSX와 PDF는 받지 않습니다(보안 검토 필요). cp949 판별은 가정입니다.
- 거버넌스 PG의 RED 증거를 따로 저장하지 않았습니다(GREEN만 있음).
- Playwright 명세 `e2e/tests/sales-import.spec.ts`는 작성만 했고 실행하지 않았습니다. 시드 `phase2-ready`가 점주와 매장을 돌려주는지, 확정 버튼 이름 정규식이 맞는지는 첫 실행에서 확인해야 합니다.
- `sales` 행의 파기는 기존 `sales` 종류가 따로 처리합니다. 가져오기 배치 파기 시 `sales` 행이 남을 수 있으므로 점주 해지 시 두 종류가 함께 파기되는지 통합 때 확인해야 합니다.
- PG 시험은 공유 클러스터에서 가끔 `max_locks_per_transaction` 메모리 부족이 납니다. 환경 경합이며 재실행하면 통과했고, 시험 실행이 겹치지 않아야 합니다.

## 8. 통합 시 주의

공용 파일 변경 구간(파일과 함수 단위):
- `src/infrastructure/api/finance.py`: import `select_counted_rows` 추가, `PostgresFinanceService._read_inputs` 마지막에서 매출 행을 `select_counted_rows([...])`로 거른 뒤 반환. (마진 매출 입력은 이 함수 하나입니다.)
- `src/infrastructure/api/main.py`: `SalesImportService`, `create_sales_import_router`, `build_default_sales_import_service` import. `create_app`에 `sales_import_service` 인자와 기본 조립(`pos_reconciliation_service` 뒤), `include_router(create_sales_import_router(...))`(POS 대사 라우터 뒤).
- `src/domain/services/governance.py`: `ALLOWED_MANIFEST_KINDS`, `ALLOWED_PURGE_KINDS`에 `"sales_file_import_batches"`.
- `src/infrastructure/governance/store.py`: `_MANIFEST_QUERIES`, `_PURGE_QUERY_BY_KIND`, `_LOCAL_PURGE_TABLES`, `_tenant_query_for_kind`의 표 쿼리에 `sales_file_import_batches` 항목.
- `src/infrastructure/governance/return_artifact.py`: `RETURN_SOURCES["sales_file_import_batches"]`(배치는 `original_file` 제외, 행은 `("batch_id","row_no")`).
- `web/lib/data-return.ts`: `RETURN_KIND_LABELS`에 라벨 한 줄.
- `test/conftest.py`: `_DB_TABLES` 맨 앞에 `sales_file_import_rows`, `sales_file_import_batches`. 같은 파일에 기반 트리의 다른 미커밋 변경(agent_manager_*, grants_catalog_revisions)이 섞여 있으니 내 두 줄만 옮깁니다.
- `test/unit/api/test_finance_api.py`: `/v1/finance/sales-imports` 부재 단언을 POST 존재와 확정 스키마의 `approval_digest` 필수 확인으로 교체.
- `web/lib/settings-nav.ts`: 항목 `sales-import`(화면 `W-SALES-IMPORT`, 아이콘 `sync`, 그룹 `place`, upstream `/api/finance/sales-imports`).
- `e2e/qa/screens.manifest.ts`: `/settings/sales-import` 항목.
- 마이그레이션 번호 0254~0256만 사용했습니다. 0001~0191은 건드리지 않았습니다.
- `web/lib/api/generated.ts`와 `web/app/fonts/subset/*`는 텍스트 병합하지 말고 병합 후 다시 생성합니다(OpenAPI 생성 스크립트, `web`에서 `node scripts/build-font-subsets.mjs`).
- `git status`에서 거버넌스 파일 일부(`manager_data.py`, `0211_governance_manager_data_fences.sql`, `test_governance_purge_effects_pg.py`, `test_governance_manager_scope*`, `test_governance.py`, `data-return.test.ts` 등)가 변경으로 보이지만 기반 복사본의 미커밋 변경이고 이 작업이 만든 것이 아닙니다.
- 기존 운영 스크립트 `scripts/ops/import_manual_sales_csv.py`는 그대로이며 다른 키 이름공간(`file-import:` 접두)을 씁니다.
