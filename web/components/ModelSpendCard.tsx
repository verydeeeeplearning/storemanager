import { Stat, StatGrid } from '@/components/ui/primitives';
import { modelSpendLabel } from '@/lib/model-spend';

/**
 * 이번 달 모델 비용 한 칸 (PLAN_70 Phase 2 선행 P1).
 *
 * 구 `[surface]` 의 `agent-ops` 화면(Run inspector)에만 있던 칸을 새 셸로 옮긴 것이다.
 * 자동 처리 권한 화면(`/settings/policy`)에 둔 이유는 이 값이 테넌트 정책 블록
 * (`tenant_policy_quota`)의 일부이고, 에이전트가 자동으로 쓴 모델 비용은 *"어디까지 자동으로
 * 맡길지"* 를 정할 때 함께 보는 숫자이기 때문이다.
 *
 * 🔴 **`null` 이면 `0원` 이 아니라 `집계 없음` 이다.** `usageKrw` 를 라벨 함수에 반드시
 *    통과시킨다. 없는 값을 `0원` 으로 그리면 *"아직 안 썼다"* 로 읽혀 집계 부재가 정상처럼
 *    보인다. 시험: `ModelSpendCard.test.tsx`, `test_monthly_budget_accounting.py`.
 */
export function ModelSpendCard({ usageKrw }: { usageKrw: number | null | undefined }) {
  return (
    <section className="hub-summary" aria-label="이번 달 모델 비용">
      <StatGrid>
        <Stat label="이번 달 모델 비용" value={modelSpendLabel(usageKrw)} />
      </StatGrid>
    </section>
  );
}
