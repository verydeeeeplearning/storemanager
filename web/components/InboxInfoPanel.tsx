import type { BriefingScope } from '@/lib/briefing-scope';
import { autoClosedSentence, foldedSentence, scopeSentence } from '@/lib/briefing-scope';

/**
 * 알림함 "정보" 칸 (PLAN_54 C1 Phase 1).
 *
 * 🔴 **왜 컴포넌트로 떼어냈나.** 이 칸이 `/today` 와 정면으로 충돌하는 문장을 말하고
 *    있었는데(정상 매장 수를 9와 12로 다르게 셌다), 페이지가 `async` 서버 컴포넌트라
 *    렌더 테스트로 붙잡을 수가 없었다 — 그래서 어긋남을 **두 화면을 나란히 눈으로 봐야**
 *    발견할 수 있었다.
 *
 * 🔒 셈은 하지 않는다. `BriefingScope` 를 받기만 한다 — 여기서 다시 세는 순간
 *    "한 함수에서 나온다" 가 깨진다.
 */
export function InboxInfoPanel({ scope }: { scope: BriefingScope | null }) {
  return (
    <section className="inbox-section" aria-labelledby="inbox-info">
      <h2 id="inbox-info">정보</h2>
      {scope === null ? (
        <p className="reg-hint">정상 운영 요약을 확인하지 못했습니다.</p>
      ) : (
        <>
          <p className="reg-hint">{foldedSentence(scope) ?? '접어 둔 항목은 없습니다.'}</p>
          <p className="reg-hint">{scopeSentence(scope)}</p>
          {autoClosedSentence(scope) && <p className="reg-hint">{autoClosedSentence(scope)}</p>}
        </>
      )}
    </section>
  );
}
