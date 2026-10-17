'use client';

import { useRouter } from 'next/navigation';
import { useRef, useState } from 'react';
import { approvedTerm, loadConsentContext, termCommand, type ConsentCommand } from '@/lib/consent-contract';

import {
  DOSSIER_CONSENT,
  DOSSIER_ENVELOPE,
  createBody,
  createPath,
  startIssues,
  type DossierStartContext,
} from '@/lib/dossier-actions';
import { useWriteAction } from '@/lib/use-write-action';
import { WRITE_SUBJECTS } from '@/lib/write-action';

/**
 * 준비실에 **들어가는 문** (PLAN_54 C9 Phase 6).
 *
 * 🔴 이 문이 없어서 준비실 전체가 도달 불가였다. 백엔드에 생성 1 + 변경 6, BFF 에 경로
 *    허용목록과 본문 검증기 6종이 **이미 다 있었는데** 부르는 코드가 0건이었다.
 *
 * 🔒 **동의를 먼저 받는다 — 그리고 `channel` 이 정확해야 한다.** 백엔드는
 *    `purpose='grant_application_preparation' AND channel='product' AND status='granted'`
 *    인 본인 동의를 요구한다. 기존 동의 화면은 `channel: 'web'` 을 쓰므로 그것을 재사용하면
 *    동의는 저장되는데 준비 시작은 **영원히 거부**된다 — 그리고 화면에는 "권한이 없습니다"
 *    로만 보인다.
 *
 * ⚠️ 동의는 **누르는 순간** 받는다. 미리 받아 두면 준비를 시작하지 않을 사람에게서도
 *    목적 동의를 받게 된다.
 */

