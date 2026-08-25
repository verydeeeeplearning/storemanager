-- PLAN_57 Phase 5 — 업무 담당자를 **누가 골랐나**.
--
-- 🔴 이 컬럼이 없어서 점검 현황 화면이 근거 없는 주장을 하고 있었다. `자동 처리된 것`
--    이라는 제목으로 그리던 것은 `tasks.filter(overdue)` — **그냥 기한이 지난 업무** —
--    였고, 봉투에는 자동배정 표식이 아예 없었다. 하필 이 제품의 서사가 *"제안만 하고
--    실행하지 않는다"* 라서, 근거 없이 *"자동으로 처리했다"* 고 말하는 것은 그 서사와
--    정면으로 부딪힌다.
--
-- 🔒 **기본값이 `manual` 인 것이 중요하다.** 기존 행은 전부 사람이 고른 것이므로,
--    이 마이그레이션이 과거를 자동배정으로 바꾸지 않는다. 시연 데이터도 마찬가지다 —
--    없던 사실을 마이그레이션이 만들어 내면 화면은 그것을 그대로 말한다.

ALTER TABLE staff_tasks
  ADD COLUMN assignment_origin text NOT NULL DEFAULT 'manual'
    CHECK (assignment_origin IN ('manual', 'auto'));

-- 왜 이 사람인가. `shift:<start>/<end>` 형태로 근무 구간을 적는다.
ALTER TABLE staff_tasks
  ADD COLUMN assignment_basis text NULL;

-- 🥇 **`auto` 는 근거 없이 존재할 수 없다.**
--
--    이 레포는 *"관대한 기본값에는 짝이 필요하다"* 를 반복해 겪었다 — 근거 없이 `auto`
--    라고만 적힌 행은 나중에 *"이건 누가 정했나"* 에 답하지 못하면서 화면에서는
--    당당하게 **자동배정**으로 보인다([[hard-fail-default-needs-a-supplier]]).
--
--    반대 방향도 함께 막는다: `manual` 인데 근거가 붙어 있으면 그 근거는 아무도 만든
--    적이 없는 값이다. 한쪽만 막으면 나머지 한쪽이 조용히 쌓인다.
ALTER TABLE staff_tasks
  ADD CONSTRAINT staff_tasks_assignment_basis_matches_origin CHECK (
    (assignment_origin = 'manual' AND assignment_basis IS NULL)
    -- 🔴 `IS NOT NULL` 을 **명시한다.** 처음엔 `btrim(assignment_basis) <> ''` 만 적었는데,
    --    `basis` 가 NULL 이면 그 비교가 **NULL** 이고 CHECK 는 NULL 을 통과시킨다 —
    --    즉 막으려던 바로 그 행(`auto` + 근거 없음)만 정확히 새 나갔다. 통합 테스트가
    --    `DID NOT RAISE` 로 잡았다.
    OR (
      assignment_origin = 'auto'
      AND assignment_basis IS NOT NULL
      AND btrim(assignment_basis) <> ''
    )
  );

-- 점검 현황이 영업일 한 칸에서 자동배정 행만 골라 세는 경로.
CREATE INDEX staff_tasks_auto_assigned_idx
  ON staff_tasks (tenant_id, store_id, due_at)
  WHERE assignment_origin = 'auto';

COMMENT ON COLUMN staff_tasks.assignment_origin IS
  '담당자를 누가 골랐나: manual(사람) | auto(시스템). '
  '어휘 정본 = src/domain/services/task_auto_assignment.TaskAssignmentOrigin';
COMMENT ON COLUMN staff_tasks.assignment_basis IS
  'auto 일 때 왜 이 사람인지. shift:<planned_start>/<planned_end>.';
