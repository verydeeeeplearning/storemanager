# Repository Quality Implementation Closeout - Ponytail Plan

Date: 2026-06-28 KST
Scope: implementation of the five ranked issues from `repo_quality_ponytail_iteration_3.md`

## Implemented

1. `/tick` queue finalization is CAS-protected by `worker_id` and `run_version`, so stale workers cannot complete, release, or park a reclaimed run.
2. Checkpointer readiness now proves LangGraph checkpoint table presence and read access without running `PostgresSaver.setup()`.
3. Capability decision now debits measured `ModelResult.usage` before `ToolPolicyGateway.authorize()`.
4. Notification dispatch can be injected through `PolicyBoundNotifyPort`, which routes `notify_send` through `ToolPolicyGateway` and queues R3 notifications to outbox.
5. OKF embeddings now have a `ModelGatewayPort.embed()` boundary with `EmbeddingResult`; composition builds OKF embedders through that gateway.

## Verification

- `ruff check` on touched source/test files: passed
- `mypy` on touched source files: passed
- Targeted PR2-PR5 tests: passed
- Related regression group: 107 passed
- `pytest -m "not awaiting_impl" -q`: passed
- `pytest -m awaiting_impl --collect-only`: no tests collected, 905 deselected

## Notes

- Existing unrelated worktree changes were left untouched.
- `.env.example` already had `KP_EMBEDDING_MODEL`; composition reuses that key instead of adding a new `OPENAI_EMBEDDING_MODEL`.
- Remaining Phase 1 backlog is still governed by `PLAN_00` / `PLAN_25`; this closeout only covers the five repo-quality fixes from the Ponytail audit plan.
