-- PLAN_71 P71-F030 후보 2 (과제 2): 기업마당 '지원분야'를 업종 제한과 분리한다.
--
-- 문제: 수집기가 기업마당 응답의 지원분야(금융, 기술, 인력 같은 지원 형태)를 grants_catalog.biz_type 에
-- 저장했다. 읽기 경로는 값이 적힌 biz_type 을 '공고가 말한 업종 제한'으로 읽으므로, 지원분야가 금융인
-- 공고를 음식점 매장에 자격 판정 fail 로 보였다. 지원 형태와 매장 업종은 다른 질문이다.
--
-- 계약:
--   support_field   기업마당 지원분야 원문(지원 형태). 업종 제한이 아니며 자격 판정에 쓰지 않는다.
--                   NULL 은 응답에 분야 값이 없었다는 뜻이다.
--   biz_type        공고 본문에서 읽은 대상 업종 제한만 담는다. 이제 수집기는 요건 추출기가 읽은 값만 적는다.
--
-- 기존 행 이전: 요건 추출기가 업종 축을 읽었다고 표시한 행(requirement_axes_extracted 에 biz_type 포함)은
-- 업종 제한이므로 그대로 둔다. 표시가 없는데 biz_type 에 값이 있는 전역 행은 옛 수집기가 지원분야를
-- 넣은 행이므로 값을 support_field 로 옮기고 biz_type 을 비운다. 값은 버리지 않는다.
-- 이 변경으로 해당 행의 공고 버전이 달라진다. 옛 규칙에서 그 행은 지원분야와 이름이 같은 업종의 매장
-- 말고는 자격 판정을 통과하지 못했으므로 열린 준비실이 있을 가능성은 낮고, 있다면 source_changed 로 드러난다.
--
-- 이 파일은 한 번만 적용되는 것을 전제로 한다. 다만 ADD COLUMN IF NOT EXISTS 라서 시험이 이전 규칙의
-- 행을 만든 뒤 같은 SQL을 다시 실행해도 오류가 나지 않는다.

ALTER TABLE grants_catalog
  ADD COLUMN IF NOT EXISTS support_field text;

UPDATE grants_catalog
   SET support_field = biz_type,
       biz_type = NULL
 WHERE tenant_id IS NULL
   AND biz_type IS NOT NULL
   AND support_field IS NULL
   AND NOT (requirement_axes_extracted @> '["biz_type"]'::jsonb);
