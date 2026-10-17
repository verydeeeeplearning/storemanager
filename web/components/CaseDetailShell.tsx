import Link from 'next/link';
import { BackLink } from '@/components/BackLink';
import { AppShell } from '@/components/AppShell';
import { CaseDetailAside, CaseDetailPanel } from '@/components/CaseDetailPanel';
import { DeepSurfaceState } from '@/components/DeepSurfaceState';
import { GraceBanner } from '@/components/GraceBanner';
import { NoStoreYet } from '@/components/NoStoreYet';
import type { CaseDetail } from '@/lib/case-detail';
import { loadStoreScopedRead } from '@/lib/feature-server';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

/**
 * 사고·문의 **상세**의 공통 껍데기 (PLAN_54 C7 Phase 2).
 *
 * ## 🔴 무엇이 있었나
 *
 * 상세 엔드포인트(`GET /v1/incidents/{id}` · `/v1/customer-cases/{id}`)도 BFF 도 이미
 * 있었는데 **화면이 0장**이라 지나는 사람이 없었다. 목록은 종류 라벨만 그려서 문의 다섯
 * 건이 *"문의"* 다섯 줄이었고, 눌러 들어갈 곳이 없었다.
 *
 * 🔒 **매장이 없으면 조회하지 않는다** — `storeId` 없이 부르면 400 이고, 그 400 은
 *    화면에서 "불러오지 못했습니다" 로만 보여 실제 원인(등록된 매장 없음)이 가려진다.
 */
export async function CaseDetailShell({
  caseId,
  upstream,
  title,
  subtitle,
  back,
  parse,
  footer,
  requestedStoreId,
}: {
  caseId: string;
  /** 백엔드 경로의 **앞부분**. `${upstream}/${caseId}` 로 부른다. */
  upstream: string;
  title: string;
  subtitle: string;
  back: string;
  parse: (value: unknown) => CaseDetail | null;
  /**
   * 본문 **아래** 붙는 조치 (PLAN_54 C7 Phase 3).
   *
   * 🔒 **읽기에 성공했을 때만** 그린다. 상태와 버전을 모르면 어떤 쓰기도 422 이고,
   *    그때 버튼이 있는 것은 없는 것보다 나쁘다.
   * 🔒 매장은 셸이 고른 것을 넘긴다 — 화면이 각자 `loadStoreContext()` 를 또 부르면
   *    셸이 그린 사고와 조치가 향하는 매장이 갈릴 수 있다.
   */
  footer?: (context: { storeId: string; detail: CaseDetail }) => React.ReactNode;
  /**
   * 링크가 지정한 매장 (PLAN_70 6.9 마감 알림).
   *
   * 🔒 지정했으면 **그 매장만** 쓴다. 접근할 수 있는 매장 목록에 없으면 조회하지 않고
   *    거절을 그린다 — 지금 고른 매장이나 첫 매장으로 조용히 바꾸면, 다른 매장의 알림이
   *    엉뚱한 매장 기준으로 보인다.
   */
  requestedStoreId?: string | null;
}) {
  const [identity, { status, stores, selected }] = await Promise.all([
    loadShellIdentity(),
    loadStoreContext(),
  ]);
  const requested = requestedStoreId ?? null;
  const store = requested === null ? selected : (stores.find((item) => item.id === requested) ?? null);
  if (requested !== null && store === null) {
    return (
      <AppShell
        active="store"
        title={title}
        subtitle={subtitle}
        identity={identity}
        banner={<GraceBanner status={status} />}
      >
        <BackLink href={back} label="목록" />
        <section className="pending-wiring" role="alert">
          <p className="pending-wiring-what">이 매장의 정보를 볼 수 있는 권한이 없습니다.</p>
          <p className="pending-wiring-owner">
            알림의 매장이 지금 계정에서 접근할 수 있는 매장 목록에 없습니다. 다른 매장으로 바꾸어 보여 주지 않습니다.
          </p>
        </section>
      </AppShell>
    );
  }
  const load = store
    ? await loadStoreScopedRead(`${upstream}/${encodeURIComponent(caseId)}`, store.id, parse)
    : null;

  return (
    <AppShell
      active="store"
      title={title}
      subtitle={store ? `${store.name} · ${subtitle}` : subtitle}
      identity={identity}
      banner={<GraceBanner status={status} />}
      /*
       * 🔴 **`DetailPane` 의 첫 소비자** (PLAN_55 Phase C9). 한계·접수처는 점주가
       *    "이제 뭘 해야 하나" 를 정할 때 **참조**하는 자료지, 본문 흐름을 끊고 순서대로
       *    읽을 것이 아니다. 넓은 화면에서는 3번째 컬럼으로, 좁은 화면에서는 접히는
       *    오버레이로 간다 — 어느 쪽에서도 사라지지는 않는다.
       * 🔒 읽기에 실패했으면 `undefined` 다. 빈 패널이 서면 본문이 좁아지기만 한다.
       */
      detail={load?.kind === 'ok' ? <CaseDetailAside detail={load.data} /> : undefined}
      detailTitle="참고"
    >
      <BackLink href={back} label="목록" />
      {load === null ? (
        <NoStoreYet>
          <Link href="/onboarding">등록 진행</Link>에서 매장을 먼저 등록해 주세요.
        </NoStoreYet>
      ) : load.kind === 'ok' ? (
        <>
          <CaseDetailPanel detail={load.data} back={back} />
          {store && footer?.({ storeId: store.id, detail: load.data })}
        </>
      ) : (
        <DeepSurfaceState load={load} />
      )}
    </AppShell>
  );
}
