import { describe, expect, it } from 'vitest';

import {
  authorLabel,
  parseRedactedSummary,
  summaryIdOf,
} from '@/lib/redacted-summary';

/**
 * 근거 열람의 **세 상태** (PLAN_54 C1 Phase 5 · PLAN_50 D-4).
 *
 * 🔴 백엔드는 **없는 요약에도 200 을 준다**(`resolved:false`) — 404 로 두면 존재 여부가
 *    상태코드로 새어 나가기 때문이다. 그래서 `response.ok` 만 보면 "없음"이 "있음"으로
 *    떨어지고, 화면은 빈 인용구를 그린다.
 */

describe('summaryIdOf', () => {
  it('`redacted:` 참조에서 id 만 뗀다', () => {
    expect(summaryIdOf('redacted:6f3a')).toBe('6f3a');
  });

  it('다른 종류의 참조는 대상이 아니다 — null 이면 화면이 아무것도 안 붙인다', () => {
    expect(summaryIdOf('evidence:cheongsolro9-demo:x')).toBeNull();
    expect(summaryIdOf('incident:abc')).toBeNull();
  });

  it('접두사만 있고 id 가 없으면 대상이 아니다', () => {
    expect(summaryIdOf('redacted:')).toBeNull();
  });
});

describe('parseRedactedSummary', () => {
  it('저장된 문장이 있으면 그 문장을 준다', () => {
    const view = parseRedactedSummary(200, {
      resolved: true,
      body: '냉장고 온도가 12도까지 올라 재료를 옮겼습니다.',
      authorRole: 'staff',
    });
    expect(view).toEqual({
      state: 'ready',
      body: '냉장고 온도가 12도까지 올라 재료를 옮겼습니다.',
      authorRole: 'staff',
    });
  });

  it('🔴 200 + resolved:false 는 **없음**이지 실패가 아니다', () => {
    // 저장소가 생기기 전 에이전트 경로가 만든 참조는 전부 이 상태다. 실패로 접으면
    // 정상 사고가 통째로 고장으로 보인다.
    expect(parseRedactedSummary(200, { resolved: false, id: 'x' })).toEqual({ state: 'absent' });
  });

  it('🔒 resolved:true 인데 본문이 비면 "없음"이 아니라 **못 읽음**이다', () => {
    // 빈 인용구를 그리면 사용자는 아무 일도 없었다고 읽는다.
    expect(parseRedactedSummary(200, { resolved: true, body: '   ' })).toEqual({
      state: 'failed',
      retryable: false,
    });
  });

  it('상류 오류는 실패다 — 재시도 가능 여부를 구분한다', () => {
    expect(parseRedactedSummary(403, {})).toEqual({ state: 'failed', retryable: false });
    expect(parseRedactedSummary(503, {})).toEqual({ state: 'failed', retryable: true });
    expect(parseRedactedSummary(429, {})).toEqual({ state: 'failed', retryable: true });
  });

  it('본문이 JSON 이 아니면 실패다 — 없음으로 접지 않는다', () => {
    expect(parseRedactedSummary(200, null)).toEqual({ state: 'failed', retryable: true });
    expect(parseRedactedSummary(200, [1, 2])).toEqual({ state: 'failed', retryable: true });
  });
});

describe('authorLabel', () => {
  it('아는 역할은 사람 말이 된다', () => {
    expect(authorLabel('staff')).toBe('직원이 작성');
  });

  it('🔒 모르는 역할은 그 줄을 그리지 않는다 — 원문 노출보다 낫다', () => {
    expect(authorLabel('scoped_specialist')).toBeNull();
    expect(authorLabel(null)).toBeNull();
  });
});
