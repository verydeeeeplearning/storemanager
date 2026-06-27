# 구현 계획 — PLAN_29 LangSmith Observability Contract

**LangSmith/OTel observability operational overlay · docs-only contract**

| 항목 | 내용 |
|---|---|
| 문서 | LangSmith/OTel Observability 운영 계약 |
| 상태 | Accepted Overlay / Active readiness GREEN |
| 작성일 | 2026-06-19 |
| 근거 | ralplan consensus `.omx/plans/ralplan-langsmith-observability-doc-reflection-20260618T223131Z.md` |
| 상위 | [PLAN_00_index.md](./PLAN_00_index.md) |
| 위임 | Product SPEC owns product behavior/NFR/acceptance. Runtime mechanics는 [PLAN_27](./PLAN_27_agent_runtime_orchestration_contract.md), privacy/readiness substance는 [PLAN_06](./PLAN_06_crosscutting.md), readiness manifest schema는 [PLAN_28](./PLAN_28_agentops_control_plane_ready_kernel.md), eval thresholds는 [PLAN_11](./PLAN_11_eval_promotion.md), marker semantics는 루트 [TESTING.md](../../TESTING.md), privacy vocabulary는 [data-classification.md](../specs/data-classification.md) |

---

## 0. Goal

Phase 1은 full AgentOps control plane을 구현하지 않는다. 그래도 LangGraph active runtime, deepagents planned/contract-only seams, ModelGateway, tool/outbox/review/eval jobs가 남기는 관측성 데이터는 Phase 2 control plane과 LangSmith eval/promotion으로 재사용 가능해야 한다.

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
- TESTING.md names current observability/security/readiness tests; the active PLAN_29 test set is GREEN as of 2026-06-25.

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

> **운영 결정(2026-06-25)**: sink mode=`langsmith_hosted`, project naming=`store-os-prod`/`store-os-dev`, 워크스페이스 RBAC=팀 3인(태환·민수·동건) **전원 Admin**(소규모 팀, 후속 재검토 가능), trace-off=`LANGSMITH_TRACING` env 토글. 키는 워크스페이스 **service key** 권장. env 변수명은 루트 `.env.example`. 키 값은 secret manager/env 전용(문서·커밋·채팅 금지).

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

### 4.5 PLAN_34 반영(proposed) — scale-to-zero/CPU freeze 환경의 export 타이밍

PLAN_34 배포(Cloud Run scale-to-zero, [PLAN_34 §3.2·D34-2])에서는 HTTP 응답(또는 `/tick` 반환) **후 CPU가 throttle/freeze**될 수 있다. 따라서:

- trace/span export는 **요청(tick) 종료 *전*에 flush** 하거나, **durable 로컬 큐(outbox-유사)에 적재**해 후속 tick이 export한다. 응답 후 백그라운드 flush 의존 금지(freeze로 유실).
- `observability_export_status=queued`가 이 durable 적재 상태를 포함하도록 한다(기존 enum 재사용).
- **readiness**: "응답/tick 종료 후 freeze 모사 시 span 유실 0"을 outage 테스트에 포함([PLAN_34 §3.4, PLAN_06 Phase 6]).

`[PLAN_34 §3.2]`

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
- 테스트 계약: `test/integration/test_eval_sampling_retention.py`는 eval sample evidence가 `run_id`·`trace_id`·`policy_snapshot_hash`·retention/privacy reason을 보유함을 검증한다. 영속 sink 레코드 NOT NULL 검증은 실제 eval store adapter 배선 시 확장한다.
- 근거: PLAN_11 승격 프로포절은 반드시 해당 run_id·trace_id·policy_snapshot_hash를 인용해야 증거력이 있다(PLAN_11 위임 범위, PLAN_29는 eval metadata 배치만 소유).

## 10. Cost, SLO, and Readiness Evidence

PLAN_29 contributes these observability entries to the PLAN_28 readiness manifest schema:

Materialized baseline (2026-06-25): these entries are listed in `test/readiness/readiness_manifest.json` and collected by `pytest -m readiness`. `trace_schema`, `trace_redaction`, `metric_dimensions`, `cost_budget`, and `slo_readiness` are GREEN through `src/domain/services/observability.py`; `eval_sampling_retention`, `agent_trace_spans`, `connector_credentials_no_trace`, and `tenant_trace_isolation` are GREEN through active integration/security tests and `src/domain/services/release_gates.py`. Real LangSmith/OTel sink/exporter wiring remains an infrastructure/composition-root task, not an active `awaiting_impl` stub.

