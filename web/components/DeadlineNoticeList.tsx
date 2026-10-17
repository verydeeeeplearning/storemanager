import Link from 'next/link';

import type { ManagerDeadlineNotice } from '@/lib/manager-types';

/**
 * 매니저 없이 보낸 지원사업 마감 알림 (PLAN_70 6.9).
 *
 * 🔒 Case 카드가 아니다. Case 상세로 보내지 않고, 실행 버튼도 없다. 링크는 서버가 준
 *    `read_target` 의 공고 상세 하나이며 **알림의 매장을 함께 넘긴다.** 매장을 빼면 상세
 *    화면이 지금 고른 매장으로 공고를 읽어, 다른 매장 알림이 엉뚱한 매장 기준으로 보인다.
 * 🔒 알림이 없으면 칸을 만들지 않는다. 마감 알림은 대부분의 날에 없다.
 */
export function deadlineNoticeHref(notice: ManagerDeadlineNotice): string {
  const { opportunity_id: opportunityId, store_id: storeId } = notice.read_target;
  return `/store/grants/${encodeURIComponent(opportunityId)}?storeId=${encodeURIComponent(storeId)}`;
}

export function DeadlineNoticeList({ notices }: { notices: readonly ManagerDeadlineNotice[] }) {
  if (notices.length === 0) return null;
  return (
    <section className="inbox-section" aria-labelledby="inbox-deadline">
      <h2 id="inbox-deadline">
        지원사업 마감
        <span className="state-badge state-badge--wait">{notices.length}</span>
      </h2>
      <ul className="inbox-cards">
        {notices.map((notice) => (
          <li key={notice.id} className="inbox-card">
            <div className="inbox-card-head">
              <b>
                <Link
                  href={deadlineNoticeHref(notice)}
                  aria-label={`${notice.title} · ${notice.store.name}`}
                >
                  {notice.title}
                </Link>
              </b>
              <span className="state-badge state-badge--sys">읽기 전용</span>
            </div>
            <p className="inbox-card-impact">{notice.one_line_impact}</p>
            <dl className="inbox-card-meta">
              <div>
                <dt>매장</dt>
                <dd>{notice.store.name}</dd>
              </div>
              <div>
                <dt>마감일</dt>
                <dd>{notice.deadline}</dd>
              </div>
            </dl>
          </li>
        ))}
      </ul>
    </section>
  );
}
