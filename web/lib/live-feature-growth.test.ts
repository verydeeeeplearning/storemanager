import { describe, expect, it } from 'vitest';

import { parseLiveFeature } from './live-feature-types';

/**
 * `social`(GRO-02) · `location`(INT-03) 표면의 live 배선 — PLAN_47 Phase 3.
 *
 *   backend `/v1/growth/social-posts` · `/v1/growth/location-briefs`
 *   BFF     `/api/growth/social-posts` · `/api/growth/location-briefs` (이번에 신설)
 *
 * 🔒 두 응답 모두 `external_effect: false`를 **명시해서** 돌려준다. social은
 * `execution_performed: false`도 함께 싣는다 — "초안까지만, 게시는 하지 않았다"는 선언이다.
 * 이 값이 참으로 오면 우리가 모르는 외부 발행이 일어났다는 뜻이므로 **그리지 않는다.**
 */

const post = (over: Record<string, unknown> = {}) => ({
  id: 'p1', store_id: 's1', channel: 'instagram', caption: '여름 콜드브루 출시',
  hashtags: ['#성수', '#콜드브루'], suggested_hour: 18, status: 'draft',
  scheduled_at: null, published_at: null,
  external_effect: false, execution_performed: false, ...over,
});

// 🔒 실제 `GET /v1/growth/location-briefs` 응답 모양이다. 예전 픽스처는 시나리오 필드
//    (`monthly_sales_krw` 등)를 브리프에 넣어 두어, 실제 응답이 '금액 비공개'로 보이는
//    결함을 시험이 가려 주었다(`[[fixture-guarantees-what-the-test-asserts]]`).
const brief = (over: Record<string, unknown> = {}) => ({
  id: 'l1', store_id: 's1', address: '서울 성동구 성수동',
  payload: {
    competitor_count: 12, footfall_per_day: 600, households: 2_000, avg_rent_krw: 3_000_000,
    source_count: 2, limitation: '유동인구·전환율은 추정치이며 현장 검증이 필요합니다.',
    source_mode: 'supplied_facts', data_as_of: '2025-12-31',
    sources: [
      { source: 'supplied:semas', observed_on: '2026-03-01' },
      { source: 'supplied:molit', observed_on: '2025-12-31' },
    ],
  },
  freshness: { data_as_of: '2025-12-31', age_days: 283, stale: false, date_coverage: 'all' },
  created_at: '2026-08-16T00:00:00Z', external_effect: false, ...over,
});

const listing = (items: unknown[]) => ({ status: 'ok', items });

describe('social surface (GRO-02)', () => {
  it('projects drafts into cards', () => {
    const view = parseLiveFeature('social', listing([post(), post({ id: 'p2', status: 'scheduled' })]));
    expect(view).not.toBeNull();
    expect(view!.cards).toHaveLength(2);
  });

  it('🔒 refuses a post that claims an external effect', () => {
    // 우리가 모르는 외부 발행이 일어났다는 뜻이다 — 조용히 그리면 안 된다.
    expect(parseLiveFeature('social', listing([post({ external_effect: true })]))).toBeNull();
  });

  it('🔒 refuses a post that claims execution was performed', () => {
    expect(parseLiveFeature('social', listing([post({ execution_performed: true })]))).toBeNull();
  });

  it('counts scheduled posts separately from drafts', () => {
    const view = parseLiveFeature('social', listing([post(), post({ id: 'p2', status: 'scheduled' })]));
    expect(view!.metrics.find((m) => m.label === '예약')!.value).toBe('1');
  });

  it('accepts an empty list', () => {
    expect(parseLiveFeature('social', listing([])!)!.cards).toHaveLength(0);
  });

  it('refuses prototype payloads', () => {
    expect(parseLiveFeature('social', listing([post({ static_prototype: true })]))).toBeNull();
  });
});

