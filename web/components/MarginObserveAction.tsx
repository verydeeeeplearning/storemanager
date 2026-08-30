'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';

import {
  observationBody,
  observationFailureMessage,
  observationSentence,
  parseObservationResult,
} from '@/lib/margin-observation';

/**
 * **이 계산을 근거로 남기기** (PLAN_54 C2 Phase 6).
 *
 * 🔴 마진 화면은 손실 메뉴를 보여 주고 **거기서 끝났다.** 근거를 남기는 엔드포인트도,
 *    그 근거에서 알림함 카드를 만드는 투영도 완성돼 있었는데 **부르는 production
 *    코드가 0곳**이었다. 화면이 문제를 보여 주고 다음 걸음이 없으면 그건 진단이 아니라
 *    구경이다.
 *
 * 🔒 **누른 순간에만 기록한다.** 화면을 여는 것만으로 쌓이면 점주는 자기가 만들지 않은
 *    사건을 알림함에서 보게 된다. DB 트리거도 사람 행위자를 요구한다 — 배치는 이 문을
 *    못 연다.
 */

type Submit =
  | { kind: 'idle' }
  | { kind: 'sending' }
  | { kind: 'done'; message: string }
  | { kind: 'failed'; message: string };

export function MarginObserveAction({
  storeId,
  businessDate,
}: {
  storeId: string;
  businessDate: string;
}) {
  const router = useRouter();
  const [submit, setSubmit] = useState<Submit>({ kind: 'idle' });
  const body = observationBody(storeId, businessDate);
  const sending = submit.kind === 'sending';

  async function send() {
    if (!body || sending) return;
    setSubmit({ kind: 'sending' });
    try {
      const response = await fetch('/api/finance/margin-observations', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (!response.ok) {
        setSubmit({ kind: 'failed', message: observationFailureMessage(response.status) });
        return;
      }
      const result = parseObservationResult(await response.json());
      if (!result) {
        // 🔒 못 읽은 응답을 성공 문구로 덮지 않는다. 기록은 됐을 수 있으니 실패라고도
        //    말하지 않는다 — 확인할 곳을 가리킨다.
        setSubmit({
          kind: 'failed',
          message: '기록 결과를 읽지 못했습니다. 알림함에서 확인해 주세요.',
        });
        return;
      }
      setSubmit({ kind: 'done', message: observationSentence(result) });
      // 🔒 알림함 건수가 바뀌었으니 화면을 다시 읽는다.
      router.refresh();
    } catch {
      setSubmit({ kind: 'failed', message: '기록하지 못했습니다. 연결을 확인해 주세요.' });
    }
  }

  return (
    <section className="pending-wiring" aria-labelledby="margin-observe-title">
      <h2 id="margin-observe-title" className="pending-wiring-what">
        근거로 남기기
      </h2>
      <p className="reg-hint">
        지금 화면의 계산을 그대로 기록하고, 확인이 필요한 항목은 알림함으로 보냅니다. 기록은
        고치거나 지울 수 없습니다.
      </p>
      {/* 🔴 클래스 없는 맨 버튼이라 브라우저 기본 크기(**28.5px**)로 렌더됐다 —
          `--touch-min: 48px` 의 60% 다(리뷰 D-07). 같은 폼의 다른 버튼들은 `.button` 을
          쓰고 있었다: 규칙이 아니라 **누락**이었다. */}
      <button className="button primary" type="button" onClick={send} disabled={!body || sending}>
        {sending ? '기록하는 중…' : '이 계산을 근거로 남기기'}
      </button>
      {submit.kind === 'done' && (
        <p className="reg-hint" role="status">
          {submit.message}
        </p>
      )}
      {submit.kind === 'failed' && (
        <p className="reg-hint" role="alert">
          {submit.message}
        </p>
      )}
    </section>
  );
}
