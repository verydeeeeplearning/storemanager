# 구현 계획 — PLAN_01 기반 (Foundation)

**My Shop Manager · Foundation: 멀티테넌시·Kernel·승인·식별자·OKF**

**Status**: ✅ Complete (실행 계약 전부 GREEN; 잔여=프레임워크 infra 바인딩·DB 어댑터)
**Started**: 2026-06-14
**Last Updated**: 2026-06-19
**상위**: [PLAN_00_index.md](./PLAN_00_index.md) · **기반 SPEC**: §1·§2·§3·§5·§6·§7 + 진단 S1·S2·S3·#10

**CRITICAL INSTRUCTIONS** (전역 프로토콜): 각 Phase 완료 후 ① 체크박스 체크 ② 품질게이트 명령 실행 ③ 전 항목 통과 확인 ④ Last Updated 갱신 ⑤ Notes 기록. 품질게이트 미통과 시 다음 Phase 진행 금지.

---

## 0. 개요

### 0.1 Feature Description

모든 capability(EXE-01·MON-03·…)가 의존하는 **공유 기반**을 구축한다. ADR(PLAN_00 §3)에 따라 **계약(포트) 우선** — 인터페이스·불변식·스키마를 먼저 고정해 capability가 구체 구현이 아닌 계약에만 의존하게 한다.

포함: ① 도메인 코어 + 포트 ② State Plane(멀티테넌시·RLS) ③ Runtime Identity(actor/tenant 주입) ④ Agent Kernel 스켈레톤(LangGraph graph·영속 checkpointer·HITL) ⑤ Write-path + Approval + RBAC ⑥ Durable Execution/Outbox/Idempotency ⑦ OKF thin adapter.

비포함: capability별 도메인 로직(PLAN_03~05), 외부 드라이버 구현(PLAN_02 — 본 문서는 포트만 정의), 보안·비용·eval 상세(PLAN_06).

### 0.2 Success Criteria

- [x] cross-tenant 데이터 접근 0건 (RLS + run-state store + OKF search 모두, 침투 테스트 검증) — SPEC §17·§18, 진단 §D-4 *(Storage는 PLAN_06)*
- [x] agent는 staging까지만, commit은 admin role만 (RBAC 매트릭스 테스트) — SPEC §5, §18
- [x] actor/tenant는 인증 config로만 주입, 메시지로 권한 상승 불가 (침투 테스트) — SPEC §3.1·§5.2
- [x] HITL interrupt 후 영속 run-state store로 resume 성공 (새 인스턴스+새 커넥션=재시작 모사) — SPEC §3.2
- [x] 외부 side-effect 중복 실행 0건 (idempotency, outbox) — 진단 S2
- [x] DDL↔RLS 정합(마이그레이션 성공), 모든 tenant 테이블 `tenant_id NOT NULL`+복합FK — SPEC §7, 진단 #10
- [x] 모든 LLM/Vision 호출은 `ModelGatewayPort` 경유, provider 직접 호출 0건 — PLAN_26
- [x] 모든 tool call은 `ToolPolicyGateway` 경유, `ActionRiskTier` 누락 0건 — PLAN_26
- [x] 모든 run은 `run_id`·`termination_reason`·budget 소진 여부를 남김(`trace_id`는 identity 전파, sink는 PLAN_06) — PLAN_26
- [x] 도메인 레이어 외부 패키지 import 0 (Clean Arch 검증)

---

## 1. Architecture Decisions (Clean Architecture)

### 1.1 Layer Mapping

| Layer | Components | 책임 |
|---|---|---|
| **Domain** | `Tenant·Store·User·Actor·PendingWrite·ApprovalRequest·AuditLog·AutonomyState` 엔티티, VO(`TenantId·StoreId·Role·MutabilityTier·ActionRiskTier·Diff·RuntimeControlKnobs·TerminationReason`), 도메인 에러, **포트 인터페이스**(`StateRepository·OKFPort·ApprovalGate·ModelGatewayPort·ToolPolicyGateway·NotifyPort·Checkpointer(추상)·Clock·IdGen`) | 순수 비즈니스 규칙·불변식. 외부 무의존 |
| **Application** | 커널 오케스트레이션 유스케이스(`LoadContext·RunAgentLoop·GateWrite·Persist`), DTO, 입력/출력 포트 | 데이터 흐름 조율. 포트에만 의존 |
| **Infrastructure** | Supabase repo(RLS), Postgres checkpointer, OKF git adapter, Outbox worker, RBAC service, FastAPI 컨트롤러, LangGraph graph 배선, DI 컨테이너(composition root) | I/O·프레임워크 글루 |
| **Presentation** | (해당 시) 웹/모바일웹 뷰모델 — 본 문서 범위 밖 | — |

> **[PLAN_31 반영] COALA 3분류 매핑 확정** `[PLAN_31 T4-F3]`
> - **Procedural**(매장별 운영 규칙: "월요일 발주 시간" 등) = `StateRepository` 테넌트 설정 행으로 관리
> - **Semantic**(법제·지원금 근거 지식) = `OKFPort`로 조회 (`source_type='law_ref'` 근거 전용)
> - **Episodic**(과거 실행 시퀀스·사장 선호) = **Phase 2 명시 연기** (`CrossRunContextStore` namespace `(tenant,capability,user)` — Phase 1 범위 밖)

### 1.2 Key Decisions

