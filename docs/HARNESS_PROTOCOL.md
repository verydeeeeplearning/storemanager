# HARNESS_PROTOCOL.md — 개발 프로토콜 (정본)

> 이 repo에서 **백엔드 커널을 구현하는 모든 개발자(사람·Claude Code·Codex)** 가 따르는 단일 작업 규약.
> 과거 이 프로토콜은 개별 개발자의 개인 global 설정에만 있었다. 다른 개발자가 clone만으로 동일하게 일할 수 있도록 **repo로 이식한 정본**이다.
> 🔴 **이 파일은 자동으로 적재되지 않는다.** 자동 적재는 `CLAUDE.md`가 `@AGENTS.md` 하나를 import 하는 것뿐이고, `AGENTS.md`는 라우터로서 이 파일을 **경로로만** 가리킨다. 따라서 코드를 고치기 전에 직접 열어야 한다.
> 테스트 경로·마커의 정본은 `TESTING.md`, 활성 계획 레지스터는 `docs/plans/PLAN_00_index.md`가 소유한다. 여기서 중복 정의하지 않고 *방법*만 규정한다.

---

## 0. 문서 충돌 위계 (Store OS wins)

구현 근거가 충돌하면 **위쪽이 이긴다**:

```
제품SPEC (docs/specs) · TESTING.md   ← 행동/테스트 계약의 최상위
  > src/domain/interfaces/ports/ 패키지 ← contract-first 단일 포트 표면 (import 표면 src.domain.interfaces.ports)
  > PLAN_27/28/29 (런타임/오버레이 계약)
  > 개별 PLAN_NN (workstream 상세)
  > archive/reference/.../playbook card·checklist   ← advisory (가이던스)
  > playbook handbook                       ← 패턴 영감
  > docs_link_only (외부 URL)               ← discovery 전용, 구현 근거 인용 금지
```

playbook/handbook은 **advisory**다. Store OS 로컬 계약·테스트·플랜이 항상 우선한다. 공식 LangChain/LangGraph API는 **context7 MCP**(`resolve-library-id`→`query-docs`)로 라이브 검증하고, 없으면 WebFetch로 공식 docs를 확인한다(`AGENTS.md` Harness Engineering Playbook 참조).

---

## 1. 다음 작업 찾기 (결정론적 4단계)

> "지금 무엇을 구현할지"는 추측하지 않는다. 아래 순서로 결정한다.

1. **`docs/plans/PLAN_00_index.md` §1.1 Active Plan Registry** — `gate_status=Blocking` 행의 `blocking_gate`/`next_action`에서 현재 차단 게이트를 확인한다.
2. **`docs/plans/PLAN_25_phase1_wbs.md`** 상단 `▶ 다음 실행 작업`(현재 포인터) → `§3 주차별 To-Do`에서 현재 주차 미완 작업을 고른다. 순서는 `PLAN_00 §6` / `PLAN_25 §2` 종속 그래프를 따른다.
3. 해당 작업의 상세 **`PLAN_NN` Phase**에서 **RED 테스트 경로 → GREEN 구현 파일**을 따른다.
4. 남은 RED는 `pytest -m awaiting_impl --collect-only`로 확인한다. 구현하며 마커를 제거해 GREEN으로 전환한다.

**중요:** `pytest`가 전부 통과해도 *완료가 아니다*. `awaiting_impl` 스텁은 자동 skip되므로, 남은 RED 인벤토리(4번)를 반드시 확인한다.

---

## 2. TDD 사이클 (RED → GREEN → REFACTOR)

각 Phase는 이 순서를 지킨다:

1. **RED**: 실패하는 테스트를 *먼저* 쓴다(또는 기존 `awaiting_impl` 스텁을 활성화). 테스트가 명세다.
2. **GREEN**: 테스트를 통과시키는 *최소* 구현. 구현은 항상 `ports` 패키지(포트)에만 의존한다(§4).
3. **REFACTOR**: 테스트가 green인 채로 중복 제거·명명 개선·추출.

