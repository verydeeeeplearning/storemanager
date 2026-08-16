'use client';

import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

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
  const active = state === 'PAYMENT_ACTIVE';
  const mockEnabled = process.env.NEXT_PUBLIC_MOCK_BILLING === '1';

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
      <h2 id="billing-title">결제</h2>
      {active ? (
        <p className="reg-hint">
          결제가 등록돼 있습니다. 과금 대상 매장 {billableStores}곳.
        </p>
      ) : (
        <>
          <p className="reg-hint">
            {/* 🔒 [P3] — 잠금이지 삭제가 아니다. 여기서도 같은 약속을 지킨다. */}
            결제를 등록하면 매장 등록이 확정되고 마진·재고·지원사업 기능이 열립니다.
            지금까지 기록한 내용은 그대로 보관됩니다.
          </p>
          <p className="reg-hint">과금 단위는 매장이고, 청구 주체는 계정입니다.</p>
          {mockEnabled ? (
            <button type="button" className="reg-cta" disabled={pending} onClick={payWithMock}>
              개발용 모의 결제로 진행
            </button>
          ) : (
            <p className="reg-hint">🔒 결제 연동 준비 중입니다 — 결제사 선정 후 열립니다.</p>
          )}
        </>
      )}
      {notice && (
        <div className="reg-notice" role="status">
          {notice}
        </div>
      )}
    </section>
  );
}
