'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';

import { AvailabilityForm } from '@/components/AvailabilityForm';
import { ScheduleParticipantAcknowledgement } from '@/components/ScheduleParticipantAcknowledgement';
import { seoulToday } from '@/lib/business-date';
import { pickDefaultStore } from '@/lib/staff-store';
import { vacancyRequestId } from '@/lib/staff-vacancy';
import { moveScheduleMonth, scheduleDay, scheduleMonth } from '@/lib/staff-schedule-calendar';
import { dayLabel, emptyScheduleNotice, koreaWeek, parseStaffSchedule, shiftLabel, type StaffSchedule as Schedule } from '@/lib/staff-schedule';

// Only the self-scoped API supplies calendar events. Calendar browsing never acknowledges a schedule.
type Load = { kind: 'loading' } | { kind: 'failed' } | { kind: 'denied' } | { kind: 'nostore' }
  | { kind: 'ok'; month: string; schedule: Schedule; storeId: string };

export function StaffSchedule() {
  const [today] = useState(() => seoulToday());
  const [month, setMonth] = useState(() => today.slice(0, 7));
  const [selected, setSelected] = useState(today);
  const [expanded, setExpanded] = useState(false);
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [reloads, setReloads] = useState(0);
  const reload = useCallback(() => { setLoad({ kind: 'loading' }); setReloads((count) => count + 1); }, []);
  const currentMonth = useRef(month);
  const range = scheduleMonth(month);
  const week = koreaWeek(new Date(`${selected}T12:00:00+09:00`));

  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    void (async () => {
      try {
        const storeResponse = await fetch('/api/stores', { cache: 'no-store', signal });
        if (signal.aborted || currentMonth.current !== month) return;
        if (!storeResponse.ok) { setLoad({ kind: 'failed' }); return; }
        const storeId = pickDefaultStore(await storeResponse.json().catch(() => null));
        if (signal.aborted || currentMonth.current !== month) return;
        if (!storeId) { setLoad({ kind: 'nostore' }); return; }
        const query = new URLSearchParams({ storeId, dateFrom: range.from, dateTo: range.to });
        const response = await fetch(`/api/schedules/me?${query}`, { cache: 'no-store', signal });
        if (signal.aborted || currentMonth.current !== month) return;
        if (response.status === 403) { setLoad({ kind: 'denied' }); return; }
        if (!response.ok) { setLoad({ kind: 'failed' }); return; }
        const schedule = parseStaffSchedule(await response.json().catch(() => null));
        if (signal.aborted || currentMonth.current !== month) return;
        setLoad(schedule ? { kind: 'ok', month, schedule, storeId } : { kind: 'failed' });
      } catch { if (!signal.aborted && currentMonth.current === month) setLoad({ kind: 'failed' }); }
    })();
    return () => controller.abort();
  }, [month, range.from, range.to, reloads]);

  // Hide the previous period synchronously, before the new effect or a slow response runs.
  const view = load.kind === 'ok' && load.month !== month ? { kind: 'loading' } as const : load;
  const schedule = view.kind === 'ok' ? view.schedule : null;
  const shifts = schedule?.shifts.filter((shift) => scheduleDay(shift.startAt) === selected) ?? [];
  const vacancies = schedule?.vacancies.filter((vacancy) => scheduleDay(vacancy.startAt) === selected) ?? [];
  function select(date: string) { setSelected(date); setExpanded(false); }
  function changeMonth(target: string) {
    const date = target === today.slice(0, 7) ? today : `${target}-01`;
    if (target === currentMonth.current) { select(date); return; }
    currentMonth.current = target; setLoad({ kind: 'loading' }); setMonth(target); select(date);
  }

  return <>
    <section className="staff-card" aria-label="근무 달력">
      <div className="staff-calendar-heading">
        <h2 className="staff-card-title">{range.label}</h2>
        <div className="staff-calendar-navigation">
          <button type="button" className="staff-calendar-nav" aria-label="이전 달" onClick={() => changeMonth(moveScheduleMonth(month, -1))}>‹</button>
          <button type="button" className="staff-calendar-today" onClick={() => changeMonth(today.slice(0, 7))}>오늘</button>
          <button type="button" className="staff-calendar-nav" aria-label="다음 달" onClick={() => changeMonth(moveScheduleMonth(month, 1))}>›</button>
        </div>
      </div>
      <p className="staff-calendar-legend"><span>● 내 근무</span><span>○ 관련 공석</span><span>날짜를 눌러 상세 보기</span></p>
      <div className="staff-calendar-grid">
        {['월', '화', '수', '목', '금', '토', '일'].map((day) => <span className="staff-calendar-weekday" key={day}>{day}</span>)}
        {range.cells.map((date, index) => {
          if (!date) return <span aria-hidden="true" key={`blank-${index}`} />;
          const own = schedule?.shifts.filter((shift) => scheduleDay(shift.startAt) === date).length ?? 0;
          const requests = schedule?.vacancies.filter((vacancy) => scheduleDay(vacancy.startAt) === date).length ?? 0;
          const counts = schedule ? `${own ? ` · 근무 ${own}건` : ''}${requests ? ` · 공석 ${requests}건` : ''}` : ' · 조회 대기';
          return <button type="button" className="staff-calendar-day" key={date} disabled={!schedule}
            aria-label={`${dayLabel(date)}${counts}`} aria-pressed={date === selected}
            aria-current={date === today ? 'date' : undefined} onClick={() => select(date)}>
            <span className="staff-calendar-date">{Number(date.slice(-2))}</span>
            <span className="staff-calendar-events">
              {own > 0 ? <span className="staff-calendar-shift">●{own}</span> : null}
              {requests > 0 ? <span className="staff-calendar-vacancy">○{requests}</span> : null}
            </span>
          </button>;
        })}
      </div>
      {view.kind === 'loading' ? <p className="reg-hint" role="status" aria-busy="true">근무표를 불러오는 중입니다.</p>
        : view.kind === 'denied' ? <p className="shell-warn">이 매장의 근무표를 볼 권한이 없습니다.</p>
        : view.kind === 'nostore' ? <p className="reg-hint">아직 매장에 배정되지 않았습니다.</p>
        : view.kind === 'failed' ? <><p className="shell-warn">근무표를 불러오지 못했습니다. <b>근무가 없는 것이 아니라 확인하지 못한 것</b>입니다.</p>
          <button className="button secondary" onClick={reload}>근무표 다시 불러오기</button></>
        : schedule && schedule.shifts.length === 0 ? <p className="reg-hint">{emptyScheduleNotice(schedule.cycleState)}</p>
        : <p className="reg-hint">확정 근무 {schedule?.shifts.length ?? 0}건 · 관련 공석 {schedule?.vacancies.length ?? 0}건</p>}
    </section>

    {schedule ? <section className="staff-card" aria-label="선택한 날짜 상세">
      <h2 className="staff-card-title">{dayLabel(selected)}</h2>
      {shifts.length > 0 ? <ul className="gate-list">{shifts.map((shift) => <li className="gate-row" key={shift.shiftId}>
        <div className="support-thread"><b>내 근무</b><span>{shiftLabel(shift)}{shift.breakMinutes > 0 ? ` · 휴게 ${shift.breakMinutes}분` : ''}{shift.role ? ` · ${shift.role}` : ''}</span></div>
      </li>)}</ul> : <p className="reg-hint">이 날짜에 표시할 확정 근무가 없습니다.</p>}
      {vacancies.length > 0 ? <>
        <h3 className="staff-card-title">관련 공석 {vacancies.length}건</h3>
        <ul className="gate-list">{(expanded ? vacancies : vacancies.slice(0, 3)).map((vacancy) => <li className="gate-row staff-calendar-request" key={vacancy.vacancyId}>
          <span>{shiftLabel({ shiftId: vacancy.vacancyId, startAt: vacancy.startAt, endAt: vacancy.endAt, breakMinutes: 0, role: null })}</span>
          {vacancyRequestId(vacancy.vacancyId) ? <Link className="button secondary" href={`/work/vacancies/${vacancyRequestId(vacancy.vacancyId)}`}>내 응답 확인</Link>
            : <span className="shell-warn">요청 주소를 확인하지 못했습니다.</span>}
        </li>)}</ul>
        {vacancies.length > 3 ? <button className="button secondary" aria-expanded={expanded} onClick={() => setExpanded((value) => !value)}>{expanded ? '공석 목록 접기' : `이 날짜 공석 ${vacancies.length}건 모두 보기`}</button> : null}
        <p className="reg-hint">공석 응답은 근무 확정과 별개입니다. 요청별 최신 상태를 확인해 주세요.</p>
      </> : null}
      <p className="reg-hint">아직 확정되지 않은 근무는 달력에 표시하지 않습니다.</p>
    </section> : null}

    {view.kind === 'ok' ? <ScheduleParticipantAcknowledgement storeId={view.storeId} dateFrom={week.from} dateTo={week.to} /> : null}
    {schedule?.availability.filter((availability) => availability.weekStart === week.from).map((availability) =>
      <AvailabilityForm availability={availability} key={availability.cycleId} onSubmitted={reload} />)}
  </>;
}
