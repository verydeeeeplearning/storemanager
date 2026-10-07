# Implementation Plan: 기존 Agent 층 제거 (Agent Layer Removal)

**Status**: ✅ **Complete — Phase 0~5 전량 (2026-08-14)**
**Started**: 2026-08-14
**Last Updated**: 2026-08-14
**Owner plan**: 본 문서 (PLAN_44). 후속 이식은 [`PLAN_45_donor_transplant.md`](PLAN_45_donor_transplant.md)가 소유한다.

> **Migration 완결 = PLAN_44 + PLAN_45.** 본 문서만으로는 끝나지 않는다.
> 도너 인수 요구사항((iii) 판정분)은 `PLAN_44_test_triage.md`에 누적한 뒤 PLAN_45 §3으로 이관한다.

**CRITICAL INSTRUCTIONS**: 각 Phase 완료 후:
1. 완료 체크박스를 채운다
2. 품질 게이트 명령을 전부 실행한다
3. 게이트 항목이 **모두** 통과하는지 확인한다
4. "Last Updated" 갱신
5. Notes에 학습을 기록한다
6. 그 다음에만 다음 Phase로 간다

품질 게이트를 건너뛰거나 실패를 안고 진행하지 않는다.

---

## Overview

### Feature Description

현재 Store OS 백엔드의 **에이전트 실행 층을 전면 제거**한다. 후속으로 도너 레포
(`store-os`, deepagents 0.7.5 기반, 별도 zip 전달)의 에이전트 엔진을 이식하기 위한 선행 작업이다.

**본 계획의 범위는 "제거"뿐이다.** 도너 이식·포트 매핑·신규 에이전트 배선은 PLAN_45로 분리한다.
제거와 이식을 한 계획에 섞으면 롤백 지점이 사라진다.

### 확정된 선행 결정 (2026-08-14)

| 결정 | 값 | 근거 |
|---|---|---|
| 빈자리 처리 | **완전 삭제** | 사용자 확정. 엔드포인트까지 제거, OpenAPI 축소 |
| `deepagents` 핀 | **0.6.x → 0.7.5** | 도너가 `==0.7.5` 고정. 현재 `>=0.6.11,<0.7`과 하드 충돌 |
| 모델 provider | **NVIDIA GLM → DeepSeek** | 도너가 `langchain-deepseek` 사용 |
| OpenAI provider | **존치** | OKF 임베딩·비전 전용 (AGENTS.md) |

### Success Criteria — ✅ 전부 충족 (2026-08-14)

- [x] 에이전트 구현이 `src/`에서 제거됐다 — **19파일 / 8,101 LOC** (전체 diff **-18,090줄**)
- [x] 골격은 **무손상**이다 — `kernel/`·`model/`·`runtime/` 수정은 의도된 **4파일 34줄**뿐
- [x] 보안 불변식이 약해지지 않았다 — 감소분이 **제거된 기능 소유분과 정확히 일치**함을 확인
      (security 356→347: 그래프 자동제출 3·soft memory 3·delegation 1·safe_model_data 1·automation 1)
      게다가 **신규 인가 센서 11건**과 **경계 재작성 46건**이 더해졌다
- [x] `readiness` 36 · `e2e_loop` 19 — 감소분 귀속 확인 (soft memory retention 1 · tick loop 4)
- [x] OpenAPI **166 → 157**(9개 제거, 계획의 13개는 오류였다), `generated.ts` 재생성,
      웹 tsc + vitest 42 GREEN
- [x] `ruff check` · `ruff format --check` · `mypy src` 통과
- [x] 클린아키텍처 AST 가드 통과 (`test/harness/` 25건)
- [x] 스키마 처분 방침 확정 — **(a) 보존**, 파괴적 작업 0, `HUMAN_ACTIONS.md` §11

### 이 계획이 잡아낸 것 — 실측이 계획을 5번 뒤집었다

| # | 초판 계획 | 실측 결과 |
|---|---|---|
| 1 | `kernel.py` 350 LOC 전량 고아 | 절반만 고아 — **심볼 단위**로 잘라야 했다 (Phase 0) |
| 2 | 엔드포인트 **13개** 제거 | **9개** — `/tick`·manager case 3종은 에이전트 의존 0 (Phase 2) |
| 3 | `agent_decision.py` 삭제 | **존치** — 존치 ModelGateway가 쓴다 (Phase 3 선결) |
| 4 | `subagent.py` 삭제 | **분할** — `debit_parent_ledger`는 예산 원장 규칙 (Phase 3 선결) |
| 5 | `ports/inner_agent.py` 삭제 | **분할** — 공유 타입 3종을 존치 파일 13개가 쓴다 (Phase 1 A2) |

> **2026-10-07 PLAN_70 개정.** 위 표 4행의 '분할'과 아래 `subagent.py` 분할 표의 판정을 정정한다. `authorize_subagent_tool`은 '삭제'로 처분됐으나 소비자 `agents/mon03_deep_agent.py`만 지워지고 함수는 `src/domain/services/subagent.py`에 남아 있었다. `debit_parent_ledger`는 '존치' 판정이었지만 `src/` 호출처가 0건이고 부르는 곳이 시험 2파일뿐이라 '삭제'로 바꿨고 `BudgetLedger` 포트와 함께 지웠다. 이에 따라 `test/unit/domain/test_budget_ledger_atomic.py`(4건)와, 이 계획이 신설 센서로 세웠던 `test/unit/domain/test_budget_evaluation.py`(13건)도 사라졌다. 후자가 지키던 `evaluate_budget`은 호출자(`capability_tick.py`, `kernel.py`의 `run_agent_loop`)가 Phase 3에서 삭제된 뒤 `src/` 호출처가 없었다. `plan_memory_egress`는 '제품 결정 종속' 판정을 바꾸지 않고 보류로 남겼다. 삭제된 시험이 지키던 보안 불변식은 `test/security/test_run_context_authority.py`와 `test/integration/test_run_context_resolver.py`의 PG 시험 2건이 대신 지킨다.

그리고 Phase 1이 **삭제 전에** 찾아낸 두 개의 구멍:

- **A4** — "outbox 범주는 직접 실행 안 됨"의 가드와 **유일한 센서가 둘 다 삭제 대상 안에** 있었다.
  → Task 3.2a로 인가 결속 가드를 골격에 신설
- **A6** — 체크포인트 살균(전화번호·API 키 차단)이 통째로 삭제 대상 안에 있었다.
  → `domain/services/checkpoint_safety.py`로 이전 + 센서 31건

---

## 절단선 (Cut Line) — 이 계획의 핵심

도너 레포에는 **골격이 없다**. 따라서 "에이전트"만 제거하고 골격은 반드시 남긴다.

### 제거 대상 — 8,555 LOC

