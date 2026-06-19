# Reviewer Reference Prompt Snippet

Review harness changes against:
1. local Store OS contracts and tests,
2. Playbook local_contract_refs,
3. source evidence roles.

Block changes that use docs_link_only as implementation evidence or bypass ModelGatewayPort, ToolPolicyGateway, RLS, HITL, outbox, redaction, or eval promotion gates.
