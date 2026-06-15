# AGENTS.md

> 이 레포의 코딩 에이전트(Claude Code / Codex) 공통 지침. Claude Code는 CLAUDE.md(→ 본 파일 import)로 읽는다.
> 단일 출처: 테스트 운영 규칙은 `e2e/SSOT.md`(웹 E2E) + `backend/TESTING.md`(Agent Kernel).

## 프로젝트 개요
- 제품: **내 가게 매니저 (Store OS)** — LangGraph+deepagents 커널 위의 자영업 운영 OS. 상세: `docs/specs/`, `docs/plans/`.
- 표면(Phase 1): Next.js 웹 대시보드 + 모바일웹(매직링크). 백엔드: FastAPI + LangGraph + deepagents. 상태: Supabase.
- 패키지매니저: pnpm(웹) / pip(백엔드). 개발 서버: `pnpm dev` (http://localhost:3000)
- ⚠️ 현재 **앱 코드 미구현(기획 단계)**. 두 하네스는 골격+계약 상태이며, 앱 생성 후 채워진다.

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
