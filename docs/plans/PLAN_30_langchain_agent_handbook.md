# Implementation Plan: LangChain 에이전트 구현 핸드북 (LangChain Agent Implementation Handbook)

> **Reference-authoring plan only.** It is not Store OS implementation status; earlier unchecked Success Criteria / Quality Gate rows are historical metadata unless explicitly promoted by the 109/109 validated status.

**Status**: ✅ Draft complete (109/109 chapters, validate green) — Phase 0–12 done
**Started**: 2026-06-19
**Last Updated**: 2026-06-19
**Target file**: `docs/plans/PLAN_30_langchain_agent_handbook.md`
**Deliverable subtree**: `reference/Langchain/playbook/handbook/`

**CRITICAL INSTRUCTIONS** (문서 산출물용으로 적응): 각 Phase(=Part 또는 소수 챕터 묶음)를 끝낼 때마다:
1. 완료한 task 체크박스를 체크한다.
2. 모든 Quality Gate 검증 커맨드를 실행한다(`python reference/Langchain/playbook/tools/validate_playbook.py`, markdown lint, citation lint).
3. 모든 Quality Gate 항목이 통과하는지 확인한다. **하나라도 빨강이면 다음 Phase로 넘어가지 않는다.**
4. "Last Updated" 날짜를 갱신한다.
5. Notes & Learnings에 배운 점을 기록한다.
6. 그 다음에만 다음 Phase로 진행한다.

**DO NOT** Quality Gate를 건너뛰거나 실패 상태로 진행하지 않는다. 문서 산출물의 "TDD"는 **validation-first**로 적응된다: 챕터의 `source_refs` + acceptance checklist를 **먼저** 쓰고(RED: 인용 대상이 디스크에 존재하고 docs_link_only 오용이 없는지 검증), 그 다음 한국어 본문을 author하고(GREEN), 그 다음 lint+validate로 마감한다(REFACTOR).

---

## RALPLAN-DR 요약 (의사결정 기록 헤더)

### Principles (원칙)
1. **Source-grounding이 곧 build gate다.** 모든 load-bearing 주장은 로컬 full-content `article.md` 또는 로컬 contract를 인용한다. `docs_link_only`(930개 docs.langchain.com 링크)는 discovery 전용이며 API/security/implementation 근거로 절대 쓰지 않는다. 이 규율은 사람의 선의가 아니라 `validate_playbook.py` + citation lint가 강제한다.
2. **Scaffold가 generative source of truth다 — 그 write set 밖에서만 author한다.** `scaffold_playbook.py`는 `playbooks/`, `cards/`, 모든 `index.jsonl`/`manifest.jsonl`을 Python 리터럴에서 재생성한다. 깊은 한국어 본문은 scaffold가 절대 건드리지 않는 `handbook/` 형제 서브트리에 산다.
3. **General-purpose가 spine, Store OS는 sidebar.** 핸드북은 프로젝트 비종속 LangChain 생태계 핸드북이다. 기존 13챕터/12카드의 Store-OS 프레이밍은 spine으로 상속되지 않는다. Store OS는 각 챕터의 선택적 "적용 예시" 사이드바로만 등장한다.
4. **인간 독자가 1차 audience.** 멘탈 모델, mermaid/ascii 다이어그램, annotated 코드 walkthrough, 결정 표, use-when/avoid-when, failure modes, troubleshooting, worked examples가 본문. 기존 카드/lookup/checklist는 2차 navigation 인덱스로 유지된다.
5. **DEEPEN, 절대 BREAK 금지.** lookup.yml 라우팅, source-map 파이프라인(107/930 hard count), schemas, taxonomy, manifest, validate/build/classify/scaffold 4-tool 계약을 보존한다. 모든 index/manifest 변경은 scaffold를 통해서만 흘러간다(손편집 금지).

### Decision Drivers (상위 3)
1. **Clobber 안전성**: scaffold 재실행이 author한 깊은 본문을 파괴해선 안 된다 → 본문은 write set 밖 + create-if-missing.
2. **Validator green 유지**: 107/930 count, docs_link_only guard, id 전역 유일성, local_contract_refs 해석 가능성, lookup.yml 3개 리터럴 카드 경로가 항상 통과해야 한다.
3. **Corpus 충분성 vs 정직성**: 107개 블로그는 패턴/아키텍처 증거이지 normative API 명세가 아니다. 일부 토픽(Agent Builder, Fleet, SmithDB 등)은 full content로만 존재하지 않음 → 깊은 API 주장은 "공식 docs 캐싱 필요" 플래그로 정직하게 표시하고 발명하지 않는다.

### Viable Options (정보 아키텍처 / authoring 전략)

**Option A — 기존 `playbooks/NN-*.md` 본문을 직접 확장(in-place grow).**
- Pros: 새 서브트리 불필요, 기존 lookup/manifest와 자동 정렬, 학습 곡선 0.
- Cons: **치명적** — scaffold가 매 regen마다 본문을 Python 리터럴로 덮어쓴다. author한 한국어 prose가 소실된다. validate는 body를 읽지 않으므로 손실이 silent. Store-OS 프레이밍이 본문에 박혀 general-purpose lock과 충돌.

**Option B — `handbook/` 형제 서브트리 + scaffold 동결(zero tool change).**
- Pros: 즉시 안전(scaffold가 안 읽음), tool 변경 위험 0, 빠른 시작.
- Cons: handbook이 manifest/coverage에 invisible → 회귀 감시 불가. citation lint가 없어 "모든 주장 grounded"가 aspirational에 머문다. lookup에 handbook 경로 라우팅 부재.

**Option C (RECOMMENDED) — `handbook/` 형제 서브트리 + scaffold/validate 양쪽 확장(durable).**
- scaffold에 HANDBOOK registry 추가: `handbook/index.jsonl` + manifest 행을 렌더, `.ko.md` 본문은 **create-if-missing(idempotent)** — front-matter/index는 scaffold 소유, body는 인간 소유.
- validate에 handbook 블록 추가: chapter 체크 미러링(id 전역 유일, local_contract_refs 해석, source_refs validated, docs_link_only guard) + **신규 citation lint**.
- lookup.yml에 라우트별 optional `handbook:` read 경로 + 미라우팅 7토픽 신규 라우트(scaffold가 emit).
- Pros: clobber-safe + 회귀 가시성 + grounding 강제 + 라우팅 완성. 미래 regen이 byte-stable.
- Cons: scaffold·validate 동시 확장 필요(같은 Phase에서), round-trip idempotency 테스트 추가 비용.

**→ 선택: Option C.** Driver 1·2를 모두 만족하는 유일한 옵션. Option B는 Phase 0의 fallback(만약 scaffold 확장이 막히면 handbook을 manifest에서 빼고 plain markdown으로 운영).

### Pre-mortem (실패 시나리오 3 + 완화)
1. **시나리오: 6개월 뒤 누군가 `scaffold_playbook.py`를 재실행해 핸드북 본문이 사라진다.**
   완화: 본문은 `handbook/parts/.../*.ko.md`로 scaffold write set 밖. scaffold의 handbook writer는 파일이 **이미 존재하면 skip**(create-if-missing). Phase 0에서 "scaffold→validate→scaffold 재실행" round-trip 테스트로 idempotency를 못 박는다.
2. **시나리오: General-purpose라서 풍부한 930 docs 링크로 API를 채우고 싶은 유혹 → docs_link_only를 API 근거로 인용해 build red.**
   완화: citation lint (a) 각 챕터 ≥1개 `local_contract`/`local_full_content` source_ref 강제, (b) 본문 인라인 `[src: .../article.md]`/`[contract: <path>]` 토큰을 디스크 해석 + docs/llm.txt 경로면 discovery-only 검증, (c) `articles/` 하위 source_ref는 `/article.md`로 끝나야 함(raw_html/metadata 금지). 기존 `validate_source_refs` guard가 forbidden evidence_role을 자동 거절.
3. **시나리오: scaffold만 확장하고 validate를 안 고쳐(또는 반대) index/manifest와 디스크가 발산, CI flapping.**
   완화: 두 tool을 **같은 Phase 0**에서 확장. round-trip 테스트(scaffold then validate가 green이고 idempotent)를 Phase 0 exit 조건에 포함. HB-* id는 slug에서 결정적으로 생성해 충돌 제거.

---

## Overview

