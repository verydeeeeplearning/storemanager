# 구현 계획 — PLAN_28 AgentOps Control-Plane-Ready Kernel

**Phase 1 contract overlay · Phase 2 control-plane compatibility**

| 항목 | 내용 |
|---|---|
| 문서 | AgentOps Control-Plane-Ready Kernel 계획 |
| 상태 | Accepted Overlay / Active readiness GREEN |
| 작성일 | 2026-06-18 |
| 근거 | ralplan consensus `.omx/plans/ralplan-agentops-control-plane-ready-kernel-20260618T152427Z.md` |
| 상위 | [PLAN_00_index.md](./PLAN_00_index.md) |
| 위임 | runtime mechanics는 [PLAN_27](./PLAN_27_agent_runtime_orchestration_contract.md), privacy/readiness substance는 [PLAN_06](./PLAN_06_crosscutting.md), LangSmith/OTel sink operations는 [PLAN_29](./PLAN_29_langsmith_observability_contract.md), eval/promotion thresholds는 [PLAN_11](./PLAN_11_eval_promotion.md), test marker semantics는 루트 [TESTING.md](../../TESTING.md) |

---

## 0. Goal

Phase 1은 full AgentOps control plane을 구현하지 않는다. 대신 Phase 2의 policy editor, registry UI/API, quota dashboard, canary controller가 **기존 kernel 계약을 교체하지 않고** 붙을 수 있도록 runtime identity, policy/version snapshots, budgets, readiness, eval/promotion, OKF/RAG admission facts를 타입과 문서 계약으로 고정한다.

Scope rule:
- Phase 1 builds a **control-plane-ready kernel**.
- Phase 1 does not build full AgentOps UI/API, quota dashboard, canary controller, tenant policy editor, registry management UI, or connector credential UI.
- Phase 2 may manage the Phase 1 static registries through UI/API without changing the ports.

## 1. Authority Boundary

PLAN_28 is a thin compatibility overlay, not a replacement SSOT for runtime, privacy, eval, or test operations.

| Area | PLAN_28 owns | Delegated authority |
|---|---|---|
| Control-plane compatibility | Phase 1 static registry vocabulary and Phase 2 management-surface mapping | PLAN_25 owns Phase 1 schedule and staffing |
| Runtime replayability | Required cross-boundary snapshot refs and registry version facts | PLAN_27 owns run state machine, leases, HITL resume, outbox, approval, model/tool gateways, subagent lifecycle |
| Readiness manifest shape | Manifest schema and required W12 evidence categories | TESTING owns pytest marker semantics; PLAN_06 owns quality/SLO/privacy/trace readiness content |
| Policy/version propagation | Required `PolicySnapshotRef` contract across async/job/eval/model/tool surfaces | `ports.py` and PLAN_27 own concrete port/dataclass definitions |
| Privacy/data classification | Canonical path reference and control-plane compatibility requirement | PLAN_06 owns matrix contents; ModelGateway/PrivacyPolicy ports own enforcement |
| Observability sink contract | Manifest integration point for LangSmith/OTel evidence | PLAN_29 owns sink routing, exporter boundary, payload preview suppression, purge/off behavior, and observability-specific manifest entries |
| Eval/promotion compatibility | Required immutable evaluator, holdout, judge, and promotion refs | PLAN_11 owns thresholds, calibration, canary, rollback, and approval rules |
| OKF/RAG metadata vocabulary | Registry-compatible vocabulary names and drift guard | Product plan/SPEC/ports own actual context admission behavior |

Conflict rule:
- If PLAN_28 conflicts with PLAN_27 runtime mechanics, PLAN_27 wins.
- If PLAN_28 conflicts with PLAN_06 privacy/readiness substance, PLAN_06 wins.
- If PLAN_28 conflicts with PLAN_29 LangSmith/OTel sink operations, PLAN_29 wins for sink-specific behavior but not manifest schema.
- If PLAN_28 conflicts with TESTING marker or command semantics, TESTING wins.
- PLAN_00 records which plan is active and where conflicts are resolved.

## 2. Phase 1 Static Registries

Phase 1 may implement these as checked-in YAML/JSON, seed DB rows, or constant-backed providers. The public contract must be versioned and replayable.

