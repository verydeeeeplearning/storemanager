-- PLAN_39 M4 hardening -- subject isolation and database-owned lifecycle authority.
-- 0031 may already be deployed, so this migration only adds/replaces contracts.

DROP POLICY IF EXISTS tenant_isolation ON agent_soft_memories;
DROP POLICY IF EXISTS tenant_isolation ON agent_soft_memory_events;

CREATE POLICY soft_memory_subject_read ON agent_soft_memories
  FOR SELECT TO app
  USING (
    tenant_id = app.current_tenant_id()
    AND user_id::text = app.current_actor_id()
    AND app.current_actor_role() IS NOT NULL
    AND EXISTS (
      SELECT 1 FROM tenant_memberships AS membership
      WHERE membership.tenant_id = agent_soft_memories.tenant_id
        AND membership.user_id = app.current_actor_id()
        AND membership.status = 'active'
    )
  );

CREATE POLICY soft_memory_event_subject_read ON agent_soft_memory_events
  FOR SELECT TO app
  USING (
    tenant_id = app.current_tenant_id()
    AND user_id::text = app.current_actor_id()
    AND app.current_actor_role() IS NOT NULL
    AND EXISTS (
      SELECT 1 FROM tenant_memberships AS membership
      WHERE membership.tenant_id = agent_soft_memory_events.tenant_id
        AND membership.user_id = app.current_actor_id()
        AND membership.status = 'active'
    )
  );

-- A proposal is non-authoritative. This is the only app-role insert path and it
-- always binds the row and its audit event to the verified subject GUC.
CREATE OR REPLACE FUNCTION app.insert_soft_memory_proposal(
  p_id uuid,
  p_event_id uuid,
  p_tenant_id uuid,
  p_user_id uuid,
  p_agent_name text,
  p_memory_kind text,
  p_memory_key text,
  p_value text,
  p_value_digest text,
  p_provenance_ref text,
  p_source_digest text,
  p_consent_ref text,
  p_consent_record_id uuid,
  p_legal_basis text,
  p_confidence numeric,
  p_status text,
  p_quarantine_reasons text[],
  p_conflicts_with uuid,
  p_conflicts_with_version integer,
  p_proposed_at timestamptz,
  p_expires_at timestamptz
) RETURNS SETOF agent_soft_memories
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  existing agent_soft_memories%ROWTYPE;
  inserted agent_soft_memories%ROWTYPE;
BEGIN
  IF session_user <> 'app'
    OR p_tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR p_user_id::text IS DISTINCT FROM app.current_actor_id()
    OR app.current_actor_role() IS NULL
    OR p_status NOT IN ('proposed','quarantined')
    OR NOT EXISTS (
      SELECT 1 FROM tenant_memberships AS membership
      WHERE membership.tenant_id = p_tenant_id
        AND membership.user_id = app.current_actor_id()
        AND membership.status = 'active'
    )
    OR NOT EXISTS (
      SELECT 1 FROM consent_records AS consent
      WHERE consent.tenant_id = p_tenant_id
        AND consent.id = p_consent_record_id
        AND consent.subject_id = p_user_id::text
        AND consent.purpose = 'agent_soft_memory'
        AND consent.channel = 'agent'
        AND consent.status = 'granted'
    )
  THEN
    RAISE EXCEPTION 'soft memory proposal requires its verified active subject and consent'
      USING ERRCODE = '42501';
  END IF;

  SELECT * INTO existing FROM agent_soft_memories
    WHERE tenant_id = p_tenant_id AND id = p_id FOR SHARE;
  IF existing.id IS NOT NULL THEN
    IF ROW(
      existing.tenant_id,existing.user_id,existing.agent_name,existing.memory_kind,
      existing.memory_key,existing.value,existing.value_digest,existing.provenance_ref,
      existing.source_digest,existing.consent_ref,existing.consent_record_id,
      existing.legal_basis,existing.confidence,existing.quarantine_reasons,
      existing.conflicts_with,existing.conflicts_with_version,existing.proposed_at,
      existing.expires_at
    ) IS DISTINCT FROM ROW(
      p_tenant_id,p_user_id,p_agent_name,p_memory_kind,p_memory_key,p_value,
      p_value_digest,p_provenance_ref,p_source_digest,p_consent_ref,
      p_consent_record_id,p_legal_basis,p_confidence,p_quarantine_reasons,
      p_conflicts_with,p_conflicts_with_version,p_proposed_at,p_expires_at
    ) THEN
      RAISE EXCEPTION 'soft memory proposal id is bound to another envelope'
        USING ERRCODE = '23514';
    END IF;
    RETURN NEXT existing;
    RETURN;
  END IF;

  INSERT INTO agent_soft_memories(
    id,tenant_id,user_id,agent_name,memory_kind,memory_key,value,value_digest,
    provenance_ref,source_digest,consent_ref,consent_record_id,legal_basis,
    confidence,status,quarantine_reasons,requires_approval,conflicts_with,
    conflicts_with_version,proposed_at,expires_at,version
  ) VALUES (
    p_id,p_tenant_id,p_user_id,p_agent_name,p_memory_kind,p_memory_key,p_value,
    p_value_digest,p_provenance_ref,p_source_digest,p_consent_ref,
    p_consent_record_id,p_legal_basis,p_confidence,p_status,p_quarantine_reasons,
    true,p_conflicts_with,p_conflicts_with_version,p_proposed_at,p_expires_at,1
  ) RETURNING * INTO inserted;

  INSERT INTO agent_soft_memory_events(
    id,tenant_id,user_id,memory_id,event_name,actor_id,event_ref,details
  ) VALUES (
    p_event_id,p_tenant_id,p_user_id,p_id,p_status,app.current_actor_id(),
    'memory:' || p_id::text || ':v1',
    jsonb_build_object('quarantine_reasons',p_quarantine_reasons)
  );
  RETURN NEXT inserted;
