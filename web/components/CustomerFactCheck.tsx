'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';

import {
  CUSTOMER_CASE_ENVELOPE,
  FACT_REQUEST_TARGETS,
  FACT_RESPONSE_ENVELOPE,
  factRequestBody,
  factResponseBody,
  factTargetLabel,
} from '@/lib/customer-intake';
import type { CustomerReplyContext } from '@/lib/customer-reply';
import { WRITE_SUBJECTS, writeCopy, writeOutcome, type WriteEnvelope } from '@/lib/write-action';
import { summaryOutcome, summaryRejectionCopy } from '@/lib/incident-intake';

/**
 * 문의 **사실 확인** (PLAN_54 C7 Phase 5 · PLAN_42).
 *
 * 🔒 **고객에게 되묻는 것이 아니다.** 도메인이 outbound **내부** 채널
 *    (`internal_fact_request:<대상>`)만 받고, `external_message_id` 가 있으면 거부한다
 *    (`customer_case.py:543`). 화면 문구도 그대로 말해야 한다 — 아니면 점주는
 *    고객에게 질문이 나간 줄 안다.
 *
 * 🔒 **목적을 고르게 하지 않는다.** 목적 없이 다시 묻지 않는다는 것이 그 필드의 존재
 *    이유인데, 고르게 만들면 고르는 사람이 목적을 정하게 되고 목적 제한이 형식이 된다.
 */

type Phase =
  | { kind: 'idle' }
  | { kind: 'sending' }
  | { kind: 'blocked'; text: string }
  | { kind: 'done'; text: string };

async function storeNote(
  storeId: string,
  body: string,
  token: string,
): Promise<{ ok: true; ref: string } | { ok: false; text: string }> {
  const response = await fetch('/api/redacted-summaries', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      storeId,
      purpose: 'customer_case_body',
      body: body.trim(),
      idempotencyKey: token,
    }),
  });
  const outcome = summaryOutcome(response.status, await response.json().catch(() => null));
  if (outcome.kind === 'stored') return { ok: true, ref: outcome.ref };
  return {
    ok: false,
    text:
      outcome.kind === 'rejected'
        ? summaryRejectionCopy(outcome.reason)
        : outcome.kind === 'denied'
          ? '이 매장의 문의를 변경할 권한이 없습니다.'
          : outcome.kind === 'gated'
            ? '사실 확인 기능이 아직 열리지 않았습니다.'
            : '내용을 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.',
  };
}

/**
 * 🔒 안쪽을 따로 둔 이유는 스타일이 아니라 타입이다 — 같은 함수 안에서 이른 반환으로
 *    걸러도 TS 는 중첩 함수 안까지 좁혀 주지 않아서 제출 함수마다 `context!` 를 쓰게
 *    된다. 그 느낌표는 *"없을 수도 있는데 그냥 쓴다"* 는 선언이고, 여기서 그것은 버전
 *    없는 요청(=422)으로 이어진다.
 */
export function CustomerFactCheck({
  storeId,
  context,
}: {
  storeId: string;
  context: CustomerReplyContext | null;
}) {
  // 종결된 문의에는 확인할 것이 없다. 읽지 못했으면 조치를 열지 않는다.
  if (!context || context.state === 'resolved') return null;
  return <FactActions storeId={storeId} context={context} />;
}

