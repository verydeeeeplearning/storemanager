import type { Metadata } from 'next';
import Link from 'next/link';
import { redirect } from 'next/navigation';

import { AppShell } from '@/components/AppShell';
import { SupportInquiry } from '@/components/SupportInquiry';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadShellIdentity } from '@/lib/shell-identity';
import { loadStoreContext } from '@/lib/store-context-server';

/**
 * `G3` 고객지원·문의 — 점주 (`SPEC_화면_배선` §3 G그룹 · `PLAN_37` §2).
 *
 * ## 🔴 이 화면이 늦은 이유가 사실은 오류였다
 *
 * `SPEC` 이 오래 *"백엔드 없음(🟠)"* 으로 적어 두었으나 `POST`·`GET /v1/inquiries` 는
 * **2026-07-13 부터 실재**했다(`internal_operations.py` · 테이블 `inquiry_threads` ·
 * 실 PG 통합테스트 GREEN · BFF 라우트까지). 같은 문서가 §0 에서 *"근거는 문서가 아니라
 * 코드"* 라고 선언해 놓고 이 엔드포인트를 놓쳤다.
 *
 * 🔒 **이름 함정**: `/store/inquiries`(**F08**)는 `upstream: '/v1/customer-cases'` 로
 *    **완전히 다른 기능**이다(고객 CRM). "문의" 라는 한글 동명이인이라 grep 만으로
 *    판단하면 오진한다 — 그래서 이 화면은 `/store/inquiries` 가 아니라 `/support` 다.
 *
 * ## 🔒 왜 중요한가
 *
 * `CONFLICT_HOLD`·지도 매칭 실패·기능 잠금에 걸린 사용자의 **유일한 출구**다. 이것이
 * 없으면 막힌 사용자는 앱 안에서 할 수 있는 일이 없고, 우리는 막혔다는 사실조차 모른다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '고객지원' };

export default async function SupportPage() {
  const [identity, shellIdentity, context] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
    loadStoreContext(),
  ]);
  if (!identity) redirect('/login');

  return (
    <AppShell
      active="settings"
      title="고객지원"
      subtitle="문의하기와 문의 내역"
      identity={shellIdentity}
    >
      <p className="pending-wiring-owner">
        <Link href="/settings">← 설정</Link>
      </p>

      {/* 🔒 `E0` 스위처가 고른 매장을 넘긴다. 화면이 스스로 `stores[0]` 를 집으면
          다점포 점주가 2호점 문의를 1호점으로 보내게 된다 — 오류 없이. */}
      <SupportInquiry
        role={identity.role}
        actorId={identity.actorId.toLowerCase()}
        storeId={context.selected?.id ?? null}
      />
    </AppShell>
  );
}
