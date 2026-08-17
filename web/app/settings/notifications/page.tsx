import type { Metadata } from 'next';
import Link from 'next/link';
import { redirect } from 'next/navigation';

import { AppShell } from '@/components/AppShell';
import { NotificationPreferences } from '@/components/NotificationPreferences';
import { getVerifiedIdentity } from '@/lib/auth';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * `E5e` 알림 설정 (스토리보드 `E5e` · `SPEC_화면_배선` §3 E그룹).
 *
 * ## 🔴 오래 막혀 있던 이유는 저장소였다
 *
 * `InAppNotifyDriver.opt_out` 은 메커니즘이 **이미 있었는데**(`notify.py:106,119`) 조립이
 * 그 집합을 채워 주지 않아 **항상 비어 있었다.** 수신거부는 코드로는 가능하고 제품으로는
 * 불가능한 상태였고, 담을 표(`notification_*`)도 0건이었다.
 *
 * 🔒 **그건 약속 위반이기도 했다.** 동의 화면이 알림에 대해 *"언제든 철회 가능"* 이라고
 * 적는다. 철회 경로가 없으면 그 동의문이 거짓이 된다.
 *
 * 5겹을 함께 열었다: 스키마(`0081`) · 조회·변경 API · `opt_out` 공급자 배선 ·
 * AST 센서 · 이 화면.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '알림 설정' };

export default async function NotificationSettingsPage() {
  const [identity, shellIdentity] = await Promise.all([
    getVerifiedIdentity(),
    loadShellIdentity(),
  ]);
  if (!identity) redirect('/login');

  return (
    <AppShell
      active="settings"
      title="알림 설정"
      subtitle="무엇을 어떤 방법으로 받을지"
      identity={shellIdentity}
    >
      <p className="pending-wiring-owner">
        <Link href="/settings">← 설정</Link>
      </p>
      {/* 🔒 **기본은 전부 받는다.** 끈 적이 없으면 켜져 보여야 한다 — 서버는 수신거부만
          기록하고, 화면이 "기록 없음 = 수신" 을 그린다. */}
      <p className="reg-hint">
        끄지 않은 알림은 모두 받습니다. 언제든 다시 켤 수 있습니다.
      </p>
      <NotificationPreferences />
    </AppShell>
  );
}
