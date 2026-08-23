import Link from 'next/link';

import type { CaseDetail } from '@/lib/case-detail';

/**
 * 사고·문의 **상세** 본문 (PLAN_54 C7 Phase 2).
 *
 * 🔒 **한계 목록을 접거나 숨기지 않는다.** 상세는 점주가 "이제 뭘 해야 하나" 를 정하는
 *    자리고, 그 판단은 *시스템이 무엇을 안 하는지*를 알아야 옳게 선다.
 */
export function CaseDetailPanel({ detail, back }: { detail: CaseDetail; back: string }) {
  return (
    <>
      <section className="pending-wiring">
        <p className="pending-wiring-what">
          {detail.kind} · {detail.state}
        </p>
        {detail.facts.map((item) => (
          <p key={item.label} className="pending-wiring-owner">
            <b>{item.label}</b> — {item.value}
          </p>
        ))}
      </section>

      {detail.timeline.length > 0 && (
        <section className="pending-wiring">
          <p className="pending-wiring-what">기록</p>
          <ul className="gate-list">
            {detail.timeline.map((entry) => (
              <li key={`${entry.label}-${entry.value}`} className="gate-row" data-unlocked>
                <div>
                  <b>{entry.value}</b>
                  <small className="reg-hint"> {entry.label}</small>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="pending-wiring">
        <p className="pending-wiring-what">이 화면이 하지 않는 일</p>
        <ul className="gate-list">
          {detail.limits.map((limit) => (
            <li key={limit} className="gate-row" data-unlocked={false}>
              <div>
                <span className="reg-hint">🔒 {limit}</span>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <p className="pending-wiring-owner">
        <Link href={back}>← 목록</Link>
      </p>
    </>
  );
}
