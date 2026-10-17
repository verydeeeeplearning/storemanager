# PLAN71 — 다른 PC에서 이어가기

**2026-10-17 사용자 지시로 구현을 중지하고 현재 상태를 원격 인계 브랜치에 보존합니다.** 새 구현·변이·실제 모델·브라우저·전체 검사를 시작하지 않습니다. 사용자가 다시 진행을 지시하면 아래 미결부터 이어갑니다. 제품 완료·배포·운영 인수는 아닙니다.

현재 브랜치는 `codex/plan71-handoff-20261017`입니다. 이전 원격 checkpoint는 `2dac4fd63d7a71f5d011867d7ebcdb9eddebe4ba`이며 이번 커밋은 그 이후 0343 재이동과 L44 실패 복구 작업을 보존합니다. 현재 60개 소스의 해시, 후보 4 이후 변경 4개, 마지막 PG 결과와 증거 복원 경로는 [중지 checkpoint](runs/r3b-r5-20261016/inventory-retarget-stopped-checkpoint-20261017.json)가 정본입니다. 후보 4 manifest를 현재 소스의 해시로 쓰지 않습니다. 정본은 시험한 원본 바이트와 원격 Git blob 해시를 함께 기록합니다. 새 checkout의 줄바꿈 설정이 다르면 해당 해시를 구분하고, 원본 재현에는 후보 4 source ZIP과 중지 source delta ZIP을 사용합니다.

## 1. 시작 위치와 읽는 순서

원격 저장소는 `verydeeeeplearning/storemanager`입니다. 새 PC에서는 위 브랜치를 checkout한 폴더에서 작업합니다. 이전 W 경로 `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`와 Desktop 경로는 이전 PC의 위치입니다. Desktop의 옛 코드를 최신 구현으로 판단하지 않습니다.

1. 루트 [AGENTS.md](../../../AGENTS.md)와 제품 철학 정본 [MEMORY.md](../../../MEMORY.md)를 읽습니다.
2. [구현 계획 v3.3](AUTONOMOUS_REDESIGN_EXECUTION_20261015.md), 이 문서, [진행 기록](runs/r3b-r5-20261016/progress.md)을 읽습니다. [10월 16일 인계](HANDOFF_next_agent_20261016.md)는 앞선 이력입니다.
3. [개발 프로토콜](../../HARNESS_PROTOCOL.md)과 작업별 라우팅 문서를 읽습니다.

사용자 목표는 R3-B의 남은 작업부터 R4·R5까지 구현하는 것입니다. 변이점검도 Agent가 수행합니다. **현재 중지 지시가 앞선 계속 진행 지시보다 우선합니다.** 문서나 제품 철학만 보고 구현을 자동 재개하지 않습니다.

## 2. 인수된 범위와 현재 후보

마지막 인수는 **0342 내부 분할·반복 배분**입니다. [최종 인수](runs/r3b-r5-20261016/inventory-split-final-acceptance.json)의 후보 5는 전체 `verify:full`과 브라우저 9개를 통과했습니다. 실제 L43은 trace 93건, 전체 모델 입력·응답·도구·원장·점주 GET을 대조했습니다. 미입고 5kg을 3+2kg으로 배분했고, 원래 입고 2kg·부족 5kg과 실제 재고/예약/가용 2/0/2kg을 유지했습니다. root의 접수 후 불필요한 조회와 한도 거절 2건은 미결입니다. [L43 인수](runs/r3b-r5-20261016/inventory-traces/native-acceptance-L43.json)를 따릅니다.

**0343 재이동은 구현했으나 인수 전입니다.** 이미 배분한 현재 할당의 마감보다 최신 납기가 다시 늦어진 경우, 미입고 잔량을 더 뒤 수요로 옮깁니다. 물리 주문의 원래 입고·목표·해제를 보존하며 이전 할당과 새 할당의 해제·입고·취소 저널을 같은 transaction에서 대조합니다. 매장·위임·Case·lease·SKU/단위·14일 제한을 유지합니다. API, native 도구의 하위 수요 목표, 조회 v7, 웹 폼과 이력 방향, 새 모바일 브라우저 사례를 연결했습니다.

주요 소스는 `inventory_pending_reallocations.py`, `manager_inventory.py`, `inventory_demands.py`, `inventory_demand_projection.py`, `internal_operations.py`, native inventory 도구·skill, `InventoryPendingReallocationForm.tsx`, `InventoryDemandSection.tsx`, `0343_p71_retarget_pending_inventory.sql`입니다. 실제 평가 실행기는 `scripts/dev/r3b_assigned_retarget_trace_eval.py`입니다.

