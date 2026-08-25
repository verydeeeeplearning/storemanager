'use client';

/**
 * 우측 상세 패널 (PLAN_55 Phase C10 · 정본 `.dpane` / `.dov`).
 *
 * 정본 웹 26화면 중 **8화면이 master-detail** 이다 — 목록에서 하나를 고르면 옆에서 근거·
 * 실행 이력·조치가 함께 보인다. 그것이 `41` §2 가 웹에 *"대량·정밀 작업"* 을 위임한 이유고,
 * 우리에게는 **0개**였다(실측 2026-08-25).
 *
 * 🔒 **폭을 스스로 잡지 않는다.** 존재만 `data-pane="detail"` 로 알리고 컬럼 배치는
 *    `.pos-shell[data-detail='true']` 가 정한다. 패널이 제 폭을 잡으면 레일·본문과 합이
 *    맞지 않아 가로 스크롤이 생기는데, PoS 에서 가로 스크롤은 결함이다(`_설계브리프` §3.1).
 *
 * 🔒 **좁은 프리셋에서는 전체화면 전환이다.** 1024·1280 에는 상주할 폭이 없다. 정본이
 *    같은 판단을 하고(`.dov` — 상세 패널이 없는 프리셋의 전체화면 전환) 기본은 닫힘이다.
 *    기본이 열림이면 좁은 화면에서 목록이 처음부터 가려진다.
 *
 * 🔒 **내용이 없으면 아무것도 그리지 않는다.** 빈 컬럼이 서면 본문이 그만큼 좁아지는데
 *    사용자는 그 자리가 무엇인지 알 수 없다 — 안내조차 없는 빈 면은 고장으로 읽힌다.
 */

import { useState, type ReactNode } from 'react';

export function DetailPane({
  title,
  children,
}: {
  title: string;
  /** 없으면(`null`·`undefined`·`false`) 패널 자체를 그리지 않는다. */
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  if (children === null || children === undefined || children === false) return null;

  return (
    <aside className="pos-detail" data-pane="detail" data-open={open} aria-label={title}>
      {/* 🔒 여닫이는 **좁은 프리셋에서만** 보인다(CSS). FHD 는 상주라 누를 것이 없다.
          🔒 닫는 길은 헤더의 `닫기` **하나뿐**이다 — 여기서도 닫게 하면 같은 이름의
             버튼이 둘이 되고, 스크린리더 사용자는 어느 것이 무엇인지 구별할 수 없다. */}
      {!open && (
        <button
          type="button"
          className="pos-detail-toggle"
          onClick={() => setOpen(true)}
          aria-expanded={false}
        >
          상세 열기
        </button>
      )}
      <div className="pos-detail-head">
        <h2>{title}</h2>
        <button type="button" className="pos-detail-close" onClick={() => setOpen(false)}>
          닫기
        </button>
      </div>
      <div className="pos-detail-body">{children}</div>
    </aside>
  );
}
