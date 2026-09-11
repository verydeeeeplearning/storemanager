'use client';

import { useRouter } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { approvedTerm, loadConsentContext, termCommand, type ConsentCommand } from '@/lib/consent-contract';

import {
  CONSENT_TERMS,
  CONSENT_VERSION,
  canSubmitConsent,
} from '@/lib/consent-terms';

/**
 * `B1a` 동의 화면 본문 (스토리보드 `B1a` · `SPEC_화면_배선` §7.7).
 *
 * 🔒 **필수 미동의로 진행을 막되, 왜 막히는지 말한다.** 버튼만 비활성으로 두면 사용자는
 *    무엇이 모자란지 모른 채 화면을 떠난다.
 *
 * 🔒 **"동의하지 않고 나가기"를 준다.** 동의는 거절할 수 있어야 동의다. 거절은 로그아웃
 *    으로 처리한다 — 계정을 지우는 것이 아니라 진행을 멈추는 것이다(계정 삭제 경로는
 *    백엔드에 없다).
 */

type Submit = { kind: 'idle' } | { kind: 'sending' } | { kind: 'failed'; message: string };

export function ConsentTermsForm() {
  const router = useRouter();
  const [accepted, setAccepted] = useState<ReadonlySet<string>>(new Set());
  const [submit, setSubmit] = useState<Submit>({ kind: 'idle' });

  const [catalog, setCatalog] = useState<Awaited<ReturnType<typeof loadConsentContext>>>(null);
  const [loading, setLoading] = useState(true);
  const pending = useRef<readonly ConsentCommand[] | null>(null);
  useEffect(() => {
    let alive = true;
    void loadConsentContext().then((result) => { if (alive) { setCatalog(result); setLoading(false); } });
    return () => { alive = false; };
  }, []);
  const published = CONSENT_TERMS.map((term) => ({ ...term,
    revision: catalog?.terms.find((item) => item.purpose === term.purpose && item.channel === 'web'),
  }));
  const approved = published.every((term) => term.revision && approvedTerm(term.revision));
  const allOn = CONSENT_TERMS.every((term) => accepted.has(term.purpose));
  const ready = approved && canSubmitConsent(accepted);
  const missing = CONSENT_TERMS.filter((term) => term.required && !accepted.has(term.purpose));

  function toggle(purpose: string) {
    pending.current = null;
    setAccepted((prev) => {
      const next = new Set(prev);
      if (next.has(purpose)) next.delete(purpose);
      else next.add(purpose);
      return next;
    });
  }

  function toggleAll() {
    pending.current = null;
    setAccepted(allOn ? new Set() : new Set(CONSENT_TERMS.map((term) => term.purpose)));
  }

  async function send() {
    if (!ready || !catalog) return;
    const body = pending.current ?? published.map((term) => termCommand(
      term.revision!, catalog.records, accepted.has(term.purpose) ? 'granted' : 'objected',
      crypto.randomUUID(),
    ));
    pending.current = body;
    setSubmit({ kind: 'sending' });
    try {
      // Retries replay the same immutable commands, including after a partial response.
      for (const item of body) {
        const response = await fetch('/api/consents', {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(item),
        });
        if (!response.ok) {
          if (response.status === 409 || response.status === 422) {
            pending.current = null;
            setCatalog(await loadConsentContext());
            setAccepted(new Set());
          }
          setSubmit({ kind: 'failed', message: '동의를 저장하지 못했습니다. 다시 시도해 주세요.' });
          return;
        }
      }
      // 🔒 `/today` 가 아니라 `/` 다 — 역할 분기는 루트가 한다(`B0`).
      router.replace('/');
      router.refresh();
    } catch {
      setSubmit({ kind: 'failed', message: '동의를 저장하지 못했습니다. 다시 시도해 주세요.' });
    }
  }

  return (
    <section className="consent-gate">
      <h1 className="consent-gate-title">시작하기 전에</h1>
      <p className="consent-gate-lead">필수 항목에 동의하면 바로 이용할 수 있습니다.</p>

      {!approved && (
        <p className="state-badge state-badge--policy" role="status" aria-busy={loading}>
          {loading ? '동의 문안을 확인하는 중입니다.' : `승인된 문안 확인 대기 — 문안을 확인할 수 있을 때 동의할 수 있습니다. (${CONSENT_VERSION})`}
        </p>
      )}

      <ul className="consent-list">
        <li className="consent-row">
          <label>
            <input type="checkbox" checked={allOn} onChange={toggleAll} disabled={!approved || submit.kind === 'sending'} />
            <span>
              <b>전체 동의</b>
              <span className="reg-hint">선택 항목 포함</span>
            </span>
          </label>
        </li>
        {published.map((term) => (
          <li key={term.purpose} className="consent-row">
            <label>
              <input
                type="checkbox"
                checked={accepted.has(term.purpose)}
                disabled={!approved || submit.kind === 'sending'}
                onChange={() => toggle(term.purpose)}
              />
              <span>
                <b>
                  [{term.required ? '필수' : '선택'}] {term.label}
                </b>
                <span className="reg-hint">{term.detail}</span>
                {term.revision && approvedTerm(term.revision) && (
                  <a href={term.revision.source_ref} target="_blank" rel="noopener noreferrer"
                    aria-label={`승인된 문안 읽기 · ${term.revision.version} (새 창)`}>
                    승인된 문안 읽기 · {term.revision.version}
                    <span className="sr-only"> (새 창)</span>
                  </a>
                )}
              </span>
            </label>
          </li>
        ))}
      </ul>

      {/* 🔒 무엇이 모자란지 말한다 — 비활성 버튼만으로는 이유가 전해지지 않는다. */}
      {missing.length > 0 && (
        <p className="reg-hint">
          남은 필수 항목: {missing.map((term) => term.label).join(' · ')}
        </p>
      )}
      {submit.kind === 'failed' && <p className="consent-gate-error">{submit.message}</p>}

      <div className="consent-actions">
        <button
          className="button"
          type="button"
          disabled={!ready || submit.kind === 'sending'}
          onClick={() => void send()}
        >
          {submit.kind === 'sending' ? '저장 중…' : '동의하고 시작하기'}
        </button>
        {/* 거절 = 진행 중단. 로그아웃은 POST 다(GET 이면 링크 미리보기가 세션을 지운다). */}
        <form action="/auth/signout" method="post">
          <button className="button secondary" type="submit">
            동의하지 않고 나가기
          </button>
        </form>
      </div>
    </section>
  );
}