END
$$;

-- Activation is one database transaction: exact approved evidence, stale-conflict
-- check, supersede, activate, and audit. No direct app UPDATE can bypass it.
CREATE OR REPLACE FUNCTION app.activate_soft_memory(
  p_tenant_id uuid,
  p_user_id uuid,
  p_agent_name text,
  p_memory_id uuid,
  p_expected_version integer,
  p_approved_at timestamptz,
  p_approval_id uuid,
  p_approval_ref text,
  p_event_id uuid
) RETURNS SETOF agent_soft_memories
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  candidate agent_soft_memories%ROWTYPE;
  active agent_soft_memories%ROWTYPE;
BEGIN
  IF session_user <> 'app'
    OR p_tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR p_user_id::text IS DISTINCT FROM app.current_actor_id()
    OR app.current_actor_role() IS NULL
    OR NOT EXISTS (
      SELECT 1 FROM tenant_memberships AS membership
      WHERE membership.tenant_id = p_tenant_id
        AND membership.user_id = app.current_actor_id()
        AND membership.status = 'active'
    )
  THEN
    RETURN;
  END IF;

  SELECT * INTO candidate FROM agent_soft_memories
    WHERE tenant_id = p_tenant_id AND user_id = p_user_id
      AND agent_name = p_agent_name AND id = p_memory_id FOR UPDATE;
  IF candidate.id IS NULL
    OR candidate.status <> 'proposed'
    OR candidate.version <> p_expected_version
    OR candidate.expires_at <= p_approved_at
    OR NOT candidate.requires_approval
    OR p_approval_ref <> 'approval:' || p_approval_id::text
    OR NOT EXISTS (
      SELECT 1 FROM consent_records AS consent
      WHERE consent.tenant_id = p_tenant_id
        AND consent.id = candidate.consent_record_id
        AND consent.subject_id = p_user_id::text
        AND consent.purpose = 'agent_soft_memory'
        AND consent.channel = 'agent'
        AND consent.status = 'granted'
    )
    OR NOT EXISTS (
      SELECT 1 FROM approval_requests AS approval
      WHERE approval.tenant_id = p_tenant_id
        AND approval.id = p_approval_id
        AND approval.required_role = 'subject'
        AND approval.action_risk_tier = 'R2'
        AND approval.target_kind = 'soft_memory'
        AND approval.target_id = p_memory_id::text
        AND approval.action_hash = candidate.value_digest
        AND approval.status = 'approved'
        AND approval.decided_by::text = app.current_actor_id()
        AND approval.requester_actor_id::text <> app.current_actor_id()
        AND approval.preview_ref =
          'memory-preview:' || p_memory_id::text || ':' || approval.preview_hash
        AND approval.payload_ref =
          'memory:' || p_memory_id::text || ':activate:v' || p_expected_version::text
        AND approval.outbox_job_type = 'soft_memory_activate'
        AND approval.outbox_idempotency_key =
          'soft-memory-activate:' || p_memory_id::text
        AND approval.idempotency_key = 'soft-memory:' || p_memory_id::text
    )
  THEN
    RETURN;
  END IF;

  SELECT * INTO active FROM agent_soft_memories
    WHERE tenant_id = p_tenant_id AND user_id = p_user_id
      AND agent_name = p_agent_name
      AND memory_kind = candidate.memory_kind AND memory_key = candidate.memory_key
      AND status = 'active' FOR UPDATE;
  IF candidate.conflicts_with IS NULL THEN
    IF active.id IS NOT NULL THEN
      RETURN;
    END IF;
  ELSIF active.id IS NULL
    OR active.id IS DISTINCT FROM candidate.conflicts_with
    OR active.version IS DISTINCT FROM candidate.conflicts_with_version
  THEN
    RETURN;
  ELSE
    UPDATE agent_soft_memories SET status='superseded',version=version+1
      WHERE tenant_id=p_tenant_id AND id=active.id AND version=active.version;
  END IF;

  UPDATE agent_soft_memories SET
      status='active',approved_at=p_approved_at,approved_by=p_user_id,
      approval_ref=p_approval_ref,approval_request_id=p_approval_id,version=version+1
    WHERE tenant_id=p_tenant_id AND id=p_memory_id AND version=p_expected_version
    RETURNING * INTO candidate;
  IF candidate.id IS NULL THEN
    RETURN;
  END IF;
  INSERT INTO agent_soft_memory_events(
    id,tenant_id,user_id,memory_id,event_name,actor_id,event_ref,details
  ) VALUES (
    p_event_id,p_tenant_id,p_user_id,p_memory_id,'approved',app.current_actor_id(),
    'memory:' || p_memory_id::text || ':v' || candidate.version::text,
    jsonb_build_object('approval_ref',p_approval_ref)
  );
  RETURN NEXT candidate;
