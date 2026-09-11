-- HQ allocation: one reviewed old/new link, committed with the publication.
CREATE TABLE operation_session_replacements (
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  old_session_id uuid NOT NULL,
  new_session_id uuid NOT NULL,
  draft_id uuid NOT NULL,
  review_id uuid NOT NULL,
  old_session_version integer NOT NULL CHECK(old_session_version>0),
  old_declaration_ref text NOT NULL,
  old_content_sha256 text NOT NULL CHECK(old_content_sha256 ~ '^[0-9a-f]{64}$'),
  new_declaration_ref text NOT NULL,
  new_content_sha256 text NOT NULL CHECK(new_content_sha256 ~ '^[0-9a-f]{64}$'),
  reason text NOT NULL CHECK(length(btrim(reason)) BETWEEN 1 AND 1000),
  created_by text NOT NULL,
  created_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,old_session_id),
  UNIQUE(tenant_id,new_session_id),
  CHECK(old_session_id<>new_session_id),
  FOREIGN KEY(tenant_id,store_id,old_session_id) REFERENCES operation_sessions(tenant_id,store_id,session_id),
  FOREIGN KEY(tenant_id,store_id,new_session_id) REFERENCES operation_sessions(tenant_id,store_id,session_id),
  FOREIGN KEY(tenant_id,review_id,draft_id) REFERENCES hq_work_plan_reviews(tenant_id,review_id,draft_id),
  FOREIGN KEY(tenant_id,draft_id) REFERENCES hq_work_plan_publications(tenant_id,draft_id)
    DEFERRABLE INITIALLY DEFERRED
);
ALTER TABLE operation_session_replacements ENABLE ROW LEVEL SECURITY;
ALTER TABLE operation_session_replacements FORCE ROW LEVEL SECURITY;
CREATE POLICY session_replacement_read ON operation_session_replacements FOR SELECT TO app,authenticated
  USING(tenant_id=app.current_tenant_id() AND
    app.f02_has_store_role(store_id,ARRAY['owner','hq_admin','store_manager','staff','auditor']) AND
    (app.current_actor_role()<>'staff' OR (
      EXISTS(SELECT 1 FROM operation_session_items i WHERE i.tenant_id=operation_session_replacements.tenant_id
        AND i.store_id=operation_session_replacements.store_id AND i.session_id=old_session_id
        AND i.assignee_id=app.current_actor_id()) AND
      EXISTS(SELECT 1 FROM operation_session_items i WHERE i.tenant_id=operation_session_replacements.tenant_id
        AND i.store_id=operation_session_replacements.store_id AND i.session_id=new_session_id
        AND i.assignee_id=app.current_actor_id()))));
CREATE POLICY session_replacement_insert ON operation_session_replacements FOR INSERT TO app
  WITH CHECK(tenant_id=app.current_tenant_id() AND created_by=app.current_actor_id() AND
    app.f02_has_store_role(store_id,ARRAY['owner','hq_admin']));
REVOKE ALL ON operation_session_replacements FROM PUBLIC,authenticated,app;
GRANT SELECT ON operation_session_replacements TO authenticated;
GRANT SELECT,INSERT ON operation_session_replacements TO app;
CREATE TRIGGER session_replacement_immutable BEFORE UPDATE OR DELETE ON operation_session_replacements
  FOR EACH ROW EXECUTE FUNCTION app.reject_hq_review_mutation();

CREATE OR REPLACE FUNCTION app.validate_session_replacement() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE old_run public.operation_sessions; new_run public.operation_sessions;
  envelope jsonb; chosen jsonb;
