# 내 가게 매니저 — 기술 Feasibility 진단 보고서

**My Shop Manager · Technical Feasibility Diagnosis**

| 항목 | 내용 |
|---|---|
| 문서 버전 | v1.0 |
| 작성일 | 2026년 6월 14일 |
| 진단 대상 | `내가게매니저_제품기획서_v1.0.md`, `내가게매니저_제품SPEC_v1.0.md` |
| 진단 근거 | `reference/` 하위 공식문서 (LangGraph·deepagents·LangSmith / OKF v0.1 SPEC / K-skill / Hermes) |
| 진단 관점 | 5개 (Agent Kernel · Knowledge Plane · 외부 Driver/스킬 · State/보안/NFR · 도메인 룰엔진/스코프) |
| 배포 범위 | 팀 내부 전용 |

---

## 0. 진단 방법론 및 요약 판정

### 0.1 방법론

본 진단은 두 기획 문서의 모든 기술 주장을, 프로젝트 `reference/` 폴더에 수집된 **1차 공식문서**에 직접 대조해 검증했다. 각 항목은 다음 형식으로 판정한다.

- **✅ 타당** — 공식문서로 뒷받침되며 그대로 구현 가능
- **⚠️ 조건부** — 가능하나 문서가 명시하지 않은 추가 설계/주의가 필요
- **❌ 위험·불가/오류** — 사실 오류이거나, 명시된 방식으로는 불가능하거나, 의존 대상이 실재하지 않음

검증에 사용한 핵심 근거 파일:

- LangGraph: `reference/langchain-ecosystem/langchain-ai-docs/src/oss/langgraph/{interrupts,persistence,checkpointers,...}.mdx`
- deepagents: `.../src/oss/deepagents/{permissions,subagents,human-in-the-loop,skills,...}.mdx`
- OKF: `reference/google-open-knowledge-format/OKF-SPEC.md`
- K-skill: `reference/k-skill/{README.md, CLAUDE.md, docs/security-and-secrets.md, docs/sources.md}`

### 0.2 종합 판정 (신호등)

| # | 영역 | 판정 | 한 줄 요약 |
|---|---|---|---|
| A | Agent Kernel (LangGraph + deepagents) | 🟢 **녹색 (타당)** | 핵심 프리미티브(interrupt/HITL/checkpointer/subagent/구조화출력/runtime context)는 모두 공식문서로 확인됨. 단, **권한 강제는 deepagents 기본 기능이 아니라 자체 tool-body 구현이어야 함**. |
| B | OKF Knowledge Plane | 🟢 **녹색 (타당)** | 설계가 OKF v0.1 스펙에 **거의 정확히 부합**(확장필드·permissive 소비·type 자유·index 점진공개 모두 스펙 허용). 리스크는 v0.1 Draft 불안정성(이미 thin adapter로 완화)과 `okf_backlinks` 자체 인덱서 필요. |
| C | K-skill & 정부 API Drivers | 🔴 **적색 (최고위험)** | **기획이 전제한 핵심 스킬(홈택스·세금계산서·정부24·기업마당 지원금·노무)이 K-skill에 존재하지 않음.** K-skill은 개인용 데스크톱·평문 시크릿·제3자 hosted proxy 모델 — B2B 멀티테넌트 서버에 부적합. 핵심 Driver는 사실상 자체 개발 필요. |
| D | State/멀티테넌시/보안/NFR·비용 | 🟡 **황색 (조건부)** | **`FTS5`는 SQLite 기능으로 PostgreSQL/Supabase와 무관 — 사실 오류(tsvector/GIN로 정정).** RLS `current_setting` 방식은 커넥션 풀링 함정 있음. 체크포인터·OKF git·VFS는 RLS 경계 밖이라 테넌트 누출 표면. 비용/카카오 1,000건 한도는 "상시 daemon" 주장과 충돌. |
| E | Hermes 차용 · 룰엔진 · 자율성 · 스코프 | 🟡 **황색 (조건부)** | 백본 단일화(B안) 방향성은 건전. 단 **근로기준법+4대보험+세무 결정적 룰엔진은 소규모 팀에 무거운 빌드(build-vs-buy 재검토 권고)**. 자율성 승급 임계는 통계적으로 순진. SPEC의 15모듈은 MVP 범위를 크게 초과 — Phase 1은 3 capability로 강제 축소 필요. |

### 0.3 한눈에 보는 결론

> 아키텍처 **백본 선택(LangGraph+deepagents+OKF+Supabase)은 기술적으로 타당하고 공식문서로 잘 뒷받침된다.** 진짜 위험은 백본이 아니라 **(1) 한국 정부/세무/노무 통합의 실재성**(C), **(2) 결정적 룰엔진의 빌드 부담**(E), **(3) 스펙에 남은 몇 가지 사실 오류와 멀티테넌시 누출 표면**(D)이다. 이 세 가지가 일정·비용·법적 리스크의 90%를 차지한다.

> **교차검토 합의(2026-06-14 추가):** 타 AI 에이전트의 독립 진단(`내가게매니저_기술적_Feasibility_검증_코멘트_1-2제외.md`)을 본 보고서와 대조한 결과, **두 진단은 핵심 결론에서 강하게 수렴**한다(멀티테넌시 격리, tool-layer 권한 강제, 정부 자동화 read-only/draft 한정, 결정적 룰엔진, K-skill 비-production, Hermes 패턴 한정, OKF 지식 전용). 동시에 타 진단은 본 보고서가 놓친 **구체적 내부 불일치 4건(DDL↔RLS, channel enum, 가격↔MRR, OKF namespace)** 과 **런타임/운영 설계 공백(durable execution·idempotency·HITL 승인 actor·카카오 메시징 제품 분해·직원 모니터링 법적 이슈·trace redaction·비용 모델)** 을 추가로 식별했다. 통합 결과는 **§6 교차검토 통합** 및 갱신된 §3·§4 표에 반영했다. 두 진단 모두 "조건부 실현 가능"으로 일치한다.

---

## A. Agent Kernel (LangGraph + deepagents) — 🟢 타당

### A-1. config로 tenant_id/actor 주입, 메시지에서 파싱 금지 — ✅ 타당

- **주장(SPEC §3.1, §5.2)**: `actor`/`tenant_id`는 `graph.invoke(config={"configurable": ...})`로만 주입, `messages` 내용으로 변경 불가 → 권한 상승 방지.
- **근거**: `deepagents/subagents.mdx`(L765~853)는 `context_schema`/`ToolRuntime[Context]`로 인증 세션 값을 주입하고 tool 내부에서 `runtime.context.user_id`로 읽는 패턴을 공식 제공한다. 이 값은 모델 메시지와 분리된 채널로 전달되며 subagent까지 자동 전파된다.
- **코멘트**: 보안 모델의 핵심 전제가 공식 패턴으로 성립한다. **권고**: 최신 LangChain은 thread/checkpoint용 `configurable`과 타입드 런타임 컨텍스트용 `context=`를 구분한다. SPEC의 `config={"configurable":{"tenant_id","actor"}}` 표기는 동작하지만, 신규 구현 시 `context_schema` 기반 `ToolRuntime[Context]`를 1급 패턴으로 채택할 것(서브에이전트 전파·타입 안전성).

### A-2. 노드 토폴로지 + HITL `interrupt()`/`resume` — ✅ 타당

- **주장(SPEC §3.2, 기획 §9.4)**: `gate` 노드에서 write tool 발생 시 staging + `interrupt()`, 이후 `resume`.
- **근거**: `deepagents/human-in-the-loop.mdx` — `interrupt_on`에 tool명을 매핑하면 `HumanInTheLoopMiddleware`가 추가되고, `approve/edit/reject/respond` 결정을 `Command(resume={"decisions":[...]})`로 재개한다(L116~298). tool 내부에서 `interrupt()` 직접 호출도 지원(L444~565). **체크포인터가 필수**(L762~778).
- **코멘트**: 기획의 propose→staging→interrupt→admin 승인→commit 흐름이 거의 1:1로 매핑된다. 특히 `allowed_decisions=["approve","edit","reject"]`은 "관리자 검토 UI"를 그대로 표현한다. ⚠️ **주의**: HITL은 **반드시 영속 체크포인터(Postgres saver)** 위에서만 동작한다. 카카오처럼 턴 간 시간차가 큰 비동기 채널에서 interrupt를 며칠 뒤 resume하려면 InMemorySaver가 아니라 DB 백엔드 체크포인터가 day-1 필수다.

### A-3. deepagents 하니스(planning/subagent/VFS/compaction) — ✅ 타당 / ⚠️ 일부 주의

- **근거**: `deepagents/subagents.mdx` — `task()` 도구를 통한 컨텍스트 격리(L30~45), subagent별 `tools`/`model`/`system_prompt`/`response_format`/`skills`/`permissions` 지정 가능. **leaf subagent에 write tool 미노출은 `tools` 필드로 강제 가능**(지정 시 상속 tool을 완전 대체, L91).
- **코멘트(SPEC §3.3 "leaf subagent는 write tool 미노출 MUST")**: 구현 가능하나 **명시적 설정이 필요**하다. subagent는 기본적으로 부모 tool을 상속하므로, 위임 subagent에 `tools=[읽기전용 도구만]`을 반드시 지정해야 한다. 누락 시 상속으로 write tool이 새어나간다. → 수용 기준 테스트에 "subagent tool 매트릭스" 추가 권고.
- VFS/compaction: `deepagents/context-engineering.mdx`·`memory.mdx`에 존재. SPEC의 "VFS를 source of truth로 쓰지 않음, 영속은 OKF/State로" 원칙은 올바름.

