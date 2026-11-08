-- DCM-006: 세무 원본은 지식 인입 잡과 분리해 보관하고 저장 확인만 갱신한다.
CREATE TABLE tax_handoff_originals (
  tenant_id uuid NOT NULL REFERENCES tenants(id), store_id uuid NOT NULL,
  original_ref uuid NOT NULL, filename text NOT NULL CHECK(length(filename) BETWEEN 1 AND 300),
  content_type text NOT NULL, extension text NOT NULL,
  original_sha256 text NOT NULL CHECK(original_sha256 ~ '^[0-9a-f]{64}$'),
  byte_size integer NOT NULL CHECK(byte_size BETWEEN 1 AND 20971520),
  footprint_bytes integer NOT NULL CHECK(footprint_bytes>=byte_size),
  manifest jsonb NOT NULL, manifest_sha256 text NOT NULL CHECK(manifest_sha256 ~ '^[0-9a-f]{64}$'),
  blob_key text NOT NULL, pending_content bytea,
  storage_state text NOT NULL CHECK(storage_state IN ('pending','ready')),
  created_by text NOT NULL, created_at timestamptz NOT NULL, stored_at timestamptz,
  PRIMARY KEY(tenant_id,store_id,original_ref), UNIQUE(tenant_id,original_ref),
  UNIQUE(tenant_id,store_id,original_sha256),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  CHECK((storage_state='pending' AND pending_content IS NOT NULL AND stored_at IS NULL
      AND octet_length(pending_content)=byte_size
      AND encode(sha256(pending_content),'hex')=original_sha256)
    OR(storage_state='ready' AND pending_content IS NULL AND stored_at IS NOT NULL AND stored_at>=created_at))
);
CREATE TABLE tax_handoff_original_storage_attempts (
  tenant_id uuid NOT NULL, store_id uuid NOT NULL, attempt_ref uuid NOT NULL,
  original_ref uuid NOT NULL, created_by text NOT NULL, created_at timestamptz NOT NULL,
  outcome text NOT NULL CHECK(outcome IN ('started','confirmed','unconfirmed','already_ready')),
  finished_at timestamptz,
  PRIMARY KEY(tenant_id,store_id,attempt_ref),
  FOREIGN KEY(tenant_id,store_id,original_ref) REFERENCES tax_handoff_originals,
  CHECK((outcome='started' AND finished_at IS NULL)
    OR(outcome<>'started' AND finished_at IS NOT NULL AND finished_at>=created_at))
);
CREATE OR REPLACE FUNCTION app.tax_original_owner(t uuid,s uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,public,app AS $$
  SELECT COALESCE(t=app.current_tenant_id() AND app.current_actor_role() IN ('owner','hq_admin')
    AND EXISTS(SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=t
      AND m.user_id=app.current_actor_id() AND m.role=app.current_actor_role() AND m.status='active')
    AND (s IS NULL OR EXISTS(SELECT 1 FROM stores WHERE tenant_id=t AND id=s)),false)
$$;
CREATE OR REPLACE FUNCTION app.guard_tax_original() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT app.tax_original_owner(NEW.tenant_id,NEW.store_id) OR NOT EXISTS(
    SELECT 1 FROM stores s JOIN billing_subscriptions b USING(tenant_id)
    WHERE s.tenant_id=NEW.tenant_id AND s.id=NEW.store_id
      AND s.onboarding_state='STORE_ACTIVE' AND b.state='PAYMENT_ACTIVE') THEN
    RAISE EXCEPTION 'private tax original requires its current owner and F05 scope' USING ERRCODE='42501';
  END IF;
  IF TG_OP='INSERT' THEN
    IF NEW.created_by IS DISTINCT FROM app.current_actor_id()
      OR NEW.created_at>statement_timestamp() OR NEW.storage_state<>'pending'
      OR NEW.manifest IS DISTINCT FROM jsonb_build_object(
        'schema','tax-original-v1','purpose','tax_handoff','data_class','DCM-006',
        'tenant_id',NEW.tenant_id::text,'store_id',NEW.store_id::text,
        'original_ref',NEW.original_ref::text,'filename',NEW.filename,
        'content_type',NEW.content_type,'extension',NEW.extension,
        'original_sha256',NEW.original_sha256,'byte_size',NEW.byte_size)
      OR NEW.blob_key IS DISTINCT FROM NEW.tenant_id::text||'/tax-originals/'||NEW.original_ref::text
        ||'/'||replace(NEW.store_id::text,'-','')||'/'||NEW.original_sha256||'.'||NEW.extension THEN
      RAISE EXCEPTION 'private original differs from its server source' USING ERRCODE='check_violation';
    END IF;
  ELSIF OLD.storage_state<>'pending' OR NEW.storage_state<>'ready'
    OR (to_jsonb(NEW)-ARRAY['storage_state','pending_content','stored_at']) IS DISTINCT FROM
       (to_jsonb(OLD)-ARRAY['storage_state','pending_content','stored_at']) THEN
    RAISE EXCEPTION 'private original is immutable outside storage confirmation' USING ERRCODE='restrict_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER private_tax_original_guard BEFORE INSERT OR UPDATE ON tax_handoff_originals
  FOR EACH ROW EXECUTE FUNCTION app.guard_tax_original();
CREATE OR REPLACE FUNCTION app.guard_tax_original_attempt() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT app.tax_original_owner(NEW.tenant_id,NEW.store_id) THEN
    RAISE EXCEPTION 'tax original attempt requires current owner scope' USING ERRCODE='42501';
  END IF;
  IF TG_OP='INSERT' THEN
    IF NEW.created_by IS DISTINCT FROM app.current_actor_id() OR NEW.created_at>statement_timestamp()
      OR NEW.outcome<>'started' THEN
      RAISE EXCEPTION 'tax original attempt requires its server creator' USING ERRCODE='check_violation';
    END IF;
  ELSIF OLD.outcome<>'started' OR NEW.outcome='started'
    OR (to_jsonb(NEW)-ARRAY['outcome','finished_at']) IS DISTINCT FROM
       (to_jsonb(OLD)-ARRAY['outcome','finished_at']) THEN
    RAISE EXCEPTION 'tax original attempt is append-only outside completion' USING ERRCODE='restrict_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER private_tax_attempt_guard BEFORE INSERT OR UPDATE ON tax_handoff_original_storage_attempts
  FOR EACH ROW EXECUTE FUNCTION app.guard_tax_original_attempt();

-- 원본 종류별 FK를 가진 정본을 거쳐 기존 track_id 표면을 유지한다.
CREATE TABLE tax_handoff_document_sources (
  tenant_id uuid NOT NULL, document_ref uuid NOT NULL, store_id uuid,
  legacy_track_id uuid, private_original_ref uuid, created_by text NOT NULL, created_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,document_ref),
  FOREIGN KEY(tenant_id,legacy_track_id) REFERENCES okf_ingest_jobs(tenant_id,track_id),
  FOREIGN KEY(tenant_id,store_id,private_original_ref) REFERENCES tax_handoff_originals,
  CHECK((legacy_track_id IS NOT NULL AND legacy_track_id=document_ref AND private_original_ref IS NULL)
    OR(private_original_ref IS NOT NULL AND private_original_ref=document_ref AND legacy_track_id IS NULL AND store_id IS NOT NULL))
);
INSERT INTO tax_handoff_document_sources
  (tenant_id,document_ref,store_id,legacy_track_id,created_by,created_at)
