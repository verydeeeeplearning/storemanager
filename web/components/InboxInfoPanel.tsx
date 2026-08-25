import { CompositionBar } from '@/components/ui/charts';
import type { BriefingScope } from '@/lib/briefing-scope';
import { foldedSentence, scopeSentence } from '@/lib/briefing-scope';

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
 *
 * ## 구성 막대 (PLAN_56 Phase 6 — 피드백 P4·P7)
 *
 * 🔴 이 칸은 *"알림함에 정보가 너무 적다"* 는 지적을 받은 자리다. 그런데 문장을 더
 *    쓰는 것은 답이 아니다 — 이미 두 문장이 있고 **읽히지 않는 쪽**이 문제였다.
 *    같은 숫자를 **비율로** 보여 주면 `12곳 중 3곳` 이 눈으로 한 번에 들어온다.
 *
 * 🔒 **새 숫자를 만들지 않는다.** 막대의 두 조각은 `scopeSentence` 가 말하는 바로
 *    그 두 수다. 여기서 따로 계산하면 그림과 문장이 갈라질 수 있고, 그 어긋남은
 *    *둘 다 렌더에 성공하므로* 눈으로만 보인다.
 */
export function InboxInfoPanel({ scope }: { scope: BriefingScope | null }) {
  return (
    <section className="inbox-section" aria-labelledby="inbox-info">
      <h2 id="inbox-info">정보</h2>
      {scope === null ? (
        <p className="reg-hint">정상 운영 요약을 확인하지 못했습니다.</p>
      ) : (
        <>
          {/* 🔒 그림이 먼저, 문장이 그 다음 — 문장은 그림의 대체 표현이다.
              `CompositionBar` 는 합이 안 맞거나 전체가 0이면 **스스로 그리지 않는다.** */}
          <CompositionBar
            label="매장 확인 구성"
            total={scope.storeCount}
            unit="곳"
            parts={[
              { key: 'attention', label: '확인 필요', value: scope.attentionStoreCount, tone: 'wait' },
              { key: 'normal', label: '정상', value: scope.normalStoreCount, tone: 'done' },
            ]}
          />
          <p className="reg-hint">{foldedSentence(scope) ?? '접어 둔 항목은 없습니다.'}</p>
          <p className="reg-hint">{scopeSentence(scope)}</p>
        </>
      )}
    </section>
  );
}
