# 내 가게 매니저 (Store OS)

> **Agent가 작업을 이어받는다면 먼저 [공통 인수인계](HANDOFF.md)를 읽습니다.** 모든 종류의 Agent가 같은 최신 인계 문서와 공통 작업 규칙을 사용합니다.

LangGraph 커널 위에서 동작하는 **자영업 운영 OS**. 사장님의 반복 운영(매뉴얼 사진 인증·지원금 헌터·AI 스케줄러·순마진 계산)을 에이전트가 거든다. (MON-03 async dossier Deep Agents lifecycle은 active — general-purpose Deep Agents는 planned/contract-only.)

- **백엔드**: FastAPI + LangGraph · **상태**: Supabase(Postgres + RLS)
- **웹**: Next.js 대시보드 + 모바일웹(매직링크)
- **아키텍처**: Clean Architecture · contract-first(`src/domain/interfaces/ports/` 패키지) · TDD(RED→GREEN→REFACTOR)

> **상태: Phase 1 mid-flight.** 백엔드 커널(PLAN_39 M0.1~M6 production code path)과 Next.js 웹 대시보드·모바일웹 표면이 로컬 vertical slice GREEN이다. 잔여는 hosted rollout과 사람 게이트(독립 노무 검수 등). 정확한 활성 상태의 정본은 [`docs/plans/PLAN_00_index.md` §1.1 Active Plan Registry](docs/plans/PLAN_00_index.md)다 — 본 문서에는 라이브 수치·날짜를 두지 않는다.
>
> ⚠️ `pytest`가 전부 통과해도 *완료가 아니다* — RED 스텁(`@pytest.mark.awaiting_impl`)은 자동 skip된다. 남은 작업은 `pytest -m awaiting_impl --collect-only`로 확인한다.

---

## Quick start

### 백엔드 커널 (pytest 하네스)

```bash
uv sync --frozen --group dev                         # 런타임 + pytest · ruff · mypy
uv run pytest -m "not awaiting_impl"                 # self-check·미러·clean-arch·계약 센서
```

> Python ≥ 3.12와 `uv`가 필요하다. 의존성은 `pyproject.toml`에 선언되고 `uv.lock`으로 고정된다.

### 웹 (Next.js + Playwright E2E)

```bash
pnpm install
pnpm dev            # http://localhost:3000
pnpm run e2e:test   # 웹 E2E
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
| [`AGENTS.md`](AGENTS.md) | 모든 종류의 코딩 에이전트 공통 지침 · 컨트롤 표면 (CLAUDE.md가 import) |
| [`docs/HARNESS_PROTOCOL.md`](docs/HARNESS_PROTOCOL.md) | **개발 프로토콜 정본** — TDD·다음 작업·품질 게이트·충돌 위계·Clean Arch/미러/contract 강제 |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | 기여 규약 — 커밋·브랜치·PR 체크리스트 |
| [`TESTING.md`](TESTING.md) | 백엔드 Agent Kernel 테스트 경로·마커·실행 명령 (정본) |
| [`e2e/SSOT.md`](e2e/SSOT.md) | 웹 Playwright critical flow 운영 규칙 |
| [`docs/plans/PLAN_00_index.md`](docs/plans/PLAN_00_index.md) | 활성 계획 레지스터 · 빌드 순서 · ADR |
| 🔴 [`docs/operations/HANDOFF_20260819_GCP배포.md`](docs/operations/HANDOFF_20260819_GCP배포.md) | **GCP 배포를 이어받는다면 여기부터** — 차단 3건·착수 순서·이 레포의 함정 |
| [`docs/application/README.md`](docs/application/README.md) | 모바일 앱 설계 산출물 인덱스 — 아키텍처·온보딩·기능화면·미결정책, 그리고 `prototypes/`·`design/`으로의 진입점 |

---

## 에이전트 하네스

이 repo는 **Claude Code**와 **Codex** 양쪽에서 동일하게 동작하도록 설계됐다. `.claude/`(agents·commands·skills)와 `.codex/prompts/`는 **바이트 동일하게 미러**되며, 이 불변식과 Clean Architecture 종속규칙은 prose 권고가 아니라 **`test/harness/`의 센서가 코드로 강제**한다(발산 시 CI가 빨개진다). ⚠️ 다만 이 레포에서 CI는 **자문이지 머지 게이트가 아니다.** 무료 플랜이라 필수 체크를 걸 수 없다. 상세와 머지 전 확인 절차: [`CONTRIBUTING.md` §5](CONTRIBUTING.md).
