'use client';

import { useRef, useState } from 'react';

import type { ParticipantPublication } from '@/lib/schedule-acknowledgement';
import { OBJECTION_OUTCOME_LABEL, parseObjection, type ScheduleObjectionView } from '@/lib/schedule-objections';

/**
 * 직원이 공개된 근무표에 이견을 남긴다 (P71-F022).
 *
 * 🔒 이견을 남겨도 근무표는 바뀌지 않는다. 그 사실을 화면에서 먼저 말한다. 같은 내용을 다시
 *    보내면 같은 멱등 키를 써서 중복 기록을 만들지 않는다.
 */
export function ScheduleObjectionForm({
  publication,
  existing,
  onSaved,
}: {
  publication: ParticipantPublication;
  existing: readonly ScheduleObjectionView[];
  onSaved: (objection: ScheduleObjectionView) => void;
}) {
  const [reason, setReason] = useState('');
  const [assignmentId, setAssignmentId] = useState('');
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const key = useRef<{ signature: string; value: string } | null>(null);

  async function submit() {
    const text = reason.trim();
    if (!text || saving) return;
    const signature = `${publication.confirmationId}:${publication.contentSha256}:${assignmentId}:${text}`;
    if (key.current?.signature !== signature) {
      key.current = { signature, value: crypto.randomUUID() };
    }
    setSaving(true); setMessage(null);
    try {
      const response = await fetch(`/api/schedules/confirmations/${publication.confirmationId}/objections`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          expected_draft_version: publication.draftVersion,
          expected_content_sha256: publication.contentSha256,
          reason: text,
          idempotency_key: key.current.value,
          ...(assignmentId ? { assignment_id: assignmentId } : {}),
        }),
      });
      if (response.status === 409) {
        setMessage('근무표가 바뀌었습니다. 현재 내용을 다시 불러온 뒤 남겨 주세요.');
        return;
      }
      if (!response.ok) {
        setMessage('이견을 저장하지 못했습니다. 같은 내용을 다시 보낼 수 있습니다.');
        return;
      }
      const saved = parseObjection(await response.json().catch(() => null));
      if (!saved) {
        setMessage('저장 결과를 확인하지 못했습니다. 같은 내용을 다시 보낼 수 있습니다.');
        return;
      }
      setReason('');
      onSaved(saved);
      setMessage('이견을 남겼습니다. 점주가 확인할 때까지 근무표는 그대로입니다.');
    } catch {
      setMessage('이견을 저장하지 못했습니다. 같은 내용을 다시 보낼 수 있습니다.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="support-form" data-testid="objection-form">
      <h3>이견 남기기</h3>
      <p className="reg-hint">
        이견을 남겨도 근무표는 바뀌지 않습니다. 점주가 확인하고 답하면 여기에 표시됩니다.
      </p>
      {publication.ownShifts.length > 0 ? (
        <>
          <label htmlFor={`objection-shift-${publication.confirmationId}`}>어느 근무인가요 (선택)</label>
          <select
            id={`objection-shift-${publication.confirmationId}`}
            value={assignmentId}
            onChange={(event) => setAssignmentId(event.target.value)}
          >
            <option value="">근무표 전체</option>
            {publication.ownShifts.map((shift) => (
              <option key={shift.assignmentId} value={shift.assignmentId}>
                {shift.startAt.slice(0, 16).replace('T', ' ')}
              </option>
            ))}
          </select>
        </>
      ) : null}
      <label htmlFor={`objection-reason-${publication.confirmationId}`}>이견 내용</label>
      <textarea
        id={`objection-reason-${publication.confirmationId}`}
        value={reason}
        maxLength={1000}
        onChange={(event) => setReason(event.target.value)}
      />
      <div className="actions">
        <button className="button secondary" type="button" disabled={saving || !reason.trim()} onClick={() => void submit()}>
          {saving ? '저장 중…' : '이견 남기기'}
        </button>
      </div>
      {message ? <p role="status">{message}</p> : null}
      {existing.length > 0 ? (
        <ul className="gate-list">
          {existing.map((item) => (
            <li key={item.objectionId}>
              {item.reason}
              {' · '}
              {item.response
                ? `점주 답변: ${OBJECTION_OUTCOME_LABEL[item.response.outcome]} (${item.response.note})`
                : '점주 확인 전'}
              {item.current ? '' : ' · 이전 공개본에 대한 이견'}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
