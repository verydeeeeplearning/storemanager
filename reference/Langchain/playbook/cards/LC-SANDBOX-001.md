```json
{
  "id": "LC-SANDBOX-001",
  "title": "Sandbox Execution Must Be Capability Scoped",
  "status": "adapted",
  "confidence": "medium",
  "topic_tags": [
    "sandbox_execution",
    "tool_gateway",
    "policy_snapshot"
  ],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-to-choose-the-right-sandbox-for-your-agent/article.md",
      "url": "https://www.langchain.com/blog/how-to-choose-the-right-sandbox-for-your-agent",
      "title": "how-to-choose-the-right-sandbox-for-your-agent",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes/article.md",
      "url": "https://www.langchain.com/blog/how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes",
      "title": "how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/give-your-agents-an-interpreter/article.md",
      "url": "https://www.langchain.com/blog/give-your-agents-an-interpreter",
      "title": "give-your-agents-an-interpreter",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_official_docs",
      "source_status": "docs_link_only",
      "local_path": "docs/llm.txt",
      "url": "https://docs.langchain.com/langsmith/sandbox-permissions.md",
      "title": "Sandbox access permissions",
      "evidence_role": "discovery",
      "line_or_section": "langsmith/sandbox-permissions.md"
    }
  ],
  "local_contract_refs": [
    {
      "path": "docs/plans/PLAN_27_agent_runtime_orchestration_contract.md",
      "contract": "subagent/VFS/memory lifecycle",
      "section": ""
    },
    {
      "path": "TESTING.md",
      "contract": "isolation/credentials/subagent manifest tests",
      "section": ""
    }
  ]
}
```

# Sandbox Execution Must Be Capability Scoped

## Use When
Giving an agent code execution, browser/network access, file access, interpreter tools, or connector-authenticated workflows.

## Avoid When
The task only needs deterministic domain logic or a static driver call.

## Problem
A sandbox gives the agent power. Without scoped permissions and auth proxy boundaries, it becomes a hidden bypass around policy and tenant isolation.

## Harness Pattern
Treat sandbox access as a tool class governed by ToolPolicyGateway, PolicySnapshot, network/auth proxy policy, file scope, timeout, budget, and teardown.

## Store OS Implementation Contract
Sandbox tool envelopes must include tenant/run scoped roots, allowed service URLs, credential policy, execution timeout, artifact retention, and audit refs.

## Tests To Add Or Run
- pytest test/security/test_isolation_surfaces.py
- pytest test/security/test_connector_credentials.py
- pytest test/unit/kernel/test_subagent_runtime_manifest.py

## Failure Modes
- Sandbox can reach arbitrary network targets.
- Connector credentials are mounted outside policy.
- Generated files persist into OKF without proposal approval.

## Agent Instruction
Do not implement from this card alone. First open the local contract refs, confirm the target test gate, and then use the LangChain source refs only as supporting harness evidence.
