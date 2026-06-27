# 02 LangGraph State And Graph

Gate: FAIL.

Findings:

- F-004 HIGH: `claim_due` increments `run_version` and leases rows, but `release` and `complete` update by `run_id` only; `run_tick` discards claimed version/owner. A stale expired worker can release or complete a run after another worker reclaimed it. Evidence: `src/infrastructure/kernel/run_queue.py:64-74`, `:92-99`, `:132-146`, `src/infrastructure/runtime/tick.py:56-68`.
- F-005 HIGH: Outbox dispatch performs external provider I/O before committing `outbox` status and `driver_calls`. Crash after provider success but before commit can repeat the external side effect. Evidence: `src/infrastructure/outbox/worker.py:127-153`.
- F-015 HIGH: `GraphRunDriver.drive()` treats any `snapshot.next` as HITL waiting. LangGraph state `next` is not interrupt-only; failed/pending tasks can also leave next work. Evidence: `src/infrastructure/runtime/graph_driver.py:331-338`, `:347-354`.
- F-016 HIGH: Capability graph consumes the resume nonce in `consume_resume` before `act`/outbox. Crash after nonce persistence and before side effect can make retry skip the action as already consumed. Evidence: `src/infrastructure/runtime/graph_driver.py:216-222`, `:258-273`.
- F-017 MEDIUM: Legacy `KernelOrchestrator.resume()` consumes nonce before checking that an approved resume has an executor. A malformed approved resume can burn the nonce and then fail. Evidence: `src/application/kernel.py:207-219`.
- F-018 MEDIUM: `/tick` driver builds `build_graph_checkpointer(state_db_dsn())`; strict durable failure depends on `STOREOS_REQUIRE_DURABLE`, not `APP_ENV=prod`. Missing strict env can degrade durable HITL to `InMemorySaver`. Evidence: `src/infrastructure/composition.py:430`, `src/infrastructure/runtime/checkpointer.py:48-101`.
- F-019 MEDIUM: Durable checkpoint thread IDs fall back to raw `run_id` when `tenant_id` is missing. Missing tenant writes unscoped checkpoint state. Evidence: `src/infrastructure/runtime/graph_driver.py:308-326`.
- F-020 MEDIUM: Runtime child tables include `tenant_id` but lack composite tenant FKs between `graph_runs`, checkpoints, approvals, resumes, and outbox. DB does not reject cross-tenant known-UUID references if adapter/service-role paths err. Evidence: `src/infrastructure/persistence/migrations/0003_durable.sql:16-70`.