### A-4. "권한은 프롬프트가 아니라 tool 레이어" + propose/commit 이중화 — ⚠️ 조건부 (가장 중요한 보정)

- **주장(SPEC §5.1, 기획 §9.1)**: 권한을 tool 레이어에서 강제, commit tool 내부 role 재검증.
- **근거**: `deepagents/permissions.mdx` 명시 — **"Permissions only apply to the built-in filesystem tools (`ls/read_file/glob/grep/write_file/edit_file`). Custom tools and MCP tools ... are not covered."**(L39). 즉 deepagents의 `permissions=` 선언형 규칙은 **파일시스템 도구 전용**이며, 본 제품의 `propose_*`/`commit_*`/`domain` 도구(전부 custom tool)에는 자동 적용되지 않는다.
- **코멘트**: 기획의 "tool 레이어 강제" 방향은 옳지만, **그 강제는 deepagents가 공짜로 주지 않는다.** 권한 검사는 ① 각 custom tool 본문에서 `runtime.context.actor.role` 재검증으로, 또는 ② `permissions.mdx`(L41~43)가 권하는 **backend policy hooks**(`/oss/deepagents/backends#add-policy-hooks` — rate limiting/audit logging/content inspection/custom tool 제어)로 직접 구현해야 한다. → **SPEC §5에 "RBAC는 자체 미들웨어/policy hook + tool-body 재검증으로 구현하며, deepagents `permissions=`는 보조적(파일 보호)으로만 쓴다"는 문장을 명시**할 것. (자율성 게이트 `AutonomyState` 조회도 같은 위치에 둔다.)

### A-5. "세션당 1 graph run" + p95 ≤ 8s — ⚠️ 조건부

- **코멘트**: ReAct 루프가 OKF 검색 → State 조회 → 룰엔진 → 생성까지 다중 tool·다중 LLM 왕복을 돌면, Sonnet급 모델 1회 왕복만 2~5초가 흔하다. **3회 이상 tool 왕복이면 p95 8초는 빠듯하다.** SPEC이 이미 명시한 "tool 다수 시 진행 표시"는 올바른 완화책. **권고**: (a) 대화형은 단순 의도엔 tool 1~2회로 끝나는 fast-path 분리, (b) 조사형(상권 브리핑)은 비동기 subagent + "작업 중" 메시지로 SLA 분리, (c) iteration budget을 telemetry로 계측해 8초 목표를 capability별로 재설정.

### A-6. LangSmith eval → autonomy promotion — ✅ 타당 (구현은 자체)

- **근거**: `deepagents/subagents.mdx`(L238~287) — 모든 run은 `lc_agent_name` 메타데이터를 가지며 LangSmith에서 capability/subagent별 필터·dataset·eval이 가능. LangSmith 문서 896개 파일이 reference에 포함되어 관측·평가 인프라 실재 확인.
- **코멘트**: eval→propose→approve 파이프라인은 가능하나 "임계 충족 시 자동 승급 제안"은 LangSmith가 주는 기능이 아니라 **자체 Improvement Worker 로직**이다. (통계적 타당성은 §E-5에서 별도 지적.)

### A-7. 버전·API 드리프트 — ⚠️ 주의

- **코멘트**: deepagents는 문서상 기능별 최소버전이 잘게 쪼개져 있다(예: interrupt 권한 `>=0.6.8`, 구조화출력 `>=0.5.3`, 조건부 interrupt `langchain>=1.3.3`). **빠르게 진화 중인 라이브러리**이므로 (a) 의존 버전 핀 고정, (b) `changelog-py.mdx` 정기 추적, (c) deepagents/langgraph를 thin 어댑터로 감싸 교체 가능성 확보를 권고.

### A 종합 리스크 Top 5

1. **(중)** custom tool RBAC를 deepagents `permissions=`가 막아줄 것이라는 오해 → tool-body/policy-hook 자체 구현 누락 시 권한 우회.
2. **(중)** 비동기 채널 HITL을 위한 영속 체크포인터 미설계 → interrupt 후 resume 실패.
3. **(중)** subagent write tool 상속 누출(명시적 tool 제한 누락).
4. **(중)** p95 8초 SLA가 다중 tool 루프에서 미달.
5. **(저)** 라이브러리 급속 진화에 따른 API 드리프트.

### A 구현 시 반드시 확인할 것

- [ ] Postgres 체크포인터(영속) + 멀티테넌트 thread_id 네이밍 규약.
- [ ] custom tool 권한·자율성 게이트를 backend policy hook + tool-body 재검증으로 이중 구현.
- [ ] subagent별 `tools`/`permissions` 화이트리스트 + 회귀 테스트.
- [ ] `context_schema` 기반 actor/tenant 주입(메시지 비파싱) 침투 테스트.

---

## B. OKF Knowledge Plane — 🟢 타당 (스펙 부합도 높음)

> 결론부터: 기획/SPEC의 OKF 설계는 **OKF v0.1 스펙을 정확히 읽고 설계되었다.** 검증한 8개 항목 중 6개 완전 부합, 2개 경미한 보강 필요.

### B-1. frontmatter 스키마(type 필수, 나머지 선택) — ✅ 타당

- **근거**: `OKF-SPEC.md §4.1` — `type` REQUIRED, `title/description/resource/tags/timestamp`는 Recommended(Optional). SPEC §6.2의 필드 구성과 **정확히 일치**. 누락·창작 필드 없음.

### B-2. `hermes:` 네임스페이스 확장 블록 — ✅ 타당 (스펙이 명시적으로 허용)

- **근거**: `OKF-SPEC.md §4.1 Extensions` — "Producers MAY include any additional keys. Consumers SHOULD preserve unknown keys ... SHOULD NOT reject documents with unrecognized fields." 즉 `hermes.scope/injection_policy/sensitivity/trust_level/review_status/ttl_days` 확장은 **완전히 conformant**.
- **코멘트**: 다만 네임스페이스 키 이름이 `hermes:`인 것은 자사 제품 입장에서 의미가 모호하다(타사 에이전트명). 기획 §10.3은 "호환 위해 namespace 유지"라 했으나, **자체 키(예: `msm:` 또는 `store_os:`)로 두는 편이 장기적으로 명확**하다. 스펙상 키 이름은 자유이므로 변경 무비용.

### B-3. permissive 소비(미지 type/필드/broken link로 거부 금지) — ✅ 타당

- **근거**: `OKF-SPEC.md §9 Conformance` — 소비자는 "missing optional fields / unknown type / unknown keys / broken cross-links / missing index.md"를 이유로 bundle을 거부해서는 **안 된다(MUST NOT)**. SPEC §6.5의 "소비 모델은 permissive" 주장과 일치.

### B-4. 번들 디렉터리 구조 + index.md 점진공개 — ✅ 타당

- **근거**: `OKF-SPEC.md §3, §3.1, §6` — `index.md`/`log.md`는 예약 파일이며 임의 깊이 디렉터리 자유 구성. `index.md`는 **progressive disclosure**용으로 스펙이 직접 규정(§6). SPEC §6.1의 `okf/global`·`okf/tenants/<id>/{manuals,grants,locations,decisions}` 구조 + §6.4 검색·주입 규약이 스펙 의도와 부합.
- ⚠️ **경미한 정정**: 스펙상 `index.md`에는 **프론트매터가 없다**(§6). 예외는 번들 루트 `index.md`의 `okf_version: "0.1"` 선언뿐(§11). SPEC §6.1에서 `manuals/<space>-<slot>.md` 같은 concept에는 프론트매터를 두되, **각 디렉터리 index.md는 프론트매터 없이 목록 본문만** 두도록 구현 가이드에 명기할 것.

### B-5. type 중앙 레지스트리 부재 → house style 고정 — ✅ 타당

- **근거**: `OKF-SPEC.md §4.1`("Type values are not registered centrally") + Non-goals("Defining a fixed taxonomy of concept types"). 기획 §10.4 "type 중앙 레지스트리 없음 → house style 고정"은 정확. SPEC §6.3의 10개 type(Manual/BrandVoice/Grant/...)은 스펙의 "descriptive, self-explanatory" 권고에 부합.

### B-6. `okf_backlinks` / "링크 1~3개 탐색" — ⚠️ 조건부 (자체 인덱서 필요)

- **근거**: `OKF-SPEC.md §5` — 링크는 표준 마크다운 링크이며 "untyped directed edges"로 취급된다. **스펙에는 backlink 프리미티브가 없다.** broken link 허용(§5.3)도 명시.
- **코멘트**: `okf_backlinks(concept_id)`는 스펙 기본기가 아니라 **번들 전체를 스캔해 역링크를 계산하는 자체 인덱서**로 구현해야 한다(전방 링크 파싱 후 역색인). 가능하지만 비용이 있고, agent 생성 문서가 늘면 인덱스 갱신 전략(증분/배치)이 필요. SPEC tool 시그니처는 유지하되 "구현=자체 역링크 인덱스"임을 명기.

### B-7. git 백킹 + PR + `okf_validate` — ✅ 타당

