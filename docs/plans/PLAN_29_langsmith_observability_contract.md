# 구현 계획 — PLAN_29 LangSmith Observability Contract

**LangSmith/OTel observability operational overlay · docs-only contract**

| 항목 | 내용 |
|---|---|
| 문서 | LangSmith/OTel Observability 운영 계약 |
| 상태 | Accepted Overlay / Awaiting Impl |
| 작성일 | 2026-06-19 |
| 근거 | ralplan consensus `.omx/plans/ralplan-langsmith-observability-doc-reflection-20260618T223131Z.md` |
| 상위 | [PLAN_00_index.md](./PLAN_00_index.md) |
| 위임 | Product SPEC owns product behavior/NFR/acceptance. Runtime mechanics는 [PLAN_27](./PLAN_27_agent_runtime_orchestration_contract.md), privacy/readiness substance는 [PLAN_06](./PLAN_06_crosscutting.md), readiness manifest schema는 [PLAN_28](./PLAN_28_agentops_control_plane_ready_kernel.md), eval thresholds는 [PLAN_11](./PLAN_11_eval_promotion.md), marker semantics는 루트 [TESTING.md](../../TESTING.md), privacy vocabulary는 [data-classification.md](../specs/data-classification.md) |

---

## 0. Goal

Phase 1은 full AgentOps control plane을 구현하지 않는다. 그래도 LangGraph/deepagents runtime, ModelGateway, tool/outbox/review/eval jobs가 남기는 관측성 데이터는 Phase 2 control plane과 LangSmith eval/promotion으로 재사용 가능해야 한다.

PLAN_29의 목표는 LangSmith를 "trace를 보내는 곳"으로만 두지 않고, 아래 질문에 대한 운영 계약을 한 곳에서 닫는 것이다.

- 무엇을 LangSmith/OTel sink에 보낼 수 있는가?
- 무엇은 절대 raw로 보내면 안 되는가?
- 어떤 trace/eval/cost/SLO evidence가 W12 readiness를 막거나 통과시키는가?
- LangSmith hosted, self-host, disabled/local sink는 어떤 정책으로 선택되는가?

## 1. Authority Boundary

PLAN_29 is a thin operational overlay, not a replacement SSOT.

| Area | PLAN_29 owns | Delegated authority |
|---|---|---|
| LangSmith/OTel sink topology | hosted/self-host/disabled/local sink routing, outage behavior, exporter boundary | PLAN_28 owns future control-plane compatibility |
| Observability envelope | sink-facing correlation field set and required span attributes | PLAN_27 owns concrete runtime propagation and state-machine mechanics |
| Redaction/retention operations | SDK hook placement, trace-off behavior, purge workflow, export control checklist | PLAN_06 owns privacy/readiness principles; `data-classification.md` owns vocabulary |
| Readiness entries | observability-specific required entries for the PLAN_28 manifest schema | PLAN_28 owns manifest schema; TESTING.md owns marker semantics |
| Eval trace linkage | LangSmith run/eval evidence metadata required by promotion review | PLAN_11 owns thresholds, calibration, canary, rollback, approval |

Conflict rule:

- If PLAN_29 conflicts with Product SPEC behavior, NFR, or acceptance criteria, Product SPEC wins.
- If PLAN_29 conflicts with runtime state transitions or port mechanics, PLAN_27 wins.
- If PLAN_29 conflicts with privacy/readiness substance, PLAN_06 wins.
- If PLAN_29 conflicts with readiness manifest schema, PLAN_28 wins.
- If PLAN_29 conflicts with marker/command semantics, TESTING.md wins.
- If PLAN_29 conflicts with privacy vocabulary, `docs/specs/data-classification.md` wins.

## 2. Normative Anchor Map

| Contract | Normative anchor | PLAN_29 contribution |
|---|---|---|
| Agent trace span schema and event order | SPEC §15.1.1 | Sink-facing `ObservabilityEnvelope`, LangSmith span naming and attributes |
| Trace/eval payload isolation | SPEC §16.2, §16.4 | payload ref ACL, preview suppression, no raw restricted/confidential payload export |
| Observability NFR | SPEC §17 | concrete sink topology, sampling, retention, cost/SLO evidence |
| Production readiness | SPEC §18, PLAN_06 Phase 6, PLAN_28 manifest contract | required observability manifest entries and release-blocking evidence |
| Runtime propagation | PLAN_27 | fields that future runtime ports/tests must propagate |
| Eval/promotion evidence | PLAN_11 | LangSmith eval metadata that promotion proposals must cite |
| Privacy vocabulary | `docs/specs/data-classification.md` | operational use of `trace_policy_ref`, `redaction_policy_ref`, `retention_class` |

