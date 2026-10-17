-- PLAN70 8.7 배포 선행 조건: 기존 매니저 정책에 검토한 두 조회 도구를 추가합니다.
-- 매니저 도구가 없는 정책은 열지 않고, 기존 도구·모델·예산은 보존합니다.
UPDATE public.tenant_policies p
SET allowed_tools = (
  SELECT jsonb_agg(tool ORDER BY tool)
  FROM (
    SELECT DISTINCT value AS tool FROM jsonb_array_elements_text(p.allowed_tools)
    UNION SELECT 'manager_document_search'
    UNION SELECT 'manager_store_query'
  ) tools
)
WHERE p.allowed_tools ?| ARRAY['manager_margin_evidence','manager_grant_context','manager_propose_intents']
  AND NOT (p.allowed_tools ?& ARRAY['manager_document_search','manager_store_query']);