- **근거**: `OKF-SPEC.md §3`("git repository — recommended") + `§9 Conformance`(① frontmatter 파싱 가능 ② `type` 비어있지 않음 ③ 예약파일 구조). SPEC §6.5의 `okf_validate`(frontmatter parseable + type non-empty)는 **스펙 conformance §9.1·9.2와 정확히 동일**. 훌륭한 정렬.

### B-8. thin adapter + "deep lock-in 금지" (v0.1 Draft) — ✅ 타당 (리스크 인식 정확)

- **근거**: `OKF-SPEC.md` 최상단 "**Version 0.1 — Draft**" + §11 Versioning("major version bump may make breaking changes: renaming required fields, changing reserved filenames"). 즉 v0.1은 **파괴적 변경 여지가 명문화**되어 있다.
- **코멘트**: 기획 §10.4의 "깊게 lock-in 말고 thin adapter(`okf_search/view/propose_patch`)로만 붙인다"는 리스크 대응이 정확하다. 현재 OKF가 스펙상 "그냥 마크다운+프론트매터 디렉터리"로 매우 단순하므로 thin adapter 비용도 낮다. **권고**: 번들 루트 index.md에 `okf_version: "0.1"` 선언(§11)을 day-1부터 넣어 향후 마이그레이션 분기 기준을 확보.

### B 종합 — OKF 도입 리스크 Top 5

1. **(저)** v0.1 Draft의 major 변경 가능성 — thin adapter + `okf_version` 선언으로 이미 완화.
2. **(저~중)** `okf_backlinks`·점진공개를 위한 자체 역링크/인덱스 운영 비용.
3. **(저)** index.md 프론트매터 규칙(루트 예외) 오구현 가능성.
4. **(중)** OKF는 **권한 시스템이 아님**(기획 §10.2가 정확히 지적) — 접근제어는 repo/DB/RBAC 레이어가 책임. 테넌트 OKF를 git 단일 repo에 담으면 RLS 밖이라 누출 표면이 됨(→ §D-4와 연결).
5. **(저)** agent_generated 문서 폭증 시 검색 품질 저하 → `trust_level`/`review_status` 필터를 검색 단계에서 강제.

### B 스펙 위반/오해 발견 목록

- 오해 없음. **경미 보강 2건**: (1) index.md 프론트매터 규칙(루트만 예외), (2) `okf_backlinks`는 스펙 프리미티브가 아니라 자체 인덱서임을 명기.

---

## C. K-skill & 정부 API Drivers — 🔴 최고위험 (핵심 가정 붕괴)

> **본 진단에서 가장 중대한 발견.** 기획·SPEC은 K-skill을 "정부24·홈택스·세금계산서·지원금" 한국 ecosystem 가속기로 전제하지만, **실제 K-skill 96개 스킬에 해당 핵심 스킬이 존재하지 않는다.**

### C-1. "K-skill이 정부24·홈택스·세금계산서를 가속" — ❌ 사실과 다름

- **근거**: `reference/k-skill/README.md`는 마케팅 문구로 "정부24, 홈택스 등등"을 언급하지만(L6), **실제 스킬 표(L23~112) 96개에 홈택스/정부24/세금계산서/4대보험/노무/기업마당 지원금 스킬은 없다.** `find k-skill -name SKILL.md` 결과 96개 중 본 제품 critical path와 관련된 것만 추리면:

| 기획이 전제한 critical-path 기능 | K-skill 실제 존재? | 근거 파일 | 대체 수단 |
|---|---|---|---|
| 홈택스 세무 신고/조회 | ❌ 없음 | (README 표 전수) | **자체 구현 + 세무사 HITL** 필수 |
| 세금계산서 발행/조회 | △ 간접 (`korean-jangbu-for`: 카드·은행·세금계산서 **입력→CSV 생성** thin wrapper, CODEF BYOK) | `README.md:47` | 회계SaaS/CODEF 연동 자체 |
| 정부24 | ❌ 없음 | (전수) | 자체 또는 비대상 |
| 기업마당(bizinfo) 지원금 | ❌ 없음 | (전수) | **기업마당 Open API 자체 연동** |
| SEMAS/소진공 상권정보 | ❌ 없음 | `sources.md` 미수록 | 소진공 상권정보 API 자체 연동 |
| KIBO/KODIT/KOSMES 지원금 | ❌ 없음 | (전수) | 자체 / 지자체 사이트(sources.md L213~ 보조 링크만) |
| 4대보험·노무 계산 | ❌ 없음 | (전수) | **자체 룰엔진**(§E-4) |
| POS 연동 | ❌ 없음 | (전수) | 파트너십(Phase 2) + 직접입력 |
| 창업/지원사업 공고 | ✅ `kstartup-search`(창업진흥원 K-Startup, 공공데이터 15125364) | `README.md:45` | 그대로 활용 가능(지원금 헌터의 부분 소스) |
| 사업자등록 상태/진위 | ✅ `nts-business-registration`(국세청, 프록시 경유) | `README.md:44` | 그대로 활용 |
| 법령 검색 | ✅ `korean-law-search`(법제처 Open API) | `README.md:41` | 룰 reference 보조 |
| 날씨 | ✅ `korea-weather`(기상청 단기예보) | `README.md:38` | 그대로 활용 |
| 개인정보처리방침/약관 생성 | ✅ `korean-privacy-terms`(Apache-2.0) | `README.md:48` | 컴플라이언스에 유용 |

- **코멘트**: 즉 K-skill로 **"바로 쓸 수 있는" 것은 날씨·사업자등록·법령검색·K-Startup·장부입력·개인정보약관 정도**다. 제품의 핵심 가치(세무 보조 MON-01, 지원금 헌터 MON-03)가 의존하는 **홈택스/기업마당/소진공은 K-skill에 없으므로 전부 자체 Driver로 구현**해야 한다. 기획서의 "K-skill 80개/8카테고리 한국 ecosystem 가속" 서술은 **본 제품 도메인에 대해서는 과장**이며, 일정 산정에서 "지원금/세무 통합은 기존 스킬 재사용"이라는 가정은 폐기해야 한다.

### C-2. "무료 공개 REST API" Driver의 실제 통합 메커니즘 — ⚠️ 조건부

- **근거**: `docs/sources.md` — 기상청 단기예보·에어코리아·MOLIT 실거래가·KOSIS 등은 **공공데이터포털(data.go.kr) Open API**로 실재한다(인증키 필요). 다만 K-skill의 다수 조회는 **NomaDamas가 운영하는 hosted proxy `k-skill-proxy.nomadamas.org`(Google Cloud Run)** 를 경유한다(`security-and-secrets.md:41,83`, `CLAUDE.md` "Proxy server development"). 공개 키불필요 엔드포인트는 스킬이 직접 호출, **키가 필요한 upstream만 운영자 프록시가 키를 주입**하는 구조(`CLAUDE.md` "Proxy 편입 규칙").
- **코멘트**: 기획의 "기업마당/소진공/기상청 = 무료/공개"는 **부분적으로만 맞다.** ① 기상청·소진공·기업마당 모두 data.go.kr **API 키 발급·트래픽 한도·HTTPS 정책**(KOSIS는 2026-03-05 HTTPS 전용 등) 관리가 필요하다. ② **K-skill을 그대로 쓰면 제3자 프록시에 의존**하게 되는데, 이는 B2B 상용 서비스에서 (a) 가용성(타사 무료 인프라), (b) ToS, (c) **테넌트 데이터가 제3자 프록시를 통과하는 개인정보 문제**를 야기한다. → **상용 Driver는 자체 data.go.kr 키 + 자체 호출로 구현(프록시 비경유)** 해야 한다.

### C-3. K-skill의 본질: 개인용 데스크톱 모델 — ❌ B2B 멀티테넌트 부적합

- **근거**: `docs/security-and-secrets.md` — 시크릿을 `~/.config/k-skill/secrets.env` **평문 dotenv(0600)** 에 저장, "에이전트는 이 파일을 읽고 쓸 수 있다 — 이것은 의도된 동작", "OpenClaw/에이전트 환경에서 유저는 에이전트에게 credential을 위임하는 것을 전제"(L60~64). 설치는 Claude Code 플러그인/CLI 네임스페이스 `/k-skill:<name>`(README L114~123), 다수 스킬이 **로그인된 로컬 Chrome 세션·node/python CLI** 전제(캐치테이블·당근·다이소 등).
- **코멘트**: K-skill은 **"내 PC에서 내 에이전트가 내 자격증명으로 내 일을 처리"** 하는 1인 데스크톱 자동화 컬렉션이다. 본 제품처럼 **여러 테넌트의 데이터를 서버에서 처리**하는 모델과 보안 전제가 정면충돌한다. 평문 시크릿·사용자 위임·로컬 브라우저 세션은 멀티테넌트 서버에서 그대로 쓸 수 없다. → K-skill은 **"패턴·소스 발견용 참고"** 로만 쓰고, 실제 통합은 자체 구현으로 한정해야 한다(기획의 "critical path 자체 harden"을 **전체 Driver로 확장**).

### C-4. "자동 제출 금지, 사람이 제출" + 위임 동의 — ✅ 타당 (오히려 K-skill도 동일)

