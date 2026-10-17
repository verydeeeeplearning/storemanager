import { describe, expect, it } from 'vitest';

import {
  CUSTOMER_RESOLUTION_CODES,
  HUMAN_AUTHORSHIP,
  MANUAL_RESPONSE_KINDS,
  allowedResolutionCodes,
  attestationBody,
  bodyDigest,
  customerReplyStage,
  draftBody,
  latestDraft,
  parseCustomerReplyContext,
  resolutionLockReason,
  resolveBody,
  type CustomerReplyContext,
} from './customer-reply';
import { featureMutation } from './manager-bff';

/**
 * 문의 답변 판정 (PLAN_54 C7 Phase 4).
 *
 * 🔴 여기서 가장 중요한 것은 **도메인이 막는 것을 화면이 미리 아는가** 다. 이 레포는
 *    모든 동의에 철회 버튼을 달았다가 백엔드가 주체 본인만 허용해 100% 실패하는 버튼을
 *    만든 적이 있다.
 */

const NOW = new Date('2026-08-23T01:00:00Z');
const REF = 'redacted:8f2c1a90-0000-4000-8000-000000000001';

const PAYLOAD = {
  caseId: 'case-1',
  caseType: 'inquiry',
  state: 'draft_ready',
  version: 4,
  channelRefs: ['naver_review'],
  interactions: [{ channel: 'kakao', occurredAt: '2026-08-22T01:00:00Z' }],
  drafts: [
    { version: 1, channel: 'naver_review' },
    { version: 2, channel: 'kakao' },
  ],
  manualPublishAttestations: [],
  providerReceipts: [],
};

function context(overrides: Partial<CustomerReplyContext> = {}): CustomerReplyContext {
  const parsed = parseCustomerReplyContext(PAYLOAD);
  if (!parsed) throw new Error('fixture must parse');
  return { ...parsed, ...overrides };
}

describe('parseCustomerReplyContext', () => {
  it('🔴 채널을 백엔드가 보는 두 곳에서 모은다', () => {
    // `customer_cases.py:657` — `channel_refs` 이거나 상호작용의 채널이어야 한다.
    // 한쪽만 읽으면 점주가 고른 채널이 통째로 422 가 된다.
    expect(context().channels).toEqual(['naver_review', 'kakao']);
  });

  it('초안은 판번호와 채널을 함께 읽는다', () => {
    expect(context().drafts).toEqual([
      { version: 1, channel: 'naver_review' },
      { version: 2, channel: 'kakao' },
    ]);
    expect(latestDraft(context())).toEqual({ version: 2, channel: 'kakao' });
  });

  it('🔒 버전·상태·id 중 하나라도 없으면 null 이다 — 조치를 열지 않는다', () => {
    expect(parseCustomerReplyContext({ ...PAYLOAD, version: undefined })).toBeNull();
    expect(parseCustomerReplyContext({ ...PAYLOAD, state: '' })).toBeNull();
    expect(parseCustomerReplyContext(null)).toBeNull();
  });

  it('전달된 영수증이 있으면 그 사실을 싣는다', () => {
    const parsed = parseCustomerReplyContext({
      ...PAYLOAD,
      providerReceipts: [{ state: 'accepted' }, { state: 'delivered' }],
    });
    expect(parsed?.hasProviderDelivery).toBe(true);
    // `accepted` 는 전달이 아니다 — 접수만 된 것이다.
    expect(
      parseCustomerReplyContext({ ...PAYLOAD, providerReceipts: [{ state: 'accepted' }] })
        ?.hasProviderDelivery,
    ).toBe(false);
  });
});

