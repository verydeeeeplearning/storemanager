import Link from 'next/link';

import { BLOCKED } from '@/lib/hint-glyph';
import { DataTable, Stat, StatGrid } from '@/components/ui/primitives';
import type { FeatureView, ItemTone } from '@/lib/feature-views';

/**
 * 뜻 → 배지 클래스. 🔒 여기서 문구를 보고 색을 추측하지 않는다 — 뜻은 파서가 싣는다.
 *
 * 출처는 `globals.css:539-545` 의 6종이다(지어내지 않았다). `--wait` 는 주황(대기),
 * `--error` 는 빨강(예외), `--sys` 는 회색(시스템 처리), `--done` 은 초록(완료)이다.
 */
const TONE_CLASS: Record<ItemTone, string> = {
  done: 'state-badge--done',
  blocked: 'state-badge--error',
  waiting: 'state-badge--wait',
  neutral: 'state-badge--sys',
};

/**
 * 상태 열의 글자 (PLAN_55 Phase C5·C6).
 *
 * 🔒 **색만으로 뜻을 나르지 않는다.** 종전에는 배지 안에 수치(`302,400원 · 68.6%`)가
 *    들어 있어 배지가 색과 값을 겸했다. 수치를 자기 열로 빼면서 배지에는 **상태 이름**이
 *    남아야 한다 — 색만 남기면 색각 이상 사용자에게 상태가 사라진다.
 */
const TONE_TEXT: Record<ItemTone, string> = {
  done: '정상',
  blocked: '확인 필요',
  waiting: '대기',
  neutral: '기록됨',
};

/**
 * 기능 5+ 상세 화면의 공통 본문 (PLAN_49 M4).
 *
 * 🔒 **`insufficient` 와 `empty` 를 다르게 그린다.** 둘 다 목록이 비지만 사용자가 할 일이
 *    정반대다 — 하나는 **입력을 채워야** 열리고, 하나는 **기다리면** 된다. 같은 회색 빈
 *    화면으로 그리면 그 차이가 사라지고, 점주는 채워야 할 것을 기다린다.
 */
/**
 * 목록 전체가 공유하는 수치 라벨. 하나라도 다르면 빈 배열이다.
 *
 * 🔒 **열은 모두가 같은 뜻을 실을 때만 성립한다.** 항목마다 다른 라벨을 열 머리에 놓으면
 *    그 열은 행마다 다른 것을 뜻하게 되고, 그건 표가 아니라 표 모양의 목록이다.
 */
function sharedMetricLabels(view: FeatureView): string[] {
  const first = view.items[0]?.metrics;
  if (!first || first.length === 0) return [];
  const labels = first.map((metric) => metric.label);
  const same = view.items.every(
    (item) =>
      item.metrics?.length === labels.length
      && item.metrics.every((metric, index) => metric.label === labels[index]),
  );
  return same ? labels : [];
}

/**
 * 헤드라인 + 지표 타일 + 주석 — **숫자가 무엇인지 말하는 층**.
 *
 * 🔴 마진 화면이 자기 본문을 직접 그리게 되면서(PLAN_56 Phase 2) 이 구획이
 *    통째로 사라졌다. *"제외된 비용 — 인건비·임대료·…"* 가 없어진다는 것은
 *    **인건비가 빠진 값을 "마진" 이라고만 부르는 화면**이 된다는 뜻이다.
 *    데모 spec 2건이 그것을 잡았다(세 갈래 중 *앱이 사실을 잃음*).
 *
 * 🔒 그래서 본문을 갈아 끼우는 화면도 **이 컴포넌트는 그대로 쓴다.**
 *
 * ⚠️ `headline` 을 넘기면 백엔드 헤드라인 대신 그것을 쓴다. 자기 본문을 직접 그리는
 *    화면에서는 백엔드 헤드라인이 **아래 구획의 제목과 같은 말**이 되기 때문이다 —
 *    마진 화면이 `메뉴별 마진` 을 요약 카드와 표에 두 번 적고 있었다(실측 2026-08-25).
 *    같은 문장이 두 번 뜨면 위 카드가 메뉴 목록인 줄 알고 읽게 된다.
 */
