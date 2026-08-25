/**
 * 운영 허브의 **실 지표** (PLAN_56 Phase 7 · 피드백 P5).
 *
 * ## 🔴 허브가 말할 수 있는 것이 "N건" 하나였다
 *
 * `/ops` 는 영역마다 브리핑 항목 수만 셌다. 그런데 그 아래 심화 화면들은 이미 **훨씬 더
 * 많은 것**을 읽고 있다 — 체크리스트 이행률, 법정 제약 위반, 공석, 정정 대기, 급여 영향.
 * 허브가 그것을 말하지 않으면 점주는 세 화면을 다 열어 봐야 오늘 상태를 안다.
 *
 * ## 🔒 새 사실을 만들지 않는다
 *
 * 여기 있는 것은 **이미 파싱된 뷰의 재배열과 나눗셈 한 번**뿐이다. 서버가 센 것을 다시
 * 세지 않는다 — 두 곳에서 세면 언젠가 어긋나고, 어긋난 쪽이 맞는지 알 방법이 없다.
 *
 * ## 🔒 한 영역이 죽어도 나머지는 산다
 *
 * 영역마다 자기 `OpsLoad` 를 받는다. 셋을 한 덩어리로 묶으면 근태 상류가 403 일 때
 * 체크리스트 이행률까지 사라지고, 그 빈 화면은 **오류가 아니라 정상처럼 보인다.**
 */

import type { FailureKind } from '@/lib/error-surface';
import type { Plan40Flag } from '@/lib/feature-flags';
import type { AttendanceExceptionsView } from '@/lib/labor-correction-types';
import type { ChecklistBoardView, OpsLoad, ScheduleBoardView } from '@/lib/ops-deep';

export type OpsMetricTone = 'default' | 'urgent' | 'up' | 'down';

export type OpsMetric = {
  readonly key: string;
  readonly label: string;
  readonly value: string;
  /** **왜 이 숫자가 중요한지**. 🔒 없으면 `undefined` — 빈 문자열을 넣지 않는다. */
  readonly detail?: string;
  readonly tone?: OpsMetricTone;
};

/**
 * 영역 하나의 지표. `OpsLoad` 의 3상태를 그대로 물려받는다.
 *
 * 🔒 *"못 불러왔다"* 와 *"아직 안 열렸다"* 를 하나로 접지 않는다 — 준비 중인 기능이
 *    장애로 보이면 점주는 열리지 않을 새로고침을 반복한다.
 */
export type OpsAreaMetrics =
  | { kind: 'ok'; metrics: readonly OpsMetric[] }
  | { kind: 'gated'; flag: Plan40Flag | null }
  | { kind: 'unavailable'; reason: FailureKind };

/**
 * 이행률.
 *
 * 🔴 **분모가 0이면 `null` 이다 — 100% 가 아니다.** 오늘 업무가 하나도 없는 매장에
 *    *"이행률 100%"* 를 그리면 *"다 했다"* 로 읽히는데, 실은 **잰 것이 없다.**
 *    그 거짓은 위로 올라가 브리핑까지 조용하게 만든다.
 */
export function completionRatio(completed: number, total: number): number | null {
  if (!Number.isFinite(completed) || !Number.isFinite(total)) return null;
  if (total <= 0) return null;
  return Math.min(1, Math.max(0, completed / total));
}

/** 비율 → 화면 문구. 🔒 `null` 은 `—` 가 아니라 **왜 없는지**를 말한다. */
export function ratioLabel(ratio: number | null): string {
  return ratio === null ? '아직 없음' : `${Math.round(ratio * 100)}%`;
}

function ok(metrics: readonly OpsMetric[]): OpsAreaMetrics {
  return { kind: 'ok', metrics };
}

/**
 * 상류가 못 열렸으면 지표도 없다 — 상태를 **그대로** 물려준다(지어내지 않는다).
 *
 * ⚠️ 인자가 **`ok` 를 제외한 갈래**만 받는다. `OpsLoad<T>` 를 통째로 받으면
 *    호출처에서 `load.data` 가 좌혀지지 않아, 런타임은 올바른데 타입만 깨진다.
 */
function passThrough(
  load: Exclude<OpsLoad<unknown>, { kind: 'ok' }>,
): Exclude<OpsAreaMetrics, { kind: 'ok' }> {
  return load.kind === 'gated'
    ? { kind: 'gated', flag: load.flag }
    : { kind: 'unavailable', reason: load.reason };
}

/**
 * F02 체크리스트 — 오늘 얼마나 했나 · 무엇이 걸렸나.
 *
 * ⚠️ `exceptionKinds` 는 **서버가 센 것**이다. 여기서 체크를 다시 훑어 세지 않는다.
 */
