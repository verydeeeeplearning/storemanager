import { describe, expect, it } from 'vitest';

import {
  decisionBody,
  isProvisional,
  loadOutcome,
  observationSentence,
  parseStandardsView,
  sourceSentence,
} from '@/lib/standards';

/**
 * 기준 확인 화면이 **읽는 것과 말하는 것** (`PLAN_61` P6.4/6.6/6.13).
 *
 * 🔴 여기 단언의 절반은 *"조용히 접지 않는가"* 다. 이 화면의 실패는 전부 같은 얼굴을
 *    갖는다 — 빈 목록·없는 카드·빠진 문장은 셋 다 **정상 화면처럼 보인다.**
 */

const TEMPLATE = 'dddddddd-1111-4ddd-8ddd-ddddddddddd1';

function rowOf(overrides: Record<string, unknown> = {}) {
  return {
    templateId: TEMPLATE,
    templateVersion: 1,
    itemId: 'close_lock',
    label: '문을 잠갔는지 확인하기',
    severityOnMiss: 'critical',
    defaultSource: 'industry:cafe',
    confirmed: false,
    hasObservation: true,
    ...overrides,
  };
}

describe('parseStandardsView', () => {
  it('카드와 목록을 함께 읽는다', () => {
    const view = parseStandardsView({
      card: { ...rowOf(), missCount: 2, observation: { lo: -12, hi: -8, samples: 24, windowDays: 30, metric: 'minutes_from_due' } },
      standards: [rowOf(), rowOf({ itemId: 'fridge_temp', confirmed: true })],
    });

    expect(view?.card?.itemId).toBe('close_lock');
    expect(view?.card?.observation?.samples).toBe(24);
    expect(view?.standards.map((row) => row.confirmed)).toEqual([false, true]);
  });

  it('🔴 카드가 없는 것은 정상 상태다 — 실패로 접지 않는다', () => {
    expect(parseStandardsView({ card: null, standards: [] })).toEqual({ card: null, standards: [] });
  });

  it('🔴 모양이 아닌 카드를 `없음` 으로 접지 않는다 — 그 문장은 참이 아니다', () => {
    expect(parseStandardsView({ card: { itemId: 'x' }, standards: [] })).toBeNull();
  });

  it('🔴 목록 한 줄이 모양이 아니면 통째로 버린다 — 짧아진 목록은 아무도 못 본다', () => {
    expect(parseStandardsView({ card: null, standards: [rowOf(), { itemId: 'broken' }] })).toBeNull();
  });

  it('🔒 반쯤 온 관측은 버린다 — 0 으로 메우면 "0~0분" 이라고 말한다', () => {
    const view = parseStandardsView({
      card: { ...rowOf(), missCount: 0, observation: { lo: -12, samples: 24, windowDays: 30, metric: 'minutes_from_due' } },
      standards: [],
    });

    expect(view?.card?.observation).toBeNull();
  });

  it('응답이 아예 다른 모양이면 `null`', () => {
    expect(parseStandardsView(null)).toBeNull();
    expect(parseStandardsView({ standards: '목록 아님' })).toBeNull();
  });
});

describe('observationSentence', () => {
  const base = { samples: 24, windowDays: 30, metric: 'minutes_from_due' };

  it('🔒 음수는 일찍, 양수는 늦게 — 부호를 뒤집으면 정반대를 말한다', () => {
    expect(observationSentence({ ...base, lo: -12, hi: -8 })).toContain('12분 일찍 ~ 8분 일찍');
    expect(observationSentence({ ...base, lo: 3, hi: 9 })).toContain('3분 늦게 ~ 9분 늦게');
    expect(observationSentence({ ...base, lo: 0, hi: 0 })).toContain('제시간 ~ 제시간');
  });

  it('표본 수와 창을 함께 말한다 — 빈 폼과의 차이가 이 문장이다', () => {
    expect(observationSentence({ ...base, lo: -12, hi: -8 })).toContain('지난 30일 동안 24번');
  });

  it('온도는 단위를 붙인다', () => {
    expect(observationSentence({ lo: 2, hi: 4.5, samples: 11, windowDays: 30, metric: 'degrees_celsius' }))
      .toContain('2~4.5℃');
  });

  it('🔴 모르는 단위도 숫자를 말한다 — 침묵하면 관측이 통째로 사라진다', () => {
    const said = observationSentence({ lo: 1, hi: 2, samples: 10, windowDays: 7, metric: 'grams' });
    expect(said).toContain('1~2');
    expect(said).not.toBe('');
  });
});

