# Consolidated Read-Only Audit Report

Date: 2026-06-27 KST
Repo: workspace root for this Codex thread (`cwd`)

This is a read-only audit report for the LangGraph/deepagents/LangChain agent runtime. Source code was not modified.

Primary grounding snapshot: `.omx/context/llm-agent-readonly-audit-grounding-20260627.md`
Plan/state: `.omx/plans/ralplan-llm-agent-readonly-audit-20260627.md`, `.omx/state/ralph-llm-agent-readonly-audit-20260627.md`

Follow-up reinforcement pass 1: after the initial report, two independent read-only reviewer passes plus targeted searches over runtime composition, policy, persistence, OKF ingest, CI, and readiness wiring added F-033 through F-045.

Follow-up reinforcement pass 2: four independent read-only subagent lanes plus local verification commands added F-046 through F-058 and a coverage reality statement. This report must not be represented as proof that every implementation artifact was exhaustively verified.

## Post-Audit Remediation Status (2026-06-27)

This section records the follow-up implementation pass. It does not change the evidence captured by the read-only audit above.

| Pack | Status | Evidence |
|---|---|---|
| P0.1 Dependency and CI baseline | Remediated | `uv lock --check`; backend CI now runs synchronized uv install/static gates; inactive eval markers are documented as future PLAN_11 gates, not current blockers; Bandit/Semgrep/Vulture/pip-audit/import-linter are explicitly documented in `TESTING.md` as manual audit candidates, not active blocking gates, until dependencies/config/CI/triage are added together. |
| P0.2 Production runtime fail-closed | Remediated | prod config/readiness/tick failure tests covered by full pytest, `pytest -m security`, and `pytest -m readiness`. |
| P0.3 Graph terminal semantics and HITL approval | Remediated | DENY/BLOCK/reject/policy-drift terminal behavior and approval reader/processor paths covered by integration/security tests. |
| P0.4 Tenant and KP boundary hardening | Remediated | service-role tenant checks, KP RLS, tenant-scoped source audit, AGE/pgvector tenant keys, and GUC reset covered by security/integration tests. |
| P1.1 Prompt/tool/privacy boundaries | Remediated | tool risk/data-class downgrade, OKF injection, vision role isolation, and RRN redaction covered by security/unit tests. |
| P1.2 Side effects/drivers/ingest durability | Remediated | outbox idempotency, driver non-2xx handling, storage key validation, ingest lease reclaim/tempdir/env restore, global ingest rejection, and payroll override selection covered by focused tests. |
| P1.3 Observability/cost/readiness evidence | Remediated | LangSmith/OTel redaction/join keys, fractional cost aggregation, model sampling envelope, quality/readiness fresh-result gates, live-adapter workflow, and concurrency invariant covered by focused tests. |
| P2.1 Deepagents and legacy runtime claims | Remediated | docs now state LangGraph active + deepagents planned/contract-only; `run_agent_loop` has knob-controlled no-progress/stalled termination; sentinel test guards forbidden active deepagents claims across specs and operational docs. |

Fresh verification evidence from the remediation pass. The security/readiness/full-suite commands below were re-run after the final code-reviewer findings were addressed.

- `uv lock --check` passed.
- `uv run ruff check src test scripts` passed.
- `uv run ruff check .` passed after P0.1 marker/scanner documentation alignment, matching the backend CI lint command.
- `uv run mypy src scripts/checks/check_readiness_manifest.py` passed.
- `uv run pytest test/harness/test_deepagents_runtime_claims.py -q` passed.
- `uv run pytest test/unit/application/test_run_context.py test/unit/policy/test_static_policy_provider.py test/unit/kernel/test_run_budgets.py test/harness/test_deepagents_runtime_claims.py -q` passed.
- `uv run pytest -m security -q` passed.
- `uv run pytest -m readiness --junitxml=.omx/state/pytest-readiness-final.xml -q` passed, then `uv run python scripts/checks/check_readiness_manifest.py --junit .omx/state/pytest-readiness-final.xml` returned `READINESS_FRESH_PASS`.
- `uv run pytest -m "not awaiting_impl" -q` passed.
- `uv run pytest -q` passed.
- Final subagent recheck: Anscombe returned PASS for P0.1 marker status, scanner non-gating documentation, and exact `uv run ruff check .` evidence after the last edits.

Known residual caveats:

