# 흐름 l7tax 보고서 (F027 세무 담당자 전달 파일 / F034·F050 이카운트 파일 형식 / F029 전자세금계산서 포트)

상태: 완료. 최종 게이트 결과는 5절에 있습니다.
작업 트리 `C:/Users/aquap/.codex/worktrees/p71-l7tax`, 전용 DB `storeos_p71_l7tax`, 환경 스크립트 `scratchpad/l7tax-env.sh`, migration 0273 한 개만 사용(0274 미사용).
시작 시 작업 트리에 없는데 `git ls-files`에 남은 파일 115개를 `git rm --cached`로 인덱스에서 뺐습니다(작업 파일은 건드리지 않음).

## 1. 목표
- F027: 연동 없이 기간(최대 62일)의 매출·매입·비용 자료를 세무 담당자에게 넘길 CSV로 만드는 읽기 전용 기능. 숫자는 마진 화면과 같은 함수로 만들어 화면과 파일이 다를 수 없게 함. API와 설정 화면 포함.
- F034: 이카운트 발주 내보내기 파일 형식(열 이름과 순서를 점주가 설정, 기본 열 이름은 추정값 표시). 기존 발주안 내보내기에 `ecount_csv` 형식으로 얹음. 화면 포함.
- F050 위의 이카운트 재고 가져오기 매핑: F050 한도·인코딩·오류 코드를 재사용한 재고 파일 미리보기 API(열 이름 설정 가능, 추정값 표시). 확정은 기존 재고 스냅샷 API(`sourceMode=CSV`)가 하도록 후보 줄과 멱등 키만 돌려줌. 화면은 만들지 않음(6절).
- F029: 전자세금계산서 발행 요청·상태 조회 포트, DTO, 승인·멱등 규칙을 가진 유스케이스, 고정 응답 대역 시험. 어댑터와 API 라우트는 만들지 않음.

