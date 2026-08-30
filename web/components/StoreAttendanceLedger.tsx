'use client';

import { useCallback, useEffect, useState } from 'react';

import {
  attendanceStatusLabel,
  parseAttendanceList,
  summarizeAttendance,
  type AttendanceRow,
  type StaffAttendanceSummary,
} from '@/lib/attendance-history';
import { DataTable } from '@/components/ui/primitives';
import { memberLabel, parseAssignableMembers, type AssignableMember } from '@/lib/staff-tasks';

/**
 * 점주가 보는 **매장 근태** (PLAN_54 C6 Phase 2 · PLAN_35 잔여 "실 read model web 표면").
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * `GET /v1/attendance` 는 호출자가 **직원일 때만** 본인으로 좁힌다(`list_attendance`).
 * 점주가 부르면 매장 전원의 한 달이 그대로 온다. BFF 라우트도 이미 있었고 —
 * `staffId` 를 일부러 전달하지 않아 점주 재사용까지 대비돼 있었다 — 그런데 **그것을
 * 부르는 점주 화면이 0건**이었다. `/ops/attendance` 에는 정정 검토만 있었다.
 *
 * 🔒 게다가 정정 검토(`/v1/attendance/exceptions`)는 **`F04_ATTENDANCE_CORRECTIONS`
 *    플래그 뒤**다. 플래그가 닫힌 매장에서 점주가 이 화면을 열면 근태에 대해 아무것도
 *    볼 수 없었다. 이 목록은 그 플래그 밖이라 항상 열린다.
 *
 * ## 🔒 이름은 좁은 문에서만 받는다
 *
 * 근태 행의 주인은 **인증 주체 id** 다. 명부(`/api/members`)는 그 값을 **일부러 싣지
 * 않는다**(C4 Phase 6 privacy 단언). 그래서 이름은 C5 Phase 6 이 연 `/api/assignable-members`
 * 에서 받는다 — 같은 매장의 활성 구성원을 `assigneeId`(= actor id)와 함께 주는 유일한 문이다.
 *
 * ⚠️ 그 문이 주는 집합은 "업무를 받을 수 있는 역할" 이라 이론상 근태 주인과 어긋날 수
 *    있다. 어긋나면 **원문 id 를 그대로 보여 준다** — 조용히 감추지 않는다.
 */

type Load =
  | { kind: 'loading' }
  | { kind: 'failed' }
  | { kind: 'forbidden' }
  | { kind: 'ok'; summary: readonly StaffAttendanceSummary[]; members: AssignableMember[] };

async function readList<T>(url: string, parse: (payload: unknown) => T | null) {
  const response = await fetch(url, { cache: 'no-store' });
  if (response.status === 403) return 'forbidden' as const;
  if (!response.ok) return null;
  return parse(await response.json().catch(() => null));
}

function rowLine(row: AttendanceRow): string {
  const parts = [row.workDate, attendanceStatusLabel(row.status)];
  if (row.lateMinutes > 0) parts.push(`${row.lateMinutes}분 늦음`);
  if (row.earlyMinutes > 0) parts.push(`${row.earlyMinutes}분 일찍 나감`);
  if (row.earlyLeaveReason) parts.push(row.earlyLeaveReason);
  return parts.join(' · ');
}

/**
 * 🔒 확인이 필요한 건수를 **앞에** 놓는다. "20건 기록" 이 먼저 오면 점주는 그 숫자를
 *    읽고 넘어가는데, 정작 행동이 필요한 것은 그 안의 2건이다.
 */
function summaryLine(item: StaffAttendanceSummary): string {
  const parts = [
    item.attention > 0 ? `확인 필요 ${item.attention}건` : '확인할 것 없음',
    `기록 ${item.total}건`,
  ];
  if (item.lateMinutes > 0) parts.push(`지각 누계 ${item.lateMinutes}분`);
  return parts.join(' · ');
}

