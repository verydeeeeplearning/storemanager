-- PLAN68 K07: each recheck round records how it read its source.
--
-- source_coverage (0148) says how complete the data was. source_read_state says whether the
-- round could read the source and compare it with the previous round of the same case:
--   read_unchanged / read_changed  read succeeded and the digest matched / differed
--   no_baseline                    read succeeded but no earlier round had a digest
--   stale                          read succeeded but the source was too old to trust
--   read_failed                    the source could not be read; no digest exists
-- A failed read or a missing baseline is therefore never counted as 'no change'.
-- Rows written before this migration keep NULL in both columns.
ALTER TABLE agent_manager_recheck_results
  ADD COLUMN source_read_state text NULL
    CHECK(source_read_state IS NULL OR source_read_state IN (
      'read_unchanged','read_changed','read_failed','stale','no_baseline')),
  ADD COLUMN source_digest text NULL
    CHECK(source_digest IS NULL OR source_digest ~ '^[0-9a-f]{64}$'),
  ADD CONSTRAINT agent_manager_recheck_results_digest_matches_read
    CHECK((source_digest IS NOT NULL)
      = (source_read_state IS NOT NULL AND source_read_state<>'read_failed'));
CREATE INDEX agent_manager_recheck_results_case_digest
  ON agent_manager_recheck_results(tenant_id,case_id,decided_at DESC)
  WHERE source_digest IS NOT NULL;
