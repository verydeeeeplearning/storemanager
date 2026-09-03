```json
{
  "id": "PB-00-runtime-harness-architecture",
  "title": "Runtime Harness Architecture",
  "status": "adapted",
  "topic_tags": [
    "runtime_identity",
    "tool_gateway",
    "model_gateway",
    "loop_engineering"
  ],
  "local_contract_refs": [
    {
      "path": "src/domain/interfaces/ports.py",
      "contract": "runtime ports"
    },
    {
      "path": "TESTING.md",
      "contract": "test gates"
    },
    {
      "path": "docs/plans/PLAN_27_agent_runtime_orchestration_contract.md",
      "contract": "runtime orchestration"
    }
  ],
  "generated_at": "2026-06-19T01:58:50.693009+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Runtime Harness Architecture

## Purpose
This chapter turns LangChain 2026 harness patterns into Store OS implementation guidance. It is advisory. Binding behavior comes from Store OS plans, ports, and tests.

## Store OS Decision
Keep LangGraph and deepagents as the orchestration backbone, but put the enforceable contract at runtime boundaries: RuntimeIdentity, PolicySnapshot, ModelGatewayPort, ToolPolicyGateway, durable state, HITL resume, outbox, redaction, and eval promotion.

## Harness Engineering Rule
A harness is not just a graph. A harness is the contract around the graph: what context enters, what tools may execute, which model can see which data, how human review resumes, how traces become evals, and how improvements are promoted.

## Implementation Shape
- Define the boundary in typed ports before wiring a graph node.
- Pin RuntimeIdentity and PolicySnapshot at run creation.
- Make model calls cross ModelGatewayPort and tool calls cross ToolPolicyGateway.
- Store payloads by ref where sensitivity, replay, or trace retention matters.
- Checkpoint before and after boundary events.
- Convert learning into proposals and promotion gates, not direct production mutation.

## Related Cards
- LC-GATEWAY-001
- LC-HITL-001
- LC-EVAL-001
- LC-MODEL-001
- LC-TRACE-001
- LC-SANDBOX-001
- LC-CONTEXT-001
- LC-LOOP-001
- LC-COST-001
- LC-RLS-001
- LC-CAPABILITY-001

## Tests
- `pytest test/security/test_model_gateway_privacy.py`
- `pytest test/security/test_trace_redaction.py`

## Failure Modes
- Treating a LangChain article as a binding API contract.
- Using docs_link_only links as implementation evidence.
- Adding prompt guidance without a matching code/test boundary.
- Allowing a capability to define its own approval, trace, or eval semantics.
- Letting traces or VFS memory directly mutate production OKF/state.

## Source Routing
- Start with `source-map/store-os-map.md` to find local binding contracts.
- Use `cards/index.jsonl` to find accepted/adapted patterns.
- Use `source-map/article-map.jsonl` for 2026 blog full-content evidence.
- Use `source-map/docs-map.jsonl` only for official-doc discovery unless a full document is cached locally.

## Open Questions
- Which official LangChain docs should be cached as full local content before implementation?
- Which Store OS capability should be the first end-to-end harness pilot?
- Which eval datasets are required before moving a card from adapted to accepted?
