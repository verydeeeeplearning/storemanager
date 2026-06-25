-- ⚠️ DRAFT — 사람 검증·승인 후 적재 (maker(검색 초안)≠checker(승인)). PLAN_36 §7.2.
-- 2026년 4대보험 근로자 부담 요율 검색 초안. 공식 공단 고시로 최종 확인 필수.
-- seeds/는 마이그레이션이 아니다(conftest 자동적용 대상 아님) — 운영 DB에 수동·승인 후 적용.
--
-- 출처(검증 필요): nodong.kr·4insure.or.kr·brunch/hrsideteam 2026 요율 정리.
-- ⚠️ 스키마 한계: 장기요양보험(근로자 ~0.4724%)·최저임금(시급 10,320원) 컬럼 없음.
--    정확 계산 위해 후속 마이그레이션으로 long_term_care_rate·minimum_wage_hourly 컬럼 추가 권장.
--    현재 health_rate는 건강보험만(장기요양 미포함).

INSERT INTO labor_rate_set (
  id, tenant_id, effective_from,
  pension_rate, health_rate, employment_rate,
  overtime_premium, night_premium, holiday_premium,
  weekly_holiday_threshold_hours, daily_regular_hours
) VALUES (
  gen_random_uuid(), NULL, '2026-01-01',
  0.0475,    -- 국민연금 근로자(총 9.5%)
  0.03595,   -- 건강보험 근로자(총 7.19%) — ⚠️ 장기요양 별도
  0.009,     -- 고용보험 근로자(실업급여)
  0.5,       -- 연장 가산(통상임금 ×1.5)
  0.5,       -- 야간 가산
  0.5,       -- 휴일 가산
  15,        -- 주휴 발생 기준(주 15h)
  8          -- 1일 소정근로
);