- **근거**: K-skill의 정부/예약/결제 스킬 대부분이 **"조회 전용", "결제 직전 handoff(결제 수동)", "참고용 안내"** 로 한정된다(고속/시외버스, 숲나들e, 법인등기 컨설팅, IROS 등 README 전수). 자동 제출·자동 결제를 하는 스킬은 없다.
- **코멘트**: 기획의 "신청서 초안만, 제출은 사람"(MON-03), "정부 자동화 ToS/위임 컴플라이언스" 인식은 정확하며 업계 관행과도 부합. 단, **이는 "지원금 헌터가 신청까지 자동화해 시간을 절약"한다는 가치 제안의 상한**을 의미한다 — 가치 메시지를 "탐색·매칭·초안·마감알림까지"로 정직하게 한정할 것.

### C-5. SKILL.md 포맷 호환성 — ⚠️ 조건부

- **근거**: K-skill은 Claude Code 플러그인 마켓플레이스로 설치되는 SKILL.md 포맷(README L114~). deepagents도 `skills` 파라미터로 SKILL.md 디렉터리 로드 지원(`deepagents/skills.mdx`, subagents.mdx L95). **포맷은 호환**.
- **코멘트**: 그러나 K-skill 스킬은 **helper 스크립트(node/python) + 인터랙티브 자격증명 프롬프트 + 로컬 환경**을 전제한다. deepagents 서버 런타임에 "SKILL.md만 올린다"고 동작하지 않고, helper 실행환경·시크릿 주입·샌드박스를 별도 구축해야 한다(`deepagents/sandboxes.mdx` 참조). 포맷 공유는 가능하나 **실행 호환은 아님**.

### C-6. Driver 에러 격리·rate limit·캐시 — ✅ 타당 (설계 방향 옳음)

- **코멘트**: SPEC §13/§14의 DriverError 격리·stale 캐시 허용·직접입력 fallback은 외부 API 변동성(공공데이터포털 점검·KOSIS HTTPS 전환·스크래핑 표면 변경 잦음, sources.md가 그 변동성을 그대로 보여줌)에 대한 올바른 대응. 그대로 유지.

### C-7. POS — ⚠️ 의존 리스크

- **코멘트**: POS 스킬/공개 API는 reference에 전무. 파트너십(Phase 2) 전까지 매출 신호(Sense의 핵심)는 **직접입력에 의존**한다. 이는 인텔리전스(INT-02 예측)·실행(발주)·인력(피크 추천)의 입력 품질을 좌우하므로, **Phase 1 가치 제안에서 POS 의존 기능의 비중을 낮추거나 "수동 입력 기반 베타"로 명시**해야 한다.

### C 종합 — 정부 API/스킬 의존 리스크 Top 5

1. **(높음·치명)** 세무(홈택스)·지원금(기업마당)·상권(소진공) 핵심 Driver가 K-skill에 없음 → **전부 자체 개발**, 일정·비용 재산정 필수.
2. **(높음)** K-skill의 개인용 평문 시크릿 + 제3자 hosted proxy 모델을 상용 멀티테넌트에 전용 불가 → 자체 키·자체 호출로 재구현.
3. **(중)** 공공데이터포털 API 키·트래픽 한도·정책 변경(HTTPS 전환 등) 운영 부담.
4. **(중)** 정부 자동화 ToS/위임/개인정보 — 제품 가치 제안을 "초안·알림까지"로 한정해야 함.
5. **(중)** POS 부재로 Sense 핵심 신호가 Phase 1에 수동 입력 의존.

### C 권고

- K-skill 역할을 기획/SPEC에서 **"한국 도메인 패턴·엔드포인트 발견 참고자료"** 로 **격하**하고, 실제 의존 스킬은 `korea-weather`·`nts-business-registration`·`korean-law-search`·`kstartup-search`·`korean-privacy-terms` 정도로 한정 명시.
- MON-01(세무)·MON-03(지원금)·INT-03(상권) Driver는 **"자체 구현"** 으로 명시하고 별도 PoC 항목(기업마당 Open API, 소진공 상권 API, 세무 연동 방식)을 Action Item에 추가.

---

## D. State Plane / 멀티테넌시 / 보안 / NFR·비용 — 🟡 조건부

### D-1. (사실 오류) "PostgreSQL FTS5" / "Supabase ... FTS5" — ❌ 정정 필수

- **위치**: SPEC §7.3("PostgreSQL FTS (또는 SQLite FTS5 호환 레이어)"), 기획 §5.3·§10.1·§11.1("Supabase (PostgreSQL + Storage), FTS5").
- **사실**: **FTS5는 SQLite의 전문검색 확장**이다. **PostgreSQL/Supabase에는 FTS5가 없다.** Postgres 전문검색은 `tsvector`/`tsquery` + **GIN 인덱스**(필요 시 `pg_trgm`, 한국어는 형태소 분석을 위해 `pgroonga` 등)로 구현한다.
- **정정**: 모든 "FTS5" 표기를 "PostgreSQL 전문검색(tsvector + GIN; 한국어 토크나이징은 pgroonga 또는 외부 검색엔진 검토)"으로 교체. SPEC §4.2 `session_search`의 "# FTS5" 주석도 동일 정정.
- **부가**: 한국어 전문검색은 기본 Postgres tsvector의 한국어 처리가 약하다 → `pgroonga`(Supabase extension 가능) 또는 별도 검색 인프라 검토를 NFR에 추가.

### D-2. RLS `current_setting('app.tenant_id')` 방식 — ⚠️ 조건부 (풀링 함정)

- **위치**: SPEC §7.2, §1.4.
- **코멘트**: `current_setting`/`SET LOCAL`로 테넌트 GUC를 트랜잭션 단위로 세팅하는 패턴 자체는 유효하나, **Supabase의 트랜잭션 모드 커넥션 풀러(PgBouncer/Supavisor)** 에서는 세션 변수가 커넥션 간 누수/소실될 수 있어 위험하다. 안전한 패턴은 ① 트랜잭션 내 `set_config('app.tenant_id', ..., true)`(local=true)로 한정하고 같은 트랜잭션에서 쿼리 종료, 또는 ② Supabase 표준대로 **JWT 클레임 + `auth.jwt()`/`auth.uid()` 기반 RLS** 사용. agent 서버는 사람 세션 JWT가 아니므로, **서버가 신뢰 경계에서 tenant를 강제 주입하는 별도 역할(service role + 명시적 tenant 필터 또는 트랜잭션 GUC)** 설계가 필요.
- **권고**: SPEC §7.2에 "커넥션 풀 모드별 GUC 수명, service-role 사용 시 RLS 우회 주의, 트랜잭션 스코프 강제" 주석 추가. cross-tenant 테스트(§18)에 **풀링 환경 동시성 테스트** 포함.

### D-3. 감사로그/사진 "수정 불가 타임스탬프" — ⚠️ 조건부

- **위치**: SPEC §12.2(EXE-01 "타임스탬프 수정 불가 보장 MUST"), §5.6 audit_log, §7.3.
- **코멘트**: Supabase Storage 업로드 사실만으로 "타임스탬프 수정 불가"가 보장되지 않는다. 진짜 무결성은 ① DB측 `captured_at`을 **앱이 아니라 서버 신뢰 시각**으로 기록, ② 파일 **콘텐츠 해시(sha256)** 를 DB에 저장, ③ audit/manual_check 테이블을 **append-only**(UPDATE/DELETE 권한 회수, RLS로 변경 차단), 필요 시 ④ 객체 버전/보존(WORM) 정책으로 달성된다. → "수정 불가"를 "서버 기록 시각 + 콘텐츠 해시 + append-only + 감사"로 구체화.

### D-4. 멀티테넌시 day-1 + RLS 경계 밖 누출 표면 — ⚠️ 조건부 (핵심)

- **위치**: SPEC §1.4, §19; 기획 §10.2, §14.2.
- **코멘트**: tenant_id + RLS를 day-1부터 설계하는 방향은 옳다(전환비용 최소화). 그러나 **테넌트 격리는 Postgres RLS만으로 끝나지 않는다.** 누출 표면:
  1. **LangGraph 체크포인터** — `persistence.mdx`(L18, L66~74)상 체크포인트는 **thread 스코프**일 뿐, 본질적으로 테넌트 스코프가 아니다. thread_id에 tenant를 인코딩하고 체크포인터 저장소 접근을 RLS/네임스페이스로 격리하지 않으면, 한 테넌트의 그래프 상태(메시지·도구결과·주입된 actor)가 다른 테넌트로 노출될 수 있다.
  2. **OKF git 단일 repo** — 테넌트 OKF를 한 repo에 담으면 RLS 밖이다(§B-4). 테넌트별 repo/디렉터리 + repo 레벨 접근제어 필요.
  3. **deepagents VFS / store** — `stores.mdx`의 store도 cross-thread 메모리이므로 tenant 네임스페이스 강제 필요.
  4. **검색 인덱스(tsvector/외부엔진)** — 인덱스 질의에 tenant 필터 강제.
- **권고**: SPEC §16 멀티테넌시 항목에 "**RLS는 State Plane만 보호한다. 체크포인터·store·OKF repo·검색 인덱스·VFS 각각에 독립적 테넌트 격리를 둔다**"를 명문화하고, §18 침투 테스트를 "DB뿐 아니라 체크포인터/OKF/검색까지" 확장.

### D-5. 프롬프트 인젝션 통제 — ⚠️ 조건부 (한계 인식 필요)

