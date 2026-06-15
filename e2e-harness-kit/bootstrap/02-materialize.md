# P3. Materialize — 템플릿을 구체 하네스로

목표: `harness.config.yaml` + 선택된 레시피로 `templates/*`의 placeholder를 치환해 대상 repo에 하네스를 생성한다.

## 치환 규칙
- 템플릿의 `{{KEY}}`를 config 값으로 치환한다(GitHub의 `${{ ... }}`는 `$` 접두가 있으므로 건드리지 않는다).
- 전체 키:
  - 앱: `{{BASE_URL}} {{FRAMEWORK}} {{PKG}} {{DEV_COMMAND}} {{LANG}}`
  - 인증: `{{AUTH_RECIPE}} {{STORAGE_STATE}} {{CRED_EMAIL_ENV}} {{CRED_PASSWORD_ENV}} {{EXPIRY_SIGNAL}}`
  - 시딩: `{{TEST_API}} {{SEED_ENDPOINT}} {{SEED_NOTE}}` (test_api=false면 SEED_NOTE에 독립성/속도 저하 경고를 넣는다)
  - 문서 표: `{{CRITICAL_FLOWS_TABLE}}`(flow id/이름/시작/설명), `{{MOCK_TABLE}}`(의존성/위치), `{{BACKLOG}}`(개선 항목)
- 비어 있어야 정상인 키(예: EXPIRY_SIGNAL 없음)는 빈 문자열로 치환하고 해당 문장을 자연스럽게 정리한다.
- 프레임워크 의존 부분(서버 mock 주입 위치, base URL 결정)은 `recipes/framework/<framework>.md`를 따른다.
- 인증 픽스처 본문은 `recipes/auth/<recipe>.md`의 패턴으로 구현한다.
- mock 픽스처는 의존성별 위치에 따라 `recipes/mock/browser-route.md` / `server-env.md`를 적용.

## 생성 파일 (대상 repo)
```
AGENTS.md                      # templates/AGENTS.md.tpl 치환. 코드베이스 전반 SSOT.
CLAUDE.md                      # AGENTS.md 심볼릭 링크 (ln -s AGENTS.md CLAUDE.md)
e2e/SSOT.md                    # P2 산출 + 운영 규칙
e2e/specs/                     # (비움; planner가 채움)
e2e/tests/                     # (비움; generator가 채움)
e2e/fixtures/auth.ts           # 선택된 auth 레시피
e2e/fixtures/seed-state.ts     # test_api 유무에 따른 시딩/ fallback
e2e/fixtures/mocks.ts          # 외부 의존성 고정 응답
e2e/helpers/                   # 공통 유틸 (필요 시)
playwright.config.ts           # templates/playwright.config.ts.tpl
.github/workflows/e2e.yml      # ci.provider=github-actions일 때
```

## 의존성 설치
- `<PKG> add -D @playwright/test` (없으면) + `npx playwright install --with-deps chromium`
- healer/디버그용 CLI: `<PKG> add -D @playwright/cli` (또는 전역). 스킬은 `skills/*`를 어댑터 경로에 등록.

## 트리거 설치 (핵심: 에이전트가 바라보고 걸 수 있게)
- **결정론적 트리거**: `templates/triggers/package-scripts.json.tpl`의 scripts를 대상 `package.json`에 병합
  (`e2e:test`, `e2e:test:burn`, `e2e:install`). 기존 scripts는 보존.
- **에이전트 트리거**: `templates/triggers/commands/*.md`를 어댑터 경로에 설치
  - claude → `.claude/commands/`  (슬래시 `/e2e-plan` 등으로 호출)
  - codex  → `.codex/prompts/`
- **자동 관찰(self-register)**: 생성된 `AGENTS.md`에 'E2E 컨트롤' 섹션이 포함되어 있는지 확인한다.
  이 섹션 덕분에 에이전트가 매 세션 시작 시 하네스와 트리거를 자동 인지한다(사용자 재지시 불필요).

## 에이전트 정의 설치 (어댑터)
- claude: `npx playwright init-agents --loop=claude` 실행(있으면) → 산출 `.claude/agents/`·`.mcp.json` 확인.
  이 킷의 `agents/*`는 그 위에 얹는 *오케스트레이션 지침*으로 `adapters/claude/README.md`대로 배치.
- codex: `adapters/codex/README.md`대로 `AGENTS.md`에 절차를 인코딩하고, Playwright MCP를 `~/.codex/config.toml`에 등록,
  `agents/*`를 `.codex/prompts/`로 변환.

## 재실행(업그레이드) 모드
기존 하네스가 있으면 새로 생성하지 않고 파일별 diff를 만들어 사람에게 적용 여부를 제안한다.

## 산출
생성/수정 파일 목록과 설치된 의존성을 한 줄 보고. 이어서 P4.
