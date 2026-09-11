-- PLAN_66 BUD-03: immutable report lineage identifies exact versions/hashes.
-- Historical reports did not retain these bindings; empty arrays mean unknown
-- historical lineage. Do not infer the old snapshot from today's latest rows.
ALTER TABLE commercial_cost_reports
  ADD COLUMN evidence_versions jsonb NOT NULL DEFAULT '[]'::jsonb
    CHECK (jsonb_typeof(evidence_versions) = 'array'),
  ADD COLUMN allocation_versions jsonb NOT NULL DEFAULT '[]'::jsonb
    CHECK (jsonb_typeof(allocation_versions) = 'array');

COMMENT ON COLUMN commercial_cost_reports.evidence_versions IS
  'Frozen [evidence_ref, evidence_version, evidence_hash] bindings; [] is unavailable for legacy reports.';
COMMENT ON COLUMN commercial_cost_reports.allocation_versions IS
  'Frozen [allocation_ref, allocation_version, allocation_hash] bindings, including allocations contributing to shared remainders.';
