'use client';

import { useEffect, useState } from 'react';

import {
  availabilityBody,
  availabilityIssues,
  availabilityOutcome,
  DAY_CHOICE_LABEL,
  draftFromSubmission,
  type AvailabilityOutcome,
  type DayChoice,
  type DayDraft,
} from '@/lib/availability-draft';
import { dayLabel, type StaffAvailability } from '@/lib/staff-schedule';

/**
 * 직원 **근무 가능 입력** (PLAN_54 C6 Phase 3 · `F3`).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * `PUT /v1/schedules/cycles/{cycle_id}/availability/me` 는 `_self_access` 를 지나는
 * **직원 전용** 문이다. 그런데 그 문을 열 `cycle_id` 와 CAS `expected_version` 을 직원에게
 * 알려 주는 읽기가 **한 곳도 없었다** — 스케줄 읽기 5종은 `_DASHBOARD_ROLES` 라 403 이고
 * 직원 창은 id 를 버렸다. 그 사이 점주의 초안은 `blocking_inputs: "…근무가능 미제출"` 로
 * 막혀 있었다. **아무도 낼 수 없는 입력**을 기다리면서.
 *
 * ## 🔒 하루에 하나만 고른다
 *
 * 상류는 가능·불가가 **겹치면 422** 다. 배타적 선택이면 겹침이 구조적으로 불가능하다 —
 * 화면이 겹침을 막는 로직을 갖는 대신, 겹칠 수 없는 모양을 준다.
 *
 * ## ⚠️ 마감은 잠금이 아니다
 *
 * `inputDeadline` 이 지나도 상류는 받는다(`put_availability` 에 시각 검사가 없다).
 * 사실만 말하고 제출을 막지 않는다 — 막으면 서버가 막는 것처럼 보인다.
 */

const CHOICES: readonly DayChoice[] = ['unset', 'available', 'unavailable'];

function deadlineLabel(value: string | null): string | null {
  const parsed = value ? Date.parse(value) : Number.NaN;
  if (Number.isNaN(parsed)) return null;
  const when = new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit',
  }).format(new Date(parsed));
  // 🔒 지났다고 "낼 수 없습니다" 라고 쓰지 않는다 — 실제로는 낼 수 있다.
  return parsed < Date.now()
    ? `입력 마감(${when})이 지났습니다. 지금 내면 다음 근무표 작성에 반영될 수 있습니다.`
    : `입력 마감: ${when}`;
}

