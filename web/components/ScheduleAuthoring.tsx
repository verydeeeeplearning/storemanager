'use client';

import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';

import { SCHEDULE_CYCLE_STATUS_LABEL, type ScheduleCycleView } from '@/lib/ops-deep';
import {
  assignmentIssues,
  authoringOutcome,
  cycleBody,
  draftBody,
  emptyAssignment,
  selectableWeeks,
  weeksWithoutCycle,
  type AssignmentDraft,
  type AuthoringOutcome,
} from '@/lib/schedule-authoring';
import { memberLabel, parseAssignableMembers, type AssignableMember } from '@/lib/staff-tasks';

/**
 * 근무표 **작성** (PLAN_54 C6 Phase 4 · `F03`).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 점주 화면은 초안을 **보기만** 했다. BFF 라우트 두 개가 이미 있는데 소비자가 0건이었고,
 * 읽기 모델은 `cycles` 를 주는데 파서가 **개수만 세고 버려서** 어느 주기에 초안을 만들지
 * 지목할 수조차 없었다.
 *
 * 그리고 그 공백은 **직원 쪽까지 막고 있었다.** 근무 가능 입력은 `planning` 주기가 있어야
 * 낼 수 있는데(C6 Phase 3), 주기를 만들 화면이 없으니 그 창이 영원히 비어 있었다.
 *
 * 🔒 **확정 버튼은 여기 없다.** 확정·공유는 승인 경계(L3)이고 단회성 nonce 와 Outbox 를
 *    지난다 — 그 배선은 C6 Phase 5 가 소유한다. 없는 것을 버튼으로 약속하지 않는다.
 */

type Outcome = { what: 'cycle' | 'draft'; outcome: AuthoringOutcome } | null;

