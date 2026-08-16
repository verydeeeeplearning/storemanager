import { describe, expect, it } from 'vitest';

import {
  campaignGetTarget,
  campaignPostTarget,
  dossierGetTarget,
  dossierPostTarget,
  incidentPostTarget,
  isNormalizedPath,
  orderProposalGetTarget,
  orderProposalPostTarget,
} from '@/lib/manager-catchall-routes';

/**
 * catch-all BFF 라우트의 **경로 허용목록** (PLAN_49 M6.4).
 *
 * 🔒 catch-all 이 받은 조각을 그대로 업스트림 경로에 이어 붙이면, 그 라우트는
 *    "우리 세션을 붙여 백엔드 아무 데나 부르는 프록시"가 된다 — `onboarding-routes.ts`
 *    가 이미 적어 둔 위험이다. 그런데 이 4종은 그 허용목록 없이 라우트 안에 인라인으로
 *    흩어져 있었고 **단위 검증이 0건**이었다(§7.5 무검증 30건).
 *
 * 🔴 그 상태에서 실제 주입이 하나 있었다(2026-08-17 실측). `document:approved:` ref 의
 *    문자 클래스가 `.` 와 `/` 를 둘 다 받아서, `%2f` 로 인코딩해 보내면
 *    `new URL()`(`manager-bff.ts:748`)이 `..` 를 접어 **다른 기능 표면**을 겨눈다:
 *      `document:approved:%2f..%2f..%2f..%2f..%2fmanager%2fpolicies`
 *        → `/v1/grants/manager/policies/select`
 *    세그먼트 단위 검사로는 못 막는다 — Next 가 디코드한 뒤라 `..` 가 **한 조각 안**에 있다.
 *    그래서 방어는 조립된 경로가 **정규화로 접히지 않는가**로 세운다.
 */

const CASE = '11111111-1111-4111-8111-111111111111';
const OTHER = '22222222-2222-4222-8222-222222222222';

describe('경로 정규화 불변식', () => {
  it('접히는 경로를 거부한다', () => {
    expect(isNormalizedPath('/v1/grants/dossiers/x/select')).toBe(true);
    expect(isNormalizedPath('/v1/a/../b')).toBe(false);
    expect(isNormalizedPath('/v1/a/./b')).toBe(false);
    expect(isNormalizedPath('/v1//b')).toBe(false);
    expect(isNormalizedPath('v1/b')).toBe(false);
  });

  it('🔒 통과한 경로는 URL 해석에서 움직이지 않는다', () => {
    // 이 대조가 없으면 "정규화됨"의 정의가 우리 머릿속에만 있다.
    // 단방향 계약이다: 통과 ⇒ 안 접힘. 역은 성립하지 않는다 — 아래 참조.
    for (const path of ['/v1/a/b', '/v1/a/../b', '/v1/a/./b', '/v1//b']) {
      const resolved = new URL(`https://api.invalid${path}`).pathname;
      if (isNormalizedPath(path)) expect(resolved, `${path} 이 움직였다`).toBe(path);
    }
  });

  it('🔒 URL 보다 엄격한 지점을 명시한다 — 빈 세그먼트', () => {
    // `new URL` 은 `//` 를 접지 않는다. 그래도 거부한다: 업스트림에 `//` 를 보내는 것은
    // 우리가 의도한 경로가 아니고, 프레임워크마다 다르게 해석한다.
    expect(new URL('https://api.invalid/v1//b').pathname).toBe('/v1//b');
    expect(isNormalizedPath('/v1//b')).toBe(false);
  });
});

describe('준비실(dossier) 경로', () => {
  it('단건 조회', () => {
    expect(dossierGetTarget([CASE])).toBe(`/v1/grants/dossiers/${CASE}`);
    expect(dossierGetTarget([])).toBeNull();
    expect(dossierGetTarget([CASE, 'answers'])).toBeNull();
    expect(dossierGetTarget(['not-a-uuid'])).toBeNull();
  });

  it('알려진 변경만 통과한다', () => {
    expect(dossierPostTarget([CASE, 'answers'])).toEqual({
      path: `/v1/grants/dossiers/${CASE}/answers`,
      kind: 'dossier-answers',
    });
    expect(dossierPostTarget([CASE, 'review'])?.kind).toBe('dossier-review');
    expect(dossierPostTarget([CASE, 'demolish'])).toBeNull();
    expect(dossierPostTarget([CASE])).toBeNull();
  });

  it('문서 선택은 승인된 ref 만 받는다', () => {
    expect(dossierPostTarget([CASE, 'documents', 'document:approved:business-registration', 'select'])).toEqual({
      path: `/v1/grants/dossiers/${CASE}/documents/document:approved:business-registration/select`,
      kind: 'dossier-version',
    });
    expect(dossierPostTarget([CASE, 'documents', 'raw:ssn:secret', 'select'])).toBeNull();
    expect(dossierPostTarget([CASE, 'documents', 'document:approved:x', 'commit'])).toBeNull();
  });

  it('🔴 경로 주입이 죽는다 — 인코딩된 상위 이동', () => {
    // Next 는 `%2f` 를 디코드해서 넘기므로 조각 **안에** `../` 가 들어온다.
    const injected = 'document:approved:/../../../../manager/policies';
    expect(dossierPostTarget([CASE, 'documents', injected, 'select'])).toBeNull();

    // 양성 대조: 이 조각이 방어 없이는 실제로 다른 표면에 착지한다.
    const naive = `/v1/grants/dossiers/${CASE}/documents/${injected}/select`;
    expect(new URL(`https://api.invalid${naive}`).pathname).toBe('/v1/grants/manager/policies/select');
  });

  it('🔴 ref 길이 상한을 지킨다', () => {
    const long = `document:approved:${'a'.repeat(500)}`;
    expect(dossierPostTarget([CASE, 'documents', long, 'select'])).toBeNull();
  });
});

