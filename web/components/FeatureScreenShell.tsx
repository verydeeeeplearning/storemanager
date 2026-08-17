import Link from 'next/link';
import { AppShell } from '@/components/AppShell';
import { DeepSurfaceState } from '@/components/DeepSurfaceState';
import { FeatureViewPanel } from '@/components/FeatureViewPanel';
import { GraceBanner } from '@/components/GraceBanner';
import { featureScreenOf, type FeatureId } from '@/lib/feature-screens';
import { loadFeatureView } from '@/lib/feature-server';
import type { FeatureView } from '@/lib/feature-views';
import { seoulToday } from '@/lib/ops-deep-server';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

/**
 * 기능 5+ 상세 화면의 공통 껍데기 (PLAN_49 M4).
 *
 * 여섯 화면이 같은 뼈대를 쓴다 — 매장 확인 → 로드 → 3상태 분기. 화면마다 복제하면 그중
 * 하나는 "매장 없음"을 "불러오지 못함"으로 뭉갠다(실제로 `/store` 가 그 형태였다).
 *
 * 🔒 **매장이 없으면 조회 자체를 하지 않는다.** `store_id` 없이 부르면 422 가 나고, 그것이
 *    화면에는 "불러오지 못함"으로 보여 실제 원인(등록된 매장 없음)이 가려진다.
 */
export async function FeatureScreenShell({
  feature,
  title,
  subtitle,
  parse,
}: {
  feature: FeatureId;
  title: string;
  subtitle: string;
  parse: (value: unknown) => FeatureView | null;
}) {
  const screen = featureScreenOf(feature);
  // 🔒 **선택된 매장**이다. `stores[0]` 를 쓰면 다점포 점주가 2호점을 영원히 못 본다(`E0`).
  const [identity, { status, selected: store }] = await Promise.all([
    loadShellIdentity(),
    loadStoreContext(),
  ]);
  const load = screen && store ? await loadFeatureView(screen, store.id, seoulToday(), parse) : null;

  return (
    <AppShell
      active="store"
      title={title}
      subtitle={store ? `${store.name} · ${subtitle}` : subtitle}
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      <p className="pending-wiring-owner">
        <Link href="/store">← 매장</Link>
      </p>
      {load === null ? (
        <section className="pending-wiring">
          <p className="pending-wiring-what">아직 등록한 매장이 없습니다.</p>
          <p className="pending-wiring-owner">
            <Link href="/onboarding">등록 진행</Link>에서 매장을 먼저 등록해 주세요.
          </p>
        </section>
      ) : load.kind === 'ok' ? (
        <FeatureViewPanel view={load.data} />
      ) : (
        <DeepSurfaceState load={load} />
      )}
    </AppShell>
  );
}
