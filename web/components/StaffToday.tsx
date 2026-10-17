'use client';

import { displayTime } from '@/lib/display-date';
import { useCallback, useEffect, useState, useTransition } from 'react';

import {
  canUseClock,
  clockLoad,
  nextClockAction,
  type ClockLoad,
} from '@/lib/attendance-clock';
import { seoulToday } from '@/lib/business-date';
import { parseLiveFeature, type LiveFeatureView } from '@/lib/live-feature-types';
import { pickDefaultStore } from '@/lib/staff-store';

import { ManualCheckSubmit } from './ManualCheckSubmit';
import { StaffManualCheckResults } from './StaffManualCheckResults';

/**
 * 직원 "오늘" — 출퇴근 + 오늘 체크리스트 (PLAN_49 직원 웹 표면 · 첫 슬라이스).
 *
 * 🔒 **세 가지 "비어 있음"을 구별한다.** 매장 없음 / 불러오지 못함 / 할 일 없음은 직원이
 *    해야 할 행동이 전부 다르다. 같은 회색 화면으로 그리면 직원은 셋 다 "고장"으로 읽고
 *    점주에게 전화한다.
 */

function clockTime(value: string | null): string {
  return displayTime(value) ?? '—';
}

type Load<T> = { kind: 'loading' } | { kind: 'failed' } | { kind: 'ok'; data: T };