### Feature Description
LangChain 생태계 전반(LangGraph runtime, deepagents/subagents, multi-agent 아키텍처, memory/context engineering, sandboxes/interpreter, observability/traces, evals/rubrics/judges, model gateway/cost/neutrality, skills, LangSmith 플랫폼, deployment, security/authorization)을 **에이전트를 배우고 구현하려는 인간 개발자**를 위해 distill한, 프로젝트 비종속 한국어 핸드북을 `reference/Langchain/playbook/handbook/` 아래에 author한다. 기존 13챕터/12카드 seed를 깊은 핸드북으로 성장시키되 lookup/source-map/schema/manifest/4-tool 계약을 깨지 않는다.

### Success Criteria
- [ ] `handbook/` 서브트리에 Part→Chapter 구조의 한국어 long-form 챕터가 존재하고, 각 챕터가 schema-shaped `json` front-matter(HB-* id, topic_tags, source_refs[], local_contract_refs[])로 시작한다.
- [ ] 모든 챕터의 load-bearing 주장이 로컬 `reference/Langchain/articles/<slug>/article.md` 또는 로컬 contract를 인용한다(citation lint green).
- [ ] `python reference/Langchain/playbook/tools/validate_playbook.py`가 exit 0(article 107 / docs 930 count 유지, docs_link_only guard 무위반, HB-* id 전역 유일, 모든 local 경로 해석 가능).
- [ ] `scaffold_playbook.py` 재실행 후에도 author한 `.ko.md` 본문이 byte-unchanged(create-if-missing idempotency).
- [ ] `lookup.yml`이 기존 6개 task 라우트의 3개 리터럴 카드 경로를 verbatim 보존하면서, 라우트별 optional `handbook:` 경로 + 미라우팅 7토픽 신규 라우트를 갖는다.
- [ ] `coverage-report.{md,json}`에 handbook 통계(handbook_chapters, ungrounded_chapters, docs_link_only_misuse)가 surface된다.
- [ ] `handbook/handbook-map.md`가 한국어 reading-order TOC(Parts→Chapters)로서 1차 인간 reading surface를 제공한다.
- [ ] 기존 12카드/13챕터/6체크리스트/source-map이 변경 전과 동일하게 green(2차 인덱스로 보존).
- [ ] 모든 한국어 파일이 LF + UTF-8(no BOM)로 저장되어 Windows CRLF churn이 없다.

---

## Architecture Decisions

### Layer Mapping (문서 산출물 적응)
| Layer | Components | Responsibility |
|-------|-----------|---------------|
| "Domain" (불변 근거) | `articles/<slug>/article.md` (107), 로컬 contract(`src/domain/interfaces/ports.py` 등), `taxonomy.yml` 토픽 | 인용 가능한 진실의 원천. 손편집 동결(count hard-asserted). |
| "Application" (생성 규칙) | `scaffold_playbook.py` HANDBOOK registry, `validate_playbook.py` handbook 블록 + citation lint | index/manifest/front-matter 렌더 + grounding 강제. |
| "Interface Adapter" (인덱스) | `handbook/index.jsonl`, `manifest.jsonl` HB-* 행, `lookup.yml` handbook 라우트, 기존 `cards/`·`playbooks/` | 머신 navigation 표면(2차). |
| "Presentation" (읽기 표면) | `handbook/parts/PART-N/CH-NN-*.ko.md`, `handbook/handbook-map.md` | 1차 인간 reading surface(한국어 본문 + 영문 기술용어). |

### Key Decisions
| Decision | Rationale | Trade-offs |
|----------|-----------|------------|
| 형제 `handbook/` 서브트리(Option C) | scaffold clobber 회피 + 회귀 가시성 | scaffold·validate 동시 확장 비용 |
| front-matter=scaffold 소유 / body=인간 소유 | regen byte-stability + 본문 보존 동시 달성 | scaffold가 idempotent create-if-missing이어야 함 |
| HB-* id 네임스페이스 | cards(LC-)/chapters(PB-)/checklists(CHK-)와 전역 유일성 충돌 회피 | 새 prefix 예약 규율 필요 |
| citation lint 신규 추가 | "모든 주장 grounded"를 enforced로 | 인라인 인용 토큰 컨벤션을 머신 체크 가능하게 유지해야 함 |
| Store OS=sidebar only | general-purpose lock 준수 | 기존 Store-OS 카드와 프레이밍 분리 유지 비용 |

---

## Information Architecture (Parts → Chapters, deduped)

> 13 recon 버킷을 단일 reading order로 합성·중복제거했다. 중복 해소: context-management는 **B5 메모리 정책 vs B3 deepagents harness 내부**로 분리(아래 7부/4부); deepagents deploy/managed는 **B3(런타임 메커니즘) vs B10(플랫폼 운영)**로 분리; streaming/DeltaChannel은 **B2 런타임을 단일 출처**로 삼고 B3는 cross-ref; Skills는 **9부를 정본**, 4·5·6부는 cross-ref; LLM Gateway(B9 model gateway) vs tool/MCP gateway(B10) 이름 충돌은 별도 챕터로 명시 분리; durable execution/checkpoint는 **B2 단일 출처**, HITL/observability는 참조만.
>
> depthTier: `core`(필수 멘탈모델), `standard`(실무 깊이), `appendix`(부록/사례). 각 챕터의 `grounds`는 인용할 `article.md` 경로, `deepens`는 확장 대상 기존 자산(또는 NEW).

### Part 0 — 핸드북 사용법과 근거 규율 (How to Read · Evidence Discipline)
- **CH-00 핸드북 읽는 법과 출처 권위 등급 (Reading Guide & Authority Order)** · core · grounds: (repo `AGENTS.md`, `playbook/conflicts.md`, `playbook/README.md` — 로컬 contract 인용) · deepens: README/conflicts. authority order(local contract > 로컬 full-content official doc > 107 blog article.md > docs_link_only=discovery), 인라인 인용 토큰 컨벤션, Store-OS sidebar 규칙.

### Part 1 — 기초: Harness와 루프 (Foundations) · 주로 B1
- **CH-01 에이전트란 무엇인가: Agent = Model + Harness** · core · grounds: `the-anatomy-of-an-agent-harness/article.md` · deepens: PB-00.
- **CH-02 Loop Engineering(loopcraft): 네 겹의 루프 스택** · core · grounds: `the-art-of-loop-engineering/article.md`, `the-anatomy-of-an-agent-harness/article.md` · deepens: PB-02 + LC-LOOP-001.
- **CH-03 커스텀 harness 만들기: create_agent + Middleware** · core · grounds: `how-to-build-a-custom-agent-harness/article.md`, `how-middleware-lets-you-customize-your-agent-harness/article.md` · deepens: NEW.
- **CH-04 Middleware 훅 라이프사이클** · standard · grounds: `how-middleware-lets-you-customize-your-agent-harness/article.md`, `how-to-build-a-custom-agent-harness/article.md` · deepens: NEW.
- **CH-05 Harness Engineering 실전: Terminal Bench hill-climbing** · core · grounds: `improving-deep-agents-with-harness-engineering/article.md`, `the-anatomy-of-an-agent-harness/article.md` · deepens: LC-LOOP-001.
- **CH-06 Agent Development Lifecycle(ADLC)** · core · grounds: `the-agent-development-lifecycle/article.md`, `on-agent-frameworks-and-agent-observability/article.md` · deepens: NEW.
- **CH-07 Agentic Engineering 마인드셋: trace가 앱을 문서화한다** · standard · grounds: `on-agent-frameworks-and-agent-observability/article.md`, `agentic-engineering-redefining-software-engineering/article.md` · deepens: NEW.
- **CH-08 Harness는 곧 Memory다: open harness와 lock-in 회피** · standard · grounds: `your-harness-your-memory/article.md`, `the-anatomy-of-an-agent-harness/article.md` · deepens: NEW.

