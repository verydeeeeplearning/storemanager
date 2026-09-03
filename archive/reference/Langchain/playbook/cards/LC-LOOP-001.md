```json
{
  "id": "LC-LOOP-001",
  "title": "Harness Engineering Is Loop Engineering With Boundaries",
  "status": "adapted",
  "confidence": "medium",
  "topic_tags": [
    "loop_engineering",
    "subagents",
    "eval_promotion"
  ],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/the-art-of-loop-engineering/article.md",
      "url": "https://www.langchain.com/blog/the-art-of-loop-engineering",
      "title": "the-art-of-loop-engineering",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/improving-deep-agents-with-harness-engineering/article.md",
      "url": "https://www.langchain.com/blog/improving-deep-agents-with-harness-engineering",
      "title": "improving-deep-agents-with-harness-engineering",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/the-anatomy-of-an-agent-harness/article.md",
      "url": "https://www.langchain.com/blog/the-anatomy-of-an-agent-harness",
      "title": "the-anatomy-of-an-agent-harness",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "docs/specs/내가게매니저_제품기획서_v1.0.md",
      "url": "",
      "title": "docs/specs/내가게매니저_제품기획서_v1.0.md",
      "evidence_role": "binding_contract",
      "line_or_section": "Observe/Decide/Act/Learn"
    }
  ],
  "local_contract_refs": [
    {
      "path": "TESTING.md",
      "contract": "capability loop tests",
      "section": ""
    },
    {
      "path": "docs/specs/내가게매니저_제품기획서_v1.0.md",
      "contract": "Store OS loop model",
      "section": ""
    }
  ]
}
```

# Harness Engineering Is Loop Engineering With Boundaries

## Use When
Designing an agent capability loop such as EXE-01, MON-03, PEO-01, or MON-02.

## Avoid When
The flow is a deterministic calculation that should stay outside the LLM loop.

## Problem
Agent loops degrade when observe/decide/act/learn steps are implicit. Store OS needs capability loops that are observable and testable.

## Harness Pattern
Make Observe, Decide, Act, Learn explicit. Decide may use deepagents planning; Act always crosses tool/model gateways; Learn proposes improvements through eval/promotion.

## Store OS Implementation Contract
Each capability must define state inputs, tools, risk tiers, HITL gates, outbox outputs, eval samples, trace schema, and rollback story.

## Tests To Add Or Run
- pytest -m e2e_loop
- pytest test/e2e/test_exe01_loop.py
- pytest test/e2e/test_mon03_loop.py

## Failure Modes
- Agent chooses actions without risk tier mapping.
- Learn step writes directly to prompt/OKF.
- Capability lacks a replayable trace/eval sample.

## Agent Instruction
Do not implement from this card alone. First open the local contract refs, confirm the target test gate, and then use the LangChain source refs only as supporting harness evidence.
