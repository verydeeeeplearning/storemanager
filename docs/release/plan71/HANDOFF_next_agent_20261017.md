# PLAN71 — 다른 PC에서 이어가기

2026-10-17 사용자가 다른 PC에서 개발을 이어가기 위해 원격 저장소 push를 지시했습니다. `5b4b157a`를 원격 인계 브랜치에 올린 뒤 사용자가 같은 Agent의 구현 계속을 지시했습니다. 그 이후의 최신 진행은 바로 아래 재개 현황과 [진행 기록](runs/r3b-r5-20261016/progress.md)을 따릅니다. 제품 전체의 완료·배포·운영 인수로 표시하지 않습니다.

**같은 PC에서 재개한 현재 상태:** 분할 배분의 자기 pending 중복 경쟁, frozen policy의 선택/nullable 인자, BFF·화면 로딩 경계를 수정했습니다. 변이 16개와 전체 검사 수리의 추가 변이 4개를 검출하고 복원했습니다. 후보 2의 실 PG 233개가 통과했고, 첫 전체 검사의 20개 실패와 새 회귀 4개도 수정 후 통과했습니다. 후보 3의 넓은 실 PG는 343개 통과·준비 자료의 시각 오류 1개입니다. 시각 대역을 고친 관련 PG 26개가 통과했으며 이 수를 중복 합산하지 않습니다. 후보 5의 **최종 `verify:full`과 브라우저 9개가 모두 통과**했고, 45개 소스 해시가 실제 L43·전체 검사·브라우저 전후 같습니다. 0342를 DEV/E2E에 공식 적용해 각각 282개 체크섬을 대조했습니다. **0342 이하와 해당 SQL 변이 실행기는 수정·재실행하지 않습니다.** 범위 인수는 [분할·반복 배분 최종 증거](runs/r3b-r5-20261016/inventory-split-final-acceptance.json)를 따릅니다.

최신 실제 모델 인수는 **L43의 내부 분할 배분 범위**입니다. trace 93건과 전체 입력·도구·원장·점주 GET을 대조했고, 5kg을 3kg 배분→잔량 재조회→2kg 배분으로 처리했습니다. 원래 입고 2kg·부족 5kg, 두 대상의 수락 미입고 합계 1kg, 실재고/예약/가용 2/0/2kg과 같은 Case의 후속 예약이 일치합니다. root의 접수 뒤 불필요한 조회와 한도 거절 2건은 미결로 보존합니다. 비용은 L43 187원·누적 7,231원/10,000원입니다. 다음 재이동의 부분/전체 RED 두 건을 확보했지만 0343과 생산 구현은 아직 없습니다. [L43 인수](runs/r3b-r5-20261016/inventory-traces/native-acceptance-L43.json)와 [진행 기록](runs/r3b-r5-20261016/progress.md)을 따릅니다. 아래 2~3절의 원격 인계 당시 수치와 미실행 표시는 그 시점의 이력입니다.

## 1. 시작 위치와 읽는 순서

원격 저장소는 `verydeeeeplearning/storemanager`이며 인계 브랜치는 `codex/plan71-handoff-20261017`입니다. 새 PC에서는 이 브랜치를 checkout한 폴더가 작업 위치입니다. 이전 문서의 `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`와 Desktop 경로는 이전 PC의 위치입니다.

1. 루트 [AGENTS.md](../../../AGENTS.md)와 제품 철학 정본 [MEMORY.md](../../../MEMORY.md)를 읽습니다.
2. [구현 계획 v3.3](AUTONOMOUS_REDESIGN_EXECUTION_20261015.md), [이전 공통 인계](HANDOFF_next_agent_20261016.md), [진행 기록](runs/r3b-r5-20261016/progress.md)을 읽습니다. 현재 상태는 이 문서가 우선합니다.
3. [개발 프로토콜](../../HARNESS_PROTOCOL.md)과 작업별 라우팅 문서를 읽습니다.

사용자 목표는 계획대로 R3-B의 남은 작업부터 R4·R5까지 계속 구현하는 것입니다. 변이점검도 Agent가 수행합니다. 다른 PC로 옮기는 요청 이후 새 실제 모델 실행이나 DEV·E2E migration 적용은 시작하지 않았습니다.

## 2. 인수된 범위와 현재 후보

마지막 실제 모델 인수는 **L42**입니다. root trace `636649fd-277a-503b-8a4f-8f7a39f1bf49`, operational trace `1719fa0f-f599-5d23-a0b1-df8b6a6b1af3`의 수신 77건과 모델 입력·응답, 도구, 원장, 점주 GET을 대조했습니다. 실제 주문 9kg·수락 3kg·입고 2kg·취소 1kg에서 남은 6kg을 한 뒤 기간 수요에 옮겼습니다. 원래 수요의 입고 2kg·부족 5kg을 유지했고 완료로 닫지 않았습니다. 해당 합성 TASK의 미래 예약은 증거 보존 뒤 정리했습니다.

