# Conflict And Evidence Policy

## Precedence
Store OS contracts/tests > official LangChain docs with local full content > 2026 LangChain blog full content > docs_link_only discovery.

## Forbidden Uses
- Do not infer API semantics from `docs/llm.txt` titles.
- Do not use a blog article as a binding Store OS security requirement.
- Do not use prompt instructions to replace `ToolPolicyGateway`, `ModelGatewayPort`, RLS, HITL, approval, or outbox checks.
- Do not let runtime VFS or memory write to OKF/state without proposal and approval.

## Required Evidence
Any implementation-ready card must include `local_contract_refs`. Any source with `source_status=docs_link_only` may only use `evidence_role=discovery`.
