-- PLAN_66 SUP-01~03: durable internal support inquiries.
--
-- `inquiry_threads` was originally a one-shot JSONB form.  Keep that table and
-- its identifiers for compatibility, but make the lifecycle and history
-- explicit.  The event/message tables are append-only; the thread row is the
-- current projection guarded by a version CAS in the service.

UPDATE inquiry_threads SET status = 'received' WHERE status = 'open';

ALTER TABLE inquiry_threads
  ALTER COLUMN status SET DEFAULT 'received',
  -- Legacy SQL writers omit case_number.  Their fallback is unique and opaque;
  -- the Store OS service supplies the deterministic id-derived value below.
  ADD COLUMN case_number text DEFAULT (
    'SUP-' || upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 12))
  ),
  ADD COLUMN idempotency_key text,
  ADD COLUMN request_hash text,
  ADD COLUMN assigned_actor_id text,
  ADD COLUMN assigned_role text,
  ADD COLUMN version bigint NOT NULL DEFAULT 1,
  ADD COLUMN updated_at timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN assigned_at timestamptz,
  ADD COLUMN answered_at timestamptz,
  ADD COLUMN customer_confirmed_at timestamptz,
  ADD COLUMN closed_at timestamptz;

UPDATE inquiry_threads
SET case_number = 'SUP-' || upper(substr(replace(id::text, '-', ''), 1, 12))
WHERE case_number IS NULL;

ALTER TABLE inquiry_threads
  ALTER COLUMN case_number SET NOT NULL,
  ADD CONSTRAINT inquiry_threads_status_check CHECK (
    status IN ('received','assigned','answered','customer_confirmed','closed','reopened')
  ),
  ADD CONSTRAINT inquiry_threads_version_positive CHECK (version > 0),
  ADD CONSTRAINT inquiry_threads_case_number_bounded CHECK (
    case_number ~ '^SUP-[A-Z0-9]{12}$'
  ),
  ADD CONSTRAINT inquiry_threads_assigned_role_check CHECK (
    assigned_role IS NULL OR assigned_role IN ('store_manager','hq_admin','platform')
  );

CREATE UNIQUE INDEX inquiry_threads_tenant_case_number_key
  ON inquiry_threads (tenant_id, case_number);
CREATE UNIQUE INDEX inquiry_threads_tenant_idempotency_key
  ON inquiry_threads (tenant_id, idempotency_key)
  WHERE idempotency_key IS NOT NULL;
CREATE UNIQUE INDEX inquiry_threads_tenant_store_id_key
  ON inquiry_threads (tenant_id, store_id, id);

CREATE TABLE inquiry_events (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  inquiry_id uuid NOT NULL,
  kind text NOT NULL CHECK (
    kind IN ('received','assigned','replied','customer_confirmed','closed','reopened')
  ),
  actor_id text NOT NULL,
  actor_role text NOT NULL,
  idempotency_key text NOT NULL,
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT inquiry_events_inquiry_fk
    FOREIGN KEY (tenant_id, store_id, inquiry_id)
    REFERENCES inquiry_threads (tenant_id, store_id, id),
  CONSTRAINT inquiry_events_idempotency_bounded CHECK (
    length(btrim(idempotency_key)) BETWEEN 1 AND 200
  )
);

CREATE UNIQUE INDEX inquiry_events_inquiry_idempotency_key
  ON inquiry_events (tenant_id, inquiry_id, idempotency_key);
CREATE INDEX inquiry_events_inquiry_created_idx
  ON inquiry_events (tenant_id, store_id, inquiry_id, created_at, id);

CREATE TABLE inquiry_messages (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  inquiry_id uuid NOT NULL,
  actor_id text NOT NULL,
  actor_role text NOT NULL,
  body text NOT NULL CHECK (length(btrim(body)) BETWEEN 1 AND 2000),
  idempotency_key text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT inquiry_messages_inquiry_fk
    FOREIGN KEY (tenant_id, store_id, inquiry_id)
    REFERENCES inquiry_threads (tenant_id, store_id, id),
  CONSTRAINT inquiry_messages_idempotency_bounded CHECK (
    length(btrim(idempotency_key)) BETWEEN 1 AND 200
  )
);

CREATE UNIQUE INDEX inquiry_messages_inquiry_idempotency_key
  ON inquiry_messages (tenant_id, inquiry_id, idempotency_key);
CREATE INDEX inquiry_messages_inquiry_created_idx
  ON inquiry_messages (tenant_id, store_id, inquiry_id, created_at, id);

CREATE OR REPLACE FUNCTION app.reject_inquiry_history_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'support inquiry history is append-only'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION app.reject_inquiry_history_mutation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.reject_inquiry_history_mutation() TO app;

DROP TRIGGER IF EXISTS inquiry_events_append_only ON inquiry_events;
CREATE TRIGGER inquiry_events_append_only
  BEFORE UPDATE OR DELETE ON inquiry_events
  FOR EACH ROW EXECUTE FUNCTION app.reject_inquiry_history_mutation();
DROP TRIGGER IF EXISTS inquiry_messages_append_only ON inquiry_messages;
CREATE TRIGGER inquiry_messages_append_only
  BEFORE UPDATE OR DELETE ON inquiry_messages
  FOR EACH ROW EXECUTE FUNCTION app.reject_inquiry_history_mutation();

ALTER TABLE inquiry_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE inquiry_events FORCE ROW LEVEL SECURITY;
ALTER TABLE inquiry_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE inquiry_messages FORCE ROW LEVEL SECURITY;

CREATE POLICY inquiry_events_tenant_isolation ON inquiry_events
  FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());
CREATE POLICY inquiry_messages_tenant_isolation ON inquiry_messages
  FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

GRANT SELECT, INSERT ON inquiry_events TO app;
GRANT SELECT, INSERT ON inquiry_messages TO app;

-- Authenticated direct reads are intentionally not granted for history.  The
-- verified Store OS API applies sender/recipient/assignee scope before reading
-- full message bodies.  Existing self-service list policy remains in place.
