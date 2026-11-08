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

import { INVITE_COOKIE_MAX_AGE, planCallback } from '@/lib/invite-flow';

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
    // 화면의 구역 이름과 같은 말을 쓴다 — '소셜 로그인'과 '간편 로그인'을 섞으면 다른 기능으로 읽힌다.
    what: '간편 로그인이 취소되었습니다.',
    // 이메일 링크는 이미 가입한 계정만 받는다(`shouldCreateUser:false`) — 초대받았어도 가입 전이면 받을 수 없다(R10).
    next: '다시 시도해 주세요. 이미 가입한 분은 아래에서 이메일 로그인 링크를 받을 수도 있습니다.',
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

/**
 * 🔒 초대 합류 중에 간편 로그인을 취소한 사람은 이메일 링크를 받을 수 없을 수 있다 — 초대할 때 로그인
 *    계정을 미리 만들지 않는다. 그래서 그 사람에게는 간편 로그인으로 다시 시도하게 한다(webapp-upgrade R4).
 */
const JOINING_OAUTH_DENIED: LoginReasonNotice = {
  what: '간편 로그인이 취소되었습니다.',
  next: '간편 로그인으로 다시 시도해 주세요.',
  retryable: true,
};

/**
 * 🔒 링크 사유(`expired`·`invalid_link`)는 OAuth 콜백도 보낸다 — 합류 중인 사람은 간편 로그인으로 합류하던
 *    중이었을 수 있다. 원인을 가르지 않고 두 길을 함께 적는다(R12). 원인별 구분은 하지 않는다(plan not_doing).
 */
const JOINING_LINK_FAILED: LoginReasonNotice = {
  what: '로그인을 마치지 못했습니다.',
  next: '간편 로그인으로 합류하던 중이었다면 간편 로그인을 다시 눌러 주세요. 이메일 링크를 썼다면 아래 이메일 로그인에서 새 링크를 받아 주세요.',
  retryable: true,
};

/**
 * ⚠️ `joining` 은 간편 로그인이 켜진 합류 중일 때만 참으로 넘긴다 — 간편 로그인이 없으면 만료된 것은 이메일 링크다.
 */
export function loginReasonNotice(reason: string | null | undefined, joining = false): LoginReasonNotice | null {
  if (!reason) return null;
  if (joining && reason === 'oauth_denied') return JOINING_OAUTH_DENIED;
  if (joining && (reason === 'expired' || reason === 'invalid_link')) return JOINING_LINK_FAILED;
  return Object.hasOwn(NOTICE, reason) ? NOTICE[reason] : null;
}

/**
 * 이메일 로그인 링크를 보내지 못했을 때의 안내 (webapp-upgrade F9 · critique E01 문제 1).
 *
 * 🔒 **원인을 가르지 않는다.** 초대받지 않은 주소와 일시 장애를 다른 문구로 그리면 화면이
 *    계정이 있는지 알려 주게 된다. 그래서 공통 문구 하나에 다음 행동 두 가지를 적는다.
 *    요청 횟수 제한(429)만 따로 말한다 — 기다리는 것 말고 할 수 있는 일이 없다.
 * ⚠️ 간편 로그인이 연결되지 않았으면 그 길을 권하지 않는다. 처음 가입할 길이 없다는 사실은
 *    로그인 화면의 안내 문단이 말한다.
 */
export function magicLinkFailureText(status: number | undefined, quickLogin: boolean, joining = false): string {
  if (status === 429) {
    return '짧은 시간에 요청이 여러 번 들어와 지금은 링크를 보낼 수 없습니다. 잠시 기다린 뒤 다시 받아 주세요.';
  }
  // 🔒 이메일 링크는 이미 가입한 계정의 길이다 — 초대받았어도 가입 전이면 받을 수 없다(R3, R10).
  const common = '로그인 링크를 보내지 못했습니다. 이미 가입한 이메일 주소가 맞는지 확인한 뒤 다시 받아 주세요.';
  if (!quickLogin) return common;
  // 구역 순서는 사유에 따라 바뀐다(`emailRouteFirst`) — 간편 로그인의 위치를 말하지 않는다.
  // 합류 중이면 가입 전인 사람은 간편 로그인으로 합류한다(R3).
  // 합류가 아니면 가입 전 직원도 이 문구를 읽는다 — 점주 문장만 되풀이하지 않고 직원의 길도 적는다(R10).
  return joining
    ? `${common} 아직 가입하지 않았다면 간편 로그인으로 합류해 주세요.`
    : `${common} 처음 오신 점주라면 간편 로그인으로 시작하고, 아직 합류를 마치지 않은 직원이라면 받은 초대 링크로 들어와 주세요.`;
}

