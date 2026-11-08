'use client';

import { useEffect } from 'react';
import { registerLeaveGuard } from './leave-guard';

/**
 * **채워 놓고 나가려 하면 한 번 묻는다** (PLAN_59 Phase 6 · 리뷰 A-16).
 *
 * ## 🔒 왜 여기서는 보관이 아니라 경고인가
 *
 * `/support` 문의는 **자유 서술**이라 잃는 것이 비용이고, 되살아난 초안이 틀릴 일이
 * 없으므로 `sessionStorage` 로 보관한다(`SupportInquiry.tsx`). 원가 직접입력은 반대다 — 되살아난 **금액**은 오늘
 * 값처럼 보이고, 그대로 제출하면 틀린 마진이 기록된다. 다시 쓰는 비용보다 **조용히
 * 틀리는 비용**이 크다.
 *
 * ## ⚠️ 이것이 덮지 못하는 것
 *
 * 상단 매장 전환은 공통 leave guard에도 등록해 보호한다.
 * `beforeunload` 는 **새로고침·탭 닫기·주소 이동**에만 걸린다. 앱 안에서 좌측 레일을 눌러
 * 옮기는 것(클라이언트 이동)은 브라우저 사건이 아니므로 **걸리지 않는다.** 그 자리를
 * 막는 안정된 API 가 App Router 에 아직 없다 — 지어내서 반쯤 막는 대신 여기까지라고
 * 적어 둔다. 리뷰가 재현한 절차(`F5`)는 덮인다.
 *
 * ⚠️ 브라우저는 우리가 넣은 문장을 **무시하고** 자기 문구를 띄운다. 그래서 무엇을 잃는지는
 *    화면에도 함께 적어야 한다 — 이 훅만으로는 사용자가 무엇을 잃는지 모른다.
 */
export function useUnsavedGuard(dirty: boolean): void {
  useEffect(() => {
    if (!dirty) return;
    const release = registerLeaveGuard(() => '작성 중인 내용이 있습니다. 매장을 바꾸면 초기화됩니다. 계속할까요?');
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      // 🔒 표준이 요구하는 형태다. 값 자체는 어느 브라우저도 보여 주지 않는다.
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => { release(); window.removeEventListener('beforeunload', onBeforeUnload); };
  }, [dirty]);
}
