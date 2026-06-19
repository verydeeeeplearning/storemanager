---
name: playwright-cli
description: 토큰 효율적인 스냅샷 기반으로 라이브 브라우저를 조작하고 selector를 검사하며 trace를 남긴다. generator의 selector 검증과 healer의 디버깅 기반. 공식 @playwright/cli 위에 얹은 하네스용 래퍼.
---

# playwright-cli (래퍼)

이 스킬은 Microsoft 공식 `@playwright/cli`를 *하네스 맥락에서 어떻게 쓰는지*만 규정한다.
명령 자체의 전체 목록은 항상 `npx playwright-cli --help`로 확인한다(버전마다 갱신됨).

## 왜 CLI인가
- 전체 페이지 상태를 스트리밍하는 대신 **스냅샷을 짧은 엘리먼트 ref(e1, e15 …)로** 저장해 토큰을 아낀다.
- 접근성 트리 기반이라 스크린샷 vision 없이도 무엇이 있는지 파악·조작이 결정론적이다.
- 어떤 코딩 에이전트(Claude/Codex/Copilot)든 동일하게 사용 가능.

## 설치 확인
1. `npx playwright-cli --help`가 되면 그대로 사용.
2. 안 되면 dev 의존성으로 추가: `<PKG> add -D @playwright/cli` (또는 전역 `npm i -g @playwright/cli`).

## 핵심 사용 패턴
- 열기/이동: `playwright-cli open <url>` → `playwright-cli snapshot` 으로 ref 목록 확보.
- 조작: 스냅샷의 ref로 지목 — `playwright-cli click e3`, `playwright-cli fill e1 "<value>"`, `press`, `type`.
- 검사: `playwright-cli console`(콘솔 로그), `playwright-cli requests`(네트워크).
- 추적: `playwright-cli tracing-start` … 조작 … `playwright-cli tracing-stop` 으로 trace 생성.
- 종료: `playwright-cli close`.

## 하네스에서의 용도
- generator: 계획서의 각 단계를 실제로 실행해 보며 **최적 locator를 결정**(semantic 우선).
- healer/디버깅: 실패 지점을 재현하고 콘솔·네트워크를 들여다본다(개발자도구와 동형).

## 금지
- 시크릿을 인자로 평문 노출하지 않는다(env 사용).
- 생성한 최종 테스트는 CLI 호출이 아니라 `@playwright/test` spec으로 남긴다(CLI는 탐색·디버깅 도구).
