/**
 * 정책 화면의 **내부 식별자**를 사람 말로 (PLAN_55 Phase D).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-25, 라이브 DOM)
 *
 * `/settings/policy` 가 점주에게 이렇게 말하고 있었다:
 *
 * | 라벨 | 값 |
 * |---|---|
 * | 근거 정책 | `delegation-policy:34f56f0e-f177-5ba2-9b31-3ebd78fcd9b7:v1` |
 * | 정책 지문 | `sha256:064ab8959522a3ab434f6eb13a0507ff49222a8cb7ab0b4e24333ab953091a46` |
 * | 권한 회수 차수 | `0` |
 *
 * 🔴 이 화면은 *"이 에이전트가 내 가게에서 뭘 맘대로 할 수 있나"* 를 점주가 **이해하고
 *    바꾸는** 자리다. 그 자리에서 가장 긴 세 줄이 UUID·해시·은어면, 점주는 이 화면을
 *    자기 것이 아니라고 판단하고 읽기를 그만둔다.
 *
 * ## 🔒 감추는 것이 아니라 **줄이는 것**이다
 *
 * 식별자를 지우면 문제가 생겼을 때 지목할 것이 사라진다(문의·감사·재현). 그래서
 * **짧은 형태를 보여 주고 원문은 `title` 로 남긴다.** 그리고 **자른 값은 잘랐다고
 * 표시한다** — `064ab895` 를 그냥 두면 그것이 지문 전체인 줄 안다.
 *
 * 🔒 **모르는 모양은 원문을 그대로 낸다.** 계약이 바뀌어 `delegation-policy:` 접두사가
 *    사라졌을 때 조용히 빈 칸이 되면, 화면은 "근거가 없다"고 말하는 셈이 된다 —
 *    그건 이 화면에서 가장 비싼 거짓말이다.
 *
 * 🔒 **의존 0 모듈.** 이 어휘를 쓰는 컴포넌트가 클라이언트다.
 */

/** `delegation-policy:<uuid>:v1` 처럼 접두사·UUID·버전으로 이뤄진 참조. */
const POLICY_REF = /^([a-z][a-z0-9-]*):([0-9a-f-]{16,}):v(\d+)$/i;

const REF_KIND_LABEL: Record<string, string> = {
  // 🔴 `위임`(delegation)은 **은퇴한 내부 어휘**다 — 화면 이름을
  //    `정책 · 위임` → `자동 처리 권한` 으로 바꾸면서 지웠는데, 근거 사슬에는
  //    `위임 정책 v2` 로 남아 있었다(실측 2026-08-25 캡처).
  'delegation-policy': '자동 처리 권한',
  'tenant-policy': '본사 정책',
  'store-policy': '매장 정책',
};

export type ShortValue = {
  /** 화면에 보이는 짧은 형태. */
  readonly text: string;
  /** `title` 로 남길 원문. 짧게 만들 수 없었으면 `null`. */
  readonly full: string | null;
};

/**
 * 근거 정책 참조 → `위임 정책 v1`.
 *
 * ⚠️ UUID 부분은 **버린다.** 같은 종류의 정책이 둘 이상 걸릴 때 화면에서 구별해야 할
 *    필요가 생기면 그때 순번을 붙인다 — 지금 계약은 종류마다 하나다.
 */
export function policyRefLabel(ref: string): ShortValue {
  const match = POLICY_REF.exec(ref.trim());
  if (!match) return { text: ref, full: null };
  const kind = REF_KIND_LABEL[match[1].toLowerCase()];
  // 🔒 모르는 접두사는 원문을 낸다 — 지어낸 이름보다 낫다.
  if (!kind) return { text: ref, full: null };
  return { text: `${kind} v${match[3]}`, full: ref };
}

/**
 * `sha256:064ab895…` → `064ab895…` (앞 8자리).
 *
 * 🔒 **자른 값은 잘랐다고 보인다.** 말줄임(`…`)이 없으면 점주는 이것이 지문 전체인 줄
 *    알고, 나중에 다른 곳의 전체 해시와 대조하다 다르다고 판단한다.
 */
export function digestLabel(digest: string): ShortValue {
  const raw = digest.trim();
  const hex = raw.replace(/^sha256:/i, '');
  if (!/^[0-9a-f]{16,}$/i.test(hex)) return { text: raw, full: null };
  return { text: `${hex.slice(0, 8)}…`, full: raw };
}

/**
 * 권한 회수 횟수 → 사람 말.
 *
 * 🔴 *"권한 회수 차수: 0"* 은 이 제품의 은어다. `epoch` 은 내부 단조 카운터이고, 점주가
 *    알아야 하는 사실은 **"지금까지 권한을 되돌린 적이 있는가"** 뿐이다.
 */
export function revocationLabel(epoch: number): string {
  if (!Number.isFinite(epoch) || epoch <= 0) return '되돌린 적 없음';
  return `${epoch}번 되돌림`;
}
