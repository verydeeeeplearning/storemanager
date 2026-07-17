-- PLAN_40 F02 P2-P4: version-frozen operation sessions and ref-only evidence.
-- Hosted scheduling and every external notification effect remain outside this migration.

CREATE TABLE operation_templates (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  template_id uuid NOT NULL,
  version integer NOT NULL CHECK (version > 0),
  operation_kind text NOT NULL CHECK (operation_kind IN ('open','close')),
  effective_from timestamptz NOT NULL,
  timezone text NOT NULL CHECK (btrim(timezone) <> ''),
  calendar_rule text NOT NULL CHECK (
    btrim(calendar_rule) <> '' AND char_length(calendar_rule) <= 1000
  ),
  content_sha256 text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, store_id, template_id, version),
  UNIQUE (tenant_id, store_id, operation_kind, version),
  UNIQUE (tenant_id, store_id, template_id, version, content_sha256),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

CREATE TABLE operation_template_items (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  template_id uuid NOT NULL,
  template_version integer NOT NULL,
  item_id text NOT NULL CHECK (btrim(item_id) <> '' AND char_length(item_id) <= 100),
  label text NOT NULL CHECK (btrim(label) <> '' AND char_length(label) <= 300),
  required_role text NOT NULL CHECK (
    btrim(required_role) <> '' AND char_length(required_role) <= 100
  ),
  due_offset_minutes integer NOT NULL CHECK (due_offset_minutes BETWEEN -1440 AND 1440),
  severity_on_miss text NOT NULL CHECK (severity_on_miss IN ('info','warning','critical')),
  allowed_evidence_kinds text[] NOT NULL CHECK (
    cardinality(allowed_evidence_kinds) BETWEEN 1 AND 4
    AND allowed_evidence_kinds <@ ARRAY['check','photo','text','acknowledgment']::text[]
    AND array_position(allowed_evidence_kinds, NULL) IS NULL
  ),
  minimum_evidence_count integer NOT NULL CHECK (minimum_evidence_count BETWEEN 0 AND 20),
  acknowledgment_required boolean NOT NULL DEFAULT false,
  privacy_class text NOT NULL CHECK (
    privacy_class IN ('public','internal','personal','restricted')
  ),
  PRIMARY KEY (tenant_id, store_id, template_id, template_version, item_id),
  FOREIGN KEY (tenant_id, store_id, template_id, template_version)
    REFERENCES operation_templates(tenant_id, store_id, template_id, version),
  CHECK (
    NOT acknowledgment_required
    OR 'acknowledgment' = ANY(allowed_evidence_kinds)
  )
);

CREATE TABLE operation_sessions (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  store_id uuid NOT NULL,
  session_id uuid NOT NULL,
  operation_kind text NOT NULL CHECK (operation_kind IN ('open','close')),
  business_date date NOT NULL,
  template_id uuid NOT NULL,
  template_version integer NOT NULL CHECK (template_version > 0),
  template_sha256 text NOT NULL CHECK (template_sha256 ~ '^[0-9a-f]{64}$'),
  template_snapshot jsonb NOT NULL CHECK (jsonb_typeof(template_snapshot) = 'array'),
  lifecycle text NOT NULL CHECK (
    lifecycle IN ('scheduled','open','collecting','assessing','exception','closed','cancelled')
  ),
  opened_at timestamptz NULL,
  due_at timestamptz NOT NULL,
  closed_at timestamptz NULL,
  version integer NOT NULL DEFAULT 1 CHECK (version > 0),
  created_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, store_id, session_id),
  UNIQUE (tenant_id, session_id),
  UNIQUE (tenant_id, store_id, operation_kind, business_date, template_version),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, store_id, template_id, template_version, template_sha256)
    REFERENCES operation_templates(
      tenant_id, store_id, template_id, version, content_sha256
    ),
  CHECK (lifecycle <> 'scheduled' OR opened_at IS NULL),
  CHECK (
    lifecycle NOT IN ('open','collecting','assessing','exception','closed')
    OR opened_at IS NOT NULL
  ),
  CHECK ((lifecycle = 'closed') = (closed_at IS NOT NULL)),
  CHECK (updated_at >= created_at),
  CHECK (closed_at IS NULL OR opened_at IS NOT NULL)
);
CREATE INDEX operation_sessions_due_idx
  ON operation_sessions (tenant_id, store_id, lifecycle, due_at, session_id);

