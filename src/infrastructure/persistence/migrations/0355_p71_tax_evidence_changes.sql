-- F027: 원래 연결은 보존하고 철회·복원을 추가하며 준비본은 증빙 판을 고정한다.
CREATE TABLE tax_handoff_evidence_link_changes (
  tenant_id uuid NOT NULL, store_id uuid NOT NULL, change_ref uuid NOT NULL,
  link_ref uuid NOT NULL, version integer NOT NULL CHECK(version>0), active boolean NOT NULL,
  reason text NOT NULL CHECK(length(btrim(reason)) BETWEEN 1 AND 1000 AND reason=btrim(reason)),
  changed_by text NOT NULL CHECK(length(btrim(changed_by))>0), changed_at timestamptz NOT NULL,
  created_at timestamptz GENERATED ALWAYS AS (changed_at) STORED,
  PRIMARY KEY(tenant_id,store_id,change_ref),
  UNIQUE(tenant_id,store_id,link_ref,version),
  FOREIGN KEY(tenant_id,store_id,link_ref) REFERENCES tax_handoff_evidence_links
);
ALTER TABLE tax_handoff_packets ADD COLUMN evidence_revision text
  CHECK(evidence_revision IS NULL OR evidence_revision ~ '^[0-9a-f]{64}$');

CREATE OR REPLACE FUNCTION app.guard_tax_evidence_link_change() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
DECLARE anchor tax_handoff_evidence_links%ROWTYPE;
        last_version integer; last_active boolean; last_time timestamptz;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended('tax-handoff:'||NEW.tenant_id::text,0));
  IF NEW.changed_by IS DISTINCT FROM app.current_actor_id()
    OR app.current_actor_role() NOT IN ('owner','hq_admin') THEN
    RAISE EXCEPTION 'tax evidence change requires its current owner identity' USING ERRCODE='42501';
  END IF;
  SELECT * INTO anchor FROM tax_handoff_evidence_links
    WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id AND link_ref=NEW.link_ref;
  SELECT version,active,changed_at INTO last_version,last_active,last_time
    FROM tax_handoff_evidence_link_changes
    WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id AND link_ref=NEW.link_ref
    ORDER BY version DESC LIMIT 1;
  IF anchor.link_ref IS NULL OR NEW.version<>COALESCE(last_version,0)+1
    OR NEW.active=COALESCE(last_active,true)
    OR NEW.changed_at<COALESCE(last_time,anchor.created_at)
    OR NEW.changed_at>statement_timestamp() THEN
    RAISE EXCEPTION 'tax evidence change differs from its current version' USING ERRCODE='check_violation';
  END IF;
  IF NEW.active AND NOT EXISTS(
    SELECT 1 FROM okf_ingest_jobs j JOIN document_page_manifests m USING(tenant_id,track_id)
    WHERE j.tenant_id=NEW.tenant_id AND j.track_id=anchor.track_id AND j.status='processed'
      AND j.scope='tenant' AND (j.store_id IS NULL OR j.store_id=NEW.store_id::text)
      AND NOT EXISTS(SELECT 1 FROM document_revision_requests r WHERE r.tenant_id=j.tenant_id
        AND r.old_track_id=j.track_id AND r.state='processed' AND r.old_digest<>r.new_digest)
  ) THEN
    RAISE EXCEPTION 'tax evidence restore requires its current processed original' USING ERRCODE='check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER tax_evidence_link_change_guard BEFORE INSERT ON tax_handoff_evidence_link_changes
  FOR EACH ROW EXECUTE FUNCTION app.guard_tax_evidence_link_change();
CREATE TRIGGER tax_record_no_update BEFORE UPDATE OR DELETE ON tax_handoff_evidence_link_changes
  FOR EACH ROW EXECUTE FUNCTION app.reject_settlement_ledger_update();
CREATE TRIGGER store_offboarding_write_fence BEFORE INSERT OR UPDATE ON tax_handoff_evidence_link_changes
  FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write();
ALTER TABLE tax_handoff_evidence_link_changes ENABLE ROW LEVEL SECURITY;
ALTER TABLE tax_handoff_evidence_link_changes FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON tax_handoff_evidence_link_changes FOR ALL TO app
  USING(tenant_id=app.current_tenant_id()) WITH CHECK(tenant_id=app.current_tenant_id());
GRANT SELECT,INSERT ON tax_handoff_evidence_link_changes TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON tax_handoff_evidence_link_changes FROM app;
REVOKE ALL ON FUNCTION app.guard_tax_evidence_link_change() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.guard_tax_evidence_link_change() TO app;
