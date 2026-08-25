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
  body,
  footer,
}: {
  feature: FeatureId;
  title: string;
  subtitle: string;
  parse: (value: unknown) => FeatureView | null;
  /**
   * 본문 렌더를 화면이 가져간다 (PLAN_56 Phase 2).
   *
   * 🔒 **읽기에 성공했을 때만** 부른다. 3상태 판정(게이트·장애·정상)은 여전히 셸이
   *    소유한다 — 그것을 화면마다 다시 짜면 한 곳은 반드시 "없음"과 "못 읽음"을 섞는다.
   *    화면이 가져가는 것은 *성공했을 때 무엇을 그리는가* 뿐이다.
   *
   * 안 주면 지금까지처럼 `FeatureViewPanel`(generic 목록)이다.
   */
  body?: (view: FeatureView) => React.ReactNode;
  /**
   * 본문 **아래** 붙는 것 — 지금은 입력 폼이다 (PLAN_54 C2 Phase 4).
   *
   * 🔒 **매장과 영업일을 받아야** 그릴 수 있으므로 셸이 넘겨준다. 화면이 각자
   *    `loadStoreContext()` 를 또 부르면 셸이 고른 매장과 갈릴 수 있다.
   */
  footer?: (context: {
    storeId: string;
    businessDate: string;
    /**
     * 읽기에 **성공했을 때만** 실린다 (PLAN_54 C7 Phase 7).
     *
     * 🔒 조치를 열지 말지는 파싱된 계약 값으로 판단해야 한다. 못 읽었으면 `undefined`
     *    이고, 그때 문을 여는 것은 눌러 봐야 422 인 자리를 만드는 일이다.
     */
    view?: FeatureView;
  }) => React.ReactNode;
}) {
  const screen = featureScreenOf(feature);
  // 🔒 **선택된 매장**이다. `stores[0]` 를 쓰면 다점포 점주가 2호점을 영원히 못 본다(`E0`).
  const [identity, { status, selected: store }] = await Promise.all([
    loadShellIdentity(),
    loadStoreContext(),
  ]);
  const businessDate = seoulToday();
  const load = screen && store ? await loadFeatureView(screen, store.id, businessDate, parse) : null;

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
        (body?.(load.data) ?? <FeatureViewPanel view={load.data} />)
      ) : (
        <DeepSurfaceState load={load} />
      )}
      {/*
        🔒 **저하 상태에서도 그린다.** 마진이 `blocked` 일 때가 입력이 가장 필요한
           순간인데, 성공 분기에만 두면 정확히 그때 사라진다 — 빈 상태가 권하는 길이
           빈 상태에서만 안 보이는 셈이다.
      */}
      {store
        && footer?.({
          storeId: store.id,
          businessDate,
          view: load?.kind === 'ok' ? load.data : undefined,
        })}
    </AppShell>
  );
}
