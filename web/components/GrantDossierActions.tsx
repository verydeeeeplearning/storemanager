'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';

import {
  DOSSIER_ACTION_COPY,
  DOSSIER_ENVELOPE,
  actionPath,
  documentSelectPath,
  openActions,
  reviewBody,
  submissionBody,
  submissionIssues,
  supplementBody,
  supplementIssues,
  versionBody,
  type DossierActionContext,
} from '@/lib/dossier-actions';
import { orderActionCopy } from '@/lib/order-actions';
import { writeOutcome } from '@/lib/write-action';

/**
 * 준비실 안에서 하는 **변경** (PLAN_54 C9 Phase 6).
 *
 * 🔒 **무엇을 그릴지는 봉투가 정한다.** `available_actions` 는 백엔드가 상태·신선도·
 *    마감·보존기한을 함께 보고 계산한 목록이다. 화면이 상태만 보고 짐작하면 판단이
 *    갈리는 순간 100% 실패하는 버튼이 생긴다 — 이 레포가 동의 철회에서 겪은 모양이다.
 *
 * 🔒 그 위에 **우리가 부를 수 있는 것**으로 한 번 더 좁힌다(`SUPPORTED_ACTIONS`).
 *    `answer_safe_facts` 는 `safe-fact:` 참조를 요구하는데 그것을 만드는 생산자가 이
 *    제품에 없다 — 지어내 보내면 DB 트리거가 거절한다. 그 공백은 센서에 등재돼 있다.
 */

type Phase =
  | { kind: 'idle' }
  | { kind: 'sending'; action: string }
  | { kind: 'blocked'; text: string };

export function GrantDossierActions({ context }: { context: DossierActionContext | null }) {
  const router = useRouter();
  const [phase, setPhase] = useState<Phase>({ kind: 'idle' });
  const [portal, setPortal] = useState('');
  const [reference, setReference] = useState('');
  const [requestRef, setRequestRef] = useState('');

  if (!context) return null;
  const open = openActions(context);
  if (open.length === 0 && context.unselectedDocuments.length === 0) return null;

  async function send(action: string, url: string, body: Record<string, unknown>) {
    setPhase({ kind: 'sending', action });
    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(body),
      });
      const outcome = writeOutcome(
        response.status,
        await response.json().catch(() => null),
        DOSSIER_ENVELOPE,
      );
      if (outcome.kind === 'applied') {
        setPhase({ kind: 'idle' });
        setPortal('');
        setReference('');
        setRequestRef('');
        // 🔒 판 번호가 오르므로 **반드시** 다시 읽는다. 안 그러면 다음 조치가 422 다.
        router.refresh();
        return;
      }
      setPhase({ kind: 'blocked', text: orderActionCopy(outcome) });
    } catch {
      setPhase({ kind: 'blocked', text: '처리하지 못했습니다. 잠시 후 다시 시도해 주세요.' });
    }
  }

  const sending = phase.kind === 'sending';
  const submission = submissionIssues({ portal, reference });
  const supplement = supplementIssues({ requestRef });

  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">지금 할 수 있는 일</p>
      {phase.kind === 'blocked' && (
        <p className="shell-warn" role="status">
          {phase.text}
        </p>
      )}

      {context.unselectedDocuments.length > 0 && open.includes('select_approved_document') && (
        <div className="support-form">
          <p className="reg-hint">{DOSSIER_ACTION_COPY.select_approved_document.effect}</p>
          {context.unselectedDocuments.map((documentRef) => (
            <button
              key={documentRef}
              className="button secondary"
              type="button"
              disabled={sending}
              onClick={() =>
                send(
                  'select_approved_document',
                  documentSelectPath(context, documentRef),
                  versionBody(context),
                )
              }
            >
              {documentRef.replace('document:approved:', '')} — 이 서류를 쓰겠습니다
            </button>
          ))}
        </div>
      )}

      {open.includes('record_manual_submission') && (
        <div className="support-form">
          <p className="reg-hint">{DOSSIER_ACTION_COPY.record_manual_submission.effect}</p>
          <label htmlFor="dossier-portal">어디에 접수하셨나요</label>
          <input
            id="dossier-portal"
            type="text"
            value={portal}
            onChange={(event) => setPortal(event.target.value)}
            placeholder="예) 기업마당"
          />
          <label htmlFor="dossier-reference">접수번호</label>
          <input
            id="dossier-reference"
            type="text"
            value={reference}
            onChange={(event) => setReference(event.target.value)}
          />
          {submission.length > 0 && <p className="reg-hint">🔒 {submission[0].message}</p>}
          <button
            className="button"
            type="button"
            disabled={sending || submission.length > 0}
            onClick={() =>
              send(
                'record_manual_submission',
                actionPath(context, 'record_manual_submission')!,
                submissionBody(context, { portal, reference }, new Date()),
              )
            }
          >
            {DOSSIER_ACTION_COPY.record_manual_submission.title}
          </button>
        </div>
      )}

      {open.includes('record_supplement_request') && (
        <div className="support-form">
          <p className="reg-hint">{DOSSIER_ACTION_COPY.record_supplement_request.effect}</p>
          <label htmlFor="dossier-supplement">보완 요청 번호</label>
          <input
            id="dossier-supplement"
            type="text"
            value={requestRef}
            onChange={(event) => setRequestRef(event.target.value)}
          />
          {supplement.length > 0 && <p className="reg-hint">🔒 {supplement[0].message}</p>}
          <button
            className="button secondary"
            type="button"
            disabled={sending || supplement.length > 0}
            onClick={() =>
              send(
                'record_supplement_request',
                actionPath(context, 'record_supplement_request')!,
                supplementBody(context, { requestRef, fields: [] }, new Date()),
              )
            }
          >
            {DOSSIER_ACTION_COPY.record_supplement_request.title}
          </button>
        </div>
      )}

      <div className="actions">
        {open.includes('review_for_manual_submission') && (
          <button
            className="button"
            type="button"
            disabled={sending}
            onClick={() =>
              send(
                'review_for_manual_submission',
                actionPath(context, 'review_for_manual_submission')!,
                reviewBody(context, new Date()),
              )
            }
          >
            {DOSSIER_ACTION_COPY.review_for_manual_submission.title}
          </button>
        )}
        {open.includes('cancel') && (
          <button
            className="button secondary"
            type="button"
            disabled={sending}
            onClick={() => send('cancel', actionPath(context, 'cancel')!, versionBody(context))}
          >
            {DOSSIER_ACTION_COPY.cancel.title}
          </button>
        )}
      </div>
    </section>
  );
}
