-- 저장된 테넌트 정책의 **레거시 모델 별칭**을 정식 ID 로 옮긴다 (PLAN_52 Phase 4).
--
-- 🔴 **코드는 바뀌었고 데이터는 안 바뀌었다.** 2026-08-19 에 텍스트 모델 이름이
--    `deepseek-chat`·`deepseek-reasoner`(둘 다 같은 모델로 해소되던 별칭이라 근거대조가
--    자기검토가 돼 있었다)에서 정식 ID 로 교체됐다. 기본값은 그 커밋에서 함께 바뀌었지만
--    **이미 저장된 `tenant_policies` 행은 그대로**다. 그 행을 든 테넌트는 이후 모든 run 이
--    `the selected runtime model is not allowed` 로 거부된다 — 조용히가 아니라 전면 중단이다.
--
-- 🔒 **치환만 한다, 덮어쓰지 않는다.** 전체를 기본값으로 덮으면 운영자가 손으로 넣은 다른
--    모델이 말없이 사라진다. `WHERE` 절이 별칭을 든 행만 고르므로, 별칭이 없는 행은
--    이 마이그레이션이 지나가도 **글자 하나 바뀌지 않는다**.
--
-- ⚠️ `deepseek-reasoner` 도 `deepseek-v4-flash` 로 간다. 둘은 이름만 다른 같은 모델로
--    해소되고 있었고(실측), 임의로 `-pro` 로 승격하면 우리가 안 하던 비용 결정을 하게 된다.
--    판정 모델(`deepseek-v4-pro`)을 쓰던 테넌트는 그 이름을 이미 별도로 들고 있다.
UPDATE tenant_policies AS t
SET allowed_models = c.models
FROM (
    SELECT p.tenant_id,
           to_jsonb(ARRAY(
               SELECT DISTINCT
                   CASE
                       WHEN elem IN ('deepseek-chat', 'deepseek-reasoner')
                           THEN 'deepseek-v4-flash'
                       ELSE elem
                   END
               FROM jsonb_array_elements_text(p.allowed_models) AS elem
               ORDER BY 1
           )) AS models
    FROM tenant_policies AS p
    WHERE p.allowed_models ?| ARRAY['deepseek-chat', 'deepseek-reasoner']
) AS c
WHERE t.tenant_id = c.tenant_id;
