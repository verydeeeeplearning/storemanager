# Implementation Plan: 업무 흐름 저작 안정화·변경안·실행 기록·새 블록

**Status**: In Progress
**Started**: 2026-10-25
**Last Updated**: 2026-10-26

**CRITICAL INSTRUCTIONS**: 각 단계를 마친 뒤 다음을 수행합니다.
1. 완료한 작업의 체크박스를 표시합니다.
2. 품질 게이트 명령을 실행합니다.
3. 게이트 항목이 모두 통과했는지 확인합니다.
4. "Last Updated" 날짜를 갱신합니다.
5. Notes 절에 배운 점과 계획과 달라진 점을 기록합니다.
6. 그다음 단계로 넘어갑니다.

게이트를 건너뛰거나 실패한 검사를 둔 채 다음 단계로 넘어가지 않습니다.

## Overview

### Feature Description

Sionic STORM 역설계(Desktop 기본 폴더 `docs/research/rea-sionic-storm-20261025/REPORT.md`)에서 확인한 저작 Agent의 변경 절차와 실행 관측 방식을 마이파이소 Workflow Studio(`/store/workflows`)에 적용합니다. 사용자는 2026-10-25에 제안 전체 적용, 7단계 계획, 다음 3가지 결정을 승인했습니다.

| 결정 | 내용 |
|---|---|
| 적용 기준 | 지시가 명확하고 검사를 통과하면 초안에 바로 저장하고 알립니다. 운영 적용(예약)은 이번 메시지에 적용 요청이 있을 때만 합니다. 검사가 막거나 의미가 갈리면 선택지를 묻고, '그대로 두기'를 항상 포함합니다. 적용한 변경은 되돌릴 수 있습니다. |
| 새 블록 | 재고 확인 블록과 Decision 분기 블록을 모두 추가합니다. |
| 검증 예산 | 실제 모델 검증 한도를 1,400원에서 1,700원으로 300원 늘립니다. 1~6단계에서는 실제 모델을 호출하지 않고, 7단계에서만 이 한도 안에서 호출합니다. 기존 예약액을 해제해 재사용하지 않습니다. |

해결할 사용자 결과는 다음과 같습니다. 먼저 점주가 채팅으로 업무 흐름을 고칠 때, 매니저가 버전 인자를 추측하다 호출 한도에 걸리지 않고 한 번에 저장·검사·안내를 마칩니다(2026-10-25 run `0955ce2b…`의 실패). 다음으로 점주는 무엇이 바뀌었는지, 검사 결과가 어떤지, 되돌릴 수 있는지를 화면에서 봅니다. 또한 실행 결과를 단계별 시간·상태·근거로 확인합니다. 마지막으로 마진 외에 재고 부족 확인과 Decision 분기를 업무 흐름에 넣을 수 있습니다.

### Success Criteria

- [ ] 저장할 때마다 서버가 표준 사례(정상, 자료 누락, 오래된 자료, 기준값 경계)를 모의 실행하고, 막는 문제와 경고를 구분해 돌려줍니다. 모델은 합성 입력을 만들지 않습니다.
- [ ] 매니저가 수정 연산으로 업무 흐름을 바꾸고, 운영 적용·제어에 필요한 버전 값을 모델이 보내지 않아도 서버가 기준 시점 값으로 동시 변경을 막습니다.
- [ ] 모든 변경은 변경안 원장에 기준 버전, 변경 요약, 검사 결과, 처리 결과(적용·막힘·취소·되돌림·저장 실패)로 남습니다.
- [ ] 단계별 실행 기록에 시작·종료 시각, 상태, 사유, 원천 참조가 저장되고 결과 화면에 시간순으로 표시됩니다.
- [ ] 재고 확인 블록과 Decision 블록이 저장·검사·모의 실행·실제 실행·화면에서 동작합니다. 발주·결제·외부 발송은 여전히 지원하지 않습니다.
- [ ] `pnpm run verify:full`이 통과하고, 실제 모델 저작 대화 1건 이상과 예약 실행 1건을 수신 trace·DB·API·화면으로 대조합니다.

## Architecture Decisions (Clean Architecture)

### Layer Mapping for This Feature

