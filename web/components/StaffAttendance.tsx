'use client';

import { displayDateWeekday } from '@/lib/display-date';
import { useCallback, useEffect, useState, useTransition } from 'react';

import {
  attendanceStatusLabel,
  correctionDraftIssues,
  correctionOutcome,
  correctionRequestBody,
  emptyCorrectionDraft,
  koreaMonth,
  parseAttendanceList,
  type AttendanceRow,
  type CorrectionDraft,
  type CorrectionOutcome,
} from '@/lib/attendance-history';
import {
  STAFF_CORRECTION_STATE_LABEL,
  hasOpenCorrection,
  latestByWorkDate,
  parseStaffCorrections,
  type StaffCorrectionView,
} from '@/lib/staff-correction-list';
import { pickDefaultStore } from '@/lib/staff-store';

/**
 * 직원 근태 이력·정정 신청 `F3b` (`SPEC_화면_배선` §7.1).
 *
 * 🔒 **"내 정정 요청 목록" 엔드포인트가 없다** — 단건 조회뿐이다. 그래서 이 화면은
 *    *정정함*을 약속하지 않고, 이미 열린 정정이 있는 행의 버튼을 **미리 잠그지 못한다**.
 *    그 방어는 제출 결과의 **409 갈래**가 전부다(`correctionOutcome`).
 *
 * 🔒 **`staffId` 는 서버가 검증한 본인 id 다.** 백엔드는 직원이면 `actor_id != staff_id` 를
 *    403 으로 막는다. BFF 가 이 값을 대신 주입하지 않는 이유는 같은 라우트를 점주가
 *    **다른 직원 몫으로** 쓰기 때문이다(`_LABOR_READ_ROLES`) — 무조건 주입하면 점주 경로가 깨진다.
 */

const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/;

type Load<T> = { kind: 'loading' } | { kind: 'failed' } | { kind: 'ok'; data: T };

function shiftMonth(month: string, delta: number): string {
  const [year, index] = month.split('-').map(Number);
  const moved = new Date(Date.UTC(year, index - 1 + delta, 1));
  return `${moved.getUTCFullYear()}-${String(moved.getUTCMonth() + 1).padStart(2, '0')}`;
}

function dayLabel(workDate: string): string {
  return displayDateWeekday(`${workDate}T00:00:00+09:00`) ?? workDate;
}

