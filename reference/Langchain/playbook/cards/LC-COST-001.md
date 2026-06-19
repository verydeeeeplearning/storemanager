```json
{
  "id": "LC-COST-001",
  "title": "Cost Predictability Is A Runtime Contract",
  "status": "adapted",
  "confidence": "medium",
  "topic_tags": [
    "cost_budget",
    "model_gateway",
    "eval_promotion"
  ],
  "source_refs": [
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
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/building-a-100x-cheaper-trace-judge-with-fireworks/article.md",
      "url": "https://www.langchain.com/blog/building-a-100x-cheaper-trace-judge-with-fireworks",
      "title": "building-a-100x-cheaper-trace-judge-with-fireworks",
      "evidence_role": "pattern",
      "line_or_section": "article"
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
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "src/domain/interfaces/ports.py",
      "url": "",
      "title": "src/domain/interfaces/ports.py",
      "evidence_role": "binding_contract",
      "line_or_section": "TokenBudget/RuntimeControlKnobs/PolicySnapshot"
    }
  ],
  "local_contract_refs": [
    {
      "path": "src/domain/interfaces/ports.py",
      "contract": "TokenBudget, RuntimeControlKnobs",
      "section": ""
    },
    {
      "path": "TESTING.md",
      "contract": "runtime budgets/cost tests",
      "section": ""
    }
  ]
}
```

# Cost Predictability Is A Runtime Contract

## Use When
Adding budget caps, model routing, judges, retries, background review, or large context workflows.

## Avoid When
No LLM/tool budget is consumed.

## Problem
Agent reliability work can silently multiply token, judge, sandbox, and trace costs.

## Harness Pattern
Budget every run at RuntimeControlKnobs and ModelGateway; make cheaper judges and sampling policies explicit; stop on budget_exhausted.

## Store OS Implementation Contract
TokenBudget, budget_caps, eval_sampling_policy, trace retention, max_turns, max_tool_calls, and max_runtime_ms must be part of policy/runtime state.

## Tests To Add Or Run
- pytest test/unit/kernel/test_run_budgets.py
- pytest test/unit/observability/test_cost_budget.py

## Failure Modes
- Judge runs every trace with no sampling cap.
- Retry loop ignores max_runtime_ms.
- Provider switch changes unit economics without policy update.

## Agent Instruction
Do not implement from this card alone. First open the local contract refs, confirm the target test gate, and then use the LangChain source refs only as supporting harness evidence.
