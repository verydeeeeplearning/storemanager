import Link from 'next/link';

import type { ManagerBriefing, ManagerBriefingItem } from '@/lib/manager-types';

/**
 * F01 브리핑 보드 (PLAN_49 M4 에서 `ManagerBriefingSurface` 로부터 추출).
 *
 * 🔒 **DOM 을 바꾸지 않고 옮겼다.** `e2e/tests/owner-briefing.spec.ts` 5건이 이 마크업을
 *    셀렉터로 붙잡고 있다 — 새 셸(`/today`)에서 재사용하려고 뜯어내면서 렌더 결과가
 *    달라지면 그 센서가 잡는다.
 *
 * 🔒 **비가용을 정직하게 그린다.** 정적 예시 수치를 운영 사실처럼 표시하지 않는다.
 */

const freshnessLabel = {
  fresh: '최신 자료',
  stale: '오래된 자료 · 실행 전 재확인',
  updating: '자료 갱신 중',
  unavailable: '연결 자료 없음',
} as const;

export function displayTime(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return '시각 확인 불가';
  return new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul',
    month: 'long',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(parsed);
}

export function BriefingRows({
  items,
  empty,
}: {
  items: ManagerBriefingItem[];
  empty: string;
}) {
  if (items.length === 0) return <p className="briefing-empty">{empty}</p>;
  return (
    <div className="briefing-rows">
      {items.map((item) => (
        <article className="briefing-row" key={item.id}>
          <div>
            <p className="briefing-meta">
              {item.feature_id} · {item.primary_capability_id} · {item.user_attention}
            </p>
            <h3><Link href={`/cases/${item.case_id}`}>{item.title}</Link></h3>
            <p>{item.one_line_impact}</p>
            <small>
              {item.agent_work_summary} · 근거 {item.evidence_count}건 · {displayTime(item.updated_at)}
            </small>
          </div>
          <div className="briefing-state">
            <span>{item.execution_status}</span>
            <small>근거: {item.status_basis}</small>
            {item.next_user_action?.kind === 'APPROVE' && (
              // ⚠️ **알려진 마이그레이션 공백** — 이 링크는 구 셸(`/approvals`)로 나간다.
              //    새 셸로 돌리려다 되돌렸다: `/approvals` 는 `LiveFeatureSurface` 로 렌더되는
              //    **동작하는 승인함**이다(제안 채택·반려·실행 승인·빈 상태까지 E2E 검증).
              //    `/notifications` 에는 승인 액션이 없다 — 옮겼다면 링크는 깔끔해지고
              //    **점주는 승인할 수단을 잃는다.** 셸 연속성보다 기능이 먼저다.
              //    해소 조건: 새 셸에 승인 표면이 생긴 뒤. `lib/surfaces.test.ts` 의
              //    `KNOWN_LEGACY_LINKS` 가 이 예외를 이유와 함께 붙들고 있다.
              <Link className="button secondary" href="/approvals">
                {item.next_user_action.label}
              </Link>
            )}
          </div>
        </article>
      ))}
    </div>
  );
}

export function BriefingBoard({ briefing }: { briefing: ManagerBriefing | null }) {
  if (!briefing) {
    return (
      <section className="briefing-unavailable" role="status" aria-label="브리핑 연결 상태">
        <p className="eyebrow">브리핑 연결 대기</p>
        <h2>실시간 운영 브리핑 연결을 기다리고 있어요</h2>
        <p>정적 예시 수치를 운영 사실처럼 표시하지 않습니다. 연결이 복구되면 자동으로 다시 조회합니다.</p>
      </section>
    );
  }
  return (
    <section className="briefing-board" aria-labelledby="briefing-title">
      <header className="briefing-heading">
        <div>
          <p className="eyebrow">Manager briefing</p>
          <h2 id="briefing-title">오늘 확인할 운영</h2>
          <p>
            {freshnessLabel[briefing.source_freshness]} · 기준 {displayTime(briefing.as_of)}
          </p>
        </div>
        <dl className="briefing-counts">
          <div><dt>결정</dt><dd>{briefing.decision_items.length}</dd></div>
          <div><dt>진행 중</dt><dd>{briefing.in_progress_items.length}</dd></div>
          <div><dt>매장 범위</dt><dd>{briefing.store_scope.length}</dd></div>
        </dl>
      </header>
      <section className="briefing-section" aria-labelledby="decision-title">
        <h3 id="decision-title">내 결정이 필요한 일</h3>
        <BriefingRows items={briefing.decision_items} empty="지금 결정할 일은 없습니다." />
      </section>
      <section className="briefing-section" aria-labelledby="progress-title">
        <h3 id="progress-title">Agent가 진행 중인 일</h3>
        <BriefingRows items={briefing.in_progress_items} empty="현재 진행 중인 예외 업무가 없습니다." />
      </section>
      <footer className="briefing-normal">
        <strong>정상 운영은 한 줄로 접었습니다.</strong>
        <span>
          매장 {Number(briefing.normal_summary.store_count ?? 0)}곳 · 관측 지표{' '}
          {Number(briefing.normal_summary.metric_count ?? 0)}개
        </span>
        {briefing.connection_warnings.length > 0 && (
          <span role="status">연결 경고 {briefing.connection_warnings.length}건</span>
        )}
      </footer>
    </section>
  );
}
