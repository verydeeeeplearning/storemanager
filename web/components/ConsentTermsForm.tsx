'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';

import {
  CONSENT_TERMS,
  CONSENT_VERSION,
  canSubmitConsent,
  consentSubmission,
  isDraftTerms,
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

  const allOn = CONSENT_TERMS.every((term) => accepted.has(term.purpose));
  const ready = canSubmitConsent(accepted);
  const missing = CONSENT_TERMS.filter((term) => term.required && !accepted.has(term.purpose));

  function toggle(purpose: string) {
    setAccepted((prev) => {
      const next = new Set(prev);
      if (next.has(purpose)) next.delete(purpose);
      else next.add(purpose);
      return next;
    });
  }

  function toggleAll() {
    setAccepted(allOn ? new Set() : new Set(CONSENT_TERMS.map((term) => term.purpose)));
  }

  async function send() {
    const body = consentSubmission(accepted);
    if (!body) return;
    setSubmit({ kind: 'sending' });
    try {
      // 🔒 항목마다 한 건씩 보낸다 — 백엔드 계약이 동의 **한 건**을 받는다. 같은
      //    (주체·목적·채널·버전)은 upsert 라 중간에 끊겨 다시 눌러도 중복되지 않는다.
      for (const item of body) {
        const response = await fetch('/api/consents', {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(item),
        });
        if (!response.ok) {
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

      {isDraftTerms() && (
        <p className="state-badge state-badge--policy">
          문구 확정 대기 — 확정 문안이 오면 다시 안내합니다 ({CONSENT_VERSION})
        </p>
      )}

      <ul className="consent-list">
        <li className="consent-row">
          <label>
            <input type="checkbox" checked={allOn} onChange={toggleAll} />
            <span>
              <b>전체 동의</b>
              <span className="reg-hint">선택 항목 포함</span>
            </span>
          </label>
        </li>
        {CONSENT_TERMS.map((term) => (
          <li key={term.purpose} className="consent-row">
            <label>
              <input
                type="checkbox"
                checked={accepted.has(term.purpose)}
                onChange={() => toggle(term.purpose)}
              />
              <span>
                <b>
                  [{term.required ? '필수' : '선택'}] {term.label}
                </b>
                <span className="reg-hint">{term.detail}</span>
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
