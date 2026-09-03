/**
 * 운영 영역 3종과 **승인 경계** (PLAN_49 M4 · `42` §1.1 탭2 · `_설계브리프` §6-3).
 *
 * 🔒 **승인 경계를 "자동 실행됨"으로 표현하지 않는다** (`_설계브리프` §6-3).
 *    근무표 확정·발주·결근 확정·급여 확정·문의 게시·캠페인 발송은 전부 사람 승인이
 *    필요하다. 화면이 "처리했습니다"라고 말하면 점주는 자기가 결정한 적 없는 일을
 *    자기가 한 것으로 믿는다.
 *
 * 🔒 **여기서 상태를 만들지 않는다.** 영역은 고정 메타데이터이고 항목은 브리핑이 준다 —
 *    영역 안에 지표를 박아 넣으면 그게 곧 지어낸 수치다.
 */

import { triage } from '@/lib/briefing-triage';
import type { ManagerBriefing, ManagerBriefingItem } from '@/lib/manager-types';

export type OpsArea = {
  readonly id: 'F02' | 'F03' | 'F04';
  readonly label: string;
  /** 이 영역에서 **사람이 승인해야만** 일어나는 일. */
  readonly approvalBoundary: string;
  /** 이 영역의 **조회** 화면. */
  readonly href: string;
  /**
   * 그 화면으로 가는 링크 문구 (PLAN_55 Phase D).
   *
   * 🔴 종전에는 세 버튼이 전부 *"심화 화면 열기"* 였다. 그것은 우리 은어고
   *    (점주는 "심화 화면"이 뭐지 모른다), 세 개가 **같은 글자**라 어디로 가는지도
   *    구별되지 않았다 — 스크린리더에서는 링크 목록이 같은 이름 셋이 된다.
   */
  readonly hrefLabel: string;
  /**
   * 이 영역에서 **무언가를 만드는** 화면 (PLAN_54 C5 Phase 6).
   *
   * 🔒 `href` 와 나눈 이유는 성격이 다르기 때문이다 — 그쪽은 *본다*, 이쪽은 *시킨다*.
   *    한 링크만 두면 행동 화면은 만들어 놓고도 들어갈 문이 없다. 실제로 업무 지시
   *    화면이 그 상태로 태어날 뻔했다(정적 라우트라 깊은 화면 센서도 안 보던 자리다).
   */
  readonly actions?: readonly { readonly href: string; readonly label: string }[];
};

/**
 * ⚠️ 이 링크는 한 번 틀려 있었다. F02 가 `/monitoring` 을 가리켰는데, 그 화면은
 *    `/v1/ops/monitor`(매장 건강도·매출, INT-01)이지 체크리스트가 아니다. 두 화면 다
 *    정상 렌더되기 때문에 "체크리스트 심화 열기"를 눌러 매출 대시보드가 떠도 아무
 *    오류가 나지 않는다 — 그래서 목적지를 **테스트로 고정**한다.
 */
export const OPS_AREAS: readonly OpsArea[] = [
  {
    id: 'F02',
    label: '체크리스트',
    approvalBoundary: '예외 판정과 면제는 점주가 승인해야 반영됩니다.',
    href: '/ops/checklist-status',
    hrefLabel: '체크리스트 현황 보기',
    actions: [
      { href: '/ops/tasks', label: '업무 지시하기' },
      /*
       * 🔴 PLAN_61 P6.13 — 이 문이 없으면 확인 화면은 **주소를 직접 쳐야만** 열린다.
       *    이 레포는 그 상태를 이미 겪었다(A8: 백엔드·BFF·화면이 다 있는데 링크가 없어
       *    도달 불가였던 화면 6장). 정적 라우트라 깊은 화면 센서도 보지 않는 자리다.
       * 🔒 체크리스트 아래에 둔다 — 확인하는 그 기준이 곧 체크리스트 항목의 기준이다.
       */
      { href: '/standards', label: '기준 확인하기' },
      /*
       * 🔴 PLAN_61 P8.4 — 대시보드가 **승급 대기 N** 을 보여 주는데 그 숫자에 갈 곳이
       *    없었다(목록·결정 표면 0건). 링크가 없으면 주소를 직접 쳐야만 열린다.
       * 🔒 기준 확인 아래에 둔다 — 확인이 *"이 기준이 맞나"* 이고 이것이 그다음
       *    질문(*"그럼 맡길까"*)이다.
       */
      { href: '/promotions', label: '에이전트에게 맡기기' },
    ],
  },
  {
    id: 'F03',
    label: '근무표',
    approvalBoundary: '근무표 확정은 점주 승인 없이 일어나지 않습니다.',
    href: '/ops/schedule',
    // 🔴 `근무표 보기` 였는데 도착 화면 제목은 `근무표 확정` 이다 (리뷰 A-09) —
    //    *보기* 를 약속하고 *확정* 화면을 열었다.
    hrefLabel: '근무표 확정 보기',
  },
  {
    id: 'F04',
    label: '근태',
    approvalBoundary: '결근 확정과 정정 반영은 점주 승인 없이 일어나지 않습니다.',
    href: '/ops/attendance',
    hrefLabel: '근태 정정 보기',
  },
];

export type OpsGroup = { readonly area: OpsArea; readonly items: ManagerBriefingItem[] };

/**
 * 브리핑 항목을 운영 영역으로 묶는다.
 *
 * 🔒 **긴급은 빼고 묶는다.** 긴급은 배너가 소유한다 — 여기서도 세면 같은 사건이 두 번
 *    보인다(`42` §5 동일 사건 1카드).
 */
export function groupByArea(briefing: ManagerBriefing | null): OpsGroup[] {
  const { awaitingApproval, decisions, inProgress } = triage(briefing);
  const pool = [...awaitingApproval, ...decisions, ...inProgress];
  return OPS_AREAS.map((area) => ({
    area,
    items: pool.filter((item) => item.feature_id === area.id),
  }));
}