/**
 * 이메일 구역을 간편 로그인 구역보다 먼저 보일지 (webapp-upgrade F15).
 *
 * 🔒 링크가 만료됐거나 더 쓸 수 없어서 온 사람은 이메일 링크를 쓰던 사람이다. 그 사람이
 *    링크를 다시 받을 자리를 먼저 보여 준다. 다른 사유와 사유 없음은 점주의 간편 로그인이 먼저다.
 * 🔒 합류 중이면 간편 로그인이 먼저다 — OAuth 콜백도 같은 사유를 보내고, 합류하는 직원은 대개 아직 계정이
 *    없어 이메일 링크를 받을 수 없다(R12).
 */
export function emailRouteFirst(reason: string | null | undefined, joining = false): boolean {
  return !joining && (reason === 'expired' || reason === 'invalid_link');
}

/**
 * 간편 로그인 버튼 바로 위의 직원 안내 한 문장 (webapp-upgrade F15·R6).
 *
 * 🔒 버튼 앞 글이 길면 점주의 주 경로가 직원용 경고에 눌린다. 그래서 하지 말라는 말만 버튼 앞에 두고,
 *    이유(`LOGIN_STAFF_REASON`)는 버튼 아래 보조 글로 둔다.
 * 🔒 초대 링크가 무효라서 온 사람에게 그 링크로 들어오라고 하지 않는다 — 새 초대를 받게 한다.
 * ⚠️ 공급자 버튼이 여럿일 수 있으므로 '이 버튼'이 아니라 '간편 로그인'이라고 쓴다(R5).
 * 🔒 조건을 적는다 — 합류를 마치면 쿠키가 지워지므로, 이미 가입한 직원도 이 화면에 다시 온다(R6).
 *    조건은 초대 횟수가 아니라 가게 소속 여부다 — 만료돼 새 초대를 받은 직원도 자기 이야기로 읽어야 한다(R11).
 *    '가입'으로 쓰지 않는다 — 백엔드는 소속 가게가 없는 계정에 새 가게를 만들므로(`provision`), 초대 링크로
 *    로그인만 하고 합류를 마치지 못한 직원도 위험하다(R13).
 * 🔒 그 단계는 초대 화면이 부르는 이름('합류')으로 쓴다. 직원은 '로그인하고 합류하기'와 '합류하기'를 보며,
 *    '초대 수락'이라는 버튼이나 제목은 보지 않는다(R14).
 */
export function loginStaffNote(reason: string | null | undefined): string {
  return reason === 'invalid_invite'
    ? '아직 합류를 마치지 않은 직원이라면 간편 로그인을 누르지 말고 초대한 분에게 새 초대를 요청해 주세요.'
    : '아직 합류를 마치지 않은 직원이라면 간편 로그인 대신 받은 초대 링크로 들어와 주세요.';
}

/** 초대 링크로 로그인한 직원이 도착하는 화면의 보이는 제목(`app/invite/[token]/page.tsx`). 로그인 안내가 그 화면을 이 이름으로 부른다(R14). */
export const JOIN_SCREEN_TITLE = '합류 정보를 확인해 주세요';

/**
 * 직원 안내의 이유. 합류를 마치기 전의 직원이 초대 링크를 거치지 않고 간편 로그인을 누르면 자기
 * 워크스페이스가 생겨 초대한 가게에 합류할 수 없다(`lib/invite-flow.ts`).
 */
// 🔒 버튼 아래에서 혼자 읽혀도 직원에게 하는 말이어야 한다 — 처음 온 점주에게는 새 가게 계정이 정상이다(R9).
// 🔒 초대 링크를 거치면 괜찮다는 조건을 적는다 — 그 길로 온 직원은 간편 로그인으로 합류한다(R16).
// 🔒 경고(`loginStaffNote`)와 같은 조건(합류를 마치기 전)을 쓴다 — 둘이 다른 사람을 가리키지 않는다(R11, R13).
// 🔒 합류가 끝나는 단계를 그 버튼이 있는 화면의 보이는 제목으로 적는다 — 경고는 짧게 두고 그 뜻은 여기서 푼다(R14).
//    '초대 화면'이라고 쓰지 않는다. 합류 중 안내는 그 이름을 로그인 전 화면('로그인하고 합류하기')에 쓰므로,
//    '합류하기'까지 눌러야 한다는 말이 로그인 전 버튼으로 읽힌다(run 0006 R7).
export const LOGIN_STAFF_REASON =
  "직원이 합류를 마치기 전에 초대 링크를 거치지 않고 간편 로그인을 누르면, 초대한 가게와 별도로 새 가게 계정이 만들어져 합류할 수 없습니다. " +
  `합류는 초대 링크로 로그인한 뒤 나오는 '${JOIN_SCREEN_TITLE}' 화면에서 '합류하기'를 눌러야 끝납니다.`;

