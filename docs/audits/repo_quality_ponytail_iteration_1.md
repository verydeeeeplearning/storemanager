# Repository Quality Audit - Ponytail Iteration 1

Date: 2026-06-28 KST
Scope: `src/`, `test/`, harness docs, CI workflows
Mode: read-only audit; no source changes

## Method

- Applied Ponytail skill: prefer delete, shrink, standard library, single canonical contract, and no speculative layers.
- Applied LangChain/LangGraph context: LangGraph graphs need durable checkpointers for interrupt/resume; resume re-runs nodes, so side effects must be idempotent and placed after approval gates.
- Used 5 subagents for independent exploration: architecture/ports, LangGraph runtime, model/tool security, tests/CI, and Ponytail simplification.
- Store OS playbook cards and local contract refs were opened before judging LangGraph/model/tool/runtime findings.

## High Priority Findings

### I1-H1. `/tick` queue transitions are not lease/version CAS-protected

Evidence:
- `src/infrastructure/runtime/tick.py` drives a claimed run, checkpoints, then calls `queue.complete`, `queue.park_waiting`, or `queue.release`.
- `src/infrastructure/kernel/run_queue.py` returns `ClaimedRun.run_version`, but `release`, `park_waiting`, and `complete` update by `run_id` only.

Impact:
- A stale worker can finish graph work after lease expiry and still complete/release/park a run that another worker has reclaimed. That can corrupt run state or duplicate side effects around LangGraph resume.

Smallest fix:
- Make `release`, `park_waiting`, and `complete` CAS on `lease_owner` and `run_version`.
- Return `bool` from those transitions.
- In `run_tick`, only checkpoint/mark terminal while the claimed lease is still owned, or put checkpoint + transition behind the same ownership check.

### I1-H2. The production `/tick` runner reuses one compiled graph/checkpointer

Evidence:
- `src/infrastructure/api/main.py` builds `tick_runner` once at app creation.
- `src/infrastructure/composition.py` builds `drive` once in `build_tick_runtime`.
- `_default_graph_driver` builds a checkpointer once and embeds it in the compiled graph.
- Existing concurrency tests prove separate checkpointer-per-thread behavior, not the singleton runner path.

Impact:
- If `/tick` is invoked concurrently in one process, the same compiled graph/checkpointer connection can be shared across requests. LangGraph checkpoint backends and psycopg connections should not be assumed safe for that path.

Smallest fix:
- Either guard `runner()` with a process-local lock, or build a fresh graph/checkpointer per tick and close the connection after use.

### I1-H3. OKF embeddings bypass the ModelGateway boundary

Evidence:
- `src/infrastructure/composition.py` wires `make_openai_embedder` directly into `AgeOKFAdapter`.
- `src/infrastructure/okf/embedding.py` calls OpenAI embeddings directly.
- `src/infrastructure/okf/age_adapter.py` sends concept/query text into that embedder.

Impact:
- Embedding calls can bypass `ModelGatewayPort` privacy decisions, provider allowlists, audit sink, and budget enforcement. This conflicts with the model gateway contract for model/embedding calls.

Smallest fix:
- Route embeddings through a gateway-backed path with `ModelRequest`, `PrivacyDecision`, budget, provider allowlist, and audit.
- Add a regression test proving OKF upsert/search cannot call an external model provider without a gateway decision.

### I1-H4. Notification and schedule confirmation paths bypass policy/outbox

Evidence:
- `src/application/use_cases/confirm_schedule.py` commits shifts and calls `notifier.send` directly.
- Direct notification sends also appear in `notify_missing.py`, `notify_deadline.py`, `notify_attendance.py`, and callback dispatch in `alert_loss.py`.

Impact:
- Notify is a side-effecting syscall boundary in Store OS contracts. Direct sends skip `ToolPolicyGateway`, approval/outbox staging, deterministic idempotency keys, and provider retry semantics.

Smallest fix:
- Split message construction from dispatch.
- Return notification intents and route all dispatch through one `notify_send` tool policy/outbox path.
- If an in-app sync notification remains allowed, still call `ToolPolicyGateway.authorize` and `record_result`.

## Medium Priority Findings

### I1-M1. Real model usage is not debited into the hard runtime budget

Evidence:
- `src/infrastructure/model/gateway.py` calls the provider first and only checks soft-cap warnings afterward.
- `src/application/capability_tick.py` calls the model gateway but does not convert `ModelResult.usage` into a `BudgetUsage` boundary.
- `src/application/kernel.py` enforces `PlannedStep.cost`, not real provider usage.

Impact:
- Budget evidence exists, but the live capability path can spend model tokens without that usage becoming a hard stop before later tool intent/action.

Smallest fix:
- Convert `ModelResult.usage` into `BudgetUsage` immediately after model calls.
- Block downstream tool intent/act when caps are exceeded.
- Add a test where over-budget model usage prevents authorization or act.

### I1-M2. Graph task errors can persist raw exception strings

Evidence:
- `src/infrastructure/runtime/graph_driver.py` returns `str(error)` from `_snapshot_task_error`.
- That string becomes `DriveOutcome.payload_ref`.
- `src/infrastructure/kernel/run_state_store.py` stores `payload_ref` in `graph_checkpoints`.

Impact:
- Secret-looking exception messages can be written into durable checkpoint state.

Smallest fix:
- Store an opaque error ref such as `error:{hash}` or error class only.
- Send redacted details through trace/log sinks.
- Add a regression with an exception message containing an API-key-like string.