## 2. 설계 결정
### F027
1. 기존 구현 없음 확인: `tax_review_packages`는 PLAN70 Phase 2에서 지워졌고(0177) 전달 파일 use case와 API는 없었습니다. 새로 만들었습니다.
2. 숫자 정의 일치: 저장소가 일별 줄을 `PostgresFinanceService.margins_from_cursor`(마진 화면의 읽기 모델)로 만들고, 금액 열 합계·원가 없는 메뉴 수량만 같은 `_read_inputs`/`_normalize_sales`로 보충합니다. 판매 원천 우선순위(F051 `select_counted_rows`)는 `_read_inputs`에서 이미 적용됩니다. PG 시험이 기간 합계를 `/v1/finance/margins` 일별 값의 합과 대조합니다.
3. 금액 열 규칙: `금액_원`은 구분마다 한 기준(매출=판매가 설정 x 수량, 비용=설정 기반 추정, 매입=발주 제안 단가 x 입고 수량). 기록된 결제 금액은 `대조_금액_원` 열의 점검 행에만 둡니다. 열을 합산해도 이중 계산이 생기지 않습니다.
4. 빠진 자료는 0원이 아니라 점검 행과 gap 코드: `no_sales_day`, `partial_day`, `invalid_sales_rows`, `menu_not_priced`, `amount_missing_rows`, `sales_amount_differs`, `purchase_cost_missing`, `arrival_discrepancy`, `no_purchase_records`, `fixed_cost_not_set`. 지난 날짜의 `stale_*` 경고는 결함이 아니므로 완료 판정에서 제외합니다.
5. 안내 행 3개로 참고 자료, 신고 아님, 전문가 검토 전을 파일 안에 밝힙니다. 응답에 `professional_review_done=false`, `external_effect_count=0`. 화면은 항상 같은 문구를 보여줍니다.
6. CSV 수식 주입 방어(`= + - @ 탭 CR` 시작 문자열 앞에 `'`, 공용 `csv_safety.safe_cell`), UTF-8 BOM, CRLF. 해시는 내려받는 바이트 기준이며 미리보기와 다운로드가 같은 값입니다. BFF는 BOM을 지키려고 바이트를 그대로 전달합니다.
7. 권한은 마진 읽기와 같습니다(owner, hq_admin, store_manager, auditor, 매장 범위, F05 게이트). 경로가 `/v1/finance/` 아래라 `F05_MARGIN_GUARD`가 자동으로 잠그므로 `feature_flags.py`는 고치지 않았습니다.
8. 기간 규칙: 시작이 끝보다 늦으면 거절, 양 끝 포함 62일 초과 거절, KST 오늘 이후 날짜 거절.
9. 서버는 어디에도 보내지 않고 어디에도 쓰지 않습니다(시험으로 고정). 승인·제한 공유·수령 확인(PLAN71 F027 원문의 후반부)은 범위 밖입니다(6절).
### F034
1. 기존 `POST /v1/order-proposals/{id}/export`에 `format=ecount_csv`와 선택 필드 `ecountColumns`(열 필드와 이름 목록)를 더했습니다. 같은 기록(`order_proposal_exports`), 같은 멱등 키 규칙, 같은 사례 전이를 씁니다. 응답에 `header_basis`(`assumed`/`custom`)와 `format_key`가 붙고 `external_order_performed=false`, `PROPOSAL_ONLY`는 그대로입니다.
2. 열 설정은 DB를 읽기 전에 검증합니다(잘못된 설정이 기록을 남기지 않음). 열 필드 8개(일자, 공급사 코드, 품목 코드, 수량, 단위, 단가, 금액, 적요), 이름 1~40자, 중복 불가, 기본값과 완전히 같을 때만 `assumed`.
3. 단가가 없는 줄은 0원이 아니라 빈 칸. 공급사 코드와 품목 코드 등 모든 셀에 수식 주입 방어.
4. 설정 저장은 서버 표 없이 브라우저 localStorage(try/catch)에 둡니다. 서버 영속 설정이 필요하면 배정된 0274를 쓸 수 있습니다(6절).
5. migration 0273은 `order_proposal_exports.format` 검사 제약을 `csv,text,ecount_csv`로 넓힙니다(제약 이름을 찾아 지우고 다시 추가).
### F050 위의 이카운트 재고 가져오기 매핑
1. F050의 상수와 오류 열거형(`MAX_FILE_BYTES`, `MAX_DATA_ROWS`, `FileError`)과 같은 인코딩 규칙(UTF-8, 실패하면 cp949)을 재사용합니다.
2. 필수 열 3개(품목 코드, 재고수량, 단위), 선택 열 2개(단가, 일 사용량). 기본 열 이름이 파일에 있으면 자동 인식해 `assumed_headers`로 표시하고, 없으면 `mapping_required`로 막고 점주가 열을 직접 지정(`custom`).
3. 소수 수량, 음수 재고, 빈 값, 같은 파일 안의 중복 품목 코드, 단위 누락·초과는 행 오류로 돌려주고 반올림·환산하지 않습니다.
4. 파일에 없는 단가와 일 사용량은 지어내지 않습니다. 후보 줄에는 0과 신뢰도 0.5를 넣고 `unit_cost_missing`, `daily_usage_missing` 경고로 드러냅니다.
5. 멱등 키와 출처 표시가 파일 해시에서만 나옵니다(`ecount-file:<store>:<sha256>`). 같은 파일을 다시 확정해도 기존 스냅샷 유일 제약이 막습니다.
6. 응답은 다른 재고 API와 같은 `{status, item}` 봉투입니다(봉투 센서가 요구). DB를 읽지도 쓰지도 않으며 역할(owner, hq_admin, store_manager)과 신원의 매장 범위만 확인합니다. 최종 권한 판정은 확정 때 기존 스냅샷 API가 합니다.
### F029
1. 값 객체: 사업자등록번호 검사 숫자 검증(합성 번호로만 시험), 당사자, 품목, 초안. 세액은 계산하지 않고 호출자 값을 합산합니다(세금 계산은 F028의 몫). 영세율이면 세액 0, 공급자와 공급받는자는 달라야 함.
2. 승인에 묶는 내용 해시(`canonical_payload_hash`)와 관리 키(승인 id와 해시에서만 나오는 24자).
3. 유스케이스 `TaxInvoiceIssuer`: 승인 없음, 점주가 아닌 역할, 유효 기간 밖, 승인 뒤 내용 변경은 모두 `ApprovalRequired`(PermissionDenied 계열)이며 공급자를 부르지 않습니다. 원장 `claim`이 같은 키의 점유를 한 번만 허락합니다.
4. 응답 유실(재시도 가능 오류, 예기치 않은 예외, 다른 키에 대한 응답)은 `OUTCOME_UNKNOWN`으로 기록하고 `OutcomeUnknown`을 냅니다. 다음 시도는 새로 발행하기 전에 `get_status`로 확인하고, 공급자에 문서가 있으면 다시 발행하지 않습니다. 없으면 `reclaim`(원자적 재점유)을 이긴 한 호출자만 다시 보냅니다.
5. 접수(`accepted`)와 국세청 전송 완료를 구분합니다. `nts_confirmed`는 승인번호가 있을 때만 참입니다.
6. 포트는 `issue`, `get_status` 두 동작뿐이고 홈택스 수집은 없습니다(시험으로 고정). 어댑터, 영속 원장, HTTP 라우트는 만들지 않았습니다.