| Registry | Phase 1 contract | Phase 2 control-plane surface |
|---|---|---|
| `PolicyRegistry` | `PolicyProviderPort.snapshot_for(identity)` returns immutable `PolicySnapshot` and `PolicySnapshotRef` | tenant policy editor / policy version publish |
| `VersionRegistry` | known-good `graph_version`, `prompt_version`, `agent_version`, `tool_registry_version`, `model_policy_version`, `okf_commit_sha`, `ruleset_version` | rollout, rollback, canary, version audit (2026-10-08 PLAN_70 개정: 코드에 없는 계획용 이름입니다. 롤백과 canary 판정은 `VersionBundle`을 입력으로 씁니다) |
| `ToolRegistry` | tool id, risk tier, sanitizer policy, output schema, rate limit, approval threshold | tool enablement and risk review UI |
| `ModelPolicyRegistry` | model/provider allowlist, data-class routing, redaction/retention refs, eval sampling policy | model routing and privacy policy management |
| `BudgetPolicyRegistry` | max steps, tokens, cost, wall-clock, per-tool timeout, child budget slices | quota dashboard and budget override approval |
| `ReadinessManifest` | W12 release evidence membership and marker collection contract | release readiness dashboard |
| `EvalRubricRegistry` | evaluator version, holdout dataset ref, judge calibration report, promotion proposal schema | eval dashboard, promotion review, canary rollback |

## 3. Required Snapshot Contracts

`PolicySnapshotRef` is the cross-boundary replay contract. Runtime ports/tests define the concrete dataclass, but every async/model/tool/eval/job surface must carry these facts or a source-bearing RED stub explaining why it is Phase 2.

Required fields:
- `tenant_id`
- `snapshot_hash`
- `policy_version`
- `tool_registry_version`
- `model_policy_version`
- `tool_policy_version`
- `budget_policy_version`
- `approval_policy_version`
- `data_classification_policy_ref`
- `redaction_policy_ref`
- `trace_policy_ref`

Required carriers:
- model calls
- tool calls
- outbox rows
- `SideEffectJob`
- `ReviewJob`
- eval samples
- cron/review jobs
- async dispatch envelopes
- promotion/rollback proposals

> **2026-10-07 PLAN_70 개정.** 위 carrier 목록의 `ReviewJob` 데이터클래스는 `src/` 에서 만드는 곳이 없어 삭제했다(`src/domain/interfaces/ports/eval_automation.py`). `SideEffectJob` 은 그대로 `policy_snapshot_ref` 를 운반한다.

Acceptance:
- `rg -n "RunTransition|VersionSnapshot|PolicySnapshotRef" src docs test` finds all three in ports, tests, SPEC/PLAN.
- Contract tests assert async/job/eval/model/tool surfaces use `policy_snapshot_ref: PolicySnapshotRef`, not only `policy_version`, unless explicitly deferred with a source-bearing RED stub.

> **2026-10-07 PLAN_70 개정.** 위 acceptance 와 아래 검증 명령 블록의 `rg -n "RunTransition|VersionSnapshot|PolicySnapshotRef..."` 명령은 더 이상 `RunTransition` 을 `ports` 에서 찾지 못한다. `RunTransition` 은 `src/` 호출처가 없어 PLAN_70 Phase 2에서 삭제했다(상태 전이는 `run_state_store.py` 의 `compare_and_set` 이 한다). 이 문장은 삭제 전 계약의 기록이다.

> **2026-10-08 PLAN_70 개정.** 위 acceptance와 아래 검증 명령 블록이 찾는 `VersionSnapshot`은 `src`와 `test` 어디에도 정의된 적이 없습니다. PLAN_31을 흡수할 때 이름만 들어왔습니다. 같은 개념의 실제 타입은 `VersionBundle`(`src/domain/entities/phase2_foundations.py`)이며, 포트가 아니라 엔티티입니다. 롤백과 canary 판정(`src/application/use_cases/phase2_foundations.py`)이 이 타입을 씁니다. 따라서 이 acceptance는 'RunTransition, VersionSnapshot, PolicySnapshotRef가 모두 ports에 있다'가 아니라 'PolicySnapshotRef는 `ports/policy.py`에, VersionBundle은 `domain/entities`에 있다'로 읽습니다. 검증 명령의 줄 자체는 지우지 않았습니다.

> **✅ PLAN_31 반영 — PolicySnapshotRef 적용 완료 [PLAN_31 T0-2]:**
> §3(PLAN_27 §4.5)에서 정의한 `PolicySnapshotRef`(11필드 frozen dataclass)가 **2026-06-19** `ports.py`에 신규 추가되었고, `SideEffectJob`·`ReviewJob`에 `policy_snapshot_ref: PolicySnapshotRef` 필드가 반영 완료되었다(`policy_version: str`은 denormalized index로 병행 유지). `test/unit/domain/test_runtime_contracts.py`에서 exact-field 검증이 GREEN 상태다.

