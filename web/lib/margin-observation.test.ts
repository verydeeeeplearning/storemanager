import { describe, expect, it } from 'vitest';

import {
  observationBody,
  observationFailureMessage,
  observationIdempotencyKey,
  observationSentence,
  parseObservationResult,
} from '@/lib/margin-observation';

/**
 * 마진 **관찰 기록**의 생산자 (PLAN_54 C2 Phase 6).
 *
 * 🔴 `POST /v1/finance/margin-observations` 는 완성돼 있었고 — 불변 스냅샷·예외 탐지·
 *    알림함 카드 투영까지 — **부르는 production 코드가 0곳**이었다. 테스트만 불렀다.
 *    그래서 `margin_snapshots` 는 운영에서 영원히 비어 있고, 마진 화면에서 손실 메뉴를
 *    본 점주에게는 **그 다음에 할 것이 없었다.**
 */

const RESPONSE = {
  snapshot_id: 'snap-1',
  observed_at: '2026-08-22T02:30:00+00:00',
  calculation_status: 'complete',
  deduplicated: false,
  exceptions: [
    { exception_id: 'e1', type: 'negative_margin', high_impact: true },
    { exception_id: 'e2', type: 'low_margin', high_impact: false },
  ],
  projected_case_ids: ['case-1'],
};

describe('observationIdempotencyKey', () => {
  it('🔴 매장을 포함한다 — 유일성이 테넌트 단위라 두 매장이 같은 날 충돌한다', () => {
    const a = observationIdempotencyKey('store-a', '2026-08-22');
    const b = observationIdempotencyKey('store-b', '2026-08-22');
    expect(a).not.toEqual(b);
    expect(a).toContain('store-a');
  });

  it('같은 매장·같은 날은 같은 값이다 — 두 번 눌러도 카드가 둘로 늘지 않는다', () => {
    expect(observationIdempotencyKey('store-a', '2026-08-22')).toEqual(
      observationIdempotencyKey('store-a', '2026-08-22'),
    );
  });

  it('날이 다르면 다르다', () => {
    expect(observationIdempotencyKey('store-a', '2026-08-22')).not.toEqual(
      observationIdempotencyKey('store-a', '2026-08-23'),
    );
  });

  it('🔒 상류 하한(8자)을 넘는다 — 짧으면 422 가 되고 화면엔 일반 오류만 뜬다', () => {
    expect(observationIdempotencyKey('s', '2026-08-22').length).toBeGreaterThanOrEqual(8);
  });
});

describe('observationBody', () => {
  it('매장과 날짜가 있어야 만든다', () => {
    expect(observationBody('11111111-1111-4111-8111-111111111111', '2026-08-22')).toEqual({
      store_id: '11111111-1111-4111-8111-111111111111',
      business_date: '2026-08-22',
      idempotency_key: observationIdempotencyKey('11111111-1111-4111-8111-111111111111', '2026-08-22'),
    });
  });

  it('비어 있으면 null — 빈 값을 보내면 상류가 422 로 막고 원인이 가려진다', () => {
    expect(observationBody('', '2026-08-22')).toBeNull();
    expect(observationBody('store-a', '')).toBeNull();
  });
});

describe('parseObservationResult', () => {
  it('응답을 읽는다', () => {
    expect(parseObservationResult(RESPONSE)).toEqual({
      snapshotId: 'snap-1',
      observedAt: '2026-08-22T02:30:00+00:00',
      deduplicated: false,
      caseCount: 1,
      exceptionCount: 2,
      calculationStatus: 'complete',
    });
  });

  it('모양이 아니면 null — 못 읽음과 "기록할 것이 없음" 을 섞지 않는다', () => {
    expect(parseObservationResult(null)).toBeNull();
    expect(parseObservationResult({ observed_at: 'x' })).toBeNull();
  });
});

describe('observationSentence', () => {
  const base = {
    snapshotId: 's',
    observedAt: '2026-08-22T02:30:00+00:00',
    deduplicated: false,
    caseCount: 0,
    exceptionCount: 0,
    calculationStatus: 'complete' as const,
  };

  it('알림함으로 보낸 건수를 말한다 — 이 기록의 요점이 그것이다', () => {
    expect(observationSentence({ ...base, caseCount: 2, exceptionCount: 2 })).toContain(
      '알림함으로 보냈습니다',
    );
    expect(observationSentence({ ...base, caseCount: 2, exceptionCount: 2 })).toContain('2건');
  });

  it('🔒 0 건도 말한다 — 침묵하면 실패로 읽힌다', () => {
    expect(observationSentence(base)).toContain('바로 확인할 항목은 없습니다');
  });

  it('🔒 카드가 안 된 예외는 접어 뒀다고 말한다 — 안 말하면 사라진 것으로 읽힌다', () => {
    const sentence = observationSentence({ ...base, caseCount: 1, exceptionCount: 3 });
    expect(sentence).toContain('2건');
    expect(sentence).toContain('이 기록 안에만');
  });

  it('🔴 이미 기록된 날이면 **그 뒤 자료는 빠졌다**고 말한다', () => {
    const sentence = observationSentence({ ...base, deduplicated: true, caseCount: 1 });
    expect(sentence).toContain('이미');
    expect(sentence).toContain('그 뒤 들어온 자료는 이 기록에 없습니다');
  });

  it('기록 시각을 서울 시각으로 말한다 — UTC 를 그대로 보이면 9시간 어긋난다', () => {
    // 2026-08-22T02:30Z = 서울 11:30.
    expect(observationSentence({ ...base, deduplicated: true })).toContain('11:30');
  });

  it('시각이 이상하면 원문을 그대로 둔다 — 조용히 "지금" 으로 만들지 않는다', () => {
    expect(observationSentence({ ...base, deduplicated: true, observedAt: 'not-a-time' })).toContain(
      'not-a-time',
    );
  });
});

describe('observationFailureMessage', () => {
  it('🔒 409 는 "다시 시도" 가 아니다 — 같은 열쇠가 다른 날에 묶인 것이다', () => {
    expect(observationFailureMessage(409)).toContain('다른 날');
    expect(observationFailureMessage(409)).not.toContain('잠시 후');
  });

  it('403 은 권한, 401 은 재로그인이다', () => {
    expect(observationFailureMessage(403)).toContain('권한');
    expect(observationFailureMessage(401)).toContain('로그인');
  });

  it('알 수 없는 상태는 일시 장애로 말한다', () => {
    expect(observationFailureMessage(500)).toContain('잠시 후');
  });
});
