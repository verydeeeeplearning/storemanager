# AGENTS.md

## Harness Engineering Playbook
참조는 2계층이다: **playbook = agent 1차(라우팅·액션), handbook = 2차(심화 맥락).**

- **1차 — playbook**: LangGraph/deepagents harness 작업 시 `reference/Langchain/playbook/lookup.yml`을 **먼저** 열어 task 키(예: `hitl_resume`, `approval_outbox`, `eval_promotion`, `sandbox_execution`, `model_gateway`, `capability_harness`)에 대응하는 card·checklist·pytest 명령을 찾는다.
- card를 연 뒤 **`local_contract_refs`에 열거된 모든 경로를 코드 수정 전에 반드시 연다.** refs 미개봉 상태로 구현을 시작하지 않는다.
- playbook card·checklist는 **advisory**다. Store OS local contracts/tests/plans가 항상 우선한다(충돌 시 Store OS wins).
- **2차 — handbook**: 패턴의 Why/How가 불확실하거나 새 harness 도메인(loop engineering, deepagents subagent 설계, context/memory, eval architecture, sandbox isolation 등)에 처음 진입할 때, `lookup.yml`의 `handbook_routes`에서 해당 topic의 챕터를 찾아 `reference/Langchain/playbook/handbook/`(109장, 시작점 `handbook/handbook-map.md`, `core` tier 우선)를 심화 참조한다. agent-building 지식은 비교적 최신이라 모델 weight에 충분치 않을 수 있으므로 이 참조가 중요하다.
- 핸드북에서 `[contract: <path>]`/`[src: <article-slug>]` 인용 토큰이 붙은 주장만 구현 근거로 쓴다. 토큰 없는 문장은 패턴 영감으로만 취급한다.
- **공식 API 검증은 라이브로**: `docs_link_only` 항목(`docs/llm.txt`·`source-map/docs-map.jsonl`의 930개 외부 URL)은 **discovery 전용**이며 로컬에 캐싱돼 있지 않다(resolve 불가, `validate_playbook.py` warning 참고). LangChain/LangGraph API·설정·시그니처 확인이 필요하면 **context7 MCP**(`resolve-library-id` → `query-docs`)를 1차로, 없으면 WebFetch로 공식 docs를 직접 확인한다. `docs_link_only`를 API/security/구현 근거로 인용하지 않는다.

> 이 레포의 코딩 에이전트(Claude Code / Codex) 공통 지침. Claude Code는 CLAUDE.md(→ 본 파일 import)로 읽는다.
> 단일 출처: 테스트 운영 규칙은 `e2e/SSOT.md`(웹 E2E) + 루트 `TESTING.md`(Agent Kernel).

