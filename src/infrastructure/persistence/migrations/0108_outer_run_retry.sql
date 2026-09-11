-- PLAN_66 RUN-03: retries belong to the durable run, including abandoned leases.
-- Separate from node RuntimeControlKnobs: deployment changes cannot enlarge an
-- already claimed run's frozen outer allowance. Existing rows freeze on claim.
ALTER TABLE graph_runs
  ADD COLUMN outer_failure_count integer NOT NULL DEFAULT 0
    CHECK (outer_failure_count BETWEEN 0 AND 11),
  ADD COLUMN outer_retry_policy jsonb
    CHECK (outer_retry_policy IS NULL OR jsonb_typeof(outer_retry_policy) = 'object'),
  ADD COLUMN retry_not_before timestamptz,
  ADD COLUMN last_failure jsonb
    CHECK (last_failure IS NULL OR jsonb_typeof(last_failure) = 'object'),
  ADD COLUMN last_failure_at timestamptz;

COMMENT ON COLUMN graph_runs.outer_failure_count IS
  'Lifetime count of fenced reported failures and expired leases; successful steps do not reset it.';
COMMENT ON COLUMN graph_runs.retry_not_before IS
  'Durable outer retry admission time, enforced in addition to lease/stop/approval predicates.';
COMMENT ON COLUMN graph_runs.last_failure_at IS
  'Failure observation time; updated_at and run_version also change on claim/renew and are not progress.';

CREATE FUNCTION enforce_outer_run_retry_freeze() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.outer_retry_policy IS NOT NULL
    AND OLD.outer_retry_policy IS DISTINCT FROM NEW.outer_retry_policy
  THEN
    RAISE EXCEPTION 'outer run retry policy is immutable' USING ERRCODE = '42501';
  END IF;
  IF NEW.outer_failure_count < OLD.outer_failure_count
    OR NEW.outer_failure_count > OLD.outer_failure_count + 1
  THEN
    RAISE EXCEPTION 'outer run failure count must advance one attempt at a time'
      USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER outer_run_retry_freeze
  BEFORE UPDATE OF outer_retry_policy, outer_failure_count ON graph_runs
  FOR EACH ROW EXECUTE FUNCTION enforce_outer_run_retry_freeze();
