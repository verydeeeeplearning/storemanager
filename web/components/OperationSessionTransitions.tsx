'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import type { SessionTransition } from '@/lib/operation-session-transitions';

/** Only server-authorized relationships, already bound to this session by parseSession. */
export function OperationSessionTransitions({ sessionId, storeId, transitions }: {
  sessionId: string; storeId: string; transitions: readonly SessionTransition[];
}) {
  const staff = usePathname().startsWith('/work');
  const visible = transitions.filter((row) => row.storeId === storeId
    && (row.oldSessionId === sessionId || row.newSessionId === sessionId));
  if (visible.length === 0) return null;
  return <section className="staff-card" aria-label="점검 전환 기록">
    <h3>점검 전환 기록</h3>
    {visible.map((row) => {
      const previous = row.oldSessionId === sessionId;
      const target = previous ? row.newSessionId : row.oldSessionId;
      const href = `${staff ? '/work/inspections' : '/ops/sessions'}/${target}?storeId=${encodeURIComponent(storeId)}`;
      return <div key={row.oldSessionId}>
        <p>{previous ? '이 점검은 새 기준으로 전환되어 취소되었습니다.' : '이전 점검을 취소하고 새 기준으로 만든 점검입니다.'}</p>
        <p>전환 사유: {row.reason}</p>
        <p>이전 증빙은 이전 점검에 보존되며 새 점검의 완료 증빙으로 복사되지 않습니다.</p>
        <Link href={href}>{previous ? '전환된 새 점검 보기' : '이전 점검 기록 보기'}</Link>
      </div>;
    })}
  </section>;
}