describe('종결 사유는 도메인 게이트를 따른다', () => {
  it('🔴 근거가 없으면 답변류 넷이 잠긴다', () => {
    // `customer_case.py:766` — answered·corrected·replaced_manually·refunded_manually 는
    // 게시 진술이나 전달 영수증을 요구한다. 보여 주면 눌러 봐야 422 다.
    expect(allowedResolutionCodes(context())).toEqual(['invalid']);
    expect(resolutionLockReason(context())).toContain('기록하기 전에는');
  });

  it('🔴 게시 진술만으로는 답변류가 열리지 않는다 — 고객 회신이 기록돼야 한다', () => {
    // `resolve_customer_case` 는 마지막 응답 뒤에 고객 채널로 들어온 상호작용이 없으면
    // answered·corrected·replaced_manually·refunded_manually 를 422 로 거절한다.
    const waiting = context({ hasManualAttestation: true, state: 'waiting_customer' });
    expect(allowedResolutionCodes(waiting)).toEqual(['no_response', 'invalid']);
    expect(resolutionLockReason(waiting)).toContain('고객 회신');
  });

  it('고객 회신이 기록되면 답변류가 열린다', () => {
    const confirmed = context({
      hasManualAttestation: true,
      customerRepliedSinceResponse: true,
    });
    expect(allowedResolutionCodes(confirmed)).toEqual([
      'answered',
      'corrected',
      'replaced_manually',
      'refunded_manually',
      'invalid',
    ]);
    expect(resolutionLockReason(confirmed)).toBeNull();
  });

  it('🔒 고객 회신 없음은 회신 대기 상태에서만 고를 수 있다', () => {
    expect(allowedResolutionCodes(context({ state: 'waiting_customer' }))).toContain('no_response');
    expect(allowedResolutionCodes(context({ state: 'draft_ready' }))).not.toContain('no_response');
  });

  it('여섯 가지가 전부 설명을 갖는다', () => {
    expect(CUSTOMER_RESOLUTION_CODES).toHaveLength(6);
    expect(MANUAL_RESPONSE_KINDS).toHaveLength(2);
    expect(CUSTOMER_RESOLUTION_CODES.every((code) => code.hint.length > 0)).toBe(true);
  });
});

describe('고객 회신 확인 (마지막 응답 뒤의 고객 채널 상호작용)', () => {
  const RESPONDED = {
    ...PAYLOAD,
    state: 'waiting_customer',
    interactions: [
      { direction: 'inbound', channel: 'kakao', occurredAt: '2026-08-22T01:00:00Z' },
    ],
    manualPublishAttestations: [
      { externalReference: 'manual:1', publishedAt: '2026-08-22T03:00:00Z' },
    ],
  };

  it('응답 뒤에 들어온 고객 상호작용이 없으면 거짓이다', () => {
    expect(parseCustomerReplyContext(RESPONDED)?.customerRepliedSinceResponse).toBe(false);
  });

  it('응답 뒤에 고객 채널로 들어온 상호작용이 있으면 참이다', () => {
    const replied = parseCustomerReplyContext({
      ...RESPONDED,
      interactions: [
        ...RESPONDED.interactions,
        { direction: 'inbound', channel: 'kakao', occurredAt: '2026-08-22T04:00:00Z' },
      ],
    });
    expect(replied?.customerRepliedSinceResponse).toBe(true);
  });

  it('🔒 내부 사실 확인 답변과 우리가 보낸 상호작용은 고객 회신이 아니다', () => {
    const noise = parseCustomerReplyContext({
      ...RESPONDED,
      interactions: [
        ...RESPONDED.interactions,
        { direction: 'inbound', channel: 'internal_fact_response:staff', occurredAt: '2026-08-22T04:00:00Z' },
        { direction: 'inbound', channel: 'internal_fact_response_evidence', occurredAt: '2026-08-22T04:00:00Z' },
        { direction: 'outbound', channel: 'kakao', occurredAt: '2026-08-22T04:00:00Z' },
      ],
    });
    expect(noise?.customerRepliedSinceResponse).toBe(false);
  });

  it('응답을 기록하지 않았다면 항상 거짓이다', () => {
    expect(parseCustomerReplyContext(PAYLOAD)?.customerRepliedSinceResponse).toBe(false);
  });

  it('전달 영수증의 시각도 마지막 응답으로 센다', () => {
    const delivered = parseCustomerReplyContext({
      ...PAYLOAD,
      interactions: [
        { direction: 'inbound', channel: 'kakao', occurredAt: '2026-08-22T01:00:00Z' },
        { direction: 'inbound', channel: 'kakao', occurredAt: '2026-08-22T02:00:00Z' },
      ],
      providerReceipts: [{ state: 'delivered', occurredAt: '2026-08-22T03:00:00Z' }],
    });
    expect(delivered?.customerRepliedSinceResponse).toBe(false);
  });
});