**`awaiting_impl` 마커 lifecycle** (정본 의미는 `TESTING.md §0`):
- 스텁이 아직 미구현이면 마커를 **유지**한다(자동 skip).
- 해당 `src/` 구현을 GREEN으로 만들 때만 마커를 **제거**하고 본문을 실제 명세로 채운다.
- 신규 스텁은 출처 인자를 단다: `@pytest.mark.awaiting_impl("PLAN_x Phase/Task ...")`.
- `test/harness/`의 always-green 센서(self-check·미러·clean-arch)에는 마커를 달지 않는다 — 상시 실행된다.

---

## 3. Phase 분할 가이드

기능을 3–7 Phase로 쪼갠다. 각 Phase는 테스트 가능한 수직 슬라이스이며 독립 롤백 가능해야 한다.

| 규모 | Phase 수 | 예시 |
|---|---|---|
| Small | 2–3 | 단일 use case, 포트 1개 추가 |
| Medium | 4–5 | capability 슬라이스(EXE-01·MON-03 등) |
| Large | 6–7 | 기반(PLAN_01)·드라이버(PLAN_02) 수평 설계 |

---

## 4. Clean Architecture 종속규칙 (test 강제)

의존은 **안쪽으로만** 흐른다: `domain ← application ← infrastructure`.

- **domain** (`src/domain/`): 엔티티·값객체·도메인 서비스·포트 계약. **외부 의존 0** (stdlib + `src.domain`만).
- **application** (`src/application/`): use case. **`ports` 패키지(포트)·도메인에만 의존.** infrastructure·외부 프레임워크를 직접 import하지 않는다.
- **infrastructure** (`src/infrastructure/`): 어댑터·외부 배선. 외부 의존이 합법인 유일한 레이어. DI는 여기(composition root)에서만.
- 경계는 DTO로 교차한다. 프레임워크 객체를 안쪽으로 넘기지 않는다.

> 이 규칙은 prose 권고가 아니라 **`test/harness/test_clean_arch_boundaries.py`(AST import-guard)가 강제**한다. 위반 import는 pytest에서 실패한다.

---

## 5. Contract-first: `ports` 패키지 단일 표면

- `src/domain/interfaces/ports/` 패키지(= import 표면 `src.domain.interfaces.ports`)가 **단일 포트 표면**이다 — 물리 파일은 주제별 분할, 재수출은 `__init__.py`. capability·infra는 모두 이 포트에만 의존한다.
- 테스트는 포트(계약)에 대해 작성하고, 지금은 `test/fakes.py`의 in-memory fake로 검증한다. 실제 어댑터가 생기면 **fixture만 교체**한다.
- **신규/변경 계약 = 단일 PR 동기화.** 포트를 바꾸면 한 PR 안에서 함께 갱신한다:
  1. `src/domain/interfaces/ports/` 패키지 (계약 — 주제별 하위 모듈 + `__init__.py` 재수출)
  2. `test/unit/domain/test_runtime_contracts.py` (계약 회귀 sentinel — 마커 없이 상시 GREEN)
  3. `TESTING.md` RED 인벤토리 (해당 시)

---

## 6. 미러 불변식 (test 강제)

`.claude/`(agents·commands·skills)와 `.codex/prompts/`는 **같은 상대경로·바이트 동일**로 미러한다(flat 금지, `skills/<name>/SKILL.md`). 한쪽을 추가/수정/삭제하면 다른 쪽도 같은 경로로 반영한다.

> 이 불변식은 **`test/harness/test_harness_selfcheck.py`의 미러 센서가 강제**한다(트리 parity + 바이트 동일). 발산 시 CI가 빨개진다. 머지 차단 여부는 `CONTRIBUTING.md` §5를 본다.

---

## 7. 자가검증 (작업 완료 선언 전 필수)

코드를 작성한 후 반드시 스스로 검증한다. 검증 없이 완료를 선언하지 않는다.