export function StaffAttendance({ staffId }: { staffId: string }) {
  const [thisMonth] = useState(() => koreaMonth());
  const [month, setMonth] = useState(thisMonth);
  const [storeId, setStoreId] = useState<string | null>(null);
  const [storeMissing, setStoreMissing] = useState(false);
  const [rows, setRows] = useState<Load<AttendanceRow[]>>({ kind: 'loading' });
  const [openRow, setOpenRow] = useState<string | null>(null);
  const [draft, setDraft] = useState<CorrectionDraft>(emptyCorrectionDraft);
  const [outcome, setOutcome] = useState<CorrectionOutcome | null>(null);
  const [pending, startTransition] = useTransition();
  // null은 아직 읽지 못했거나 읽기에 실패한 상태다. 요청이 없다는 뜻이 아니다.
  const [corrections, setCorrections] = useState<ReadonlyMap<string, StaffCorrectionView> | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/stores', { cache: 'no-store', signal: controller.signal })
      .then((response) => (response.ok ? response.json() : Promise.reject(new Error('stores'))))
      .then((payload: unknown) => {
        if (controller.signal.aborted) return;
        const preferred = pickDefaultStore(payload);
        if (!preferred) setStoreMissing(true);
        setStoreId(preferred);
      })
      .catch(() => {
        // 🔒 못 읽은 것을 "매장 없음" 으로 접지 않는다 — 전자는 장애, 후자는 배정 문제다.
        if (!controller.signal.aborted) setRows({ kind: 'failed' });
      });
    return () => controller.abort();
  }, []);

  const loadMonth = useCallback(async (store: string, target: string, signal?: AbortSignal) => {
    setRows({ kind: 'loading' });
    try {
      const response = await fetch(
        `/api/attendance?storeId=${encodeURIComponent(store)}&month=${encodeURIComponent(target)}`,
        { cache: 'no-store', signal },
      );
      const payload: unknown = await response.json().catch(() => null);
      const parsed = response.ok ? parseAttendanceList(payload) : null;
      if (signal?.aborted) return;
      setRows(parsed ? { kind: 'ok', data: parsed } : { kind: 'failed' });
    } catch {
      if (!signal?.aborted) setRows({ kind: 'failed' });
    }
  }, []);

  const loadCorrections = useCallback(async (store: string, target: string, signal?: AbortSignal) => {
    try {
      const last = new Date(Date.UTC(Number(target.slice(0, 4)), Number(target.slice(5, 7)), 0)).getUTCDate();
      const response = await fetch(
        `/api/attendance/corrections/mine?storeId=${encodeURIComponent(store)}&dateFrom=${target}-01&dateTo=${target}-${String(last).padStart(2, '0')}`,
        { cache: 'no-store', signal },
      );
      const items = response.ok ? parseStaffCorrections(await response.json().catch(() => null)) : null;
      if (signal?.aborted) return;
      setCorrections(items ? latestByWorkDate(items) : null);
    } catch {
      if (!signal?.aborted) setCorrections(null);
    }
  }, []);

  useEffect(() => {
    if (!storeId || !MONTH.test(month)) return;
    const controller = new AbortController();
    void loadMonth(storeId, month, controller.signal);
    void loadCorrections(storeId, month, controller.signal);
    return () => controller.abort();
  }, [loadCorrections, loadMonth, month, storeId]);

  function submit(row: AttendanceRow) {
    if (!storeId) return;
    const body = correctionRequestBody({
      draft,
      storeId,
      staffId,
      row,
      // 🔒 재시도해도 같은 요청이 두 번 접수되지 않게 한다. BFF 는 8자 이상을 요구한다.
      idempotencyKey: `correction-${row.id}-${crypto.randomUUID()}`,
    });
    if (!body) return;
    startTransition(async () => {
      setOutcome(null);
      try {
        const response = await fetch('/api/attendance/corrections', {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(body),
        });
        const payload: unknown = await response.json().catch(() => null);
        const result = correctionOutcome(response.status, payload);
        setOutcome(result);
        if (result.kind === 'ok' || result.kind === 'already') {
          setOpenRow(null);
          setDraft(emptyCorrectionDraft);
          if (result.kind === 'ok' && storeId) {
            await loadMonth(storeId, month);
            await loadCorrections(storeId, month);
          }
        }
      } catch {
        setOutcome({ kind: 'failed', message: '네트워크 연결을 확인한 뒤 다시 시도해 주세요.' });
      }
    });
  }

  if (storeMissing) {
    return (
      <section className="staff-card">
        <p className="staff-card-title">배정된 매장이 없습니다.</p>
        <p className="reg-hint">점주가 매장에 초대하면 근태 기록이 여기에 쌓입니다.</p>
      </section>
    );
  }

  return (
    <>
      {outcome ? (
        <p className={outcome.kind === 'ok' ? 'shell-notice' : 'shell-warn'} role="status">
          {outcome.message}
        </p>
      ) : null}

      <section className="staff-card">
        <div className="staff-month">
          <button
            className="button secondary"
            onClick={() => setMonth((current) => shiftMonth(current, -1))}
          >
            이전 달
          </button>
          <b>{month.replace('-', '년 ')}월</b>
          <button
            className="button secondary"
            disabled={month >= thisMonth}
            onClick={() => setMonth((current) => shiftMonth(current, 1))}
          >
            다음 달
          </button>
        </div>

        {rows.kind === 'loading' ? (
          <p className="surface-state--busy" role="status" aria-busy="true">근태 기록을 불러오는 중입니다.</p>
        ) : rows.kind === 'failed' ? (
          // 🔒 실패를 "기록 없음" 으로 그리지 않는다. 직원이 자기 근무가 기록되지 않았다고
          //    읽으면 정정 요청이라는 진짜 수단 대신 점주에게 전화한다.
          <p className="shell-warn">
            근태 기록을 불러오지 못했습니다. 기록이 없는 것이 아니라 확인하지 못한 것입니다.
          </p>
        ) : rows.data.length === 0 ? (
          <p className="reg-hint">이 달에는 기록된 근무가 없습니다.</p>
        ) : (
          <ul className="gate-list">
            {rows.data.map((row) => (
              <li className="gate-row staff-attendance-row" data-unlocked key={row.id}>
                <div>
                  <h3>{dayLabel(row.workDate)}</h3>
                  <span className="reg-hint">
                    {attendanceStatusLabel(row.status)}
                    {row.lateMinutes > 0 ? ` · 지각 ${row.lateMinutes}분` : ''}
                    {row.earlyMinutes > 0 ? ` · 조퇴 ${row.earlyMinutes}분` : ''}
                    {` · 근무 ${row.workedHours}시간 / 예정 ${row.plannedHours}시간`}
                  </span>
                  {corrections?.get(row.workDate) ? (
                    <span className="reg-hint" data-testid="correction-status">
                      정정 요청 · {STAFF_CORRECTION_STATE_LABEL[corrections.get(row.workDate)!.state]}
                    </span>
                  ) : null}
                </div>
                <span className="actions">
                  <button
                    className="button secondary"
                    disabled={hasOpenCorrection(corrections?.get(row.workDate))}
                    onClick={() => {
                      setOutcome(null);
                      setDraft(emptyCorrectionDraft);
                      setOpenRow((current) => (current === row.id ? null : row.id));
                    }}
                  >
                    {openRow === row.id
                      ? '닫기'
                      : hasOpenCorrection(corrections?.get(row.workDate))
                        ? '요청 접수됨'
                        : '정정 요청'}
                  </button>
                </span>
                {openRow === row.id ? <CorrectionForm
                  row={row}
                  draft={draft}
                  pending={pending}
                  onChange={setDraft}
                  onSubmit={() => submit(row)}
                /> : null}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

function CorrectionForm({
  row, draft, pending, onChange, onSubmit,
}: {
  row: AttendanceRow;
  draft: CorrectionDraft;
  pending: boolean;
  onChange: (next: CorrectionDraft) => void;
  onSubmit: () => void;
}) {
  const issues = correctionDraftIssues(draft, row.workDate);
  const patch = (next: Partial<CorrectionDraft>) => onChange({ ...draft, ...next });

  return (
    <form
      className="staff-correction"
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit();
      }}
    >
      <p className="reg-hint">
        고쳐야 할 항목만 채우면 됩니다. 접수 뒤 점주가 확인해야 반영됩니다.
      </p>
      <div className="staff-correction-grid">
        <label>
          출근
          <input
            type="time"
            value={draft.actualIn}
            onChange={(event) => patch({ actualIn: event.target.value })}
          />
        </label>
        <label>
          퇴근
          <input
            type="time"
            value={draft.actualOut}
            onChange={(event) => patch({ actualOut: event.target.value })}
          />
        </label>
        <label>
          휴게(분)
          <input
            type="number"
            min={0}
            max={1440}
            value={draft.breakMinutes}
            onChange={(event) => patch({ breakMinutes: event.target.value })}
          />
        </label>
      </div>
      <label className="staff-correction-check">
        <input
          type="checkbox"
          checked={draft.overnight}
          onChange={(event) => patch({ overnight: event.target.checked })}
        />
        퇴근은 다음 날 (야간 근무)
      </label>
      <label>
        사유
        <textarea
          rows={2}
          maxLength={1000}
          value={draft.reason}
          placeholder="예: 지문 인식이 되지 않아 출근을 찍지 못했습니다"
          onChange={(event) => patch({ reason: event.target.value })}
        />
      </label>
      {issues.length > 0 ? (
        <ul className="staff-correction-issues">
          {issues.map((issue) => <li key={issue}>{issue}</li>)}
        </ul>
      ) : null}
      <p className="actions">
        <button className="button primary" type="submit" disabled={pending || issues.length > 0}>
          정정 요청 보내기
        </button>
      </p>
    </form>
  );
}