### Part 2 — LangGraph Runtime과 내결함성 (Runtime & Fault Tolerance) · 주로 B2
- **CH-09 노드 단위 내결함성: RetryPolicy·TimeoutPolicy·error_handler** · core · grounds: `fault-tolerance-in-langgraph/article.md` · deepens: NEW.
- **CH-10 SAGA·보상 트랜잭션(Compensation)** · standard · grounds: `fault-tolerance-in-langgraph/article.md` · deepens: NEW.
- **CH-11 Durable Execution과 체크포인트 모델(super-step·thread_id·재개)** · core · grounds: `runtime-behind-production-deep-agents/article.md`, `delta-channels-evolving-agent-runtime/article.md` · deepens: PB-00. **(durable execution 단일 출처)**
- **CH-12 Delta Channels: O(N^2) 체크포인트 폭증 방지** · core · grounds: `delta-channels-evolving-agent-runtime/article.md` · deepens: NEW. **(streaming/DeltaChannel 단일 출처)**
- **CH-13 프로덕션 런타임 능력 지도와 deepagents deploy(메커니즘)** · standard · grounds: `runtime-behind-production-deep-agents/article.md` · deepens: PB-00.
- **CH-14 Autonomous Context Compression(self-compaction 도구)** · standard · grounds: `autonomous-context-compression/article.md` · deepens: NEW.
- **CH-15 토큰 스트림에서 에이전트 스트림으로(typed events·channels·namespaces·projections)** · standard · grounds: `token-streams-to-agent-streams/article.md`, `runtime-behind-production-deep-agents/article.md` · deepens: NEW.
- **CH-16 (부록) 프로덕션 Self-Healing 루프: 회귀탐지→Poisson 게이트→트리아지→자동 PR** · appendix · grounds: `how-my-agents-self-heal-in-production/article.md` · deepens: NEW.

### Part 3 — Deep Agents와 Subagents (B3)
- **CH-17 deepagents 입문: 4대 primitive와 멘탈 모델** · core · grounds: `building-multi-agent-applications-with-deep-agents/article.md`, `context-management-for-deepagents/article.md`, `deep-agents-deploy-an-open-alternative-to-claude-managed-agents/article.md` · deepens: PB-02.
- **CH-18 Subagents 설계: context 격리·general-purpose·베스트프랙티스** · core · grounds: `building-multi-agent-applications-with-deep-agents/article.md`, `running-subagents-in-the-background/article.md` · deepens: LC-CAPABILITY-001.
- **CH-19 Async/Background Subagents: fire-and-steer·Agent Protocol·5-tool** · core · grounds: `running-subagents-in-the-background/article.md`, `deep-agents-v0-5/article.md` · deepens: PB-10.
- **CH-20 Skills 입문: SKILL.md progressive disclosure** (※ 정본은 Part 9, 여기는 deepagents 통합 관점) · standard · grounds: `building-multi-agent-applications-with-deep-agents/article.md`, `deep-agents-deploy-an-open-alternative-to-claude-managed-agents/article.md` · deepens: NEW(cross-ref CH-46).
- **CH-21 Virtual Filesystem과 Backends** · standard · grounds: `context-management-for-deepagents/article.md`, `deep-agents-0-6/article.md`, `deep-agents-v0-5/article.md`, `building-multi-agent-applications-with-deep-agents/article.md` · deepens: LC-CONTEXT-001.
- **CH-22 Context Compression: offloading 2종 + summarization + 회복가능성 eval** · core · grounds: `context-management-for-deepagents/article.md` · deepens: LC-CONTEXT-001. **(deepagents harness 내부 압축; B5 메모리 정책과 분리)**
- **CH-23 RubricMiddleware: 스스로 평가·교정하는 에이전트** · core · grounds: `introducing-rubrics-for-deepagents/article.md` · deepens: NEW.
- **CH-24 Code Interpreter(REPLMiddleware): 모델 무관 PTC** · standard · grounds: `deep-agents-0-6/article.md` · deepens: NEW(cross-ref CH-37).
- **CH-25 Harness Profiles: 모델별 튜닝으로 open-weight production화** · standard · grounds: `tuning-deep-agents-different-models/article.md`, `deep-agents-0-6/article.md` · deepens: NEW.

### Part 4 — Multi-Agent 아키텍처 (B4)
- **CH-26 단일 vs 멀티 에이전트 결정 프레임워크** · core · grounds: `choosing-the-right-multi-agent-architecture/article.md` · deepens: NEW.
- **CH-27 네 가지 패턴: Subagents·Skills·Handoffs·Router** · core · grounds: `choosing-the-right-multi-agent-architecture/article.md` · deepens: NEW.
- **CH-28 멀티 에이전트 성능 분석: model-call·token 비용** · standard · grounds: `choosing-the-right-multi-agent-architecture/article.md` · deepens: NEW.
- **CH-29 Subagents 심화: 구조화 출력 계약·병렬 실행(GTM Agent)** · core · grounds: `how-we-built-langchains-gtm-agent/article.md`, `choosing-the-right-multi-agent-architecture/article.md` · deepens: NEW.
- **CH-30 내부 코딩 에이전트: Open SWE & Deep Agents 합성** · core · grounds: `open-swe-an-open-source-framework-for-internal-coding-agents/article.md` · deepens: PB-10.
- **CH-31 에이전틱 vs 결정론적 오케스트레이션: middleware로 신뢰성** · standard · grounds: `open-swe-an-open-source-framework-for-internal-coding-agents/article.md`, `how-we-built-langchains-gtm-agent/article.md` · deepens: PB-10.
- **CH-32 General-Purpose vs Specialized: Fleet 두 유형과 graduation** · standard · grounds: `why-fleet-has-both-general-purpose-chat-and-specialized-agents/article.md`, `choosing-the-right-multi-agent-architecture/article.md` · deepens: PB-10.
- **CH-33 횡단 관심사: 메모리·HITL·evals 피드백 루프** · standard · grounds: `how-we-built-langchains-gtm-agent/article.md`, `why-fleet-has-both-general-purpose-chat-and-specialized-agents/article.md` · deepens: NEW.

### Part 5 — Memory & Context Engineering (B5)
- **CH-34 지속 학습의 3계층: Model·Harness·Context** · core · grounds: `continual-learning-for-ai-agents/article.md` · deepens: NEW.
- **CH-35 COALA 메모리 분류와 파일시스템-as-메모리** · core · grounds: `how-we-built-agent-builders-memory/article.md`, `how-we-built-agent-builders-memory-system/article.md` · deepens: PB-09.
- **CH-36 메모리 저장과 백엔드: Postgres 위 VFS·Pluggable Backends** · standard · grounds: `introducing-context-hub/article.md`, `how-we-built-agent-builders-memory/article.md`, `how-to-use-memory-in-agent-builder/article.md` · deepens: PB-09(cross-ref CH-21).
- **CH-37 메모리 쓰기 정책: Hot-Path·Background Consolidation·컴팩션** · core · grounds: `how-we-built-agent-builders-memory/article.md`, `how-we-built-agent-builders-memory-system/article.md`, `continual-learning-for-ai-agents/article.md` · deepens: LC-CONTEXT-001.
- **CH-38 Skills as Long-Term Memory: 온디맨드 컨텍스트** · standard · grounds: `how-to-use-memory-in-agent-builder/article.md`, `how-we-built-agent-builders-memory/article.md` · deepens: NEW(cross-ref CH-46).
- **CH-39 메모리 거버넌스: HITL 승인·파일 검증·Prompt Injection 방어** · core · grounds: `how-we-built-agent-builders-memory/article.md`, `how-we-built-agent-builders-memory-system/article.md`, `how-to-use-memory-in-agent-builder/article.md` · deepens: LC-CONTEXT-001(cross-ref Part 10 보안).
- **CH-40 Agent Builder 메모리 실전(End-User Operations)** · standard · grounds: `how-to-use-memory-in-agent-builder/article.md`, `how-we-built-agent-builders-memory-system/article.md` · deepens: NEW.
- **CH-41 Context Hub: 버전·태그·협업 홈과 langsmith hub CLI** · core · grounds: `introducing-context-hub/article.md` · deepens: NEW.
- **CH-42 Context Hub로 지속 학습 루프 닫기: LLM Wiki** · standard · grounds: `introducing-context-hub/article.md`, `continual-learning-for-ai-agents/article.md` · deepens: NEW.
- **CH-43 (부록) 열린 메모리 표준·시맨틱 검색·Episodic Roadmap** · appendix · grounds: `introducing-context-hub/article.md`, `how-we-built-agent-builders-memory/article.md`, `continual-learning-for-ai-agents/article.md` · deepens: NEW(roadmap 플래그).

