import Link from 'next/link';

import { failureCopy, type FailureCopy, type FailureKind } from '@/lib/error-surface';
import { gatedFeatureNotice } from '@/lib/feature-flags';
import type { OpsLoad } from '@/lib/ops-deep';

/**
 * 심화 표면의 **비-정상 상태** 렌더 (PLAN_49 M4 · `G2`).
 *
 * 🔒 **"준비 중"과 "못 불러옴"을 같은 문구로 쓰지 않는다.** 게이트는 다시 시도해도
 *    열리지 않으므로 재시도를 권하면 안 되고, 장애는 다시 시도하면 열릴 수 있으므로
 *    "준비 중"이라고 하면 안 된다.
 *
 * 🔴 **2026-08-17 — 그 규칙이 절반만 지켜지고 있었다.** 게이트는 갈랐지만 나머지를 전부
 *    `unavailable` 하나로 접어 **403 에도 401 에도** *"잠시 후 다시 시도해 주세요"* 를
 *    붙였다. 403 은 다시 시도해도 영원히 안 되고, 401 에 필요한 것은 재로그인이다.
 *    판정은 이제 `lib/error-surface` 한 곳이 한다.
 */

/**
 * 실패 7종을 **색조 3종**으로 줄인다.
 *
 * 🔒 종류마다 색을 주면 CSS 가 7벌이 되고, 그중 하나는 반드시 정의를 빠뜨린다 — 미정의
 *    클래스는 오류가 아니라 **스타일 없는 상자**로 조용히 렌더된다(`style-classes.test.ts`
 *    가 생긴 이유). 사용자가 구분해야 하는 것은 색이 아니라 **다음 행동**이고, 그것은
 *    문구와 버튼이 말한다.
 */
const TONE: Record<FailureKind, 'gated' | 'blocked' | 'transient'> = {
  gated: 'gated',
  signed_out: 'blocked',
  denied: 'blocked',
  stale: 'blocked',
  conflict: 'blocked',
  invalid: 'blocked',
  transient: 'transient',
};

export function DeepSurfaceState({ load }: { load: Exclude<OpsLoad<unknown>, { kind: 'ok' }> }) {
  const kind: FailureKind = load.kind === 'gated' ? 'gated' : load.reason;
  const copy: FailureCopy =
    load.kind === 'gated'
      ? failureCopy('gated', gatedFeatureNotice(load.flag))
      : failureCopy(load.reason);

  return (
    <section className={`deep-state deep-state--${TONE[kind]}`}>
      <p className="deep-state-title">{copy.title}</p>
      <p className="deep-state-hint">{copy.what}</p>
      {copy.actions.length > 0 && (
        <p className="deep-state-actions">
          {copy.actions.map((action) => (
            <Link key={action.href} className="deep-state-action" href={action.href}>
              {action.label}
            </Link>
          ))}
        </p>
      )}
    </section>
  );
}
