-- PLAN_65 Phase 3 — 샌드박스 제어 서비스의 요청 원장.
--
-- 🔴 **왜 지금 생기나**: Phase 2 가 만든 원장은 `InMemorySandboxControlLedger` 라
--    인스턴스가 둘이면 원장도 둘이다. 그러면 재시도가 다른 인스턴스에 닿는 순간 멱등성이
--    사라지고 **같은 요청이 두 번 실행된다.** 그 상태는 화면에서 정상과 구별되지 않는다.
--
-- ── 이 표가 다른 테넌트 표와 다른 점 셋 ────────────────────────────────────────
--
-- ① 🔒 **`REFERENCES tenants` 를 걸지 않는다.** 이 레포의 테넌트 표는 모두 `tenants` 를
--    참조하는데, 여기는 일부러 참조하지 않는다. 제어 서비스는 **신뢰 경계가 다른 서비스**다
--    — 신뢰할 수 없는 코드를 실행하는 쪽이다. 그쪽이 제품 표를 읽을 수 있으면 그 서비스가
--    뚫렸을 때 제품 데이터가 함께 열린다. 참조를 걸면 그 표에 대한 읽기 권한이 필요해진다.
--
-- ② 🔒 **`tenant_id` 가 `uuid` 가 아니라 `text` 다.** 제어 평면의 식별자 계약은
--    `src/infrastructure/sandbox/refs.py` 의 `OPAQUE_ID` 이고 uuid 가 아니다. 운영에서
--    오는 값이 uuid 모양이더라도, 이 표가 그것을 **가정하면** 계약이 두 곳에서 갈린다.
--    또한 `uuid` 로 두면 RLS 조건이 캐스팅을 하게 되고, 캐스팅 실패는 0행이 아니라
--    **오류**라서 fail-closed 가 아니라 fail-loud 가 된다.
--
-- ③ 🔒 **`app` 역할에 아무 권한도 주지 않는다.** 전용 역할 `sandbox_control` 하나만
--    이 표를 만진다. `0002_rls.sql` 의 `GRANT ... ON ALL TABLES IN SCHEMA public TO app`
--    은 **그 시점의 표에만** 걸리므로(`0092` 주석) 새 표는 기본적으로 `app` 에게 닫혀
--    있다. 그 기본값을 그대로 둔다.
--
-- ⚠️ 아래 평문 비밀번호는 `0002_rls.sql` 의 `app` 역할과 같은 이유로 **로컬·CI 부트스트랩
--    전용**이다. 운영에서는 `app` 과 **같은 방식**으로 접속한다 - 운영자가
--    `ALTER ROLE sandbox_control PASSWORD ...` 로 실제 비밀번호를 걸고, 그 DSN 을
--    Secret Manager `sandbox-control-dsn` 에 넣으면 제어 서비스가
--    `SANDBOX_CONTROL_DATABASE_URL` 로 읽는다(PLAN_65 Phase 4).
--
-- 🔴 **Cloud SQL IAM 인증이 아니다.** 이 레포에는 IAM 사용자에게 GRANT 를 거는 단계가
--    어디에도 없고(`bootstrap_storeos_runtime.py` 에 그런 코드가 없다), `api`·`worker` 도
--    실제로는 비밀번호 DSN(`storeos-app-dsn`)으로 붙는다. IAM 사용자는 만들어져 있지만
--    권한이 없다. 그 사실을 모른 채 IAM 을 쓴다고 적으면, 접속이 안 되는 원인을
--    비밀번호가 아니라 IAM 설정에서 찾게 된다.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sandbox_control') THEN
    CREATE ROLE sandbox_control LOGIN PASSWORD 'sandbox_control'
      NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
  END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO sandbox_control;