/**
 * 이 로그인이 초대 합류로 이어지는가 (webapp-upgrade F16 · R16).
 *
 * 🔒 콜백과 **같은 판정**(`planCallback`)을 쓴다. 화면 안내와 콜백 동작이 갈라지면, 화면은
 *    '합류합니다'라고 하는데 콜백은 새 워크스페이스를 만든다.
 * 🔒 쿠키는 서버가 읽는다(`httpOnly`). 주소창 값으로 정하면 남이 만든 링크 하나로 직원에게
 *    '간편 로그인을 눌러도 된다'고 말하게 된다.
 * ⚠️ 초대 링크가 무효라고 안내하는 화면에서는 합류 안내를 하지 않는다 — 두 안내가 서로 어긋난다.
 * ⚠️ 화면을 그린 시점의 판정이다. 쿠키 수명(`INVITE_COOKIE_MAX_AGE`, 900초)이 지난 뒤 누르면
 *    콜백은 가입 쪽으로 간다 — 그 수명을 늘리는 것은 이 함수의 일이 아니다(`lib/invite-flow.ts`).
 */
export function loginJoining(inviteCookie: string | null | undefined, reason: string | null | undefined): boolean {
  return reason !== 'invalid_invite' && planCallback(inviteCookie).kind === 'join';
}

export type LoginRouteCopy = {
  readonly quickTitle: string;
  readonly quickIntro: string;
  /** 설명에 새로 쓴 정책 값이 있으면 그 이름(`data-confirm`). 사용자가 값을 확인하면 지운다. */
  readonly quickConfirm: string | null;
  /** 버튼 바로 위의 직원 경고. 합류 중이면 없다 — 간편 로그인이 새 가게 계정을 만들지 않는다. */
  readonly staffNote: string | null;
  /** 버튼 아래의 이유 문장. 경고가 없으면 함께 없다. */
  readonly staffWhy: string | null;
  readonly emailTitle: string;
  readonly emailIntro: string;
};

/**
 * 로그인 화면 두 구역의 이름과 설명 (webapp-upgrade F15·F16).
 *
 * 🔒 구역 이름은 사람 기준이다 — 누가 어느 길로 들어오는지 이름만 보고 고른다(F15).
 * 🔒 이메일 구역은 합류 여부와 관계없이 '이미 가입한 분'의 길이다. 이메일 링크는 이미 가입한 계정만
 *    받고(`shouldCreateUser:false`) 초대할 때 로그인 계정을 만들지 않으므로, 가입 전인 직원은 그 길로
 *    들어올 수 없다(R10).
 */
const EMAIL_TITLE = '이미 가입한 분의 이메일 로그인';
const EMAIL_INTRO = '이미 가입한 이메일 주소를 적으면 일회용 로그인 링크를 보내 드립니다.';

export function loginRouteCopy(reason: string | null | undefined, joining: boolean): LoginRouteCopy {
  if (joining) {
    // 🔒 판정은 초대 쿠키가 살아 있을 때만 맞다 — 그 시간을 쿠키 수명과 같은 값으로 적는다(R5).
    const minutes = `${INVITE_COOKIE_MAX_AGE / 60}분`;
    return {
      quickTitle: '간편 로그인으로 합류하기',
      quickIntro:
        `초대 화면에서 '로그인하고 합류하기'를 누른 뒤 ${minutes} 안에 간편 로그인을 하면, 새 가게 계정을 만들지 않고 '${JOIN_SCREEN_TITLE}' 화면으로 이어집니다. ` +
        `${minutes}이 지났다면 받은 초대 링크를 다시 열어 주세요.`,
      quickConfirm: '초대 합류 로그인 제한 시간',
      staffNote: null,
      staffWhy: null,
      emailTitle: EMAIL_TITLE,
      // 🔒 이메일 링크 확인은 돌아갈 주소가 없으면 합류 판정 전에 오늘 화면으로 간다(`app/auth/confirm/route.ts`)
      //    — 그 길로 로그인한 사람이 이어서 합류할 다음 행동을 적는다(R9).
      emailIntro: `${EMAIL_INTRO} 이 링크로 로그인하면 '${JOIN_SCREEN_TITLE}' 화면으로 바로 이어지지 않으므로, 로그인한 뒤 받은 초대 링크를 다시 열어 주세요.`,
    };
  }
  return {
    quickTitle: '점주의 간편 로그인',
    // 처음 온 점주와 이미 가입한 점주가 모두 자기 길로 읽도록 한 문장에 둘을 함께 적는다(critique E01 문제 3).
    quickIntro: '처음 오신 점주라면 새 가게 계정이 만들어지고, 이미 간편 로그인으로 가입하셨다면 바로 로그인됩니다.',
    quickConfirm: null,
    staffNote: loginStaffNote(reason),
    staffWhy: LOGIN_STAFF_REASON,
    emailTitle: EMAIL_TITLE,
    emailIntro: EMAIL_INTRO,
  };
}

/** 🔒 센서가 *"어느 코드가 안내를 갖는가"* 를 물을 수 있게 열어 둔다. */
export const LOGIN_REASON_CODES: readonly string[] = Object.keys(NOTICE);
