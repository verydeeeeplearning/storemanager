```json
{
  "id": "LC-GATEWAY-001",
  "title": "Approval/Outbox Is A Runtime Boundary",
  "status": "adapted",
  "confidence": "high",
  "topic_tags": [
    "tool_gateway",
    "approval_outbox",
    "runtime_identity",
    "policy_snapshot"
  ],
  "source_refs": [
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "docs/plans/PLAN_27_agent_runtime_orchestration_contract.md",
      "url": "",
      "title": "docs/plans/PLAN_27_agent_runtime_orchestration_contract.md",
      "evidence_role": "binding_contract",
      "line_or_section": "Tasks 2-3"
    },
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "src/domain/interfaces/ports.py",
      "url": "",
      "title": "src/domain/interfaces/ports.py",
      "evidence_role": "binding_contract",
      "line_or_section": "ToolCallEnvelope/ToolDecision/SideEffectJob"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/better-harness-a-recipe-for-harness-hill-climbing-with-evals/article.md",
      "url": "https://www.langchain.com/blog/better-harness-a-recipe-for-harness-hill-climbing-with-evals",
      "title": "better-harness-a-recipe-for-harness-hill-climbing-with-evals",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-to-build-a-custom-agent-harness/article.md",
      "url": "https://www.langchain.com/blog/how-to-build-a-custom-agent-harness",
      "title": "how-to-build-a-custom-agent-harness",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_official_docs",
      "source_status": "docs_link_only",
      "local_path": "docs/llm.txt",
      "url": "https://docs.langchain.com/langsmith/add-human-in-the-loop.md",
      "title": "Human-in-the-loop using server API",
      "evidence_role": "discovery",
      "line_or_section": "langsmith/add-human-in-the-loop.md"
    }
  ],
  "local_contract_refs": [
    {
      "path": "src/domain/interfaces/ports.py",
      "contract": "ToolPolicyGateway, ToolDecision, SideEffectJob",
      "section": ""
    },
    {
      "path": "TESTING.md",
      "contract": "P5/P6 gateway and outbox tests",
      "section": ""
    },
    {
      "path": "docs/plans/PLAN_27_agent_runtime_orchestration_contract.md",
      "contract": "approval/outbox atomicity",
      "section": ""
    }
  ]
}
```

# Approval/Outbox Is A Runtime Boundary

## Use When
Implementing any R3/R4 action, write-path, external side effect, notification, commit tool, or approval resume.

## Avoid When
The operation is a pure R0/R1 read with no external state mutation and no privileged data transfer.

## Problem
Agent harnesses fail when tool execution, approval, and side effects are scattered across graph nodes. Store OS needs a single runtime boundary where every tool call is authorized, previewed, staged, approved, audited, and dispatched idempotently.

## Harness Pattern
Treat ToolPolicyGateway as the syscall boundary. The graph proposes intent; the gateway returns ToolDecision; approval stores preview and resume nonce; outbox dispatches only after approval.

## Store OS Implementation Contract
ToolCallEnvelope must carry RuntimeIdentity, action_risk_tier, policy_version, idempotency_key, schema refs, and payload refs. ToolDecision must expose preview_ref, required_approval_role, audit_ref, rate limit, sanitizer, schema, and degraded reason. SideEffectJob must carry identity, approval_request_id, action_risk_tier, policy_version, and idempotency_key.

## Tests To Add Or Run
- pytest test/security/test_tool_gateway_policy.py
- pytest test/integration/test_approval_outbox_atomicity.py
- pytest test/integration/test_outbox_idempotency.py

## Failure Modes
- Tool adapter bypasses gateway and commits directly.
- Duplicate HITL resume creates duplicate outbox rows.
- Approval preview and dispatched payload diverge.
- Idempotency is global instead of tenant scoped.

## Agent Instruction
Do not implement from this card alone. First open the local contract refs, confirm the target test gate, and then use the LangChain source refs only as supporting harness evidence.