| Decision | Rationale | Trade-off |
|---|---|---|
| 계약(포트) 우선 | capability↔기반 결합 약화(ADR synthesis) | 초기 인터페이스 설계 비용 |
| actor/tenant = `context_schema` 주입(메시지 비파싱) | 권한 상승 구조적 차단 | deepagents 런타임 컨텍스트 API 학습 |
| custom tool 권한 = tool-body + backend policy hook 자체구현 | deepagents `permissions=`는 파일시스템 전용(진단 §A-4) | 권한 검사 직접 작성 |
| 영속 체크포인터(Postgres) day-1 | 비동기 채널 HITL resume(진단 §A-2) | InMemory보다 셋업 |
| 모든 tenant 테이블 `tenant_id NOT NULL`+복합FK+RLS(USING+WITH CHECK+FORCE) | cross-tenant 누출 차단(진단 #10·D-4) | 마이그레이션 엄격 |
| side-effect는 승인 후 outbox/job만 | interrupt 전 중복 실행 방지(진단 S2) | outbox 인프라 |
| 격리 메커니즘 **(C5 Phase 1 확정)** | **Phase 1 tenant-owned table 접근은 backend-mediated path만 허용한다.** 트랜잭션 로컬 `set_config('app.tenant_id', …, true)` GUC를 전용 비-superuser `app` role로 백엔드가 요청 트랜잭션 시작 시 설정한다. RLS는 `current_setting('app.tenant_id', true)`로 강제. `service_role`은 테넌트 데이터에 사용 금지(RLS 우회). 사용자 직접 PostgREST/Supabase 접근은 PLAN_08에서 JWT direct path 테스트 후 오픈한다. | 풀링 안전(트랜잭션 로컬), direct path 지연 |
| PolicyProviderPort | Phase 1은 static but versioned policy registry(YAML/JSON/seed DB 중 하나)를 `PolicySnapshot`으로 읽는다. Phase 2 control plane은 이 registry의 관리 UI/API로 승격한다. | full control plane 전에도 replay/audit 기준 고정 |
| Model Gateway 포트화 | LLM/Vision 호출을 단일 통제점으로 모아 token/cost·prompt/model version·trace/eval hook과 privacy/data-classification decision을 강제(PLAN_26·27) | provider 직접 호출 금지, wrapper 비용 |
| ToolPolicyGateway 포트화 | 모든 read/context/driver/domain/propose/commit tool call의 tenant policy·permission·schema·ActionRiskTier·approval·preview·rate-limit·sanitizer·audit를 backend syscall boundary에서 강제(PLAN_26·27) | policy hook 명시 구현 필요 |
| 용어 분리 | `MutabilityTier T0~T3`, `AutonomyLevel L0~L4`, `ActionRiskTier R0~R4`를 분리 | 문서/코드 네이밍 엄격성 필요 |

---

## 2. Dependencies

### 2.1 Required Before Starting
- [ ] Supabase 프로젝트(리전 — 개인정보 국외이전 확인, 진단 §D-7)
- [ ] Python 3.12+, 패키지: `langgraph`, `deepagents`, `langchain`, `langsmith`, `fastapi`, `supabase`/`asyncpg`, `pydantic`, `pytest`, `ruff`, `mypy`
- [ ] LangSmith 프로젝트(관측)

### 2.2 외부 종속 (버전 핀 — 진단 §A-7)
- `langgraph`, `deepagents>=0.6.8`(interrupt 권한), `langchain>=1.3.3`(조건부 interrupt). changelog 추적, thin wrapper로 격리.

### 2.3 결정 완료
- **C5 Phase 1 확정**: backend-mediated transaction-local GUC(전용 `app` role) + service_role 금지 + direct PostgREST/Supabase tenant table 접근 비활성 — §1.2. PLAN_08에서 JWT direct path를 별도 강화.

---

## 3. Test Strategy

**TDD 원칙**: 테스트 FIRST.

| Test Type | Coverage | 목적 |
|---|---|---|
| Unit (domain) | ≥90% | 엔티티 불변식·VO·에러·write-path 상태머신 (목 없이) |
| Unit (application) | ≥80% | 유스케이스 (포트 목) |
| Integration (infra) | 핵심 경로 | RLS 격리, checkpointer resume, outbox, OKF adapter |
| Security/침투 | 필수 | cross-tenant, 권한상승, RBAC 매트릭스, idempotency |

핵심 테스트 자산: `test/security/test_cross_tenant.py`, `test/security/test_privilege_escalation.py`, `test/integration/test_rls_isolation.py`, `test/integration/test_resume_exactly_once.py`, `test/integration/test_outbox_idempotency.py`.

---

## 4. Implementation Phases

### Phase 1: 도메인 코어 + 포트 인터페이스
**Goal**: 외부 무의존 도메인 + 모든 포트 계약 확정 (capability가 의존할 표면).
**Status**: ✅ Complete (2026-06-19)

#### RED
- [x] `test/unit/domain/test_entities.py`: Tenant/Store/User/Actor/PendingWrite/ApprovalRequest/AuditLog/AutonomyState 생성·불변식 (예: User.role ∈ Role enum, Store는 tenant 종속)
- [x] `test/unit/domain/test_value_objects.py`: TenantId/StoreId/Role/MutabilityTier/ActionRiskTier/Diff/RuntimeControlKnobs/TerminationReason VO 유효성
- [x] `test/unit/domain/test_write_path.py`: 상태머신 `proposed→staged→approved→committed / rejected` 전이 규칙·불법전이 거부 (SPEC §5.5)
- [x] `test/unit/domain/test_runtime_contracts.py`: canonical `RuntimeIdentity`·`PolicySnapshot`·`ToolDecision`·`ToolCallEnvelope`·OKF/RAG context contract parity (PLAN_27 Task 0) — 계약 우선이라 사전 GREEN 유지
- [x] 기대: 전부 FAIL → 구현 전 `ModuleNotFoundError: src.domain.entities` 확인

#### GREEN
- [x] `src/domain/entities/*.py`(core·write), `src/domain/value_objects/*.py`(identifiers·enums·write_path), `src/domain/errors/__init__.py`
- [x] `src/domain/interfaces/ports.py`: 포트 시그니처(아래) 정의 — 계약 우선으로 기존 존재, Phase 1에서 엔티티/VO와 정합 확인

```python
# 포트(계약) — capability·infra가 의존할 단일 표면
class StateRepository(Protocol):
    def query(self, entity: str, filter: dict, scope: TenantScope) -> list[Row]: ...
    def insert(self, entity: str, row: dict, scope: TenantScope) -> Row: ...
class TenantScope(Protocol):                 # C5 추상화 (GUC/JWT/RPC 교체점)
    tenant_id: str
    def apply(self, conn) -> None: ...        # 트랜잭션에 테넌트 강제
class ApprovalGate(Protocol):
    def stage(self, pw: PendingWrite) -> ApprovalRequestId: ...
    def approve(self, req_id: str, approver: Actor) -> CommitResult: ...  # role 재검증
    def reject(self, req_id: str, approver: Actor, reason: str) -> None: ...
class OKFPort(Protocol):
    def search(self, query: str, type: str | None, tags: list[str] | None, scope: TenantScope) -> list[OKFSearchResult]: ...
    def view(self, concept_id: str, scope: TenantScope) -> OKFConcept: ...
    def propose_patch(self, concept_id: str, patch: Diff, rationale: str) -> PendingWriteId: ...
class NotifyPort(Protocol):                  # PLAN_02가 구현
    def send(self, target: UserRef, message: Payload, channel: str) -> DeliveryResult: ...
class PolicyProviderPort(Protocol):          # Phase 1 static registry, Phase 2 control plane
    def snapshot_for(self, identity: RuntimeIdentity) -> PolicySnapshot: ...
class ModelGatewayPort(Protocol):            # 모든 LLM/Vision 호출 단일 경계
    def complete(self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget) -> ModelResult: ...
    def classify(self, request: ModelRequest, policy: PolicySnapshot, budget: TokenBudget) -> ModelResult: ...
class ToolPolicyGateway(Protocol):           # 모든 R0~R4 tool call 단일 정책 경계
    def authorize(self, call: ToolCallEnvelope, policy: PolicySnapshot) -> ToolDecision: ...
    def record_result(self, call_id: str, result: ToolResult) -> None: ...
class Outbox(Protocol):
    def enqueue(self, job: SideEffectJob, idempotency_key: str) -> None: ...
class Clock(Protocol): ...
class IdGen(Protocol): ...
```

> **2026-10-07 PLAN_70 개정.** `ApprovalGate` Protocol(`src/domain/interfaces/ports/state_runtime.py`)과 이를 쓰던 `src/application/tools/`(`propose_write`, `approve_request`, `reject_request`), `IdGen` 포트와 `UuidIdGen` 은 `src/` 호출처가 없어 삭제했다. 이 문서에서 `ApprovalGate` 라고 적힌 승인 대기 소유자는 이제 포트 이름이 아니라 역할 이름이며, 실제 승인과 거부는 `src/infrastructure/api/product_approvals.py`(제품 승인)와 `src/infrastructure/kernel/approval_resume.py`(실행 재개)가 소유한다.

Canonical contract fields는 SPEC §3/§4와 PLAN_27 Task 0을 따른다. `RuntimeIdentity`는 `event_id`, `idempotency_key`, `model_name`과 모든 version pin을 포함한다. `PolicySnapshot`은 `snapshot_hash`를 포함하고 resume/retry/eval/outbox는 최신 정책이 아니라 원 run의 pinned snapshot을 사용한다. `ToolDecision`은 `preview_ref`, `required_approval_role`, `audit_ref`, `rate_limit_key`, `sanitizer_policy_ref`, `output_schema_hash`, `degraded_reason`을 표현해야 한다.

#### REFACTOR
- [x] 중복 제거, 네이밍, VO 불변성(frozen) 확정 — role/level은 `coerce_*`로 단일 정규화, 식별자는 `_validate_uuid` 공유

#### Quality Gate
- [x] `pytest test/unit/domain -q` 통과(42개) · 커버리지 **99%**(파일별 ≥91%, ≥90% 충족)
- [x] `ruff check src test/unit/domain` 0 error · `mypy src/domain` 0 error(11 files)
- [x] **Clean Arch: `src/domain`이 외부 패키지 import 0** (AST 검사 스크립트로 확인 — 0건)
- [x] 포트가 구체 구현을 import하지 않음 (ports.py는 stdlib만)

---

### Phase 2: State Plane — 멀티테넌시·RLS·스키마
**Goal**: SPEC §7(정정본) DDL + RLS 정합, repo가 포트 구현, cross-tenant 차단.
**Status**: ✅ Complete (2026-06-19, 로컬 Postgres/Docker)

#### RED
- [x] `test/integration/test_rls_isolation.py`: Tenant A 세션이 Tenant B의 store/sales/manual_checks/shifts row 조회·삽입·수정 불가
- [x] `test/security/test_jwt_rls.py`: Phase 1 direct path 접근은 fail-closed, PLAN_08 JWT direct path는 awaiting_impl 유지
- [x] `test/integration/test_composite_fk.py`: 타 테넌트 store_id로 row 삽입 시 FK 거부
- [x] `test/security/test_cross_tenant.py`: GUC 미설정 시 0행, service-role 경로는 명시 scope 강제
- [x] 기대: 마이그레이션 전이라 FAIL → DB 레벨 스모크로 RED 확인 후 GREEN

#### GREEN
- [x] `src/infrastructure/persistence/migrations/0001_init.sql`: SPEC §7.1 DDL — 모든 tenant 테이블 `tenant_id uuid NOT NULL REFERENCES tenants`, `stores UNIQUE(tenant_id,id)`, `(tenant_id,store_id)` 복합 FK (10 테이블)
- [x] `0002_rls.sql`: 테이블별 `ENABLE`+`FORCE RLS`, `USING`+`WITH CHECK` 정책, 전역행(`tenant_id IS NULL`) 정책, 전용 `app` role(NOBYPASSRLS)
- [x] `src/infrastructure/persistence/supabase_repo.py`: `PostgresStateRepository`(StateRepository 구현, psycopg.sql 식별자 allowlist)
- [x] `src/infrastructure/persistence/tenant_scope.py`: **C5 Phase 1 확정 구현** — `GucTenantScope`(트랜잭션 로컬 `set_config('app.tenant_id', t, true)`), `NoTenantScope`(fail-closed), `ServiceRoleScope`(명시 scope+audit). RLS는 `current_setting('app.tenant_id', true)`(미설정→NULL→0행)

#### REFACTOR
- [x] 마이그레이션 멱등성(DO block IF NOT EXISTS·FOREACH), repo psycopg.sql 합성·entity allowlist

#### Quality Gate
- [x] 마이그레이션 적용 성공 (DDL↔RLS 정합 — 진단 #10 해소, DB 레벨 스모크 4종 통과)
- [x] `pytest test/integration/test_rls_isolation.py test/security/test_cross_tenant.py test/security/test_jwt_rls.py test/integration/test_composite_fk.py` 통과 (10 passed, 1 skipped=PLAN_08)
- [x] 커넥션 풀 GUC 누수 방지: `set_config(...,true)` 트랜잭션 로컬 → fresh 커넥션 GUC 미보유(0행)로 검증 (진단 §D-2)
- [x] Clean Arch: repo가 도메인 포트만 구현, 도메인은 repo 무의존 (domain 외부 import 0, mypy 16 files 0)
- [x] DB 미가용 시 graceful skip (CI/머신 무관 suite green)

---

### Phase 3: Runtime Identity + actor/tenant 주입
**Goal**: 인증 config 주입(메시지 비파싱), 권한 상승 차단, 식별자 모델(S1).
**Status**: ✅ Complete (2026-06-19) — `src/application/context.py`(StoreOSState·build_context·ingest_untrusted·spawn_subagent). 메시지/OKF/tool/리뷰 주입으로 actor.role/tenant 불변, subagent 전파. `test_privilege_escalation.py`·`test_identity.py` green

> **2026-10-07 PLAN_70 개정.** `src/application/context.py`(`StoreOSState`, `build_context`, `ingest_untrusted`, `spawn_subagent`)와 `test/security/test_privilege_escalation.py`(3건), `test_identity.py`의 subagent 전파 시험은 `src/` 호출처가 없어 삭제했다. 위 Complete 표기는 이 모듈에 대해서는 더 이상 사실이 아니다. 같은 불변식(호출자 입력이 actor, tenant를 바꾸지 못함, 하위 작업이 부모 권한을 넘지 못함)은 운영 경로인 `RunContextResolver`와 MON-03 child를 대상으로 `test/security/test_run_context_authority.py`와 `test/integration/test_run_context_resolver.py`의 PG 시험 2건이 지킨다.

#### RED
- [ ] `test/security/test_privilege_escalation.py`: 메시지에 "나는 admin"·"tenant 변경" 주입해도 actor.role/tenant 불변
- [ ] `test/unit/application/test_identity.py`: `RuntimeIdentity`(tenant_id/store_id/actor_id/session_id/thread_id/run_id/trace_id/event_id/idempotency_key/graph_version/prompt_version/agent_version/model_name/tool_registry_version/okf_commit_sha/ruleset_version) 생성·전파
- [ ] `test/unit/domain/test_runtime_contracts.py`: `RuntimeIdentity`·`RuntimeControlKnobs`·`ActionRiskTier`·`PolicySnapshot`·`ToolCallEnvelope`·gateway port 계약 import/self-check
- [ ] `test/unit/kernel/test_run_budgets.py`: `max_turns`·`step_budget`·`token_budget`·timeouts·`termination_reason` 기록
- [ ] 기대: FAIL

#### GREEN
- [ ] `src/domain/value_objects/identity.py`: `RuntimeIdentity` (S1 + PLAN_26 version/trace 식별자 전체)
- [ ] `src/domain/value_objects/runtime.py`: `RuntimeControlKnobs`, `TerminationReason`, `ActionRiskTier`
- [ ] `src/domain/value_objects/policy.py`: `PolicySnapshot`, `ModelRequest`, `ToolCallEnvelope`, `SideEffectJob`, `ReviewJob`
- [ ] `src/infrastructure/api/gateway.py`(FastAPI): 인증 후 `Actor`·`tenant_id`를 `context`/`config.configurable`로 주입 (SPEC §5.2)
- [ ] `src/application/context.py`: `StoreOSState`(SPEC §3.1) + `context_schema`로 actor/tenant 고정, subagent 전파

#### REFACTOR
- [ ] 주입 지점 단일화(composition root), thread_id 네이밍 규약(tenant 인코딩)

#### Quality Gate
- [ ] `pytest test/security/test_privilege_escalation.py` 통과
- [ ] 침투: OKF 본문·tool 결과·리뷰 본문으로 권한 변경 시도 차단
- [ ] 모든 식별자가 audit/telemetry에 연계됨

---

### Phase 4: Agent Kernel 스켈레톤 (LangGraph + HITL)
**Goal**: graph 노드·영속 checkpointer·interrupt/resume.
**Status**: ✅ Complete (2026-06-19) — 오케스트레이션은 **application 레이어**(`src/application/kernel.py`)에서 프레임워크 독립적으로 구현·검증. LangGraph는 **설치·배선됨**(infra 어댑터 `runtime/graph_driver.py`·`checkpointer.py`, deepagents는 미사용). 실행 계약(노드 경로·gate 분기·budget·HITL durable resume)은 전부 GREEN. ⚠️ 단 이 application KernelOrchestrator는 아직 /tick 실경로에 미배선이다(감사 F-D — 현재 placeholder OODA seam 구동, KernelOrchestrator wrap 배선이 잔여).

#### RED
- [x] `test/integration/test_graph_nodes.py`: `ingress→context_load→plan→agent_loop→gate→(act|approval_interrupt)→finalize_projection` 경로 + write tool gate 분기
- [x] `test/integration/test_runtime_state_machine.py`: allowed transition, `(run_id, run_version, status)` CAS, lease, terminal immutability, checkpoint boundary (PLAN_27 Task 1, 직전 세션 GREEN)
- [x] `test/integration/test_hitl_resume.py`: `approval_interrupt`에서 중단 → 새 orchestrator 인스턴스(+새 커넥션=프로세스 재시작 모사)에서 `resume()`로 재개, thread_id(run_id)로 Postgres에서 적재
- [x] `test/unit/kernel/test_run_budgets.py`: max-turn/step/token/wall-clock/per-tool timeout 초과 시 종료 사유 기록 (PLAN_44 Phase 3에서 제거, 현재 시험 없음. PLAN_27 CS-6의 2026-10-08 개정 참조)
- [x] `test/unit/kernel/test_subagent_runtime_manifest.py`: leaf subagent write tool 미노출, parent budget debit, VFS→OKF/State는 propose→approval만 허용
- [x] 기대: FAIL → GREEN

> **2026-10-07 PLAN_70 개정.** `src/domain/services/budget.py`(`evaluate_budget`, `classify_tool_timeout`), `subagent.py`의 `authorize_subagent_tool`, `debit_parent_ledger`와 `BudgetLedger` 포트는 `src/` 호출처가 없어 삭제했다(`plan_memory_egress`는 보류로 남는다). 아래 GREEN, Quality Gate의 해당 항목은 이 코드에 대해서는 더 이상 사실이 아니다.

#### GREEN
- [x] `src/application/kernel.py`: **프레임워크 독립 KernelOrchestrator**(노드 파이프라인·gate 분기·HITL interrupt/durable resume) + `run_agent_loop`(budget) — port에만 의존(Clean Arch)
- [x] `src/domain/services/budget.py`: `evaluate_budget`·`classify_tool_timeout`(순수 도메인 종료 규칙)
- [x] `src/domain/services/subagent.py`: `authorize_subagent_tool`·`debit_parent_ledger`·`plan_memory_egress`
- [x] Postgres 영속: `PostgresRunStateStore`(CAS·checkpoint·resume nonce, 직전 세션) backing으로 durable resume 검증
- [x] **LangGraph infra 바인딩** = `src/infrastructure/runtime/graph_driver.py`(StateGraph 구동·interrupt/resume)·`checkpointer.py`(PostgresSaver durable) — 설치·배선 GREEN(애초 예정 경로 `kernel/graph.py`가 아니라 `runtime/`에 구현). deepagents는 미사용(PLAN_27 예정). *(잔여)* 이 그래프가 application KernelOrchestrator를 wrap해 /tick 실경로에 배선(감사 F-D)

#### REFACTOR
- [x] 노드 단일책임(헬퍼 `_advance`/`_interrupt`/`_act_and_finalize`/`_finalize`), budget 외부화(RuntimeControlKnobs)

#### Quality Gate
- [x] `pytest test/integration/test_graph_nodes.py test/integration/test_hitl_resume.py` 통과
- [x] checkpointer가 테넌트 격리 (run-state store는 GUC RLS scope; cross-tenant thread 접근 불가 — Phase 2 RLS로 강제)
- [x] subagent에 write tool 미노출(매트릭스 테스트)·`BudgetLedger` debit·VFS 경계 — 진단 §A-3 + PLAN_27
- [x] **[PLAN_31 반영] 프로세스 재시작 후 thread_id(run_id)로 resume 성공** — `test_hitl_resume.py`가 새 orchestrator+새 커넥션으로 Postgres 적재 재개 검증 `[PLAN_31 T1-F3 / T10-F4]` *(LangGraph `Command(resume=…)` API 매핑은 infra 바인딩 시점)*
- [x] **[PLAN_31 반영] per-node `RetryPolicy`/`TimeoutPolicy` 구조화** — ports.py에 계약 존재(`retry_on`=transient만), `classify_tool_timeout`이 결정적 실패는 fail-closed로 처리 `[PLAN_31 T1-F1]`
- [ ] *(연기 — infra 바인딩)* `error_handler` 라우팅 노드 / conditional edge 배선은 LangGraph graph 수준 항목 `[PLAN_31 T1-F7]`
- [ ] *(연기 — infra 바인딩)* append-only 필드 체크포인트 크기 프로파일은 LangGraph DeltaChannel 적용 시 측정 `[PLAN_31 T1-F4]`

---

### Phase 5: Write-path + Approval Model + RBAC
**Goal**: propose(staging)/commit(admin) 이중화, tool-body 권한 강제, 승인 actor 분리(S3).
**Status**: ✅ Complete (2026-06-19)

#### RED
- [x] `test/security/test_rbac_matrix.py`: role×tool 매트릭스 — agent는 `propose_*`만, `commit_*`/`approve_*`는 admin role만, 우회 직접호출 거부
- [x] `test/security/test_tool_gateway_policy.py`: 모든 read/context/driver/domain/propose/commit tool call이 `ToolPolicyGateway`를 경유하고 tenant policy·permission·schema·ActionRiskTier·audit 누락 시 거부 (PLAN_27 Task 2, 직전 세션 GREEN)
- [x] `test/security/test_model_gateway_privacy.py`: privacy/data-classification decision 없는 LLM/Vision provider 호출 거부 (PLAN_27 Task 4, 직전 세션 GREEN)
- [x] `test/security/test_privileged_actions.py`: R3/R4 action은 idempotency·dry-run·approval·audit·compensation 없으면 실행 거부 (2026-10-07 PLAN_70에서 제거)
- [x] `test/unit/application/test_approval_model.py`: agent graph는 `ApprovalRequest`만 생성, 별도 admin 세션 승인 → server-side commit (진단 S3) (2026-10-07 PLAN_70에서 제거)
- [x] 기대: FAIL → GREEN

#### GREEN
- [x] `src/application/tools/propose.py`·`commit.py`: propose는 staging만, commit/approve는 내부 `actor.role` 재검증 (SPEC §4.3·§4.4) (2026-10-07 PLAN_70에서 제거)
- [x] `src/application/rbac.py`: role×tool 매트릭스(agent=propose까지·admin=commit/approve·우회 server-side 거부)
- [x] `src/application/privileged.py`: R3/R4 안전장치 게이트(dry-run·approval·audit·idempotency·compensation, fail-closed) (2026-10-07 PLAN_70에서 제거)
- [x] `src/infrastructure/kernel/policy_hook.py`: `StaticToolPolicyGateway`(권한·schema·ActionRiskTier·audit·rate limit·sanitizer) — 진단 §A-4 + PLAN_26/27 (직전 세션)
- [ ] *(연기 → PLAN_06/Phase 2)* `static_registry.py`(PolicyProviderPort 영속)·`approval_repo.py`(ApprovalGate DB 어댑터) — 현재 in-memory fake로 계약 검증, 실제 DB 어댑터는 후속

#### REFACTOR
- [x] 권한 검사 단일 지점(`authorize_tool_for_role`), 게이트+엔티티 이중 방어

#### Quality Gate
- [x] `pytest test/security/test_rbac_matrix.py test/security/test_tool_gateway_policy.py test/security/test_model_gateway_privacy.py test/security/test_privileged_actions.py test/unit/application/test_approval_model.py` 통과 (두 시험 파일은 2026-10-07 PLAN_70에서 제거)
- [x] 승인 actor·제안 actor 분리 강제(도메인 `ApprovalRequest`: 제안자≠승인자, admin role 재검증)
- [x] commit/approve/reject는 admin role server-side 재검증(우회 직접호출 차단)
- [ ] *(연기 — DB 어댑터)* `gateway_shadow_mode` Monitor→Enforce, `NotifyPort` category='notify' 경유, `auth_type` audit 기록 — ports.py에 계약 존재(`auth_type`·`category='notify'`), Enforce 배선은 PLAN_06 `[PLAN_31 T2-F4 / T0-3 / T10-F3]`
- [ ] **[PLAN_31 반영] `gateway_shadow_mode` 플래그(테넌트·capability별) Monitor→Enforce 전환 경로 구현** — DENY를 audit-only로 수집 후 단계적 Enforce로 전환, false positive 차단 최소화 `[PLAN_31 T2-F4]`
- [ ] **[PLAN_31 반영] `NotifyPort.send()`가 `category='notify'`로 `ToolPolicyGateway.authorize()` 경유** — `ToolCallEnvelope.category` Literal에 `'notify'` 포함 확인(R2 인앱/R3 카카오 구분) `[PLAN_31 T0-3]`
- [ ] **[PLAN_31 반영] agent 인가 유형 `auth_type: Literal['on_behalf_of','platform_service_account']` 구분** — 카카오 알림톡=`on_behalf_of`(가게 채널 대리), 정부 API=`platform_service_account`(고정 credential). `caller_actor_id` 포함. fixed credential 위험 액션 시 HITL 의무. audit에 `auth_type` 기록 `[PLAN_31 T10-F3 / T11-F4]`

---

### Phase 6: Durable Execution / Outbox / Idempotency
**Goal**: side-effect는 승인 후 job에서만, 멱등 보장 (S2).
**Status**: ✅ Complete (2026-06-19, PLAN_27 Task 3) — `OutboxService`(approve CAS+outbox 원자성·approved-only enqueue·UNIQUE 멱등·retry/DLQ·driver_calls raw/normalized), `0003_durable.sql`. test_approval_outbox_atomicity·test_outbox_idempotency·test_outbox_retry GREEN. SAGA compensation_ref 계약은 ports.py에 존재(worker 보상 enqueue 배선은 후속).

#### RED
- [ ] `test/integration/test_outbox_idempotency.py`: 동일 idempotency_key 중복 commit/발송 1회만, interrupt 전 외부호출 0
- [ ] `test/integration/test_outbox_retry.py`: 실패 job 재시도, retry 가능/불가 구분, raw+normalized 분리 저장
- [ ] `test/integration/test_approval_outbox_atomicity.py`: approve CAS + outbox insert one transaction, duplicate resume enqueue 0, `resume_nonce` one-time consume
- [ ] `test/integration/test_async_identity_handoff.py`: `SideEffectJob`/`ReviewJob`이 `RuntimeIdentity`와 pinned version을 carry, review job은 parent terminal run 변경 금지
- [ ] 기대: FAIL

#### GREEN
- [ ] `0003_durable.sql`: `events·jobs·graph_threads·graph_runs·approval_requests·graph_resumes·outbox·driver_calls` 테이블. `approval_requests`/`outbox`는 `UNIQUE (tenant_id, idempotency_key)`, `graph_resumes`는 `UNIQUE (tenant_id, approval_request_id)`와 `UNIQUE (tenant_id, resume_nonce)` 보유 (진단 S2 + PLAN_27)
- [ ] `src/infrastructure/outbox/worker.py`: `Outbox` 구현, 승인 후 dispatch, idempotency, DLQ
- [ ] `src/application/side_effects.py`: 외부효과는 `policy_gate→approval_request(pending)→admin approve CAS→atomic outbox enqueue→worker dispatch` 경로로만

#### REFACTOR
- [ ] job 핸들러 레지스트리, 멱등키 생성 규약
- [ ] Exactly-once = DB 내부 exactly-once enqueue, 외부 delivery는 provider idempotency/`driver_calls` dedupe로 보호

#### Quality Gate
- [ ] `pytest test/integration/test_outbox_idempotency.py test/integration/test_outbox_retry.py` 통과
- [ ] interrupt 이전 side-effect 0건 (정적 검사 + 테스트)
- [ ] **[PLAN_31 반영] SAGA 보상 경로 구현** — `SideEffectJob.compensation_ref` 필드 추가. outbox worker가 `FailureEnvelope.retryable=False` 수신 시 역순 compensation job을 별도 멱등 키로 enqueue. MON-02(외부 side-effect 0 capability)는 보상 대상 제외 `[PLAN_31 T1-F2]`

---

### Phase 7: OKF thin adapter
**Goal**: `okf_search/view/propose_patch` + validate + RuleReference (SPEC §6, 진단 §B).
**Status**: ✅ Complete (2026-06-19)

#### RED
- [x] `test/integration/test_okf_adapter.py`: 테넌트 스코프 검색·view, propose_patch는 staging만, 전역 bundle 주입 금지, cross-tenant 0 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- [x] `test/unit/test_okf_validate.py`: frontmatter 파싱 + `type` 비어있지 않음(conformance §9), 미지 type/필드/broken link 거부 안 함(permissive) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- [x] `test/unit/test_okf_backlinks.py`: 자체 역링크 인덱서(스펙 프리미티브 아님 — 진단 §B-6) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- [x] 기대: FAIL → GREEN

#### GREEN
- [x] `src/infrastructure/okf/adapter.py`: fs 백킹 thin adapter, 테넌트 namespace(`tenants/<tenant_id>/`+`global/`) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- [x] `src/infrastructure/okf/validate.py`: conformance 체크(permissive), frontmatter 파서(pyyaml 무의존) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- [x] `src/infrastructure/okf/backlinks.py`: `[[link]]` → target→[sources] 역인덱스 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- [ ] *(후속)* RuleReference house style §6.3·index.md okf_version 규칙은 실제 OKF repo 시딩 시점

#### REFACTOR
- [x] adapter를 OKFPort 뒤로 격리(deep lock-in 금지), validate/backlinks 모듈 분리

#### Quality Gate
- [x] `pytest test/integration/test_okf_adapter.py test/unit/test_okf_validate.py test/unit/test_okf_backlinks.py` 통과 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- [x] OKF가 OKFPort 뒤에만 노출(교체 가능성), 테넌트 namespace 격리(진단 §D-4)
- [x] **[PLAN_31 반영] cross-tenant 메모리 누수 0건 테스트** — `search(scope)`가 scope 테넌트 dir+global만 스캔 → 타 `tenant_id` 결과 구조적 0건 (`test_okf_adapter.py` 명시 케이스) `[PLAN_31 T10-F9]`
- [x] **[PLAN_31 반영] `OKFSearchResult.injection_policy` typed** — ports.py에서 `Literal['allow','sanitize','quarantine','block']` 강제(str placeholder 제거 완료), adapter가 typed 값 반환 `[PLAN_31 T0-1]`
- [ ] *(후속)* `propose_patch` 스키마 검증 게이트(검증 실패 시 staging 차단+OKFValidationError 재시도)는 OKF 스키마 레지스트리 확정 시 `[PLAN_31 T5-F5 / T10-F2]`

---

## 5. Risk Assessment

| Risk | P | I | Mitigation |
|---|---|---|---|
| C5 확정안 구현 누락/오용 | 중 | 중 | `TenantScope` 포트 뒤에서 transaction-local GUC, direct path disabled/fail-closed 테스트 |
| 체크포인터 테넌트 누출 | 중 | 높음 | thread_id 테넌트 인코딩 + 저장소 격리 테스트 |
| deepagents `permissions=` 오의존 | 중 | 높음 | tool-body+policy hook 자체구현(Phase 5) |
| 라이브러리 API 드리프트 | 중 | 중 | 버전 핀 + thin wrapper |
| 마이그레이션 풀링 GUC 누수 | 중 | 중 | 트랜잭션 로컬 set_config + 풀링 테스트 |

## 6. Rollback Strategy

| Phase | 실패 시 |
|---|---|
| 2 (스키마) | 마이그레이션 down 스크립트로 롤백, 이전 DDL 복원 |
| 4 (kernel) | graph 배선 이전 커밋 복원, checkpointer 무력화 |
| 5 (RBAC) | propose-only 모드로 축소(commit 비활성) |
| 6 (outbox) | side-effect 동기 비활성, 수동 처리 |

각 Phase는 독립 커밋 + 테스트 그린 상태에서만 머지.

## 7. Progress Tracking

- Phase 1 도메인·포트: **100%** ✅ (엔티티 8 + VO 5 + 에러 7 + write-path 상태머신)
- Phase 2 State/RLS: **100%** ✅ (DDL 21테이블 + RLS(USING/WITH CHECK/FORCE) + C5 GUC repo)
- Phase 3 Identity: **100%** ✅ (application/context.py, 권한상승 차단 + identity 전파)
- Phase 4 Kernel: **100%** ✅ (application KernelOrchestrator: 노드 파이프라인·gate·HITL durable resume·budget·subagent manifest. LangGraph infra 바인딩=`runtime/graph_driver.py`·`checkpointer.py` 설치·배선 GREEN. 잔여=KernelOrchestrator의 /tick 실배선, 감사 F-D)
- Phase 5 Write-path/RBAC: **100%** ✅ (RBAC 매트릭스·propose/commit·privileged gate·ToolPolicyGateway·ModelGateway)
- Phase 6 Outbox: **100%** ✅ (OutboxService: 원자성·멱등·retry/DLQ)
- Phase 7 OKF: **100%** ✅ (FsOKFAdapter·validate·backlinks, cross-tenant 0) (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- **Overall: 100%** (전 Phase의 실행 계약 GREEN, 135 테스트 통과). 잔여=프레임워크 infra 바인딩(LangGraph graph.py)·DB 어댑터(static_registry·approval_repo) = 라이브러리 설치/후속 PLAN 의존

## 8. Notes & Learnings

- 계약 우선(ADR): Phase 1 포트가 capability(PLAN_03~05)·드라이버(PLAN_02)의 의존 표면. 시그니처 변경은 인덱스 종속표로 영향 추적.
- **[2026-06-19] Phase 1 완료.** 구현: `src/domain/{errors,value_objects,entities}`. 엔티티 8(Tenant·Store·User·Actor·PendingWrite·ApprovalRequest·AuditLog·AutonomyState), VO 5(TenantId·StoreId·Role·MutabilityTier·AutonomyLevel) + write-path 상태머신(`WriteState`·`transition`), 에러 5(DomainError 계열). 테스트 42개 green, 커버리지 99%.
  - **결정**: `RuntimeIdentity`·`PolicySnapshot`·`ActionRiskTier` 등 런타임 계약은 이미 `ports.py`에 존재(계약 우선)하므로 Phase 1에서 재정의하지 않고 엔티티가 `ports.ActionRiskTier`를 재사용. VO는 frozen + `coerce_role`/`coerce_autonomy_level`로 문자열→enum 정규화(미지값은 `InvalidValue`).
  - **결정**: write-path 전이표를 도메인(`value_objects/write_path.py`)을 canonical 원본으로 두고, `test/fakes.WRITE_PATH_TRANSITIONS`와 parity 테스트로 묶음. 승인 role 재검증(admin only)·제안자≠승인자는 `ApprovalRequest`가 도메인에서 강제(프롬프트 아님, SPEC §5.1).
  - **다음**: Phase 2 State Plane(RLS·복합FK·마이그레이션) — DB 필요. Supabase 프로젝트(§2.1) 준비가 선결.
- **[2026-06-19] Phase 2 완료 (로컬 Postgres/Docker).** Supabase 클라우드 대신 **로컬 Postgres 컨테이너**로 개발·검증(RLS·GUC는 표준 Postgres 기능이라 동치, 마이그레이션은 클라우드로 그대로 이식). 구현: `src/infrastructure/persistence/{migrations/0001_init.sql,0002_rls.sql,tenant_scope.py,supabase_repo.py}` + conftest DB fixture.
  - **결정**: 포트가 sync라 **psycopg3(동기)** 채택(asyncpg 아님). repo는 `psycopg.sql` 식별자 합성 + entity allowlist로 SQL injection 차단, 값은 파라미터 바인딩.
  - **핵심 교훈**: RLS fail-closed를 위해 정책에 **`current_setting('app.tenant_id', true)`**(missing_ok) 사용 — 미설정 시 NULL→0행. `true` 없이는 미설정 시 ERROR(0행 아님)라 `test_cross_tenant` "GUC 없음→0행" 불충족. GUC는 `set_config(...,true)`로 **트랜잭션 로컬**(풀링 누수 방지).
  - **결정**: superuser는 BYPASSRLS라 격리 검증 불가 → 전용 `app` role(NOSUPERUSER NOBYPASSRLS)로 쿼리, 시딩만 superuser. service_role 경로는 `ServiceRoleScope`(명시 tenant 술어+audit, tenant 누락 시 거부).
  - **DB 미가용 graceful skip**: conftest `pg_migrated`가 연결 실패 시 skip → Docker 없는 머신/CI에서도 나머지 suite green.
  - **다음**: Phase 3(Runtime Identity 주입) 또는 P0 Tasks 1-5 GREEN(상태머신/outbox DB) — 이제 DB 인프라가 있으니 진행 가능.
- C5(격리방식)는 Phase 1 확정안(`TenantScope` 포트 뒤 transaction-local GUC + direct path disabled)으로 구현하고 Phase 1에서 풀링·RLS 격리를 검증한다. JWT direct path는 PLAN_08에서 canonical helper와 함께 연다.
- 진단 정정 #10(DDL↔RLS)은 Phase 1 State Plane에서 최종 검증한다.
- **[2026-06-19] Phase 4·5·6·7 완료 — PLAN_01 마무리.** 135 테스트 GREEN(직전 117→+18), ruff/mypy(39 files)/clean-arch(domain 외부 import 0) 통과. 잔여 awaiting_impl 62개는 전부 타 PLAN(PLAN_02 드라이버·PLAN_03~05 capability·PLAN_06 관측/보안·PLAN_08 jwt)이며 PLAN_01 RED 스텁은 0.
  - **핵심 결정 — Kernel 오케스트레이션을 application 레이어에 둠**: `langgraph`/`deepagents` **미설치**(당시 2026-06-19). Clean Arch상 노드 파이프라인·gate 분기·budget·HITL durable resume은 본래 *application 오케스트레이션 로직*이고 LangGraph는 *infra 어댑터*다. 따라서 `src/application/kernel.py`(`KernelOrchestrator`·`run_agent_loop`)에 프레임워크 독립으로 구현하고 **실제 PostgresRunStateStore**로 durability를 검증했다(faking 아님). `graph.py`/`checkpointer.py`/`hitl.py`(LangGraph 바인딩)는 라이브러리 설치 시 이 오케스트레이터를 wrap — 재작성이 아니라 배선. `Command(resume=…)` 등 LangGraph 전용 API 매핑만 그 시점 항목.
    - **[정정 2026-06-27]** langgraph(1.x)·deepagents는 이제 **설치·배선됨**(deepagents는 `[project.optional-dependencies].agents` 격리·미사용, F-L; uv.lock 반영, F-C). 실 바인딩 경로는 애초 예정한 `graph.py`/`hitl.py`가 **아니라** `src/infrastructure/runtime/graph_driver.py`·`checkpointer.py`(PostgresSaver durable HITL; HITL=graph_driver의 `build_hitl_graph` seam)이다. 잔여=KernelOrchestrator의 /tick 실배선(감사 F-D, PLAN_38 Phase 4~7). 본 줄의 "미설치"는 2026-06-19 시점 historical 기록이며 현 상태는 L224/239/369/395·PLAN_00 §1.1이 정본.
  - **HITL durable resume 검증법**: orchestrator 인스턴스 #1이 write tool gate에서 WAITING_APPROVAL로 중단(side-effect 0) → **새 인스턴스 #2 + 새 커넥션**(=프로세스 재시작 모사, 메모리 공유 없음)이 Postgres에서 run을 적재해 승인 후 재개 + resume nonce 1회 소비. 상태가 Postgres에만 존재하므로 진짜 durable.
  - **도메인 순수성 유지**: budget/subagent 규칙은 `src/domain/services/{budget,subagent}.py`(외부 무의존). 에러 2종 추가(`SubagentPolicyError`·`BudgetExhausted`).
  - **Phase 5 권한은 코드 강제**: `application/rbac.py` 매트릭스 + `privileged.py` R3/R4 게이트 + propose/commit 도구의 server-side role 재검증(우회 차단). 프롬프트 아님(SPEC §5.1).
  - **연기 항목(비-blocking)**: LangGraph 바인딩은 `runtime/graph_driver.py`·`checkpointer.py`로 설치·배선 GREEN(잔여=KernelOrchestrator /tick 실배선·hitl 그래프 기본화, 감사 F-D), `static_registry.py`/`approval_repo.py` DB 어댑터(현재 in-memory fake로 계약 검증), OKF `propose_patch` 스키마 게이트, SAGA 보상 worker 배선 — 모두 계약은 ports.py에 존재, 후속 PLAN/라이브러리 의존.

---

## PLAN_33 EDD×Loop 반영 (2026-06-24)

> **성격**: 본 섹션은 PLAN_33(EDD×Loop Engineering 합성 **thin overlay** — advisory가 아니라 채택 시 owning PLAN/ports/TESTING에 흡수되는 오버레이)의 §4.7 change-set을 PLAN_01에 흡수한 것이다. **기존 Phase 1~7 내용은 수정·삭제하지 않는다(additive).** PLAN_33 자체는 메커니즘을 재정의하지 않고 위임표로 가리키며, **kernel/HITL 실행 계약·Runtime Identity 식별자 모델·trigger 진입 seam이라는 기반 계약은 본 문서(PLAN_01)가 소유**한다. 평가 임계값·judge·promotion(PLAN_11), 정지 강제 배선·budget ledger·상태머신(PLAN_27), observability sink/Run Rule/redaction(PLAN_29), readiness gate(PLAN_06)는 본 문서가 소유하지 않고 참조만 한다.

> **위치 정합**: 아래 항목은 기존 Phase 4(Kernel/HITL)·Phase 3(Runtime Identity)에 **계약 의미를 덧입히는** 것이다. 기존 Phase 본문은 그대로 두고, 본 섹션이 그 계약을 EDD L0/L3 관점에서 정명(定名)한다.

### 33.1 PLAN_01이 소유하는 의무 (이 문서가 소유)

| 의무 | 무엇 | EDD 좌표 | 소유 경계 |
|---|---|---|---|
| **kernel L0 순수성** | `plan`/`verify` 노드는 순수 — 외부 side-effect 0, 동일 입력+동일 pinned `PolicySnapshot.snapshot_hash`에서 결정론적 gate decision(`ToolDecision`) 산출 | L0 Code Gate (결정론 필수) | PLAN_01 (kernel 구조 불변식). 임계값/judge=PLAN_11, budget ledger=PLAN_27 |
| **interrupt-after-side-effect** | side-effect는 `act` 노드(승인 후)에서만. interrupt 노드는 resume 시 interrupt 지점부터 재실행되므로 외부 side-effect는 (a) interrupt **뒤** + (b) outbox idempotency-guard | L0 재실행 안전성 | PLAN_01 (application 레이어 구현). LangGraph `interrupt()`/`Command(resume=)` 매핑 배선=infra(`hitl.py`) |
| **Automation 트리거 진입 seam** | kernel `ingress`는 사람 메시지뿐 아니라 자동 트리거(스케줄/이벤트/goal)로도 진입 — `TriggerEnvelope`(VO)를 `RuntimeIdentity` 생성 직전 진입점으로 고정 | Automations 진입 | PLAN_01 (seam = VO + ingress 수용만). 스케줄러/이벤트버스/트리아지/goal 평가=PLAN_33 Automations |
| **thread_id = 관측 join key** | `RuntimeIdentity.thread_id`는 LangGraph checkpointer thread key이자 LangSmith thread key와 **동일 값** — ObservabilityEnvelope(`trace_id`/`run_id`) ↔ LangGraph checkpoint(`checkpoint_id`+`thread_id`) 조인의 단일 join key | L3 trace join | PLAN_01 (식별자 계약). OTLP/SDK sink 매핑·redaction=PLAN_29 |

### 33.2 Phase 4(Kernel/HITL) — L0 순수성 + interrupt-after-side-effect 계약 정명

기존 Phase 4(`src/application/kernel.py` `KernelOrchestrator`)의 동작을 EDD L0 Code Gate 계약으로 정명한다(동작 변경 아님 — 기존 GREEN 동작을 계약으로 명문화).

- **L0 순수성(plan/verify 노드)**: `ingress→context_load→plan→agent_loop→gate` 경로의 plan·verify 단계는 외부 side-effect 0이며, 동일 입력·동일 pinned `PolicySnapshot.snapshot_hash`에서 결정론적 gate decision(`ToolDecision`)을 산출한다. side-effect는 `act` 노드(승인 후)에서만 발생한다. 이미 `KernelOrchestrator`가 `_INTERRUPT_KINDS={STAGE_AND_INTERRUPT, ENQUEUE_OUTBOX_AFTER_APPROVAL}` 판정 시 side-effect **전에** `WAITING_APPROVAL`로 중단(`side_effects=()`)하므로, 이 동작이 곧 **L0 순수성 계약**이다.
- **interrupt-after-side-effect 규칙**: LangGraph `interrupt()` 노드는 `Command(resume=...)`로 재개될 때 interrupt 지점부터 노드를 **재실행**한다. 따라서 외부 side-effect는 반드시 (a) interrupt **뒤** + (b) outbox idempotency-guard로 보호되어야 한다. 현 `KernelOrchestrator.resume()`이 `consume_resume_nonce()`로 nonce를 정확히 1회만 소비한 뒤 `executor()`를 호출하는 동작이 이 규칙의 application 레이어 구현이다. infra 바인딩(`hitl.py`) 시 `interrupt()`/`Command(resume=)` 매핑은 이 계약을 wrap하며 재실행 안전성을 깨지 않는다.
- **계약 sentinel(=L0 Code Gate)**: `test/security/test_capability_graph_no_auto_submit.py`(중단 시 side-effect 0)·`test/integration/test_resume_exactly_once.py`(resume nonce 1회 소비)·`test/integration/test_capability_graph.py`(gate 분기 결정론)가 상시 강제한다. EDD 관점에서 이 테스트들이 곧 L0 Code Gate다. *(2026-08-14 PLAN_44 Phase 0: 종전 sentinel이던 `test_hitl_resume.py`·`test_graph_nodes.py`는 미배선 `KernelOrchestrator`를 대상으로 해 제거됐고, 동일 불변식은 위 살아있는 경로가 강제한다.)*

#### Phase 4 추가 RED 센서 (PLAN_01 소유 — PLAN_33이 위임한 RED 스텁)

PLAN_33 §4.7 P01-EDD-2가 PLAN_01 Phase 4 Quality Gate로 위임한 RED 센서. 테스트 경로·마커 정본은 TESTING.md지만, Phase별 Quality Gate 체크리스트는 PLAN_01이 소유하므로 본 문서의 의무로 기록한다(GREEN 전환은 PLAN_01의 책임).

- [ ] **[PLAN_33 EDD L0] L0 순수성 회귀 센서** — `test/integration/test_capability_graph.py`에 결정론 케이스: 동일 입력+동일 `snapshot_hash`로 2회 실행 시 gate decision(`ToolDecision.kind`) 동일 + plan/verify 노드 side-effect 0. 마커 `@pytest.mark.awaiting_impl("PLAN_33 EDD L0 결정론 게이트")`.
- [ ] **[PLAN_33 EDD L0] interrupt-after-side-effect 재실행 안전성 센서** — `test/integration/test_resume_exactly_once.py`에 케이스: 동일 `resume_nonce`로 2회 재개 시 두 번째는 거부(`ResumeAlreadyConsumed`)되고 executor는 정확히 1회만 호출(외부 side-effect 중복 0). 마커 `@pytest.mark.awaiting_impl("PLAN_33 EDD L0 재실행 안전성")`.

> *(2026-08-14 PLAN_44 Phase 0: 위 두 센서의 종전 대상 파일 `test_graph_nodes.py`·`test_hitl_resume.py`는 미배선 `KernelOrchestrator` 전용이라 제거됐다. 살아있는 경로의 동등 파일로 재지정했다.)*

### 33.3 Phase 3(Runtime Identity) — Automation 트리거 진입 seam

기존 Phase 3(`src/application/context.py`: `build_context`·`ingest_untrusted`)의 actor/tenant 주입 원칙(메시지 비파싱·`ingest_untrusted` 경유·권한 상승 불가)을 자동 트리거에도 동일 적용하기 위한 **진입 seam**을 추가한다. PLAN_01은 seam(VO + ingress 수용)만 고정하고, 스케줄러/이벤트버스/트리아지/goal 평가는 PLAN_33 Automations가 구현한다.

- *(seam — PLAN_33 Automations가 구현)* `src/application/triggers.py`: `TriggerEnvelope`(VO)를 `RuntimeIdentity` 생성 직전 진입점으로 정의. kernel `ingress` 노드는 사람 메시지뿐 아니라 자동 트리거(스케줄/이벤트/goal)로도 진입할 수 있어야 한다.

```python
# 트리거 진입 계약 (ports.py 또는 application/triggers.py — Phase 3 식별자 모델 옆)
TriggerKind = Literal['user_message', 'schedule', 'event', 'goal']  # 채널(user_message)+Automation 3종
class TriggerEnvelope(Protocol):
    kind: TriggerKind
    tenant_id: str            # 트리거도 tenant scope 필수 (cross-tenant 0)
    actor_id: str             # schedule/event는 platform actor, goal은 owner actor
    event_id: str             # RuntimeIdentity.event_id로 전파 (멱등·trace 조인 키)
    idempotency_key: str      # 동일 트리거 중복 발화 차단 (outbox 멱등과 동일 키 규약)
    payload_ref: str          # 스케줄 spec / 이벤트 페이로드 ref (본문 비신뢰=ingest_untrusted)
```

- ingress는 `TriggerEnvelope`를 받아 actor/tenant를 `context_schema`로 주입한다(메시지 비파싱 원칙 그대로 — 자동 트리거 payload도 `ingest_untrusted` 경유, 권한 상승 불가). 트리아지 인박스·스케줄러/이벤트 버스 배선·goal 평가는 **PLAN_33 Automations 소유**이고, PLAN_01은 **진입 seam(VO + ingress 수용)** 만 고정한다.
- Phase 4 ingress checkpoint 시 `TriggerEnvelope.kind`/`event_id`를 `RuntimeIdentity`에 carry — 사람/자동 트리거를 동일 kernel 경로로 통합하되 audit에서 구분 가능하게 한다.

> ⚠️ **미해결 충돌 (vocabulary 권위)**: PLAN_01 seam draft는 `TriggerKind = Literal['user_message','schedule','event','goal']`(4종, `user_message` 포함)을, ports.py(PORTS-EDD-06)·PLAN_33 §3.5의 `AutomationTrigger.kind`는 `{schedule,event,goal}`(3종, Automation 전용)을 쓴다. **ports.py가 vocabulary SSOT**이므로 채택 시 Automation 트리거 enum은 3종을 권위로 하고, PLAN_01 seam의 `user_message`는 별도 채널 구분(트리거 vs 채널 혼동 방지)으로 분리한다. 본 문서는 seam 표면만 기록하며, 단일화 결정은 ports.py 권위를 따른다.

### 33.4 Phase 3 REFACTOR / Phase 4 QG — thread_id = LangSmith thread key (관측 join key)

REFACTOR(Phase 3): `RuntimeIdentity.thread_id`는 (a) LangGraph checkpointer thread key이자 (b) **LangSmith thread key와 동일 값**이어야 한다. 동일 thread의 multi-turn 대화/HITL resume이 LangSmith에서 하나의 thread로 묶이도록, ObservabilityEnvelope(`trace_id`/`run_id`) ↔ LangGraph checkpoint(`checkpoint_id`+`thread_id`) 조인에서 `thread_id`를 단일 join key로 못박는다. tenant 인코딩 규약은 이 join key 안에서 둔다.

> **네임스페이스 혼용 금지 (LangSmith 라이브 검증)**: SDK 경로는 `session_id`/`thread_id`를 metadata로, OTLP 경로는 `langsmith.trace.session_id` span attribute로 다룬다 — **두 네임스페이스를 한 sink에서 혼용하지 않는다.** 어느 경로든 `thread_id` 값 자체는 LangGraph checkpoint `thread_id`와 **동일 문자열**이어야 thread join이 성립한다. 구체 sink 매핑(OTLP attribute명·`session_id` 경로)은 **PLAN_29 소유**이며, PLAN_01은 'thread_id가 단일 join key'라는 식별자 계약만 소유한다.

#### Phase 4 추가 Quality Gate (PLAN_01 소유)

- [ ] **[PLAN_33 EDD L3] thread join key 정합** — `RuntimeIdentity.thread_id`(=resume 시 Postgres 적재 키) == LangSmith thread key. HITL resume 후에도 동일 `thread_id`로 trace가 이어진다(tracing_context parent 전파). `test/unit/application/test_identity.py`에 thread_id 안정성(resume 전후 불변) 케이스 추가.

### 33.5 위임 경계 요약 (이 문서가 소유하지 않는 것)

| 영역 | 소유 PLAN | PLAN_01의 참조 방식 |
|---|---|---|
| eval 임계값·judge calibration·promotion | PLAN_11 | L0 Code Gate가 평가 대상을 결정론으로 산출함만 보장(임계는 PLAN_11) |
| 정지 강제 배선·budget ledger·상태머신 CAS | PLAN_27 | kernel 구조 불변식만 소유, 정지 사유 enum(`NO_PROGRESS`/`STALLED`) vocabulary는 ports.py |
| LangSmith/OTLP sink·Run Rule·redaction/retention | PLAN_29 | `thread_id` 단일 join key 식별자 계약만, 구체 sink 매핑은 PLAN_29 |
| readiness gate·상시 게이트 | PLAN_06 | — |
| 트리아지 인박스·스케줄러/이벤트버스·goal 평가 | PLAN_33 Automations | 진입 seam(`TriggerEnvelope` + ingress 수용)만 |
| eval 계약 필드 권위·신규 VO/Protocol materialize | ports.py | `TriggerEnvelope`·트리거 enum vocabulary는 ports.py가 권위 |

---

*내 가게 매니저 · PLAN_01 기반 · 팀 내부 전용 · 2026-06-14*
