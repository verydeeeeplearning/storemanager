-- PLAN_46 Phase 6.2: 소스 감시 축의 저장소 — "3주 멈춤"과 "공고 없음"을 가른다.
--
-- 도너는 `WatchSourcePort`·`DetectionQueuePort`·`SourceHealthPort`와 두 유스케이스
-- (`detect_changes`·`check_source_health`)를 들고 왔지만 **구동체가 없었다**
-- (`infrastructure/agents/batch/`가 `__init__.py`만). 도메인은 있고 저장소가 없었다.
--
-- ## 왜 전역인가 (tenant_id 없음)
--
-- 감시 대상이 전역이다. `grants_catalog`의 기업마당 행은 `tenant_id IS NULL`이고,
-- 한 번의 수집이 모든 테넌트를 동시에 섬긴다. 헬스를 테넌트별로 두면:
--   (1) 같은 사실이 N벌 복제되고,
--   (2) 더 나쁘게 — 테넌트 A의 성공 수집이 테넌트 B에게 보이지 않아 **모든 테넌트가
--       각자 "소스가 낡았다"고 판단한다.** 사실은 방금 갱신됐는데도.
-- 전역은 지름길이 아니라 이 데이터의 올바른 의미다.
--
-- ## 왜 app role이 읽기 전용인가
--
-- 쓰기는 플랫폼 service-role 경로만 한다 — `ingest_bizinfo_grants`가 이미 세운 규칙
-- ("전역 행 쓰기라 repo/scope는 플랫폼 service-role 경로여야 한다")과 같다.
--
-- 보안상 이게 핵심이다: 에이전트 경로가 헬스를 쓸 수 있으면 **낡은 소스를 신선하다고
-- 기록한 뒤 "해당 공고 없음"을 자신 있게 단정할 수 있다.** 그 한 줄이 MON-03 지시문의
-- "결과가 비어도 '없다'고 단정하지 마십시오"를 통째로 무너뜨린다. 쓰기 권한을 주지
-- 않으면 그 경로가 물리적으로 닫힌다.

CREATE TABLE watch_source_health (
  source_id       text PRIMARY KEY,
  last_success_at timestamptz NOT NULL,
  updated_at      timestamptz NOT NULL DEFAULT now(),
  CHECK (btrim(source_id) <> '')
);

COMMENT ON TABLE watch_source_health IS
  'PLAN_46 6.2: 소스별 마지막 성공 수집 시각(전역). SLO 위반 판정과 "멈춤 vs 없음" 구별의 근거.';

-- 감지 큐: Watcher가 신규 항목만 쌓는다. 전문은 담지 않는다(식별자+마감).
-- (source_id, item_id) PK가 재적재 멱등을 보장한다 — 같은 공고를 두 번 쌓지 않는다.
CREATE TABLE watch_detection_queue (
  source_id   text NOT NULL,
  item_id     text NOT NULL,
  deadline    date,
  promote     boolean NOT NULL,
  detected_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (source_id, item_id),
  CHECK (btrim(item_id) <> '')
);

COMMENT ON TABLE watch_detection_queue IS
  'PLAN_46 6.2: 감지된 신규 공고(전역). 온라인 판정이 나중에 집어간다 — Watcher는 LLM을 부르지 않는다.';

-- 마감 임박분을 먼저 집어가는 조회를 위한 인덱스.
CREATE INDEX watch_detection_queue_promote_idx
  ON watch_detection_queue (source_id, promote, deadline);

ALTER TABLE watch_source_health ENABLE ROW LEVEL SECURITY;
ALTER TABLE watch_source_health FORCE ROW LEVEL SECURITY;
ALTER TABLE watch_detection_queue ENABLE ROW LEVEL SECURITY;
ALTER TABLE watch_detection_queue FORCE ROW LEVEL SECURITY;

-- 전역 읽기 전용: 모든 테넌트가 같은 헬스를 본다. 쓰기 정책은 **의도적으로 없다**.
CREATE POLICY global_read ON watch_source_health FOR SELECT TO app USING (true);
CREATE POLICY global_read ON watch_detection_queue FOR SELECT TO app USING (true);

-- GRANT도 SELECT만 — 정책과 권한 양쪽에서 막는다(belt and suspenders).
GRANT SELECT ON watch_source_health TO app;
GRANT SELECT ON watch_detection_queue TO app;
