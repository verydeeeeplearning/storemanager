# Implementation Plan: PLAN_38 — 감사 잔여(F-D/R10 실배선 + 코드 backlog + §6 동적검증) 리메디에이션

**Status**: Implementation evidence present for Phase 1-9; rollback/orphan negative-test evidence closeout pending
**Started**: 2026-06-27
**Last Updated**: 2026-06-28
**근거**: `docs/audits/AUDIT_langgraph_deepagents_20260627.md`(§3~§9) + 2026-06-27 검증 워크플로(36 finding 코드 대조) + 설계카드 26장(파일·라인 grounded). LangGraph 패턴 근거: 공식 스킬 `langgraph-fundamentals`/`-human-in-the-loop`/`-persistence`, `ecosystem-primer`.

> **CRITICAL INSTRUCTIONS (각 Phase 완료 시)**: ① 완료 체크박스 체크 → ② §7 품질게이트 명령 실행 → ③ 전 항목 통과 확인 → ④ "Last Updated" 갱신 → ⑤ Notes에 학습 기록 → ⑥ 그 다음 Phase 진행. **게이트 미통과 시 다음 Phase 금지.** `pytest` 통과 ≠ 완료(`pytest -m awaiting_impl --collect-only`로 잔여 RED 확인).

---

## 0. 범위 결정(사용자 확정 2026-06-27)

| 결정 | 값 |
|---|---|
| **F-D/R10 (/tick 실배선)** | ✅ **포함** — KernelOrchestrator/ModelGateway/HITL 그래프를 실경로에 배선(placeholder OODA 대체). 이전 "seam만 보강" 결정을 상향. |
| **§6 누락 비평 동적검증** | ✅ **포함** — 드라이버 보안(비전/업로드/카카오)·OKF KP RLS/Cypher/corpus·웹E2E 정합·동시성/장애모드를 별도 Phase로. |
| **PLAN_34 위임 항목** | ❌ **제외(유지)** — PostgresSaver 커넥션 풀·직결 분리, app role 평문비번→Secret Manager는 PLAN_34 소유. 본 계획은 *문서·경고·characterization 테스트*까지만(동시성 위험은 documenting xfail). |

### 0.1 명시적 제외·위임 ledger (정직성 — "잔여 전체 closeout" 주장 정합, 비평 반영)
> "감사가 식별한 잔여 전체"라는 §1.1 표현의 정직성을 위해, **카드가 있는 것 / 본 계획에 신규 편입 / 명시 위임**을 분리 기록한다.

