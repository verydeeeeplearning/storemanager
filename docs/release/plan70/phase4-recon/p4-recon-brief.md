# PLAN_70 Phase 4 사전 조사 공통 지침

레포: `C:\Users\aquap\Desktop\내 가게 매니저` (Windows, Git Bash). 브랜치 `codex/plan70-agent-manager`. 계획서: `docs/plans/PLAN_70_autonomous_manager_agent.md`의 Phase 4(4.1~4.14)와 0.4 Muse 정렬 결정(A5, A6, A8). 설계: `docs/design/autonomous-manager-agent-design-20261007.md` §4.5(middleware 구성), §4.11(먼저 막아야 할 틈 5가지), `docs/design/autonomous-manager-muse-alignment-20261008.md` §4(A5, A6).

## 배경

- Phase 2에서 쓸모없는 코드를 지웠고, Phase 3에서 결함 항목을 고쳤습니다. 설계 문서(2026-10-07)의 `파일:줄`과 사실은 그 뒤 바뀌었을 수 있습니다. 따라서 모든 근거는 HEAD에서 다시 읽습니다.
- Phase 4의 목표: 매니저를 Deep Agents 경로에 올리기 전에 기존 에이전트 경로(patrol, concierge, MON-03 dossier)의 틈을 막습니다. Phase 4 변경은 이 경로 전체에 적용됩니다.
- 설치본: LangChain 1.3.15, LangGraph 1.2.11, deepagents 0.7.5. 공식 API는 설치본으로 확인합니다(`uv run --frozen --no-sync python -c "import deepagents, inspect; ..."`). 모델 기억의 API 지식은 낡았을 수 있습니다. 설치본 소스는 `.venv/Lib/site-packages/deepagents/`, `.venv/Lib/site-packages/langchain/agents/middleware/`에 있습니다.

## 할 일

맡은 질문에 대해 다음을 확인하고 결과 파일에 적습니다.

1. **현재 상태.** 계획서 항목이 말하는 틈이 HEAD에도 그대로 있는지. 근거는 HEAD의 `파일:줄`로 적습니다.
2. **수정 위치.** 고칠 때 바꿔야 하는 파일과 함수, 그 함수를 부르는 곳(빠짐없이). 다른 Phase 4 항목과 같은 파일을 바꾸게 되는지 표시합니다(실행 묶음을 나누는 근거가 됩니다).
3. **RED 시험 안.** 결함을 재현하는 시험의 위치, 이름, 단언. 이미 있는 시험이 무엇을 재고 무엇을 못 재는지. PG가 필요한지.
4. **결정이 필요한 것.** 코드로 정할 수 없고 사용자나 주 세션이 정해야 하는 선택지와 권고안, 그 근거.

## 지킬 것

- **읽기 전용입니다.** 파일을 고치거나 커밋하지 않습니다. 시험도 실행하지 않습니다(다른 프로세스가 시험을 실행 중일 수 있습니다). 설치본 확인용 `uv run --frozen --no-sync python -c ...`처럼 파일을 바꾸지 않는 짧은 명령은 괜찮습니다. 결과 파일 하나만 Write로 씁니다.
- 검색: `git grep -n -w <이름> -- ':!archive/reference'`. 경로 목록이 필요하면 `git ls-files -z`를 씁니다. Python 호출처는 `graft callers`가 놓치므로 grep으로 확인합니다. Git Bash는 `/`로 시작하는 `git grep` 패턴을 경로로 바꾸므로 `'[/]tick'`처럼 씁니다.
- 추정과 확인을 구분합니다. 직접 읽어서 확인한 것은 '확인', 읽지 못했거나 추론한 것은 '추정'으로 적습니다.
- 결과 파일은 한국어 '~합니다' 체로 쓰고, 줄표(—)를 쓰지 않습니다. `[[슬러그]]` 표기를 쓰지 않습니다.

## 결과 파일 형식

```
# Phase 4 사전 조사: <질문 이름>

## 요약
| 항목 | 현재 상태(한 줄) | 수정 위치(파일) | PG 필요 | 결정 필요 |

## 4.x <항목 이름>
- 현재 상태: ...(근거 `파일:줄`)
- 수정 위치: ...(호출처 포함)
- 다른 항목과 겹치는 파일: ...
- RED 시험 안: ...
- 결정이 필요한 것: ...(선택지, 권고안, 근거)
- 확인과 추정: ...
```
