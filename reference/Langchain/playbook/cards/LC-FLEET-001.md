```json
{
  "id": "LC-FLEET-001",
  "title": "Fleet/MCP/A2A Are Integration Surfaces, Not Policy Sources",
  "status": "candidate",
  "confidence": "low",
  "topic_tags": [
    "deployment_fleet",
    "mcp_a2a",
    "policy_snapshot"
  ],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/introducing-langsmith-fleet/article.md",
      "url": "https://www.langchain.com/blog/introducing-langsmith-fleet",
      "title": "introducing-langsmith-fleet",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/skills-in-langsmith-fleet/article.md",
      "url": "https://www.langchain.com/blog/skills-in-langsmith-fleet",
      "title": "skills-in-langsmith-fleet",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_official_docs",
      "source_status": "docs_link_only",
      "local_path": "docs/llm.txt",
      "url": "https://docs.langchain.com/langsmith/server-mcp.md",
      "title": "MCP endpoint in Agent Server",
      "evidence_role": "discovery",
      "line_or_section": "langsmith/server-mcp.md"
    },
    {
      "source_type": "langchain_official_docs",
      "source_status": "docs_link_only",
      "local_path": "docs/llm.txt",
      "url": "https://docs.langchain.com/langsmith/server-a2a.md",
      "title": "A2A endpoint in Agent Server",
      "evidence_role": "discovery",
      "line_or_section": "langsmith/server-a2a.md"
    }
  ],
  "local_contract_refs": [
    {
      "path": "src/domain/interfaces/ports.py",
      "contract": "ToolPolicyGateway and RuntimeIdentity",
      "section": ""
    }
  ]
}
```

# Fleet/MCP/A2A Are Integration Surfaces, Not Policy Sources

## Use When
Planning future external agent exposure, MCP tools, A2A endpoints, Fleet-style agent catalogs, or managed deployment.

## Avoid When
Implementing Phase 1 kernel invariants; local ports and tests come first.

## Problem
External agent surfaces are useful but can confuse product architecture with security authority.

## Harness Pattern
Treat Fleet/MCP/A2A as adapters behind Store OS RuntimeIdentity, PolicySnapshot, ToolPolicyGateway, and ModelGateway.

## Store OS Implementation Contract
No Fleet/MCP/A2A endpoint can bypass tenant scope, auth, tool policy, model privacy, or trace redaction.

## Tests To Add Or Run
- pytest test/security/test_tool_gateway_policy.py
- pytest test/security/test_connector_credentials.py

## Failure Modes
- Remote MCP tool bypasses local action risk tier.
- A2A identity is not mapped to RuntimeIdentity.

## Agent Instruction
Do not implement from this card alone. First open the local contract refs, confirm the target test gate, and then use the LangChain source refs only as supporting harness evidence.
