-- P71-F053: 문서를 삭제(purge)하면 그 문서를 근거로 한 기준 항목의 출처 연결이 흔적 없이 사라지던 문제.
--
-- 파기 워커가 okf_ingest_jobs 행을 지우면 document_page_manifests와 standard_document_sources가
-- ON DELETE CASCADE로 함께 사라진다. 그래서 기준 항목은 근거를 잃고도 조용했고, 그 문서의 개정이
-- 만든 재승인 대기(standard_revision_reviews)는 읽기 정책이 두 문서의 manifest 읽기를 요구해서
-- 목록에서 말없이 사라졌다.
--
-- 이 파일은 세 가지를 더한다.
-- 1. 행이 지워지기 직전에 출처 연결을 standard_source_withdrawals에 남기는 BEFORE DELETE 트리거.
--    기록은 추가만 가능하며 app 역할에는 SELECT만 준다.
-- 2. 삭제된 문서를 가리키는 재승인 대기와 개정 요청을 계속 읽을 수 있게 하는 읽기 정책.
--    삭제의 판단은 부재가 아니라 양성 증거(파기 중인 job 또는 파기 영수증)만 쓰고, 삭제된 문서에도
--    원래 문서와 같은 역할·매장 조건을 건다. 문서 본문은 manifest에서만 읽으므로 본문은 노출되지 않는다.
-- 3. SECURITY DEFINER 함수를 superuser가 아닌 전용 비로그인 역할 소유로 고정한다
--    (선례: 0139의 manager_decision_writer).

DO $$ BEGIN
  IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='document_source_witness') THEN
    CREATE ROLE document_source_witness NOLOGIN NOSUPERUSER NOBYPASSRLS;
  ELSIF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='document_source_witness'
      AND (rolcanlogin OR rolsuper OR rolbypassrls)) THEN
    RAISE EXCEPTION 'document source witness must be a non-login scoped role';
  END IF;
END $$;
GRANT document_source_witness TO CURRENT_USER;
GRANT USAGE,CREATE ON SCHEMA app TO document_source_witness;
GRANT USAGE ON SCHEMA public TO document_source_witness;

CREATE TABLE standard_source_withdrawals (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  template_id uuid NOT NULL,
  template_version integer NOT NULL,
  item_id text NOT NULL,
  -- 원본 job 행이 이미 지워졌으므로 외래키를 걸지 않는다.
  track_id uuid NOT NULL,
  doc_id text NOT NULL CHECK(btrim(doc_id) <> ''),
  page_idx integer NOT NULL CHECK(page_idx>=0),
  manifest_digest text NOT NULL CHECK(manifest_digest ~ '^[0-9a-f]{64}$'),
  excerpt_hash text NOT NULL CHECK(excerpt_hash ~ '^[0-9a-f]{64}$'),
  reason text NOT NULL DEFAULT 'source_deleted' CHECK(reason IN ('source_deleted')),
  withdrawn_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(tenant_id,template_id,template_version,item_id,track_id,page_idx),
  FOREIGN KEY(tenant_id,template_id,template_version,item_id)
    REFERENCES operation_template_items(tenant_id,template_id,template_version,item_id)
);
CREATE INDEX standard_source_withdrawals_recent
  ON standard_source_withdrawals(tenant_id,withdrawn_at DESC);

ALTER TABLE standard_source_withdrawals ENABLE ROW LEVEL SECURITY;
ALTER TABLE standard_source_withdrawals FORCE ROW LEVEL SECURITY;
CREATE POLICY standard_source_withdrawals_read ON standard_source_withdrawals
  FOR SELECT TO app,authenticated USING (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(NULL,ARRAY['owner','hq_admin','store_manager','auditor'])
    AND EXISTS(SELECT 1 FROM operation_templates p
      WHERE p.tenant_id=standard_source_withdrawals.tenant_id
        AND p.template_id=standard_source_withdrawals.template_id
        AND p.version=standard_source_withdrawals.template_version)
  );
GRANT SELECT ON standard_source_withdrawals TO app,authenticated;
REVOKE INSERT,UPDATE,DELETE,TRUNCATE ON standard_source_withdrawals FROM app,authenticated;

-- 전용 소유자가 쓰는 범위. 정책이 없으면 FORCE RLS가 소유자에게도 적용된다.
GRANT SELECT ON standard_document_sources TO document_source_witness;
CREATE POLICY document_source_witness_read ON standard_document_sources
  FOR SELECT TO document_source_witness USING (true);
GRANT SELECT,INSERT ON standard_source_withdrawals TO document_source_witness;
CREATE POLICY document_source_witness_read ON standard_source_withdrawals
  FOR SELECT TO document_source_witness USING (true);
CREATE POLICY document_source_witness_insert ON standard_source_withdrawals
  FOR INSERT TO document_source_witness WITH CHECK (true);
GRANT SELECT ON okf_ingest_jobs,okf_purge_receipts TO document_source_witness;
CREATE POLICY document_source_witness_read ON okf_ingest_jobs
  FOR SELECT TO document_source_witness USING (true);
CREATE POLICY document_source_witness_read ON okf_purge_receipts
  FOR SELECT TO document_source_witness USING (true);
GRANT EXECUTE ON FUNCTION app.current_tenant_id() TO document_source_witness;

