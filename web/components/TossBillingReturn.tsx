'use client';

import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';

import {
  customerKeyMatches,
  parseTossReturn,
  SUBSCRIPTION_PLAN_REF,
  tossFailureMessage,
} from '@/lib/toss-billing';

/**
 * 토스 결제창에서 되돌아온 뒤 — `authKey` 를 서버로 보내 빌링키로 바꾼다 (B1 결정 2026-09-04).
 *
 * 🔒 **`authKey` 는 일회용이다.** React strict mode 는 effect 를 두 번 돌리므로 ref 로 한 번만
 *    보낸다. 두 번 보내면 두 번째가 거절되고, 그 거절이 첫 번째의 성공을 덮어 화면에 실패로
 *    보인다.
 *
 * 🔒 **되돌아온 `customerKey` 를 서버 값과 대조한다.** 다르면 보내지 않는다 — 서버는 자기
 *    값으로 발급을 시도해 토스에서 거절당하고, 그 거절은 화면에서 *카드 문제*로 읽힌다.
 *
 * 🔒 실패의 종류를 가른다. 카드 거절(점주가 고칠 수 있다)과 결제사 연결 실패(기다리면 된다)를
 *    한 문장으로 접으면 장애 중에 점주에게 카드를 바꾸라고 말한다 — 포트가 둘을 가르는 이유다.
 */

type Phase =
  | { readonly kind: 'working' }
  | { readonly kind: 'done' }
  | { readonly kind: 'pending'; readonly message: string }
  | { readonly kind: 'failed'; readonly message: string };

const RETURN_TO = '/settings/billing';
const CURRENT_URL = '/api/billing/subscriptions/current';

async function readJson(response: Response | null): Promise<Record<string, unknown> | null> {
  if (!response) return null;
  const body: unknown = await response.json().catch(() => null);
  return body && typeof body === 'object' ? (body as Record<string, unknown>) : null;
}

/**
 * 활성 구독의 결제수단 교체. 결과는 응답과 갱신된 현재 상태를 함께 보고 가른다.
 * 결제수단 응답에는 작업 상태가 없으므로, 결과가 불명인 교체를 성공으로 말하지 않으려고
 * 현재 구독을 다시 읽는다.
 */
async function replaceMethod(authKey: string): Promise<Phase> {
  const response = await fetch('/api/billing/payment-methods', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ paymentMethodToken: authKey }),
  }).catch(() => null);
  if (!response || !response.ok) {
    return {
      kind: response?.status === 403 ? 'failed' : 'pending',
      message:
        response?.status === 403
          ? '결제수단 변경은 계정 관리자만 할 수 있습니다.'
          : '등록 요청 결과를 확인하지 못했습니다. 중복 등록 전에 결제 화면에서 현재 상태를 확인해 주세요.',
    };
  }
  const body = await readJson(response);
  if (typeof body?.declineReason === 'string') {
    return { kind: 'failed', message: '카드사가 새 카드를 거절했습니다. 기존 카드는 그대로 사용됩니다. 다른 카드로 다시 시도해 주세요.' };
  }
  const refreshed = await readJson(await fetch(CURRENT_URL).catch(() => null));
  if (refreshed?.operationState === 'DECLINED') {
    return { kind: 'failed', message: '카드사가 새 카드를 거절했습니다. 기존 카드는 그대로 사용됩니다. 다른 카드로 다시 시도해 주세요.' };
  }
  if (!body || refreshed?.operationState !== 'SUCCEEDED') {
    return { kind: 'pending', message: '카드 변경 결과를 확인하지 못했습니다. 기존 카드는 그대로 사용됩니다. 결제 화면에서 상태를 확인해 주세요.' };
  }
  return { kind: 'done' };
}