## 3. 변경 파일
새 파일(작업 트리 기준):
- 도메인: `src/domain/services/tax_handoff.py`, `src/domain/services/csv_safety.py`, `src/domain/value_objects/ecount_files.py`, `src/domain/value_objects/tax_invoice.py`, `src/domain/interfaces/ports/tax_handoff.py`, `src/domain/interfaces/ports/tax_invoice.py`
- 응용: `src/application/use_cases/tax_handoff.py`, `src/application/use_cases/tax_invoice.py`
- 인프라: `src/infrastructure/persistence/tax_handoff_repository.py`, `src/infrastructure/composition/tax_handoff.py`, `src/infrastructure/api/tax_handoff.py`, `src/infrastructure/api/ecount_files.py`
- 마이그레이션: `src/infrastructure/persistence/migrations/0273_p71_order_export_ecount_format.sql`
- 시험(Python): `test/unit/domain/test_tax_handoff.py`, `test_ecount_files.py`, `test_tax_invoice.py`, `test/unit/application/test_tax_handoff_service.py`, `test_tax_invoice_issuer.py`, `test/unit/api/test_ecount_files_api.py`, `test/integration/test_tax_handoff_pg.py`, `test_ecount_order_export_pg.py`, `test/harness/test_tax_handoff_vocab_parity.py`, `test_ecount_vocab_parity.py`
- 웹: `web/lib/tax-handoff.ts`(+`.test.ts`), `web/lib/tax-handoff-bff.ts`(+`.test.ts`), `web/app/api/finance/tax-handoff/route.ts`, `web/app/api/finance/tax-handoff/file/route.ts`, `web/components/TaxHandoffWorkspace.tsx`(+`.module.css`, `.test.tsx`), `web/app/settings/tax-handoff/page.tsx`, `web/lib/ecount-files.ts`(+`.test.ts`), `web/components/EcountOrderExport.tsx`(+`.test.tsx`)

기존 파일 변경(공용 파일 포함, 함수 단위는 7절):
- `src/infrastructure/api/internal_operations.py`: `EcountColumnBody` 추가, `OrderProposalExportBody`(`format`에 `ecount_csv`, `ecountColumns`, 검증기), `export_order_proposal`(열 검증, 렌더, 응답 `header_basis`/`format_key`), 내보내기 라우트 전달
- `src/infrastructure/api/main.py`: 세무 전달 서비스 인자와 조립, 두 라우터 등록
- `web/lib/manager-bff.ts`(`order-export` 본문 검증), `web/lib/feature-vocab.ts`(내보내기 형식 라벨), `web/lib/order-actions.ts`(`exportBody` 선택 인자), `web/components/OrderProposalActions.tsx`(패널 한 줄), `web/lib/settings-nav.ts`(설정 항목), `e2e/qa/screens.manifest.ts`(경로 한 줄)
- 센서 등재(해당 센서가 요구): `test/harness/test_korea_timezone_single_source.py`(`_SQL_SITES`에 저장소), `test/harness/test_declared_surface_has_a_runtime_path.py`(`_UNWIRED_USE_CASES`의 `tax_invoice`, `_PORTS_WITHOUT_AN_ADAPTER`의 두 포트, 사유 포함), `test/harness/test_contract_enum_label_parity.py`(내보내기 형식 정본을 0273까지 읽음)
- 생성물: `web/lib/api/generated.ts`(재생성), `web/app/fonts/subset/*`(`build-font-subsets.mjs --check` 통과, 변경 없음)