| 파일 | LOC | 성격 |
|---|---|---|
| `src/infrastructure/agents/` (5개) | 3,509 | inner_agent 987 · mon03_deep_agent 1268 · deep_agent_jobs 638 · model_replay 562 · inner_agent_tools 54 |
| `src/infrastructure/runtime/graph_driver.py` | 1,309 | LangGraph 그래프 조립 |
| `src/infrastructure/api/soft_memory.py` | 721 | `/v1/agent-memory/*` |
| `src/application/capability_tick.py` | 565 | capability tick 오케스트레이션 |
| `src/infrastructure/memory/` (3개) | 819 | postgres_store 491 · hooks 313 · `__init__` 15 |
| `src/application/kernel.py` | 350 | **분할**: L131–351(`KernelOrchestrator`·`RunStore`·`Interrupt`·`KernelOutcome`) 226 LOC는 고아 → **Phase 0에서 제거 완료**. 잔여 124 LOC(`run_agent_loop`·`PlannedStep`·`_INTERRUPT_KINDS`·`SideEffectExecutor`)는 `capability_tick`·`graph_driver`가 소비 → Phase 3 |
| `src/domain/services/soft_memory.py` | 269 | |
| `src/application/agent_context.py` | 226 | |
| `src/infrastructure/api/agent_runs.py` | 216 | `/v1/agent-runs` |
| `src/infrastructure/api/deep_agent_jobs.py` | 197 | `/v1/deep-agent-jobs` |
| `src/domain/services/agent_decision.py` · `subagent.py` | 172 | |
| `src/infrastructure/model/replay_gateway.py` | 109 | model_replay 의존 |
| `src/domain/interfaces/ports/inner_agent.py` | 93 | **부분 삭제** — 에이전트 전용 3종(`InnerAgentPort`·`SoftMemory*Port`)만. `RunContext`·`Observation`·`SensorPort`는 존치 파일 13개가 쓰므로 **존치 포트 모듈로 이동**(Phase 4.2a) |
| **합계** | **8,555** | |

추가: `src/infrastructure/model/nvidia_provider.py` (169) → DeepSeek provider로 **교체**(제거 아님).

### 존치 대상 — 10,821 LOC (도너에 없음, 반드시 보존)

| 경로 | LOC | 이유 |
|---|---|---|
| `src/infrastructure/kernel/` | 2,766 | ToolPolicyGateway(801) · approval_reader(567) · run_state_store(404) · run_queue(347) · capability_sensors(295) · approval_expiry(154) · tool_quota(117) · tool_audit_sink(81) |
| `src/infrastructure/model/` (replay_gateway 제외) | 2,565 | ModelGateway(1312) · budget_ledger(597) · provider · audit_sink |
| `src/infrastructure/runtime/` (graph_driver 제외, 18개) | 5,490 | tick · outbox 연결 · canary · checkpointer · artifacts · schedule_approval · tool_execution |
| 그 외 전부 | — | use_cases 34 · domain services 50 · drivers 13 · persistence · api |

> **불변식**: 존치 대상 파일이 이 계획에서 삭제되면 게이트 실패로 간주한다.

### 사라지는 엔드포인트 — **9개 (166 → 157)** ⚠️ 2026-08-14 정정

```
/v1/agent-memory/consent/withdraw              [post]
/v1/agent-memory/export                        [get]
/v1/agent-memory/proposals                     [post]
/v1/agent-memory/{memory_id}                   [delete]
/v1/agent-memory/{memory_id}/approve           [post]
/v1/agent-runs                                 [post]
/v1/agent-runs/{run_id}                        [get]
/v1/deep-agent-jobs/{job_id}                   [get]
/v1/deep-agent-jobs/{job_id}/cancel            [post]
```

#### ⚠️ 초판 13개는 오류였다 — 4개를 되살린다

Phase 2 착수 시 실측으로 잡았다. 초판은 "에이전트를 언급하는 엔드포인트"를 지운다고 봤으나,
**언급이 아니라 의존을 봐야 한다.**

| 되살린 경로 | 실측 근거 |
|---|---|
| `POST /tick` | 엔드포인트 본체는 인증·drain 가드뿐이고 `tick_runner is None`이면 **이미 503 `tick_not_configured`로 fail-close**한다(`main.py:447`). 지우면 PLAN_45가 인증·drain 하드닝(PLAN_38 Phase 8)을 재작성해야 하고, **배포된 Cloud Scheduler 계약**(PLAN_34 §3.2)이 깨진다. 존치하고 Phase 3.9에서 `tick_runner`만 끊는다 |
| `POST /v1/manager/cases/{id}/stop` | `graph_runs.stop_requested_at` 소비자가 **전부 존치**다 — `kernel/run_queue.py`·`run_state_store.py`·`outbox/{worker,aggregate_dispatch,aggregate_saga}.py`·`runtime/manager_case_control.py` |
| `POST /v1/manager/cases/{id}/takeover` | `api/manager.py`의 **에이전트 모듈 import 0건**. case 상태기계(존치 도메인) 위에 구현 |
| `POST /v1/manager/cases/{id}/resume-monitoring` | `resume_manager_case_monitoring`은 `domain/entities/manager_case.py:911` — **존치 도메인** |

> **왜 중요한가**: 이 3개는 *에이전트 배관*이 아니라 **점주가 에이전트를 멈추고 통제권을 가져오는
> 제품 기능**이다. `security/test_manager_case_control_authority.py`가 지키는 보안 표면이기도 하다.
> 지웠다면 인간 통제 어포던스를 이유 없이 제거하는 셈이었다.

동반 수정이 필요한 프론트 자산:

- `web/lib/api/generated.ts` — `OPENAPI_SHA256`·`PATH_COUNT` 재생성 (166 → 157)
- ~~`contracts.test.ts:16` takeover 단언 제거~~ → **불필요**(takeover 존치)
- ~~`route.ts:18` 명령 목록 정리~~ → **불필요**(stop·takeover·resume-monitoring 존치)
- `/v1/agent-memory`·`/v1/agent-runs`·`/v1/deep-agent-jobs`를 호출하는 BFF/surface 정리

---

## 문서 처분 (Document Disposition) — 코드 절단선을 그대로 따른다

> **원칙**: 골격 10,821 LOC가 남으므로 **그것을 서술하는 문서도 남는다.** 문서 처분은 코드 절단선과
> 같은 선에서 갈린다. `docs/plans/` 48개를 실측 분류한 결과는 아래와 같으며, PLAN_45(이식)는
> 이 표를 재판단하지 않고 그대로 따른다.

### A. 승계 (superseded_by PLAN_45) — 1건

| 문서 | 근거 |
|---|---|
| `PLAN_39_agent_system_evolution.md` | 유일하게 **에이전트 층만** 서술(M0.1~M6: inner agent·Deep Agents·MCP·sandbox). 단 §"2026-07-13 preflight" 기록은 **evidence로 보존** — 삭제하지 않고 승계 표기만 |

### B. 부분 개정 (혼합 문서 — 해당 절만) — 5건

| 문서 | 개정할 절 | 남는 절 |
|---|---|---|
| `PLAN_01_foundation.md` | P4 Kernel/HITL | P1 도메인·P2 RLS·P3 권한·P6 outbox = 골격 ✅ *(2026-08-14 Phase 0에서 1차 개정 완료)* |
| `PLAN_38_audit_remediation.md` | Phase 4~7 (F-D `/tick` 실배선) | **Phase 9 보안 동적검증 evidence는 존치** — RLS·Cypher lock-in·동시성 실증 기록 *(Phase 0에서 app-3 절 주석 완료)* |
| `PLAN_34_production_runtime_deployment.md` | `/tick` 배포 경로 | Cloud Run·Scheduler·Supabase·secrets = 골격 |
| `WORKLIST_remaining_phase1.md` | 에이전트 잔여 항목 | 나머지 |
| `PLAN_00_index.md` | §1.1 레지스트리 행 | 인덱스 자체 ✅ *(Phase 0에서 갱신 완료)* |

### C. 존치 필수 — 골격·계약 소유

| 문서 | 소유 |
|---|---|
| **`PLAN_27_agent_runtime_orchestration_contract.md`** | ⚠️ **이름만 "agent"** — 실제 소유는 RuntimeIdentity · Durable Run State · **Tool Gateway syscall 경계** · **Approval/Outbox Atomicity** · ModelGateway 계약 = **존치 골격 전체**. `Accepted as P0 Gate` |
| `PLAN_06_crosscutting.md` | security 277 · privacy · eval · quality 게이트 |
| `PLAN_28_agentops_control_plane_ready_kernel.md` | readiness manifest 36 + LAB-01 release claim block |
| `PLAN_29_langsmith_observability_contract.md` | OTel·LangSmith exporter |
| `PLAN_02_drivers.md` | 드라이버 13종 |
| `PLAN_25_phase1_wbs.md` | WBS·현재 포인터 |
| `PLAN_32 / 32A / 32B` | OKF Knowledge Plane — 에이전트와 독립 |

