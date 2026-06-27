# 03 Deepagents Harness

Gate: FAIL for docs/contract alignment; no active deepagents runtime exploit confirmed.

Findings:

- F-025 MEDIUM: Deep Agents is installed and optional (`deepagents==0.6.11`, `pyproject.toml` optional extra), but current `src/` does not instantiate `create_deep_agent`, subagents, FileSystem/State/Store backends, `interrupt_on`, or `permissions=`. Specs and user-facing docs still frame the product as LangGraph+deepagents active. Evidence: no `create_deep_agent` matches in `src/`; `src/application/kernel.py:6`; `pyproject.toml:23-28`.
- F-026 MEDIUM: Current subagent surface is DTO/helper-only. `spawn_subagent()` copies actor/identity and clears messages; it does not create a Deep Agents task, filesystem backend, memory namespace, lifecycle record, timeout, or failure rollup. Evidence: `src/application/context.py:49-51`, `src/domain/services/subagent.py`.
- F-027 LOW: `src/infrastructure/kernel/policy_hook.py` documents that Deep Agents `permissions=` is filesystem-only and Store OS uses a custom gateway. That is safe while Deep Agents is unused, but enabling Deep Agents built-in tools later without a wrapper would bypass the current tool policy assumptions.

