/**
 * 결제 패널 — **해지에 도달할 수 있는가** (2026-08-27 리메디에이션).
 *
 * ## 🔴 무엇이 있었나 (라이브 실측 2026-08-27)
 *
 * `/settings/billing` 을 열면 문장 두 줄뿐이고 **버튼이 0개**였다. 점주가 구독을 끊을
 * 방법이 제품에 없었다. 그런데 없는 것은 기능이 아니라 **도달 조건 한 줄**이었다:
 *
 * | 층 | 상태 |
 * |---|---|
 * | 백엔드 `POST /v1/billing/subscriptions/cancel` | 있음 |
 * | BFF 허용목록(`billingTarget`) + POST-only 가드 | 있음 · 테스트도 있음 |
 * | 확인 2단계 UI(`해지하겠습니다`/`그만두기`) | 있음 |
 * | **그 UI 를 여는 조건** | `view.canRegister` — `PAYMENT_ACTIVE` 에서 `false` |
 *
 * `canRegister` 는 *"결제수단을 등록·교체할 일이 있는가"* 다. 구독이 살아 있으면 그 답은
 * 당연히 아니오이고, 그래서 해지 버튼이 **거절·연체에서만** 뜨고 정작 구독 중일 때
 * 사라졌다. 조건이 정확히 뒤집혀 있었다([[readers-without-a-writer]] — 읽는 쪽 전부가
 * 준비된 채 여는 쪽만 없었다).
 *
 * 🔒 **이 파일이 재는 것은 어휘가 아니라 도달이다.** `lib/billing-state.test.ts` 가
 *    `canCancel` 값을 재고, 여기서는 그 값이 **실제로 버튼을 여는지**를 렌더해서 본다.
 *    둘을 합치면 "필드는 맞는데 화면이 안 쓴다" 가 빠져나간다.
 */
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { BillingPanel } from './BillingPanel';

vi.mock('next/navigation', () => ({ useRouter: () => ({ refresh: () => {} }) }));

const CANCEL = '구독 해지';

describe('결제 패널 — 해지 도달', () => {
  it('결제가 살아 있으면 해지할 수 있다', () => {
    // 🔴 이것이 원래 결함이다. 고치기 전에는 이 단언이 빨갛다.
    render(<BillingPanel state="PAYMENT_ACTIVE" billableStores={12} />);

    expect(screen.getByRole('button', { name: CANCEL })).toBeTruthy();
  });

  it.each(['PAST_DUE', 'PAYMENT_DECLINED', 'PAYMENT_PENDING'])(
    '%s 에서도 해지할 수 있다',
    (state) => {
      // 🔒 도메인 전이표가 `CANCEL_SUBSCRIPTION` 을 받는 상태들이다. 화면이 그중
      //    일부만 열면 나머지 점주는 결제사에 직접 연락해야 한다.
      render(<BillingPanel state={state} billableStores={3} />);

      expect(screen.getByRole('button', { name: CANCEL })).toBeTruthy();
    },
  );

  it('이미 해지된 구독에는 해지 버튼을 주지 않는다', () => {
    // ⚠️ 눌러도 409 인 버튼은 결정이 아니다.
    render(<BillingPanel state="CANCELLED" billableStores={3} />);

    expect(screen.queryByRole('button', { name: CANCEL })).toBeNull();
  });

  it('상태를 모르면 해지도 등록도 권하지 않는다', () => {
    // 🔒 모르는 상태를 "구독 중" 으로 접으면 이미 끊긴 사람에게 해지를 권하게 된다.
    render(<BillingPanel state="SOMETHING_NEW" billableStores={3} />);

    expect(screen.queryByRole('button', { name: CANCEL })).toBeNull();
  });

  it('해지는 한 번에 나가지 않는다', () => {
    // 🔒 되돌리려면 결제를 다시 등록해야 하고 그 사이 유료 기능이 잠긴다.
    //    확인 문구가 확인 단계 **전에** 노출되면 두 단계가 한 단계가 된 것이다.
    render(<BillingPanel state="PAYMENT_ACTIVE" billableStores={12} />);

    expect(screen.queryByRole('button', { name: '해지하겠습니다' })).toBeNull();
  });

  it('🔒 해지 버튼은 패널의 주요 버튼이 아니라 작은 보조 버튼이다 [F14]', () => {
    // 셸의 기본 버튼은 짙은 채움이고 결제 패널은 grid라서, 변형 없는 해지 버튼이 패널 폭 전체로
    // 늘어나 화면에서 가장 큰 버튼이 됐다(critique E04). 보이는 조건은 그대로 `canCancel`이다.
    render(<BillingPanel state="PAYMENT_ACTIVE" billableStores={12} />);

    const cancel = screen.getByRole('button', { name: CANCEL });
    expect(cancel.classList.contains('secondary')).toBe(true);
    expect(cancel.classList.contains('billing-cancel')).toBe(true);
  });
});