## 3. Existing Coverage

The design already contains these observability foundations:

- Product SPEC requires trace span schema, event ordering, trace/eval payload isolation, cost attribution, eval sampling, observability NFR, and readiness checklist.
- PLAN_06 requires 4-tier trace, redaction default-on before export, tenant trace opt-out, LangSmith/self-host/purge operations, span/metric catalog, and readiness tests.
- PLAN_27 requires `RuntimeIdentity`, `PolicySnapshot`, ModelGateway privacy/trace/eval fields, async handoff identity, and policy snapshot refs.
- PLAN_28 requires static registries, `PolicySnapshotRef`, readiness manifest schema, eval refs, and control-plane-ready vocabulary.
- TESTING.md names current observability/security/readiness tests, but most are still RED stubs.

Gap closed by this plan:

- LangSmith-specific deployment, tenancy, RBAC/API key, sink routing, purge/off behavior, exporter failure behavior, payload preview policy, eval dataset privacy, and W12 observability evidence are now explicit.

## 4. LangSmith Deployment Model

### 4.1 Sink Modes

| mode | use case | requirements |
|---|---|---|
| `langsmith_hosted` | default development and non-restricted production tenants when DPA/cross-border policy permits | redaction before export, project-level tenant separation policy, API key in secret manager, no raw restricted payload |
| `langsmith_self_hosted` | confidential tenants, DPA/cross-border constraints, or enterprise deployment | same envelope/redaction contract, tenant-scoped project/workspace, purge API/runbook |
| `otel_collector_only` | vendor-neutral telemetry path or LangSmith outage fallback | emit normalized OTel spans/metrics, retain local payload refs, queue retry policy |
| `disabled_local_only` | tenant trace opt-out or incident response trace-off | metrics-only local audit, no external trace export, eval sampling disabled unless anonymized |

Default behavior is fail-closed for payload export. Metrics that contain no raw payload may continue in `otel_collector_only` or `disabled_local_only` if `data-classification.md` permits it.

### 4.2 Workspace / Project Tenancy

Phase 1 may start with static configuration, but names must be deterministic and auditable:

- workspace: environment or deployment boundary, not a tenant secret boundary by itself.
- project: `{env}-{service}-{tenant_or_partition}` or a documented equivalent.
- run tags: `tenant_id`, `store_id`, `capability`, `env`, `service`, `policy_snapshot_hash`, `data_class`, `retention_class`.
- cross-tenant browsing in LangSmith UI must be treated as privileged operator access and logged outside LangSmith if available.

No implementation may rely on LangSmith project separation as the only tenant isolation control. Runtime and payload refs remain tenant-scoped in Store OS.

### 4.3 Secrets and RBAC

- LangSmith API keys live only in secret manager/env, never in prompt, OKF, trace, eval dataset, run status UI, or test fixtures.
- Use separate keys for dev, staging, production, and self-host if supported.
- Key rotation must not change replay contracts; old traces remain tied to original `policy_snapshot_hash`.
- Write/export permission is narrower than read/admin permission. Production read/admin access requires operator role and audit.
- Connector credentials and model provider keys are never LangSmith payload values; only credential refs may appear.

### 4.4 Outage Behavior

LangSmith outage must not block user-critical write paths after redaction and local audit succeed.

Required behavior:

- preserve run state and audit before sink export;
- queue or drop trace export according to `trace_policy_ref`;
- record `observability_export_status=queued|dropped|persisted|failed`;
- never retry with less redaction;
- make readiness fail if outage behavior is untested.

## 5. ObservabilityEnvelope

`RuntimeIdentity.trace_id` is necessary but not sufficient. Every sink-facing event/span must be representable as:

```python
@dataclass(frozen=True)
class ObservabilityEnvelope:
    trace_id: str
    span_id: str
    parent_span_id: str | None
    traceparent: str | None
    run_id: str
    session_id: str
    tenant_id: str
    store_id: str | None
    actor_id: str
    actor_role: str
    capability: str
    event_seq: int
    event_name: str
    span_kind: str
    started_at: str
    ended_at: str | None
    service_name: str
    service_version: str
    deployment_env: str
    graph_version: str
    prompt_version: str
    agent_version: str
    model_name: str | None
    tool_registry_version: str
    model_policy_version: str
    policy_snapshot_hash: str
    data_class: str
    redaction_profile: str
    redaction_policy_ref: str
    trace_policy_ref: str
    retention_class: str
    payload_ref: str | None
    payload_ref_acl: str | None
    cost_ref: str | None
    eval_ref: str | None
    # proposed: policy_event_ref — see PLAN_31 반영 below
```