export function StaffToday({ role }: { role: string | null }) {
  const [storeId, setStoreId] = useState<string | null>(null);
  const [storeMissing, setStoreMissing] = useState(false);
  const [clock, setClock] = useState<ClockLoad | { kind: 'loading' }>({ kind: 'loading' });
  const [tasks, setTasks] = useState<Load<LiveFeatureView>>({ kind: 'loading' });
  const [message, setMessage] = useState('');
  const [pending, startTransition] = useTransition();
  const [completing, setCompleting] = useState<ReadonlySet<string>>(() => new Set());
  const [taskError, setTaskError] = useState('');

  const allowed = canUseClock(role);
  // 🔒 완료 버튼은 직원 계정에만 준다. 점주 계정이 보는 카드는 여러 직원의 것이라
  //    누르면 '대신 완료' 가 되는데, 그것은 점주 화면(업무 지시)의 일이다.
  const isStaff = role === 'staff';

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
        if (!controller.signal.aborted) {
          // 🔒 매장을 못 읽은 것을 "매장 없음"으로 접지 않는다 — 전자는 장애, 후자는 배정 문제다.
          setClock({ kind: 'failed' });
          setTasks({ kind: 'failed' });
        }
      });
    return () => controller.abort();
  }, []);

  const loadClock = useCallback(async (store: string, signal?: AbortSignal) => {
    try {
      const response = await fetch(`/api/attendance/today?storeId=${encodeURIComponent(store)}`, {
        cache: 'no-store', signal,
      });
      const payload: unknown = await response.json().catch(() => null);
      if (signal?.aborted) return;
      // 🔒 403 을 장애로 접지 않는다 — 점주·매니저에게 그것은 **영구 상태**다.
      setClock(clockLoad(response.status, payload));
    } catch {
      if (!signal?.aborted) setClock({ kind: 'failed' });
    }
  }, []);

  useEffect(() => {
    if (!storeId) return;
    const controller = new AbortController();
    void loadClock(storeId, controller.signal);
    return () => controller.abort();
  }, [loadClock, storeId]);

  /**
   * 오늘 할 일을 서버에서 읽는다.
   *
   * 🔒 완료를 누른 뒤의 재조회(`keepOnFail`)가 실패해도 이미 그려 둔 목록을 지우지 않는다.
   *    완료는 서버에 기록됐는데 목록이 '불러오지 못했습니다' 로 바뀌면 직원은 방금 한 일이
   *    사라졌다고 읽는다. 반환값은 읽기 성공 여부다.
   */
  const loadTasks = useCallback(async (store: string, signal?: AbortSignal, keepOnFail = false) => {
    try {
      const response = await fetch(
        `/api/operations/daily-status?storeId=${encodeURIComponent(store)}&date=${seoulToday()}`,
        { cache: 'no-store', signal },
      );
      const payload: unknown = response.ok ? await response.json().catch(() => null) : null;
      if (signal?.aborted) return false;
      const parsed = payload === null ? null : parseLiveFeature('staff', payload);
      if (parsed) {
        setTasks({ kind: 'ok', data: parsed });
        return true;
      }
    } catch {
      if (signal?.aborted) return false;
    }
    if (!keepOnFail) setTasks({ kind: 'failed' });
    return false;
  }, []);

  useEffect(() => {
    if (!storeId) return;
    const controller = new AbortController();
    void loadTasks(storeId, controller.signal);
    return () => controller.abort();
  }, [loadTasks, storeId]);

  /**
   * 본인 업무를 완료로 기록한다 (P71-F022).
   *
   * 🔒 낙관적으로 바꾸지 않는다. 서버가 인정한 뒤 서버가 적은 완료 시각을 다시 읽어 그린다.
   *    같은 카드를 보내는 동안에는 한 번 더 보내지 않는다(`completing`).
   */
  async function completeTask(taskId: string) {
    if (!storeId || !isStaff || completing.has(taskId)) return;
    setCompleting((current) => new Set(current).add(taskId));
    setTaskError('');
    try {
      const response = await fetch(`/api/staff-tasks/${encodeURIComponent(taskId)}`, {
        method: 'PATCH',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ status: 'done' }),
      });
      if (!response.ok) {
        const payload: unknown = await response.json().catch(() => null);
        const detail =
          typeof payload === 'object' && payload !== null && 'message' in payload
            ? (payload as { message: unknown }).message
            : null;
        setTaskError(
          typeof detail === 'string' && detail
            ? detail
            : '완료로 기록하지 못했습니다. 잠시 후 다시 시도해 주세요.',
        );
        return;
      }
      const refreshed = await loadTasks(storeId, undefined, true);
      if (!refreshed) {
        setTaskError('완료는 기록되었지만 목록을 다시 읽지 못했습니다. 새로 고침해 확인해 주세요.');
      }
    } catch {
      setTaskError('완료로 기록하지 못했습니다. 연결을 확인한 뒤 다시 시도해 주세요.');
    } finally {
      setCompleting((current) => {
        const next = new Set(current);
        next.delete(taskId);
        return next;
      });
    }
  }

  function punch(kind: 'clock-in' | 'clock-out') {
    if (!storeId || !allowed) return;
    startTransition(async () => {
      setMessage('');
      try {
        const response = await fetch(`/api/attendance/${kind}`, {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify({ storeId }),
        });
        const data = (await response.json().catch(() => ({}))) as { detail?: string };
        if (response.ok) {
          setMessage(kind === 'clock-in' ? '출근이 기록되었습니다.' : '퇴근이 기록되었습니다.');
          // 🔒 낙관적으로 상태를 바꾸지 않는다 — 서버가 찍은 시각을 다시 읽는다.
          await loadClock(storeId);
          return;
        }
        setMessage(data.detail ?? '기록하지 못했습니다. 잠시 후 다시 시도해 주세요.');
      } catch {
        setMessage('네트워크 연결을 확인한 뒤 다시 시도해 주세요.');
      }
    });
  }

  if (storeMissing) {
    return (
      <section className="staff-card">
        <p className="staff-card-title">배정된 매장이 없습니다.</p>
        <p className="reg-hint">점주가 매장에 초대하면 여기에서 출퇴근을 찍을 수 있습니다.</p>
      </section>
    );
  }

  return (
    <>
      {message ? (
        <p className="shell-notice" role="status">
          {message}
        </p>
      ) : null}

      <section className="staff-card staff-clock">
        <h2 className="staff-card-title">근무</h2>
        {clock.kind === 'loading' ? (
          <p className="surface-state--busy" role="status" aria-busy="true">근무 상태를 확인하는 중입니다.</p>
        ) : clock.kind === 'forbidden' ? (
          /* 🔴 이 문구는 원래 `ok` 갈래 **안**에 있었다 — 즉 이것을 봐야 할 역할
             (점주·매니저)은 403 때문에 그 갈래에 도달할 수 없었다. 도달할 수 없는
             설명은 없는 설명이다. 재시도 버튼도 주지 않는다: 영원히 실패한다. */
          <p className="shell-warn">
            출퇴근은 직원 계정에서만 기록할 수 있습니다. 직원 근태는 근무표와 근태 정정에서
            확인해 주세요.
          </p>
        ) : clock.kind === 'failed' ? (
          // 🔒 여기가 핵심이다 — 못 읽은 것을 "미출근"으로 그리면 이미 출근한 직원이
          //    출근을 한 번 더 찍는다. 근태는 정정 요청·승인으로만 되돌린다.
          <>
            <p className="staff-clock-state">확인하지 못했습니다.</p>
            <p className="shell-warn">
              지금 근무 상태를 읽지 못해 출퇴근 버튼을 잠갔습니다. 이미 찍은 기록을 덮어쓰지
              않기 위해서입니다.
            </p>
            <p className="actions">
              <button
                className="button secondary"
                disabled={!storeId}
                onClick={() => storeId && void loadClock(storeId)}
              >
                다시 확인
              </button>
            </p>
          </>
        ) : (
          <>
            <p className="staff-clock-state">
              {clock.data.state === 'not_clocked_in' ? '아직 출근 전입니다.'
                : clock.data.state === 'clocked_in' ? '근무 중입니다.'
                  : '오늘 근무를 마쳤습니다.'}
            </p>
            <dl className="staff-clock-times">
              <div><dt>출근</dt><dd>{clockTime(clock.data.actualIn)}</dd></div>
              <div><dt>퇴근</dt><dd>{clockTime(clock.data.actualOut)}</dd></div>
              <div><dt>휴게</dt><dd>{clock.data.breakMinutes}분</dd></div>
            </dl>
            {(() => {
              const action = nextClockAction(clock.data);
              if (action.kind === 'none') return <p className="reg-hint">{action.reason}</p>;
              if (!allowed) {
                // 🔒 점주·매니저는 백엔드가 403 을 준다(`_CLOCK_ROLES = {staff}`). 누르면
                //    실패할 버튼을 주지 않고, 왜 없는지를 말한다.
                return (
                  <p className="shell-warn">
                    출퇴근은 직원 계정에서만 기록할 수 있습니다. 직원 근태는 근무표와 근태
                    정정에서 확인해 주세요.
                  </p>
                );
              }
              return (
                <p className="actions">
                  <button
                    className="button primary"
                    disabled={pending || !storeId}
                    onClick={() => punch(action.kind)}
                  >
                    {action.label}
                  </button>
                </p>
              );
            })()}
          </>
        )}
      </section>

      <section className="staff-card">
        <h2 className="staff-card-title">오늘 할 일</h2>
        {tasks.kind === 'loading' ? (
          <p className="surface-state--busy" role="status" aria-busy="true">오늘 할 일을 불러오는 중입니다.</p>
        ) : tasks.kind === 'failed' ? (
          <p className="shell-warn">
            오늘 할 일을 불러오지 못했습니다. 비어 있는 것이 아니라 확인하지 못한 것입니다.
          </p>
        ) : tasks.data.cards.length === 0 ? (
          <p className="reg-hint">오늘 배정된 항목이 없습니다.</p>
        ) : (
          <ul className="gate-list">
            {tasks.data.cards.map((card) => (
              <li className="gate-row" data-unlocked key={card.id}>
                <div>
                  <b>{card.title}</b>
                  <span className="reg-hint">{card.body}</span>
                </div>
                <span className="state-badge state-badge--wait">{card.status}</span>
                {isStaff && (card.taskStatus === 'todo' || card.taskStatus === 'in_progress') ? (
                  <button
                    className="button secondary"
                    disabled={completing.has(card.id)}
                    onClick={() => void completeTask(card.id)}
                    type="button"
                  >
                    <span aria-hidden="true">완료 표시</span>
                    <span className="sr-only">{`${card.title} 완료 표시`}</span>
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        )}
        {taskError ? <p className="shell-warn" role="alert">{taskError}</p> : null}
      </section>

      {/*
        🔴 **여기가 `manual_checks` 의 유일한 생산자다** (PLAN_57 Phase 3).

        업로드 드라이버도 수신 use case 도 완성돼 있었는데 **부르는 곳이 0건**이라,
        점주 화면의 판정 표는 시연 시드가 없으면 영구 공백이었다
        ([[readers-without-a-writer]]).

        ⚠️ `storeId` 가 없을 때는 그리지 않는다 — 매장을 못 읽은 것과 매장이 없는 것을
           구별하는 것이 이 화면의 규칙이고, 어느 쪽이든 보낼 곳이 없다.
      */}
      {storeId ? <ManualCheckSubmit storeId={storeId} /> : null}
      {storeId ? <StaffManualCheckResults storeId={storeId} /> : null}
    </>
  );
}
