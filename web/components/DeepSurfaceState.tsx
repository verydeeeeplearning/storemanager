import { gatedFeatureNotice } from '@/lib/feature-flags';
import type { OpsLoad } from '@/lib/ops-deep';

/**
 * 심화 표면의 **비-정상 상태** 렌더 (PLAN_49 M4).
 *
 * 🔒 **"준비 중"과 "못 불러옴"을 같은 문구로 쓰지 않는다.** 게이트는 다시 시도해도
 *    열리지 않으므로 재시도를 권하면 안 되고, 장애는 다시 시도하면 열릴 수 있으므로
 *    "준비 중"이라고 하면 안 된다. 두 문구가 섞이면 어느 쪽이든 사용자가 헛수고한다.
 */

export function DeepSurfaceState({ load }: { load: Exclude<OpsLoad<unknown>, { kind: 'ok' }> }) {
  if (load.kind === 'gated') {
    return (
      <section className="deep-state deep-state--gated">
        <p className="deep-state-title">{gatedFeatureNotice(load.flag)}</p>
        {/* 🔒 재시도를 권하지 않는다 — 플래그가 꺼진 동안에는 성공하지 않는다. */}
        <p className="deep-state-hint">준비되는 대로 이 화면에서 바로 쓸 수 있습니다.</p>
      </section>
    );
  }
  return (
    <section className="deep-state deep-state--unavailable">
      <p className="deep-state-title">지금은 불러오지 못했습니다.</p>
      <p className="deep-state-hint">
        잠시 후 다시 시도해 주세요. 화면이 비어 있는 것과 자료가 없는 것은 다릅니다 —
        여기에는 숫자를 채워 넣지 않습니다.
      </p>
    </section>
  );
}