실제 **L44는 인수 거절**입니다. root `1b01062d-989e-5b05-a441-f13ba1ae6767`, operational `e5f2e169-e91c-591e-8449-e72e55e62594`의 수신 trace 79건과 전체 내용·원장·점주 GET을 대조했습니다. 하위 수요 목표 5kg·입고 0kg을 유지한 채 미입고 5kg을 한 번 옮기고 결과도 한 번 저장했습니다. 그러나 root가 확인 조건을 TASK에서 빠뜨리고 별도 CHECK를 중복 접수했습니다. worker는 정본 운영 보존기한인 10월 24일을 넘는 10월 28일 확인을 선택했고 `schedule_check`의 `InvalidValue`가 실행 밖으로 새어 최종 게시가 실패했습니다. 저장 전 미래 예약을 완료했다고 쓴 문제도 남았습니다. 접수 표시의 10월 18일과 정본 운영 snapshot의 10월 24일은 다른 기한입니다.

[L44 실패 기록](runs/r3b-r5-20261016/inventory-traces/native-failure-L44.json)에 코드·모델·trace·DB·GET 근거가 있습니다. 두 Case의 점주 GET을 보존한 뒤 이 실행이 만든 합성 미래 CHECK를 정리했습니다. 활성 예약은 0이며 이미 저장한 이동과 결과는 보존했습니다. 같은 업무를 다시 실행하지 않습니다. 외부 주문·공급자 연락·결제는 실행하지 않았습니다.

## 3. 이번 후보의 검증 상태

- 재이동 후보 3의 넓은 실 PG는 **361개 통과**입니다. core/API/native/UI 변이 13개를 검출하고 복원했습니다. 검출하지 못한 첫 중복 trigger 변이는 성공 수에 넣지 않았습니다.
- 후보 3의 전체 검사는 백엔드 **12,015개 통과·4,502개 skip·1개 xfail** 뒤 `.log` 직접 추적 금지 센서 1개가 실패했습니다. 웹·빌드·마지막 보안 재검사는 실행되지 않았습니다. 보안 센서는 유지하고 원본 로그 35개를 압축·해시 보존한 뒤 직접 추적 6개만 해제했습니다. 작업 폴더의 원본은 남겼습니다.
- L44 이후 후보 4는 날짜 거절을 허용 범위와 함께 반환하고 같은 그래프가 시각을 고치도록 보완했습니다. 정본 보존기한을 운영 입력에 넣고, TASK에 확인 조건·간격을 보존하도록 안내했습니다. 실제 기한·최소 300초·최대 366일·매장·lease·철회 검사는 유지합니다. 관련 **55개**, 별도 관련 보안/입력 **31개**, Python 변이 **7개**가 통과했습니다. 서로 겹치는 수는 합산하지 않습니다.
- 변이 복원 뒤 후보 4의 관련 **53개가 211.86초에 통과**했습니다. `inventory-retarget-restored4.json`을 따릅니다. 후보 4 전체 검사는 새 정상 시각 선행 호출 문제를 발견해 중단했으며 통과로 세지 않습니다(`inventory-retarget-full4-interrupted.json`).
- 마지막 보완은 재고 이동 뒤 `record_result`보다 `schedule_check`가 먼저 오면 `current_result_required`를 반환하도록 합니다. 결과 저장 후 예약만 다시 시도하고 재고 이동을 반복하지 않습니다. RED는 테스트 본문의 `IllegalTransition`이며 준비 오류가 아닙니다. 수정 후 native PG 파일 전체 **6개가 77.41초에 통과**했습니다. 기존 후보 4의 모든 native 시험 함수 AST도 그대로임을 대조했습니다. 최신 소스는 이 보완 4개를 포함합니다.

**현재 미실행:** 마지막 보완의 추가 변이와 복원·넓은 회귀, 새 실제 L45, 브라우저 10개, 마지막 clean `verify:full`입니다. 마지막 6개 통과를 실제 모델 검증이나 R3-B 전체 완료로 표시하지 않습니다. 후보 4의 7개 변이 통과를 그 뒤 변경한 소스의 새 변이 결과로 승계하지 않습니다.