export function StoreAttendanceLedger({ storeId, month }: { storeId: string; month: string }) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [open, setOpen] = useState<string | null>(null);

  const scope = `storeId=${encodeURIComponent(storeId)}`;

  const reload = useCallback(async () => {
    let rows: Awaited<ReturnType<typeof readList<AttendanceRow[]>>>;
    let members: Awaited<ReturnType<typeof readList<AssignableMember[]>>>;
    try {
      [rows, members] = await Promise.all([
        readList(`/api/attendance?${scope}&month=${encodeURIComponent(month)}`, parseAttendanceList),
        readList(`/api/assignable-members?${scope}`, parseAssignableMembers),
      ]);
    } catch {
      return setLoad({ kind: 'failed' });
    }
    if (rows === 'forbidden') return setLoad({ kind: 'forbidden' });
    // 🔒 못 읽은 것을 "근태 기록이 없다" 로 그리지 않는다 — 점주가 할 행동이 정반대다.
    if (rows === null) return setLoad({ kind: 'failed' });
    // ⚠️ 이름은 **없어도 목록은 뜬다.** 이름을 못 받았다고 근태를 감추면, 부수적인 문
    //    하나가 주된 정보를 통째로 가린다.
    setLoad({
      kind: 'ok',
      summary: summarizeAttendance(rows),
      members: members === null || members === 'forbidden' ? [] : members,
    });
  }, [scope, month]);

  useEffect(() => {
    void reload();
  }, [reload]);

  if (load.kind === 'loading') {
    return (
      <p className="surface-state--busy" role="status" aria-busy="true">
        이번 달 근태를 불러오는 중입니다.
      </p>
    );
  }
  if (load.kind === 'forbidden') {
    return <p className="shell-warn">이 매장의 근태를 볼 권한이 없습니다.</p>;
  }
  if (load.kind === 'failed') {
    return (
      <p className="shell-warn">
        근태를 불러오지 못했습니다. 기록이 없는 것이 아니라 확인하지 못한 것입니다.
      </p>
    );
  }

  const attention = load.summary.reduce((sum, item) => sum + item.attention, 0);

  return (
    <section className="staff-card" aria-labelledby="store-attendance-heading">
      <h2 className="staff-card-title" id="store-attendance-heading">
        이번 달 근태
      </h2>
      <p className="reg-hint" role="status">
        {load.summary.length === 0
          ? `${month} 에 기록된 근태가 없습니다.`
          : `${load.summary.length}명 · 확인이 필요한 기록 ${attention}건`}
      </p>

      {/*
        🔴 **셋을 한 문장으로 이어 붙이고 있었다** (PLAN_55 Phase C3 · 실측 2026-08-25).
           `확인 필요 2건 · 기록 20건 · 지각 누계 34분` 이 카드 한 줄이었고, 직원 8명이면
           그 문장이 8줄이다 — 근태는 **숫자를 세로로 비교하는 화면**인데 비교가 안 됐다.

        🔒 **일괄 처리 바를 달지 않는다.** 이 화면의 상위 페이지가
           *"결근 확정은 급여에 영향을 준다 — 일괄 처리로 섞지 않는다"* 를 못박고 있다.
           표는 대량 비교를 위한 것이지 대량 결정을 위한 것이 아니다.
      */}
      {load.summary.length === 0 ? null : (
        <DataTable
          caption="직원별 이번 달 근태"
          columns={[
            { key: 'who', header: '직원' },
            { key: 'total', header: '기록', align: 'right', numeric: true, width: '92px' },
            { key: 'attention', header: '확인 필요', align: 'right', numeric: true, width: '108px' },
            { key: 'late', header: '지각 누계', align: 'right', numeric: true, width: '108px' },
            // 🔒 이 열을 `기록` 이라 부르면 왼쪽 건수 열과 이름이 같아진다 —
            //    사람도 스크린리더도 둘을 구별하지 못한다.
            { key: 'act', header: '상세', align: 'right', width: '116px' },
          ]}
          rows={load.summary.map((item) => {
            const member = load.members.find((each) => each.assigneeId === item.staffId);
            const opened = open === item.staffId;
            return {
              id: item.staffId,
              // 🔒 확인할 것이 남은 행은 "열림"으로 표시하지 않는다 — 목록을 훑는 눈이
              //    먼저 속는다.
              locked: item.attention > 0,
              cells: {
                // ⚠️ 이름을 못 받으면 인증 id 를 그대로 쓴다. 사람이 읽기 어렵지만,
                //    임의의 대체 문구를 넣으면 두 사람이 같은 이름으로 보인다.
                who: <b>{member ? memberLabel(member) : item.staffId}</b>,
                total: `${item.total}건`,
                // 🔒 0 은 `—` 로 떨어뜨린다(`orDash`). `0건` 이라고 쓰면 "쟀는데 없음"과
                //    "확인이 필요 없음"이 같은 모양이 된다.
                attention: item.attention > 0 ? `${item.attention}건` : null,
                late: item.lateMinutes > 0 ? `${item.lateMinutes}분` : null,
                act: (
                  <button
                    className="button secondary"
                    onClick={() => setOpen(opened ? null : item.staffId)}
                    type="button"
                  >
                    {opened ? '접기' : '보기'}
                  </button>
                ),
              },
            };
          })}
        />
      )}

      {open === null ? null : (
        <DataTable
          caption="근무일별 기록"
          columns={[
            { key: 'date', header: '근무일', width: '128px' },
            { key: 'state', header: '상태' },
            { key: 'late', header: '지각', align: 'right', numeric: true, width: '92px' },
            { key: 'early', header: '조퇴', align: 'right', numeric: true, width: '92px' },
            { key: 'reason', header: '사유' },
          ]}
          rows={(load.summary.find((item) => item.staffId === open)?.rows ?? []).map((row) => ({
            id: row.id,
            locked: row.status !== 'on_time',
            cells: {
              date: row.workDate,
              state: attendanceStatusLabel(row.status),
              late: row.lateMinutes > 0 ? `${row.lateMinutes}분` : null,
              early: row.earlyMinutes > 0 ? `${row.earlyMinutes}분` : null,
              reason: row.earlyLeaveReason,
            },
          }))}
        />
      )}

      {/* 🔒 정정은 **직원이** 신청한다. 점주가 원본을 고치는 문을 여기 두지 않는다 —
          원본 불변이 이 기능의 전제다(`F04` 정정 체인). 종전에는 이 문장을 행마다
          되풀이했는데, 20행이면 같은 문장이 20번 나와 아무도 읽지 않게 된다. */}
      {open === null ? null : (
        <p className="reg-hint">
          원본 기록입니다 · 고치려면 직원의 정정 요청이 필요합니다
        </p>
      )}
    </section>
  );
}
