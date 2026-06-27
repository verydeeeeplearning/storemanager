# Repository Quality Audit - Ponytail Iteration 2

Date: 2026-06-28 KST
Scope: targeted validation of Iteration 1 findings
Mode: read-only audit; no source changes

## What Changed Since Iteration 1

Iteration 2 did not simply add more issues. It reclassified the Iteration 1 list:

- Active runtime bugs: stale queue mutation, checkpointer readiness schema proof, gateway-bypassing embeddings, notify/outbox bypass, real model usage not debited.
- Deferred risks: singleton graph/checkpointer reuse is real, but already appears delegated to PLAN_34 connection/pool work.
- Docs/test hygiene: readiness count stale; live adapter workflow is untracked, so it is not yet an active CI gate.
- Ponytail shrink: only small cuts are safe now; larger deletion candidates need plan/test migration first.

## Confirmed Active Bugs

### I2-H1. Stale workers can mutate queue state after lease loss

Classification: active bug.

Evidence:
- `ClaimedRun` carries `run_version`, but `run_tick` drops it after claim.
- `release`, `park_waiting`, and `complete` update `graph_runs` by `run_id` only.
- Current tests cover disjoint claim and expired lease reclaim, but not stale finalization after reclaim.

Why it matters:
- The repo already treats worker-owned transitions as a runtime contract. Without CAS on final queue mutations, the old worker can clear or overwrite the new worker's lease/state.

Smallest locking test:
- `test_stale_worker_cannot_complete_after_reclaim`: claim with `w1`, expire lease, reclaim with `w2`, then have stale `w1` call `complete`; status and `w2` lease must remain intact.

Smallest fix:
- Change queue mutations to require `lease_owner` and `run_version`.
- Return `bool`.
- Have `run_tick` treat `False` as stale ownership and skip terminal bookkeeping.

### I2-H2. Checkpointer readiness does not prove checkpoint schema readiness

Classification: active bug.

Evidence:
- PLAN_34 requires readiness to prove the checkpointer is queryable.
- `_checkpointer_ready` currently builds a durable saver and checks only that the class is not `InMemorySaver`.
- `checkpointer.py` intentionally skips `setup()` unless deployment opts in.

Why it matters:
- A deployment can forget the checkpoint setup step and still pass readiness, then fail at first persisted interrupt/resume.

Smallest locking test:
- `test_checkpointer_ready_requires_checkpoint_tables`: simulate a non-`InMemorySaver` durable saver while checkpoint table lookup fails; `_checkpointer_ready` must return `False`.

Smallest fix:
- Probe expected LangGraph checkpoint tables or run a minimal checkpoint query before returning ready.

### I2-H3. OKF embeddings bypass `ModelGatewayPort`

Classification: active boundary bug.

Evidence:
- Composition wires `make_openai_embedder` directly into the AGE OKF adapter.
- Embedding code directly calls OpenAI and returns a measured vector/usage.
- The path sends concept/query text into the provider without gateway privacy decision or provider allowlist.

Smallest locking test:
- OKF upsert/search with a fake provider must assert a `ModelGatewayPort` decision/audit happened before external embedding call.

Smallest fix:
- Put embeddings behind the model gateway boundary, or add a gateway-owned embedding method if the port contract is intentionally expanded.

### I2-H4. Real notify dispatch bypasses policy/outbox

Classification: active side-effect boundary bug.

Confirmed real external-dispatch paths:
- `confirm_schedule` commits shifts, sends app notifications, and writes audit directly.
- `notify_missing`, `notify_deadline`, and `notify_attendance` call `NotifyPort.send` directly.
- `InAppNotifyDriver` blocks unsupported `kakao`/`sms`, but still directly calls the injected delivery function for `app`/`magiclink`.

Lower-risk related paths:
- Many `StateRepository.insert` use cases are production state commits, not external sends. They should be wrapped when exposed as agent tools, but they are normal app CRUD/ingest paths otherwise.
- Callback seams such as grader/eval/improvement hooks are currently test/in-memory oriented; they become risky only if wired to real external adapters without gateway/outbox.

Smallest fix:
- Return notification intents from use cases.
- Route delivery through one `notify_send` policy/outbox path.
- Keep direct state CRUD separate from external dispatch, unless surfaced as an agent tool.

### I2-H5. Real model token/cost usage is not a hard stop in the active capability path

Classification: active enforcement gap.