CREATE TABLE operation_session_items (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  session_id uuid NOT NULL,
  item_id text NOT NULL CHECK (btrim(item_id) <> '' AND char_length(item_id) <= 100),
  label text NOT NULL CHECK (btrim(label) <> '' AND char_length(label) <= 300),
  required_role text NOT NULL CHECK (
    btrim(required_role) <> '' AND char_length(required_role) <= 100
  ),
  due_offset_minutes integer NOT NULL CHECK (due_offset_minutes BETWEEN -1440 AND 1440),
  severity_on_miss text NOT NULL CHECK (severity_on_miss IN ('info','warning','critical')),
  allowed_evidence_kinds text[] NOT NULL CHECK (
    cardinality(allowed_evidence_kinds) BETWEEN 1 AND 4
    AND allowed_evidence_kinds <@ ARRAY['check','photo','text','acknowledgment']::text[]
    AND array_position(allowed_evidence_kinds, NULL) IS NULL
  ),
  minimum_evidence_count integer NOT NULL CHECK (minimum_evidence_count BETWEEN 0 AND 20),
  acknowledgment_required boolean NOT NULL,
  privacy_class text NOT NULL CHECK (
    privacy_class IN ('public','internal','personal','restricted')
  ),
  assignee_id text NOT NULL CHECK (btrim(assignee_id) <> ''),
  assignment_generation integer NOT NULL DEFAULT 1 CHECK (assignment_generation > 0),
  status text NOT NULL DEFAULT 'missing' CHECK (
    status IN ('done','missing','uncertain','rejected','waived')
  ),
  deterministic_check_refs text[] NOT NULL DEFAULT '{}',
  vision_judgment_ref text NULL,
  vision_confidence double precision NULL CHECK (
    vision_confidence IS NULL OR vision_confidence BETWEEN 0 AND 1
  ),
  override_ref text NULL,
  submitted_at timestamptz NULL,
  PRIMARY KEY (tenant_id, store_id, session_id, item_id),
  FOREIGN KEY (tenant_id, store_id, session_id)
    REFERENCES operation_sessions(tenant_id, store_id, session_id),
  CHECK (array_position(deterministic_check_refs, NULL) IS NULL),
  CHECK ((vision_judgment_ref IS NULL) = (vision_confidence IS NULL)),
  CHECK ((status = 'waived') = (override_ref IS NOT NULL))
);
CREATE INDEX operation_session_items_assignee_idx
  ON operation_session_items (tenant_id, store_id, assignee_id, session_id);

CREATE TABLE operation_item_evidence (
  evidence_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  session_id uuid NOT NULL,
  item_id text NOT NULL,
  assignment_generation integer NOT NULL CHECK (assignment_generation > 0),
  evidence_ref text NOT NULL CHECK (
    char_length(evidence_ref) BETWEEN 3 AND 500
    AND evidence_ref ~ '^[A-Za-z0-9._:/-]+$'
    AND position(':' IN evidence_ref) > 1
  ),
  kind text NOT NULL CHECK (kind IN ('check','photo','text','acknowledgment')),
  submitted_by text NOT NULL CHECK (btrim(submitted_by) <> ''),
  observed_at timestamptz NOT NULL,
  received_at timestamptz NOT NULL,
  content_sha256 text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
  purpose text NOT NULL DEFAULT 'operation_evidence' CHECK (purpose = 'operation_evidence'),
  consent_ref text NULL CHECK (
    consent_ref IS NULL
    OR (
      char_length(consent_ref) BETWEEN 3 AND 500
      AND consent_ref ~ '^[A-Za-z0-9._:/-]+$'
      AND position(':' IN consent_ref) > 1
    )
  ),
  retention_until timestamptz NOT NULL,
  privacy_class text NOT NULL CHECK (
    privacy_class IN ('public','internal','personal','restricted')
  ),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, evidence_ref),
  FOREIGN KEY (tenant_id, store_id, session_id, item_id)
    REFERENCES operation_session_items(tenant_id, store_id, session_id, item_id),
  CHECK (received_at >= observed_at),
  CHECK (retention_until > received_at),
  CHECK (privacy_class NOT IN ('personal','restricted') OR consent_ref IS NOT NULL)
);
CREATE INDEX operation_item_evidence_item_idx
  ON operation_item_evidence (
    tenant_id, store_id, session_id, item_id, assignment_generation, received_at, evidence_id
  );

