import 'server-only';

import { parseInvitePreview, type InvitePreview } from '@/lib/invite-flow';

/**
 * 초대 미리보기 로더 — `F0`.
 *
 * 🔒 **인증하지 않는다.** 초대받은 사람은 로그인 **전에** "무엇을 수락하는가" 를 봐야 한다.
 *    보려고 먼저 로그인하게 만들면, 초대와 무관한 계정으로 로그인해 버린 사람이
 *    `already_in_another_tenant` 에 걸리고 그때는 되돌릴 방법이 없다.
 *
 * 🔒 **"없음"과 "못 읽음"을 가른다.** 404 는 `'notfound'`(링크가 틀렸다 — 재시도 무의미),
 *    통신 실패는 `'unavailable'`(다시 열어 보면 될 수 있다). 둘을 같게 그리면 서버 장애
 *    때 멀쩡한 초대장을 "잘못된 링크"라고 말하게 되고, 사용자는 다시 시도하지 않는다.
 */

export type InviteLoad =
  | { readonly kind: 'ok'; readonly preview: InvitePreview }
  | { readonly kind: 'notfound' }
  | { readonly kind: 'unavailable' };

export async function loadInvitePreview(token: string): Promise<InviteLoad> {
  const apiUrl = process.env.STOREOS_API_URL;
  if (!apiUrl) return { kind: 'unavailable' };

  let response: Response;
  try {
    response = await fetch(
      `${apiUrl.replace(/\/$/, '')}/v1/invitations/preview?token=${encodeURIComponent(token)}`,
      { cache: 'no-store', signal: AbortSignal.timeout(10_000) },
    );
  } catch {
    return { kind: 'unavailable' };
  }
  if (response.status === 404) return { kind: 'notfound' };
  if (!response.ok) return { kind: 'unavailable' };

  const preview = parseInvitePreview(await response.json().catch(() => null));
  // 🔒 모양을 모르면 `unavailable` 이다 — 이름 없는 매장의 초대를 그리지 않는다.
  return preview ? { kind: 'ok', preview } : { kind: 'unavailable' };
}