## 4. RED 증거
- F027 도메인: `scratchpad/l7tax-red-domain1.log` 구현 모듈 없음 수집 오류(exit 2). 응용: `l7tax-red-app1.log` 수집 오류(exit 2).
- F027 PG: 구현 후에 시험을 작성했으므로 정식 RED는 없습니다. 대신 변이 시험으로 시험이 결함을 잡는지 확인했습니다. 저장소에서 `sales_krw=line.sales_krw + 1`로 바꾸자 `23503 == 23500`으로 2건 실패(`l7tax-mut1.log`), 원복 후 통과.
- F027 웹: BFF `l7tax-red-web1.log`(모듈 없음), 컴포넌트 `l7tax-red-web2.log`(컴포넌트 없음 실패). 순수 규칙 `tax-handoff.ts`는 구현을 먼저 썼고 시험이 뒤따라 정식 RED가 없습니다.
- F034/F050 도메인: `l7tax-red-ecount1.log` 모듈 없음. F034 PG: `l7tax-red-ecount-pg1.log` = 4 failed, 2 passed(`ecount_csv`가 `Literal`에 없어 422/KeyError). 재고 미리보기 API: `l7tax-red-ecount-api1.log` 수집 오류. 웹 열 설정: `l7tax-red-web3.log`(모듈 없음), 패널 `l7tax-red-web4.log`(7 failed).
- F029: `l7tax-red-f029.log` 모듈 없음 수집 오류(2 errors).
- 변이 시험(`scratchpad/l7tax_mutate.py`, 결과 `l7tax-mutation.log`): 승인 해시 대조 삭제, 점주 역할 대조 삭제, 상태 확인 없이 재발행, CSV 수식 방어 삭제 4건 모두 시험이 실패(CAUGHT, survivors=0).

## 5. GREEN 증거
모든 Python 실행은 `uv run --frozen --no-sync`, 환경은 `scratchpad/l7tax-env.sh`(전용 DB `storeos_p71_l7tax`), pytest는 `-q` 없이 실행했고 종료 코드는 파이프 없이 직접 확인했습니다. 로그는 모두 `scratchpad/` 아래에 있습니다.

| 게이트 | 결과 | 로그 |
|---|---|---|
| `test/harness` 전체 | 915 passed, 2 skipped, exit 0 | `l7tax-harness4.log` |
| 단위 시험(`test/unit` 영향 디렉터리 전체) | 947 passed, exit 0 | `l7tax-unit-final.log` |
| PG 시험(F027 9건, F034 6건, 관련 회귀 포함) | 48 passed, exit 0 | `l7tax-pg-final1.log` |
| PG 회귀 `test_sales_import_pg.py` + `test/security/test_f07_inventory_proposal_security.py` | 15 passed, exit 0 | `l7tax-pg-final2.log` |
| web vitest 전체 | 322 files / 4009 tests passed | `l7tax-vitest-full2.log` |
| web typecheck(`tsc --noEmit`) | exit 0 | `l7tax-tsc3.log` |
| e2e `tsc --noEmit` | exit 0 | `l7tax-e2e-tsc.log` |
| web 전체 lint(`pnpm run lint`) | exit 0, 오류 0, 경고 34건(상한 `--max-warnings 35`) | `l7tax-lint-full.log` |
| ruff check, ruff format --check, mypy | 모두 이상 없음 | `l7tax-mypy1.log`, `l7tax-green-*.log` |
| OpenAPI `generate_openapi_types.py --check` | 최신 상태 | `l7tax-green-*.log` |
| `node scripts/build-font-subsets.mjs --check` | 통과 | `l7tax-green-*.log` |

- 62일 기간 파일 생성 시간은 작은 시드에서 한 번 잰 0.9초입니다. 한 번의 표본이므로 성능 측정이 아닙니다.
- 변이 시험 4건은 모두 시험이 잡았습니다(4절).
- 전체 스위트(`pytest` 전체, Playwright)는 지시에 따라 실행하지 않았습니다.