describe('sourceSentence', () => {
  it('세 갈래를 구별한다', () => {
    expect(sourceSentence({ defaultSource: 'industry:cafe', hasObservation: true })).toContain('다듬은');
    expect(sourceSentence({ defaultSource: 'industry:cafe', hasObservation: false })).toContain('업종 기본값입니다');
    expect(sourceSentence({ defaultSource: null, hasObservation: true })).toContain('이 매장 기록');
  });

  it('🔒 업종 슬러그를 화면에 그대로 내보내지 않는다', () => {
    expect(sourceSentence({ defaultSource: 'industry:cafe', hasObservation: true })).not.toContain('industry');
  });

  it('어떤 갈래에서도 빈 문장이 아니다 — 빈 줄은 사라진 것으로 보인다', () => {
    expect(sourceSentence({ defaultSource: null, hasObservation: false })).not.toBe('');
  });
});

describe('loadOutcome', () => {
  it('🔴 기능 미개방(503)에는 "잠시 후" 를 붙이지 않는다 — 그 잠시 후는 오지 않는다', () => {
    const said = loadOutcome(503, { detail: 'feature_disabled', featureFlag: 'F02_OPERATION_SESSIONS' });

    expect(said.kind).toBe('gated');
    expect(said.kind !== 'ok' && said.message).not.toContain('잠시 후');
  });

  it('🔒 진짜 일시 장애에는 붙인다 — 안 붙이면 재시도 안내가 없다', () => {
    const said = loadOutcome(500, null);

    expect(said.kind).toBe('failed');
    expect(said.kind !== 'ok' && said.message).toContain('잠시 후');
  });

  it('권한 없음과 매장 미선택을 장애로 접지 않는다', () => {
    expect(loadOutcome(403, null).kind).toBe('denied');
    expect(loadOutcome(422, { detail: '매장을 선택해 주세요.' }).kind).toBe('invalid');
    for (const status of [403, 422]) {
      const said = loadOutcome(status, null);
      expect(said.kind !== 'ok' && said.message).not.toContain('잠시 후');
    }
  });

  it('🔒 `featureFlag` 없는 503 은 일시 장애다 — 업스트림이 그냥 죽은 것과 구별한다', () => {
    expect(loadOutcome(503, { code: 'manager_upstream_not_configured' }).kind).toBe('failed');
  });

  it('2xx 는 통과', () => {
    expect(loadOutcome(200, {}).kind).toBe('ok');
  });
});

describe('decisionBody', () => {
  const target = { templateId: TEMPLATE, templateVersion: 1, itemId: 'close_lock' };

  it('네 칸을 그대로 싣는다 — 상류가 요구하는 그 넷이다', () => {
    expect(decisionBody({ storeId: '11111111-1111-4111-8111-111111111111', target })).toEqual({
      storeId: '11111111-1111-4111-8111-111111111111',
      templateId: TEMPLATE,
      templateVersion: 1,
      itemId: 'close_lock',
    });
  });

  it('🔒 반쯤 빈 대상은 보내지 않는다 — 상류에서 422 를 받으면 사용자 입력을 의심하게 된다', () => {
    expect(decisionBody({ storeId: '', target })).toBeNull();
    expect(decisionBody({ storeId: 's', target: { ...target, itemId: ' ' } })).toBeNull();
    expect(decisionBody({ storeId: 's', target: { ...target, templateVersion: 0 } })).toBeNull();
  });
});

describe('isProvisional', () => {
  it('🥇 확인 전에만 참이다 — 모든 줄에 붙으면 표시가 장식이 된다', () => {
    expect(isProvisional({ confirmed: false })).toBe(true);
    expect(isProvisional({ confirmed: true })).toBe(false);
  });
});