- `pytest --collect-only -m regression`, `pytest --collect-only -m cheap_grader`, and `pytest -m awaiting_impl --collect-only` currently collect zero tests and return pytest exit 1 with `no tests collected (889 deselected)`. This is documented as non-blocking until PLAN_11 materializes active non-`awaiting_impl` tests.
- Bandit/Semgrep/Vulture/pip-audit/import-linter are not claimed as current blocking gates. They remain planned/manual audit candidates until added with dependencies, configuration, CI steps, and false-positive triage rules.
- Local contract green is not live-adapter green. Protected scheduled/manual live-adapter workflow exists, but real external credentials and service sign-off remain separate operational evidence.
- Pytest still emits `StarletteDeprecationWarning` from `fastapi.testclient`/`starlette.testclient`; it did not fail the current gates.
- This remediation pass targeted the audited findings. It still should not be represented as exhaustive verification of every implementation artifact in the repository.

## Gate Summary

| Gate | Result | Reason |
|---|---|---|
| A1 LLM-code defects | FAIL | deterministic replay envelope missing; deepagents docs/runtime drift |
| A2 LangGraph state/graph | FAIL | lease CAS gaps, outbox crash window, policy/model block success state, approval processor authorization gap, `snapshot.next` misclassification, nonce/action crash window |
| A3 deepagents harness | FAIL | deepagents is installed/optional but not actually wired despite active-runtime claims |
| A4 Agent security | FAIL | `/tick` auth fail-open, zero-tenant/error success, service-role write scope gap, approval role gap, policy metadata downgrade, prompt-role injection, KP tenant collisions/GUC leakage |
| A5 Eval/observability | FAIL | hollow `/readyz`, tick errors returned as ok, trace policy bypass, weak trace joining, rounded cost undercount, weak promotion/eval gates |
| A6 Dependencies/maintenance | FAIL | `uv.lock` drift, CI deps missing Pillow, CI omits documented mypy/eval gates, scanner gates unavailable |

## Coverage Reality

This report is a rigorous targeted audit, not full implementation verification.

- Local inventory for `src`, `test`, `deploy`, and `.github` found 419 implementation/config/test files in this workspace.
- A separate verifier inventory using a broader artifact definition counted 808 artifacts: `src=319`, `test=469`, `deploy=14`, `.github=3`, plus dependency files.
- The audit now cites dozens of exact files, but large areas remain coverage gaps: most `src/application/use_cases/**`, broad `src/domain/**` invariants, several external drivers, base State Plane migrations, `deploy/local/**`, non-backend workflows, and much of test adequacy mapping.
- Subagent lane status: runtime lane claimed full static coverage for its narrow runtime/graph/policy/tick scope only; architecture and test/eval lanes explicitly did not claim full coverage.
- Therefore, "all implementation artifacts verified" is not a defensible claim. The defensible claim is: high-risk agent runtime, tenant/security, OKF, readiness, eval, and dependency surfaces received repeated evidence-backed targeted review.

## High Severity

### F-001 Dependency lock drift can break frozen API image

- Axis: A6
- Evidence: `pyproject.toml:20` adds `Pillow>=10.4,<12`; `deploy/api/Dockerfile:12` runs `uv sync --frozen --no-dev`; `uv lock --check` reports the lockfile needs to be updated.
- Impact: clean Docker builds can fail even if local tests pass.
- Recommended fix: update `uv.lock` in the same change as `pyproject.toml`; add CI `uv lock --check`.
- Confidence: high.

### F-002 Backend CI dependency file omits Pillow

- Axis: A6
- Evidence: `.github/workflows/backend-tests.yml:39` installs only `requirements-dev.txt`; that file lacks Pillow; source/tests import `PIL` in `src/infrastructure/okf/image_sanitizer.py:38`, `test/unit/okf/test_image_sanitizer.py:9`, and related security/integration tests.
- Impact: fresh CI can fail collection or sanitizer tests with `ModuleNotFoundError: PIL`.
- Recommended fix: install via `uv sync --frozen` in CI or keep `requirements-dev.txt` synchronized with runtime/test imports.
- Confidence: high.

### F-003 `/tick` can run unauthenticated in production when the secret is missing

- Axis: A4
- Evidence: `src/infrastructure/api/main.py:127` checks auth only if `tick_secret is not None`; `src/infrastructure/composition.py:480-491` logs a prod warning but returns `None`; `src/infrastructure/runtime/tick.py:56-70` claims runs and dispatches outbox.
- Impact: a misconfigured prod deploy can expose agent execution, model spend, checkpoint mutation, and outbox dispatch.
- Recommended fix: fail startup in `APP_ENV=prod` unless shared secret or verified IAM/OIDC middleware is configured; add a prod-mode negative test.
- Confidence: high.

### F-004 Run queue leases are not ownership-checked on release/complete

