-- PLAN68 U04: a person explicitly marks one private intent draft as not accepted.
-- Creates no work, decision, approval or authority; it only blocks confirm of that draft.
-- The record lives and expires with the private draft (RLS via app.manager_intent_visible).
CREATE TABLE agent_intent_dismissals (
  tenant_id uuid NOT NULL,
  intent_id uuid NOT NULL,
  draft_version integer NOT NULL CHECK(draft_version>0),
  preview_hash text NOT NULL CHECK(preview_hash ~ '^[0-9a-f]{64}$'),
  owner_actor_id uuid NOT NULL,
  dismissal_id uuid NOT NULL,
  idempotency_key text NOT NULL CHECK(length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$'),
  dismissed_at timestamptz NOT NULL DEFAULT statement_timestamp(),
  PRIMARY KEY(tenant_id,intent_id),
  UNIQUE(tenant_id,dismissal_id),
  UNIQUE(tenant_id,owner_actor_id,idempotency_key),
  FOREIGN KEY(tenant_id,intent_id) REFERENCES agent_intent_drafts,
  FOREIGN KEY(tenant_id,intent_id,draft_version) REFERENCES agent_intent_revisions
);

CREATE OR REPLACE FUNCTION app.require_intent_dismissal_binding()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NEW.owner_actor_id::text IS DISTINCT FROM app.current_actor_id()
      OR NEW.dismissed_at<transaction_timestamp() OR NEW.dismissed_at>clock_timestamp()
      OR NOT EXISTS(SELECT 1 FROM agent_intent_drafts i JOIN agent_intent_revisions r
        ON r.tenant_id=i.tenant_id AND r.intent_id=i.intent_id AND r.draft_version=i.current_version
        WHERE i.tenant_id=NEW.tenant_id AND i.intent_id=NEW.intent_id
          AND i.owner_actor_id=NEW.owner_actor_id AND i.current_version=NEW.draft_version
          AND r.preview_hash=NEW.preview_hash AND i.expires_at>statement_timestamp()) THEN
    RAISE EXCEPTION 'intent dismissal requires the exact current private review' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER intent_dismissal_binding BEFORE INSERT ON agent_intent_dismissals
  FOR EACH ROW EXECUTE FUNCTION app.require_intent_dismissal_binding();
CREATE TRIGGER intent_dismissal_immutable BEFORE UPDATE OR DELETE ON agent_intent_dismissals
  FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation();

ALTER TABLE agent_intent_dismissals ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_intent_dismissals FORCE ROW LEVEL SECURITY;
CREATE POLICY private_intent_dismissal ON agent_intent_dismissals FOR ALL TO app
  USING(owner_actor_id::text=app.current_actor_id() AND app.manager_intent_visible(tenant_id,intent_id))
  WITH CHECK(owner_actor_id::text=app.current_actor_id() AND app.manager_intent_visible(tenant_id,intent_id));
REVOKE ALL ON agent_intent_dismissals FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT ON agent_intent_dismissals TO app;

-- Database defense independent of the application check: a dismissed draft never
-- becomes an operational snapshot. DEFINER so the writer role's RLS cannot hide the row.
CREATE OR REPLACE FUNCTION app.reject_dismissed_intent_acceptance()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF EXISTS(SELECT 1 FROM public.agent_intent_dismissals x
      WHERE x.tenant_id=NEW.tenant_id AND x.intent_id=NEW.intent_id) THEN
    RAISE EXCEPTION 'dismissed intent cannot become accepted work' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER accepted_snapshot_not_dismissed BEFORE INSERT ON agent_accepted_intent_snapshots
  FOR EACH ROW EXECUTE FUNCTION app.reject_dismissed_intent_acceptance();

REVOKE ALL ON FUNCTION app.require_intent_dismissal_binding(),app.reject_dismissed_intent_acceptance() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_intent_dismissal_binding() TO app;
COMMENT ON TABLE agent_intent_dismissals IS
  'Private explicit non-acceptance of one intent draft; no work/decision/effect. K15 purge must delete this table before agent_intent_revisions/drafts.';
