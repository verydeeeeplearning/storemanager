# Repository Quality Audit - Ponytail Iteration 3

Date: 2026-06-28 KST
Scope: final consolidation and verification
Mode: read-only audit plus markdown reports

## Final Ranking

### 1. CAS-protect `/tick` queue transitions

Why first:
- It is an active runtime correctness bug.
- The fix is small and local: `PostgresRunQueue` plus `run_tick`.
- It protects all capability graph execution and HITL resume paths.

Patch shape:
- Add `worker_id` and `run_version` to `release`, `park_waiting`, and `complete`.
- Return `bool` from each transition.
- Have `run_tick` skip state mutation if ownership was lost.

Tests:
- stale worker cannot `complete` after reclaim;
- stale worker cannot `release` after reclaim;
- stale worker cannot `park_waiting` after reclaim.

### 2. Make checkpointer readiness prove schema/query readiness

Why second:
- It is active and small.
- It prevents false-green deployment health.
- It aligns with PLAN_34 readiness language.

Patch shape:
- In `_checkpointer_ready`, after building the durable saver, verify checkpoint tables or perform a minimal checkpoint query.
- Keep `setup()` gated; readiness should verify setup happened, not run setup implicitly.

Test:
- durable saver exists but checkpoint schema is absent -> readiness returns false.

### 3. Debit real model usage before tool authorization

Why third:
- `max_turns`/step budget is enforced, but real model token/cost is not hard-stopped in the active capability path.
- This is the highest leverage ModelGateway fix after privacy routing.

Patch shape:
- Convert `ModelResult.usage` to `BudgetUsage`.
- Re-run `evaluate_budget` immediately after the model call.
- Stop before `ToolPolicyGateway.authorize` when token/cost caps are exhausted.

Test:
- fake gateway returns usage over cap -> no tool authorization and termination reason is `budget_exhausted`.

### 4. Route notify dispatch through policy/outbox

Why fourth:
- It closes a real side-effect boundary.
- It also prepares Kakao/POS-style external dispatches to use one path.

Patch shape:
- Use cases return notification intents.
- One `notify_send` path performs `ToolPolicyGateway` decision and outbox enqueue/dispatch.
- Direct app/magiclink sends only remain if explicitly classified as sync-safe and still audited.

Tests:
- `confirm_schedule` enqueues notify intent instead of calling `NotifyPort.send` directly.
- missing/deadline/attendance notify paths use the same dispatcher boundary.

### 5. Put OKF embeddings behind the model gateway boundary

Why fifth:
- It is a clear contract breach for embedding/model egress.
- It is less likely than `/tick` CAS to corrupt state, but it affects privacy, provider allowlist, audit, and budget.

Patch shape:
- Add a gateway-owned embedding path, or extend `ModelGatewayPort` deliberately.
- Ensure `PrivacyDecision`, budget, provider allowlist, and audit sink apply to embeddings.

Test:
- OKF upsert/search cannot call the embedding provider unless the gateway decision was made.

## Secondary Backlog

- Make `record_attendance` idempotent and atomic around `work_sessions` + `attendance_records`.
- Add payslip idempotency per staff/month in LAB-01.
- Redact or hash graph task errors before persisting `payload_ref`.
- Remove duplicate `ToolDecisionKind` string sets by deriving from the enum.
- Narrow `Any` contracts in `OKFConcept`, `LaborerHandoff`, `RenderedResultStore`, and `Diff`.
- Keep PLAN-owned simulator/evidence modules until their readiness tests are retired or replaced.

## Ponytail Shrink Order

Safe or nearly safe:
- Derive `_INTERRUPT_KINDS` and `_SYNC_KINDS` from `ToolDecisionKind`.
- Remove selected `@runtime_checkable` decorators not used by docs/tests.

Needs migration:
- File-backed OKF stack, if obsolete tests move to AGE/Postgres.
- Sample OODA/HITL graphs, if tests move fixtures out of production runtime module.
- `KernelOrchestrator`, only after `CapabilityTickService` no longer imports its constants/loop helpers.

Do not cut yet:
- Observability cost/metric/SLO evidence builders.
- Deployment readiness simulators.
- `Checkpointer`, `Clock`, and `IdGen` ports while active plans/tests still require them.

## Verification

Created report files:
- `docs/audits/repo_quality_ponytail_iteration_1.md` — 삭제됨(2026-08-07 레포 정리, 본 문서에 통합). git 히스토리에서 복구 가능.
- `docs/audits/repo_quality_ponytail_iteration_2.md` — 삭제됨(2026-08-07 레포 정리, 본 문서에 통합). git 히스토리에서 복구 가능.
- `docs/audits/repo_quality_ponytail_iteration_3.md`

Created Ralph context snapshot:
- `.omx/context/repo-quality-ponytail-3pass-20260627T162410Z.md`

Commands run in final verification:
- `git status --short -- docs/audits/repo_quality_ponytail_iteration_1.md docs/audits/repo_quality_ponytail_iteration_2.md .pytest-readiness-review.xml .github/workflows/live-adapter-checks.yml TESTING.md`
- `Get-Item` for the report files and Ralph context snapshot
- `rg` over the report headings
- `pytest -q -m readiness --collect-only`

Readiness collection:
- `pytest -q -m readiness --collect-only` listed 31 readiness tests.
- This confirms the `TESTING.md` hard-coded count of 28 is stale.

Relevant git state observed:
- New audit reports are untracked.
- `.github/workflows/live-adapter-checks.yml` is untracked, so it is not a current CI gate.
- `.pytest-readiness-review.xml` exists from the subagent verification run.
- `TESTING.md` was already modified in the worktree; this audit did not edit it.

## Completion Notes

- No source code was changed by this audit.
- No user changes were reverted.
- Subagent findings were consolidated rather than copied wholesale; Iteration 2 lowered or deferred several Iteration 1 items.
- The next implementation PR should start with `/tick` queue CAS because it is the smallest high-impact active runtime fix.
