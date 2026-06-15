# 어댑터: Codex (OpenAI)

Codex는 `AGENTS.md`를 직접 읽는다. MCP는 `~/.codex/config.toml`(또는 `codex mcp add`)로 등록한다.
클라우드 샌드박스 모드는 라이브 앱을 직접 못 보므로, 라이브 탐색이 필요한 planner는 **로컬 Codex + MCP**로 돌리거나
계획서(`e2e/specs/*.md`)만 공유받는다.

## 배치 절차
1. **SSOT**: `AGENTS.md`가 곧 진입 컨텍스트. 이 킷이 생성한 AGENTS.md에 `e2e/SSOT.md` 참조가 들어 있다.
2. **Playwright MCP 등록**: `~/.codex/config.toml`에 추가(또는 `codex mcp add playwright -- npx -y @playwright/mcp@latest`):
```toml
[mcp_servers.playwright]
command = "npx"
args = ["-y", "@playwright/mcp@latest"]
```
3. **에이전트 정의 변환**: 이 킷 `agents/{planner,generator,healer}.md`를 `.codex/prompts/`로 복사해
     슬래시 커맨드/프롬프트로 사용. (Codex엔 init-agents loop이 없으므로 정의를 직접 운반한다.)
4. **스킬**: `@playwright/cli`는 `npx skills add microsoft/playwright`(또는 전역 설치)로 두고,
     trace-debug/e2e-debug/flaky-prevention은 이 킷 `skills/*`를 프로젝트 스킬 경로에 둔다.

## 트리거 설치 (프롬프트)
- `templates/triggers/commands/*.md`를 `.codex/prompts/`에 복사 → `/e2e-bootstrap` `/e2e-plan` `/e2e-gen` `/e2e-heal`.
  (`$ARGUMENTS`는 Codex 프롬프트 인자 관례로 매핑.)
- `package.json`에 e2e:* scripts 병합. `AGENTS.md`의 'E2E 컨트롤' 섹션으로 세션마다 자동 관찰됨.

## 실행 흐름
- generator는 Codex의 강점("맡기고 PR 검토")으로:
  `codex exec --full-auto -i e2e/specs/<id>.md "이 계획서로 Playwright 테스트 생성. AGENTS.md/SSOT 컨벤션 준수. 실행 후 실패 수정."`
- planner는 로컬 Codex + Playwright MCP로 라이브 탐색(클라우드 모드엔 부적합).
- healer: CI 실패 trace를 e2e-debug로 받아 trace-debug로 분석 후 수정.

## 입출력 계약 (Claude와 공유)
계획서.md → spec.ts → trace 기반 수정. 이 계약이 고정되어 있어 어느 단계를 어느 도구가 맡아도 호환된다.
