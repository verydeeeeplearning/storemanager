'use client';

import { BLOCKED } from '@/lib/hint-glyph';
import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

import { billingView, isFirstRegistration } from '@/lib/billing-state';
import { CHARGE_LABELS, type BillingDetails } from '@/lib/billing-details';
import {
  isTossClientKey,
  TOSS_SDK_URL,
  tossReturnUrls,
  type TossPaymentsSdk,
} from '@/lib/toss-billing';

/**
 * 결제 등록 패널 (PLAN_49 M3 · `23` §2.5 · [D1]).
 *
 * ✅ **B1 결정(2026-09-04): 토스페이먼츠.** 카드 원문은 여전히 여기를 지나지 않는다 —
 *    토스 결제창이 카드를 받고 일회용 `authKey` 만 되돌려 주며, 그것을 서버가 빌링키로
 *    바꾼다(`lib/toss-billing.ts`). 이 패널이 하는 일은 결제창을 **여는 것**뿐이다.
 *
 * 🔒 **결제창은 `NEXT_PUBLIC_TOSS_CLIENT_KEY` 가 클라이언트 키 모양일 때만 열린다.** 비면
 *    "준비 중" 문구다 — 없음을 켜짐으로 읽지 않는다. 시크릿 키·위젯 키는 모양에서 걸러
 *    버튼 자체가 열리지 않는다(`isTossClientKey`).
 *
 * 🔒 **`customerKey` 는 서버에서 받는다.** 결제창을 열기 직전에
 *    `GET /api/billing/subscriptions/current` 의 `paymentCustomerKey` 를 읽는다. 브라우저가
 *    값을 고르면 남의 테넌트 이름으로 등록하는 길이 생긴다.
 *
 * 🔒 **모의 결제는 개발 환경에서만 보인다.** `NEXT_PUBLIC_MOCK_BILLING=1` 이 없으면
 *    버튼 자체가 없다 — 없음을 켜짐으로 읽지 않는다. 백엔드의 모의 PG 도 같은 원칙으로
 *    `APP_ENV=prod` 에서 **생성 자체가 거부**된다(`onboarding_mock` docstring).
 */

const MOCK_TOKEN = 'tok_ok_dev_mock';

/** 빌드 시점에 번들에 박힌다. 비어 있거나 모양이 틀리면 토스 경로는 열리지 않는다. */
const TOSS_CLIENT_KEY = process.env.NEXT_PUBLIC_TOSS_CLIENT_KEY ?? '';

/**
 * 토스 SDK(스크립트 태그 방식)를 한 번만 싣는다.
 *
 * ⚠️ npm 패키지(`@tosspayments/tosspayments-sdk`) 대신 공식 스크립트 URL 을 쓴다 — 토스가
 *    같은 URL 로 갱신을 내보내고, 우리 번들은 결제창 코드를 들고 있지 않아도 된다.
 */
function loadTossSdk(): Promise<(clientKey: string) => TossPaymentsSdk> {
  return new Promise((resolve, reject) => {
    if (window.TossPayments) {
      resolve(window.TossPayments);
      return;
    }
    const existing = document.querySelector<HTMLScriptElement>('script[data-toss-sdk]');
    const script = existing ?? document.createElement('script');
    const settle = () => {
      if (window.TossPayments) resolve(window.TossPayments);
      else reject(new Error('toss sdk did not expose TossPayments'));
    };
    script.addEventListener('load', settle, { once: true });
    script.addEventListener('error', () => reject(new Error('toss sdk failed to load')), {
      once: true,
    });
    if (!existing) {
      script.src = TOSS_SDK_URL;
      script.async = true;
      script.dataset.tossSdk = '1';
      document.head.appendChild(script);
    }
  });
}

async function readCustomerKey(): Promise<{ vendor: string; customerKey: string } | null> {
  const response = await fetch('/api/billing/subscriptions/current').catch(() => null);
  if (!response || !response.ok) return null;
  const body: unknown = await response.json().catch(() => null);
  if (!body || typeof body !== 'object') return null;
  const record = body as Record<string, unknown>;
  const vendor = typeof record.paymentVendor === 'string' ? record.paymentVendor : '';
  const customerKey =
    typeof record.paymentCustomerKey === 'string' ? record.paymentCustomerKey : '';
  return vendor && customerKey ? { vendor, customerKey } : null;
}

