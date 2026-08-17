/**
 * `G2` 오류·예외 판정 — 실패를 **다음 행동**으로 번역한다
 * (스토리보드 `G2` · `SPEC_화면_배선` §5.6·§7.6 · `51` §1·§3·§5 · `21` §3.1).
 *
 * ## 🔴 무엇이 있었나 (2026-08-17)
 *
 * `decideOpsLoad` 가 **401·403·404·409·422·5xx 를 전부 `unavailable` 하나로** 접었고,
 * `DeepSurfaceState` 는 그 하나에 *"잠시 후 다시 시도해 주세요"* 를 붙였다. 그래서
 *
 * - **403**(역할·매장 밖) → 다시 시도해도 **영원히** 안 된다. `G2` 가 존재하는 이유가
 *   정확히 이 403 인데, 그것을 일시 장애로 그리고 있었다.
 * - **401**(세션 만료) → 필요한 것은 재시도가 아니라 **재로그인**이다.
 *
 * BFF 는 이미 상태별 안전 행동을 `UPSTREAM_SAFE_ACTION` 으로 번역해 두었는데
 * (`manager-bff.ts:58`), 화면 쪽 로더가 그 구분을 버리고 있었다. 같은 판단이 두 곳에
 * 있으면 언젠가 어긋나므로 **판정을 한 곳으로 모은다.**
 *
 * ## 🔒 이 파일이 지키는 규칙
 *
 * **재시도가 통하는 실패와 통하지 않는 실패를 같은 문구로 그리지 않는다.** 섞이면 어느
 * 쪽이든 사용자가 헛수고한다 — 열리지 않을 새로고침을 반복하거나, 한 번 누르면 될 것을
 * 포기한다.
 *
 * ## D10 이 지운 것 — 스토리보드에서 **옮기지 않은** 문구
 *
 * 스토리보드(2026-08-14)는 D10(2026-08-16)·웹 전환보다 오래됐다. 그대로 옮기면 폐기한
 * 개념이 문구로 되살아난다 — 그리고 **잘못된 문구는 렌더에 성공하므로** 렌더 테스트가
 * 잡지 못한다([[stale-design-artifact-trap]]).
 *
 * | 원문 | 왜 뺐나 |
 * |---|---|
 * | *"명의자가 권한을 철회한 경우"* | 명의 관계·명의자 동의 전체가 [D10] 으로 소멸 |
 * | *"최근에 본 내용은 계속 볼 수 있어요"* | 오프라인 캐시 없음 — 웹 전환으로 포기 |
 * | *"출퇴근·체크리스트는 저장해 뒀다가 자동으로 보내요"* | 오프라인 큐 포기 |
 *
 * ⚠️ **2026-08-17 정정** — 이 표에는 *"오류 신고하기 → `G3`: `G3` 은 백엔드가 없다"* 가
 * 있었다. **틀렸다.** `POST`·`GET /v1/inquiries` 는 2026-07-13 부터 실재했고 지금은 화면도
 * 있다(`/support` · `/work/support`). 그래서 신고 경로를 되살렸다 — 다만 `traceLabel` 은
 * 그대로 둔다. 참조값은 **문의를 쓸 때 그대로 읽어 주면 되는 것**이라 여전히 쓸모가 있다.
 */

/** 실패의 종류. 🔒 각 값은 **서로 다른 다음 행동**을 뜻한다 — 표시용 세분화가 아니다. */
export type FailureKind =
  /** 기능 게이트. 영구 차단이며 해제 조건이 따로 있다. */
  | 'gated'
  /** 세션 만료. 재로그인해야 한다. */
  | 'signed_out'
  /** 역할·매장 범위 밖. `403 FEATURE_LOCKED` — 설계상 정상 경로다. */
  | 'denied'
  /** 자원이 사라졌다. 목록에서 다시 고른다. */
  | 'stale'
  /** 이미 접수됐거나 상태가 바뀌었다. **실패가 아니다.** */
  | 'conflict'
  /** 요청 자체가 틀렸다. 시간이 고쳐 주지 않는다. */
  | 'invalid'
  /** 일시 장애. 다시 시도하면 열릴 수 있다. */
  | 'transient';

/**
 * HTTP 상태 → 실패 종류.
 *
 * 🔒 **게이트 판정은 여기서 하지 않는다.** 503 이라고 전부 게이트가 아니고, 게이트 여부는
 *    본문의 명시 신호로만 안다(`decideOpsLoad`). 그 판정 결과를 `gated` 로 받는다.
 *
 * 🔒 **모르는 상태는 `transient` 다.** 영구 차단으로 접으면 실제로는 곧 복구될 장애에
 *    "다시 시도할 수 없다"고 말하게 되고, 사용자는 되는 일을 포기한다. 반대 방향의 오해
 *    (헛된 재시도)가 더 싸다.
 */
export function classifyFailure(status: number, gated = false): FailureKind {
  if (gated) return 'gated';
  switch (status) {
    case 401:
      return 'signed_out';
    case 403:
      return 'denied';
    case 404:
    case 410:
      return 'stale';
    case 409:
      return 'conflict';
    case 422:
      return 'invalid';
    default:
      return 'transient';
  }
}