## 4. Readiness Manifest Contract

Readiness is not a prose claim. `pytest -m readiness` must select or enforce the W12 release evidence set.

Materialized baseline (2026-06-25): `test/readiness/readiness_manifest.json` and `test/readiness/test_readiness_manifest.py` enforce schema, required entries, readiness marker membership, and release-claim blocking flags. This is an inventory seam only; entries still marked `awaiting_impl` remain release-blocking.

Manifest schema:
- `test_id`
- `marker`
- `source_plan`
- `w12_requirement`
- `owner`
- `active_now`
- `blocking`
- `command`
- `implementation_state`
- `awaiting_impl_source`
- `collected_by_readiness`
- `last_result`
- `release_claim_allowed`

Required initial entries:
- `test/readiness/test_readiness_gate.py::test_production_readiness_gate`
- `test/readiness/test_runbooks_minimal.py::test_security_incident_and_dependency_failure_runbooks_exist`
- at least one active quality gate test from `test/integration/test_quality_readiness.py` (PLAN_70 Phase 3 D-14: 그 파일은 지웠고 `test/unit/phase2/test_foundations.py::test_quality_regressions_block_promotion_before_any_threshold` 가 이어받음)
- at least one active SLO/cost test from `test/unit/observability/`
- at least one active trace/redaction test from `test/security/test_trace_redaction.py` or `test/integration/test_agent_trace_spans.py`
- `test/security/test_model_gateway_privacy.py` membership as active or source-bearing RED
- `test/security/test_tool_gateway_policy.py` membership as active or source-bearing RED
- PLAN_29 observability entries: `trace_schema`, `trace_redaction`, `metric_dimensions`, `cost_budget`, `slo_readiness`, `eval_sampling_retention`, `agent_trace_spans`, `model_gateway_privacy`, `connector_credentials_no_trace`, `tenant_trace_isolation`
- PLAN_34 deployment-readiness entries: `health_liveness_no_dependency`, `readiness_reflects_dependencies`, `graceful_drain_no_inflight_loss`, `tick_idempotent_claim`, `checkpoint_schema_rollback_compatible`, `secret_not_baked_in_image`, `service_role_path_isolated`. `source_plan=PLAN_34`. 2026-06-25 기준 local contract tests are collected/passing/release-claim allowed; real Cloud Run/Scheduler/Supabase rollout still requires operational sign-off([PLAN_34 §6·§7]).

Release claim rule:
- `pytest -m readiness` exit 0 is insufficient if selected tests are skipped or `awaiting_impl`.
- A blocking W12 entry is releasable only when it is collected by readiness, non-`awaiting_impl`, non-skipped, passing, and `release_claim_allowed=true`.
- Any blocking PLAN_29 entry still `awaiting_impl` must set `release_claim_allowed=false`.

Acceptance:
- `pytest --collect-only -q -m readiness` includes quality, SLO, trace/privacy, ModelGateway, ToolPolicyGateway, runbook, and PLAN_29 observability evidence.
- `pytest -m "readiness and not awaiting_impl"` includes the active W12 evidence set and passes with zero skips before release readiness can be claimed.
- A manifest self-check fails if a W12-required test is absent.

## 5. Data Classification Path

The canonical matrix path is:

```text
docs/specs/data-classification.md
```

PLAN_06 owns the matrix contents. PLAN_28 only requires the path to be version-addressable from `PolicySnapshotRef.data_classification_policy_ref` and from ModelGateway privacy decisions. PLAN_29 must use this path for LangSmith/OTel `retention_class`, `redaction_policy_ref`, and `trace_policy_ref` vocabulary.

## 6. Eval/Promotion Compatibility

PLAN_11 owns thresholds and workflows, but the Phase 1 kernel must record immutable refs so Phase 2 can automate canary/promotion without replay drift.

Required contract names:
- `EvalBacktestRun`
- `EvaluatorVersion`
- `HoldoutDatasetRef`
- `JudgeCalibrationReport`
- `PromotionProposal`
- `RollbackTarget`

