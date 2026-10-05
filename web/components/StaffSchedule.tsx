'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';

import { AvailabilityForm } from '@/components/AvailabilityForm';
import { pickDefaultStore } from '@/lib/staff-store';
import { vacancyRequestId } from '@/lib/staff-vacancy';
import {
  dayLabel,
  emptyScheduleNotice,
  koreaWeek,
  parseStaffSchedule,
  shiftLabel,
  type StaffSchedule as Schedule,
} from '@/lib/staff-schedule';

/**
 * `F3` 직원 근무표 (결정 D-E).
 *
 * 🔒 **초안을 그리지 않는다** — 백엔드가 주지도 않는다. 만드는 중이면 *"근무표를 만드는
 *    중입니다"* 만 말하고, 확정되면 알림이 간다.
 *
 * 🔴 **"못 읽음"을 "근무 없음"으로 그리지 않는다.** 이 화면에서 가장 비싼 오해다 —
 *    출근해야 할 직원이 안 나온다. `F1` 출퇴근에서 *"불러오지 못함"* 을 *"미출근"* 으로
 *    그리면 안 되는 것과 같은 이유다(`SPEC_화면_배선` §5.3).
 */

type Load =
  | { kind: 'loading' }
  | { kind: 'failed' }
  | { kind: 'denied' }
  | { kind: 'nostore' }
  | { kind: 'ok'; schedule: Schedule };

export function StaffSchedule() {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [week] = useState(() => koreaWeek(new Date()));
  // 🔒 근무 가능 입력을 내면 **버전이 오른다.** 다시 읽지 않으면 화면이 낡은
  //    `expected_version` 을 들고 있다가 다음 제출에서 409 를 맞는다.
  const [reloads, setReloads] = useState(0);
  const reload = useCallback(() => setReloads((count) => count + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    (async () => {
      try {
        const storeResponse = await fetch('/api/stores', { cache: 'no-store', signal });
        if (signal.aborted) return;
        if (!storeResponse.ok) {
          setLoad({ kind: 'failed' });
          return;
        }
        const storeId = pickDefaultStore(await storeResponse.json().catch(() => null));
        if (signal.aborted) return;
        if (!storeId) {
          setLoad({ kind: 'nostore' });
          return;
        }
        const query = new URLSearchParams({
          storeId,
          dateFrom: week.from,
          dateTo: week.to,
        });
        const response = await fetch(`/api/schedules/me?${query}`, {
          cache: 'no-store',
          signal,
        });
        if (signal.aborted) return;
        if (response.status === 403) {
          setLoad({ kind: 'denied' });
          return;
        }
        if (!response.ok) {
          setLoad({ kind: 'failed' });
          return;
        }
        const schedule = parseStaffSchedule(await response.json().catch(() => null));
        if (signal.aborted) return;
        setLoad(schedule ? { kind: 'ok', schedule } : { kind: 'failed' });
      } catch {
        if (!signal.aborted) setLoad({ kind: 'failed' });
      }
    })();
    return () => controller.abort();
  }, [week.from, week.to, reloads]);

  return (
    <>
      <section className="staff-card">
        <h2 className="staff-card-title">
          이번 주 근무 ({dayLabel(week.from)} – {dayLabel(week.to)})
        </h2>

        {load.kind === 'loading' ? (
          <p className="surface-state--busy" role="status" aria-busy="true">근무표를 불러오는 중입니다.</p>
        ) : load.kind === 'denied' ? (
          <p className="shell-warn">이 매장의 근무표를 볼 권한이 없습니다.</p>
        ) : load.kind === 'nostore' ? (
          <p className="reg-hint">아직 매장에 배정되지 않았습니다.</p>
        ) : load.kind === 'failed' ? (
          /* 🔒 "근무 없음" 과 **다른 문구**여야 한다 — 아래 빈 상태와 섞이면 출근해야 할
              직원이 안 나온다. */
          <p className="shell-warn">
            근무표를 불러오지 못했습니다. <b>근무가 없는 것이 아니라 확인하지 못한 것</b>입니다.
            잠시 후 다시 열어 주세요.
          </p>
        ) : load.schedule.shifts.length === 0 ? (
          <p className="reg-hint">{emptyScheduleNotice(load.schedule.cycleState)}</p>
        ) : (
          <>
            {load.schedule.cycleState === 'in_progress' ? (
              /* 확정된 주와 만드는 중인 주가 겹칠 수 있다 — 둘 다 말한다. */
              <p className="reg-hint">일부 기간은 아직 만드는 중입니다.</p>
            ) : null}
            <ul className="gate-list">
              {load.schedule.shifts.map((shift) => (
                <li className="gate-row" key={shift.shiftId}>
                  <div className="support-thread">
                    <b>{dayLabel(shift.startAt)}</b>
                    <span>
                      {shiftLabel(shift)}
                      {shift.breakMinutes > 0 ? ` · 휴게 ${shift.breakMinutes}분` : ''}
                      {shift.role ? ` · ${shift.role}` : ''}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      {/* 🔴 이 폼이 없어서 `PUT …/availability/me` 는 **부를 수 없는 문**이었다.
          상류가 "낼 수 있는 창" 을 줄 때만 그린다 — 창이 없는데 폼을 두면 낼 곳
          없는 입력을 받게 되고, 그 실패는 다 채운 뒤에 온다. */}
      {load.kind === 'ok'
        ? load.schedule.availability.map((availability) => (
          <AvailabilityForm
            availability={availability}
            key={availability.cycleId}
            onSubmitted={reload}
          />
        ))
        : null}

      {load.kind === 'ok' && load.schedule.vacancies.length > 0 ? (
        <section className="staff-card">
          <h2 className="staff-card-title">내 관련 공석</h2>
          {/* 🔒 여기 있는 것은 **내가 결근한 자리이거나 내가 후보인 자리**뿐이다.
              매장 전체 공석 게시판이 아니다 — 서버가 그렇게 좁혀서 준다. */}
          <ul className="gate-list">
            {load.schedule.vacancies.map((vacancy) => (
              <li className="gate-row" key={vacancy.vacancyId}>
                <div className="support-thread">
                  <b>{dayLabel(vacancy.startAt)}</b>
                  <span>
                    {shiftLabel({
                      shiftId: vacancy.vacancyId,
                      startAt: vacancy.startAt,
                      endAt: vacancy.endAt,
                      breakMinutes: 0,
                      role: null,
                    })}
                  </span>
                </div>
                {vacancyRequestId(vacancy.vacancyId) ? (
                  <Link className="button secondary" href={`/work/vacancies/${vacancyRequestId(vacancy.vacancyId)}`}>내 응답 확인</Link>
                ) : <span className="shell-warn">요청 주소를 확인하지 못했습니다.</span>}
              </li>
            ))}
          </ul>
          <p className="reg-hint">
            요청마다 본인에게 허용된 응답과 최신 상태를 확인할 수 있습니다. 응답은 근무표 확정과 별개입니다.
          </p>
        </section>
      ) : null}
    </>
  );
}
