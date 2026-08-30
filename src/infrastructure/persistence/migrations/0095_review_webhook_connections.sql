-- GRO-01 외부 리뷰 플랫폼 웹훅 인입 — 연결과 멱등 (진단 A13 · PLAN_60 P6.3).
--
-- 🔴 계약(`ingest_review_webhook`)·라우터(`create_review_webhook_router`)·시험은 있었고
--    **어댑터와 이 두 표만 없었다.** 그래서 `main.py` 가 `service=None` 으로 조립하고
--    라우트가 503 으로 fail-close 했다 — 조립은 성립하고 인입만 닫혀 있었다.
--
-- ⚠️ 그 공백을 등재하던 `test/harness/test_review_webhook_gap.py` 는 차단 사유를
--    *"이 기계에 테스트 Postgres 가 없다"* 로 적어 두었는데, 그것은 이제 사실이 아니다
--    (같은 세션에서 실 PG 통합테스트를 계속 돌리고 있다 —
--    [[missing-dependency-is-not-a-blocker]]).

-- 한 매장 × 한 플랫폼의 인입 연결. **스코프의 정본**이다.
--
-- 🔒 `store_id` 를 웹훅 **본문에서 읽지 않는다.** URL 이 연결을 가리키고 연결이 매장을
--    말한다. 본문으로 매장을 정하면 서명 하나로 남의 매장에 리뷰를 심을 수 있다.
CREATE TABLE review_connections (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  platform text NOT NULL,
  -- 🔒 원문 시크릿 금지 — `pos_connections.credential_ref` 와 같은 규칙이다. 이 값은
  --    **참조**이고 실제 키는 시크릿 저장소가 소유한다.
  webhook_secret_ref text NOT NULL CHECK (webhook_secret_ref LIKE 'cred://%'),
  -- ⚠️ 기본값이 **거짓**이다. 연결을 만들었다는 사실이 동의를 뜻하지 않는다 —
  --    `ingest_review_webhook` 이 `ConsentRequired` 로 막는 바로 그 값이다.
  consent_granted boolean NOT NULL DEFAULT false,
  status text NOT NULL DEFAULT 'active',
  connected_at timestamptz NOT NULL DEFAULT now(),
  -- 🔒 복합 FK — 테넌트를 **함께** 잡는다. `store_id` 만 걸면 다른 테넌트의 매장을
  --    가리키는 연결이 만들어질 수 있다.
  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id),
  -- 아래 이벤트 표가 이것을 복합 FK 로 참조한다.
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, store_id, platform)
);

-- 한 번의 인입. `event_id` 가 멱등 키다.
--
-- 🔒 **원문 본문을 넣지 않는다** — `payload_ref` 는 참조다. POS 인입이 세운 규칙 그대로.
CREATE TABLE review_webhook_events (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  connection_id uuid NOT NULL,
  store_id uuid NOT NULL,
  platform text NOT NULL,
  event_id text NOT NULL,
  payload_ref text NOT NULL,
  review_count int NOT NULL CHECK (review_count > 0),
  received_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, connection_id) REFERENCES review_connections(tenant_id, id),
  -- 🥇 **플랫폼별로 유일하다** — `(tenant_id, event_id)` 가 아니다.
  --
  --    등재 센서의 체크리스트는 `(tenant_id, event_id)` 를 적어 두었지만, 이 레포에
  --    이미 있는 서명 인입(`pos_webhook_events`)은 `(tenant_id, provider,
  --    provider_event_id)` 로 **공급자별**로 잡는다. 외부 id 공간은 플랫폼마다 다르므로
  --    테넌트 전역 유일을 요구하면 **네이버의 `12345` 가 구글의 `12345` 를 막는다** —
  --    그 거부는 200 `duplicate` 로 나가서 조용하다(플랫폼은 성공으로 읽고 재전송하지
  --    않는다). 좁히는 쪽이 안전해 보이지만 여기서는 좁힘이 **손실**이다.
  UNIQUE (tenant_id, platform, event_id)
);

CREATE INDEX review_webhook_events_connection_idx
  ON review_webhook_events (tenant_id, connection_id, received_at DESC);

-- RLS. 🔒 `FORCE` 까지 켠다 — 테이블 소유자도 정책을 우회하지 못한다.
DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['review_connections','review_webhook_events']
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

COMMENT ON COLUMN review_connections.webhook_secret_ref IS
  'HMAC 시크릿 **참조**(cred://). 원문 키를 여기 넣지 않는다.';
COMMENT ON COLUMN review_connections.consent_granted IS
  '플랫폼 연동 동의. 기본 거짓 — 연결 생성이 동의를 뜻하지 않는다.';
COMMENT ON TABLE review_webhook_events IS
  '리뷰 웹훅 멱등 원장. 같은 (tenant, platform, event_id) 재전송은 200 duplicate.';
