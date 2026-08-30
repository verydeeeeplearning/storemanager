import { dayLabel, buildScheduleMatrix, weekStrip } from '@/lib/schedule-matrix';
import { seoulToday, type OpsLoad, type ScheduleBoardView } from '@/lib/ops-deep';

/**
 * 허브 근무표 카드의 **이번 주 7칸** (PLAN_56 Phase 7 항목 7.8).
 *
 * 🔴 카드가 숫자 넷만 말하던 동안, 점주는 *"어느 날이 비었나"* 에 답을 얻으려면
 *    심화 화면을 열어야 했다. 그 질문이 이 영역에서 가장 자주 나오는 질문이다.
 *
 * 🔒 **지어내지 않는다.** 같은 응답(`/v1/schedules`)에서 초안의 배정과 공석을 접어
 *    만든다 — 허브가 따로 세면 두 화면이 다른 말을 하게 된다.
 * 🔒 **못 불러왔으면 그리지 않는다.** 0명짜리 7칸은 *"이번 주에 아무도 안 나온다"* 로
 *    읽히는데, 그것은 자료가 없다는 사실과 정반대의 주장이다. 실패 안내는 바로 위
 *    `OpsAreaStats` 가 이미 하고 있으므로 여기서는 조용히 빠진다.
 */
export function OpsWeekStrip({ load }: { load: OpsLoad<ScheduleBoardView> }) {
  if (load.kind !== 'ok') return null;

  // 🔒 **이번 주**를 서울 기준으로 짚는다. UTC 로 계산하면 KST 00~09시에 지난 주가
  //    잡히고, 낮에 확인하면 영원히 정상으로 보인다.
  const today = seoulToday();
  const at = new Date(`${today}T00:00:00Z`);
  at.setUTCDate(at.getUTCDate() - ((at.getUTCDay() + 6) % 7));
  const weekStart = at.toISOString().slice(0, 10);

  // ⚠️ 초안이 여러 개면 **첫 번째**가 아니라 전부를 접는다 — 매장이 둘 이상의 주기를
  //    동시에 검토할 수 있고, 이번 주에 해당하는 배정은 그중 어디에나 있을 수 있다.
  const assignments = load.data.drafts.flatMap((draft) => draft.assignments);
  const vacancies = load.data.drafts.flatMap((draft) => draft.uncovered);
  const cells = weekStrip(buildScheduleMatrix(assignments, vacancies), weekStart);

  return (
    <ul className="week-strip" aria-label="이번 주 근무 인원">
      {cells.map((cell) => (
        <li key={cell.date} className={`week-cell week-cell--${cell.state}`}>
          <span className="week-dow">{dayLabel(cell.date)}</span>
          {/* 🔒 0 을 대시로 감추지 않는다 — 사람이 없는 날은 그 자체가 정보다. */}
          <b>{cell.staffCount}</b>
          {cell.state === 'vacant' && <small className="heat-tag heat-tag--warn">공석</small>}
        </li>
      ))}
    </ul>
  );
}
