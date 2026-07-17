-- Preserve provider usage provenance and charge conservative reservations for estimates.

ALTER TABLE model_budget_reservations
  ADD COLUMN reported_input_tokens bigint CHECK (reported_input_tokens >= 0),
  ADD COLUMN reported_output_tokens bigint CHECK (reported_output_tokens >= 0),
  ADD COLUMN reported_cost_krw bigint CHECK (reported_cost_krw >= 0),
  ADD COLUMN usage_provenance text CHECK (usage_provenance IN ('measured', 'estimated')),
  ADD COLUMN usage_estimator_version text
    CHECK (usage_estimator_version IS NULL OR NULLIF(BTRIM(usage_estimator_version), '') IS NOT NULL);

-- Legacy settlements did not distinguish provider counters from local fallback estimates.
-- Treat them conservatively and retain their original counters as reported evidence.
ALTER TABLE model_budget_reservations DISABLE TRIGGER model_budget_first_settlement;
UPDATE model_budget_reservations
SET reported_input_tokens = actual_input_tokens,
    reported_output_tokens = actual_output_tokens,
    reported_cost_krw = actual_cost_krw,
    usage_provenance = 'estimated',
    usage_estimator_version = 'legacy-unclassified',
    actual_input_tokens = GREATEST(actual_input_tokens, reserved_input_tokens),
    actual_output_tokens = GREATEST(actual_output_tokens, reserved_output_tokens),
    actual_cost_krw = GREATEST(actual_cost_krw, reserved_cost_krw)
WHERE status = 'settled';
ALTER TABLE model_budget_reservations ENABLE TRIGGER model_budget_first_settlement;

ALTER TABLE model_budget_reservations
  ADD CONSTRAINT model_budget_usage_evidence_matches_status CHECK (
    (status = 'reserved'
      AND reported_input_tokens IS NULL
      AND reported_output_tokens IS NULL
      AND reported_cost_krw IS NULL
      AND usage_provenance IS NULL
      AND usage_estimator_version IS NULL)
    OR
    (status = 'settled'
      AND reported_input_tokens IS NOT NULL
      AND reported_output_tokens IS NOT NULL
      AND reported_cost_krw IS NOT NULL
      AND usage_provenance IS NOT NULL
      AND usage_estimator_version IS NOT NULL)
  );

GRANT UPDATE (
  reported_input_tokens, reported_output_tokens, reported_cost_krw,
  usage_provenance, usage_estimator_version
) ON model_budget_reservations TO app;
