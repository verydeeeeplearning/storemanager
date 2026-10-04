-- PLAN68 K07: source receipts written in the same transaction as the finance row (outbox).
--
-- When an owner saves a menu cost or a sales count, the finance writer inserts one receipt here
-- before commit. A crash after commit therefore leaves a pending receipt that the next tick
-- processes. The tick normalizes it into agent_manager_events and moves the matching case's
-- recheck. The receipt keeps only references and a payload hash, never the source values.
CREATE TABLE agent_source_event_receipts (
  tenant_id uuid NOT NULL REFERENCES tenants,
  receipt_id uuid NOT NULL,
  store_id uuid NOT NULL,
  -- Any well-formed '<area>.<table>' code is stored so the worker can quarantine an unknown
  -- source instead of failing to read the row. Writers only publish supported sources.
  source text NOT NULL CHECK(source ~ '^[a-z][a-z0-9_]{0,63}\.[a-z][a-z0-9_]{0,63}$'),
  source_row_id uuid NOT NULL,
  business_date date NOT NULL,
  actor_ref text NOT NULL CHECK(length(btrim(actor_ref)) BETWEEN 1 AND 512),
  payload_hash text NOT NULL CHECK(payload_hash ~ '^[0-9a-f]{64}$'),
  status text NOT NULL CHECK(status IN ('pending','processing','done','quarantined')),
  claim_generation integer NOT NULL CHECK(claim_generation>=0),
  attempts integer NOT NULL CHECK(attempts>=0),
  lease_owner text NULL CHECK(lease_owner IS NULL OR length(btrim(lease_owner)) BETWEEN 1 AND 200),
  lease_until timestamptz NULL,
  available_at timestamptz NOT NULL,
  outcome text NULL CHECK(outcome IS NULL OR outcome ~ '^[a-z][a-z0-9_]{0,63}$'),
  error_code text NULL CHECK(error_code IS NULL OR error_code ~ '^[a-z][a-z0-9_]{0,63}$'),
  created_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL,
  PRIMARY KEY(tenant_id,receipt_id),
  -- One source row publishes one receipt; a redelivered write converges on it.
  UNIQUE(tenant_id,source,source_row_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  CHECK((status='processing')=(lease_owner IS NOT NULL AND lease_until IS NOT NULL)),
  CHECK(status='processing' OR (lease_owner IS NULL AND lease_until IS NULL)),
  CHECK((status='done')=(outcome IS NOT NULL)),
  CHECK(status<>'quarantined' OR error_code IS NOT NULL),
  CHECK(updated_at>=created_at)
);
CREATE INDEX agent_source_event_receipts_open
  ON agent_source_event_receipts(tenant_id,available_at)
  WHERE status IN ('pending','processing');

CREATE OR REPLACE FUNCTION app.require_source_receipt_start()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF NEW.status<>'pending' OR NEW.claim_generation<>0 OR NEW.attempts<>0
      OR NEW.outcome IS NOT NULL OR NEW.error_code IS NOT NULL
      OR NEW.available_at<>NEW.created_at OR NEW.updated_at<>NEW.created_at THEN
    RAISE EXCEPTION 'a source receipt starts pending at generation 0' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER source_receipt_start BEFORE INSERT ON agent_source_event_receipts
  FOR EACH ROW EXECUTE FUNCTION app.require_source_receipt_start();

-- Allowed moves mirror src/domain/entities/source_event_receipt.py.
CREATE OR REPLACE FUNCTION app.restrict_source_receipt_update()
RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  IF TG_OP='DELETE' THEN
    RAISE EXCEPTION 'source receipts are kept' USING ERRCODE='42501';
  END IF;
  IF (NEW.tenant_id,NEW.receipt_id,NEW.store_id,NEW.source,NEW.source_row_id,NEW.business_date,
      NEW.actor_ref,NEW.payload_hash,NEW.created_at)
      IS DISTINCT FROM (OLD.tenant_id,OLD.receipt_id,OLD.store_id,OLD.source,OLD.source_row_id,
      OLD.business_date,OLD.actor_ref,OLD.payload_hash,OLD.created_at)
     OR NEW.updated_at<OLD.updated_at THEN
    RAISE EXCEPTION 'source receipt identity changed' USING ERRCODE='42501';
  END IF;
  -- A new lease is live and at most 300 seconds long (MAX_RECEIPT_LEASE_SECONDS).
  IF NEW.status='processing' AND NEW.claim_generation<>OLD.claim_generation
     AND NOT (NEW.lease_until>clock_timestamp()
       AND NEW.lease_until<=clock_timestamp()+interval '300 seconds') THEN
    RAISE EXCEPTION 'a source receipt lease must be live and bounded' USING ERRCODE='23514';
  END IF;
  IF NOT (CASE OLD.status
    -- claim: generation+1, attempts+1, only once due
    WHEN 'pending' THEN
      (NEW.status='processing' AND NEW.claim_generation=OLD.claim_generation+1
        AND NEW.attempts=OLD.attempts+1 AND OLD.available_at<=clock_timestamp())
      OR (NEW.status='quarantined' AND NEW.claim_generation=OLD.claim_generation
        AND NEW.attempts=OLD.attempts)
    WHEN 'processing' THEN
      -- reclaim after the lease expired
      (NEW.status='processing' AND NEW.claim_generation=OLD.claim_generation+1
        AND NEW.attempts=OLD.attempts+1 AND OLD.lease_until<=clock_timestamp())
      -- defer: the attempt is returned, same generation, only to a future time and only
      -- while the lease is live, so a faulty worker cannot loop without spending attempts
      OR (NEW.status='pending' AND NEW.claim_generation=OLD.claim_generation
        AND NEW.attempts=OLD.attempts-1 AND NEW.available_at>clock_timestamp()
        AND OLD.lease_until>clock_timestamp())
      -- done only by the live lease holder
      OR (NEW.status='done' AND NEW.claim_generation=OLD.claim_generation
        AND NEW.attempts=OLD.attempts AND OLD.lease_until>clock_timestamp())
      -- quarantine also covers the attempt limit, which is reached after the lease expired
      OR (NEW.status='quarantined' AND NEW.claim_generation=OLD.claim_generation
        AND NEW.attempts=OLD.attempts)
    ELSE false
  END) THEN
    RAISE EXCEPTION 'invalid source receipt transition' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER source_receipt_transition BEFORE UPDATE OR DELETE ON agent_source_event_receipts
  FOR EACH ROW EXECUTE FUNCTION app.restrict_source_receipt_update();

ALTER TABLE agent_source_event_receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_source_event_receipts FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON agent_source_event_receipts FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());
REVOKE ALL ON agent_source_event_receipts FROM PUBLIC,app,authenticated;
GRANT SELECT,INSERT,UPDATE ON agent_source_event_receipts TO app;
REVOKE ALL ON FUNCTION app.require_source_receipt_start(),app.restrict_source_receipt_update()
  FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.require_source_receipt_start(),app.restrict_source_receipt_update()
  TO app;
COMMENT ON TABLE agent_source_event_receipts IS
  'PLAN68 K07 outbox: one receipt per owner-entered finance row, written in the same commit.';
