-- PLAN68 K08-C: logical human revision, each candidate retains immutable actual v1.
-- No initial claim/publication/decision/accepted-run contract from 0140 is replaced.
CREATE TABLE agent_intent_families (
  tenant_id uuid NOT NULL, family_id uuid NOT NULL, owner_actor_id uuid NOT NULL,
  conversation_id uuid NOT NULL, original_intent_id uuid NOT NULL,
  original_preview_hash text NOT NULL CHECK(original_preview_hash ~ '^[0-9a-f]{64}$'),
  original_payload jsonb NOT NULL, original_source jsonb NOT NULL,
  store_ids jsonb NOT NULL CHECK(jsonb_typeof(store_ids)='array'),
  logical_version integer NOT NULL CHECK(logical_version>0),
  head_intent_id uuid NOT NULL, head_preview_hash text NOT NULL CHECK(head_preview_hash ~ '^[0-9a-f]{64}$'),
  family_preview_hash text NOT NULL CHECK(family_preview_hash ~ '^[0-9a-f]{64}$'),
  state text NOT NULL DEFAULT 'open' CHECK(state IN ('open','accepted','dismissed')),
  current_adoption_id uuid, created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>created_at),
  PRIMARY KEY(tenant_id,family_id), UNIQUE(tenant_id,original_intent_id),
  FOREIGN KEY(tenant_id,conversation_id,owner_actor_id) REFERENCES agent_conversations(tenant_id,conversation_id,owner_actor_id),
  FOREIGN KEY(tenant_id,original_intent_id) REFERENCES agent_intent_drafts
);
CREATE TABLE agent_intent_correction_reservations (
  tenant_id uuid NOT NULL, family_id uuid NOT NULL, reservation_id uuid NOT NULL,
  owner_actor_id uuid NOT NULL, conversation_id uuid NOT NULL,
  source_message_id uuid NOT NULL, source_witness jsonb NOT NULL,
  expected_logical_version integer NOT NULL CHECK(expected_logical_version>0),
  expected_head_intent_id uuid NOT NULL,
  expected_head_preview_hash text NOT NULL CHECK(expected_head_preview_hash ~ '^[0-9a-f]{64}$'),
  family_preview_hash text NOT NULL CHECK(family_preview_hash ~ '^[0-9a-f]{64}$'),
  idempotency_key text NOT NULL CHECK(length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$'),
  conversation_version integer NOT NULL CHECK(conversation_version>0),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(), expires_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,reservation_id), UNIQUE(tenant_id,source_message_id),
  UNIQUE(tenant_id,owner_actor_id,idempotency_key),
  FOREIGN KEY(tenant_id,family_id) REFERENCES agent_intent_families,
  FOREIGN KEY(tenant_id,conversation_id,source_message_id) REFERENCES agent_conversation_messages(tenant_id,conversation_id,message_id)
);
CREATE TABLE agent_intent_family_candidates (
  tenant_id uuid NOT NULL, family_id uuid NOT NULL, intent_id uuid NOT NULL,
  owner_actor_id uuid NOT NULL, conversation_id uuid NOT NULL,
  actual_version integer NOT NULL CHECK(actual_version=1),
  preview_hash text NOT NULL CHECK(preview_hash ~ '^[0-9a-f]{64}$'),
  source_message_id uuid NOT NULL, reservation_id uuid,
  initial_decision_id uuid NOT NULL, producer_run_id uuid NOT NULL,
  producer_run_version integer NOT NULL CHECK(producer_run_version>=0),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(), expires_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,intent_id), UNIQUE(tenant_id,family_id,intent_id),
  FOREIGN KEY(tenant_id,family_id) REFERENCES agent_intent_families,
  FOREIGN KEY(tenant_id,intent_id,actual_version) REFERENCES agent_intent_revisions,
  FOREIGN KEY(tenant_id,reservation_id) REFERENCES agent_intent_correction_reservations,
  FOREIGN KEY(tenant_id,initial_decision_id) REFERENCES agent_action_decisions(tenant_id,decision_id)
);
ALTER TABLE agent_intent_families ADD CONSTRAINT intent_family_selected_candidate_fk
  FOREIGN KEY(tenant_id,family_id,head_intent_id) REFERENCES agent_intent_family_candidates(tenant_id,family_id,intent_id)
  DEFERRABLE INITIALLY DEFERRED;
