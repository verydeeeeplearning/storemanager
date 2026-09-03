```json
{
  "id": "LC-EVAL-001",
  "title": "Harness Improvement Requires Eval Gates, Not Trace-Only Learning",
  "status": "adapted",
  "confidence": "high",
  "topic_tags": [
    "eval_promotion",
    "trace_redaction",
    "loop_engineering"
  ],
  "source_refs": [
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "docs/plans/PLAN_11_eval_promotion.md",
      "url": "",
      "title": "docs/plans/PLAN_11_eval_promotion.md",
      "evidence_role": "binding_contract",
      "line_or_section": "promotion gates"
    },
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "TESTING.md",
      "url": "",
      "title": "TESTING.md",
      "evidence_role": "binding_contract",
      "line_or_section": "PLAN_06 P4 promotion tests"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/agent-evaluation-readiness-checklist/article.md",
      "url": "https://www.langchain.com/blog/agent-evaluation-readiness-checklist",
      "title": "agent-evaluation-readiness-checklist",
      "evidence_role": "pattern",
      "line_or_section": "article"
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
      "local_path": "reference/Langchain/articles/introducing-rubrics-for-deepagents/article.md",
      "url": "https://www.langchain.com/blog/introducing-rubrics-for-deepagents",
      "title": "introducing-rubrics-for-deepagents",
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
    }
  ],
  "local_contract_refs": [
    {
      "path": "docs/plans/PLAN_11_eval_promotion.md",
      "contract": "dataset, threshold, approval, rollback",
      "section": ""
    },
    {
      "path": "TESTING.md",
      "contract": "promotion/readiness tests",
      "section": ""
    },
    {
      "path": "src/domain/interfaces/ports.py",
      "contract": "ReviewJob and RuntimeIdentity trace_refs",
      "section": ""
    }
  ]
}
```

# Harness Improvement Requires Eval Gates, Not Trace-Only Learning

## Use When
Improving prompts, rubrics, skills, tools, model routing, context policy, or agent versions from observed runs.

## Avoid When
The change lacks a dataset, measurable rubric, replay identity, rollback path, or admin approval.

## Problem
A trace stream can reveal behavior, but letting it directly mutate production memory or prompts creates tenant contamination and unreviewed regressions.

## Harness Pattern
Convert traces into candidate datasets, run rubrics/judges/backtests, require statistical gates and admin approval, then promote pinned versions with rollback.

## Store OS Implementation Contract
Promotion must pin RuntimeIdentity versions, dataset refs, trace refs, policy refs, evaluator versions, and approval records. VFS/memory may only propose improvements; OKF/state writes require approval.

## Tests To Add Or Run
- pytest test/integration/test_promotion.py
- pytest test/integration/test_quality_readiness.py
- pytest test/integration/test_eval_sampling_retention.py

## Failure Modes
- Trace-only learning modifies production prompt or OKF.
- Evaluator is not audited or calibrated with human examples.
- Promotion ignores tenant isolation.
- Rollback cannot replay the old graph/prompt/model/tool registry versions.

## Agent Instruction
Do not implement from this card alone. First open the local contract refs, confirm the target test gate, and then use the LangChain source refs only as supporting harness evidence.
