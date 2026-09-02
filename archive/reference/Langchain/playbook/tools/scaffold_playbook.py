#!/usr/bin/env python3
"""Generate the Store OS LangChain Harness Engineering Playbook."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from textwrap import dedent

GENERATOR_VERSION = "langchain-playbook-tools/0.1.0"
ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[4]
NOW = datetime.now(timezone.utc).isoformat()


def write(path: str, content: str) -> None:
    target = ROOT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(dedent(content).lstrip(), encoding="utf-8", newline="\n")


def write_json(path: str, obj: object) -> None:
    target = ROOT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def write_jsonl(path: str, rows: list[dict]) -> None:
    target = ROOT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def write_raw(path: str, content: str) -> None:
    """Write content verbatim (no dedent/lstrip) so handbook prose keeps exact bytes."""
    target = ROOT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")


def write_if_missing(path: str, content: str) -> bool:
    """Create-if-missing writer. Returns False (and writes nothing) if the file exists,
    so author-owned handbook bodies are never clobbered on scaffold re-run."""
    target = ROOT / path
    if target.exists():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")
    return True


def source_blog(slug: str, role: str = "pattern") -> dict:
    return {
        "source_type": "langchain_blog_2026",
        "source_status": "local_full_content",
        "local_path": f"archive/reference/Langchain/articles/{slug}/article.md",
        "url": f"https://www.langchain.com/blog/{slug}",
        "title": slug,
        "evidence_role": role,
        "line_or_section": "article",
    }


def source_contract(path: str, role: str = "binding_contract", section: str = "repo contract") -> dict:
    return {
        "source_type": "store_os_repo",
        "source_status": "local_contract",
        "local_path": path,
        "url": "",
        "title": path,
        "evidence_role": role,
        "line_or_section": section,
    }


def source_docs(url_path: str, title: str) -> dict:
    return {
        "source_type": "langchain_official_docs",
        "source_status": "docs_link_only",
        "local_path": "docs/llm.txt",
        "url": f"https://docs.langchain.com/{url_path}",
        "title": title,
        "evidence_role": "discovery",
        "line_or_section": url_path,
    }


def local_ref(path: str, contract: str, section: str = "") -> dict:
    return {"path": path, "contract": contract, "section": section}


CARDS = [
    {
        "id": "LC-GATEWAY-001",
        "title": "Approval/Outbox Is A Runtime Boundary",
        "status": "adapted",
        "confidence": "high",
        "topic_tags": ["tool_gateway", "approval_outbox", "runtime_identity", "policy_snapshot"],
        "use_when": "Implementing any R3/R4 action, write-path, external side effect, notification, commit tool, or approval resume.",
        "avoid_when": "The operation is a pure R0/R1 read with no external state mutation and no privileged data transfer.",
        "problem": "Agent harnesses fail when tool execution, approval, and side effects are scattered across graph nodes. Store OS needs a single runtime boundary where every tool call is authorized, previewed, staged, approved, audited, and dispatched idempotently.",
        "pattern": "Treat ToolPolicyGateway as the syscall boundary. The graph proposes intent; the gateway returns ToolDecision; approval stores preview and resume nonce; outbox dispatches only after approval.",
        "implementation_contract": "ToolCallEnvelope must carry RuntimeIdentity, action_risk_tier, policy_version, idempotency_key, schema refs, and payload refs. ToolDecision must expose preview_ref, required_approval_role, audit_ref, rate limit, sanitizer, schema, and degraded reason. SideEffectJob must carry identity, approval_request_id, action_risk_tier, policy_version, and idempotency_key.",
        "tests_to_add_or_run": [
            "pytest test/security/test_tool_gateway_policy.py",
            "pytest test/integration/test_approval_outbox_atomicity.py",
            "pytest test/integration/test_outbox_idempotency.py",
        ],
        "failure_modes": [
            "Tool adapter bypasses gateway and commits directly.",
            "Duplicate HITL resume creates duplicate outbox rows.",
            "Approval preview and dispatched payload diverge.",
            "Idempotency is global instead of tenant scoped.",
        ],
        "source_refs": [
            source_contract("docs/plans/PLAN_27_agent_runtime_orchestration_contract.md", "binding_contract", "Tasks 2-3"),
            source_contract("src/domain/interfaces/ports.py", "binding_contract", "ToolCallEnvelope/ToolDecision/SideEffectJob"),
            source_blog("better-harness-a-recipe-for-harness-hill-climbing-with-evals", "pattern"),
            source_blog("how-to-build-a-custom-agent-harness", "pattern"),
            source_docs("langsmith/add-human-in-the-loop.md", "Human-in-the-loop using server API"),
        ],
        "local_contract_refs": [
            local_ref("src/domain/interfaces/ports.py", "ToolPolicyGateway, ToolDecision, SideEffectJob"),
            local_ref("TESTING.md", "P5/P6 gateway and outbox tests"),
            local_ref("docs/plans/PLAN_27_agent_runtime_orchestration_contract.md", "approval/outbox atomicity"),
        ],
    },
    {
        "id": "LC-HITL-001",
        "title": "Resume Must Be Durable And Single-Use",
        "status": "adapted",
        "confidence": "high",
        "topic_tags": ["hitl_resume", "runtime_identity", "approval_outbox"],
        "use_when": "Adding LangGraph interrupt, approval review, time travel, resume, cancellation, or long-running run recovery.",
        "avoid_when": "The flow has no human decision point and can complete within one synchronous request without side effects.",
        "problem": "HITL that stores only chat text or UI state cannot survive retry, replay, crash, or concurrent approval. Store OS requires durable resume boundaries.",
        "pattern": "Checkpoint before interrupt, store approval_request_id and resume_nonce, consume nonce once, checkpoint after resume, and resume with RuntimeIdentity versions pinned at run creation.",
        "implementation_contract": "RunStateStore transitions must be CAS based. Checkpointer records model/tool/policy/interrupt/resume/outbox boundaries. Approval resume must not mutate terminal parent runs or create a second side effect.",
        "tests_to_add_or_run": [
            "pytest test/integration/test_runtime_state_machine.py",
            "pytest test/integration/test_resume_exactly_once.py",
            "pytest test/integration/test_approval_outbox_atomicity.py",
        ],
        "failure_modes": [
            "Resume nonce reused after network retry.",
            "Approver identity is parsed from prompt text instead of auth session.",
            "Checkpoint missing between approval and outbox enqueue.",
            "Rejected approval still dispatches a worker job.",
        ],
        "source_refs": [
            source_contract("docs/plans/PLAN_27_agent_runtime_orchestration_contract.md", "binding_contract", "runtime state machine and resume nonce"),
            source_contract("src/domain/interfaces/ports.py", "binding_contract", "RunStateStore/Checkpointer/ApprovalGate"),
            source_blog("fault-tolerance-in-langgraph", "pattern"),
            source_docs("langsmith/human-in-the-loop-time-travel.md", "Time travel using the server API"),
            source_docs("langsmith/interrupt-concurrent.md", "Interrupt concurrent"),
        ],
        "local_contract_refs": [
            local_ref("src/domain/interfaces/ports.py", "RunStateStore, Checkpointer, ApprovalGate"),
            local_ref("docs/plans/PLAN_27_agent_runtime_orchestration_contract.md", "resume_nonce and state machine"),
            local_ref("TESTING.md", "P4 Kernel/HITL tests"),
        ],
    },
    {
        "id": "LC-EVAL-001",
        "title": "Harness Improvement Requires Eval Gates, Not Trace-Only Learning",
        "status": "adapted",
        "confidence": "high",
        "topic_tags": ["eval_promotion", "trace_redaction", "loop_engineering"],
        "use_when": "Improving prompts, rubrics, skills, tools, model routing, context policy, or agent versions from observed runs.",
        "avoid_when": "The change lacks a dataset, measurable rubric, replay identity, rollback path, or admin approval.",
        "problem": "A trace stream can reveal behavior, but letting it directly mutate production memory or prompts creates tenant contamination and unreviewed regressions.",
        "pattern": "Convert traces into candidate datasets, run rubrics/judges/backtests, require statistical gates and admin approval, then promote pinned versions with rollback.",
        "implementation_contract": "Promotion must pin RuntimeIdentity versions, dataset refs, trace refs, policy refs, evaluator versions, and approval records. VFS/memory may only propose improvements; OKF/state writes require approval.",
        "tests_to_add_or_run": [
            "pytest test/integration/test_promotion.py",
            "pytest test/integration/test_quality_readiness.py",
            "pytest test/integration/test_eval_sampling_retention.py",
        ],
        "failure_modes": [
            "Trace-only learning modifies production prompt or OKF.",
            "Evaluator is not audited or calibrated with human examples.",
            "Promotion ignores tenant isolation.",
            "Rollback cannot replay the old graph/prompt/model/tool registry versions.",
        ],
        "source_refs": [
            source_contract("docs/plans/PLAN_11_eval_promotion.md", "binding_contract", "promotion gates"),
            source_contract("TESTING.md", "binding_contract", "PLAN_06 P4 promotion tests"),
            source_blog("agent-evaluation-readiness-checklist", "pattern"),
            source_blog("better-harness-a-recipe-for-harness-hill-climbing-with-evals", "pattern"),
            source_blog("introducing-rubrics-for-deepagents", "pattern"),
            source_blog("building-a-100x-cheaper-trace-judge-with-fireworks", "pattern"),
        ],
        "local_contract_refs": [
            local_ref("docs/plans/PLAN_11_eval_promotion.md", "dataset, threshold, approval, rollback"),
            local_ref("TESTING.md", "promotion/readiness tests"),
            local_ref("src/domain/interfaces/ports.py", "ReviewJob and RuntimeIdentity trace_refs"),
        ],
    },
    {
        "id": "LC-MODEL-001",
        "title": "ModelGateway Is The Privacy And Cost Boundary",
        "status": "adapted",
        "confidence": "high",
        "topic_tags": ["model_gateway", "policy_snapshot", "trace_redaction", "cost_budget"],
        "use_when": "Adding any LLM, vision, classifier, judge, embedding, model router, or provider call.",
        "avoid_when": "No model call is made.",
        "problem": "Provider calls leak cost and sensitive data when made directly from graph nodes or tool adapters.",
        "pattern": "Route all model calls through ModelGatewayPort with PrivacyDecision, TokenBudget, PolicySnapshot, redaction profile, trace policy, and provider allowlist.",
        "implementation_contract": "ModelRequest must declare purpose, data_class, pii_categories, consent, legal_basis, redaction_profile, trace_policy, eval_sampling_policy, retention_class, provider_allowlist, model_policy_version, prompt_ref, and payload refs.",
        "tests_to_add_or_run": [
            "pytest test/security/test_model_gateway_privacy.py",
            "pytest test/security/test_trace_redaction.py",
            "pytest test/unit/observability/test_cost_budget.py",
        ],
        "failure_modes": [
            "Raw payload reaches provider despite restricted data class.",
            "Trace policy is debug_trace for production PII.",
            "Model routing ignores tenant policy.",
            "Cost cap is checked after request execution.",
        ],
        "source_refs": [
            source_contract("src/domain/interfaces/ports.py", "binding_contract", "ModelGatewayPort/ModelRequest/PrivacyDecision"),
            source_contract("docs/plans/PLAN_27_agent_runtime_orchestration_contract.md", "binding_contract", "ModelGateway and PolicySnapshot"),
            source_blog("model-neutrality", "pattern"),
            source_blog("how-we-made-coding-agent-spend-predictable", "pattern"),
            source_docs("langsmith/llm-gateway-redaction.md", "PII and secrets redaction"),
        ],
        "local_contract_refs": [
            local_ref("src/domain/interfaces/ports.py", "ModelGatewayPort, ModelRequest, PrivacyDecision"),
            local_ref("TESTING.md", "model privacy, trace redaction, cost tests"),
        ],
    },
    {
        "id": "LC-TRACE-001",
        "title": "Traces Are Product Evidence, But Must Be Redacted",
        "status": "adapted",
        "confidence": "medium",
        "topic_tags": ["trace_redaction", "eval_promotion", "runtime_identity"],
        "use_when": "Designing traces, spans, feedback collection, annotation queues, evaluator inputs, or support diagnostics.",
        "avoid_when": "The data cannot be safely redacted or retained under tenant policy.",
        "problem": "Agent behavior is only debuggable through traces, but Store OS contains staff, sales, schedule, labor, and possible tax data.",
        "pattern": "Emit structured trace refs and metadata from every boundary, store raw payloads behind payload_ref, apply redaction before trace export, and separate metrics_only/redacted/debug/eval trace policies.",
        "implementation_contract": "RuntimeIdentity.trace_id and ModelRequest.trace_policy must propagate to model, tool, review, and outbox jobs. Redaction policy ref must be pinned in PolicySnapshot.",
        "tests_to_add_or_run": [
            "pytest test/security/test_trace_redaction.py",
            "pytest test/integration/test_agent_trace_spans.py",
            "pytest test/unit/observability/test_trace_schema.py",
        ],
        "failure_modes": [
            "Trace contains raw PII instead of payload_ref.",
            "Eval trace is retained under debug retention policy.",
            "Span nesting hides tool authorization decision.",
        ],
        "source_refs": [
            source_contract("TESTING.md", "binding_contract", "trace/privacy/readiness tests"),
            source_blog("from-traces-to-insights-understanding-agent-behavior-at-scale", "pattern"),
            source_blog("in-software-the-code-documents-the-app-in-ai-the-traces-do", "pattern"),
            source_blog("agent-observability-needs-feedback-to-power-learning", "pattern"),
            source_docs("langsmith/otel-gateway-trace-redaction.md", "Redact sensitive data with the OpenTelemetry Gateway architecture"),
        ],
        "local_contract_refs": [
            local_ref("src/domain/interfaces/ports.py", "RuntimeIdentity.trace_id, PolicySnapshot trace refs"),
            local_ref("TESTING.md", "trace redaction and agent span tests"),
        ],
    },
    {
        "id": "LC-SANDBOX-001",
        "title": "Sandbox Execution Must Be Capability Scoped",
        "status": "adapted",
        "confidence": "medium",
        "topic_tags": ["sandbox_execution", "tool_gateway", "policy_snapshot"],
        "use_when": "Giving an agent code execution, browser/network access, file access, interpreter tools, or connector-authenticated workflows.",
        "avoid_when": "The task only needs deterministic domain logic or a static driver call.",
        "problem": "A sandbox gives the agent power. Without scoped permissions and auth proxy boundaries, it becomes a hidden bypass around policy and tenant isolation.",
        "pattern": "Treat sandbox access as a tool class governed by ToolPolicyGateway, PolicySnapshot, network/auth proxy policy, file scope, timeout, budget, and teardown.",
        "implementation_contract": "Sandbox tool envelopes must include tenant/run scoped roots, allowed service URLs, credential policy, execution timeout, artifact retention, and audit refs.",
        "tests_to_add_or_run": [
            "pytest test/security/test_isolation_surfaces.py",
            "pytest test/security/test_connector_credentials.py",
            "pytest test/unit/kernel/test_subagent_runtime_manifest.py",
        ],
        "failure_modes": [
            "Sandbox can reach arbitrary network targets.",
            "Connector credentials are mounted outside policy.",
            "Generated files persist into OKF without proposal approval.",
        ],
        "source_refs": [
            source_blog("how-to-choose-the-right-sandbox-for-your-agent", "pattern"),
            source_blog("how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes", "pattern"),
            source_blog("give-your-agents-an-interpreter", "pattern"),
            source_docs("langsmith/sandbox-permissions.md", "Sandbox access permissions"),
        ],
        "local_contract_refs": [
            local_ref("docs/plans/PLAN_27_agent_runtime_orchestration_contract.md", "subagent/VFS/memory lifecycle"),
            local_ref("TESTING.md", "isolation/credentials/subagent manifest tests"),
        ],
    },
    {
        "id": "LC-CONTEXT-001",
        "title": "Context And Memory Are Runtime Inputs, Not Automatic State Writes",
        "status": "adapted",
        "confidence": "medium",
        "topic_tags": ["context_memory_vfs", "loop_engineering", "eval_promotion"],
        "use_when": "Adding context retrieval, memory, VFS, autonomous context compression, or OKF update proposals.",
        "avoid_when": "The data is authoritative domain state that must be written through a domain command.",
        "problem": "Agent memory improves harness performance but can pollute tenant knowledge if it writes without review.",
        "pattern": "Separate runtime context, VFS scratch state, curated OKF knowledge, and production state. Agents may propose memory/OKF updates; approval commits them.",
        "implementation_contract": "KnowledgeContext must expose trust level, review status, sensitivity, injection policy, freshness, and citations. VFS/memory writes must be propose_only unless explicitly approved.",
        "tests_to_add_or_run": [
            "pytest test/unit/kernel/test_subagent_runtime_manifest.py",
            "pytest test/integration/test_okf_adapter.py",
            "pytest test/security/test_prompt_injection.py",
        ],
        "failure_modes": [
            "Prompt injection in retrieved content changes policy.",
            "Runtime scratch file becomes tenant memory without review.",
            "Stale context is cited as official policy.",
        ],
        "source_refs": [
            source_blog("context-management-for-deepagents", "pattern"),
            source_blog("autonomous-context-compression", "pattern"),
            source_blog("your-harness-your-memory", "pattern"),
            source_contract("src/domain/interfaces/ports.py", "binding_contract", "KnowledgeContext/OKFSearchResult"),
        ],
        "local_contract_refs": [
            local_ref("src/domain/interfaces/ports.py", "KnowledgeContext and OKFPort"),
            local_ref("docs/plans/PLAN_27_agent_runtime_orchestration_contract.md", "VFS/memory cannot become OKF without approval"),
        ],
    },
    {
        "id": "LC-LOOP-001",
        "title": "Harness Engineering Is Loop Engineering With Boundaries",
        "status": "adapted",
        "confidence": "medium",
        "topic_tags": ["loop_engineering", "subagents", "eval_promotion"],
        "use_when": "Designing an agent capability loop such as EXE-01, MON-03, PEO-01, or MON-02.",
        "avoid_when": "The flow is a deterministic calculation that should stay outside the LLM loop.",
        "problem": "Agent loops degrade when observe/decide/act/learn steps are implicit. Store OS needs capability loops that are observable and testable.",
        "pattern": "Make Observe, Decide, Act, Learn explicit. Decide may use deepagents planning; Act always crosses tool/model gateways; Learn proposes improvements through eval/promotion.",
        "implementation_contract": "Each capability must define state inputs, tools, risk tiers, HITL gates, outbox outputs, eval samples, trace schema, and rollback story.",
        "tests_to_add_or_run": [
            "pytest -m e2e_loop",
            "pytest test/e2e/test_exe01_loop.py",
            "pytest test/e2e/test_mon03_loop.py",
        ],
        "failure_modes": [
            "Agent chooses actions without risk tier mapping.",
            "Learn step writes directly to prompt/OKF.",
            "Capability lacks a replayable trace/eval sample.",
        ],
        "source_refs": [
            source_blog("the-art-of-loop-engineering", "pattern"),
            source_blog("improving-deep-agents-with-harness-engineering", "pattern"),
            source_blog("the-anatomy-of-an-agent-harness", "pattern"),
            source_contract("docs/specs/내가게매니저_제품기획서_v1.0.md", "binding_contract", "Observe/Decide/Act/Learn"),
        ],
        "local_contract_refs": [
            local_ref("TESTING.md", "capability loop tests"),
            local_ref("docs/specs/내가게매니저_제품기획서_v1.0.md", "Store OS loop model"),
        ],
    },
    {
        "id": "LC-FLEET-001",
        "title": "Fleet/MCP/A2A Are Integration Surfaces, Not Policy Sources",
        "status": "candidate",
        "confidence": "low",
        "topic_tags": ["deployment_fleet", "mcp_a2a", "policy_snapshot"],
        "use_when": "Planning future external agent exposure, MCP tools, A2A endpoints, Fleet-style agent catalogs, or managed deployment.",
        "avoid_when": "Implementing Phase 1 kernel invariants; local ports and tests come first.",
        "problem": "External agent surfaces are useful but can confuse product architecture with security authority.",
        "pattern": "Treat Fleet/MCP/A2A as adapters behind Store OS RuntimeIdentity, PolicySnapshot, ToolPolicyGateway, and ModelGateway.",
        "implementation_contract": "No Fleet/MCP/A2A endpoint can bypass tenant scope, auth, tool policy, model privacy, or trace redaction.",
        "tests_to_add_or_run": [
            "pytest test/security/test_tool_gateway_policy.py",
            "pytest test/security/test_connector_credentials.py",
        ],
        "failure_modes": [
            "Remote MCP tool bypasses local action risk tier.",
            "A2A identity is not mapped to RuntimeIdentity.",
        ],
        "source_refs": [
            source_blog("introducing-langsmith-fleet", "pattern"),
            source_blog("skills-in-langsmith-fleet", "pattern"),
            source_docs("langsmith/server-mcp.md", "MCP endpoint in Agent Server"),
            source_docs("langsmith/server-a2a.md", "A2A endpoint in Agent Server"),
        ],
        "local_contract_refs": [
            local_ref("src/domain/interfaces/ports.py", "ToolPolicyGateway and RuntimeIdentity"),
        ],
    },
    {
        "id": "LC-COST-001",
        "title": "Cost Predictability Is A Runtime Contract",
        "status": "adapted",
        "confidence": "medium",
        "topic_tags": ["cost_budget", "model_gateway", "eval_promotion"],
        "use_when": "Adding budget caps, model routing, judges, retries, background review, or large context workflows.",
        "avoid_when": "No LLM/tool budget is consumed.",
        "problem": "Agent reliability work can silently multiply token, judge, sandbox, and trace costs.",
        "pattern": "Budget every run at RuntimeControlKnobs and ModelGateway; make cheaper judges and sampling policies explicit; stop on budget_exhausted.",
        "implementation_contract": "TokenBudget, budget_caps, eval_sampling_policy, trace retention, max_turns, max_tool_calls, and max_runtime_ms must be part of policy/runtime state.",
        "tests_to_add_or_run": [
            "pytest test/unit/kernel/test_run_budgets.py",
            "pytest test/unit/observability/test_cost_budget.py",
        ],
        "failure_modes": [
            "Judge runs every trace with no sampling cap.",
            "Retry loop ignores max_runtime_ms.",
            "Provider switch changes unit economics without policy update.",
        ],
        "source_refs": [
            source_blog("how-we-made-coding-agent-spend-predictable", "pattern"),
            source_blog("building-a-100x-cheaper-trace-judge-with-fireworks", "pattern"),
            source_blog("model-neutrality", "pattern"),
            source_contract("src/domain/interfaces/ports.py", "binding_contract", "TokenBudget/RuntimeControlKnobs/PolicySnapshot"),
        ],
        "local_contract_refs": [
            local_ref("src/domain/interfaces/ports.py", "TokenBudget, RuntimeControlKnobs"),
            local_ref("TESTING.md", "runtime budgets/cost tests"),
        ],
    },
    {
        "id": "LC-RLS-001",
        "title": "Tenant Isolation Is A Code Boundary, Not A Prompt Instruction",
        "status": "adapted",
        "confidence": "high",
        "topic_tags": ["rls_multitenancy", "runtime_identity", "policy_snapshot"],
        "use_when": "Adding state repository calls, Supabase access, connector data, trace querying, or shared evaluator datasets.",
        "avoid_when": "The artifact is global public reference data with no tenant ownership.",
        "problem": "Prompt-level tenant isolation is not isolation. Store OS must fail closed at repository, policy, and test layers.",
        "pattern": "Every state operation carries TenantScope and RuntimeIdentity. Phase 1 uses backend-mediated GUC/direct-disabled policy; later JWT direct paths need separate tests.",
        "implementation_contract": "StateRepository requires TenantScope. PolicySnapshot tenant_id must match RuntimeIdentity. Tests must cover missing tenant, cross-tenant reads, and direct path behavior.",
        "tests_to_add_or_run": [
            "pytest test/security/test_jwt_rls.py",
            "pytest test/security/test_cross_tenant.py",
            "pytest test/integration/test_rls_isolation.py",
        ],
        "failure_modes": [
            "Tenant id parsed from natural language.",
            "Eval dataset mixes tenants.",
            "Trace search returns cross-tenant runs.",
        ],
        "source_refs": [
            source_contract("AGENTS.md", "binding_contract", "prompt is not permission enforcement"),
            source_contract("src/domain/interfaces/ports.py", "binding_contract", "TenantScope/StateRepository"),
            source_docs("langsmith/auth.md", "Authentication & access control"),
        ],
        "local_contract_refs": [
            local_ref("src/domain/interfaces/ports.py", "TenantScope and StateRepository"),
            local_ref("TESTING.md", "RLS/cross-tenant/security tests"),
        ],
    },
    {
        "id": "LC-CAPABILITY-001",
        "title": "Every Capability Needs A Harness Contract",
        "status": "adapted",
        "confidence": "medium",
        "topic_tags": ["capability_template", "loop_engineering", "tool_gateway", "eval_promotion"],
        "use_when": "Starting or reviewing a Store OS capability such as EXE-01 manual check, MON-03 grant hunter, PEO-01 scheduler, or MON-02 margin report.",
        "avoid_when": "The work is a low-level port or infrastructure primitive with no user-facing capability loop.",
        "problem": "Capabilities become inconsistent when each one invents its own loop, approval, trace, eval, and risk model.",
        "pattern": "Use one capability template: inputs, actors, autonomy level, risk tiers, tools, model calls, HITL, outbox, traces, evals, fixtures, and rollback.",
        "implementation_contract": "Capability specs must map to TESTING.md unit/integration/e2e_loop targets and must not increase autonomy beyond product constraints.",
        "tests_to_add_or_run": [
            "pytest -m e2e_loop",
            "pytest test/unit/domain/test_runtime_contracts.py",
        ],
        "failure_modes": [
            "Capability has no approval threshold.",
            "No eval sample for success/failure.",
            "Risk tier is described in prose only.",
        ],
        "source_refs": [
            source_contract("TESTING.md", "binding_contract", "capability loop mapping"),
            source_blog("building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents", "case_study"),
            source_blog("customers-kensho", "case_study"),
            source_blog("building-multi-agent-applications-with-deep-agents", "pattern"),
        ],
        "local_contract_refs": [
            local_ref("TESTING.md", "capability loop test table"),
            local_ref("docs/plans/PLAN_25_phase1_wbs.md", "Phase 1 WBS runtime work"),
        ],
    },
]


CHAPTERS = [
    ("PB-00-runtime-harness-architecture", "00-runtime-harness-architecture.md", "Runtime Harness Architecture", ["runtime_identity", "tool_gateway", "model_gateway", "loop_engineering"]),
    ("PB-01-runtime-identity-policy-snapshot", "01-runtime-identity-policy-snapshot.md", "RuntimeIdentity And PolicySnapshot", ["runtime_identity", "policy_snapshot"]),
    ("PB-02-agent-loop-engineering-and-deepagents", "02-agent-loop-engineering-and-deepagents.md", "Agent Loop Engineering And Deep Agents", ["loop_engineering", "subagents"]),
    ("PB-03-hitl-interrupt-resume-and-time-travel", "03-hitl-interrupt-resume-and-time-travel.md", "HITL Interrupt, Resume, And Time Travel", ["hitl_resume"]),
    ("PB-04-tool-gateway-risk-approval-outbox", "04-tool-gateway-risk-approval-outbox.md", "Tool Gateway, Risk, Approval, And Outbox", ["tool_gateway", "approval_outbox"]),
    ("PB-05-model-gateway-privacy-redaction-budget", "05-model-gateway-privacy-redaction-budget.md", "Model Gateway, Privacy, Redaction, And Budget", ["model_gateway", "trace_redaction", "cost_budget"]),
    ("PB-06-sandbox-interpreter-auth-proxy", "06-sandbox-interpreter-auth-proxy.md", "Sandbox, Interpreter, And Auth Proxy", ["sandbox_execution"]),
    ("PB-07-observability-traces-feedback", "07-observability-traces-feedback.md", "Observability, Traces, And Feedback", ["trace_redaction"]),
    ("PB-08-evals-rubrics-judges-backtests-promotion", "08-evals-rubrics-judges-backtests-promotion.md", "Evals, Rubrics, Judges, Backtests, And Promotion", ["eval_promotion"]),
    ("PB-09-context-compression-memory-vfs-boundaries", "09-context-compression-memory-vfs-boundaries.md", "Context, Compression, Memory, And VFS Boundaries", ["context_memory_vfs"]),
    ("PB-10-fleet-mcp-a2a-managed-deep-agents-deployment", "10-fleet-mcp-a2a-managed-deep-agents-deployment.md", "Fleet, MCP, A2A, Managed Deep Agents, And Deployment", ["deployment_fleet", "mcp_a2a"]),
    ("PB-11-capability-template-for-store-os", "11-capability-template-for-store-os.md", "Capability Template For Store OS", ["capability_template"]),
    ("PB-12-cost-predictability-and-model-neutrality", "12-cost-predictability-and-model-neutrality.md", "Cost Predictability And Model Neutrality", ["cost_budget", "model_gateway"]),
]


# ---------------------------------------------------------------------------
# Handbook (deep, human-readable Korean chapters). Bodies live under handbook/
# which is OUTSIDE the regenerated playbooks/ + cards/ set, and are written
# create-if-missing so authored prose survives every scaffold re-run.
# index.jsonl + handbook-map.md are registry-derived and always regenerated.
# ---------------------------------------------------------------------------
def _hb(ch, part, slug, title, tier, tags, grounds, contracts=()):
    return {
        "id": f"HB-{ch.split('-')[1]}-{slug}",
        "ch": ch, "part": part, "slug": slug,
        "title": title, "one_line": title, "tier": tier,
        "topic_tags": list(tags), "grounds": list(grounds),
        "contracts": [tuple(c) for c in contracts],
    }


# Parts 2-12 (CH-09..108) — derived from PLAN_30 information architecture.
# (ch, part, slug, title, tier, [topic_tags], [grounding article slugs], [optional (contract_path, section)])
HANDBOOK_SPEC = [
    # Part 2 — LangGraph Runtime & Fault Tolerance
    ("CH-09", "PART-02", "node-fault-tolerance", "노드 단위 내결함성: RetryPolicy·TimeoutPolicy·error_handler", "core", ["hitl_resume"], ["fault-tolerance-in-langgraph"]),
    ("CH-10", "PART-02", "saga-compensation", "SAGA·보상 트랜잭션(Compensation)", "standard", ["hitl_resume"], ["fault-tolerance-in-langgraph"]),
    ("CH-11", "PART-02", "durable-execution-checkpoint", "Durable Execution과 체크포인트 모델(super-step·thread_id·재개)", "core", ["hitl_resume"], ["runtime-behind-production-deep-agents", "delta-channels-evolving-agent-runtime"]),
    ("CH-12", "PART-02", "delta-channels", "Delta Channels: 체크포인트 폭증 방지", "core", ["hitl_resume"], ["delta-channels-evolving-agent-runtime"]),
    ("CH-13", "PART-02", "production-runtime-deploy", "프로덕션 런타임 능력 지도와 deepagents deploy(메커니즘)", "standard", ["deployment_fleet"], ["runtime-behind-production-deep-agents"]),
    ("CH-14", "PART-02", "autonomous-context-compression", "Autonomous Context Compression(self-compaction 도구)", "standard", ["context_memory_vfs"], ["autonomous-context-compression"]),
    ("CH-15", "PART-02", "token-to-agent-streams", "토큰 스트림에서 에이전트 스트림으로(typed events·channels·namespaces·projections)", "standard", ["hitl_resume"], ["token-streams-to-agent-streams", "runtime-behind-production-deep-agents"]),
    ("CH-16", "PART-02", "production-self-healing", "(부록) 프로덕션 Self-Healing 루프: 회귀탐지→Poisson 게이트→트리아지→자동 PR", "appendix", ["eval_promotion"], ["how-my-agents-self-heal-in-production"]),
    # Part 3 — Deep Agents & Subagents
    ("CH-17", "PART-03", "deepagents-intro", "deepagents 입문: 4대 primitive와 멘탈 모델", "core", ["subagents"], ["building-multi-agent-applications-with-deep-agents", "context-management-for-deepagents", "deep-agents-deploy-an-open-alternative-to-claude-managed-agents"]),
    ("CH-18", "PART-03", "subagents-design", "Subagents 설계: context 격리·general-purpose·베스트프랙티스", "core", ["subagents"], ["building-multi-agent-applications-with-deep-agents", "running-subagents-in-the-background"]),
    ("CH-19", "PART-03", "async-background-subagents", "Async/Background Subagents: fire-and-steer·Agent Protocol·5-tool", "core", ["subagents"], ["running-subagents-in-the-background", "deep-agents-v0-5"]),
    ("CH-20", "PART-03", "skills-deepagents-view", "Skills 입문: SKILL.md progressive disclosure (deepagents 통합 관점)", "standard", ["subagents"], ["building-multi-agent-applications-with-deep-agents", "deep-agents-deploy-an-open-alternative-to-claude-managed-agents"]),
    ("CH-21", "PART-03", "virtual-filesystem-backends", "Virtual Filesystem과 Backends", "standard", ["context_memory_vfs"], ["context-management-for-deepagents", "deep-agents-0-6", "deep-agents-v0-5", "building-multi-agent-applications-with-deep-agents"]),
    ("CH-22", "PART-03", "context-compression-deepagents", "Context Compression: offloading 2종 + summarization + 회복가능성 eval", "core", ["context_memory_vfs"], ["context-management-for-deepagents"]),
    ("CH-23", "PART-03", "rubric-middleware", "RubricMiddleware: 스스로 평가·교정하는 에이전트", "core", ["eval_promotion"], ["introducing-rubrics-for-deepagents"]),
    ("CH-24", "PART-03", "code-interpreter-repl", "Code Interpreter(REPLMiddleware): 모델 무관 PTC", "standard", ["sandbox_execution"], ["deep-agents-0-6"]),
    ("CH-25", "PART-03", "harness-profiles-tuning", "Harness Profiles: 모델별 튜닝으로 open-weight production화", "standard", ["model_gateway"], ["tuning-deep-agents-different-models", "deep-agents-0-6"]),
    # Part 4 — Multi-Agent Architecture
    ("CH-26", "PART-04", "single-vs-multi-agent", "단일 vs 멀티 에이전트 결정 프레임워크", "core", ["subagents"], ["choosing-the-right-multi-agent-architecture"]),
    ("CH-27", "PART-04", "four-patterns", "네 가지 패턴: Subagents·Skills·Handoffs·Router", "core", ["subagents"], ["choosing-the-right-multi-agent-architecture"]),
    ("CH-28", "PART-04", "multi-agent-performance", "멀티 에이전트 성능 분석: model-call·token 비용", "standard", ["cost_budget"], ["choosing-the-right-multi-agent-architecture"]),
    ("CH-29", "PART-04", "subagents-structured-output", "Subagents 심화: 구조화 출력 계약·병렬 실행(GTM Agent)", "core", ["subagents"], ["how-we-built-langchains-gtm-agent", "choosing-the-right-multi-agent-architecture"]),
    ("CH-30", "PART-04", "internal-coding-agents", "내부 코딩 에이전트: Open SWE & Deep Agents 합성", "core", ["subagents"], ["open-swe-an-open-source-framework-for-internal-coding-agents"]),
    ("CH-31", "PART-04", "agentic-vs-deterministic", "에이전틱 vs 결정론적 오케스트레이션: middleware로 신뢰성", "standard", ["loop_engineering"], ["open-swe-an-open-source-framework-for-internal-coding-agents", "how-we-built-langchains-gtm-agent"]),
    ("CH-32", "PART-04", "general-vs-specialized", "General-Purpose vs Specialized: Fleet 두 유형과 graduation", "standard", ["deployment_fleet"], ["why-fleet-has-both-general-purpose-chat-and-specialized-agents", "choosing-the-right-multi-agent-architecture"]),
    ("CH-33", "PART-04", "crosscutting-concerns", "횡단 관심사: 메모리·HITL·evals 피드백 루프", "standard", ["eval_promotion"], ["how-we-built-langchains-gtm-agent", "why-fleet-has-both-general-purpose-chat-and-specialized-agents"]),
    # Part 5 — Memory & Context Engineering
    ("CH-34", "PART-05", "continual-learning-3layers", "지속 학습의 3계층: Model·Harness·Context", "core", ["context_memory_vfs"], ["continual-learning-for-ai-agents"]),
    ("CH-35", "PART-05", "coala-memory", "COALA 메모리 분류와 파일시스템-as-메모리", "core", ["context_memory_vfs"], ["how-we-built-agent-builders-memory", "how-we-built-agent-builders-memory-system"]),
    ("CH-36", "PART-05", "memory-backends", "메모리 저장과 백엔드: Postgres 위 VFS·Pluggable Backends", "standard", ["context_memory_vfs"], ["introducing-context-hub", "how-we-built-agent-builders-memory", "how-to-use-memory-in-agent-builder"]),
    ("CH-37", "PART-05", "memory-write-policy", "메모리 쓰기 정책: Hot-Path·Background Consolidation·컴팩션", "core", ["context_memory_vfs"], ["how-we-built-agent-builders-memory", "how-we-built-agent-builders-memory-system", "continual-learning-for-ai-agents"]),
    ("CH-38", "PART-05", "skills-as-memory", "Skills as Long-Term Memory: 온디맨드 컨텍스트", "standard", ["context_memory_vfs"], ["how-to-use-memory-in-agent-builder", "how-we-built-agent-builders-memory"]),
    ("CH-39", "PART-05", "memory-governance", "메모리 거버넌스: HITL 승인·파일 검증·Prompt Injection 방어", "core", ["context_memory_vfs"], ["how-we-built-agent-builders-memory", "how-we-built-agent-builders-memory-system", "how-to-use-memory-in-agent-builder"]),
    ("CH-40", "PART-05", "agent-builder-memory-ops", "Agent Builder 메모리 실전(End-User Operations)", "standard", ["context_memory_vfs"], ["how-to-use-memory-in-agent-builder", "how-we-built-agent-builders-memory-system"]),
    ("CH-41", "PART-05", "context-hub", "Context Hub: 버전·태그·협업 홈과 langsmith hub CLI", "core", ["context_memory_vfs"], ["introducing-context-hub"]),
    ("CH-42", "PART-05", "context-hub-learning-loop", "Context Hub로 지속 학습 루프 닫기: LLM Wiki", "standard", ["context_memory_vfs"], ["introducing-context-hub", "continual-learning-for-ai-agents"]),
    ("CH-43", "PART-05", "open-memory-roadmap", "(부록) 열린 메모리 표준·시맨틱 검색·Episodic Roadmap", "appendix", ["context_memory_vfs"], ["introducing-context-hub", "how-we-built-agent-builders-memory", "continual-learning-for-ai-agents"]),
    # Part 6 — Sandboxes / Interpreter / Code Execution
    ("CH-44", "PART-06", "why-isolation", "왜 격리가 필요한가: 신뢰 불가 코드 실행 위협 모델", "core", ["sandbox_execution"], ["give-your-ai-agent-its-own-computer", "langsmith-sandboxes-generally-available", "introducing-langsmith-sandboxes-secure-code-execution-for-agents"]),
    ("CH-45", "PART-06", "lethal-trifecta-rule-of-two", "Lethal Trifecta·Rule of Two: 공격 표면 좁히기", "core", ["sandbox_execution"], ["how-to-choose-the-right-sandbox-for-your-agent"]),
    ("CH-46", "PART-06", "choosing-sandbox", "올바른 샌드박스 선택: 진짜 격리를 가르는 5기준", "core", ["sandbox_execution"], ["how-to-choose-the-right-sandbox-for-your-agent", "give-your-ai-agent-its-own-computer", "langsmith-sandboxes-generally-available"]),
    ("CH-47", "PART-06", "langsmith-sandboxes-ref", "LangSmith Sandboxes 기능 레퍼런스(microVM)", "standard", ["sandbox_execution"], ["introducing-langsmith-sandboxes-secure-code-execution-for-agents", "langsmith-sandboxes-generally-available", "give-your-ai-agent-its-own-computer"]),
    ("CH-48", "PART-06", "two-connection-patterns", "두 연결 패턴: Agent-IN-Sandbox vs Sandbox-as-Tool", "core", ["sandbox_execution"], ["the-two-patterns-by-which-agents-connect-sandboxes"]),
    ("CH-49", "PART-06", "interpreter-middle-ground", "Interpreter: 도구호출과 풀 샌드박스 사이 중간지대", "core", ["sandbox_execution"], ["give-your-agents-an-interpreter", "interpreter-skills"]),
    ("CH-50", "PART-06", "programmatic-tool-calling", "Programmatic Tool Calling(PTC)과 런타임 제어", "standard", ["tool_gateway"], ["give-your-agents-an-interpreter"]),
    ("CH-51", "PART-06", "interpreter-skills", "Interpreter Skills: 결정론적 루틴을 코드 모듈로", "standard", ["sandbox_execution"], ["interpreter-skills", "give-your-agents-an-interpreter"]),
    ("CH-52", "PART-06", "auth-proxy", "Auth Proxy: 런타임 밖에서 자격증명·egress 통제", "core", ["sandbox_execution"], ["how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes", "langsmith-sandboxes-generally-available", "give-your-ai-agent-its-own-computer", "how-to-choose-the-right-sandbox-for-your-agent"]),
    ("CH-53", "PART-06", "execution-surface-mapping", "언제 무엇을: 실행 표면 선택과 워크로드 매핑", "standard", ["sandbox_execution"], ["give-your-ai-agent-its-own-computer", "give-your-agents-an-interpreter", "langsmith-sandboxes-generally-available", "the-two-patterns-by-which-agents-connect-sandboxes"]),
    # Part 7 — Observability / Traces / Monitoring
    ("CH-54", "PART-07", "traces-as-truth", "트레이스가 곧 문서다(Traces as Source of Truth)", "core", ["trace_redaction"], ["in-software-the-code-documents-the-app-in-ai-the-traces-do"]),
    ("CH-55", "PART-07", "why-agent-observability", "왜 agent observability는 다른가(비결정성·prompt sensitivity·무한 입력)", "core", ["trace_redaction"], ["agent-observability-powers-agent-evaluation", "from-traces-to-insights-understanding-agent-behavior-at-scale", "production-monitoring"]),
    ("CH-56", "PART-07", "runs-traces-threads", "3대 primitive: Runs·Traces·Threads", "core", ["trace_redaction"], ["agent-observability-powers-agent-evaluation", "agent-observability-needs-feedback-to-power-learning"]),
    ("CH-57", "PART-07", "feedback-powers-learning", "feedback가 학습을 만든다: 4 출처·3계층 학습", "core", ["trace_redaction"], ["agent-observability-needs-feedback-to-power-learning"]),
    ("CH-58", "PART-07", "trace-improvement-loop", "trace-centered improvement loop(7단계)", "core", ["eval_promotion"], ["traces-start-agent-improvement-loop", "agent-observability-powers-agent-evaluation"]),
    ("CH-59", "PART-07", "production-monitoring", "production monitoring: 의사결정 품질·human judgment 스케일", "standard", ["trace_redaction"], ["production-monitoring"]),
    ("CH-60", "PART-07", "traces-to-insights", "trace를 insight로: clustering(Insights Agent)", "standard", ["trace_redaction"], ["from-traces-to-insights-understanding-agent-behavior-at-scale", "production-monitoring"]),
    ("CH-61", "PART-07", "trace-redaction-pii", "(부록) trace는 redaction이 필요하다: PII 정책", "appendix", ["trace_redaction"], ["production-monitoring", "from-traces-to-insights-understanding-agent-behavior-at-scale"]),
    # Part 8 — Evals / Rubrics / Judges / Improvement
    ("CH-62", "PART-08", "eval-readiness", "평가 준비: 에러 분석부터 success criteria", "core", ["eval_promotion"], ["agent-evaluation-readiness-checklist"]),
    ("CH-63", "PART-08", "eval-levels-datasets", "평가 레벨과 dataset 구성", "core", ["eval_promotion"], ["agent-evaluation-readiness-checklist", "how-we-build-evals-for-deep-agents"]),
    ("CH-64", "PART-08", "grader-design", "Grader 설계: guardrails vs evaluators, code/judge/human/pairwise", "core", ["eval_promotion"], ["agent-evaluation-readiness-checklist"]),
    ("CH-65", "PART-08", "eval-execution", "eval 실행과 반복: offline/online/ad-hoc, 다중 trial, 효율 지표", "standard", ["eval_promotion"], ["agent-evaluation-readiness-checklist", "how-we-build-evals-for-deep-agents"]),
    ("CH-66", "PART-08", "deep-agents-eval-arch", "Deep Agents eval 아키텍처: 카테고리·ideal trajectory·효율 지표", "core", ["eval_promotion"], ["how-we-build-evals-for-deep-agents", "agent-evaluation-readiness-checklist"]),
    ("CH-67", "PART-08", "efficient-verifiers", "효율적 verifier: batch vs per-criterion·저렴한 모델(Harvey LAB)", "standard", ["eval_promotion"], ["designing-efficient-verifiers-for-legal-agents"]),
    ("CH-68", "PART-08", "cheap-trace-judge", "저렴한 trace judge 만들기: open-model fine-tuning(Fireworks)", "standard", ["cost_budget"], ["building-a-100x-cheaper-trace-judge-with-fireworks"]),
    ("CH-69", "PART-08", "reusable-evaluators", "재사용 evaluator와 template 라이브러리(openevals)", "standard", ["eval_promotion"], ["reusable-langsmith-evaluator-templates", "agent-evaluation-readiness-checklist"]),
    ("CH-70", "PART-08", "human-judgment-loop", "improvement loop 속 human judgment: Align Evals·annotation·golden dataset", "core", ["eval_promotion"], ["human-judgment-in-the-agent-improvement-loop", "agent-evaluation-readiness-checklist"]),
    ("CH-71", "PART-08", "langsmith-engine", "LangSmith Engine: agent를 개선하는 agent", "core", ["eval_promotion"], ["introducing-langsmith-engine", "how-we-built-langsmith-engine-our-agent-for-improving-agents"]),
    ("CH-72", "PART-08", "evaluating-skills", "skill 평가하기: coding agent로 control-vs-skill 비교", "standard", ["eval_promotion"], ["evaluating-skills", "agent-evaluation-readiness-checklist"]),
    ("CH-73", "PART-08", "promotion-gate", "production readiness와 promotion gate: regression suite·CI/CD·flywheel", "standard", ["eval_promotion"], ["agent-evaluation-readiness-checklist", "human-judgment-in-the-agent-improvement-loop"]),
    # Part 9 — Model Gateway / Cost / Neutrality
    ("CH-74", "PART-09", "model-neutrality", "모델 경계의 경제학: Model Neutrality 멘탈 모델", "core", ["model_gateway"], ["model-neutrality"]),
    ("CH-75", "PART-09", "llm-gateway", "LangSmith LLM Gateway: runtime governance", "core", ["model_gateway"], ["introducing-llm-gateway"]),
    ("CH-76", "PART-09", "coding-agent-spend", "Coding agent spend 예측: budget 차원·MDM 롤아웃·dogfooding 교훈", "core", ["cost_budget"], ["how-we-made-coding-agent-spend-predictable", "introducing-llm-gateway"]),
    ("CH-77", "PART-09", "open-models-threshold", "Open model이 임계점을 넘다: 비용·지연 경제학·one-line swap", "core", ["model_gateway"], ["open-models-have-crossed-a-threshold"]),
    ("CH-78", "PART-09", "multi-model-routing", "Multi-model 라우팅과 runtime model swapping", "standard", ["model_gateway"], ["open-models-have-crossed-a-threshold", "model-neutrality"]),
    ("CH-79", "PART-09", "model-rightsizing-evals", "모델 선택을 evals로 right-sizing", "standard", ["model_gateway"], ["open-models-have-crossed-a-threshold"]),
    ("CH-80", "PART-09", "enterprise-routing-nvidia", "(부록) Enterprise 라우팅: NVIDIA Nemotron 티어링·NIM", "appendix", ["model_gateway"], ["nvidia-enterprise"]),
    ("CH-81", "PART-09", "model-boundary-as-code", "모델 경계를 코드로 강제(applied): ModelGatewayPort·TokenBudget", "standard", ["model_gateway"], ["introducing-llm-gateway", "how-we-made-coding-agent-spend-predictable", "model-neutrality"], [("src/domain/interfaces/ports.py", "ModelGatewayPort/TokenBudget")]),
    # Part 10 — Skills / Platform / Deploy / Security
    ("CH-82", "PART-10", "skills-system", "Skills 시스템: progressive disclosure로 전문성 주입(정본)", "core", ["context_memory_vfs"], ["langchain-skills", "langsmith-cli-skills"]),
    ("CH-83", "PART-10", "langsmith-cli", "LangSmith CLI: agent-native terminal 루프", "standard", ["deployment_fleet"], ["langsmith-cli-skills", "skills-in-langsmith-fleet"]),
    ("CH-84", "PART-10", "fleet-skills", "Fleet Skills: 회사 지식 코드화·공유", "standard", ["deployment_fleet"], ["skills-in-langsmith-fleet", "langchain-skills"]),
    ("CH-85", "PART-10", "agent-builder", "LangSmith Agent Builder: 프롬프트→배포된 no-code agent", "core", ["deployment_fleet"], ["langsmith-agent-builder-generally-available", "new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry"]),
    ("CH-86", "PART-10", "template-library-arcade", "Template Library와 Arcade MCP Gateway", "standard", ["mcp_a2a"], ["introducing-agent-builder-template-library", "arcade-dev-tools-now-in-langsmith-fleet"]),
    ("CH-87", "PART-10", "agent-authorization", "두 가지 agent 인가: Assistants vs Claws", "core", ["rls_multitenancy"], ["two-different-types-of-agent-authorization", "introducing-langsmith-fleet", "arcade-dev-tools-now-in-langsmith-fleet"]),
    ("CH-88", "PART-10", "langsmith-fleet", "LangSmith Fleet: enterprise agent 워크스페이스 운영", "core", ["deployment_fleet"], ["introducing-langsmith-fleet", "two-different-types-of-agent-authorization"]),
    ("CH-89", "PART-10", "deploy-cli", "Deploy CLI와 LangGraph 배포: CI/CD", "standard", ["deployment_fleet"], ["introducing-deploy-cli"]),
    ("CH-90", "PART-10", "managed-deep-agents", "Managed Deep Agents: API-first 호스팅 런타임(운영)", "standard", ["deployment_fleet"], ["introducing-managed-deep-agents"]),
    ("CH-91", "PART-10", "security-enforcement-seam", "보안의 단일 enforcement seam: middleware·Cisco AI Defense", "core", ["tool_gateway"], ["secure-agents-cisco-ai-defense", "two-different-types-of-agent-authorization"]),
    ("CH-92", "PART-10", "eu-ai-act", "EU AI Act 준수 운영 인프라: tracing·evaluators·HITL·data residency", "standard", ["trace_redaction"], ["langsmith-langchain-oss-eu-ai-act"]),
    ("CH-93", "PART-10", "smithdb", "(부록) SmithDB: observability 데이터 레이어", "appendix", ["trace_redaction"], ["introducing-smithdb"]),
    ("CH-94", "PART-10", "smithdb-fts", "(부록) SmithDB Full-Text Search: object storage용 inverted index", "appendix", ["trace_redaction"], ["full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage", "introducing-smithdb"]),
    ("CH-95", "PART-10", "mission-control", "(부록) Mission Control: self-hosted LangSmith day-2 운영", "appendix", ["deployment_fleet"], ["mission-control-operating-self-hosted-langsmith-on-kubernetes"]),
    ("CH-96", "PART-10", "langchain-labs", "(부록) LangChain Labs와 continual learning 비전", "appendix", ["deployment_fleet"], ["introducing-langchain-labs", "introducing-managed-deep-agents"]),
    # Part 11 — Carve-out Patterns
    ("CH-97", "PART-11", "carveout-patterns", "Headless Tools(client-side tool execution)와 Self-Testing Docs(SKILL.md+CI)", "standard", ["tool_gateway"], ["agents-and-applications", "our-docs-test-themselves"]),
    # Part 12 — Case-Study Sidebars (all appendix, EVIDENCE)
    ("CH-98", "PART-12", "supervisor-fanout", "(사례) Supervisor + Subagent Fan-Out 아키텍처", "appendix", ["subagents"], ["customers-kensho", "customers-madrigal", "how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith", "building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents", "building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel", "financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain", "lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith"]),
    ("CH-99", "PART-12", "shared-fs-collab-memory", "(사례) 공유 파일시스템을 협업 메모리로(Workpapers)", "appendix", ["context_memory_vfs"], ["customers-madrigal", "how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith", "building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents", "building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel", "financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain"]),
    ("CH-100", "PART-12", "context-engineering-field", "(사례) Context Engineering 현장 증거(dynamic skills·tool loading·cache·pruning)", "appendix", ["context_memory_vfs"], ["how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith", "how-moda-builds-production-grade-ai-design-agents-with-deep-agents", "building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents", "how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith", "benchling-max-agency-podcast"]),
    ("CH-101", "PART-12", "reasoning-model-execution-code", "(사례) 추론은 모델·실행은 코드: Sandboxed Code Execution", "appendix", ["sandbox_execution"], ["customers-remote", "how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith"]),
    ("CH-102", "PART-12", "grounded-citations-research", "(사례) Grounded Citations·Confidence 리서치 에이전트", "appendix", ["eval_promotion"], ["building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel", "financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain"]),
    ("CH-103", "PART-12", "langsmith-single-foundation", "(사례) LangSmith를 관측·평가 단일 기반으로", "appendix", ["trace_redaction"], ["customers-madrigal", "customers-kensho", "how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith", "how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith", "how-moda-builds-production-grade-ai-design-agents-with-deep-agents", "benchling-max-agency-podcast", "financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain"]),
    ("CH-104", "PART-12", "evals-as-code-gitops", "(사례) Evaluation-Driven Development·Evals-as-Code/GitOps(monday)", "appendix", ["eval_promotion"], ["customers-monday", "lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith"]),
    ("CH-105", "PART-12", "migration-roi", "(사례) 하드코딩 파이프라인→Deep Agents 마이그레이션과 ROI", "appendix", ["subagents"], ["how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith", "building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents", "how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith", "customers-madrigal", "how-moda-builds-production-grade-ai-design-agents-with-deep-agents"]),
    ("CH-106", "PART-12", "regulated-trace-audit", "(사례) 규제 산업의 Trace=감사 산출물(FSI·Pharma)", "appendix", ["trace_redaction"], ["building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel", "financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain", "customers-madrigal", "customers-kensho"]),
    ("CH-107", "PART-12", "self-serve-prompt-as-spec", "(사례) 비기술자가 에이전트를 만든다: Self-Serve·Prompt-as-Spec(Lyft)", "appendix", ["deployment_fleet"], ["lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith", "customers-monday"]),
    ("CH-108", "PART-12", "agent-ux-eval-interface", "(사례) 에이전트 UX·평가 인터페이스(Insights Agent·Polly)", "appendix", ["trace_redaction"], ["how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith", "how-moda-builds-production-grade-ai-design-agents-with-deep-agents", "credit-genie-insights-agent-financial-assistant", "polly-langsmith-ga"]),
]


HANDBOOK = [
    {
        "id": "HB-00-reading-guide", "ch": "CH-00", "part": "PART-00", "slug": "reading-guide",
        "title": "핸드북 읽는 법과 출처 권위 등급 (Reading Guide & Authority Order)",
        "one_line": "이 핸드북을 읽는 법, 출처 권위 등급(authority order), 인라인 인용 토큰 규약과 정직성 규칙.",
        "tier": "core", "topic_tags": ["loop_engineering"],
        "grounds": [],
        "contracts": [
            ("AGENTS.md", "authority order and evidence discipline"),
            ("archive/reference/Langchain/playbook/README.md", "authority order"),
            ("archive/reference/Langchain/playbook/conflicts.md", "conflict and evidence policy"),
        ],
    },
    {
        "id": "HB-01-agent-anatomy", "ch": "CH-01", "part": "PART-01", "slug": "agent-anatomy",
        "title": "에이전트란 무엇인가: Agent = Model + Harness",
        "one_line": "모델과 harness의 경계, harness가 모델 지능을 일하는 엔진으로 바꾸는 방식.",
        "tier": "core", "topic_tags": ["loop_engineering"],
        "grounds": ["the-anatomy-of-an-agent-harness"], "contracts": [],
    },
    {
        "id": "HB-02-loop-engineering", "ch": "CH-02", "part": "PART-01", "slug": "loop-engineering",
        "title": "Loop Engineering(loopcraft): Observe·Decide·Act·Learn 루프 스택",
        "one_line": "암묵적 루프를 명시적 관측·결정·행동·학습 루프로 만들어 관측·테스트 가능하게 한다.",
        "tier": "core", "topic_tags": ["loop_engineering"],
        "grounds": ["the-art-of-loop-engineering", "the-anatomy-of-an-agent-harness"], "contracts": [],
    },
    {
        "id": "HB-03-custom-harness-middleware", "ch": "CH-03", "part": "PART-01", "slug": "custom-harness-middleware",
        "title": "커스텀 harness 만들기: create_agent + Middleware",
        "one_line": "create_agent와 middleware 훅으로 자기만의 harness를 조립하는 실전 골격.",
        "tier": "core", "topic_tags": ["loop_engineering", "tool_gateway"],
        "grounds": ["how-to-build-a-custom-agent-harness", "how-middleware-lets-you-customize-your-agent-harness"], "contracts": [],
    },
    {
        "id": "HB-04-middleware-lifecycle", "ch": "CH-04", "part": "PART-01", "slug": "middleware-lifecycle",
        "title": "Middleware 훅 라이프사이클",
        "one_line": "before/after 모델·도구 훅, 결정론적 실행 삽입 지점과 합성 규칙.",
        "tier": "standard", "topic_tags": ["loop_engineering"],
        "grounds": ["how-middleware-lets-you-customize-your-agent-harness", "how-to-build-a-custom-agent-harness"], "contracts": [],
    },
    {
        "id": "HB-05-harness-hillclimbing", "ch": "CH-05", "part": "PART-01", "slug": "harness-hillclimbing",
        "title": "Harness Engineering 실전: eval로 harness hill-climbing",
        "one_line": "harness를 eval로 측정·개선하는 hill-climbing 레시피(Terminal Bench 사례는 보고된 결과).",
        "tier": "core", "topic_tags": ["loop_engineering", "eval_promotion"],
        "grounds": ["improving-deep-agents-with-harness-engineering", "the-anatomy-of-an-agent-harness"], "contracts": [],
    },
    {
        "id": "HB-06-adlc", "ch": "CH-06", "part": "PART-01", "slug": "adlc",
        "title": "Agent Development Lifecycle (ADLC)",
        "one_line": "설계→관측→평가→개선으로 도는 에이전트 개발 수명주기 지도.",
        "tier": "core", "topic_tags": ["loop_engineering"],
        "grounds": ["the-agent-development-lifecycle", "on-agent-frameworks-and-agent-observability"], "contracts": [],
    },
    {
        "id": "HB-07-agentic-engineering", "ch": "CH-07", "part": "PART-01", "slug": "agentic-engineering",
        "title": "Agentic Engineering 마인드셋: trace가 앱을 문서화한다",
        "one_line": "비결정적 시스템에서 코드가 아니라 trace가 동작의 1차 문서가 되는 사고 전환.",
        "tier": "standard", "topic_tags": ["loop_engineering", "trace_redaction"],
        "grounds": ["on-agent-frameworks-and-agent-observability", "agentic-engineering-redefining-software-engineering"], "contracts": [],
    },
    {
        "id": "HB-08-harness-is-memory", "ch": "CH-08", "part": "PART-01", "slug": "harness-is-memory",
        "title": "Harness는 곧 Memory다: open harness와 lock-in 회피",
        "one_line": "harness/메모리 소유권이 곧 이식성과 lock-in 회피라는 관점.",
        "tier": "standard", "topic_tags": ["loop_engineering", "context_memory_vfs"],
        "grounds": ["your-harness-your-memory", "the-anatomy-of-an-agent-harness"], "contracts": [],
    },
] + [_hb(*spec) for spec in HANDBOOK_SPEC]

# Full taxonomy topic order — handbook routes are emitted for every topic so the
# routing structure is stable and grows as chapters are authored (Phase 12 fills).
TAXONOMY_TOPICS = [
    "runtime_identity", "policy_snapshot", "model_gateway", "tool_gateway", "approval_outbox",
    "hitl_resume", "rls_multitenancy", "trace_redaction", "eval_promotion", "sandbox_execution",
    "context_memory_vfs", "loop_engineering", "subagents", "deployment_fleet", "mcp_a2a",
    "cost_budget", "capability_template",
]

LOOKUP_HEADER = "generator_version: langchain-playbook-tools/0.1.0\ngenerated_at: GENERATED_BY_SCAFFOLD\n"

# Existing 6 routes preserved verbatim (the 3 literal card paths are asserted by validate).
LOOKUP_ROUTES_BLOCK = """routes:
  approval_outbox:
    read: [cards/LC-GATEWAY-001.md, playbooks/04-tool-gateway-risk-approval-outbox.md, checklists/approval-outbox-gate.md]
    tests: [pytest test/security/test_tool_gateway_policy.py, pytest test/integration/test_approval_outbox_atomicity.py]
  hitl_resume:
    read: [cards/LC-HITL-001.md, playbooks/03-hitl-interrupt-resume-and-time-travel.md, checklists/hitl-resume-gate.md]
    tests: [pytest test/integration/test_runtime_state_machine.py, pytest test/integration/test_resume_exactly_once.py]
  eval_promotion:
    read: [cards/LC-EVAL-001.md, playbooks/08-evals-rubrics-judges-backtests-promotion.md, checklists/eval-promotion-gate.md]
    tests: [pytest test/integration/test_promotion.py, pytest test/integration/test_quality_readiness.py]
  model_gateway:
    read: [cards/LC-MODEL-001.md, playbooks/05-model-gateway-privacy-redaction-budget.md, checklists/trace-privacy-gate.md]
    tests: [pytest test/security/test_model_gateway_privacy.py, pytest test/security/test_trace_redaction.py]
  sandbox_execution:
    read: [cards/LC-SANDBOX-001.md, playbooks/06-sandbox-interpreter-auth-proxy.md]
    tests: [pytest test/security/test_isolation_surfaces.py, pytest test/unit/kernel/test_subagent_runtime_manifest.py]
  capability_harness:
    read: [cards/LC-CAPABILITY-001.md, playbooks/11-capability-template-for-store-os.md, checklists/capability-harness-template.md]
    tests: [pytest -m e2e_loop]
