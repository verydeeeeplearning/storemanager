-- Derive the product read model from existing 0117 current events. This does
-- not insert historical events or invent a past content digest or sequence.
INSERT INTO consent_records
  (id,tenant_id,subject_id,purpose,channel,status,version,recorded_at,current_event_id)
SELECT event_id,tenant_id,subject_id,purpose,channel,status,terms_version,recorded_at,event_id
  FROM consent_current_projection
ON CONFLICT (tenant_id,subject_id,purpose,channel,version) DO UPDATE SET
  status=CASE WHEN consent_records.recorded_at>EXCLUDED.recorded_at
      AND consent_records.status IN ('revoked','objected')
    THEN consent_records.status ELSE EXCLUDED.status END,
  recorded_at=GREATEST(consent_records.recorded_at,EXCLUDED.recorded_at),
  current_event_id=EXCLUDED.current_event_id;

-- Every purpose consumer uses this single current-state boundary. Older
-- version rows remain historical snapshots and cannot authorize new effects.
-- Legacy-only deployments keep their latest record contract until an event
-- exists. A later legacy denial during the pre-0119 split-writer era wins
-- conservatively; only a subsequent explicit event can supersede it.
CREATE VIEW current_consent_records WITH (security_invoker=true) AS
SELECT record.* FROM consent_records record
WHERE (
  EXISTS (SELECT 1 FROM consent_current_projection current
    WHERE current.tenant_id=record.tenant_id AND current.subject_id=record.subject_id
      AND current.purpose=record.purpose AND current.channel=record.channel
      AND current.event_id=record.current_event_id
      AND current.status=record.status
      AND NOT EXISTS(SELECT 1 FROM consent_records legacy
        WHERE legacy.tenant_id=current.tenant_id AND legacy.subject_id=current.subject_id
          AND legacy.purpose=current.purpose AND legacy.channel=current.channel
          AND legacy.current_event_id IS NULL AND legacy.status IN ('revoked','objected')
          AND legacy.recorded_at>current.recorded_at))
  OR (
    NOT EXISTS (SELECT 1 FROM consent_current_projection current
      WHERE current.tenant_id=record.tenant_id AND current.subject_id=record.subject_id
        AND current.purpose=record.purpose AND current.channel=record.channel)
    AND NOT EXISTS (SELECT 1 FROM consent_records newer
      WHERE newer.tenant_id=record.tenant_id AND newer.subject_id=record.subject_id
        AND newer.purpose=record.purpose AND newer.channel=record.channel
        AND (newer.recorded_at,newer.id)>(record.recorded_at,record.id))
  )
);
-- SELECT ... FOR SHARE also requires UPDATE privilege on the view. The base
-- managed-projection trigger still rejects direct app changes to event rows.
GRANT SELECT,UPDATE ON current_consent_records TO app;

CREATE OR REPLACE FUNCTION app.validate_product_consent_event()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, app AS $$
DECLARE
  term_row public.consent_term_revisions%ROWTYPE;
  previous_event uuid;
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
     OR NEW.subject_id IS DISTINCT FROM app.current_actor_id()
     OR NEW.actor_id IS DISTINCT FROM app.current_actor_id()
     OR NOT EXISTS (SELECT 1 FROM public.tenant_memberships
       WHERE tenant_id=NEW.tenant_id AND user_id=NEW.actor_id
         AND role=app.current_actor_role() AND status='active') THEN
    RAISE EXCEPTION 'consent event requires its active subject' USING ERRCODE='42501';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(
    NEW.tenant_id::text || ':' || NEW.subject_id || ':' || NEW.purpose || ':' || NEW.channel, 0));
  SELECT event_id INTO previous_event FROM public.consent_current_projection
    WHERE tenant_id=NEW.tenant_id AND subject_id=NEW.subject_id
      AND purpose=NEW.purpose AND channel=NEW.channel;
  IF previous_event IS DISTINCT FROM NEW.expected_event_id THEN
    RAISE EXCEPTION 'consent state changed; reload before deciding' USING ERRCODE='40001';
  END IF;
  IF NEW.legacy_record_id IS NOT NULL THEN
    IF NEW.event_type <> 'revoked' OR previous_event IS NOT NULL
       OR NOT EXISTS (SELECT 1 FROM public.consent_records
         WHERE tenant_id=NEW.tenant_id AND id=NEW.legacy_record_id
           AND subject_id=NEW.subject_id AND purpose=NEW.purpose
           AND channel=NEW.channel AND version=NEW.terms_version
           AND current_event_id IS NULL) THEN
      RAISE EXCEPTION 'invalid legacy consent revocation' USING ERRCODE='23514';
    END IF;
    NEW.content_digest := NULL;
    NEW.source_ref := NULL;
    NEW.approval_ref := NULL;
  ELSIF NEW.event_type='revoked' THEN
    -- Withdrawal never needs a newly invented historical approval/digest. The
    -- caller must name the exact currently granted event; preserve whatever
    -- evidence that event actually has, including NULL for pre-0119 events.
    IF NOT EXISTS(SELECT 1 FROM public.consent_current_projection current
      WHERE current.event_id=previous_event AND current.terms_version=NEW.terms_version
        AND current.status='granted') THEN
      RAISE EXCEPTION 'only the current grant can be revoked' USING ERRCODE='40001';
    END IF;
    IF NOT EXISTS(SELECT 1 FROM public.consent_event_history previous
      WHERE previous.event_id=previous_event
        AND previous.content_digest IS NOT DISTINCT FROM NEW.content_digest) THEN
      RAISE EXCEPTION 'revocation must match the displayed event evidence' USING ERRCODE='23514';
    END IF;
    SELECT content_digest,source_ref,approval_ref
      INTO NEW.content_digest,NEW.source_ref,NEW.approval_ref
      FROM public.consent_event_history WHERE event_id=previous_event;
  ELSE
    SELECT * INTO term_row FROM public.consent_term_revisions
      WHERE tenant_id=NEW.tenant_id AND purpose=NEW.purpose
        AND channel=NEW.channel AND version=NEW.terms_version;
    IF NOT FOUND OR NEW.content_digest IS DISTINCT FROM term_row.content_digest THEN
      RAISE EXCEPTION 'consent terms digest does not match' USING ERRCODE='23514';
    END IF;
    IF NEW.event_type IN ('granted','objected') AND (
      term_row.approval_state <> 'approved' OR term_row.approved_at > clock_timestamp()
      OR term_row.version LIKE 'draft-%'
      OR EXISTS (SELECT 1 FROM public.consent_term_revisions newer
        WHERE newer.tenant_id=NEW.tenant_id AND newer.purpose=NEW.purpose
          AND newer.channel=NEW.channel AND newer.approved_at <= clock_timestamp()
          AND (newer.approved_at,newer.created_at,newer.id) >
              (term_row.approved_at,term_row.created_at,term_row.id))
    ) THEN
      RAISE EXCEPTION 'current approved consent terms required' USING ERRCODE='23514';
    END IF;
    IF NEW.event_type='revoked' AND NOT EXISTS (
      SELECT 1 FROM public.consent_current_projection
        WHERE event_id=previous_event AND terms_version=NEW.terms_version
          AND status='granted') THEN
      RAISE EXCEPTION 'only the current grant can be revoked' USING ERRCODE='40001';
    END IF;
    NEW.source_ref := term_row.source_ref;
    NEW.approval_ref := term_row.approval_ref;
  END IF;
  NEW.event_sequence := nextval('public.consent_event_sequence');
  NEW.occurred_at := clock_timestamp();
  RETURN NEW;
END $$;
