'use client';

import { useEffect, useState } from 'react';

/**
 * **적던 것을 잃지 않는다** (PLAN_59 Phase 6 · 리뷰 A-16).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * `/support` 문의 폼에 제목·본문을 채우고 새로고침하면 두 칸 다 빈 문자열이 된다
 * (`beforeVals: ["리뷰 입력 보존 테스트","두 번째 칸 내용"]` → `afterVals: ["",""]`).
 * 다른 화면으로 갔다가 뒤로가기로 돌아와도 같다. 나가기 전 확인(`beforeunload`)도 없다.
 * 문의 본문은 **자유 서술**이라 길게 적은 것을 통째로 잃는다.
 *
 * ## 🔒 왜 `beforeunload` 가 아닌가
 *
 * 브라우저는 우리가 넣은 문장을 무시하고 자기 문구를 띄운다 — *"변경 사항이 저장되지
 * 않을 수 있습니다"* 는 무엇을 잃는지 말하지 못한다. 게다가 **뒤로가기(SPA 이동)에는
 * 걸리지도 않는다.** 잃지 않게 만드는 편이 묻는 것보다 낫다.
 *
 * ## ⚠️ 무엇을 보관하지 않는가
 *
 * 🔒 **금액·수량 같은 숫자 칸은 대상이 아니다.** 되돌아왔을 때 옛 숫자가 남아 있으면
 *    그것을 **오늘 값으로 착각해 그대로 제출**할 수 있다 — 자유 서술은 다시 쓰는 것이
 *    비용이지만 숫자는 틀리는 것이 비용이다.
 * 🔒 `sessionStorage` 다. 탭을 닫으면 사라진다 — 어제 쓰다 만 문의가 오늘 아침에
 *    되살아나면 그건 복원이 아니라 이상한 초기 상태다.
 * 🔒 제출에 성공하면 **호출자가 `clear()` 를 부른다.** 안 부르면 보낸 글이 다음 방문에
 *    다시 떠서 두 번 보낸 것처럼 보인다.
 */
export function useDraft(
  key: string,
  initial = '',
): [string, (next: string) => void, () => void] {
  const [value, setValue] = useState(initial);
  /*
    🔒 **첫 렌더에서 읽지 않는다.** 서버 렌더에는 `sessionStorage` 가 없으므로 초기값이
       달라져 하이드레이션이 어긋난다 — 그 결과는 오류가 아니라 **조용한 미하이드레이션**
       이고, 그때 입력은 DOM 에만 남고 React 에 닿지 않는다(이 레포가 한 번 겪은 자리다).
  */
  useEffect(() => {
    const saved = sessionStorage.getItem(`draft:${key}`);
    if (saved) setValue(saved);
  }, [key]);

  return [
    value,
    (next: string) => {
      setValue(next);
      // 🔒 빈 값은 지운다 — 빈 문자열을 저장하면 초기값을 덮어쓴다.
      if (next) sessionStorage.setItem(`draft:${key}`, next);
      else sessionStorage.removeItem(`draft:${key}`);
    },
    () => {
      setValue(initial);
      sessionStorage.removeItem(`draft:${key}`);
    },
  ];
}
