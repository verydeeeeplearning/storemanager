-- PLAN71 R2 배포 선행 조건: 기존 매니저 정책에 목표 성공 기준 도구 둘, 계획 도구 둘, 동적 판단 도구 하나를
-- 추가합니다. 매니저 도구가 없는 정책은 건드리지 않고, 기존 도구·모델·예산은 보존합니다. 도구가 있어도
-- 점주가 기준을 정하거나 위임하기 전에는 아무것도 바뀌지 않고, 동적 판단 도구는 판단 기능이 켜지고
-- 공급자가 설정된 배포에서만 실행 신원에 제공됩니다.
UPDATE public.tenant_policies p
SET allowed_tools = (
  SELECT jsonb_agg(tool ORDER BY tool)
  FROM (
    SELECT DISTINCT value AS tool FROM jsonb_array_elements_text(p.allowed_tools)
    UNION SELECT 'manager_set_goal_outcome'
    UNION SELECT 'manager_refine_goal_outcome'
    UNION SELECT 'manager_read_plan'
    UNION SELECT 'manager_revise_plan'
    UNION SELECT 'manager_evaluate_decision'
  ) tools
)
WHERE p.allowed_tools ?| ARRAY['manager_margin_evidence','manager_grant_context','manager_propose_intents']
  AND NOT (p.allowed_tools ?& ARRAY['manager_set_goal_outcome','manager_refine_goal_outcome',
    'manager_read_plan','manager_revise_plan','manager_evaluate_decision']);
