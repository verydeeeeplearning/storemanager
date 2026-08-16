import type { Metadata } from 'next';
import { notFound } from 'next/navigation';

import { AppShell } from '@/components/AppShell';
import { ManagerCaseDetailSurface } from '@/components/ManagerCaseDetailSurface';
import { getVerifiedIdentity } from '@/lib/auth';
import { managerCaseId } from '@/lib/manager-bff';
import { loadManagerCase } from '@/lib/manager-server';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 운영 케이스 상세 — `/today` 브리핑에서 케이스 제목을 눌러 들어오는 화면.
 *
 * 🔒 **셸이 바뀌면 안 된다.** 이전에는 구 `AppNav` 로 렌더되고 "오늘의 운영으로" 가
 *    `/owner`(구 표면)로 되돌렸다. 점주 입장에서는 브리핑을 눌렀을 뿐인데 내비가 바뀌고
 *    돌아가는 길이 다른 제품으로 이어진 셈이다. 두 셸 다 정상 렌더되므로 빌드·타입체크·
 *    E2E 로는 드러나지 않는다 — `lib/surfaces.test.ts` 센서가 이 화면의 셸을 고정한다.
 *
 * 🔒 `active="today"` 인 이유: 이 화면은 nav 항목이 아니라 **오늘에서 파생된 상세**다.
 *    레일에서 아무것도 선택돼 있지 않으면 사용자는 자기가 어디서 왔는지 잃는다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '운영 케이스' };

type Props = { params: Promise<{ caseId: string }> };

export default async function ManagerCasePage({ params }: Props) {
  const caseId = managerCaseId((await params).caseId);
  if (!caseId) notFound();
  const [identity, shellIdentity] = await Promise.all([getVerifiedIdentity(), loadShellIdentity()]);
  const bundle = await loadManagerCase(identity, caseId);

  return (
    <AppShell active="today" title="운영 케이스" subtitle="오늘에서 열린 상세" identity={shellIdentity}>
      {bundle ? (
        <ManagerCaseDetailSurface bundle={bundle} />
      ) : (
        <section className="briefing-unavailable" role="status" aria-label="케이스 연결 상태">
          {/* 🔒 화면 문구는 한국어다 — 영문 eyebrow 는 렌더에 성공하므로 테스트가 못 잡는다. */}
          <p className="eyebrow">케이스 연결 대기</p>
          <h1>케이스를 불러오지 못했습니다</h1>
          <p>접근 권한, 매장 범위 또는 운영 API 연결을 확인해 주세요. 존재 여부는 별도로 노출하지 않습니다.</p>
        </section>
      )}
    </AppShell>
  );
}
