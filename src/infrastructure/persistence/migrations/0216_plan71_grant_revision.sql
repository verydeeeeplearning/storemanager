-- PLAN_71 P71-F030 후보 2 (과제 1): 공고 개정(같은 external_id, 바뀐 내용)을 반영한다.
--
-- 문제: 수집(ingest_grants)과 변경 감지(detect_changes)가 이미 아는 external_id 를 건너뛰었고,
-- grants_catalog.external_id 에는 전역 UNIQUE 제약이 있다(0005). 그래서 같은 공고의 마감일이 바뀐 채
-- 다시 수집돼도 카탈로그 행, 공고 버전(_version), 감지 큐가 모두 그대로였다.
--
-- 결정: 행 id 를 고정한 제자리 개정과 추가 전용 이력 표.
--   - grants_catalog 의 한 external_id 는 계속 한 행이다. UNIQUE 제약을 바꾸지 않는다. 읽는 모든 곳(목록,
--     상세, 자격 판정, 마감 알림 점검, dossier)이 행 id 로 현재 내용을 읽으므로 읽는 쪽 변경이 없고,
--     내용이 바뀌면 공고 버전(_version)이 달라져 열린 dossier 가 source_changed 로 드러난다.
--   - 개정 직전의 행 전체를 grants_catalog_revisions 에 jsonb 로 남긴다. 옛 내용은 지워지지 않는다.
--   - 새 version 행을 만들고 옛 행에 표시하는 방식은 쓰지 않았다. 그 방식은 모든 읽기에 '현재 행만'
--     조건이 필요하고, 하나라도 빠지면 옛 마감일이 조용히 현재 값으로 보인다.
--
-- 계약:
--   grants_catalog.revision     현재 내용의 개정 번호. 처음 적재한 내용은 1, 개정할 때마다 1씩 오른다.
--                               개정 쓰기는 이 번호를 기대값으로 비교(CAS)해 경쟁 갱신을 막는다.
--   grants_catalog.revised_at   마지막 개정 시각. 한 번도 개정되지 않았으면 NULL.
--   grants_catalog_revisions    개정 직전 행의 스냅숏. (catalog_id, revision) 이 키이고 revision 은
--                               스냅숏에 담긴 내용의 개정 번호다. 쓰기는 플랫폼 service-role 경로만 한다.
--   watch_detection_queue       같은 항목의 개정을 별도 이벤트로 쌓도록 순번(sequence), 이벤트 종류
--                               (change_kind), 내용 지문(content_fingerprint)을 더하고 키를
--                               (source_id, item_id, sequence) 로 넓힌다. 기존 행은 sequence 0,
--                               change_kind 'new', 지문 '' 이다. 지문을 몰랐던 기존 행은 개정으로
--                               오인하지 않고 다음 감지가 'baseline' 이벤트로 지문만 기록한다.
--
-- 기존 행은 모두 보존한다. grants_catalog 의 기존 행은 revision 1, revised_at NULL 로 시작한다.

ALTER TABLE grants_catalog
  ADD COLUMN IF NOT EXISTS revision   integer     NOT NULL DEFAULT 1,
  ADD COLUMN IF NOT EXISTS revised_at timestamptz;

ALTER TABLE grants_catalog
  ADD CONSTRAINT grants_catalog_revision_positive CHECK (revision >= 1);

CREATE TABLE grants_catalog_revisions (
  id             uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
  catalog_id     uuid        NOT NULL REFERENCES grants_catalog (id) ON DELETE CASCADE,
  external_id    text        NOT NULL,
  revision       integer     NOT NULL CHECK (revision >= 1),
  snapshot       jsonb       NOT NULL CHECK (jsonb_typeof(snapshot) = 'object'),
  changed_fields jsonb       NOT NULL CHECK (jsonb_typeof(changed_fields) = 'array'),
  superseded_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (catalog_id, revision)
);

COMMENT ON TABLE grants_catalog_revisions IS
  'PLAN_71 F030: 공고 개정 직전의 카탈로그 행 스냅숏(전역, 추가 전용). 현재 내용은 grants_catalog 가 말한다.';

ALTER TABLE grants_catalog_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE grants_catalog_revisions FORCE ROW LEVEL SECURITY;

-- 전역 공고의 이력이라 모든 테넌트가 같은 이력을 읽을 수 있다. 쓰기 정책과 권한은 의도적으로 없다.
CREATE POLICY global_read ON grants_catalog_revisions FOR SELECT TO app USING (true);
GRANT SELECT ON grants_catalog_revisions TO app;

ALTER TABLE watch_detection_queue
  ADD COLUMN IF NOT EXISTS sequence            integer NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS change_kind         text    NOT NULL DEFAULT 'new',
  ADD COLUMN IF NOT EXISTS content_fingerprint text    NOT NULL DEFAULT '';

ALTER TABLE watch_detection_queue
  ADD CONSTRAINT watch_detection_queue_sequence_valid CHECK (sequence >= 0),
  ADD CONSTRAINT watch_detection_queue_change_kind_known
    CHECK (change_kind IN ('new', 'revised', 'baseline'));

ALTER TABLE watch_detection_queue DROP CONSTRAINT watch_detection_queue_pkey;
ALTER TABLE watch_detection_queue ADD PRIMARY KEY (source_id, item_id, sequence);
