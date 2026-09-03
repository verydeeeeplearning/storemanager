```json
{
  "id": "LC-TRACE-001",
  "title": "Traces Are Product Evidence, But Must Be Redacted",
  "status": "adapted",
  "confidence": "medium",
  "topic_tags": [
    "trace_redaction",
    "eval_promotion",
    "runtime_identity"
  ],
  "source_refs": [
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "TESTING.md",
      "url": "",
      "title": "TESTING.md",
      "evidence_role": "binding_contract",
      "line_or_section": "trace/privacy/readiness tests"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/from-traces-to-insights-understanding-agent-behavior-at-scale/article.md",
      "url": "https://www.langchain.com/blog/from-traces-to-insights-understanding-agent-behavior-at-scale",
      "title": "from-traces-to-insights-understanding-agent-behavior-at-scale",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/in-software-the-code-documents-the-app-in-ai-the-traces-do/article.md",
      "url": "https://www.langchain.com/blog/in-software-the-code-documents-the-app-in-ai-the-traces-do",
      "title": "in-software-the-code-documents-the-app-in-ai-the-traces-do",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/agent-observability-needs-feedback-to-power-learning/article.md",
      "url": "https://www.langchain.com/blog/agent-observability-needs-feedback-to-power-learning",
      "title": "agent-observability-needs-feedback-to-power-learning",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_official_docs",
      "source_status": "docs_link_only",
      "local_path": "docs/llm.txt",
      "url": "https://docs.langchain.com/langsmith/otel-gateway-trace-redaction.md",
      "title": "Redact sensitive data with the OpenTelemetry Gateway architecture",
      "evidence_role": "discovery",
      "line_or_section": "langsmith/otel-gateway-trace-redaction.md"
    }
  ],
  "local_contract_refs": [
    {
      "path": "src/domain/interfaces/ports.py",
      "contract": "RuntimeIdentity.trace_id, PolicySnapshot trace refs",
      "section": ""
    },
    {
      "path": "TESTING.md",
      "contract": "trace redaction and agent span tests",
      "section": ""
    }
  ]
}
```

# Traces Are Product Evidence, But Must Be Redacted

## Use When
Designing traces, spans, feedback collection, annotation queues, evaluator inputs, or support diagnostics.

## Avoid When
The data cannot be safely redacted or retained under tenant policy.

## Problem
Agent behavior is only debuggable through traces, but Store OS contains staff, sales, schedule, labor, and possible tax data.

## Harness Pattern
Emit structured trace refs and metadata from every boundary, store raw payloads behind payload_ref, apply redaction before trace export, and separate metrics_only/redacted/debug/eval trace policies.

## Store OS Implementation Contract
RuntimeIdentity.trace_id and ModelRequest.trace_policy must propagate to model, tool, review, and outbox jobs. Redaction policy ref must be pinned in PolicySnapshot.

## Tests To Add Or Run
- pytest test/security/test_trace_redaction.py
- pytest test/integration/test_agent_trace_spans.py
- pytest test/unit/observability/test_trace_schema.py

## Failure Modes
- Trace contains raw PII instead of payload_ref.
- Eval trace is retained under debug retention policy.
- Span nesting hides tool authorization decision.

## Agent Instruction
Do not implement from this card alone. First open the local contract refs, confirm the target test gate, and then use the LangChain source refs only as supporting harness evidence.
