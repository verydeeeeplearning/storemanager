-- PLAN_71 P71-F030: 공고에서 자격 요건을 읽었는지 구별한다.
--
-- 문제: grants_catalog 에는 지역·매출 상한·직원 수 요건을 담는 열이 없고, 수집 행도 그 값을 채우지
-- 않는다. 읽기 경로는 빈 값을 '제한 없음'으로 해석해서, 요건을 하나도 모르는 공고가 업종·지역·매출·
-- 직원 수 4축 모두 pass 였고 서류 준비(dossier) 생성까지 열렸다.
--
-- 계약:
--   requirement_axes_extracted  공고 원문에서 요건을 읽은 축 이름의 JSON 배열.
--                               (수집 저장소가 목록을 jsonb로 어댑트하므로 jsonb를 쓴다.)
--                               기본값은 빈 배열이며 '아직 읽지 못함'을 뜻한다.
--                               값이 비어 있는 축은 이 목록에 들어 있을 때만 '제한 없음'이다.
--   max_revenue_krw             매출 상한(원). NULL 은 값이 적히지 않았다는 뜻이다.
--   min_employee_count          상시근로자 수 하한. NULL 은 값이 적히지 않았다는 뜻이다.
--   max_employee_count          상시근로자 수 상한. NULL 은 값이 적히지 않았다는 뜻이다.
--   지역과 업종의 값은 기존 region, biz_type 열을 그대로 쓴다.
--
-- 기존 행은 requirement_axes_extracted = [] 로 시작한다. 즉 모든 기존 공고가 '확인 필요'가 된다.
-- 기존 행의 region, biz_type 값은 그대로 두며, 값이 적힌 축은 선언 없이도 읽은 것으로 취급한다.
-- 새 열은 NULL 허용 또는 기본값이 있으므로 기존 RLS 정책과 INSERT 문에 영향이 없다.

ALTER TABLE grants_catalog
  ADD COLUMN IF NOT EXISTS requirement_axes_extracted jsonb   NOT NULL DEFAULT '[]'::jsonb,
  ADD COLUMN IF NOT EXISTS max_revenue_krw            bigint,
  ADD COLUMN IF NOT EXISTS min_employee_count         integer,
  ADD COLUMN IF NOT EXISTS max_employee_count         integer;

ALTER TABLE grants_catalog
  ADD CONSTRAINT grants_catalog_requirement_axes_known
    CHECK (
      jsonb_typeof(requirement_axes_extracted) = 'array'
      AND requirement_axes_extracted <@
          '["biz_type","region","annual_revenue_krw","employee_count"]'::jsonb
    ),
  ADD CONSTRAINT grants_catalog_requirement_values_valid
    CHECK (
      (max_revenue_krw IS NULL OR max_revenue_krw >= 0)
      AND (min_employee_count IS NULL OR min_employee_count >= 0)
      AND (max_employee_count IS NULL OR max_employee_count >= 0)
      AND (min_employee_count IS NULL OR max_employee_count IS NULL
           OR min_employee_count <= max_employee_count)
    );
