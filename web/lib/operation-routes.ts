/**
 * 운영(F02) BFF 의 **경로 허용목록** (PLAN_54 C5 Phase 3).
 *
 * ## 🔴 왜 파일로 꺼냈나 (실측 2026-08-23)
 *
 * 이 판정은 원래 catch-all 라우트 핸들러 **안에** 있었고, 그래서 **테스트가 하나도
 * 없었다.** 같은 레포의 매장 등록 BFF 는 정확히 반대로 해 놓고 그 이유까지 적어 두었다:
 *
 *     순수 함수라 라우트 없이 단독으로 검증한다 — 허용목록은 테스트가 가장 쉬운 방어다.
 *
 * 허용목록은 **보안 표면**이다. 사용자가 준 조각이 그대로 업스트림 경로가 되면 그 라우트는
 * *"우리 인증을 붙여 백엔드 아무 데나 부르는 프록시"* 가 된다. 그 방어를 테스트 없이 두고
 * 있었다.
 *
 * 🔒 **꺼내면서 허용 범위를 넓히지 않았다.** 기존 7경로는 글자 그대로 옮겼고, 새로 더한
 *    것은 C5 Phase 1·2 가 연 세션 수명주기 4개뿐이다.
 */

import { managerCaseId, managerPathToken, type FeatureMutationKind } from '@/lib/manager-bff';

/** 템플릿 버전 조회가 허용하는 운영 종류. */
const TEMPLATE_KINDS = new Set(['open', 'close']);

/**
 * 읽기 경로.
 *
 * 🔒 **`sessions` 단독은 목록**이다(C5 Phase 2). 조각이 하나라고 아무 단어나 통과시키지
 *    않는다 — 정확히 이 단어만 본다.
 */
export function operationsGetTarget(parts: readonly string[]): string | null {
  if (parts.length === 2 && parts[0] === 'declarations' && parts[1] === 'effective') {
    return '/v1/operations/declarations/effective';
  }
  if (parts.length === 1) {
    if(parts[0]==='assignable-members')return '/v1/operations/assignable-members';
    return parts[0] === 'sessions' ? '/v1/operations/sessions' : null;
  }
  if (parts.length === 2 && parts[0] === 'sessions') {
    const sessionId = managerCaseId(parts[1]);
    return sessionId ? `/v1/operations/sessions/${sessionId}` : null;
  }
  if (
    parts.length === 3 &&
    parts[0] === 'templates' &&
    TEMPLATE_KINDS.has(parts[1]) &&
    parts[2] === 'versions'
  ) {
    return `/v1/operations/templates/${parts[1]}/versions`;
  }
  return null;
}

/** 쓰기 경로 해소 결과 — 무엇을 부를지와, 감사·오류 문구가 쓰는 이름. */
export type OperationPostTarget = {
  readonly path: string;
  /**
   * 🔒 `string` 이 아니라 **계약 union** 이다. 자유 문자열로 두면 여기서 지어낸 이름이
   *    본문 검증(`manager-bff`)을 그냥 통과하고, 검증되지 않은 본문이 백엔드로 간다.
   *    실제로 처음에 `string` 으로 뒀다가 `tsc` 가 잡았다.
   */
  readonly feature: FeatureMutationKind;
  /** 매장 범위가 질의문자열로 필요한가. 템플릿 생성은 본문에 담는다. */
  readonly needsStoreId: boolean;
};

export function operationsPostTarget(parts: readonly string[]): OperationPostTarget | null {
  if (parts.length === 1 && parts[0] === 'templates') {
    return { path: '/v1/operations/templates', feature: 'operation-template', needsStoreId: false };
  }
  // 🔴 C5 Phase 1 — 세션을 **만드는** 문. 매장은 본문에 있다(등록 계열과 같은 규약).
  if (parts.length === 1 && parts[0] === 'sessions') {
    return { path: '/v1/operations/sessions', feature: 'operation-session', needsStoreId: false };
  }
  if (parts[0] !== 'sessions') return null;
  const sessionId = managerCaseId(parts[1] ?? '');
  if (!sessionId) return null;

  // 🔒 **경로를 조각으로 합치지 않는다.** 처음엔 `base` 변수를 만들어 이어 붙였는데,
  //    그러자 BFF 경로 대조 센서가 이 6경로를 **못 보게 됐다**(`/v1/` 로 시작하는
  //    리터럴을 찾기 때문이다). 허용목록은 한 줄씩 통째로 읽혀야 한다 — 사람이
  //    grep 할 때도, 센서가 셀 때도.
  if (parts.length === 3) {
    // 🔴 C5 Phase 1 — 개시·종료. 서비스에는 있었는데 문이 없어 점검이 시작될 수 없었다.
    if (parts[2] === 'open') {
      return {
        path: `/v1/operations/sessions/${sessionId}/open`,
        feature: 'operation-session-open',
        needsStoreId: true,
      };
    }
    if (parts[2] === 'close') {
      return {
        path: `/v1/operations/sessions/${sessionId}/close`,
        feature: 'operation-session-close',
        needsStoreId: true,
      };
    }
    if (parts[2] === 'reassign') {
      return {
        path: `/v1/operations/sessions/${sessionId}/reassign`,
        feature: 'operation-reassign',
        needsStoreId: true,
      };
    }
    if (parts[2] === 'notification-previews') {
      return {
        path: `/v1/operations/sessions/${sessionId}/notification-previews`,
        feature: 'operation-notification-preview',
        needsStoreId: true,
      };
    }
    return null;
  }
  if (parts.length === 5 && parts[2] === 'items') {
    const itemId = managerPathToken(parts[3], 100);
    if (!itemId) return null;
    if (parts[4] === 'evidence') {
      return {
        path: `/v1/operations/sessions/${sessionId}/items/${itemId}/evidence`,
        feature: 'operation-evidence',
        needsStoreId: true,
      };
    }
    if (parts[4] === 'evidence-decisions') {
      return {
        path: `/v1/operations/sessions/${sessionId}/items/${itemId}/evidence-decisions`,
        feature: 'operation-evidence-decision',
        needsStoreId: true,
      };
    }
    if (parts[4] === 'waive') {
      return {
        path: `/v1/operations/sessions/${sessionId}/items/${itemId}/waive`,
        feature: 'operation-waive',
        needsStoreId: true,
      };
    }
  }
  return null;
}
