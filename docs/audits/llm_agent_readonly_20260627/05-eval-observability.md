# 05 Evaluation And Observability

Gate: FAIL.

Findings:

- F-010 HIGH: LangSmith external export bypasses the common trace/redaction policy path. See `04-agent-security.md`.
- F-012 HIGH: OTel exporter starts a fresh span and ignores incoming `traceparent`, `trace_id`, `span_id`, and `parent_span_id`; span attributes do not include enough stable checkpoint/eval IDs (`run_id` and event sequence). This breaks trajectory joining. Evidence: `src/infrastructure/observability/otel_exporter.py:47-61`, `src/domain/services/observability.py:110-129`.
- F-013 HIGH: Cost readiness sums per-call integer `estimated_cost_krw`; pricing code explicitly warns sub-KRW calls round to zero and must be aggregated by tokens for run budgets. Many small calls can undercount spend. Evidence: `src/domain/services/observability.py:155-190`, `src/infrastructure/model/pricing.py:39-49`.
- F-014 HIGH: `ModelRequest` has no sampling envelope. Replay cannot prove deterministic model behavior across provider/version changes. Evidence: `src/domain/interfaces/ports.py:235-267`.
- F-028 MEDIUM: `run_agent_loop()` checks budgets but does not use no-progress/stalled detection; repeated non-progress can run until generic budget exhaustion. Evidence: `src/application/kernel.py:69-90`.
- F-029 MEDIUM: `propose_autonomy_upgrade()` gates only aggregate quality metrics, T0/L4, and admin approval. It lacks sample size, confidence interval, rollback history, evaluator version, holdout refs, and calibration evidence. Evidence: `src/domain/services/release_gates.py:110-126`.
- F-030 MEDIUM: Readiness can mark online eval automation release-ready while `run_rule_policy.py` remains policy-only and real Run Rule/alert automation is deferred. Evidence: `test/readiness/readiness_manifest.json`, `src/application/automations/run_rule_policy.py`.