CREATE TABLE operation_session_audit_events (
  event_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  session_id uuid NOT NULL,
  item_id text NOT NULL,
  event_type text NOT NULL CHECK (event_type IN ('manager_waived','manager_reassigned')),
  actor_ref text NOT NULL CHECK (btrim(actor_ref) <> ''),
  reason_ref text NOT NULL CHECK (
    char_length(reason_ref) BETWEEN 3 AND 500
    AND reason_ref ~ '^[A-Za-z0-9._:/-]+$'
    AND position(':' IN reason_ref) > 1
  ),
  previous_assignee_id text NOT NULL CHECK (btrim(previous_assignee_id) <> ''),
  new_assignee_id text NULL,
  from_session_version integer NOT NULL CHECK (from_session_version > 0),
  to_session_version integer NOT NULL CHECK (to_session_version > 1),
  occurred_at timestamptz NOT NULL,
  FOREIGN KEY (tenant_id, store_id, session_id, item_id)
    REFERENCES operation_session_items(tenant_id, store_id, session_id, item_id),
  CHECK (to_session_version = from_session_version + 1),
  CHECK (
    (event_type = 'manager_reassigned' AND new_assignee_id IS NOT NULL)
    OR (event_type = 'manager_waived' AND new_assignee_id IS NULL)
  )
);
CREATE INDEX operation_session_audit_timeline_idx
  ON operation_session_audit_events (
    tenant_id, store_id, session_id, occurred_at, event_id
  );

CREATE TABLE operation_notification_previews (
  preview_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  session_id uuid NOT NULL,
  item_id text NOT NULL,
  session_version integer NOT NULL CHECK (session_version > 0),
  internal_task_id uuid NOT NULL,
  recipient_ref text NOT NULL CHECK (btrim(recipient_ref) <> ''),
  channel text NOT NULL CHECK (channel IN ('push','kakao','sms','email')),
  message_ref text NOT NULL CHECK (
    char_length(message_ref) BETWEEN 3 AND 500
    AND message_ref ~ '^[A-Za-z0-9._:/-]+$'
    AND position(':' IN message_ref) > 1
  ),
  deadline timestamptz NOT NULL,
  payload_sha256 text NOT NULL CHECK (payload_sha256 ~ '^[0-9a-f]{64}$'),
  idempotency_key text NOT NULL CHECK (
    char_length(idempotency_key) BETWEEN 8 AND 200
  ),
  risk_tier text NOT NULL DEFAULT 'R3' CHECK (risk_tier = 'R3'),
  approval_contract text NOT NULL DEFAULT 'A1' CHECK (approval_contract = 'A1'),
  execution_status text NOT NULL DEFAULT 'approval_required'
    CHECK (execution_status = 'approval_required'),
  created_by text NOT NULL CHECK (btrim(created_by) <> ''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, store_id, session_id, item_id)
    REFERENCES operation_session_items(tenant_id, store_id, session_id, item_id)
);

CREATE OR REPLACE FUNCTION app.f02_has_store_role(p_store_id uuid, p_roles text[])
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
  SELECT app.current_actor_role() = ANY(p_roles)
    AND EXISTS (
      SELECT 1
      FROM tenant_memberships membership
      WHERE membership.tenant_id = app.current_tenant_id()
        AND membership.user_id = app.current_actor_id()
        AND membership.role = app.current_actor_role()
        AND membership.status = 'active'
        AND (
          app.current_actor_role() IN ('owner','hq_admin')
          OR membership.store_id = p_store_id
        )
    )
$$;

CREATE OR REPLACE FUNCTION app.reject_f02_append_only_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION 'F02 evidence, audit, preview, and template history is append-only'
    USING ERRCODE='42501';