BEGIN
  SELECT * INTO STRICT old_run FROM public.operation_sessions
    WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id AND session_id=NEW.old_session_id;
  SELECT * INTO STRICT new_run FROM public.operation_sessions
    WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id AND session_id=NEW.new_session_id;
  SELECT review_envelope INTO STRICT envelope FROM public.hq_work_plan_reviews
    WHERE tenant_id=NEW.tenant_id AND review_id=NEW.review_id AND draft_id=NEW.draft_id;
  SELECT value INTO chosen FROM jsonb_array_elements(envelope->'replacements')
    WHERE value->>'session_id'=NEW.old_session_id::text;
  IF old_run.lifecycle<>'cancelled' OR old_run.version<>NEW.old_session_version+1
    OR new_run.predecessor_session_id IS DISTINCT FROM old_run.session_id
    OR new_run.business_date<>old_run.business_date OR new_run.operation_kind<>old_run.operation_kind
    OR new_run.lifecycle<>'scheduled' OR new_run.version<>1
    OR NEW.old_declaration_ref<>('template:'||old_run.template_id||'@'||old_run.template_version)
    OR NEW.old_content_sha256<>old_run.template_sha256
    OR NEW.new_declaration_ref<>('template:'||new_run.template_id||'@'||new_run.template_version)
    OR NEW.new_content_sha256<>new_run.template_sha256
    OR (envelope->>'in_flight_policy') IS DISTINCT FROM 'switch'
    OR (envelope->>'template_id') IS DISTINCT FROM new_run.template_id::text
    OR (envelope->>'template_version')::integer IS DISTINCT FROM new_run.template_version
    OR (envelope->>'content_sha256') IS DISTINCT FROM new_run.template_sha256
    OR (envelope->>'switch_reason') IS DISTINCT FROM NEW.reason
    OR chosen IS NULL OR (chosen->>'due_at')::timestamptz IS DISTINCT FROM new_run.due_at
    OR NOT EXISTS (SELECT 1 FROM jsonb_array_elements(envelope->'session_impacts') impact
      WHERE impact->>'session_id'=NEW.old_session_id::text
        AND (impact->>'session_version')::integer=NEW.old_session_version
        AND (impact->>'replacement_eligible')::boolean
        AND impact->>'content_sha256'=NEW.old_content_sha256)
  THEN RAISE EXCEPTION 'replacement differs from reviewed session identity' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER session_replacement_identity BEFORE INSERT ON operation_session_replacements
  FOR EACH ROW EXECUTE FUNCTION app.validate_session_replacement();

CREATE OR REPLACE FUNCTION app.require_session_replacement_record() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE chosen jsonb;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM public.operation_session_replacements r
    WHERE r.tenant_id=NEW.tenant_id AND r.store_id=NEW.store_id
      AND r.old_session_id=NEW.predecessor_session_id AND r.new_session_id=NEW.session_id) THEN
    RAISE EXCEPTION 'replacement session requires its reviewed link' USING ERRCODE='42501';
  END IF;
  SELECT command.value INTO STRICT chosen FROM public.operation_session_replacements link
    JOIN public.hq_work_plan_reviews review ON review.tenant_id=link.tenant_id AND review.review_id=link.review_id
    CROSS JOIN LATERAL jsonb_array_elements(review.review_envelope->'replacements') command(value)
    WHERE link.tenant_id=NEW.tenant_id AND link.new_session_id=NEW.session_id
      AND command.value->>'session_id'=NEW.predecessor_session_id::text;
  IF (SELECT count(*) FROM public.operation_session_items i WHERE i.tenant_id=NEW.tenant_id
      AND i.store_id=NEW.store_id AND i.session_id=NEW.session_id) <> jsonb_array_length(chosen->'assignments')
    OR EXISTS (SELECT 1 FROM jsonb_array_elements(chosen->'assignments') assignment
      WHERE NOT EXISTS(SELECT 1 FROM public.operation_session_items i
        WHERE i.tenant_id=NEW.tenant_id AND i.store_id=NEW.store_id AND i.session_id=NEW.session_id
          AND i.item_id=assignment->>0 AND i.assignee_id=assignment->>1
          AND i.status='missing' AND i.assignment_generation=1))
    OR EXISTS(SELECT 1 FROM public.operation_item_evidence e WHERE e.tenant_id=NEW.tenant_id
      AND e.store_id=NEW.store_id AND e.session_id=NEW.session_id)
  THEN RAISE EXCEPTION 'new session must match reviewed assignments without copied evidence' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE CONSTRAINT TRIGGER session_replacement_required AFTER INSERT ON operation_sessions
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN(NEW.predecessor_session_id IS NOT NULL)
  EXECUTE FUNCTION app.require_session_replacement_record();
