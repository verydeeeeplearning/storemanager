-- F027: 입력 정본, 준비 중 바이트, 불변 준비본, 승인·점주 보고를 분리한다.
CREATE TABLE tax_handoff_recipients (
  tenant_id uuid NOT NULL REFERENCES tenants(id), store_id uuid NOT NULL,
  recipient_ref uuid NOT NULL, display_name text NOT NULL CHECK(length(btrim(display_name)) BETWEEN 1 AND 200),
  created_by text NOT NULL, created_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,store_id,recipient_ref),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id)
);
CREATE TABLE tax_handoff_recipient_revocations (
  tenant_id uuid NOT NULL, store_id uuid NOT NULL, recipient_ref uuid NOT NULL,
  created_by text NOT NULL, created_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,store_id,recipient_ref),
  FOREIGN KEY(tenant_id,store_id,recipient_ref) REFERENCES tax_handoff_recipients
);
CREATE TABLE tax_handoff_evidence_policies (
  tenant_id uuid NOT NULL REFERENCES tenants(id), store_id uuid NOT NULL, policy_ref uuid NOT NULL,
  sequence bigint GENERATED ALWAYS AS IDENTITY,
  period_start date NOT NULL, period_end date NOT NULL,
  required_kinds text[] NOT NULL CHECK(cardinality(required_kinds)<=128),
  approval_valid_for_seconds integer NOT NULL CHECK(approval_valid_for_seconds BETWEEN 60 AND 604800),
  created_by text NOT NULL, created_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,store_id,policy_ref),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  CHECK(period_end>=period_start AND period_end-period_start<=62)
);
ALTER TABLE okf_ingest_jobs
  ADD CONSTRAINT okf_ingest_jobs_tenant_track_key UNIQUE(tenant_id,track_id);
CREATE TABLE tax_handoff_evidence_links (
  tenant_id uuid NOT NULL REFERENCES tenants(id), store_id uuid NOT NULL, link_ref uuid NOT NULL,
  period_start date NOT NULL, period_end date NOT NULL, kind_key text NOT NULL CHECK(length(kind_key) BETWEEN 1 AND 64),
  track_id uuid NOT NULL, created_by text NOT NULL, created_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,store_id,link_ref),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,track_id) REFERENCES okf_ingest_jobs(tenant_id,track_id),
  UNIQUE(tenant_id,store_id,period_start,period_end,kind_key,track_id),
  CHECK(period_end>=period_start AND period_end-period_start<=62)
);
CREATE TABLE tax_handoff_packets (
  tenant_id uuid NOT NULL REFERENCES tenants(id), store_id uuid NOT NULL, packet_ref uuid NOT NULL,
  recipient_ref uuid NOT NULL, policy_ref uuid NOT NULL,
  period_start date NOT NULL, period_end date NOT NULL,
  required_kinds text[] NOT NULL, source_gaps text[] NOT NULL, documents jsonb NOT NULL,
  source_snapshot jsonb NOT NULL, pending_content bytea,
  state text NOT NULL CHECK(state IN ('pending','ready')),
  content_sha256 text NOT NULL CHECK(content_sha256 ~ '^[0-9a-f]{64}$'),
  fingerprint text NOT NULL CHECK(fingerprint ~ '^[0-9a-f]{64}$'),
  byte_size integer NOT NULL CHECK(byte_size BETWEEN 1 AND 16777216),
  footprint_bytes integer NOT NULL CHECK(footprint_bytes>=byte_size), blob_key text NOT NULL,
  created_by text NOT NULL, created_at timestamptz NOT NULL, stored_at timestamptz,
  PRIMARY KEY(tenant_id,store_id,packet_ref),
  UNIQUE(tenant_id,store_id,packet_ref,fingerprint),
  FOREIGN KEY(tenant_id,store_id,recipient_ref) REFERENCES tax_handoff_recipients,
  FOREIGN KEY(tenant_id,store_id,policy_ref) REFERENCES tax_handoff_evidence_policies,
  CHECK(period_end>=period_start AND period_end-period_start<=62),
  CHECK((state='pending' AND pending_content IS NOT NULL AND octet_length(pending_content)=byte_size AND stored_at IS NULL)
    OR(state='ready' AND pending_content IS NULL AND stored_at IS NOT NULL AND stored_at>=created_at))
);
CREATE TABLE tax_handoff_packet_approvals (
  tenant_id uuid NOT NULL, store_id uuid NOT NULL, approval_ref uuid NOT NULL,
  packet_ref uuid NOT NULL, packet_fingerprint text NOT NULL,
  approver_ref text NOT NULL, approved_at timestamptz NOT NULL, expires_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,store_id,approval_ref),
  UNIQUE(tenant_id,store_id,packet_ref,approval_ref,packet_fingerprint),
  FOREIGN KEY(tenant_id,store_id,packet_ref,packet_fingerprint)
    REFERENCES tax_handoff_packets(tenant_id,store_id,packet_ref,fingerprint),
  CHECK(expires_at>approved_at)
);
CREATE TABLE tax_handoff_owner_reports (
  tenant_id uuid NOT NULL, store_id uuid NOT NULL, report_ref uuid NOT NULL,
  packet_ref uuid NOT NULL, approval_ref uuid NOT NULL, packet_fingerprint text NOT NULL,
  owner_ref text NOT NULL, handed_over_at timestamptz NOT NULL, reported_at timestamptz NOT NULL,
  provider_receipt boolean NOT NULL DEFAULT false CHECK(NOT provider_receipt),
  recipient_acknowledged boolean NOT NULL DEFAULT false CHECK(NOT recipient_acknowledged),
  professional_review_done boolean NOT NULL DEFAULT false CHECK(NOT professional_review_done),
  created_at timestamptz GENERATED ALWAYS AS (reported_at) STORED,
  PRIMARY KEY(tenant_id,store_id,report_ref),
  FOREIGN KEY(tenant_id,store_id,packet_ref,approval_ref,packet_fingerprint)
    REFERENCES tax_handoff_packet_approvals(tenant_id,store_id,packet_ref,approval_ref,packet_fingerprint),
  CHECK(reported_at>=handed_over_at)
);

