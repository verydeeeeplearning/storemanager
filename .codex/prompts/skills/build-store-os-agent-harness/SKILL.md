---
name: build-store-os-agent-harness
description: Design, implement, review, or migrate Store OS agent harness features using LangChain, LangGraph, or Deep Agents. Use for middleware, guardrails, context engineering, durable HITL, memory, MCP tools, subagents, multi-agent routing, skills, graph state, and agent-loop changes in this repository.
---

# Build Store OS Agent Harness

Implement LangChain ecosystem features without bypassing Store OS contracts. Keep the active LangGraph runtime, LangChain agent layer, and planned Deep Agents harness clearly separated.

## Follow the mandatory workflow

1. Open `archive/reference/Langchain/playbook/lookup.yml` first.
2. Select every applicable route: `capability_harness`, `hitl_resume`, `approval_outbox`, `model_gateway`, `sandbox_execution`, or `eval_promotion`.
3. Open each routed card/checklist and **all** `local_contract_refs` before editing code.
4. Open `docs/research/RESEARCH_langchain_agent_harness_best_practices.md` and read the relevant feature section.
5. Inspect the relevant tutorial notebook under `archive/reference/Langchain/tutorials/langgraph-v1-tutorial/`. If absent, recreate it from `archive/reference/Langchain/tutorials/langgraph-v1-tutorial.source.yml`.
6. Verify current API names and signatures in live official LangChain docs. Treat the tutorial and `docs_link_only` entries as discovery/pattern evidence only.
7. Read `PLAN_00 section 1.1`, the `PLAN_25` next-action pointer, and the owning PLAN. Do not start a new workstream implicitly.
8. Write or activate the smallest RED test, implement the minimum GREEN change, then refactor.
9. Run the routed checklist tests plus the feature-specific tests below.
10. Keep `.claude/` and `.codex/prompts/` byte-identical for harness asset changes.

## Choose the smallest layer

Use the first layer that holds:

1. Use `ModelGatewayPort` for a single model/classifier/embedding call.
2. Use LangChain `create_agent` for a short, standard tool loop with a fixed tool set.
3. Use LangGraph `StateGraph` for deterministic branching, custom state, durable execution, HITL, parallel fan-out, or subgraphs.
4. Use Deep Agents only for measured needs in planning, filesystem offload, skills, persistent memory, or context-isolated subagents.

Do not replace a working deterministic graph with a supervisor. Do not label contract-only Deep Agents seams as active runtime.

## Preserve Store OS enforcement seams

- Create identity only from authenticated runtime context. Never derive tenant, actor, role, or approval from prompt text.
- Route every model/provider call through `ModelGatewayPort` with privacy, allowlist, budget, sampling, trace, and audit policy.
- Route every R0-R4 tool, MCP, filesystem, and subagent tool call through `ToolPolicyGateway`.
- Keep R3/R4 side effects behind preview, durable interrupt, single-use resume nonce, and approval-linked idempotent outbox.
- Keep `RunContext` and `PolicySnapshot` out of checkpoint payloads; store JSON-safe refs and minimal signals.
- Keep leaf subagents at R1 by default. Require parent approval and allowlisting for write tools.
- Debit child work from the parent budget and return schema-bound output plus artifact refs.
- Route VFS/memory writes to OKF/State through propose -> approval. Never promote agent memory directly.
- Use production durable checkpointers for parked runs. Fail loud if durability is required but unavailable.
- Treat middleware guardrails as defense-in-depth, not replacements for RBAC, RLS, gateways, schemas, or outbox.

## Apply feature rules

### Middleware and guardrails

- Keep one concern per middleware.
- Preserve onion ordering: `before_*` runs in list order, the first wrap is outermost, and `after_*` runs in reverse order.
- Use `ModelRequest.override(...)` instead of mutating requests.
- Put context shaping before model calls, model retry around model calls, tool authorization around tool calls, and final redaction on output/stream projection.
- Retry only transient provider/network failures. Let deterministic, policy, schema, and budget failures surface.
- Run deterministic checks before semantic model judges.
- Never use a process-local counter as a production tenant rate limiter.

### Context and memory

- Separate trusted runtime context, checkpointed state, model context, and long-term memory.
- Pass secrets/connections via runtime injection; never serialize them into prompts.
- Pass user/tenant dependencies with `context_schema` and `context=...`; reserve `configurable.thread_id` for checkpoint identity.
- Store large/raw artifacts by reference and send the model only the needed projection.
- Namespace memory by tenant/user/agent and define retention/redaction before writing.
- Preserve canonical records when summaries trim active context.

### HITL and execution

- Assume a node restarts from its beginning after `Command(resume=...)`.
- Keep code before `interrupt()` pure or idempotent.
- Keep the gate node free of model, executor, and outbox side effects.
- Revalidate policy at execution and make duplicate resume a no-op.
- Trigger HITL for irreversible/high-risk effects, not merely low model confidence.
- Restrict side-effect tools to explicit `approve`/`edit`/`reject` decisions; never use `respond` as rejection.

### Multi-agent

- Prefer one agent, then deterministic routing, then skills, then subagents.
- Use a router for one-shot classification, handoffs for user-facing state transitions, and subagents for centralized context isolation.
- Do not copy tutorial examples that combine untrusted web content, host file writes, and Python REPL without sandboxing.
- Do not use `eval()` as a calculator or tool implementation.
- Do not pass full worker histories to the parent; return validated summaries and refs.
- Pass `skills=[...]` explicitly to custom Deep Agents subagents; do not assume SDK directory discovery or skill inheritance.

## Verify the change

Run the smallest relevant set, then broaden:

```text
pytest test/unit/domain/test_runtime_contracts.py
pytest test/security/test_tool_gateway_policy.py
pytest test/security/test_model_gateway_privacy.py
pytest test/integration/test_runtime_state_machine.py test/integration/test_resume_exactly_once.py
pytest test/integration/test_approval_outbox_atomicity.py
pytest test/unit/kernel/test_subagent_runtime_manifest.py
pytest test/harness/test_harness_selfcheck.py
pytest -m e2e_loop
pytest -m awaiting_impl --collect-only
```

Also run `ruff check` and `mypy src` when Python source changes. Report any unavailable external dependency or timed-out suite; never weaken a sensor to get green.
