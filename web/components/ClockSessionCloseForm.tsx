'use client';

import { useRef, useState } from 'react';

/**
 * 퇴근을 누르지 않은 출근 세션을 점주가 퇴근 시각을 입력해 닫는다 (P71-F020).
 *
 * 🔒 직원·날짜·계획 시간은 보내지 않는다. 서버가 세션에서 가져온다. 입력한 퇴근 시각은 점주가
 *    정한 값이며, 기록에 입력한 사람과 사유가 남는다는 사실을 화면이 말한다.
 */
export function ClockSessionCloseForm({
  storeId,
  sessionId,
  staffLabel,
  workDate,
  onClosed,
  onCancel,
}: {
  storeId: string;
  sessionId: string;
  staffLabel: string;
  workDate: string;
  onClosed: () => void;
  onCancel: () => void;
}) {
  const [actualOut, setActualOut] = useState('');
  const [breakMinutes, setBreakMinutes] = useState('0');
  const [earlyReason, setEarlyReason] = useState('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const attempt = useRef<string | null>(null);

  async function submit() {
    if (busy) return;
    const minutes = Number(breakMinutes);
    if (!actualOut || !Number.isInteger(minutes) || minutes < 0 || reason.trim().length === 0) {
      setMessage('퇴근 시각, 휴게 분, 입력 사유를 모두 입력해 주세요.');
      return;
    }
    setBusy(true);
    setMessage(null);
    attempt.current = attempt.current ?? crypto.randomUUID();
    try {
      // 매장 시간대는 한국 표준시 하나이다. 입력 칸 값에 오프셋을 붙여 서버가 시각을 확정한다.
      const response = await fetch(`/api/attendance/sessions/${encodeURIComponent(sessionId)}/close`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          storeId,
          actualOut: `${actualOut}:00+09:00`,
          breakMinutes: minutes,
          reason: reason.trim(),
          ...(earlyReason.trim() ? { earlyLeaveReason: earlyReason.trim() } : {}),
        }),
      });
      if (response.status === 409) {
        setMessage('이미 닫힌 세션이거나 같은 날 기록이 있습니다. 목록을 다시 불러옵니다.');
        onClosed();
        return;
      }
      if (!response.ok) {
        setMessage(
          '닫지 못했습니다. 퇴근 시각이 출근 뒤 24시간 안이고 현재보다 이전인지, 일찍 나갔다면 조기 퇴근 사유를 적었는지 확인해 주세요.',
        );
        return;
      }
      onClosed();
    } catch {
      setMessage('닫지 못했습니다. 같은 내용을 다시 보낼 수 있습니다.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="correction-detail" aria-label="퇴근 시각 입력" data-testid="clock-close-form">
      <div className="panel-title-row">
        <h3 className="panel-title">퇴근 시각 입력 · {staffLabel} · {workDate}</h3>
      </div>
      <p className="reg-hint">
        직원이 퇴근을 누르지 않은 세션입니다. 입력한 퇴근 시각으로 근태 기록을 만들고, 점주가 입력했다는
        출처와 사유를 기록에 남깁니다.
      </p>
      <div className="support-form">
        <label htmlFor="close-out">퇴근 시각 (한국 시간)</label>
        <input id="close-out" type="datetime-local" value={actualOut} onChange={(event) => setActualOut(event.target.value)} />
        <label htmlFor="close-break">휴게 (분)</label>
        <input id="close-break" type="number" min={0} value={breakMinutes} onChange={(event) => setBreakMinutes(event.target.value)} />
        <label htmlFor="close-early">조기 퇴근 사유 (계획보다 일찍 나갔다면)</label>
        <input id="close-early" value={earlyReason} maxLength={500} onChange={(event) => setEarlyReason(event.target.value)} />
        <label htmlFor="close-reason">입력 사유 (확인한 내용)</label>
        <textarea id="close-reason" value={reason} maxLength={500} onChange={(event) => setReason(event.target.value)} />
        <div className="actions">
          <button className="button" type="button" disabled={busy} onClick={() => void submit()}>
            {busy ? '닫는 중…' : '퇴근 시각으로 닫기'}
          </button>
          <button className="button secondary" type="button" disabled={busy} onClick={onCancel}>
            취소
          </button>
        </div>
        {message ? <p role="status">{message}</p> : null}
      </div>
    </section>
  );
}
