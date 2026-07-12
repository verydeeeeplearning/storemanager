-- PLAN_12/13/14/17 local-only growth draft/read models.
-- This migration deliberately contains no OAuth token, vendor job, publish, or send state.

ALTER TABLE reviews
  ADD CONSTRAINT reviews_platform_source_row_id_key
  UNIQUE (tenant_id, store_id, platform, source_row_id);

ALTER TABLE social_posts
  ADD COLUMN content_metadata jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE social_posts
  ADD CONSTRAINT social_posts_content_metadata_object
  CHECK (jsonb_typeof(content_metadata) = 'object');

ALTER TABLE customer_segments
  ADD COLUMN store_id uuid NULL;
ALTER TABLE customer_segments
  ADD CONSTRAINT customer_segments_store_fk
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id);
ALTER TABLE customer_segments
  ADD CONSTRAINT customer_segments_tenant_id_id_key UNIQUE (tenant_id, id);

ALTER TABLE campaigns
  ADD COLUMN segment_id uuid NULL,
  ADD COLUMN template_id text NULL,
  ADD COLUMN message text NULL,
  ADD COLUMN frequency_cap int NULL,
  ADD COLUMN template_approved boolean NOT NULL DEFAULT false;
ALTER TABLE campaigns
  ADD CONSTRAINT campaigns_frequency_cap_positive
  CHECK (frequency_cap IS NULL OR frequency_cap > 0);
ALTER TABLE campaigns
  ADD CONSTRAINT campaigns_segment_fk
  FOREIGN KEY (tenant_id, segment_id) REFERENCES customer_segments(tenant_id, id);
CREATE UNIQUE INDEX campaigns_tenant_idempotency_unique
  ON campaigns (tenant_id, idempotency_key)
  WHERE idempotency_key IS NOT NULL;

ALTER TABLE locations
  ADD COLUMN store_id uuid NULL,
  ADD COLUMN payload jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE locations
  ADD CONSTRAINT locations_store_fk
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id);
ALTER TABLE locations
  ADD CONSTRAINT locations_tenant_id_id_key UNIQUE (tenant_id, id);
ALTER TABLE locations
  ADD CONSTRAINT locations_payload_object
  CHECK (jsonb_typeof(payload) = 'object');

CREATE TABLE customer_profiles (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  customer_ref text NOT NULL,
  visits int NOT NULL DEFAULT 0 CHECK (visits >= 0),
  consent_record_id uuid NULL,
  opted_out boolean NOT NULL DEFAULT false,
  sends_in_period int NOT NULL DEFAULT 0 CHECK (sends_in_period >= 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, store_id, customer_ref)
);

CREATE TABLE customer_segment_members (
  tenant_id uuid NOT NULL REFERENCES tenants,
  segment_id uuid NOT NULL,
  customer_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, segment_id, customer_id),
  FOREIGN KEY (tenant_id, segment_id) REFERENCES customer_segments(tenant_id, id),
  FOREIGN KEY (tenant_id, customer_id) REFERENCES customer_profiles(tenant_id, id)
);

CREATE TABLE location_scenarios (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  location_id uuid NOT NULL,
  payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  FOREIGN KEY (tenant_id, location_id) REFERENCES locations(tenant_id, id)
);

CREATE INDEX customer_profiles_store_updated_idx
  ON customer_profiles (tenant_id, store_id, updated_at DESC);
CREATE INDEX customer_segment_members_segment_idx
  ON customer_segment_members (tenant_id, segment_id);
CREATE INDEX customer_segments_store_created_idx
  ON customer_segments (tenant_id, store_id, created_at DESC);
CREATE INDEX campaigns_store_created_idx
  ON campaigns (tenant_id, store_id, id)
  WHERE status = 'draft';
CREATE INDEX locations_store_created_idx
  ON locations (tenant_id, store_id, created_at DESC);
CREATE INDEX location_scenarios_store_created_idx
  ON location_scenarios (tenant_id, store_id, created_at DESC);

DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'customer_profiles','customer_segment_members','location_scenarios'
  ]
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($policy$
      CREATE POLICY tenant_isolation ON %I
        FOR ALL
        TO app
        USING      (tenant_id = app.current_tenant_id())
        WITH CHECK (tenant_id = app.current_tenant_id())
    $policy$, t);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO app', t);
  END LOOP;
END
$$;