function FactActions({
  storeId,
  context,
}: {
  storeId: string;
  context: CustomerReplyContext;
}) {
  const router = useRouter();
  const [target, setTarget] = useState('staff');
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState('');
  const [evidence, setEvidence] = useState('');
  const [phase, setPhase] = useState<Phase>({ kind: 'idle' });

  const pending = context.pendingFacts;
  const sending = phase.kind === 'sending';
  const notice = phase.kind === 'blocked' ? phase.text : phase.kind === 'done' ? phase.text : '';
  const id = encodeURIComponent(context.caseId);
  const scope = `?storeId=${encodeURIComponent(storeId)}`;

  async function send(
    url: string,
    body: unknown,
    doneText: string,
    envelope: WriteEnvelope,
  ) {
    setPhase({ kind: 'sending' });
    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(body),
      });
      const outcome = writeOutcome(
        response.status,
        await response.json().catch(() => null),
        envelope,
      );
      if (outcome.kind === 'applied') {
        setPhase({ kind: 'done', text: doneText });
        router.refresh();
        return;
      }
      setPhase({ kind: 'blocked', text: writeCopy(outcome, WRITE_SUBJECTS.customer) });
    } catch {
      setPhase({ kind: 'blocked', text: '처리하지 못했습니다. 잠시 후 다시 시도해 주세요.' });
    }
  }

  async function ask() {
    setPhase({ kind: 'sending' });
    const note = await storeNote(storeId, question, `fact-question-${crypto.randomUUID()}`);
    if (!note.ok) {
      setPhase({ kind: 'blocked', text: note.text });
      return; // 🔒 입력은 그대로 둔다.
    }
    await send(
      `/api/customer-cases/${id}/fact-requests${scope}`,
      factRequestBody({
        version: context.version,
        requestedFrom: target,
        questionBundleRef: note.ref,
        now: new Date(),
      }),
      '확인 요청을 남겼습니다. 고객에게는 나가지 않습니다.',
      CUSTOMER_CASE_ENVELOPE,
    );
  }

  async function reply(requestRef: string) {
    setPhase({ kind: 'sending' });
    const token = crypto.randomUUID();
    const value = await storeNote(storeId, answer, `fact-value-${token}`);
    if (!value.ok) {
      setPhase({ kind: 'blocked', text: value.text });
      return;
    }
    // 🔒 근거를 **따로** 저장한다. 계약이 값과 근거를 다른 필드로 받는다 —
    //    같은 참조를 둘 다에 실으면 둘 중 하나가 거짓이 된다.
    const proof = await storeNote(storeId, evidence, `fact-evidence-${token}`);
    if (!proof.ok) {
      setPhase({ kind: 'blocked', text: proof.text });
      return;
    }
    await send(
      `/api/customer-cases/${id}/fact-responses${scope}`,
      factResponseBody({
        version: context.version,
        factRequestRef: requestRef,
        redactedValueRef: value.ref,
        redactedEvidenceRef: proof.ref,
        idempotencyKey: `fact-response-${token}`,
        now: new Date(),
      }),
      '확인 내용을 기록했습니다.',
      FACT_RESPONSE_ENVELOPE,
    );
  }

  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">사실 확인</p>
      <p className="pending-wiring-owner">
        답변에 쓸 사실을 <b>직원에게</b> 묻습니다. <b>고객에게는 나가지 않습니다.</b>
      </p>

      <div className="support-form">
        {pending.length === 0 ? (
          <>
            <label htmlFor="fact-target">누구에게 물어볼까요</label>
            <select
              id="fact-target"
              value={target}
              onChange={(event) => setTarget(event.target.value)}
            >
              {FACT_REQUEST_TARGETS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>

            <label htmlFor="fact-question">무엇을 확인해야 하나요</label>
            <textarea
              id="fact-question"
              rows={3}
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              placeholder="예) 토요일 6시 예약이 실제로 접수됐는지 확인해 주세요."
            />

            <div className="actions">
              <button
                className="button secondary"
                type="button"
                disabled={sending || !question.trim()}
                onClick={() => void ask()}
              >
                {sending ? '보내는 중…' : '확인 요청'}
              </button>
            </div>
          </>
        ) : (
          <>
            {/* 🔒 답이 온 요청에 또 답하면 도메인이 막는다 — 아직 답 없는 것만 보여 준다. */}
            <p className="reg-hint">
              {factTargetLabel(pending[0].requestedFrom)} 확인 요청이 아직 답을 기다리고 있습니다.
            </p>

            <label htmlFor="fact-answer">확인된 사실</label>
            <textarea
              id="fact-answer"
              rows={3}
              value={answer}
              onChange={(event) => setAnswer(event.target.value)}
              placeholder="예) 예약은 접수됐지만 시간이 7시로 적혀 있었습니다."
            />

            <label htmlFor="fact-evidence">무엇을 보고 확인했나요</label>
            <textarea
              id="fact-evidence"
              rows={2}
              value={evidence}
              onChange={(event) => setEvidence(event.target.value)}
              placeholder="예) 예약 장부 8월 22일 항목을 직접 확인했습니다."
            />

            <div className="actions">
              <button
                className="button secondary"
                type="button"
                disabled={sending || !answer.trim() || !evidence.trim()}
                onClick={() => void reply(pending[0].requestRef)}
              >
                {sending ? '기록하는 중…' : '확인 내용 기록'}
              </button>
            </div>
          </>
        )}

        {notice ? (
          <p className={phase.kind === 'blocked' ? 'shell-warn' : 'reg-hint'} role="status">
            {notice}
          </p>
        ) : null}
      </div>
    </section>
  );
}