SELECT DISTINCT ON(l.tenant_id,l.track_id) l.tenant_id,l.track_id,j.store_id::uuid,l.track_id,l.created_by,l.created_at
  FROM tax_handoff_evidence_links l JOIN okf_ingest_jobs j USING(tenant_id,track_id)
  ORDER BY l.tenant_id,l.track_id,l.created_at,l.link_ref;
DO $$ DECLARE c text; BEGIN
  FOR c IN SELECT conname FROM pg_constraint WHERE conrelid='tax_handoff_evidence_links'::regclass
    AND confrelid='okf_ingest_jobs'::regclass LOOP
    EXECUTE format('ALTER TABLE tax_handoff_evidence_links DROP CONSTRAINT %I',c);
  END LOOP;
END $$;
ALTER TABLE tax_handoff_evidence_links ADD CONSTRAINT tax_evidence_document_source_fkey
  FOREIGN KEY(tenant_id,track_id) REFERENCES tax_handoff_document_sources(tenant_id,document_ref);
CREATE TRIGGER tax_document_source_immutable BEFORE UPDATE OR DELETE ON tax_handoff_document_sources
  FOR EACH ROW EXECUTE FUNCTION app.reject_settlement_ledger_update();
CREATE OR REPLACE FUNCTION app.tax_evidence_source_available(t uuid,s uuid,r uuid) RETURNS boolean
LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT app.tax_original_owner(t,s) THEN RETURN false; END IF;
  PERFORM 1 FROM tax_handoff_originals WHERE tenant_id=t AND original_ref=r FOR KEY SHARE;
  IF FOUND THEN
    RETURN EXISTS(SELECT 1 FROM tax_handoff_originals WHERE tenant_id=t AND store_id=s
      AND original_ref=r AND storage_state='ready');
  END IF;
  PERFORM 1 FROM okf_ingest_jobs j JOIN document_page_manifests m USING(tenant_id,track_id)
    WHERE j.tenant_id=t AND j.track_id=r AND j.status='processed' AND j.scope='tenant'
      AND (j.store_id IS NULL OR j.store_id=s::text) AND NOT EXISTS(
        SELECT 1 FROM document_revision_requests v WHERE v.tenant_id=j.tenant_id AND v.old_track_id=j.track_id
          AND v.state='processed' AND v.old_digest<>v.new_digest) FOR KEY SHARE OF j;
  RETURN FOUND;
