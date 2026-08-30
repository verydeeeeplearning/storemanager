import { Stat, StatGrid } from '@/components/ui/primitives';
import { failureCopy } from '@/lib/error-surface';
import { gatedFeatureNotice } from '@/lib/feature-flags';
import type { OpsAreaMetrics } from '@/lib/ops-hub-metrics';

/**
 * 운영 영역 하나의 **실 지표 타일** (PLAN_56 Phase 7 · 피드백 P5).
 *
 * 🔴 허브는 영역마다 *"3건"* 하나만 말했다. 그런데 그 아래 화면들은 이미 이행률·법정
 *    제약·공석·급여 영향을 읽고 있었다 — 허브가 그것을 옮기지 않아서, 점주는 오늘 상태를
 *    알려면 세 화면을 다 열어야 했다.
 *
 * 🔒 **문구를 새로 쓰지 않는다.** 게이트·장애·인가 거부의 말은 `failureCopy` 와
 *    `gatedFeatureNotice` 가 소유한다(`DeepSurfaceState` 가 쓰는 것과 **같은 출처**) —
 *    화면마다 새로 쓰면 같은 상황을 두 화면이 다르게 말하기 시작한다.
 *
 * ⚠️ 그런데 `DeepSurfaceState` 를 **그대로 쓰지는 않았다.** 그쪽은 화면 하나가 통째로
 *    막혔을 때의 큰 블록이라, 허브 카드 셋에 나란히 놓으면 지표보다 실패가 커 보인다.
 *    여기서는 같은 문장을 **한 줄**로 줄인다.
 */
export function OpsAreaStats({ metrics }: { metrics: OpsAreaMetrics }) {
  if (metrics.kind !== 'ok') {
    const copy =
      metrics.kind === 'gated'
        ? failureCopy('gated', gatedFeatureNotice(metrics.flag))
        : failureCopy(metrics.reason);
    return <p className="reg-hint">{copy.what}</p>;
  }

  return (
    <StatGrid>
      {metrics.metrics.map((metric) => (
        <Stat
          key={metric.key}
          label={metric.label}
          value={metric.value}
          detail={metric.detail}
          tone={metric.tone}
        />
      ))}
    </StatGrid>
  );
}