### D. 존치 — capability·표면 (도너가 부분 재구현하나 계약은 남음)

`PLAN_03`(EXE-01) · `PLAN_04`(MON-03) · `PLAN_05`(PEO-01) · `PLAN_05B`(MON-02) · `PLAN_35`(PEO-02) ·
`PLAN_37`(amendments) · `PLAN_40`~`PLAN_42` · `PLAN_07`~`PLAN_23`(Phase 2, 17건)

> 도너는 `classify_attendance`(PEO-02)·`prepare_payroll`·`labor_rules`·`eligibility`(LAB-01)를
> **부분 재구현**하지만, capability의 도메인 규칙·법령 근거·UX 계약은 대체하지 않는다.

### E. 🚫 삭제 절대 금지 — 사람 게이트 보유

**문서를 지우면 게이트 자체가 사라진다.**

| 문서 | 게이트 |
|---|---|
| **`PLAN_36_cap_LAB-01.md`** | 노무 전문가 **Ed25519 사인오프**(`lab01_calc_accuracy`·`lab01_eligibility_exposure`). AGENTS.md: *"코딩 에이전트가 이 사인오프를 대신하거나 readiness 값을 임의로 바꾸면 안 된다"* |
| `PLAN_43_store_incident_lifecycle.md` | reviewed runbook + forbidden-action safety review (코드로 해제 불가) |
| `PLAN_28` | LAB-01 2건 `release_claim_allowed=false` 유지 |

### F. 정리 후보 — 별도 판단 (본 계획 범위 밖)

`PLAN_26`(Applied·Overlay Reconciled) · `PLAN_24`(meeting event log·Reference) ·
`PLAN_31`(Insight Register·Tier 0 applied) · `PLAN_33`(EDD×Loop overlay)

> ⚠️ `PLAN_33`은 완전 흡수가 아니다 — `PLAN_01`에 EDD L0 센서 2건이 여전히 `[ ]` 미완으로 남아 있다
> (Phase 0에서 살아있는 경로로 재지정함). 정리 전 그 2건의 존폐를 먼저 정해야 한다.

### 집계

| 처분 | 건수 |
|---|---|
| 승계 | 1 |
| 부분 개정 | 5 |
| 존치 | 38 |
| 정리 후보(별도 판단) | 4 |

**"기존 PLAN 전부 삭제"는 성립하지 않는다.** 도너가 대체하지 않는 것(골격 계약·사람 게이트·
보안 evidence·capability 도메인 규칙)을 서술하는 문서가 38건이다.

---

## Architecture Decisions

### Layer Mapping

| Layer | 제거 | 존치 |
|---|---|---|
| Domain | `agent_decision` · `subagent` · `soft_memory` · `ports/inner_agent` | 나머지 entities · value_objects · services 50개 · ports 10개 모듈 |
| Application | `kernel` · `agent_context` · `capability_tick` | use_cases 34 · automations · tools |
| Infrastructure | `agents/` · `graph_driver` · `memory/` · `replay_gateway` · agent API 3개 | kernel/ · model/ · runtime/ 18개 · drivers · persistence · api 나머지 |

### Key Decisions

| 결정 | 근거 | 트레이드오프 |
|---|---|---|
| 제거와 이식을 **별도 PLAN**으로 분리 | 롤백 지점 보존. 섞으면 "어디까지 되돌릴지" 판단 불가 | 중간 상태에서 `/tick`이 없는 기간 발생 |
| **인수 시험을 먼저 동결**(Phase 1) 후 삭제 | 삭제하면 "무엇이 지켜져야 했는지"의 근거가 사라짐 | Phase 1이 순수 리팩터라 가시적 진척이 없어 보임 |
| 골격(kernel·model·runtime) 보존 | 도너에 ToolPolicyGateway·outbox·RLS·approval이 **없음**(grep 0건) | 도너 포트와 골격 포트를 PLAN_45에서 매핑해야 함 |
| 마이그레이션은 **삭제하지 않고** 별도 결정 | 6개가 이미 적용됨. drop은 파괴적 | 사용하지 않는 테이블이 남음 |
| `nvidia_provider` 교체(제거 아님) | ModelGateway는 존치 대상. provider만 스왑 | DeepSeek 실키 검증 필요 |

---

## Dependencies

### Required Before Starting

- [ ] 실 DB에 agent 계열 테이블 **데이터 존재 여부** 확인 (Phase 5 파괴성 판정)
- [ ] `pytest` 전체 GREEN 기준선 확보 및 기록 (제거 전 스냅샷)
- [ ] `web` 타입체크·vitest GREEN 기준선

### External Dependencies

- `deepagents` 0.6.11 → **0.7.5** (도너 고정)
- `langchain-deepseek>=1.1.0` (신규)
- `langchain-nvidia-ai-endpoints` 제거 여부 — Phase 4에서 판정

---

## Test Strategy

**원칙**: 제거 계획에서 "RED"는 *삭제 후에도 살아남아야 할 불변식 센서를 먼저 확보하는 것*이다.
구현 테스트는 구현과 함께 지우고, 불변식 센서는 포트/HTTP 경계로 옮겨 남긴다.

| 테스트 종류 | 처분 원칙 |
|---|---|
| **security 69** | 전량 존치. 구체 어댑터 결합분은 경계로 이전 |
| **readiness 7** | 전량 존치 |
| 에이전트 구현 테스트 (26개 직접 import 중) | 분류 후 삭제 또는 이전 |
| harness 소스텍스트 센서 2개 | `test_deepagents_runtime_claims.py`·`test_interrupt_node_no_sideeffect.py` — Phase 1에서 처분 결정 |
| `test_runtime_contracts.py` | 포트 삭제와 **같은 PR**에서 갱신 (HARNESS_PROTOCOL §5) |
| `contracts.test.ts` (web) | 사라진 경로 단언 제거 |

---

## Implementation Phases

### Phase 0: 고아 정리 (무위험 선행)
**Goal**: `KernelOrchestrator` 제거로 절차를 검증한다
**Status**: ✅ **Complete (2026-08-14)**

`KernelOrchestrator` 클래스는 composition root 참조가 **0**이고, `PLAN_00 §1.1` PLAN_01 행이
이미 *"잔여 = … KernelOrchestrator(레거시 OODA) 정리"*로 지시하고 있었다.

> **계획 정정**: 착수 시 "`kernel.py` 350 LOC 전부 삭제"로 썼으나 실측 결과 **모듈은 고아가 아니었다**.
> `capability_tick.py:22`와 `graph_driver.py:312`가 `run_agent_loop`·`PlannedStep`·`SideEffectExecutor`·
> `_INTERRUPT_KINDS`·`_SYNC_KINDS`를 소비한다. 따라서 고아 절반(L131–351, 226 LOC)만 제거하고
> 나머지 124 LOC는 소비처와 함께 Phase 3에서 제거한다.

#### RED
- [x] 0.1: `kernel.py` 참조 전수 확인 — 프로덕션 2곳(`capability_tick`·`graph_driver`) + 테스트 4곳
- [x] 0.1b: **삭제할 테스트의 불변식이 살아있는 경로에 있는지 검증** (아래 표)

| 고아 테스트의 불변식 | 살아있는 커버리지 |
|---|---|
| reject → 부작용 없음 | `test/security/test_capability_graph_no_auto_submit.py:66` |
| resume nonce 단회성 | `test/integration/test_resume_exactly_once.py:41` · `test_runtime_state_machine.py:53` |
| fail-closed executor | `test/unit/application/test_capability_tick.py:407` (+ `src/` 7개 raise 지점) |

