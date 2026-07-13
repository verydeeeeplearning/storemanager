-- ⚠️ DRAFT — 사람 검증·승인 후 적재 (maker(검색 초안)≠checker(승인)). PLAN_36 §7.2.
-- 2026년 공식자료 기반 검토 패키지 초안. 독립 노무 검토자가 같은 digest를 승인하기 전 사용 불가.
-- seeds/는 마이그레이션이 아니다. 운영은 승인 번들을 migration job의 LAB-01 loader로만 적재한다.
-- 출시 게이트: readiness manifest 'lab01_calc_accuracy'가 노무사 사인오프 전 release_claim을 차단한다.
--
-- 검토 패키지: docs/release/lab01/2026-review-package.json
-- SHA-256: 84915cfa9346f46a006ced03f76f8727fe0c11b8b0ae7d8f8d9b79d6f62e9174

INSERT INTO labor_rate_set (
  id, tenant_id, effective_from,
  pension_rate, health_rate, employment_rate,
  overtime_premium, night_premium, holiday_premium,
  weekly_holiday_threshold_hours, daily_regular_hours,
  long_term_care_rate, minimum_wage_hourly,
  annual_leave_min_attendance_rate, severance_min_service_days,
  effective_to, source_url, source_sha256, review_status, reviewed_by, reviewed_at
) VALUES (
  gen_random_uuid(), NULL, '2026-01-01',
  0.0475,    -- 국민연금 근로자(총 9.5%)
  0.03595,   -- 건강보험 근로자(총 7.19%) — 장기요양 별도(아래 컬럼)
  0.009,     -- 고용보험 근로자(실업급여)
  0.5,       -- 연장 가산(통상임금 ×1.5)
  0.5,       -- 야간 가산
  0.5,       -- 휴일 8h 이내 가산(초과분은 +연장가산 = 1.0)
  15,        -- 주휴 발생 기준(주 15h)
  8,         -- 1일 소정근로
  0.004724,  -- 건강보험 근로자부담 × 장기요양보험료율 환산
  10320,     -- 2026 최저임금 시급(원)
  0.8,       -- ⚠️DRAFT 연차 출근율 임계 — 노무사 승인 전 운영 적재 금지
  365,       -- ⚠️DRAFT 퇴직급여 계속근로일 임계 — 노무사 승인 전 운영 적재 금지
  '2026-12-31',
  'https://github.com/verydeeeeplearning/storemanager/blob/main/docs/release/lab01/2026-review-package.json',
  '84915cfa9346f46a006ced03f76f8727fe0c11b8b0ae7d8f8d9b79d6f62e9174',
  'draft', NULL, NULL
);
