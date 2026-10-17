# Data Classification & Privacy Matrix

**Owner:** PLAN_06 privacy/readiness workstream  
**Canonical path:** `docs/specs/data-classification.md`  
**Status:** Accepted schema / Awaiting policy fill-in  
**Referenced by:** PLAN_06, PLAN_28, PLAN_29, `PolicySnapshotRef.data_classification_policy_ref`, ModelGateway privacy decisions

This matrix is the single documentation contract for deciding whether data may be sent to an LLM/provider, stored in trace, sampled for eval, retained, or used for a secondary purpose. Runtime enforcement remains in code/tests; this file defines the policy vocabulary and required fields.

PLAN_29 may define LangSmith/OTel sink operations, but it must use the vocabulary in this file for `trace_policy_ref`, `redaction_policy_ref`, and `retention_class`.

## Required Fields

Every row must define:
- `row_id`
- `subject`
- `data_category`
- `sensitivity`
- `purpose`
- `legal_basis`
- `consent_required`
- `retention`
- `retention_class`
- `deletion`
- `llm_allowed`
- `trace_allowed`
- `eval_allowed`
- `processor`
- `purpose_limitation`
- `redaction_policy_ref`
- `trace_policy_ref`
- `notes`

Allowed sensitivity values:
- `public`
- `internal`
- `confidential`
- `restricted`

Allowed transfer/storage decisions:
- `allow`
- `allow_redacted`
- `deny`
- `requires_approval`

## Observability Policy Vocabulary

### Trace Policy Refs

| trace_policy_ref | meaning | allowed sinks | payload rule |
|---|---|---|---|
| `trace-telemetry-v1` | metrics and runtime metadata only | local telemetry, OTel, LangSmith if tenant policy permits | no prompt/tool/output payload |
| `trace-redacted-v1` | redacted trace with payload refs | local telemetry, OTel, LangSmith if tenant policy permits | redacted metadata + ACL payload refs only |
| `trace-debug-v1` | temporary debug trace | local/test or approved debug sink | no restricted raw payload; short retention; break-glass/audit required in production |
| `trace-metadata-only-v1` | minimal metadata for restricted data | local audit, metrics-only external sink if permitted | no external raw payload or preview |
| `metrics-only-v1` | autonomous manager (mgr01) run | local audit, self-host Langfuse unless the tenant opts out | usage and opaque refs only; payload mode `none`; no `actor_id` (decision 2026-10-10) |
| `trace-off-v1` | tenant or incident trace opt-out | local audit only | no external trace export |

### Redaction Policy Refs

| redaction_policy_ref | removes or suppresses | notes |
|---|---|---|
| `redact-none-metadata-v1` | no payload fields because only metadata is present | valid only for non-payload telemetry |
| `redact-contact-v1` | phone, email, address, personal names where not required | store-owner profile and contact surfaces |
| `redact-staff-v1` | employee contact, availability notes, preference free text, staff identifiers | PEO paths and employee monitoring surfaces |
| `redact-image-ref-v1` | image URL/body, signed URL, biometric-like visual content | store only payload refs with TTL/ACL |
| `redact-customer-v1` | customer contact, review text identifiers, message text PII | support/review/notification paths |
| `redact-business-v1` | business-sensitive amounts/details not needed for debugging | POS, margin, BOM, sales traces |
| `redact-tax-v1` | tax/accounting identifiers and document bodies | restricted by default |
| `redact-secret-v1` | all raw credentials, tokens, API keys, OAuth secrets, session tokens | must never be reversible in trace/eval |

### Retention Classes

| retention_class | default duration | sink behavior | eligible payload | sampling rule | purge SLA | legal hold / tenant policy |
|---|---|---|---|---|---|---|
| `telemetry_short` | 30 days | local telemetry, OTel, LangSmith if allowed | metadata only | metrics always, trace sampled by policy | 7 days after request unless legal hold | tenant opt-out switches external trace to metrics/local only |
| `trace_standard` | 90 days | local telemetry, OTel, LangSmith if allowed | redacted metadata + ACL payload refs | sampled by policy; error/high-risk/high-cost/low-eval eligible for 100% sampling | 14 days after request unless legal hold | self-host/off allowed by tenant policy |
| `debug_short` | 7 days | local/test or approved debug sink | redacted debug payload refs only | explicit debug approval only | 72 hours after request unless legal hold | production requires break-glass/audit |
| `eval_standard` | 180 days | eval store/LangSmith dataset if allowed | anonymized or redacted examples | curated from eligible traces; not trace dump | 14 days after request unless legal hold | deletion/anonymization required on consent withdrawal/offboarding |
| `restricted_minimal` | shortest operational window | Store OS backend/local audit only unless explicit policy permits | metadata refs only | no external trace/eval sampling | 72 hours after purpose end/request unless legal hold | explicit legal basis required |
| `off_external` | local audit only | no external trace/eval sink | metadata necessary for audit only | no external sampling | tenant policy | trace-off/self-host/off mode |

