-- F0 직원 초대 — 매장 범위 멤버십을 만드는 **유일한 production 경로**.
--
-- 🔴 **왜 지금 생기나**: `tenant_memberships` 에 `role='staff'` 행을 만드는 코드가 `src/`
--    에 0건이었다. 유일한 writer(`onboarding.py`)가 `_PROVISIONED_ROLE='owner'` 를 하드코딩
--    하고 `store_id=NULL` 을 넣는다. 그래서 직원 화면 5장(`F1`·`F2`·`F3a`·`F3b`·`F3c`)은
--    코드가 옳은 채로 **도달할 실사용자가 없었다.** `schedules._self_access` 가 요구하는
--    행 두 개(`tenant_memberships` 매장범위 + `staff` employed)를 함께 만드는 자리가 여기다.
--
-- 🔒 **토큰 원문을 저장하지 않는다.** DB 가 유출되면 저장된 원문은 그대로 유효한 초대장이
--    된다 — 매장에 직원으로 합류할 수 있는 자격이다. `phone_hash` 와 같은 이유로 sha256
--    만 남기고, 원문은 발급 응답에 **한 번만** 실어 보낸다.
--
-- 🔒 **`token_hash` 는 테넌트 전역 UNIQUE 다.** 수락하는 사람은 아직 테넌트가 없어서
--    (그게 초대의 정의다) 조회에 tenant scope 를 걸 수 없다. 토큰 자체가 인가 근거이므로
--    256비트 난수 + 만료 + 단회성으로 지킨다.
--
-- 🔒 **초대로 만들 수 있는 역할은 둘뿐이다.** `owner`·`hq_admin` 을 초대로 발급할 수 있으면
--    링크 하나가 테넌트 전역 권한을 민팅한다. 그 둘은 초대가 아니라 가입 경로가 만든다.
CREATE TABLE staff_invitations (
  id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants,
  store_id uuid NOT NULL,
  role text NOT NULL CHECK (role IN ('staff','store_manager')),
  token_hash text NOT NULL CHECK (token_hash ~ '^[0-9a-f]{64}$'),
  invited_by text NOT NULL CHECK (length(invited_by) BETWEEN 1 AND 200),

  -- 발급자가 초대장을 구분하려고 적는 표시용 이름. 수락 전까지 이 사람의 유일한 식별자라
  -- 없으면 "초대 3건 대기중" 만 보이고 누구에게 다시 보낼지 알 수 없다.
  invitee_label text CHECK (invitee_label IS NULL OR length(invitee_label) BETWEEN 1 AND 40),

  expires_at timestamptz NOT NULL,
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','accepted','revoked')),
  accepted_by text CHECK (accepted_by IS NULL OR length(accepted_by) BETWEEN 1 AND 200),
  accepted_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),

  CONSTRAINT staff_invitations_token_unique UNIQUE (token_hash),
  CONSTRAINT staff_invitations_expiry_after_creation CHECK (expires_at > created_at),

  -- 🔒 수락 흔적은 상태와 **함께** 움직인다. 한쪽만 채워진 행은 "수락됐는데 누군지 모름"
  --    이거나 "수락 안 됐는데 수락자가 있음" 이고, 둘 다 감사에서 답할 수 없는 상태다.
  CONSTRAINT staff_invitations_acceptance_is_whole CHECK (
    (status = 'accepted') = (accepted_by IS NOT NULL AND accepted_at IS NOT NULL)
  ),

  FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)
);

CREATE INDEX staff_invitations_store_idx
  ON staff_invitations (tenant_id, store_id, created_at DESC);

COMMENT ON TABLE staff_invitations IS
  'F0: 매장 범위 멤버십(role=staff|store_manager)을 만드는 유일한 production 경로. 토큰은 sha256 만 저장하고 원문은 발급 응답에 1회만 실린다. 수락은 tenant scope 없이(service role) 도는 유일한 쓰기라 토큰 자체가 인가 근거다 — 만료·단회성이 그 방어다.';

DO $$
BEGIN
  EXECUTE 'ALTER TABLE staff_invitations ENABLE ROW LEVEL SECURITY';
  EXECUTE 'ALTER TABLE staff_invitations FORCE ROW LEVEL SECURITY';
  EXECUTE
    'CREATE POLICY tenant_isolation ON staff_invitations FOR ALL TO app '
    'USING (tenant_id=app.current_tenant_id()) '
    'WITH CHECK (tenant_id=app.current_tenant_id())';
END
$$;

-- 🔒 **app 롤에 DELETE 를 주지 않는다.** 초대를 지우면 "누가 누구를 불렀는가" 가 사라진다.
--    취소는 삭제가 아니라 `status='revoked'` 다 — 그래서 UPDATE 는 준다.
GRANT SELECT, INSERT, UPDATE ON staff_invitations TO app;
REVOKE DELETE, TRUNCATE ON staff_invitations FROM app;

-- ---------------------------------------------------------------------------
-- 🔴 `staff.hire_date` — 도메인에 있고 저장소에 없던 필드 (2026-08-17 발견)
--
-- `StaffRegistration.hire_date`(`shift.py:150`)는 *"계속근로기간 산정용(LAB-01 §9-7).
-- None=미상 → 판정 fail-closed"* 라고 스스로 적어 두었는데, **컬럼이 없었다.**
-- `register_staff` 가 만드는 행 dict 에도 이 키가 없어 값이 조용히 버려졌고, DB 에서
-- `StaffProfile` 을 만드는 **세 곳 전부**(`schedules.py:1383`·`1672`·
-- `tool_execution.py:604`)가 `hire_date` 를 싣지 않아 항상 `None` 이었다.
--
-- 결과: `run_labor_eligibility` 가 *"입사일 미상 — 계속근로기간 산정 불가"* 로 **전원
-- 언제나** fail-closed 였다. 안전한 실패라 아무도 못 봤다 — 연차·퇴직금 자격 판정이
-- 구조적으로 죽어 있는데 오류가 아니라 "해당 없음"으로 보인다.
--
-- F0 가 이 값을 수집하기로 정해져 있으므로(D-G) 담을 자리를 여기서 만든다. 수집만 하고
-- 버리면 목적 없는 개인정보 수집이 된다.
--
-- 🔒 **NULL 을 허용한다.** 기존 직원 행은 입사일을 모르고, 모르는 것을 지어내면 그 추정이
--    퇴직금 계산에 그대로 들어간다. 도메인이 이미 `None`=미상→fail-closed 로 설계돼 있다.
ALTER TABLE staff ADD COLUMN IF NOT EXISTS hire_date date NULL;

COMMENT ON COLUMN staff.hire_date IS
  'LAB-01 계속근로기간 산정 기준일. NULL=미상이며 추정하지 않는다(자격 판정 fail-closed). F0 초대 수락 시 수집한다.';