export function BillingPanel({ state, billableStores, subscription }: {
  state: string;
  billableStores: number;
  subscription?: BillingDetails | null;
}) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const [notice, setNotice] = useState('');
  const [confirming, setConfirming] = useState(false);
  // 🔴 예전에는 `state === 'PAYMENT_ACTIVE'` 한 줄이 전부였다 (PLAN_54 C4 Phase 4).
  //    그래서 **연체·해지·카드거절** 점주가 신규 점주와 같은 안내를 받았다 —
  //    "결제를 등록하면 매장 등록이 확정되고…" 는 그들에게 *이미 한 일을 하라는 말*이다.
  const currentState = subscription?.state ?? state;
  const view = billingView(currentState, subscription?.billableStores ?? billableStores);
  const operationPending = subscription?.operationState === 'PENDING' ||
    subscription?.operationState === 'UNKNOWN';
  const registrationPending = operationPending &&
    subscription?.operationKind !== 'SUBSCRIPTION_CANCEL';
  const mockEnabled = process.env.NEXT_PUBLIC_MOCK_BILLING === '1';
  const tossEnabled = isTossClientKey(TOSS_CLIENT_KEY);

  function cancel() {
    startTransition(async () => {
      setNotice('');
      const response = await fetch('/api/billing/subscriptions/cancel', { method: 'POST' })
        .catch(() => null);
      if (!response) {
        setNotice('해지 결과를 확인하지 못했습니다. 중복 요청 전에 새로고침한 상태를 확인해 주세요.');
      } else if (response.status === 409) {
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

  function payWithToss() {
    startTransition(async () => {
      setNotice('');
      const setup = await readCustomerKey();
      if (!setup) {
        setNotice('결제 준비 정보를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.');
        return;
      }
      if (setup.vendor !== 'toss') {
        // 🔒 화면의 키와 서버의 벤더가 어긋난다 — 열어 봐야 서버가 발급을 못 한다.
        setNotice('서버의 결제사 설정이 토스페이먼츠가 아닙니다. 관리자에게 알려 주세요.');
        return;
      }
      try {
        const TossPayments = await loadTossSdk();
        const payment = TossPayments(TOSS_CLIENT_KEY).payment({ customerKey: setup.customerKey });
        await payment.requestBillingAuth({ method: 'CARD', ...tossReturnUrls(window.location.origin) });
      } catch {
        setNotice('결제창을 열지 못했습니다. 잠시 후 다시 시도해 주세요.');
      }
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
      {operationPending ? (
        <p className="shell-warn" role="status">
          {subscription?.operationKind === 'SUBSCRIPTION_CANCEL'
            ? '해지는 적용됐고, 결제사 확인이 남아 있습니다. 확인 전에는 환불 완료로 표시하지 않습니다.'
            : '카드 등록 결과를 확인하고 있습니다. 중복 등록하지 말고 잠시 후 상태를 확인해 주세요.'}
        </p>
      ) : null}
      {!registrationPending && (view.canRegister || isFirstRegistration(currentState)) ? (
        <>
          {/* 🔒 "무엇이 열리는가" 는 **아직 한 번도 등록하지 않은 사람**에게만 하는 말이다.
              연체·해지 점주는 이미 그것을 겪었으므로 여기서 다시 설명하지 않는다. */}
          {isFirstRegistration(currentState) ? (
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
            ⚠️ 결제사는 정해졌다(토스페이먼츠, 2026-09-04). 요금 수치는 아직 사람 결정이다.
          */}
          <p className="reg-hint">
            결제는 토스페이먼츠로 처리됩니다. 이용 요금은 확정되는 대로 이 화면에서 안내해
            드립니다.
          </p>
          {tossEnabled ? (
            <button type="button" className="reg-cta" disabled={pending} onClick={payWithToss}>
              카드 등록하기
            </button>
          ) : mockEnabled ? (
            <button type="button" className="reg-cta" disabled={pending} onClick={payWithMock}>
              개발용 모의 결제로 진행
            </button>
          ) : (
            <p className="reg-hint">
              {BLOCKED} 결제 연동 준비 중입니다 — 토스페이먼츠 키가 설정되면 열립니다.
            </p>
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
      {subscription === null ? (
        <p className="shell-warn">청구 내역을 확인하지 못했습니다. 잠시 후 다시 확인해 주세요.</p>
      ) : subscription ? (
        <section aria-labelledby="billing-history-title">
          <h3 id="billing-history-title">청구 내역</h3>
          <p className="reg-hint">카드 등록과 실제 수금은 별도로 확인합니다. 최근 12건을 표시합니다.</p>
          {subscription.pendingChargeCount > 0 ? (
            <p className="shell-warn" role="status">확인이 필요한 청구 {subscription.pendingChargeCount}건</p>
          ) : null}
          {subscription.adjustmentRequiredCount > 0 ? (
            <p className="shell-warn" role="status">
              환불·정산 검토가 필요한 청구 {subscription.adjustmentRequiredCount}건. 검토 결과는 아직 확정되지 않았습니다.
            </p>
          ) : null}
          {subscription.recentCharges.length === 0 ? <p className="reg-hint">기록된 청구가 없습니다.</p> : (
            <ul>
              {subscription.recentCharges.map((charge) => (
                <li key={charge.chargeId}>
                  <strong>{charge.billingPeriod} · <span>{CHARGE_LABELS[charge.status] ?? '상태 미확인'}</span></strong>
                  <p>당시 과금 대상 {charge.billableStores}곳 · {charge.amountMinor === null || charge.currency !== 'KRW'
                    ? '확정 청구 금액 미확인'
                    : `${charge.amountMinor.toLocaleString('ko-KR')}원`}</p>
                  {charge.adjustmentRequired ? <p className="reg-hint">환불·정산 검토 중</p> : null}
                </li>
              ))}
            </ul>
          )}
        </section>
      ) : null}
      {subscription !== undefined ? (
        <button type="button" className="button" disabled={pending}
          onClick={() => startTransition(() => router.refresh())}>결제 상태 새로고침</button>
      ) : null}
      {notice && (
        <div className="reg-notice" role="status">
          {notice}
        </div>
      )}
    </section>
  );
}