- [L42 인수](runs/r3b-r5-20261016/inventory-traces/native-acceptance-L42.json)
- [같은 당시 후보의 브라우저 8개 통과](runs/r3b-r5-20261016/inventory-demand-preview-browser-acceptance.json)
- [당시 소스 해시](runs/r3b-r5-20261016/inventory-demand-preview-final-candidate.json)

현재 브랜치에는 **그 이후의 0342 분할·반복 배분 후보**가 추가돼 있습니다. L42의 통과를 이 새 코드의 인수로 승계하지 않습니다.

현재 후보는 원래 물리 주문의 잔량 5kg을 뒤 기간 수요에 3kg·2kg으로 나누어 배분합니다. API·native 도구의 `expectedPendingQuantity` / `expected_pending_quantity`는 조회한 전체 잔량이고, 새 선택 필드 `transferQuantity` / `transfer_quantity`는 이번 배분량입니다. 생략하면 전체를 옮깁니다. 일부 배분 뒤 원래 수요를 다시 읽고 갱신된 잔량으로 다음 요청을 보냅니다.

- 0342는 한 물리 공급에 여러 배분을 허용하되 기존 매장·권한·Case lease·위임·납기·단위 검사를 유지합니다.
- 수락 미입고는 원래 할당, 이후 빠른 마감의 배분 순서로 나눕니다. 같은 수락량을 각 배분에서 중복 확정하지 않습니다.
- 실제 입고는 빠른 마감부터 배정·물리 예약하고, 부분 취소는 원래 남은 할당을 반영한 뒤 늦은 마감의 배분부터 해제합니다. 실제 재고 이동은 한 번만 기록합니다.
- 예측은 여러 배분을 각 기간의 물량으로 나누며 전체 주문 잔량을 중복 합산하지 않습니다. native 조회 버전은 `inventory-demand.v6`입니다.
- 이미 배분한 자식 할당의 재이동과 대체품은 계속 미지원입니다. 원래 주문의 아직 배분하지 않은 잔량만 이어서 배분합니다.

주요 변경은 `inventory_pending_reallocations.py`, `inventory_demands.py`, `manager_inventory.py`, `internal_operations.py`, native tool·runtime skill, `InventoryPendingReallocationForm.tsx`, 새 0342 SQL에 있습니다. 새 실제 평가 실행기는 `scripts/dev/r3b_split_reallocation_trace_eval.py`입니다. 새 브라우저 사례는 `e2e/manager/tests/inventory-demand.spec.ts`에 추가했습니다. **이 실행기와 새 브라우저 사례는 아직 실행하지 않았습니다.**

## 3. 이번 후보의 검증 상태

- 분할 요청 4개가 기존 API의 422로 실패하는 RED를 보존했습니다.
- 분할·반복, 수락량 보존, 부분 입고·취소, 원래 할당의 조기 입고, 기간별 예측과 기존 재배분·native 도구를 포함한 **44개가 109.72초에 통과**했습니다.
- 관련 웹 **15개**, 전체 `src` mypy **869개**, 선택 Ruff 검사가 통과했습니다.
- 첫 GREEN 실행의 옛 계약 실패 1개는 보존했습니다. “부분 배분 거절” 대신 “현재 잔량 초과 배분 거절”로 계약을 갱신한 뒤 위 44개가 통과했습니다.
- 직접 SQL로 이미 사용한 물량을 다시 배분하는 것을 막는 추가 2개, OpenAPI 생성·드리프트, 웹/E2E 타입 검사의 최종 결과는 [인계 검증 기록](runs/r3b-r5-20261016/handoff-20261017/checks.json)을 확인합니다.
- **새 후보의 변이점검·복원 회귀 묶음·실제 모델/trace·브라우저·최종 전체 게이트는 미실행입니다.** 다음 Agent가 이 순서로 마무리합니다. 전체 R3-B/R4/R5 완료로 표시하지 않습니다.

검증 로그·JUnit 중 이번 후보를 설명하는 자료는 `runs/r3b-r5-20261016/handoff-20261017/`에 복사합니다. 이전 `tmp/` 전체와 Playwright 임시 결과는 원격 저장소에 넣지 않습니다. 읽기/소유 합성 TASK 정리 보조 도구는 같은 폴더의 `local-support-tools.zip`에 보존합니다. 저장소 루트에 풀면 원래 `tmp/r3b-r5-20261016/` 경로가 생깁니다. 이 도구의 이전 PC `.env` 절대경로·로컬 DB/trace 주소를 새 환경에 맞추고 사용합니다. 새 실행의 증거 파일을 만들며 기존 L42 등 이전 기록을 덮어쓰지 않습니다.

