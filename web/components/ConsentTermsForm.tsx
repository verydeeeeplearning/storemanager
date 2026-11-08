'use client';

import { useRouter } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { approvedTerm, loadConsentContext, termCommand, type ConsentCommand } from '@/lib/consent-contract';

import { CONSENT_TERMS, canSubmitConsent } from '@/lib/consent-terms';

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

const SAVE_FAILED = '동의를 저장하지 못했습니다. 다시 시도해 주세요.';
// 🔒 409·422 는 다시 눌러도 같은 결과다. 원인(문안 변경·상태 변경·형식 오류)을 단정하지 않고,
//    선택을 지운 사실과 최신 문안을 다시 불러온 사실만 말한다.
// 🔒 다시 불러오기가 실패할 수도 있으므로 성공했다고 말하지 않는다. 실패하면 '준비되지 않았습니다' 안내가 함께 뜬다.
const TERMS_CHANGED = '동의를 저장하지 못해 선택을 초기화했습니다. 약관 문안이 바뀌었을 수 있으니 문안을 확인하고 다시 동의해 주세요.';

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
            setSubmit({ kind: 'failed', message: TERMS_CHANGED });
            return;
          }
          setSubmit({ kind: 'failed', message: SAVE_FAILED });
          return;
        }
      }
      // 🔒 `/today` 가 아니라 `/` 다 — 역할 분기는 루트가 한다(`B0`).
      router.replace('/');
      router.refresh();
    } catch {
      setSubmit({ kind: 'failed', message: SAVE_FAILED });
    }
  }

  const locked = !approved || submit.kind === 'sending';
  return (
    <section className="consent-gate">
      <h1 className="consent-gate-title">시작하기 전에</h1>
      <p className="consent-gate-lead">필수 항목에 동의하면 바로 이용할 수 있습니다.</p>

      {/* 🔒 내부 문안 버전(`draft-…`)은 점주에게 뜻이 없다 — 지금 할 수 있는 일을 적는다.
          확정되지 않았다는 사실은 '확인 대기'와 비활성 버튼이 그대로 전한다. */}
      {!approved && (
        <p className="state-badge state-badge--policy" role="status" aria-busy={loading}>
          {loading ? '동의 문안을 확인하는 중입니다.' : '동의할 약관 문안이 아직 준비되지 않았습니다. 잠시 후 이 화면을 새로고침해 주세요.'}
        </p>
      )}

      <ul className="consent-list">
        <li className="consent-row consent-row--all">
          <label>
            <input type="checkbox" checked={allOn} onChange={toggleAll} disabled={locked} />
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
                disabled={locked}
                onChange={() => toggle(term.purpose)}
              />
              <span>
                <b>
                  [{term.required ? '필수' : '선택'}] {term.label}
                </b>
                <span className="reg-hint">{term.detail}</span>
              </span>
            </label>
            {/* 🔒 링크는 라벨 밖에 둔다 — 라벨 안에 있으면 체크박스 이름에 링크 문구가 섞이고,
                링크를 누르려다 체크가 바뀐다. 이름에 항목명을 넣어 4개를 서로 구별한다. */}
            {term.revision && approvedTerm(term.revision) && (
              <a className="consent-doc-link" href={term.revision.source_ref} target="_blank" rel="noopener noreferrer"
                aria-label={`${term.label}: 승인된 문안 읽기, 버전 ${term.revision.version} (새 창)`}>
                <span className="sr-only">{term.label}: </span>
                승인된 문안 읽기, 버전 {term.revision.version}
                <span className="sr-only"> (새 창)</span>
              </a>
            )}
          </li>
        ))}
      </ul>

      {/* 🔒 무엇이 모자란지 말한다 — 비활성 버튼만으로는 이유가 전해지지 않는다.
          안내가 사라지면 읽기 프로그램이 바뀐 것을 알 수 없으므로 자리를 남겨 둔다. */}
      <p id="consent-missing" className="reg-hint" aria-live="polite">
        {missing.length > 0
          ? `남은 필수 항목: ${missing.map((term) => term.label).join(' · ')}`
          : '필수 항목에 모두 동의했습니다.'}
      </p>
      {submit.kind === 'failed' && <p className="consent-gate-error" role="alert">{submit.message}</p>}

      <div className="consent-actions">
        <button
          className="button primary"
          type="button"
          disabled={!ready || submit.kind === 'sending'}
          aria-describedby="consent-missing"
          onClick={() => void send()}
        >
          {submit.kind === 'sending' ? '저장 중…' : '동의하고 시작하기'}
        </button>
        {/* 거절 = 진행 중단. 로그아웃은 POST 다(GET 이면 링크 미리보기가 세션을 지운다). */}
        <form action="/auth/signout" method="post">
          <button className="button consent-exit" type="submit">
            동의하지 않고 나가기
          </button>
        </form>
      </div>
    </section>
  );
}
