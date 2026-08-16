/**
 * 알림함 4분류 (PLAN_49 M4 · `42` §5 · 데모 `W-NOTIF`).
 *
 * ## 🔒 왜 별도 알림 저장소를 만들지 않았나
 *
 * `42` §5 가 못박았다: *"온보딩 이벤트는 '대기·결정'으로 유입되고 **브리핑 카드와 중복
 * 생성하지 않는다**(동일 사건 1카드 원칙)."* 알림을 따로 쌓으면 같은 사건이 브리핑에
 * 한 번, 알림함에 한 번 — **두 개의 할 일**로 보인다. 그래서 알림함은 **브리핑을 다르게
 * 자른 뷰**다. 원천이 하나면 중복이 원리적으로 불가능하다.
 *
 * (백엔드 `/v1/notifications` 는 존재하지 않는다 — 만들면 위 원칙을 코드로 어기게 된다.
 *  푸시·메일 발송은 별개 경로이고 outbox 가 소유한다.)
 *
 * ## 4분류의 의미 (`42` §5)
 *
 * | 분류 | 무엇 | 사용자가 할 일 |
 * |---|---|---|
 * | 긴급 | 안전·즉시 개입 | 지금 본다 (수신 해제 불가) |
 * | 결정 | 사람 판단이 남았다 | 오늘 안에 정한다 |
 * | 대기 | Agent 가 처리 중 | 기다린다 |
 * | 정보 | 끝났거나 참고 | 안 봐도 된다 |
 */

import { triage } from '@/lib/briefing-triage';
import type { ManagerBriefing, ManagerBriefingItem } from '@/lib/manager-types';

export type InboxCategory = 'urgent' | 'decision' | 'waiting' | 'info';

export type InboxSection = {
  readonly category: InboxCategory;
  readonly label: string;
  readonly items: ManagerBriefingItem[];
  /** 항목이 없을 때 보여줄 문구. 🔒 빈 칸을 남기지 않는다. */
  readonly empty: string;
};

/** 정보 칸은 항목이 아니라 요약이다 — 개별 카드로 펼치면 정상 운영이 소음이 된다. */
export type InboxInfo = {
  readonly storeCount: number | null;
  readonly metricCount: number | null;
  readonly connectionWarnings: string[];
};

export const CATEGORY_ORDER: readonly InboxCategory[] = [
  'urgent',
  'decision',
  'waiting',
  'info',
];

function count(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

export function inboxSections(briefing: ManagerBriefing | null): InboxSection[] {
  const { urgent, awaitingApproval, decisions, inProgress } = triage(briefing);
  return [
    {
      category: 'urgent',
      label: '긴급',
      items: urgent,
      empty: '긴급한 일은 없습니다.',
    },
    {
      category: 'decision',
      label: '결정',
      // 승인 대기와 결정 카드는 **둘 다 사람 판단**이다 — 알림함에서는 한 칸이다.
      items: [...awaitingApproval, ...decisions],
      empty: '지금 결정할 일은 없습니다.',
    },
    {
      category: 'waiting',
      label: '대기',
      items: inProgress,
      empty: '진행 중인 일이 없습니다.',
    },
  ];
}

export function inboxInfo(briefing: ManagerBriefing | null): InboxInfo {
  return {
    storeCount: count(briefing?.normal_summary?.store_count),
    metricCount: count(briefing?.normal_summary?.metric_count),
    connectionWarnings: briefing?.connection_warnings ?? [],
  };
}

/**
 * 🔒 **같은 사건이 두 칸에 나타나지 않는다.** 이 술어가 거짓이면 점주는 하나의 일을
 * 두 개로 세고, 하나를 처리한 뒤 나머지를 찾아 헤맨다.
 */
export function hasNoDuplicates(sections: readonly InboxSection[]): boolean {
  const seen = new Set<string>();
  for (const section of sections) {
    for (const item of section.items) {
      if (seen.has(item.id)) return false;
      seen.add(item.id);
    }
  }
  return true;
}