| Layer | Components | Responsibility |
|---|---|---|
| Domain | `entities/store_workflow.py`(블록 정의 확장), `services/store_workflow_checks.py`(표준 사례), `services/store_workflow_edits.py`(수정 연산), `entities/store_workflow_change.py`(변경안 상태 전이와 적용 정책) | 외부 의존 없는 규칙. 검사 사례 생성, 수정 연산 적용, 상태 전이, 적용 여부 판단 |
| Application | `use_cases/store_workflows.py`(check·prepare·apply·cancel·undo) | 포트만 사용해 저장·검사·적용을 조율 |
| Ports | `ports/store_workflow.py`, `ports/store_workflow_trials.py`, 새 `ports/store_workflow_changes.py` | 변경안 원장과 모의 평가 계약 |
| Infrastructure | PG 원장·마이그레이션 0377~0379, 실행기, 모의 실행기, `manager_workflow` 도구, FastAPI 라우트 | 저장, RLS, LangGraph 실행, 모델 도구 바인딩 |
| Presentation | `web/` BFF 라우트, `StoreWorkflowStudio`, `StoreWorkflowRunResult`, 변경안 카드 | 점주 화면과 키보드·모바일 조작 |

### Key Decisions

| Decision | Rationale | Trade-offs |
|---|---|---|
| 기존 Workflow Studio 구조를 유지하고 확장합니다. STORM식 범용 API 호출·코드 실행 블록은 만들지 않습니다. | 철학 §3: 모델이 도구 스키마·권한을 바꾸지 않습니다. 블록은 Store OS 기능 단위입니다. | 블록 추가마다 서버 구현이 필요합니다. |
| 운영 적용·제어의 기대 버전은 변경안을 만들 때 같은 트랜잭션에서 읽어 원장에 저장합니다. | 모델이 버전 값을 추측하다 실패한 기록이 있습니다. 서버가 정한 기준값으로 GUI와의 동시 변경을 계속 막을 수 있습니다. | 변경안과 적용 사이에 GUI 변경이 있으면 충돌로 처리하고 다시 묻습니다. |
| 표준 검사는 저장하지 않는 순수 평가로 수행하고, 결과 요약만 변경안에 저장합니다. | 저장마다 모의 실행 원장이 늘어나지 않게 합니다. 기존 모의 실행(사용자 요청 trial)은 그대로 유지합니다. | 검사 사례별 단계 출력은 원장에 남지 않고, 막힌 사유와 사례 결과만 남습니다. |
| Decision 블록의 결과는 앱 안 알림 분기에만 씁니다. Decision을 받을 수 없으면 결과를 보류합니다. | 철학 §4: Decision 확률은 실행 권한이나 완료 증거가 아닙니다. | 외부 효과가 있는 분기에는 아직 쓸 수 없습니다. |
| 재고 확인은 기존 재고 조회 기능의 읽기 결과만 사용합니다. | 발주·이동은 R3-B 범위이며 별도 인수가 필요합니다. | 부족 품목 확인과 알림까지만 지원합니다. |

계획 승인 당시 표의 단계 순서를 구현 의존성에 맞게 조정했습니다. 변경안 원장이 저작 도구보다 먼저 필요하므로 원장을 2단계, 도구 개편을 3단계로 두었습니다. 변경안 화면과 실행 기록 화면은 같은 웹 묶음으로 5단계에 모았습니다. 범위는 승인 내용과 같습니다.

## Dependencies

### Required Before Starting

- [x] 제품 철학 `MEMORY.md`, 최신 인계 `HANDOFF_next_agent_20261019.md`, 중단 기록 `runs/b2c-workflow-background-20261025/STOPPED_20261025.md`를 읽었습니다.
- [x] 사용자가 2026-10-25에 구현 재개와 검증 한도 1,700원을 승인했습니다.
- [ ] 각 단계 시작 전에 실행 중인 검사·worker가 없는지 확인합니다.

### External Dependencies

- 설치본 LangGraph 1.2.11, LangChain 1.3.15, Deep Agents 0.7.5를 사용합니다. 새 패키지는 추가하지 않습니다.

## Test Strategy

**TDD Principle**: 테스트를 먼저 쓰고, 통과시키는 최소 구현을 합니다.