- Axis: A2/A4
- Evidence: `claim_due` increments `run_version` and sets `lease_owner` (`run_queue.py:64-74`), but `release` and `complete` update by `run_id` only (`:92-99`, `:132-146`); `run_tick` discards `worker_id`/version (`runtime/tick.py:56-68`).
- Impact: a stale worker can release or terminally complete a run after another worker reclaimed it.
- Recommended fix: pass `ClaimedRun` into release/park/complete and CAS on `run_id + lease_owner + run_version`.
- Confidence: high.

### F-005 Outbox dispatch has a provider-success crash window

- Axis: A2/A4
- Evidence: `dispatcher(job["payload_ref"])` runs before `UPDATE outbox SET status='dispatched'` and before `driver_calls` insert (`src/infrastructure/outbox/worker.py:127-153`).
- Impact: crash after provider success but before commit leaves the job pending and can duplicate external side effects.
- Recommended fix: pass an idempotency key/outbox ID to the provider, persist attempt/lease before external I/O, and add crash-window regression tests.
- Confidence: high.

### F-006 Tool policy trusts caller/sensor supplied risk metadata

- Axis: A4
- Evidence: `ToolPolicyGateway` checks only `tool_name in policy.allowed_tools`, then decides from `call.category` and `call.action_risk_tier` (`policy_hook.py:48-54`, `:82-92`); `_tool_intent()` fills these from `observation.signals` (`capability_tick.py:248-264`); `allowed_tools` is only `Mapping[str, str]` (`ports.py:201`).
- Impact: an allowed tool can be downgraded as `read/R1` and executed synchronously instead of routed through approval/outbox.
- Recommended fix: derive category/risk/schema from a canonical tool registry keyed by `tool_name`; reject envelope mismatches; add downgrade-bypass tests.
- Confidence: high.

### F-007 OKF vision message mode bypasses system isolation

- Axis: A4
- Evidence: vision gateway places isolation in `system_prompt` (`vision_gateway.py:77-107`) and accepts `messages` (`:128-130`); provider returns caller messages unchanged in vision mode (`openai_provider.py:98-100`) and preserves roles in chat mode (`:51-57`).
- Impact: untrusted OKF/RAGAnything messages can inject `system` or assistant-role content and override the intended data-only boundary.
- Recommended fix: prepend gateway-owned system isolation in messages mode, coerce untrusted messages to user/data blocks, and reject external `system`/`assistant` roles.
- Confidence: high.

### F-008 KP concept IDs are global, enabling cross-tenant overwrite

- Axis: A2/A4
- Evidence: `okf_embeddings.cid` is primary key (`0001_okf.sql:13-19`); AGE upsert uses `MERGE (n:Concept {cid:$cid})`; embedding upsert conflicts on `cid` and updates `tenant`/`workspace` (`age_adapter.py:153-167`).
- Impact: two tenants using the same `concept_id` can overwrite each other's graph vertex and embedding owner.
- Recommended fix: key AGE and pgvector rows by `(tenant, workspace, cid)` or namespace `cid`; add same-cid cross-tenant tests.
- Confidence: high.

### F-009 KP reader GUC is session-level and can leak across pooled connections

- Axis: A2/A4
- Evidence: `_scope()` uses `set_config('app.tenant_id', ..., false)` (`age_adapter.py:110-114`), and read paths run with autocommit (`:183-186`, `:216-220`).
- Impact: a reused `kp_app` connection can retain prior tenant context and violate the missing-GUC fail-closed invariant.
- Recommended fix: use transaction-local GUC (`true`) inside explicit transactions or reset in `finally`; add same-connection tenant-A then no-GUC regression.
- Confidence: high.

### F-010 LangSmith tracer bypasses trace export policy

- Axis: A4/A5
- Evidence: `LangSmithTracer.record_run()` calls `client.create_run()` directly when enabled (`langsmith_tracer.py:22-37`); policy gate/redaction lives in `prepare_trace_export()` (`observability.py:249-275`) and is used by OTel, not LangSmith.
- Impact: trace-off, tenant opt-out, and unknown redaction/trace policy refs can be bypassed for LangSmith metadata export.
- Recommended fix: route LangSmith through the same `prepare_trace_export()` gate.
- Confidence: high.

### F-011 Redaction misses Korean RRN-style free text

- Axis: A4/A5
- Evidence: sensitive value regexes cover email, `sk-...`, and phone numbers only (`observability.py:84-99`); free-text RRN such as `880101-1234567` is not covered unless the key contains `ssn`.
- Impact: staff/customer identifiers can leak into redacted traces/logs/checkpoints.
- Recommended fix: add Korean RRN patterns and tests, plus policy-specific validators for staff/customer payloads.
- Confidence: high.

### F-012 OTel spans are not joinable to trajectory/checkpoint data

