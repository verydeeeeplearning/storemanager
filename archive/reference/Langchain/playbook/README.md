# LangChain Harness Engineering Playbook For Store OS

This Playbook is an agent-consumable reference layer built from the local 2026 LangChain article corpus, the local LangChain docs link index, and Store OS runtime contracts.

It is not a product spec and not a replacement for tests. Its job is to help Codex, Claude Code, and similar coding agents implement Store OS harnesses efficiently while preserving local authority.

## Authority Order
1. Store OS local contracts, tests, and plans.
2. Official LangChain docs with full local content.
3. 2026 LangChain blog full content.
4. `docs/llm.txt` links as discovery only.

## Agent Usage
1. Start with `lookup.yml`.
2. Open the relevant cards.
3. Open every `local_contract_refs` path before editing code.
4. Treat `source_refs` as supporting evidence, not authority.
5. Run the checklist tests named by the card or chapter.
6. If a recommendation conflicts with Store OS tests or ports, Store OS wins.

## Handbook (사람용 학습·구현 가이드)
`handbook/` 는 LangChain 생태계로 에이전트를 배우고 구현하려는 **사람 개발자**를 위한 한국어 long-form 핸드북이다(영문 기술용어 병기). 머신 인덱스(`cards/`·`lookup.yml`)와 달리 개념·다이어그램·annotated 코드·결정표·worked example 중심이다.
- 시작점: `handbook/handbook-map.md` (Part 0–12, CH-00..108 목차).
- 각 챕터는 schema-shaped front-matter + 본문. 모든 load-bearing 주장은 로컬 `articles/<slug>/article.md` 또는 contract를 `[src: <slug>]` / `[contract: <path>]` 로 인용한다(citation lint가 강제).
- 블로그는 패턴/아키텍처 증거이지 normative API가 아니다. 소스에 없는 API 표면은 본문에서 "공식 docs 캐싱 필요(discovery-only)"로 플래그된다.

## Build
```powershell
python reference/Langchain/playbook/tools/build_source_maps.py --articles reference/Langchain/manifest.jsonl --docs docs/llm.txt --out reference/Langchain/playbook/source-map
python reference/Langchain/playbook/tools/classify_sources.py --source-map reference/Langchain/playbook/source-map --taxonomy reference/Langchain/playbook/taxonomy.yml
python reference/Langchain/playbook/tools/scaffold_playbook.py
python reference/Langchain/playbook/tools/validate_playbook.py --root reference/Langchain/playbook
```
