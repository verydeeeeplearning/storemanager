/**
 * 운영 영역 ↔ **지표 로더** 결합 (PLAN_56 Phase 7 항목 7.9).
 *
 * ## 🔴 왜 `ops-areas.ts` 가 아닌 별도 파일인가
 *
 * 영역 정의(`OPS_AREAS`)는 라벨·링크·승인 경계뿐인 **의존 0** 어휘다. 거기에 로더를
 * 얹으면 `ops-deep-server`(server-only)가 딸려 오고, `OPS_AREAS` 를 읽는 클라이언트
 * 컴포넌트가 하나라도 생기는 순간 **페이지가 500 으로 죽는다** — 타입체크·유닛·린트는
 * 전부 통과하고 `next build` 만 잡는다(`[[import-pulls-the-whole-file]]`, 실측).
 *
 * 그래서 결합은 여기서 한다. 이 파일을 읽는 것은 서버 컴포넌트뿐이다.
 *
 * ## 🔒 왜 결합을 선언으로 두는가
 *
 * 종전에는 페이지가 `F02`·`F03`·`F04` 를 **손으로 세 번** 적었다(부르는 자리 한 번,
 * 결과를 담는 자리 한 번). 영역을 하나 더하면 두 곳을 함께 고쳐야 하고, 한 곳만
 * 고치면 **새 영역의 카드가 조용히 비어 있는다** — 오류가 아니라 침묵이다.
 * 여기서 표 하나로 두면 페이지는 `OPS_AREAS` 를 순회하기만 한다.
 */

import 'server-only';

import {
  dayRange,
  loadAttendanceExceptions,
  loadChecklistBoard,
  loadScheduleBoard,
  seoulToday,
} from '@/lib/ops-deep-server';
import type { OpsLoad } from '@/lib/ops-deep';
import type { OpsArea } from '@/lib/ops-areas';
import {
  attendanceMetrics,
  checklistMetrics,
  scheduleMetrics,
  type OpsAreaMetrics,
} from '@/lib/ops-hub-metrics';

/**
 * 한 영역의 지표를 어디서 어떻게 얻는가.
 *
 * ⚠️ `load` 와 `toMetrics` 를 한 쌍으로 묶는 것이 요점이다. 따로 두면 다른 영역의
 *    변환기를 실수로 붙일 수 있고, 그 오배선은 **숫자가 나오기 때문에** 안 보인다.
 */
export type AreaMetricSource<T = unknown> = {
  readonly load: (storeId: string) => Promise<OpsLoad<T>>;
  readonly toMetrics: (value: OpsLoad<T>) => OpsAreaMetrics;
};

function source<T>(
  load: (storeId: string) => Promise<OpsLoad<T>>,
  toMetrics: (value: OpsLoad<T>) => OpsAreaMetrics,
): AreaMetricSource<never> {
  return { load, toMetrics } as unknown as AreaMetricSource<never>;
}

/**
 * 영역 id → 지표 출처.
 *
 * 🔒 **심화 화면과 같은 상류**를 쓴다. 허브가 따로 세면 같은 사실이 두 화면에서 다른
 *    숫자로 나오고, 그 불일치는 어느 쪽도 빨갛게 만들지 않는다.
 */
export const AREA_METRIC_SOURCE: Record<OpsArea['id'], AreaMetricSource<never>> = {
  F02: source((storeId) => loadChecklistBoard(storeId, seoulToday()), checklistMetrics),
  F03: source((storeId) => loadScheduleBoard(storeId, dayRange(14)), scheduleMetrics),
  // ⚠️ 근태만 **뒤를** 본다 — 예외는 이미 지난 기록에서 나오고, 근무표 초안은 앞으로
  //    짜는 것이다. 방향을 맞추려다 뒤집으면 예외가 늘 0건이 된다.
  F04: source((storeId) => loadAttendanceExceptions(storeId, dayRange(-30)), attendanceMetrics),
};