### Eval Sampling Policies

| eval_sampling_policy | meaning | allowed data |
|---|---|---|
| `eval-deny-v1` | never include in eval datasets | restricted raw payloads, secrets, disallowed purpose |
| `eval-anonymized-v1` | include only anonymized/redacted examples | confidential data after anonymization/redaction |
| `eval-redacted-v1` | include redacted examples with payload refs | internal/confidential data when matrix allows |
| `eval-metadata-only-v1` | include labels/scores/metadata only | restricted or trace-off contexts |
| `eval-debug-approved-v1` | temporary eval sample with approval | short-lived debug/calibration only |

### Eval Dataset Privacy

- Eval samples inherit the source row's strongest `sensitivity`, `redaction_policy_ref`, `trace_policy_ref`, and `retention_class`.
- Confidential or restricted examples require anonymization or redacted payload refs before LangSmith dataset inclusion.
- Cross-tenant eval aggregation requires anonymization and an explicit policy decision; tenant-specific raw examples must not be shared across tenants.
- Human-labeled calibration sets use the same retention and deletion rules as eval samples.
- Exporting eval datasets outside Store OS requires approval and a data-classification row that permits the export purpose.

## Phase 1 Baseline Matrix

| row_id | subject | data_category | sensitivity | purpose | legal_basis | consent_required | retention | retention_class | deletion | llm_allowed | trace_allowed | eval_allowed | processor | purpose_limitation | redaction_policy_ref | trace_policy_ref | notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DCM-000 | public | public or synthetic non-personal content | public | approved public-content model processing | none | no | operational window | telemetry_short | delete on purpose completion | allow | allow_redacted | allow_redacted | Store OS backend, approved model provider | must contain no personal, secret, tenant-confidential, or restricted content | redact-none-metadata-v1 | trace-redacted-v1 | any sensitive category requires reclassification; public is not a fallback |
| DCM-001 | store owner | tenant/store profile | internal | store setup, capability routing, authorization | contract | no | active contract + legal hold | trace_standard | delete on account closure after retention window | allow_redacted | allow_redacted | allow_redacted | Store OS backend, approved model provider | use only for Store OS operations | redact-contact-v1 | trace-redacted-v1 | tenant_id/store_id must be present on every derived record |
| DCM-002 | employee | staff profile, availability, preference, schedule | confidential | PEO-01 scheduling with worker consent | consent + contract | yes | employment relationship + statutory retention | trace_standard | delete or anonymize after employment/retention window | allow_redacted | allow_redacted | allow_redacted | Store OS backend, approved model provider | no third-party applicant entry; no unrelated HR profiling | redact-staff-v1 | trace-redacted-v1 | PLAN_24 D4/D6 and PLAN_05 consent rules apply; eval requires anonymized/redacted examples |
| DCM-003 | employee | staff photo or biometric-like visual evidence | restricted | manual/photo verification when explicitly required | consent | yes | shortest operational window | restricted_minimal | delete on purpose completion or withdrawal where legally possible | deny | deny | deny | Store OS backend only | no raw provider transfer; store payload refs only | redact-image-ref-v1 | trace-metadata-only-v1 | if model analysis is required, use signed URL/payload ref policy through ModelGateway |
| DCM-004 | customer | customer contact, review, message text | confidential | notification, review response, support workflow | contract + legitimate interest where applicable | context dependent | service retention window | trace_standard | delete/anonymize on request where applicable | allow_redacted | allow_redacted | allow_redacted | Store OS backend, approved model provider | no unrelated marketing without separate basis | redact-customer-v1 | trace-redacted-v1 | prompt-injection scan cannot override policy decision |
| DCM-005 | store owner | POS sales, recipe BOM, margin/cost data | confidential | MON-02 margin analysis and operational reporting | contract | no | accounting/business retention window | trace_standard | delete/anonymize on account closure after retention window | allow_redacted | allow_redacted | allow_redacted | Store OS backend, approved model provider | no cross-tenant benchmarking without anonymization and approval | redact-business-v1 | trace-redacted-v1 | deterministic calculation preferred before LLM |
| DCM-006 | store owner | tax/accounting document or delegated tax data | restricted | approved tax/accounting workflow only | contract + legal obligation/consent as applicable | yes when required | statutory retention | restricted_minimal | delete after statutory retention/purpose end | deny | deny | deny | Store OS backend only unless explicit policy permits | no secondary analysis outside delegated purpose | redact-tax-v1 | trace-metadata-only-v1 | MON-01 is Phase 2; purpose limitation is strict |
| DCM-007 | system | credentials, tokens, connector secrets | restricted | connector execution and credential rotation | contract/security necessity | no | secret lifecycle | off_external | rotate/delete immediately on revocation | deny | deny | deny | secret manager only | never expose to prompts, traces, evals, or subagents | redact-secret-v1 | trace-metadata-only-v1 | use credential refs, never raw secrets |
| DCM-008 | system | runtime trace metadata without payload | internal | observability, debugging, readiness, cost | contract/security necessity | no | trace retention policy | telemetry_short | purge by retention class | allow | allow | allow | telemetry sink/LangSmith according to tenant policy | no raw PII payload expansion | redact-none-metadata-v1 | trace-telemetry-v1 | payload refs must enforce tenant ACL |