export function GrantDossierStart({
  storeId,
  context,
  prepareFrom,
}: {
  storeId: string;
  context: DossierStartContext | null | undefined;
  prepareFrom?: { caseId: string; version: number };
}) {
  const router = useRouter();
  const write = useWriteAction({
    envelope: DOSSIER_ENVELOPE,
    subject: WRITE_SUBJECTS.dossierStart,
  });
  const [open, setOpen] = useState(false);
  const [catalog, setCatalog] = useState<Awaited<ReturnType<typeof loadConsentContext>>>(null);
  const [catalogFailed, setCatalogFailed] = useState(false);
  const [creationUncertain, setCreationUncertain] = useState(false);
  const consentCommandRef = useRef<ConsentCommand | null>(null);
  const createCommandRef = useRef<{ key: string; url: string; body: Record<string, unknown> } | null>(null);
  const term = catalog?.terms.find((item) => item.purpose === DOSSIER_CONSENT.purpose && item.channel === DOSSIER_CONSENT.channel);
  async function openConsent() {
    setOpen(true);
    const loaded = await loadConsentContext();
    setCatalog(loaded);
    setCatalogFailed(!loaded);
  }

  // 🔒 준비할 수 없는 공고에는 버튼을 만들지 않는다 — 눌러 봐야 거부다.
  if (!context) return null;
  const issues = startIssues(context, new Date());
  if (issues.length > 0 && !creationUncertain) return null;

  async function sendCreation() {
    if (!createCommandRef.current || !context) return;
    const created = await write.send({
      url: createCommandRef.current.url,
      action: 'create',
      body: createCommandRef.current.body,
    });
    if (created.outcome.kind === 'failed') {
      setCreationUncertain(true);
      write.block('준비실 생성 여부를 확인하지 못했습니다. 같은 요청으로 다시 확인해 주세요.');
      return;
    }
    setCreationUncertain(false);
    if (created.outcome.kind !== 'applied') return;
    const caseId = caseIdOf(created.payload);
    if (caseId) router.push(`/store/grants/dossiers/${encodeURIComponent(caseId)}`);
    else router.refresh();
  }

  async function submit() {
    if (creationUncertain) {
      await sendCreation();
      return;
    }
    if (!context || !catalog || !term || !approvedTerm(term)) return;
    // 🔒 동의는 이 흐름의 **다른 계열**이다(`{item}` 봉투). 그래서 요청 단위로 봉투를
    //    덮어쓰고, 실패 문장도 여기서 따로 말한다 — 동의 실패와 생성 실패를
    //    **구별해서** 말해야 점주가 무엇을 고쳐야 하는지 알 수 있다.
    const consent = await write.send({
      url: '/api/consents',
      envelope: 'item',
      action: 'consent',
      body: consentCommandRef.current ?? (consentCommandRef.current = termCommand(
        term, catalog.records, 'granted', crypto.randomUUID(),
      )),
    });
    const consentId = consentIdOf(consent.payload);
    if (consent.outcome.kind !== 'applied' || !consentId) {
      if (consent.outcome.kind === 'conflict' || consent.outcome.kind === 'invalid') {
        consentCommandRef.current = null;
        setCatalog(await loadConsentContext());
        write.block('동의 문안 또는 상태가 변경됐습니다. 다시 확인해 주세요.');
        return;
      }
      write.block('동의 기록을 남기지 못했습니다. 잠시 후 다시 시도해 주세요.');
      return;
    }

    const commandKey = [storeId, context.sourceVersion, consentId, prepareFrom?.caseId,
      prepareFrom?.version].join(':');
    if (createCommandRef.current?.key !== commandKey) {
      const initial = createBody(context,
        { storeId, consentId, idempotencyKey: `dossier-${crypto.randomUUID()}` }, new Date());
      createCommandRef.current = { key: commandKey,
        url: prepareFrom
          ? `/api/grants/dossiers/${encodeURIComponent(prepareFrom.caseId)}/preparations`
          : createPath(context.opportunityId),
        body: prepareFrom ? {
        expected_version: prepareFrom.version,
        expected_source_version: initial.expected_source_version,
        consent_ref: initial.consent_ref, retention_until: initial.retention_until,
        idempotency_key: initial.idempotency_key,
      } : initial };
    }
    // 🔒 만들자마자 **그 준비실로 데려간다.** 안 데려가면 점주는 `case_id` 를 알 수
    //    없고, 그것이 이 표면이 오래 도달 불가였던 이유 그 자체다.
    await sendCreation();
  }

  if (!open) {
    return (
      <div className="actions">
        <button className="button" type="button" onClick={() => void openConsent()}>
          {prepareFrom ? '새 준비실 만들기' : '서류 준비 시작'}
        </button>
      </div>
    );
  }

  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">{prepareFrom ? '새 준비 회차 시작' : '서류 준비 시작'}</p>
      {prepareFrom && <p className="reg-hint">기존 초안·검토·접수 기록은 이전 준비실에 남습니다.
        현재 공고와 매장 정보로 다시 조사하며 사용량이 추가될 수 있습니다.
        새 초안도 직접 검토하고 접수해야 합니다.</p>}
      {/* 🔒 동의 범위를 **누르기 전에** 말한다. 누른 뒤에 알리면 동의가 아니다. */}
      <p className="reg-hint">
        시작하면 이 공고의 서류를 준비하는 목적으로 매장 정보를 쓰는 데 동의하시게 됩니다.
        준비한 자료는 보존 기한까지만 남고, 접수는 점주가 직접 하셔야 합니다.
      </p>
      {term && approvedTerm(term) ? (
        <a href={term.source_ref} target="_blank" rel="noopener noreferrer"
          aria-label={`승인된 동의 문안 읽기 · ${term.version} (새 창)`}>
          승인된 동의 문안 읽기 · {term.version}<span className="sr-only"> (새 창)</span>
        </a>
      ) : (
        <p role="status">{catalogFailed ? '동의 기록과 승인된 문안을 불러오지 못했습니다.' : '승인된 동의 문안 확인 대기'}</p>
      )}
      {write.notice && (
        <p className="shell-warn" role="status">
          {write.notice}
        </p>
      )}
      <div className="actions">
        <button
          className="button"
          type="button"
          aria-busy={write.sending}
          disabled={write.sending || (!creationUncertain && (!term || !approvedTerm(term)))}
          onClick={submit}
        >
          {write.sending ? '확인하는 중…' : creationUncertain ? '같은 요청으로 다시 확인' : '동의하고 시작'}
        </button>
        <button className="button secondary" type="button" onClick={() => setOpen(false)}>
          아니요
        </button>
      </div>
    </section>
  );
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

/** `POST /api/consents` 의 응답에서 동의 기록 id. 🔒 없으면 `null` — 지어내지 않는다. */
export function consentIdOf(payload: unknown): string | null {
  const item = record(record(payload)?.item);
  const id = item?.id;
  return typeof id === 'string' && id !== '' ? id : null;
}

/** 생성 응답에서 `case_id`. 봉투(`data`) 안에 있다. */
export function caseIdOf(payload: unknown): string | null {
  const data = record(record(payload)?.data);
  const id = data?.case_id;
  return typeof id === 'string' && id !== '' ? id : null;
}
