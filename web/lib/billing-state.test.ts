import { describe, expect, it } from 'vitest';

import { BILLING_STATES, billingView } from './billing-state';

/**
 * 정산 상태 어휘 (PLAN_54 C4 Phase 4).
 *
 * 🔴 C4 Phase 1 이 측정한 공백을 채운다 — `BillingState` 는 계약에 5개인데 결제 화면이
 *    가르는 것은 `PAYMENT_ACTIVE` **하나**였다. 나머지 넷이 `active ? … : …` 한 갈래로
 *    접혀, **연체·해지·카드거절** 상태의 점주가 *한 번도 결제한 적 없는 신규 점주와 같은
 *    안내*를 받았다:
 *
 *        "결제를 등록하면 매장 등록이 확정되고 마진·재고·지원사업 기능이 열립니다."
 *
 *    연체 점주에게 이 문장은 **이미 한 일을 하라는 말**이고, 정작 알려야 할 것(곧 잠긴다 ·
 *    카드가 거절됐다 · 재개해야 한다)은 한 글자도 나오지 않는다.
 */

describe('정산 상태 어휘', () => {
  it('계약의 다섯 값을 모두 안다', () => {
    // 🔒 백엔드 `BillingState` 와 같은 집합이어야 한다. 이 목록과 계약의 일치는
    //    `test/harness/test_contract_enum_label_parity.py` 가 상시 대조한다.
    expect([...BILLING_STATES].sort()).toEqual(
      ['CANCELLED', 'PAST_DUE', 'PAYMENT_ACTIVE', 'PAYMENT_DECLINED', 'PAYMENT_PENDING'].sort(),
    );
  });

  it('다섯 상태가 서로 다른 말을 한다', () => {
    // 🔴 이것이 핵심이다. 문구가 겹치면 상태를 구별해 보여 준다는 주장이 거짓이 된다.
    const sentences = BILLING_STATES.map((state) => billingView(state, 3).what);
    expect(new Set(sentences).size).toBe(BILLING_STATES.length);
  });

  it('결제된 점주에게 과금 대상 매장 수를 말한다', () => {
    const view = billingView('PAYMENT_ACTIVE', 12);

    expect(view.tone).toBe('done');
    expect(view.what).toContain('12');
    // 🔒 이미 낸 사람에게 "등록하면 열립니다" 라고 하지 않는다.
    expect(view.what).not.toContain('등록하면');
    expect(view.canRegister).toBe(false);
  });

  it('처리 중에는 사용자가 할 일이 없다고 말한다', () => {
    const view = billingView('PAYMENT_PENDING', 1);

    // ⚠️ 기다리면 되는 상태에 버튼을 주면, 누른 사람은 두 번 낸 줄 안다.
    expect(view.canRegister).toBe(false);
    expect(view.what).toContain('확인하고 있습니다');
  });

  it('거절은 사용자가 고칠 수 있는 일이라고 말한다', () => {
    const view = billingView('PAYMENT_DECLINED', 1);

    // 🔒 거절과 장애는 다르다 — 거절은 **카드를 바꾸면** 된다.
    expect(view.tone).toBe('error');
    expect(view.canRegister).toBe(true);
    expect(view.what).toContain('카드');
  });

  it('연체는 이미 등록한 사람에게 하는 말이다', () => {
    const view = billingView('PAST_DUE', 3);

    expect(view.tone).toBe('warn');
    expect(view.canRegister).toBe(true);
    // 🔴 "등록하면 열립니다" 는 이 사람에게 **이미 한 일을 하라는 말**이다.
    expect(view.what).not.toContain('등록하면 매장');
    expect(view.what).toContain('잠깁니다');
  });

  it('해지는 기록이 남아 있다고 말한다', () => {
    const view = billingView('CANCELLED', 3);

    expect(view.canRegister).toBe(true);
    // 🔒 [P3] 잠금이지 삭제가 아니다 — 해지 화면에서도 같은 약속을 지킨다.
    expect(view.what).toContain('보관');
    expect(view.what).toContain('다시');
  });

  it('모르는 상태를 "결제됨"으로도 "미결제"로도 접지 않는다', () => {
    const view = billingView('SOMETHING_NEW', 1);

    // 🔒 새 상태가 생겼을 때 한쪽으로 떨어뜨리면, 점주는 자기 상태와 다른 안내를 받는다.
    //    모르면 모른다고 말한다 — 못생겼지만 거짓말은 아니다.
    expect(view.tone).toBe('sys');
    expect(view.what).toContain('확인하지 못했습니다');
    expect(view.canRegister).toBe(false);
  });

  it('과금 대상 매장 수를 지어내지 않는다', () => {
    // 0곳은 "아직 없음" 이지 "12곳" 이 아니다.
    expect(billingView('PAYMENT_ACTIVE', 0).what).not.toContain('0곳');
  });
});