| Test Type | Coverage Target | Purpose |
|---|---|---|
| Unit Tests | domain 90% 이상 | 표준 사례, 수정 연산, 상태 전이, 적용 정책, 블록 검증 |
| Integration Tests | 핵심 경로 | 실제 PG의 변경안 원장·RLS·동시 변경·되돌리기·실행 기록 |
| Agent Tests | 도구 계약 | 고정 모델로 수정→검사→저장→안내 경로, 버전 값 없이 적용 |
| Web Tests | 화면 계약 | vitest와 Playwright 대역 브라우저 검사 |
| Real-model Check | 7단계 | 1,700원 한도 안에서 실제 저작 대화와 예약 실행 trace 대조 |

## Implementation Phases

### Phase 1: 서버 표준 검사
**Goal**: 저장한 초안을 서버가 표준 사례로 모의 평가하고 막는 문제·경고를 돌려줍니다.
**Status**: Complete

#### RED: Write Failing Tests First
- [x] Test 1.1: 정의별 표준 사례 생성(정상, 자료 누락, 오래된 자료, 금액 조건의 기준값 경계)과 기대 상태
  - File(s): `test/unit/domain/test_store_workflow_checks.py`
- [x] Test 1.2: 기대와 다른 완료(누락 자료로 완료)는 막는 문제, 어떤 사례도 지나지 않은 조건 경로는 경고
  - File(s): 같은 파일
- [x] Test 1.3: `StoreWorkflowService.check`가 검증 실패 시 사례를 실행하지 않고, 성공 시 평가 포트를 사례 수만큼 부릅니다.
  - File(s): `test/unit/application/test_store_workflow_checks_service.py`
- [x] Test 1.4: 실제 LangGraph 모의 평가 어댑터가 원장을 쓰지 않고 사례 결과를 돌려줍니다.
  - File(s): `test/unit/agents/test_store_workflow_evaluator.py`(저장소 없이 실행), 기존 `test/integration/test_store_workflow_trials_pg.py` 회귀

#### GREEN
- [x] Task 1.5: `src/domain/services/store_workflow_checks.py`
- [x] Task 1.6: 평가 포트 메서드와 어댑터, `StoreWorkflowService.check`

#### REFACTOR
- [x] Task 1.7: 모의 실행 입력 검사와 표준 사례의 중복 제거

#### Quality Gate
- [x] 관련 unit·integration, `pnpm run verify:static`, clean-arch 하네스

### Phase 2: 수정 연산과 변경안 원장
**Goal**: 수정 연산을 적용해 변경안을 만들고, 적용 정책·되돌리기를 원장으로 관리합니다.
**Status**: Complete

#### RED
- [x] Test 2.1: 수정 연산(단계 추가·삭제·수정, 연결·해제, 제목·실행 시각)과 ID 보존, 지원하지 않는 연산 거절
  - File(s): `test/unit/domain/test_store_workflow_edits.py`
- [x] Test 2.2: 변경안 상태 전이와 적용 정책(검사 통과면 적용, 막히면 blocked, blocked는 적용 불가, 적용분만 되돌림)
  - File(s): `test/unit/domain/test_store_workflow_change.py`
- [x] Test 2.3: 실제 PG 원장 — 기준 버전·제어 버전 저장, 동시 GUI 변경 충돌, 같은 명령 재전송 멱등, 다른 매장·테넌트 거절, 되돌리기 후 이력 보존
  - File(s): `test/integration/test_store_workflow_changes_pg.py`
- [x] Test 2.4: 반환·보존 대장 하네스에 새 표 등재
  - File(s): `test/harness/test_store_workflow_governance.py`

#### GREEN
- [x] Task 2.5: `services/store_workflow_edits.py`, `entities/store_workflow_change.py`, `ports/store_workflow_changes.py`
- [x] Task 2.6: 마이그레이션 `0377_store_workflow_change_sets.sql`, PG 어댑터, use case(prepare·apply·cancel·undo)

#### Quality Gate
- [x] 관련 unit·integration, 계약 sentinel `test_runtime_contracts.py`, `verify:static`

### Phase 3: 저작 도구 개편
**Goal**: 매니저가 수정 연산 하나로 저장·검사를 마치고, 버전 값 없이 운영 적용·제어를 요청합니다.
**Status**: Complete

#### RED
- [x] Test 3.1: 도구 인자 스키마(edit·apply·cancel·undo·activate·control), 모델이 버전 값을 보내지 않는 경로
  - File(s): `test/unit/agents/test_manager_workflow.py`
