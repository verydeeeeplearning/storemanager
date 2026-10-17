-- PLAN71 R2.1 (RM-01): 위임 근거로 접수한 업무와 사람이 검토해 접수한 업무를 구분합니다.
-- 접수 snapshot에 접수 근거와, 위임 근거일 때 근거 정책 판을 남깁니다. 기존 snapshot은 모두
-- 사람 검토(human_review)입니다. 사람 접수 증명을 위임으로 대신하지 않고 근거 열로 구분합니다.
ALTER TABLE agent_accepted_intent_snapshots
  ADD COLUMN acceptance_basis text NOT NULL DEFAULT 'human_review'
    CHECK(acceptance_basis IN ('human_review','standing_delegation')),
  ADD COLUMN delegation_action text,
  ADD COLUMN delegation_policy_refs text[],
  ADD COLUMN delegation_compiled_digest text,
  ADD CONSTRAINT standing_acceptance_shape CHECK(
    (acceptance_basis='human_review' AND delegation_action IS NULL
      AND delegation_policy_refs IS NULL AND delegation_compiled_digest IS NULL)
    OR (acceptance_basis='standing_delegation' AND producer_kind='agent'
      AND delegation_action IS NOT NULL AND delegation_policy_refs IS NOT NULL
      AND cardinality(delegation_policy_refs) BETWEEN 1 AND 4
      AND array_position(delegation_policy_refs,NULL) IS NULL
      AND delegation_compiled_digest ~ '^sha256:[0-9a-f]{64}$'));

-- 위임 접수는 근거가 되는 정책 판이 실제로 그 행동을 허용해야 남습니다.
-- 애플리케이션이 잘못 판단해도 근거 없는 접수가 커밋되지 않도록 데이터베이스에서 한 번 더 확인합니다.
CREATE OR REPLACE FUNCTION app.require_standing_acceptance_basis()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE
  feature text; expected text; ref text; v delegation_policy_versions; granted boolean := false;
BEGIN
  feature := NEW.payload->'reviewed_payload'->>'feature_id';
  expected := CASE feature WHEN 'F03' THEN 'accept_schedule_work'
    WHEN 'F05' THEN 'accept_margin_work' WHEN 'F06' THEN 'accept_grant_work' END;
  IF expected IS NULL OR NEW.delegation_action IS DISTINCT FROM expected THEN
    RAISE EXCEPTION 'standing acceptance action differs from its feature' USING ERRCODE='23503';
  END IF;
  FOREACH ref IN ARRAY NEW.delegation_policy_refs LOOP
    IF ref !~ '^delegation-policy:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:v[0-9]+$' THEN
      RAISE EXCEPTION 'standing acceptance policy reference is malformed' USING ERRCODE='23503';
    END IF;
    SELECT * INTO v FROM delegation_policy_versions WHERE tenant_id=NEW.tenant_id
      AND policy_id=split_part(ref,':',2)::uuid AND version=substr(split_part(ref,':',3),2)::integer;
    IF NOT FOUND
      OR (v.store_id IS NOT NULL AND v.store_id<>NEW.store_id)
      OR (v.feature_id IS NOT NULL AND v.feature_id<>feature)
      OR v.effective_from>NEW.accepted_at
      OR (v.expires_at IS NOT NULL AND v.expires_at<=NEW.accepted_at) THEN
      RAISE EXCEPTION 'standing acceptance policy is not active for this store and feature'
        USING ERRCODE='23503';
    END IF;
    -- 같은 흐름에 더 새 판이 있으면 낡은 근거입니다. 정책을 쓰는 쪽은 효과가 끝날 때까지 기다리므로
    -- 커밋된 더 새 판은 접수보다 먼저 확정된 것입니다.
    IF EXISTS(SELECT 1 FROM delegation_policy_versions n WHERE n.tenant_id=v.tenant_id
        AND n.policy_id=v.policy_id AND n.version>v.version) THEN
      RAISE EXCEPTION 'standing acceptance relies on a superseded policy version' USING ERRCODE='23503';
    END IF;
    IF NEW.delegation_action=ANY(v.forbidden_actions) THEN
      RAISE EXCEPTION 'standing acceptance action is prohibited' USING ERRCODE='23503';
    END IF;
    IF NEW.delegation_action=ANY(v.allowed_a0_actions) THEN granted := true; END IF;
  END LOOP;
  IF NOT granted THEN
    RAISE EXCEPTION 'standing acceptance has no granting policy version' USING ERRCODE='23503';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER standing_acceptance_basis AFTER INSERT ON agent_accepted_intent_snapshots
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.acceptance_basis='standing_delegation')
  EXECUTE FUNCTION app.require_standing_acceptance_basis();
REVOKE ALL ON FUNCTION app.require_standing_acceptance_basis() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.require_standing_acceptance_basis() TO app;