describe('발주안(order proposal) 경로', () => {
  it('단건 조회', () => {
    expect(orderProposalGetTarget([CASE])).toBe(`/v1/order-proposals/${CASE}`);
    expect(orderProposalGetTarget([CASE, 'versions'])).toBeNull();
    expect(orderProposalGetTarget(['../admin'])).toBeNull();
  });

  it('알려진 변경만 통과한다', () => {
    expect(orderProposalPostTarget([CASE, 'versions'])).toEqual({
      path: `/v1/order-proposals/${CASE}/versions`,
      kind: 'order-version',
    });
    expect(orderProposalPostTarget([CASE, 'arrival-events'])?.kind).toBe('order-arrival');
    expect(orderProposalPostTarget([CASE, 'delete'])).toBeNull();
    expect(orderProposalPostTarget([CASE, 'versions', 'extra'])).toBeNull();
  });
});

describe('사고(incident) 경로', () => {
  it('알려진 변경만 통과한다', () => {
    expect(incidentPostTarget(CASE, ['acknowledge'])).toEqual({
      path: `/v1/incidents/${CASE}/acknowledge`,
      kind: 'incident-acknowledge',
    });
    expect(incidentPostTarget(CASE, ['reopen'])?.kind).toBe('incident-reopen');
    expect(incidentPostTarget(CASE, ['destroy'])).toBeNull();
    expect(incidentPostTarget('not-a-uuid', ['acknowledge'])).toBeNull();
  });

  it('절차 완료는 세그먼트 모양을 지킨다', () => {
    expect(incidentPostTarget(CASE, ['steps', 'step-1', 'complete'])).toEqual({
      path: `/v1/incidents/${CASE}/steps/step-1/complete`,
      kind: 'incident-step',
    });
    expect(incidentPostTarget(CASE, ['steps', 'step-1'])).toBeNull();
    expect(incidentPostTarget(CASE, ['steps', '..', 'complete'])).toBeNull();
    expect(incidentPostTarget(CASE, ['steps', 'a/b', 'complete'])).toBeNull();
  });
});

describe('캠페인(campaign) 경로', () => {
  it('관찰 기록만 읽는다', () => {
    expect(campaignGetTarget(CASE, 'observations')).toBe(`/v1/growth/campaigns/${CASE}/observations`);
    expect(campaignGetTarget(CASE, 'manual-result-attestations')).toBeNull();
    expect(campaignGetTarget('../x', 'observations')).toBeNull();
  });

  it('수기 결과 보고만 쓴다', () => {
    expect(campaignPostTarget(OTHER, 'manual-result-attestations')).toEqual({
      path: `/v1/growth/campaigns/${OTHER}/manual-result-attestations`,
      kind: 'campaign-manual-result',
    });
    expect(campaignPostTarget(OTHER, 'observations')).toBeNull();
  });
});

describe('🔒 공허한 통과 방지', () => {
  it('모든 해소 결과는 정규화된 경로다', () => {
    const resolved = [
      dossierGetTarget([CASE]),
      dossierPostTarget([CASE, 'answers'])?.path,
      dossierPostTarget([CASE, 'documents', 'document:approved:x', 'select'])?.path,
      orderProposalGetTarget([CASE]),
      orderProposalPostTarget([CASE, 'versions'])?.path,
      incidentPostTarget(CASE, ['acknowledge'])?.path,
      incidentPostTarget(CASE, ['steps', 's1', 'complete'])?.path,
      campaignGetTarget(CASE, 'observations'),
      campaignPostTarget(CASE, 'manual-result-attestations')?.path,
    ];
    expect(resolved.filter(Boolean)).toHaveLength(9);
    for (const path of resolved) {
      expect(path && isNormalizedPath(path), `접히는 경로: ${path}`).toBe(true);
    }
  });
});