#### GREEN
- [x] 0.2: `kernel.py` L131–351 제거 (226 LOC) — `RunStore`·`Interrupt`·`KernelOutcome`·`KernelOrchestrator`.
      미사용 import 정리, 모듈 docstring 갱신. 350 → **124 LOC**
- [x] 0.3: 고아 테스트 3종 삭제 — `test_graph_nodes.py`·`test_hitl_resume.py`·`test_kernel_fail_closed_executor.py`
- [x] 0.4: `test/fakes.py`에서 `InMemoryRunStore`·`_RunRow`·`RunCASConflict`·fake `ResumeAlreadyConsumed` 제거 (113 LOC)
      — 소비처가 위 3개 테스트뿐이었다
- [x] 0.5: dangling 참조 정리 — playbook(`lookup.yml`·card·checklist·playbook·generator·index.jsonl 2종) ·
      `RESEARCH_langchain_agent_harness_best_practices.md` · `TESTING.md` P4 행 ·
      `.claude`/`.codex` SKILL.md(바이트 동일 미러 유지)
- [x] 0.6: `PLAN_01`(현재형 주장 2곳 + PLAN_33 센서 재지정) · `PLAN_38`(app-3 이행 기록 주석) 갱신

#### 품질 게이트
- [x] 전체 스위트: **2,092 passed · 497 skipped · 2 failed · 0 error** (2,591, 100% 완주)
- [x] `pytest -m security`: **277 passed / 79 skipped** — 삭제 파일의 security 마커 **0개** 확인
- [x] `pytest -m readiness`: **36 passed / 1 skipped**
- [x] `ruff check src test` PASS · `ruff format --check src test scripts` 793 files
- [x] `mypy src` — 306 files, no issues
- [x] `pytest test/harness/` — 29 passed (clean-arch·미러·self-check)
- [x] `PLAN_00 §1.1` PLAN_01 행 잔여 해소 + PLAN_44 행 신규 등록

**실패 2건 귀책 판정**: `test_tick_concurrency.py` 2건은 **사전 존재**. `git stash`로 `pre-plan44`
기준선을 복원해 동일 재현했다. 원인은 로컬 Postgres 미기동(5432·5433 모두 `ConnectionTimeout`)이며,
해당 테스트는 `checkpointer`·`graph_driver`만 임포트하는데 둘 다 본 Phase에서 변경하지 않았다.

**롤백**: 단일 커밋 revert. 전체 되돌리기는 태그 `pre-plan44`.

---

### Phase 1: 인수 시험 동결 (삭제 전 필수)
**Goal**: 삭제 후에도 살아남을 불변식 센서를 경계 기준으로 재작성한다
**Status**: Pending

**이 Phase를 건너뛰면 이후 전부가 무의미하다.** 26개 테스트가 구체 어댑터를 직접 import하고 있어,
삭제와 함께 지우면 "새 에이전트가 옛 것만큼 안전한가"를 판정할 근거가 사라진다.

> **계획 정정 (2026-08-14)**: 대상이 26개가 아니라 **37파일 / 219테스트**다. 종전 26은
> `infrastructure.agents`+`graph_driver`만 센 수치이고, `capability_tick`·`infrastructure.memory`·
> `domain.services.soft_memory`를 포함하면 37이 된다.

#### RED
- [x] 1.1: 37개 직접 결합 테스트를 분류 → **`docs/plans/PLAN_44_test_triage.md`** (2026-08-14 · **rev2**)

> **⚠️ rev2 전면 정정**: 1차 분류(파일 경로·pytest 마커 기준)가 **틀렸다.**
>
> | | 초판 | **rev2 (테스트명·단언 실측)** |
> |---|---|---|
> | A. 불변식 센서 | 62 | **~210** |
> | B. 구현 테스트 | 63 | **~9** |
> | C. 보류 | 94 | 0 |
>
> 실제 테스트 함수명과 단언을 열어보니 거의 전부가 *구현 동작*이 아니라 **계약 단언**이었다.
> 근본 이유는 SPEC §5.1 — *"권한 강제·격리·자율성 게이트는 프롬프트가 아니라 `test/`가 강제한다"*.
> 따라서 `test/unit/agents/`에 있는 것조차 "inner agent가 어떻게 도나"가 아니라
> **"inner agent가 무엇을 못 하나"**를 검증한다. `unit/`에 있다고 구현 테스트가 아니다.
>
> **함의**: 도너가 통과해야 할 인수 시험(~210)이 **도너 자체 스위트(61파일/6,778 LOC)보다 크다.**

- [x] 1.1a: **불변식 10군으로 재구성** (재작성 단위) — A1 테넌시·격리 / A2 신원·권위 / A3 승인·HITL /
  A4 도구 정책 / A5 예산 / A6 PII·살균 / A7 메모리 propose-only / A8 멱등·exactly-once /
  A9 fail-closed / A10 관측성·전체 루프
- [x] 1.1b: **로컬 DB 기동 확보** — `docker compose -f deploy/local/compose.yaml up -d storeos-db kp-db`
  (5433 storeos / 5432 kp-db, 기존 볼륨에 151 테이블). *초판의 "compose 파일 없음"은 오류였다.*
  ⚠️ 도너 `store-os-postgres-1`도 호스트 5433을 쓰므로 동시 기동 금지
- [ ] 1.2: 불변식군 A1~A10을 **도너와 대조** 후 포트/HTTP 경계 기준 재작성.
  **옛 구현으로 GREEN 확인**(기준선)
  - A1(테넌시)이 최대 갭 — 도너에 RLS 없음. 단 이 군은 **골격이 계속 보장**하므로 센서를 경계로
    옮기면 에이전트 교체와 무관하게 GREEN 유지가 가능하다

#### GREEN
- [ ] 1.3: harness 소스텍스트 센서 2개 처분
  - `test_deepagents_runtime_claims.py` — `graph_driver.py` 문자열 assert. 삭제 대상 파일을 읽으므로 **재작성 필수**
  - `test_interrupt_node_no_sideeffect.py` — 동일
- [ ] 1.4: security 69 · readiness 7 전량 GREEN 재확인 (제거 전 기준선 스냅샷 기록)

#### 품질 게이트
- [ ] `pytest -m security` — 69개 전량 GREEN
- [ ] `pytest -m readiness` — 7개 전량 GREEN
- [ ] 분류표에 미판정(C) 0건
- [ ] 이전된 센서가 **구체 어댑터를 import하지 않음** 확인

**롤백**: 테스트만 변경했으므로 revert 안전.

---

### Phase 2: 계약 축소 (API + OpenAPI + 프론트)
**Goal**: **9개** 엔드포인트를 제거하고 프론트 계약을 정합시킨다
**Status**: ✅ Complete (2026-08-14)

구현보다 **계약을 먼저** 줄인다. 그래야 Phase 3에서 구현을 지울 때 표면이 이미 정리돼 있다.

> ⚠️ 2026-08-14 정정: 13개 → **9개**. `/tick`과 manager case 3종은 에이전트 의존이 없어 존치한다
> (근거는 위 "사라지는 엔드포인트" 절). 이에 따라 2.2·2.4·2.6은 **불필요**로 취소한다.

