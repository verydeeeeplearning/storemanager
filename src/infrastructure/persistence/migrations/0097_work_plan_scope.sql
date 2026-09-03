-- PLAN_61 Phase 1: 선언의 층위를 연다 (브랜드 = store_id IS NULL).
--
-- 이 DDL 은 Phase 0.1 에서 트랜잭션 탐침으로 먼저 검증했다
-- (test/integration/test_work_plan_scope_migration_pg.py). 세 가지가 계약이다:
--
--   ① 참조가 **둘**이다 — operation_template_items 와 operation_sessions. 둘 다 먼저 뗀다.
--   ② 제약 이름은 Postgres 가 63자에서 자른다. 명명 규칙에서 유도하면 전부 틀린다.
--   ③ **문을 나눈다.** 한 ALTER TABLE 안에서 PK 드롭과 DROP NOT NULL 을 함께 쓰면
--      `column "store_id" is in a primary key` 로 죽는다 — 문 전체를 평가할 때 PK 가 살아 있다.
--
-- store_id 는 FK 에는 남는다: 복합 FK 는 MATCH SIMPLE 이라 한 컬럼이 NULL 이면 검사를
-- 건너뛴다(automation_registry:8,21 의 선례와 같다).
--
-- RLS 는 건드리지 않는다. 술어가 tenant_id 만 보므로 nullable 이 범위를 넓히지 않는다 —
-- test/security/test_work_plan_isolation.py 가 그것을 침투로 확인한다.

-- ① 참조하는 FK 를 먼저 뗀다.
ALTER TABLE operation_sessions
  DROP CONSTRAINT operation_sessions_tenant_id_store_id_template_id_template_fkey;
ALTER TABLE operation_template_items
  DROP CONSTRAINT operation_template_items_tenant_id_store_id_template_id_te_fkey;

-- ② 제약을 뗀다.
ALTER TABLE operation_templates
  DROP CONSTRAINT operation_templates_pkey,
  DROP CONSTRAINT operation_templates_tenant_id_store_id_operation_kind_versi_key,
  DROP CONSTRAINT operation_templates_tenant_id_store_id_template_id_version__key;

-- ③ 그다음에야 NOT NULL 을 풀 수 있다.
ALTER TABLE operation_templates ALTER COLUMN store_id DROP NOT NULL;

-- ④ 새 키. store_id 가 빠진다.
ALTER TABLE operation_templates
  ADD PRIMARY KEY (tenant_id, template_id, version),
  ADD UNIQUE (tenant_id, template_id, version, content_sha256);

-- ⑤ 층위별 유일성. NULL != NULL 이라 한 인덱스로는 안 된다.
CREATE UNIQUE INDEX operation_templates_brand_kind_version_uq
  ON operation_templates (tenant_id, operation_kind, version)
  WHERE store_id IS NULL;
CREATE UNIQUE INDEX operation_templates_store_kind_version_uq
  ON operation_templates (tenant_id, store_id, operation_kind, version)
  WHERE store_id IS NOT NULL;

-- ⑥ items 도 같은 순서를 지킨다.
ALTER TABLE operation_template_items DROP CONSTRAINT operation_template_items_pkey;
ALTER TABLE operation_template_items ALTER COLUMN store_id DROP NOT NULL;
ALTER TABLE operation_template_items
  ADD PRIMARY KEY (tenant_id, template_id, template_version, item_id),
  ADD FOREIGN KEY (tenant_id, template_id, template_version)
    REFERENCES operation_templates(tenant_id, template_id, version);

-- ⑦ 세션의 **템플릿 참조**에서 store_id 를 뺀다.
--    세션 **자신의** store_id 컬럼은 그대로다 — 세션은 언제나 한 매장의 것이다.
ALTER TABLE operation_sessions
  ADD FOREIGN KEY (tenant_id, template_id, template_version, template_sha256)
    REFERENCES operation_templates(tenant_id, template_id, version, content_sha256);