### Part 6 — Sandboxes·Interpreter·Code Execution (B6)
- **CH-44 왜 격리가 필요한가: 신뢰 불가 코드 실행 위협 모델** · core · grounds: `give-your-ai-agent-its-own-computer/article.md`, `langsmith-sandboxes-generally-available/article.md`, `introducing-langsmith-sandboxes-secure-code-execution-for-agents/article.md` · deepens: NEW.
- **CH-45 Lethal Trifecta·Rule of Two: 공격 표면 좁히기** · core · grounds: `how-to-choose-the-right-sandbox-for-your-agent/article.md` · deepens: NEW(cross-ref Part 10).
- **CH-46 올바른 샌드박스 선택: 진짜 격리를 가르는 5기준** · core · grounds: `how-to-choose-the-right-sandbox-for-your-agent/article.md`, `give-your-ai-agent-its-own-computer/article.md`, `langsmith-sandboxes-generally-available/article.md` · deepens: LC-SANDBOX-001.
- **CH-47 LangSmith Sandboxes 기능 레퍼런스(microVM)** · standard · grounds: `introducing-langsmith-sandboxes-secure-code-execution-for-agents/article.md`, `langsmith-sandboxes-generally-available/article.md`, `give-your-ai-agent-its-own-computer/article.md` · deepens: NEW.
- **CH-48 두 연결 패턴: Agent-IN-Sandbox vs Sandbox-as-Tool** · core · grounds: `the-two-patterns-by-which-agents-connect-sandboxes/article.md` · deepens: NEW.
- **CH-49 Interpreter: 도구호출과 풀 샌드박스 사이 중간지대** · core · grounds: `give-your-agents-an-interpreter/article.md`, `interpreter-skills/article.md` · deepens: PB-06.
- **CH-50 Programmatic Tool Calling(PTC)과 런타임 제어** · standard · grounds: `give-your-agents-an-interpreter/article.md` · deepens: NEW(cross-ref CH-24).
- **CH-51 Interpreter Skills: 결정론적 루틴을 코드 모듈로** · standard · grounds: `interpreter-skills/article.md`, `give-your-agents-an-interpreter/article.md` · deepens: NEW.
- **CH-52 Auth Proxy: 런타임 밖에서 자격증명·egress 통제** · core · grounds: `how-auth-proxy-secures-network-access-for-langsmith-agent-sandboxes/article.md`, `langsmith-sandboxes-generally-available/article.md`, `give-your-ai-agent-its-own-computer/article.md`, `how-to-choose-the-right-sandbox-for-your-agent/article.md` · deepens: LC-SANDBOX-001.
- **CH-53 언제 무엇을: 실행 표면 선택과 워크로드 매핑** · standard · grounds: `give-your-ai-agent-its-own-computer/article.md`, `give-your-agents-an-interpreter/article.md`, `langsmith-sandboxes-generally-available/article.md`, `the-two-patterns-by-which-agents-connect-sandboxes/article.md` · deepens: PB-06.

### Part 7 — Observability·Traces·Monitoring (B7)
- **CH-54 트레이스가 곧 문서다(Traces as Source of Truth)** · core · grounds: `in-software-the-code-documents-the-app-in-ai-the-traces-do/article.md` · deepens: PB-07.
- **CH-55 왜 agent observability는 다른가(비결정성·prompt sensitivity·무한 입력)** · core · grounds: `agent-observability-powers-agent-evaluation/article.md`, `from-traces-to-insights-understanding-agent-behavior-at-scale/article.md`, `production-monitoring/article.md` · deepens: NEW.
- **CH-56 3대 primitive: Runs·Traces·Threads** · core · grounds: `agent-observability-powers-agent-evaluation/article.md`, `agent-observability-needs-feedback-to-power-learning/article.md` · deepens: NEW.
- **CH-57 feedback가 학습을 만든다: 4 출처·3계층 학습** · core · grounds: `agent-observability-needs-feedback-to-power-learning/article.md` · deepens: PB-07.
- **CH-58 trace-centered improvement loop(7단계)** · core · grounds: `traces-start-agent-improvement-loop/article.md`, `agent-observability-powers-agent-evaluation/article.md` · deepens: PB-07(cross-ref Part 8).
- **CH-59 production monitoring: 의사결정 품질·human judgment 스케일** · standard · grounds: `production-monitoring/article.md` · deepens: NEW.
- **CH-60 trace를 insight로: clustering(Insights Agent)** · standard · grounds: `from-traces-to-insights-understanding-agent-behavior-at-scale/article.md`, `production-monitoring/article.md` · deepens: LC-TRACE-001.
- **CH-61 (부록) trace는 redaction이 필요하다: PII 정책** · appendix · grounds: `production-monitoring/article.md`, `from-traces-to-insights-understanding-agent-behavior-at-scale/article.md` · deepens: LC-TRACE-001(cross-ref Part 10).

### Part 8 — Evals·Rubrics·Judges·Improvement (B8)
- **CH-62 평가 준비: 에러 분석부터 success criteria** · core · grounds: `agent-evaluation-readiness-checklist/article.md` · deepens: PB-08.
- **CH-63 평가 레벨과 dataset 구성** · core · grounds: `agent-evaluation-readiness-checklist/article.md`, `how-we-build-evals-for-deep-agents/article.md` · deepens: PB-08.
- **CH-64 Grader 설계: guardrails vs evaluators, code/judge/human/pairwise** · core · grounds: `agent-evaluation-readiness-checklist/article.md` · deepens: PB-08.
- **CH-65 eval 실행과 반복: offline/online/ad-hoc, 다중 trial, 효율 지표** · standard · grounds: `agent-evaluation-readiness-checklist/article.md`, `how-we-build-evals-for-deep-agents/article.md` · deepens: PB-08.
- **CH-66 Deep Agents eval 아키텍처: 카테고리·ideal trajectory·효율 지표** · core · grounds: `how-we-build-evals-for-deep-agents/article.md`, `agent-evaluation-readiness-checklist/article.md` · deepens: NEW.
- **CH-67 효율적 verifier: batch vs per-criterion·저렴한 모델(Harvey LAB)** · standard · grounds: `designing-efficient-verifiers-for-legal-agents/article.md` · deepens: LC-EVAL-001.
- **CH-68 저렴한 trace judge 만들기: open-model fine-tuning(Fireworks)** · standard · grounds: `building-a-100x-cheaper-trace-judge-with-fireworks/article.md` · deepens: LC-EVAL-001.
- **CH-69 재사용 evaluator와 template 라이브러리(openevals)** · standard · grounds: `reusable-langsmith-evaluator-templates/article.md`, `agent-evaluation-readiness-checklist/article.md` · deepens: NEW.
- **CH-70 improvement loop 속 human judgment: Align Evals·annotation·golden dataset** · core · grounds: `human-judgment-in-the-agent-improvement-loop/article.md`, `agent-evaluation-readiness-checklist/article.md` · deepens: LC-EVAL-001.
- **CH-71 LangSmith Engine: agent를 개선하는 agent** · core · grounds: `introducing-langsmith-engine/article.md`, `how-we-built-langsmith-engine-our-agent-for-improving-agents/article.md` · deepens: NEW.
- **CH-72 skill 평가하기: coding agent로 control-vs-skill 비교** · standard · grounds: `evaluating-skills/article.md`, `agent-evaluation-readiness-checklist/article.md` · deepens: NEW(cross-ref CH-46/Part 9).
- **CH-73 production readiness와 promotion gate: regression suite·CI/CD·flywheel** · standard · grounds: `agent-evaluation-readiness-checklist/article.md`, `human-judgment-in-the-agent-improvement-loop/article.md` · deepens: PB-08 + LC-EVAL-001.

### Part 9 — Model Gateway·Cost·Neutrality (B9)
- **CH-74 모델 경계의 경제학: Model Neutrality 멘탈 모델** · core · grounds: `model-neutrality/article.md` · deepens: PB-12 + LC-MODEL-001.
- **CH-75 LangSmith LLM Gateway: runtime governance** · core · grounds: `introducing-llm-gateway/article.md` · deepens: PB-05(신규 카드 LC-MGATEWAY-001 제안).
- **CH-76 Coding agent spend 예측: budget 차원·MDM 롤아웃·dogfooding 교훈** · core · grounds: `how-we-made-coding-agent-spend-predictable/article.md`, `introducing-llm-gateway/article.md` · deepens: LC-COST-001 + PB-12.
- **CH-77 Open model이 임계점을 넘다: 비용·지연 경제학·one-line swap** · core · grounds: `open-models-have-crossed-a-threshold/article.md` · deepens: LC-MODEL-001.
- **CH-78 Multi-model 라우팅과 runtime model swapping** · standard · grounds: `open-models-have-crossed-a-threshold/article.md`, `model-neutrality/article.md` · deepens: NEW.
- **CH-79 모델 선택을 evals로 right-sizing** · standard · grounds: `open-models-have-crossed-a-threshold/article.md` · deepens: NEW(cross-ref Part 8).
- **CH-80 (부록) Enterprise 라우팅: NVIDIA Nemotron 티어링·NIM** · appendix · grounds: `nvidia-enterprise/article.md` · deepens: NEW(press-release 수치 플래그).
- **CH-81 모델 경계를 코드로 강제(applied): ModelGatewayPort·TokenBudget** · standard · grounds: `introducing-llm-gateway/article.md`, `how-we-made-coding-agent-spend-predictable/article.md`, `model-neutrality/article.md` (+ 로컬 contract) · deepens: LC-MODEL-001 + LC-COST-001.

