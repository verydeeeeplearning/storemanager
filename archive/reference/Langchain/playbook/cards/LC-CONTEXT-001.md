```json
{
  "id": "LC-CONTEXT-001",
  "title": "Context And Memory Are Runtime Inputs, Not Automatic State Writes",
  "status": "adapted",
  "confidence": "medium",
  "topic_tags": [
    "context_memory_vfs",
    "loop_engineering",
    "eval_promotion"
  ],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/context-management-for-deepagents/article.md",
      "url": "https://www.langchain.com/blog/context-management-for-deepagents",
      "title": "context-management-for-deepagents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/autonomous-context-compression/article.md",
      "url": "https://www.langchain.com/blog/autonomous-context-compression",
      "title": "autonomous-context-compression",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/your-harness-your-memory/article.md",
      "url": "https://www.langchain.com/blog/your-harness-your-memory",
      "title": "your-harness-your-memory",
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
      "line_or_section": "KnowledgeContext/OKFSearchResult"
    }
  ],
  "local_contract_refs": [
    {
      "path": "src/domain/interfaces/ports.py",
      "contract": "KnowledgeContext and OKFPort",
      "section": ""
    },
    {
      "path": "docs/plans/PLAN_27_agent_runtime_orchestration_contract.md",
      "contract": "VFS/memory cannot become OKF without approval",
      "section": ""
    }
  ]
}
```

# Context And Memory Are Runtime Inputs, Not Automatic State Writes

## Use When
Adding context retrieval, memory, VFS, autonomous context compression, or OKF update proposals.

## Avoid When
The data is authoritative domain state that must be written through a domain command.

## Problem
Agent memory improves harness performance but can pollute tenant knowledge if it writes without review.

## Harness Pattern
Separate runtime context, VFS scratch state, curated OKF knowledge, and production state. Agents may propose memory/OKF updates; approval commits them.

## Store OS Implementation Contract
KnowledgeContext must expose trust level, review status, sensitivity, injection policy, freshness, and citations. VFS/memory writes must be propose_only unless explicitly approved.

## Tests To Add Or Run
- pytest test/unit/kernel/test_subagent_runtime_manifest.py
- pytest test/integration/test_okf_adapter.py
- pytest test/security/test_prompt_injection.py

## Failure Modes
- Prompt injection in retrieved content changes policy.
- Runtime scratch file becomes tenant memory without review.
- Stale context is cited as official policy.

## Agent Instruction
Do not implement from this card alone. First open the local contract refs, confirm the target test gate, and then use the LangChain source refs only as supporting harness evidence.
