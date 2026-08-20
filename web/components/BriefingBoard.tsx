import Link from 'next/link';

import {
  ATTENTION_LABEL,
  EXECUTION_LABEL,
  dropInternalText,
  humanizeImpact,
  label,
} from '@/lib/case-labels';
import { featureLabel } from '@/lib/entitlements';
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
      {items.map((item) => {
        // 🔴 **제목과 같은 문장을 두 번 그리지 않는다.** 실 백엔드에서 `one_line_impact`
        //    가 제목과 동일하게 내려오는 케이스가 있었고(2026-08-21 실측), 그때 카드가
        //    같은 말을 두 줄로 반복했다. 백엔드가 요약을 못 채우면 빈 문자열이 온다 —
        //    그 경우에도 빈 `<p>` 를 남기지 않는다.
        const impact = humanizeImpact(item.one_line_impact ?? '').trim();
        const work = dropInternalText(item.agent_work_summary);
        return (
          <article className="briefing-row" key={item.id}>
            <div>
              {/*
                🔒 **매장명이 맨 앞이다.** 점주는 매장이 하나라 없어도 됐지만, 본사는 12개
                매장의 항목을 한 목록에서 본다 — 매장명이 없으면 목록이 읽히지 않는다.
                데이터는 이전부터 오고 있었고(`manager-types.ts` 의 `store`), 그리지 않았을
                뿐이다.
              */}
              <p className="briefing-meta">
                {item.store?.name ?? '매장 미지정'} · {featureLabel(item.feature_id)} ·{' '}
                {label(ATTENTION_LABEL, item.user_attention)}
              </p>
              <h3><Link href={`/cases/${item.case_id}`}>{item.title}</Link></h3>
              {impact && impact !== item.title && <p>{impact}</p>}
              <small>
                {work ? `${work} · ` : ''}
                근거 {item.evidence_count}건 ·{' '}
                {displayTime(item.updated_at)}
              </small>
            </div>
            <div className="briefing-state">
              <span>{label(EXECUTION_LABEL, item.execution_status)}</span>
              {/*
                🔴 **누를 것이 없던 자리다.** 여기엔 `next_user_action.kind === 'APPROVE'`
                일 때만 버튼이 그려졌다. 그런데 실 데이터의 결정 항목은 대부분 `REVIEW`
                라, `오늘 확인할 운영` 화면에 **확인하는 방법이 하나도 없었다**(2026-08-21
                실측 — 3건 전부 버튼 없음). 승인은 승인함으로, 나머지는 상세로 보낸다.

                이 링크는 한동안 구 셸(`/approvals`)로 나갔다. 새 셸로 옮기려다 한 번
                되돌렸는데, 그때 `/notifications` 에 승인 액션이 없어서 링크만 깔끔해지고
                **점주가 승인할 수단을 잃을** 참이었기 때문이다. 순서를 지켜 먼저 새 셸에
                승인 표면(`/notifications/approvals`)을 만들고 나서 옮겼다.
              */}
              {item.next_user_action?.kind === 'APPROVE' ? (
                <Link className="button secondary" href="/notifications/approvals">
                  {item.next_user_action.label}
                </Link>
              ) : (
                <Link className="button secondary" href={`/cases/${item.case_id}`}>
                  자세히 보기
                </Link>
              )}
            </div>
          </article>
        );
      })}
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
  /*
   * 🔴 **이 제품이 파는 문장이 화면 맨 아래 작은 글씨였다.** "매장이 많아도 볼 것은
   *    몇 곳뿐" 이 핵심 주장인데, 종전에는 `정상 운영은 한 줄로 접었습니다` 라는
   *    **우리 쪽 사정**을 푸터에 적어 두었다. 헤더로 올리고 사용자 쪽 문장으로 바꾼다.
   *
   * 🔒 **숫자를 지어내지 않는다.** `normal_summary.store_count` 는 *정상 매장 수*가
   *    아니라 **접근 가능한 전체 매장 수**다(2026-08-21 실측 — 12건 전부 계수).
   *    그래서 "N곳 중 M곳 정상" 을 그 필드로 만들 수 없다. 대신 지금 화면에 실제로
   *    올라온 항목의 **서로 다른 매장 수**를 세어 "확인할 곳" 으로 쓴다 — 클라이언트가
   *    가진 데이터에서 유도되는 값이라 근거가 화면 안에 있다.
   */
  const scopeCount = briefing.store_scope.length;
  const metricCount = Number(briefing.normal_summary.metric_count ?? 0);
  const attentionStores = new Set(
    [...briefing.decision_items, ...briefing.in_progress_items]
      .map((item) => item.store?.id)
      .filter((id): id is string => Boolean(id)),
  ).size;

  return (
    <section className="briefing-board" aria-labelledby="briefing-title">
      <header className="briefing-heading">
        <div>
          <p className="eyebrow">오늘의 운영 브리핑</p>
          <h2 id="briefing-title">오늘 확인할 운영</h2>
          <p>
            {freshnessLabel[briefing.source_freshness]} · 기준 {displayTime(briefing.as_of)}
          </p>
        </div>
        <dl className="briefing-counts">
          <div><dt>지금 볼 일</dt><dd>{briefing.decision_items.length}</dd></div>
          <div><dt>자동 처리 중</dt><dd>{briefing.in_progress_items.length}</dd></div>
          <div><dt>관리 매장</dt><dd>{scopeCount}</dd></div>
        </dl>
      </header>
      <p className="briefing-normal">
        {/*
          세 갈래로 나눈 이유: `매장 1곳 중 1곳만 확인하면 됩니다` 처럼 **분자와 분모가
          같을 때** 문장이 우스워진다. 0 / 전부 / 일부를 각각 말한다.
        */}
        <strong>
          {attentionStores === 0
            ? `매장 ${scopeCount}곳 모두 정상입니다.`
            : attentionStores >= scopeCount
              ? `매장 ${scopeCount}곳 전부 확인이 필요합니다.`
              : `매장 ${scopeCount}곳 중 ${attentionStores}곳만 확인하면 됩니다.`}
        </strong>
        <span>
          정상 항목은 접어 뒀습니다
          {metricCount > 0 ? ` · 관측 지표 ${metricCount}개` : ''}
        </span>
        {briefing.connection_warnings.length > 0 && (
          <span role="status">연결 경고 {briefing.connection_warnings.length}건</span>
        )}
      </p>
      <section className="briefing-section" aria-labelledby="decision-title">
        <h3 id="decision-title">내 결정이 필요한 일</h3>
        <BriefingRows items={briefing.decision_items} empty="지금 결정할 일은 없습니다." />
      </section>
      <section className="briefing-section" aria-labelledby="progress-title">
        <h3 id="progress-title">자동으로 처리 중</h3>
        <BriefingRows items={briefing.in_progress_items} empty="지금 처리 중인 일은 없습니다." />
      </section>
    </section>
  );
}
