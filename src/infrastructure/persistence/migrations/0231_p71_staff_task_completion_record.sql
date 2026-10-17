-- P71-F022 직원 할 일 완료 기록.
--
-- 점주가 배정한 일(요청)과 직원이 실제로 완료로 표시한 일(수행)을 구별하려면 누가 언제
-- 완료로 표시했는지가 남아야 한다. 종전 staff_tasks 는 status 하나뿐이라, 직원이 직접
-- 완료한 것과 점주가 대신 표시한 것이 같은 'done' 으로 보였다.
--
-- 🔒 기존 done 행은 두 열이 비어 있는 채로 둔다. 과거 완료의 시각과 완료자를 마이그레이션이
--    지어내면 화면이 없던 사실을 그대로 말한다. 비어 있음은 '기록 없음' 이다.

ALTER TABLE staff_tasks
  ADD COLUMN completed_at timestamptz NULL,
  ADD COLUMN completed_by text NULL;

-- 두 열은 함께 채워지거나 함께 비며, 완료되지 않은 업무에는 값이 있을 수 없다.
ALTER TABLE staff_tasks
  ADD CONSTRAINT staff_tasks_completion_record_shape CHECK (
    (completed_at IS NULL) = (completed_by IS NULL)
    AND (status = 'done' OR completed_at IS NULL)
  );

COMMENT ON COLUMN staff_tasks.completed_at IS
  '완료로 표시된 시각(서버 시계). 기록 도입 전의 done 행은 NULL.';
COMMENT ON COLUMN staff_tasks.completed_by IS
  '완료로 표시한 사람의 인증 주체 id. assignee_id 와 같으면 담당자가 직접, 다르면 대신 표시.';

-- JWT 직접 경로의 직원이 다른 사람 이름으로 완료를 적지 못하게 한다.
-- 기존 규칙(제목·마감·담당 변경 금지)은 그대로 두고 완료자 검사만 더한다.
CREATE OR REPLACE FUNCTION app.restrict_staff_task_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF app.current_actor_role() = 'staff'
    AND ROW(NEW.id, NEW.tenant_id, NEW.store_id, NEW.assignee_id, NEW.title, NEW.due_at)
      IS DISTINCT FROM
      ROW(OLD.id, OLD.tenant_id, OLD.store_id, OLD.assignee_id, OLD.title, OLD.due_at)
  THEN
    RAISE EXCEPTION 'staff may only update task status and evidence_ref'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF app.current_actor_role() = 'staff'
    AND NEW.completed_by IS NOT NULL
    AND NEW.completed_by IS DISTINCT FROM OLD.completed_by
    AND NEW.completed_by <> app.current_actor_id()
  THEN
    RAISE EXCEPTION 'staff may record only their own completion'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END;
$$;
