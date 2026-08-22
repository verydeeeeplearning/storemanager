/**
 * 자동 처리 권한 화면의 로드·쓰기 판정 (PLAN_54 C3 Phase 1).
 *
 * 🔴 **이 화면은 게이트·권한·장애를 한 문장으로 접고 있었다.** 어떤 실패든
 *    *"정책을 불러오지 못했습니다. owner 또는 HQ 권한을 확인해 주세요."* 였다.
 *    기능 플래그가 꺼져 있으면 권한을 아무리 확인해도 열리지 않고, 상류가 죽었으면
 *    그건 권한 문제가 아니다. 이 레포는 그 셋을 가르는 어휘를 이미 갖고 있었는데
 *    (`error-surface`·`ops-deep`·`DeepSurfaceState`) 이 화면만 쓰지 않았다.
 *
 * 🔴 그리고 실패한 뒤에도 본문이 *"정책을 불러오는 중입니다"* 를 유지했다 — `effective`
 *    가 없으면 로딩으로 그렸기 때문이다. 오류는 옆 패널 토스트에만 떠서 **본문과 토스트가
 *    서로 다른 사실**을 말했다.
 *
 * 🔒 **판정을 새로 만들지 않는다.** `decideOpsLoad` 를 그대로 탄다 — 게이트 판별(명시
 *    신호만)과 실패 분류가 두 곳이 되면 언젠가 한쪽만 고쳐진다.
 */

import { classifyFailure, failureCopy } from '@/lib/error-surface';
import { gateFlagOf, gatedFeatureNotice } from '@/lib/feature-flags';
import { isDelegationPolicyList, type DelegationPolicyList } from '@/lib/manager-types';
import { decideOpsLoad, type OpsLoad } from '@/lib/ops-deep';

/** 🔒 로딩은 **실패가 아니다.** 둘을 같은 자리에 그리면 영원한 "불러오는 중" 이 된다. */
export type PolicyLoad = OpsLoad<DelegationPolicyList> | { kind: 'loading' };

/**
 * HTTP 결과 → 로드 상태.
 *
 * 🔒 **요청한 기능의 유효 정책이 응답에 있어야 `ok` 다.** 백엔드는 `featureId` 를 주면
 *    항상 그 기능 하나를 컴파일해 돌려주므로, 없다는 것은 우리가 읽을 수 없는 응답이라는
 *    뜻이다. 빈 `effective` 를 `ok` 로 통과시키면 화면이 그릴 것이 없어 로딩으로 떨어졌다.
 */
export function decidePolicyLoad(
  status: number,
  ok: boolean,
  payload: unknown,
  featureId: string,
): OpsLoad<DelegationPolicyList> {
  return decideOpsLoad(
    status,
    ok,
    payload,
    (value) =>
      isDelegationPolicyList(value)
      && value.effective.some((item) => item.feature_id === featureId)
        ? value
        : null,
    gateFlagOf,
  );
}

export type PolicyWriteKind = 'save' | 'activate';

/**
 * 🔒 **CAS 충돌만 조작별로 다르다.** 무엇이 먼저 바뀌었는지가 다르기 때문이다 — 저장은
 *    같은 정책의 새 version, 되돌리기는 이력 자체다. 나머지는 전부 공용 어휘를 쓴다.
 *    (공용 `conflict` 문구 *"이미 접수되었습니다"* 는 여기서 틀리다 — 접수된 게 아니라
 *    내 기대 version 이 낡은 것이다.)
 */
const CONFLICT: Record<PolicyWriteKind, string> = {
  save: '다른 사용자가 먼저 바꿨습니다. 새 version을 불러온 뒤 다시 시도해 주세요.',
  activate: '정책 이력이 먼저 변경되었습니다. 최신 이력을 불러온 뒤 다시 시도해 주세요.',
};

/**
 * 쓰기 실패 → 한 문장.
 *
 * 🔒 게이트에 *"권한을 확인해 주세요"* 를 붙이지 않는다. 권한은 플래그를 열지 못한다.
 * 🔒 재시도로 열리지 않는 실패에 *"잠시 후"* 를 붙이지 않는다 — 오지 않을 잠시 후다.
 */
export function policyWriteMessage(
  kind: PolicyWriteKind,
  status: number,
  payload: unknown,
): string {
  const flag = status === 503 ? gateFlagOf(payload) : undefined;
  const failure = classifyFailure(status, flag !== undefined);
  if (failure === 'conflict') return CONFLICT[kind];
  if (failure === 'denied') {
    return '이 정책을 바꿀 권한이 없습니다. owner 또는 HQ 계정으로 다시 확인해 주세요.';
  }
  // 🔒 **어느 기능이 잠겼는지 이름을 말한다.** `DeepSurfaceState` 와 같은 문구를 쓴다 —
  //    같은 사실을 두 화면이 다르게 말하면 사용자는 다른 일이 일어난 줄로 읽는다.
  const copy = failureCopy(failure, flag ? gatedFeatureNotice(flag) : undefined);
  return `${copy.title} ${copy.what}`;
}