export type FailureAction = {
  readonly label: string;
  readonly href: string;
};

export type FailureCopy = {
  readonly title: string;
  /** 무슨 일이 일어났는지 — 원인을 말한다. */
  readonly what: string;
  /**
   * 다시 시도 버튼을 **보여도 되는가**.
   *
   * 🔒 `false` 인데 본문이 "잠시 후 다시"를 말하면 두 신호가 서로 반대를 가리킨다.
   *    사용자는 기계 판독용 플래그가 아니라 **문구**를 믿는다.
   */
  readonly retryable: boolean;
  readonly actions: readonly FailureAction[];
};

/**
 * 🔒 **역할별 홈으로 보낸다.** `/today`(점주)로 고정하면 직원이 자기 권한으로 열 수 없는
 *    화면에 떨어진다. 루트가 `entryDestination` 으로 역할을 보고 분기한다(`B0`).
 */
const HOME: FailureAction = { label: '홈으로 가기', href: '/' };

/** 잠긴 기능의 **해제 조건**을 말하는 유일한 화면. */
const LOCK_REASON: FailureAction = { label: '잠긴 이유 확인하기', href: '/store' };

const SIGN_IN: FailureAction = { label: '로그인 화면으로', href: '/login' };

/**
 * `G3` 문의 — **막힌 사용자의 출구** (2026-08-17 신설).
 *
 * 🔒 **`signed_out` 에는 붙이지 않는다.** 문의 화면 자체가 로그인을 요구하므로, 세션이
 *    끊긴 사람을 그리로 보내면 로그인 화면으로 되돌아온다 — 출구처럼 보이는 막다른 길이다.
 */
const SUPPORT: FailureAction = { label: '문의하기', href: '/support' };

export function failureCopy(kind: FailureKind, gateNotice?: string): FailureCopy {
  switch (kind) {
    case 'gated':
      return {
        title: gateNotice ?? '아직 열리지 않은 기능입니다.',
        what: '준비되는 대로 이 화면에서 바로 쓸 수 있습니다.',
        // 🔒 플래그가 꺼진 동안에는 몇 번을 눌러도 열리지 않는다.
        retryable: false,
        actions: [LOCK_REASON, SUPPORT, HOME],
      };
    case 'signed_out':
      return {
        title: '로그인이 필요합니다.',
        what: '보안을 위해 일정 시간이 지나면 로그인이 풀립니다. 다시 로그인하면 이어서 쓸 수 있습니다.',
        retryable: false,
        actions: [SIGN_IN],
      };
    case 'denied':
      return {
        title: '이 기능을 사용할 수 없습니다.',
        what:
          '화면에는 보였지만 서버에서 권한을 다시 확인했더니 열려 있지 않았습니다. ' +
          '다른 기기에서 상태가 바뀌었거나, 지금 선택한 매장에서는 쓸 수 없는 기능입니다.',
        // 🔒 `21` §3.1 이중 방어의 **정상 동작**이다 — 버그가 아니므로 재시도를 권하지 않는다.
        retryable: false,
        // 🔒 여기가 `G3` 이 존재하는 이유다. 403 을 맞은 사용자는 스스로 풀 방법이 없고,
        //    출구가 없으면 앱 안에서 할 수 있는 일이 하나도 없다.
        actions: [LOCK_REASON, SUPPORT, HOME],
      };
    case 'stale':
      return {
        title: '찾는 자료가 없습니다.',
        what: '이미 처리되었거나 삭제된 항목일 수 있습니다. 목록에서 다시 선택해 주세요.',
        retryable: false,
        actions: [HOME],
      };
    case 'conflict':
      return {
        title: '이미 접수되었습니다.',
        // 🔒 **실패가 아니라 사실이다.** 사용자가 할 일은 재시도가 아니라 기다리는 것이다.
        what: '같은 요청이 이미 처리 중이거나 상태가 바뀌었습니다. 여러 번 눌러도 같은 처리가 두 번 일어나지 않습니다.',
        retryable: false,
        actions: [HOME],
      };
    case 'invalid':
      return {
        title: '입력한 내용을 다시 확인해 주세요.',
        what: '요청 형식이 올바르지 않아 처리하지 못했습니다. 시간이 지나도 같은 결과입니다.',
        retryable: false,
        actions: [HOME],
      };
    default:
      return {
        title: '일시적인 오류입니다.',
        what: '잠시 후 다시 시도해 주세요. 여러 번 눌러도 같은 처리가 두 번 일어나지 않습니다.',
        retryable: true,
        actions: [HOME],
      };
  }
}

/**
 * 추적 참조 표시 문자열.
 *
 * 🔒 **문의를 쓸 때 그대로 읽어 주면 되는 값**이다. `G3`(`/support`)이 생긴 뒤에도 이것은
 *    남는다 — 문의 본문에 "오류 참조 xxx" 한 줄이 있으면 우리가 그 요청을 바로 찾는다.
 *    없으면 아무것도 그리지 않는다(빈 라벨을 그리면 "참조가 있는데 비었다"로 읽힌다).
 */
export function traceLabel(traceRef: string | null | undefined): string | null {
  return traceRef ? `오류 참조 ${traceRef}` : null;
}