- Axis: A5
- Evidence: exporter starts a fresh span with `start_span(span_name)` and no context extraction (`otel_exporter.py:47-61`); attribute projection omits event sequence and exporter-level trace/parent IDs (`observability.py:110-129`).
- Impact: LangSmith/OTel/checkpoint/eval trajectories cannot be reliably joined end to end.
- Recommended fix: propagate `traceparent`/span context, include `run_id`, checkpoint/event sequence, and parent IDs.
- Confidence: high.

### F-013 Cost budgets can undercount many small model calls

- Axis: A5
- Evidence: readiness aggregates `estimated_cost_krw` integers (`observability.py:155-190`); pricing warns per-call integer rounding can produce `0 KRW` for small calls and should not be summed for run-level enforcement (`pricing.py:39-49`).
- Impact: high-volume small calls can evade spend alerts and budget gates.
- Recommended fix: aggregate tokens by model and compute cost once, or carry fractional/subunit cost.
- Confidence: high.

### F-014 Model requests lack deterministic replay sampling envelope

- Axis: A1/A5
- Evidence: `ModelRequest` includes purpose, policy refs, prompt/payload refs, and cache profile, but no `seed`, `temperature`, `top_p`, or sampling-policy object (`ports.py:235-267`).
- Impact: trajectory eval/replay cannot distinguish model drift from sampling nondeterminism.
- Recommended fix: add a sampling envelope or explicitly classify replay as semantic-only with a comparison contract.
- Confidence: high.

### F-015 `snapshot.next` is treated as interrupt-only

- Axis: A2
- Evidence: `GraphRunDriver.drive()` returns `waiting_approval` whenever `snapshot.next` exists and no resume is present (`graph_driver.py:331-338`), and does the same after invoke (`:347-354`).
- Impact: failed/pending non-HITL graph states can be parked as human approval waits instead of surfaced as errors.
- Recommended fix: distinguish interrupts via `snapshot.interrupts`/task interrupt metadata and surface task errors explicitly.
- Confidence: high.

### F-016 Resume nonce is consumed before action/outbox boundary

- Axis: A2/A4
- Evidence: `_consume_resume()` calls `nonce_consumer` (`graph_driver.py:216-222`) before route to `act` (`:258-273`).
- Impact: crash after nonce persistence but before action/outbox can make retry skip the side effect as already consumed.
- Recommended fix: consume nonce atomically with the action/outbox idempotency record, or verify the corresponding action exists before skipping.
- Confidence: high.

### F-033 Policy DENY is recorded as successful completion

- Axis: A2/A4/A5
- Evidence: the default policy provider returns `allowed_tools={}` (`src/infrastructure/policy/static_policy_provider.py:51`), missing tools are denied (`src/infrastructure/kernel/policy_hook.py:48`, `:98`), but `CapabilityTickService.decide()` still returns `TerminationReason.COMPLETED` (`src/application/capability_tick.py:157-166`); the graph routes non-executable decisions to `END` (`src/infrastructure/runtime/graph_driver.py:255-259`), and the e2e test asserts deny-all runs are completed (`test/e2e/test_tick_capability_loop.py:207-220`).
- Impact: absent or misconfigured tenant policy can be reported as a successful run instead of a policy-denied terminal state, weakening promotion/readiness signals.
- Recommended fix: add a `POLICY_DENIED` or equivalent non-success terminal outcome, and keep `COMPLETED` only for true no-op/read success.
- Confidence: high.

### F-034 Default `/tick` composition can mark outbox work dispatched with a no-op dispatcher

- Axis: A2/A4
- Evidence: `build_tick_runtime()` defaults `dispatcher` to `lambda ref: "ok"` (`src/infrastructure/composition.py:493-513`), passes it into `run_tick()` (`:537-544`), and `OutboxService._dispatch_one()` marks the job dispatched after any dispatcher return (`src/infrastructure/outbox/worker.py:127-145`).
- Impact: a default deployment path can acknowledge external side effects without actually calling Kakao/POS/Discord/provider systems.
- Recommended fix: require an explicit real dispatcher in production; allow no-op dispatch only behind an explicit local/test flag and make readiness fail otherwise.
- Confidence: high.

### F-035 `/readyz` can pass while required runtime surfaces are unconfigured

- Axis: A5/A6
- Evidence: the readiness probe only appends `state_db` when a DSN exists (`src/infrastructure/composition.py:747-749`); `test/unit/test_composition.py:46` locks in an empty dependency list when no state DB is configured; `/readyz` simply returns the supplied dependency set (`src/infrastructure/api/main.py:114-120`). PLAN_34 requires readiness over Supabase, checkpointer, and ModelGateway configuration (`docs/plans/PLAN_34_production_runtime_deployment.md:128-130`).
- Impact: health checks can return green while checkpointer, model provider, outbox relay, tenant enumeration, or KP paths are inert.
- Recommended fix: define prod-required probes for state DB, durable checkpointer, model gateway, outbox dispatcher, tenant listing, and KP adapter; fail readiness when required env is absent.
- Confidence: high.

