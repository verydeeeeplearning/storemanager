-- 매장 등록 이력 (PLAN_54 C4 Phase 7).
--
-- 🔴 무엇이 없었나 (실측 2026-08-23)
--
--   · `stores` 에 **시각 컬럼이 하나도 없다** — `map_search_attempted_at` 뿐이다.
--     "언제 등록했나" · "언제 지도가 확정됐나" · "언제 열렸나" 를 답할 수 없었다.
--   · `audit_log` 는 있으나 **0행**이고 writer 가 `tool_quota`·`run_factory` 둘뿐이다
--     (에이전트 런타임 소유). 등록 경로는 아무것도 쓰지 않았다.
--
-- 즉 상태 기계는 정확히 돌지만 **지나온 자리를 남기지 않았다.** 점주가 *"내 매장이 왜
-- 아직 안 열렸나"* 라고 물으면 현재 상태 한 글자 말고 보여 줄 것이 없다.
--
-- 🔒 **append-only 다.** `app` 롤에 UPDATE·DELETE 를 주지 않는다 — 고쳐 쓸 수 있는 이력은
--    이력이 아니다. 다른 `*_events` 표들이 전부 갱신 권한을 갖고 있는 것과 의도적으로
--    다르며, 그 이유는 이 표의 유일한 용도가 **지나온 자리의 증거**이기 때문이다.

CREATE TABLE store_onboarding_events (
  event_id    uuid PRIMARY KEY,
  tenant_id   uuid NOT NULL REFERENCES tenants(id),
  store_id    uuid NOT NULL,
  -- 매장에는 상태 기계가 **둘**이다(`map_state` · `onboarding_state`). 어느 쪽 사건인지
  -- 적지 않으면 "PENDING → CONFIRMED" 가 무엇의 전이인지 알 수 없다.
  event_type  text NOT NULL CHECK (event_type IN ('registration', 'map')),
  -- 최초 등록에는 이전 상태가 없다. 그 없음을 빈 문자열로 위장하지 않는다.
  from_state  text NULL CHECK (from_state IS NULL OR btrim(from_state) <> ''),
  to_state    text NOT NULL CHECK (btrim(to_state) <> ''),
  actor_id    text NOT NULL CHECK (btrim(actor_id) <> ''),
  occurred_at timestamptz NOT NULL DEFAULT now(),
  -- 🔒 **`ON DELETE CASCADE`** — `store_map_candidates` 와 같은 선례다. 매장 행이 사라지면
  -- 그 여정에는 주체가 없다. 이것이 없으면 매장을 지우는 것이 FK 로 **막히는데**,
  -- production 에는 매장 삭제 경로가 아예 없고(`DELETE FROM stores` 는 스크립트 둘뿐)
  -- 막히는 쪽은 테스트 정리뿐이다 — live E2E 리셋이 실제로 죽었다(2026-08-23 실측).
  -- ⚠️ append-only 와 충돌하지 않는다: 그것은 *걸음을 고쳐 쓰지 못한다*는 뜻이고,
  --    이것은 *주체가 사라지면 함께 사라진다*는 뜻이다.
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id) ON DELETE CASCADE
);

CREATE INDEX store_onboarding_events_store_idx
  ON store_onboarding_events (tenant_id, store_id, occurred_at);

ALTER TABLE store_onboarding_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE store_onboarding_events FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON store_onboarding_events
  FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

-- 🔒 UPDATE·DELETE 없음 — 위 append-only 주석 참조.
GRANT SELECT, INSERT ON store_onboarding_events TO app;
