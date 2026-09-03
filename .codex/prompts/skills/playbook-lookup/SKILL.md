---
name: playbook-lookup
description: 백엔드 커널(LangGraph/deepagents) harness 작업 시 playbook·handbook 2계층 레퍼런스를 어떻게·왜 참조하는지, advisory vs Store OS-wins 우선순위, 공식 API 라이브 검증(context7)을 규정한다. ports.py·hitl_resume·approval_outbox·model_gateway·eval_promotion 등 task 키 라우팅의 배경 지식. (커맨드 연산은 /playbook)
---

# playbook-lookup (참조 규약)

이 스킬은 `archive/reference/Langchain/playbook/` 2계층 레퍼런스를 *하네스 맥락에서 어떻게 쓰는지·왜 그 순서인지*를 규정한다. 키 → card·pytest 의 기계적 추출은 `/playbook <key>` 커맨드가 한다 — 여기서는 판단 기준만 다룬다.

## 2계층 구조

- **1차 — playbook (라우팅·액션)**: `lookup.yml` 의 `routes` 에서 task 키(`hitl_resume`·`approval_outbox`·`eval_promotion`·`model_gateway`·`sandbox_execution`·`capability_harness`)로 card·checklist·pytest 명령을 찾는다. card를 연 뒤 **`local_contract_refs` 의 모든 경로를 코드 수정 전 반드시 연다.** refs 미개봉 상태로 구현을 시작하지 않는다.
- **2차 — handbook (심화 맥락)**: 패턴의 Why/How가 불확실하거나 새 harness 도메인(loop engineering·subagent 설계·context/memory·eval·sandbox)에 처음 진입할 때, `lookup.yml` 의 `handbook_routes[topic]` 에서 챕터를 찾아 `handbook/`(시작점 `handbook/handbook-map.md`, `core` tier 우선)를 참조한다.
- 핸드북 인용은 `[contract: <path>]`/`[src: <slug>]` 토큰이 붙은 주장만 구현 근거로 쓴다. 토큰 없는 문장은 패턴 영감으로만.

## 우선순위 (Store OS wins)

playbook card·checklist·handbook은 **advisory**다. 충돌 시 항상 Store OS 로컬 계약이 이긴다:

```
제품SPEC · TESTING.md > ports.py > PLAN_27/28/29 > 개별 PLAN > playbook card > handbook > docs_link_only
```

위계 정본은 `docs/HARNESS_PROTOCOL.md §0`. playbook이 ports.py·PLAN과 어긋나면 Store OS를 따르고, 필요하면 playbook이 아니라 로컬 계약을 근거로 인용한다.

## 공식 API 검증은 라이브로

- `docs_link_only` 항목(`docs/llm.txt`·`source-map/docs-map.jsonl` 의 외부 URL)은 **discovery 전용**이며 로컬 캐싱 안 됨(resolve 불가, `validate_playbook.py` warning). **API/security/구현 근거로 인용 금지.**
- LangChain/LangGraph API·시그니처·설정 확인이 필요하면 **context7 MCP**(`resolve-library-id` → `query-docs`)를 1차로, 없으면 WebFetch로 공식 docs를 직접 확인한다. agent-building 지식은 비교적 최신이라 모델 weight에 충분치 않을 수 있다.

## 금지

- refs 미개봉 구현 착수.
- playbook/handbook을 Store OS 계약(ports.py·PLAN·TESTING)보다 우선 적용.
- `docs_link_only` URL을 구현·보안 근거로 인용.