| entry | required evidence | blocking |
|---|---|---|
| `trace_schema` | active test for required span names, envelope fields, and event order | yes |
| `trace_redaction` | active test proving PII/secrets/raw restricted payloads are not exported | yes |
| `metric_dimensions` | active test for latency/reliability/cost/quality dimensions | yes |
| `cost_budget` | active test linking token/cost to run, tenant, feature, model, budget cap | yes |
| `slo_readiness` | active test for latency/error/degraded-mode release thresholds | yes |
| `eval_sampling_retention` | active test for sample reason, retention class, dataset privacy | yes |
| `agent_trace_spans` | active integration test for LangGraph span order and payload refs; deepagents span assertions are planned until lifecycle wiring exists | yes |
| `model_gateway_privacy` | active security test for privacy decision before provider/trace/eval | yes |
| `connector_credentials_no_trace` | active security test that credentials never appear in traces/evals | yes |
| `tenant_trace_isolation` | active security/integration test for tenant-scoped traces and payload refs | yes |

All active entries above are green, including PLAN_34 local deployment-readiness entries in the readiness manifest. Production rollout still requires real sink/exporter wiring and operational sign-off.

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
- `test/readiness/readiness_manifest.json` + `test/readiness/test_readiness_manifest.py`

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
- `pytest --collect-only -q -m readiness` should collect the active PLAN_28/29/34 readiness set. Documentation must distinguish local readiness GREEN from real production rollout readiness.

---

## PLAN_33 EDD×Loop 반영 (2026-06-24)

> **출처:** `docs/EDD_LoopEngineering_PLAN_SPEC_반영맵_20260624.md §4.5`(change-set P29-C1~C9) + §5 검증 정정표.
> **성격:** 본 절은 기존 §0~§13 계약을 **재작성하지 않고 추가(additive)** 한다. PLAN_33은 EDD×Loop 합성 **thin overlay**(advisory가 아니라 채택 시 owning PLAN/ports/TESTING에 흡수)이며, 평가 게이트 **배치규칙**만 소유한다. 본 절은 그 배치규칙을 LangSmith/OTel **sink로 내보내는 운영 배선**을 PLAN_29의 소유 책임으로 명문화한다.
> **PLAN_29 소유 책임(이 절이 기록하는 의무):** OTel-native→LangSmith OTLP 배선 · `ObservabilityEnvelope`→OTel span attribute 매핑(네임스페이스 혼용 금지) · Run Rule/Alert REST/Terraform 배선 · online eval extended-retention 비용 + redaction-before-emit · feedback/flywheel sink-facing API(PATCH·typed source·명시 변환) · 25,000 runs/trace 운영 제약 · 의존성 핀.
> **소유권 경계(재정의 금지, 참조만):** 임계값·judge calibration·promotion/canary/rollback·golden flywheel *메커니즘 결정* = **PLAN_11**. 런타임 상태머신·정지 강제 배선·span emit 메커니즘 = **PLAN_27**. privacy 원칙(왜 redact) = **PLAN_06**·`data-classification.md`. readiness manifest schema = **PLAN_28**. 평가 게이트 배치규칙·단일 Evaluation Contract SSOT = **PLAN_33**. 마커/테스트 경로 = **TESTING.md**.

### A. OTLP Exporter 배선 (반영맵 P29-C1)

LangSmith export는 **OTel-native OTLP/HTTP 경로**를 1차 운영 경로로 고정한다. 아래 env·엔드포인트만 정본(반영맵 §5 검증):

| env | 값 | 비고 |
|---|---|---|
| `LANGSMITH_OTEL_ENABLED` | `true` | OTLP export 활성 스위치 |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `https://api.smith.langchain.com/otel` (hosted) / self-host base URL | §4.1 sink mode가 결정 |
| `OTEL_EXPORTER_OTLP_HEADERS` | `x-api-key=<secret-ref>,Langsmith-Project=<project>` | API key는 secret manager 참조만(§4.3) |

운영 요구사항:

- exporter는 `disabled_local_only`·`otel_collector_only` sink mode(§4.1)에서 **비활성(fail-closed)**. `otel_collector_only`는 vendor-neutral collector로만.
- 필요 OTel 의존성은 **proto-http** 경로 정본: `opentelemetry-sdk` + `opentelemetry-exporter-otlp-proto-http`(OTLP/gRPC 아님 — D절 참조).
- `Langsmith-Project` 헤더는 §4.2 project 네이밍(`{env}-{service}-{tenant_or_partition}`)을 따르되, **헤더 tenant 분리가 유일한 격리 통제가 되어선 안 된다**(§4.2 불변식과 정합).
- exporter 실패는 §4.4 Outage Behavior로 회수하며, **재시도 시 redaction을 낮추지 않는다**(§7 단방향 경계 / C절).

> 소유권: sink topology·exporter boundary = PLAN_29(§1 Authority Boundary). 런타임 span emit 메커니즘 = PLAN_27, privacy 값 = PLAN_06 — 미침범.

### B. ObservabilityEnvelope → OTel Span Attribute 매핑 (반영맵 P29-C2 / 네임스페이스 혼용 금지)

LangSmith에는 두 입력 경로가 있고 서로 다른 키를 쓴다 — **혼용 금지**: OTLP 경로(정본)는 `langsmith.*` 네임스페이스, SDK 경로(@traceable·`ls.trace`, 보조)는 `session_id`/`thread_id` metadata. **한 span에 두 네임스페이스를 동시에 쓰지 않는다.**

§5 `ObservabilityEnvelope`(35필드, 이미 ports.py에 materialize됨) → OTLP span attribute 투영:

| Envelope 필드 | OTLP span attribute | 비고 |
|---|---|---|
| `session_id` | `langsmith.trace.session_id` | thread/세션 결합 키. SDK metadata와 **혼용 금지** |
| `span_kind` | `langsmith.span.kind` | §6 span 명명과 함께 |
| `tenant_id`,`store_id`,`capability`,`data_class`,`retention_class`,`policy_snapshot_hash` 등 | `langsmith.metadata.<key>` | §4.2 run tag 동일 키 |
| cost(token/usage) | `usage_metadata`(`input_tokens`/`output_tokens`/`total_tokens`) + `ls_provider`/`ls_model_name` | §10 cost evidence 연결 |
| `trace_id`/`span_id`/`parent_span_id`/`traceparent` | 표준 OTel trace context(W3C `traceparent`) | `checkpoint_id`+`thread_id` ↔ `trace_id`/`run_id` join 키 |

- deepagents subagent span은 `lc_agent_name` 필터로 식별한다. **join 규약:** 동일 `thread_id`를 LangGraph checkpoint thread key이자 LangSmith thread key로 사용한다(§5 Required propagation surfaces와 정합). HITL resume 시 SDK 경로를 보조로 쓸 경우 `tracing_context(parent=headers)`로 parent를 전달한다.
- 한 trace는 **25,000 runs 상한**을 가진다(F절 / §8 sampling 설계 제약).

> 소유권: §1 Authority Boundary — sink-facing correlation field set / required span attributes = PLAN_29. **envelope 필드 정의 자체 = ports.py(35필드 SSOT)**; 본 매핑은 투영일 뿐 필드 추가/변경을 하지 않는다(§5 ObservabilityEnvelope 형상 불변).

#### B-1. 네임스페이스 혼용 금지 RED 센서 (반영맵 P29-C3)

§12 Test Mapping의 `test/unit/observability/test_trace_schema.py`에 케이스를 추가한다(마커 `pytest.mark.awaiting_impl("PLAN_29 span_namespace_no_mix")`):

1. OTLP 경로 export 시 한 span에 `langsmith.trace.session_id`(OTLP)와 SDK `session_id`/`thread_id` metadata가 **동시 부재**임을 검증.
2. `session_id`가 OTLP에서 `langsmith.trace.session_id`로, `span_kind`가 `langsmith.span.kind`로 매핑됨을 검증(본 B절 회귀).

> 소유권: §12 Test Mapping = PLAN_29("New RED stubs must use source-bearing markers" 명시). 마커 문법/semantics 정본 = TESTING.md. `test_trace_schema.py`는 §12에 이미 등재됨.

### C. Run Rule / Alert 배선 — REST/Terraform 전용 (반영맵 P29-C4)

