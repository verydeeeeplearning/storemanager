'use client';

import { useState } from 'react';

import {
  joinDraftIssues,
  joinOutcome,
  joinOutcomeCopy,
  requiresInviteTokenRefresh,
  type JoinOutcome,
} from '@/lib/invite-flow';
import { roleLabel } from '@/lib/support-inquiry';
import { createClient, isSupabaseConfigured } from '@/lib/supabase/client';

/**
 * `F0` 초대 수락 폼 — 결정 D-D(수락만) · D-G(생년월일·입사일·동의 함께).
 *
 * 🔒 **거부 버튼이 없다.** *"일단 수락만 넣자"* (태환 2026-08-17). 거부는 상태 전이가
 *    미설계이고([R3]), 그것 없이 버튼만 달면 눌렀을 때 무슨 일이 일어나는지 아무도 모른다.
 *    무시하면 만료되므로 **아무것도 안 하는 것이 곧 거부**다 — 그 사실을 문구로 말한다.
 *
 * 🔒 **동의를 체크박스 하나로 뭉치지 않는다.** 수집 항목을 눈에 보이게 적는다. 개인정보
 *    수집·이용 동의는 "무엇을" 모으는지 알고 하는 것이라야 동의다.
 */

const CONSENT_VERSION = 'staff-join-v1';

export function InviteAccept({
  token,
  storeName,
  role,
  today,
  confirmedHireDate = null,
}: {
  token: string;
  storeName: string;
  role: string;
  /** 점주가 확정한 입사일. 있으면 입력칸 대신 확인 문구를 보인다. */
  confirmedHireDate?: string | null;
  /** 서버가 정한 오늘(KST). 🔒 브라우저 시계를 믿으면 시간대에 따라 경계가 달라진다. */
  today: string;
}) {
  const [name, setName] = useState('');
  const [birthDate, setBirthDate] = useState('');
  const [hireDate, setHireDate] = useState('');
  const [consented, setConsented] = useState(false);
  const [sending, setSending] = useState(false);
  const [outcome, setOutcome] = useState<JoinOutcome | null>(null);

  const draft = { name, birthDate, hireDate, consented };
  const issues = joinDraftIssues(draft, today, confirmedHireDate);
  const touched = Boolean(name || birthDate || hireDate || consented);
  const canJoin = issues.length === 0 && !sending && outcome?.kind !== 'joined';

  async function join() {
    if (!canJoin) return;
    setSending(true);
    setOutcome(null);
    try {
      const response = await fetch('/api/invitations/accept', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          token,
          name: name.trim(),
          birthDate,
          // 점주가 확정한 입사일은 서버가 정한다. 보내지 않는다.
          ...(confirmedHireDate === null ? { hireDate } : {}),
          // 🔒 동의 증빙 참조. 어떤 문구 버전에 동의했는지가 증적의 핵심이라 버전을 싣는다.
          selfConsentRef: `consent:${CONSENT_VERSION}`,
        }),
      });
      const payload = await response.json().catch(() => null);
      const result = joinOutcome(response.status, payload);
      setOutcome(result);
      if (result.kind === 'joined') {
        // 🔒 토큰에 방금 매장이 실렸다 — 새 토큰을 받아야 직원 화면이 열린다.
        //    E2E mock은 Supabase 브라우저 세션을 쓰지 않으므로 갱신할 대상이 없다.
        //    실제 Supabase 세션이면 callback과 같은 갱신을 성공 확인한 뒤에만 이동한다.
        if (requiresInviteTokenRefresh(payload) && isSupabaseConfigured()) {
          const refreshed = await createClient().auth.refreshSession();
          if (refreshed.error) {
            window.location.assign('/login?reason=token_refresh_failed');
            return;
          }
        }
        // 전체 새로고침으로 루트에 보내면 `B0` 분기가 역할을 보고 `/work` 으로 넣는다.
        window.location.assign('/');
      }
    } catch {
      setOutcome({ kind: 'failed' });
    } finally {
      setSending(false);
    }
  }

  const copy = outcome ? joinOutcomeCopy(outcome) : null;

  return (
    <section className="staff-card">
      <h2 className="staff-card-title">
        {storeName}에 {roleLabel(role)}(으)로 합류
      </h2>

      <div className="support-form">
        <label htmlFor="join-name">이름</label>
        <input
          id="join-name"
          value={name}
          maxLength={40}
          onChange={(event) => setName(event.target.value)}
          placeholder="근무표와 급여 기록에 쓰입니다"
        />

        <label htmlFor="join-birth">생년월일</label>
        <input
          id="join-birth"
          type="date"
          value={birthDate}
          max={today}
          onChange={(event) => setBirthDate(event.target.value)}
        />
        {/* 🔒 왜 묻는지 적는다. 이유 없이 생년월일을 요구하면 사람들은 아무 값이나 넣고,
            그러면 연소자 보호가 그 거짓값 위에서 돈다. */}
        <p className="reg-hint">
          만 19세 미만이면 야간·연장 근무가 법으로 제한됩니다. 근무표를 짤 때 자동으로
          반영하려고 확인합니다.
        </p>

        {confirmedHireDate === null ? (
          <>
            <label htmlFor="join-hire">입사일</label>
            <input
              id="join-hire"
              type="date"
              value={hireDate}
              max={today}
              onChange={(event) => setHireDate(event.target.value)}
            />
            <p className="reg-hint">연차와 퇴직금 자격을 계산하는 기준일입니다.</p>
          </>
        ) : (
          <p className="reg-hint" data-testid="join-hire-confirmed">
            입사일은 점주가 {confirmedHireDate}(으)로 확정했습니다. 연차와 퇴직금 자격을
            계산하는 기준일이며 여기서 바꿀 수 없습니다.
          </p>
        )}

        <label className="support-consent">
          <input
            type="checkbox"
            checked={consented}
            onChange={(event) => setConsented(event.target.checked)}
          />
          <span>
            이름 · 생년월일 · 입사일 · 근무 기록의 수집·이용에 동의합니다. 근무표 작성, 근태
            관리, 급여 기초자료 산출에만 사용합니다.
          </span>
        </label>

        {touched && issues.length > 0 ? (
          <ul className="support-issues">
            {issues.map((issue) => (
              <li key={issue}>{issue}</li>
            ))}
          </ul>
        ) : null}

        <div className="actions">
          <button className="button" type="button" disabled={!canJoin} onClick={() => void join()}>
            {sending ? '합류하는 중…' : '합류하기'}
          </button>
        </div>

        {copy ? (
          <p className={outcome?.kind === 'joined' ? 'reg-hint' : 'shell-warn'} role="status">
            {copy.text}
          </p>
        ) : null}

        {/* 🔒 거부 버튼 대신 **아무것도 안 하면 어떻게 되는지**를 말한다. 그것이 정확하다. */}
        <p className="reg-hint">
          합류하고 싶지 않다면 이 화면을 그냥 닫으면 됩니다. 초대장은 기한이 지나면 자동으로
          만료됩니다.
        </p>
      </div>
    </section>
  );
}
