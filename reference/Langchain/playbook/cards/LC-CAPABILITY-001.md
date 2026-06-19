```json
{
  "id": "LC-CAPABILITY-001",
  "title": "Every Capability Needs A Harness Contract",
  "status": "adapted",
  "confidence": "medium",
  "topic_tags": [
    "capability_template",
    "loop_engineering",
    "tool_gateway",
    "eval_promotion"
  ],
  "source_refs": [
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "TESTING.md",
      "url": "",
      "title": "TESTING.md",
      "evidence_role": "binding_contract",
      "line_or_section": "capability loop mapping"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents",
      "title": "building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents",
      "evidence_role": "case_study",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/customers-kensho/article.md",
      "url": "https://www.langchain.com/blog/customers-kensho",
      "title": "customers-kensho",
      "evidence_role": "case_study",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/building-multi-agent-applications-with-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/building-multi-agent-applications-with-deep-agents",
      "title": "building-multi-agent-applications-with-deep-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "local_contract_refs": [
    {
      "path": "TESTING.md",
      "contract": "capability loop test table",
      "section": ""
    },
    {
      "path": "docs/plans/PLAN_25_phase1_wbs.md",
      "contract": "Phase 1 WBS runtime work",
      "section": ""
    }
  ]
}
```

# Every Capability Needs A Harness Contract

## Use When
Starting or reviewing a Store OS capability such as EXE-01 manual check, MON-03 grant hunter, PEO-01 scheduler, or MON-02 margin report.

## Avoid When
The work is a low-level port or infrastructure primitive with no user-facing capability loop.

## Problem
Capabilities become inconsistent when each one invents its own loop, approval, trace, eval, and risk model.

## Harness Pattern
Use one capability template: inputs, actors, autonomy level, risk tiers, tools, model calls, HITL, outbox, traces, evals, fixtures, and rollback.

## Store OS Implementation Contract
Capability specs must map to TESTING.md unit/integration/e2e_loop targets and must not increase autonomy beyond product constraints.

## Tests To Add Or Run
- pytest -m e2e_loop
- pytest test/unit/domain/test_runtime_contracts.py

## Failure Modes
- Capability has no approval threshold.
- No eval sample for success/failure.
- Risk tier is described in prose only.

## Agent Instruction
Do not implement from this card alone. First open the local contract refs, confirm the target test gate, and then use the LangChain source refs only as supporting harness evidence.