L3 online eval과 alert는 **LangSmith Python client에 대응 메서드가 없다**(§5 정정: `client.online_eval(...)` 같은 메서드 부존재). **REST 또는 Terraform으로만** 선언적·감사가능하게 관리한다.

**Run Rule** — `POST /api/v1/runs/rules`:
`display_name`, `sampling_rate`(필수), `filter`(tenant 필터 `exists(metadata,"tenant_id")`, v0.1.83+), `group_by='thread_id'`, `evaluators[]`(LLM-judge), `code_evaluators[]`(결정론), 환류용 `add_to_dataset_id`/`add_to_annotation_queue_id`/`add_to_dataset_prefer_correction`/`use_corrections_dataset`, `webhooks[]`, `alerts[]`.

**Alert** — `POST /v1/platform/alerts/{session_id}`:
`attribute` ∈ {`latency`,`error_count`,`feedback_score`,`run_latency`,`run_count`,`total_cost`}, `aggregation` ∈ {`avg`,`sum`,`pct`}, `window` 1–60min, `action` ∈ {`pagerduty`,`webhook`,`dynatrace`,`slack`}.

운영 요구사항:

- Run Rule/Alert는 Terraform 또는 REST 스크립트로 선언적·감사가능하게 관리한다.
- `evaluators[]` 환류 결과는 §9 eval dataset privacy(tenant 파티셔닝·redaction)를 따른다.
- Alert action 대상 자격증명은 secret manager ref로만(§4.3).
- PLAN_33 `AutomationTrigger`(schedule/event)는 본 Run Rule로 online eval을 부착한다 — **PLAN_33은 join key만, REST 운영 배선은 PLAN_29 소유.**

> 소유권: §1·§2 — Run Rule/Alert는 sink 운영 배선(REST endpoint·파라미터) = PLAN_29. 임계값·judge calibration·promotion = PLAN_11. Alert attribute 값 = 운영 메트릭(§10 cost/SLO).

### D. online eval = extended-retention 자동승급 비용 + redaction (반영맵 P29-C5)

§8 Retention and Purge의 운영 요구사항을 보강한다(기존 §8 항목 미수정, 추가만):

- **online eval(L3, C절 Run Rule `evaluators[]`) 적용 trace는 LangSmith가 자동으로 extended retention으로 승급한다 — 비용 영향.** 따라서:
  - (a) online eval `sampling_rate`는 비용·25,000 runs/trace 상한(F절)을 고려해 보수적으로 설정한다(예: 정상 5% / 오류 100% — §5 운영 사실).
  - (b) extended-retention 승급 trace도 §7 redaction-before-emit를 위반하지 않는다 — **승급은 보존기간만 늘릴 뿐 raw payload 노출을 허용하지 않는다.**
- online eval extended retention 비용은 §10 `cost_budget`/`slo_readiness` evidence에 **비용 차원으로 포함**한다.

> 소유권: §1 — Redaction/retention operations · Cost/SLO evidence = PLAN_29. privacy 원칙(왜 redact) = PLAN_06.

### E. Feedback & Golden Flywheel Sink-facing 운영 (반영맵 P29-C6)

§9 Eval Dataset Privacy의 운영 배선을 보강한다(§9 metadata/privacy rules 미수정, sink API 운영만 추가):

- feedback 생성: `client.create_feedback(run_id, key, score, comment, correction)`. `correction`=golden seed.
- **feedback 수정은 PATCH** `/api/v1/feedback/{id}` — **POST 재생성이 아니다**(멱등·감사 보존, §5 정정).
- `feedback_source`는 **typed 객체**(App/API/Model/AutoEval) — scalar `feedback_source_type` 문자열로 다루지 않는다(§5 정정). 자동 judge=AutoEval, SME=App/API.
- **trace는 자동으로 dataset이 되지 않는다**("traces are not automatically datasets"). 환류는 **명시적 변환**만: `list_runs(error=False)` → `create_dataset(dataset_name=)` → `create_examples(dataset_id, examples=[{inputs,outputs,metadata}])`. 변환 시 §9 tenant 파티셔닝·anonymization·redaction을 적용한다.
- annotation queue: `create_annotation_queue(name, description, rubric_instructions, rubric_items=[{feedback_key, description, score_descriptions, value_descriptions, is_required}])`. queue payload도 §7 단방향 redaction 경계를 따른다.
- 카테고리 라벨: `client.create_feedback_config(key, feedback_config={'type':'categorical','categories':[{'value':1,'label':'Pass'},{'value':0,'label':'Fail'}]})`.
- **dataset 버전 좌표는 content-SHA가 아니라 `as_of`/`tag`다**(§5 정정): `update_dataset_tag(as_of=, tag=)` + `list_examples(as_of=)`.

