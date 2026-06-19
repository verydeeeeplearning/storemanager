```json
{
  "id": "LC-RLS-001",
  "title": "Tenant Isolation Is A Code Boundary, Not A Prompt Instruction",
  "status": "adapted",
  "confidence": "high",
  "topic_tags": [
    "rls_multitenancy",
    "runtime_identity",
    "policy_snapshot"
  ],
  "source_refs": [
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "AGENTS.md",
      "url": "",
      "title": "AGENTS.md",
      "evidence_role": "binding_contract",
      "line_or_section": "prompt is not permission enforcement"
    },
    {
      "source_type": "store_os_repo",
      "source_status": "local_contract",
      "local_path": "src/domain/interfaces/ports.py",
      "url": "",
      "title": "src/domain/interfaces/ports.py",
      "evidence_role": "binding_contract",
      "line_or_section": "TenantScope/StateRepository"
    },
    {
      "source_type": "langchain_official_docs",
      "source_status": "docs_link_only",
      "local_path": "docs/llm.txt",
      "url": "https://docs.langchain.com/langsmith/auth.md",
      "title": "Authentication & access control",
      "evidence_role": "discovery",
      "line_or_section": "langsmith/auth.md"
    }
  ],
  "local_contract_refs": [
    {
      "path": "src/domain/interfaces/ports.py",
      "contract": "TenantScope and StateRepository",
      "section": ""
    },
    {
      "path": "TESTING.md",
      "contract": "RLS/cross-tenant/security tests",
      "section": ""
    }
  ]
}
```

# Tenant Isolation Is A Code Boundary, Not A Prompt Instruction

## Use When
Adding state repository calls, Supabase access, connector data, trace querying, or shared evaluator datasets.

## Avoid When
The artifact is global public reference data with no tenant ownership.

## Problem
Prompt-level tenant isolation is not isolation. Store OS must fail closed at repository, policy, and test layers.

## Harness Pattern
Every state operation carries TenantScope and RuntimeIdentity. Phase 1 uses backend-mediated GUC/direct-disabled policy; later JWT direct paths need separate tests.

## Store OS Implementation Contract
StateRepository requires TenantScope. PolicySnapshot tenant_id must match RuntimeIdentity. Tests must cover missing tenant, cross-tenant reads, and direct path behavior.

## Tests To Add Or Run
- pytest test/security/test_jwt_rls.py
- pytest test/security/test_cross_tenant.py
- pytest test/integration/test_rls_isolation.py

## Failure Modes
- Tenant id parsed from natural language.
- Eval dataset mixes tenants.
- Trace search returns cross-tenant runs.

## Agent Instruction
Do not implement from this card alone. First open the local contract refs, confirm the target test gate, and then use the LangChain source refs only as supporting harness evidence.