- [x] Test 3.2: 실제 PG 명령 — 원문 인용 검사, 같은 메시지 재시도 멱등, 막힌 변경안의 적용 거절, 적용 요청 없는 운영 적용 거절
  - File(s): `test/integration/test_manager_workflow_commands_pg.py`
- [x] Test 3.3: 고정 모델 조립 — 수정→저장→안내를 정해진 호출 수 안에서 완료
  - File(s): 기존 매니저 조립 시험 위치

#### GREEN
- [x] Task 3.4: `manager_workflow` 도구와 `PostgresManagerWorkflowCommands` 개편, 도구 설명 축소
- [x] Task 3.5: 모델 영수증 요약(검사 결과, 변경 요약, 다음 행동)

#### Quality Gate
- [x] 관련 unit·integration·security(`test_workflow_trial_model_projection.py` 등), `verify:static`

### Phase 4: 단계별 실행 기록
**Goal**: 실행·모의 실행의 단계마다 시작·종료 시각, 상태, 사유, 원천 참조를 저장하고 API로 돌려줍니다.
**Status**: Complete

#### RED
- [x] Test 4.1: 실행기 단계 기록(시작·종료·상태·사유·원천), 재개 시 기존 기록 재사용
  - File(s): `test/integration/test_store_workflow_engine_pg.py`
- [x] Test 4.2: 실행 조회 DTO와 API 응답
  - File(s): `test/unit/api/test_store_workflow_api.py`

#### GREEN
- [x] Task 4.3: 마이그레이션 `0378_store_workflow_step_timeline.sql`, 실행기·모의 실행기·DTO

#### Quality Gate
- [x] 관련 시험, 마이그레이션 하네스, `verify:static`

### Phase 5: 화면 — 변경안 카드·되돌리기·실행 시간순 기록
**Goal**: 점주가 변경 내용과 검사 결과를 보고 취소·되돌리기를 하며, 실행 기록을 단계별로 봅니다.
**Status**: Complete

#### RED
- [x] Test 5.1: FastAPI 변경안 라우트(조회·취소·되돌리기·표준 검사) 권한·충돌
  - File(s): `test/unit/api/test_store_workflow_changes_api.py`, `test/unit/api/test_plan40_feature_flags.py`
- [x] Test 5.2: BFF 라우트, 변경안 카드, 실행 시간순 표시의 vitest
  - File(s): `web/app/api/manager/workflows/workflow-routes.test.ts`, `web/components/StoreWorkflowChanges.test.tsx`, `web/components/StoreWorkflowRunResult.test.tsx`, `web/components/StoreWorkflowStudio.test.tsx`
- [x] Test 5.3: Playwright 대역 브라우저 — 375px·1280px·키보드·대비·가로 넘침
  - File(s): `e2e/workflow-studio/change-sets.spec.ts`

#### GREEN
- [x] Task 5.4: API·BFF·화면, OpenAPI 생성(`uv run python`)

#### Quality Gate
- [x] `pnpm run verify:web`(웹 변경), e2e-control 지침의 환경 확인

### Phase 6: 새 블록 — 재고 확인과 Decision 분기
**Goal**: 재고 부족 확인과 Decision 분기를 정의·검사·모의 실행·실제 실행·화면에서 사용합니다.
**Status**: Complete

#### RED
- [x] Test 6.1: 블록 정의·자료 흐름 검증(재고 원천→부족 계산→조건·Decision→결과 확인→알림)과 표준 사례
  - File(s): `test/unit/domain/test_store_workflow_blocks.py`, `test/unit/domain/test_decision_routing.py`
- [x] Test 6.2: 실행기 — 재고 읽기·대조, Decision 호출·불가·불확실 시 보류, 모의 실행에서 모델 미호출, 근거 검사기
  - File(s): `test/unit/agents/test_store_workflow_blocks_runtime.py`, `test/integration/test_store_workflow_blocks_pg.py`, `test/unit/agents/test_workflow_margin_grounding.py`
- [x] Test 6.3: 화면 블록 보관함·설정·모의 실행 입력·결과, 대역 브라우저 375px·1280px
  - File(s): `web/lib/store-workflow.test.ts`, `web/components/StoreWorkflow*.test.tsx`, `web/app/api/manager/workflows/workflow-routes.test.ts`, `e2e/workflow-studio/blocks.spec.ts`