## 6. 미완료·위험
1. 이카운트 재고 가져오기는 API만 있고 화면이 없습니다. 점주가 파일을 올려 미리보는 화면은 후속 작업입니다.
2. 이카운트 열 설정은 브라우저 localStorage에만 저장합니다. 다른 기기나 직원과 공유하려면 서버 설정이 필요하며 배정된 0274를 쓸 수 있으나 이번에는 만들지 않았습니다.
3. F029는 포트, DTO, 유스케이스, 대역 시험까지만 구현했습니다. 실제 팝빌 어댑터, 영속 원장, HTTP 라우트는 없습니다. 승인 근거는 점주 승인 기록(durable runtime outbox)이어야 하며 요청 본문으로 받는 라우트는 승인 위조 위험이 있어 열지 않았습니다. 미연결 상태는 하네스 센서에 사유와 함께 등재했습니다.
4. PLAN71 문서의 F029는 견적·미수금 기능이고, 이 흐름이 말하는 F029는 지시문의 전자세금계산서 포트입니다. 번호 의미가 다르므로 통합 시 혼동하지 않아야 합니다.
5. F027의 승인, 제한 공유, 수령 확인(PLAN71 F027 원문의 후반부)은 만들지 않았습니다. 이번 파일은 읽기 전용 생성과 내려받기까지입니다.
6. 이카운트 실제 양식은 확인하지 못했습니다. 모든 기본 열 이름은 추정값이며 화면과 응답에 추정으로 표시됩니다.
7. F027 PG 시험과 `tax-handoff.ts` 순수 규칙 시험은 구현 뒤에 작성해서 정식 RED가 없습니다. 대신 변이 시험으로 보완했습니다.
8. Playwright spec은 작성하지 않았고 실행하지도 않았습니다(`e2e/qa/screens.manifest.ts`에 경로만 등재).
9. 매입은 발주 제안 단가 x 입고 수량 추정이며 실제 세금계산서·영수증 금액이 아닙니다. 안내 행과 점검 행으로 밝혔지만 세무 담당자가 오해할 여지는 남습니다.
10. 같은 DB를 쓰는 다른 PG 시험(f07 등)과 병렬 실행하면 충돌할 수 있어 순차 실행했습니다.

## 7. 통합 시 주의
- 공용 파일 변경 위치:
  - `src/infrastructure/api/main.py`(CRLF 파일): import, `create_app`의 `tax_handoff_service` 인자와 기본 조립, `include_router` 두 줄(`create_tax_handoff_router`, `create_ecount_files_router`).
  - `src/infrastructure/api/internal_operations.py`: `EcountColumnBody`, `OrderProposalExportBody`(`format`, `ecount_columns`, 검증기), `export_order_proposal`, 내보내기 라우트 전달부.
  - `web/lib/manager-bff.ts`의 `order-export`, `web/lib/feature-vocab.ts`의 `EXPORT_FORMAT_LABEL`, `web/lib/order-actions.ts`의 `exportBody`, `web/components/OrderProposalActions.tsx`, `web/lib/settings-nav.ts`, `e2e/qa/screens.manifest.ts`.
  - 센서 등재: `test_korea_timezone_single_source.py`, `test_declared_surface_has_a_runtime_path.py`, `test_contract_enum_label_parity.py`.
- `web/lib/api/generated.ts`는 텍스트로 병합하지 않습니다. 병합 뒤 `uv run --frozen --no-sync python scripts/tools/generate_openapi_types.py`로 재생성하고 `--check`로 확인합니다. `pnpm api:check`는 잘못된 python을 쓰므로 uv 경로로 확인합니다. 그리고 `node scripts/build-font-subsets.mjs --check`도 실행합니다.
- migration 0273은 `order_proposal_exports.format` 검사 제약을 교체합니다. 같은 표를 건드리는 다른 흐름의 마이그레이션과 순서가 중요합니다. 번호가 충돌하면 번호만 바꾸고 `test_contract_enum_label_parity.py`의 `_ECOUNT_EXPORT_MIGRATION` 경로도 함께 고칩니다. 0274는 쓰지 않았습니다.
- 신규 라우트 `GET /v1/finance/tax-handoff`, `GET /v1/finance/tax-handoff/file`, `POST /v1/inventory/ecount-file-preview`는 등록부 센서(봉투, BFF 경로 일치, 라벨 상한 27, 설정 항목, 아이콘 어휘)를 통과했습니다. 다른 흐름이 라벨 표나 설정 항목을 늘렸다면 라벨 상한(27)과 아이콘 중복을 다시 확인합니다.
- `/v1/finance/` 경로는 F05 플래그가 자동으로 잠그므로 `feature_flags.py`를 고치지 않았습니다. 다른 흐름이 이 접두사의 게이트를 바꾸면 영향을 받습니다.
- Popbill 어댑터를 만들 때 `_UNWIRED_USE_CASES["tax_invoice"]`와 `_PORTS_WITHOUT_AN_ADAPTER`의 `TaxInvoiceProvider`, `TaxInvoiceLedger` 항목을 지워야 센서가 맞습니다.
- 시작 시 작업 트리에 없는 추적 파일 115개를 `git rm --cached`로 인덱스에서 뺐습니다. 통합 시 이 인덱스 변화를 그대로 가져가지 않도록 주의합니다. 커밋과 푸시는 하지 않았습니다.
- docs 경로: 이 흐름은 docs 파일을 만들거나 고치지 않았습니다. 따라서 옮겨야 할 docs 경로는 없습니다.