END;
$$;

CREATE OR REPLACE FUNCTION app.reject_f02_delete()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION 'F02 session history cannot be deleted'
    USING ERRCODE='42501';
END;
$$;

CREATE OR REPLACE FUNCTION app.validate_operation_session_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
     OR NEW.store_id IS DISTINCT FROM OLD.store_id
     OR NEW.session_id IS DISTINCT FROM OLD.session_id
     OR NEW.operation_kind IS DISTINCT FROM OLD.operation_kind
     OR NEW.business_date IS DISTINCT FROM OLD.business_date
     OR NEW.template_id IS DISTINCT FROM OLD.template_id
     OR NEW.template_version IS DISTINCT FROM OLD.template_version
     OR NEW.template_sha256 IS DISTINCT FROM OLD.template_sha256
     OR NEW.template_snapshot IS DISTINCT FROM OLD.template_snapshot
     OR NEW.due_at IS DISTINCT FROM OLD.due_at
     OR NEW.created_at IS DISTINCT FROM OLD.created_at
     OR NEW.version <> OLD.version + 1
     OR NEW.updated_at < OLD.updated_at THEN
    RAISE EXCEPTION 'operation session identity is frozen and updates require CAS'
      USING ERRCODE='42501';
  END IF;
  IF NOT (CASE OLD.lifecycle
    WHEN 'scheduled' THEN (NEW.lifecycle IN ('open','cancelled'))
    WHEN 'open' THEN (NEW.lifecycle IN ('collecting','assessing','exception','cancelled'))
    WHEN 'collecting' THEN (NEW.lifecycle IN ('collecting','assessing','exception','cancelled'))
    WHEN 'assessing' THEN (NEW.lifecycle IN ('collecting','assessing','exception','closed','cancelled'))
    WHEN 'exception' THEN (NEW.lifecycle IN ('collecting','assessing','exception','closed','cancelled'))
    ELSE false
  END) THEN
    RAISE EXCEPTION 'illegal operation session lifecycle transition'
      USING ERRCODE='42501';
  END IF;
  IF OLD.opened_at IS NOT NULL AND NEW.opened_at IS DISTINCT FROM OLD.opened_at THEN
    RAISE EXCEPTION 'operation session opened_at is immutable' USING ERRCODE='42501';
  END IF;
  IF NEW.lifecycle = 'open' AND NEW.opened_at IS NULL THEN
    RAISE EXCEPTION 'open operation session requires opened_at' USING ERRCODE='42501';
  END IF;
  IF NEW.lifecycle = 'closed' AND EXISTS (
    SELECT 1 FROM operation_session_items item
    WHERE item.tenant_id=NEW.tenant_id AND item.store_id=NEW.store_id
      AND item.session_id=NEW.session_id AND item.status NOT IN ('done','waived')
  ) THEN
    RAISE EXCEPTION 'operation session completion contract is not satisfied'
      USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION app.validate_operation_session_item_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
DECLARE
  parent_version integer;
  parent_lifecycle text;
  evidence_count integer;
  acknowledgment_count integer;
  photo_count integer;