#### GREEN
- [x] 2.3: `agent_runs`·`deep_agent_jobs`·`soft_memory` **라우터 등록 해제** ✅ (파일 삭제는 Phase 3.6)
- [x] 2.5: `generated.ts` 재생성 ✅ **166 → 157 paths · 263 → 258 schemas** · SHA256 갱신
- [x] 2.7: BFF·surface 죽은 호출처 — **실측 0건** (제거 표면은 백엔드 전용이었다)
- [x] ~~2.2 `/tick` 제거~~ — **취소**(존치: 인증·drain 가드 + 503 fail-close, Scheduler 계약)
- [x] ~~2.4 manager case 3종 제거~~ — **취소**(존치: 에이전트 의존 0, 보안 표면)
- [x] ~~2.6 web route.ts 명령 목록~~ — **취소**(3종 존치로 변경 불요)
- [x] ~~2.1 contracts.test.ts takeover 단언 제거~~ — **취소**(동상)

#### REFACTOR
- [x] 2.9: `test_agent_run_factory_pg.py` **심볼 단위** 정리 — API 테스트 2건 + 픽스처/헬퍼
      124줄 제거, **존치 `PostgresAgentRunFactory` 테스트 3건은 유지**
      (frozen policy 원자성 · deployment bundle 거부 · idempotency 직렬화 = A2·A8 불변식)

#### 품질 게이트 — 전부 통과 ✅ 2026-08-14
- [x] `python scripts/tools/generate_openapi_types.py` — drift 0, byte-current 테스트 GREEN
- [x] web 타입체크(web + mobile `tsc --noEmit`) 통과
- [x] web vitest **42 passed / 1 skipped** (`contract-parity.test.ts` 포함)
- [x] `ruff check src test` · `mypy src` (307 files) 통과
- [x] **마커 무손상**: security **356** · readiness **37** · e2e_loop **23** — 기준선 그대로
      (제거된 2건은 마커 없는 API 테스트였다)

**롤백**: API 라우터 등록 복원 + `pnpm api:generate` 재실행.

---

### ⚠️ Phase 3 선결 조사 결과 (2026-08-14) — 절단선 재정정

Phase 2 완료 후 **삭제 모듈을 import 하는 존치 파일**을 기계적으로 전수 조사했다
(`test` 40파일/217건 · `src` 8파일). 초판 절단선의 오류 2건과 이동 대상 1건이 드러났다.

#### 🚫 삭제 취소 — `domain/services/agent_decision.py` (79 LOC)

| | |
|---|---|
| 무엇 | model이 낸 typed decision JSON의 **엄격 파서**(미지 필드 거부·reason 2,000자·evidence 64개 상한·uncertainty enum) |
| 순수성 | stdlib + `src.domain`만 — **도메인 순수** |
| 존치 소비자 | **`infrastructure/model/gateway.py:837`** `structured_output = parse_agent_decision(output_ref)` |
| 센서 | `test/unit/api/test_agent_decision_v2_contract.py` 2건 |

> 지웠다면 **존치 ModelGateway가 import 에러로 죽는다.** 게다가 이 파서는 도너가 낼 결정을
> 검증할 바로 그 계약이다 — 삭제가 아니라 **인수 기준**으로 써야 한다.

#### ✂️ 분할 필요 — `domain/services/subagent.py` (93 LOC)

| 심볼 | 소비자 | 처분 |
|---|---|---|
| `authorize_subagent_tool` | `agents/mon03_deep_agent.py`(삭제) | 삭제 |
| `plan_memory_egress` | 소프트메모리 경로 | 제품 결정 종속 |
| **`debit_parent_ledger`** | `test/unit/domain/test_budget_ledger_atomic.py` **4건** | **존치** — 부모-자식 예산 차감 규칙 |
| 런타임 매니페스트 상수 | `test/unit/kernel/test_subagent_runtime_manifest.py` 3건 | 판정 필요 |

> ⚠️ **A5 (ii) 집계 보정**: `test_budget_ledger_atomic.py` 4건을 "결합 0"으로 셌으나,
> A5 재검사에 쓴 인라인 패턴에 `services.subagent`가 빠져 있었다. `/tmp/coupling.sh`의
> 정본 패턴에는 있다. 결론(예산 규칙은 도메인에 존치)은 유효하나 **경로가 하나 더 있다.**

> **2026-10-07 PLAN_70 개정.** 위 표의 `authorize_subagent_tool`은 '삭제', `debit_parent_ledger`의 '존치'는 '삭제'로 정정하고 둘 다 지웠다. `test_subagent_runtime_manifest.py`의 3건 중 2건(`test_leaf_subagent_cannot_receive_write_tools`, `test_subagent_budget_debits_parent_ledger`)을 지우고 `plan_memory_egress` 시험 1건이 남는다. 자세한 사유와 대체 시험은 이 문서 4행 아래 개정 문단에 있다.

#### 📦 이동 필요 — `DecideResult`

`application/capability_tick.py:83`에 정의돼 있는데 **존치** `runtime/schedule_approval.py:21,191,255`가
쓴다. 경계 DTO이므로 `ports`로 옮긴다. 단 필드에 `MemoryProposalCandidate`가 있어
**소프트메모리 결정에 종속**된다(존치 시 그대로, 폐기 시 필드 제거).

#### 존치 파일의 삭제 모듈 import — 전수 (Phase 3.10 정본)

| 존치 파일 | import 대상 | 처리 |
|---|---|---|
| `ports/model_gateway.py:13` | `services.soft_memory.MemoryProposalCandidate` | 소프트메모리 결정 종속 |
| `ports/__init__.py:147` | 동상 (재수출) | 동상 |
| `kernel/policy_hook.py:29` | `services.soft_memory.SOFT_MEMORY_PROPOSAL_TOOL` | 동상 |
| `model/gateway.py:25` | `services.agent_decision.parse_agent_decision` | **삭제 취소로 해소** |
| `runtime/schedule_approval.py:21` | `capability_tick.DecideResult` | **ports로 이동** |
| `api/main.py` | 서비스 클래스 3종 | Phase 3.6에서 함께 |
| `composition.py` | 9종 | Phase 3.9 |

> **초판 3.10**은 `policy_hook`·`approval_expiry`·`tick_maintenance`를 지목했으나
> 실측 목록과 다르다. 위 표가 정본이다.

---

### Phase 3: 에이전트 구현 삭제
**Goal**: 8,555 LOC 중 구현부를 제거한다
**Status**: ✅ Complete (2026-08-14) — 실측 **18,090줄** 제거

#### 실행 결과 — ✅ 2026-08-14 완료

| 항목 | 실측 |
|---|---|
| **src 삭제** | **19파일 / 8,101 LOC** |
| **test 삭제** | **39파일 / 9,407+ LOC** |
| 전체 diff | 65+ files, **-18,090 lines** |
| **존치 골격 수정** | **4파일 / 34줄 삭제뿐** (soft memory 참조 + `DecideResult` 재지정) |

#### 선행 이동 (삭제 전 필수였다)
- [x] `DecideResult` → **`ports/capability_runtime.py`** 신설 (존치 `schedule_approval.py`가 소비)
- [x] `ports/inner_agent.py` **분할** → `ports/sense.py` 신설(`RunContext`·`Observation`·`SensorPort` 존치)
      + 에이전트 전용 3종(`InnerAgentPort`·`SoftMemory*Port`) 삭제 — **Phase 4.2a를 여기서 처리**

#### GREEN
- [x] 3.2: `src/infrastructure/agents/` 삭제 (5파일)
- [x] 3.3: `runtime/graph_driver.py` 삭제 (1,222)
- [x] 3.4: `application/{capability_tick,agent_context,kernel}.py` 삭제
- [x] 3.5: `infrastructure/memory/` 삭제 (3파일)
- [x] 3.6: `api/{soft_memory,agent_runs,deep_agent_jobs}.py` 삭제
- [x] 3.7: `domain/services/soft_memory.py` 삭제 — **`agent_decision.py`·`subagent.py`는 존치**(선결 조사)
- [x] 3.8: `model/replay_gateway.py` 삭제 (109)
- [x] 3.9: composition root 배선 제거 — 함수 **8개 / 401줄**
      (`_build_default_graph_runtime` 214 · `build_mon03_dossier_runtime` 83 · `_build_agent_run_components` 39 ·
      `_default_graph_driver` 23 · 서비스 빌더 4종). `main.py` 서비스 배선·파라미터·readiness 항목 제거

