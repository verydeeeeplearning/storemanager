'use client';

import { useCallback, useEffect, useState } from 'react';

import {
  memberLabel,
  nextStatus,
  parseAssignableMembers,
  parseTaskList,
  remainingTaskLabel,
  taskStatusLabel,
  type AssignableMember,
  type StaffTask,
} from '@/lib/staff-tasks';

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

type Load =
  | { kind: 'loading' }
  | { kind: 'failed' }
  | { kind: 'forbidden' }
  | { kind: 'ok'; tasks: StaffTask[]; members: AssignableMember[] };

async function readList<T>(url: string, parse: (payload: unknown) => T | null) {
  const response = await fetch(url, { cache: 'no-store' });
  // 🔒 권한 없음은 장애가 아니다 — 다시 눌러도 달라지지 않는다.
  if (response.status === 403) return 'forbidden' as const;
  if (!response.ok) return null;
  return parse(await response.json().catch(() => null));
}

export function StaffTaskBoard({ storeId }: { storeId: string }) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [title, setTitle] = useState('');
  const [assigneeId, setAssigneeId] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const scope = `storeId=${encodeURIComponent(storeId)}`;

  const reload = useCallback(async () => {
    // 🔴 `try` 가 없으면 연결이 끊겼을 때 이 promise 가 그냥 reject 되고, 화면은
    //    **영원히 "불러오는 중"** 에 머문다. 실패 문구를 정성껏 써 놓고 그 자리에
    //    도달하지 못하는 모양이다 — 로딩은 오류로 안 보이므로 아무도 신고하지 않는다.
    let tasks: Awaited<ReturnType<typeof readList<StaffTask[]>>>;
    let members: Awaited<ReturnType<typeof readList<AssignableMember[]>>>;
    try {
      [tasks, members] = await Promise.all([
        readList(`/api/staff-tasks?${scope}`, parseTaskList),
        readList(`/api/assignable-members?${scope}`, parseAssignableMembers),
      ]);
    } catch {
      return setLoad({ kind: 'failed' });
    }
    if (tasks === 'forbidden' || members === 'forbidden') {
      return setLoad({ kind: 'forbidden' });
    }
    // 🔒 못 불러온 것을 "업무가 없다" 로 그리지 않는다 — 정반대 결론을 부른다.
    if (tasks === null || members === null) return setLoad({ kind: 'failed' });
    setLoad({ kind: 'ok', tasks, members });
    setAssigneeId((current) =>
      members.some((member) => member.assigneeId === current) ? current : '',
    );
  }, [scope]);

  useEffect(() => {
    void reload();
  }, [reload]);

  async function write(url: string, body: unknown, method: 'POST' | 'PATCH') {
    setBusy(true);
    setError(null);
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

  if (load.kind === 'loading') {
    return (
      <p className="reg-hint" role="status">
        업무를 불러오는 중입니다.
      </p>
    );
  }
  if (load.kind === 'forbidden') {
    return <p className="shell-warn">이 매장의 업무를 볼 권한이 없습니다.</p>;
  }
  if (load.kind === 'failed') {
    return (
      <p className="shell-warn">
        업무를 불러오지 못했습니다. 업무가 없는 것이 아니라 확인하지 못한 것입니다.
      </p>
    );
  }

  return (
    <section className="staff-card" aria-labelledby="staff-task-heading">
      <h2 className="staff-card-title" id="staff-task-heading">
        업무 지시
      </h2>
      <p className="reg-hint" role="status">
        {remainingTaskLabel(load.tasks)}
      </p>

      {load.members.length === 0 ? (
        /* 🔒 "지시할 사람이 없다" 와 "못 불러왔다" 는 다르다. 여기는 전자이고, 원인이
              하나뿐이라(아직 아무도 합류하지 않았다) 다음 걸음까지 적는다. */
        <p className="reg-hint">
          아직 이 매장에 업무를 받을 사람이 없습니다. 구성원을 먼저 초대해 주세요.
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
            {load.members.map((member) => (
              <option key={member.assigneeId} value={member.assigneeId}>
                {memberLabel(member)}
              </option>
            ))}
          </select>
          <div className="actions">
            <button
              className="button"
              disabled={busy || title.trim().length === 0 || assigneeId === ''}
              onClick={async () => {
                const sent = await write(
                  '/api/staff-tasks',
                  { storeId, assigneeId, title: title.trim() },
                  'POST',
                );
                if (sent) setTitle('');
              }}
              type="button"
            >
              업무 지시하기
            </button>
          </div>
        </div>
      )}

      {load.tasks.length === 0 ? (
        <p className="reg-hint">아직 지시한 업무가 없습니다.</p>
      ) : (
        <ul className="gate-list">
          {load.tasks.map((task) => {
            const advance = nextStatus(task.status);
            const assignee = load.members.find(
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

      {error ? <p className="shell-warn">{error}</p> : null}
    </section>
  );
}
