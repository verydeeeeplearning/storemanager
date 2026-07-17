import { cookies } from 'next/headers';
import { isE2EMockEnabled } from '@/lib/e2e-mock';
import { verifyE2ESession } from '@/lib/e2e-session';
import { createClient, isServerSupabaseConfigured } from '@/lib/supabase/server';

export type VerifiedIdentity = { actorId: string; tenantId: string; role: string; accessToken?: string };

function parseE2E(value: string | undefined): VerifiedIdentity | null {
  if (!isE2EMockEnabled() || !value) return null;
  // HMAC 검증 — 발급 route(/api/test/session)만 유효 쿠키를 만들 수 있다.
  // E2E_TEST_SECRET 미구성이면 어떤 E2E 쿠키도 신뢰하지 않는다(fail-closed).
  return verifyE2ESession(value, process.env.E2E_TEST_SECRET);
}

export async function getVerifiedIdentity(): Promise<VerifiedIdentity | null> {
  const cookieStore = await cookies();
  const e2e = parseE2E(cookieStore.get('storeos_e2e_session')?.value);
  if (e2e) return e2e;
  if (!isServerSupabaseConfigured()) return null;
  const supabase = await createClient();
  const { data, error } = await supabase.auth.getClaims();
  if (error || !data?.claims) return null;
  const claims = data.claims as Record<string, unknown>;
  const appMetadata = (claims.app_metadata ?? {}) as Record<string, unknown>;
  const actorId = String(claims.sub ?? '');
  const tenantId = String(appMetadata.tenant_id ?? '');
  const role = String(appMetadata.role ?? '');
  if (!actorId || !tenantId || !role) return null;
  // getSession is used only after getClaims verified identity, solely to forward its access token.
  const { data: sessionData } = await supabase.auth.getSession();
  return { actorId, tenantId, role, accessToken: sessionData.session?.access_token };
}
