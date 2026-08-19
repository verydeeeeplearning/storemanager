-- 업로드 **흐름**을 세는 append-only 카운터 (PLAN_32 §3 step1 — per-tenant rate limit).
--
-- 🔴 **왜 잡 테이블로 못 세는가**: `okf_ingest_jobs` 는 파기가 **행을 지운다**
--    (`finish_purge`). 그래서 거기서 세면 *"올렸다 지웠다"* 를 반복하는 남용이 정확히
--    안 세진다 — 막으려던 것이 카운터에서 사라진다. 보유량 상한(`knowledge_quota`)이
--    **재고**를 보는 것과 달리 rate limit 은 **흐름**이라 출처가 달라야 한다.
--
-- 🔒 **문서 신원을 남기지 않는다.** `doc_id`·`content_hash`·`storage_key` 어느 것도 없다 —
--    파기된 문서의 흔적이 카운터에 남으면 파기의 의미가 깎인다. 여기 있는 것은
--    *"이 테넌트가 언제 한 건 올렸다"* 뿐이고, 그것이 rate limit 에 필요한 전부다.
--    `uploader_actor_id` 는 계획서 §3 이 요구하는 감사 항목이라 남기되(누가 남용했는가),
--    무엇을 올렸는지는 남기지 않는다.

CREATE TABLE okf_upload_events (
  id                bigserial PRIMARY KEY,
  tenant_id         uuid NOT NULL REFERENCES tenants(id),
  uploader_actor_id text NOT NULL DEFAULT '',
  created_at        timestamptz NOT NULL DEFAULT now()
);

-- rate limit 질의는 항상 (tenant, 최근 창) 이다.
CREATE INDEX okf_upload_events_window_idx ON okf_upload_events (tenant_id, created_at DESC);

ALTER TABLE okf_upload_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE okf_upload_events FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON okf_upload_events
  FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id', true)::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid);

-- 🔒 **DELETE 를 주지 않는다.** 지울 수 있으면 남용자가 자기 카운터를 비울 수 있고,
--    그러면 rate limit 이 아니라 명예 제도다. UPDATE 도 같은 이유로 없다.
GRANT SELECT, INSERT ON okf_upload_events TO app;
GRANT USAGE, SELECT ON SEQUENCE okf_upload_events_id_seq TO app;

COMMENT ON TABLE okf_upload_events IS
  '업로드 흐름 카운터(append-only). rate limit 전용이며 문서 신원을 담지 않는다 — '
  '파기된 문서의 흔적이 남지 않게 하려는 의도다. 보유량 상한은 okf_ingest_jobs 가 본다.';
