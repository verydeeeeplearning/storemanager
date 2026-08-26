import type { Metadata } from 'next';
import { BOUNDARY } from '@/lib/hint-glyph';
import { AppShell } from '@/components/AppShell';
import { BackLink } from '@/components/BackLink';
import { GraceBanner } from '@/components/GraceBanner';
import { LaborCorrectionSection } from '@/components/LaborCorrectionSection';
import { NoStoreYet } from '@/components/NoStoreYet';
import { StoreAttendanceLedger } from '@/components/StoreAttendanceLedger';
import { seoulToday } from '@/lib/ops-deep-server';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

/**
 * 근태 정정 · 이의 승인 — F04 (PLAN_49 M4 · 데모 `W-ATT`).
 *
 * 🔒 **파서와 결정 흐름을 새로 짜지 않는다.** `LaborCorrectionSection` 이 이미
 *    `/v1/attendance/exceptions` 와 A2 정정 결정(`expectedVersion`+`expectedPreviewHash`)을
 *    구현하고 있고, 정직성 가드(원본 불변·과실 미추정)도 그 파서가 소유한다. 같은 것을
 *    한 벌 더 만들면 두 파서가 서로 다른 사실을 말하기 시작한다.
 *
 * 🔒 **결근 확정은 급여에 영향을 준다**(데모 states). 일괄 처리로 섞지 않는다 — 지금
 *    화면도 건별 결정만 제공한다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '근태 정정' };

export default async function AttendancePage() {
  // 🔒 **선택된 매장**이다. `stores[0]` 를 쓰면 다점포 점주가 2호점을 영원히 못 본다(`E0`).
  const [identity, { status, selected: store }] = await Promise.all([
    loadShellIdentity(),
    loadStoreContext(),
  ]);
  const month = seoulToday().slice(0, 7);

  return (
    <AppShell
      active="ops"
      title="근태 정정"
      subtitle={store ? `${store.name} · ${month}` : '정정 · 이의 승인'}
      identity={identity}
      banner={<GraceBanner status={status} />}
    >
      <BackLink href="/ops" label="운영" />
      <p className="ops-boundary">
        {BOUNDARY} 시스템은 탐지와 제안까지만 합니다. 결근 확정과 정정 반영은 점주 승인 없이
        일어나지 않으며, 급여·노무 마감은 노무 전문가 검수 서명 전에는 열리지 않습니다.
      </p>

      {store === null ? (
        <NoStoreYet>
          매장을 먼저 등록하면 근태를 볼 수 있습니다.
        </NoStoreYet>
      ) : (
        <>
          {/* 🔒 목록이 **위**다. 아래 정정 검토는 `F04` 플래그 뒤라 매장에 따라 통째로
              비는데, 그것만 있으면 점주가 근태에 대해 아무것도 못 본다. 이 목록은
              플래그 밖(`/v1/attendance`)이라 항상 열린다. */}
          <StoreAttendanceLedger month={month} storeId={store.id} />
          <LaborCorrectionSection month={month} storeId={store.id} />
        </>
      )}
    </AppShell>
  );
}
