# Codex Reference Prompt Snippet

Before implementing a Store OS agent or harness boundary, consult `reference/Langchain/playbook/lookup.yml`.

Rules:
- Store OS tests, ports, and plans override this Playbook.
- Do not implement from a card until all `local_contract_refs` have been opened.
- `docs_link_only` sources are discovery only.
- Gateway, RLS, approval, redaction, and promotion controls must be code/test enforced, not prompt-only.
