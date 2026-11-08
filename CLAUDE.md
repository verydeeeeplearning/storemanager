# CLAUDE.md

## 현재 작업 인수인계

Claude도 작업을 시작하기 전에 [최신 PLAN71 인계](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/docs/release/plan71/HANDOFF_next_agent_20261017.md>)를 직접 읽습니다. 공통 진입점은 [HANDOFF.md](HANDOFF.md)이지만 그 안의 PLAN71 링크는 10월 13일 인계를 가리키므로, 20261017 인계를 우선합니다. 사용자 요청으로 2026-10-17에 구현을 중지했으며, 실제 코드는 별도 작업 트리(브랜치 `codex/plan71-handoff-20261017`)에 보존되어 있습니다. 이 안내와 AGENTS.md는 Codex를 포함한 모든 Agent가 같은 인계 문서를 읽도록 연결합니다.

> Claude Code는 이 파일을 세션마다 자동으로 읽는다. 본 레포의 공통 지침은 AGENTS.md 단일 출처를 따른다.
> (Windows 환경이라 심링크 대신 import를 사용한다.)

🔴 **자동으로 적재되는 지침은 `AGENTS.md` 하나뿐이다.** 그 파일은 라우터이며, 상세는
`docs/HARNESS_PROTOCOL.md` 와 `docs/agents/*.md` 에 있고 **자동으로 적재되지 않는다.**
작업에 착수하기 전에 `AGENTS.md` 의 라우팅 표에서 해당 경로를 골라 직접 열어야 한다.
`@import` 를 새로 추가하면 그 파일이 매 세션 적재되므로, 계층 2 문서는 경로로만 참조한다.

@AGENTS.md