Implementation note: ~~this is a future contract shape for ports/tests. This docs pass does not modify `src/domain/interfaces/ports.py`.~~ **✅ 2026-06-19 materialize 완료 [PLAN_31 T7-F1]**: `ObservabilityEnvelope`(35필드)가 `src/domain/interfaces/ports.py`에 frozen dataclass로 반영되었고, `test/unit/domain/test_runtime_contracts.py::test_observability_envelope_matches_plan_29_section_5`가 exact-field로 검증한다(GREEN). proposed `policy_event_ref`는 미포함(아래 §5 추가 항목 참조).

#### PLAN_31 반영 — §5 추가 항목

**`policy_event_ref` (proposed) [PLAN_31 T9-F7]**

`ObservabilityEnvelope`에 `policy_event_ref: str | None` 필드 추가를 제안한다. BLOCK/REDACT 등 거버넌스 결정 이벤트(guardrail block, redaction decision, approval-gate reject)가 별도 대시보드가 아니라 **같은 trace 표면**에 흐르도록 바인딩하는 참조 포인터다. 또는 `guardrail_block_span_ref`로 명명할 수 있다.

- 용도: `guardrail.block` / `privacy.policy_decision` span의 이벤트 ID를 envelope에 포함 → 운영자가 단일 trace 뷰에서 "왜 이 run이 차단/리댁션되었는가"를 확인.
- 배치: `eval_ref` 다음 필드로 추가(proposed 표기).
- 착수 조건: `policy_event_ref`는 **proposed** 상태이며, capability 구현 착수 시 팀 트리아지 후 확정. 확정 전까지 envelope 필드로 포함하지 않으며 `guardrail.block` span 자체에 이벤트로만 기록한다.
- 관련 계획: PLAN_06 §Phase 2 거버넌스 이벤트 trace 동거, PLAN_27 §4 런타임 전파.

Required propagation surfaces:

- LangGraph run/root span
- deepagents subagent span
- ModelGateway request/response
- ToolPolicyGateway authorization and tool execution
- context load and OKF/RAG admission
- approval gate and HITL resume
- outbox dispatch
- async review/eval/cron jobs
- BudgetLedger and cost attribution
- readiness/eval sample materialization

## 6. Span Naming and Event Order

Required span names are inherited from SPEC §15.1.1 and PLAN_06:

- `agent.run`
- `agent.step`
- `privacy.policy_decision`
- `redaction.apply`
- `model.turn`
- `output.sanitize`
- `tool.call`
- `approval.gate`
- `driver.call`
- `outbox.dispatch`
- `eval.sample_decision`
- `eval.sample`
- `guardrail.block`
- `trace.persist`

Required event order for model/eval paths remains:

```text
privacy.policy_decision
  -> redaction.apply
  -> model.turn
  -> output.sanitize
  -> eval.sample_decision
  -> trace.persist
```

If `trace.persist` fails, the run may still finish only if local audit has the failure evidence and `trace_policy_ref` allows queued/drop fallback. If the path is high-risk or release-gate evidence, failure is readiness-blocking.

## 7. Redaction and Payload Policy

Redaction happens before any export to LangSmith or external OTel collector.

Required rules:

- Raw secrets, connector credentials, OAuth/API keys, session tokens, signed URLs, 주민번호류, and raw restricted payloads are never exported.
- Confidential customer/employee/store payloads may export only as redacted metadata or payload refs allowed by `data-classification.md`.
- LangSmith prompt/output preview must be suppressed or redacted when payload class is confidential or restricted.
- `payload_ref` must be tenant-scoped, ACL checked, expiry-aware, and revocable.
- Debug traces require explicit policy, non-production scope or break-glass approval, and shorter retention.
- Tenant trace opt-out switches the sink to `disabled_local_only` or `otel_collector_only` metrics-only mode.

Canonical redaction policy refs are defined in `docs/specs/data-classification.md`; PLAN_29 only defines their operational placement. Runtime `redaction_profile` values must map to those refs or fail closed.

#### PLAN_31 반영 — §7 redaction 캡처경계 단방향 강제 [PLAN_31 T7-F3]

redaction 캡처 경계는 **단방향(단일 게이트)**이어야 한다: `원본 → redacted → store`. store 이후의 모든 소비자(annotation queue, eval dataset, LangSmith exporter, audit log)는 **redacted 출력만** 수신한다. 원본 데이터가 이 경계를 넘어 2차 전파되는 경로는 코드 레벨에서 차단되어야 한다.

