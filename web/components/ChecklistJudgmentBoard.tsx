import type { ChecklistBoardView } from '@/lib/ops-deep';

/**
 * 체크리스트 예외·판정 현황 (PLAN_49 M4 · 데모 `W-CHK` · `41` §3 F02).
 *
 * 🔒 **자동 처리를 숨기지 않는다**(데모 states: "자동 처리 결과를 숨기지 않고 로그로 노출").
 *    미완료 업무가 자동 배정되는 것은 L4 자동화이고, 점주가 그 사실을 모른 채 결과만
 *    보면 자기가 시킨 적 없는 배정을 자기 결정으로 오해한다.
 *
 * 🔒 **판독이 모호한 항목을 통과로 접지 않는다.** `INVALID` 는 "판정할 수 없음"이지
 *    "괜찮음"이 아니다 — 재확인으로 올린다.
 *
 * 🔒 **여기서 직원에게 메시지를 보내지 않는다**(데모 states). 직원 외부 메시지는 승인
 *    경계다.
 */

const KIND_LABEL: Record<string, string> = {
  staff_task_missing: '기한 지난 업무',
  manual_check_incomplete: '확인이 필요한 체크',
  attendance_late: '지각 기록',
  attendance_early_leave: '조퇴 기록',
  attendance_record_missing: '출퇴근 기록 누락',
  attendance_confirmed_absence: '확인된 결근',
  attendance_sick_leave: '병가',
  attendance_unscheduled: '예정 외 근무 기록',
};

function kindLabel(kind: string): string {
  // 🔒 모르는 kind 를 버리지 않는다 — 버리면 예외 건수가 조용히 줄어든다.
  return KIND_LABEL[kind] ?? '확인 필요';
}

export function ChecklistJudgmentBoard({ board }: { board: ChecklistBoardView }) {
  const counted = new Map<string, number>();
  for (const kind of board.exceptionKinds) {
    counted.set(kind, (counted.get(kind) ?? 0) + 1);
  }
  const autoAssigned = board.tasks.filter((task) => task.overdue);

  return (
    <div className="chk-board">
      <p className="ops-boundary">
        🔒 예외 판정과 면제는 점주가 승인해야 반영됩니다. 직원에게 나가는 메시지는 이
        화면에서 발송하지 않습니다.
      </p>

      <dl className="sched-summary">
        <div>
          <dt>영업일</dt>
          <dd>{board.businessDate}</dd>
        </div>
        <div>
          <dt>완료한 업무</dt>
          <dd>{board.completedTasks}</dd>
        </div>
        <div>
          <dt>정시 출퇴근</dt>
          <dd>{board.onTimeAttendance}</dd>
        </div>
      </dl>

      <section aria-labelledby="chk-exceptions">
        <h3 id="chk-exceptions">확인이 필요한 것</h3>
        {counted.size === 0 ? (
          <p className="reg-hint">확인이 필요한 항목이 없습니다.</p>
        ) : (
          <ul className="chk-exceptions">
            {[...counted].map(([kind, count]) => (
              <li key={kind}>
                <b>{kindLabel(kind)}</b>
                <span className="state-badge state-badge--wait">{count}건</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="chk-judgments">
        <h3 id="chk-judgments">체크 판정</h3>
        {board.checks.length === 0 ? (
          <p className="reg-hint">제출된 체크가 없습니다.</p>
        ) : (
          <ul className="chk-judgments">
            {board.checks.map((check) => (
              <li key={check.id} data-status={check.status}>
                <b>{check.manualId ?? '항목 미상'}</b>
                <span className="state-badge state-badge--sys">{check.judgment}</span>
              </li>
            ))}
          </ul>
        )}
        {/* 🔒 재확인이 왜 통과가 아닌지 화면이 말한다. */}
        <p className="reg-hint">
          사진 판독이 모호한 항목은 자동으로 통과시키지 않고 재확인으로 올립니다.
        </p>
      </section>

      <section aria-labelledby="chk-auto">
        <h3 id="chk-auto">자동 처리된 것</h3>
        {autoAssigned.length === 0 ? (
          <p className="reg-hint">자동으로 처리된 항목이 없습니다.</p>
        ) : (
          <ul className="chk-auto">
            {autoAssigned.map((task) => (
              <li key={task.id}>
                <b>{task.title}</b>
                <span className="reg-hint">
                  기한 초과 · 담당 {task.assigneeId ?? '미지정'} · 상태 {task.status}
                </span>
              </li>
            ))}
          </ul>
        )}
        <p className="reg-hint">
          자동으로 처리된 것도 그대로 보여줍니다 — 숨기면 점주가 결정하지 않은 일이 결정한
          일처럼 보입니다.
        </p>
      </section>
    </div>
  );
}
