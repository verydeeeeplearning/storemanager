'use client';

import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';

import { seoulToday } from '@/lib/business-date';
import {
  AUTO_ASSIGN_DUE_TIMES,
  autoAssignRefusalCopy,
  completionNote,
  memberLabel,
  nextStatus,
  parseAssignableMembers,
  parseTaskList,
  remainingTaskLabel,
  staffTaskAutoAssignBody,
  staffTaskBody,
  taskStatusLabel,
  type AssignableMember,
  type StaffTask,
} from '@/lib/staff-tasks';
import { SurfaceState } from '@/components/SurfaceState';
import type { OpsLoad } from '@/lib/ops-deep';
import { combineLoads, loadSurface } from '@/lib/surface-load';

/**
 * 업무 지시 (PLAN_54 C5 Phase 6).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 상류에 `POST`·`GET`·`PATCH /v1/staff-tasks` 가 **다 있었는데** 웹 소비자가 0건이었다.
 * 게다가 알림 설정에는 *"업무 지시 — 새 업무가 배정되면 알려 드립니다"* 가 이미 있어
 * 사용자가 켤 수 있었다. **켤 수는 있는데 배정할 자리가 없었다.**
 *
 * 그리고 배정하려면 `assigneeId`(인증 주체 id)를 알아야 하는데 그 값을 주는 문도 없었다 —
 * 명부(C4 Phase 6)는 그것을 **일부러** 싣지 않는다. 그래서 이 화면은 목적이 다른 좁은 문
 * `/api/assignable-members` 를 쓴다.
 *
 * 🔒 **선택지를 화면이 만들지 않는다.** 상류가 준 사람만 고를 수 있다. 이름을 손으로 적게
 *    하면 사용자는 100% 틀리고(그 값은 인증 id 다) 실패는 폼을 다 채운 뒤에 온다.
 */

/*
  🔴 종전 `Load` 는 403 만 갈라내고 나머지를 `failed` 하나로 접었다 — 기능 게이트(503)와
     일시 장애(500)가 같은 화면이 됐다(리뷰 B-02). 게다가 실패하면 **화면이 통째로
     사라져서**(제목·폼·이동 링크가 전부 없어져 조작 요소 0개) 다시 시도할 길도, 다른
     데로 갈 길도 화면 안에 없었다(리뷰 B-12).
  🔒 판정은 `loadSurface`/`combineLoads` 가 한다. 이 화면은 **무엇을 읽는지**만 안다.
*/
type Load = { kind: 'loading' } | OpsLoad<[StaffTask[], AssignableMember[]]>;

/**
 * 담당자 선택칸의 *"시스템이 고르게 하기"* 값.
 *
 * 🔒 인증 주체 id 는 이런 모양일 수 없으므로 실제 담당자와 **섞이지 않는다.** 빈 문자열을
 *    재활용하면 *"안 골랐다"* 와 구별이 사라진다.
 */
const AUTO = '__auto__';