운영 요구사항:

- redaction hook은 exporter, annotation queue, eval dataset pipeline 각각의 **업스트림 단일 지점**에 배치한다. 소비자별 개별 redaction 로직 금지.
- annotation queue 및 eval dataset이 원본 payload를 참조하는 경우, `payload_ref` ACL 경유만 허용하며 raw payload 직접 전달은 거부한다.
- 테스트 계약: `test/security/test_trace_redaction.py`에 아래 두 케이스를 추가한다(`pytest.mark.awaiting_impl("PLAN_29 redaction_unidirectional")` 마커):
  1. `원본 → redacted → store` 경로에서 store 이후 annotation queue가 원본에 접근하지 못함을 검증.
  2. eval dataset pipeline이 redacted payload만 수신하고 원본 payload_ref ACL 없이는 접근 불가함을 검증.
- `redaction_profile` 값이 `data-classification.md` 정의 외의 값이면 fail-closed(exporter 거부)로 처리한다.

## 8. Retention and Purge

Retention class values are defined in `docs/specs/data-classification.md` and carried by `PolicySnapshotRef`.

Operational requirements:

- Every exported trace/eval sample carries `retention_class`.
- Purge must remove or tombstone LangSmith traces, local payload refs, eval dataset rows, and exported artifacts according to the strongest applicable policy.
- Legal hold blocks deletion only when explicitly attached to the tenant/data class; it does not allow raw external payload export.
- Purge SLA must be documented per retention class in `data-classification.md`.
- High-risk, error, high-cost, and low-eval runs may be sampled at 100%, but the retained object is still redacted metadata + payload ref ACL, not raw payload.

## 9. Eval Dataset Privacy

LangSmith eval and promotion evidence must not become uncontrolled trace dumps.

Required metadata:

- `eval_dataset_ref`
- `dataset_version` or SHA/ref
- `evaluator_version`
- `rubric_version`
- `judge_calibration_report_ref`
- `judge_disagreement_threshold`
- `holdout_dataset_ref`
- `sample_reason`
- `retention_class`
- data-classification matrix row id/hash
- `redaction_policy_ref`
- `trace_policy_ref`
- eval sampling policy
- payload anonymization/redaction status
- original `RuntimeIdentity`
- original `PolicySnapshotRef`

Required privacy rules:

- tenant partitioning is mandatory;
- raw confidential/restricted examples require anonymization or are denied;
- cross-tenant aggregate eval requires anonymization and explicit policy;
- export/share outside Store OS requires approval and data-class policy;
- dataset deletion/purge follows the original sample retention class;
- human-labeled calibration sets carry the same privacy restrictions as eval samples.

#### PLAN_31 반영 — §9 eval 점수 trace 결박 [PLAN_31 T10-F5]

eval 점수는 반드시 발생 시점의 run 컨텍스트와 결박되어야 한다. "떠도는 점수(floating score)"는 규제 증거로 인정되지 않는다.

요구사항:

- eval 저장 스키마에 `run_id`, `trace_id`, `policy_snapshot_hash` 필드를 **NOT NULL**로 강제한다.
- `eval_ref` 포인터는 위 세 필드가 채워지지 않은 eval 레코드를 참조하면 readiness-blocking으로 간주한다.
- LangSmith eval dataset row 및 exported artifact에도 동일 세 필드를 태그로 포함한다.
- 테스트 계약: `test/integration/test_eval_sampling_retention.py`에 "eval 점수 레코드에 run_id·trace_id·policy_snapshot_hash가 NOT NULL임을 검증" 케이스를 추가한다(`pytest.mark.awaiting_impl("PLAN_29 eval_trace_binding")` 마커).
- 근거: PLAN_11 승격 프로포절은 반드시 해당 run_id·trace_id·policy_snapshot_hash를 인용해야 증거력이 있다(PLAN_11 위임 범위, PLAN_29는 eval metadata 배치만 소유).

## 10. Cost, SLO, and Readiness Evidence

PLAN_29 contributes these observability entries to the PLAN_28 readiness manifest schema:

| entry | required evidence | blocking |
|---|---|---|
| `trace_schema` | active test for required span names, envelope fields, and event order | yes |
| `trace_redaction` | active test proving PII/secrets/raw restricted payloads are not exported | yes |
| `metric_dimensions` | active test for latency/reliability/cost/quality dimensions | yes |
| `cost_budget` | active test linking token/cost to run, tenant, feature, model, budget cap | yes |
| `slo_readiness` | active test for latency/error/degraded-mode release thresholds | yes |
| `eval_sampling_retention` | active test for sample reason, retention class, dataset privacy | yes |
| `agent_trace_spans` | active integration test for LangGraph/deepagents span order and payload refs | yes |
| `model_gateway_privacy` | active security test for privacy decision before provider/trace/eval | yes |
| `connector_credentials_no_trace` | active security test that credentials never appear in traces/evals | yes |
| `tenant_trace_isolation` | active security/integration test for tenant-scoped traces and payload refs | yes |