END
$$;

CREATE OR REPLACE FUNCTION app.tombstone_soft_memory(
  p_tenant_id uuid,
  p_user_id uuid,
  p_agent_name text,
  p_memory_id uuid,
  p_expected_version integer,
  p_tombstoned_at timestamptz,
  p_reason text,
  p_event_id uuid
) RETURNS SETOF agent_soft_memories
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  memory agent_soft_memories%ROWTYPE;
BEGIN
  IF session_user <> 'app'
    OR p_tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR p_user_id::text IS DISTINCT FROM app.current_actor_id()
    OR app.current_actor_role() IS NULL
    OR NOT EXISTS (
      SELECT 1 FROM tenant_memberships AS membership
      WHERE membership.tenant_id = p_tenant_id
        AND membership.user_id = app.current_actor_id()
        AND membership.status = 'active'
    )
  THEN
    RETURN;
  END IF;
  SELECT * INTO memory FROM agent_soft_memories
    WHERE tenant_id=p_tenant_id AND user_id=p_user_id
      AND agent_name=p_agent_name AND id=p_memory_id FOR UPDATE;
  IF memory.id IS NULL OR memory.version <> p_expected_version
    OR memory.status IN ('tombstoned','expired','superseded')
  THEN
    RETURN;
  END IF;
  UPDATE agent_soft_memories SET
      status='tombstoned',tombstoned_at=p_tombstoned_at,
      tombstone_reason=p_reason,version=version+1
    WHERE tenant_id=p_tenant_id AND id=p_memory_id AND version=p_expected_version
    RETURNING * INTO memory;
  IF memory.id IS NULL THEN
    RETURN;
  END IF;
  INSERT INTO agent_soft_memory_events(
    id,tenant_id,user_id,memory_id,event_name,actor_id,event_ref,details
  ) VALUES (
    p_event_id,p_tenant_id,p_user_id,p_memory_id,'deleted',app.current_actor_id(),
    'memory:' || p_memory_id::text || ':v' || memory.version::text,
    jsonb_build_object('reason',p_reason)
  );
  RETURN NEXT memory;