CREATE TABLE agent_intent_family_adoptions (
  tenant_id uuid NOT NULL, family_id uuid NOT NULL, adoption_id uuid NOT NULL,
  owner_actor_id uuid NOT NULL, conversation_id uuid NOT NULL,
  logical_version integer NOT NULL CHECK(logical_version>1), intent_id uuid NOT NULL,
  idempotency_key text NOT NULL CHECK(length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$'),
  request jsonb NOT NULL, receipt jsonb NOT NULL, created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,adoption_id), UNIQUE(tenant_id,family_id,logical_version),
  UNIQUE(tenant_id,owner_actor_id,idempotency_key),
  FOREIGN KEY(tenant_id,family_id,intent_id) REFERENCES agent_intent_family_candidates(tenant_id,family_id,intent_id)
);
-- Operational tombstones deliberately have no FK to private family/source/adoption rows.
CREATE TABLE agent_accepted_intent_family_provenance (
  tenant_id uuid NOT NULL, snapshot_id uuid NOT NULL, family_id uuid NOT NULL,
  logical_version integer NOT NULL CHECK(logical_version>0), adoption_tombstone_id uuid,
  candidate_intent_id uuid NOT NULL, actual_draft_version integer NOT NULL CHECK(actual_draft_version=1),
  candidate_preview_hash text NOT NULL CHECK(candidate_preview_hash ~ '^[0-9a-f]{64}$'),
  family_preview_hash text NOT NULL CHECK(family_preview_hash ~ '^[0-9a-f]{64}$'),
  PRIMARY KEY(tenant_id,snapshot_id),
  FOREIGN KEY(tenant_id,snapshot_id) REFERENCES agent_accepted_intent_snapshots
);

DO $$ DECLARE tab text; BEGIN
  FOREACH tab IN ARRAY ARRAY['agent_intent_families','agent_intent_correction_reservations',
      'agent_intent_family_candidates','agent_intent_family_adoptions'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',tab);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',tab);
    EXECUTE format('CREATE POLICY private_family_owner ON %I FOR ALL TO app,manager_decision_writer '
      'USING(owner_actor_id::text=app.current_actor_id() AND expires_at>clock_timestamp() '
      'AND app.manager_conversation_visible(tenant_id,conversation_id)) '
      'WITH CHECK(owner_actor_id::text=app.current_actor_id() AND expires_at>clock_timestamp() '
      'AND app.manager_conversation_visible(tenant_id,conversation_id))',tab);
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,app,authenticated',tab);
    EXECUTE format('GRANT SELECT ON %I TO app',tab);
    EXECUTE format('GRANT SELECT,INSERT ON %I TO manager_decision_writer',tab);
  END LOOP;
END $$;
GRANT UPDATE(logical_version,head_intent_id,head_preview_hash,family_preview_hash,state,current_adoption_id,expires_at)
  ON agent_intent_families TO manager_decision_writer;
ALTER TABLE agent_accepted_intent_family_provenance ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_accepted_intent_family_provenance FORCE ROW LEVEL SECURITY;
CREATE POLICY accepted_family_receipt ON agent_accepted_intent_family_provenance FOR SELECT TO app,manager_decision_writer
  USING(EXISTS(SELECT 1 FROM agent_accepted_intent_snapshots s
    WHERE s.tenant_id=agent_accepted_intent_family_provenance.tenant_id
      AND s.snapshot_id=agent_accepted_intent_family_provenance.snapshot_id));
REVOKE ALL ON agent_accepted_intent_family_provenance FROM PUBLIC,app,authenticated;
GRANT SELECT ON agent_accepted_intent_family_provenance TO app,manager_decision_writer;

-- Verify the shared lock is already held. Acquiring it from a late trigger would
-- invert conversation/correlation/run locks in legacy writers and can deadlock.
CREATE OR REPLACE FUNCTION app.require_intent_family_fence(p_tenant uuid)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE k bigint:=hashtextextended(p_tenant::text||':intent-confirm',0);
BEGIN
  IF p_tenant IS DISTINCT FROM app.current_tenant_id() OR NOT EXISTS(
    SELECT 1 FROM pg_locks WHERE locktype='advisory' AND pid=pg_backend_pid() AND granted
      AND mode='ExclusiveLock' AND objsubid=1
      AND classid=((k>>32)&4294967295)::oid AND objid=(k&4294967295)::oid) THEN
    RAISE EXCEPTION 'intent writer requires its existing tenant fence' USING ERRCODE='42501';
  END IF;
END $$;

