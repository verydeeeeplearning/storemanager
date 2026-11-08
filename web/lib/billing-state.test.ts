import { describe, expect, it } from 'vitest';

import { BILLING_STATES, billingView, CANCELLABLE_STATES } from './billing-state';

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

  it('결제 대기에서는 등록 버튼을 다시 주지 않고, 등록 여부를 단정하지 않는다', () => {
    const view = billingView('PAYMENT_PENDING', 1);

    // ⚠️ 기다리면 되는 상태에 버튼을 주면, 누른 사람은 두 번 낸 줄 안다.
    expect(view.canRegister).toBe(false);
    // 🔒 결제 전 점주도 이 상태를 본다. '확인하고 있습니다'·'잠시 뒤'는 이미 낸 사람에게만 맞고,
    //    언제 바뀌는지는 이 화면이 모른다(webapp-upgrade F14).
    expect(view.label).toBe('결제 대기');
    // 🔒 이 상태는 처음 등록 전에도, 카드 등록 요청을 처리하거나 결제사 응답을 받지 못한 동안에도 유지된다
    //    (백엔드 onboarding.py). 따라서 '등록되지 않았다'고 단정하지 않는다(webapp-upgrade R7·R10).
    expect(view.what).toContain('아직 확인되지 않았습니다');
    expect(view.what).not.toContain('등록되지 않았습니다');
    expect(view.what).not.toContain('확인하고 있습니다');
    expect(view.what).not.toContain('잠시 뒤');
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

/**
 * 해지 가능 여부 (2026-08-27 리메디에이션).
 *
 * 🔴 **결제가 살아 있는 상태에서 해지 버튼이 없었다.** `BillingPanel` 이 해지 블록을
 *    `view.canRegister` 로 감쌌는데 그 값은 *"결제수단을 등록·교체할 일이 있는가"* 이고
 *    `PAYMENT_ACTIVE` 에서 `false` 다. 그래서 해지가 **거절·연체에서만** 보이고 정작
 *    구독이 살아 있는 유일한 상태에서 사라졌다 — 조건이 정확히 뒤집혀 있었다.
 *
 * 🔒 **새 규칙을 지어내지 않는다.** 무엇을 해지할 수 있는지는 도메인 전이표
 *    (`src/domain/entities/onboarding.py` 의 `_BILLING`)가 이미 정해 두었다 —
 *    `CANCEL_SUBSCRIPTION` 은 `CANCELLED` 를 뺀 넷에서 받는다. 여기 목록과 그 표의
 *    일치는 `test/harness/test_contract_enum_label_parity.py` 가 상시 대조한다.
 *    여기서만 적으면 그 표가 바뀌는 날 이 화면이 조용히 어긋난다.
 */
describe('구독 해지 가능 상태', () => {
  it('해지는 종단 상태에서만 닫힌다', () => {
    // 🔒 여집합으로 센다 — 관측한 값을 적어 두면 새 상태가 생겼을 때 조용히 빠진다.
    const expected = BILLING_STATES.filter((state) => state !== 'CANCELLED');
    expect([...CANCELLABLE_STATES].sort()).toEqual([...expected].sort());
  });

  it.each(['PAYMENT_ACTIVE', 'PAST_DUE', 'PAYMENT_DECLINED', 'PAYMENT_PENDING'])(
    '%s 에서는 해지할 수 있다',
    (state) => {
      expect(billingView(state, 3).canCancel).toBe(true);
    },
  );

  it('결제가 살아 있는 상태야말로 해지가 필요한 자리다', () => {
    // 🔴 이 한 줄이 원래 결함이다. `canRegister` 로 감싸면 여기서 `false` 가 되어
    //    구독 중인 점주가 해지 버튼을 영영 못 본다.
    const view = billingView('PAYMENT_ACTIVE', 12);
    expect(view.canRegister).toBe(false);
    expect(view.canCancel).toBe(true);
  });

  it('이미 해지된 구독을 또 해지하라고 하지 않는다', () => {
    // ⚠️ 눌러도 409 인 버튼은 결정이 아니다.
    expect(billingView('CANCELLED', 3).canCancel).toBe(false);
  });

  it('모르는 상태에서는 해지를 권하지 않는다', () => {
    // 🔒 모르는 상태를 "구독 중" 으로 접으면, 이미 끊긴 사람에게 해지를 권하게 된다.
    expect(billingView('SOMETHING_NEW', 1).canCancel).toBe(false);
  });
});

describe('결제수단 변경과 청구 일정', () => {
  it('결제수단만 바꾸는 것은 결제가 활성인 점주에게만 연다', () => {
    // 🔒 활성이 아닌 점주는 카드 교체가 아니라 가입·재개(구독 등록)를 한다.
    for (const state of BILLING_STATES) {
      expect(billingView(state, 3).canChangeMethod).toBe(state === 'PAYMENT_ACTIVE');
    }
    expect(billingView('SOMETHING_NEW', 3).canChangeMethod).toBe(false);
  });

  it('청구 일정은 활성에서만 의미가 있고 해지는 끝났다고 말한다', () => {
    expect(billingView('PAYMENT_ACTIVE', 3).schedule).toBe('active');
    expect(billingView('CANCELLED', 3).schedule).toBe('ended');
    for (const state of ['PAYMENT_PENDING', 'PAYMENT_DECLINED', 'PAST_DUE', 'SOMETHING_NEW']) {
      expect(billingView(state, 3).schedule).toBe('inactive');
    }
  });
});