export function ScheduleAuthoring({
  storeId,
  cycles,
}: {
  storeId: string;
  cycles: readonly ScheduleCycleView[];
}) {
  const [weeks] = useState(() => selectableWeeks(new Date()));
  const [week, setWeek] = useState('');
  const [members, setMembers] = useState<readonly AssignableMember[]>([]);
  const [cycleId, setCycleId] = useState('');
  const [rows, setRows] = useState<readonly AssignmentDraft[]>([]);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Outcome>(null);

  const open = weeksWithoutCycle(weeks, cycles);
  const planning = cycles.filter((cycle) =>
    ['planning', 'draft_ready', 'approval_required'].includes(cycle.status),
  );
  const selected = planning.find((cycle) => cycle.id === cycleId) ?? planning[0] ?? null;

  useEffect(() => {
    // 🔒 배정 대상은 **상류가 준 사람만**이다. 이름을 손으로 적게 하면 사용자는 100%
    //    틀린다 — 그 값은 인증 주체 id 이고, 실패는 폼을 다 채운 뒤에 온다.
    let alive = true;
    (async () => {
      try {
        const response = await fetch(
          `/api/assignable-members?storeId=${encodeURIComponent(storeId)}`,
          { cache: 'no-store' },
        );
        if (!alive || !response.ok) return;
        const parsed = parseAssignableMembers(await response.json().catch(() => null));
        if (alive && parsed) setMembers(parsed);
      } catch {
        // 이름을 못 받아도 주기 만들기는 된다 — 부수적인 문이 주된 걸음을 막지 않는다.
      }
    })();
    return () => {
      alive = false;
    };
  }, [storeId]);

  useEffect(() => {
    setWeek((current) => (open.includes(current) ? current : (open[0] ?? '')));
    // `open` 은 매 렌더 새 배열이라 문자열로 비교한다.
  }, [open.join(',')]);

  const send = useCallback(
    async (what: 'cycle' | 'draft', url: string, body: unknown) => {
      setBusy(true);
      try {
        const response = await fetch(url, {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(body),
        });
        setResult({ what, outcome: authoringOutcome(response.status, what) });
        // 🔒 성공하면 서버 상태가 바뀌었다. 이 화면은 서버 렌더 결과를 props 로 받으므로
        //    다시 읽어야 새 주기·새 초안이 보인다.
        if (response.ok) window.location.reload();
      } catch {
        setResult({ what, outcome: authoringOutcome(0, what) });
      } finally {
        setBusy(false);
      }
    },
    [],
  );

  const issues = assignmentIssues(rows);

  return (
    <section className="staff-card" aria-labelledby="schedule-authoring-heading">
      <h2 className="staff-card-title" id="schedule-authoring-heading">
        근무표 작성
      </h2>

      <h3 className="sched-authoring-step">1. 근무 주기 만들기</h3>
      {cycles.length === 0 ? (
        <p className="reg-hint">
          아직 근무 주기가 없습니다. 주기를 만들어야 직원이 근무 가능 입력을 낼 수 있습니다.
        </p>
      ) : (
        <ul className="gate-list">
          {cycles.map((cycle) => (
            <li className="gate-row" data-unlocked={cycle.status === 'confirmed'} key={cycle.id}>
              <div className="support-thread">
                <b>{cycle.weekStart} 주</b>
                <span>
                  {SCHEDULE_CYCLE_STATUS_LABEL[cycle.status] ?? cycle.status}
                  {' · 초안 '}
                  {cycle.currentDraftVersion}
                  판
                </span>
              </div>
            </li>
          ))}
        </ul>
      )}

      {open.length === 0 ? (
        <p className="reg-hint">앞으로 4주는 모두 주기가 만들어져 있습니다.</p>
      ) : (
        <div className="support-form">
          <label htmlFor="schedule-week">어느 주를 만들까요</label>
          {/* 🔒 월요일만 고를 수 있다 — 주기 테이블이 `isodow=1` 을 CHECK 로 건다.
              아무 날짜나 받는 칸을 주면 사용자는 화요일을 고르고 422 를 본다. */}
          <select
            id="schedule-week"
            onChange={(event) => setWeek(event.target.value)}
            value={week}
          >
            {open.map((candidate) => (
              <option key={candidate} value={candidate}>
                {candidate} 주 (월요일 시작)
              </option>
            ))}
          </select>
          <div className="actions">
            <button
              className="button"
              disabled={busy || week === ''}
              onClick={() => {
                const body = cycleBody({
                  storeId,
                  weekStart: week,
                  idempotencyKey: `cycle:${storeId}:${week}`,
                });
                if (body) void send('cycle', '/api/schedules/cycles', body);
              }}
              type="button"
            >
              근무 주기 만들기
            </button>
          </div>
        </div>
      )}

      <h3 className="sched-authoring-step">2. 초안 만들기</h3>
      {selected === null ? (
        <p className="reg-hint">
          입력을 받는 중인 주기가 없습니다. 주기를 먼저 만들어 주세요.
        </p>
      ) : (
        <>
          {planning.length > 1 ? (
            <div className="support-form">
              <label htmlFor="schedule-cycle">어느 주기의 초안인가요</label>
              <select
                id="schedule-cycle"
                onChange={(event) => setCycleId(event.target.value)}
                value={selected.id}
              >
                {planning.map((cycle) => (
                  <option key={cycle.id} value={cycle.id}>
                    {cycle.weekStart} 주
                  </option>
                ))}
              </select>
            </div>
          ) : null}

          {members.length === 0 ? (
            <p className="reg-hint">
              아직 이 매장에 배정할 사람이 없습니다. 구성원을 먼저 초대해 주세요.{' '}
              {/* 🔴 같은 결함이 여기에도 있었다 (리뷰 A-24). */}
              <Link className="button secondary" href="/settings/members">
                구성원 초대하기
              </Link>
            </p>
          ) : (
            <>
              <ul className="gate-list">
                {rows.map((row) => (
                  <li className="gate-row sched-assign-row" key={row.key}>
                    <div className="sched-assign-fields">
                      <label>
                        <span className="sr-only">{row.key} 담당자</span>
                        <select
                          onChange={(event) =>
                            setRows((current) =>
                              current.map((item) =>
                                item.key === row.key
                                  ? { ...item, staffId: event.target.value }
                                  : item,
                              ),
                            )
                          }
                          value={row.staffId}
                        >
                          <option value="">누구</option>
                          {members.map((member) => (
                            <option key={member.assigneeId} value={member.assigneeId}>
                              {memberLabel(member)}
                            </option>
                          ))}
                        </select>
                      </label>
                      {(
                        [
                          ['date', '날짜', 'date'],
                          ['from', '시작', 'time'],
                          ['to', '끝', 'time'],
                          ['breakMinutes', '휴게(분)', 'number'],
                        ] as const
                      ).map(([field, label, type]) => (
                        <label key={field}>
                          <span className="sr-only">{`${row.key} ${label}`}</span>
                          <input
                            onChange={(event) =>
                              setRows((current) =>
                                current.map((item) =>
                                  item.key === row.key
                                    ? { ...item, [field]: event.target.value }
                                    : item,
                                ),
                              )
                            }
                            placeholder={label}
                            type={type}
                            value={row[field]}
                          />
                        </label>
                      ))}
                    </div>
                    <button
                      className="button secondary"
                      onClick={() =>
                        setRows((current) => current.filter((item) => item.key !== row.key))
                      }
                      type="button"
                    >
                      빼기
                    </button>
                  </li>
                ))}
              </ul>

              <div className="actions">
                <button
                  className="button secondary"
                  onClick={() =>
                    setRows((current) => [
                      ...current,
                      emptyAssignment(`assign-${current.length + 1}-${crypto.randomUUID()}`, selected.weekStart),
                    ])
                  }
                  type="button"
                >
                  배정 한 줄 추가
                </button>
                <button
                  className="button"
                  disabled={busy || issues.length > 0}
                  onClick={() => {
                    const body = draftBody({
                      rows,
                      expectedVersion: selected.currentDraftVersion,
                      idempotencyKey: `draft:${selected.id}:${crypto.randomUUID()}`,
                    });
                    if (body) {
                      void send('draft', `/api/schedules/cycles/${selected.id}/drafts`, body);
                    }
                  }}
                  type="button"
                >
                  초안 만들기
                </button>
              </div>

              {issues.length > 0 && rows.length > 0 ? (
                <ul className="shell-warn" role="status">
                  {issues.map((issue) => (
                    <li key={issue}>{issue}</li>
                  ))}
                </ul>
              ) : null}
            </>
          )}
        </>
      )}

      {result ? (
        <p className={result.outcome.kind === 'ok' ? 'shell-notice' : 'shell-warn'} role="status">
          {result.outcome.message}
        </p>
      ) : null}

      {/* 🔒 근로기준법 위반 판정은 **서버가** 한다. 화면이 흉내 내면 두 판정이 서로 다른
          말을 하기 시작한다 — 초안을 만든 뒤 아래 확정 보드가 그 결과를 말한다. */}
      <p className="reg-hint">
        법정 위반 여부는 초안을 만든 뒤 확인됩니다. 이 화면은 미리 판정하지 않습니다.
      </p>
    </section>
  );
}
