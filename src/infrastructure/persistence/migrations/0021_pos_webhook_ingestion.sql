-- PLAN_10 local signed webhook ingestion. Raw bodies remain outside State Plane;
-- only opaque payload references and normalized sale rows are persisted.

ALTER TABLE pos_connections
  ADD COLUMN webhook_secret_ref text NULL
  CHECK (webhook_secret_ref IS NULL OR webhook_secret_ref LIKE 'cred://%');
ALTER TABLE pos_connections
  ADD CONSTRAINT pos_connections_tenant_id_id_key UNIQUE (tenant_id, id);

ALTER TABLE pos_webhook_events
  ADD COLUMN store_id uuid NULL,
  ADD COLUMN connection_id uuid NULL,
  ADD COLUMN quality_score numeric NULL,
  ADD COLUMN row_count int NOT NULL DEFAULT 0,
  ADD COLUMN downstream_status text NOT NULL DEFAULT 'pending';
ALTER TABLE pos_webhook_events
  ADD CONSTRAINT pos_webhook_events_store_fk
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id);
ALTER TABLE pos_webhook_events
  ADD CONSTRAINT pos_webhook_events_connection_fk
  FOREIGN KEY (tenant_id, connection_id) REFERENCES pos_connections(tenant_id, id);
ALTER TABLE pos_webhook_events
  ADD CONSTRAINT pos_webhook_events_downstream_status_check
  CHECK (downstream_status IN ('pending','ready','user_input_required'));
ALTER TABLE pos_webhook_events
  ADD CONSTRAINT pos_webhook_events_quality_score_check
  CHECK (quality_score IS NULL OR quality_score BETWEEN 0 AND 1);

ALTER TABLE sales
  ADD COLUMN raw_payload_ref text NULL,
  ADD COLUMN idempotency_key text NULL;
CREATE UNIQUE INDEX sales_tenant_idempotency_unique
  ON sales (tenant_id, idempotency_key)
  WHERE idempotency_key IS NOT NULL;

CREATE INDEX pos_webhook_events_store_received_idx
  ON pos_webhook_events (tenant_id, store_id, received_at DESC);