BEGIN
  IF ROW(
    NEW.tenant_id,NEW.store_id,NEW.session_id,NEW.item_id,NEW.label,NEW.required_role,
    NEW.due_offset_minutes,NEW.severity_on_miss,NEW.allowed_evidence_kinds,
    NEW.minimum_evidence_count,NEW.acknowledgment_required,NEW.privacy_class
  ) IS DISTINCT FROM ROW(
    OLD.tenant_id,OLD.store_id,OLD.session_id,OLD.item_id,OLD.label,OLD.required_role,
    OLD.due_offset_minutes,OLD.severity_on_miss,OLD.allowed_evidence_kinds,
    OLD.minimum_evidence_count,OLD.acknowledgment_required,OLD.privacy_class
  ) THEN
    RAISE EXCEPTION 'operation session item definition is frozen' USING ERRCODE='42501';
  END IF;
  SELECT session.version,session.lifecycle INTO parent_version,parent_lifecycle
  FROM operation_sessions session
  WHERE session.tenant_id=OLD.tenant_id AND session.store_id=OLD.store_id
    AND session.session_id=OLD.session_id;
  IF parent_lifecycle IN ('closed','cancelled') THEN
    RAISE EXCEPTION 'terminal operation session item cannot change' USING ERRCODE='42501';
  END IF;
  IF NEW.assignee_id IS DISTINCT FROM OLD.assignee_id THEN
    IF NEW.assignment_generation <> OLD.assignment_generation + 1
       OR NEW.status <> 'missing'
       OR NEW.deterministic_check_refs = '{}'
       OR NEW.vision_judgment_ref IS NOT NULL
       OR NEW.vision_confidence IS NOT NULL
       OR NEW.override_ref IS NOT NULL
       OR NEW.submitted_at IS NOT NULL
       OR NOT EXISTS (
         SELECT 1 FROM operation_session_audit_events audit
         WHERE audit.tenant_id=OLD.tenant_id AND audit.store_id=OLD.store_id
           AND audit.session_id=OLD.session_id AND audit.item_id=OLD.item_id
           AND audit.event_type='manager_reassigned'
           AND audit.previous_assignee_id=OLD.assignee_id
           AND audit.new_assignee_id=NEW.assignee_id
           AND audit.from_session_version=parent_version
           AND audit.to_session_version=parent_version+1
       ) THEN
      RAISE EXCEPTION 'reassignment requires an exact append-only manager audit'
        USING ERRCODE='42501';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.assignment_generation <> OLD.assignment_generation THEN
    RAISE EXCEPTION 'assignment generation changes only on reassignment'
      USING ERRCODE='42501';
  END IF;
  IF NEW.status = 'waived' AND NOT EXISTS (
    SELECT 1 FROM operation_session_audit_events audit
    WHERE audit.tenant_id=OLD.tenant_id AND audit.store_id=OLD.store_id
      AND audit.session_id=OLD.session_id AND audit.item_id=OLD.item_id
      AND audit.event_type='manager_waived' AND audit.reason_ref=NEW.override_ref
      AND audit.from_session_version=parent_version
      AND audit.to_session_version=parent_version+1
  ) THEN
    RAISE EXCEPTION 'waiver requires an exact append-only manager audit'
      USING ERRCODE='42501';
  END IF;
  IF NEW.status = 'done' THEN
    SELECT count(*),count(*) FILTER (WHERE kind='acknowledgment'),
      count(*) FILTER (WHERE kind='photo')
      INTO evidence_count,acknowledgment_count,photo_count
    FROM operation_item_evidence evidence
    WHERE evidence.tenant_id=OLD.tenant_id AND evidence.store_id=OLD.store_id
      AND evidence.session_id=OLD.session_id AND evidence.item_id=OLD.item_id
      AND evidence.assignment_generation=OLD.assignment_generation;
    IF evidence_count < NEW.minimum_evidence_count
       OR (NEW.acknowledgment_required AND acknowledgment_count = 0) THEN
      RAISE EXCEPTION 'item completion evidence contract is not satisfied'
        USING ERRCODE='42501';
    END IF;
    IF 'photo' = ANY(NEW.allowed_evidence_kinds) THEN
      IF photo_count = 0 THEN
        RAISE EXCEPTION 'photo evidence rule cannot be satisfied without a photo'
          USING ERRCODE='42501';
      END IF;
      IF NEW.vision_judgment_ref IS NULL OR NEW.vision_confidence IS NULL
         OR NEW.vision_confidence < 0.8 THEN
        RAISE EXCEPTION 'unavailable or low-confidence vision cannot complete a photo item'
          USING ERRCODE='42501';
      END IF;
    END IF;
  END IF;
  RETURN NEW;
END;
$$;

CREATE TRIGGER operation_templates_append_only
  BEFORE UPDATE OR DELETE ON operation_templates
  FOR EACH ROW EXECUTE FUNCTION app.reject_f02_append_only_mutation();
CREATE TRIGGER operation_template_items_append_only
  BEFORE UPDATE OR DELETE ON operation_template_items
  FOR EACH ROW EXECUTE FUNCTION app.reject_f02_append_only_mutation();