Until these are active or explicitly waived through the PLAN_28 manifest process, W12 must not claim observability readiness as green.

## 11. Implementation Handoff

Future implementation should proceed in this order:

1. Materialize `ObservabilityEnvelope` in the runtime/domain contract or equivalent normalized sink adapter contract.
2. Add local/test sink fakes before LangSmith SDK integration.
3. Implement redaction hook before exporter.
4. Implement sink mode routing and trace-off behavior.
5. Implement LangSmith/OTel exporter wiring.
6. Implement purge workflow and runbook.
7. Connect eval sample metadata to PLAN_11 promotion refs.
8. Update readiness manifest entries and remove `awaiting_impl` markers only when tests are real.

#### PLAN_31 반영 — §11 handoff: ObservabilityEnvelope ports.py 반영 [PLAN_31 T7-F1]

**현재 상태 (명시):** `ObservabilityEnvelope`는 §5에 future contract shape으로 정의되어 있으나 `src/domain/interfaces/ports.py`에 반영되지 않았다. 이는 의도적 설계 결정이며("this docs pass does not modify `ports.py`"), 동시에 **capability 구현 착수의 blocking 전제조건**이다.

**Step 1 상세화 (PLAN_31 T7-F1 흡수):**

capability 구현 착수(위 step 1) 시 첫 번째 작업은 `ObservabilityEnvelope`를 `ports.py`에 반영하는 것이다. 이 작업 없이 capability 루프(EXE-01·MON-03·PEO-01·MON-02)의 trace 배선을 시작하면 타입 계약 없이 흩어진 dict/str 전파가 발생한다.

착수 시 수행 항목:

- `src/domain/interfaces/ports.py`에 `ObservabilityEnvelope` frozen dataclass 추가(§5 필드 그대로, `policy_event_ref`는 팀 트리아지 후 포함 여부 확정).
- `test/unit/domain/test_runtime_contracts.py`에 `ObservabilityEnvelope` exact-field 검증 추가(`pytest.mark.awaiting_impl("PLAN_29 observability_envelope_ports")` 마커 제거는 ports.py 반영 후).
- 해당 PR은 Tier 0 계약 PR(`PolicySnapshotRef`, `SubagentRuntimeManifest` 등)과 동일한 패턴으로 진행한다(PLAN_31 §7.1 Tier 0 적용 로그 참조).
- `ruff check`, `mypy`, `pytest -m "not awaiting_impl"` 전체 GREEN을 확인한 뒤 capability 구현 단계로 진입한다.

## 12. Test Mapping

Current or expected tests:

- `test/unit/observability/test_trace_schema.py`
- `test/unit/observability/test_metric_dimensions.py`
- `test/unit/observability/test_cost_budget.py`
- `test/unit/observability/test_slo_readiness.py`
- `test/integration/test_agent_trace_spans.py`
- `test/integration/test_eval_sampling_retention.py`
- `test/security/test_trace_redaction.py`
- `test/security/test_model_gateway_privacy.py`
- `test/security/test_isolation_surfaces.py`
- `test/security/test_connector_credentials.py`
- future `test/readiness/test_readiness_manifest.py` or equivalent PLAN_28 capstone

New RED stubs must use source-bearing markers, for example `pytest.mark.awaiting_impl("PLAN_29 trace_schema")`.

## 13. Verification

Docs reflection verification:

```powershell
rg -n "PLAN_29|LangSmith|ObservabilityEnvelope|retention_class|redaction_profile|redaction_policy_ref|trace_policy|eval_sampling" docs TESTING.md
rg -n "quality readiness|SLO readiness|cost evidence|readiness manifest" docs/plans/PLAN_25_phase1_wbs.md TESTING.md
pytest -m "not awaiting_impl"
pytest --collect-only -q -m readiness
```

Expected current-state caveat:

- `pytest -m "not awaiting_impl"` should remain green.
- `pytest --collect-only -q -m readiness` may remain limited until PLAN_28 manifest self-check and PLAN_29 observability entries are implemented. Documentation must state this limitation instead of implying release readiness.

---

*내 가게 매니저 · PLAN_29 LangSmith Observability Contract · 2026-06-19*