export function checklistMetrics(load: OpsLoad<ChecklistBoardView>): OpsAreaMetrics {
  if (load.kind !== 'ok') return passThrough(load);
  const board = load.data;

  const ratio = completionRatio(board.completedTasks, board.tasks.length);
  const overdue = board.tasks.filter((task) => task.overdue).length;
  return ok([
    {
      key: 'completion',
      label: '오늘 이행률',
      value: ratioLabel(ratio),
      detail:
        board.tasks.length === 0
          ? '오늘 배정된 업무가 없습니다'
          : `${board.completedTasks}/${board.tasks.length}건 완료`,
      // 🔒 잰 것이 없으면 좋다고도 나쁘다고도 하지 않는다.
      tone: ratio === null ? 'default' : ratio >= 0.8 ? 'up' : 'down',
    },
    {
      key: 'overdue',
      label: '기한 지남',
      value: `${overdue}건`,
      detail: overdue === 0 ? undefined : '기한이 지난 업무입니다',
      tone: overdue === 0 ? 'default' : 'urgent',
    },
    {
      key: 'exceptions',
      label: '예외 판정',
      value: `${board.exceptionKinds.length}종`,
      detail: board.exceptionKinds.length === 0 ? undefined : '점주 승인이 필요합니다',
      tone: board.exceptionKinds.length === 0 ? 'default' : 'down',
    },
  ]);
}

/**
 * F03 근무표 — 확정을 막는 것이 무엇인가.
 *
 * 🔴 **법정 제약 위반은 다른 차단 사유와 섞지 않는다.** `blocking_input`(입력 미비)과
 *    `input_stale`(자료 낡음)은 기다리면 풀리지만, `hard_violation` 은 **사람이 근무표를
 *    고쳐야** 풀린다 — 점주가 할 일이 정반대다.
 */
export function scheduleMetrics(load: OpsLoad<ScheduleBoardView>): OpsAreaMetrics {
  if (load.kind !== 'ok') return passThrough(load);
  const board = load.data;

  const violations = board.drafts.reduce(
    (total, draft) => total + draft.blockers.filter((b) => b.kind === 'hard_violation').length,
    0,
  );
  const uncovered = board.drafts.reduce((total, draft) => total + draft.uncovered.length, 0);
  return ok([
    {
      key: 'drafts',
      label: '검토 대기 초안',
      value: `${board.drafts.length}건`,
      detail: board.drafts.length === 0 ? '아직 만든 초안이 없습니다' : undefined,
      tone: 'default',
    },
    {
      key: 'violations',
      label: '법정 제약',
      value: violations === 0 ? '통과' : `${violations}건 위반`,
      detail: violations === 0 ? undefined : '근무표를 고쳐야 확정할 수 있습니다',
      tone: violations === 0 ? 'up' : 'urgent',
    },
    {
      key: 'uncovered',
      label: '공석',
      value: `${uncovered}칸`,
      detail: uncovered === 0 ? undefined : '사람이 배정되지 않은 시간대입니다',
      tone: uncovered === 0 ? 'default' : 'down',
    },
  ]);
}

/**
 * F04 근태 — 결정을 기다리는 것과 **급여에 닿는 것**.
 *
 * 🔴 **급여 영향 건수를 따로 센다.** 정정 대기 12건 중 급여에 닿는 것이 1건인지 12건인지에
 *    따라 점주가 오늘 할 일이 달라진다 — 한 숫자로 접으면 그 구별이 사라진다.
 */
export function attendanceMetrics(load: OpsLoad<AttendanceExceptionsView>): OpsAreaMetrics {
  if (load.kind !== 'ok') return passThrough(load);
  const view = load.data;

  const pending = view.exceptions.filter(
    (item) => item.correction !== null && item.correction.state !== 'applied',
  ).length;
  const payroll = view.exceptions.filter((item) => item.payrollImpact).length;
  return ok([
    {
      key: 'exceptions',
      label: '확인 필요',
      value: `${view.exceptions.length}건`,
      // 🔒 정상 기록이 몇 건 접혔는지 말한다 — 침묵하면 이 매장에 근태가 없어 보인다.
      detail: `정상 기록 ${view.normalHiddenCount}건은 접어 뒀습니다`,
      tone: view.exceptions.length === 0 ? 'up' : 'down',
    },
    {
      key: 'pending',
      label: '정정 대기',
      value: `${pending}건`,
      detail: pending === 0 ? undefined : '점주 결정을 기다립니다',
      tone: pending === 0 ? 'default' : 'urgent',
    },
    {
      key: 'payroll',
      label: '급여 영향',
      value: `${payroll}건`,
      detail: payroll === 0 ? undefined : '확정하면 급여 계산이 달라집니다',
      tone: payroll === 0 ? 'default' : 'down',
    },
  ]);
}
