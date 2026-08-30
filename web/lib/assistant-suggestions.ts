/**
 * 화면별 첫 질문 (PLAN_55 Phase 5.C · SPEC_에이전트_대화표면_v2 §12).
 *
 * 🔴 **빈 입력창은 아무것도 알려주지 않는다.** 점주는 무엇을 물어도 되는지 모르고,
 *    아무거나 물었다가 *"모르겠어요"* 를 받으면 첫인상이 그것으로 끝난다.
 *
 * 🔒 **답할 수 있는 것만 넣는다.** 여기 있는 문장은 전부 규칙 분류기가 실제로 라우팅하는
 *    형태여야 한다 — `test/unit/infrastructure/test_assistant_suggestions_are_answerable.py`
 *    가 이 파일을 읽어 **실제 분류기에 통과시켜** 고정한다.
 *
 * 🔴 **센서가 Python 인 것이 핵심이다** (실측 2026-08-25). 원래 이 자리에는
 *    `assistant-suggestions.test.ts` 가 고정한다고 적혀 있었는데 **그 파일은 없었고**,
 *    있었더라도 못 했다 — 분류기는 Python 이라 `.ts` 테스트가 닿을 수 있는 곳이 아니다.
 *    칩 문구를 다듬는 것은 웹 파일 한 줄 편집이고, 그 한 줄이 분류기 어휘 밖으로 나가면
 *    화면은 여전히 칩을 그리는데 누르면 *"모르겠어요"* 가 온다.
 *
 * 🔒 **손으로 쓴다.** 자동 생성하면 답 못 하는 것이 섞인다(SPEC v2 §18 D-4).
 *
 * ⚠️ 의존 0 파일이다 — 이 목록을 서버·클라이언트가 함께 읽으므로 무언가를 import 하면
 *    그 파일의 서버 전용 의존이 클라이언트 번들로 따라온다(`import-pulls-the-whole-file`).
 */

export type AssistantSuggestion = {
  /** chip 에 보이는 문장. **그대로** 질문으로 전송된다 — 화면용 축약본을 따로 두지 않는다. */
  readonly text: string;
};

/**
 * 화면 키 → 제안. **모든 화면이 갖지는 않는다** — 없는 것은 미작성이 아니라 의도된 공백이다
 * (그 화면에서 물을 만한 것이 없으면 억지로 만들지 않는다).
 */
export const ASSISTANT_SUGGESTIONS: Readonly<Record<string, readonly AssistantSuggestion[]>> = {
  today: [
    { text: '오늘 뭐부터 봐야 해요?' },
    { text: '매장별 마진 비교해줘' },
  ],
  store: [
    { text: '어디가 제일 마진이 나빠요?' },
    { text: '매장 몇 개예요?' },
  ],
  ops: [
    { text: '오늘 처리할 이슈 있어요?' },
  ],
  notifications: [
    { text: '지금 볼 일이 뭐예요?' },
  ],
};

/** 이 화면에서 권할 질문. 없으면 빈 배열 — chip 줄 자체를 그리지 않는다. */
export function suggestionsFor(screenKey: string): readonly AssistantSuggestion[] {
  return ASSISTANT_SUGGESTIONS[screenKey] ?? [];
}

/**
 * 헤더 진입 버튼의 라벨.
 *
 * 🔒 **그 화면의 대표 질문을 쓴다.** *"AI 에게 물어보기"* 같은 라벨은 무엇을 물을 수
 *    있는지 알려 주지 않고, 그래서 눌러도 빈 입력창 앞에서 멈춘다.
 */
export function entryLabelFor(screenKey: string): string {
  return suggestionsFor(screenKey)[0]?.text ?? '무엇이든 물어보기';
}