CREATE TRIGGER operation_item_evidence_append_only
  BEFORE UPDATE OR DELETE ON operation_item_evidence
  FOR EACH ROW EXECUTE FUNCTION app.reject_f02_append_only_mutation();
CREATE TRIGGER operation_session_audit_append_only
  BEFORE UPDATE OR DELETE ON operation_session_audit_events
  FOR EACH ROW EXECUTE FUNCTION app.reject_f02_append_only_mutation();
CREATE TRIGGER operation_notification_previews_append_only
  BEFORE UPDATE OR DELETE ON operation_notification_previews
  FOR EACH ROW EXECUTE FUNCTION app.reject_f02_append_only_mutation();
CREATE TRIGGER operation_sessions_no_delete
  BEFORE DELETE ON operation_sessions
  FOR EACH ROW EXECUTE FUNCTION app.reject_f02_delete();
CREATE TRIGGER operation_session_items_no_delete
  BEFORE DELETE ON operation_session_items
  FOR EACH ROW EXECUTE FUNCTION app.reject_f02_delete();
CREATE TRIGGER operation_sessions_cas
  BEFORE UPDATE ON operation_sessions
  FOR EACH ROW EXECUTE FUNCTION app.validate_operation_session_update();
CREATE TRIGGER operation_session_items_contract
  BEFORE UPDATE ON operation_session_items
  FOR EACH ROW EXECUTE FUNCTION app.validate_operation_session_item_update();

DO $$
DECLARE table_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY[
    'operation_templates','operation_template_items','operation_sessions',
    'operation_session_items','operation_item_evidence','operation_session_audit_events',
    'operation_notification_previews'
  ] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
  END LOOP;
END;
$$;

CREATE POLICY operation_templates_read ON operation_templates FOR SELECT TO app,authenticated
  USING (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager','auditor'])
  );
CREATE POLICY operation_templates_write ON operation_templates FOR INSERT TO app,authenticated
  WITH CHECK (
    tenant_id=app.current_tenant_id() AND created_by=app.current_actor_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager'])
  );
CREATE POLICY operation_template_items_read ON operation_template_items FOR SELECT TO app,authenticated
  USING (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager','auditor'])
  );
CREATE POLICY operation_template_items_write ON operation_template_items FOR INSERT TO app,authenticated
  WITH CHECK (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager'])
  );

CREATE POLICY operation_sessions_manager_read ON operation_sessions FOR SELECT TO app,authenticated
  USING (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager','auditor'])
  );
CREATE POLICY operation_sessions_staff_read ON operation_sessions FOR SELECT TO app,authenticated
  USING (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(store_id,ARRAY['staff'])
    AND EXISTS (
      SELECT 1 FROM operation_session_items item
      WHERE item.tenant_id=operation_sessions.tenant_id
        AND item.store_id=operation_sessions.store_id
        AND item.session_id=operation_sessions.session_id
        AND item.assignee_id=app.current_actor_id()
    )
  );
CREATE POLICY operation_sessions_manage_insert ON operation_sessions FOR INSERT TO app,authenticated
  WITH CHECK (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager'])
  );
CREATE POLICY operation_sessions_manager_update ON operation_sessions FOR UPDATE TO app,authenticated
  USING (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager'])
  )
  WITH CHECK (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager'])
  );
CREATE POLICY operation_sessions_staff_update ON operation_sessions FOR UPDATE TO app,authenticated
  USING (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(store_id,ARRAY['staff'])
    AND EXISTS (
      SELECT 1 FROM operation_session_items item
      WHERE item.tenant_id=operation_sessions.tenant_id
        AND item.store_id=operation_sessions.store_id
        AND item.session_id=operation_sessions.session_id
        AND item.assignee_id=app.current_actor_id()
    )
  )
  WITH CHECK (tenant_id=app.current_tenant_id() AND lifecycle <> 'cancelled');

CREATE POLICY operation_session_items_manager_read ON operation_session_items
  FOR SELECT TO app,authenticated USING (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager','auditor'])
  );
CREATE POLICY operation_session_items_staff_read ON operation_session_items
  FOR SELECT TO app,authenticated USING (
    tenant_id=app.current_tenant_id() AND assignee_id=app.current_actor_id()
    AND app.f02_has_store_role(store_id,ARRAY['staff'])
  );
