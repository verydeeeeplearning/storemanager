# Harness Engineering Playbook 라우팅 (계층 2)

> **이 파일은 자동으로 적재되지 않는다.**
>
> 🔴 **LangGraph·deepagents harness 작업에 착수할 때 읽는다.** playbook card 를 열기 전에
> 이 라우팅 규칙을 먼저 확인한다. playbook 과 handbook 은 advisory 이고, Store OS 의
> 로컬 계약·테스트·플랜이 항상 우선한다.

## Harness Engineering Playbook
참조는 2계층이다: **playbook = agent 1차(라우팅·액션), handbook = 2차(심화 맥락).**

- **1차 — playbook**: LangGraph/deepagents harness 작업 시 `archive/reference/Langchain/playbook/lookup.yml`을 **먼저** 열어 task 키(예: `hitl_resume`, `approval_outbox`, `eval_promotion`, `sandbox_execution`, `model_gateway`, `capability_harness`)에 대응하는 card·checklist·pytest 명령을 찾는다.
- card를 연 뒤 **`local_contract_refs`에 열거된 모든 경로를 코드 수정 전에 반드시 연다.** refs 미개봉 상태로 구현을 시작하지 않는다.
- playbook card·checklist는 **advisory**다. Store OS local contracts/tests/plans가 항상 우선한다(충돌 시 Store OS wins).
- **2차 — handbook**: 패턴의 Why/How가 불확실하거나 새 harness 도메인(loop engineering, deepagents subagent 설계, context/memory, eval architecture, sandbox isolation 등)에 처음 진입할 때, `lookup.yml`의 `handbook_routes`에서 해당 topic의 챕터를 찾아 `archive/reference/Langchain/playbook/handbook/`(109장, 시작점 `handbook/handbook-map.md`, `core` tier 우선)를 심화 참조한다. agent-building 지식은 비교적 최신이라 모델 weight에 충분치 않을 수 있으므로 이 참조가 중요하다.
- 핸드북에서 `[contract: <path>]`/`[src: <article-slug>]` 인용 토큰이 붙은 주장만 구현 근거로 쓴다. 토큰 없는 문장은 패턴 영감으로만 취급한다.
- **공식 API 검증은 라이브로**: `docs_link_only` 항목(`docs/llm.txt`·`source-map/docs-map.jsonl`의 930개 외부 URL)은 **discovery 전용**이며 로컬에 캐싱돼 있지 않다(resolve 불가, `validate_playbook.py` warning 참고). LangChain/LangGraph API·설정·시그니처 확인이 필요하면 **context7 MCP**(`resolve-library-id` → `query-docs`)를 1차로, 없으면 WebFetch로 공식 docs를 직접 확인한다. `docs_link_only`를 API/security/구현 근거로 인용하지 않는다.

