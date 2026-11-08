import Link from 'next/link';

import { displayMoment } from '@/components/BriefingBoard';
import { CaseNotificationNotice } from '@/components/CaseNotificationNotice';
import { caseAccessibleName, type InboxItemView } from '@/lib/inbox-item';

/**
 * 알림함 항목 한 장 (PLAN_56 Phase 6).
 *
 * ## 🔴 세 줄짜리 알림함
 *
 * 여기는 제목 · 매장 · 기능 **세 가지**만 그렸다. 같은 항목을 `/today` 는 근거 건수 ·
 * 갱신 시각 · 분류 · 실행 상태까지 그린다 — 두 화면이 같은 사건에 대해 다른 두께로 말하면
 * 대표는 둘을 비교하다가 *"알림함은 왜 비어 보이나"* 를 묻는다.
 *
 * ## 🔒 값이 없으면 줄을 만들지 않는다
 *
 * 판단은 전부 `inboxItemView` 가 했다(그쪽이 테스트되는 자리다). 여기서는 `null` 이면
 * 그리지 않는다 — 빈 줄을 남기면 카드가 들쭉날쭉해지고, `0%`·`Invalid Date` 같은
 * **없는 사실**이 화면에 오른다.
 *
 * ## 🔒 표가 아니라 카드다
 *
 * `/today` 는 12개 매장을 세로로 비교하는 자리라 표가 맞다. 알림함은 **한 건씩 읽고
 * 지우는** 자리라 카드가 맞다 — 같은 사실을 다른 형태로 말하는 것은 모순이 아니다.
 */
export function InboxItemCard({ view }: { view: InboxItemView }) {
  return (
    <li className="inbox-card">
      <div className="inbox-card-head">
        <b>
          {/* 🔒 접근 이름에 **매장**까지 넣는다 — 제목은 케이스마다 유일하지 않다
              (`캠페인 기회 검토 필요` 는 매장마다 하나씩 생긴다). 보이는 글자는
              그대로다(WCAG 2.5.3). 실측 2026-08-30 `e2e:demo`. */}
          <Link
            href={`/cases/${view.caseId}`}
            aria-label={caseAccessibleName(view.title, view.store)}
          >
            {view.title}
          </Link>
        </b>
        {/* 🔒 중요도는 **`보통` 이 아닐 때만** 배지가 된다. 전부 배지면 순위가 없다. */}
        {view.severity ? (
          <span className={`state-badge state-badge--${view.severity.tone}`}>
            {view.severity.label}
          </span>
        ) : null}
        {/* 🔒 기한은 **지남/임박일 때만** 눈에 띄게 한다 — 전부 빨가면 아무것도 안 급하다. */}
        {view.due ? (
          <span className="inbox-card-due" data-state={view.due.state}>
            {view.due.label} · {displayMoment(view.due.at)}
          </span>
        ) : null}
      </div>

      {view.impact ? <p className="inbox-card-impact">{view.impact}</p> : null}
      {view.work ? <p className="reg-hint">{view.work}</p> : null}
      <CaseNotificationNotice notification={view.notification} />

      <dl className="inbox-card-meta">
        <div>
          <dt>매장</dt>
          <dd>{view.store}</dd>
        </div>
        <div>
          <dt>기능</dt>
          <dd>{view.feature}</dd>
        </div>
        <div>
          <dt>분류</dt>
          <dd>{view.attention}</dd>
        </div>
        {/*
          🔒 **실행 상태는 이 제품의 안전 주장이다** — *"에이전트가 아직 아무것도 실행하지
             않았다"*. `/today` 에서 이 줄이 한 번 사라진 적이 있고, 없어지면 점주는
             목록에 뜬 항목을 **이미 나간 것**으로 읽는다.
        */}
        <div>
          <dt>실행</dt>
          <dd>{view.execution}</dd>
        </div>
        <div>
          <dt>근거</dt>
          <dd>{view.evidence}</dd>
        </div>
        {/*
          🔴 아래 넷은 **계약이 계속 보내던 것**인데 알림함이 한 번도 안 그렸다.
             자료 출처가 없으면 숫자를 얼마나 믿을지 알 수 없고, 권한 범위가 없으면
             *"에이전트가 이미 뭔가 했나"* 를 매번 상세로 들어가 확인해야 한다.
        */}
        <div>
          <dt>자료</dt>
          <dd>{view.dataSource}</dd>
        </div>
        <div>
          <dt>상태 근거</dt>
          <dd>{view.basis}</dd>
        </div>
        <div>
          <dt>권한</dt>
          <dd>{view.scope}</dd>
        </div>
        {view.retry ? (
          <div>
            <dt>재시도</dt>
            <dd>{view.retry}</dd>
          </div>
        ) : null}
        {view.cancel ? (
          <div>
            <dt>취소</dt>
            <dd>{view.cancel}</dd>
          </div>
        ) : null}
        {view.delivery ? (
          <div>
            <dt>알림 전달</dt>
            <dd>{view.delivery}</dd>
          </div>
        ) : null}
        {view.nextCheckAt ? (
          <div>
            <dt>다음 확인</dt>
            <dd>{displayMoment(view.nextCheckAt)}</dd>
          </div>
        ) : null}
        {view.lastReceiptAt ? (
          <div>
            <dt>최근 수신</dt>
            <dd>{displayMoment(view.lastReceiptAt)}</dd>
          </div>
        ) : null}
        <div>
          <dt>갱신</dt>
          <dd>{displayMoment(view.updatedAt)}</dd>
        </div>
        {view.observedAt ? (
          <div>
            <dt>관측</dt>
            <dd>{displayMoment(view.observedAt)}</dd>
          </div>
        ) : null}
        {view.confidence ? (
          <div>
            <dt>판단</dt>
            <dd>{view.confidence}</dd>
          </div>
        ) : null}
      </dl>

      <span className="tbl-act">
        {/* 리뷰 A-21 — 카드 넷이 전부 같은 이름이었다. */}
        <Link
          className="button secondary"
          href={view.action.href}
          aria-label={caseAccessibleName(view.title, view.store, view.action.label)}
        >
          {view.action.label}
        </Link>
      </span>
    </li>
  );
}