describe('location surface (INT-03)', () => {
  it('projects briefs into cards', () => {
    const view = parseLiveFeature('location', listing([brief()]));
    expect(view).not.toBeNull();
    expect(view!.cards[0].id).toBe('l1');
    expect(JSON.stringify(view!.cards[0])).toContain('성수동');
  });

  it('🔒 refuses a brief that claims an external effect', () => {
    expect(parseLiveFeature('location', listing([brief({ external_effect: true })]))).toBeNull();
  });

  it('refuses a brief with no payload — an address alone is not a brief', () => {
    expect(parseLiveFeature('location', listing([brief({ payload: null })]))).toBeNull();
  });

  it('accepts an empty list', () => {
    expect(parseLiveFeature('location', listing([]))!.cards).toHaveLength(0);
  });

  it('shows the oldest source date, its age and every source with its own date', () => {
    const card = parseLiveFeature('location', listing([brief()]))!.cards[0];
    const text = JSON.stringify(card);
    expect(card.status).toBe('기준일 확인됨');
    expect(text).toContain('자료 기준일 2025년 12월 31일');
    expect(text).toContain('283일 전');
    expect(text).toContain('supplied:semas(2026년 3월 1일)');
    expect(text).toContain('supplied:molit(2025년 12월 31일)');
  });

  it('shows the real brief figures instead of an undisclosed amount', () => {
    const body = parseLiveFeature('location', listing([brief()]))!.cards[0].body;
    expect(body).toContain('600명');
    expect(body).toContain('3,000,000원');
    expect(body).not.toContain('금액 비공개');
  });

  it('flags a stale source and counts it in the metrics and warnings', () => {
    const stale = brief({
      freshness: { data_as_of: '2024-01-15', age_days: 999, stale: true, date_coverage: 'all' },
    });
    const view = parseLiveFeature('location', listing([stale, brief({ id: 'l2' })]))!;
    expect(view.cards[0].status).toBe('오래된 자료');
    expect(view.cards[1].status).toBe('기준일 확인됨');
    expect(view.metrics.find((m) => m.label === '오래된 자료')).toMatchObject({ value: '1', tone: 'warn' });
    expect(view.warnings.join(' ')).toContain('오래된 자료');
  });

  it('🔒 says the date is missing instead of inventing one when no source has a date', () => {
    const undated = brief({
      payload: { ...brief().payload, data_as_of: null, sources: [{ source: 'supplied:semas', observed_on: null }] },
      freshness: { data_as_of: null, age_days: null, stale: null, date_coverage: 'none' },
    });
    const view = parseLiveFeature('location', listing([undated]))!;
    const text = JSON.stringify(view.cards[0]);
    expect(view.cards[0].status).toBe('기준일 없음');
    expect(text).toContain('자료 기준일 없음');
    expect(text).toContain('supplied:semas(기준일 없음)');
    expect(text).not.toContain('일 전');
    expect(view.metrics.find((m) => m.label === '기준일 없음')).toMatchObject({ value: '1', tone: 'warn' });
  });

  it('marks a brief with only some dated sources as partial', () => {
    const partial = brief({
      freshness: { data_as_of: '2026-03-01', age_days: 223, stale: false, date_coverage: 'partial' },
    });
    expect(parseLiveFeature('location', listing([partial]))!.cards[0].status).toBe('일부 기준일 없음');
  });

  it('treats a response without any freshness block as undated', () => {
    const legacy = brief();
    delete (legacy as Record<string, unknown>).freshness;
    const card = parseLiveFeature('location', listing([legacy]))!.cards[0];
    expect(card.status).toBe('기준일 없음');
  });

  it('never prints an unknown coverage code verbatim', () => {
    const odd = brief({ freshness: { data_as_of: null, age_days: null, stale: null, date_coverage: 'weird' } });
    const card = parseLiveFeature('location', listing([odd]))!.cards[0];
    expect(JSON.stringify(card)).not.toContain('weird');
    expect(card.status).toBe('기준일 상태 미상');
  });

  it('reports read-only provenance on both surfaces', () => {
    expect(parseLiveFeature('location', listing([brief()]))!.effectCapability).toBe('READ_ONLY_SURFACE');
    expect(parseLiveFeature('social', listing([post()]))!.effectCapability).toBe('PROPOSAL_ONLY');
  });
});