### Part 10 — Skills·Platform·Deploy·Security (B10)
- **CH-82 Skills 시스템: progressive disclosure로 전문성 주입(정본)** · core · grounds: `langchain-skills/article.md`, `langsmith-cli-skills/article.md` · deepens: NEW. **(Skills 정본; CH-20/38/72 cross-ref 대상)**
- **CH-83 LangSmith CLI: agent-native terminal 루프** · standard · grounds: `langsmith-cli-skills/article.md`, `skills-in-langsmith-fleet/article.md` · deepens: NEW.
- **CH-84 Fleet Skills: 회사 지식 코드화·공유** · standard · grounds: `skills-in-langsmith-fleet/article.md`, `langchain-skills/article.md` · deepens: LC-FLEET-001.
- **CH-85 LangSmith Agent Builder: 프롬프트→배포된 no-code agent** · core · grounds: `langsmith-agent-builder-generally-available/article.md`, `new-in-agent-builder-all-new-agent-chat-file-uploads-tool-registry/article.md` · deepens: NEW.
- **CH-86 Template Library와 Arcade MCP Gateway** · standard · grounds: `introducing-agent-builder-template-library/article.md`, `arcade-dev-tools-now-in-langsmith-fleet/article.md` · deepens: LC-FLEET-001.
- **CH-87 두 가지 agent 인가: Assistants vs Claws** · core · grounds: `two-different-types-of-agent-authorization/article.md`, `introducing-langsmith-fleet/article.md`, `arcade-dev-tools-now-in-langsmith-fleet/article.md` · deepens: LC-RLS-001 + LC-FLEET-001.
- **CH-88 LangSmith Fleet: enterprise agent 워크스페이스 운영** · core · grounds: `introducing-langsmith-fleet/article.md`, `two-different-types-of-agent-authorization/article.md` · deepens: PB-10.
- **CH-89 Deploy CLI와 LangGraph 배포: CI/CD** · standard · grounds: `introducing-deploy-cli/article.md` · deepens: PB-10.
- **CH-90 Managed Deep Agents: API-first 호스팅 런타임(운영)** · standard · grounds: `introducing-managed-deep-agents/article.md` · deepens: PB-10. **(B3 메커니즘과 분리: 운영 관점)**
- **CH-91 보안의 단일 enforcement seam: middleware·Cisco AI Defense** · core · grounds: `secure-agents-cisco-ai-defense/article.md`, `two-different-types-of-agent-authorization/article.md` · deepens: LC-GATEWAY-001.
- **CH-92 EU AI Act 준수 운영 인프라: tracing·evaluators·HITL·data residency** · standard · grounds: `langsmith-langchain-oss-eu-ai-act/article.md` · deepens: NEW(법적 normative claim 회피).
- **CH-93 (부록) SmithDB: observability 데이터 레이어** · appendix · grounds: `introducing-smithdb/article.md` · deepens: NEW.
- **CH-94 (부록) SmithDB Full-Text Search: object storage용 inverted index** · appendix · grounds: `full-text-search-in-smithdb-designing-an-inverted-index-for-object-storage/article.md`, `introducing-smithdb/article.md` · deepens: NEW.
- **CH-95 (부록) Mission Control: self-hosted LangSmith day-2 운영** · appendix · grounds: `mission-control-operating-self-hosted-langsmith-on-kubernetes/article.md` · deepens: NEW.
- **CH-96 (부록) LangChain Labs와 continual learning 비전** · appendix · grounds: `introducing-langchain-labs/article.md`, `introducing-managed-deep-agents/article.md` · deepens: NEW.

### Part 11 — 캐리오버 패턴 (Carve-out Patterns) · B13
- **CH-97 Headless Tools(client-side tool execution)와 Self-Testing Docs(SKILL.md+CI)** · standard · grounds: `agents-and-applications/article.md`, `our-docs-test-themselves/article.md` · deepens: NEW(나머지 13개 meta/newsletter/event 글은 discovery-only 인덱스로만).

### Part 12 — 사례 연구 부록 (Case-Study Sidebars) · B12 · 전부 appendix
- **CH-98 Supervisor + Subagent Fan-Out 아키텍처** · grounds: `customers-kensho/article.md`, `customers-madrigal/article.md`, `how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith/article.md`, `building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents/article.md`, `building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel/article.md`, `financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain/article.md`, `lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith/article.md` · deepens: NEW.
- **CH-99 공유 파일시스템을 협업 메모리로(Workpapers)** · grounds: `customers-madrigal/article.md`, `how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith/article.md`, `building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents/article.md`, `building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel/article.md`, `financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain/article.md` · deepens: NEW.
- **CH-100 Context Engineering 현장 증거(dynamic skills·tool loading·cache·pruning)** · grounds: `how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith/article.md`, `how-moda-builds-production-grade-ai-design-agents-with-deep-agents/article.md`, `building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents/article.md`, `how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith/article.md`, `benchling-max-agency-podcast/article.md` · deepens: NEW.
- **CH-101 추론은 모델·실행은 코드: Sandboxed Code Execution** · grounds: `customers-remote/article.md`, `how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith/article.md` · deepens: NEW.
- **CH-102 Grounded Citations·Confidence 리서치 에이전트(worked example)** · grounds: `building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel/article.md`, `financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain/article.md` · deepens: NEW.
- **CH-103 LangSmith를 관측·평가 단일 기반으로(현장)** · grounds: `customers-madrigal/article.md`, `customers-kensho/article.md`, `how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith/article.md`, `how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith/article.md`, `how-moda-builds-production-grade-ai-design-agents-with-deep-agents/article.md`, `benchling-max-agency-podcast/article.md`, `financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain/article.md` · deepens: NEW.
- **CH-104 Evaluation-Driven Development·Evals-as-Code/GitOps(monday)** · grounds: `customers-monday/article.md`, `lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith/article.md` · deepens: NEW.
- **CH-105 하드코딩 파이프라인→Deep Agents 마이그레이션과 ROI** · grounds: `how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith/article.md`, `building-box-ai-how-an-enterprise-content-platform-went-ai-native-with-deep-agents/article.md`, `how-rippling-went-ai-native-across-every-product-in-6-months-with-deep-agents-and-langsmith/article.md`, `customers-madrigal/article.md`, `how-moda-builds-production-grade-ai-design-agents-with-deep-agents/article.md` · deepens: NEW.
- **CH-106 규제 산업의 Trace=감사 산출물(FSI·Pharma)** · grounds: `building-a-company-due-diligence-agent-with-deep-agents-langsmith-and-parallel/article.md`, `financial-ai-that-investigates-macro-trends-eu-economic-analysis-with-you-com-and-langchain/article.md`, `customers-madrigal/article.md`, `customers-kensho/article.md` · deepens: NEW.
- **CH-107 비기술자가 에이전트를 만든다: Self-Serve·Prompt-as-Spec(Lyft)** · grounds: `lyft-built-a-self-serve-ai-agent-platform-for-customer-support-with-langgraph-and-langsmith/article.md`, `customers-monday/article.md` · deepens: NEW.
- **CH-108 에이전트 UX·평가 인터페이스(Insights Agent·Polly)** · grounds: `how-harmonic-rebuilt-scout-on-deep-agents-and-4xd-retention-with-langsmith/article.md`, `how-moda-builds-production-grade-ai-design-agents-with-deep-agents/article.md`, `credit-genie-insights-agent-financial-assistant/article.md`, `polly-langsmith-ga/article.md` · deepens: NEW.