export function TossBillingReturn() {
  const params = useSearchParams();
  const router = useRouter();
  const started = useRef(false);
  const [phase, setPhase] = useState<Phase>({ kind: 'working' });
  const query = params.toString();

  useEffect(() => {
    if (started.current) return;
    started.current = true;

    const returned = parseTossReturn(new URLSearchParams(query));
    if (returned.kind === 'fail') {
      setPhase({ kind: 'failed', message: tossFailureMessage(returned.code) });
      return;
    }
    if (returned.kind === 'invalid') {
      setPhase({
        kind: 'failed',
        message: '결제창에서 돌아온 정보가 올바르지 않습니다. 처음부터 다시 시도해 주세요.',
      });
      return;
    }

    void (async () => {
      const current = await readJson(await fetch(CURRENT_URL).catch(() => null));
      const expected =
        typeof current?.paymentCustomerKey === 'string' ? current.paymentCustomerKey : '';
      if (!customerKeyMatches(returned.customerKey, expected)) {
        setPhase({
          kind: 'failed',
          message: '결제창의 고객 정보가 이 계정과 맞지 않습니다. 처음부터 다시 시도해 주세요.',
        });
        return;
      }

      // 🔒 이미 결제가 활성인 점주가 결제창으로 돌아왔다면 카드만 바꾸는 것이다. 구독 등록으로
      //    보내면 구독 revision이 계약 변경으로 올라가 승인된 청구 주기가 전송되지 못한다.
      if (current?.state === 'PAYMENT_ACTIVE') {
        const outcome = await replaceMethod(returned.authKey);
        setPhase(outcome);
        if (outcome.kind === 'done') router.replace(RETURN_TO);
        return;
      }

      const response = await fetch('/api/billing/subscriptions', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          paymentMethodToken: returned.authKey,
          planRef: SUBSCRIPTION_PLAN_REF,
        }),
      }).catch(() => null);
      if (!response || !response.ok) {
        setPhase({
          kind: response?.status === 403 ? 'failed' : 'pending',
          message:
            response?.status === 403
              ? '결제 등록은 계정 관리자만 할 수 있습니다.'
              : '등록 요청 결과를 확인하지 못했습니다. 중복 등록 전에 결제 화면에서 현재 상태를 확인해 주세요.',
        });
        return;
      }

      const body = await readJson(response);
      if (body?.state === 'CANCELLED') {
        setPhase({ kind: 'pending', message: '구독 해지가 유지되고 있습니다. 결제 화면에서 현재 상태를 확인해 주세요.' });
        return;
      }
      if (!body || body.operationState === 'PENDING' || body.operationState === 'UNKNOWN') {
        setPhase({ kind: 'pending', message: '카드 등록 결과를 확인하고 있습니다. 중복 등록하지 말고 결제 화면에서 상태를 확인해 주세요.' });
        return;
      }
      if (body.operationState === 'DECLINED') {
        setPhase({ kind: 'failed', message: '카드사가 등록을 거절했습니다. 다른 카드로 다시 시도해 주세요.' });
        return;
      }
      if (body?.state !== 'PAYMENT_ACTIVE') {
        // 🔒 거절과 연결 실패를 가른다 — 백엔드는 거절일 때만 `declineReason` 을 싣는다.
        const reason = typeof body?.declineReason === 'string' ? body.declineReason : '';
        setPhase({
          kind: 'failed',
          message: reason
            ? `카드사가 등록을 거절했습니다 (${reason}). 다른 카드로 다시 시도해 주세요.`
            : '결제사와 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.',
        });
        return;
      }

      setPhase({ kind: 'done' });
      router.replace(RETURN_TO);
    })();
  }, [query, router]);

  return (
    <section className="pending-wiring" aria-live="polite">
      {phase.kind === 'working' ? (
        <>
          <p className="pending-wiring-what">카드를 등록하고 있습니다.</p>
          <p className="pending-wiring-owner">이 화면을 닫지 말고 잠시 기다려 주세요.</p>
        </>
      ) : phase.kind === 'done' ? (
        <>
          <p className="pending-wiring-what">카드가 등록됐습니다.</p>
          <p className="pending-wiring-owner">
            <Link href={RETURN_TO}>결제 · 구독 화면으로 이동</Link>
          </p>
        </>
      ) : (
        <>
          <p className="pending-wiring-what">{phase.message}</p>
          <p className="pending-wiring-owner">
            <Link href={RETURN_TO}>결제 · 구독 화면으로 돌아가기</Link>
          </p>
        </>
      )}
    </section>
  );
}
