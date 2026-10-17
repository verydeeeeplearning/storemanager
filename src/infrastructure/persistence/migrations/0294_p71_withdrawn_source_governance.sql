-- 2026-10-13 사용자 결정: 문서 하나를 지울 때는 철회 기록을 남기고,
-- 검토된 매장·테넌트 자료 파기에서는 해당 범위의 기록도 지울 수 있습니다.
ALTER TABLE public.standard_source_withdrawals
  ADD COLUMN id uuid NOT NULL DEFAULT gen_random_uuid(),
  ADD COLUMN store_id uuid;
CREATE UNIQUE INDEX standard_source_withdrawals_id
  ON public.standard_source_withdrawals(tenant_id,id);
CREATE INDEX standard_source_withdrawals_store
  ON public.standard_source_withdrawals(tenant_id,store_id);

-- 파기 영수증으로 매장이 확인된 과거 기록만 채웁니다.
-- 공통 문서와 매장을 확인할 수 없는 과거 기록은 테넌트 범위에서만 파기합니다.
UPDATE public.standard_source_withdrawals w SET store_id=r.store_id
FROM public.okf_purge_receipts r
WHERE r.tenant_id=w.tenant_id AND r.track_id=w.track_id;

CREATE OR REPLACE FUNCTION app.record_withdrawn_document_sources() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
BEGIN
  INSERT INTO public.standard_source_withdrawals(tenant_id,template_id,template_version,item_id,
    track_id,doc_id,page_idx,manifest_digest,excerpt_hash,store_id)
  SELECT s.tenant_id,s.template_id,s.template_version,s.item_id,s.track_id,OLD.doc_id,
    s.page_idx,s.manifest_digest,s.excerpt_hash,NULLIF(OLD.store_id,'')::uuid
  FROM public.standard_document_sources s
  WHERE s.tenant_id=OLD.tenant_id AND s.track_id=OLD.track_id
  ON CONFLICT DO NOTHING;
  RETURN OLD;
END $$;
-- 0287의 전용 비로그인 소유자와 권한을 유지합니다. app에 DELETE 권한은 주지 않습니다.
ALTER FUNCTION app.record_withdrawn_document_sources() OWNER TO document_source_witness;
REVOKE ALL ON FUNCTION app.record_withdrawn_document_sources() FROM PUBLIC;

CREATE TRIGGER purged_resource_restore_fence
  BEFORE INSERT OR UPDATE ON public.standard_source_withdrawals
  FOR EACH ROW EXECUTE FUNCTION app.reject_purged_resource_restore();
