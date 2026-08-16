import 'server-only';

import { cookies } from 'next/headers';

/** E2E 갈래 쿠키. 없으면 `undefined` — 그때는 fixture 를 내보내지 않는다. */
export async function e2eBranch(): Promise<string | undefined> {
  return (await cookies()).get('storeos_e2e_branch')?.value;
}
