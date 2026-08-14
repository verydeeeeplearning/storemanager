```json
{
  "id": "LC-HITL-001",
  "title": "Resume Must Be Durable And Single-Use",
  "status": "adapted",
  "confidence": "high",
  "topic_tags": [
    "hitl_resume",
    "runtime_identity",
    "approval_outbox"
  ],
  "source_refs": [
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "docs/plans/PLAN_27_agent_runtime_orchestration_contract.md",
      "url": "",
      "title": "docs/plans/PLAN_27_agent_runtime_orchestration_contract.md",
      "evidence_role": "binding_contract",
      "line_or_section": "runtime state machine and resume nonce"
    },
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "src/domain/interfaces/ports.py",
      "url": "",
      "title": "src/domain/interfaces/ports.py",
      "evidence_role": "binding_contract",
      "line_or_section": "RunStateStore/Checkpointer/ApprovalGate"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/fault-tolerance-in-langgraph/article.md",
      "url": "https://www.langchain.com/blog/fault-tolerance-in-langgraph",
      "title": "fault-tolerance-in-langgraph",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_official_docs",
      "source_status": "docs_link_only",
      "local_path": "docs/llm.txt",
      "url": "https://docs.langchain.com/langsmith/human-in-the-loop-time-travel.md",
      "title": "Time travel using the server API",
      "evidence_role": "discovery",
      "line_or_section": "langsmith/human-in-the-loop-time-travel.md"
    },
    {
      "source_type": "langchain_official_docs",
      "source_status": "docs_link_only",
      "local_path": "docs/llm.txt",
      "url": "https://docs.langchain.com/langsmith/interrupt-concurrent.md",
      "title": "Interrupt concurrent",
      "evidence_role": "discovery",
      "line_or_section": "langsmith/interrupt-concurrent.md"
    }
  ],
  "local_contract_refs": [
    {
      "path": "src/domain/interfaces/ports.py",
      "contract": "RunStateStore, Checkpointer, ApprovalGate",
      "section": ""
    },
    {
      "path": "docs/plans/PLAN_27_agent_runtime_orchestration_contract.md",
      "contract": "resume_nonce and state machine",
      "section": ""
    },
    {
      "path": "TESTING.md",
      "contract": "P4 Kernel/HITL tests",
      "section": ""
    }
  ]
}
```

# Resume Must Be Durable And Single-Use

## Use When
Adding LangGraph interrupt, approval review, time travel, resume, cancellation, or long-running run recovery.

## Avoid When
The flow has no human decision point and can complete within one synchronous request without side effects.

## Problem
HITL that stores only chat text or UI state cannot survive retry, replay, crash, or concurrent approval. Store OS requires durable resume boundaries.

## Harness Pattern
Checkpoint before interrupt, store approval_request_id and resume_nonce, consume nonce once, checkpoint after resume, and resume with RuntimeIdentity versions pinned at run creation.

## Store OS Implementation Contract
RunStateStore transitions must be CAS based. Checkpointer records model/tool/policy/interrupt/resume/outbox boundaries. Approval resume must not mutate terminal parent runs or create a second side effect.

## Tests To Add Or Run
- pytest test/integration/test_runtime_state_machine.py
- pytest test/integration/test_resume_exactly_once.py
- pytest test/integration/test_approval_outbox_atomicity.py

## Failure Modes
- Resume nonce reused after network retry.
- Approver identity is parsed from prompt text instead of auth session.
- Checkpoint missing between approval and outbox enqueue.
- Rejected approval still dispatches a worker job.

## Agent Instruction
Do not implement from this card alone. First open the local contract refs, confirm the target test gate, and then use the LangChain source refs only as supporting harness evidence.
