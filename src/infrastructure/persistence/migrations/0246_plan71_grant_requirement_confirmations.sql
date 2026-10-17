-- PLAN_71 P71-F030 후보 3: 점주가 공고 원문을 읽고 '요건을 확인했다' 를 기록한다.
--
-- 문제: 후보 1 이 요건을 읽지 못한 공고를 '확인 필요'(unknown)로 판정하게 고쳤고, 현재 수집되는
-- 공고는 요건 정보가 없어서 전부 서류 준비 단계로 넘어가지 못한다. 공고 본문에서 요건을 자동으로
-- 추출하는 단계가 생기기 전에, 점주가 원문을 직접 읽고 결과를 기록하는 경로를 먼저 둔다.
--
-- 계약:
--   한 행은 점주가 한 번 한 확인이다. 공고 하나, 매장 하나, 공고 개정 하나에 묶인다.
--   opportunity_revision  확인 당시 grants_catalog.revision. 공고가 개정되면 현재 개정 번호가 올라가
--                         이 확인은 현재 판정에 쓰이지 않는다. 행은 지워지지 않고 이력으로 남는다.
--   opportunity_version   확인 당시 공고 버전(sha256). 개정 번호와 함께 일치해야 판정에 쓰인다.
--   outcome               met(충족) | not_met(불충족) | not_applicable(해당 없음).
--   covered_axes          확인 당시 공고에서 읽지 못했던 판정 축. 공고에서 이미 읽은 축은 이 확인이
--                         바꾸지 못한다(판정 규칙이 보장한다).
--   confirmation_seq      삽입 순서. 같은 매장·공고에 확인이 여러 번이면 가장 큰 값이 현재 확인이다.
--                         시각은 같을 수 있어 순서의 기준으로 쓰지 않는다.
--
-- 쓰기 권한: owner, hq_admin 만. 직원과 감사자는 기록할 수 없다. 트리거가 역할, 멤버십 범위, 현재 개정
-- 번호를 DB 에서 한 번 더 확인한다.
-- 이 표는 추가 전용이다. 앱 역할에는 SELECT, INSERT 만 주고 UPDATE, DELETE 는 권한과 트리거 양쪽에서
-- 막는다. 정정은 새 확인을 추가하는 것으로 한다.

CREATE TABLE grant_requirement_confirmations (
  confirmation_id     uuid        PRIMARY KEY,
  confirmation_seq    bigint      GENERATED ALWAYS AS IDENTITY,
  tenant_id           uuid        NOT NULL REFERENCES tenants(id),
  store_id            uuid        NOT NULL,
  opportunity_id      uuid        NOT NULL REFERENCES grants_catalog(id),
  opportunity_revision integer    NOT NULL CHECK (opportunity_revision >= 1),
  opportunity_version text        NOT NULL CHECK (opportunity_version ~ '^[0-9a-f]{64}$'),
  outcome             text        NOT NULL CHECK (outcome IN ('met', 'not_met', 'not_applicable')),
  covered_axes        jsonb       NOT NULL CHECK (
    jsonb_typeof(covered_axes) = 'array'
    AND jsonb_array_length(covered_axes) > 0
    AND covered_axes <@ '["biz_type","region","annual_revenue_krw","employee_count"]'::jsonb
  ),
  confirmed_by        text        NOT NULL CHECK (btrim(confirmed_by) <> ''),
  confirmed_role      text        NOT NULL CHECK (confirmed_role IN ('owner', 'hq_admin')),
  confirmed_at        timestamptz NOT NULL,
  idempotency_key     text        NOT NULL CHECK (
    char_length(idempotency_key) BETWEEN 1 AND 200
    AND idempotency_key !~ '[[:cntrl:]]'
  ),
  request_hash        text        NOT NULL CHECK (request_hash ~ '^[0-9a-f]{64}$'),
  UNIQUE (confirmation_seq),
  UNIQUE (tenant_id, idempotency_key),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores (tenant_id, id)
);

CREATE INDEX grant_requirement_confirmations_lookup_idx
  ON grant_requirement_confirmations (tenant_id, store_id, opportunity_id, confirmation_seq DESC);

COMMENT ON TABLE grant_requirement_confirmations IS
  'PLAN_71 F030: 점주가 공고 원문으로 요건을 확인한 기록(추가 전용). 현재 확인은 매장·공고별 최대 confirmation_seq 이고, 현재 공고 개정과 같을 때만 판정에 쓴다.';

CREATE OR REPLACE FUNCTION app.validate_grant_requirement_confirmation_insert()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF NEW.tenant_id IS DISTINCT FROM app.current_tenant_id()
     OR NEW.confirmed_by IS DISTINCT FROM app.current_actor_id()
     OR NEW.confirmed_role IS DISTINCT FROM app.current_actor_role()
     OR app.current_actor_role() NOT IN ('owner', 'hq_admin')
     OR NOT EXISTS (
       SELECT 1 FROM tenant_memberships m
       WHERE m.tenant_id = NEW.tenant_id AND m.user_id = app.current_actor_id()
         AND m.role = app.current_actor_role() AND m.status = 'active'
         AND (m.store_id = NEW.store_id OR m.store_id IS NULL)
     )
  THEN
    RAISE EXCEPTION 'grant requirement confirmation requires an owner or hq_admin with store scope'
      USING ERRCODE = '42501';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM grants_catalog g
    WHERE g.id = NEW.opportunity_id
      AND (g.tenant_id IS NULL OR g.tenant_id = NEW.tenant_id)
      AND g.revision = NEW.opportunity_revision
  ) THEN
    RAISE EXCEPTION 'grant requirement confirmation must name the current notice revision'
      USING ERRCODE = '40001';
  END IF;
  RETURN NEW;
END
$$;

CREATE TRIGGER validate_grant_requirement_confirmation_insert
  BEFORE INSERT ON grant_requirement_confirmations
  FOR EACH ROW EXECUTE FUNCTION app.validate_grant_requirement_confirmation_insert();

CREATE OR REPLACE FUNCTION app.reject_grant_requirement_confirmation_mutation()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  RAISE EXCEPTION 'grant requirement confirmations are append-only' USING ERRCODE = '42501';
END
$$;

CREATE TRIGGER grant_requirement_confirmation_append_only
  BEFORE UPDATE OR DELETE ON grant_requirement_confirmations
  FOR EACH ROW EXECUTE FUNCTION app.reject_grant_requirement_confirmation_mutation();

ALTER TABLE grant_requirement_confirmations ENABLE ROW LEVEL SECURITY;
ALTER TABLE grant_requirement_confirmations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON grant_requirement_confirmations
  FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

GRANT SELECT, INSERT ON grant_requirement_confirmations TO app;
REVOKE UPDATE, DELETE, TRUNCATE ON grant_requirement_confirmations FROM app;