Evidence:
- Hard-stop logic exists in `evaluate_budget` for accumulated `BudgetUsage`.
- `CapabilityTickService.decide` calls `model_gateway.complete`, but returns `PlannedStep(kind="model_turn")` without token/cost usage.
- `StaticModelGateway` warns on soft cap after provider execution, but does not debit or stop the active loop.
- Observability cost evidence is post-facto, not enforcement.

What is already enforced:
- `max_turns` and step budget are enforced.
- Tests prove `max_turns=1` blocks authorization.

What is missing:
- Actual `ModelResult.usage["input_tokens"]`, `output_tokens`, and `estimated_cost_krw` are not converted into `BudgetUsage`.

Smallest fix:
- Convert `ModelResult.usage` to `BudgetUsage` immediately after the model call.
- Re-run `evaluate_budget` before authorizing a tool intent.
- Add a test where a high-usage model result blocks `ToolPolicyGateway.authorize`.

## Deferred or Lowered Findings

### I2-D1. Singleton compiled graph/checkpointer reuse is a PLAN_34 risk, not the next active bug

Classification: deferred risk.

Evidence:
- Current production runtime builds one `drive` closure in `build_tick_runtime`.
- PLAN_38 explicitly delegates PostgresSaver connection/pool/direct split to PLAN_34.
- Existing tests show per-connection safety, not singleton runner safety.

Recommendation:
- Track as PLAN_34 hardening.
- Add an `xfail` or documented test for concurrent runner calls until PLAN_34 resolves it.

### I2-D2. Live adapter workflow is untracked, so it is not yet an active CI gate

Classification: not current CI, but pending workflow gap if added.

Evidence:
- `.github/workflows/live-adapter-checks.yml` is untracked in the current worktree.
- If added, it currently runs only LangSmith, Supabase storage, and corpus ingest checks, omitting other env-gated live tests.

Recommendation:
- Do not count it as current CI coverage.
- If the file is promoted into the repo, either add the omitted live checks or document the split gate.

### I2-D3. Web E2E doc claim is mildly misleading, not false

Classification: docs clarity.

Evidence:
- `AGENTS.md` says PRs run `e2e.yml`.
- `e2e.yml` does run, but only app-less selftest while the web app is not implemented.

Recommendation:
- Change wording to “web E2E selftest until the Next.js app lands,” or leave it until the web surface is implemented.

## Ponytail Shrink Classification

### Safe Now

- Derive `_INTERRUPT_KINDS` and `_SYNC_KINDS` from `ToolDecisionKind` while keeping names stable.
- Remove file-backed OKF adapter stack only if obsolete tests are deleted or migrated in the same PR.
- Remove selected `@runtime_checkable` decorators only where no docs/tests use `isinstance`.

### Needs Test Migration

- `OKFConcept = Any`: define a concrete concept DTO and type `view() -> OKFConcept | None`.
- `LaborerHandoff = Any`: reuse the existing domain `LaborerHandoff` entity in the port.
- `RenderedResultStore` `Any`: narrow to `ManualCheckEvalResult` until a second result shape exists.
- Duplicate `Diff`: make one canonical alias.
- Runtime protocol decorators for `StoragePort`, `PolicyProviderPort`, `SensorPort`, and `ModelGatewayPort`: existing tests assert `isinstance`.

### Defer

- `Checkpointer` protocol: active docs/tests still require the name, while live shape differs. Needs a contract migration PR.
- `Clock` and `IdGen`: active plans still reference them.
- Observability cost/metric/SLO builders: PLAN_29/readiness tests still own them.
- Deployment readiness simulators: readiness/CI tests still own them.
- `KernelOrchestrator` and sample OODA/HITL graphs: delete only after moving remaining constants/fixtures and confirming capability graph owns the runtime.

## New Small Test Inventory

1. `test_stale_worker_cannot_complete_after_reclaim`
2. `test_stale_worker_cannot_release_after_reclaim`
3. `test_stale_worker_cannot_park_waiting_after_reclaim`
4. `test_checkpointer_ready_requires_checkpoint_tables`
5. `test_okf_embedding_requires_model_gateway_decision`
6. `test_notify_use_cases_return_intents_not_direct_send`
7. `test_model_usage_debits_budget_before_tool_authorize`
8. `test_raw_graph_error_payload_is_redacted_or_opaque`
9. `test_work_session_submit_is_idempotent`
10. `test_payroll_payslip_is_idempotent_per_staff_month`

## Iteration 3 Focus

Iteration 3 should consolidate the final report:

- rank the top five fix PRs by risk and smallness;
- confirm report files exist and no unintended source edits were made by this audit;
- close subagents;
- record final Ralph-style completion evidence.
