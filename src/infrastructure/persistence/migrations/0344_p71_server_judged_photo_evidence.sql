-- F015/F016: a session photo is evidence only when it is the photo the server stored,
-- and a photo item is complete only when a manager's PASS judgment of that photo says so.
--
-- 0062 asked for "a judgment reference and a confidence of at least 0.8", but both values
-- came from the client and nothing checked that the reference named anything. These two
-- triggers make the database refuse the shortcut for every writer, not only for the API.
--
-- Both are SECURITY INVOKER: they read manual_checks, manual_check_judgments and
-- tenant_memberships under the caller's own tenant scope, so no row outside the tenant is
-- ever visible to them.

CREATE OR REPLACE FUNCTION app.require_stored_photo_evidence()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path = pg_catalog, public, app AS $$
DECLARE
  check_id uuid;
BEGIN
  IF NEW.kind <> 'photo' THEN
    RETURN NEW;
  END IF;
  IF NEW.evidence_ref !~ '^manual-check:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
    RAISE EXCEPTION 'photo evidence must name a stored manual check' USING ERRCODE = '42501';
  END IF;
  check_id := substr(NEW.evidence_ref, 14)::uuid;
  IF NOT EXISTS (
    SELECT 1 FROM public.manual_checks stored
    WHERE stored.tenant_id = NEW.tenant_id AND stored.id = check_id
      AND stored.store_id = NEW.store_id
      AND stored.submitted_by = NEW.submitted_by
      AND stored.content_sha256 = NEW.content_sha256
      AND stored.captured_at = NEW.observed_at
  ) THEN
    RAISE EXCEPTION 'photo evidence differs from the stored photo' USING ERRCODE = '42501';
  END IF;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION app.require_stored_photo_evidence() FROM PUBLIC;

CREATE TRIGGER operation_item_evidence_stored_photo
  BEFORE INSERT ON operation_item_evidence
  FOR EACH ROW EXECUTE FUNCTION app.require_stored_photo_evidence();

CREATE OR REPLACE FUNCTION app.require_manager_photo_judgment()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
SET search_path = pg_catalog, public, app AS $$
DECLARE
  judgment_id uuid;
BEGIN
  IF NEW.status <> 'done' OR NOT ('photo' = ANY (NEW.allowed_evidence_kinds)) THEN
    RETURN NEW;
  END IF;
  IF NEW.vision_judgment_ref IS NULL
     OR NEW.vision_judgment_ref !~ '^manual-judgment:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
    RAISE EXCEPTION 'photo item completion requires a server-issued judgment'
      USING ERRCODE = '42501';
  END IF;
  judgment_id := substr(NEW.vision_judgment_ref, 17)::uuid;
  IF NOT EXISTS (
    SELECT 1 FROM public.manual_check_judgments judged
    WHERE judged.tenant_id = NEW.tenant_id AND judged.store_id = NEW.store_id
      AND judged.id = judgment_id AND judged.judgment = 'PASS'
      -- the judged photo is one of this item's photos for the current assignment
      AND EXISTS (
        SELECT 1 FROM public.operation_item_evidence attached
        WHERE attached.tenant_id = NEW.tenant_id AND attached.store_id = NEW.store_id
          AND attached.session_id = NEW.session_id AND attached.item_id = NEW.item_id
          AND attached.assignment_generation = NEW.assignment_generation
          AND attached.kind = 'photo'
          AND attached.evidence_ref = 'manual-check:' || judged.manual_check_id::text
      )
      -- the judge is an active manager of the tenant
      AND EXISTS (
        SELECT 1 FROM public.tenant_memberships judge
        WHERE judge.tenant_id = judged.tenant_id AND judge.user_id = judged.judged_by
          AND judge.status = 'active'
          AND judge.role IN ('owner', 'hq_admin', 'store_manager')
      )
      -- and no later judgment has replaced this one
      AND NOT EXISTS (
        SELECT 1 FROM public.manual_check_judgments later
        WHERE later.tenant_id = judged.tenant_id
          AND later.manual_check_id = judged.manual_check_id
          AND (later.judged_at, later.id) > (judged.judged_at, judged.id)
      )
  ) THEN
    RAISE EXCEPTION 'photo item completion requires a current manager PASS judgment of its photo'
      USING ERRCODE = '42501';
  END IF;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION app.require_manager_photo_judgment() FROM PUBLIC;

CREATE TRIGGER operation_session_items_manager_judgment
  BEFORE UPDATE ON operation_session_items
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_photo_judgment();