> **PLAN_31 반영 — EvalRubricRegistry materialize 요건 [PLAN_31 T8-F8]:** ✅ **2026-06-19 완료(조기)**
> `EvalRubricRegistry`(§2 등재)를 포함한 위 6개 계약(`EvalBacktestRun`·`EvaluatorVersion`·`HoldoutDatasetRef`·`JudgeCalibrationReport`·`PromotionProposal`·`EvalRubricRegistry`)이 ~~PLAN_11 착수 시점에~~ **Sprint 0(PLAN_31 §8.1)에서 앞당겨** `ports.py`에 frozen dataclass로 materialize 완료. 필드 SSOT는 PLAN_11 §8 [T8-F8]. 계약 표면은 `test_eval_contracts_match_plan_11_section_8`로 검증(GREEN, non-awaiting); 동작/threshold 테스트는 PLAN_11 본착수까지 `awaiting_impl` 유지. `RollbackTarget`은 runtime replayability 계약이므로 PLAN_27 Task 6~7과 함께 관리(이 묶음 제외).

> **2026-10-07 PLAN_70 개정.** 위 6개 계약 중 `EvaluatorVersion`, `JudgeCalibrationReport`, `EvalRubricRegistry`는 `src/` 소비자가 없어 `ports`에서 삭제했다. `EvalBacktestRun`, `HoldoutDatasetRef`, `PromotionProposal`은 Langfuse 평가 어댑터(`src/infrastructure/evaluation/`)와 평가 계약 규약(`docs/agents/langchain-ecosystem.md`)이 가리키므로 남긴다. `test_eval_contracts_match_plan_11_section_8`은 남은 3종만 확인한다. `EvalBacktestRun.evaluator_version`은 이제 타입 참조가 아니라 평가자 버전 id 문자열이다.

Required facts:
- evaluator version
- holdout dataset SHA/ref
- human-labeled calibration set ref
- judge disagreement threshold
- baseline window
- known-good version refs
- original run `RuntimeIdentity` and `PolicySnapshotRef`

## 7. OKF/RAG Metadata Vocabulary

The accepted vocabulary must be shared by product plan, SPEC, ports, and tests:
- trust: `official`, `curated`, `tenant_admin`, `user_upload`, `web_discovered`
- review: `approved`, `review_required`, `stale`, `rejected`
- sensitivity: `public`, `internal`, `confidential`, `restricted`
- injection policy: `allow`, `sanitize`, `quarantine`, `block`

`injection_policy` must become a typed enum/literal at the port boundary. Prompt text cannot change policy; only typed context admission can.

> **✅ PLAN_31 반영 — injection_policy typed Literal 적용 완료 [PLAN_31 T0-1]:**
> §7이 요구한 typed enum 전환이 **2026-06-19** `ports.py`에 `InjectionPolicy = Literal['allow','sanitize','quarantine','block']`로 적용 완료되었다. `OKFSearchResult.injection_policy` 필드가 이 타입을 사용하며, `test/unit/domain/test_runtime_contracts.py`에서 Literal-value 검증이 GREEN 상태다.

## 8. PLAN_25 Gate Split

PLAN_25 must distinguish three gates:

1. **Capability-start gate**: capability implementation may start only after PLAN_27 Tasks 0-5 are contract-green and PLAN_28 authority/readiness contract text is reflected.
2. **Agentic/async capability-start gate**: any capability path using subagents, VFS/memory promotion, async review/eval jobs, outbox dispatch, or budget sharing must additionally wait for PLAN_27 Tasks 6-7 contracts to be present in SPEC/PLAN/ports/tests.
3. **Release gate**: production release remains blocked until PLAN_27 Tasks 0-7 are green and the readiness manifest marks all blocking entries collected, non-`awaiting_impl`, non-skipped, passing, and `release_claim_allowed=true`.

## 9. Out of Scope

Phase 1 out of scope:
- policy editor UI/API
- quota dashboard
- automated canary controller
- registry management UI/API
- tenant self-service onboarding UI
- connector credential UI
- SSO/SCIM
- HPA/KEDA control loops

These are Phase 2 surfaces over Phase 1 typed registries.

## 10. Verification

```powershell
pytest -m "not awaiting_impl"
pytest --collect-only -q -m readiness
pytest test/unit/domain/test_runtime_contracts.py
pytest test/harness/test_harness_selfcheck.py
rg -n "RunTransition|VersionSnapshot|PolicySnapshotRef|SubagentRuntimeManifest|BudgetLedger|FailureEnvelope|ReadinessManifest|EvalBacktestRun|OKFPolicyMetadata|PLAN_29|ObservabilityEnvelope" src docs test
rg -n "pytestmark = \[pytest\.mark\.[^\]]*awaiting_impl\]" test
```

---

*내 가게 매니저 · PLAN_28 AgentOps Control-Plane-Ready Kernel · 2026-06-18*
