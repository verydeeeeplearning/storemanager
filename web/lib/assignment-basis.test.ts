import { describe, expect, it } from 'vitest';

import { assignmentBasisLabel } from '@/lib/assignment-basis';

/**
 * *"왜 이 사람인가"* 를 사람이 읽는 말로 (PLAN_57 Phase 5).
 *
 * 🔴 근거는 **UTC 로 저장**된다. 그대로 그리면 마감 근무가 오전으로 보이는데, 그 오류는
 *    화면상 완전히 정상으로 읽힌다 — 누구도 *"이 시간이 틀렸다"* 고 눈치채지 못한다
 *    ([[timezone-boundary-defects]]).
 */
describe('자동배정 근거 문구', () => {
  it('🔒 서울 시간으로 그린다', () => {
    // 04:00Z~13:00Z = 서울 13:00~22:00. 마감 근무다.
    expect(
      assignmentBasisLabel('shift:2026-08-25T04:00:00+00:00/2026-08-25T13:00:00+00:00'),
    ).toBe('근무 13:00–22:00');
  });

  it('🔴 자정을 넘는 구간도 시각을 제대로 말한다', () => {
    /*
      UTC 15:00 = 서울 **다음 날** 00:00. 여기가 이 레포가 여덟 자리에서 겪은 경계다.
      ⚠️ 이 문구는 시각만 말하므로 날짜가 넘어간 것 자체는 보이지 않는다 — 그것을 보여
         주는 것은 이 문구의 일이 아니다(업무의 마감일이 이미 그 자리에 있다).
    */
    expect(
      assignmentBasisLabel('shift:2026-08-25T09:00:00+00:00/2026-08-25T15:00:00+00:00'),
    ).toBe('근무 18:00–00:00');
  });

  it('🔒 모르는 모양이면 원문을 띄우지 않는다 — 뜻 없는 글자는 열을 죽인다', () => {
    expect(assignmentBasisLabel('roster#7')).toBeNull();
    expect(assignmentBasisLabel('shift:없는시각/또없음')).toBeNull();
    expect(assignmentBasisLabel('shift:2026-08-25T04:00:00Z')).toBeNull();
    expect(assignmentBasisLabel(null)).toBeNull();
    expect(assignmentBasisLabel('')).toBeNull();
  });

  it('🥇 이 탐침이 무엇이든 만들어 내지는 않는다', () => {
    // 양성 대조 — 위 `null` 들이 "항상 null" 이라서 통과한 것이 아니라는 증거.
    expect(
      assignmentBasisLabel('shift:2026-08-25T00:00:00+00:00/2026-08-25T03:00:00+00:00'),
    ).toBe('근무 09:00–12:00');
  });
});