#### REFACTOR — 2차 파급 9건 (전부 해소)
- [x] `test_runtime_contracts.py` 계약 sentinel — `soft_memory_refs`·`soft_memory_context`·`memory_candidates` 제거
- [x] `capability_catalog.py` — `propose_soft_memory` 5건 제거
- [x] `readiness_manifest.json` — soft memory retention 엔트리 1건 제거 (33 → 32)
- [x] `test_app.py` — agent run service 배선 단언 제거
- [x] `test_automation_service_identity.py` — **소스텍스트 단언을 존치 계약 단언으로 축소**
      (resolver 시그니처에 caller 권위 인자 불가 = 실제 불변식)
- [x] `test_tick_runtime.py` — seam driver 주입 (테넌트 순회·스위퍼 오류 격리 불변식 보존)
- [x] `test_schedule_api_pg.py` — 그래프 전체 루프 1건 제거 → A10 도너 요구

#### 경계 재작성 — 삭제분을 *통해* 검증하던 존치 불변식 3건 보존
- [x] `test_safe_model_data.py` — 8건 중 **7건 존치**(순수 도메인), `agent_context` 경유 1건만 제거
- [x] `test_checkpoint_retention_pg.py` — 그래프 대신 **checkpointer `put()` API**로 재작성
- [x] `test_graph_checkpointer_durable.py` — **최소 로컬 게이트 그래프**로 재작성
      (durable HITL resume은 checkpointer 속성이지 에이전트 속성이 아니다)

#### 소스텍스트 센서 3종 — 예측대로 전부 깨짐 → 삭제·이관
`test_delegation_policy_soft_memory_boundary.py` · `test_deepagents_runtime_claims.py` ·
`test_interrupt_node_no_sideeffect.py`. **grep 결합 0이지만 삭제 대상을 경로로 읽는다**(Phase 1 교훈).
그중 **"승인 게이트 노드는 부작용이 없다"**(2건)는 도너 인수 요구로 이관한다.

#### 품질 게이트 — 전부 통과 ✅
- [x] `pytest -m "not awaiting_impl"` — **exit 0 · 실패 0 · 수집 2,419건**
- [x] `ruff check src test` · `ruff format --check` · `mypy src` (290 files)
- [x] `pytest test/harness/test_clean_arch_boundaries.py` GREEN
- [x] **존치 10,821 LOC 무손상** — `kernel/`·`model/`·`runtime/` 수정은 의도된 4파일 34줄뿐

#### 마커 감소분 — 제거된 기능 소유분과 일치
| 마커 | 전 | 후 | 차 | 귀속 |
|---|---|---|---|---|
| security | 356 | **347** | -9 | 그래프 자동제출 3 · soft memory API/RLS 3 · delegation 1 · safe_model_data 1 · automation 소스단언 1 (+ **신규 인가 센서 4** 상쇄 전 -13) |
| readiness | 37 | **36** | -1 | soft memory retention health |
| e2e_loop | 23 | **19** | -4 | `test_tick_capability_loop.py` 전량 |

**롤백**: Phase 단위 단일 커밋 revert. Phase 2가 선행돼 있어 API 표면은 이미 정합.

---

### Phase 4: 포트 계약 삭제 + provider 교체
**Goal**: 계약 표면을 정리하고 DeepSeek로 전환한다
**Status**: ✅ Complete (2026-08-14) — 실키 스모크만 사람 대기

#### 실행 결과 — 2026-08-14 완료

- [x] 4.1 계약 sentinel 정리 — 포트 삭제와 **같은 커밋**(Phase 3)에서 처리 (HARNESS_PROTOCOL §5)
- [x] 4.2a/4.2b **Phase 3에서 선행 처리** — `ports/sense.py` 신설 + `ports/inner_agent.py` 삭제
- [x] 4.3 `ports/model_gateway.py` soft memory 참조 정리 (Phase 3)
- [x] 4.4 `pyproject.toml` — `deepagents` **`==0.7.5`** 고정. **미사용 상태에서 올려 충돌을 무위험 해소**
      (`langchain-nvidia-ai-endpoints` 제거 → `langchain-deepseek>=1,<2` 추가)
- [x] **4.5 DeepSeek 전환 — 7지점 전부**

| # | 지점 | 실행 |
|---|---|---|
| ① | `pyproject.toml` | `langchain-deepseek` 추가·NVIDIA 제거 |
| ② | `model/nvidia_provider.py` | → **`deepseek_provider.py`** (`ChatDeepSeek`, `make_deepseek_provider`, `DeepSeekTransientError`) |
| ③ | **`provider_allowlist`** | static·postgres 둘 다 `("nvidia",)` → `("deepseek",)` — **빠뜨렸으면 전 모델콜 fail-closed** |
| ④ | `postgres_policy_provider.py` | 동상 + `_DEFAULT_MODEL` → `deepseek-chat` |
| ⑤ | `routing_gateway.py` | `NVIDIA_ALLOWED_MODELS` → `DEEPSEEK_ALLOWED_MODELS` |
| ⑥ | `ports/policy.py` 주석 | 갱신 |
| ⑦ | `.env.example` | `DEEPSEEK_*` 5개 키로 교체 |

추가로 `composition.py`(키·타임아웃·재시도·모델·allowlist), `model_pricing.py`(DeepSeek 요율 2종),
`scripts/checks/smoke_model_providers.py`, GitHub Actions 2종, `deploy/gcp/bootstrap-production.sh`,
Dockerfile, 테스트 **27파일**을 함께 전환했다.

> 🔍 **`seed`는 넘기지 않는다** — context7로 `ChatDeepSeek` 생성자를 확인한 결과 `seed` 파라미터가
> 없고, DeepSeek는 temperature=0에서도 재현을 보장하지 않는다고 명시한다. 없는 결정성을
> 시그니처로 약속하지 않는다. **호출별** `_model_seed`는 OpenAI 호환 요청 필드라 그대로 유지된다.

- [x] 4.6 `langchain-nvidia-ai-endpoints` **제거 확정** (다른 소비처 0)
- [x] 4.7 **OpenAI 존치 확인** — OKF 임베딩·비전 전용, `embedding_provider`는 별도 frozen route
- [x] 4.8 `uv lock` 재해결 → `uv sync` — `deepagents 0.7.5`·`langchain-deepseek 1.1.0` 설치 확인

#### 품질 게이트 — 전부 통과 ✅
- [x] `uv run pytest -m "not awaiting_impl"` — **exit 0** (실패 1건은 allowlist 단언 문자열, 즉시 수정)
- [x] `uv run pytest -m "security or readiness or e2e_loop"` — exit 0
- [x] `ruff check` · `ruff format --check` · `mypy src`
- [x] `test/harness/` 25건 GREEN (미러·clean-arch·self-check)
- [x] `TESTING.md` 죽은 참조 **26건** 주석 처리(PLAN_45 인수 표기) · `AGENTS.md` 상태 갱신
- [ ] **DeepSeek 실키 스모크 1회** — ⚠️ **사람 필요**: `DEEPSEEK_API_KEY` 발급 후
      `scripts/checks/smoke_model_providers.py` 실행. 코딩 에이전트가 대신할 수 없다