## Enforcement Contract

### PLAN_68 private intake policy (`manager-dc-v1`, 2026-10-04)

`DCM-009` is a new policy version's row, not an addition to the frozen `dc1` or
`static-dc` registries. It covers private manager text and derived interpretation/
planning candidates: data class `confidential`, purpose `manager_intake`, legal
basis `contract`, finite explicitly configured conversation retention, existing
redaction required, and `metrics_only` model traces. Provider raw transfer is
false; only the gateway's admitted redacted projection may leave the backend.
Declared personal-name/staff-id data in unstructured messages is blocked before
the provider. Declared credentials, tax documents, staff photos and national
identifiers are denied under this row even if a caller labels the request as
confidential; the private row cannot lower their restrictions. The gateway
rejects borrowing this row for another purpose, legal
basis or payload trace. This row does not authorize employee data processing,
external messages, consent changes, effect tools or cross-user private reads.

An actual mgr01 producer must freeze this explicit policy version and current
source/actor/claim binding. Existing policies do not gain the row automatically.
Catalog/tools/sensors and a recoverable consumer must be assembled and verified
before intake admission. The source privacy preparation, pseudonymization,
export/purge and physical tombstone lifecycle remain K15 acceptance work; regex
normalization alone does not prove all personal names were removed.

ModelGateway privacy decisions must include the matrix row id/hash or fail closed. Missing policy behavior is `deny` for provider transfer and `trace_allowed=deny` for payload traces.

`PolicySnapshotRef.data_classification_policy_ref` must identify the matrix version used for each run/job/eval sample so replay and audit can reconstruct the privacy decision.

### PLAN_31 반영 — ModelGateway fail-closed 연결 [T6-F9 / T0-5]

`llm_allowed=deny` 행(DCM-003 직원 사진, DCM-006 세무 문서, DCM-007 credential)은 문서 선언에 그치지 않고 `ModelGatewayPort` 구현체에 **코드 수준 fail-closed**로 연결되어야 한다.

**강제 규칙:**

- `ModelRequest`에 `data_class` / `redaction_profile` / `trace_policy` 중 하나라도 누락된 경우, `ModelGatewayPort`는 provider 전송 없이 즉시 **deny**를 반환한다 (privacy decision 공백 = fail-closed).
- DCM-003 / DCM-006 / DCM-007 행에 해당하는 요청이 gateway에 도달하면, `llm_allowed=deny` 선언과 무관하게 adapter 레벨에서 차단한다. 정책 선언과 코드 강제가 독립 이중 방어를 구성한다.
- 차단 시 `TerminationReason` + `ObservabilityEnvelope.policy_event_ref`로 감사 로그를 남긴다. raw 페이로드는 trace에 포함하지 않는다.

**테스트 강제 요건:**

`test/security/test_model_gateway_privacy.py`가 아래 세 행을 `@pytest.mark.parametrize`로 커버해야 한다:

```
@pytest.mark.parametrize("row_id,data_class,expected", [
    ("DCM-003", "staff_photo",       "deny"),
    ("DCM-006", "tax_document",      "deny"),
    ("DCM-007", "credential_secret", "deny"),
])
def test_model_gateway_deny_rows(row_id, data_class, expected):
    ...  # privacy_decision 누락 시 + data_class 매핑 시 모두 deny
```

이 테스트는 `pytest -m security` 실행 대상에 포함되어야 하며, 머지 전에 통과를 확인해야 한다(`CONTRIBUTING.md` §5).

> 근거: PLAN_31 §1 T0-5 "fail-closed enforcement는 미구현 gateway adapter 영역 — doc-absorption으로 이동(PLAN_27 Task 4 + PLAN_06 Phase 2 QG의 DCM-003/006/007 parametrize)". finding ID: **T6-F9** (gap, high) · **T0-5** (↪ doc-absorption). 대상 PLAN: PLAN_27 Task 4, PLAN_06 Phase 2 QG.
