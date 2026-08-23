'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';

import {
  CUSTOMER_RESOLUTION_CODES,
  MANUAL_RESPONSE_KINDS,
  allowedResolutionCodes,
  attestationBody,
  bodyDigest,
  customerReplyStage,
  draftBody,
  latestDraft,
  resolutionLockReason,
  resolveBody,
  type CustomerReplyContext,
} from '@/lib/customer-reply';
import { incidentActionOutcome } from '@/lib/incident-closure';
import { WRITE_SUBJECTS, writeCopy } from '@/lib/write-action';
import { summaryOutcome, summaryRejectionCopy } from '@/lib/incident-intake';

/**
 * F08 문의에 **답하는** 화면 (PLAN_54 C7 Phase 4 · PLAN_42).
 *
 * 🔴 답변 경로는 백엔드·BFF·본문 검증까지 전부 있었는데 **부르는 화면이 0장**이었다.
 *
 * 🔒 **게시하지 않는다.** 이 제품에는 리뷰 채널 커넥터가 없다. 여기서 하는 일은
 *    ① 답변 초안을 저장하고 ② *사람이 직접 게시했다*는 사실을 기록하고 ③ 종결하는
 *    것이다. 화면이 "보냈습니다" 라고 말하면 그것이 가장 비싼 거짓말이 된다.
 *
 * 🔒 **도메인이 막는 것을 미리 잠근다.** 답변류 종결 사유는 게시 진술이 있어야 하고,
 *    초안 채널은 이 문의에 연결된 것이어야 한다. 다 보여 주면 눌러 봐야 422 이고 그
 *    422 는 화면에서 *"입력을 확인해 주세요"* 로만 보인다.
 */

type Phase =
  | { kind: 'idle' }
  | { kind: 'sending' }
  | { kind: 'blocked'; text: string }
  | { kind: 'done'; text: string };

async function storeNote(
  storeId: string,
  body: string,
): Promise<{ ok: true; ref: string } | { ok: false; text: string }> {
  const response = await fetch('/api/redacted-summaries', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      storeId,
      purpose: 'customer_case_body',
      body: body.trim(),
      idempotencyKey: `customer-reply-${crypto.randomUUID()}`,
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
            ? '문의 답변 기능이 아직 열리지 않았습니다.'
            : '내용을 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.',
  };
}

/**
 * 🔒 **읽지 못했으면 여기서 끝난다.** 안쪽을 따로 둔 이유는 스타일이 아니라 타입이다 —
 *    같은 함수 안에서 이른 반환으로 걸러도 TS 는 중첩 함수 안까지 좁혀 주지 않아서,
 *    제출 함수마다 `context!` 를 쓰게 된다. 그 느낌표는 *"없을 수도 있는데 그냥 쓴다"*
 *    는 선언이고, 이 화면에서 그것은 버전 없는 요청(=422)으로 이어진다.
 */
export function CustomerReplyForm({
  storeId,
  context,
}: {
  storeId: string;
  context: CustomerReplyContext | null;
}) {
  if (!context) {
    return (
      <section className="pending-wiring">
        <p className="pending-wiring-what">지금 상태를 읽지 못해 조치를 열지 않았습니다.</p>
        <p className="pending-wiring-owner">화면을 새로 고쳐 주세요.</p>
      </section>
    );
  }
  return <ReplyActions storeId={storeId} context={context} />;
}