🔴 **명령 목록의 정본은 이 절이 아니라 `package.json` 의 `verify` 스크립트다** (2026-09-04).
한때 같은 목록이 다섯 곳(루트 `package.json`·`web/package.json`·`pyproject.toml`·
`CONTRIBUTING.md` §3·이 절)에 흩어져 있었고, 어느 하나도 전체의 3분의 1을 넘게 담지 않았다.
CI 를 그대로 재현하려면 명령 17~20개를 순서대로 쳐야 했다. 목록을 여기에 다시 적으면 그
상태로 돌아간다. **이 절은 무엇을 언제 돌리는가만 규정한다.**

```bash
pnpm run verify        # 로컬 전체 게이트. 실측 8~12분 (test/ 전부 6,797건 + 웹)
```

| 명령 | 무엇을 보는가 | 실측 소요 (2026-09-05) |
|---|---|---|
| `pnpm run verify:static` | `uv.lock` 잠금 · ruff 린트 · ruff 포맷 · mypy | 3초 |
| `pnpm run verify:sensors` | `uv run pytest test` — `test/` **전 묶음** 6,797건 수집 · 5,648 passed · 1,149 skipped | 346~584초 |
| `pnpm run verify:web` | 타입(웹·모바일·e2e) · eslint · vitest 약 2,180건 · mock 가드 · 모바일 61건 · OpenAPI 드리프트 | 약 55초 |
| **`pnpm run verify`** | **위 셋 전부** | **456~744초 (8~12분)** |
| `pnpm run verify:full` | `verify` + 웹 빌드 + `pytest -m security`(809건 재실행) | 재측정하지 않았다 |

⚠️ **`verify:full` 에서 전체 `uv run pytest` 를 뺐다**(2026-09-05). `verify:sensors` 가
이미 `test/` 전부를 돌아 정확히 같은 6,797건을 수집하므로 중복이었다. 남긴
`pytest -m security` 는 그 6,797건의 부분집합(809건)을 **격리해 다시** 돌린다.

🔴 **`verify:sensors` 의 범위는 선언돼 있어야 한다** (2026-09-05). 한때 이 명령이 도는 것은
`test/harness` 와 `test/unit/deploy` 뿐이었고, 그래서 `test/security` 안의 빨강 하나를
**`pnpm run verify` 가 두 번 지나쳤다.** 실패가 통과로 보인 것이 아니라 아예 보이지 않았고,
보이지 않는 것은 위반이 없는 것과 같은 초록이다. 지금은 `uv run pytest test` 로 **전 묶음**을
돌고, 못 도는 묶음을 적는 등재 대장은 **비어 있다.** 묶음을 새로 만들면 범위에 들어가거나
사유와 함께 등재되거나 둘 중 하나여야
`test/harness/test_verify_declares_what_it_does_not_run.py` 가 초록이 된다.

🔴 **그 등재 대장의 첫 판은 넷을 등재했고 넷 다 틀렸다.** *"실 Postgres 두 벌이 필요하다"*,
*"Playwright 브라우저가 필요하다"* 같은 사유로 `integration`·`readiness`·`e2e`·`evals` 를
빼 두었는데, 실제로 돌려 보니 DB 도 브라우저도 없는 맨 체크아웃에서 각각 392·36·40·20건이
통과했다(`test/e2e/` 에는 Playwright 가 한 줄도 없다 — 그것은 레포 루트의 `e2e/` 다).
바깥 자원이 필요한 테스트는 자원이 없으면 **스스로 skip** 한다. 그래서 지금은 등재된 묶음을
**실제로 돌려서 초록이면 빨개지는** 대조가 붙어 있다 — 사유는 주장이지 측정이 아니다.

남은 RED 인벤토리 확인은 `uv run pytest -m awaiting_impl --collect-only` 다(§1의 4번).
**실측 2026-09-05: 0건**(6,797 수집 · 전량 deselect). 전체 수집만 볼 때는
`uv run pytest --collect-only`(6,797건)를 쓴다.

