-- PLAN71 R2 (RM-02) 배포 선행 조건: 기존 매니저 정책에 파생 업무 열기 도구를 추가합니다.
-- 매니저 도구가 없는 정책은 열지 않고, 기존 도구·모델·예산은 보존합니다. 도구가 있어도 점주가 그
-- 업무 종류를 위임하기 전에는 아무것도 열리지 않습니다.
UPDATE public.tenant_policies p
SET allowed_tools = (
  SELECT jsonb_agg(tool ORDER BY tool)
  FROM (
    SELECT DISTINCT value AS tool FROM jsonb_array_elements_text(p.allowed_tools)
    UNION SELECT 'manager_open_task'
  ) tools
)
WHERE p.allowed_tools ?| ARRAY['manager_margin_evidence','manager_grant_context','manager_propose_intents']
  AND NOT (p.allowed_tools ? 'manager_open_task');
