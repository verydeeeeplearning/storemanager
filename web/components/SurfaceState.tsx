import Link from 'next/link';

import { failureCopy, type FailureCopy, type FailureKind } from '@/lib/error-surface';
import { gatedFeatureNotice } from '@/lib/feature-flags';
import type { OpsLoad } from '@/lib/ops-deep';

/**
 * **구획 하나의 비-정상 상태** — 로딩 · 게이트 · 실패를 한 뼈대로 (PLAN_59 Phase 5).
 *
 * ## 🔴 무엇이 있었나 (리뷰 실측 2026-08-26)
 *
 * | | 실측 |
 * |---|---|
 * | 게이트(503)와 장애(500)가 **글자 하나 다르지 않은** 화면 | 11곳 중 **9곳** (B-02) |
 * | 실패 시 live region | 로딩 1 → 실패 **0** (B-03) |
 * | 실패를 그리는 색 | `--st-wait-*`(🟠 **대기**) 7화면 (B-04) |
 * | 같은 500 의 시각 처리 / 가능한 행동 | **4가지 / 3가지** (B-05) |
 * | 로딩 표시 | `aria-busy` 0 · 진행 표시 0 · 12px 회색 한 줄 (B-11) |
 *
 * 🔒 **판정 기계는 이미 다 있었다.** `classifyFailure` 가 7종으로 나누고 `failureCopy` 가
 *    문구·출구·`retryable` 까지 준다. 없던 것은 **그 값을 그리는 곳**이다 — `retryable` 을
 *    읽어 재시도를 그리는 production 코드가 **0곳**이었다. 화면마다 자기 `Load` 타입을
 *    따로 만들어 403 말고는 전부 `failed` 하나로 접었기 때문이다.
 *
 * ## 🔒 재시도 경로는 **선택이 아니다**
 *
 * `onRetry` 를 optional 로 두면 안 넘긴 화면에서 재시도 버튼이 **조용히 사라진다** —
 * 타입도 테스트도 아무 말을 안 한다([[hard-fail-default-needs-a-supplier]]). 그래서 둘 중
 * **하나는 반드시** 넘겨야 하는 합타입으로 못박는다:
 *
 * | 넘기는 것 | 쓰는 자리 |
 * |---|---|
 * | `onRetry` | 클라이언트에서 다시 부를 수 있는 화면 (`'use client'` + `reload()`) |
 * | `retryHref` | 서버에서 그리는 화면 — 같은 주소를 다시 요청하는 것이 곧 재시도다 |
 *
 * ⚠️ **게이트에는 어느 쪽도 그리지 않는다.** 플래그가 꺼진 동안에는 몇 번을 눌러도 같은
 *    화면이다. 그 판단은 여기서 하지 않고 `failureCopy(...).retryable` 을 따른다 —
 *    판정을 두 곳에 적으면 언젠가 한쪽만 바뀐다.
 */

export type SurfaceLoad = { kind: 'loading' } | Exclude<OpsLoad<unknown>, { kind: 'ok' }>;

/**
 * 실패 7종을 **색조 3종**으로 줄인다 — `DeepSurfaceState` 와 같은 표를 쓴다.
 *
 * 🔒 종류마다 색을 주면 CSS 가 7벌이 되고 그중 하나는 반드시 정의를 빠뜨린다. 사용자가
 *    구분해야 하는 것은 색이 아니라 **다음 행동**이고, 그것은 문구와 버튼이 말한다.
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

type RetryPath =
  | { onRetry: () => void; retryHref?: never }
  | { retryHref: string; onRetry?: never };

export type SurfaceStateProps = RetryPath & {
  readonly load: SurfaceLoad;
  /**
   * 로딩 중 읽어 줄 문장 — 화면마다 다르다(*"업무를 불러오는 중입니다."*).
   *
   * ⚠️ **로딩 문구를 이 컴포넌트가 지어내지 않는다.** 무엇을 불러오는지는 화면이 안다.
   *    여기서 *"불러오는 중입니다"* 하나로 통일하면 어느 구획이 아직인지 알 수 없다.
   */
  readonly busyLabel: string;
};

export function SurfaceState({ load, busyLabel, onRetry, retryHref }: SurfaceStateProps) {
  if (load.kind === 'loading') {
    /*
      🔒 **로딩과 실패가 같은 자리에서 서로를 대체한다.** 종전에는 로딩만 `role="status"`
         를 달고 실패는 `role` 없는 `<p>` 라 live region 이 1 → 0 으로 떨어졌다 —
         화면을 보지 않는 사용자는 *"불러오는 중"* 을 들은 뒤 **아무 소리도 못 듣고**
         영원히 기다린다(WCAG 2.2 AA 4.1.3).
      🔒 `aria-busy` 는 컨테이너에 건다 — 리뷰가 잰 11화면 전부 0건이었다.
    */
    return (
      <p
        className="surface-state--busy"
        data-surface-state="loading"
        role="status"
        aria-busy="true"
      >
        {busyLabel}
      </p>
    );
  }

  const kind: FailureKind = load.kind === 'gated' ? 'gated' : load.reason;
  const copy: FailureCopy =
    load.kind === 'gated'
      ? failureCopy('gated', gatedFeatureNotice(load.flag))
      : failureCopy(load.reason);

  return (
    <section
      className={`deep-state deep-state--${TONE[kind]}`}
      data-surface-state={kind === 'gated' ? 'gated' : 'failed'}
      role="alert"
    >
      <p className="deep-state-title">{copy.title}</p>
      <p className="deep-state-hint">{copy.what}</p>
      <p className="deep-state-actions">
        {copy.retryable
          && (onRetry ? (
            <button className="button secondary" type="button" onClick={onRetry}>
              다시 불러오기
            </button>
          ) : (
            <Link className="button secondary" href={retryHref}>
              다시 불러오기
            </Link>
          ))}
        {copy.actions.map((action) => (
          <Link key={action.href} className="deep-state-action" href={action.href}>
            {action.label}
          </Link>
        ))}
      </p>
    </section>
  );
}