#### GREEN
- [x] Task 6.4: 블록 정의·검증, 실행기·모의 실행기, 마이그레이션 `0379_store_workflow_decision_steps.sql`, 화면

#### Quality Gate
- [x] 관련 시험, `pnpm run verify:web`, `verify:static`

### Phase 7: 통합 검증과 인계
**Goal**: 전체 게이트와 실제 모델 trace로 변경 전체를 확인하고 인계 문서를 갱신합니다.
**Status**: Complete

- [x] `pnpm run verify:full`(v4, 종료코드 0)
- [x] 실제 모델 저작 대화(수정→저장→안내)와 예약 실행 각 1건 이상, 1,700원 한도 안에서 수신 trace·DB·API·화면 대조
- [x] 인계 문서와 PLAN_00 등재 갱신

### Phase 8: Decision을 쓸 수 없을 때 점주에게 알리기
**Goal**: Decision을 쓸 수 없는 서버에서 Decision 분기 업무를 점검하거나 운영에 적용하면, 실제 실행 결과가 보류된다는 사실을 점주에게 미리 알립니다. 운영 적용은 막지 않습니다(사용자 결정 2026-10-26).
**Status**: In Progress

판단 기준은 `decision_routing.workflow_decisions_available()` 하나입니다. Decision 모드가 `on`이고 OpenAI 키가 있을 때만 참이며, 실제 실행 포트를 주는 `_workflow_decisions`도 같은 함수를 씁니다. 따라서 안내와 실제 보류의 판단이 갈라지지 않습니다.

#### RED
- [ ] Test 8.1: 표준 점검이 Decision을 쓸 수 없을 때 Decision 분기마다 `decision_not_available` 경고를 내고, 쓸 수 있거나 Decision 분기가 없으면 내지 않음. 경고만 있으면 변경안이 저장됨
  - File(s): `test/unit/domain/test_store_workflow_blocks.py`, `test/unit/application/test_store_workflow_checks_service.py`
- [ ] Test 8.2: 사용 가능 판단(on+키만 참), 기능 목록의 `decision_available`, 채팅 운영 적용 결과의 `notices`, 두 조립 지점의 연결
  - File(s): `test/unit/infrastructure/test_decision_wiring.py`, 업무 흐름 명령 시험
- [ ] Test 8.3: 화면의 운영 적용 영역 안내, 대역 브라우저 375px·1280px
  - File(s): `web/components/StoreWorkflowStudio.test.tsx`, `e2e/workflow-studio/blocks.spec.ts`

#### GREEN
- [ ] Task 8.4: 도메인 경고, 서비스·조립 연결, 매니저 도구 결과와 설명, 화면 안내

#### Quality Gate
- [ ] 관련 시험, 대역 브라우저, `pnpm run verify:full`. 실제 모델은 호출하지 않습니다.

## Risk Assessment

| Risk | Probability | Impact | Mitigation |
|---|---|---|---|
| W의 미커밋 변경 705개와 충돌 | Med | High | 지정 파일만 수정하고, 단계마다 바뀐 파일을 기록합니다. 초기화·checkout을 하지 않습니다. |
| 새 라우트가 등록부를 빠뜨림 | Med | Med | 기존 등록 센서와 OpenAPI 드리프트 검사를 단계 게이트에 포함합니다. |
| 실제 모델이 새 도구를 잘못 사용 | Med | Med | 고정 모델 시험으로 계약을 먼저 고정하고, 7단계에서 실제 trace로 확인합니다. |
| Decision 블록의 예약 실행 비용 | Med | Med | 기존 게이트웨이 예산 검사를 그대로 사용하고, 모의 실행에서는 모델을 부르지 않습니다. |
| 다른 작업 트리의 마이그레이션 번호 충돌 | Low | Med | W 기준 0377~0379를 사용하고 인계에 기록합니다. |

## Rollback Strategy

- Phase 1: 새 domain 서비스·포트 메서드·`check`를 제거합니다.
- Phase 2: 0377과 원장 어댑터를 제거합니다. 시험 DB에서만 적용하며 증거 DB 55574에는 적용하지 않습니다.
- Phase 3: 도구와 명령 클래스를 이전 동작으로 되돌립니다.
- Phase 4~6: 해당 마이그레이션과 실행기·화면 변경을 제거합니다.
- 모든 단계: 기존 적용 마이그레이션은 수정하지 않습니다.