> ⚠️ **환경 정정**: 이 세션의 초기 게이트는 시스템 python으로 돌았다. 정본은 **uv venv**이며
> (`AGENTS.md`: `uv sync --frozen --group dev`), Phase 4부터 `uv run`으로 검증한다.
> `uv lock` 재해결이 langchain-core·langgraph·openai 등도 올렸으나 전량 GREEN이다.

**롤백**: `pyproject.toml`·`uv.lock` 복원 + `uv sync`.

---

### Phase 5: 스키마 처분 (사람 결정 필요)
**Goal**: 사용하지 않게 된 테이블의 처분 방침을 확정한다
**Status**: ✅ Complete (2026-08-14) — **(a) 보존 확정, 파괴적 작업 0**

에이전트 계열 마이그레이션 **7개가 이미 적용돼 있다** (2026-08-14 `0047` 추가 발견):

```
0025_agent_runtime_identity.sql      0041_soft_memory_subject_authority.sql
0029_agent_tool_execution.sql        0046_soft_memory_retention_health.sql
0031_agent_soft_memory.sql           0047_inner_model_result_replay.sql
0033_deep_agent_jobs.sql
```

> 🚨 **`deep_agent_jobs`는 제품 기능 F06과 DB 레벨에서 하드 결합돼 있다** (2026-08-14 실측).
> `0060_f06_dossier_cases.sql`이:
>
> - **외래키** — `FOREIGN KEY (tenant_id, deep_agent_job_id) REFERENCES deep_agent_jobs(tenant_id, job_id)` (L48-49)
> - **상태 제약** — `dossier_researching` 상태는 `capability='mon03' AND job_kind='mon03_grant_dossier'`인
>   `deep_agent_jobs` 행이 **존재해야** 성립 (L321-325)
>
> 따라서 `deep_agent_jobs` 테이블은 **드롭할 수 없다** — F06 FK가 막는다. 그리고 F06의 dossier 조사
> 상태는 **MON-03 deep agent job의 존재를 전제**한다. 새 에이전트가 이 기능을 대체하려면
> ① 같은 형태의 `deep_agent_jobs` 행을 생산하거나 ② F06 스키마를 함께 개정해야 한다.
> **어느 쪽이든 Phase 3 단순 삭제로는 안 된다.**

마이그레이션 파일은 **삭제하지 않는다** — 이미 적용된 이력이라 지우면 재현 불가능해진다.
처분은 신규 drop 마이그레이션(`0072_*`)으로만 가능하며 **파괴적**이다.

#### 결정 항목

> **⏸ 2026-08-14 보류 결정**: soft memory(`0031`·`0041`·`0046`)·model replay(`0047`) 존폐를
> 보류했다. **보류 시 기본 처분 = (a) 보존** — 코드·테이블 어느 것도 지우지 않는다.
> 재개 조건과 판단 재료는 `PLAN_45 §7`에 있다(soft memory = PLAN_35 web 표면 착수 시,
> model replay = PLAN_45 Phase 2 ModelGateway 접합 시).
>
> `deep_agent_jobs`(`0033`)는 **F06 하드 FK 때문에 애초에 drop 불가**다(위 경고 참조).

- [x] **5.1: 행 수 실측 완료** (2026-08-14, 로컬 개발 DB)

| 테이블 | 행 수 |
|---|---|
| `agent_soft_memories` · `agent_soft_memory_events` · `agent_tool_authorizations` | 0 |
| `agent_trace_baselines` · `agent_trajectory_events` | 0 |
| `deep_agent_jobs` · `deep_agent_job_events` · `deep_agent_results` | 0 |
| `inner_model_results` | 0 |
| `soft_memory_retention_health` | **2** (테스트 잔여) |

> ⚠️ **production 행 수는 미확인이다.** 로컬이 0행이라는 사실이 prod 안전을 뜻하지 않는다.
> drop 판단 전 반드시 prod를 확인해야 한다.

- [x] **5.2: (a) 보존 확정** — 비파괴. 마이그레이션 파일도 코드도 테이블도 지우지 않았다.
      보류 항목(soft memory·model replay) 재개 시에만 (b)(c)를 재검토한다
- [x] **5.3: `docs/HUMAN_ACTIONS.md` §11에 기록** — 제품 결정 2건(11.1·11.2),
      실행 승인 1건(11.3), 실키 스모크(11.4), 기능 중단 고지(11.5)

#### 품질 게이트
- [x] 사람 승인 기록 존재 — `docs/HUMAN_ACTIONS.md` §11
- [x] (b)(c) 미선택 → 롤백 SQL 불요 (무변경)
- [x] `pytest -m readiness` — **36 GREEN**, manifest 영향 없음

**롤백**: (a)는 무변경. (b)(c)는 덤프 복원.

---

## Risk Assessment

| 리스크 | 확률 | 영향 | 완화 |
|---|---|---|---|
| security 69가 조용히 약해짐 | **중** | **높음** | Phase 1에서 경계 기준 재작성 후 기준선 확보. Phase 3·4 게이트에서 **개수 유지** 검증 |
| 존치 대상을 함께 삭제 | 중 | 높음 | 게이트에 `git diff --stat` 기반 무손상 검증 포함 |
| soft_memory 참조가 골격에 남아 import 에러 | **높음** | 중 | Phase 3.10에서 kernel·runtime 참조 정리를 명시 작업으로 분리 |
| OpenAPI 축소로 프론트 런타임 오류 | 중 | 중 | Phase 2에서 계약을 **먼저** 줄이고 e2e로 검증 |
| deepagents 0.7.5 호환 문제 | 중 | 중 | 0.7.5의 유일한 소비처(`mon03_deep_agent`)를 Phase 3에서 이미 삭제 → Phase 4 시점엔 소비처 0 |
| 마이그레이션 drop으로 데이터 소실 | 낮 | **높음** | Phase 5를 사람 승인 게이트로 분리. 기본값=보존 |
| PLAN_36 LAB-01 사인오프 영향 | 낮 | 높음 | 제거 대상에 LAB-01 계열 없음. readiness 값 **불변** 확인을 게이트에 포함 |

---

## Rollback Strategy

Phase마다 **단일 커밋**으로 묶어 독립 revert가 가능하게 한다.

| Phase | 롤백 |
|---|---|
| 0 | 커밋 revert |
| 1 | 커밋 revert (테스트만 변경) |
| 2 | 라우터 등록 복원 + `pnpm api:generate` |
| 3 | 커밋 revert (Phase 2 선행이라 표면 정합 유지) |
| 4 | `pyproject.toml`·`uv.lock` 복원 + `uv sync` |
| 5 | (a) 무변경 / (b)(c) 덤프 복원 |

**전체 되돌리기**: Phase 0 직전 태그(`pre-plan44`)로 리셋.

---

## Progress Tracking

- Phase 0 (고아 정리): **100%** ✅ 2026-08-14 — 339 LOC 제거(src 226 + fakes 113), 테스트 3종 삭제
- Phase 1 (인수 시험 동결): **100%** ✅ 2026-08-14 — A1~A10 전량 분류·재작성 완료
  - **신설 센서 46건**: `test_budget_evaluation.py` 13 · `test_checkpoint_safety.py` 31 ·
    `test_checkpoint_tenant_isolation.py` 재작성 2. 전부 뮤테이션으로 감지 실증
  - **골격 이전**: 체크포인트 살균 79 LOC → `domain/services/checkpoint_safety.py`
    (`graph_driver.py` 1,309 → 1,230)
  - **공백 발견 → Task 3.2a 신설**: outbox 범주 직접실행 금지의 가드·센서가 둘 다 삭제분에만 존재
  - 최종 누계: (i) 재작성 10(7 완료·3은 도너 대조로 전환) · (ii) 무작업 **146** · (iii) 도너 요구 **125**
  - 상세: [`PLAN_44_test_triage.md`](PLAN_44_test_triage.md)