⚠️ **CI 는 `verify` 를 부르지 않는다.** `backend-tests.yml` 은 같은 검사를 `quality`·
`harness`·`pytest` 세 잡으로 **나눠서** 돌린다. 값싼 검사가 비싼 검증 앞을 막지 않게 하려는
것이고, 그 배치는 `test/unit/deploy/test_ci_gate_placement.py` 가 강제한다. 편하다는 이유로
CI 를 `verify` 하나로 합치면 그 분리가 사라진다. 반대로 로컬에서 세 잡을 흉내 낼 이유도 없다.
대신 두 쪽이 **같은 검사를 담는지**를 그 센서가 대조한다.

> 🔴 **Phase 마다 전체 스위트를 돌리지 않는다** (사용자 지시 2026-08-22, 2회 반복).
>
> 위 목록은 **무엇을 검증하는가**의 정본이지 **언제 전부 돌리는가**가 아니다. 전체
> `pytest` 는 16~20분이고 Phase 하나의 국소 실행은 0.1~25초다 — 매 Phase 전량 실행은
> TDD 가 아니라 **게이트**가 된다(빨간 것을 빨리 보는 것이 TDD 의 요점이다).
>
> | 언제 | 무엇을 |
> |---|---|
> | Phase 마다 | 바뀐 파일·영향받는 디렉터리 + `pnpm run verify:static` (약 10초) |
> | 웹(`web/`)을 만졌을 때 | 위 + `pnpm run verify:sensors` + `pnpm run verify:web` (= `pnpm run verify`) |
> | 계약을 바꿨을 때 | `pnpm run verify:full` — `ports` 패키지·마이그레이션·공유 enum·새 라우트·배포 워크플로 |
> | 묶음(번들) 종료 시 | `pnpm run verify:full` 한 번 (clean full run) |
>
> ⚠️ 국소 실행의 위험은 **다른 디렉터리의 센서가 조용히 깨지는 것**이다
> (`refactor-blinds-the-sensor` · `narrow-test-runs-hide-broken-doubles`). 그래서 웹
> 파일을 만졌으면 `test/harness/` 는 통째로 돌린다 — 그쪽 센서들이 웹 소스를 읽는다.
>
> 🔒 **돌리지 않은 숫자를 커밋 메시지에 적지 마라.** 적는 순간 그것은 측정이 아니라
> 주장이 되고, 다음 사람은 그것을 측정으로 읽는다.

🔒 **명령줄에 `-q` 를 더하지 마라** (실측 2026-08-18). `pyproject.toml` 의
`addopts = "-q --strict-markers"` 에 하나 더 붙으면 `-qq` 가 되고, pytest 는 그때
마지막 **`N passed` 줄을 지운다.** 그 줄은 단순한 장식이 아니라 **테스트가 사라진 것을
알아채는 유일한 신호**다 — 지워진 테스트는 실패하지 않으므로 `PYTEST_EXIT=0` 은 삭제에
대해 아무 말도 하지 않는다. 실제로 한 번, 스크립트 편집이 테스트 4개를 삼켰는데 스위트가
초록이었다.

⚠️ 파이프로 받지도 마라 — `pytest | tail` 은 **tail 의 종료코드**를 돌려준다. 파일로 받고
`PYTEST_EXIT=$?` 를 따로 찍는다.

품질 게이트(Phase별, 전부 통과해야 다음 Phase 진행):

- [ ] RED→GREEN→REFACTOR 순서 준수 (테스트 먼저)
- [ ] 빌드·전체 테스트 통과, 플래키 없음
- [ ] ruff/mypy 통과
- [ ] Clean Architecture 종속규칙 준수 (§4 — test가 강제)
- [ ] 계약 경계 DTO 준수, 신규 계약은 단일 PR 동기화 (§5)
- [ ] 미러 동기화 (§6 — test가 강제), 신규 harness 자산 양쪽 반영
- [ ] 보안 불변식 위반 0 (cross-tenant·권한상승·자동제출 T3)

검증 실패 시 원인을 trace/로그로 진단하고(추측 금지) 수정 후 재검증한다. **앱 버그를 테스트로 가리지 않는다.**
