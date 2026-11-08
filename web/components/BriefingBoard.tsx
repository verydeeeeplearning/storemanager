import Link from 'next/link';
import { CaseNotificationNotice } from '@/components/CaseNotificationNotice';

import { displayDateTime } from '@/lib/display-date';
import { DataTable, Stat, StatGrid } from '@/components/ui/primitives';
import { briefingScope, foldedSentence, scopeSentence } from '@/lib/briefing-scope';
import { briefingSections } from '@/lib/briefing-triage';
import {
  ATTENTION_LABEL,
  EXECUTION_LABEL,
  dropInternalText,
  humanizeImpact,
  label,
} from '@/lib/case-labels';
import { featureLabel } from '@/lib/entitlements';
import { caseAccessibleName, storeDisplayName } from '@/lib/inbox-item';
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

/**
 * 🔴 이름이 `displayTime` 이었다 — 만드는 것은 **날짜+시각**인데.
 *    단일 출처의 `displayTime`(시각만)과 헷갈리므로 이름을 사실에 맞췄다.
 * 🔒 실패 문구는 여기 남는다 — 무엇이라 적을지는 화면의 결정이다.
 */
export function displayMoment(value: string): string {
  return displayDateTime(value) ?? '시각 확인 불가';
}

export function BriefingRows({
  items,
  empty,
  caption = '결정이 필요한 항목',
}: {
  items: ManagerBriefingItem[];
  empty: string;
  caption?: string;
}) {
  if (items.length === 0) return <p className="briefing-empty">{empty}</p>;

  /*
    🔴 **여기는 카드 목록이었다** (PLAN_55 Phase C1). 정본 W-TODAY 는 승인 대기를 **표**로
       깐다 — 매장·기능·분류·근거가 열로 서야 세로로 비교된다. 본사는 12개 매장의 항목을
       한 목록에서 보는데, 카드는 한 건씩 읽는 형태라 *"어디가 제일 급한가"* 를 못 본다.
       `41` §2 가 웹에 위임한 일이 "대량·정밀 작업"인 이유다.

    ⚠️ **금액 영향·기한 열은 만들지 않는다.** `ManagerBriefingItem` 에 그 필드가 없다
       (실측 2026-08-25). 빈 열은 "모른다"가 아니라 "0"으로 읽힌다.
  */
  return (
    <DataTable
      caption={caption}
      mobileStacked
      empty={empty}
      columns={[
        { key: 'what', header: '항목' },
        { key: 'store', header: '매장', width: '116px' },
        { key: 'feature', header: '기능', width: '116px' },
        { key: 'attention', header: '분류', width: '104px' },
        { key: 'evidence', header: '근거', align: 'right', numeric: true, width: '72px' },
        { key: 'updated', header: '갱신', align: 'right', width: '152px' },
        /*
          🔴 **`sticky` 가 빠져 있었다** — 375·768·1024·1200px 에서 `자세히 보기` 4개가
             전부 `.tbl-wrap` 의 가로 스크롤 너머였다(보이는 끝 336 vs 링크 959, 리뷰 C-04).
             표는 7열 932px 이고 그 화면의 **유일한 행동**이 이 열이다.
          🔒 같은 문제로 `MarginMenuBoard`·`ApprovalQueue`·`ChecklistJudgmentBoard` 는
             이미 `sticky: 'right'` 를 받았는데 이 파일에는 그 낱말이 0회였다.
        */
        { key: 'act', header: '보기', align: 'right', width: '132px', sticky: 'right' },
      ]}
      rows={items.map((item) => {
        const impact = humanizeImpact(item.one_line_impact ?? '').trim();
        const work = dropInternalText(item.agent_work_summary);
        return {
          id: item.id,
          cells: {
            what: (
              <>
                <b>
                  {/* 🔒 접근 이름에 **매장**까지 넣는다 — 제목은 케이스마다 유일하지
                      않다(`캠페인 기회 검토 필요` 는 매장마다 하나씩 생긴다). 보이는
                      글자는 그대로다(WCAG 2.5.3). 실측 2026-08-30 `e2e:demo`. */}
                  <Link
                    href={`/cases/${item.case_id}`}
                    aria-label={caseAccessibleName(item.title, storeDisplayName(item))}
                  >
                    {item.title}
                  </Link>
                </b>
                {/* 🔒 제목과 같은 문장을 두 번 그리지 않는다 — 실 백엔드가 `one_line_impact`
                    를 제목과 동일하게 내려보내는 케이스가 있었다(2026-08-21 실측). */}
                {impact && impact !== item.title ? (
                  <small className="tbl-sub">{impact}</small>
                ) : null}
                {work ? <small className="tbl-sub">{work}</small> : null}
                <CaseNotificationNotice notification={item.notification} />
              </>
            ),
            store: storeDisplayName(item),
            feature: featureLabel(item.feature_id),
            /*
              🔴 **실행 상태를 잃을 뻔했다** (실측 2026-08-25 — 웹 E2E 8건이 이것을 잡았고
                 유닛 1,600건은 전부 초록이었다). 카드 시절 `<span>{label(EXECUTION_LABEL,
                 …)}</span>` 가 열을 고르는 과정에서 빠졌는데, 그 문장은 장식이 아니라
                 **이 제품의 안전 주장**이다 — *"에이전트가 아직 아무것도 실행하지 않았다"*.
                 없어지면 점주는 표에 뜬 항목을 **이미 나간 것**으로 읽는다.

              🔒 열을 새로 만들지 않고 분류 아래 보조줄로 둔다. 여덟 번째 열은 1024 프리셋에서
                 항목 열을 짓눌러 제목이 잘리고, 그 잘림은 어떤 유닛 센서도 못 잡는다.
            */
            attention: (
              <>
                {label(ATTENTION_LABEL, item.user_attention)}
                <small className="tbl-sub">{label(EXECUTION_LABEL, item.execution_status)}</small>
              </>
            ),
            evidence: `${item.evidence_count}건`,
            updated: displayMoment(item.updated_at),
            act: (
              <span className="tbl-act">
                {/*
                  🔴 **누를 것이 없던 자리다.** 실 데이터의 결정 항목은 대부분 `REVIEW` 라
                     `APPROVE` 일 때만 버튼을 그리면 확인할 방법이 하나도 없었다(2026-08-21
                     실측 — 3건 전부 버튼 없음). 승인은 검토함으로, 나머지는 상세로 보낸다.
                */}
                {/* 🔒 네 줄이 전부 `자세히 보기` 였다(리뷰 A-21). 보이는 글자는 그대로
                    두고 접근 이름만 케이스 제목으로 늘린다 — 표 안에서는 짧아야 하고
                    요소 목록에서는 구별돼야 한다. */}
                {item.next_user_action?.kind === 'APPROVE' ? (
                  <Link
                    className="button secondary"
                    href="/notifications/approvals"
                    aria-label={caseAccessibleName(
                      item.title,
                      storeDisplayName(item),
                      item.next_user_action.label,
                    )}
                  >
                    {item.next_user_action.label}
                  </Link>
                ) : (
                  <Link
                    className="button secondary"
                    href={`/cases/${item.case_id}`}
                    aria-label={caseAccessibleName(item.title, storeDisplayName(item), '자세히 보기')}
                  >
                    자세히 보기
                  </Link>
                )}
              </span>
            ),
          },
        };
      })}
    />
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
   * 🔒 **셈은 `briefing-scope` 하나가 소유한다.** 여기서 다시 세면 `/notifications` 와
   *    갈라진다 — 실제로 갈라져 있었고, 두 화면이 정반대의 정상 매장 수를 말했다.
   */
  const scope = briefingScope(briefing);
  if (!scope) return null;
  const sections = briefingSections(briefing);

  return (
    <section className="briefing-board" aria-labelledby="briefing-title">
      <header className="briefing-heading">
        <div>
          <p className="eyebrow">오늘의 운영 브리핑</p>
          <h2 id="briefing-title">오늘 확인할 운영</h2>
          <p>
            {freshnessLabel[briefing.source_freshness]} · 기준 {displayMoment(briefing.as_of)}
          </p>
        </div>
      </header>
      <p className="briefing-normal" data-attention={scope.attentionStoreCount > 0}>
        <strong>{scopeSentence(scope)}</strong>
        {/*
          🔴 **"얼마나 줄였는지" 를 여기서 처음으로 말한다.** 백엔드는
             `suppressed_nonurgent_decision_count` 를 계산해 실어 보내는데 렌더하는 코드가
             web 전체에 0건이었다 — 줄여 준다는 주장이 화면 밖에 있었다.
        */}
        <span>{foldedSentence(scope) ?? '접어 둔 항목은 없습니다'}</span>
        {briefing.connection_warnings.length > 0 && (
          <span role="status">연결 경고 {briefing.connection_warnings.length}건</span>
        )}
      </p>
      <section className="briefing-section" aria-labelledby="decision-title">
        <h3 id="decision-title">내 결정이 필요한 일</h3>
        <BriefingRows items={sections.decisions} empty="지금 결정할 일은 없습니다." />
      </section>
      <section className="briefing-section" aria-labelledby="progress-title">
        <h3 id="progress-title">자동으로 처리 중</h3>
        <BriefingRows items={sections.inProgress} caption="자동 처리 중인 항목" empty="지금 처리 중인 일은 없습니다." />
      </section>
      {sections.waiting.length > 0 && <section className="briefing-section" aria-labelledby="waiting-title">
        <h3 id="waiting-title">준비·응답·결과 확인</h3>
        <p className="reg-hint">아래 일은 실제 실행·완료 여부를 개별 상태에서 확인해 주세요.</p>
        <BriefingRows items={sections.waiting} caption="다음 단계 확인이 필요한 항목" empty="" />
      </section>}
      {/*
        🔴 **지표가 헤더의 좁은 컬럼 안에 있었다** (PLAN_55 Phase C · 실측 2026-08-25).
           `.briefing-heading` 이 `minmax(0,1fr) auto` 라 `.stats` 의 `auto-fit` 이 132px
           1컬럼으로 접혔고, 스탯 3개가 세로로 쌓이면서 헤더가 302px 이 됐다 — 제목은
           48px 인데. 그 차이가 캡처의 사공간이다.

           설계 정본(`웹버전` W-TODAY)은 지표를 **전폭 행**으로 깐다. 여기서도 헤더 밖으로
           꺼내 보드의 직접 자식으로 둔다.

        🔴 **숫자만 있고 뜻이 없었다.** 정본은 지표마다 *"왜 이 숫자가 중요한지"* 를 한 줄
           단다("기한 오늘 18:00" · "사람 판단 필요").

        🔒 보조설명은 **이미 있는 값**에서만 만든다. `scope` 가 세는 것 밖으로 나가면
           화면이 백엔드보다 많이 아는 척하게 된다.
      */}
      <div className="briefing-stats">
        <StatGrid>
          <Stat
            label="지금 볼 일"
            value={sections.decisions.length}
            detail={scope.suppressedCount > 0 ? `덜 급한 ${scope.suppressedCount}건은 접어 뒀어요` : undefined}
          />
          <Stat
            label="자동 처리 중"
            value={sections.inProgress.length}
            detail="실행·전송·예약한 재시도를 확인 중"
          />
          <Stat
            label="관리 매장"
            value={scope.storeCount}
            detail={scope.attentionStoreCount > 0 ? `확인할 곳 ${scope.attentionStoreCount}곳` : '전부 정상'}
          />
        </StatGrid>
      </div>
    </section>
  );
}
