'use client';

/**
 * 앱 안에서 문맥을 바꾸기 전에 묻는 확인 (PLAN68 U03).
 *
 * `useUnsavedGuard` 는 새로고침·탭 닫기와 이 모듈의 매장 전환 확인에 함께 등록한다. 매장 전환은 앱 안의
 * 동작이라 그 사건이 일어나지 않는다. 그래서 전환을 일으키는 쪽(매장 스위처)이 바꾸기 전에
 * 이 모듈에 묻고, 잃을 것이 있는 화면(매니저 대화)이 무엇을 잃는지 문장으로 등록한다.
 *
 * 🔒 묻기만 한다. 초안을 다른 매장의 대화로 옮기지 않는다(PLAN_68B U03 입력 규칙).
 */

type Guard = () => string | null;

const guards = new Set<Guard>();

/** 잃을 것이 있으면 문장을, 없으면 `null` 을 돌려주는 확인을 등록한다. 해제 함수를 돌려준다. */
export function registerLeaveGuard(guard: Guard): () => void {
  guards.add(guard);
  return () => {
    guards.delete(guard);
  };
}

/**
 * 이 클릭이 앱 안에서 지금 화면을 떠나는 일반 이동인지 판정한다.
 *
 * 새 창·새 탭(수정 키, 가운데 버튼, `target`), 내려받기, 같은 화면 안의 이동은 화면을 떠나지
 * 않으므로 묻지 않는다. 다른 출처(외부 사이트, `mailto:`)로 떠나는 이동은 `beforeunload` 가
 * 이미 묻기 때문에 여기서 다시 묻지 않는다.
 */
export function isInAppLeave(event: MouseEvent, here: URL): boolean {
  if (event.defaultPrevented || event.button !== 0) return false;
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return false;
  const link = event.target instanceof Element ? event.target.closest('a[href]') : null;
  if (!(link instanceof HTMLAnchorElement)) return false;
  if (link.dataset.managerPanelTrigger === 'true') return false;
  const target = link.getAttribute('target');
  if ((target && target !== '_self') || link.hasAttribute('download')) return false;
  const to = new URL(link.href, here);
  return to.origin === here.origin && to.pathname !== here.pathname;
}

/** 계속해도 되면 `true`. 잃을 것이 있으면 그 문장으로 한 번 묻고 답을 따른다. */
export function confirmLeave(): boolean {
  const messages = new Set<string>();
  for (const guard of guards) {
    const message = guard();
    if (message) messages.add(message);
  }
  return messages.size === 0 || globalThis.confirm([...messages].join('\n\n'));
}