CREATE OR REPLACE FUNCTION app.require_intent_family_sources(p_tenant uuid,p_family uuid,p_candidate uuid DEFAULT NULL)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE f agent_intent_families; c agent_intent_family_candidates; t timestamptz;
BEGIN
  PERFORM app.require_intent_family_fence(p_tenant);
  SELECT * INTO f FROM agent_intent_families WHERE tenant_id=p_tenant AND family_id=p_family;
  IF NOT FOUND OR f.owner_actor_id::text IS DISTINCT FROM app.current_actor_id()
      OR NOT app.manager_conversation_visible(p_tenant,f.conversation_id) THEN
    RAISE EXCEPTION 'private family authority is unavailable' USING ERRCODE='42501';
  END IF;
  -- All callers acquire conversation before the family/source rows.
  PERFORM 1 FROM agent_conversations WHERE tenant_id=p_tenant AND conversation_id=f.conversation_id FOR UPDATE;
  SELECT * INTO f FROM agent_intent_families WHERE tenant_id=p_tenant AND family_id=p_family FOR UPDATE;
  PERFORM 1 FROM agent_conversation_messages m JOIN agent_conversation_contents x
    ON x.tenant_id=m.tenant_id AND x.content_id=m.content_id
    WHERE m.tenant_id=p_tenant AND m.message_id=(f.original_source->>'message_id')::uuid
    FOR SHARE OF m,x;
  IF p_candidate IS NOT NULL THEN
    SELECT * INTO c FROM agent_intent_family_candidates WHERE tenant_id=p_tenant AND intent_id=p_candidate;
    IF NOT FOUND OR c.family_id<>p_family THEN
      RAISE EXCEPTION 'candidate does not belong to family' USING ERRCODE='42501';
    END IF;
    PERFORM 1 FROM agent_conversation_messages m JOIN agent_conversation_contents x
      ON x.tenant_id=m.tenant_id AND x.content_id=m.content_id
      WHERE m.tenant_id=p_tenant AND m.message_id=c.source_message_id FOR SHARE OF m,x;
  END IF;
  t:=clock_timestamp();
  IF f.state<>'open' OR f.expires_at<=t OR NOT EXISTS(
    SELECT 1 FROM agent_conversations v JOIN agent_conversation_messages m
      ON m.tenant_id=v.tenant_id AND m.conversation_id=v.conversation_id
      JOIN agent_conversation_contents x ON x.tenant_id=m.tenant_id AND x.content_id=m.content_id
    WHERE v.tenant_id=p_tenant AND v.conversation_id=f.conversation_id AND v.status='active'
      AND v.expires_at>t AND m.role='user' AND x.expires_at>t
      AND m.message_id=(f.original_source->>'message_id')::uuid
      AND 'private-conversation:'||m.content_id::text=f.original_source->>'body_ref'
      AND m.content_sha256=f.original_source->>'content_sha256'
      AND m.sequence=(f.original_source->>'sequence')::integer
      AND x.expires_at=(f.original_source->>'expires_at')::timestamptz
      AND x.owner_actor_id=f.owner_actor_id) THEN
    RAISE EXCEPTION 'current original family source is unavailable' USING ERRCODE='42501';
  END IF;
  IF p_candidate IS NOT NULL THEN
    IF NOT EXISTS(SELECT 1 FROM agent_intent_drafts d JOIN agent_intent_revisions r
        ON r.tenant_id=d.tenant_id AND r.intent_id=d.intent_id AND r.draft_version=1
        JOIN agent_conversation_messages m ON m.tenant_id=d.tenant_id AND m.message_id=d.source_message_id
        JOIN agent_conversation_contents x ON x.tenant_id=m.tenant_id AND x.content_id=m.content_id
        LEFT JOIN agent_intent_correction_reservations z ON z.tenant_id=c.tenant_id AND z.reservation_id=c.reservation_id
      WHERE d.tenant_id=p_tenant AND d.intent_id=p_candidate AND d.current_version=1
        AND d.owner_actor_id=f.owner_actor_id AND d.conversation_id=f.conversation_id
        AND d.expires_at>t AND c.expires_at>t AND x.expires_at>t AND m.role='user'
        AND m.message_id=c.source_message_id AND r.preview_hash=c.preview_hash
        AND (c.reservation_id IS NULL AND c.intent_id=f.original_intent_id OR
          c.reservation_id IS NOT NULL AND m.content_sha256=z.source_witness->>'content_sha256'
          AND 'private-conversation:'||m.content_id::text=z.source_witness->>'body_ref'
          AND m.sequence=(z.source_witness->>'sequence')::integer
          AND x.expires_at=(z.source_witness->>'expires_at')::timestamptz)) THEN
      RAISE EXCEPTION 'current candidate family source is unavailable' USING ERRCODE='42501';
    END IF;
  END IF;
END $$;

