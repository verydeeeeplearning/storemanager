# 어댑터: Claude Code

Claude Code는 `CLAUDE.md`를 읽고 `.claude/agents/`, `.claude/skills/`, `.mcp.json`을 사용한다.
(2026년 중반 기준 Claude Code는 AGENTS.md를 네이티브로 읽지 않으므로 심링크로 잇는다.)

## 배치 절차
1. **SSOT 심링크**: 대상 repo 루트에서 `ln -s AGENTS.md CLAUDE.md`.
   (Windows 등 심링크 불가 환경이면 CLAUDE.md에 `@AGENTS.md` 한 줄 import.)
2. **Playwright 에이전트 정의**: `npx playwright init-agents --loop=claude` 실행.
   → `.claude/agents/`(planner/generator/healer 3종)와 루트 `.mcp.json`(Playwright MCP) 생성.
   - 생성이 안 되면 Playwright 1.56+ 인지, 프로젝트 루트에서 실행했는지 확인.
   - 이 킷의 `agents/*.md`는 그 위에 얹는 *하네스 특화 오케스트레이션 지침*으로 `.claude/agents/`에 보강 배치
     (공식 정의를 덮어쓰지 말고 보완).
3. **스킬 등록**: 이 킷 `skills/*`를 `.claude/skills/`로 복사(또는 `npx skills add`로 공식 playwright-cli 설치 후
     trace-debug/e2e-debug/flaky-prevention만 추가).
4. **MCP**: `.mcp.json`에 Playwright MCP가 있는지 확인(init-agents가 생성). 없으면 추가:
```json
{ "mcpServers": { "playwright": { "command": "npx", "args": ["-y", "@playwright/mcp@latest"] } } }
```

## 트리거 설치 (슬래시 커맨드)
- `templates/triggers/commands/*.md`를 `.claude/commands/`에 복사 → `/e2e-bootstrap` `/e2e-plan` `/e2e-gen` `/e2e-heal`로 호출.
- `templates/triggers/package-scripts.json.tpl`의 scripts를 `package.json`에 병합 → `e2e:test` 등.
- 생성된 `AGENTS.md`(→ CLAUDE.md 심링크)의 'E2E 컨트롤' 섹션으로 세션마다 자동 관찰됨.

## 실행 흐름
- planner/generator는 MCP로 라이브 앱을 검증하며 강하게 동작.
- healer는 trace + 스킬로 디버깅. CI 실패는 e2e-debug 스킬로 trace를 받아 처리.

## 재생성
Playwright 업데이트 시 `init-agents`를 다시 돌려 정의를 갱신한다.