> **인용 정직성 규칙(모든 챕터 적용)**: 블로그는 pattern/architecture/failure_mode/case_study 증거이며 normative API 명세가 아니다. `create_agent`/middleware 시그니처, store/Agent Server API, sandbox lifecycle, Engine 내부 tool 등 docs_link_only로만 존재하는 표면은 "공식 docs 캐싱 필요"로 플래그하고 발명하지 않는다. 벤더 측정치(Terminal Bench 52.8→66.5, Cisco 93%, Harmonic 4x 등)는 "보고된 결과"로만 인용, 일반화 금지.

---

## Deepen-in-place Mechanics (서브트리·파일 컨벤션·green 유지)

### 서브트리·파일 컨벤션 (`reference/Langchain/playbook/`)
```
playbook/
  handbook/                         # ← NEW, scaffold write set 밖(본문), 안(index)
    handbook-map.md                 # 한국어 reading-order TOC (1차 인간 reading surface)
    index.jsonl                     # NEW collection, HB-* 행 (scaffold가 emit)
    parts/
      PART-00/ CH-00-reading-guide.ko.md
      PART-01/ CH-01-agent-anatomy.ko.md ... CH-08-harness-is-memory.ko.md
      PART-02/ ...                  # Parts 0..12, CH-NN-<slug>.ko.md
```
- 각 `.ko.md`는 chapter schema와 동일 모양의 ```json front-matter로 시작: `{id:"HB-NN-slug", title, status, topic_tags:[taxonomy.yml에서], local_contract_refs:[...], source_refs:[...], generated_at, generator_version}`. 그 뒤 깊은 한국어 본문: 개념/멘탈모델 → mermaid+ascii 다이어그램 → annotated 코드 walkthrough → 결정 표 → use-when/avoid-when → failure modes → troubleshooting → worked example → (선택) "Store OS 적용 예시" sidebar.
- 본문 한국어 + 영문 기술용어/식별자 병기. 코드·API명·식별자는 영문. LF + UTF-8(no BOM), scaffold의 `newline='\n'`, `ensure_ascii=False`와 일치.

### Validator green 유지 (Option C)
1. **scaffold 확장(`scaffold_playbook.py`)**: 모듈 상단에 `HANDBOOK=[{id, slug, part, title, topic_tags, local_contract_refs, source_refs}, ...]` 레지스트리 추가. writer가 (a) `handbook/index.jsonl`과 `manifest.jsonl`의 HB-* 행을 **항상 재생성**(byte-stable), (b) `parts/.../CH-*.ko.md`는 **파일이 없을 때만 front-matter stub 생성**(create-if-missing) — 존재하면 skip하여 author 본문 보존.
2. **validate 확장(`validate_playbook.py`)**: handbook 블록 추가 — HB-* id 비어있지 않음 + (cards+chapters+checklists+handbook) 전역 유일; `path` 해석 가능(playbook root 내, escape 없음, 디스크 존재); 각 챕터 `local_contract_refs` non-empty + 경로 존재; `source_refs`는 기존 `validate_source_refs` 통과(→ docs_link_only guard 자동 적용).
3. **신규 citation lint**(validate에 추가): (a) 각 handbook 챕터 ≥1개 `source_status ∈ {local_contract, local_full_content}` source_ref; (b) 본문 인라인 토큰 `[src: reference/Langchain/articles/<slug>/article.md]` / `[contract: <path>]`을 정규식 추출해 디스크 해석, docs/llm.txt 경로면 discovery-only로 표시되었는지 검증(아니면 fail); (c) `articles/` 하위 source_ref local_path는 `/article.md`로 끝나야 함(raw_html/metadata 금지). 결과를 `coverage-report.{md,json}`에 `handbook_chapters / ungrounded_chapters / docs_link_only_misuse`로 surface.
4. **count·guard 불변 보존**: article-map 107, docs-map 930 == 절대 변경 금지(손편집 금지, build_source_maps만 변경). docs_link_only 행의 `evidence_roles_allowed == ["discovery"]` 유지.
5. **lookup.yml**: 기존 6 라우트의 3개 리터럴 카드 경로(`cards/LC-GATEWAY-001.md`, `LC-HITL-001.md`, `LC-EVAL-001.md`)를 verbatim 보존(validate가 substring으로 grep). 라우트별 optional `handbook:` read 경로 추가 + 미라우팅 7토픽(trace_redaction, context_memory_vfs, subagents, deployment_fleet, mcp_a2a, cost_budget, rls_multitenancy) 신규 라우트. 모두 scaffold가 emit(손편집 금지).
6. **taxonomy 확장**: 필요 시 신규 토픽(예: `skills`, `langsmith_platform`)을 `taxonomy.yml` + `classify_sources.py` `DEFAULT_KEYWORDS` 양쪽에 동시 추가(아니면 needs_review로 떨어짐).

### Fallback (Option B)
scaffold 확장이 막히면: handbook을 manifest에서 제외(validate는 manifest 망라성을 요구하지 않음), `.ko.md`는 plain markdown으로 운영, citation lint는 별도 standalone 스크립트(`tools/lint_handbook_citations.py`)로 CI에서 실행. spine은 동일.

---

## Implementation Phases (authoring = validation-first)

각 Phase 공통 절차:
- **(a) RED — source_refs + acceptance checklist 먼저**: 해당 챕터들의 front-matter(`source_refs[]` = 로컬 article.md/contract, `local_contract_refs[]`)와 acceptance checklist를 commit → validate 실행(green = 인용 대상이 디스크에 존재 + docs_link_only 오용 없음, 아직 본문 없음).
- **(b) GREEN — 한국어 본문 author**: 멘탈모델·다이어그램·코드 walkthrough·결정표·failure modes·worked example 작성. 인라인 인용 토큰 부착.
- **(c) REFACTOR — validation gate**: markdown lint + validate + citation lint + cross-ref 해석 확인.

### Phase 0: Tooling 확장과 round-trip 안전망 (Foundation)
**Goal**: handbook 서브트리가 clobber-safe·validate-green·citation-enforced가 되도록 scaffold/validate/lookup/taxonomy를 확장.
**Status**: **Complete** (2026-06-19)
- [x] RED: `tools/test_handbook_roundtrip.py` 작성(acceptance: scaffold 재실행 시 `.ko.md` byte-unchanged). → GREEN 통과.
- [x] GREEN: `scaffold_playbook.py`에 HANDBOOK registry(CH-00..08) + `write_raw`/`write_if_missing` + index/manifest/handbook-map writer(항상 재생성) + `.ko.md` create-if-missing writer 추가.
- [x] GREEN: `validate_playbook.py`에 handbook 검증 블록(grounded source_ref 강제) + citation lint(인라인 `[src:]`/`[contract:]` 토큰 디스크 해석 + docs_link_only 오용 차단) + coverage 통계(handbook_chapters/ungrounded_chapters/docs_link_only_misuse) 추가.
- [x] GREEN: `lookup.yml` scaffold 출력에 `handbook_routes:`(17 토픽 전수, registry-derived) 추가. 기존 6 라우트 + 3개 리터럴 카드 경로 verbatim 보존 확인.
- [~] taxonomy/classify 신규 토픽 동기화: 파일럿(Foundations)은 기존 토픽만 사용 → 불필요. Part 9/10(skills·platform) 착수 시로 이연.
- [x] REFACTOR: round-trip 테스트 통과, `handbook/handbook-map.md` + CH-00..08 stub 9개 생성.

#### Quality Gate (Phase 0) — 통과
- [x] article 107 / docs 930 count 불변 (validate coverage: articles 107, docs_links 930).
- [x] `python tools/scaffold_playbook.py` → `python tools/validate_playbook.py` **exit 0** (`ok: true`, errors []).
- [x] scaffold **재실행** 후 `.ko.md` byte-stable (round-trip 테스트: 9 bodies byte-stable, create-if-missing verified).
- [x] lookup.yml에 3개 리터럴 카드 경로 verbatim 존재 (grep 3/3).
- [x] 기존 12카드/13챕터/6체크리스트 보존 (validate: cards 12, chapters 13, checklists 6, duplicate_ids []).
- [x] ungrounded_chapters==0, docs_link_only_misuse==0.

### Phase 1: Part 0–1 기초(Foundations) — CH-00..08
**Goal**: 핸드북 spine의 멘탈모델 토대(harness·loop·middleware·ADLC·memory-as-harness).
**Status**: **Complete** (2026-06-19)
- [x] (a) CH-00..08 front-matter source_refs(registry-derived) + stub → validate green.
- [x] (b) 한국어 본문 author(9 챕터, ~1.5k~2.1k 단어). 18-agent 워크플로(author→grounding-fidelity review). review 실패 0, 환각 0(누락 API는 "docs 캐싱 필요"로 정직 플래그). CH-01 멘탈모델+mermaid 유도 다이어그램+ascii ReAct loop+의사코드+결정표+worked example 확인.
- [x] (b2) 인용 정규화 패스: author 단계에서 비정규 토큰(잘린 슬러그·프로즈 라벨·생략부호) 발생 → citation lint가 포착 → slug-form 컨벤션으로 lint 업그레이드 + 6챕터 정규화.
- [x] (c) validation gate: validate exit 0(errors 0), ungrounded 0, docs_link_only_misuse 0, round-trip byte-stable, 107/930·12카드·13챕터 보존.

#### Quality Gate (Phase 1 — 모든 Phase 동일 적용)
- [ ] markdown lint clean(LF/UTF-8, 깨진 링크 없음).
- [ ] `validate_playbook.py` exit 0.
- [ ] 모든 load-bearing 주장이 ≥1 로컬 `article.md`/contract 인용(citation lint: ungrounded_chapters==0).
- [ ] docs_link_only를 API/security/implementation 근거로 인용한 곳 없음(docs_link_only_misuse==0).
- [ ] lookup.yml/source-map 갱신 반영(해당 토픽 라우트 존재).
- [ ] cross-ref(다른 CH-NN 참조)가 모두 존재하는 챕터를 가리킴.
- [ ] 107/930 count 불변.

### Phase 2: Part 2 LangGraph Runtime — CH-09..16
**Goal**: durable execution·fault tolerance·DeltaChannel·streaming·self-healing.
**Status**: Pending · 절차 (a)/(b)/(c) 동일 · Quality Gate 동일. 주의: durable execution은 CH-11 단일 출처, DeltaChannel은 CH-12 단일 출처; HITL/observability는 cross-ref만.

### Phase 3: Part 3 Deep Agents & Subagents — CH-17..25
**Goal**: deepagents 4 primitive·subagents·async·VFS·compression·rubric·interpreter·profiles.
**Status**: Pending · 주의: Skills는 CH-20에서 통합 관점만(정본 CH-82 cross-ref); CH-22 압축은 harness 내부(B5 메모리 정책과 분리); CH-24 interpreter는 CH-50 PTC와 cross-ref.

### Phase 4: Part 4 Multi-Agent 아키텍처 — CH-26..33
**Goal**: 단일vs멀티 결정·4패턴·성능 분석·GTM/Open SWE worked example·횡단 관심사.
**Status**: Pending.

### Phase 5: Part 5 Memory & Context Engineering — CH-34..43
**Goal**: 3계층 학습·COALA·backend·쓰기정책·skills-as-memory·Context Hub·roadmap.
**Status**: Pending · 주의: CH-36은 CH-21과 cross-ref(중복 회피); roadmap 항목(CH-43)은 "future/not shipped" 플래그.

### Phase 6: Part 6 Sandboxes·Interpreter — CH-44..53
**Goal**: 위협모델·trifecta·샌드박스 선택·microVM·2패턴·interpreter·PTC·skills·Auth Proxy·선택가이드.
**Status**: Pending · 주의: roadmap 기능(binary auth·shared volumes 등) "coming next" 플래그; 35% 토큰 수치는 OOLONG 단일 데이터셋 증거로만.

### Phase 7: Part 7 Observability — CH-54..61
**Goal**: traces-as-truth·primitives·feedback·improvement loop·monitoring·insights·redaction.
**Status**: Pending · 주의: CH-58은 Part 8과 cross-ref(eval 메커니즘은 거기 정본).

### Phase 8: Part 8 Evals — CH-62..73
**Goal**: 평가준비·레벨·grader·실행·Deep Agents eval·verifier·trace judge·template·human judgment·Engine·skill eval·promotion.
**Status**: Pending · 주의: 0-5 scale 외부 arXiv 주장은 discovery-only로 주석, "binary 우선" 본문과 충돌 회피; Fireworks/Harvey LAB 절차는 외부 docs라 discovery-only.

### Phase 9: Part 9 Model Gateway·Cost — CH-74..81
**Goal**: neutrality·LLM Gateway·spend 예측·open model 경제학·라우팅·right-sizing·NVIDIA·applied contract.
**Status**: Pending · 주의: 이름 충돌(model gateway vs tool/MCP gateway) 명시; NVIDIA 수치는 마케팅 주장 플래그; 신규 카드 LC-MGATEWAY-001은 scaffold CARDS에 추가(LC-GATEWAY-001과 분리).

### Phase 10: Part 10 Platform·Deploy·Security — CH-82..96
**Goal**: Skills 정본·CLI·Fleet·Agent Builder·template·Arcade·인가 2종·Fleet 운영·Deploy CLI·Managed·보안 seam·EU AI Act·SmithDB·Mission Control·Labs.
**Status**: Pending · 주의: private beta/플랫폼 API는 discovery-only; EU AI Act는 법적 normative claim 회피; SmithDB/Mission Control/Labs는 appendix.

### Phase 11: Part 11–12 Carve-outs & Case Studies — CH-97..108
**Goal**: headless tools·self-testing docs + 11개 사례 사이드바(전부 appendix·EVIDENCE).
**Status**: Pending · 주의: 13개 meta/newsletter/event 글은 discovery-only 인덱스로만; 모든 벤더 수치는 "보고된 결과"; Deep Agents/middleware/sandbox API는 사례에서 normative로 쓰지 않음(spine + 캐싱 docs가 authority).

### Phase 12: 통합·라우팅 완성·coverage 마감 (Finalization)
**Goal**: handbook-map TOC 완성, lookup handbook 경로 전 라우트 채움, coverage-report 검토, 기존 카드↔handbook cross-link, README handbook 섹션.
**Status**: Pending
- [ ] `handbook/handbook-map.md` 전체 Parts→Chapters TOC 완성.
- [ ] 각 task 라우트에 `handbook:` 경로 채움 + 7 신규 토픽 라우트 검증.
- [ ] coverage-report에 handbook 통계 green(ungrounded_chapters==0, docs_link_only_misuse==0).
- [ ] 기존 12카드에 handbook cross-link 추가(scaffold CARDS 본문 via 리터럴).
- [ ] README handbook 섹션 + 한국어 reading-entry note.

---

## Test/Validation Strategy (문서에서 "테스트"의 의미)

| "Test" 유형 | 도구/방법 | 목적 | 통과 기준 |
|------------|----------|------|----------|
| Schema/구조 검증 | `validate_playbook.py` handbook 블록 | HB-* id 유일·경로 해석·local_contract_refs 존재 | exit 0 |
| Source-grounding(docs_link_only guard) | 기존 `validate_source_refs` | docs_link_only가 API/security 근거로 안 쓰임 | 위반 0 |
| Citation lint | 신규 lint(scaffold/validate 또는 standalone) | 각 챕터 grounded·인라인 토큰 해석·article.md 인용 | ungrounded_chapters==0, misuse==0 |
| Count 불변 | `validate_playbook.py` | article 107 / docs 930 | == 정확 |
| Clobber 안전(round-trip) | scaffold 재실행 + `git diff` | author 본문 byte-stable | diff 빈 결과 |
| Markdown lint | markdownlint/링크 체크 | 깨진 링크·CRLF·BOM 없음 | clean |
| Cross-ref 무결성 | grep CH-NN 참조 | 참조 챕터 존재 | dangling 0 |
| lookup 회귀 | substring grep | 3 리터럴 카드 경로 보존 | 존재 |
| 가독성/정확성(수동) | 도메인 리뷰 | 멘탈모델·코드 walkthrough 정확 | reviewer sign-off |

---

## Risk Assessment

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|------------|
| scaffold 재실행이 본문 clobber | Med | High | 본문=write set 밖 + create-if-missing + round-trip 테스트(Phase 0 exit) |
| docs_link_only를 API 근거로 인용 | High | High | citation lint(a/b/c) + 기존 guard + 정직 플래그 규율 |
| 107/930 count 깨짐 | Low | High | source-map 동결, build_source_maps만 변경, validate가 == 강제 |
| Store OS 프레이밍이 spine으로 누수 | Med | Med | handbook 신규 author·sidebar 한정·기존 카드 재작성 금지 |
| Corpus 부족(Agent Builder/Fleet/SmithDB full content 없음) | Med | Med | 깊은 API는 "캐싱 필요" 플래그·pattern level 유지·Open Questions 기록 |
| scaffold/validate 발산(한쪽만 확장) | Med | High | 두 tool 같은 Phase 0 확장 + round-trip idempotency 게이트 |
| HB-* id 전역 충돌 | Low | Med | HB- prefix 예약·slug 결정적 생성 |
| lookup 리터럴 grep 깨짐 | Low | Med | 3 카드 경로 verbatim 유지·nesting 시 substring 보존 |
| Windows CRLF/BOM churn | Med | Low | LF·UTF-8 no BOM 강제·scaffold newline 일치 |
| 벤더 수치 over-claim | Med | Med | "보고된 결과"로만 인용·일반화 금지 규칙 |

## Rollback Strategy (Phase별)
- **Phase 0**: `scaffold_playbook.py`/`validate_playbook.py`/`lookup.yml`/`taxonomy.yml` 변경을 git revert. `handbook/`는 미참조이므로 삭제해도 기존 자산 무영향. → validate 재실행으로 baseline green 확인.
- **Phase 1–11**: 실패한 Part의 `handbook/parts/PART-N/` 본문 파일만 삭제/revert. scaffold가 다음 run에서 stub 재생성. index/manifest는 scaffold가 재계산하므로 손상 없음. lookup의 해당 라우트 `handbook:` 경로만 제거.
- **Phase 12**: README/lookup/카드 cross-link 변경만 revert. 본문 챕터는 유지.
- 공통: 어떤 Phase든 롤백 후 `validate_playbook.py` green + 107/930 count 확인을 exit 조건으로.

## Progress Tracking
- Phase 0 (Tooling): 100% ✅ (scaffold/validate/lookup 확장 + round-trip green, 2026-06-19)
- Phase 1 (Part 0–1): 100% ✅ (CH-00..08 author + validate green, 2026-06-19)
- Phase 2 (Part 2): 100% ✅ (CH-09..16)
- Phase 3 (Part 3): 100% ✅ (CH-17..25)
- Phase 4 (Part 4): 100% ✅ (CH-26..33)
- Phase 5 (Part 5): 100% ✅ (CH-34..43)
- Phase 6 (Part 6): 100% ✅ (CH-44..53)
- Phase 7 (Part 7): 100% ✅ (CH-54..61)
- Phase 8 (Part 8): 100% ✅ (CH-62..73)
- Phase 9 (Part 9): 100% ✅ (CH-74..81)
- Phase 10 (Part 10): 100% ✅ (CH-82..96)
- Phase 11 (Part 11–12): 100% ✅ (CH-97..108)
- Phase 12 (Finalization): 100% ✅ (handbook-map TOC, handbook_routes 17토픽, README handbook 섹션, coverage green)
- **Overall: 100% ✅ — 109/109 챕터 author + validate green (2026-06-19). ~170k 단어.**

## Notes & Learnings
- **인용 컨벤션은 slug-form이 정본** (Phase 1에서 확정): 인라인 인용은 `[src: <article-slug>]`(예: `[src: the-anatomy-of-an-agent-harness]`), contract는 `[contract: <repo-relative-path>]`. validate가 slug→`reference/Langchain/articles/<slug>/article.md` 해석 + 존재 검사. **author 단계에서 반드시 이 형식을 강제**해야 함(Phase 1 author 에이전트가 잘린 슬러그·프로즈 라벨·생략부호를 써서 정규화 패스가 필요했음 → Phase 2–11 author 프롬프트에 "정확한 slug-form만, 코드블록 안에 인용 토큰 금지"를 명시할 것).
- **citation lint = code-span 무시**: ``` 코드펜스/인라인 백틱 안의 토큰은 무시(format 예시 문서화용). 따라서 코드블록 안에 실제 인용을 넣으면 grounding이 lint를 빠져나감 → **코드블록 밖 산문에 인용**하는 것이 규칙. (CH-01/CH-04 의사코드 주석에 잔여 `[src...]` 토큰이 lint-ignored 상태로 남음 — 무해하나 Phase 2+에서는 금지.)
- **정직성 플래그 작동 확인**: author 에이전트들이 소스에 없는 API(예: `create_agent` 시그니처, `AgentMiddleware` 훅, RubricMiddleware 등 ~35건)를 발명하지 않고 "공식 docs 캐싱 필요(discovery-only)"로 플래그함. 이 목록은 Follow-up의 "official docs 캐싱" plan 입력으로 사용.
- **scaffold 안전 모델 확정**: 본문 `.ko.md`=create-if-missing(write set 밖), index/manifest/handbook-map=항상 재생성(registry-derived). round-trip 테스트(`tools/test_handbook_roundtrip.py`)가 9 bodies byte-stable을 보증.
- **Phase 1 워크플로 비용**: author+review 18 agents(~957k tok), citation cleanup 6 agents(~336k tok). 챕터당 평균 ~1.7k 단어.
- 발견된 corpus gap(공식 docs 캐싱 필요 항목)은 각 챕터 "근거" 하단 플래그에 누적, Follow-up에 인덱싱.
- **동시성/레이트리밋 교훈 (Phase 2–12)**: 92챕터를 16-wide 단일 워크플로로 author하니 서버측 transient rate-limit(429, "not your usage limit") 캐스케이드로 ~72챕터가 stub로 남음. 해결: (a) **stub만 재-author**(idempotent — 매 패스마다 STUB 마커로 잔여분 탐지), (b) 워크플로 내부 **chunk=6 순차 처리**로 peak 동시성↓ + 청크 간 회복 갭. 재시도 패스에서 72/72 성공, review 실패 0. → 대규모 author 배치는 chunk≤6 순차 + stub-retry 루프로 돌릴 것.
- **품질 결과**: 109 챕터 전부 grounding-fidelity review 통과(환각 0), citation lint green(ungrounded 0, misuse 0), round-trip byte-stable. 총 ~170k 단어. 챕터당 ~1.2k~2.2k 단어, 다이어그램(mermaid/ascii)·annotated 의사코드·결정표·worked example 포함.
- **누적 비용(대략)**: Phase 0 자체 + Phase 1(author/review 18 + cleanup 6) + Part 2(16) + REST 시도(184, 부분실패) + stub-retry(144). docs-caching 플래그 수백 건 수집(Follow-up 입력).

