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

const brief = (over: Record<string, unknown> = {}) => ({
  id: 'l1', store_id: 's1', address: '서울 성동구 성수동',
  payload: { monthly_sales_krw: 28_400_000, monthly_rent_krw: 3_100_000, assumptions: ['평일 점심형'] },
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

  it('reports read-only provenance on both surfaces', () => {
    expect(parseLiveFeature('location', listing([brief()]))!.effectCapability).toBe('READ_ONLY_SURFACE');
    expect(parseLiveFeature('social', listing([post()]))!.effectCapability).toBe('PROPOSAL_ONLY');
  });
});
