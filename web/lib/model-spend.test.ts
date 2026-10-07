import { describe, expect, it } from 'vitest';

import { modelSpendLabel, parseModelSpendUsage } from '@/lib/model-spend';

/**
 * 이번 달 모델 비용 — 파서와 라벨 (PLAN_70 Phase 2 선행 P1).
 *
 * 🔴 **`null` 과 `0` 을 갈라야 한다.** 이 값은 오래 하드코딩된 `null` 이었다(백엔드가 아무것도
 *    세지 않았다). 그때 화면에 `0원` 을 그렸다면 *"아직 안 썼다"* 로 읽혔을 것이다 — 즉
 *    **집계가 없다는 사실이 정상처럼 보인다**. 그래서 없으면 그렇게 말한다.
 */

function overview(quota: unknown) {
  return { status: 'ok', overview: { redacted: true, tenant_policy_quota: quota } };
}

describe('parseModelSpendUsage', () => {
  it('백엔드가 준 사용액(원)을 그대로 읽는다', () => {
    expect(
      parseModelSpendUsage(
        overview({ configured: true, monthly_model_budget_krw: 100000, model_budget_usage_krw: 1240 }),
      ),
    ).toBe(1240);
  });

  it('0원은 0 이다 — 집계 없음(null)이 아니다', () => {
    expect(parseModelSpendUsage(overview({ model_budget_usage_krw: 0 }))).toBe(0);
  });

  it.each([
    ['사용액이 null', overview({ model_budget_usage_krw: null })],
    ['사용액 필드가 없음', overview({ configured: false })],
    ['숫자가 아닌 사용액', overview({ model_budget_usage_krw: '1240' })],
    ['정책 블록이 없음', overview(undefined)],
    ['정책 블록이 배열', overview([])],
    ['개요가 없음', { status: 'ok' }],
    ['객체가 아님', 'ok'],
    ['null', null],
  ])('%s 이면 null 이다', (_name, payload) => {
    expect(parseModelSpendUsage(payload)).toBeNull();
  });
});

describe('modelSpendLabel', () => {
  it('원 단위로 천 단위 구분을 넣어 그린다', () => {
    expect(modelSpendLabel(1240)).toBe('1,240원');
    expect(modelSpendLabel(1234567)).toBe('1,234,567원');
  });

  it('0원은 0원으로 그린다 — 집계 없음과 다르다', () => {
    expect(modelSpendLabel(0)).toBe('0원');
    expect(modelSpendLabel(0)).not.toBe(modelSpendLabel(null));
  });

  it.each([null, undefined, Number.NaN, Number.POSITIVE_INFINITY])(
    '값이 없으면(%s) 집계 없음이다',
    (value) => {
      expect(modelSpendLabel(value)).toBe('집계 없음');
    },
  );

  it('음수와 소수는 정수 원으로 정리한다', () => {
    expect(modelSpendLabel(-5)).toBe('0원');
    expect(modelSpendLabel(1240.9)).toBe('1,240원');
  });
});
