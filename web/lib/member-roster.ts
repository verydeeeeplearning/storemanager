/**
 * 구성원 명부 — 파싱과 어휘 (PLAN_54 C4 Phase 6).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 초대는 되는데 **합류한 사람을 보는 경로가 없었다.** `/settings/members` 는 그 사실을
 * 화면에 적어 두고 있었다:
 *
 *     구성원 명부(이미 합류한 사람 목록)는 아직 조회할 수 없습니다 —
 *     서버가 돌려주는 것은 본인의 권한뿐입니다.
 *
 * 그 진단은 정확했다. `GET /v1/control/memberships` 는 `user_id=본인 AND role=본인역할`
 * 로 걸러 자기 것만 준다. 이제 `GET /v1/control/members` 가 명부를 준다.
 *
 * 🔒 **역할 라벨을 새로 만들지 않는다.** 셸 좌측 하단과 **같은** `ROLE_LABEL`(`role-label`)
 *    을 쓴다 — 같은 역할이 화면마다 다른 말로 보이면 그 둘이 같은 것인지 알 수 없다.
 *    (그리고 `test_contract_enum_label_parity` 가 그 표 하나를 스키마와 대조한다.)
 *
 * ⚠️ `shell-identity` 에서 가져오면 안 된다 — 그 파일은 `next/headers` 를 끌고 오므로
 *    이 모듈을 쓰는 **클라이언트 컴포넌트가 500 이 된다**(2026-08-23 실측).
 */

import { displayDate } from './display-date';
import { ROLE_LABEL } from './role-label';
import type { OpsLoad } from '@/lib/ops-deep';

export type Member = {
  readonly id: string;
  /** `staff.name`. **점주·본사는 null 이다** — 아래 `NO_NAME_REASON` 참조. */
  readonly name: string | null;
  readonly role: string;
  readonly status: string;
  readonly storeId: string | null;
  readonly storeName: string | null;
  readonly joinedAt: string | null;
  readonly isSelf: boolean;
  /** 같은 사람이 다른 매장에도 가진 활성 멤버십 수. 서버가 없으면 0. */
  readonly otherActiveStoreCount: number;
  /** 다른 매장 이름. 전 매장을 보는 역할에게만 채워진다. */
  readonly otherActiveStoreNames: readonly string[];
};

/**
 * 🔒 **세 상태를 구별한다.** 권한 없음(403)은 장애가 아니고, 장애는 빈 명부가 아니다.
 *    셋을 뭉치면 "직원이라 못 본다" 와 "서버가 죽었다" 가 같은 화면이 된다
 *    ([[permanent-block-vs-transient-failure]]).
 */
/*
  🔴 종전 이 타입은 응답 **status 를 버렸다** — 403 만 갈라내고 401·404·409·422·5xx 와
     기능 게이트(503)를 전부 `failed` 하나로 접었다. 그래서 다시 시도하면 열릴 장애와
     영원히 안 열릴 차단이 같은 문구를 받았다(리뷰 B-02).
  🔒 이제 판정은 `error-surface`/`ops-deep` 이 한다 — 여기서 어휘를 새로 만들지 않는다.
*/
export type RosterLoad = { kind: 'loading' } | OpsLoad<Member[]>;

/**
 * 이름이 비는 것은 **누락이 아니라 구조**다 — 화면이 이것을 설명하지 않으면 점주는
 * 자기 이름이 안 나오는 것을 결함으로 읽는다.
 */
export const NO_NAME_REASON =
  '이름은 초대를 수락할 때 입력받습니다. 가입으로 시작한 계정(점주·본사)은 이름이 없습니다.';

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null;
}

/** 파싱 실패(`null`)와 빈 명부(`[]`)를 구별한다 — 후자는 정상 상태가 아니다(최소 1명). */
export function parseRoster(payload: unknown): Member[] | null {
  const envelope = record(payload);
  if (!envelope || !Array.isArray(envelope.items)) return null;

  const members: Member[] = [];
  for (const raw of envelope.items) {
    const item = record(raw);
    // 🔒 `id` 와 `role` 이 없으면 그 행은 그릴 수 없다 — 조용히 버리지 말고 건너뛴 뒤
    //    나머지를 그린다. 한 행 때문에 명부 전체가 사라지는 것이 더 나쁘다.
    if (!item || typeof item.id !== 'string' || typeof item.role !== 'string') continue;
    members.push({
      id: item.id,
      name: text(item.name),
      role: item.role,
      status: typeof item.status === 'string' ? item.status : 'unknown',
      storeId: text(item.store_id),
      storeName: text(item.store_name),
      joinedAt: text(item.joined_at),
      isSelf: item.is_self === true,
      otherActiveStoreCount:
        typeof item.other_active_store_count === 'number' && Number.isInteger(item.other_active_store_count)
          ? Math.max(0, item.other_active_store_count)
          : 0,
      otherActiveStoreNames: Array.isArray(item.other_active_store_names)
        ? item.other_active_store_names.filter((name): name is string => typeof name === 'string')
        : [],
    });
  }
  return members;
}

export function memberRoleLabel(role: string): string {
  // 🔒 모르는 역할을 아무 데나 접지 않는다 — 원문을 그대로 보여 주는 편이 낫다.
  return ROLE_LABEL[role] ?? role;
}

/** 이름 자리에 무엇을 쓸지. **지어내지 않는다.** */
export function memberDisplayName(member: Member): string {
  if (member.name) return member.name;
  return member.isSelf ? '나' : '이름 미등록';
}

/** 어느 범위의 사람인가. `store_id` 가 NULL 이면 테넌트 전역 멤버십이다. */
export function memberScopeLabel(member: Member): string {
  if (member.storeName) return member.storeName;
  if (member.storeId) return '매장 이름 없음';
  return '전 매장';
}

export function joinedLabel(value: string | null): string {
  return displayDate(value) ?? '';
}

/** 이름 없는 사람이 하나라도 있는가 — 그때만 위 설명을 띄운다. */
export function needsNameExplanation(members: readonly Member[]): boolean {
  return members.some((member) => member.name === null);
}