| 감사 finding | 처분 | 위치/소유 |
|---|---|---|
| setup() 콜드스타트 매번(docs-core-9 등) | **신규 카드** | Phase 8 `setup-once` |
| ingest identity 상수 'okf-ingest'(infra-mod-okf-10) | **신규 카드** | Phase 1 `ingest-identity` |
| 기존 최상위 보안테스트 assertion 강도 재감사(§6 #2: cross_tenant·jwt_rls·pii_policy 본문) | **신규 항목** | Phase 9 `sec-reaudit` |
| .env.example↔os.getenv 키 diff 센서(§6 #7 절반) | **신규 항목** | Phase 8 R7에 흡수 |
| `uv lock --check` CI 게이트(§6 #10) | **신규 항목** | §7 CI 게이트 |
| app role 평문비번 LOCAL 경고주석(infra-state-10) | **카드 흡수** | Phase 9 `sec-okf-rls`(0002_okf_rls가 동일 패턴 미러) + 프로드 Secret Manager=PLAN_34 |
| SupabaseStorageAdapter 재시도/degrade(infra-mod-okf-9) | **위임(별도 PR)** | driver-resilience 후속(R9 계열, low-risk). gitleaks CI 스캔(§6 #7 나머지)=PLAN_34/CI |
| BaseDriver `per_tool_timeout_ms` 관측전용 오해(infra-mod-okf-11) | **위임(문서 명료화)** | drivers 후속(실 transport timeout 도입 시 — F-F와 별개) |
| R9 wrap_tool_call 멱등 재시도 | **위임** | 실 dispatcher 착수 시(PLAN_37 카카오·PLAN_02 POS). 단 outbox 결정적 멱등키는 본 계획 INV-5에서 선반영 |
| 커넥션 풀·직결 분리, prod Secret Manager, OTel 운영 collector 셋업 | **위임** | PLAN_34(배포 사인오프) |

**규모**: Large(프로그램급, 29 작업 / ≈96 dev-hour). 9 Phase. 빌드 순서는 §2 종속 그래프.

---

## 1. Overview

### 1.1 목표
2026-06-27 감사가 식별한 **잔여 구현 영역 전체**를 TDD로 닫는다:
1. **F-D/R10 (HIGH)**: `/tick` 실런타임이 정책게이트·ModelGateway·budget·durable HITL 없는 placeholder OODA 그래프 → 실 capability 그래프로 배선. `KernelOrchestrator`/`build_model_gateway`의 orphan 해소.
2. **초기 코드 backlog (MED/LOW)**: F-I(egress fail-open)·F-J(AGE 비원자성)·F-K(ports.py `Any`)·app-3(executor 무실행 COMPLETED)·domain-3(BudgetLedger race)·domain-4(예외계층)·pg-reachable(무로그)·otel-flush·audit 영속 seam·R7(인입 인증).
3. **§6 동적검증 라운드(보안)**: 드라이버 업로드/비전/카카오·OKF KP RLS·Cypher 인젝션·corpus injection 게이트·웹E2E 정합·동시성/장애모드.
4. **부분 closeout**: F-A-embed(임베딩 usage 미측정)·docs-plan01(stale)·audit-fix(보고서 내부모순).

### 1.2 Success Criteria
- [ ] `/tick` 1회에 **실 모델콜 + 정책게이트 + budget 평가 + (write capability는) durable HITL 정지**가 일어난다(e2e 센서로 강제). "Agent Kernel GREEN" 주장 가능.
- [ ] 비가역 외부효과는 **승인 전 자동집행 0**(SPEC §5.1 T3) — `test/security/test_no_auto_submit_irreversible.py` GREEN.
- [ ] durable HITL **exactly-once·정합 불변식**(§2.1.1 INV-1~6): 크래시창에서도 side-effect 1회·resume nonce 단일소비·거부 run terminal화·state=refs-only. `test_tick_crash_window.py`·`test_resume_exactly_once.py`·`test_checkpoint_state_json_safe.py` GREEN.
- [ ] 모든 driver egress가 fail-closed(policy 미지정=차단). KP에 **DB-level FORCE RLS** 존재.
- [ ] 게이트 GREEN: `ruff`·`mypy`·`pytest -m "not awaiting_impl"`·`pytest -m security`. 본 계획 RED 스텁은 구현과 동시에 마커 제거.
- [ ] `PLAN_00 §1.1` Active Plan Registry에 PLAN_38 등록 + 완료 시 Agent Kernel 행 `implementation_status` 갱신.

---

## 2. Architecture Decisions (Clean Architecture)

### 2.1 핵심 결정 (Key Decisions)

| # | 결정 | 근거 | 트레이드오프 |
|---|---|---|---|
| **AD-1** | **/tick durable HITL의 진실원천 = LangGraph PostgresSaver 체크포인터**(`interrupt()`/`Command(resume=)`). KernelOrchestrator의 in-proc `Interrupt`/`consume_resume_nonce` 경로는 *그래프 노드 위임*으로 흡수. **단, 두 durable 표면(graph_runs.status ↔ checkpointer graph-state)의 정합·단일소비 보장은 §2.1.1 INV-1·INV-2·INV-6로 규범화**(비평 BLOCKER 반영). | `langgraph-human-in-the-loop`·`-persistence` 스킬: 크로스-프로세스 durable interrupt는 checkpointer+thread_id 필수. 현 코드는 durability가 2중(GraphRunDriver checkpointer ↔ KernelOrchestrator RunStore) → §2.1.1 불변식으로 정합. | KernelOrchestrator는 in-proc 레퍼런스/계약 강제용으로 잔존하되, nonce/거부 로직은 consume_resume 노드를 백킹하는 단일 구현으로 재활용(INV-6, dead 보장 방지). |
| **AD-2** | **그래프 노드=얇은 어댑터**. 모델/게이트/budget 비즈니스 로직은 application `CapabilityTickService`(port-only)에 두고 노드는 TypedDict↔DTO 마샬링만. **체크포인터에 도메인 클래스(PolicySnapshot/RunContext) 직렬화 금지 — state는 JSON refs만(§2.1.1 INV-4 규범).** | `test/harness/test_clean_arch_boundaries.py`가 application의 langgraph/openai import를 금지. PolicySnapshot 직렬화 시 클래스 진화로 parked run 역직렬화 불능·stale snapshot 집행. | 노드↔서비스 경계 DTO 1겹 + 각 super-step에서 `ctx_resolver` 재해결. |
| **AD-3** | **R10 fail-closed = needs_approval 기반 게이트**(무조건 interrupt 아님). read/no-side-effect→바로 END/complete; write/비가역만 `interrupt()`+`consume_resume`+조건부 act. `ApprovalDecisionReader`(tri-state yes/no/None)가 `resume_resolver` 공급. **needs_approval 술어는 R10과 동일 PR로 배선(§2.1.1 INV-3·AD3, 무조건-interrupt 그래프 머지 금지).** | SPEC §5.1 T3(자동제출 금지)을 즉시 강제하되 read-dominant 자율루프(MON-03 first-aha) starvation 방지. | needs_approval 정책이 F-D-1 decide에 의존 → Phase 6는 Phase 5(F-D-1) 이후. 기존 `test_tick_runtime.py:133` 동일 PR 갱신. |
| **AD-4** | **Knowledge Plane DB-level FORCE RLS 신설**(현재 전무). State Plane `0002_rls.sql` 패턴 미러: `kp_app`(NOBYPASSRLS) 역할 + GUC + global-readonly. corpus/global 쓰기는 service-role. | 감사 sec-okf-rls(HIGH): 단일 application WHERE만 의존 → 한 버그로 전테넌트 누출. | AGE 정점 물리 RLS는 불가(agtype property) → embeddings 테이블+Cypher 술어 2겹으로 chokepoint; 정점 완전격리는 per-tenant graph(중량)로 후속. |
| **AD-5** | **corpus injection 게이트 코드강제**. `RetrieveKnowledgeUseCase`(application)가 도메인 `safe_for_agent` 호출; 미검토 corpus 기본 `injection_policy='quarantine'`. | 감사 sec-okf-corpus(HIGH): `safe_for_agent`가 순수함수로만 GREEN, 실 검색경로 미배선; 격리가 prompt-text 의존(SPEC §5.1 금지). | 미검토 지식 과대차단 가능 → review/promotion 게이트와 조율. |
| **AD-6** | **임베딩 비용=관측만**(usage_sink), **하드 run-budget 게이트 제외**. | PLAN_32A richness-first(인입 1회성 코퍼스). 그러나 search-time 임베딩 비용은 측정돼야 정직(pricing 死rate 활성화). | 임베딩을 하드게이트에 넣으려면 새 도메인 포트+3파일 동기(범위 외). |
| **AD-7** | **커넥션 풀/시크릿 매니저=PLAN_34 위임**. 본 계획은 shared-conn 위험을 *documenting xfail 테스트* + (선택) composition root `threading.Lock` 최소완화까지만. | 사용자 결정(범위 §0). | 멀티워커 진짜 병렬은 PLAN_34 §3.6까지 미해결(문서화된 위험). |

### 2.1.1 Durable HITL 정합 불변식 (비평 BLOCKER/MAJOR 반영 — Phase 6·7 규범)
> `/tick` durable HITL은 **두 durable 표면**(① `graph_runs.status` run-state 머신/lease ② LangGraph 체크포인터 graph-state)을 갖는다. 안전한 단일 진실 정합을 위해 아래를 **규범(normative)** 으로 강제한다. 그래프 노드 순서: **sense→decide→gate(interrupt)→consume_resume→act**.

- **INV-1 (상태↔체크포인트 정합)** [BLOCKER-2]: `graph_runs.status==COMPLETED ⇔ 체크포인터 next==() ∧ history≠∅`. `GraphRunDriver.drive()`는 fresh-vs-resume를 **`get_state().next` 단독으로 판정하지 않는다** — *history 부재=never-run(초기입력 시드)* vs *history 존재 ∧ next==()=이미완료(`done=True` 멱등반환, **재시드 금지**, status 전진 정합)* 를 구분. → invoke-commit 후 `queue.complete`(tick.py:60-63) 전 크래시→lease 만료→재claim 해도 **전체 그래프 재실행 0**(중복 유료 모델콜·비가역 외부효과 차단).
- **INV-2 (resume nonce 단일소비)** [BLOCKER-1]: gate↔act 사이 **`consume_resume` 노드** 추가 — `graph_resumes`(UNIQUE, key=approval_request_id)에 tenant scope INSERT. `UniqueViolation`이면 act 우회 END(이미 집행). 기존 `PostgresRunStateStore.consume_resume_nonce`(run_state_store.py:123) 재사용 → act **정확히 1회**(재invoke/크래시 가로질러). **lease 직렬화에만 의존 금지.**
- **INV-3 (tri-state resume 신호)** [BLOCKER-3]: `ApprovalDecisionReader.decision_for_run → 'yes'(승인)/'no'(거부)/None(미결)`. drive()는 거부 시 **`Command(resume='no')`** 재개 → gate `approved=False` → `_route_after_gate`가 END → `run_tick`이 `queue.complete(..., termination_reason='approval_rejected')`. → 거부 run 영구 park starvation 차단, `APPROVAL_REJECTED` terminal이 /tick에서 도달.
- **INV-4 (state=refs, payload 금지)** [MAJOR-AD2]: `OodaState`에는 **JSON-only refs만**(run_id·tenant scope·`PolicySnapshotRef`[hash+version pin, ports.py:207]·observation/decide ref). PolicySnapshot/RunContext 도메인 클래스를 **체크포인터에 직렬화하지 않는다**(클래스 진화 시 parked run 역직렬화 불능·stale snapshot 집행·bloat 방지 — `graph_checkpoints.payload_ref` 관례). 각 super-step 노드는 `ctx_resolver`로 **라이브 RunContext 재해결**(또는 ref-pin replay 명시 선택).
- **INV-5 (act 멱등키 + interrupt 노드 무부작용)** [MAJOR-act-idemp]: `service.act`의 outbox enqueue는 **run_id 파생 결정적 idempotency key**(outbox UNIQUE + at-least-once = exactly-once). RetryPolicy가 노드를 top부터 재실행하므로 결정적 키 없으면 transient 후 중복 enqueue. **interrupt(gate) 노드는 모델콜·executor·outbox 의존 0**(부작용 금지) — 정적 guard 테스트로 강제.
- **INV-6 (KernelOrchestrator 단일화)** [MINOR-AD1]: kernel.py의 nonce/거부 로직을 위 `consume_resume` 노드를 **백킹하는 단일 구현**으로 재활용하거나, KernelOrchestrator를 비-HITL 단위계약 역할로 한정하고 resume nonce 경로를 제거(테스트되지만 production 미보호인 dead 보장 방지).

### 2.2 레이어 매핑

| Layer | 신규/변경 컴포넌트 | 책임 |
|---|---|---|
| **Domain** | `SensorPort`·`RunContext`·`ApprovalDecisionReader`·`AuditSink`·`ImageSanitizerPort`+`SanitizedImage` (ports.py 추가); `ExecutorRequired`(errors); `BudgetLedger` frozen; `VersionUnavailable(DomainError)`; `DeliveryResult/Actor/PendingWrite` 실타입 | 계약·불변식. 외부의존 0. |
| **Application** | `CapabilityTickService`(model+gate+budget)·`RunContextResolver`·`RetrieveKnowledgeUseCase`; `KernelOrchestrator` fail-closed executor | 오케스트레이션. port에만 의존. |
| **Infrastructure** | `build_capability_graph`·`build_default_graph`(graph_driver); `_default_graph_driver`/`build_model_gateway` 실배선(composition); `PostgresApprovalDecisionReader`·`PillowImageSanitizer`·`KakaoNotifyDriver`·`StaticPolicyProvider`; KP `0002_okf_rls.sql`·State `0012_run_capability.sql`; api/main.py 인입 가드 | 어댑터·DI·langgraph/openai/psycopg/Pillow/FastAPI. composition root만 DI. |

### 2.3 종속규칙 강제
- `test/harness/test_clean_arch_boundaries.py`(AST import-guard): domain 외부의존·application의 langgraph/openai/infra import = 실패. **그래프 노드는 infra, 비즈니스 로직은 application 위임**(AD-2).
- 포트 변경 = **단일 PR 3파일 동기**(`ports.py` / `test/unit/domain/test_runtime_contracts.py` always-green sentinel / `TESTING.md` RED 인벤토리) — HARNESS_PROTOCOL §5.

---

## 3. Dependencies & 사전조건
- **로컬 Postgres(State Plane)** + RLS app role: `STOREOS_REQUIRE_PG=1` CI 게이트(`test/conftest.py`). F-D-2/4·R10·dyn-concurrency·sec-okf-rls의 integration 테스트가 의존(없으면 graceful skip이나 CI는 fail).
- **로컬 KP-db(AGE+pgvector)** + `kp_app` 역할: F-J·sec-okf-rls/cypher/corpus. `deploy/local/compose.yaml`에 `kp_app` 부트스트랩 추가 필요.
- **신규 외부 의존**: `Pillow`(sec-vision, infra 전용). `pyproject.toml [dependencies]` 선언 + `uv.lock` 고정(`uv sync --frozen`). 중복 `requirements-dev.txt`는 폐기.
- **외부 provider 키 불요(테스트)**: 전 단위/e2e는 `FakeModelGateway`/`FakeImageSanitizer` 등 fake로 포트 검증(실 provider는 fixture 교체점).

---

## 4. Test Strategy (TDD)
| Test Type | 위치 | 목표 |
|---|---|---|
| Unit | `test/unit/{application,domain,kernel,model,okf,api}` | use case·도메인 불변식·정규화 헬퍼. fake 포트. ≥90% 비즈니스 로직. |
| Integration | `test/integration` | PG/KP 백킹 어댑터(RunContextResolver·age_adapter·approval reader·동시성). graceful-skip + `STOREOS_REQUIRE_PG` 게이트. |
| Security | `test/security` (`@pytest.mark.security`) | no-auto-submit·egress fail-closed·KP RLS·Cypher 인젝션·업로드/비전 sanitize·notify 시크릿. |
| E2E(kernel) | `test/e2e/test_*_loop.py` | `/tick` 전체루프(모델콜+게이트+budget+durable HITL). Playwright 아님. |

신규 RED 스텁은 `@pytest.mark.awaiting_impl("PLAN_38 <area>")`. always-green 센서(계약 sentinel·정적 가드)는 마커 없이 상시.

---

## 5. Implementation Phases

> 각 카드의 상세 current_state/RED/GREEN/risk는 설계카드(세션 산출물)와 감사 보고서가 정본. 아래는 실행용 요약 + 순서.

### Phase 1 — 정합·관측 정리 (P0, 무위험·빠른 정리)
**Goal**: 보고서/문서 self-contradiction 제거 + 무로그 degrade 가시화. 후속 Phase의 정직성 기반.
**Status**: Historical initial checklist; current implementation/evidence status is summarized at the document header and §10.

- [ ] **docs-plan01** (LOW): `docs/plans/PLAN_01_foundation.md:391`의 5번째 stale "`langgraph`/`deepagents` 미설치" + 구식 `graph.py`/`hitl.py` 경로 → L224/239/369/395와 동일 문구로 정정(역사적 노트 보존 + `[정정 2026-06-27]` 인라인). RED 없음(doc).
- [ ] **audit-fix** (LOW): `AUDIT_langgraph_deepagents_20260627.md:57` F-B가 `_postgres_reachable`을 "로그 남김"으로 오기 → infra-mod-okf-12와 모순. F-B에서 제거(L355→L357 정정) + infra-mod-okf-12로 분리 포인터. RED 없음(doc).
- [ ] **pg-reachable** (LOW): `composition.py:614` `except Exception: return False` 무로그 → `_log.warning("state_db 도달성 확인 실패: %s", exc)`(dsn 평문 로깅 금지). ImportError 분기도 경고.
  - RED: `test/unit/test_composition.py` — connect 예외 시 WARNING 1건 + **비번 미노출** + ImportError 구분.
  - 효과: audit-fix의 "it logs" 방향으로 일관(F-B 인용 진실화).
- [ ] **ingest-identity** (LOW, 1h): 인입 `RuntimeIdentity`의 `trace_id`/`run_id`가 상수 `'okf-ingest'`(infra-mod-okf-10) → 동시 인입 잡 trace 뭉침. job별 고유 식별자(잡 id/시각 주입 — `Date.now` 회피: 호출자 주입) 부여.
  - RED: `test/unit/okf/test_ingest_identity.py` — 2개 인입 잡의 trace_id/run_id가 상이.

**Quality Gate**: ruff/mypy/pytest GREEN · 로그에 dsn 비번 미노출 검증 · 인입 trace_id 잡별 유일.

---

### Phase 2 — 계약·정확성 하드닝 (low blast-radius, F-D 선행 정리)
**Goal**: ports.py 계약 정직화 + 도메인 정확성. F-D-1이 쓰는 budget·타입 기반 정비. **ports.py 편집은 F-K→domain-3 순서로 직렬화**(병합충돌 방지).
**Status**: Implemented in code path; checklist below is historical. F-J rollback/orphan negative-test evidence closed 2026-07-17 (`test_upsert_is_atomic_across_age_and_pgvector`, 실 kp-db GREEN).

- [ ] **F-K** (MED, 1.5h): ports.py `DeliveryResult=Any`(L37)→`driver_data` 런타임 import; `Actor=Any`(L38)·`PendingWrite=Any`(L29)→`TYPE_CHECKING` import(write.py↔ports.py 순환 회피). `CommitResult` 등 실타입 없는 것만 `Any` 유지(주석).
  - RED: `test/unit/domain/test_runtime_contracts.py` always-green sentinel — `get_type_hints`로 `ApprovalGate.stage.pw is PendingWrite`·`approve.approver is Actor`·`NotifyPort.send 반환 is DeliveryResult`. 3파일 동기(+TESTING.md).
- [ ] **domain-4** (MED, 1h): `async_handoff.py:27` `VersionUnavailable(ValueError)`→`(DomainError, ValueError)`(이중상속, 하위호환). RED: `test/unit/domain/test_async_handoff_errors.py` — `issubclass(_, DomainError)`·`except DomainError` 포착.
- [ ] **domain-3** (HIGH, 2h): `ports.py:451` `BudgetLedger` `@dataclass`→`frozen=True`; `subagent.py:63` `debit_parent_ledger`→`-> BudgetLedger`(in-place 제거, `replace(...)` 반환). RED: `test/unit/domain/test_budget_ledger_atomic.py`(FrozenInstanceError·새 ledger 반환·순차합성) + 기존 `test_subagent_runtime_manifest.py` 원자 API로 갱신. sentinel: `BudgetLedger.__dataclass_params__.frozen is True`.
- [ ] **F-I** (MED, 2-3h): `base.py:74-77` egress 게이트 `if policy is not None:` → **policy=None이면 DriverError(fail-closed)** 후 `assert_egress_allowed`. 7개 driver 호출부 정책 전달 정비; `composition.ingest_corpus` 기본 `build_law_egress_policy()`.
  - RED: `test/security/test_egress_allowlist.py` — policy=None 차단(transport 미호출)·미허용 host 차단·허용 host 통과. `test/integration/test_law_driver.py` 등 policy 누락 호출부 마이그레이션(raw-secret 테스트는 allowlisted policy로 분리).
- [ ] **F-J** (MED, 2h): `age_adapter.py:111` `conn.autocommit=True` 제거 → `with conn.transaction():`로 AGE MERGE + pgvector INSERT 단일 트랜잭션(embedder 호출은 txn 밖). `ensure_schema`는 autocommit 유지(DDL).
  - RED: `test/integration/test_okf_age_adapter.py` — 차원불일치 embedder로 INSERT 실패 시 정점 롤백(고아 0), 이후 정상 upsert 가시. (KP-db 필요, 없으면 skip — 로컬 검증 필수.)

**Quality Gate**: ruff/mypy/security GREEN · ports.py 3파일 동기 · 기존 driver/law 테스트 통과(호출부 마이그레이션 완료).

---

### Phase 3 — 커널 fail-closed executor
**Goal**: write/승인 경로가 executor 없이 가짜 "side-effect" 기록 후 COMPLETED 하는 silent no-op 제거.
**Status**: Implemented in code path; checklist below is historical · **depends**: domain-4(errors 파일 공유)

- [ ] **app-3** (HIGH, 2-3h): `kernel.py:254`·`:213`의 `else "side-effect"` 리터럴 제거. `EXECUTE_SYNC`/승인 resume은 executor 필수 — 없으면 **`ExecutorRequired`(신규 DomainError) raise(checkpoint/finalize 前)**. `DEGRADE`는 명시적 'degraded' 마커(executor 불요). 순수 read(tool_call=None)는 기존대로 COMPLETED.
  - RED: `test/unit/kernel/test_kernel_fail_closed_executor.py` — sync+executor=None raise(미COMPLETED)·resume approved+executor=None raise·read 경로 회귀·DEGRADE 명시마커·happy path 1회 실행.
  - GREEN: `src/domain/errors/__init__.py`(`ExecutorRequired` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원))·`kernel.py`(decision 전달). FakeRunStore→`test/fakes.py`.

**Quality Gate**: 기존 `test_graph_nodes.py`/`test_hitl_resume.py`(executor 전달) GREEN 유지.

> *(2026-08-14 PLAN_44 Phase 0)* 위 세 테스트 자산(`test_kernel_fail_closed_executor.py`·`test_graph_nodes.py`·`test_hitl_resume.py`)은 미배선 `KernelOrchestrator` 전용이라 제거됐다. **app-3 fail-closed 불변식 자체는 존치** — `src/`의 7개 지점이 `ExecutorRequired`를 raise하고(`capability_tick.py:338` 외 phase2 use case 6곳), `test/unit/application/test_capability_tick.py:407`이 검증한다. 본 절은 당시 이행 기록으로 남긴다.

---

### Phase 4 — /tick 실배선 ① 컨텍스트 기질 (F-D-2)
**Goal**: ClaimedRun → `RunContext(identity, policy, control budget, capability)`. 브레인이 게이트할 정책·강제할 budget·sense할 capability 확보. **최고 blast-radius(durable schema + 계약 sentinel + identity 하이드레이션)** → 단독 Phase.
**Status**: Complete (2026-06-27, architect THOROUGH APPROVE)

- [x] **F-D-2** (HIGH, 6-7h):
  - GREEN: ports.py `SensorPort`(`observe(identity,scope)->Observation`, Observation은 타입 DTO)·`RunContext` VO 추가. `src/application/run_context.py` `RunContextResolver`(RunStateStore.load + `PolicyProviderPort.snapshot_for` + policy→knobs budget, **누락 cap fail-closed `InvalidValue`**). `migrations/0012_run_capability.sql`(`graph_runs ADD COLUMN IF NOT EXISTS capability text` nullable, RLS/grant 유지 — 0009~0011 이미 점유돼 다음 빈 번호 채택). `run_state_store.py` `_to_state`가 `capability` 적재 + `create(*, capability=...)` INSERT. `src/infrastructure/policy/static_policy_provider.py` `StaticPolicyProvider`.
  - **identity 하이드레이션 범위(as-built)**: `graph_runs`는 identity envelope을 저장하지 않으므로(run_id/tenant_id/version/status/capability만) 이 슬라이스는 **부분 identity**를 싣는다 — 실 `tenant_id`+`run_id`(durable row) + policy로 파생한 `model_name`. `session_id/thread_id/trace_id/버전핀`은 stub 유지(전체 envelope 영속화 = 별도 story, Task 6 소관). **durable-HITL 격리는 무해**: 체크포인터 thread key는 `f"{tenant_id}:{run_id}"`로 `identity.thread_id`와 독립(`graph_driver.py`).
  - **설계 결정(plan 대비 개선)**: `capability`는 `RuntimeState`에 defaulted 필드(`=""`)로 추가했다 — run-row 속성이라 응집도가 높고, default 덕에 builder/fake mypy blast가 발생하지 않았다(원안의 "RunContext에만 실어 필드추가 회피" 우려 불성립).
  - RED→GREEN: `test_runtime_contracts.py`(sentinel: SensorPort/RunContext/Observation·RuntimeState.capability) + `test/integration/test_run_context_resolver.py`(token_budget≠0·policy.tenant_id==scope·capability=="mon03") + `test_run_state_store_capability.py`(capability 라운드트립) + `test/unit/application/test_run_context.py`(합성·**fail-closed 누락 cap raise**) + `test/unit/policy/test_static_policy_provider.py`. PG 필요 graceful-skip.

**Quality Gate**: 3파일 계약 동기 · `not awaiting_impl` GREEN(PG 게이트) · ruff/mypy clean · 0012 마이그레이션 RLS 유지 · 예산 게이트 fail-closed.

---

### Phase 5 — /tick 실배선 ② 브레인 (F-D-1)
**Goal**: 모델콜+정책게이트+budget을 한 경로에 합성하는 application use case. orphan 해소의 핵심.
**Status**: Complete (2026-06-27, architect THOROUGH APPROVE) · **depends**: F-D-2

- [x] **F-D-1** (HIGH, 5-6h):
  - GREEN: `src/application/capability_tick.py` `CapabilityTickService`(frozen, port-only: `sensor:SensorPort, model_gateway:ModelGatewayPort, tool_policy:ToolPolicyGateway`). `sense/decide/act`. `decide()`는 RunContext로 **PrivacyDecision 포함 ModelRequest** 구성(gateway BLOCK 회피)→`model_gateway.complete`(`run_agent_loop` turn0 내부 1회)→budget 강제→`tool_policy.authorize`→`ToolDecision`. **token_budget None이면 fail-closed `InvalidValue`**(F-D-2 정합). `kernel._INTERRUPT_KINDS` 재사용. DTO `DecideResult/ActResult`는 application-local(포트 surface 불변).
  - `kernel.py` 리팩터: `KernelOrchestrator.gateway`→`tool_policy` 네이밍 충돌 해소(positional 생성처 무파손). `_INTERRUPT_KINDS/_SYNC_KINDS`는 kernel 단일 출처로 두고 capability_tick이 import(1 구현 공유) — KernelOrchestrator durable 파이프라인은 미변경(`run()/resume()` 공개계약 유지).
  - RED→GREEN: `test/unit/application/test_capability_tick.py` — (a) complete 정확히 1회(non-null PrivacyDecision) (b) DENY 단락(executor 0) (c) interrupt-kind needs_approval+side-effect 0 (d) sync-kind executor 1회 (e) max_turns=1 BUDGET_EXHAUSTED·authorize 미도달 (f) 모델 BLOCK→blocked·act skip. `test_capability_tick_fakes.py` 페이크 계약. `FakeModelGateway/FakeSensor/FakeOutbox`→`test/fakes.py`, `make_run_context`→`test/builders.py`.
  - **as-built note**: tool 의도는 `observation.signals`(capability별 sensor가 채움)에서 파생 — 일반 서비스가 capability-특수 로직을 sensor 뒤로 분리(SPEC §5.1 룰 결정성).
  - **architect 후속(2026-06-27 해소)**: ① **Concern A(MUST-BLOCK)** — 프라이버시를 일률 `internal/transfer-OK`로 합성하지 않는다. `data_class`를 sensor 신호→capability 분류(`peo01/peo02/lab01=confidential`)→**미매핑 보수적 confidential** 순으로 파생, `allowed_provider_transfer`는 비민감 등급에만 허용 → gateway 데이터분류 게이트(redact/block)가 실제 작동(실 StaticModelGateway로 confidential→REDACT_AND_EXECUTE 검증). ② `_SYNC_KINDS` 재사용 + 미지 게이트 kind fail-closed. ③ `_tool_intent` category 미지값 raise + `StaticToolPolicyGateway._decide_kind` fallthrough `EXECUTE_SYNC`→`DENY`(fail-closed). ④ 추가 커버리지: token_budget None·no-tool·`ENQUEUE_OUTBOX_AFTER_APPROVAL`.

**Quality Gate**: ruff/mypy/security GREEN · kernel 공개계약 회귀 0(기존 kernel 테스트 GREEN).

---

### Phase 6 — /tick 실배선 ③ 통합 capability HITL 그래프 + durable resume (F-D-3 + R10, §2.1.1 규범)
**Goal**: 그래프 노드가 브레인(F-D-1)에 위임 + langgraph `interrupt()` durable HITL을 **실 기본 driver**에 배선. **needs_approval 술어를 동일 PR로 배선**(무조건-interrupt 금지 — read는 바로 complete, write만 정지). §2.1.1 INV-1~6 전부 충족. F-D-3·R10은 같은 gate/interrupt/resume을 만지므로 **단일 통합 슬라이스**로 진행(분할 머지 금지 — 비평 MAJOR-AD3).
**Status**: Complete (2026-06-27, 718 backend+security GREEN) — 6.1·6.2·6.3·6.4 GREEN. INV-2/3/4/5/6 강제·테스트. **INV-1(fresh-vs-resume 재시드)는 Phase 7(F-D-4) 소관**. 기본 `/tick` driver=capability HITL 그래프(write park·read done). sensor 레지스트리·실 ModelGateway는 Phase 7.

> **approval_requests 생성 흐름 결정(2026-06-27, 사용자)**: **stage 노드** 채택. node열=`sense→decide→stage→gate→consume_resume→act`. `_capability_gate`는 부작용 0 유지(INV-5), 승인행 멱등 생성은 `stage` 노드(`PostgresApprovalStager`, idempotency_key=`approve:{run_id}` ON CONFLICT)가 담당. `PostgresResumeNonceConsumer`(graph_resumes UNIQUE, `consume_resume_nonce` 재사용=INV-6)가 act 단일소비를 보장 — **실 PG로 exactly-once 검증**(`test_resume_exactly_once.py`: stage 멱등·nonce 1회·graph_resumes 1행). nonce_consumer 계약=`(run_id, approval_request_id, scope)->bool`(True=소비/False=이미소비→act 우회). InMemory 그래프 로직(read-complete·write-park·reject-END·budget-no-act·nonce-bypass) + INV-5 AST guard + INV-4 json-safe 모두 GREEN.
>
> **6.4 잔여(다음)**: `build_capability_driver()`(service+ctx_resolver+checkpointer+PG 어댑터+`resume_resolver=PostgresApprovalDecisionReader→tri-state`)로 `composition._default_graph_driver` 스왑 + `test_default_graph_driver_hitl`(write=waiting_approval·read=done) + 기존 graph 테스트(test_tick_runtime:133·test_graph_driver·test_tick_langgraph_e2e) 마이그레이션. **outbox executor_factory 배선**. sensor는 Phase 7 레지스트리 전까지 주입형(기본 sensor).

- [ ] **6.1 ApprovalDecisionReader (tri-state, INV-3)**:
  - GREEN: ports.py `ApprovalDecisionReader`(`decision_for_run(run_id,scope)->str|None`, **'yes'/'no'/None**). `approval_reader.py` `PostgresApprovalDecisionReader`(approval_requests 최신행→`_status_to_resume`: approved→'yes', rejected→'no', pending/expired/None→None, RLS-scoped). 3파일 계약 동기.
  - RED: `test/unit/kernel/test_approval_reader.py`(매퍼 tri-state·tenant scope).
- [ ] **6.2 consume_resume 노드 (nonce 단일소비, INV-2)**:
  - GREEN: `graph_driver.py`에 `consume_resume` 노드(gate↔act 사이) — `graph_resumes` UNIQUE INSERT(key=approval_request_id, tenant scope); `UniqueViolation`→act 우회 END. 기존 `PostgresRunStateStore.consume_resume_nonce`(run_state_store.py:123) 백킹(INV-6 단일구현).
  - RED: `test/security/test_no_auto_submit_irreversible.py`(승인 전 'act' 부재·재구동 중복 0·**nonce 재소비 시 act 0**)·`test/integration/test_resume_exactly_once.py`(동일 승인 2회 재개→act/outbox 정확히 1회, PG).
- [ ] **6.3 통합 capability HITL 그래프 (F-D-3, INV-4·INV-5)**:
  - GREEN: `graph_driver.py` `build_capability_graph(service, ctx_resolver, checkpointer)`. **`OodaState`=JSON refs만**(run_id·tenant scope·`PolicySnapshotRef`·observation_ref·decide_ref·steps — **PolicySnapshot/RunContext 직렬화 금지, INV-4**). 노드: `sense→service.sense`; `decide→service.decide`(needs_approval 산출); `gate→needs_approval면 interrupt({preview_ref}) else 통과`(**부작용 0, INV-5**); `consume_resume`(6.2); `act(retry_policy=_NODE_RETRY)→service.act`(**run_id 파생 결정적 outbox idempotency key, INV-5**); `_route_after_gate`: approved→consume_resume→act, 거부('no')→END. 각 super-step 노드는 `ctx_resolver`로 라이브 RunContext 재해결. `build_ooda_graph/build_hitl_graph` 하위호환 유지.
  - RED: `test/integration/test_capability_graph.py` — (a) read capability(needs_approval=False)는 interrupt 없이 sense→decide→complete(park 0) (b) write capability: 1차 waiting_approval·executor 0, 2차 resume='yes'→consume_resume→act done (c) **resume='no'→END·act 0·APPROVAL_REJECTED**(INV-3) (d) budget-exhausted act 미도달 (e) RetryPolicy transient 한정. `test/harness/test_interrupt_node_no_sideeffect.py`(always-green AST guard: gate 노드가 ModelGateway/executor/outbox 의존 0, INV-5). `test/integration/test_checkpoint_state_json_safe.py`(OodaState가 PolicySnapshot 등 클래스 미포함·PostgresSaver round-trip, INV-4).
- [ ] **6.4 composition 기본 driver 스왑**:
  - GREEN: `composition._default_graph_driver`→`build_capability_driver()`(service+ctx_resolver+checkpointer, `resume_resolver=_build_resume_resolver()` tri-state). **무조건-interrupt 그래프 머지 금지** — read는 needs_approval=False로 즉시 complete.
  - RED: `test/integration/test_default_graph_driver_hitl.py`(기본 driver: write run done=False/waiting_approval·read run done=True — **회귀**: 현재 ooda는 무조건 done=True). 기존 `test_tick_runtime.py:133`을 **read=complete / write=waiting_approval**로 동일 PR 갱신.
  - **risk**: `build_ooda_graph` 참조 테스트(test_graph_driver.py·test_tick_langgraph_e2e.py) 동일 PR 마이그레이션. parked run 재claim(CLAIMABLE_STATES: WAITING_APPROVAL 제외·RESUMING 포함) 확인 — 거부도 END로 terminal화돼 RESUMING↔WAITING 무한바운스 차단(INV-3).

**Quality Gate**: security(no-auto-submit·nonce 단일소비) GREEN · INV-1~6 테스트 GREEN(특히 read=complete starvation 없음·refs-only state·exactly-once resume) · 기존 graph 테스트 마이그레이션 · ports.py 3파일 동기(ApprovalDecisionReader).

---

### Phase 7 — /tick 실배선 ④ capstone e2e (F-D-4)
**Goal**: composition이 실 driver(capability 그래프+ModelGateway+ToolPolicy+PolicyProvider+Sensor+Outbox executor) 조립 + 한 tick 통과 증명. **"Agent Kernel GREEN" 게이트.**
**Status**: Complete (2026-06-27, architect THOROUGH) — **INV-1 fresh/completed/interrupted 3분기**(created_at 마커)·crash-window 멱등(모델콜 1·side-effect 1)·CapabilitySensorRegistry(mon03/exe01/peo01/peo02)·`build_model_gateway()` 실배선·`/tick` driver_kind/model_configured 관측·e2e_loop 4종(read/write/budget/회귀)·PG durable cross-tick GREEN. **deferrable 5건 모두 반영**: ① CapabilityState policy hash/version pin→act 드리프트 fail-closed(INV-4 sub) ② 거부=APPROVAL_REJECTED terminal(원자) ③ read-sync outbox 생략 ④ no-signal decide 모델콜 단락 ⑤ approve/reject 원자 처리(PostgresApprovalProcessor). **F-D 배선 GREEN**.

- [x] **F-D-4** (HIGH, 5-6h):
  - GREEN: `build_capability_driver()`에 capability별 **sensor 레지스트리**(mon03/exe01/peo01/peo02→기존 use case) + `model_gateway=build_model_gateway()` + `tool_policy=StaticToolPolicyGateway` 조립(6.4 스왑 위에). 신규 run에서 동결·저장한 PolicySnapshot을 resume 때 복원한다. NVIDIA 키 없으면 degraded provider라도 **게이트·budget 평가가 호출됨**을 보장. `build_tick_runtime`에 per-tenant resume resolver. api/main.py /tick 응답에 driver-kind/model-configured 플래그(관측).
  - GREEN(**INV-1 정합**): `GraphRunDriver.drive()`가 fresh-vs-resume를 history 부재(never-run) vs history존재∧next==()(이미완료→`done=True` 멱등, 재시드 금지)로 구분. `run_tick`이 완료 run의 status를 전진 정합(graph_runs.status==COMPLETED ⇔ next==()).
  - RED: `test/e2e/test_tick_capability_loop.py`(e2e_loop) — (a) read tick: complete 1 + authorize 1 + budget≠0 후 done(park 0) (b) write tick: interrupt→park_waiting(outbox 0)→승인 후 resume·outbox 정확히 1회 멱등 (c) budget cap→BUDGET_EXHAUSTED·act 0 (d) 회귀: 기본 driver가 capability 그래프(모델콜 발생). `test/integration/test_tick_capability_pg.py`(PG durable: write run 크로스-tick park→2차 tick 승인 resume·outbox). **`test/integration/test_tick_crash_window.py`(INV-1): invoke-commit 후 `queue.complete` 전 크래시 시뮬(예외 주입)→재tick→side-effect count==1·중복 모델콜 0**(PG, graceful skip).
  - **risk**: degraded provider 시 e2e는 "토큰 실측"이 아니라 "게이트·budget 호출됨"을 단언(거짓 GREEN 방지). provider timeout(F-F, 기적용)으로 hung 모델콜이 순차 테넌트 루프 블로킹 안 함.
  - **완료 시**: `AGENTS.md` Execution status·`PLAN_00 §1.1` Agent Kernel/PLAN_01 F-D 행을 "F-D 배선 GREEN"으로 갱신.
  - **⚠️ Phase 6 architect 순서 게이트(2026-06-27, THOROUGH APPROVE)**: **INV-1(drive() fresh-vs-completed 구분)은 첫 write-capable sensor와 반드시 동일 슬라이스로 착수**한다. 현재 `drive()`는 `get_state().next`로 interrupted/never-run을 구분 못 해(`graph_driver.py:300`) COMPLETED run을 크래시창(`tick.py:60-63`)에서 재claim 시 재시드한다. **Phase 6 default(no-op sensor)에선 inert**(쓰기 0)지만, 실 sensor 배선 순간 라이브 — 중복 비가역 외부효과는 `act:{run_id}` outbox 키로 이미 차단되나, 중복 유료 모델콜·승인 run의 WAITING 바운스가 발생. `test_tick_crash_window.py`를 첫 write sensor와 함께 머지.
  - **Phase 6 architect deferrable(Phase 7 반영)**: ① `CapabilityState`에 `PolicySnapshotRef`(hash+version pin) 추가 — preview↔execution 정책 드리프트 감지(INV-4 정규 sub-clause). ② 거부 terminal을 `APPROVAL_REJECTED` status로(현재 `complete/approval_rejected`로 기록, `run_transition` 우회) 또는 인코딩 문서화. ③ read(EXECUTE_SYNC)의 outbox enqueue 무조건성 재검토. ④ no-signal observation 시 `decide` 모델콜 단락(유료콜 절약). ⑤ 승인 처리 시 `approval_requests.status='approved'`와 `mark_resuming` 원자화(non-atomic이면 RESUMING↔WAITING 바운스/strand).

**Quality Gate**: e2e_loop + integration(PG, **크래시창 멱등 포함**) GREEN · `build_model_gateway`/`KernelOrchestrator` orphan 해소(행위로 모델콜·게이트 발생) · INV-1 정합 테스트 GREEN · 문서 status 갱신.

---

### Phase 8 — 운영 표면 하드닝 (인입·관측·임베딩 비용)
**Goal**: /tick 인입 방어 + span/audit 영속 seam + 임베딩 비용 관측. composition/api/gateway 동시변경이라 **F-D-4 이후**(파일 churn 회피).
**Status**: Complete (2026-06-27, architect THOROUGH) — 5 task GREEN: **R7**(api/main.py tick shared-secret 인증·safe-500·access-log·prod /api/test 가드 + `test_tick_auth`/`test_app_hardening`/`test_deploy_surface` route introspection + **`test_env_key_parity.py` AST 센서**[read/write 구분]·`.env.example` 13키 보강·LAW_OC↔LAW_REF_OC drift 해소) · **otel-flush**(`OtelTraceExporter.force_flush/shutdown` provider 보유·SIGTERM drain flush) · **audit-persist**(`AuditSink` 포트 3파일 동기 + `audit_sink.py` InMemory/Null + StaticModelGateway 실패격리) · **F-A-embed**(`embed()`→(vector,ModelUsage)·`pricing.estimate_cost_krw` 활성·`age_adapter._embed_vec` bare/tuple 정규화+usage_sink) · **setup-once**(`STOREOS_RUN_CHECKPOINTER_SETUP` gating, 콜드스타트 setup() 미호출).

- [x] **R7** (MED, 3-4h): api/main.py /tick **shared-secret 인증**(`hmac.compare_digest`, `tick_secret` DI; None=dev open) + 전역 예외핸들러(safe 500, 내부 비노출, server-side `_log.exception`) + 요청로깅 미들웨어(Authorization 미로깅) + `APP_ENV=prod` 시 `/api/test/*` 미마운트 가드. `composition.build_tick_auth_secret()`(`TICK_SHARED_SECRET`, prod 빈값 경고). `.env.example` 키 추가.
  - RED: `test/security/test_tick_auth.py`(401 무/오 시크릿·인증이 drain보다 先·dev open·compare_digest)·`test/unit/api/test_app_hardening.py`(safe 500·서버로그·access 로그·prod 테스트라우트 0). `test/security/test_deploy_surface.py`의 가짜 `/system/tick` false-GREEN을 실 route introspection으로 교체. **+ `.env.example`↔`os.getenv` 키 diff 센서**(`test/harness/test_env_key_parity.py` always-green — 코드가 읽는 env 키가 `.env.example`에 문서화됐는지, §6 #7 절반). gitleaks CI 스캔은 PLAN_34/CI 위임.
- [x] **otel-flush** (MED, 3h): `otel_exporter.py`에 `force_flush/shutdown`(provider 보유, None no-op). `composition.build_trace_exporter`가 provider 전달. api/main.py SIGTERM drain이 `force_flush()`(try/except). RED: `test_otel_exporter.py`·`test_app.py` drain 콜백 flush. (force_flush/shutdown 시그니처는 context7 opentelemetry-python 확인.)
- [x] **audit-persist** (MED, 2-3h): ports.py `AuditSink(record)` 포트 + `model/audit_sink.py`(InMemory/Null). `StaticModelGateway`에 `audit_sink` 필드(실패 격리+로그). composition seam(기본 None=무변경). 실 DB sink는 후속. RED: `test/unit/model/test_audit_sink.py`. 3파일 동기. **ports.py 편집은 R7과 직렬화.**
- [x] **F-A-embed** (MED, 3-4h): `embedding.py` `embed()`→`(vector, ModelUsage)`(resp.usage 읽어 `estimate_cost_krw(model, total_tokens, 0)`; usage 없으면 0). `age_adapter` `_embed_vec`가 bare-list/tuple 둘 다 정규화 + `usage_sink` 전달. pricing.py 死rate 활성화(주석: 하드게이트 제외/PLAN_32A). RED: `test_embedding_usage.py`·`test_age_adapter_embed_usage.py` + 기존 `test_okf_age_adapter.py:153` 튜플로 갱신. (포트 무변경 — usage는 side-channel.)
- [x] **setup-once** (MED, 2h): `PostgresSaver.setup()`이 모듈 import(콜드스타트)마다 호출됨(docs-core-9 등) → 공식 권고는 배포 1회(`langgraph-persistence` 스킬). app import 경로에서 `setup()` 분리 — `STOREOS_RUN_CHECKPOINTER_SETUP=1`일 때만(배포 step/마이그레이션 훅) 실행, 평시 import는 skip. idempotent라 비치명적이나 콜드스타트 DDL 경합 제거.
  - RED: `test/unit/test_checkpointer_setup.py` — 기본 import 경로는 `setup()` 미호출(스파이), 플래그 set 시만 호출. 운영 배포 step 분리는 PLAN_34 deploy 훅과 동기.

**Quality Gate**: security(tick auth) GREEN · ports.py 3파일 동기(AuditSink) · 임베딩 정규화로 KP fixture 회귀 0 · 콜드스타트 setup() 미호출.

---

### Phase 9 — §6 보안 동적검증 라운드
**Goal**: 정적 감사가 못 다룬 드라이버/OKF/동시성을 fail-closed 테스트로 강제. 사용자 직면 표면(PLAN_37 EXE-01 사진) 포함. 로컬 PG/KP 동적검증.
**Status**: Complete (2026-06-27, architect THOROUGH) — **9A 드라이버**: sec-upload(매직바이트 positive whitelist + ext/CT/sniff 3-way)·sec-notify(채널 allowlist fail-closed·에러 시크릿 redaction·Kakao 승인템플릿+param injection sanitizer)·sec-vision(`ImageSanitizerPort`+`PillowImageSanitizer` EXIF/GPS 제거·포맷 화이트리스트·decode-bomb 가드를 vision egress chokepoint에 주입, 3파일 동기·Pillow 의존). **9B OKF**: sec-okf-cypher(`ALLOWED_CYPHER_INTERP` lock-in + always-green AST 가드 + 실 KP 인젝션=inert)·sec-okf-corpus(`RetrieveKnowledgeUseCase` safe_for_agent 게이트→quarantine/block 제외·law 미검토 corpus quarantine)·sec-okf-rls(`kp_migrations/0002_okf_rls.sql`: kp_app NOBYPASSRLS 역할·okf_embeddings FORCE RLS·self+global fail-closed 정책, 어댑터 우회 직접쿼리로 RLS 증명·GUC 미설정 0행·어댑터 read GUC set·writer/reader 분리·`KP_APP_DATABASE_URL`). **9C 동시성**: SKIP LOCKED 클레임 disjoint·outbox UNIQUE+정확히1회 dispatch·tick per-conn 격리(shared-conn 위험 xfail documenting)·sec-reaudit(기존 보안테스트 강도 확인+`test_security_skip_guard` no-silent-skip 센서)·dyn-e2e(kit-only 가드).

#### 9A — 드라이버 보안
- [x] **sec-vision** (HIGH, 6-8h): ports.py `ImageSanitizerPort`+`SanitizedImage`(stdlib VO). `okf/image_sanitizer.py` `PillowImageSanitizer`(MAX_IMAGE_PIXELS bomb 가드·verify·{JPEG,PNG,WEBP}만·EXIF/GPS 제거 재인코딩·byte cap). `vision_gateway.vision_func`·`gateway.py` egress chokepoint·`vision.py`(하드코딩 `allowed_provider_transfer=True` 제거→consent+sanitize)에 주입. **Pillow 신규 의존**(infra). RED: `test/unit/okf/test_image_sanitizer.py`·`test/security/test_vision_image_sanitization.py`(provider로 가는 바이트에 EXIF 0·SVG 위장 BLOCK·oversize 차단). 3파일 동기. consent 게이트는 W0.4 ConsentPort 착수 시(sanitizer 먼저).
- [x] **sec-upload** (MED, 2-3h): `web_upload.py` `_sniff_image_type`(매직바이트 positive whitelist) + ext/content-type/sniff 3-way 일치. RED: `test/security/test_upload_magic_bytes.py`(ELF/ZIP/PDF 위장 차단·png 시그니처 불일치·3-way 불일치·정상 통과). (SSRF는 업로드 표면 N/A — URL fetch 없음.)
- [x] **sec-notify** (MED, 3-4h): `notify.py` `allowed_channels` fail-closed(kakao/sms 직접발송 차단→gateway/outbox) + `_redact_error`(시크릿 마스킹·fallback에 원문 PII 미저장) + `KakaoNotifyDriver`(approved_templates allowlist·param sanitizer[`#{`,`}`,개행 거부]·시크릿 미노출). RED(**즉시 GREEN** — provider-API 독립): `test_notify_channel_allowlist.py`·`test_notify_secret_redaction.py`·`test_kakao_template_injection.py`(template allowlist+param sanitizer를 **순수 함수로** 검증). **awaiting_impl는 실 카카오 API send 경로만**(`test_kakao_live_send.py`, 알림톡 템플릿 심사 게이트 후 — PLAN_37 §3). sanitizer/allowlist는 지금 구축·GREEN(비평 marker 정정).

#### 9B — OKF Knowledge Plane 보안
- [x] **sec-okf-rls** (HIGH, 6-9h): `kp_migrations/0002_okf_rls.sql`(0002_rls 미러: `kp_app` NOBYPASSRLS 역할·GRANT·`okf_embeddings` FORCE RLS·self+global-readonly 정책). `age_adapter`가 read 경로마다 `set_config('app.tenant_id', scope, false)`; global/corpus 쓰기는 service-role `writer_conn_factory` 분리. composition `KP_APP_DATABASE_URL`(reader) vs `KP_DATABASE_URL`(writer). conftest `kp_app_conn_factory`+REQUIRE_PG 게이트. `deploy/local/compose.yaml` kp_app 부트스트랩. RED: `test/security/test_okf_kp_rls.py`(어댑터 우회 직접쿼리로 RLS 증명·WITH CHECK·global-readonly·GUC 없으면 0행)·`test_okf_age_adapter.py`(GUC set 스파이). **AGE 정점 물리 RLS 불가 → embeddings+Cypher 2겹(문서화 위험).** `0002_okf_rls.sql`은 `kp_app` 역할에 0002_rls와 동일한 **LOCAL-ONLY 평문비번 경고주석 블록 + prod ALTER ROLE/Secret Manager 노트**(infra-state-10 흡수; prod 시크릿=PLAN_34).
- [x] **sec-okf-corpus** (HIGH, 4-6h): `src/application/use_cases/okf_retrieval.py` `RetrieveKnowledgeUseCase`(OKFPort + 도메인 `safe_for_agent` → allow/sanitize만 반환, quarantine/block 제외+blocked_count). composition `build_knowledge_retrieval`로 capability 검색 라우팅(노드는 use case 위임, `adapter.search` 직접호출 금지). `law_concept` 미검토 corpus 기본 `quarantine`. RED: `test/security/test_okf_retrieval_wiring.py`·`test_okf_age_adapter.py`(quarantine 필터).
- [x] **sec-okf-cypher** (MED, 3-4h): 코드는 이미 by-construction 안전 → **lock-in**. RED: `test/security/test_okf_cypher_injection.py`(악성 본문이 inert data로 저장·mass DETACH 0, KP) + `test_okf_cypher_static_guard.py`(always-green AST 센서: `conn.execute` f-string 보간이 `{_GRAPH,set_clause,ret,hops,cols}` allowlist 내인지). `ALLOWED_CYPHER_INTERP` 상수.

#### 9C — 동시성·장애모드 + 웹E2E 정합
- [x] **dyn-e2e** (LOW, 0.5-1h): 웹 E2E=kit-only 정합을 PLAN_38 prose에 명시(동시성은 pytest test/integration로 라우팅, 앱 미구현이라 app-coupled Playwright 금지). (선택) `test/harness/test_e2e_kit_liveness_guard.py` always-green 센서(e2e/tests 빈 상태·specs 계획스텁 배너).
- [x] **dyn-concurrency** (HIGH, 6-8h): characterization/documenting 센서(대부분 현 코드 GREEN — timing-독립 불변식). RED: `test/integration/test_run_queue_concurrency.py`(SKIP LOCKED 클레임 disjoint·만료 reclaim·테넌트격리, Barrier+ThreadPool)·`test_outbox_concurrency.py`(정확히 1회 dispatch·at-least-once+UNIQUE dedup)·`test_tick_concurrency.py`(#2 **shared single-PostgresSaver-conn 위험 documenting** `xfail(strict=False)`+PLAN_34 §3.6 인용; #3 per-conn isolated 정상). (선택) composition `threading.Lock` 최소완화(풀은 PLAN_34). `integration` 마커 재사용(신규 마커 금지).
- [x] **sec-reaudit** (MED, 3h, §6 #2): 기존 **최상위 안전 계약** 보안테스트 본문 assertion 강도 재감사 — `test/security/`의 cross_tenant·jwt_rls·no_auto_submit·pii_policy 본문이 (a) 실제로 격리/차단을 *단언*하는지(통과만 확인 아님) (b) PG/KP 미가용 시 silent skip로 false-GREEN 안 나는지(`STOREOS_REQUIRE_PG`/KP fail-loud 게이트 적용). 약한 assertion은 강화, skip 누수는 게이트. RED 신규 아닌 **기존 본문 강화**(통과 유지하며 단언 추가).

**Quality Gate**: security 전부 GREEN · KP RLS가 어댑터 우회 직접쿼리로 증명 · Pillow의 `pyproject.toml` 선언/`uv.lock` 고정 정합 · 동시성 센서 비-flaky(timing-독립) · `STOREOS_REQUIRE_PG`/KP 게이트로 silent-skip 차단 · 기존 최상위 보안테스트 assertion 강도 재감사 완료.

---

## 6. 종속 그래프 & 빌드 순서

```
Phase 1 (정합 정리) ─┐
Phase 2 (계약·정확성: F-K→domain-3→domain-4·F-I·F-J) ─┤
Phase 3 (app-3, ← domain-4) ─────────────────────────┤
Phase 4 (F-D-2 컨텍스트 기질) ───────────────────────┐ │
Phase 5 (F-D-1 브레인, ← F-D-2) ─────────────────────┤ │
Phase 6 (F-D-3+R10 HITL 그래프, ← F-D-1,F-D-2) ──────┤ │
Phase 7 (F-D-4 capstone, ← F-D-1/2/3,R10) ───────────┘ │
Phase 8 (운영표면 R7·otel·audit·F-A-embed, ← Phase 7 파일 churn) 
Phase 9 (§6 보안: 9A 드라이버 ∥ 9B OKF ∥ 9C 동시성 — Phase 1~7과 독립, 병렬 가능)
```
- **Phase 9는 Phase 4~7(F-D)과 독립** → 별도 트랙으로 병렬 진행 가능(다른 파일군).
- **ports.py 편집 직렬화(실행순서 일치)**: F-K(P2) → domain-3(P2) → F-D-2 `SensorPort`/`RunContext`(P4) → R10 `ApprovalDecisionReader`(P6) → audit-persist `AuditSink`(P8) → sec-vision `ImageSanitizerPort`(P9). 한 번에 하나씩 PR, `test_runtime_contracts.py` sentinel 항상 GREEN.

---

## 7. Quality Gates (Phase별 공통 — HARNESS_PROTOCOL §7)
```bash
ruff check .                        # 린트
ruff format <변경 파일>              # 작업 파일만
uv run mypy                         # 타입. 경로 인자를 주지 않는다(설정을 덮어쓴다)
pytest -m "not awaiting_impl"       # 센서·self-check·미러·clean-arch
pytest -m security                  # 침투/회귀(권한상승·cross-tenant·injection·자동제출금지)
pytest -m awaiting_impl --collect-only   # 잔여 RED 인벤토리(구현 시 마커 제거)
STOREOS_REQUIRE_PG=1 pytest -m integration   # PG 백킹(F-D·동시성·RLS)
uv lock --check                     # 의존성 lock 드리프트 게이트(§6 #10)
```
체크리스트(전부 통과해야 다음 Phase):
- [ ] RED→GREEN→REFACTOR 순서(테스트 먼저)
- [ ] 빌드·전체 테스트 통과·플래키 0
- [ ] ruff/mypy 통과
- [ ] Clean Arch 종속규칙(§2.3 — test 강제): domain 외부의존 0·application langgraph/openai import 0·노드는 use case 위임
- [ ] 계약 경계 DTO·신규 포트 3파일 동기(§5)
- [ ] 미러 동기(.claude↔.codex — 신규 harness 자산 시)
- [ ] 보안 불변식 0 위반(cross-tenant·권한상승·자동제출 T3·egress fail-open·KP 누출)

---

## 8. Risk Assessment
| Risk | P | I | Mitigation |
|---|---|---|---|
| R10 기본화로 read run까지 승인대기(과대차단·MON-03 first-aha starvation) | Med | High | **needs_approval 술어를 R10과 동일 PR로 배선(Phase 6, AD-3/INV-3)** — read=needs_approval=False→즉시 complete, write만 interrupt. 무조건-interrupt 그래프 머지 금지. `test_tick_runtime.py:133`를 read=complete/write=waiting로 동일 PR 갱신. |
| 크래시창 중복집행: invoke-commit 후 `queue.complete` 전 크래시→재claim→전체 그래프 재실행(유료 모델콜·비가역 외부효과 중복) | Med | High | **INV-1 정합 불변식**(drive()가 history-부재 vs next==()∧history 구분, 재시드 금지) + `test_tick_crash_window.py`(side-effect==1). |
| resume nonce 단일소비 미배선→act 중복; 거부 run 영구 park starvation | Med | High | **INV-2 consume_resume 노드(graph_resumes UNIQUE)** + **INV-3 tri-state(거부=Command(resume='no')→END→APPROVAL_REJECTED)**. exactly-once·terminal 테스트. |
| act RetryPolicy 재실행 시 비결정 키로 outbox 중복 enqueue | Med | Med | **INV-5 run_id 파생 결정적 idempotency key**(outbox UNIQUE+at-least-once=exactly-once) + interrupt 노드 무부작용 정적 guard. |
| F-D-2 schema/sentinel/stub-identity 광역 blast | High | High | **해소(2026-06-27)**: capability=RuntimeState defaulted 필드(`=""`)로 blast 미발생; 0012 nullable additive; 부분 identity는 thread key 독립이라 HITL 격리 무해. |
| 도메인 클래스(PolicySnapshot/RunContext)를 그래프 state에 직렬화 → 클래스 진화 시 parked run 역직렬화 불능·stale snapshot 집행 | Med | High | **INV-4 규범: state=JSON refs만**(PolicySnapshotRef hash+pin), 각 super-step ctx_resolver 재해결. `test_checkpoint_state_json_safe.py`(round-trip·클래스 미포함). |
| shared PostgresSaver 단일 conn 멀티워커 손상 | Med | High | documenting xfail 테스트 + (선택) threading.Lock; 진짜 풀은 PLAN_34 §3.6. |
| KP RLS 도입 시 corpus(global tenant='') 쓰기 차단(WITH CHECK) | Med | Med | service-role writer factory 분리; reader=kp_app. |
| Pillow 신규 의존(공급망·이미지 bomb during validation) | Med | Med | MAX_IMAGE_PIXELS를 full decode 前 검사; 3원 lock 동기·핀. |
| egress fail-closed가 기존 policy=None 호출부 회귀 | Med | Low | 7개 호출부+테스트 grep 후 동일 PR 마이그레이션. |
| KP/PG 부재 시 보안테스트 silent-skip(커버리지 착시) | Med | High | `STOREOS_REQUIRE_PG=1`/KP 게이트로 CI fail; conftest fail-loud. |

## 9. Rollback Strategy
- 각 Phase는 독립 PR·독립 롤백. 코드 변경은 파일 단위 revert; 마이그레이션(0012·0002_okf_rls)은 forward-only지만 nullable/additive라 앱 코드 revert로 무력화 가능.
- F-D 배선(Phase 4~7) 롤백 시 `_default_graph_driver`를 `build_ooda_graph`(placeholder)로 환원하면 즉시 이전 동작 복귀(하위호환 유지가 전제 — `build_ooda_graph` 미삭제).
- Phase 9는 전적으로 additive(테스트+가드+RLS) — 개별 revert 안전.

## 10. Progress Tracking
> 정본 상태는 각 Phase Status 줄. Phase 4~7(F-D 실배선 시퀀스) Complete = **Agent Kernel GREEN**.
- Phase 3: Complete(커널 fail-closed) · Phase 4: Complete(F-D-2) · Phase 5: Complete(F-D-1)
- Phase 6: Complete(F-D-3) · **Phase 7: Complete(F-D-4 capstone — Agent Kernel GREEN)**
- **Phase 8: Complete(운영 표면 하드닝 — R7·otel·audit·F-A-embed·setup-once + env-parity 센서)**
- **Phase 9: Complete(§6 보안 동적검증 — 9A 드라이버·9B OKF(KP RLS 포함)·9C 동시성·sec-reaudit)**
- **F-J evidence closeout ✅ (2026-07-17)**: `test/integration/test_okf_age_adapter.py::test_upsert_is_atomic_across_age_and_pgvector` — 차원불일치 embedder로 pgvector INSERT를 실패시키고 (1) 신규 개념 AGE 고아 vertex 0(superuser 직접 cypher count), (2) 기존 개념 속성 부분 갱신 0(이전 값 유지)을 실 kp-db에서 증명. PLAN_38 잔여 항목 0.

## 11. Notes & Learnings
- (착수 시 기록) F-D durability 단일화(AD-1) 실제 검증 결과, checkpointer 직렬화 제약, KP RLS WITH CHECK와 corpus 쓰기 상호작용 등.
- 정본 상태는 `PLAN_00 §1.1` Active Plan Registry(여기 고정카운트 미기입). 본 문서 착수 시 §1.1에 PLAN_38 행 등록.

---

## 부록 A. 작업↔감사 finding 매핑 (26 카드)
| Phase | 카드 | 감사 finding | severity | est(h) |
|---|---|---|---|---|
| 1 | docs-plan01 | docs-plan01(부분) | LOW | 0.5 |
| 1 | audit-fix | F-B 인용오류/infra-mod-okf-12 | LOW | 0.25 |
| 1 | pg-reachable | infra-mod-okf-12 | LOW | 0.5 |
| 1 | ingest-identity | infra-mod-okf-10 | LOW | 1 |
| 2 | F-K | F-K | MED | 1.5 |
| 2 | domain-4 | domain-4 | MED | 1 |
| 2 | domain-3 | domain-3 | HIGH | 2 |
| 2 | F-I | F-I | MED | 2-3 |
| 2 | F-J | F-J | MED | 2 |
| 3 | app-3 | application-3 | HIGH | 2-3 |
| 4 | F-D-2 | F-D(기질) | HIGH | 6-7 |
| 5 | F-D-1 | F-D(브레인) | HIGH | 5-6 |
| 6 | R10 | R10 | HIGH | 8 |
| 6 | F-D-3 | F-D(그래프) | HIGH | 5-6 |
| 7 | F-D-4 | F-D(capstone) | HIGH | 4-5 |
| 8 | R7 | R7/infra-...-9 | MED | 3-4 |
| 8 | otel-flush | infra-...-6 | MED | 3 |
| 8 | audit-persist | infra-...-8 | MED | 2-3 |
| 8 | F-A-embed | F-A(임베딩 부분) | MED | 3-4 |
| 8 | setup-once | docs-core-9 등 | MED | 2 |
| 9A | sec-vision | §6 #3 driver-vision | HIGH | 6-8 |
| 9A | sec-upload | §6 #3(잔여) | MED | 2-3 |
| 9A | sec-notify | §6 #3 driver-notify | MED | 3-4 |
| 9B | sec-okf-rls | §6 #4 rls-sql-3 | HIGH | 6-9 |
| 9B | sec-okf-corpus | §6 #4 sec-tests-fidelity-1 | HIGH | 4-6 |
| 9B | sec-okf-cypher | §6 #4 age-cypher | MED | 3-4 |
| 9C | dyn-e2e | §6 #5 | LOW | 0.5-1 |
| 9C | dyn-concurrency | §6 #8 | HIGH | 6-8 |
| 9C | sec-reaudit | §6 #2 | MED | 3 |

**합계 ≈ 96 dev-hour(29 작업).** Phase 6은 F-D-3+R10+INV-1~6 통합 슬라이스(13-15h). 제외(PLAN_34 위임): PostgresSaver 커넥션 풀·직결 분리, app role Secret Manager(infra-state-10 평문비번은 LOCAL 경고주석까지만), gitleaks CI. 상세 제외·위임은 §0.1 ledger.
