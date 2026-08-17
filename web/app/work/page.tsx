import type { Metadata } from 'next';

import { StaffShell } from '@/components/StaffShell';
import { StaffToday } from '@/components/StaffToday';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * 직원 "오늘" — 출퇴근 + 오늘 할 일 (PLAN_49 직원 웹 표면 · 첫 슬라이스).
 *
 * 🔒 **경로가 `/staff` 가 아니다.** `staff` 는 구 셸 `app/[surface]` 의 표면 키라,
 *    동명 정적 라우트를 만들면 구 표면이 **삭제가 아니라 가림**으로 도달 불가가 된다
 *    (`lib/surfaces.test.ts` 섀도잉 센서). 구 `/staff` 는 점주가 보는 프로토타입이고
 *    이 화면은 직원 본인이 쓰는 실제 표면이라 둘 다 살아 있어야 한다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '오늘 근무' };

export default async function WorkPage() {
  const [identity, shellIdentity] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
  ]);

  const date = new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul', month: 'long', day: 'numeric', weekday: 'long',
  }).format(new Date());

  return (
    <StaffShell title="오늘 근무" subtitle={date} identity={shellIdentity} active="today">
      <StaffToday role={identity?.role ?? null} />
    </StaffShell>
  );
}
