'use client';

import { useEffect, useRef, type ReactNode } from 'react';

/**
 * 인라인 확인 블록 — `role="alertdialog"` 의 **유일한 임자** (PLAN_59 Phase 9 · 리뷰 D-12).
 *
 * 🔴 실측: `role="alertdialog"` 를 선언한 `<section>` 이 둘 있었는데 **둘 다 나타날 때
 *    포커스를 받지 않았다.** `alertdialog` 은 `alert` 과 달리 암묵적 live 영역이 아니라
 *    *"포커스를 받는다"* 는 전제로 안내되는 역할이라, 포커스가 안 가면 화면 낭독기에는
 *    **아무 일도 일어나지 않은 것**이 된다. 폼 바로 뒤에 인라인으로 렌더되므로 사용자는
 *    앞으로 Tab 을 눌러야 그것이 떴다는 걸 알게 된다(WCAG 2.2 A 4.1.2).
 *
 * ⚠️ **리뷰는 하나만 찾았다** — `/onboarding` 의 유사 매장 확인. 다른 하나(`ApprovalQueue`
 *    의 일괄 결정 확인)는 실제로 띄우려면 승인을 눌러야 해서 그 회차에 닿지 못했다.
 *    같은 결함이 둘이었고, 그래서 **문서가 아니라 임자를 만든다** — 셋째가 생겨도
 *    `alert-dialog.test.ts` 가 이 컴포넌트를 거치지 않은 것을 잡는다.
 *
 * 🔒 **`aria-modal` 은 달지 않는다.** 이 블록들은 포커스를 가두지 않고 뒤 내용을 감추지도
 *    않는 **인라인** 확인이다. `aria-modal="true"` 는 낭독기에게 *"이 밖은 없는 셈 치라"*
 *    고 말하는 것이라, 사실이 아닌 것을 선언하면 그 밖의 내용이 통째로 안 읽힌다.
 *
 * 🔒 **`onDismiss` 가 없으면 `Esc` 도 없다.** 두 선택지가 모두 결과를 만드는 확인
 *    (예: *"같은 매장이다"* / *"별도 매장이다"*)에서는 **안전한 취소가 존재하지 않는다.**
 *    그럴 때 `Esc` 에 아무 답이나 태우면 사용자가 고르지 않은 답이 실행된다 —
 *    없는 편이 낫다. 있는 곳(`그만두기`)에만 넘긴다.
 */

export function AlertDialogSection({
  className,
  label,
  labelledBy,
  onDismiss,
  children,
}: {
  className: string;
  /** `aria-label` — 제목 요소가 따로 없을 때. */
  label?: string;
  /** `aria-labelledby` — 블록 안 제목의 id. */
  labelledBy?: string;
  /** 안전한 취소가 있을 때만 넘긴다. 넘기면 `Esc` 가 그것을 부른다. */
  onDismiss?: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLElement>(null);

  useEffect(() => {
    // 나타나는 순간 한 번만. `tabIndex={-1}` 이라 탭 순서를 바꾸지는 않는다.
    ref.current?.focus();
  }, []);

  useEffect(() => {
    if (!onDismiss) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onDismiss();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onDismiss]);

  return (
    <section
      ref={ref}
      className={className}
      role="alertdialog"
      aria-label={label}
      aria-labelledby={labelledBy}
      tabIndex={-1}
    >
      {children}
    </section>
  );
}
