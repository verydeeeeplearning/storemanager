'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';

import {
  DOSSIER_CONSENT,
  DOSSIER_ENVELOPE,
  createBody,
  createPath,
  startIssues,
  type DossierStartContext,
} from '@/lib/dossier-actions';
import { orderActionCopy } from '@/lib/order-actions';
import { writeOutcome } from '@/lib/write-action';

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

type Phase =
  | { kind: 'idle' }
  | { kind: 'sending' }
  | { kind: 'blocked'; text: string };

export function GrantDossierStart({
  storeId,
  context,
}: {
  storeId: string;
  context: DossierStartContext | null | undefined;
}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [phase, setPhase] = useState<Phase>({ kind: 'idle' });

  // 🔒 준비할 수 없는 공고에는 버튼을 만들지 않는다 — 눌러 봐야 거부다.
  if (!context) return null;
  const issues = startIssues(context, new Date());
  if (issues.length > 0) return null;

  async function submit() {
    if (!context) return;
    setPhase({ kind: 'sending' });
    try {
      const consent = await fetch('/api/consents', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          purpose: DOSSIER_CONSENT.purpose,
          channel: DOSSIER_CONSENT.channel,
          version: DOSSIER_CONSENT.version,
          status: DOSSIER_CONSENT.status,
        }),
      });
      const consentPayload: unknown = await consent.json().catch(() => null);
      const consentId = consentIdOf(consentPayload);
      if (!consent.ok || !consentId) {
        // 🔴 동의 실패와 생성 실패를 **구별해서** 말한다. 뭉치면 점주는 무엇을 고쳐야
        //    하는지 알 수 없고, 우리는 어느 쪽이 깨졌는지 알 수 없다.
        setPhase({ kind: 'blocked', text: '동의 기록을 남기지 못했습니다. 잠시 후 다시 시도해 주세요.' });
        return;
      }

      const response = await fetch(createPath(context.opportunityId), {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(
          createBody(
            context,
            { storeId, consentId, idempotencyKey: `dossier-${crypto.randomUUID()}` },
            new Date(),
          ),
        ),
      });
      const payload: unknown = await response.json().catch(() => null);
      const outcome = writeOutcome(response.status, payload, DOSSIER_ENVELOPE);
      if (outcome.kind === 'applied') {
        const caseId = caseIdOf(payload);
        // 🔒 만들자마자 **그 준비실로 데려간다.** 안 데려가면 점주는 `case_id` 를 알 수
        //    없고, 그것이 이 표면이 오래 도달 불가였던 이유 그 자체다.
        if (caseId) router.push(`/store/grants/dossiers/${encodeURIComponent(caseId)}`);
        else router.refresh();
        return;
      }
      setPhase({ kind: 'blocked', text: orderActionCopy(outcome) });
    } catch {
      setPhase({ kind: 'blocked', text: '시작하지 못했습니다. 잠시 후 다시 시도해 주세요.' });
    }
  }

  if (!open) {
    return (
      <div className="actions">
        <button className="button" type="button" onClick={() => setOpen(true)}>
          서류 준비 시작
        </button>
      </div>
    );
  }

  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">서류 준비 시작</p>
      {/* 🔒 동의 범위를 **누르기 전에** 말한다. 누른 뒤에 알리면 동의가 아니다. */}
      <p className="reg-hint">
        시작하면 이 공고의 서류를 준비하는 목적으로 매장 정보를 쓰는 데 동의하시게 됩니다.
        준비한 자료는 보존 기한까지만 남고, 접수는 점주가 직접 하셔야 합니다.
      </p>
      {phase.kind === 'blocked' && (
        <p className="shell-warn" role="status">
          {phase.text}
        </p>
      )}
      <div className="actions">
        <button
          className="button"
          type="button"
          disabled={phase.kind === 'sending'}
          onClick={submit}
        >
          {phase.kind === 'sending' ? '시작하는 중…' : '동의하고 시작'}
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
