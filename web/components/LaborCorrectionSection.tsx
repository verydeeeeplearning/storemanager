'use client';

import { useCallback, useEffect, useState } from 'react';
import { DataTable } from '@/components/ui/primitives';
import { ClockSessionCloseForm } from '@/components/ClockSessionCloseForm';

import { gateFlagOf, gatedFeatureNotice } from '@/lib/feature-flags';
import {
  parseAttendanceExceptions,
  parseCorrection,
  parseDecisionResult,
  type AttendanceExceptionsView,
  type CorrectionView,
  type DecisionResult,
} from '@/lib/labor-correction-types';
import { memberLabel, parseAssignableMembers, type AssignableMember } from '@/lib/staff-tasks';

/**
 * F04 근태 예외 inbox + A2 정정 검토 (PLAN_40C §4.4·§4.7 `/labor` 화면).
 * 표면 규칙: 사실 서술과 확인 요청을 분리하고(지각 "확정"·과실 표현 금지),
 * 원본 기록은 수정하지 않으며 정정은 append-only 체인으로만 기록됨을 그대로 보여준다.
 * dedupe·분류 불변식의 정본은 pytest — 이 컴포넌트는 서버 projection을 그대로 렌더한다.
 */

type Props = { storeId: string; month: string };

const TYPE_LABEL: Record<string, string> = {
  late: '지각 후보',
  early: '조퇴 후보',
  missing_in_or_record: '기록 누락 · 확인 필요',
  confirmed_absence: '확인된 결근',
  sick_leave: '병가',
  unmatched: '예정 외 기록',
  clock_out_missing: '퇴근 누락 · 입력 필요',
};

function monthRange(month: string): { from: string; to: string } {
  const [year, mon] = month.split('-').map(Number);
  const last = new Date(Date.UTC(year, mon, 0)).getUTCDate();
  return { from: `${month}-01`, to: `${month}-${String(last).padStart(2, '0')}` };
}

