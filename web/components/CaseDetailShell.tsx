import Link from 'next/link';
import { AppShell } from '@/components/AppShell';
import { CaseDetailPanel } from '@/components/CaseDetailPanel';
import { DeepSurfaceState } from '@/components/DeepSurfaceState';
import { GraceBanner } from '@/components/GraceBanner';
import type { CaseDetail } from '@/lib/case-detail';
import { loadCaseDetail } from '@/lib/feature-server';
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
}: {
  caseId: string;
  /** 백엔드 경로의 **앞부분**. `${upstream}/${caseId}` 로 부른다. */
  upstream: string;
  title: string;
  subtitle: string;
  back: string;
  parse: (value: unknown) => CaseDetail | null;
}) {
  const [identity, { status, selected: store }] = await Promise.all([
    loadShellIdentity(),
    loadStoreContext(),
  ]);
  const load = store
    ? await loadCaseDetail(`${upstream}/${encodeURIComponent(caseId)}`, store.id, parse)
    : null;

  return (
    <AppShell
      active="store"
      title={title}
      subtitle={store ? `${store.name} · ${subtitle}` : subtitle}
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      <p className="pending-wiring-owner">
        <Link href={back}>← 목록</Link>
      </p>
      {load === null ? (
        <section className="pending-wiring">
          <p className="pending-wiring-what">아직 등록한 매장이 없습니다.</p>
          <p className="pending-wiring-owner">
            <Link href="/onboarding">등록 진행</Link>에서 매장을 먼저 등록해 주세요.
          </p>
        </section>
      ) : load.kind === 'ok' ? (
        <CaseDetailPanel detail={load.data} back={back} />
      ) : (
        <DeepSurfaceState load={load} />
      )}
    </AppShell>
  );
}