describe('customerReplyStage', () => {
  it('초안이 없으면 초안부터', () => {
    expect(customerReplyStage(context({ drafts: [] }))).toBe('draft');
  });

  it('초안은 있고 근거가 없으면 기록부터', () => {
    expect(customerReplyStage(context())).toBe('attest');
  });

  it('근거가 있으면 종결로', () => {
    expect(customerReplyStage(context({ hasManualAttestation: true }))).toBe('resolve');
  });

  it('종결된 문의에는 더 할 일이 없다', () => {
    expect(customerReplyStage(context({ state: 'resolved' }))).toBe('done');
  });
});

describe('본문이 BFF 검증을 통과한다', () => {
  it('🔴 초안 본문', async () => {
    const body = draftBody({
      version: 4,
      channel: 'kakao',
      bodyRef: REF,
      bodySha256: await bodyDigest('  답변합니다  '),
      now: NOW,
    });
    expect(featureMutation('customer-draft', body)).not.toBeNull();
    // 🔒 사람이 쓴 초안에 모델 버전을 지어내지 않는다.
    expect(body.brandVoiceVersion).toBe(HUMAN_AUTHORSHIP);
    expect(body.modelOrRuleVersion).toBe(HUMAN_AUTHORSHIP);
  });

  it('🔴 게시 진술은 초안 하나를 판번호·채널 함께 가리킨다', () => {
    const draft = latestDraft(context());
    expect(draft).not.toBeNull();
    const body = attestationBody({
      version: 4,
      draft: draft!,
      externalReference: 'https://example.test/review/1',
      action: 'publish',
      now: NOW,
    });
    expect(featureMutation('customer-manual-attestation', body)).not.toBeNull();
    expect(body.draftVersion).toBe(2);
    // 채널을 따로 짐작하면 *"2판을 네이버로 전했다"* 같은 어긋난 기록이 남는다.
    expect(body.channel).toBe('kakao');
  });

  it('🔴 종결 본문', () => {
    const body = resolveBody({ version: 4, code: 'answered', humanAttestationRef: REF, now: NOW });
    expect(featureMutation('customer-resolve', body)).not.toBeNull();
  });

  it('🔒 양성 대조 — 검증기는 아무 본문이나 받지 않는다', () => {
    expect(featureMutation('customer-draft', { expectedVersion: 1 })).toBeNull();
    expect(
      featureMutation(
        'customer-resolve',
        resolveBody({ version: 1, code: 'closed', humanAttestationRef: REF, now: NOW }),
      ),
    ).toBeNull();
  });
});

describe('bodyDigest', () => {
  it('🔴 백엔드와 같은 문자열을 해시한다 — 앞뒤 공백을 먼저 다듬는다', async () => {
    // `redacted_summary.py:87` 의 `normalize_summary_body` 가 `strip()` 한 뒤 해시한다.
    // 여기서 안 다듬으면 두 값이 갈리는데 **아무도 대조하지 않으므로 조용히 어긋난다.**
    expect(await bodyDigest('  답변합니다  ')).toBe(await bodyDigest('답변합니다'));
  });

  it('소문자 64자리 sha256 이다 — 계약이 그 모양만 받는다', async () => {
    expect(await bodyDigest('답변합니다')).toMatch(/^[0-9a-f]{64}$/);
  });
});

describe('재오픈 본문 (customer-reopen)', () => {
  const REOPEN = {
    expectedVersion: 5,
    channel: 'kakao',
    redactedBodyRef: REF,
    sourceRef: 'inquiry:case-1:reply',
    occurredAt: '2026-08-23T01:00:00Z',
  };

  it('고객 회신 본문은 신호 없이 BFF 검사를 지난다', () => {
    expect(featureMutation('customer-reopen', REOPEN)).not.toBeNull();
    expect(
      featureMutation('customer-reopen', { ...REOPEN, externalMessageId: 'kakao-msg-1' }),
    ).not.toBeNull();
  });

  it('🔒 본문이 신호를 고르려 하면 BFF 에서 막힌다 — 신호는 서버가 유도한다', () => {
    expect(
      featureMutation('customer-reopen', { ...REOPEN, reopenSignalRef: 'customer_reply:anything' }),
    ).toBeNull();
  });
});