- **위치**: SPEC §16, 기획 §13.
- **코멘트**: "이전 지시 무시 스캔" 같은 **정규식 기반 인젝션 탐지는 우회가 쉽고 신뢰할 수 없다**(업계 공통 한계). 실효 통제는 SPEC이 이미 일부 채택한 ① **권한의 세션 바인딩**(메시지로 권한 변경 불가, §A-1) ② **저신뢰 콘텐츠 격리**(OKF/리뷰 본문을 low-trust로 분리, agent_generated는 reviewed 전 격리) ③ **권한 강제를 tool 레이어로**(§A-4)다. → 정규식 스캔은 "보조 신호"로 격하하고, 1차 방어선은 구조적(권한 비신뢰 입력 분리)으로 명시. data/리뷰 본문은 system 지시와 다른 메시지 역할/구획으로 주입.

### D-6. NFR 비용/카카오 한도 vs "상시 daemon" — ⚠️ 조건부 (내적 모순)

- **위치**: SPEC §17(유저당 월 ~3,000원, p95≤8s), 기획 §3.2("상시 감지 daemon"), §11.2(카카오 오픈빌더 월 1,000건 무료), §11.3.
- **코멘트**:
  - **비용**: ReAct 다중 tool 루프 + 다회 LLM 왕복은 대화 1건당 수만~수십만 토큰이 흔하다. "유저당 월 3,000원"은 **사용 빈도가 매우 낮은 경우에만** 성립하는 낙관치다. Sense→Orient→Decide 루프가 cron으로 상시 돌면(기획 §3.2 daemon) 토큰이 급증한다. → 비용 가정을 "기능별 호출 빈도 × 평균 토큰 × 모델 단가"로 재산정하고, **상시 daemon은 LLM 호출 없는 규칙/룰엔진 트리거로 1차 필터** 후 필요할 때만 LLM을 깨우는 설계로 비용을 통제.
  - **카카오 1,000건/월**: "상시 감지·푸시" daemon과 **정면충돌**한다. 직원 푸시·리뷰 알림·마감 알림만으로도 매장 몇 곳이면 금세 초과. Phase 1부터 유료 채널 비용 또는 발송 빈도 정책이 필요. → §11.2/§13의 "Phase 1 무료" 가정을 "알림 빈도 상한 + 묶음 발송 + 유료 검토 시점"으로 구체화.

### D-7. PII/개인정보보호법 — ⚠️ 조건부

- **코멘트**: 직원/고객/매출/사진을 Supabase에 저장하고 LLM·제3자 프록시(§C-2)가 처리한다. 필요한 보강: ① **데이터 소재지**(Supabase 리전 — 개인정보 국외이전 동의/계약), ② **at-rest/in-transit 암호화**(SPEC이 "Phase 1부터 암호화" 명시 — 유지), ③ **LLM 프로바이더로의 개인정보 전송 동의·DPA**(Claude API 등), ④ **보존기간**(OKF `ttl_days`는 지식용일 뿐, State PII 보존정책 별도), ⑤ K-skill 프록시 경유 시 제3자 처리 위탁 문제(§C-2). `korean-privacy-terms` 스킬을 약관/동의 생성에 활용 가능(§C-1).

### D 종합 — 데이터/보안/비용 리스크 Top 5

1. **(높음)** 멀티테넌시 누출 표면이 RLS 밖(체크포인터/OKF/store/검색)에 다수 — 영역별 독립 격리 미설계 시 cross-tenant 유출.
2. **(중·정정)** FTS5 사실 오류 + 한국어 전문검색 토크나이징 미검토.
3. **(중)** RLS GUC가 커넥션 풀 모드에서 누수/소실 위험.
4. **(중)** 비용·카카오 한도 가정이 "상시 daemon" 주장과 모순 — 룰엔진 1차 필터 + 발송 정책 필요.
5. **(중)** "수정 불가 타임스탬프"·감사 무결성을 Storage만으로 보장 불가 → 해시+append-only 필요.

### D 수정 필수 항목 (스펙 정정)

- [ ] 전 문서 **`FTS5` → PostgreSQL `tsvector`+GIN(한국어 pgroonga 검토)** 로 교체.
- [ ] §7.2 RLS에 커넥션 풀/ service-role/ 트랜잭션 GUC 주의 명문화.
- [ ] §16에 "RLS 외 격리 표면(체크포인터·OKF repo·store·검색·VFS)" 항목 추가.
- [ ] §17 비용/§11.2 카카오 한도를 재산정 + 발송·호출 정책으로 구체화.
- [ ] §12.2 "수정 불가"를 서버시각+해시+append-only로 구체화.

---

## E. Hermes 차용 · 도메인 룰엔진 · 자율성 · 스코프 — 🟡 조건부

### E-1. Hermes 패턴 차용(multi-channel gateway / SKILL.md / MEMORY·OKF 분리 / progressive disclosure / background-review-as-proposal) — ⚠️ 조건부

- **근거**: reference에 Hermes 공식 docs(`hermes-agent/hermes-agent-docs-llms.txt` 인덱스 + `nousresearch-hermes-agent/website/docs/` 350파일)가 실재. 본 진단에서는 Hermes 문서를 인덱스 수준까지 확인했고, 인용된 패턴(SKILL.md, 지식/메모리 분리, 점진공개, 백그라운드 리뷰→제안, 멀티채널 게이트웨이)은 일반적 에이전트 아키텍처 패턴으로 **이식 가능한 개념**이다.
- **코멘트**: 이들 패턴은 특정 런타임에 강결합되지 않은 **설계 원리**이므로 LangGraph+deepagents 위에 재구현하는 것이 합리적이다. 다만 **본 보고서는 Hermes 개별 문서까지 전수 대조하지는 않았다** → **권고: Hermes 차용 주장 5건 각각이 "개념 차용"인지 "코드/포맷 차용"인지 명확히 구분하고, 코드 차용이라면 Hermes 라이선스·런타임 의존성을 별도 점검**(후속 검증 항목).

### E-2. B안(백본 단일화, Hermes는 패턴+내부ops) — ✅ 타당

- **코멘트**: "뇌가 둘" 안티패턴 회피, production 백본을 LangGraph+deepagents 하나로 통일하는 결정은 운영·디버깅·관측(LangSmith) 일관성 측면에서 건전하다. Hermes를 내부 ops/패턴 소스로 분리하는 경계도 명확. 유지 권고.

### E-3. Hermes 차용의 상용성(라이선스/성격) — ⚠️ 후속 확인

- **코멘트**: Hermes Agent의 라이선스·성격(연구/상용 적합성)은 README/LICENSE 추가 확인 필요. **코드를 직접 가져오지 않고 개념만 차용**하면 리스크는 낮다. (현 설계가 이미 "패턴 차용"으로 한정하므로 실질 리스크 낮음.)

### E-4. Tier 0 결정적 룰엔진(근로기준법+4대보험+세무) — ⚠️ 조건부 (build-vs-buy 핵심)

- **위치**: SPEC §8.3(PEO-02), §9.2(MON-01); 기획 §7.1·§7.2, §8.
- **코멘트**: "계산은 LLM 금지, 결정적 룰엔진으로만, L1/L4 영구 HITL"이라는 **원칙은 100% 옳다**(오계산=법적 책임). 그러나 **구현 난도와 유지비용이 과소평가**되어 있다:
  - 근로기준법(주휴수당·연장·야간·휴일·휴게·주52시간), 4대보험 요율(매년 개정), 최저임금(연 개정), 세무(부가세·소득세·간이과세·경비율) — 이는 **상용 급여/세무 SaaS가 전담 인력으로 유지하는 영역**이다. 소규모 팀이 정확하고 최신인 룰엔진을 자체 유지하면 **법 개정 추적·검증 부담이 상시 발생**한다(SPEC §8.3 "요율·법 개정 시 룰엔진 버전 명시"가 그 부담을 인정).
  - **권고**: PEO-02(노무 계산)·MON-01(세무)은 **자체 룰엔진 빌드보다 기존 급여/세무 엔진·API 연동(build-vs-buy)** 을 진지하게 비교할 것. 자체 빌드 시에는 (a) 케이스 표 기반 단위테스트(SPEC §18.2 이미 명시 — 강화), (b) 룰엔진 버전·적용일자 데이터 모델, (c) 법 개정 모니터링 운영(담당자 지정)을 필수 산출물로. 이 결정이 인력·일정에 가장 큰 영향.

### E-5. 자율성 사다리 + 승급 임계 — ⚠️ 조건부 (통계적 순진함)

- **위치**: SPEC §15.3(L1→L2 채택률≥90% n≥50; L2→L3 승인률≥95% n≥100+롤백0; L3→L4 무수정률≥99%); 기획 §8.
- **코멘트**: 메트릭 기반 자동 승급 + admin 승인 구조는 좋다. 보강점:
  - **표본 n이 작다**: n≥50은 90% 채택률의 신뢰구간이 넓다(±8%p 내외). 드물게 발생하는 위험 케이스를 잡지 못한다 → 신뢰구간/하한 기준(예: Wilson 하한)으로 보수화.
  - **테넌트별 vs 전역**: 한 테넌트에서 검증된 자율성을 다른 테넌트·다른 매장 맥락에 그대로 승급하면 오작동. `AutonomyState`가 (tenant, capability) PK인 점은 좋으나(§7.1), **승급 판정도 테넌트/맥락별로** 격리해야 한다.
  - **메트릭 게이밍·분포 이동**: 채택률은 사용자가 무성의하게 승인해도 오른다 → 롤백률·사후수정률·이상탐지를 병행(L3→L4의 무수정률은 적절).
  - **L4 정형 발주(EXE-02)** 만 Tier≠0 + 정형 루틴으로 한정한 것은 적절. 그대로 유지.