CREATE OR REPLACE FUNCTION app.record_withdrawn_document_sources() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
BEGIN
  INSERT INTO public.standard_source_withdrawals(tenant_id,template_id,template_version,item_id,
    track_id,doc_id,page_idx,manifest_digest,excerpt_hash)
  SELECT s.tenant_id,s.template_id,s.template_version,s.item_id,s.track_id,OLD.doc_id,
    s.page_idx,s.manifest_digest,s.excerpt_hash
  FROM public.standard_document_sources s
  WHERE s.tenant_id=OLD.tenant_id AND s.track_id=OLD.track_id
  ON CONFLICT DO NOTHING;
  RETURN OLD;
END $$;

-- 삭제의 양성 증거: 파기 중인 job 행 또는 파기 영수증. 행이 없다는 사실은 증거가 아니다.
-- 호출자의 테넌트와 다른 테넌트의 문서는 존재 여부도 알려 주지 않는다.
CREATE OR REPLACE FUNCTION app.document_deleted(tenant uuid, track uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
  SELECT tenant=app.current_tenant_id() AND (
    EXISTS(SELECT 1 FROM public.okf_ingest_jobs j
      WHERE j.tenant_id=tenant AND j.track_id=track
        AND j.status IN ('purge_pending','purging'))
    OR EXISTS(SELECT 1 FROM public.okf_purge_receipts r
      WHERE r.tenant_id=tenant AND r.track_id=track)
  )
$$;

-- 삭제된 문서가 속했던 매장(전체 공통이면 NULL). 삭제된 문서에도 원래의 매장 조건을 걸기 위한 값이다.
CREATE OR REPLACE FUNCTION app.deleted_document_store(tenant uuid, track uuid) RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
  SELECT CASE WHEN tenant=app.current_tenant_id() THEN COALESCE(
    (SELECT NULLIF(j.store_id,'')::uuid FROM public.okf_ingest_jobs j
      WHERE j.tenant_id=tenant AND j.track_id=track AND j.status IN ('purge_pending','purging')),
    (SELECT r.store_id FROM public.okf_purge_receipts r
      WHERE r.tenant_id=tenant AND r.track_id=track)
  ) END
$$;

ALTER FUNCTION app.record_withdrawn_document_sources() OWNER TO document_source_witness;
ALTER FUNCTION app.document_deleted(uuid,uuid) OWNER TO document_source_witness;
ALTER FUNCTION app.deleted_document_store(uuid,uuid) OWNER TO document_source_witness;
REVOKE CREATE ON SCHEMA app FROM document_source_witness;
REVOKE ALL ON FUNCTION app.record_withdrawn_document_sources() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.document_deleted(uuid,uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.deleted_document_store(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.document_deleted(uuid,uuid),
  app.deleted_document_store(uuid,uuid) TO app,authenticated;

CREATE TRIGGER okf_ingest_jobs_withdraw_sources BEFORE DELETE ON okf_ingest_jobs
  FOR EACH ROW EXECUTE FUNCTION app.record_withdrawn_document_sources();

-- 읽을 수 있는 문서이거나, 삭제가 확인된 문서이면서 호출자가 그 문서의 원래 매장에 대한 역할을
-- 가진 경우에만 참이다. 호출자의 권한으로 실행한다(SECURITY INVOKER).
CREATE OR REPLACE FUNCTION app.document_manifest_readable_or_deleted(tenant uuid, track uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY INVOKER
SET search_path=pg_catalog,public,app AS $$
  SELECT app.can_read_document_manifest(tenant,track) OR (
    app.document_deleted(tenant,track)
    AND app.f02_has_store_role(app.deleted_document_store(tenant,track),
      ARRAY['owner','hq_admin','store_manager','auditor'])
  )
$$;
REVOKE ALL ON FUNCTION app.document_manifest_readable_or_deleted(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.document_manifest_readable_or_deleted(uuid,uuid) TO app,authenticated;

DROP POLICY standard_revision_reviews_read ON standard_revision_reviews;
CREATE POLICY standard_revision_reviews_read ON standard_revision_reviews
  FOR SELECT TO app,authenticated USING (
    tenant_id=app.current_tenant_id()
    AND app.f02_has_store_role(NULL,ARRAY['owner','hq_admin','store_manager','auditor'])
    AND EXISTS(SELECT 1 FROM operation_templates p
      WHERE p.tenant_id=standard_revision_reviews.tenant_id
        AND p.template_id=standard_revision_reviews.template_id
        AND p.version=standard_revision_reviews.template_version)
    AND (document_revision_id IS NULL OR (
      app.document_manifest_readable_or_deleted(tenant_id,old_track_id)
      AND app.document_manifest_readable_or_deleted(tenant_id,new_track_id)))
  );

-- 개정 요청도 같은 이유로 사라지면 안 된다. 재승인 대기가 삭제된 쪽의 digest를 요청 행에서 읽는다.
DROP POLICY document_revisions_read ON document_revision_requests;
CREATE POLICY document_revisions_read ON document_revision_requests
  FOR SELECT TO app,authenticated USING (
    tenant_id=app.current_tenant_id()
    AND app.document_manifest_readable_or_deleted(tenant_id,old_track_id)
    AND app.document_manifest_readable_or_deleted(tenant_id,new_track_id)
  );
