-- PLAN_45 Phase 5: 도너 에이전트의 durable 저장소를 테넌시 계약 안으로 들인다.
--
-- 도너는 LangGraph `BaseStore`에 관측·원장·프로필·감사·검색캐시를 담는다. 도너의
-- Postgres 구현(`persistence/postgres.py`)은 착지시키지 않았다 — 도너 전 트리에
-- `tenant_id`가 없어 격리가 `store_id` 앱 레벨 namespace뿐이기 때문이다(PLAN_45 §2.6).
--
-- 그 결과 `build_container()`가 `InMemoryStore()`로 떨어져 있었다(실측 2026-08-15):
-- 매 tick 저장소가 비고 원장이 증발한다. MON-03 지시의 "이미 처분한 건인지 확인해
-- 중복 알림을 내지 마십시오"가 **구조적으로 성립할 수 없는** 상태였다.
--
-- 여기서 격리는 namespace 문자열 위생이 아니라 **RLS**가 강제한다. 도너 namespace
-- `('shared',)`는 매장 무관 공용이지만 **테넌트 무관은 아니다** — 그 구분을 앱 코드에
-- 맡기면 한 번의 실수로 크로스테넌트 유출이 된다. tenant_id를 PK와 정책에 넣어
-- DB가 마지막 방어선이 되게 한다.

CREATE TABLE agent_store (
  tenant_id uuid NOT NULL REFERENCES tenants,
  namespace text[] NOT NULL,
  key text NOT NULL,
  value jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, namespace, key),
  -- 빈 namespace는 prefix 검색의 의미를 무너뜨린다(모든 것이 매치).
  CHECK (cardinality(namespace) BETWEEN 1 AND 8),
  CHECK (array_position(namespace, NULL) IS NULL),
  CHECK (btrim(key) <> '' AND length(key) <= 400),
  CHECK (jsonb_typeof(value) = 'object')
);

-- prefix 검색은 tenant 안에서만 일어난다 — 선두 컬럼이 tenant_id인 것이 중요하다.
CREATE INDEX agent_store_namespace_idx ON agent_store (tenant_id, namespace);

ALTER TABLE agent_store ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_store FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON agent_store FOR ALL TO app
  USING (tenant_id = app.current_tenant_id())
  WITH CHECK (tenant_id = app.current_tenant_id());

GRANT SELECT, INSERT, UPDATE, DELETE ON agent_store TO app;
