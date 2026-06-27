# 내 가게 매니저 (Store OS)

LangGraph 커널 위에서 동작하는 **자영업 운영 OS**. 사장님의 반복 운영(매뉴얼 사진 인증·지원금 헌터·AI 스케줄러·순마진 계산)을 에이전트가 거든다. (deepagents subagent 하니스는 PLAN_27 예정 — 현재 미사용.)

- **백엔드**: FastAPI + LangGraph · **상태**: Supabase(Postgres + RLS)
- **웹**: Next.js 대시보드 + 모바일웹(매직링크)
- **아키텍처**: Clean Architecture · contract-first(`src/domain/interfaces/ports.py`) · TDD(RED→GREEN→REFACTOR)

> **상태(2026-06 기준): Phase 1 mid-flight.** 기반·드라이버·일부 capability(PLAN_01·02·03·04)는 실행계약 GREEN, 나머지는 진행중. 웹앱(Next.js)은 미구현(기획). 정확한 활성 상태의 정본은 [`docs/plans/PLAN_00_index.md` §1.1 Active Plan Registry](docs/plans/PLAN_00_index.md)다.
>
> ⚠️ `pytest`가 전부 통과해도 *완료가 아니다* — RED 스텁(`@pytest.mark.awaiting_impl`)은 자동 skip된다. 남은 작업은 `pytest -m awaiting_impl --collect-only`로 확인한다.

---

## Quick start

### 백엔드 커널 (pytest 하네스)

```bash
python -m venv .venv && . .venv/Scripts/activate   # Windows (POSIX: . .venv/bin/activate)
pip install -r requirements-dev.txt                # pytest · ruff · mypy · psycopg
pytest -m "not awaiting_impl"                       # 지금 도는 것: self-check·미러·clean-arch·계약 센서
```

> Python ≥ 3.12 필요. 런타임 의존성(langgraph·langgraph-checkpoint-postgres·fastapi·openai·langsmith·opentelemetry)은 `pyproject.toml [dependencies]`·`requirements-dev.txt`에 이미 선언돼 있다(floor=실제 검증 버전). deepagents는 미사용이라 `[project.optional-dependencies].agents`로 격리(`uv sync --extra agents`).

### 웹 (Next.js + Playwright E2E)

```bash
pnpm install
pnpm dev            # http://localhost:3000  (앱 생성 후)
pnpm run e2e:test   # 웹 E2E (앱 생성 후)
```

---

## 다음 작업 찾기 (결정론적)

"지금 무엇을 구현할지"는 추측하지 않는다. [`docs/HARNESS_PROTOCOL.md` §1](docs/HARNESS_PROTOCOL.md)의 4단계를 따른다:

1. `PLAN_00_index.md §1.1` 에서 현재 **차단 게이트**(`gate_status=Blocking`) 확인
2. `PLAN_25_phase1_wbs.md` 상단 `▶ 다음 실행 작업` → 주차별 To-Do
3. 해당 `PLAN_NN` Phase 의 **RED 테스트 경로 → GREEN 구현 파일**
4. 남은 RED: `pytest -m awaiting_impl --collect-only`

---

## 문서 맵

| 문서 | 소유 범위 |
|---|---|
| [`AGENTS.md`](AGENTS.md) | 코딩 에이전트(Claude Code/Codex) 공통 지침 · 컨트롤 표면 (CLAUDE.md가 import) |
| [`docs/HARNESS_PROTOCOL.md`](docs/HARNESS_PROTOCOL.md) | **개발 프로토콜 정본** — TDD·다음 작업·품질 게이트·충돌 위계·Clean Arch/미러/contract 강제 |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | 기여 규약 — 커밋·브랜치·PR 체크리스트 |
| [`TESTING.md`](TESTING.md) | 백엔드 Agent Kernel 테스트 경로·마커·실행 명령 (정본) |
| [`e2e/SSOT.md`](e2e/SSOT.md) | 웹 Playwright critical flow 운영 규칙 |
| [`docs/plans/PLAN_00_index.md`](docs/plans/PLAN_00_index.md) | 활성 계획 레지스터 · 빌드 순서 · ADR |

---

## 에이전트 하네스

이 repo는 **Claude Code**와 **Codex** 양쪽에서 동일하게 동작하도록 설계됐다. `.claude/`(agents·commands·skills)와 `.codex/prompts/`는 **바이트 동일하게 미러**되며, 이 불변식과 Clean Architecture 종속규칙은 prose 권고가 아니라 **`test/harness/`의 센서가 코드로 강제**한다(발산 시 CI 머지 차단). 상세: [`CONTRIBUTING.md`](CONTRIBUTING.md).
