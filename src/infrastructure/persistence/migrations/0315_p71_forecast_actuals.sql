-- R3-B: measured error is separate from source quality and preserves corrections.
ALTER TABLE forecasts ADD CONSTRAINT forecasts_tenant_id_id_store_id_key
  UNIQUE (tenant_id,id,store_id);

CREATE TABLE forecast_evaluations (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  store_id uuid NOT NULL,
  forecast_id uuid NOT NULL,
  revision integer NOT NULL CHECK (revision > 0),
  predicted_units bigint NOT NULL CHECK (predicted_units >= 0),
  actual_units bigint NOT NULL CHECK (actual_units >= 0),
  absolute_error_units bigint GENERATED ALWAYS AS (abs(predicted_units-actual_units)) STORED,
  relative_error numeric GENERATED ALWAYS AS
    (abs(predicted_units-actual_units)::numeric/nullif(actual_units,0)) STORED,
  actuals jsonb NOT NULL CHECK (jsonb_typeof(actuals)='array'),
  source_ref text NOT NULL CHECK (length(btrim(source_ref)) BETWEEN 1 AND 500),
  content_hash text NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
  idempotency_key text NOT NULL CHECK (length(btrim(idempotency_key)) BETWEEN 1 AND 200),
  created_by text NOT NULL CHECK (btrim(created_by)<>''),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id,id),
  UNIQUE (tenant_id,forecast_id,revision),
  UNIQUE (tenant_id,idempotency_key),
  FOREIGN KEY (tenant_id,forecast_id,store_id) REFERENCES forecasts(tenant_id,id,store_id)
);

CREATE OR REPLACE FUNCTION app.validate_forecast_actuals() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE p jsonb; n integer; unique_days integer; total bigint; invalid integer;
        first_day date; last_day date;
BEGIN
  SELECT payload INTO p FROM forecasts
    WHERE tenant_id=NEW.tenant_id AND store_id=NEW.store_id AND id=NEW.forecast_id FOR SHARE;
  IF p IS NULL OR (p->>'payload_version')::integer < 3
     OR p->>'date_coverage' IS DISTINCT FROM 'all' OR p->>'active' IS DISTINCT FROM 'true'
     OR (p->>'order_units')::bigint IS DISTINCT FROM NEW.predicted_units
     OR (p->>'target_end')::date >= (clock_timestamp() AT TIME ZONE 'Asia/Seoul')::date THEN
    RAISE EXCEPTION 'forecast needs finished, dated daily evidence' USING ERRCODE='check_violation';
  END IF;
  SELECT count(*),count(DISTINCT x.day),sum(x.units),min(x.day),max(x.day),
    count(*) FILTER (WHERE x.day IS NULL OR x.units IS NULL OR x.units<0)
    INTO n,unique_days,total,first_day,last_day,invalid
    FROM jsonb_to_recordset(NEW.actuals) AS x(day date,units bigint);
  IF n IS DISTINCT FROM (p->>'horizon_days')::integer OR n<>unique_days OR invalid<>0
     OR total IS DISTINCT FROM NEW.actual_units
     OR first_day IS DISTINCT FROM (p->>'target_start')::date
     OR last_day IS DISTINCT FROM (p->>'target_end')::date THEN
    RAISE EXCEPTION 'actuals must contain each target day exactly once' USING ERRCODE='check_violation';
  END IF;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION app.validate_forecast_actuals() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.validate_forecast_actuals() TO app;
CREATE TRIGGER forecast_actuals_shape BEFORE INSERT ON forecast_evaluations
  FOR EACH ROW EXECUTE FUNCTION app.validate_forecast_actuals();
CREATE TRIGGER forecast_actuals_append_only BEFORE UPDATE OR DELETE ON forecast_evaluations
  FOR EACH ROW EXECUTE FUNCTION app.reject_f07_evidence_mutation();
ALTER TABLE forecast_evaluations ENABLE ROW LEVEL SECURITY;
ALTER TABLE forecast_evaluations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON forecast_evaluations FOR ALL TO app
  USING (tenant_id=app.current_tenant_id()) WITH CHECK (tenant_id=app.current_tenant_id());
GRANT SELECT,INSERT ON forecast_evaluations TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON forecast_evaluations FROM app;