END $$;
CREATE OR REPLACE FUNCTION app.guard_tax_document_link() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT app.tax_evidence_source_available(NEW.tenant_id,NEW.store_id,NEW.track_id) THEN
    RAISE EXCEPTION 'tax link requires its available original' USING ERRCODE='foreign_key_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER private_tax_document_link BEFORE INSERT ON tax_handoff_evidence_links
  FOR EACH ROW EXECUTE FUNCTION app.guard_tax_document_link();
CREATE OR REPLACE FUNCTION app.guard_tax_evidence_link_change() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
DECLARE anchor tax_handoff_evidence_links%ROWTYPE; last_version integer; last_active boolean; last_time timestamptz;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended('tax-handoff:'||NEW.tenant_id::text,0));
  IF NEW.changed_by IS DISTINCT FROM app.current_actor_id() OR app.current_actor_role() NOT IN ('owner','hq_admin') THEN
    RAISE EXCEPTION 'tax evidence change requires its current owner identity' USING ERRCODE='42501';
  END IF;
  SELECT * INTO anchor FROM tax_handoff_evidence_links WHERE tenant_id=NEW.tenant_id
    AND store_id=NEW.store_id AND link_ref=NEW.link_ref;
  SELECT version,active,changed_at INTO last_version,last_active,last_time FROM tax_handoff_evidence_link_changes
    WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id AND link_ref=NEW.link_ref ORDER BY version DESC LIMIT 1;
  IF anchor.link_ref IS NULL OR NEW.version<>COALESCE(last_version,0)+1 OR NEW.active=COALESCE(last_active,true)
    OR NEW.changed_at<COALESCE(last_time,anchor.created_at) OR NEW.changed_at>statement_timestamp() THEN
    RAISE EXCEPTION 'tax evidence change differs from its current version' USING ERRCODE='check_violation';
  END IF;
  IF NEW.active AND NOT app.tax_evidence_source_available(NEW.tenant_id,NEW.store_id,anchor.track_id) THEN
    RAISE EXCEPTION 'tax evidence restore requires its current original' USING ERRCODE='check_violation';
  END IF;
  RETURN NEW;
END $$;
DO $$ DECLARE tbl text; BEGIN
  FOREACH tbl IN ARRAY ARRAY['tax_handoff_originals','tax_handoff_original_storage_attempts','tax_handoff_document_sources'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',tbl);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',tbl);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I FOR ALL TO app USING(app.tax_original_owner(tenant_id,store_id)) WITH CHECK(app.tax_original_owner(tenant_id,store_id))',tbl);
    EXECUTE format('GRANT SELECT,INSERT ON %I TO app',tbl);
    EXECUTE format('REVOKE UPDATE,DELETE,TRUNCATE ON %I FROM app',tbl);
    EXECUTE format('CREATE TRIGGER store_offboarding_write_fence BEFORE INSERT OR UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write()',tbl);
  END LOOP;
END $$;
-- 로컬 삭제 실행기가 없는 세 원장은 파기를 보존 검토로 보류한다.
-- 실제 파기 실행기를 연결할 때 purged_resource_restore_fence도 함께 추가한다.
GRANT UPDATE(storage_state,pending_content,stored_at) ON tax_handoff_originals TO app;
GRANT UPDATE(outcome,finished_at) ON tax_handoff_original_storage_attempts TO app;
GRANT UPDATE(created_at) ON tax_handoff_document_sources TO app;
REVOKE ALL ON FUNCTION app.tax_original_owner(uuid,uuid),app.guard_tax_original(),app.guard_tax_original_attempt(),
  app.tax_evidence_source_available(uuid,uuid,uuid),app.guard_tax_document_link() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.tax_original_owner(uuid,uuid),app.guard_tax_original(),app.guard_tax_original_attempt(),
  app.tax_evidence_source_available(uuid,uuid,uuid),app.guard_tax_document_link() TO app;