- Phase 2 (계약 축소): **100%** ✅ 2026-08-14 — 9개 엔드포인트 해제(166→157 paths, 263→258 schemas),
  프론트 죽은 호출처 0, 마커 무손상(356/37/23). **절단선 정정**: 13개→9개(`/tick`·manager case 3종 존치)
- Phase 3 (구현 삭제): **100%** ✅ 2026-08-14 — src 19파일 8,101 LOC · test 39파일 · 총 -18,090줄.
  존치 골격 수정 4파일 34줄뿐. 전체 스위트 exit 0(2,419건 수집), 2차 파급 9건 전부 해소
- Phase 4 (포트 + provider): **100%** ✅ 2026-08-14 — DeepSeek 7지점 전환, `deepagents==0.7.5` 고정,
  `langchain-deepseek` 도입. uv 환경에서 전량 GREEN. 잔여=실키 스모크(사람)
- Phase 5 (스키마 처분): **100%** ✅ 2026-08-14 — 행 수 실측(로컬 전부 0, prod 미확인) 후
  **(a) 보존 확정**. 테이블·마이그레이션 무변경. 결정·승인 항목은 `HUMAN_ACTIONS.md` §11

**Overall: 약 4%** (제거 진척 339 / 8,555 LOC)

### ⚠️ 착수 전 환경 조건

로컬 Postgres가 떠 있지 않으면 **스위트의 19%(497건)가 skip**된다(Phase 0 실측). Phase 1의
인수 시험 동결과 Phase 3의 삭제 검증은 DB 의존 테스트가 실제로 돌아야 의미가 있으므로,
`docker-compose`로 PG(5433) + kp-db를 먼저 기동한다. 기동 없이 GREEN을 근거로 삼지 않는다.

---

## Notes & Learnings

- (2026-08-14) 최초 추정 5,768 LOC → 실측 **8,555 LOC**. soft memory 계열
  (`api/soft_memory` 721 · `memory/` 819 · `domain/services/soft_memory` 269 · `capability_tick` 565)이
  에이전트에 딸려 나오는 것을 초기에 놓쳤다. 인벤토리는 grep 1회가 아니라 역참조 추적으로 잡아야 한다.
- (2026-08-14) 도너 레포에 **RLS·outbox가 없다**(grep 0건). 도너의 격리는 LangGraph Store
  네임스페이스 수준이다. 따라서 `kernel/`·`runtime/` 골격은 제거 대상이 아니라 **보존 대상**이며,
  이 판단이 절단선 전체를 결정했다.
- (2026-08-14) 에이전트 실행 층의 프로덕션 fan-in이 `composition.py` 한 파일뿐이라 코드 제거 자체는
  싸다. 비용은 26개 테스트 결합과 13개 엔드포인트 계약에 있다.
- (2026-08-14, Phase 0) **"고아"는 클래스 단위와 모듈 단위가 다르다.** `KernelOrchestrator` 클래스는
  composition 참조 0이었지만 같은 파일의 `run_agent_loop`·`SideEffectExecutor`는 살아 있었다.
  이후 Phase에서도 파일 단위가 아니라 **심볼 단위로 fan-in을 확인**해야 한다.
- (2026-08-14, Phase 0) 테스트를 지우기 전 **불변식이 살아있는 경로에 있는지 먼저 증명**하는 절차가
  실제로 값을 했다. `test_kernel_fail_closed_executor.py`의 6개 중 DEGRADE 마커·InMemory store 멱등성
  2건은 처음엔 고아인지 불분명했고, 역참조로 확인해서야 고아로 판정됐다.
- (2026-08-14, Phase 0) **계획의 "security 69"는 테스트 수가 아니라 파일 수였다.** Phase 3·4 게이트의
  "개수 유지" 판정은 **테스트 수 기준**으로 한다.
- (2026-08-14, Phase 1) **DB 유무가 게이트 수치를 완전히 바꾼다.** 로컬 Postgres 미기동 시
  security는 277 passed/79 skipped로 보이지만, 기동하면 **356 passed / 0 skipped**다. 79건이
  조용히 빠져 있었다. 게이트 판정은 **반드시 DB 기동 상태에서** 한다.

### 📌 확정 기준선 (2026-08-14, `storeos-db`+`kp-db` 기동, Phase 0 반영 후)

| 스위트 | passed | skipped | failed |
|---|---|---|---|
| 전체 (`-m "not awaiting_impl"`) | **2,582** | 9 | **0** |
| `-m security` | **356** | 0 | 0 |
| `-m readiness` | **37** | 0 | 0 |
| `-m e2e_loop` | **23** | 0 | 0 |

Phase 2~4의 "감소 시 실패" 판정은 이 표를 기준으로 한다.
- (2026-08-14, Phase 0) 삭제한 테스트 3종이 **문서·playbook 12곳에서 참조**되고 있었다. 그중
  `lookup.yml`·checklist·card는 **실행 가능한 pytest 명령**이라 그대로 두면 다음 개발자에게서 실패한다.
  이후 Phase에서도 삭제 시 `grep -rn "<파일명>" --include=*.md --include=*.yml`을 필수 절차로 둔다.
- (2026-08-14, Phase 0) `capability_tick.py:338`의 `ExecutorRequired` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)(app-3 fail-closed)는 **Phase 3에서
  집을 잃는다.** Phase 1 분류표에 (A) 불변식 센서로 올려 경계 기준 재작성 대상에 포함할 것.
- (2026-08-14) 백그라운드 `pytest ... | tail -N`은 **파이프 마지막 명령의 exit code**를 반환해 실패를
  성공으로 오독하게 만든다. 스위트는 파일로 리다이렉트하고 `$?`를 별도로 확인한다.
- (2026-08-14, Phase 1.2) **"결합돼 있다"와 "재작성이 필요하다"는 다르다.**
  `test_checkpoint_tenant_isolation.py`는 `graph_driver`를 import하지만 9건 중 **2건만** 실제로
  쓰고 있었다. import 목록이 아니라 **테스트 본문**을 봐야 재작성 물량이 나온다.
- (2026-08-14, Phase 1.2) **재작성한 센서는 뮤테이션으로 감지력을 실증해야 한다.** 그리고 이 레포에서
  RLS 뮤테이션은 setup **이후**에 주입해야 한다 — `build_graph_checkpointer(run_setup=True)`가
  `install_checkpoint_rls`를 자동 호출해 자가치유하므로, 앞에서 끄면 조용히 복구된 채 통과한다.
  이 함정 때문에 1차 뮤테이션 시도는 "센서 무효"라는 **오판**을 낼 뻔했다.
- (2026-08-14, Phase 1.2) **불변식군마다 "강제 지점"이 어느 층인지가 처분을 결정한다.**
  A1(테넌시)은 강제가 **DB/골격**에 있어 센서를 경계로 옮기면 살아남는다(재작성 2 / 무작업 7).
  A2(신원·권위)는 강제가 **에이전트 안**에 있어 옮길 곳이 없다(재작성 2 / 도너 요구사항 6).
  → A군을 볼 때 "테스트가 어디 있나"가 아니라 **"강제가 어디서 일어나나"**를 먼저 묻는다.
- (2026-08-14, Phase 1.2) **"파일이 아니라 심볼 단위" 교훈이 두 번째로 재현됐다.** Phase 0의
  `kernel.py`에 이어 `ports/inner_agent.py`도 에이전트 전용 3종과 공유 런타임 타입
  (`RunContext`·`Observation`·`SensorPort`, 존치 파일 **13개**가 소비)이 한 파일에 섞여 있었다.
  Phase 4 계획을 4.2a/4.2b로 분할했다. **남은 삭제 대상 전부를 심볼 단위로 재검증할 것.**
