import type { Metadata } from 'next';
import Link from 'next/link';

import { StaffShell } from '@/components/StaffShell';
import { StaffInspections } from '@/components/StaffInspections';
import { getVerifiedIdentity } from '@/lib/auth';
import { isDistributionId } from '@/lib/operation-distributions';
import { loadShellIdentity } from '@/lib/shell-identity';
import { canReadStaffInspections, staffInspectionLocation } from '@/lib/staff-inspections';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '내 점검 상세' };

export default async function StaffInspectionPage({
  params,
  searchParams,
}: {
  params: Promise<{ sessionId: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const [{ sessionId }, query, identity, shell] = await Promise.all([
    params,
    searchParams,
    getVerifiedIdentity(),
    loadShellIdentity(),
  ]);
  const location = staffInspectionLocation(query);
  const back = location?.storeId
    ? `/work?storeId=${encodeURIComponent(location.storeId)}`
    : '/work';
  let inspection = (
    <p className="shell-warn">직원 계정에서 내 점검을 확인할 수 있습니다.</p>
  );
  if (identity && canReadStaffInspections(identity.role)) {
    inspection = location && isDistributionId(sessionId) ? (
      <StaffInspections
        key={`${identity.tenantId}:${identity.actorId}:${sessionId}:${location.storeId ?? ''}`}
        role={identity.role}
        initialStoreId={location.storeId}
        sessionId={sessionId.toLowerCase()}
      />
    ) : (
      <p role="alert">점검 주소와 매장 범위를 확인해 주세요.</p>
    );
  }

  return (
    <StaffShell
      title="내 점검 상세"
      subtitle="내게 배정된 점검과 고정된 기준"
      identity={shell}
      active="today"
    >
      <Link href={back}>내 점검 목록으로 돌아가기</Link>
      {inspection}
    </StaffShell>
  );
}