CREATE TABLE sandbox_control_requests (
  -- 🔒 식별자 셋은 `OPAQUE_ID` 와 같은 문자 집합이다. 정규식에 반복 횟수를 쓰지 않는 이유는
  --    Postgres 가 255 를 넘는 반복 횟수를 거부하기 때문이다 — 길이는 함수로 잰다.
  tenant_id text NOT NULL
    CHECK (char_length(tenant_id) BETWEEN 1 AND 256)
    CHECK (tenant_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]*$'),
  request_id text NOT NULL
    CHECK (char_length(request_id) BETWEEN 1 AND 256)
    CHECK (request_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]*$'),
  run_id text NOT NULL
    CHECK (char_length(run_id) BETWEEN 1 AND 256)
    CHECK (run_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]*$'),
  workspace_id text NOT NULL
    CHECK (char_length(workspace_id) BETWEEN 1 AND 256)
    CHECK (workspace_id ~ '^[A-Za-z0-9][A-Za-z0-9_.:-]*$'),

  request_digest text NOT NULL CHECK (request_digest ~ '^sha256:[0-9a-f]+$'),

  -- 🔴 **한도는 생성 요청에만 실려 온다.** 클라이언트의 실행 요청에는 출력·산출물 상한만
  --    있고 타임아웃이 없다. 원장이 들고 있지 않으면 서버는 실행을 시작하면서 언제
  --    끊어야 하는지 모르고, 그러면 상한이 있는 것처럼 보이는데 실제로는 없다.
  -- 🔒 여섯 칸이 **모두** 있어야 한다. 하나라도 없으면 그 자리에 기본값이 들어가는데,
  --    자원 상한의 기본값은 운영자가 건 값보다 넓을 수 있다.
  limits jsonb NOT NULL
    CHECK (jsonb_typeof(limits) = 'object')
    CHECK (limits ?& array[
      'cpu_millis', 'memory_mb', 'max_processes',
      'timeout_ms', 'max_output_bytes', 'max_artifact_bytes'
    ]),

  -- 🔒 `not_found` 는 여기 없다. **행의 부재**가 그 상태이고, 저장할 수 있는 값으로 두면
  --    "없음" 을 적은 행과 정말 없는 행이 두 가지 다른 답을 준다.
  phase text NOT NULL CHECK (phase IN ('created', 'executing', 'executed', 'torn_down')),

  exit_code integer NULL,
  -- 🔒 출력은 **참조만** 싣는다. 원문을 여기 두면 제품 DB 가 실행 출력의 저장소가 되고,
  --    그 순간 이 표가 개인정보 표면이 된다.
  stdout_ref text NULL CHECK (stdout_ref LIKE 'artifact:sandbox:%'),
  stderr_ref text NULL CHECK (stderr_ref LIKE 'artifact:sandbox:%'),
  artifact_refs jsonb NOT NULL DEFAULT '[]'::jsonb
    CHECK (jsonb_typeof(artifact_refs) = 'array'),
  teardown_ref text NULL CHECK (teardown_ref LIKE 'teardown:sandbox:%'),

  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),

  PRIMARY KEY (tenant_id, request_id),

  -- 🔴 **철거 참조는 `torn_down` 과 짝이다.** 한쪽만 있으면 복구 조회가 철거를 보고하면서
  --    증거를 대지 못하거나, 증거는 있는데 상태가 아직 살아 있다고 말한다.
  CONSTRAINT sandbox_control_requests_teardown_pairs_with_phase
    CHECK ((phase = 'torn_down') = (teardown_ref IS NOT NULL))
);

COMMENT ON TABLE sandbox_control_requests IS
  'PLAN_65: 샌드박스 제어 서비스의 요청 원장. 멱등성의 유일한 출처이며, 되울림 값(api_version 을 뺀 넷)과 phase 가 여기서 나온다. 실행 출력의 원문은 저장하지 않는다.';
COMMENT ON COLUMN sandbox_control_requests.request_digest IS
  '요청 본문의 정본 다이제스트. 같은 request_id 가 다른 내용으로 다시 오면 이 값이 달라지고, 서버는 원장의 값을 되울려 클라이언트가 그것을 알아채게 한다.';