### E-6. background-review → propose (production memory 직접 쓰기 금지) — ✅ 타당

- **코멘트**: "agent background-review는 production memory에 직접 쓰지 않고 항상 propose→admin approve"(기획 §12.2)는 멀티테넌트 오염 방지의 정석이며, deepagents의 read-only memory/permission 패턴(`deepagents/permissions.mdx` "Read-only memory" L147~151)으로 강제 가능. write-path 상태머신(§5.5)과도 정합.

### E-7. 스코프 현실성 — ⚠️ 조건부 (MVP 강제 축소 필요)

- **코멘트**: SPEC은 5 서브시스템 × 15 모듈 + 멀티테넌시 + 룰엔진 + OKF + 개선루프 + 5종 Driver를 정의한다. 이는 **시리즈A급 로드맵**이지 MVP가 아니다. 기획 §14.1은 Phase 1 MVP를 소수 capability로 옳게 한정한다(C2 확정: **4개 — EXE-01·MON-03·PEO-01·MON-02**). 단 SPEC 전개가 풀스코프라 **팀이 풀스코프를 Phase 1로 오해할 위험**이 있다.
- **권고 MVP(3 capability)**: 페인포인트 1·2·3위(인력·매뉴얼이행·자금)와 "기존 스킬/룰 난도"를 교차하면 — **① EXE-01 매뉴얼+사진인증**(카카오 사진→Storage, LLM 판정, 가치 즉시 체감, 외부 API 의존 최소), **② PEO-01 스케줄러**(룰엔진 제약은 있으나 가치 1위), **③ MON-03 지원금 헌터(탐색·매칭·초안까지, 자동제출 X)** 중 외부 의존이 가장 가벼운 둘 + 룰엔진 둘 중 하나. **PEO-02 노무계산·MON-01 세무는 build-vs-buy 결론 전까지 Phase 1에서 제외**하고 "계산 결과 표시"는 보류 권고.

### E 종합

**Hermes 차용 리스크**: 낮음(개념 차용 한정 시). 단 코드/포맷 직접 차용 여부와 라이선스는 후속 확인.

**룰엔진/도메인 빌드 리스크 Top 5**:
1. **(높음)** 근로기준법+4대보험+세무 결정적 룰엔진 자체 빌드의 정확성·법개정 유지 부담 → build-vs-buy 재검토.
2. **(중)** 자율성 승급 임계의 작은 표본·게이밍·테넌트 일반화 오류.
3. **(중)** SPEC 풀스코프(15모듈)를 Phase 1로 오인할 조직 리스크.
4. **(중)** POS 부재로 인력·실행·인텔리전스의 입력 신호 빈약(§C-7).
5. **(저)** Hermes 코드 차용 시 라이선스/런타임 의존.

**MVP 스코프 권고**: 외부 의존 가벼운 capability 2개 + 룰엔진 capability 1개로 **3개 한정**, 노무계산·세무는 build-vs-buy 결론 후 편입.

---

## 3. 사실 오류 / 스펙 정정 필요 목록 (실행 체크리스트)

| # | 위치 | 유형 | 내용 | 조치 |
|---|---|---|---|---|
| 1 | SPEC §7.3, 기획 §5.3/§10.1/§11.1, SPEC §4.2 주석 | **사실 오류** | "FTS5"는 SQLite 기능, Postgres/Supabase 무관 | `tsvector`+GIN(한국어 pgroonga 검토)로 전면 교체 |
| 2 | SPEC §5, §4.3~4.5 | 오해 | deepagents `permissions=`는 파일시스템 도구 전용 — custom tool RBAC 미적용 | "RBAC는 tool-body 재검증 + backend policy hook 자체구현" 명문화 |
| 3 | 기획/SPEC 전반 (K-skill) | **과장/사실 불일치** | 홈택스·정부24·세금계산서·기업마당 지원금·노무 스킬은 K-skill에 부재 | K-skill 역할 격하 + 핵심 Driver "자체 구현" 명시 |
| 4 | SPEC §6.1, §6.4 | 경미 | OKF index.md는 프론트매터 없음(루트 `okf_version`만 예외) | 구현 가이드에 반영 |
| 5 | SPEC §4.2/§6 | 경미 | `okf_backlinks`는 OKF 스펙 프리미티브 아님 | "자체 역링크 인덱서"로 구현 명기 |
| 6 | SPEC §16, §1.4 | 설계 공백 | RLS 외 격리 표면(체크포인터/OKF repo/store/검색/VFS) 미언급 | 영역별 독립 격리 + 침투테스트 확장 |
| 7 | SPEC §17, 기획 §11.2/§11.3 | 가정 오류 | 비용·카카오 1,000건 한도가 "상시 daemon"과 모순 | 룰엔진 1차필터 + 발송정책 + 비용 재산정 |
| 8 | SPEC §12.2 | 모호 | "타임스탬프 수정 불가"를 Storage만으로 보장 불가 | 서버시각+해시+append-only로 구체화 |
| 9 | SPEC §7.2 | 미세 위험 | RLS GUC가 커넥션 풀 모드에서 누수 가능 | 트랜잭션 스코프/ service-role 주의 명문화 |
| 10 | SPEC §7.1 DDL ↔ §7.2 RLS | **내부 모순(치명)** → **🟢 해소(2026-06-14)** | `manual_checks`/`shifts`/`sales` DDL에 `tenant_id` 컬럼 부재인데 RLS는 `sales.tenant_id` 참조 → 마이그레이션 실패 (교차검토 §2.1) | **반영 완료: 모든 tenant-owned 테이블에 `tenant_id NOT NULL` + `(tenant_id, store_id)` 복합 FK + `stores UNIQUE(tenant_id,id)`, RLS `USING`+`WITH CHECK`+`FORCE`.** 격리 메커니즘(GUC/JWT/RPC)은 C5 결정 대기 |
| 11 | SPEC §3.1 ↔ §3.4 | **내부 모순** | `channel` Literal에 `event` 없는데 §3.4 실행모드는 `channel=event` 사용 | `channel`(유입 표면)과 `trigger_type`(실행 이유) 분리: `channel=[kakao,web,app,cron,event,system]`, `trigger_type=[user_message,webhook,scheduled,admin_action,external_event]` |
| 12 | 기획 §15.1 ↔ §15.2 | **내부 모순(사업)** | Pro(본사60만+지점5천)면 40개점≈80만원인데 보수 시나리오는 40개점 MRR≈500만원(약 6배) | 해소: 제품기획서 §15.2를 동일 산식으로 재계산 |
| 13 | 기획 §10.2 ↔ SPEC §6.1 | 불일치 | OKF namespace가 기획은 `tenants/<brand>/`(가변 브랜드명), SPEC은 `tenants/<tenant_id>/`(불변) | 불변 `tenant_id` 기준으로 통일(매장 이동·브랜드 통합 대비) |
| 14 | SPEC §3.4 / §13 (카카오) | 가정 오류 → **해소(2026-06-14)** | "카카오봇"을 단일 API로 가정. 챗봇 Skill(request-response) ≠ 메시지 API ≠ 알림톡/친구톡(템플릿 심사) ≠ Event API. **마감/직원 push 같은 proactive 알림은 챗봇 Skill로 불가** | **채널 결정으로 해소: 카카오를 Phase 2로 보류, Phase 1 surface=웹+모바일웹(매직링크). 기획/SPEC 반영 완료.** Phase 2 카카오 도입 시 알림톡/친구톡 심사 선행 |
| 15 | SPEC §17 NFR ("전 graph run trace") ↔ 개인정보 | 충돌 | 전수 trace는 PII·비용 문제. LangSmith는 redaction/self-host/purging 기능 보유 | 4계층 trace(telemetry/redacted/debug/eval) + PII redaction + 테넌트별 trace off |

---

## 4. 종합 리스크 레지스터