### I1-M3. Attendance submit has partial-write/idempotency risk

Evidence:
- `src/application/use_cases/record_attendance.py` inserts `work_sessions`, then inserts `attendance_records`.
- IDs are random UUIDs.
- `src/infrastructure/persistence/migrations/0007_peo02.sql` gives `attendance_records` a unique tenant/staff/date key, but `work_sessions` has no unique tenant/session key.

Impact:
- A crash or retry between the two writes can leave orphan/duplicate work sessions.

Smallest fix:
- Add `UNIQUE (tenant_id, session_id)` where session ID is present and use upsert, or make both writes one atomic repository operation with deterministic idempotency.

### I1-M4. Checkpointer readiness proves class shape, not schema readiness

Evidence:
- `src/infrastructure/composition.py::_checkpointer_ready` returns healthy when `build_graph_checkpointer(..., require_durable=True)` returns a non-`InMemorySaver`.
- It does not verify LangGraph checkpoint tables exist.
- `src/infrastructure/runtime/checkpointer.py` intentionally skips `setup()` unless explicitly requested.

Impact:
- `/readyz` can report checkpointer-ready even if the deployment step forgot checkpoint table setup.

Smallest fix:
- In `_checkpointer_ready`, verify expected LangGraph checkpoint tables with `to_regclass` or a minimal checkpoint query before returning healthy.

## Ponytail Shrink Findings

### I1-S1. Duplicate runtime contracts in `ports.py`, `kernel.py`, and `graph_driver.py`

Evidence:
- `ToolDecisionKind` exists in `src/domain/interfaces/ports.py`.
- Equivalent string sets `_INTERRUPT_KINDS` and `_SYNC_KINDS` live in `src/application/kernel.py`.
- `src/infrastructure/runtime/graph_driver.py` imports those private sets.

Smallest fix:
- Derive sync/interrupt classification from the enum or a single domain helper.

### I1-S2. Dead or duplicate domain port shapes

Evidence:
- `Checkpointer` protocol in `ports.py` does not match the live `RunStore.checkpoint`/`PostgresRunStateStore.checkpoint` contract.
- `OKFConcept = Any`, `LaborerHandoff = Any`, `RenderedResultStore` `Any`, and duplicate `Diff` aliases weaken contracts.
- `Clock` and `IdGen` ports exist while call sites use stdlib directly.

Smallest fix:
- Delete unused ports, or make one canonical port and one concrete DTO per active seam.
- Keep stdlib time/UUID until deterministic injection is actually required.

### I1-S3. Legacy/test-only modules are candidates for deletion after confirming ownership

Candidates from Ponytail scan:
- `src/application/kernel.py` / `progress.py` legacy wrapper, once `CapabilityTickService` calls the model gateway directly and graph runtime owns HITL.
- File-backed OKF adapter stack if AGE is the only live adapter.
- Runtime-package deployment simulators that are only CI/test models.
- `runtime_checkable` decorators used only for test assertions.

Decision:
- Do not delete in this audit. These are shrink opportunities for a follow-up PR with targeted tests.

## Test and CI Findings

### I1-C1. Live adapter CI omits several env-gated live tests

Evidence:
- `.github/workflows/live-adapter-checks.yml` runs LangSmith, Supabase storage, and corpus ingest checks.
- It does not run env-gated Bizinfo, DataGoKR, or law ingest live tests.

Smallest fix:
- Add those live checks to the scheduled workflow, or document a separate live gate if intentionally split.

### I1-C2. Web E2E CI claim is stronger than the active gate

Evidence:
- `AGENTS.md` says PRs run web E2E.
- `.github/workflows/e2e.yml` currently runs only `e2e/selftest`; full E2E is commented because the app is not implemented.

Smallest fix:
- Either update the docs to say selftest-only until web exists, or activate full web E2E when the Next.js surface lands.

### I1-C3. `TESTING.md` readiness count is stale

Evidence:
- `TESTING.md` states `pytest -m readiness` collects 28 readiness tests.
- Subagent verification collected 31 tests: 27 release entries plus 4 manifest/meta readiness tests.

Smallest fix:
- Avoid hard-coded counts, or update the number during the next docs hygiene pass.

## Already Verified as Healthy in This Pass

- No generic LangGraph "interrupt without checkpointer/thread_id" issue was found.
- Graph driver uses scoped `thread_id` and `Command(resume=...)`.
- Capability gate node itself is side-effect free.
- Reviewed `PostgresStateRepository`/`GucTenantScope` paths looked scoped and fail-closed.
- Outbox idempotency has tenant-scoped uniqueness in `0003_durable.sql`.

## Verification Evidence

Subagent test run reported:

- `pytest -q test/harness` passed.
- `pytest -q -m readiness --junitxml=.pytest-readiness-review.xml` passed.
- `python scripts/check_readiness_manifest.py --junit .pytest-readiness-review.xml` passed.
- `pytest -q -m security -rs` passed.
- `pytest -q -m "not awaiting_impl" -rs` passed.
- `pytest -m awaiting_impl --collect-only` collected zero tests and exited nonzero only because no tests were selected.

## Iteration 2 Focus

1. Confirm whether I1-H1 and I1-H2 are already intentionally deferred under PLAN_34, or active runtime bugs.
2. Deepen policy/outbox bypass search for all side-effecting ports, not just notifications.
3. Check whether budget hard-stop is already handled elsewhere and only missing in the capability graph path.
4. Separate shrink candidates into safe-now, needs-test-migration, and defer categories.
