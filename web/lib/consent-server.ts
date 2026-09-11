import 'server-only';

import { cookies } from 'next/headers';

import { getVerifiedIdentity } from '@/lib/auth';
import {
  CONSENT_VERSION,
  REQUIRED_PURPOSES,
  type ConsentRecord,
} from '@/lib/consent-terms';
import { approvedConsentSatisfied, parseConsentTerms, parseCurrentConsents, type CurrentConsent } from '@/lib/consent-contract';
import { e2eBranch } from '@/lib/e2e-branch';
import { shouldServeFixture } from '@/lib/e2e-mock';

/** Missing, revoked, outdated or unreadable consent remains gated.
 * Approved terms come from the same backend catalog used by the product form.
 * No unavailable response is interpreted as a grant.
 */

const TIMEOUT_MS = 8_000;

/** E2E 픽스처가 "이 세션은 방금 동의했다"를 기억하는 자리. 🔒 production 경로에는 없다. */
export const E2E_CONSENT_COOKIE = 'storeos_e2e_consent';

const GRANTED_FIXTURE: ConsentRecord[] = REQUIRED_PURPOSES.map((purpose) => ({
  purpose,
  version: CONSENT_VERSION,
  status: 'granted',
}));

/** 내 동의 기록. `null` = **읽지 못했다**(빈 배열과 다르다). */
export async function loadMyConsents(): Promise<CurrentConsent[] | null> {
  const identity = await getVerifiedIdentity();
  if (!identity?.accessToken) return null;

  const branch = await e2eBranch();
  if (shouldServeFixture(branch)) {
    // 🔒 **기본값은 "이미 동의함"이다.** 게이트를 기본으로 켜면 동의와 무관한 E2E 전부가
    //    `/consent` 로 새 나가고, 그 스위트들은 자기가 무엇을 검증하는지 잃는다. 게이트를
    //    보려는 테스트만 `consent:required` 갈래로 **명시적으로** 켠다.
    //
    // 🔒 제출한 뒤에는 그 갈래에서도 충족돼야 한다. 아니면 저장에 성공한 사용자가 루트로
    //    돌아왔다가 게이트에 다시 걸려 **무한 왕복**한다 — 픽스처가 쓰기를 반영하지 않을
    //    때 정확히 그 모양이 된다.
    const stamped = (await cookies()).get(E2E_CONSENT_COOKIE)?.value === 'granted';
    if (branch === 'consent:required' && !stamped) return [];
    return GRANTED_FIXTURE.map((item) => ({ ...item, channel: 'web', event_id: null, content_digest: null }));
  }

  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl) return null;

  try {
    const response = await fetch(
      `${apiUrl.replace(/\/$/, '')}/v1/control/consents?subjectId=${encodeURIComponent(identity.actorId)}`,
      {
        headers: { authorization: `Bearer ${identity.accessToken}` },
        cache: 'no-store',
        signal: AbortSignal.timeout(TIMEOUT_MS),
      },
    );
    if (!response.ok) return null;
    return parseCurrentConsents(await response.json().catch(() => null));
  } catch {
    return null;
  }
}

/** Product gate: only current approved terms with a ledger-backed grant satisfy it. */
export async function requiresConsent(): Promise<boolean> {
  if (shouldServeFixture(await e2eBranch())) {
    const records = await loadMyConsents();
    return records === null || records.length === 0;
  }
  const records = await loadMyConsents();
  if (records === null) return true;
  const identity = await getVerifiedIdentity();
  const apiUrl = process.env.STOREOS_API_URL;
  if (!identity?.accessToken || !apiUrl) return true;
  try {
    const response = await fetch(`${apiUrl.replace(/\/$/, '')}/v1/control/consents/terms`, {
      headers: { authorization: `Bearer ${identity.accessToken}` },
      cache: 'no-store', signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (!response.ok) return true;
    const terms = parseConsentTerms(await response.json());
    return terms === null || !approvedConsentSatisfied(records, terms);
  } catch { return true; }
}