| ID | 리스크 | 확률 | 영향 | 등급 | 완화책 |
|---|---|---|---|---|---|
| R1 | 세무/지원금/상권 Driver를 K-skill 재사용 가정 → 실제 부재로 일정 폭증 | 높음 | 높음 | 🔴 치명 | 자체 Driver PoC 즉시 착수, 일정 재산정 |
| R2 | 근로/세무 결정적 룰엔진 자체 빌드의 정확성·법개정 유지 부담 | 높음 | 높음 | 🔴 치명 | build-vs-buy 결정, 케이스 테스트, 개정 모니터링 담당 |
| R3 | 멀티테넌시 누출(RLS 밖: 체크포인터/OKF/검색) | 중 | 높음 | 🟠 높음 | 영역별 격리 설계 + cross-tenant 침투테스트 |
| R4 | custom tool RBAC 자체구현 누락 → 권한 우회 | 중 | 높음 | 🟠 높음 | policy hook+tool-body 재검증, role×tool 매트릭스 테스트 |
| R5 | 비용/카카오 한도 초과 (상시 daemon) | 중 | 중 | 🟡 중 | 룰엔진 1차필터, 발송정책, 유료채널 전환시점 |
| R6 | 비동기 HITL용 영속 체크포인터 미설계 | 중 | 중 | 🟡 중 | Postgres saver day-1 |
| R7 | FTS5 등 사실 오류로 인한 잘못된 기술선택 | 중 | 중 | 🟡 중 | 스펙 정정(§3 목록) |
| R8 | OKF v0.1 파괴적 변경 | 저 | 중 | 🟢 낮음 | thin adapter + okf_version 선언(이미 완화) |
| R9 | 정부 자동화 ToS/개인정보 | 중 | 높음 | 🟠 높음 | 조회·초안까지 한정, 제출은 사람, DPA/동의 |
| R10 | 풀스코프(15모듈)를 Phase1로 오인 | 중 | 중 | 🟡 중 | C2 superseded: MVP 4 capability(EXE-01·MON-03·PEO-01·MON-02) 문서상 강제 |
| R11 | 카카오 proactive 알림을 챗봇 Skill로 가정 → 마감/직원 push 불가 | 높음 | 중 | 🟢 **해소** | **채널 결정(2026-06-14): 카카오 Phase 2 보류, Phase 1=웹+모바일웹 매직링크. 기획/SPEC 반영 완료.** Phase 2 도입 시 알림톡 심사 선행 |
| R12 | side-effect(카카오 발송·POS·정부)가 interrupt 전 실행되어 중복/비멱등 | 중 | 높음 | 🟠 높음 | outbox/job 패턴 + idempotency key, 승인 후에만 실행 |
| R13 | HITL resume 시 원 actor(agent/staff)가 commit 권한을 어떻게 얻는지 미설계 | 중 | 높음 | 🟠 높음 | agent는 approval_request만 생성, 별도 admin 세션이 승인·server-side commit |
| R14 | 직원 사진/근태가 "직원 모니터링"으로 해석되는 노동·개인정보 리스크 | 중 | 높음 | 🟠 높음 | 사전 고지·목적제한·징계자동화 금지·대체수단·이의제기·퇴직자 파기 |
| R15 | LangSmith 전수 trace에 PII 잔존(비용+컴플라이언스) | 중 | 중 | 🟡 중 | redaction/self-host/purging, 테넌트별 trace off |
| R16 | 가격↔MRR 모순으로 사업 모델·런웨이 산정 오류 | 중 | 중 | 🟡 중 | 단일 cost/pricing 모델로 재계산 |

---

## 5. 권고 (우선순위)

### 즉시 (이번 주 — 기존 Action Item에 추가)