END
$$;

CREATE OR REPLACE FUNCTION app.withdraw_soft_memory_consent(
  p_tenant_id uuid,
  p_user_id uuid,
  p_agent_name text,
  p_consent_ref text,
  p_withdrawn_at timestamptz
) RETURNS SETOF agent_soft_memories
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  memory agent_soft_memories%ROWTYPE;
BEGIN
  IF session_user <> 'app'
    OR p_tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR p_user_id::text IS DISTINCT FROM app.current_actor_id()
    OR app.current_actor_role() IS NULL
    OR NOT EXISTS (
      SELECT 1 FROM tenant_memberships AS membership
      WHERE membership.tenant_id = p_tenant_id
        AND membership.user_id = app.current_actor_id()
        AND membership.status = 'active'
    )
    OR NOT EXISTS (
      SELECT 1 FROM consent_records AS consent
      WHERE consent.tenant_id=p_tenant_id AND consent.subject_id=p_user_id::text
        AND consent.purpose='agent_soft_memory' AND consent.channel='agent'
        AND 'consent:' || consent.id::text = p_consent_ref
        AND consent.status IN ('granted','revoked')
    )
  THEN
    RETURN;
  END IF;
  FOR memory IN
    UPDATE agent_soft_memories SET
        status='tombstoned',consent_withdrawn_at=p_withdrawn_at,
        tombstoned_at=p_withdrawn_at,tombstone_reason='consent withdrawal',
        version=version+1
      WHERE tenant_id=p_tenant_id AND user_id=p_user_id
        AND agent_name=p_agent_name AND consent_ref=p_consent_ref
        AND status IN ('proposed','quarantined','active')
      RETURNING *
  LOOP
    INSERT INTO agent_soft_memory_events(
      id,tenant_id,user_id,memory_id,event_name,actor_id,event_ref,details
    ) VALUES (
      gen_random_uuid(),p_tenant_id,p_user_id,memory.id,'consent_withdrawn',
      app.current_actor_id(),'memory:' || memory.id::text || ':v' || memory.version::text,
      jsonb_build_object('consent_ref',p_consent_ref)
    );
    RETURN NEXT memory;
  END LOOP;
END
$$;

CREATE OR REPLACE FUNCTION app.expire_soft_memories(
  p_tenant_id uuid,
  p_expires_at timestamptz
) RETURNS SETOF agent_soft_memories
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  memory agent_soft_memories%ROWTYPE;
BEGIN
  IF session_user <> 'app'
    OR p_tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR app.current_actor_id() <> 'soft-memory-retention-worker'
    OR app.current_actor_role() <> 'platform_service_account'
  THEN
    RETURN;
  END IF;
  FOR memory IN
    UPDATE agent_soft_memories SET status='expired',version=version+1
      WHERE tenant_id=p_tenant_id AND status IN ('proposed','active')
        AND expires_at <= p_expires_at
      RETURNING *
  LOOP
    INSERT INTO agent_soft_memory_events(
      id,tenant_id,user_id,memory_id,event_name,actor_id,event_ref,details
    ) VALUES (
      gen_random_uuid(),p_tenant_id,memory.user_id,memory.id,'expired',
      app.current_actor_id(),'memory:' || memory.id::text || ':v' || memory.version::text,
      '{}'::jsonb
    );
    RETURN NEXT memory;
  END LOOP;
END
$$;