COMMENT ON COLUMN sandbox_control_requests.exit_code IS
  'NULL 은 "아직 실행 결과가 없다" 는 뜻이다. 실행 없이 철거된 요청은 torn_down 이면서 NULL 로 남는다.';

-- ── 전이 규칙 ──────────────────────────────────────────────────────────────
--
-- 🔴 **뒤로 가는 전이를 막는다.** 원장이 정본이므로 상태가 되돌아가면 이미 끝난 실행이
--    다시 선점 가능해지고, 그러면 같은 요청이 두 번 돈다. 애플리케이션이 그러지 않도록
--    쓰여 있더라도, 그 보장은 애플리케이션이 하나일 때만 참이다.
CREATE FUNCTION enforce_sandbox_control_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  rank_old integer;
  rank_new integer;
BEGIN
  IF NEW.tenant_id <> OLD.tenant_id
    OR NEW.request_id <> OLD.request_id
    OR NEW.run_id <> OLD.run_id
    OR NEW.workspace_id <> OLD.workspace_id
    OR NEW.request_digest <> OLD.request_digest
    OR NEW.limits <> OLD.limits
    OR NEW.created_at <> OLD.created_at THEN
    RAISE EXCEPTION 'sandbox control identity is immutable' USING ERRCODE = '42501';
  END IF;
  rank_old := array_position(
    ARRAY['created', 'executing', 'executed', 'torn_down']::text[], OLD.phase
  );
  rank_new := array_position(
    ARRAY['created', 'executing', 'executed', 'torn_down']::text[], NEW.phase
  );
  IF rank_new < rank_old THEN
    RAISE EXCEPTION 'sandbox control phase cannot move backwards' USING ERRCODE = '42501';
  END IF;
  -- 🔒 철거 증거는 한 번만 정해진다. 두 번째 값을 받으면 감사에서 어느 것이 정본인지
  --    말할 수 없다.
  IF OLD.teardown_ref IS NOT NULL AND NEW.teardown_ref IS DISTINCT FROM OLD.teardown_ref THEN
    RAISE EXCEPTION 'sandbox control teardown evidence is immutable' USING ERRCODE = '42501';
  END IF;
  NEW.updated_at := now();
  RETURN NEW;
END
$$;

CREATE TRIGGER sandbox_control_requests_transition
  BEFORE UPDATE ON sandbox_control_requests
  FOR EACH ROW EXECUTE FUNCTION enforce_sandbox_control_transition();

-- ── RLS ────────────────────────────────────────────────────────────────────
--
-- 🔒 **GUC 이름이 `app.tenant_id` 가 아니라 `sandbox.tenant_id` 다.** 제품 정책은
--    `app.tenant_id` 를 uuid 로 캐스팅하므로, 제어 평면의 opaque 식별자를 그 자리에 넣으면
--    같은 트랜잭션에서 제품 표를 건드리는 순간 캐스팅 오류가 난다. 서로 모르는 두 평면은
--    서로의 GUC 도 쓰지 않는다.
--
-- 🔒 미설정 GUC 는 NULL 이고 NULL 비교는 0행이다 — fail-closed 다.
ALTER TABLE sandbox_control_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE sandbox_control_requests FORCE ROW LEVEL SECURITY;

CREATE POLICY sandbox_control_tenant_isolation ON sandbox_control_requests
  FOR ALL TO sandbox_control
  USING (tenant_id = nullif(current_setting('sandbox.tenant_id', true), ''))
  WITH CHECK (tenant_id = nullif(current_setting('sandbox.tenant_id', true), ''));

-- 🔒 **DELETE 는 주지 않는다.** 원장을 지울 수 있으면 멱등성이 지워진다 — 지워진 요청은
--    `not_found` 로 읽히고 클라이언트는 처음부터 다시 실행한다. 보존기한 정리는 별도
--    경로가 맡는다(이 계획 범위 밖).
GRANT SELECT, INSERT, UPDATE ON sandbox_control_requests TO sandbox_control;
REVOKE DELETE, TRUNCATE ON sandbox_control_requests FROM sandbox_control;