CREATE OR REPLACE FUNCTION app.guard_tax_packet_transition() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF OLD.state<>'pending' OR NEW.state<>'ready' OR NEW.pending_content IS NOT NULL OR
     (to_jsonb(NEW)-ARRAY['state','pending_content','stored_at']) IS DISTINCT FROM
     (to_jsonb(OLD)-ARRAY['state','pending_content','stored_at']) THEN
    RAISE EXCEPTION 'tax preparation is immutable outside final storage confirmation' USING ERRCODE='restrict_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER tax_packet_transition BEFORE UPDATE ON tax_handoff_packets
  FOR EACH ROW EXECUTE FUNCTION app.guard_tax_packet_transition();

CREATE OR REPLACE FUNCTION app.guard_tax_packet_approval() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public,app AS $$
DECLARE p tax_handoff_packets%ROWTYPE; ttl integer;
BEGIN
  SELECT * INTO p FROM tax_handoff_packets WHERE tenant_id=NEW.tenant_id
    AND store_id=NEW.store_id AND packet_ref=NEW.packet_ref;
  SELECT approval_valid_for_seconds INTO ttl FROM tax_handoff_evidence_policies
    WHERE tenant_id=p.tenant_id AND store_id=p.store_id AND policy_ref=p.policy_ref;
  IF p.state<>'ready' OR cardinality(p.source_gaps)>0 OR NEW.approved_at<p.created_at
    OR NEW.expires_at>NEW.approved_at+make_interval(secs=>ttl)
    OR EXISTS(SELECT 1 FROM unnest(p.required_kinds) k WHERE NOT EXISTS(
      SELECT 1 FROM jsonb_array_elements(p.documents) d WHERE d->'kind_keys' ? k)) THEN
    RAISE EXCEPTION 'tax packet cannot be approved' USING ERRCODE='check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER tax_packet_approval_guard BEFORE INSERT ON tax_handoff_packet_approvals
  FOR EACH ROW EXECUTE FUNCTION app.guard_tax_packet_approval();

DO $$ DECLARE tbl text; BEGIN
  FOREACH tbl IN ARRAY ARRAY['tax_handoff_recipients','tax_handoff_recipient_revocations',
    'tax_handoff_evidence_policies','tax_handoff_evidence_links','tax_handoff_packets',
    'tax_handoff_packet_approvals','tax_handoff_owner_reports'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',tbl);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',tbl);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I FOR ALL TO app USING(tenant_id=app.current_tenant_id()) WITH CHECK(tenant_id=app.current_tenant_id())',tbl);
    EXECUTE format('GRANT SELECT,INSERT ON %I TO app',tbl);
    EXECUTE format('REVOKE UPDATE,DELETE,TRUNCATE ON %I FROM app',tbl);
    EXECUTE format('CREATE TRIGGER store_offboarding_write_fence BEFORE INSERT OR UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write()',tbl);
    IF tbl<>'tax_handoff_packets' THEN
      EXECUTE format('CREATE TRIGGER tax_record_no_update BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION app.reject_settlement_ledger_update()',tbl);
    END IF;
  END LOOP;
END $$;
-- FOR SHARE는 열 하나의 UPDATE 권한도 요구하며 실제 변경은 위 트리거가 거절한다.
GRANT UPDATE(created_at) ON tax_handoff_recipients,tax_handoff_evidence_policies TO app;
GRANT UPDATE(state,pending_content,stored_at) ON tax_handoff_packets TO app;
REVOKE ALL ON FUNCTION app.guard_tax_packet_transition() FROM PUBLIC;
REVOKE ALL ON FUNCTION app.guard_tax_packet_approval() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.guard_tax_packet_transition(),app.guard_tax_packet_approval() TO app;
