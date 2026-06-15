# AGENTS.md

> 이 레포의 코딩 에이전트(Claude Code / Codex) 공통 지침. Claude Code는 CLAUDE.md(→ 본 파일 심링크)로 읽는다.

## 프로젝트 개요
- 프레임워크: {{FRAMEWORK}} / 패키지매니저: {{PKG}}
- 개발 서버: `{{DEV_COMMAND}}` ({{BASE_URL}})

## E2E 컨트롤 (항상 참조)
> 이 섹션이 하네스의 컨트롤 표면이다. E2E 작업 시 이 트리거를 사용한다. 규칙 상세는 `e2e/SSOT.md`.

**결정론적 트리거 (누구나/CI):**
- `{{PKG}} run e2e:test` — 전체 E2E 실행(센서) · `{{PKG}} run e2e:test:burn` — burn-in · `{{PKG}} run e2e:install` — 브라우저 설치

**에이전트 트리거 (슬래시 커맨드/프롬프트):**
- `/e2e-plan <flow|설명>` — 계획서 생성 · `/e2e-gen <spec>` — spec 생성 · `/e2e-heal [test|PR|run-url]` — 실패 수정 · `/e2e-bootstrap` — 최초 부트스트랩

**자가개선 루프:** 코드 변경 → `e2e:test` → 실패 시 `/e2e-heal` → 수정 → `e2e:test` → green. CI도 동일한 `e2e:test`로 검증.

## E2E 테스트
- E2E 운영·작성 규칙의 단일 출처는 **`e2e/SSOT.md`** 다. E2E 작업 전 반드시 읽는다.
- 테스트: `e2e/tests/*.spec.ts`, 계획서: `e2e/specs/*.md`, 픽스처: `e2e/fixtures/*`.
- 에이전트 역할 정의: planner / generator / healer (아래 어댑터 경로 참조).
- 스킬: playwright-cli, trace-debug, e2e-debug, flaky-prevention.

## 작업 원칙
- 코드 변경 후에는 관련 critical flow의 E2E가 통과하는지 확인한다(센서).
- 테스트 실패는 trace로 진단한다(추측 금지). 앱 버그를 테스트로 가리지 않는다.
- 시크릿은 env로만 다룬다.

## CI
- PR마다 E2E 실행. 실패 시 머지 차단. 실패 trace는 아티팩트로 업로드된다.
- CI 실패는 e2e-debug → healer 순으로 처리한다.