### F-036 Missing admin tenant listing can make `/tick` process zero tenants and return ok

- Axis: A2/A4/A5
- Evidence: admin connection falls back to the app connection when `STOREOS_ADMIN_DSN` is absent (`src/infrastructure/composition.py:504-510`); tenant enumeration directly runs `SELECT id FROM tenants` (`:435-440`); if the app role is under tenant RLS without a GUC, no tenants are visible, yet the API returns `{"status": "ok", ...}` from `/tick` (`src/infrastructure/api/main.py:140`) and the runner only logs the zero-tenant condition (`src/infrastructure/composition.py:529-544`).
- Impact: scheduler invocations can look successful while no tenant runs are claimed or advanced.
- Recommended fix: require a dedicated admin tenant-listing port/DSN in production and fail `/tick` or readiness when tenant enumeration is impossible or unexpectedly empty.
- Confidence: high.

### F-037 Service-role writes are not tenant-scoped in `supabase_repo`

- Axis: A4
- Evidence: `ServiceRoleScope` states the repository must add explicit tenant predicates because RLS is bypassed (`src/infrastructure/persistence/tenant_scope.py:40-56`); `query()` adds that predicate (`src/infrastructure/persistence/supabase_repo.py:70-80`), but `insert()` executes caller-provided rows without validating `row["tenant_id"] == scope.tenant_id` (`:91-102`).
- Impact: a service-role caller bug can write cross-tenant rows while audit/scope metadata claims the write was tenant-bound.
- Recommended fix: enforce tenant-id equality on insert/update/delete under `ServiceRoleScope`, and create a separate explicit global/admin path for platform rows.
- Confidence: high.

### F-038 OKF ingest leases are not reclaimed after worker crash

- Axis: A2/A6
- Evidence: the claim SQL sets `status='processing'`, `lease_owner`, and `lease_expires_at` (`src/infrastructure/okf/ingest_processor.py:22-30`), but it only selects rows where `status = 'pending'` (`:26`); `mark_status()` clears the lease only on normal status update (`:44-48`).
- Impact: a crash after claim but before `mark_status()` leaves the job in `processing` forever; `lease_expires_at` is dead metadata rather than a recovery mechanism.
- Recommended fix: claim `pending` rows or expired `processing` rows with compare-and-set on `track_id + lease_owner`, and add dead-letter/attempt caps.
- Confidence: high.

### F-046 Model privacy BLOCK is recorded as successful completion

- Axis: A2/A4/A5
- Evidence: `CapabilityTickService.decide()` returns `blocked=True` but preserves `loop.termination_reason` when `ModelDecision.BLOCK` is returned (`src/application/capability_tick.py:152-154`); the graph stores `blocked` and `termination_reason` (`src/infrastructure/runtime/graph_driver.py:190-191`), routes blocked/non-sync decisions to `END` (`:255-256`), and converts `reason == "completed"` to `graph.completed` (`:369-371`).
- Impact: privacy/model-policy blocks can appear as successful completed runs, hiding failed egress or policy enforcement from tick metrics, eval, and readiness.
- Recommended fix: add explicit non-success terminal states such as `privacy_blocked` or `model_policy_denied`, and test that `ModelDecision.BLOCK` never records `graph.completed`.
- Confidence: high.

### F-047 Durable approval processing lacks approver/request authorization

- Axis: A2/A4
- Evidence: `PostgresApprovalProcessor.approve()` and `reject()` accept only `run_id` and `scope` (`src/infrastructure/kernel/approval_reader.py:110-118`); `_decide()` updates pending approval state by run rather than a specific approval request and does not validate approver identity/role (`:118-135`). The durable schema has `required_role` and `decided_by` columns (`src/infrastructure/persistence/migrations/0003_durable.sql:33`, `:43`) that this processor does not enforce or populate.
- Impact: any caller that reaches this processor with tenant scope can approve/reject pending actions without server-side role validation or audit attribution.
- Recommended fix: require `approval_request_id`, approver actor, approver role, expected run status/version, validate `required_role` in the same transaction, set `decided_by`, and update exactly one pending approval.
- Confidence: high.

### F-048 `/tick` returns ok even when tenant processing failed

