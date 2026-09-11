-- Loss-making contracts have negative contribution margins. Costs and customer
-- charges keep their existing non-negative input contract.
ALTER TABLE commercial_cost_evidence
  DROP CONSTRAINT commercial_cost_evidence_amount_minor_check;
ALTER TABLE commercial_cost_evidence
  ADD CONSTRAINT commercial_cost_evidence_signed_amount_check CHECK (
    amount_minor IS NULL OR amount_minor >= 0 OR evidence_kind = 'contribution_margin'
  );
