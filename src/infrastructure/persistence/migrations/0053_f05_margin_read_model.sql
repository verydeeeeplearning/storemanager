-- PLAN_40 F05-P1: versioned provenance for the existing MON-02 read model.
-- The calculation remains sales units * configured price minus direct ingredient cost.

ALTER TABLE menu_costs
  ADD COLUMN store_id uuid NULL,
  ADD COLUMN basis_kind text NOT NULL DEFAULT 'menu_cost',
  ADD COLUMN source text NOT NULL DEFAULT 'user_input',
  ADD COLUMN source_ref text NULL,
  ADD COLUMN effective_from date NOT NULL
    DEFAULT (timezone('Asia/Seoul', now())::date),
  ADD COLUMN created_at timestamptz NOT NULL DEFAULT now();

ALTER TABLE menu_costs
  ADD CONSTRAINT menu_costs_store_fk
    FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  ADD CONSTRAINT menu_costs_basis_kind_check
    CHECK (basis_kind IN ('recipe', 'menu_cost')),
  ADD CONSTRAINT menu_costs_non_fixture_source_check
    CHECK (length(btrim(source)) > 0 AND lower(btrim(source)) <> 'fixture');

CREATE INDEX menu_costs_effective_lookup_idx
  ON menu_costs (tenant_id, store_id, menu_id, effective_from DESC, created_at DESC);

ALTER TABLE sales
  ADD COLUMN ingested_at timestamptz NOT NULL DEFAULT now();

CREATE INDEX sales_margin_lookup_idx
  ON sales (tenant_id, store_id, business_date, menu_id);
