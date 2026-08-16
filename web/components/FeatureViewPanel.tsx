import type { FeatureView } from '@/lib/feature-views';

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
            <li key={item.title} className="gate-row" data-unlocked>
              <div>
                <b>{item.title}</b>
              </div>
              {item.detail && <span className="state-badge state-badge--done">{item.detail}</span>}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