CREATE OR REPLACE FUNCTION app.require_current_intent_family_head(p_tenant uuid,p_intent uuid,p_hash text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE f agent_intent_families;
BEGIN
  PERFORM app.require_intent_family_fence(p_tenant);
  SELECT f0.* INTO f FROM agent_intent_families f0 JOIN agent_intent_family_candidates c
    ON c.tenant_id=f0.tenant_id AND c.family_id=f0.family_id
    WHERE c.tenant_id=p_tenant AND c.intent_id=p_intent;
  IF NOT FOUND THEN
    IF EXISTS(SELECT 1 FROM agent_intent_drafts d JOIN agent_intent_correction_reservations z
      ON z.tenant_id=d.tenant_id AND z.source_message_id=d.source_message_id
      WHERE d.tenant_id=p_tenant AND d.intent_id=p_intent) THEN
      RAISE EXCEPTION 'reserved candidate requires its atomic family link' USING ERRCODE='42501';
    END IF;
    RETURN;
  END IF;
  PERFORM app.require_intent_family_sources(p_tenant,f.family_id,p_intent);
  SELECT * INTO f FROM agent_intent_families WHERE tenant_id=p_tenant AND family_id=f.family_id;
  IF f.head_intent_id<>p_intent OR f.head_preview_hash<>p_hash THEN
    RAISE EXCEPTION 'only the selected private family head is writable' USING ERRCODE='42501';
  END IF;
END $$;

CREATE OR REPLACE FUNCTION app.reserve_manager_intent_correction(p_body jsonb,p_proof text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE p jsonb:=p_body->'payload'; v jsonb:=p->'family'; t uuid:=(p->'scope'->>'tenant_id')::uuid;
  fid uuid:=(v->>'family_id')::uuid; root uuid:=(v->'original'->>'intent_id')::uuid;
  convo uuid:=(v->>'conversation_id')::uuid; f agent_intent_families; d record; initial record; n timestamptz;
BEGIN
  PERFORM app.require_intent_family_fence(t);
  PERFORM app.require_manager_decision_proof('reserve_intent_correction',p_body,p_proof);
  IF current_setting('app.manager_principal_kind',true)<>'human' OR v->>'owner_actor_id'<>app.current_actor_id()
      OR NOT app.manager_conversation_visible(t,convo) THEN
    RAISE EXCEPTION 'correction requires current human private owner' USING ERRCODE='42501';
  END IF;
  PERFORM 1 FROM agent_conversations WHERE tenant_id=t AND conversation_id=convo AND status='active' FOR UPDATE;
  SELECT i.*,r.preview_hash,r.payload INTO d FROM agent_intent_drafts i JOIN agent_intent_revisions r
    ON r.tenant_id=i.tenant_id AND r.intent_id=i.intent_id AND r.draft_version=1
    WHERE i.tenant_id=t AND i.intent_id=root AND i.current_version=1;
  IF NOT FOUND OR d.payload IS DISTINCT FROM p->'original_payload'
      OR d.preview_hash IS DISTINCT FROM v->>'head_preview_hash' AND (v->>'logical_version')::integer=1
      OR d.owner_actor_id::text<>app.current_actor_id() OR d.conversation_id<>convo
      OR d.payload->'payload'->>'kind'<>'task' OR d.payload->'payload'->'ambiguity_codes'<>'[]'::jsonb
      OR EXISTS(SELECT 1 FROM agent_accepted_intent_snapshots s WHERE s.tenant_id=t AND s.intent_id=root)
      OR EXISTS(SELECT 1 FROM agent_intent_dismissals x WHERE x.tenant_id=t AND x.intent_id=root) THEN
    RAISE EXCEPTION 'original intent is not an open exact private TASK' USING ERRCODE='42501';
  END IF;
  SELECT * INTO f FROM agent_intent_families WHERE tenant_id=t AND family_id=fid FOR UPDATE;
  IF NOT FOUND THEN
    IF (v->>'logical_version')::integer<>1 OR (v->>'head_intent_id')::uuid<>root
        OR EXISTS(SELECT 1 FROM agent_intent_family_candidates WHERE tenant_id=t AND intent_id=root) THEN
      RAISE EXCEPTION 'new family requires its original unlinked v1' USING ERRCODE='42501';
    END IF;
    INSERT INTO agent_intent_families(tenant_id,family_id,owner_actor_id,conversation_id,original_intent_id,
      original_preview_hash,original_payload,original_source,store_ids,logical_version,head_intent_id,
      head_preview_hash,family_preview_hash,created_at,expires_at)
    VALUES(t,fid,(v->>'owner_actor_id')::uuid,convo,root,d.preview_hash,d.payload,v->'original_source',
      v->'store_ids',1,root,d.preview_hash,p->>'family_preview_hash',(v->>'created_at')::timestamptz,(v->>'expires_at')::timestamptz);
    SELECT a.decision_id,a.producer_run_id,a.producer_run_version INTO initial
      FROM agent_intent_publication_items b JOIN agent_action_decisions a
      ON a.tenant_id=b.tenant_id AND a.decision_id=b.initial_decision_id
      WHERE b.tenant_id=t AND b.intent_id=root;
    IF NOT FOUND THEN RAISE EXCEPTION 'original immutable publication is unavailable' USING ERRCODE='42501'; END IF;
    INSERT INTO agent_intent_family_candidates(tenant_id,family_id,intent_id,owner_actor_id,conversation_id,
      actual_version,preview_hash,source_message_id,initial_decision_id,producer_run_id,producer_run_version,expires_at)
    VALUES(t,fid,root,d.owner_actor_id,convo,1,d.preview_hash,d.source_message_id,
      initial.decision_id,initial.producer_run_id,initial.producer_run_version,(v->>'expires_at')::timestamptz);
  END IF;
  PERFORM app.require_intent_family_sources(t,fid);
  SELECT * INTO f FROM agent_intent_families WHERE tenant_id=t AND family_id=fid;
  n:=clock_timestamp();
  IF f.logical_version<>(v->>'logical_version')::integer OR f.head_intent_id<>(v->>'head_intent_id')::uuid
      OR f.head_preview_hash<>v->>'head_preview_hash' OR f.family_preview_hash<>p->>'family_preview_hash'
      OR f.expires_at>(d.expires_at) OR f.expires_at>(f.original_source->>'expires_at')::timestamptz
      OR f.created_at<transaction_timestamp() AND (v->>'logical_version')::integer=1 AND NOT EXISTS(
        SELECT 1 FROM agent_intent_correction_reservations prior WHERE prior.tenant_id=t AND prior.family_id=fid)
      OR f.created_at>n
      OR f.store_ids IS DISTINCT FROM (SELECT jsonb_agg(s.store_id::text ORDER BY s.store_id::text)
        FROM agent_conversation_stores s WHERE s.tenant_id=t AND s.conversation_id=convo)
      OR NOT EXISTS(SELECT 1 FROM agent_conversation_messages m JOIN agent_conversation_contents c
        ON c.tenant_id=m.tenant_id AND c.content_id=m.content_id JOIN agent_message_processing j
        ON j.tenant_id=m.tenant_id AND j.message_id=m.message_id
        WHERE m.tenant_id=t AND m.conversation_id=convo AND m.message_id=(p->'source_witness'->>'message_id')::uuid
          AND m.role='user' AND c.owner_actor_id=f.owner_actor_id AND c.expires_at>n AND c.expires_at<=f.expires_at
          AND 'private-conversation:'||c.content_id::text=p->'source_witness'->>'body_ref'
          AND m.content_sha256=p->'source_witness'->>'content_sha256'
          AND m.sequence=(p->'source_witness'->>'sequence')::integer
          AND c.expires_at=(p->'source_witness'->>'expires_at')::timestamptz
          AND j.status='pending' AND j.claim_generation=0 AND j.attempts=0) THEN
    RAISE EXCEPTION 'correction reservation requires current exact head and atomic pending source' USING ERRCODE='42501';
  END IF;
  INSERT INTO agent_intent_correction_reservations(tenant_id,family_id,reservation_id,owner_actor_id,
    conversation_id,source_message_id,source_witness,expected_logical_version,expected_head_intent_id,
    expected_head_preview_hash,family_preview_hash,idempotency_key,request_hash,conversation_version,expires_at)
  VALUES(t,fid,(p->>'reservation_id')::uuid,f.owner_actor_id,convo,(p->'source_witness'->>'message_id')::uuid,
    p->'source_witness',f.logical_version,f.head_intent_id,f.head_preview_hash,f.family_preview_hash,
    p->>'idempotency_key',p->>'request_hash',(p->>'conversation_version')::integer,f.expires_at);
  RETURN p;
END $$;

CREATE OR REPLACE FUNCTION app.link_manager_intent_candidate(p_body jsonb,p_proof text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE p jsonb:=p_body->'payload'; t uuid:=(p->'scope'->>'tenant_id')::uuid;
  f agent_intent_families; z agent_intent_correction_reservations; d record; initial record; n timestamptz;
BEGIN
  PERFORM app.require_intent_family_fence(t);
  PERFORM app.require_manager_decision_proof('link_intent_candidate',p_body,p_proof);
  SELECT * INTO z FROM agent_intent_correction_reservations WHERE tenant_id=t AND reservation_id=(p->>'reservation_id')::uuid;
  IF NOT FOUND OR z.family_id<>(p->>'family_id')::uuid THEN
    RAISE EXCEPTION 'candidate requires its prepared correction reservation' USING ERRCODE='42501';
  END IF;
  PERFORM app.require_intent_family_sources(t,z.family_id);
  SELECT * INTO f FROM agent_intent_families WHERE tenant_id=t AND family_id=z.family_id;
  n:=clock_timestamp();
  SELECT i.*,r.payload,r.preview_hash INTO d FROM agent_intent_drafts i JOIN agent_intent_revisions r
    ON r.tenant_id=i.tenant_id AND r.intent_id=i.intent_id AND r.draft_version=1
    WHERE i.tenant_id=t AND i.intent_id=(p->>'intent_id')::uuid;
  IF NOT FOUND OR d.current_version<>1 OR d.item_index<>0 OR d.source_message_id<>z.source_message_id
      OR d.owner_actor_id<>f.owner_actor_id OR d.conversation_id<>f.conversation_id
      OR d.preview_hash<>p->>'preview_hash' OR (p->>'actual_version')::integer<>1
      OR z.expected_logical_version<>f.logical_version OR z.expected_head_intent_id<>f.head_intent_id
      OR z.expected_head_preview_hash<>f.head_preview_hash OR z.family_preview_hash<>f.family_preview_hash
      OR d.expires_at<=n OR z.expires_at<=n
      OR d.payload->'payload'->>'kind'<>'task' OR d.payload->'payload'->'ambiguity_codes'<>'[]'::jsonb
      OR d.payload->'payload'->'scope' IS DISTINCT FROM f.original_payload->'payload'->'scope'
      OR d.payload->'payload'->>'feature_id' IS DISTINCT FROM f.original_payload->'payload'->>'feature_id'
      OR d.payload->'payload'->>'capability_ref' IS DISTINCT FROM f.original_payload->'payload'->>'capability_ref'
      OR d.payload->'payload'->'target_refs' IS DISTINCT FROM f.original_payload->'payload'->'target_refs'
      OR d.payload->'payload'->'policy' IS DISTINCT FROM f.original_payload->'payload'->'policy'
      OR d.payload->'payload'->>'compiled_authorization_digest' IS DISTINCT FROM f.original_payload->'payload'->>'compiled_authorization_digest'
      OR (SELECT count(*) FROM agent_intent_publication_items WHERE tenant_id=t AND source_message_id=z.source_message_id)<>1
      OR EXISTS(SELECT 1 FROM agent_manager_message_item_results WHERE tenant_id=t AND message_id=z.source_message_id) THEN
    RAISE EXCEPTION 'candidate publication must preserve exact single-item family authority' USING ERRCODE='42501';
  END IF;
  SELECT a.decision_id,a.producer_run_id,a.producer_run_version INTO initial
    FROM agent_intent_publication_items b JOIN agent_action_decisions a
    ON a.tenant_id=b.tenant_id AND a.decision_id=b.initial_decision_id
    WHERE b.tenant_id=t AND b.intent_id=d.intent_id;
  IF NOT FOUND THEN RAISE EXCEPTION 'candidate needs its own immutable publication' USING ERRCODE='42501'; END IF;
  INSERT INTO agent_intent_family_candidates(tenant_id,family_id,intent_id,owner_actor_id,conversation_id,
    actual_version,preview_hash,source_message_id,reservation_id,initial_decision_id,producer_run_id,producer_run_version,expires_at)
  VALUES(t,f.family_id,d.intent_id,f.owner_actor_id,f.conversation_id,1,d.preview_hash,z.source_message_id,z.reservation_id,
    initial.decision_id,initial.producer_run_id,initial.producer_run_version,LEAST(f.expires_at,d.expires_at,z.expires_at));
  -- Recheck the linked candidate witness with source locks and the post-lock DB
  -- clock. app's preliminary read is never the final publication authority.
  PERFORM app.require_intent_family_sources(t,f.family_id,d.intent_id);
  RETURN p;
END $$;

CREATE OR REPLACE FUNCTION app.adopt_manager_intent_candidate(p_body jsonb,p_proof text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE p jsonb:=p_body->'payload'; r jsonb:=p->'request'; receipt jsonb:=p->'receipt';
  t uuid:=(p->'scope'->>'tenant_id')::uuid; f agent_intent_families;
  c agent_intent_family_candidates; z agent_intent_correction_reservations; n timestamptz;
BEGIN
  PERFORM app.require_intent_family_fence(t);
  PERFORM app.require_manager_decision_proof('adopt_intent_candidate',p_body,p_proof);
  PERFORM app.require_intent_family_sources(t,(r->>'family_id')::uuid,(r->>'candidate_intent_id')::uuid);
  SELECT * INTO f FROM agent_intent_families WHERE tenant_id=t AND family_id=(r->>'family_id')::uuid;
  SELECT * INTO c FROM agent_intent_family_candidates WHERE tenant_id=t AND intent_id=(r->>'candidate_intent_id')::uuid;
  SELECT * INTO z FROM agent_intent_correction_reservations WHERE tenant_id=t AND reservation_id=c.reservation_id;
  n:=clock_timestamp();
  IF current_setting('app.manager_principal_kind',true)<>'human' OR c.reservation_id IS NULL
      OR f.logical_version<>(r->>'expected_logical_version')::integer
      OR f.head_intent_id<>(r->>'expected_head_intent_id')::uuid OR f.head_preview_hash<>r->>'expected_head_preview_hash'
      OR f.family_preview_hash<>r->>'family_preview_hash' OR c.preview_hash<>r->>'candidate_preview_hash'
      OR c.intent_id=f.head_intent_id OR z.expected_logical_version<>f.logical_version
      OR z.expected_head_intent_id<>f.head_intent_id OR z.expected_head_preview_hash<>f.head_preview_hash
      OR z.family_preview_hash<>f.family_preview_hash OR z.expires_at<=n
      OR (receipt->>'logical_version')::integer<>f.logical_version+1
      OR receipt->>'family_id'<>f.family_id::text OR receipt->>'candidate_intent_id'<>c.intent_id::text
      OR receipt->>'candidate_preview_hash'<>c.preview_hash
      OR (receipt->>'adopted_at')::timestamptz>n OR (receipt->>'adopted_at')::timestamptz<transaction_timestamp()
      OR (p->>'expires_at')::timestamptz>LEAST(f.expires_at,c.expires_at,z.expires_at) THEN
    RAISE EXCEPTION 'human candidate selection requires exact current family CAS' USING ERRCODE='40001';
  END IF;
  INSERT INTO agent_intent_family_adoptions(tenant_id,family_id,adoption_id,owner_actor_id,conversation_id,
    logical_version,intent_id,idempotency_key,request_hash,request,receipt,created_at,expires_at)
  VALUES(t,f.family_id,(receipt->>'adoption_id')::uuid,f.owner_actor_id,f.conversation_id,
    f.logical_version+1,c.intent_id,p->>'idempotency_key',receipt->>'request_hash',r,receipt,
    (receipt->>'adopted_at')::timestamptz,(p->>'expires_at')::timestamptz);
  UPDATE agent_intent_families SET logical_version=logical_version+1,head_intent_id=c.intent_id,
    head_preview_hash=c.preview_hash,family_preview_hash=p->>'next_preview_hash',
    current_adoption_id=(receipt->>'adoption_id')::uuid,expires_at=(p->>'expires_at')::timestamptz
    WHERE tenant_id=t AND family_id=f.family_id AND logical_version=(r->>'expected_logical_version')::integer;
  IF NOT FOUND THEN RAISE EXCEPTION 'private family head changed' USING ERRCODE='40001'; END IF;
  RETURN receipt;
END $$;

-- Enforce publication/link atomically even if an older publisher skips the new hook.
CREATE OR REPLACE FUNCTION app.require_atomic_intent_family_candidate()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF EXISTS(SELECT 1 FROM agent_intent_correction_reservations z
    WHERE z.tenant_id=NEW.tenant_id AND z.source_message_id=NEW.source_message_id)
      AND NOT EXISTS(SELECT 1 FROM agent_intent_family_candidates c
        WHERE c.tenant_id=NEW.tenant_id AND c.intent_id=NEW.intent_id AND c.source_message_id=NEW.source_message_id) THEN
    RAISE EXCEPTION 'reserved correction publication requires atomic family link' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
CREATE CONSTRAINT TRIGGER atomic_intent_family_candidate AFTER INSERT ON agent_intent_drafts
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_atomic_intent_family_candidate();

CREATE OR REPLACE FUNCTION app.require_atomic_intent_correction_publication()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE z agent_intent_correction_reservations;
BEGIN
  SELECT * INTO z FROM agent_intent_correction_reservations
    WHERE tenant_id=NEW.tenant_id AND source_message_id=NEW.source_message_id;
  IF FOUND AND (
      (SELECT count(*) FROM agent_intent_publication_items i JOIN agent_intent_family_candidates c
        ON c.tenant_id=i.tenant_id AND c.intent_id=i.intent_id
        WHERE i.tenant_id=NEW.tenant_id AND i.source_message_id=NEW.source_message_id
          AND i.item_index=0 AND c.family_id=z.family_id AND c.reservation_id=z.reservation_id)<>1
      OR (SELECT count(*) FROM agent_intent_publication_items i
        WHERE i.tenant_id=NEW.tenant_id AND i.source_message_id=NEW.source_message_id)<>1
      OR EXISTS(SELECT 1 FROM agent_manager_message_item_results x
        WHERE x.tenant_id=NEW.tenant_id AND x.message_id=NEW.source_message_id)) THEN
    RAISE EXCEPTION 'reserved correction must atomically publish one linked TASK' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $$;
CREATE CONSTRAINT TRIGGER atomic_intent_correction_publication AFTER INSERT ON agent_intent_publications
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_atomic_intent_correction_publication();

CREATE OR REPLACE FUNCTION app.guard_intent_family_terminal()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE h text;
BEGIN
  IF TG_TABLE_NAME='agent_intent_dismissals' THEN h:=NEW.preview_hash;
  ELSE h:=NEW.review_hash; END IF;
  PERFORM app.require_current_intent_family_head(NEW.tenant_id,NEW.intent_id,h);
  RETURN NEW;
END $$;
CREATE TRIGGER accepted_intent_family_current BEFORE INSERT ON agent_accepted_intent_snapshots
  FOR EACH ROW EXECUTE FUNCTION app.guard_intent_family_terminal();
CREATE TRIGGER dismissed_intent_family_current BEFORE INSERT ON agent_intent_dismissals
  FOR EACH ROW EXECUTE FUNCTION app.guard_intent_family_terminal();

CREATE OR REPLACE FUNCTION app.finish_intent_family_terminal()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
DECLARE f agent_intent_families;
BEGIN
  SELECT f0.* INTO f FROM agent_intent_families f0 JOIN agent_intent_family_candidates c
    ON c.tenant_id=f0.tenant_id AND c.family_id=f0.family_id WHERE c.tenant_id=NEW.tenant_id AND c.intent_id=NEW.intent_id;
  IF NOT FOUND THEN RETURN NEW; END IF;
  IF TG_TABLE_NAME='agent_accepted_intent_snapshots' THEN
    INSERT INTO agent_accepted_intent_family_provenance(tenant_id,snapshot_id,family_id,logical_version,
      adoption_tombstone_id,candidate_intent_id,actual_draft_version,candidate_preview_hash,family_preview_hash)
    VALUES(NEW.tenant_id,NEW.snapshot_id,f.family_id,f.logical_version,f.current_adoption_id,
      NEW.intent_id,NEW.draft_version,NEW.review_hash,f.family_preview_hash);
  END IF;
  UPDATE agent_intent_families SET state=CASE WHEN TG_TABLE_NAME='agent_accepted_intent_snapshots' THEN 'accepted' ELSE 'dismissed' END
    WHERE tenant_id=NEW.tenant_id AND family_id=f.family_id AND state='open' AND head_intent_id=NEW.intent_id;
  IF NOT FOUND THEN RAISE EXCEPTION 'intent family terminal changed' USING ERRCODE='40001'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER accepted_intent_family_terminal AFTER INSERT ON agent_accepted_intent_snapshots
  FOR EACH ROW EXECUTE FUNCTION app.finish_intent_family_terminal();
CREATE TRIGGER dismissed_intent_family_terminal AFTER INSERT ON agent_intent_dismissals
  FOR EACH ROW EXECUTE FUNCTION app.finish_intent_family_terminal();

DO $$ DECLARE tab text; BEGIN
  FOREACH tab IN ARRAY ARRAY['agent_intent_correction_reservations','agent_intent_family_candidates',
      'agent_intent_family_adoptions','agent_accepted_intent_family_provenance'] LOOP
    EXECUTE format('CREATE TRIGGER private_family_immutable BEFORE UPDATE OR DELETE ON %I '
      'FOR EACH ROW EXECUTE FUNCTION app.reject_manager_event_mutation()',tab);
  END LOOP;
END $$;
ALTER FUNCTION app.reserve_manager_intent_correction(jsonb,text) OWNER TO manager_decision_writer;
ALTER FUNCTION app.link_manager_intent_candidate(jsonb,text) OWNER TO manager_decision_writer;
ALTER FUNCTION app.adopt_manager_intent_candidate(jsonb,text) OWNER TO manager_decision_writer;
REVOKE ALL ON FUNCTION app.require_intent_family_fence(uuid),app.require_intent_family_sources(uuid,uuid,uuid),
  app.require_current_intent_family_head(uuid,uuid,text),app.reserve_manager_intent_correction(jsonb,text),
  app.link_manager_intent_candidate(jsonb,text),app.adopt_manager_intent_candidate(jsonb,text),
  app.require_atomic_intent_family_candidate(),app.require_atomic_intent_correction_publication(),
  app.guard_intent_family_terminal(),app.finish_intent_family_terminal()
  FROM PUBLIC,app,authenticated;
GRANT EXECUTE ON FUNCTION app.require_intent_family_fence(uuid),app.require_intent_family_sources(uuid,uuid,uuid),
  app.require_current_intent_family_head(uuid,uuid,text) TO manager_decision_writer;
GRANT EXECUTE ON FUNCTION app.require_current_intent_family_head(uuid,uuid,text),
  app.reserve_manager_intent_correction(jsonb,text),app.link_manager_intent_candidate(jsonb,text),
  app.adopt_manager_intent_candidate(jsonb,text) TO app;
COMMENT ON TABLE agent_intent_families IS 'Private logical lineage, not approval/dispatch. K15 purge order: adoptions, candidate links/reservations, family, original private drafts. Receipt tombstones remain independently operational.';