CREATE POLICY operation_session_items_manage_insert ON operation_session_items
  FOR INSERT TO app,authenticated WITH CHECK (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager'])
  );
CREATE POLICY operation_session_items_manager_update ON operation_session_items
  FOR UPDATE TO app,authenticated USING (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager'])
  ) WITH CHECK (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager'])
  );
CREATE POLICY operation_session_items_staff_update ON operation_session_items
  FOR UPDATE TO app,authenticated USING (
    tenant_id=app.current_tenant_id() AND assignee_id=app.current_actor_id()
    AND app.f02_has_store_role(store_id,ARRAY['staff'])
  ) WITH CHECK (
    tenant_id=app.current_tenant_id() AND assignee_id=app.current_actor_id()
  );

CREATE POLICY operation_evidence_read ON operation_item_evidence FOR SELECT TO app,authenticated
  USING (
    tenant_id=app.current_tenant_id()
    AND (
      app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager','auditor'])
      OR (
        submitted_by=app.current_actor_id()
        AND app.f02_has_store_role(store_id,ARRAY['staff'])
      )
    )
  );
CREATE POLICY operation_evidence_insert ON operation_item_evidence FOR INSERT TO app,authenticated
  WITH CHECK (
    tenant_id=app.current_tenant_id() AND submitted_by=app.current_actor_id()
    AND (
      app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager'])
      OR (
        app.f02_has_store_role(store_id,ARRAY['staff'])
        AND EXISTS (
          SELECT 1 FROM operation_session_items item
          WHERE item.tenant_id=operation_item_evidence.tenant_id
            AND item.store_id=operation_item_evidence.store_id
            AND item.session_id=operation_item_evidence.session_id
            AND item.item_id=operation_item_evidence.item_id
            AND item.assignee_id=app.current_actor_id()
            AND item.assignment_generation=operation_item_evidence.assignment_generation
        )
      )
    )
  );

CREATE POLICY operation_audit_read ON operation_session_audit_events FOR SELECT TO app,authenticated
  USING (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager','auditor'])
  );
CREATE POLICY operation_audit_insert ON operation_session_audit_events FOR INSERT TO app,authenticated
  WITH CHECK (
    tenant_id=app.current_tenant_id() AND actor_ref=app.current_actor_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager'])
  );
CREATE POLICY operation_preview_read ON operation_notification_previews FOR SELECT TO app,authenticated
  USING (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager','auditor'])
  );
CREATE POLICY operation_preview_insert ON operation_notification_previews FOR INSERT TO app,authenticated
  WITH CHECK (
    tenant_id=app.current_tenant_id() AND created_by=app.current_actor_id()
    AND app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager'])
  );

GRANT SELECT,INSERT ON operation_templates,operation_template_items TO app,authenticated;
GRANT SELECT,INSERT,UPDATE ON operation_sessions,operation_session_items TO app,authenticated;
GRANT SELECT,INSERT ON operation_item_evidence,operation_session_audit_events,
  operation_notification_previews TO app,authenticated;
REVOKE DELETE,TRUNCATE ON operation_templates,operation_template_items,operation_sessions,
  operation_session_items,operation_item_evidence,operation_session_audit_events,
  operation_notification_previews FROM app,authenticated;
REVOKE UPDATE ON operation_templates,operation_template_items,operation_item_evidence,
  operation_session_audit_events,operation_notification_previews FROM app,authenticated;
REVOKE ALL ON FUNCTION app.f02_has_store_role(uuid,text[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.f02_has_store_role(uuid,text[]) TO app,authenticated;
REVOKE ALL ON FUNCTION app.reject_f02_append_only_mutation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.reject_f02_append_only_mutation() TO app,authenticated;
REVOKE ALL ON FUNCTION app.reject_f02_delete() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.reject_f02_delete() TO app,authenticated;
REVOKE ALL ON FUNCTION app.validate_operation_session_update() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.validate_operation_session_update() TO app,authenticated;
REVOKE ALL ON FUNCTION app.validate_operation_session_item_update() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.validate_operation_session_item_update() TO app,authenticated;
