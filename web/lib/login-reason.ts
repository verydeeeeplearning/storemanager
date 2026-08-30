/**
 * **왜 로그인 화면으로 왔는지** 를 사람 말로 (PLAN_59 Phase 6 · 리뷰 A-23).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * 로그인 없이 `/today` 를 열면 `/login?reason=**auth_not_configured**` 로 튕기는데
 * 화면에는 **왜 튕겼는지 한 줄도 없다.** 문구는 `다시 만나 반가워요` /
 * `이미 초대받으셨나요? …` 뿐이다. 이유는 주소창에만 있고, 그 값은 사용자에게 뜻이 없는
 * 내부 진단 코드다 — 게다가 *"로그인이 필요하다"* 가 아니라 **"서버에 인증이 설정되지
 * 않았다"** 는 뜻이라, 읽을 수 있었다 해도 틀린 안내를 읽는다.
 *
 * ## 🔒 코드마다 **다음 행동이 다르다**
 *
 * | 코드 | 사용자가 할 수 있는 일 |
 * |---|---|
 * | `expired`·`invalid_link` | 링크를 **다시 받는다** — 이 화면에서 끝난다 |
 * | `oauth_denied` | 다시 시도하거나 매직링크로 바꾼다 |
 * | `invalid_invite` | **초대한 사람**에게 새 초대를 받는다 |
 * | `auth_not_configured`·`provisioning_*` | 사용자가 할 수 있는 것이 **없다** — 서버 쪽이다 |
 *
 * 하나로 묶어 *"다시 로그인해 주세요"* 라고 적으면 마지막 줄이 거짓말이 된다 — 몇 번을
 * 다시 눌러도 같은 화면이다([[permanent-block-vs-transient-failure]]).
 *
 * ⚠️ **모르는 코드는 지어내지 않는다.** `null` 을 돌려 아무것도 그리지 않는다 — 없는
 *    설명을 만들어 붙이면 사용자는 그것을 진단으로 읽는다.
 */

export type LoginReasonNotice = {
  /** 무슨 일이 있었는가. */
  readonly what: string;
  /** 지금 할 수 있는 일. 사용자가 할 수 있는 것이 없으면 그렇다고 적는다. */
  readonly next: string;
  /**
   * 이 화면의 매직링크·소셜 로그인으로 **풀리는가**.
   *
   * 🔒 `false` 면 이 화면의 폼을 아무리 눌러도 같은 자리로 돌아온다. 그때 *"다시
   *    시도해 주세요"* 라고 적는 것은 사용자의 시간을 쓰게 만드는 일이다.
   */
  readonly retryable: boolean;
};

const NOTICE: Record<string, LoginReasonNotice> = {
  expired: {
    what: '로그인 링크가 만료되었습니다.',
    next: '아래에서 링크를 다시 받아 주세요.',
    retryable: true,
  },
  invalid_link: {
    what: '이 로그인 링크는 더 이상 쓸 수 없습니다.',
    next: '링크는 한 번만 사용할 수 있습니다. 아래에서 새로 받아 주세요.',
    retryable: true,
  },
  oauth_denied: {
    what: '소셜 로그인이 취소되었습니다.',
    next: '다시 시도하거나, 아래에서 이메일 링크를 받아 주세요.',
    retryable: true,
  },
  token_refresh_failed: {
    what: '로그인 상태를 이어받지 못했습니다.',
    next: '아래에서 다시 로그인해 주세요.',
    retryable: true,
  },
  unauthorized: {
    what: '이 계정으로는 아직 들어갈 수 없습니다.',
    next: '초대한 분에게 접근 권한을 확인해 주세요.',
    retryable: false,
  },
  invalid_invite: {
    what: '초대 링크가 유효하지 않습니다.',
    next: '초대한 분에게 새 초대를 요청해 주세요.',
    retryable: false,
  },
  auth_not_configured: {
    what: '지금은 로그인할 수 없습니다 — 서버에 로그인 설정이 없습니다.',
    next: '잠시 뒤 다시 열어 보시고, 계속 같으면 담당자에게 알려 주세요.',
    retryable: false,
  },
  provisioning_unavailable: {
    what: '계정 준비를 마치지 못했습니다.',
    next: '잠시 뒤 다시 열어 보시고, 계속 같으면 담당자에게 알려 주세요.',
    retryable: false,
  },
  provisioning_malformed: {
    what: '계정 준비 응답을 읽지 못했습니다.',
    next: '잠시 뒤 다시 열어 보시고, 계속 같으면 담당자에게 알려 주세요.',
    retryable: false,
  },
};

export function loginReasonNotice(reason: string | null | undefined): LoginReasonNotice | null {
  if (!reason) return null;
  return Object.hasOwn(NOTICE, reason) ? NOTICE[reason] : null;
}

/** 🔒 센서가 *"어느 코드가 안내를 갖는가"* 를 물을 수 있게 열어 둔다. */
export const LOGIN_REASON_CODES: readonly string[] = Object.keys(NOTICE);
