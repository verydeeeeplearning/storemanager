-- P71-F049 L2: 점주가 화면에서 공급자 연결을 추가, 수정, 해제하는 경로를 위한 연결 표 확장.
--
-- 이 파일 전까지 두 연결 표의 행은 시험 시드와 운영자 DB 작업으로만 생겼다. 제품 경로가 만드는
-- 행은 '연결 대기'(자격 미확인)이므로 자격 참조가 비어 있다. 그래서 자격 참조 열의 NOT NULL을
-- 풀고, 대신 '확인됨(active)이면 자격 참조가 있어야 한다'를 제약으로 둔다. 수신 경로는
-- `status = 'active'` 일 때만 받으므로, 어떤 쓰기 경로로도 자격 없는 행이 수신 상태가 될 수 없다.
--
-- 상태 어휘: pending(연결 대기), active(확인됨), error(오류), revoked(해제됨).
-- 이력은 새 표 없이 audit_log 에 남긴다(action 'connection.*', target '<종류>:<연결 id>').
--
-- 기존 마이그레이션은 수정하지 않는다. 기존 행이 새 제약을 어기면 이 마이그레이션이 크게
-- 실패한다(운영자가 어긴 행을 확인해야 한다). 어긴 행을 조용히 고치지 않는다.

SET LOCAL lock_timeout = '5s';

-- pos_connections --------------------------------------------------------------------------
ALTER TABLE pos_connections
  ALTER COLUMN merchant_ref DROP NOT NULL,
  ALTER COLUMN credential_ref DROP NOT NULL,
  -- 기존 행은 NULL 이다. 읽는 쪽이 connected_at 으로 대신한다(과거 시각을 지어내지 않는다).
  ADD COLUMN status_changed_at timestamptz NULL,
  ADD COLUMN revoked_at timestamptz NULL,
  ADD COLUMN status_reason text NULL;

ALTER TABLE pos_connections
  ADD CONSTRAINT pos_connections_status_check
    CHECK (status IN ('pending', 'active', 'error', 'revoked')),
  ADD CONSTRAINT pos_connections_active_needs_refs
    CHECK (status <> 'active' OR (credential_ref IS NOT NULL AND merchant_ref IS NOT NULL)),
  ADD CONSTRAINT pos_connections_revoked_at_check
    CHECK (revoked_at IS NULL OR status = 'revoked'),
  ADD CONSTRAINT pos_connections_status_reason_check
    CHECK (status_reason IS NULL OR status_reason ~ '^[a-z][a-z0-9_]{0,63}$');

COMMENT ON COLUMN pos_connections.status IS
  'pending 연결 대기(자격 미확인) | active 확인됨(수신) | error 오류 | revoked 해제됨. active 만 수신한다.';
COMMENT ON COLUMN pos_connections.credential_ref IS
  '자격 참조(cred://). 값이 아니다. 연결 대기 행은 비어 있고 active 는 필수다.';
COMMENT ON COLUMN pos_connections.revoked_at IS
  '점주가 해제한 시각. 해제 행에만 있고 재연결하면 비운다. 이력은 audit_log 에 남는다.';
COMMENT ON COLUMN pos_connections.status_reason IS
  '오류 이유 코드(소문자 코드). 자유 문장이나 공급자 응답 원문을 넣지 않는다.';

-- review_connections ----------------------------------------------------------------------
ALTER TABLE review_connections
  ALTER COLUMN webhook_secret_ref DROP NOT NULL,
  -- 공급자가 발급한 계정이나 위치 번호. 비밀이 아니다.
  ADD COLUMN account_ref text NULL,
  ADD COLUMN status_changed_at timestamptz NULL,
  ADD COLUMN revoked_at timestamptz NULL,
  ADD COLUMN status_reason text NULL;

ALTER TABLE review_connections
  ADD CONSTRAINT review_connections_status_check
    CHECK (status IN ('pending', 'active', 'error', 'revoked')),
  ADD CONSTRAINT review_connections_active_needs_secret
    CHECK (status <> 'active' OR webhook_secret_ref IS NOT NULL),
  ADD CONSTRAINT review_connections_revoked_at_check
    CHECK (revoked_at IS NULL OR status = 'revoked'),
  ADD CONSTRAINT review_connections_status_reason_check
    CHECK (status_reason IS NULL OR status_reason ~ '^[a-z][a-z0-9_]{0,63}$');

COMMENT ON COLUMN review_connections.status IS
  'pending 연결 대기(자격 미확인) | active 확인됨(수신) | error 오류 | revoked 해제됨. active 만 수신한다.';
COMMENT ON COLUMN review_connections.webhook_secret_ref IS
  'HMAC 시크릿 참조(cred://). 값이 아니다. 연결 대기 행은 비어 있고 active 는 필수다.';
COMMENT ON COLUMN review_connections.account_ref IS
  '공급자가 발급한 계정이나 위치 번호. 비밀이 아니다. 해제되지 않은 연결끼리 테넌트 안에서 겹치지 않는다.';
COMMENT ON COLUMN review_connections.revoked_at IS
  '점주가 해제한 시각. 해제 행에만 있고 재연결하면 비운다. 이력은 audit_log 에 남는다.';