function ReplyActions({
  storeId,
  context,
}: {
  storeId: string;
  context: CustomerReplyContext;
}) {
  const router = useRouter();
  const [channel, setChannel] = useState('');
  const [draft, setDraft] = useState('');
  const [action, setAction] = useState('');
  const [reference, setReference] = useState('');
  const [code, setCode] = useState('');
  const [closingNote, setClosingNote] = useState('');
  const [phase, setPhase] = useState<Phase>({ kind: 'idle' });

  async function send(url: string, body: unknown, doneText: string) {
    setPhase({ kind: 'sending' });
    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(body),
      });
      const outcome = incidentActionOutcome(
        response.status,
        await response.json().catch(() => null),
      );
      if (outcome.kind === 'applied') {
        setPhase({ kind: 'done', text: doneText });
        // 🔒 서버 컴포넌트를 다시 그린다 — 안 그리면 버전과 초안 목록이 낡은 채로 남고,
        //    다음 걸음이 조용히 버전 충돌로 실패한다.
        router.refresh();
        return;
      }
      setPhase({ kind: 'blocked', text: writeCopy(outcome, WRITE_SUBJECTS.customer) });
    } catch {
      setPhase({ kind: 'blocked', text: '처리하지 못했습니다. 잠시 후 다시 시도해 주세요.' });
    }
  }

  // ⚠️ **경로를 조각으로 조립하지 않는다.** `base` 같은 변수에 앞부분을 담으면
  //    `/api/customer-cases/…/drafts` 라는 문자열이 소스 어디에도 없게 되고, 그러면
  //    사람이 grep 할 때도 센서가 셀 때도 이 화면은 **호출자가 아닌 것으로 보인다**.
  //    같은 이유가 `manager-feature-route.ts` 와 `IncidentCloseForm` 에도 적혀 있다.
  const id = encodeURIComponent(context.caseId);
  const scope = `?storeId=${encodeURIComponent(storeId)}`;
  const stage = customerReplyStage(context);
  const allowed = allowedResolutionCodes(context);
  const lock = resolutionLockReason(context);
  const draft_ = latestDraft(context);
  const sending = phase.kind === 'sending';
  const notice = phase.kind === 'blocked' ? phase.text : phase.kind === 'done' ? phase.text : '';

  async function submitDraft() {
    setPhase({ kind: 'sending' });
    const note = await storeNote(storeId, draft);
    if (!note.ok) {
      setPhase({ kind: 'blocked', text: note.text });
      return; // 🔒 입력은 그대로 둔다.
    }
    await send(
      `/api/customer-cases/${id}/drafts${scope}`,
      draftBody({
        version: context.version,
        channel,
        bodyRef: note.ref,
        bodySha256: await bodyDigest(draft),
        now: new Date(),
      }),
      '답변 초안을 저장했습니다. 아직 고객에게 가지 않았습니다.',
    );
  }

  async function submitResolve() {
    setPhase({ kind: 'sending' });
    const note = await storeNote(storeId, closingNote);
    if (!note.ok) {
      setPhase({ kind: 'blocked', text: note.text });
      return;
    }
    await send(
      `/api/customer-cases/${id}/resolve${scope}`,
      resolveBody({
        version: context.version,
        code,
        humanAttestationRef: note.ref,
        now: new Date(),
      }),
      '문의를 종결했습니다.',
    );
  }

  if (stage === 'done') {
    return (
      <section className="pending-wiring">
        <p className="pending-wiring-what">종결된 문의입니다.</p>
        <p className="pending-wiring-owner">
          고객이 다시 연락하면 그 내용이 들어올 때 자동으로 다시 열립니다.
        </p>
      </section>
    );
  }

  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">답변</p>
      {/* 🔒 이 화면이 게시하지 않는다는 사실을 맨 위에 둔다. */}
      <p className="pending-wiring-owner">
        여기서 쓴 답변은 <b>고객에게 자동으로 가지 않습니다.</b> 저장한 뒤 직접 게시하고,
        게시했다는 사실을 아래에 기록해 주세요.
      </p>

      <div className="support-form">
        {stage === 'draft' && context.channels.length === 0 ? (
          <p className="shell-warn">
            이 문의에 연결된 채널이 없어 답변 초안을 만들 수 없습니다. 문의가 어디로 들어왔는지
            확인되면 열립니다.
          </p>
        ) : null}

        {stage === 'draft' && context.channels.length > 0 ? (
          <>
            <label htmlFor="reply-channel">어디에 답하나요</label>
            <select
              id="reply-channel"
              value={channel}
              onChange={(event) => setChannel(event.target.value)}
            >
              <option value="">고르기</option>
              {context.channels.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>

            <label htmlFor="reply-body">답변 내용</label>
            <textarea
              id="reply-body"
              rows={6}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder="예) 불편을 드려 죄송합니다. 해당 메뉴는 재조리해 드리겠습니다."
            />
            <p className="reg-hint">
              전화번호·주소 같은 개인정보는 적지 말아 주세요. 저장 전에 서버가 확인하고,
              들어 있으면 되돌려 드립니다.
            </p>

            <div className="actions">
              <button
                className="button"
                type="button"
                disabled={sending || !channel || !draft.trim()}
                onClick={() => void submitDraft()}
              >
                {sending ? '저장하는 중…' : '초안 저장'}
              </button>
            </div>
          </>
        ) : null}

        {stage === 'attest' ? (
          <>
            <p className="pending-wiring-owner">
              초안이 저장돼 있습니다. 직접 게시하셨다면 아래에 기록해 주세요 — 그래야 종결할
              수 있습니다.
            </p>
            <label htmlFor="attest-action">어떻게 전하셨나요</label>
            <select
              id="attest-action"
              value={action}
              onChange={(event) => setAction(event.target.value)}
            >
              <option value="">고르기</option>
              {MANUAL_RESPONSE_KINDS.map((kind) => (
                <option key={kind.value} value={kind.value}>
                  {kind.label}
                </option>
              ))}
            </select>

            <label htmlFor="attest-reference">어디에 남기셨나요</label>
            <input
              id="attest-reference"
              type="text"
              value={reference}
              onChange={(event) => setReference(event.target.value)}
              placeholder="예) 네이버 리뷰 답글 링크, 통화 일시"
            />
            {/* 🔒 같은 값을 두 번 쓰면 백엔드가 422 로 막는다 — 미리 말해 준다. */}
            {context.attestedReferences.includes(reference.trim()) && reference.trim() ? (
              <p className="shell-warn">이미 기록한 곳입니다. 다른 게시 위치를 적어 주세요.</p>
            ) : null}

            <div className="actions">
              <button
                className="button"
                type="button"
                disabled={
                  sending ||
                  !action ||
                  !reference.trim() ||
                  context.attestedReferences.includes(reference.trim())
                }
                onClick={() =>
                  void send(
                    `/api/customer-cases/${id}/manual-publish-attestations${scope}`,
                    attestationBody({
                      version: context.version,
                      // 🔒 가장 최근 초안을 **판번호와 채널 함께** 가리킨다.
                      draft: draft_ ?? { version: 1, channel: '' },
                      externalReference: reference.trim(),
                      action,
                      now: new Date(),
                    }),
                    '답변했다고 기록했습니다.',
                  )
                }
              >
                {sending ? '기록하는 중…' : '답변했다고 기록'}
              </button>
            </div>
          </>
        ) : null}

        {allowed.length > 0 ? (
          <>
            <label htmlFor="resolve-code">어떻게 마무리됐나요</label>
            <select
              id="resolve-code"
              value={code}
              onChange={(event) => setCode(event.target.value)}
            >
              <option value="">고르기</option>
              {CUSTOMER_RESOLUTION_CODES.filter((item) => allowed.includes(item.value)).map(
                (item) => (
                  <option key={item.value} value={item.value}>
                    {item.label} — {item.hint}
                  </option>
                ),
              )}
            </select>
            {/* 🔒 잠긴 이유를 말한다. 말하지 않으면 목록이 짧은 것이 고장으로 읽힌다. */}
            {lock ? <p className="reg-hint">{lock}</p> : null}

            <label htmlFor="resolve-note">마무리 기록</label>
            <textarea
              id="resolve-note"
              rows={3}
              value={closingNote}
              onChange={(event) => setClosingNote(event.target.value)}
              placeholder="예) 전화로 사과드리고 재방문 쿠폰을 드렸습니다."
            />

            <div className="actions">
              <button
                className="button secondary"
                type="button"
                disabled={sending || !code || !closingNote.trim()}
                onClick={() => void submitResolve()}
              >
                {sending ? '보내는 중…' : '종결하기'}
              </button>
            </div>
          </>
        ) : null}

        {notice ? (
          <p className={phase.kind === 'blocked' ? 'shell-warn' : 'reg-hint'} role="status">
            {notice}
          </p>
        ) : null}
      </div>
    </section>
  );
}