1. **K-skill 의존 재평가**: 기획/SPEC에서 K-skill 역할을 "참고자료"로 격하. `korea-weather`·`nts-business-registration`·`korean-law-search`·`kstartup-search`·`korean-privacy-terms`만 직접 활용 후보로 명시.
2. **자체 Driver PoC 3건 착수**: 기업마당 Open API, 소진공 상권정보 API, 세무 연동 방식(홈택스/회계SaaS/CODEF) 실재성·인증·한도 검증.
3. **스펙 정정 15건**(§3 표) 반영 — 특히 FTS5(사실 오류)와 **DDL↔RLS `tenant_id` 모순(#10, 마이그레이션 실패)**, channel enum(#11), 가격↔MRR(#12).
3-1. **HITL 승인 모델 확정**(§6.5 #3): agent는 `approval_request`만 생성, 별도 admin 세션 승인, server-side commit. + 외부 side-effect는 **outbox/job 패턴 + idempotency key**로 승인 후에만 실행(§6.5 #2).
3-2. **카카오 메시징 제품 분해**(§3 #14): 마감/직원 proactive 알림은 챗봇 Skill로 불가 → 알림톡/친구톡 심사 경로 + 웹 업로드 fallback을 라이브 카카오 공식문서로 확인.

### 2주 내 (PoC와 병행)

4. **build-vs-buy 결정**: 노무계산(PEO-02)·세무(MON-01) 룰엔진을 자체 빌드 vs 기존 엔진 연동 비교 후 확정. → MVP 범위 확정의 선결 조건.
5. **백본 PoC 보강**(기존 AI#6): Postgres **영속** 체크포인터 + `context_schema` 기반 actor/tenant 주입 + custom tool RBAC(policy hook) + propose/commit interrupt + **cross-tenant 침투테스트**까지 한 흐름으로.
6. **멀티테넌시 격리 설계서**: RLS + 체크포인터 + OKF repo + store + 검색 인덱스 각각의 테넌트 격리 방식 1장 문서화.

### Phase 1 진입 전

7. **C2 superseded: MVP 4 capability 확정**(EXE-01·MON-03·PEO-01·MON-02), 비용·카카오 발송정책 수립, PII 동의·DPA·데이터 소재지 확정.

---

## 6. 교차검토 통합 — 타 AI 진단 리뷰 및 보완

> 대상: `내가게매니저_기술적_Feasibility_검증_코멘트_1-2제외.md` (타 AI 에이전트 독립 진단, 2026-06-14).
> 본 보고서가 SPEC/기획 원문 및 reference 공식문서로 **직접 재검증**한 결과를 함께 표기한다.

### 6.1 한 줄 평가

타 진단은 **production 런타임 계약·운영·컴플라이언스 관점에서 매우 충실**하며, 본 보고서가 다루지 않았거나 얕게 다룬 영역(durable execution, 카카오 메시징 제품 분해, 직원 모니터링 법적 이슈, 비용 모델, trace redaction, 그리고 문서 내부 불일치 4건)을 정확히 보강한다. 핵심 결론은 두 진단이 일치("조건부 실현 가능")한다. 본 보고서의 강점(K-skill 핵심 스킬 부재의 구체적 증거, FTS5 사실 오류, deepagents `permissions=`의 파일시스템 한정, OKF 스펙 미세 보강)은 타 진단에 없으므로 **두 문서는 상호 보완적**이다.

### 6.2 타 진단이 추가로 식별한 신규 항목 (본 보고서 직접 재검증 포함)

| # | 타 진단 지적 | 위치 | 본 보고서 재검증 | 채택 |
|---|---|---|---|---|
| N1 | DDL에 `tenant_id` 없는데 RLS가 `sales.tenant_id` 참조 → 마이그레이션 실패 | 타진단 §2.1 | **✅ 사실 확인.** SPEC §7.1 `manual_checks/shifts/sales` DDL에 `tenant_id` 컬럼 부재, §7.2 RLS는 이를 참조. 본 보고서가 놓친 **구체적 내부 버그** | 채택 → §3 #10 |
| N2 | `channel` enum에 `event` 누락(§3.1) vs 실행모드 `channel=event`(§3.4) | 타진단 §3.4 | **✅ 사실 확인.** `channel`/`trigger_type` 분리 권고 타당 | 채택 → §3 #11 |
| N3 | 가격(Pro 본사60만+지점5천)↔MRR(40개점 500만) 약 6배 불일치 | 타진단 §7.1 | **✅ 사실 확인** (40개점=80만원 vs 500만원) | 채택 → §3 #12, 이후 제품기획서 §15.2에서 재계산 |
| N4 | OKF namespace를 가변 brand명이 아닌 불변 `tenant_id`로 | 타진단 §8.1 | **✅ 사실 확인.** 기획 §10.2 `<brand>` vs SPEC §6.1 `<tenant_id>` 불일치 | 채택 → §3 #13 (본 보고서 §B-2의 namespace 논점 강화) |
| N5 | Runtime Identity Model 미완(thread_id/run_id/event_id/idempotency_key/approval_request_id/graph_version/okf_commit_sha/ruleset_version) | 타진단 §3.1 | **✅ 타당.** 본 보고서 §A-2는 thread_id만 지적 — 식별자 집합 전체로 확장 필요 | 채택 → §6.5 |
| N6 | HITL 승인 actor 충돌: resume 시 원 actor(agent/staff)가 commit 권한 획득 경로 불명 | 타진단 §3.2 | **✅ 타당하며 본 보고서 §A-4보다 날카로움.** "agent는 approval_request만, 별도 admin 세션이 승인, server-side commit" 모델 채택 권고 | 채택 → §6.5, R13 |
| N7 | Idempotency·side-effect 순서: 외부 호출은 interrupt 전 실행 금지, outbox/job + idempotency key | 타진단 §3.3 | **✅ 타당.** LangGraph interrupt 재실행 시 중복 side-effect 위험 실재 — 본 보고서 미커버 | 채택 → §6.5, R12 |
| N8 | 카카오는 단일 API 아님: 챗봇 Skill(req-res) ≠ 메시지 API ≠ 알림톡/친구톡(템플릿 심사) ≠ Event API. proactive 알림 별도 | 타진단 §4.1 | **⚠️ 타당하나 근거는 외부 카카오 docs.** 로컬 reference에 카카오 문서 없음 → 라이브 공식문서로 재확인 필요. 단 "챗봇 Skill로 마감/직원 push 불가"는 카카오 플랫폼 통념상 옳음 | 채택(검증 조건부) → §3 #14, R11 |
| N9 | Data Classification & Privacy Matrix 필요 + LangSmith trace redaction | 타진단 §5.2, §10 | **✅ 타당하며 reference로 강하게 뒷받침.** `langsmith/{data-storage-and-privacy, llm-gateway-redaction, otel-gateway-trace-redaction, data-purging-compliance, self-host-blob-storage}.mdx` 실재 → redaction·self-host·purging 실제 기능 | 채택 → §3 #15, R15 |
| N10 | 직원 모니터링 노동·개인정보 이슈("동의"만으로 불충분) | 타진단 §5.3 | **✅ 타당. 본 보고서가 완전히 놓친 한국 노동법/개인정보 관점.** 사진인증·근태·미제출알림은 모니터링으로 해석 가능 | 채택 → R14 |
| N11 | 누락 비용 항목(Storage·egress·카카오·worker·OCR/vision·LangSmith·CS·법무·전문가검수·POS) + cost 산식 | 타진단 §7.2~7.3 | **✅ 타당하며 본 보고서 §D-6보다 포괄적.** 특히 사진판정 **vision 모델 비용**은 본 보고서 미커버 | 채택 → §6.5, R16 |
| N12 | Storage object path에 tenant prefix 강제 + bucket policy = DB RLS 동급 | 타진단 §2.2 | **✅ 타당.** 본 보고서 §D-4의 "RLS 밖 누출 표면"의 구체적 실행안 | 채택(보강) |
| N13 | Autonomy guardrails by action: kill switch(테넌트/capability/driver), 금액 cap, 야간 발송 금지, shadow mode, approval sampling, rollback SLA | 타진단 §9 | **✅ 타당하며 본 보고서 §E-5(통계 임계)를 운영 guardrail로 보완.** 두 관점 결합 권고 | 채택(보강) |

### 6.3 합의 항목 (두 진단 일치 → 신뢰도 상승, 우선 처리)

다음은 본 보고서와 타 진단이 **독립적으로 같은 결론**에 도달한 항목으로, 구현 전 최우선 처리 대상이다.

- 멀티테넌시 격리(RLS + Storage + 검색/체크포인터 등 RLS 밖 표면) — 본 §D-4 ↔ 타 §2.
- 권한은 프롬프트가 아니라 **서버/tool 레이어에서 강제**, `commit_*`는 agent tool registry 비노출 — 본 §A-4 ↔ 타 §3.2/§5.4.
- 정부 업무는 **read-only matching + draft까지만, 제출은 사람**, 홈택스/정부24 자동화 분리 — 본 §C-4 ↔ 타 §4.3/§6.
- 세무/노무는 **결정적 rule engine + 버전관리(effective_from/source/reviewed_by) + 전문가 검수** — 본 §E-4 ↔ 타 §6.
- K-skill은 **production critical path 부적합, research/draft accelerator로 한정** — 본 §C-1~C-3 ↔ 타 §8.3.
- Hermes는 **production 의존성 아님, 패턴/내부ops 참고** — 본 §E-2 ↔ 타 §8.2.
- OKF는 **지식 plane 전용**(PII·credential·source-of-truth·승인전 agent memory 저장 금지), agent는 `propose_*`만, commit SHA를 audit에 기록 — 본 §B ↔ 타 §8.1.
- 프롬프트 인젝션은 **다중 공격면**(OKF/리뷰/POS메모/공고/OCR/tool result), 구조적 방어 + regression suite — 본 §D-5 ↔ 타 §5.4/§11.5.
- HITL은 **durable checkpoint 필수** — 본 §A-2 ↔ 타 §3.1.

### 6.4 본 보고서가 유지·보강하는 차별 지점 (타 진단에 없음)

- **K-skill 핵심 스킬 부재의 구체적 증거**(홈택스·기업마당·소진공 스킬이 96개 목록에 없음; §C-1 표). 타 진단은 "K-skill 일반적으로 부적합"까지만.
- **FTS5 사실 오류**(SQLite 기능 → Postgres는 tsvector/GIN; §D-1). 타 진단 미지적.
- **deepagents `permissions=`는 파일시스템 도구 전용**이라 custom 비즈니스 tool RBAC에 자동 적용 안 됨(§A-4). 타 진단은 "server-side policy로 강제"만 언급(방향 일치, 근거 보강).
- **OKF 스펙 미세 보강**(index.md 프론트매터 규칙, `okf_backlinks`는 스펙 프리미티브 아님; §B-4/B-6).
- **K-skill의 제3자 hosted proxy(`k-skill-proxy.nomadamas.org`) 의존**이 테넌트 데이터 제3자 통과 문제를 일으킴(§C-2). 타 진단 미지적.

### 6.5 통합 신규 권고 (런타임·운영 설계 — 타 진단 채택분)

타 진단 §12의 "SPEC 추가 섹션" 권고를 채택한다. SPEC에 다음을 신설할 것:

1. **Runtime Identity Model** — `tenant_id/store_id/actor_id/session_id/thread_id/run_id/event_id/idempotency_key/approval_request_id/graph_version/tool_registry_version/okf_commit_sha/ruleset_version` 정의 및 audit 연계.
2. **Durable Execution & Idempotency** — `events/jobs/graph_threads/graph_runs/approval_requests/pending_writes/outbox/driver_calls/audit_log` 테이블 + outbox 패턴(외부 side-effect는 승인 후 job에서만, 멱등키 필수, retry 가능/불가 구분).
3. **Approval Request Model** — agent는 `approval_request`만 생성(원 제안자·사유·diff·target·required_role·idempotency_key 저장) → 별도 admin 인증 세션이 role 재검증 후 approve → server-side commit(승인 request ID + 승인 actor 기준). "메시지로 actor 변경 불가"와 "HITL 승인 후 실행" 동시 성립.
4. **Data Classification & Privacy Matrix** — 데이터별 정보주체/민감도/목적/법적근거/보유기간/파기/LLM전송가부/trace저장가부/외부processor (직원사진·근태·POS·리뷰·trace 포함).
5. **External Integration Permission Matrix** — 카카오(챗봇Skill/메시지/알림톡/Event 구분)·POS·정부 API·Supabase·LLM·LangSmith별 권한·계약·약관 조건.
6. **Storage Security Model** — 사진 object path에 tenant prefix 강제, signed URL, retention, bucket RLS = DB RLS 동급.
7. **LLM Safety & Trace Redaction** — PII 마스킹, 4계층 trace, retention, 테넌트별 trace off/self-host, eval dataset 동의·비식별.
8. **Autonomy Guardrails by Action** — 행동별 최대 자율성 + 금액/시간/rate 한도 + kill switch(테넌트/capability/driver) + shadow mode + rollback SLA (본 §E-5 통계 임계와 결합).
9. **Cost Model** — base_infra + supabase_db + storage_gb + egress + kakao_messages + llm_in/out_tokens + image_checks(vision) + langsmith_traces + support/expert_hours 산식. 가격표를 동일 모델에서 도출(N3 모순 해소).
10. **Production Readiness Tests** — 타 진단 §11(Tenant/RBAC, HITL/write-path, drivers, security/privacy, prompt injection)을 SPEC §18 수용 기준에 흡수.

---

## 7. 부록 — 검증 근거 파일 인덱스

| 영역 | 근거 파일(reference/ 하위) |
|---|---|
| Agent Kernel | `langchain-ecosystem/langchain-ai-docs/src/oss/deepagents/{permissions,subagents,human-in-the-loop,skills,context-engineering,memory}.mdx`, `.../langgraph/{persistence,checkpointers,interrupts,stores}.mdx`, `.../langsmith/*` |
| OKF | `google-open-knowledge-format/OKF-SPEC.md` (§3·§4·§5·§6·§9·§11), `.../googlecloudplatform-knowledge-catalog/{okf,samples}` |
| K-skill / Drivers | `k-skill/README.md`(96 스킬 표), `k-skill/docs/security-and-secrets.md`, `k-skill/docs/sources.md`, `k-skill/CLAUDE.md`(proxy 정책) |
| Hermes | `hermes-agent/hermes-agent-docs-llms.txt`, `hermes-agent/nousresearch-hermes-agent/{README.md,website/docs}` (인덱스 수준 — 개별 패턴 전수 대조는 후속 권고) |
| LangSmith 개인정보/redaction | `langsmith/{data-storage-and-privacy, llm-gateway-redaction, otel-gateway-trace-redaction, data-purging-compliance, self-host-blob-storage}.mdx` (실재 확인 — §6.2 N9) |
| 교차검토 대상 | `내가게매니저_기술적_Feasibility_검증_코멘트_1-2제외.md` (타 AI 진단; §6에서 통합) |
| 카카오 | **로컬 reference에 없음** — 타 진단의 카카오 제품 분해(§6.2 N8)는 외부 카카오 공식문서 근거이며 라이브 재확인 필요 |

### 진단의 한계 (정직한 고지)

- Hermes 개별 문서는 인덱스 수준까지 확인했고 5개 차용 패턴의 코드/라이선스 전수 대조는 **후속 검증 항목**으로 남긴다(§E-1·E-3).
- 본 진단은 정적 문서 대조다. 비용·지연(p95)·전문검색 품질·룰엔진 정확도는 **PoC 실측으로 확정**해야 한다.
- 외부 API(공공데이터포털·기업마당·소진공)의 실제 스키마·한도·인증은 **계정 발급 후 실호출**로 확정 필요.

---

*내 가게 매니저 · 기술 Feasibility 진단 보고서 v1.0 · 팀 내부 전용 · 2026-06-14*
