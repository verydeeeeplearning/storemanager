'use client';

import { BLOCKED } from '@/lib/hint-glyph';
import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

import { billingView, isFirstRegistration } from '@/lib/billing-state';

/**
 * 결제 등록 패널 (PLAN_49 M3 · `23` §2.5 · [D1]).
 *
 * 🔒 **실 결제창은 B1(PG 벤더 선정, 사람) 뒤다.** 그 전까지 여기서 카드 입력을 받지
 *    않는다 — 받는 시늉을 하면 점주는 결제한 줄 안다. 백엔드 경로·게이트는 이미 서 있고,
 *    벤더가 정해지면 **토큰 출처만** 바뀐다(`61` R-E 완화책).
 *
 * 🔒 **모의 결제는 개발 환경에서만 보인다.** `NEXT_PUBLIC_MOCK_BILLING=1` 이 없으면
 *    버튼 자체가 없다 — 없음을 켜짐으로 읽지 않는다. 백엔드의 모의 PG 도 같은 원칙으로
 *    `APP_ENV=prod` 에서 **생성 자체가 거부**된다(`onboarding_mock` docstring).
 */

const MOCK_TOKEN = 'tok_ok_dev_mock';

export function BillingPanel({ state, billableStores }: { state: string; billableStores: number }) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const [notice, setNotice] = useState('');
  const [confirming, setConfirming] = useState(false);
  // 🔴 예전에는 `state === 'PAYMENT_ACTIVE'` 한 줄이 전부였다 (PLAN_54 C4 Phase 4).
  //    그래서 **연체·해지·카드거절** 점주가 신규 점주와 같은 안내를 받았다 —
  //    "결제를 등록하면 매장 등록이 확정되고…" 는 그들에게 *이미 한 일을 하라는 말*이다.
  const view = billingView(state, billableStores);
  const mockEnabled = process.env.NEXT_PUBLIC_MOCK_BILLING === '1';

  function cancel() {
    startTransition(async () => {
      setNotice('');
      const response = await fetch('/api/billing/subscriptions/cancel', { method: 'POST' });
      if (response.status === 409) {
        // 🔒 이미 해지된 것과 방금 해지한 것을 구별한다 — 뭉치면 언제 끊겼는지 알 수 없다.
        setNotice('이미 해지된 구독입니다.');
      } else if (response.status === 403) {
        setNotice('구독 해지는 점주 또는 본사 관리자만 할 수 있습니다.');
      } else if (!response.ok) {
        setNotice('해지하지 못했습니다. 잠시 후 다시 시도해 주세요.');
      }
      setConfirming(false);
      router.refresh();
    });
  }

  function payWithMock() {
    startTransition(async () => {
      setNotice('');
      const response = await fetch('/api/billing/subscriptions', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ paymentMethodToken: MOCK_TOKEN, planRef: 'plan_dev' }),
      });
      if (!response.ok) setNotice('모의 결제에 실패했습니다.');
      router.refresh();
    });
  }

  return (
    <section className="billing-panel" aria-labelledby="billing-title">
      <h2 id="billing-title">결제 — {view.label}</h2>
      {/* 🔒 **지금 무슨 상태인가**를 먼저 말한다. 다섯 값이 각각 다른 문장을 갖는다. */}
      <p className={view.tone === 'done' ? 'reg-hint' : 'shell-warn'} role="status">
        {view.what}
      </p>
      {view.canRegister || isFirstRegistration(state) ? (
        <>
          {/* 🔒 "무엇이 열리는가" 는 **아직 한 번도 등록하지 않은 사람**에게만 하는 말이다.
              연체·해지 점주는 이미 그것을 겪었으므로 여기서 다시 설명하지 않는다. */}
          {isFirstRegistration(state) ? (
            <p className="reg-hint">
              {/* 🔒 [P3] — 잠금이지 삭제가 아니다. 여기서도 같은 약속을 지킨다. */}
              결제를 등록하면 매장 등록이 확정되고 마진·재고·지원사업 기능이 열립니다.
              지금까지 기록한 내용은 그대로 보관됩니다.
            </p>
          ) : null}
          <p className="reg-hint">과금 단위는 매장이고, 청구 주체는 계정입니다.</p>
          {/*
            🔴 **화면에 요금이 한 번도 나오지 않았다** (리뷰 A-08). 허브 카드는
               `이용 요금` 을 약속했고 본문은 4줄이었다. 요금을 지어낼 수는 없지만
               *언제 어디서 볼 수 있는지* 는 지금 말할 수 있다 — 아무 말도 없는 것이
               가장 나쁘다.
          */}
          <p className="reg-hint">
            이용 요금은 결제사 선정이 끝나면 이 화면에서 함께 보여 드립니다.
          </p>
          {mockEnabled ? (
            <button type="button" className="reg-cta" disabled={pending} onClick={payWithMock}>
              개발용 모의 결제로 진행
            </button>
          ) : (
            <p className="reg-hint">{BLOCKED} 결제 연동 준비 중입니다 — 결제사 선정 후 열립니다.</p>
          )}
        </>
      ) : null}
      {/* 🔒 **해지는 두 번 누르게 한다.** 되돌리려면 결제를 다시 등록해야 하고 그 사이
          유료 기능이 잠긴다 — 실수로 한 번 눌러 잠기는 일이 없어야 한다.
          ⚠️ 이미 해지된 상태에서는 보여 주지 않는다. 눌러도 409 인 버튼은 결정이 아니다.

          🔴 **2026-08-27: 여기가 `view.canRegister && state !== 'CANCELLED'` 였다.**
             `canRegister` 는 *"결제수단을 등록·교체할 일이 있는가"* 이고 `PAYMENT_ACTIVE`
             에서 `false` 다. 그래서 해지 버튼이 **거절·연체에서만** 뜨고, 구독이 살아
             있는 유일한 상태에서 사라졌다 — 조건이 정확히 뒤집혀 있었다. 라이브 확인
             결과 `/settings/billing` 의 버튼 개수가 **0** 이었고, 백엔드
             `POST /v1/billing/subscriptions/cancel` 와 BFF 허용목록·확인 2단계 UI 는
             전부 서 있었다. 도달 조건 한 줄만 없었다([[readers-without-a-writer]]).
          🔒 이제 도메인 전이표에서 나온 `canCancel` 하나만 본다 — 상태를 여기서 다시
             세면 그 순간 판정이 두 곳이 된다. */}
      {view.canCancel ? (
        confirming ? (
          <div className="actions">
            <button
              type="button"
              className="button"
              disabled={pending}
              onClick={() => cancel()}
            >
              해지하겠습니다
            </button>
            <button type="button" className="button" onClick={() => setConfirming(false)}>
              그만두기
            </button>
          </div>
        ) : (
          <>
            <p className="reg-hint">
              해지하면 유료 기능이 잠깁니다. 기록은 지워지지 않고, 다시 등록하면 이어서 쓸 수
              있습니다.
            </p>
            <button type="button" className="button" onClick={() => setConfirming(true)}>
              구독 해지
            </button>
          </>
        )
      ) : null}
      {notice && (
        <div className="reg-notice" role="status">
          {notice}
        </div>
      )}
    </section>
  );
}
