import { describe, expect, it } from 'vitest';

import {
  CONSENT_PAGE_SIZE,
  filterConsents,
  pageOf,
  purposesIn,
  type ConsentRecord,
} from '@/lib/consent-filter';

/**
 * 고객 동의 기록의 **추림과 쪽 나눔** (PLAN_59 Phase 7 · 리뷰 A-01).
 *
 * 🔴 화면이 99행을 통째로 쏟아 냈고 필터·페이지 나눔이 하나도 없었다.
 * 🔒 시계를 주입해서 잰다 — 안에서 `new Date()` 를 부르면 이 테스트가 오늘 날짜에
 *    매달리고, **하루 중 어느 시각에 도는지에 따라** 결과가 달라진다.
 */

const NOW = new Date('2026-08-26T03:00:00Z');

function record(overrides: Partial<ConsentRecord> = {}): ConsentRecord {
  return {
    id: `c-${Math.abs(hash(JSON.stringify(overrides)))}`,
    subject_id: 'subject-1',
    purpose: 'attendance_tracking',
    channel: 'web',
    version: 'v1',
    status: 'granted',
    recorded_at: '2026-08-25T00:00:00Z',
    ...overrides,
  };
}

/** 🔒 `Math.random()` 을 쓰지 않는다 — 같은 입력이 같은 id 를 내야 한다. */
function hash(value: string): number {
  let out = 0;
  for (const ch of value) out = (out * 31 + ch.charCodeAt(0)) | 0;
  return out;
}

const ALL: ConsentRecord[] = [
  record({ id: 'a', purpose: 'attendance_tracking', recorded_at: '2026-08-25T00:00:00Z' }),
  record({ id: 'b', purpose: 'photo_evidence', recorded_at: '2026-08-01T00:00:00Z' }),
  record({ id: 'c', purpose: 'photo_evidence', recorded_at: '2026-05-01T00:00:00Z' }),
  record({ id: 'd', purpose: 'marketing_messages', status: 'revoked', recorded_at: '2026-08-20T00:00:00Z' }),
];

describe('purposesIn', () => {
  it('목록에 실제로 있는 목적만 돌려준다', () => {
    // 🔒 우리가 아는 8종을 나열하면 0건짜리 선택지가 생기고, 그것을 고른 사용자는
    //    빈 결과를 **필터 고장**으로 읽는다.
    expect(purposesIn(ALL)).toEqual(['attendance_tracking', 'marketing_messages', 'photo_evidence']);
  });

  it('빈 목록에는 선택지도 없다', () => {
    expect(purposesIn([])).toEqual([]);
  });
});

describe('filterConsents', () => {
  it('아무것도 안 고르면 그대로 통과한다 (음성 대조)', () => {
    const kept = filterConsents(ALL, { purpose: 'all', period: 'all', status: 'all' }, NOW);
    expect(kept).toHaveLength(ALL.length);
  });

  it('목적으로 추린다', () => {
    const kept = filterConsents(ALL, { purpose: 'photo_evidence', period: 'all', status: 'all' }, NOW);
    expect(kept.map((r) => r.id)).toEqual(['b', 'c']);
  });

  it('기간으로 추린다', () => {
    const week = filterConsents(ALL, { purpose: 'all', period: '7d', status: 'all' }, NOW);
    expect(week.map((r) => r.id)).toEqual(['a', 'd']);
    const quarter = filterConsents(ALL, { purpose: 'all', period: '90d', status: 'all' }, NOW);
    expect(quarter.map((r) => r.id)).toEqual(['a', 'b', 'd']);
  });

  it('상태로 추린다 — 철회된 것과 살아 있는 것', () => {
    const revoked = filterConsents(ALL, { purpose: 'all', period: 'all', status: 'revoked' }, NOW);
    expect(revoked.map((r) => r.id)).toEqual(['d']);
    const granted = filterConsents(ALL, { purpose: 'all', period: 'all', status: 'granted' }, NOW);
    expect(granted.map((r) => r.id)).toEqual(['a', 'b', 'c']);
  });

  it('🔒 시각을 못 읽은 기록을 조용히 버리지 않는다', () => {
    /*
      ⚠️ 버리면 그 기록이 화면에서 **사라지고**, 사라진 것은 아무 신호도 내지 않는다.
         동의 기록에서 그것은 *"동의한 적 없음"* 으로 읽힌다.
    */
    const broken = record({ id: 'x', recorded_at: '알 수 없음' });
    const kept = filterConsents([...ALL, broken], { purpose: 'all', period: '7d', status: 'all' }, NOW);
    expect(kept.map((r) => r.id)).toContain('x');
  });

  it('🔒 경계는 포함이다 — 딱 7일 전 기록은 남는다', () => {
    const edge = record({ id: 'edge', recorded_at: new Date(NOW.getTime() - 7 * 24 * 3600 * 1000).toISOString() });
    const justOutside = record({
      id: 'out',
      recorded_at: new Date(NOW.getTime() - 7 * 24 * 3600 * 1000 - 1000).toISOString(),
    });
    const kept = filterConsents([edge, justOutside], { purpose: 'all', period: '7d', status: 'all' }, NOW);
    expect(kept.map((r) => r.id)).toEqual(['edge']);
  });
});

describe('pageOf', () => {
  const many = Array.from({ length: 47 }, (_, index) => record({ id: `r${index}` }));

  it('한 쪽 분량과 범위를 말한다', () => {
    const first = pageOf(many, 1);
    expect(first.items).toHaveLength(CONSENT_PAGE_SIZE);
    expect(first.range).toBe('1–20');
    expect(first.pageCount).toBe(3);
    expect(first.total).toBe(47);
  });

  it('마지막 쪽은 남은 만큼만', () => {
    const last = pageOf(many, 3);
    expect(last.items).toHaveLength(7);
    expect(last.range).toBe('41–47');
  });

  it('🔒 범위를 벗어난 쪽은 빈 화면이 아니라 마지막 쪽으로 접힌다', () => {
    // 🔴 필터를 좁히면 지금 쪽이 범위를 벗어난다. 그때 빈 목록을 내면 **자료가 없는 것**
    //    처럼 보이고, 사용자는 필터가 아니라 자료를 의심한다.
    expect(pageOf(many, 99).page).toBe(3);
    expect(pageOf(many, 0).page).toBe(1);
    expect(pageOf(many, -5).page).toBe(1);
  });

  it('0건이면 범위를 지어내지 않는다', () => {
    const empty = pageOf([], 1);
    expect(empty.range).toBeNull();
    expect(empty.pageCount).toBe(1);
    expect(empty.total).toBe(0);
  });

  it('1건이면 `1–1` 이 아니라 `1` 이다', () => {
    expect(pageOf([record()], 1).range).toBe('1');
  });
});