## 프로젝트 개요
- 제품: **내 가게 매니저 (Store OS)** — LangGraph+deepagents 커널 위의 자영업 운영 OS. 상세: `docs/specs/`, `docs/plans/`.
- 표면(Phase 1): Next.js 웹 대시보드 + 모바일웹(매직링크). 백엔드: FastAPI + LangGraph + deepagents. 상태: Supabase.
- 패키지매니저: pnpm(웹) / pip(백엔드). 개발 서버: `pnpm dev` (http://localhost:3000)
- ⚠️ 웹앱(Next.js)은 미구현(기획 단계). 백엔드 커널(`src/`)은 mid-flight다 — 아래 "구현 실행" 참조.

## 개발 프로토콜 (정본)
> 백엔드 커널을 구현하는 모든 개발자(사람·Claude Code·Codex)의 **단일 작업 규약**. TDD 사이클·다음 작업 찾기 4단계·Phase 분할·품질 게이트·문서 충돌 위계·Clean Architecture/미러/contract 강제는 아래 정본을 따른다. (다른 개발자가 clone만으로 동일하게 일하도록 repo로 이식한 정본 — 개인 global 설정에 의존하지 않는다.)

@docs/HARNESS_PROTOCOL.md

## 구현 실행: 상태 & 다음 작업 (Execution — Status & Next Action)
> **백엔드 구현 착수 전 필독.** AGENT는 이 섹션 → `docs/plans/PLAN_00_index.md`(레지스터) → `docs/plans/PLAN_25_phase1_wbs.md`(WBS) 순으로 읽어 "지금 무엇을 할지"를 결정한다.

**현재 상태**: Phase 1 **mid-flight**. 기반·드라이버·일부 capability(PLAN_01·02·03·04)는 실행계약 GREEN, 나머지 capability·크로스커팅은 진행중. **정확한 활성 상태의 정본은 `PLAN_00_index.md §1.1 Active Plan Registry`(`implementation_status` 열)** 다(여기에 숫자를 박지 않아 stale을 방지한다). `test/`의 `@pytest.mark.awaiting_impl` RED 스텁이 남은 실행 spec이며, 이를 GREEN으로 바꾸는 것이 구현이다(현황: `pytest -m awaiting_impl --collect-only`). ⚠️ **`pytest`가 전부 통과해도 완료가 아니다** — `awaiting_impl`은 자동 skip되므로 남은 RED를 반드시 확인한다.

**다음 작업을 찾는 절차(결정론적)**:
1. `PLAN_00_index.md §1.1 Active Plan Registry` → `gate_status=Blocking` 행의 `blocking_gate`/`next_action`에서 **현재 차단 게이트**를 확인.
2. `PLAN_25` 상단 `▶ 다음 실행 작업`(현재 포인터) → `§3 주차별 To-Do`에서 현재 주차의 미완 작업(`W1.x …`)을 고른다. 순서는 `PLAN_00 §6` / `PLAN_25 §2` 종속 그래프를 따른다.
3. 해당 작업의 상세 PLAN(예: `PLAN_01_foundation.md` Phase N)에서 **RED 테스트 경로 → GREEN 구현 파일**을 따른다. TDD: RED→GREEN→REFACTOR + 품질게이트. 구현은 항상 `ports.py`(포트)에만 의존(Clean Arch).
4. 남은 RED는 `pytest -m awaiting_impl`로 확인. 구현 시 마커를 제거하며 GREEN 전환.

**현재 진입점(요약 — 정본 순서는 `PLAN_25` 상단 `▶ 다음 실행 작업`)**:
- **Sprint 0 (M1 선결)**: `PLAN_31 §8 Tier 0.5 잔여 계약`을 `ports.py`에 반영 + 계약테스트 → 포트 계약 동결.
- **P0 게이트**: `PLAN_27` Tasks 1–5 (Durable Runtime State Machine → ToolPolicyGateway → Approval/Outbox atomicity → ModelGateway/PolicySnapshot → C5 RLS) = capability 착수 blocking gate.
- **W1 Foundation**(`PLAN_01`): W1.1 포트계약 → W1.2 RLS/State → W1.3 Identity → **W1.4 Kernel 스켈레톤(graph·checkpointer·HITL resume)** → W1.5 Write-path/RBAC → W1.6 Outbox → W1.7 OKF.

**빌드 순서**: PLAN_01 → PLAN_02 → (PLAN_03·04·05·05B 병렬) → PLAN_06(상시·출시게이트). dev-day·critical path·마일스톤(M1~M6)은 `PLAN_25`.

## E2E 컨트롤 (항상 참조)
> 이 섹션이 하네스의 컨트롤 표면이다. E2E 작업 시 이 트리거를 사용한다. 규칙 상세는 각 SSOT.

### A. 웹 E2E (Playwright) — 사용자 critical flow
**결정론적 트리거 (누구나/CI):**
- `pnpm run e2e:test` — 전체 웹 E2E(센서) · `pnpm run e2e:test:burn` — burn-in · `pnpm run e2e:selftest` — 앱 없이 킷 스모크 · `pnpm run e2e:install` — 브라우저 설치

**에이전트 트리거 (슬래시 커맨드/프롬프트):**
- `/e2e-plan <flow|설명>` — 계획서 생성 · `/e2e-gen <spec>` — spec 생성 · `/e2e-heal [test|PR|run-url]` — 실패 수정 · `/e2e-bootstrap` — 최초 부트스트랩

### B. 백엔드 Agent Kernel 테스트 (pytest) — PLAN_01·06 + 각 capability Phase 5
**결정론적 트리거 (repo 루트에서):**
- `pytest` — 전체 커널 테스트(센서) · `pytest -m "not awaiting_impl"` — 지금 도는 것만(하네스 self-check) · `pytest -m security` — 침투/회귀 · `pytest -m readiness` — 출시 게이트(SPEC §18)

**무엇을 테스트하나(플랜 정렬):** 도메인 불변식·write-path 상태머신(PLAN_01 P1) · RLS 격리·복합FK(P2) · 권한상승 차단(P3) · kernel/HITL resume(P4) · RBAC 매트릭스·승인모델(P5) · outbox 멱등(P6) · OKF adapter(P7) · PII/trace redaction·prompt injection·autonomy guardrails·eval→promotion·cost·readiness(PLAN_06) · capability 루프(EXE-01·MON-03·PEO-01·MON-02 각 `test/e2e/test_*_loop.py`). 상세 매핑: `TESTING.md`.

**계층 분담(중요):**
- `e2e/` (Playwright) = **웹 UI 표면** 센서. PLAN_23 대시보드(Phase 2) 정렬.
- `test/` (pytest) = LangGraph/deepagents **커널 불변식 + capability 루프**. 플랜의 "E2E"는 여기 `test/e2e/`의 Python 전체-루프 테스트다(Playwright 아님).
- 권한 강제·cross-tenant 격리·자율성 게이트·룰엔진 결정성은 **프롬프트가 아니라 `test/`가 강제**한다(SPEC §5.1).
- Hermes Agent는 내부 팀 운영(production 분리)이라 두 하네스의 대상이 아니다.

**자가개선 루프:** 코드 변경 → `e2e:test`/`pytest` → 실패 시 `/e2e-heal`(웹) 또는 trace/로그 진단(백엔드) → 수정 → 재실행 → green. CI도 동일 트리거로 검증.

## 테스트 자산 위치
- 웹: 테스트 `e2e/tests/*.spec.ts`, 계획서 `e2e/specs/*.md`, 픽스처 `e2e/fixtures/*`, 스모크 `e2e/selftest/*`.
- 백엔드: `test/{unit,integration,security,e2e,readiness}/`, 계약(contract-first) `src/domain/interfaces/ports.py`, 페이크 `test/fakes.py`, 픽스처 `test/conftest.py`.
- ⚠️ 백엔드 테스트는 현재 `@pytest.mark.awaiting_impl` (RED 스텁) — `src/` 구현이 생기면 마커를 제거하며 GREEN으로 전환(플랜의 RED→GREEN 단계).
- 에이전트 역할: planner / generator / healer (`.claude/agents/`).
- 스킬: playwright-cli, trace-debug, e2e-debug, flaky-prevention (`.claude/skills/`).
- **에이전트 설정 동기화(불변식)**: `.claude/`(agents·commands·skills)와 `.codex/prompts/`는 **동일한 계층 구조와 내용을 미러**해야 Claude Code·Codex 양쪽에서 동일하게 동작한다. 즉 `.codex/prompts/` 트리 = `.claude/` 트리 — 같은 하위 디렉터리(`agents/`·`commands/`·`skills/<name>/SKILL.md`)에 같은 상대경로·같은 내용으로 둔다(flat 금지). 한쪽을 추가/수정/삭제하면 다른 쪽도 **같은 경로로** 반영한다. 단일 출처 지침은 CLAUDE.md(→ `@AGENTS.md`)로 두 에이전트가 공유한다. **이 미러 불변식은 `test/harness/test_harness_selfcheck.py`의 미러 센서가 코드로 강제한다**(트리 parity + 바이트 동일; 발산 시 CI 머지 차단).

## 작업 원칙
- 코드 변경 후 관련 critical flow의 E2E + 관련 커널 테스트가 통과하는지 확인한다(센서).
- 테스트 실패는 trace/로그로 진단한다(추측 금지). **앱 버그를 테스트로 가리지 않는다.**
- 권한·격리·룰엔진은 프롬프트가 아니라 **코드/테스트로 강제**한다(SPEC §5.1).
- 시크릿은 env로만 다룬다. 테스트 표면 endpoint(/api/test/*)는 prod에서 반드시 비활성.

## CI
- PR마다 웹 E2E(`e2e.yml`) + 백엔드 테스트(`backend-tests.yml`) 실행. 실패 시 머지 차단. 웹 실패 trace는 아티팩트로 업로드.
- CI 실패는 웹: e2e-debug → healer, 백엔드: pytest 출력/로그 순으로 처리한다.

## 클린 아키텍처 (백엔드)
- domain(엔티티·계약)은 외부 의존 0. use case는 port 인터페이스에만 의존. 의존성 주입은 composition root에서만.
- 테스트는 port(계약)에 대해 작성하고, 지금은 in-memory fake로 검증한다. 실제 어댑터가 생기면 fixture만 교체한다.
- **종속규칙은 `test/harness/test_clean_arch_boundaries.py`(AST import-guard)가 강제한다** — domain의 외부의존·application의 infrastructure import는 pytest 실패. 작업 규약 정본은 `docs/HARNESS_PROTOCOL.md`.