- Axis: A2/A5
- Evidence: `_run_tenants()` catches tenant failures, logs, appends the tenant id to `errors`, and continues (`src/infrastructure/composition.py:459-468`); `build_tick_runtime()` returns `errors` as data (`:537-557`); `/tick` always returns `{"status": "ok", **tick_runner()}` when the runner returns (`src/infrastructure/api/main.py:140`).
- Impact: scheduler/monitoring can see HTTP 200 and `status=ok` while one or all tenant ticks failed.
- Recommended fix: return a non-ok status or non-2xx code when `errors` is non-empty, and emit a metric/alert for partial and total tick failure.
- Confidence: high.

### F-049 KP reader role can write tenant embeddings

- Axis: A2/A4
- Evidence: `kp_app` is described as the read role (`src/infrastructure/persistence/kp_migrations/0002_okf_rls.sql:3`) but receives `SELECT, INSERT, UPDATE, DELETE` on `okf_embeddings` (`:28-29`); its RLS `WITH CHECK` permits writes for the caller-set tenant GUC (`:63-65`). Composition documents `KP_APP_DATABASE_URL` as the reader and `KP_DATABASE_URL` as the writer/service role (`src/infrastructure/composition.py:608-610`).
- Impact: a compromised or misused KP read credential can poison or delete tenant-local embeddings.
- Recommended fix: grant `kp_app` SELECT only, use a distinct writer role for ingest DML, remove prod writer fallback, and test that `kp_app` cannot INSERT/UPDATE/DELETE.
- Confidence: high.

### F-050 Encrypted OKF source audit is keyed and read by doc_id only

- Axis: A2/A4
- Evidence: `okf_source_audit` uses `doc_id text PRIMARY KEY` with tenant stored as a separate column (`src/infrastructure/okf/at_rest.py:16-17`); `store_source_document()` upserts on `doc_id` and overwrites tenant/content (`:46-54`); `read_source_document()` decrypts by `doc_id` only (`:58-62`).
- Impact: two tenants using the same source `doc_id` can overwrite each other's preserved source document, and a caller with key plus doc id can read without tenant scope.
- Recommended fix: key by `(tenant, doc_id)`, require tenant/scope on read and write, add RLS or explicit service-scope predicates, and add same-doc-id cross-tenant tests.
- Confidence: high.

### F-051 Documented eval gates collect zero tests and are absent from CI

- Axis: A5/A6
- Evidence: `TESTING.md` says `cheap_grader` and `regression` are CI/merge gates (`TESTING.md:128`, `:138`, `:151-153`), but backend CI runs only `pytest`, `pytest -m security`, and `pytest -m readiness` (`.github/workflows/backend-tests.yml:42-48`). Fresh local collection returned `no tests collected (811 deselected)` for both `python -m pytest --collect-only -m regression` and `python -m pytest --collect-only -m cheap_grader`.
- Impact: deterministic grader and regression backslide protection are not enforceable despite documentation claiming they block merges.
- Recommended fix: add CI steps for active `regression` and `cheap_grader` suites, and add a self-check that documented blocking markers collect at least one active test.
- Confidence: high.

## Medium Severity

