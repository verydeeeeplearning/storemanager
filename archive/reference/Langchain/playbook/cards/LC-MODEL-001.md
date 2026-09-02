```json
{
  "id": "LC-MODEL-001",
  "title": "ModelGateway Is The Privacy And Cost Boundary",
  "status": "adapted",
  "confidence": "high",
  "topic_tags": [
    "model_gateway",
    "policy_snapshot",
    "trace_redaction",
    "cost_budget"
  ],
  "source_refs": [
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "src/domain/interfaces/ports.py",
      "url": "",
      "title": "src/domain/interfaces/ports.py",
      "evidence_role": "binding_contract",
      "line_or_section": "ModelGatewayPort/ModelRequest/PrivacyDecision"
    },
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "docs/plans/PLAN_27_agent_runtime_orchestration_contract.md",
      "url": "",
      "title": "docs/plans/PLAN_27_agent_runtime_orchestration_contract.md",
      "evidence_role": "binding_contract",
      "line_or_section": "ModelGateway and PolicySnapshot"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/model-neutrality/article.md",
      "url": "https://www.langchain.com/blog/model-neutrality",
      "title": "model-neutrality",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-we-made-coding-agent-spend-predictable/article.md",
      "url": "https://www.langchain.com/blog/how-we-made-coding-agent-spend-predictable",
      "title": "how-we-made-coding-agent-spend-predictable",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_official_docs",
      "source_status": "docs_link_only",
      "local_path": "docs/llm.txt",
      "url": "https://docs.langchain.com/langsmith/llm-gateway-redaction.md",
      "title": "PII and secrets redaction",
      "evidence_role": "discovery",
      "line_or_section": "langsmith/llm-gateway-redaction.md"
    }
  ],
  "local_contract_refs": [
    {
      "path": "src/domain/interfaces/ports.py",
      "contract": "ModelGatewayPort, ModelRequest, PrivacyDecision",
      "section": ""
    },
    {
      "path": "TESTING.md",
      "contract": "model privacy, trace redaction, cost tests",
      "section": ""
    }
  ]
}
```

# ModelGateway Is The Privacy And Cost Boundary

## Use When
Adding any LLM, vision, classifier, judge, embedding, model router, or provider call.

## Avoid When
No model call is made.

## Problem
Provider calls leak cost and sensitive data when made directly from graph nodes or tool adapters.

## Harness Pattern
Route all model calls through ModelGatewayPort with PrivacyDecision, TokenBudget, PolicySnapshot, redaction profile, trace policy, and provider allowlist.

## Store OS Implementation Contract
ModelRequest must declare purpose, data_class, pii_categories, consent, legal_basis, redaction_profile, trace_policy, eval_sampling_policy, retention_class, provider_allowlist, model_policy_version, prompt_ref, and payload refs.

## Tests To Add Or Run
- pytest test/security/test_model_gateway_privacy.py
- pytest test/security/test_trace_redaction.py
- pytest test/unit/observability/test_cost_budget.py

## Failure Modes
- Raw payload reaches provider despite restricted data class.
- Trace policy is debug_trace for production PII.
- Model routing ignores tenant policy.
- Cost cap is checked after request execution.

## Agent Instruction
Do not implement from this card alone. First open the local contract refs, confirm the target test gate, and then use the LangChain source refs only as supporting harness evidence.
