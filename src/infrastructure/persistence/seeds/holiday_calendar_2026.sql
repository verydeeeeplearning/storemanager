-- ⚠️ DRAFT — 사람 검증·승인 후 적재 (maker(검색 초안)≠checker(승인)). PLAN_36 §7.2.
-- 2026년 대한민국 관공서 공휴일 + 근로자의날(5/1) 검색 초안. 공식 관보/대체공휴일 확정 필수.
-- seeds/는 마이그레이션이 아니다 — 운영 DB(전역 tenant_id NULL)에 service_role로 수동·승인 후 적용.
-- 출시 게이트: readiness manifest 'lab01_calc_accuracy'가 노무사 사인오프 전 release_claim을 차단한다.
-- kind: public(관공서 공휴일 — 유급휴일 §55②, 5인 이상만) | laborers_day(근로자의날 — 규모 무관 특례).
-- ⚠️ 대체공휴일·임시공휴일은 관보 확정 후 추가 필요(아래는 확정 전 초안).

INSERT INTO holiday_calendar (id, tenant_id, calendar_date, kind, label) VALUES
  (gen_random_uuid(), NULL, '2026-01-01', 'public',       '신정'),
  (gen_random_uuid(), NULL, '2026-02-16', 'public',       '설날 연휴'),
  (gen_random_uuid(), NULL, '2026-02-17', 'public',       '설날'),
  (gen_random_uuid(), NULL, '2026-02-18', 'public',       '설날 연휴'),
  (gen_random_uuid(), NULL, '2026-03-01', 'public',       '삼일절'),
  (gen_random_uuid(), NULL, '2026-05-01', 'laborers_day', '근로자의날'),
  (gen_random_uuid(), NULL, '2026-05-05', 'public',       '어린이날'),
  (gen_random_uuid(), NULL, '2026-05-24', 'public',       '부처님오신날'),
  (gen_random_uuid(), NULL, '2026-06-06', 'public',       '현충일'),
  (gen_random_uuid(), NULL, '2026-08-15', 'public',       '광복절'),
  (gen_random_uuid(), NULL, '2026-09-24', 'public',       '추석 연휴'),
  (gen_random_uuid(), NULL, '2026-09-25', 'public',       '추석'),
  (gen_random_uuid(), NULL, '2026-09-26', 'public',       '추석 연휴'),
  (gen_random_uuid(), NULL, '2026-10-03', 'public',       '개천절'),
  (gen_random_uuid(), NULL, '2026-10-09', 'public',       '한글날'),
  (gen_random_uuid(), NULL, '2026-12-25', 'public',       '성탄절');
