-- PLAN_61 Phase 4 (0100): run 이 "어느 선언으로 무엇에 대해" 도는지를 durable 하게 나른다.
--
-- 🔴 왜 두 표인가
--   · automation_registry — **무엇을 걸어 둘지**(등록). 워크플로 인스턴스를 키로 받는다.
--   · graph_runs         — **그 run 이 실제로 무엇을 얼렸는지**(실행). 등록부는 바뀔 수
--                          있으므로 진행 중 run 은 자기 사본을 들어야 한다. 등록부를 조인해
--                          읽으면 오늘 오후에 항목을 하나 더한 순간 오전에 시작한 run 이
--                          **없던 항목으로 판정**된다 — 결속이 막으려는 것이 정확히 그것이다.
--
-- 🥇 두 표의 형상이 다른 것도 의도다. 등록부는 **질의 대상**이라 (template_id, version) 으로
--    쪼개고, run 은 **얼린 페이로드**라 canonical ref 문자열 하나로 든다. 형식을 아는 곳은
--    `ports/sense.py::_DECLARATION_REF` 하나다.
--
-- 🔒 기존 행을 깨지 않는다. capability 는 남기고 전부 nullable 로 더한다.

-- ── 등록부 ────────────────────────────────────────────────────────────────────
ALTER TABLE automation_registry
  ADD COLUMN workflow_template_id uuid NULL,
  ADD COLUMN workflow_version integer NULL;

-- 🔒 반쪽 핀을 막는다. template_id 만 있고 version 이 없으면 "최신" 으로 흘러 결속이 무의미해진다.
ALTER TABLE automation_registry
  ADD CONSTRAINT automation_registry_workflow_pair
    CHECK ((workflow_template_id IS NULL) = (workflow_version IS NULL));

ALTER TABLE automation_registry
  ADD CONSTRAINT automation_registry_workflow_version_positive
    CHECK (workflow_version IS NULL OR workflow_version >= 1);

CREATE INDEX automation_registry_workflow_idx
  ON automation_registry (tenant_id, workflow_template_id, workflow_version)
  WHERE workflow_template_id IS NOT NULL;

-- ── run ──────────────────────────────────────────────────────────────────────
ALTER TABLE graph_runs
  ADD COLUMN workflow_pattern_id text NULL,
  ADD COLUMN workflow_declaration_ref text NULL,
  ADD COLUMN workflow_subject_ref text NULL,
  ADD COLUMN workflow_standard_refs text[] NOT NULL DEFAULT '{}';

-- 🔒 셋은 함께 있거나 함께 없다. 하나만 있으면 resolver 가 반쪽 결속을 세우고, 그 run 은
--    "결속이 있는 것처럼" 보이면서 핀은 못 지킨다.
ALTER TABLE graph_runs
  ADD CONSTRAINT graph_runs_workflow_triple
    CHECK (
      (workflow_pattern_id IS NULL
        AND workflow_declaration_ref IS NULL
        AND workflow_subject_ref IS NULL)
      OR (workflow_pattern_id IS NOT NULL
        AND workflow_declaration_ref IS NOT NULL
        AND workflow_subject_ref IS NOT NULL)
    );

-- 🔴 형식을 DB 도 안다. API 를 우회한 시드·마이그레이션이 들어오는 문이 있고, 그때 도메인
--    생성자는 관여하지 않는다. 버전 없는 ref 가 들어오면 핀이 있는 척만 한다.
ALTER TABLE graph_runs
  ADD CONSTRAINT graph_runs_workflow_ref_is_pinned
    CHECK (
      workflow_declaration_ref IS NULL
      OR workflow_declaration_ref ~
         '^template:[0-9a-f]{8}-([0-9a-f]{4}-){3}[0-9a-f]{12}@[1-9][0-9]*$'
    );