## 4. 새 PC의 환경과 SQL

`uv sync --frozen --group dev`와 루트 및 `web/`의 lock 기반 pnpm 설치를 사용합니다. 설치본은 LangChain 1.3.15, core 1.5.4, LangGraph 1.2.11, Deep Agents 0.7.5였습니다. 새 API를 사용하기 전에 설치본과 공식 문서를 다시 대조합니다.

실제 `.env`, API 키, 인증 세션, DB 볼륨과 self-host trace 서버의 저장 데이터는 Git으로 옮기지 않습니다. `.env.example`과 기존 로컬 환경 문서로 새 PC에서 준비합니다. 앱·평가가 hosted DB를 향하지 않도록 테스트 DSN을 명시합니다.

이전 PC의 소유 PG는 `storeos-r1-pg-20261015`, `127.0.0.1:55570`입니다. Windows 예약 충돌로 사용자가 포트 변경을 허용했습니다. `storeos`는 pytest가 public schema를 초기화하는 폐기 가능 DB이고, `storeos_dev`는 합성 실제 모델, `storeos_dev_plan70_e2e`는 브라우저 DB입니다. 동시에 PG pytest 프로세스를 두 개 실행하지 않습니다. 이전 PC에서는 같은 볼륨의 55470 보관 컨테이너를 함께 시작하면 안 됩니다. 새 PC의 DB와 컨테이너는 별도로 준비합니다.

DEV·E2E에 적용한 마지막 migration은 **0342**이며 각 282개 checksum을 실행 전후 파일과 대조했습니다. 0342 SHA-256은 `1081fab0ca8ef3dbaf376a667efcd206f953c58dfefbbc6b285bd74a8ddf526f`입니다. **0342 이하의 적용 SQL을 고치거나 해당 SQL 변이 실행기를 다시 돌리지 않습니다.** 새 PC의 빈 DB에는 공식 실행기로 이 버전까지 준비합니다. 다음 후보가 추가돼도 그 파일을 인수 전 DEV·E2E에 무심코 전체 적용하지 않습니다. 필요하면 `scripts/db/migrate_storeos.py`의 `apply_migrations(dsn, files=...)`에 인수된 버전까지의 파일만 명시합니다. 새 후보는 검증 뒤 공식 적용과 checksum 증거를 남깁니다.

관측 목적지는 선택된 self-host Langfuse 하나이며 이전 주소는 `http://localhost:3001`입니다. 새 PC에서는 실제 수신을 다시 확인합니다. `actor_id`를 내보내거나 자동 추적을 추가하지 않습니다. 모델은 DeepSeek v4 flash, Decision은 off입니다. **실제 모델 누적은 L43까지 7,231원/10,000원이며 남은 한도는 2,769원**입니다. 이전 DB를 옮기지 않아도 이 누적을 초기화하지 않습니다. 실행당 4,000원·기존 최대 12턴도 유지합니다. 비용 집계는 원격에 포함한 기존 증거를 함께 읽습니다.

## 5. 다음 작업

0342의 내부 분할·반복 배분은 인수했습니다. 다음은 이미 배분된 미입고의 추가 납기 지연에 따른 재이동입니다. [현재 RED](runs/r3b-r5-20261016/inventory-pending-retarget-red.json)와 `split-20261017/retarget-regression-draft.zip`을 읽고 초안을 정식 `test/integration/` 경로로 옮깁니다. 원래 받은 양과 목표는 유지하고, 아직 받지 않은 배분 잔량만 새 뒤 기간 수요로 옮깁니다. 기존 할당을 다시 열거나 같은 물량을 중복 점유하지 않도록 원천·이전 할당·새 할당과 해제 저널을 한 transaction에서 대조합니다. 현재 위임·Case·lease·RLS·SKU/단위·납기·14일 한도를 유지합니다. 다음 append-only migration부터 구현하고 직접 SQL·부분 입고·취소·동시성·native·BFF/UI를 연결합니다. 변이·복원·실 PG와 실제 trace·사용자 GET·브라우저를 같은 후보로 확인하며 외부 주문·공급자 연락·결제는 실행하지 않습니다.

그다음 R3-B의 이미 배분한 물량 재이동·대체품, SKU/포장 계약, 외부 주문 UNKNOWN 대사, 예산·청구·정산, 실제 품절/폐기 성과를 이어갑니다. R4의 현장·인력재무·지원사업·고객·성장·문서와 R5의 경험·상용·생애주기·도입·운영도 계획 범위에 남아 있습니다. R5의 기존 게시·종료·hydration 보완을 전체 인수로 합산하지 않습니다. R2의 실제 Decision과 R3-A의 전체 근무 배정·실출근도 미검증으로 유지합니다.