PLAN_33 `FlywheelCandidate`(3단계 게이트: `sme_approved ∧ redaction_applied ∧ assertion_eval_passed`)가 위 명시 변환의 게이트 플래그를 보유한다 — 본 절은 그 변환의 LangSmith sink-facing API 배치만 제공한다.

> 소유권: §1 — Eval trace linkage(run/eval evidence metadata) = PLAN_29; thresholds/calibration/canary/rollback·golden flywheel *메커니즘 결정* = PLAN_11. feedback create/PATCH·`feedback_source`·trace→dataset 변환·`as_of`/`tag` = sink-facing 운영 API(PLAN_29).

### F. 25,000 runs/trace 운영 상한 (반영맵 P29-C7)

한 trace의 **25,000 runs 상한**은 운영 설계 제약이다: 장기 trajectory(L1 run)·다수 subagent fan-out이 한 trace에 누적되어 상한을 넘으면 trace가 잘리거나 거부될 수 있다.

- (a) 긴 trajectory는 session/thread 경계로 분할한다(`langsmith.trace.session_id`로 묶음 — B절 join 규약).
- (b) C절 Run Rule `sampling_rate`·§8 retention sampling을 이 상한과 함께 산정한다.
- §10 `slo_readiness`/`agent_trace_spans` evidence가 검증한다.

> 소유권: §1 sink topology·sink-facing operations·readiness evidence = PLAN_29. session/thread 경계는 B절 join 규약 참조만(runtime 상태머신 = PLAN_27 아님).

### G. Dependency Pins (반영맵 P29-C8 — §14 신설분)

| 의존성 | 핀 | 용도 |
|---|---|---|
| `langsmith` | `>=0.7.13` | client(`create_dataset`/`create_examples`/`evaluate`/`aevaluate`/`create_feedback`), tenant filter `exists(metadata,...)`(v0.1.83+), pytest plugin |
| `opentelemetry-sdk` | (otel exporter 호환) | OTLP span emit(A절) |
| `opentelemetry-exporter-otlp-proto-http` | (sdk 호환) | LangSmith OTLP/HTTP export(A절, **proto-http** — gRPC 아님) |

운영 요구사항:

- 위 패키지(특히 `openevals`/`agentevals` 추가 시)는 **infrastructure 레이어에서만** import한다(Clean Arch — domain/application 의존 금지). domain/application은 sink·exporter·LangSmith client를 직접 import하지 않는다.
- langsmith CI pytest 경로(`langsmith[pytest]`)도 sink-facing 운영 의존성으로 귀속하며, 마커/테스트 경로 정본은 TESTING.md다.
- ⚠️ **착수 시 라이브 재검증(반영맵 §8 Q14):** `langsmith>=0.7.13` 및 OTel 패키지의 정확한 호환 버전 매트릭스, Run Rule REST body 필드·Alert attribute enum은 LangSmith API 버전에 따라 변동 가능하다 — 구현 직전 **context7 MCP / 공식 docs로 라이브 재확인**한다(AGENTS.md `docs_link_only` 정책: 외부 URL은 discovery 전용, 구현 근거 인용 금지).

> 소유권: sink/exporter 의존성 핀 = PLAN_29(§1 exporter boundary, §11 Implementation Handoff). openevals/agentevals infra 격리 = Clean Arch 정본 참조만. 마커/테스트 경로 = TESTING.md.

### H. Normative Anchor Map / Authority Boundary 갱신 (반영맵 P29-C9)

§2 Normative Anchor Map에 다음 행을 **개념적으로 추가**한다(아래는 추가될 행의 내용 — 기존 §2 표 본문은 미수정, 본 절이 보유):

