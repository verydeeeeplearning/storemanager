import { describe, expect, it } from 'vitest';

import {
  CUSTOMER_CASE_TYPES,
  CUSTOMER_SENSITIVITIES,
  FACT_REQUEST_PURPOSE,
  FACT_REQUEST_TARGETS,
  SLA_CHOICES,
  factRequestBody,
  factResponseBody,
  factTargetLabel,
  intakeBody,
} from './customer-intake';
import { parseCustomerReplyContext, pendingFactRequests } from './customer-reply';
import { featureMutation } from './manager-bff';

/**
 * 문의 인입·사실확인 판정 (PLAN_54 C7 Phase 5).
 *
 * 🔴 이 묶음이 닫는 결함은 **생산자 0건**이다. 읽는 화면만 있고 여는 화면이 없어서
 *    F08 목록이 늘 비어 있었고, 그 빈 화면은 *"문의가 없다"* 로 읽혔다.
 */

const NOW = new Date('2026-08-23T01:00:00Z');
// ⚠️ 실제 매장 id 를 쓴다. `11111111-…` 은 **RFC UUID 가 아니라**(변형 자리가 `1`)
//    BFF 의 `uuid` 검사를 통과하지 못한다 — 그 값은 이 레포에서 테넌트 id 다.
const STORE = '22222222-2222-4222-8222-222222222222';
const REF = 'redacted:8f2c1a90-0000-4000-8000-000000000001';

describe('문의 등록 본문', () => {
  it('🔴 BFF 검증을 통과한다', () => {
    const body = intakeBody({
      storeId: STORE,
      caseType: 'inquiry',
      channelRef: '매장 전화',
      sourceRef: 'manual:abc',
      redactedBodyRef: REF,
      sensitivity: 'sensitive',
      slaHours: 24,
      now: NOW,
    });
    expect(featureMutation('customer-intake', body)).not.toBeNull();
  });

  it('답변 기한은 접수 시각보다 뒤다', () => {
    const body = intakeBody({
      storeId: STORE,
      caseType: 'inquiry',
      channelRef: '전화',
      sourceRef: 'manual:abc',
      redactedBodyRef: REF,
      sensitivity: 'normal',
      slaHours: 4,
      now: NOW,
    });
    expect(Date.parse(String(body.slaDueAt))).toBe(NOW.getTime() + 4 * 3_600_000);
  });

  it('🔒 격리 원문 참조를 브라우저에서 실을 수 없다', () => {
    // 그것은 커넥터가 원문을 격리 저장했을 때 쓰는 참조다. 브라우저가 임의 문자열을
    // 실을 수 있으면 "원문이 격리돼 있다" 는 주장이 근거 없이 만들어진다.
    const body = intakeBody({
      storeId: STORE,
      caseType: 'inquiry',
      channelRef: '전화',
      sourceRef: 'manual:abc',
      redactedBodyRef: REF,
      sensitivity: 'normal',
      slaHours: 24,
      now: NOW,
    });
    expect(body).not.toHaveProperty('rawQuarantineRef');
    expect(
      featureMutation('customer-intake', { ...body, rawQuarantineRef: 'quarantine:x' }),
    ).toBeNull();
  });

  it('🔒 양성 대조 — 검증기는 아무 본문이나 받지 않는다', () => {
    expect(featureMutation('customer-intake', { storeId: STORE })).toBeNull();
    expect(
      featureMutation('customer-intake', {
        ...intakeBody({
          storeId: STORE,
          caseType: 'complaint',
          channelRef: '전화',
          sourceRef: 'manual:abc',
          redactedBodyRef: REF,
          sensitivity: 'normal',
          slaHours: 24,
          now: NOW,
        }),
      }),
    ).toBeNull();
  });

  it('어휘가 계약 개수와 맞고 전부 설명이 붙는다', () => {
    expect(CUSTOMER_CASE_TYPES).toHaveLength(2);
    expect(CUSTOMER_SENSITIVITIES).toHaveLength(3);
    expect(SLA_CHOICES.length).toBeGreaterThan(0);
    expect(CUSTOMER_CASE_TYPES.every((item) => item.hint.length > 0)).toBe(true);
  });
});

describe('사실 확인', () => {
  it('🔴 요청 본문이 BFF 검증을 통과하고 목적이 고정돼 있다', () => {
    const body = factRequestBody({
      version: 2,
      requestedFrom: 'staff',
      questionBundleRef: REF,
      now: NOW,
    });
    expect(featureMutation('customer-fact-request', body)).not.toBeNull();
    // 🔒 목적을 고르게 하지 않는다 — 고르게 만들면 목적 제한이 형식이 된다.
    expect(body.purposeRef).toBe(FACT_REQUEST_PURPOSE);
  });

  it('🔴 응답 본문은 값과 근거를 **다른** 참조로 싣는다', () => {
    const body = factResponseBody({
      version: 3,
      factRequestRef: 'fact-request:abc',
      redactedValueRef: REF,
      redactedEvidenceRef: 'redacted:8f2c1a90-0000-4000-8000-000000000002',
      idempotencyKey: 'fact-response-abc',
      now: NOW,
    });
    expect(featureMutation('customer-fact-response', body)).not.toBeNull();
    expect(body.redactedEvidenceRefs).toHaveLength(1);
    expect(body.redactedEvidenceRefs).not.toContain(REF);
  });

  it('🔒 대상은 사람 둘뿐이다 — `system` 은 사람이 아니라 뺀다', () => {
    expect(FACT_REQUEST_TARGETS.map((item) => item.value)).toEqual(['staff', 'manager']);
    expect(factTargetLabel('staff')).toBe('직원에게');
    // 모르는 값은 원문으로 남긴다 — 빈칸이 되면 누구에게 물었는지 사라진다.
    expect(factTargetLabel('system')).toBe('system');
  });

  it('🔒 양성 대조 — 목적 접두사가 틀리면 거절된다', () => {
    expect(
      featureMutation('customer-fact-request', {
        ...factRequestBody({ version: 1, requestedFrom: 'staff', questionBundleRef: REF, now: NOW }),
        purposeRef: 'grounding',
      }),
    ).toBeNull();
  });
});

describe('아직 답이 없는 요청만 고른다', () => {
  const payload = {
    caseId: 'case-1',
    state: 'facts_requested',
    version: 3,
    factRequests: [
      { requestRef: 'fact-request:a', requestedFrom: 'staff', requestedAt: '', status: 'responded' },
      { requestRef: 'fact-request:b', requestedFrom: 'manager', requestedAt: '', status: 'requested' },
    ],
  };

  it('🔴 이미 답한 요청에 또 답하면 도메인이 막는다', () => {
    expect(pendingFactRequests(payload).map((item) => item.requestRef)).toEqual([
      'fact-request:b',
    ]);
  });

  it('상세 문맥에 함께 실린다', () => {
    expect(parseCustomerReplyContext(payload)?.pendingFacts).toHaveLength(1);
  });

  it('요청이 없으면 빈 목록이다', () => {
    expect(pendingFactRequests({ ...payload, factRequests: [] })).toEqual([]);
    expect(pendingFactRequests(null)).toEqual([]);
  });
});