- F-017 Legacy `KernelOrchestrator.resume()` consumes nonce before executor validation. Evidence: `src/application/kernel.py:207-219`. Fix: validate approved executor/status before nonce consumption or make consumption atomic with act.
- F-018 `/tick` durable checkpointer fail-fast depends on `STOREOS_REQUIRE_DURABLE`, not `APP_ENV=prod`. Evidence: `composition.py:430`, `checkpointer.py:48-101`. Fix: force durable checkpointer in prod composition.
- F-019 Durable checkpoint `thread_id` falls back to raw `run_id` when tenant is missing. Evidence: `graph_driver.py:308-326`. Fix: require tenant for durable paths.
- F-020 Runtime tables lack composite tenant FKs. Evidence: `0003_durable.sql:16-70`. Fix: add `(tenant_id, run_id)` and `(tenant_id, approval_request_id)` constraints plus negative tests.
- F-021 Local default DB role passwords live in committed migrations. Evidence: `0002_rls.sql:7-19`, `0002_okf_rls.sql:13-23`. Fix: split local bootstrap from prod migrations and lint default passwords.
- F-022 Supabase storage keys are not normalized in the adapter. Evidence: `supabase_storage.py:41-64`. Fix: reject traversal/absolute/empty segments and require tenant prefix.
- F-023 Generic `Observation.signals` are stored in checkpoint state without ref-only/PII guard. Evidence: `graph_driver.py:97-167`, `ports.py:837-842`. Fix: type and allowlist signal payloads before graph write.
- F-024 Service-role path can bypass tenant predicate in `rendered_result_store.get()`. Evidence: `tenant_scope.py:40-56`, `rendered_result_store.py:68-77`. Fix: reject `ServiceRoleScope` for RLS-only repos or add explicit tenant predicates.
- F-025 Deepagents docs/runtime drift. Evidence: no `create_deep_agent` usage in `src/`, `kernel.py:6`, `pyproject.toml:23-28`. Fix: update claims or implement the actual deepagents harness.
- F-026 Subagent lifecycle is DTO/helper-only. Evidence: `context.py:49-51`, `domain/services/subagent.py`. Fix: add real lifecycle, backend, timeout, memory, and failure-rollup contracts before claiming active deepagents.
- F-028 No no-progress/stalled branch in `run_agent_loop()`. Evidence: `kernel.py:69-90`. Fix: record progress fingerprints and terminate `NO_PROGRESS`/`STALLED`.
- F-029 Autonomy promotion gate lacks statistical/eval artifacts. Evidence: `release_gates.py:110-126`. Fix: require sample size, lower confidence bound, evaluator version, rollback history, holdout refs.
- F-030 Installed env and lockfile diverge; lower-bound-only CI deps allow future drift. Evidence: installed versions snapshot and `requirements-dev.txt`. Fix: make CI use the same frozen resolver as deploy.
- F-032 Requested scanner gates were unavailable. Evidence: Bandit/Semgrep/Vulture/pip-audit command failures; import-linter no config. Fix: add them to dev deps or record them as non-gating explicitly.
- F-039 Model output is not part of action selection. Evidence: the model call is made (`src/application/capability_tick.py:145`), but `_tool_intent()` derives action from `observation.signals` (`:160`, `:248-250`); composition can fall back to a degraded provider when `OPENAI_API_KEY` is absent (`src/infrastructure/composition.py:562`, `:577-579`). Fix: make the model produce a typed decision plan or classify this path as sensor-driven smoke and fail prod readiness when the model is absent.
- F-040 Notify fallback reports `queued` without a recoverable payload. Evidence: on delivery failure the fallback stores only `target_id`, `channel`, and a 16-character `message_ref` hash (`src/infrastructure/drivers/notify.py:78-82`). Fix: return failure unless a durable retry payload/ref is persisted, and add a retry reconstruction test.
- F-041 Payroll rate loading is nondeterministic when global and tenant rows share `effective_from`. Evidence: `load_labor_rate()` returns `rows[0]` for `effective_from` (`src/application/use_cases/run_payroll.py:37-42`), while `labor_rate_set` permits both tenant and global rows and exposes both through RLS (`src/infrastructure/persistence/migrations/0008_lab01.sql:5-16`, `:38-40`). Fix: order tenant override before global fallback and add uniqueness constraints/tests.
- F-042 Backend CI omits the documented type gate. Evidence: `CONTRIBUTING.md:34-38` requires `mypy src`, but `.github/workflows/backend-tests.yml:41-48` runs ruff and pytest gates only. Fix: add a `mypy src` CI step using the same dependency resolver as local development.
- F-043 Fixed OKF ingest working directory can collide across jobs. Evidence: `ingest_text_job()` defaults to `/tmp/okf_ingest_work` (`src/infrastructure/okf/ingest_processor.py:80`) and deletes that directory in `finally` (`:110`). Fix: allocate a per-job temp directory and delete only that directory.
- F-044 OKF RAGAnything setup mutates process-global PostgreSQL env. Evidence: `apply_pg_env()` writes `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DATABASE` into `os.environ` (`src/infrastructure/okf/raganything_ingest.py:27-37`), and `build_rag_anything()` uses `os.environ.setdefault("AGE_GRAPH_NAME", graph_name)` (`:60-61`). Fix: isolate this in a worker process or restore env in `finally`; do not use process globals for tenant/workspace routing.
- F-045 Global OKF ingest is accepted by the domain contract but blocked by storage/RLS shape. Evidence: `DocumentRef.scope` allows `"global"` (`src/domain/value_objects/knowledge.py:27-36`) and `workspace_for()` maps it to `law_common` (`src/infrastructure/okf/ingest_queue.py:40-43`), but `okf_ingest_jobs.tenant_id` is `uuid NOT NULL` and RLS casts `current_setting('app.tenant_id', true)::uuid` (`src/infrastructure/persistence/migrations/0011_okf_ingest.sql:5-10`, `:41-42`). Fix: model global ingest as an explicit platform-tenant/admin path or introduce nullable global semantics with tests for global enqueue/status.
- F-052 Sensor-provided `data_class` can downgrade model privacy classification. Evidence: `_data_class()` accepts `observation.signals["data_class"]` when it is a valid enum (`src/application/capability_tick.py:243-246`), and that value drives `allowed_provider_transfer` (`:207-215`); capability defaults classify PEO/LAB paths as confidential (`:75-80`). Fix: enforce canonical minimum sensitivity per capability and allow sensors only to upgrade classification.
- F-053 External drivers treat 4xx responses as successful data. Evidence: `BaseDriver.call()` retries only `resp.status_code >= 500` and otherwise calls `_success()` (`src/infrastructure/drivers/base.py:93-97`); `_success()` caches the response body (`:122-127`); `HttpxTransport` raises only for `>=500` (`:188-190`). Fix: fail non-2xx responses, handle 429 explicitly, and avoid cache updates on HTTP errors.
- F-054 Base State Plane relationship columns lack tenant-scoped referential integrity. Evidence: base migration defines relationship-looking columns such as `submitted_by`, `user_id`, `grant_id`, `review_id`, `messages.session_id`, and `audit_log.actor_id` without tenant-scoped FK constraints (`src/infrastructure/persistence/migrations/0001_init.sql:38`, `:51`, `:124`, `:144`, `:201`, `:210`). Fix: add `(tenant_id, id)` composite keys/FKs where these are true relationships, or rename to opaque refs and validate at boundaries.
- F-055 Missing OKF `injection_policy` becomes prompt-eligible. Evidence: AGE writes default missing policy to `quarantine` (`src/infrastructure/okf/age_adapter.py:143-145`), but read-side `_to_result()` defaults missing policy to `sanitize` (`:337-338`); file adapter defaults missing frontmatter to `allow` (`src/infrastructure/okf/adapter.py:141-142`); retrieval admits non-blocked policies to context (`src/domain/services/okf_injection.py:17-25`). Fix: default missing/invalid policy to `quarantine` on all read paths and require explicit policy for prompt admission.
- F-056 Readiness manifest status is static and not bound to fresh test output. Evidence: manifest tests accept `implementation_state`, `last_result`, and `release_claim_allowed` fields from JSON (`test/readiness/test_readiness_manifest.py:134-138`), and release gates check those fields directly (`src/domain/services/release_gates.py:214-217`); manifest entries are static JSON values (`test/readiness/readiness_manifest.json:10-15`). Fix: generate status from fresh pytest/JUnit output and fail on missing, skipped, xfailed, or stale blocking entries.
- F-057 Full pytest green does not prove live adapter readiness. Evidence: subagent serial run reported `pytest` as 803 passed, 7 skipped, 1 xpassed; live tests are gated by env/secrets such as LangSmith (`test/integration/test_langsmith_live.py:20`), Supabase (`test/integration/test_supabase_storage.py:63`), and corpus/OpenAI/KP ingest (`test/integration/test_corpus_ingest_live.py:35`), while backend CI provides only local Postgres env (`.github/workflows/backend-tests.yml:32`). Fix: split live adapter checks into an explicit protected scheduled/manual workflow and scope local pytest claims to contract/fake coverage.
- F-058 Non-strict xfail lets concurrency characterization XPASS without failing CI. Evidence: `test_shared_postgressaver_conn_concurrent_is_unsafe` is marked `xfail(strict=False)` (`test/integration/test_tick_concurrency.py:58-65`) and asserts the shared connection is safe if timing does not expose the issue (`:83`). Fix: make the characterization deterministic, switch to `strict=True`, or assert the production invariant directly: conn-per-worker only.

