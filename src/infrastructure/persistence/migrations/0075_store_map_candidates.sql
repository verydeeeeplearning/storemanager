-- PLAN_49 M2 · `31` §2.2 · `23` §2.3.2 — 지도 후보 보관.
--
-- `0074` 는 **확정된** 좌표(`stores.map_place_ref`)만 담았다. 그런데 `31` §2 의 흐름은
-- 확정 이전에 **후보 목록**을 거친다: 자동 검색 → `MATCH_SUGGESTED` 로 후보 제시 →
-- 사용자 확인. 후보를 저장하지 않으면 확인 화면을 열 때마다 지도 API 를 다시 부르게 되고,
-- 그러면 **사용자가 본 목록과 고르는 목록이 달라질 수 있다** — 고른 것이 사라지는 화면이다.
--
-- 🔒 **후보는 제시일 뿐 확정이 아니다** (`24` §4 ADR-05 · [D3]).
--    이 테이블에 행이 있다고 매장이 확정된 것이 아니다. 확정은 `stores.map_place_ref` +
--    `map_state='MATCH_CONFIRMED'` 이고, 그 전이는 **사용자 액션으로만** 일어난다.
--
-- 🔒 **차단하는 UNIQUE 를 만들지 않는다.** 아래 UNIQUE 는 *한 매장의 후보 목록 안에서*
--    같은 장소가 두 번 뜨는 것을 접는 것뿐이다 — 매장의 동일성이나 사람의 동일성을
--    판정하지 않는다(`test/harness/test_no_blocking_uniqueness.py` 가 금지하는 축은
--    `canonical_key`·`address_normalized`·`phone_hash` 다).

CREATE TABLE store_map_candidates (
  id           uuid PRIMARY KEY,
  tenant_id    uuid NOT NULL REFERENCES tenants,
  store_id     uuid NOT NULL,
  place_ref    text NOT NULL,
  name         text NOT NULL,
  address      text NULL,
  latitude     double precision NULL,
  longitude    double precision NULL,
  -- 어떤 검색이 이 후보를 만들었나. `31` §2.2 의 "주소검색 우선 → 부족 시 상호검색" 과
  -- 사용자 직접 검색(`map-search`)을 구분한다 — 판단 근거를 화면에 보여줘야 한다.
  origin       text NOT NULL,
  position     integer NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id) ON DELETE CASCADE,
  UNIQUE (tenant_id, store_id, place_ref),
  CHECK (origin IN ('AUTO_ADDRESS','AUTO_NAME','USER_SEARCH')),
  CHECK (position >= 0)
);

COMMENT ON TABLE store_map_candidates IS
  'PLAN_49 M2: 지도 후보. 제시이지 확정이 아니다 — 확정은 stores.map_place_ref + MATCH_CONFIRMED.';
COMMENT ON COLUMN store_map_candidates.origin IS
  '판단 근거 표시용. 자동 주소검색 / 자동 상호검색 / 사용자 직접 검색(31 §2.2 D8 분기).';

CREATE INDEX ix_store_map_candidates_store ON store_map_candidates (tenant_id, store_id, position);

ALTER TABLE store_map_candidates ENABLE ROW LEVEL SECURITY;
ALTER TABLE store_map_candidates FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON store_map_candidates
  FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

-- 후보 적재·조회는 온보딩 표면(app 롤)이 한다. 🔒 확정(`stores` UPDATE)은 별개 경로이고
--    그 권한은 `0074` 가 이미 정해 뒀다 — 여기서 넓히지 않는다.
GRANT SELECT, INSERT, DELETE ON store_map_candidates TO app;