## Progress Tracking

- Phase 1: 100%
- Phase 2: 100%
- Phase 3: 100%
- Phase 4: 100%
- Phase 5: 100%
- Phase 6: 100%
- Phase 7: 100%
- Phase 8: 0%

Overall: 88%

## Notes & Learnings

- 2026-10-25: 대화 문맥에는 이미 선택 업무의 정의와 검사 결과가 들어갑니다(`PostgresManagerWorkflowCommands.context`). 따라서 '선택 업무를 문맥에 넣기'는 새 작업에서 제외했습니다.
- 2026-10-25 Phase 1: 표준 검사는 `StoreWorkflowEvaluatorPort`(저장하지 않는 평가)로 분리했습니다. 실제 평가 어댑터 `SyntheticWorkflowEvaluator`는 실행기와 같은 `evaluate_workflow_node`를 쓰고, 모의 실행의 합성 원천(`synthetic_source`)을 공유합니다. 조건 경로 기대값이 다를 때만 막고, 사례가 그 조건에 닿지 않은 경우는 경고(`untested_branch`)로 둡니다. 시험 DB는 기존 55574·55576을 보존하기 위해 이번 작업 전용 `storeos-plan72-authoring-20261025`(127.0.0.1:55577)를 새로 만들었습니다. 관련 단위·하네스·실제 PG 176개가 건너뜀 없이 통과했고(`STOREOS_REQUIRE_PG=1`), `verify:static`은 포맷 2,694개·mypy 1,012개에서 통과했습니다.
- 2026-10-25 Phase 2: 수정 연산 7종(`add_node`·`update_node`·`remove_node`·`connect`·`disconnect`·`set_title`·`set_trigger`)은 기존 단계·연결 ID를 보존하고, 결과는 스키마만 확인합니다. 그래프 완결성은 표준 검사가 막습니다. 변경안 원장 `store_workflow_change_sets`(0377)는 기준 초안·운영·제어 버전을 머리 행 잠금 아래에서 읽어 저장하고, 적용과 기록을 한 트랜잭션에서 처리합니다. 기록 행은 상태 종료 열만 UPDATE 권한을 주고 DELETE 권한은 없습니다. 같은 명령의 재시도는 수정 연산을 다시 적용하기 전에 원장에서 먼저 찾습니다(`replay`). 그래서 요청 해시에서 기준 버전을 뺐습니다. 계획에 없던 등록으로 `PLAN_00` §1.1 행 추가(등록표 센서), 반환·보존 대장 2곳, 시험 정리 목록을 함께 갱신했습니다. 관련 단위·PG 112개, 하네스 전체 1,096개(기존 건너뜀 2개), `verify:static`(포맷 2,702개·mypy 1,016개)이 통과했습니다.
- 2026-10-25 Phase 3: `manager_workflow`는 `update`(전체 정의 교체)와 버전 인자 3개를 없애고 `edit`·`undo`·`cancel`을 추가했습니다. 계획의 `apply` 동작은 만들지 않았습니다. 승인된 정책에서 검사를 통과한 변경은 `edit`에서 바로 저장되고, 막힌 변경은 적용할 수 없기 때문입니다. 서버는 이번 메시지의 변경안·취소·되돌리기 영수증으로 대상 버전을 정하고, 운영 적용·제어의 기준 버전은 이번 메시지의 첫 변경안이 잠금 아래에서 기록한 값을 씁니다. 채팅의 운영 적용은 원문 인용에 적용·예약 요청 표현이 있고 부정 표현이 없을 때만 허용합니다(`requests_activation`, 오판은 거절 쪽). 재시도한 같은 수정 연산은 같은 변경안으로 재생합니다. 관련 단위·하네스·실제 PG(대역 모델 조립 포함) 1,649개와 조립·API 984개가 통과했습니다. 다만 같은 실행에서 `test_kernel_tools_are_bound.py::test_production_binds_a_real_kernel_tool_supplier_not_the_empty_lambda` 1개가 실패했습니다. 이 실패는 이번 작업 전부터 있던 미커밋 `composition/store_workflow_worker.py`가 범위 밖 실행 공급자를 예외로 거절하기 때문이며, Phase 7 전체 검사 전에 처리합니다. 보안 묶음의 오류 13개는 kp-db(5432) 미가동 때문입니다. `verify:static`(포맷 2,704개·mypy 1,016개)은 통과했습니다.
- 2026-10-25 Phase 4: 0378은 `store_workflow_run_steps`에 시작·종료 시각, 상태(`completed`·`withheld`), 사유, 원천 참조, 조건 경로 열을 추가했습니다. 이전에 기록된 단계는 다시 쓰지 않고 시각·상태를 NULL로 둡니다. 실패한 단계는 행을 남기지 않습니다. 단계 기본키가 재개 시 기존 출력을 그대로 재사용하므로, 실패 행을 남기면 재개가 그 출력을 정상 결과로 읽기 때문입니다. 실패는 기존처럼 실행 행의 `error_code`로 남습니다. 모의 실행 단계에도 같은 필드를 넣었습니다. 실행 조회 DTO는 `duration_ms`를 포함한 문자열 시각으로 반환합니다. 업무 흐름 PG 전체·마이그레이션 센서 140개와 `verify:static`(포맷 2,706개·mypy 1,016개)이 통과했습니다.
- 2026-10-25 Phase 5: FastAPI에 표준 검사(`POST …/check`), 변경안 조회(`GET …/changes`), 변경안 종료(`POST …/changes/{change_id}/{undo|cancel}`)를 추가했습니다. 새 경로는 기존 `/v1/manager/workflows` 기능 플래그 묶음에 들어갑니다. BFF는 변경안 종료 요청 본문을 `{command_id}` 하나로 제한합니다. 화면은 최근 변경안 5개를 카드로 보여 주고, 적용된 변경은 현재 초안이 그 변경의 결과 버전일 때만 되돌릴 수 있습니다. 막힌 변경에는 '그대로 두기'만 둡니다. 실행 결과에는 단계별 시작 시각·소요 시간·상태·조건 경로·원천 수·사유를 시간순으로 보여 줍니다. 브라우저 검사에서 두 가지를 고쳤습니다. 0.1초보다 짧은 단계가 '0초'로 보이던 표시를 '0.1초 미만'으로 바꿨고, 목록 번호와 단계 번호가 겹치던 표시를 단계 번호 하나로 정리했습니다. 대역 브라우저 검사는 W 전용 dev 서버(127.0.0.1:33391, 상류 API 없음)에서 실행했습니다. 이 서버는 매장 목록을 E2E 온보딩 갈래 쿠키(`onboarding:multi-store`)에서 받으므로, 기존 `workflow-studio.spec.ts`에도 같은 쿠키를 넣었습니다. 상류 API가 연결된 서버에서는 `shouldServeFixture`가 이 쿠키를 무시하므로 기존 33381 실행 방식에는 영향이 없습니다. 결과는 API 단위 40개, 업무 흐름 웹 단위 33개, 업무 흐름 브라우저 7개(375px·1280px 포함), `verify:web`(vitest 4,480개 통과·6개 건너뜀, OpenAPI 계약 최신)입니다. 전체 pytest(`verify:sensors`)는 Phase 7의 `verify:full`에서 실행합니다.
- 2026-10-25 Phase 6: 재고 확인은 `read:{source:'store_inventory'}`와 `calculate:{operation:'inventory_shortage'}`, 조건 `count_above`(0~1,000개)로 구성합니다. 읽기는 재고 화면·매니저와 같은 `inventory_status_from_cursor`를 쓰고, 재주문일이 재고 조회 기준일 이하인 품목을 셉니다. 실행의 영업일(전날)과 재고 조회 기준일(오늘)이 다르므로, 계획과 달리 판단 기준을 조회 결과의 `projection_business_date`로 정하고 결과에 `as_of`로 남겼습니다. 한 업무는 한 종류의 자료만 읽습니다(`mixed_sources`). 발주·외부 발송은 하지 않습니다. Decision 분기는 `decide:{question}`(1~200자)로 yes/no 두 경로를 가집니다. 확률이 0.7 이상이면 예, 0.3 이하면 아니요이고, 그 사이이거나 답을 받지 못하면 `decision_uncertain`·`decision_unavailable`로 결과를 보류합니다. 임계값은 하네스 규칙에 따라 `DecisionThresholds`(`workflow_yes_min`·`workflow_no_max`·`workflow_timeout_s`)에 두고, 엔진은 `route_predicate`·`predicate_probability`를 씁니다. 엔진은 Decision 소비자 등록부에 사유와 함께 올렸습니다. 모델 호출은 단계 트랜잭션 밖에서 하고, 같은 실행·단계의 요청 ID를 고정합니다. 기록된 단계는 재개해도 다시 묻지 않습니다. 자료가 이미 보류 상태이면 모델을 부르지 않습니다. 결과 알림은 `reason_codes`가 남아 있으면 확인 단계 뒤에 Decision이 있어도 보류합니다. 보류 안내 문장은 도메인 `withheld_notice` 하나에서 만들고 엔진과 마진 근거 검사기가 함께 씁니다. 근거 검사기는 확인된 재고 결과를 마진 근거로도, 차단 사유로도 보지 않습니다. 모의 실행과 표준 검사는 합성 답(예·아니요·받지 못함)을 쓰며 모델을 부르지 않습니다. 0379는 실행 단계 종류에 `decide`를 더합니다(계획의 `0379_store_workflow_new_blocks.sql` 대신 `0379_store_workflow_decision_steps.sql`). 실제 실행의 Decision 포트는 `manager_agent` 조립에서 `runtime_decision_port(binding_for_run(ctx))`로 연결하며, Decision 기능이 꺼져 있거나 예산이 묶이지 않은 실행에서는 결과를 보류합니다. 실제 Decision 게이트웨이 경로(예산·개인정보 검사)는 Phase 7 실제 trace에서 확인합니다. 결과는 도메인·실행 의미·PG·근거 검사 단위 및 통합 시험, 업무 흐름 관련 Python 묶음과 하네스 1,407개 통과(이 실행의 실패 1건은 Decision 소비자 등록 센서였고 등록 후 해당 센서와 블록 시험 66개 통과), 웹 단위 36개, 대역 브라우저 9개(375px·1280px), `verify:static`(포맷 2,710개·mypy 1,016개), `verify:web`(vitest 4,487개 통과·6개 건너뜀, OpenAPI 계약 최신)입니다.
- 2026-10-26 Phase 7: 표준 `verify:full` v4가 종료코드 0으로 통과했습니다. pytest 17,591개 통과·38개 건너뜀·1개 예상 실패(xfail), vitest 4,487개 통과·6개 건너뜀, production build, 보안 묶음 2,119개 통과이며 검사 전후 소스 입력 4,202개의 해시가 같습니다. 시험 DB는 이전 표준 검사와 같은 이름 규칙의 `storeos_plan71_eval_plan72_full_20261025`(55577)입니다. 실제 모델 확인은 증거 DB 55574가 아니라 그 복사본(55578)에서 했습니다. 이 계획이 0377을 증거 DB에 적용하지 않도록 정했기 때문입니다. 0377~0379와 승인된 300원 추가는 복사본에만 적용했고, 55574의 표 해시가 복사 전후 같습니다. 채팅 저작 1건(수정→모의 실행→운영 적용→안내, 60원)과 예약 실행 2건(16원, 11원)을 수신 trace·DB·API·화면(375px·1280px)과 대조했습니다. 확인 중 결함 4건을 고쳤습니다. 첫째, 보류된 업무 결과 뒤 모델 답변이 막히면 점주에게 마진 고정 안내가 저장되던 문제입니다. 이제 보류 응답에 엔진 고정 안내(`owner_notice`)를 싣고, 그 문장이 엔진 고정 안내 목록에 있을 때만 그대로 전달합니다. 둘째, Decision이 shadow 모드여도 업무 흐름 분기가 답으로 경로를 고르던 문제입니다. 이제 `on`일 때만 포트를 공급합니다. 셋째, Decision만으로 보류된 실행의 결과 카드 제목이 자료 부족으로 표시되던 문제입니다. 넷째, 변경 카드 문장의 중복 표현입니다. 분리 실행한 worker가 종료 처리 없이 사라진 일이 1번 있었고 원인은 확정하지 못했습니다. 실제 Decision 호출(OpenAI)은 평가 환경 경계 밖이라 확인하지 않았습니다. Decision을 쓸 수 없는 환경에서 Decision 분기 업무를 적용할 때 알리는 기능은 후속 과제입니다. 상세는 [실제 확인 기록](../release/plan71/runs/plan72-workflow-live-20261025/README.md)에 있습니다.
