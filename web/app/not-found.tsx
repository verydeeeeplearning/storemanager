import Link from 'next/link';

import { failureCopy } from '@/lib/error-surface';

/**
 * `G2` 404 — 없는 경로 (스토리보드 `G2` 3갈래 중 "사라진 자원").
 *
 * 🔒 **재시도를 권하지 않는다.** 없는 주소는 다시 눌러도 없다. `stale` 판정이 그 규칙을
 *    이미 담고 있으므로 문구를 여기서 새로 쓰지 않는다 — 새로 쓰면 판정과 문구가 두 곳이
 *    되고, 언젠가 한쪽만 바뀐다.
 */
export default function NotFound() {
  const copy = failureCopy('stale');

  return (
    <main className="error-boundary">
      <section className="deep-state deep-state--blocked">
        <p className="deep-state-title">{copy.title}</p>
        <p className="deep-state-hint">{copy.what}</p>
        <p className="deep-state-actions">
          {copy.actions.map((action) => (
            <Link key={action.href} className="deep-state-action" href={action.href}>
              {action.label}
            </Link>
          ))}
        </p>
      </section>
    </main>
  );
}