-- A soft-memory approval must begin pending and can only be decided by its
-- verified subject. The existing generic envelope trigger keeps all other fields
-- immutable during the decision.
CREATE OR REPLACE FUNCTION app.restrict_soft_memory_approval()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF current_user <> 'app' OR NEW.target_kind <> 'soft_memory' THEN
    RETURN NEW;
  END IF;
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR NEW.required_role <> 'subject'
    OR NEW.action_risk_tier <> 'R2'
    OR app.current_actor_role() IS NULL
    OR NOT EXISTS (
      SELECT 1 FROM agent_soft_memories AS memory
      WHERE memory.tenant_id=NEW.tenant_id AND memory.id::text=NEW.target_id
        AND memory.user_id::text=app.current_actor_id()
        AND memory.value_digest=NEW.action_hash
    )
  THEN
    RAISE EXCEPTION 'soft memory approval is not bound to its verified subject'
      USING ERRCODE='42501';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.status <> 'pending' OR NEW.decided_at IS NOT NULL OR NEW.decided_by IS NOT NULL
      OR NEW.requester_actor_id::text = app.current_actor_id()
    THEN
      RAISE EXCEPTION 'soft memory approval must begin pending with maker-checker separation'
        USING ERRCODE='23514';
    END IF;
  ELSIF OLD.status <> 'pending' OR NEW.status <> 'approved'
    OR NEW.decided_at IS NULL OR NEW.decided_by::text <> app.current_actor_id()
  THEN
    RAISE EXCEPTION 'soft memory approval requires its verified subject decision'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER restrict_soft_memory_approval
  BEFORE INSERT OR UPDATE ON approval_requests
  FOR EACH ROW EXECUTE FUNCTION app.restrict_soft_memory_approval();

CREATE OR REPLACE FUNCTION app.restrict_soft_memory_consent_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF current_user <> 'app'
    OR (OLD.purpose <> 'agent_soft_memory' AND NEW.purpose <> 'agent_soft_memory')
  THEN
    RETURN NEW;
  END IF;
  IF OLD.tenant_id IS DISTINCT FROM app.current_tenant_id()
    OR OLD.subject_id IS DISTINCT FROM app.current_actor_id()
    OR app.current_actor_role() IS NULL
    OR OLD.status <> 'granted' OR NEW.status <> 'revoked'
    OR (to_jsonb(NEW) - ARRAY['status','recorded_at']) IS DISTINCT FROM
       (to_jsonb(OLD) - ARRAY['status','recorded_at'])
  THEN
    RAISE EXCEPTION 'soft memory consent may only be withdrawn by its verified subject'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER restrict_soft_memory_consent_update
  BEFORE UPDATE ON consent_records
  FOR EACH ROW EXECUTE FUNCTION app.restrict_soft_memory_consent_update();

REVOKE INSERT,UPDATE,DELETE,TRUNCATE
  ON agent_soft_memories,agent_soft_memory_events FROM app;
GRANT SELECT ON agent_soft_memories,agent_soft_memory_events TO app;

REVOKE ALL ON FUNCTION app.insert_soft_memory_proposal(
  uuid,uuid,uuid,uuid,text,text,text,text,text,text,text,text,uuid,text,numeric,
  text,text[],uuid,integer,timestamptz,timestamptz
) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.activate_soft_memory(
  uuid,uuid,text,uuid,integer,timestamptz,uuid,text,uuid
) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.tombstone_soft_memory(
  uuid,uuid,text,uuid,integer,timestamptz,text,uuid
) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.withdraw_soft_memory_consent(
  uuid,uuid,text,text,timestamptz
) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.expire_soft_memories(uuid,timestamptz) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.restrict_soft_memory_approval() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.restrict_soft_memory_consent_update() FROM PUBLIC;

GRANT EXECUTE ON FUNCTION app.insert_soft_memory_proposal(
  uuid,uuid,uuid,uuid,text,text,text,text,text,text,text,text,uuid,text,numeric,
  text,text[],uuid,integer,timestamptz,timestamptz
) TO app;
GRANT EXECUTE ON FUNCTION app.activate_soft_memory(
  uuid,uuid,text,uuid,integer,timestamptz,uuid,text,uuid
) TO app;
GRANT EXECUTE ON FUNCTION app.tombstone_soft_memory(
  uuid,uuid,text,uuid,integer,timestamptz,text,uuid
) TO app;
GRANT EXECUTE ON FUNCTION app.withdraw_soft_memory_consent(
  uuid,uuid,text,text,timestamptz
) TO app;
GRANT EXECUTE ON FUNCTION app.expire_soft_memories(uuid,timestamptz) TO app;