export function LaborCorrectionSection({ storeId, month }: Props) {
  const [view, setView] = useState<AttendanceExceptionsView | null>(null);
  /**
   * 🔴 **`직원` 열에 uuid 가 그대로 찍혔다** (라이브 실측 2026-08-27).
   *
   * 근태 행의 주인은 인증 주체 id 이고, 명부(`/api/members`)는 그 값을 **일부러 싣지
   * 않는다**(C4 Phase 6 privacy 단언). 이름은 `/api/assignable-members` 가 준다 —
   * 같은 화면의 `StoreAttendanceLedger` 는 이미 그렇게 하고 있었고 이 구획만 그 호출을
   * 하지 않았다. 그래서 점주는 한 화면에서 같은 사람을 이름과 uuid 로 두 번 봤다.
   *
   * 🔒 **호출을 새로 설계하지 않는다** — 원장이 쓰는 것과 같은 경로·같은 파서·같은
   *    `memberLabel` 을 쓴다. 여기서 이름 짓는 규칙을 따로 만들면 어휘가 두 벌이 된다
   *    ([[sync-list-cannot-count-itself]]).
   */
  const [members, setMembers] = useState<readonly AssignableMember[]>([]);
  const [closing, setClosing] = useState<{ sessionId: string; staffId: string; workDate: string } | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [correction, setCorrection] = useState<CorrectionView | null>(null);
  const [correctionLoading, setCorrectionLoading] = useState(false);
  const [decision, setDecision] = useState<DecisionResult | null>(null);
  const [decisionReason, setDecisionReason] = useState('');
  const [deciding, setDeciding] = useState(false);
  const [openingShift, setOpeningShift] = useState<string | null>(null);

  /**
   * 이름만 따로 읽는다.
   *
   * ⚠️ **이름을 못 받았다고 예외를 감추지 않는다.** 부수적인 문 하나가 급여에 닿는
   *    주된 정보를 통째로 가리면 안 된다 — 그때는 최후 수단으로 식별자를 쓴다(빈 칸보다
   *    낫다). 그래서 이 실패는 `load` 의 실패로 올라가지 않는다.
   */
  const loadMembers = useCallback(async (signal?: AbortSignal) => {
    try {
      const response = await fetch(
        `/api/assignable-members?storeId=${encodeURIComponent(storeId)}`,
        { cache: 'no-store', signal },
      );
      const payload: unknown = response.ok ? await response.json().catch(() => null) : null;
      const parsed = parseAssignableMembers(payload);
      if (!signal?.aborted) setMembers(parsed ?? []);
    } catch {
      if (!signal?.aborted) setMembers([]);
    }
  }, [storeId]);

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true); setError('');
    try {
      const range = monthRange(month);
      const response = await fetch(
        `/api/attendance/exceptions?storeId=${encodeURIComponent(storeId)}&dateFrom=${range.from}&dateTo=${range.to}`,
        { cache: 'no-store', signal },
      );
      const payload: unknown = await response.json().catch(() => null);
      // 🔒 게이트(플래그 꺼짐)는 장애가 아니다 — 다시 시도해도 열리지 않으므로
      //    "불러오지 못했습니다"로 접으면 사용자가 헛되이 새로고침한다.
      const gate = response.ok ? undefined : gateFlagOf(payload);
      if (gate !== undefined) {
        if (!signal?.aborted) { setView(null); setError(gatedFeatureNotice(gate)); }
        return;
      }
      const parsed = response.ok ? parseAttendanceExceptions(payload) : null;
      if (!parsed) throw new Error('invalid exceptions projection');
      if (!signal?.aborted) { setView(parsed); setError(''); }
    } catch {
      if (!signal?.aborted) {
        setView(null);
        setError('근태 예외 projection을 불러오지 못했습니다. 예외 0건으로 추정하지 않습니다.');
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [month, storeId]);

  useEffect(() => {
    if (!storeId) return;
    const controller = new AbortController();
    void load(controller.signal);
    void loadMembers(controller.signal);
    return () => controller.abort();
  }, [load, loadMembers, storeId]);

  async function openCorrection(correctionId: string) {
    setCorrectionLoading(true); setError(''); setDecision(null);
    try {
      const response = await fetch(`/api/attendance/corrections/${encodeURIComponent(correctionId)}`, { cache: 'no-store' });
      const payload: unknown = await response.json().catch(() => null);
      const parsed = response.ok ? parseCorrection(payload) : null;
      if (!parsed) throw new Error('invalid correction projection');
      setCorrection(parsed);
    } catch {
      setCorrection(null);
      setError('정정 요청 상세를 불러오지 못했습니다. 결정 상태를 추정하지 않습니다.');
    } finally {
      setCorrectionLoading(false);
    }
  }

  /** '기록 없음' 후보에서 기록 행을 연다. 결근을 확정하지 않고, 다시 읽어 행을 갱신한다. */
  async function openRecord(shiftId: string) {
    setOpeningShift(shiftId); setError('');
    try {
      const response = await fetch('/api/attendance/records/open-from-shift', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ storeId, shiftId }),
      });
      if (!response.ok) throw new Error('record not opened');
      await load();
    } catch {
      setError('기록을 열지 못했습니다. 이미 열렸거나 근무가 아직 끝나지 않았을 수 있습니다.');
    } finally {
      setOpeningShift(null);
    }
  }

  async function decide(target: CorrectionView, kind: 'approve' | 'reject') {
    if (decisionReason.trim().length === 0) {
      setError('A2 결정에는 사유 기록이 필요합니다.');
      return;
    }
    setDeciding(true); setError('');
    try {
      const response = await fetch(`/api/attendance/corrections/${encodeURIComponent(target.id)}/decision`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          expectedVersion: target.version,
          expectedPreviewHash: target.previewHash,
          decision: kind,
          reason: decisionReason.trim(),
        }),
      });
      const payload: unknown = await response.json().catch(() => null);
      const parsed = response.ok ? parseDecisionResult(payload) : null;
      if (!parsed) throw new Error('decision not recorded');
      setDecision(parsed);
    } catch {
      setDecision(null);
      setError('결정이 기록되지 않았습니다. 완료로 추정하지 말고 상태를 다시 확인해 주세요.');
    } finally {
      setDeciding(false);
    }
  }

  /** 인증 주체 id → 사람이 읽는 이름. 못 찾으면 id 를 그대로 쓴다(빈 칸보다 낫다). */
  function staffName(staffId: string): string {
    const member = members.find((each) => each.assigneeId === staffId);
    return member ? memberLabel(member) : staffId;
  }

  return (
    <section className="labor-corrections" aria-label="근태 예외 검토">
      <div className="panel-title-row">
        <h2 className="panel-title">근태 예외 검토</h2>
        <span className="read-only-badge">원본 기록 불변 · 정정은 체인 기록</span>
      </div>
      {loading ? <p className="surface-state--busy" role="status" aria-busy="true">근태 예외를 불러오는 중입니다.</p> : null}
      {view ? (
        <>
          {view.exceptions.length === 0 ? (
            <p className="live-state">이번 달 확인이 필요한 근태 예외가 없습니다.</p>
          ) : null}
          {/*
            🔴 **예외 목록이 카드였다** (PLAN_55 Phase C3). 한 건마다 제목·본문·보조가
               3줄이라, 확인할 것이 10건이면 30줄을 위아래로 훑어야 근무일도 급여 영향도
               비교되지 않았다. 예외 검토는 *"어느 것부터 볼까"* 를 고르는 자리다.

            🔒 **선택 체크박스도 일괄 바도 달지 않는다.** 상위 페이지가
               *"결근 확정은 급여에 영향을 준다 — 일괄 처리로 섞지 않는다"* 를 못박고 있다.
               표는 **비교**를 위한 것이지 대량 결정을 위한 것이 아니다.
          */}
          {view.exceptions.length > 0 && (
            <DataTable
              caption="이번 달 근태 예외"
              columns={[
                { key: 'date', header: '근무일', width: '124px' },
                { key: 'who', header: '직원' },
                { key: 'what', header: '예외' },
                { key: 'payroll', header: '급여 영향', width: '128px' },
                { key: 'act', header: '정정', align: 'right', width: '180px' },
              ]}
              rows={view.exceptions.map((item) => ({
                id: item.recordRef,
                // 🔒 급여에 닿는 건은 "열림"으로 표시하지 않는다 — 훑는 눈이 먼저 속는다.
                locked: item.payrollImpact,
                cells: {
                  date: item.workDate,
                  // 🔒 명부에 없으면 **행을 버리지 않고** 식별자를 쓴다 — 행이 사라지면
                  //    그 사람은 근태 예외가 없는 것으로 보인다.
                  who: <b>{staffName(item.staffId)}</b>,
                  what: (
                    <>
                      {TYPE_LABEL[item.type] ?? item.type}
                      <small className="tbl-sub">{item.factLine}</small>
                      {item.provenance ? (
                        <small className="tbl-sub" data-testid="entry-provenance">
                          {item.provenance.kind === 'forgotten_clock_out' ? '점주가 퇴근 시각을 입력해 닫은 기록' : '점주가 직접 입력한 기록'}
                          {' · '}{staffName(item.provenance.enteredBy)}
                          {item.provenance.reason ? ` · ${item.provenance.reason}` : ''}
                        </small>
                      ) : null}
                    </>
                  ),
                  /*
                    🔴 **열 이름만 바꾸면서 사실을 하나 잃을 뻔했다.** 카드 시절 이 줄은
                       *"급여 반영 가능성 · 사람 검토(A2) 대상"* 이었다. 배지를 `사람 검토(A2)`
                       하나로 줄이면 **누가 보는가**만 남고 **이 건이 돈에 닿는다**는 사실이
                       사라진다 — 점주가 예외를 골라 보는 이유가 바로 그것이다.
                       열 머리(`급여 영향`)와 배지가 합쳐서 한 문장이 되게 둔다.
                  */
                  payroll: item.payrollImpact ? (
                    <span className="state-badge state-badge--wait">있음 · 사람 검토(A2)</span>
                  ) : (
                    <span className="state-badge state-badge--sys">없음</span>
                  ),
                  act: item.correction ? (
                    <button
                      className="button secondary"
                      disabled={correctionLoading}
                      onClick={() => void openCorrection(item.correction!.id)}
                    >
                      정정 검토 ({item.correction.state})
                    </button>
                  ) : item.sessionId ? (
                    <button
                      className="button secondary"
                      onClick={() => setClosing({ sessionId: item.sessionId!, staffId: item.staffId, workDate: item.workDate })}
                    >
                      퇴근 시각 입력
                    </button>
                  ) : item.shiftId ? (
                    <button
                      className="button secondary"
                      disabled={openingShift === item.shiftId}
                      onClick={() => void openRecord(item.shiftId!)}
                    >
                      {openingShift === item.shiftId ? '여는 중…' : '기록 열기'}
                    </button>
                  ) : null,
                },
              }))}
            />
          )}
          <p className="live-state">정상 기록 {view.normalHiddenCount}건은 접었습니다. 예외만 표시합니다.</p>
          {view.managerEnteredCount ? (
            <p className="live-state">이 기간에 점주가 직접 입력하거나 닫은 기록이 {view.managerEnteredCount}건 있습니다.</p>
          ) : null}
          {closing ? (
            <ClockSessionCloseForm
              storeId={storeId}
              sessionId={closing.sessionId}
              staffLabel={staffName(closing.staffId)}
              workDate={closing.workDate}
              onCancel={() => setClosing(null)}
              onClosed={() => { setClosing(null); void load(); }}
            />
          ) : null}
        </>
      ) : null}
      {correction ? (
        <section className="correction-detail" aria-label="정정 요청 상세">
          <div className="panel-title-row">
            {/* 🔒 같은 결함이 이 제목에도 있었다 — 표만 고치면 상세를 열었을 때 다시 uuid 다. */}
            <h3 className="panel-title">정정 요청 · {staffName(correction.staffId)}</h3>
            <span className="status">A2 사람 검토 · v{correction.version} · {correction.state}</span>
          </div>
          <article className="list-row">
            <div>
              <h4>원본 기록 (수정되지 않습니다)</h4>
              <p>
                출근 {String(correction.originalRecord.actual_in ?? '기록 없음')} · 퇴근{' '}
                {String(correction.originalRecord.actual_out ?? '기록 없음')}
              </p>
              <small>예정 {String(correction.originalRecord.planned_start ?? '—')} → {String(correction.originalRecord.planned_end ?? '—')}</small>
            </div>
            <span className="status">원본 불변</span>
          </article>
          <article className="list-row">
            <div>
              <h4>직원 제안</h4>
              <p>{Object.entries(correction.proposedChange).map(([key, value]) => `${key}: ${String(value)}`).join(' · ')}</p>
              <small>사유: {correction.reason}</small>
            </div>
            <span className="status">{correction.completionLanguage}</span>
          </article>
          {decision ? (
            <p className="live-state" role="status">
              {decision.state === 'approved' ? '승인' : '거절'} 결정이 기록됐습니다 · 정정 체인 이벤트 {decision.eventCount}건 · v{decision.version}.
              급여 반영은 검토용 초안 재생성 절차를 따릅니다.
            </p>
          ) : correction.actions.includes('record_a2_decision') ? (
            <div className="decision-controls">
              <label className="field" htmlFor="decision-reason">결정 사유 (기록됩니다)
                <input
                  id="decision-reason"
                  value={decisionReason}
                  onChange={(event) => setDecisionReason(event.target.value)}
                  placeholder="확인한 사실과 판단 근거"
                />
              </label>
              <div className="decision-actions">
                <button className="button" disabled={deciding} onClick={() => void decide(correction, 'approve')}>
                  정정 승인 기록
                </button>
                <button className="button secondary" disabled={deciding} onClick={() => void decide(correction, 'reject')}>
                  정정 거절 기록
                </button>
              </div>
            </div>
          ) : (
            <p className="live-state">이 요청에서 지금 기록할 수 있는 결정이 없습니다.</p>
          )}
          <div className="guardrail">
            직원 과실을 단정하지 않습니다. 급여를 확정하거나 지급하는 화면이 아닙니다.
          </div>
        </section>
      ) : null}
      {error ? <div className="toast" role="alert">{error}</div> : null}
    </section>
  );
}