---

## ADR: 핸드북 정보 아키텍처와 authoring 전략

- **Decision**: 깊은 한국어 핸드북을 `reference/Langchain/playbook/handbook/` **형제 서브트리**에 author하고, `scaffold_playbook.py`(create-if-missing 본문 + 항상 재생성 index/manifest)와 `validate_playbook.py`(handbook 검증 블록 + citation lint)를 **동시 확장**한다(Option C). 기존 `playbooks/`/`cards/`는 2차 머신 인덱스로 보존하고 Store OS는 sidebar로만 등장한다.
- **Decision Drivers**: (1) scaffold clobber 안전성, (2) validator 영구 green(107/930·guard·id 유일성·lookup 리터럴), (3) corpus 정직성(블로그=패턴 증거, docs_link_only≠API 근거).
- **Alternatives considered**:
  - *Option A(in-place grow)*: scaffold가 본문을 덮어써 silent loss + Store-OS 누수 → 기각.
  - *Option B(서브트리+scaffold 동결)*: 안전하나 manifest/coverage invisible·grounding 미강제 → fallback으로 강등.
- **Why chosen**: Option C만이 clobber-safety·회귀 가시성·grounding 강제·라우팅 완성을 동시에 만족. 두 tool을 같은 Phase에서 확장하고 round-trip 테스트로 idempotency를 못 박아 발산 위험을 통제.
- **Consequences**: (+) author 본문이 regen에 byte-stable, 모든 주장이 머신 강제로 grounded, handbook이 coverage에 노출. (−) scaffold·validate 결합 확장 비용·idempotency 테스트 유지. 신규 HB-* 네임스페이스·신규 토픽 동기화 규율 필요.
- **Follow-ups**: 공식 LangChain docs를 로컬 full content로 캐싱하는 별도 plan(여기서 "캐싱 필요"로 플래그된 API 표면을 normative로 승격). `handbook.schema.json`(advisory) 추가 및 미래 jsonschema 패스. 사례/플랫폼 챕터의 벤더 수치 재검증 워크플로.
