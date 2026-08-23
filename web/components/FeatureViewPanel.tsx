import Link from 'next/link';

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
 * 기능 5+ 상세 화면의 공통 본문 (PLAN_49 M4).
 *
 * 🔒 **`insufficient` 와 `empty` 를 다르게 그린다.** 둘 다 목록이 비지만 사용자가 할 일이
 *    정반대다 — 하나는 **입력을 채워야** 열리고, 하나는 **기다리면** 된다. 같은 회색 빈
 *    화면으로 그리면 그 차이가 사라지고, 점주는 채워야 할 것을 기다린다.
 */
export function FeatureViewPanel({ view }: { view: FeatureView }) {
  return (
    <>
      <section className="pending-wiring">
        <p className="pending-wiring-what">{view.headline}</p>
        {view.status === 'insufficient' && view.reasons.length > 0 && (
          <ul className="gate-list">
            {view.reasons.map((reason) => (
              <li key={reason} className="gate-row" data-unlocked={false}>
                <div>
                  <span className="reg-hint">🔒 {reason}</span>
                </div>
              </li>
            ))}
          </ul>
        )}
        {view.notes.map((note) => (
          <p key={note.label} className="pending-wiring-owner">
            <b>{note.label}</b> — {note.value}
          </p>
        ))}
      </section>

      {view.items.length > 0 && (
        <ul className="gate-list">
          {view.items.map((item) => (
            // 🔒 `data-unlocked` 도 뜻을 따라간다 — 막힌 항목을 "열림"으로 표시하면
            //    배지만 고치고 행 스타일은 그대로 초록으로 남는다.
            // 🔴 키는 `item.id` 다. 예전에는 제목을 썼는데, F08·F09 목록은 제목이
            //    종류 라벨이라 같은 종류 두 건이 오면 **키가 중복**된다.
            <li key={item.id} className="gate-row" data-unlocked={item.tone !== 'blocked'}>
              <div>
                {/* 🔒 링크가 있을 때만 누를 수 있게 한다 — 갈 곳이 없는 링크는
                    누르면 404 가 되고, 그것은 없는 것보다 나쁘다. */}
                {item.href ? (
                  <Link href={item.href}>
                    <b>{item.title}</b>
                  </Link>
                ) : (
                  <b>{item.title}</b>
                )}
                {item.meta && <small className="reg-hint"> {item.meta}</small>}
                {/* 🔒 근거 줄은 **행 안쪽**에 둔다 (PLAN_54 C8 Phase 2). 배지 옆에 붙이면
                    좁은 화면에서 배지를 밀어내고, 그 밀림은 잘림으로 나타나 아무 센서도
                    잡지 못한다 — 이 레포가 375px 폼에서 이미 겪은 모양이다. */}
                {/* 🔒 **레포 밖으로 나가는 링크**는 `Link` 가 아니라 `a` 다 (C9 Phase 3).
                    `target="_blank"` 에는 `rel="noopener noreferrer"` 를 함께 단다 —
                    없으면 새 탭이 `window.opener` 로 이 페이지를 조작할 수 있다. */}
                {item.sourceLink && (
                  <a
                    className="reg-hint feature-item-source"
                    href={item.sourceLink.href}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {item.sourceLink.label}
                  </a>
                )}
                {item.lines && item.lines.length > 0 && (
                  <dl className="reg-hint feature-item-lines">
                    {item.lines.map((line) => (
                      <div key={`${line.label}:${line.value}`}>
                        <dt>{line.label}</dt>
                        <dd>{line.value}</dd>
                      </div>
                    ))}
                  </dl>
                )}
              </div>
              {item.detail && (
                <span className={`state-badge ${TONE_CLASS[item.tone]}`} data-tone={item.tone}>
                  {item.detail}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
