'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';

import {
  INCIDENT_ENVELOPE,
  INCIDENT_FACT_STATUS_LABEL,
  canManageIncident,
  factBody,
  incidentSideActions,
  takeoverBody,
} from '@/lib/incident-closure';
import { storeIncidentNote } from '@/lib/incident-note';
import { useWriteAction } from '@/lib/use-write-action';
import { WRITE_SUBJECTS } from '@/lib/write-action';

/**
 * 점주가 사고에 사실을 더하고 사고를 직접 인수하는 화면 (P71-F017 후보 2).
 *
 * 백엔드와 BFF 에는 두 경로가 이미 있었고 부르는 화면이 없었다. 둘 다 사람이 하는 기록이다.
 * 시스템이 사실을 확정하거나 외부에 연락하지 않는다.
 *
 * - 쓰기 역할이 아니면 아무것도 그리지 않는다. 안내 문구는 같은 화면의 `IncidentCloseForm` 이
 *   한 번만 보여 준다.
 * - 제출은 두 호출이고 순서가 계약이다. 기록을 먼저 저장해 참조를 얻고, 그 참조로 사고를
 *   변경한다. 앞 호출이 실패하면 뒤 호출을 보내지 않고 입력을 지우지 않는다.
 * - 이 경로에는 멱등 키가 없고 `expectedVersion` 이 중복을 막는다. 같은 요청을 다시 보내면
 *   409 가 된다. 그래서 첫 호출부터 끝날 때까지 버튼을 잠근다.
 */
export function IncidentFactTakeover({
  incidentId,
  storeId,
  version,
  stateCode,
  role,
}: {
  incidentId: string;
  storeId: string;
  version: number | null;
  stateCode: string;
  /** 서버가 확인한 역할. 신원을 읽지 못했으면 `null` 이다. */
  role: string | null;
}) {
  const router = useRouter();
  const [factStatus, setFactStatus] = useState('');
  const [factText, setFactText] = useState('');
  const [reason, setReason] = useState('');
  // 기록 저장 단계부터 잠근다. `write.sending` 은 사고 변경 호출에서만 켜진다.
  const [busy, setBusy] = useState(false);
  const write = useWriteAction({
    envelope: INCIDENT_ENVELOPE,
    subject: WRITE_SUBJECTS.incident,
  });

  const side = incidentSideActions(stateCode);
  if (!canManageIncident(role) || version === null || (!side.fact && !side.takeOver)) {
    return null;
  }

  const scope = `?storeId=${encodeURIComponent(storeId)}`;

  /**
   * 기록을 저장하고 그 참조로 사고를 변경한다. 경로는 부르는 자리에서 통째로 넘긴다.
   * 조각으로 조립하면 호출 경로 문자열이 소스에서 사라져 센서와 검색이 호출자를 찾지 못한다.
   */
  async function submit(input: {
    text: string;
    url: string;
    body: (ref: string) => Record<string, unknown>;
    doneText: string;
    onApplied: () => void;
  }) {
    if (busy) return;
    setBusy(true);
    try {
      const note = await storeIncidentNote(storeId, input.text, 'incident-note');
      if (!note.ok) {
        write.block(note.text);
        return;
      }
      const { outcome } = await write.send({ url: input.url, body: input.body(note.ref) });
      if (outcome.kind !== 'applied') return;
      write.finish(input.doneText);
      input.onApplied();
      // 서버 컴포넌트를 다시 그린다. 안 그리면 버전이 낡은 채로 남아 다음 조치가 409 가 된다.
      router.refresh();
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="pending-wiring">
      {side.fact && (
        <div className="support-form">
          <p className="pending-wiring-what">사실 추가</p>
          <p className="pending-wiring-owner">
            점주가 직접 알게 된 내용을 기록합니다. 시스템이 사실을 판단하지 않습니다.
          </p>
          <label htmlFor="incident-fact-status">이 사실은 어떤 상태인가요</label>
          <select
            id="incident-fact-status"
            value={factStatus}
            onChange={(event) => setFactStatus(event.target.value)}
          >
            <option value="">고르기</option>
            {Object.entries(INCIDENT_FACT_STATUS_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
          <label htmlFor="incident-fact-text">추가할 사실</label>
          <textarea
            id="incident-fact-text"
            rows={3}
            value={factText}
            onChange={(event) => setFactText(event.target.value)}
            placeholder="예) 주방 배수구가 막혀 바닥에 물이 찼습니다."
          />
          <p className="reg-hint">
            전화번호, 주민등록번호 같은 개인정보는 적지 말아 주세요. 사람은 홀 담당자처럼
            역할로 적어 주시면 됩니다.
          </p>
          <div className="actions">
            <button
              className="button secondary"
              type="button"
              disabled={busy || !factStatus || !factText.trim()}
              onClick={() =>
                void submit({
                  text: factText,
                  url: `/api/incidents/${encodeURIComponent(incidentId)}/facts${scope}`,
                  body: (ref) =>
                    factBody({ version, now: new Date(), valueRef: ref, status: factStatus }),
                  doneText: '사실을 추가했습니다.',
                  onApplied: () => {
                    setFactText('');
                    setFactStatus('');
                  },
                })
              }
            >
              {busy ? '보내는 중…' : '사실 추가하기'}
            </button>
          </div>
        </div>
      )}

      {side.takeOver && (
        <div className="support-form">
          <p className="pending-wiring-what">직접 인수</p>
          <p className="pending-wiring-owner">
            인수하면 이 계정이 담당이 되고, 4시간 뒤 다시 확인하도록 표시됩니다. 119나 업체에는
            연락하지 않습니다. 필요하면 사람이 직접 연락해야 합니다.
          </p>
          <label htmlFor="incident-takeover-reason">왜 직접 맡나요</label>
          <textarea
            id="incident-takeover-reason"
            rows={3}
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            placeholder="예) 담당자가 현장에 없어 제가 직접 맡습니다."
          />
          <div className="actions">
            <button
              className="button secondary"
              type="button"
              disabled={busy || !reason.trim()}
              onClick={() =>
                void submit({
                  text: reason,
                  url: `/api/incidents/${encodeURIComponent(incidentId)}/take-over${scope}`,
                  body: (ref) => takeoverBody({ version, now: new Date(), reasonRef: ref }),
                  doneText: '이 사고를 직접 맡았습니다.',
                  onApplied: () => setReason(''),
                })
              }
            >
              {busy ? '보내는 중…' : '직접 인수하기'}
            </button>
          </div>
        </div>
      )}

      {write.notice ? (
        <p className={write.phase.kind === 'blocked' ? 'shell-warn' : 'reg-hint'} role="status">
          {write.notice}
        </p>
      ) : null}
    </section>
  );
}
