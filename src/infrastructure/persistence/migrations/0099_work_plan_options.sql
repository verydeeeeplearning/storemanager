-- PLAN_61 Phase 2: 한 스키마가 P1(주기)·P2(기한)·P3(단계)를 표현한다.
--
-- 🔒 새 컬럼은 전부 기본값이 있다. 기본값이면 도메인의 canonical payload 에서도 빠지므로
--    기존 매장 행의 content_sha256 이 바뀌지 않는다
--    (`operation_sessions.template_sha256` 이 FK 로 그 값을 본다).

-- ① 주기 종류의 값 목록을 푼다. 형식만 지키고 이름은 열어 둔다 —
--    '주간 재고실사'·'SV 점검' 이 같은 엔진을 타야 한다.
--    세션도 같은 값을 담으므로 함께 푼다. 안 풀면 템플릿은 만들어지는데 세션이 안 열린다.
ALTER TABLE operation_templates
  DROP CONSTRAINT operation_templates_operation_kind_check,
  ADD CONSTRAINT operation_templates_operation_kind_check
    CHECK (btrim(operation_kind) <> '' AND char_length(operation_kind) <= 100);

ALTER TABLE operation_sessions
  DROP CONSTRAINT operation_sessions_operation_kind_check,
  ADD CONSTRAINT operation_sessions_operation_kind_check
    CHECK (btrim(operation_kind) <> '' AND char_length(operation_kind) <= 100);

-- ② 선언 옵션.
ALTER TABLE operation_templates
  ADD COLUMN recurrence text NULL
    CHECK (recurrence IS NULL OR recurrence IN
      ('daily','weekly','monthly','quarterly','yearly','cron')),
  ADD COLUMN recurrence_expr text NULL
    CHECK (recurrence_expr IS NULL OR char_length(recurrence_expr) <= 200),
  ADD COLUMN trigger_kind text NOT NULL DEFAULT 'schedule'
    CHECK (trigger_kind IN ('schedule','deadline','manual','event')),
  ADD COLUMN anchor text NOT NULL DEFAULT 'forward'
    CHECK (anchor IN ('forward','backward')),
  ADD COLUMN lead_days integer[] NOT NULL DEFAULT '{}'
    CHECK (array_position(lead_days, NULL) IS NULL AND cardinality(lead_days) <= 12),
  -- 🔒 이름만 있고 식이 없으면 **조용히 안 돈다**. 안 도는 것은 아무 신호도 내지 않으므로
  --    여기서 막는다.
  ADD CONSTRAINT operation_templates_cron_needs_expr
    CHECK (recurrence IS DISTINCT FROM 'cron' OR recurrence_expr IS NOT NULL);

-- ③ 항목 옵션. 기한은 144일까지 넓힌다(P3 역산) — 단 주기가 있는 선언(P1)에는
--    도메인이 여전히 ±1440 을 강제한다. 항목 하나만 보면 어느 패턴인지 알 수 없다.
ALTER TABLE operation_template_items
  ADD COLUMN depends_on text[] NOT NULL DEFAULT '{}'
    CHECK (array_position(depends_on, NULL) IS NULL),
  ADD COLUMN standard_text text NULL
    CHECK (standard_text IS NULL OR char_length(standard_text) <= 4000),
  -- 업종 기본값에서 온 값인가. 화면이 '임시 기준' 이라고 말하는 근거 (Q4).
  ADD COLUMN provisional boolean NOT NULL DEFAULT false,
  ADD COLUMN default_source text NULL
    CHECK (default_source IS NULL OR char_length(default_source) <= 200),
  -- 🔒 출처 없는 임시 기준은 "임시" 라고 말할 근거가 없다 — 그러면 우리가 지어낸 숫자가
  --    점주의 기준으로 굳는다.
  ADD CONSTRAINT operation_template_items_provisional_has_source
    CHECK (NOT provisional OR default_source IS NOT NULL);

ALTER TABLE operation_template_items
  DROP CONSTRAINT operation_template_items_due_offset_minutes_check,
  ADD CONSTRAINT operation_template_items_due_offset_minutes_check
    CHECK (due_offset_minutes BETWEEN -207360 AND 207360);

-- ④ 게이트. block 은 성숙도 M2 이상에서만 성립하지만(Q5) 그 판정은 도메인이 한다 —
--    DB 는 선언만 담는다.
CREATE TABLE work_plan_gates (
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  template_id uuid NOT NULL,
  template_version integer NOT NULL,
  gate_id text NOT NULL CHECK (btrim(gate_id) <> '' AND char_length(gate_id) <= 100),
  condition text NOT NULL CHECK (btrim(condition) <> '' AND char_length(condition) <= 500),
  on_violation text NOT NULL CHECK (on_violation IN ('block','warn')),
  PRIMARY KEY (tenant_id, template_id, template_version, gate_id),
  FOREIGN KEY (tenant_id, template_id, template_version)
    REFERENCES operation_templates(tenant_id, template_id, version)
);

ALTER TABLE work_plan_gates ENABLE ROW LEVEL SECURITY;
ALTER TABLE work_plan_gates FORCE ROW LEVEL SECURITY;
CREATE POLICY work_plan_gates_read ON work_plan_gates FOR SELECT TO app, authenticated
  USING (tenant_id = app.current_tenant_id());
CREATE POLICY work_plan_gates_write ON work_plan_gates FOR INSERT TO app, authenticated
  WITH CHECK (tenant_id = app.current_tenant_id());
GRANT SELECT, INSERT ON work_plan_gates TO app, authenticated;
-- 🔒 선언은 append-only 다 — 고치는 것이 아니라 새 버전을 넣는다(P4 배포의 전제).
REVOKE UPDATE, DELETE, TRUNCATE ON work_plan_gates FROM app, authenticated;