export function StaffTaskBoard({ storeId }: { storeId: string }) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [title, setTitle] = useState('');
  const [assigneeId, setAssigneeId] = useState('');
  // 🔒 **오늘로 시작한다.** 대부분의 지시는 오늘 것이고, 비워 두면 점주는 마감이 왜
  //    필요한지 모른 채 빈 칸을 만난다. `seoulToday()` 는 영업일의 단일 출처다 —
  //    브라우저 시간대로 계산하면 KST 00~09 시에 하루가 밀린다.
  const [dueDate, setDueDate] = useState(() => seoulToday());
  // 🔵 PLAN_57 Phase 5 — 자동배정. `AUTO` 는 담당자 id 가 될 수 없는 값이라 섞이지 않는다.
  const [dueTime, setDueTime] = useState<string>(AUTO_ASSIGN_DUE_TIMES[2]);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const scope = `storeId=${encodeURIComponent(storeId)}`;

  /**
   * 지금 입력으로 보낼 수 있는 payload — 없으면 `null` (버튼이 잠긴다).
   *
   * 🥇 버튼의 `disabled` 와 실제로 보내는 값이 **같은 함수**에서 나온다. 둘을 따로 적으면
   *    한쪽만 고치는 날 *"눌리는데 아무 일도 안 일어나는"* 버튼이 된다
   *    ([[upsert-tests-half-the-code]]).
   */
  const readyBody = (who: string) =>
    who === AUTO
      ? staffTaskAutoAssignBody({ storeId, title, dueDate, dueTime })
      : staffTaskBody({ storeId, assigneeId: who, title, dueDate });

  const reload = useCallback(async (signal?: AbortSignal) => {
    setLoad({ kind: 'loading' });
    const [tasks, members] = await Promise.all([
      loadSurface(`/api/staff-tasks?${scope}`, parseTaskList, signal),
      loadSurface(`/api/assignable-members?${scope}`, parseAssignableMembers, signal),
    ]);
    // 🔒 `null` = 중단. 화면을 떠난 요청을 오류로 그리지 않는다.
    if (!tasks || !members) return;
    setLoad(combineLoads(tasks, members));
  }, [scope]);

  useEffect(() => {
    void reload();
  }, [reload]);

  /**
   * 자동배정 — **거절이 실패가 아니다** (PLAN_57 Phase 5).
   *
   * 🔒 상류는 정책이 없거나 근무자가 없으면 `200 {status:"refused"}` 를 돌려준다. 그것을
   *    `write` 에 태우면 *"저장했다"* 로 읽혀 **아무 일도 안 일어났는데 폼이 비워진다.**
   *    그래서 이 경로만 따로 읽는다.
   */
  async function autoAssign(body: unknown) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const response = await fetch('/api/staff-tasks/auto-assign', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(body),
      });
      const payload: unknown = await response.json().catch(() => null);
      if (!response.ok) {
        setError(
          typeof payload === 'object' && payload !== null && 'message' in payload
            ? String((payload as { message: unknown }).message)
            : '업무를 저장하지 못했습니다.',
        );
        return false;
      }
      const result = (payload ?? {}) as { status?: unknown; refusal?: unknown };
      if (result.status !== 'assigned') {
        // ⚠️ 폼을 **비우지 않는다.** 다시 시도할 것이 남아 있다(담당을 직접 고르기).
        setNotice(autoAssignRefusalCopy(result.refusal));
        return false;
      }
      await reload();
      return true;
    } catch {
      setError('업무를 저장하지 못했습니다. 연결을 확인해 주세요.');
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function write(url: string, body: unknown, method: 'POST' | 'PATCH') {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const response = await fetch(url, {
        method,
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (!response.ok) {
        const payload = await response.json().catch(() => null);
        const message =
          typeof payload === 'object' && payload !== null && 'message' in payload
            ? String((payload as { message: unknown }).message)
            : '업무를 저장하지 못했습니다.';
        setError(message);
        return false;
      }
      await reload();
      return true;
    } catch {
      setError('업무를 저장하지 못했습니다. 연결을 확인해 주세요.');
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (load.kind !== 'ok') {
    /* 🔴 종전에는 여기서 **문장 하나만** 돌려줘서 화면이 통째로 사라졌다(리뷰 B-12:
       본문 43자 · 조작 요소 0개 — 레일로만 나갈 수 있었다).
       🔒 실패한 것은 목록뿐이므로 **제목은 남긴다.** 사용자가 지금 어느 화면에 있는지
          알아야 다음 걸음을 고른다. */
    return (
      <section className="staff-card" aria-labelledby="staff-task-heading">
        <h2 className="staff-card-title" id="staff-task-heading">
          업무 지시
        </h2>
        <SurfaceState
          load={load}
          busyLabel="업무를 불러오는 중입니다."
          onRetry={() => void reload()}
        />
      </section>
    );
  }
  const [tasks, members] = load.data;

  return (
    <section className="staff-card" aria-labelledby="staff-task-heading">
      <h2 className="staff-card-title" id="staff-task-heading">
        업무 지시
      </h2>
      <p className="reg-hint" role="status">
        {remainingTaskLabel(tasks)}
      </p>
      {/* 🔒 거절은 오류가 **아니다.** 붉은 경고로 그리면 점주는 고장이라고 읽는다. */}
      {notice ? (
        <p className="reg-hint" role="status">
          {notice}
        </p>
      ) : null}

      {members.length === 0 ? (
        /* 🔒 "지시할 사람이 없다" 와 "못 불러왔다" 는 다르다. 여기는 전자이고, 원인이
              하나뿐이라(아직 아무도 합류하지 않았다) 다음 걸음까지 적는다. */
        <p className="reg-hint">
          아직 이 매장에 업무를 받을 사람이 없습니다. 구성원을 먼저 초대해 주세요.{' '}
          {/* 🔴 다음 행동을 말은 했는데 **길이 없었다** (리뷰 A-24). */}
          <Link className="button secondary" href="/settings/members">
            구성원 초대하기
          </Link>
        </p>
      ) : (
        <div className="support-form">
          <label htmlFor="staff-task-title">무엇을 할지</label>
          <input
            id="staff-task-title"
            maxLength={500}
            onChange={(event) => setTitle(event.target.value)}
            placeholder="예: 냉장고 온도 확인 후 사진 남기기"
            type="text"
            value={title}
          />
          <label htmlFor="staff-task-assignee">누구에게</label>
          <select
            id="staff-task-assignee"
            onChange={(event) => setAssigneeId(event.target.value)}
            value={assigneeId}
          >
            <option value="">받을 사람을 고르세요</option>
            {/* 🔵 PLAN_57 Phase 5 — 근무 중인 사람 중에서 시스템이 고른다. */}
            <option value={AUTO}>시스템이 고르게 하기</option>
            {members.map((member) => (
              <option key={member.assigneeId} value={member.assigneeId}>
                {memberLabel(member)}
              </option>
            ))}
          </select>
          {assigneeId === AUTO ? (
            <>
              {/* 🔴 **자동배정은 마감 *시각* 이 필요하다.** 담당을 직접 고를 때는 "그날까지"
                  로 충분하지만(23:59), 자동배정은 *"그 시각에 근무 중인 사람"* 을 고르므로
                  23:59 로 잡으면 **언제나 근무자 없음으로 거절**한다. */}
              <label htmlFor="staff-task-due-time">언제까지 (시각)</label>
              <select
                id="staff-task-due-time"
                onChange={(event) => setDueTime(event.target.value)}
                value={dueTime}
              >
                {AUTO_ASSIGN_DUE_TIMES.map((time) => (
                  <option key={time} value={time}>
                    {time}
                  </option>
                ))}
              </select>
              <p className="reg-hint">
                그 시각에 근무 중인 사람 중에서 가장 늦게까지 남는 분에게 배정합니다.
              </p>
            </>
          ) : null}
          {/* 🔴 **이 칸이 없으면 지시가 직원 화면에 뜨지 않는다** (실측 2026-08-24).
              상류는 마감일로 하루치를 거르는데 마감이 비어 있으면 그 비교가 NULL 이라
              한 번도 참이 되지 않는다. 그런데 점주 목록에는 멀쩡히 보이므로, 이 화면만
              보면 지시가 전달된 것처럼 읽힌다. `staffTaskBody` 주석에 상세가 있다. */}
          <label htmlFor="staff-task-due">언제까지</label>
          <input
            id="staff-task-due"
            onChange={(event) => setDueDate(event.target.value)}
            type="date"
            value={dueDate}
          />
          <div className="actions">
            <button
              className="button"
              disabled={busy || readyBody(assigneeId) === null}
              onClick={async () => {
                // 🔒 payload 를 손으로 짜지 않는다 — 그렇게 해서 `dueAt` 이 빠졌다.
                const body = readyBody(assigneeId);
                if (!body) return;
                const sent =
                  assigneeId === AUTO
                    ? await autoAssign(body)
                    : await write('/api/staff-tasks', body, 'POST');
                if (sent) setTitle('');
              }}
              type="button"
            >
              {assigneeId === AUTO ? '담당을 골라 지시하기' : '업무 지시하기'}
            </button>
          </div>
        </div>
      )}

      {tasks.length === 0 ? (
        <p className="reg-hint">아직 지시한 업무가 없습니다.</p>
      ) : (
        <ul className="gate-list">
          {tasks.map((task) => {
            const advance = nextStatus(task.status);
            const completion =
              task.status === 'done'
                ? completionNote({
                    completedBy: task.completedBy,
                    completedAt: task.completedAt,
                    assigneeId: task.assigneeId,
                  })
                : null;
            const assignee = members.find(
              (member) => member.assigneeId === task.assigneeId,
            );
            return (
              <li className="gate-row" data-unlocked={task.status === 'done'} key={task.id}>
                <div className="support-thread">
                  <strong>{task.title}</strong>
                  <span>
                    {/* ⚠️ 배정된 사람이 그 뒤 나갔으면 목록에 없다. 그때 인증 id 를 그대로
                        띄우지 않는다 — 사용자는 그것이 누구인지 알 수 없다. */}
                    {assignee ? memberLabel(assignee) : '나간 구성원'} ·{' '}
                    {taskStatusLabel(task.status)}
                    {/* 🔒 요청과 수행을 구별한다. 직원이 직접 표시했는지 점주가 대신 표시했는지. */}
                    {completion ? ` · ${completion}` : ''}
                  </span>
                </div>
                {advance ? (
                  <button
                    className="button secondary"
                    disabled={busy}
                    onClick={() =>
                      write(`/api/staff-tasks/${task.id}`, { status: advance }, 'PATCH')
                    }
                    type="button"
                  >
                    {/* 🔒 조사를 붙이지 않는다. "진행 중" 은 `으로`, "완료" 는 `로` 라
                        한 문장 틀에 담으면 둘 중 하나가 반드시 틀린다 — 회피형 `(으)로`
                        는 둘 다 안 틀리지만 둘 다 어색하다. 명사로 끝낸다. */}
                    {taskStatusLabel(advance)} 표시
                  </button>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}

      {error ? <p className="shell-warn" role="alert">{error}</p> : null}
    </section>
  );
}