"""


def handbook_source_refs(entry: dict) -> list[dict]:
    refs = [source_blog(slug, "pattern") for slug in entry["grounds"]]
    refs += [source_contract(path, "binding_contract", section) for path, section in entry.get("contracts", [])]
    return refs


def handbook_local_refs(entry: dict) -> list[dict]:
    return [local_ref(path, section) for path, section in entry.get("contracts", [])]


def handbook_rel_path(entry: dict) -> str:
    return f"handbook/parts/{entry['part']}/{entry['ch']}-{entry['slug']}.ko.md"


def handbook_index_rows() -> list[dict]:
    rows = []
    for entry in HANDBOOK:
        rows.append(
            {
                "id": entry["id"],
                "type": "handbook",
                "path": handbook_rel_path(entry),
                "chapter": entry["ch"],
                "part": entry["part"],
                "title": entry["title"],
                "depth_tier": entry["tier"],
                "topic_tags": entry["topic_tags"],
                "grounds": entry["grounds"],
                "local_contract_refs": handbook_local_refs(entry),
                "source_refs": handbook_source_refs(entry),
                "generated_at": NOW,
                "generator_version": GENERATOR_VERSION,
            }
        )
    return rows


def handbook_stub_markdown(entry: dict) -> str:
    meta = {
        "id": entry["id"],
        "title": entry["title"],
        "status": "stub",
        "depth_tier": entry["tier"],
        "part": entry["part"],
        "chapter": entry["ch"],
        "topic_tags": entry["topic_tags"],
        "local_contract_refs": handbook_local_refs(entry),
        "source_refs": handbook_source_refs(entry),
        "generated_at": NOW,
        "generator_version": GENERATOR_VERSION,
    }
    citations = [f"- [src: {slug}]" for slug in entry["grounds"]]
    citations += [f"- [contract: {path}]" for path, _ in entry.get("contracts", [])]
    return "\n".join(
        [
            "```json",
            json.dumps(meta, ensure_ascii=False, indent=2),
            "```",
            "",
            f"# {entry['title']}",
            "",
            f"> 상태: **STUB** — 본문은 authoring Phase에서 작성한다.",
            f"> 한 줄 요약: {entry['one_line']}",
            "",
            "## 핵심 개념 (Mental Model)",
            "TODO",
            "",
            "## 아키텍처 다이어그램 (mermaid/ascii)",
            "TODO",
            "",
            "## 코드 워크스루 (annotated)",
            "TODO",
            "",
            "## 결정 표 · Use-When / Avoid-When",
            "TODO",
            "",
            "## Failure Modes & Troubleshooting",
            "TODO",
            "",
            "## Worked Example",
            "TODO",
            "",
            "## 근거 (Sources)",
            "\n".join(citations) if citations else "- (TODO)",
            "",
        ]
    )


def handbook_map_markdown(rows: list[dict]) -> str:
    # Registry-derived TOC, byte-stable (no timestamp). Human prose lives in each *.ko.md.
    parts: dict[str, list[dict]] = {}
    for row in rows:
        parts.setdefault(row["part"], []).append(row)
    lines = [
        "# LangChain 에이전트 구현 핸드북 — 목차 (Reading Map)",
        "",
        "> 이 파일은 scaffold가 registry에서 생성한다(수기 편집 금지). 깊은 한국어 본문은 각 `*.ko.md` 챕터에 있다.",
        "",
    ]
    for part in sorted(parts):
        lines.append(f"## {part}")
        for row in sorted(parts[part], key=lambda r: r["chapter"]):
            lines.append(f"- **{row['chapter']}** [{row['depth_tier']}] {row['title']} — `{row['path']}`")
        lines.append("")
    return "\n".join(lines)


def handbook_routes_yaml(rows: list[dict]) -> str:
    lines = ["handbook_routes:"]
    for topic in TAXONOMY_TOPICS:
        paths = sorted(row["path"] for row in rows if topic in row.get("topic_tags", []))
        lines.append(f"  {topic}:")
        lines.append(f"    handbook: [{', '.join(paths)}]")
    return "\n".join(lines) + "\n"


def card_markdown(card: dict) -> str:
    meta = {key: card[key] for key in ["id", "title", "status", "confidence", "topic_tags", "source_refs", "local_contract_refs"]}
    bullets = lambda values: "\n".join(f"- {value}" for value in values)
    return "\n".join(
        [
            "```json",
            json.dumps(meta, ensure_ascii=False, indent=2),
            "```",
            "",
            f"# {card['title']}",
            "",
            "## Use When",
            card["use_when"],
            "",
            "## Avoid When",
            card["avoid_when"],
            "",
            "## Problem",
            card["problem"],
            "",
            "## Harness Pattern",
            card["pattern"],
            "",
            "## Store OS Implementation Contract",
            card["implementation_contract"],
            "",
            "## Tests To Add Or Run",
            bullets(card["tests_to_add_or_run"]),
            "",
            "## Failure Modes",
            bullets(card["failure_modes"]),
            "",
            "## Agent Instruction",
            "Do not implement from this card alone. First open the local contract refs, confirm the target test gate, and then use the LangChain source refs only as supporting harness evidence.",
            "",
        ]
    )


def chapter_markdown(chapter_id: str, title: str, tags: list[str]) -> str:
    related_cards = [card["id"] for card in CARDS if any(tag in card["topic_tags"] for tag in tags)]
    test_map = {
        "hitl_resume": ["pytest test/integration/test_runtime_state_machine.py", "pytest test/integration/test_resume_exactly_once.py"],
        "approval_outbox": ["pytest test/security/test_tool_gateway_policy.py", "pytest test/integration/test_approval_outbox_atomicity.py"],
        "model_gateway": ["pytest test/security/test_model_gateway_privacy.py", "pytest test/security/test_trace_redaction.py"],
        "eval_promotion": ["pytest test/integration/test_promotion.py", "pytest test/integration/test_quality_readiness.py"],
        "sandbox_execution": ["pytest test/security/test_isolation_surfaces.py", "pytest test/unit/kernel/test_subagent_runtime_manifest.py"],
    }
    tests = []
    for tag in tags:
        tests.extend(test_map.get(tag, []))
    if not tests:
        tests = ["pytest test/unit/domain/test_runtime_contracts.py", "pytest -m \"not awaiting_impl\""]
    tests = sorted(set(tests))
    meta = {
        "id": chapter_id,
        "title": title,
        "status": "adapted",
        "topic_tags": tags,
        "local_contract_refs": [
            {"path": "src/domain/interfaces/ports.py", "contract": "runtime ports"},
            {"path": "TESTING.md", "contract": "test gates"},
            {"path": "docs/plans/PLAN_27_agent_runtime_orchestration_contract.md", "contract": "runtime orchestration"},
        ],
        "generated_at": NOW,
        "generator_version": GENERATOR_VERSION,
    }
    return "\n".join(
        [
            "```json",
            json.dumps(meta, ensure_ascii=False, indent=2),
            "```",
            "",
            f"# {title}",
            "",
            "## Purpose",
            "This chapter turns LangChain 2026 harness patterns into Store OS implementation guidance. It is advisory. Binding behavior comes from Store OS plans, ports, and tests.",
            "",
            "## Store OS Decision",
            "Keep LangGraph and deepagents as the orchestration backbone, but put the enforceable contract at runtime boundaries: RuntimeIdentity, PolicySnapshot, ModelGatewayPort, ToolPolicyGateway, durable state, HITL resume, outbox, redaction, and eval promotion.",
            "",
            "## Harness Engineering Rule",
            "A harness is not just a graph. A harness is the contract around the graph: what context enters, what tools may execute, which model can see which data, how human review resumes, how traces become evals, and how improvements are promoted.",
            "",
            "## Implementation Shape",
            "- Define the boundary in typed ports before wiring a graph node.",
            "- Pin RuntimeIdentity and PolicySnapshot at run creation.",
            "- Make model calls cross ModelGatewayPort and tool calls cross ToolPolicyGateway.",
            "- Store payloads by ref where sensitivity, replay, or trace retention matters.",
            "- Checkpoint before and after boundary events.",
            "- Convert learning into proposals and promotion gates, not direct production mutation.",
            "",
            "## Related Cards",
            "\n".join(f"- {card_id}" for card_id in related_cards) if related_cards else "- See lookup.yml for topic routing.",
            "",
            "## Tests",
            "\n".join(f"- `{test}`" for test in tests),
            "",
            "## Failure Modes",
            "- Treating a LangChain article as a binding API contract.",
            "- Using docs_link_only links as implementation evidence.",
            "- Adding prompt guidance without a matching code/test boundary.",
            "- Allowing a capability to define its own approval, trace, or eval semantics.",
            "- Letting traces or VFS memory directly mutate production OKF/state.",
            "",
            "## Source Routing",
            "- Start with `source-map/store-os-map.md` to find local binding contracts.",
            "- Use `cards/index.jsonl` to find accepted/adapted patterns.",
            "- Use `source-map/article-map.jsonl` for 2026 blog full-content evidence.",
            "- Use `source-map/docs-map.jsonl` only for official-doc discovery unless a full document is cached locally.",
            "",
            "## Open Questions",
            "- Which official LangChain docs should be cached as full local content before implementation?",
            "- Which Store OS capability should be the first end-to-end harness pilot?",
            "- Which eval datasets are required before moving a card from adapted to accepted?",
            "",
        ]
    )


def schema_object(name: str, required: list[str]) -> dict:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": name,
        "type": "object",
        "required": required,
        "properties": {key: {"type": ["string", "array", "object", "number", "boolean"]} for key in required},
        "additionalProperties": True,
    }


def main() -> int:
    for directory in ["schemas", "cards", "playbooks", "checklists", "prompts", "decision-records", "source-map", "handbook"]:
        (ROOT / directory).mkdir(parents=True, exist_ok=True)

    # Handbook: registry-derived index/map always regenerate; bodies are create-if-missing
    # so authored Korean prose is never clobbered. Built first so lookup.yml + manifest can route it.
    handbook_index = handbook_index_rows()
    for entry in HANDBOOK:
        write_if_missing(handbook_rel_path(entry), handbook_stub_markdown(entry))
    write_jsonl("handbook/index.jsonl", handbook_index)
    write_raw("handbook/handbook-map.md", handbook_map_markdown(handbook_index) + "\n")

    write("README.md", """
    # LangChain Harness Engineering Playbook For Store OS

    This Playbook is an agent-consumable reference layer built from the local 2026 LangChain article corpus, the local LangChain docs link index, and Store OS runtime contracts.

    It is not a product spec and not a replacement for tests. Its job is to help Codex, Claude Code, and similar coding agents implement Store OS harnesses efficiently while preserving local authority.

    ## Authority Order
    1. Store OS local contracts, tests, and plans.
    2. Official LangChain docs with full local content.
    3. 2026 LangChain blog full content.
    4. `docs/llm.txt` links as discovery only.

    ## Agent Usage
    1. Start with `lookup.yml`.
    2. Open the relevant cards.
    3. Open every `local_contract_refs` path before editing code.
    4. Treat `source_refs` as supporting evidence, not authority.
    5. Run the checklist tests named by the card or chapter.
    6. If a recommendation conflicts with Store OS tests or ports, Store OS wins.

    ## Handbook (사람용 학습·구현 가이드)
    `handbook/` 는 LangChain 생태계로 에이전트를 배우고 구현하려는 **사람 개발자**를 위한 한국어 long-form 핸드북이다(영문 기술용어 병기). 머신 인덱스(`cards/`·`lookup.yml`)와 달리 개념·다이어그램·annotated 코드·결정표·worked example 중심이다.
    - 시작점: `handbook/handbook-map.md` (Part 0–12, CH-00..108 목차).
    - 각 챕터는 schema-shaped front-matter + 본문. 모든 load-bearing 주장은 로컬 `articles/<slug>/article.md` 또는 contract를 `[src: <slug>]` / `[contract: <path>]` 로 인용한다(citation lint가 강제).
    - 블로그는 패턴/아키텍처 증거이지 normative API가 아니다. 소스에 없는 API 표면은 본문에서 "공식 docs 캐싱 필요(discovery-only)"로 플래그된다.

    ## Build
    ```powershell
    python archive/reference/Langchain/playbook/tools/build_source_maps.py --articles archive/reference/Langchain/manifest.jsonl --docs docs/llm.txt --out archive/reference/Langchain/playbook/source-map
    python archive/reference/Langchain/playbook/tools/classify_sources.py --source-map archive/reference/Langchain/playbook/source-map --taxonomy archive/reference/Langchain/playbook/taxonomy.yml
    python archive/reference/Langchain/playbook/tools/scaffold_playbook.py
    python archive/reference/Langchain/playbook/tools/validate_playbook.py --root archive/reference/Langchain/playbook
    ```
    """)

    write("conflicts.md", """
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
    """)

    write("taxonomy.yml", """
    generator_version: langchain-playbook-tools/0.1.0
    generated_at: GENERATED_BY_SCAFFOLD
    topics:
      runtime_identity: Run/thread/trace/version identity pinned for replay and audit.
      policy_snapshot: Tenant policy, model policy, tool policy, budget, approval, redaction, and retention at run time.
      model_gateway: Boundary for LLM, vision, classifier, judge, embedding, and provider routing calls.
      tool_gateway: Boundary for all tool/context/driver/domain/propose/commit calls.
      approval_outbox: Preview, approval, resume, idempotency, and side-effect dispatch.
      hitl_resume: Durable interrupt, approval, resume, time travel, and cancellation.
      rls_multitenancy: Tenant isolation, backend-mediated state access, and cross-tenant test gates.
      trace_redaction: Observability, span schema, feedback, payload refs, and PII redaction.
      eval_promotion: Datasets, rubrics, judges, backtests, thresholds, promotion, rollback.
      sandbox_execution: Code execution, interpreter, auth proxy, network, file, and credential boundaries.
      context_memory_vfs: Retrieval, memory, virtual filesystem, OKF, freshness, injection policy.
      loop_engineering: Observe/Decide/Act/Learn loop design and harness hill-climbing.
      subagents: Deepagents subagents, manifests, task delegation, failure propagation.
      deployment_fleet: Agent server, managed agents, fleet-style catalogs, deployment and scale.
      mcp_a2a: Remote MCP/A2A integration surfaces behind local policy.
      cost_budget: Token/cost/runtime caps, sampling, cheaper judges, model neutrality.
      capability_template: Capability-specific harness contracts and test mapping.
    """.replace("GENERATED_BY_SCAFFOLD", NOW))

    write_raw(
        "lookup.yml",
        LOOKUP_HEADER.replace("GENERATED_BY_SCAFFOLD", NOW)
        + LOOKUP_ROUTES_BLOCK
        + handbook_routes_yaml(handbook_index),
    )

    schemas = {
        "manifest.schema.json": schema_object("Playbook Manifest Item", ["id", "type", "path", "topic_tags", "generated_at"]),
        "source-ref.schema.json": schema_object("Source Ref", ["source_type", "source_status", "local_path", "url", "evidence_role"]),
        "article-map.schema.json": schema_object("Article Map Row", ["id", "slug", "title", "url", "source_status", "article_path"]),
        "docs-map.schema.json": schema_object("Docs Map Row", ["id", "title", "url", "source_status", "evidence_roles_allowed"]),
        "card.schema.json": schema_object("Card", ["id", "title", "status", "topic_tags", "source_refs", "local_contract_refs"]),
        "chapter.schema.json": schema_object("Chapter", ["id", "title", "topic_tags", "local_contract_refs"]),
        "coverage.schema.json": schema_object("Coverage", ["articles", "docs_links", "unresolved_refs", "duplicate_ids"]),
    }
    for name, schema in schemas.items():
        write_json(f"schemas/{name}", schema)

    write("source-map/store-os-map.md", """
    # Store OS Contract Map

    This map anchors LangChain harness evidence to local Store OS authority.

    ## Runtime Identity And Policy
    - `src/domain/interfaces/ports.py`: RuntimeIdentity, RuntimeControlKnobs, PolicySnapshot, TokenBudget.
    - `test/unit/domain/test_runtime_contracts.py`: exact parity checks for contract fields.

    ## Model Boundary
    - `src/domain/interfaces/ports.py`: ModelGatewayPort, ModelRequest, PrivacyDecision, ModelResult.
    - `TESTING.md`: model privacy, trace redaction, cost budget, readiness tests.

    ## Tool Boundary
    - `src/domain/interfaces/ports.py`: ToolCallEnvelope, ToolDecision, ToolPolicyGateway, ToolResult.
    - `docs/plans/PLAN_27_agent_runtime_orchestration_contract.md`: all-tool gateway as syscall boundary.

    ## Approval And Outbox
    - `src/domain/interfaces/ports.py`: ApprovalGate, SideEffectJob, Outbox.
    - `docs/plans/PLAN_27_agent_runtime_orchestration_contract.md`: approval/outbox atomicity and resume nonce.
    - `TESTING.md`: P5/P6 security and integration gates.

    ## HITL And Durable State
    - `src/domain/interfaces/ports.py`: RunStateStore, Checkpointer.
    - `docs/plans/PLAN_27_agent_runtime_orchestration_contract.md`: CAS state machine, terminal immutability, checkpoint boundaries.

    ## RLS And Multitenancy
    - `src/domain/interfaces/ports.py`: TenantScope, StateRepository.
    - `TESTING.md`: RLS, JWT, cross-tenant, privilege escalation.

    ## Eval And Promotion
    - `docs/plans/PLAN_11_eval_promotion.md`: dataset gates, thresholds, approval, rollback.
    - `TESTING.md`: promotion, quality readiness, eval sampling retention.
    """)

    card_index = []
    for card in CARDS:
        path = f"cards/{card['id']}.md"
        write(path, card_markdown(card))
        card_index.append({**card, "path": path, "generated_at": NOW, "generator_version": GENERATOR_VERSION})
    write_jsonl("cards/index.jsonl", card_index)

    chapter_index = []
    for chapter_id, file_name, title, tags in CHAPTERS:
        path = f"playbooks/{file_name}"
        write(path, chapter_markdown(chapter_id, title, tags))
        chapter_index.append(
            {
                "id": chapter_id,
                "title": title,
                "path": path,
                "topic_tags": tags,
                "local_contract_refs": [
                    local_ref("src/domain/interfaces/ports.py", "runtime ports"),
                    local_ref("TESTING.md", "test gates"),
                    local_ref("docs/plans/PLAN_27_agent_runtime_orchestration_contract.md", "runtime orchestration"),
                ],
                "source_refs": [
                    source_contract("src/domain/interfaces/ports.py"),
                    source_contract("TESTING.md"),
                    source_contract("docs/plans/PLAN_27_agent_runtime_orchestration_contract.md"),
                ],
                "generated_at": NOW,
                "generator_version": GENERATOR_VERSION,
            }
        )
    write_jsonl("playbooks/index.jsonl", chapter_index)

    checklist_docs = {
        "kernel-readiness.md": ["pytest -m \"not awaiting_impl\"", "pytest test/unit/domain/test_runtime_contracts.py"],
        "approval-outbox-gate.md": ["pytest test/security/test_tool_gateway_policy.py", "pytest test/integration/test_approval_outbox_atomicity.py"],
        "hitl-resume-gate.md": ["pytest test/integration/test_runtime_state_machine.py", "pytest test/integration/test_resume_exactly_once.py"],
        "trace-privacy-gate.md": ["pytest test/security/test_trace_redaction.py", "pytest test/security/test_model_gateway_privacy.py"],
        "eval-promotion-gate.md": ["pytest test/integration/test_promotion.py", "pytest test/integration/test_quality_readiness.py"],
        "capability-harness-template.md": ["pytest -m e2e_loop", "pytest test/unit/domain/test_runtime_contracts.py"],
    }
    checklist_index = []
    for filename, tests in checklist_docs.items():
        checklist_id = "CHK-" + filename.removesuffix(".md").upper().replace("-", "_")
        body = "\n".join(f"- [ ] `{test}`" for test in tests)
        write(
            f"checklists/{filename}",
            "\n".join(
                [
                    f"# {filename.removesuffix('.md').replace('-', ' ').title()}",
                    "",
                    "## Purpose",
                    "This checklist turns the Playbook pattern into a concrete Store OS verification gate.",
                    "",
                    "## Required Checks",
                    "- [ ] Open `lookup.yml` and the related cards.",
                    "- [ ] Open every `local_contract_refs` path before implementation.",
                    "- [ ] Confirm no `docs_link_only` source is being used as API or security evidence.",
                    "- [ ] Add or update tests before removing `awaiting_impl` markers.",
                    "",
                    "## Commands",
                    body,
                    "",
                    "## Pass Criteria",
                    "Every relevant command is green or explicitly marked as a current RED/awaiting_impl stub with a linked implementation task. No agent may hide an app bug by weakening a test.",
                    "",
                ]
            ),
        )
        checklist_index.append({"id": checklist_id, "path": f"checklists/{filename}", "tests": tests, "generated_at": NOW})
    write_jsonl("checklists/index.jsonl", checklist_index)

    write("prompts/codex-reference.md", """
    # Codex Reference Prompt Snippet

    Before implementing a Store OS agent or harness boundary, consult `archive/reference/Langchain/playbook/lookup.yml`.

    Rules:
    - Store OS tests, ports, and plans override this Playbook.
    - Do not implement from a card until all `local_contract_refs` have been opened.
    - `docs_link_only` sources are discovery only.
    - Gateway, RLS, approval, redaction, and promotion controls must be code/test enforced, not prompt-only.
    """)

    write("prompts/claude-code-reference.md", """
    # Claude Code Reference Prompt Snippet

    Use `archive/reference/Langchain/playbook/lookup.yml` to route harness work. Read cards and checklists, then implement against Store OS local contracts. Never treat LangChain blog guidance as a binding API contract.
    """)

    write("prompts/reviewer-reference.md", """
    # Reviewer Reference Prompt Snippet

    Review harness changes against:
    1. local Store OS contracts and tests,
    2. Playbook local_contract_refs,
    3. source evidence roles.

    Block changes that use docs_link_only as implementation evidence or bypass ModelGatewayPort, ToolPolicyGateway, RLS, HITL, outbox, redaction, or eval promotion gates.
    """)

    write("decision-records/adoptions.md", """
    # Adopted Or Adapted LangChain Patterns

    - Harness hill-climbing is adapted into Store OS eval/promotion gates.
    - Custom agent harness patterns are adapted behind ToolPolicyGateway and ModelGatewayPort.
    - Deep Agents context/memory patterns are adapted with OKF proposal/approval boundaries.
    - Sandbox and interpreter patterns are adapted as capability-scoped tools.
    - Trace-driven improvement is adapted as redacted trace refs plus dataset/rubric/backtest gates.
    """)

    write("decision-records/deferred.md", """
    # Deferred Patterns

    - Vector-store-only Playbook consumption is deferred until schemas and coverage reports are stable.
    - Fleet/MCP/A2A production exposure is deferred behind local RuntimeIdentity and PolicySnapshot mapping.
    - Full official docs caching is deferred; `docs/llm.txt` remains docs_link_only routing until pages are cached locally.
    """)

    write("decision-records/rejected.md", """
    # Rejected Patterns

    - Prompt-only guardrails for tenant isolation, tool approval, or data privacy.
    - Direct model calls from graph nodes or adapters.
    - Direct side-effect execution before approval/outbox.
    - Trace-only self-improvement into production prompts or OKF.
    - Treating a blog article as a binding Store OS requirement.
    """)

    manifest = []
    for path in [
        "README.md",
        "conflicts.md",
        "taxonomy.yml",
        "lookup.yml",
        "source-map/store-os-map.md",
        "cards/index.jsonl",
        "playbooks/index.jsonl",
        "checklists/index.jsonl",
        "prompts/codex-reference.md",
        "prompts/claude-code-reference.md",
        "prompts/reviewer-reference.md",
        "decision-records/adoptions.md",
        "decision-records/deferred.md",
        "decision-records/rejected.md",
    ]:
        manifest.append({"id": path, "type": "support", "path": path, "topic_tags": [], "generated_at": NOW})
    for row in card_index:
        manifest.append({"id": row["id"], "type": "card", "path": row["path"], "topic_tags": row["topic_tags"], "generated_at": NOW})
    for row in chapter_index:
        manifest.append({"id": row["id"], "type": "chapter", "path": row["path"], "topic_tags": row["topic_tags"], "generated_at": NOW})
    for row in checklist_index:
        manifest.append({"id": row["id"], "type": "checklist", "path": row["path"], "topic_tags": [], "generated_at": NOW})
    for row in handbook_index:
        manifest.append({"id": row["id"], "type": "handbook", "path": row["path"], "topic_tags": row["topic_tags"], "generated_at": NOW})
    write_jsonl("manifest.jsonl", manifest)

    print(json.dumps({"root": str(ROOT), "cards": len(card_index), "chapters": len(chapter_index), "handbook": len(handbook_index)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
