---
description: playbook task키를 card·checklist·pytest·local_contract_refs로 해석한다 (advisory; 충돌 시 Store OS wins).
---
task 키: $ARGUMENTS  (예: hitl_resume·approval_outbox·eval_promotion·model_gateway·sandbox_execution·capability_harness)

LangGraph/deepagents harness 작업의 1차 라우팅. 아래를 순서대로 한다.

1. `archive/reference/Langchain/playbook/lookup.yml` 의 `routes[<키>]` 에서 read(card·playbook·checklist)·tests(pytest 명령)를 추출해 보고한다. 키가 없으면 `routes:` 가용 키 목록을 보여준다.
2. 해당 card(`archive/reference/Langchain/playbook/cards/LC-*.md`)를 열어 **`local_contract_refs` 의 모든 경로를 나열**하고 "코드 수정 전 전부 열라"고 명시한다(refs 미개봉 구현 착수 금지).
3. 2차 심화가 필요하면 `lookup.yml` 의 `handbook_routes[topic]` 에서 CH-xx 챕터를 제시한다(`handbook/` core tier 우선).
4. 공식 LangChain/LangGraph API는 context7 MCP(`resolve-library-id`→`query-docs`) 1차, 없으면 WebFetch. `docs_link_only`는 discovery 전용(구현 근거 인용 금지).

⚠️ playbook card·checklist는 **advisory**다. 충돌 시 Store OS local contracts/tests/plans 우선 (SPEC/TESTING > ports.py > PLAN > playbook > handbook). 위계 정본: `docs/HARNESS_PROTOCOL.md §0`. 배경 지식은 `playbook-lookup` 스킬.