export function AvailabilityForm({
  availability,
  onSubmitted,
}: {
  availability: StaffAvailability;
  onSubmitted: () => void;
}) {
  const [days, setDays] = useState<readonly DayDraft[]>(() => draftFromSubmission(availability));
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<AvailabilityOutcome | null>(null);

  // 🔒 상류에서 새 버전이 오면 폼을 그것으로 되돌린다. 안 그러면 화면이 낡은 버전을 들고
  //    있다가 다음 제출에서 409 를 맞고, 사용자는 왜인지 알 수 없다.
  useEffect(() => {
    setDays(draftFromSubmission(availability));
  }, [availability]);

  const issues = availabilityIssues(days);

  function update(date: string, patch: Partial<DayDraft>) {
    setDays((current) =>
      current.map((day) => (day.date === date ? { ...day, ...patch } : day)),
    );
  }

  async function submit() {
    const body = availabilityBody({
      days,
      expectedVersion: availability.version,
      idempotencyKey: `availability-${availability.cycleId}-${crypto.randomUUID()}`,
    });
    if (!body) return;
    setBusy(true);
    try {
      const response = await fetch(
        `/api/schedules/cycles/${availability.cycleId}/availability/me`,
        {
          method: 'PUT',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(body),
        },
      );
      setOutcome(availabilityOutcome(response.status));
      if (response.ok) onSubmitted();
    } catch {
      setOutcome(availabilityOutcome(0));
    } finally {
      setBusy(false);
    }
  }

  const deadline = deadlineLabel(availability.inputDeadline);

  return (
    <section className="staff-card" aria-labelledby="availability-heading">
      {/*
        🔴 **어느 주에 대한 입력인지 말하지 않고 있었다** (실측 2026-08-25 — 캡처를 눈으로
           보고 찾았다). 화면 제목은 *"이번 주 내 근무와 관련 공석"* 인데 이 폼의 날짜는
           **다음 주**다. 근무 가능은 앞으로 짤 주에 내는 것이라 그것이 정상인데, 주를
           안 적으면 직원이 이번 주 이야기로 읽는다.
        ⚠️ 오래 드러나지 않았던 이유가 있다 — 백엔드가 다음 주 주기를 **한 번도 돌려주지
           않았다**(KST 경계 결함, `schedules.py::_self_availability`). 늘 이번 주뿐이라
           제목과 우연히 맞아떨어졌다. 그것을 고치자 이 침묵이 드러났다.
        🔒 위 카드(`이번 주 근무 (…)`)와 **같은 형식**으로 적는다. 두 카드가 다른 형식으로
           기간을 말하면 같은 화면에서 두 번 읽어야 한다.
      */}
      <h2 className="staff-card-title" id="availability-heading">
        근무 가능 입력 ({dayLabel(`${availability.weekStart}T00:00:00+09:00`)} 주)
      </h2>
      <p className="reg-hint">
        {availability.version === 0
          ? '아직 내지 않았습니다. 되는 날과 안 되는 날을 골라 주세요.'
          : `${availability.version}번째 제출까지 반영돼 있습니다. 고치면 새 제출로 남습니다.`}
      </p>
      {deadline ? <p className="reg-hint">{deadline}</p> : null}

      <ul className="gate-list">
        {days.map((day) => (
          <li className="gate-row staff-availability-row" data-unlocked={day.choice !== 'unset'} key={day.date}>
            <div className="support-thread">
              <b>{dayLabel(`${day.date}T00:00:00+09:00`)}</b>
              <span>{DAY_CHOICE_LABEL[day.choice]}</span>
            </div>
            <div className="staff-availability-controls">
              <label className="staff-availability-choice">
                <span className="sr-only">{day.date} 근무 가능 여부</span>
                <select
                  onChange={(event) => update(day.date, { choice: event.target.value as DayChoice })}
                  value={day.choice}
                >
                  {CHOICES.map((choice) => (
                    <option key={choice} value={choice}>
                      {DAY_CHOICE_LABEL[choice]}
                    </option>
                  ))}
                </select>
              </label>
              {/* 🔒 시각 칸은 고른 날에만 보인다. 미정인 날에 칸을 두면 "적었는데 왜
                  반영이 안 되지" 가 생긴다 — 그 값은 보내지 않기 때문이다. */}
              {day.choice === 'unset' ? null : (
                <div className="staff-availability-time">
                  <label>
                    <span className="sr-only">{day.date} 시작 시각</span>
                    <input
                      onChange={(event) => update(day.date, { from: event.target.value })}
                      type="time"
                      value={day.from}
                    />
                  </label>
                  <span aria-hidden="true">–</span>
                  <label>
                    <span className="sr-only">{day.date} 끝나는 시각</span>
                    <input
                      onChange={(event) => update(day.date, { to: event.target.value })}
                      type="time"
                      value={day.to}
                    />
                  </label>
                </div>
              )}
            </div>
          </li>
        ))}
      </ul>

      {issues.length > 0 ? (
        <ul className="shell-warn">
          {issues.map((issue) => (
            <li key={issue}>{issue}</li>
          ))}
        </ul>
      ) : null}

      <div className="actions">
        <button className="button" disabled={busy || issues.length > 0} onClick={submit} type="button">
          근무 가능 입력 내기
        </button>
      </div>

      {outcome ? (
        <p className={outcome.kind === 'ok' ? 'shell-notice' : 'shell-warn'} role="status">
          {outcome.message}
        </p>
      ) : null}

      {/* ⚠️ 선호·기피는 계약에 있고 BFF 도 통과시키지만 **아직 입력 칸이 없다.**
          없는 칸을 만들어 놓고 조용히 버리지 않는다 — 그 공백을 화면이 직접 말한다. */}
      <p className="reg-hint">
        선호하는 시간대·피하고 싶은 시간대는 아직 받지 않습니다. 지금은 점주나 매장
        관리자에게 알려 주세요.
      </p>
    </section>
  );
}