## Verification Notes

The notes below describe the original read-only audit evidence before the remediation pass. Current post-remediation verification is recorded in `Post-Audit Remediation Status`.

Passed gates during the original audit:

- `ruff check src test --no-cache`
- `mypy src --cache-dir $env:TEMP\mypy-storeos-audit-2`
- `python -m mypy src --cache-dir $env:TEMP\mypy-storeos-audit-final`
- harness self-checks: 10 passed
- targeted runtime/security/eval suite: 63 passed
- `pytest -m security`: 139 passed
- `pytest -m readiness`: 28 passed
- targeted final verification: `python -m pytest -q test/harness test/readiness test/unit/model/test_openai_provider.py test/integration/test_okf_vision_gateway.py` passed 40 tests

Original audit blockers or limitations:

- Full `pytest -m "not awaiting_impl"` was invalidated by parallel DB fixture contention caused during this audit.
- Full implementation verification was not achieved; the final subagent pass explicitly rejected that claim.
- Pre-remediation `uv lock --check` failed. The remediation pass updated this state: current `uv lock --check` passes.
- `python -m pytest --collect-only -m regression` and `python -m pytest --collect-only -m cheap_grader` collected zero tests. The remediation pass reclassified these as future PLAN_11 gates until active non-`awaiting_impl` tests exist.
- `bandit`, `semgrep`, `vulture`, and `pip-audit` were not installed during the original audit. This report does not claim those scanner gates ran unless they are added and executed separately.
- `lint-imports` had no configuration.