원본 증거와 재현 도구는 `runs/r3b-r5-20261016/split-20261017/`에 보존합니다. `runtime-proof-logs-20261017.zip`은 이전 로그 35개, `retarget-stop-checkpoint-proofs.zip`은 닫힌 로그·XML·보조 도구 156개입니다. 저장소 루트에 풀면 기존 manifest의 상대경로가 복원됩니다. 각 archive의 전체·개별 파일 SHA는 manifest와 중지 checkpoint에 있습니다. `.log`를 force-add하지 않습니다. 과거 도구의 후보 4 해시 검사·출력 이름은 현재 checkpoint에 맞춰 새 후보로 바꾸고, 이전 증거를 덮어쓰지 않습니다. 이미 적용한 SQL을 바꾸는 변이 실행기는 실행하지 않습니다.

## 4. 새 PC의 환경과 SQL

`uv sync --frozen --group dev`와 루트·`web/`의 lock 기반 pnpm 설치를 사용합니다. 설치본은 LangChain 1.3.15, core 1.5.4, LangGraph 1.2.11, Deep Agents 0.7.5였습니다. 새 API 사용 전 설치본·공식 문서를 다시 대조합니다.

실제 `.env`, API 키, 인증 세션, DB 볼륨, self-host trace 서버 저장 데이터는 Git으로 옮기지 않습니다. 새 PC에서 별도 준비합니다. 앱과 평가가 hosted DB를 향하지 않도록 DSN을 명시합니다.

이전 PC의 소유 PG는 `storeos-r1-pg-20261015`, `127.0.0.1:55570`입니다. Windows 예약 충돌로 사용자가 포트 변경을 허용했습니다. `storeos`는 schema 초기화를 허용한 pytest DB, `storeos_dev`는 합성 실제 모델 DB, `storeos_dev_plan70_e2e`는 브라우저 DB입니다. PG pytest는 동시에 하나만 실행합니다. 같은 볼륨을 쓰는 55470 보관 컨테이너를 함께 시작하지 않습니다. 다른 컨테이너·포트는 건드리지 않습니다.

DEV·E2E에는 **0343까지 공식 적용했고 각각 283개 checksum**을 대조했습니다. 0343 SHA-256은 `2602096cddb6616615d1b2d92189a879d6ca5e33295d344d7df4b70c555eab49`입니다. 0342는 `1081fab0ca8ef3dbaf376a667efcd206f953c58dfefbbc6b285bd74a8ddf526f`입니다. **0343 이하의 적용 SQL을 수정하거나 해당 SQL 변이 실행기를 재실행하지 않습니다.** 새 PC의 빈 DB에는 공식 migration 실행기로 준비하고 기존 checksum을 확인합니다. 향후 미인수 migration을 무심코 DEV/E2E에 전체 적용하지 않습니다.

선택된 trace 목적지는 self-host Langfuse 하나이며 이전 주소는 `http://localhost:3001`입니다. 새 환경에서는 실제 수신과 전체 내용을 다시 확인합니다. `actor_id`를 내보내거나 자동 추적을 추가하지 않습니다. 모델은 DeepSeek v4 flash, Decision은 off입니다. **실제 누적 비용은 L44까지 7,387원/10,000원이며 잔여는 2,613원**입니다. DB를 새로 만들어도 누적을 초기화하지 않습니다. 실행당 4,000원·최대 12턴도 유지합니다.

## 5. 다음 작업

사용자가 재개를 지시하면 중지 checkpoint의 60개 해시와 후보 4 이후 변경 4개부터 확인합니다. 마지막 정상 시각 선행 호출의 추가 Python 변이와 관련 복원 검사를 새 후보로 남깁니다. 이미 적용한 SQL은 건드리지 않습니다. 그 뒤 새 합성 seed로 **L45**를 실행하고 동작 중 관찰, 수신 trace 전체, 입력·도구·저장·점주 GET을 대조합니다. TASK의 10분 확인 조건, 중복 CHECK 유무, 결과 저장 뒤 예약 복구와 게시를 확인합니다. 실패한 L44의 기존 Case를 재실행하지 않습니다. 최종 전체 검사와 브라우저 10개도 같은 후보로 확인한 뒤 해당 범위만 인수합니다. 브라우저 실행 중 pytest collection은 하지 않습니다.

재이동 이후 R3-B의 대체품, SKU/포장 계약, 외부 주문 UNKNOWN 대사, 예산·청구·정산, 실제 품절/폐기 성과가 남습니다. 선언된 대체품·단위 환산의 기존 계약과 API를 먼저 확인하고 중복 구현하지 않습니다. R4의 현장·인력재무·지원사업·고객·성장·문서와 R5의 경험·상용·생애주기·도입·운영도 남아 있습니다. R2의 실제 Decision, R3-A의 전체 근무 배정·실출근도 미검증입니다. 하위 기능과 검사 수를 전체 사업 목표의 완료율로 합산하지 않습니다.
