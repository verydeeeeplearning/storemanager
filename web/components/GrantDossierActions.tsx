'use client';

import { BLOCKED } from '@/lib/hint-glyph';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import Link from 'next/link';
import { GrantDossierStart } from './GrantDossierStart';
import { GrantDossierFactAnswers } from './GrantDossierFactAnswers';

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
import { useWriteAction } from '@/lib/use-write-action';
import { WRITE_SUBJECTS } from '@/lib/write-action';

/**
 * 준비실 안에서 하는 **변경** (PLAN_54 C9 Phase 6).
 *
 * 🔒 **무엇을 그릴지는 봉투가 정한다.** `available_actions` 는 백엔드가 상태·신선도·
 *    마감·보존기한을 함께 보고 계산한 목록이다. 화면이 상태만 보고 짐작하면 판단이
 *    갈리는 순간 100% 실패하는 버튼이 생긴다 — 이 레포가 동의 철회에서 겪은 모양이다.
 *
 * 🔒 그 위에 **우리가 부를 수 있는 것**으로 한 번 더 좁힌다(`SUPPORTED_ACTIONS`).
 *    질문 답변은 실제 값을 보내고 서버가 참조를 생성합니다. 현재 Case에 필요한
 *    항목만 입력하며 응답 유실 뒤에는 같은 본문과 멱등 키로 다시 확인합니다.
 */

export function GrantDossierActions({ context }: { context: DossierActionContext | null }) {
  const router = useRouter();
  const write = useWriteAction({
    envelope: DOSSIER_ENVELOPE,
    subject: WRITE_SUBJECTS.dossier,
  });
  const [portal, setPortal] = useState('');
  const [reference, setReference] = useState('');
  const [requestRef, setRequestRef] = useState('');

  if (!context) return null;
  const open = openActions(context);
  if (open.length === 0 && context.unselectedDocuments.length === 0
    && !context.parentPreparationCaseId && !context.nextPreparationCaseIds?.length) return null;

  async function send(action: string, url: string, body: Record<string, unknown>) {
    const { outcome } = await write.send({ url, body, action });
    if (outcome.kind !== 'applied') return;
    write.reset();
    setPortal('');
    setReference('');
    setRequestRef('');
    // 🔒 판 번호가 오르므로 **반드시** 다시 읽는다. 안 그러면 다음 조치가 422 다.
    router.refresh();
  }

  const sending = write.sending;
  const submission = submissionIssues({ portal, reference });
  const supplement = supplementIssues({ requestRef });

  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">지금 할 수 있는 일</p>
      {context.parentPreparationCaseId && <Link
        href={`/store/grants/dossiers/${encodeURIComponent(context.parentPreparationCaseId)}`}>
        이전 준비 기록 보기</Link>}
      {context.nextPreparationCaseIds?.map((caseId) => <Link key={caseId}
        href={`/store/grants/dossiers/${encodeURIComponent(caseId)}`}>새 준비실로 이동</Link>)}
      {open.includes('prepare_next_round') && context.storeId && context.nextRoundContext
        && context.version !== null && <GrantDossierStart storeId={context.storeId}
          context={context.nextRoundContext} prepareFrom={{ caseId: context.caseId, version: context.version }} />}
      {write.notice && (
        <p className="shell-warn" role="status">
          {write.notice}
        </p>
      )}
      {open.includes('answer_safe_facts') && <GrantDossierFactAnswers key={context.caseId} context={context} />}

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
          {submission.length > 0 && <p className="reg-hint">{BLOCKED} {submission[0].message}</p>}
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
          {supplement.length > 0 && <p className="reg-hint">{BLOCKED} {supplement[0].message}</p>}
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