| Contract | Normative anchor | PLAN_29 contribution |
|---|---|---|
| L2/L3 eval sink wiring (EDD 4중 루프) | PLAN_33 (EDD×Loop 합성), PLAN_11 (thresholds) | L2 offline eval은 `evaluate()/aevaluate()`, L3 online eval은 Run Rule REST(C절); PLAN_33이 배치한 게이트(code/LLM-judge/HITL)의 LangSmith sink-facing 배선을 PLAN_29가 제공 |

또한 §1 Authority Boundary 표 `Eval trace linkage` 행의 `Delegated authority` 칸에 다음을 **개념적으로 보강**한다(기존 행 미수정, 본 절이 명시): "PLAN_33 owns 4중 평가루프 배치 규칙 및 단일 Evaluation Contract SSOT(배치만; sink 배선은 PLAN_29, thresholds는 PLAN_11)."

> 소유권: §2 Normative Anchor Map = PLAN_29. 임계값 = PLAN_11, 배치규칙 = PLAN_33, sink 배선 = PLAN_29 — 3분할 유지.

### I. 검증된 LangSmith API 정정 준수 (반영맵 §5)

본 절의 모든 LangSmith API 표기는 반영맵 §5 검증 정정표를 준수한다(추측 금지). 핵심 정정 요약(PLAN_29 sink 관련):

| 영역 | ❌ 틀린 가정 | ✅ 검증된 정정 |
|---|---|---|
| feedback 수정 | `create_feedback` 덮어쓰기 / POST 재생성 | **PATCH** `/api/v1/feedback/{id}`(멱등·감사) |
| feedback_source | scalar `feedback_source_type` 문자열 | **typed 객체**(App/API/Model/AutoEval) |
| alert 엔드포인트 | `POST /v1/alerts/rules` | **`POST /v1/platform/alerts/{session_id}`** |
| dataset 버전 | content-SHA 조회 | **`as_of`/`tag`**: `update_dataset_tag(as_of=,tag=)` + `list_examples(as_of=)` |
| online eval / Run Rule | `client.online_eval(...)` Python 메서드 | **메서드 없음** → **REST `POST /api/v1/runs/rules`** 또는 Terraform |
| 네임스페이스 | OTLP `langsmith.*` 와 SDK metadata 혼용 | **혼용 금지** — OTLP 정본(`langsmith.trace.session_id`/`langsmith.span.kind`/`langsmith.metadata.<k>`) |
| trace→dataset | 자동 dataset화 | **"traces are not automatically datasets"** — 명시 변환만 |
| 의존성 | OTLP/gRPC | **proto-http**(`opentelemetry-exporter-otlp-proto-http`) |

### J. PLAN_29 RED/sink 의무 요약 (PLAN_33 위임 흡수)

PLAN_33이 위임한 sink-facing RED 스텁 중 **PLAN_29가 GREEN으로 만들 책임**을 지는 항목:

| RED/sensor | 마커 | PLAN_29 소유 의무 |
|---|---|---|
| `test/unit/observability/test_trace_schema.py`(네임스페이스 혼용 금지 케이스) | `awaiting_impl("PLAN_29 span_namespace_no_mix")` | B절 OTLP 매핑·혼용 금지 sink 동작 구현 시 GREEN |
| `test/unit/observability/test_cost_budget.py` | (§12) | D절 online eval extended-retention 비용 차원 evidence |
| `test/unit/observability/test_slo_readiness.py` | (§12) | F절 25,000 runs/trace·sampling 운영 evidence |
| `test/integration/test_eval_sampling_retention.py` | (§12, PLAN_31 `eval_trace_binding` 포함) | E절 feedback/flywheel 명시 변환 + retention sink 운영 |
| `test/security/test_trace_redaction.py` | (§12, PLAN_31 `redaction_unidirectional` 포함) | A절 재시도 시 redaction 미저감 + D(b) extended-retention redaction 불변 |

> PLAN_33 `FlywheelCandidate`/`AutomationTrigger`의 도메인 계약 sentinel·라우팅 security 테스트는 PLAN_33/ports 소유다. PLAN_29는 그 계약이 LangSmith sink로 흐르는 **운영 배선**(feedback/dataset 변환·Run Rule·OTLP)만 GREEN으로 만들 책임을 진다.

---

*내 가게 매니저 · PLAN_29 LangSmith Observability Contract · 2026-06-19 (PLAN_33 EDD×Loop 반영 추가 2026-06-24)*