export function FeatureViewNotes({
  view,
  headline,
}: {
  view: FeatureView;
  headline?: string;
}) {
  const tiles = view.notes.filter((note) => note.tile);
  const prose = view.notes.filter((note) => !note.tile);
  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">{headline ?? view.headline}</p>
      {view.status === 'insufficient' && view.reasons.length > 0 && (
        <ul className="gate-list">
          {view.reasons.map((reason) => (
            <li key={reason} className="gate-row" data-unlocked={false}>
              <div>
                <span className="reg-hint">{BLOCKED} {reason}</span>
              </div>
            </li>
          ))}
        </ul>
      )}
      {/*
        🔒 **타일이 하나도 없으면 격자를 만들지 않는다.** 빈 격자는 보이지 않는 여백만
           남기고, 그것이 쌓인 것이 운영 허브의 대량 여백이었다.
      */}
      {tiles.length > 0 && (
        <StatGrid>
          {tiles.map((note) => (
            <Stat key={note.label} label={note.label} value={note.value} />
          ))}
        </StatGrid>
      )}
      {prose.map((note) => (
        <p key={note.label} className="pending-wiring-owner">
          <b>{note.label}</b> — {note.value}
        </p>
      ))}
    </section>
  );
}

export function FeatureViewPanel({ view }: { view: FeatureView }) {
  const metricLabels = sharedMetricLabels(view);
  return (
    <>
      <FeatureViewNotes view={view} />

      {/*
        🔴 **수치가 배지 문자열에 뭉쳐 있었다** (PLAN_55 Phase C5·C6 · 실측 2026-08-25).
           `/store/margin` 은 메뉴 12행이 전부 `정상 · 302,400원 · 68.6%` 라는 한 덩어리
           배지였다. 그러면 매출도 마진율도 **세로로 비교되지 않는다** — 12개 중 어느
           것이 나쁜지 눈으로 못 고른다. 정본 W-MARGIN 은 메뉴별 **표**다.

        🔒 이 컴포넌트 하나가 기능 화면 **6장**(마진·재고·지원사업·문의·사고·캠페인)을
           그린다. 여기를 바꾸면 여섯이 함께 따라온다 — 화면마다 표를 따로 만들면
           그중 하나는 반드시 빠진다.
      */}
      {view.items.length > 0 && (
        <DataTable
          caption={view.headline}
          columns={[
            { key: 'what', header: '항목' },
            // 🔒 수치 열은 **목록 전체가 같은 라벨을 실을 때만** 생긴다(`metricLabels`).
            //    항목마다 라벨이 다르면 열이 성립하지 않으므로 배지로 떨어진다.
            ...metricLabels.map((labelText) => ({
              key: `m:${labelText}`,
              header: labelText,
              align: 'right' as const,
              numeric: true,
              width: '132px',
            })),
            { key: 'state', header: '상태', align: 'right', width: metricLabels.length ? '132px' : '232px' },
          ]}
          rows={view.items.map((item) => ({
            // 🔴 키는 `item.id` 다. 제목을 쓰면 F08·F09 처럼 제목이 종류 라벨인 목록에서
            //    같은 종류 두 건이 **키 중복**을 만든다.
            id: item.id,
            cells: {
              what: (
                <>
                  {/* 🔒 링크가 있을 때만 누를 수 있게 한다 — 갈 곳 없는 링크는 404 가 되고
                      그것은 없는 것보다 나쁘다. */}
                  {item.href ? (
                    <b>
                      <Link href={item.href}>{item.title}</Link>
                    </b>
                  ) : (
                    <b>{item.title}</b>
                  )}
                  {item.meta && <small className="tbl-sub">{item.meta}</small>}
                  {/* 🔒 **레포 밖으로 나가는 링크**는 `Link` 가 아니라 `a` 다.
                      `target="_blank"` 에는 `rel="noopener noreferrer"` 를 함께 단다 —
                      없으면 새 탭이 `window.opener` 로 이 페이지를 조작할 수 있다. */}
                  {/*
                    🔴 세 줄이 전부 `공고 원문 보기` 였고 목적지는 서로 다른 외부 URL
                       이었다(리뷰 A-21). 그리고 **새 창으로 열린다는 말이 어디에도 없었다**
                       (A-25) — 돌아올 곳을 잃었다고 느끼는 자리다.
                    🔒 보이는 글자는 그대로 두고, 접근 이름과 화면낭독 전용 문구에 둘 다 담는다.
                  */}
                  {item.sourceLink && (
                    <a
                      className="tbl-sub feature-item-source"
                      href={item.sourceLink.href}
                      target="_blank"
                      rel="noopener noreferrer"
                      aria-label={`${item.title} — ${item.sourceLink.label} (새 창)`}
                    >
                      {item.sourceLink.label}
                      <span className="sr-only"> (새 창)</span>
                    </a>
                  )}
                  {/* 🔒 근거 줄은 **행 안쪽**에 둔다 (PLAN_54 C8 Phase 2). 수치 옆에 붙이면
                      좁은 화면에서 수치를 밀어내고, 그 밀림은 잘림으로 나타나 아무 센서도
                      잡지 못한다 — 375px 폼에서 이미 겪은 모양이다. */}
                  {item.lines && item.lines.length > 0 && (
                    <dl className="tbl-sub feature-item-lines">
                      {item.lines.map((line) => (
                        <div key={`${line.label}:${line.value}`}>
                          <dt>{line.label}</dt>
                          <dd>{line.value}</dd>
                        </div>
                      ))}
                    </dl>
                  )}
                </>
              ),
              // 🔒 수치 칸. 열이 없으면(`metricLabels` 가 빈 배열) 이 항목들도 안 만들어진다.
              ...Object.fromEntries(
                (item.metrics ?? [])
                  .filter((metric) => metricLabels.includes(metric.label))
                  .map((metric) => [`m:${metric.label}`, metric.value]),
              ),
              /*
                🔒 **배지 글자는 두 갈래다.**

                - 수치 열이 없으면 `item.detail` 그대로다. 이 필드는 화면마다 뜻이 다르고
                  (지원사업·문의는 상태어 `완료`·`참고`), 상태어를 자릿수 정렬 열에 넣으면
                  정렬이 글자에 걸리고 `완료` 배지의 색이 사라진다.
                - 수치 열이 생겼으면 **상태어만** 남긴다. `정상 · 302,400원 · 68.6%` 를
                  그대로 두면 같은 숫자가 한 행에 **두 번** 나오고, 열을 만든 이유가 사라진다.

                🔒 배지를 통째로 지우지는 않는다 — 색만 남으면 색각 이상 사용자에게 상태가
                   사라진다. 그래서 `TONE_TEXT` 가 있다.
              */
              state:
                metricLabels.length > 0 ? (
                  <span className={`state-badge ${TONE_CLASS[item.tone]}`} data-tone={item.tone}>
                    {TONE_TEXT[item.tone]}
                  </span>
                ) : item.detail ? (
                  <span className={`state-badge ${TONE_CLASS[item.tone]}`} data-tone={item.tone}>
                    {item.detail}
                  </span>
                ) : null,
            },
            // 🔒 막힌 항목은 행 자체도 "열림"으로 표시하지 않는다 — 배지만 고치고 행이
            //    그대로 초록으로 남으면 목록을 훑는 눈이 먼저 속는다.
            locked: item.tone === 'blocked',
          }))}
        />
      )}
    </>
  );
}
