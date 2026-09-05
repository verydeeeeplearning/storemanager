# CONTRIBUTING — 내 가게 매니저 (Store OS)

> 이 repo에서 일하는 모든 기여자(사람·Claude Code·Codex)를 위한 기여 규약.
> **작업 방법의 정본은 [`docs/HARNESS_PROTOCOL.md`](docs/HARNESS_PROTOCOL.md)** 다 — TDD 사이클·다음 작업 찾기·품질 게이트·문서 충돌 위계·Clean Architecture. 이 문서는 그 위에 git/PR 협업 규약만 더한다.

---

## 0. 시작 전 (필독 순서)

1. [`README.md`](README.md) — 상태·quick start·문서 맵
2. [`docs/HARNESS_PROTOCOL.md`](docs/HARNESS_PROTOCOL.md) — 개발 프로토콜 정본
3. [`AGENTS.md`](AGENTS.md) — 에이전트 공통 지침·컨트롤 표면

## 1. 핵심 불변식 (코드가 강제 — 우회 불가)

prose 권고가 아니라 `test/harness/`의 always-green 센서가 강제한다. 위반하면 `pytest`가 실패한다. 다만 그 실패가 머지를 자동으로 막지는 않는다(§5).

| 불변식 | 강제 위치 |
|---|---|
| `.claude/` ↔ `.codex/prompts/` 바이트 동일 미러 | `test/harness/test_harness_selfcheck.py` |
| Clean Architecture 종속규칙 (domain 외부의존 0 · application은 ports·도메인만) | `test/harness/test_clean_arch_boundaries.py` |
| 런타임 포트 계약 parity | `test/unit/domain/test_runtime_contracts.py` |

- **harness 자산을 추가/수정/삭제하면 `.claude/`와 `.codex/prompts/` 양쪽을 같은 상대경로로 함께 바꾼다.** (한쪽만 바꾸면 미러 센서가 실패한다.)
- **`ports/` 패키지 계약을 바꾸면 단일 PR 안에서 동기화**한다: `src/domain/interfaces/ports/` + 계약 sentinel(`test_runtime_contracts.py`) + (해당 시) `TESTING.md` RED 인벤토리. ([`HARNESS_PROTOCOL.md` §5](docs/HARNESS_PROTOCOL.md))

## 2. 작업 흐름 (TDD)

[`HARNESS_PROTOCOL.md` §1–2](docs/HARNESS_PROTOCOL.md)를 따른다: 다음 작업 4단계로 결정 → **RED**(실패 테스트/스텁 먼저) → **GREEN**(최소 구현, `src/domain/interfaces/ports/` 에만 의존) → **REFACTOR**. `awaiting_impl` 마커는 GREEN 전환 시에만 제거한다.

## 3. 자가검증 (PR 전 필수)

```bash
pnpm run verify        # 로컬 전체 게이트. 실측 8~12분 (test/ 전부 6,797건 + 웹)
pnpm run verify:full   # 계약(ports·마이그레이션·공유 enum·새 라우트·배포)을 바꿨을 때
```

무엇이 들어 있고 어느 단계에서 무엇까지 돌리는지는 [`docs/HARNESS_PROTOCOL.md` §7](docs/HARNESS_PROTOCOL.md)이 소유한다. **명령 목록을 이 문서에 다시 적지 않는다** — 한때 같은 목록이 다섯 곳에 흩어져 있었고 어느 하나도 전체를 담지 않았다.

## 4. 커밋

Conventional Commits + PLAN/Phase 추적 + 상태 마커. 기존 히스토리 컨벤션을 따른다:

```
feat(mon03): PLAN_04 P3 매칭 + 신청서 초안 L1 (GREEN)
refactor(exe): deslop — 미사용 인자/중복 제거
docs(plans): PLAN_04 MON-03 Impl Complete + 레지스트리 갱신
```

- `type`: `feat` · `fix` · `refactor` · `docs` · `test` · `chore`
- `scope`: capability 약칭(`exe`·`mon03`·`peo01`…) 또는 영역(`plans`·`harness`)
- 본문/제목에 관련 `PLAN_NN`·Phase 를 명시. GREEN 전환 커밋은 `(GREEN)` 표기.

## 5. 브랜치 · PR

- `main`에서 분기한다. 브랜치명은 작업 범위를 드러낸다(예: `feat/mon03-deadline`, `codex/<topic>`).
- 🔴 **CI는 자문이다. 머지를 막지 못한다.** 이 레포는 private/무료 플랜이라 branch protection과 ruleset API가 403이고(2026-08-18 최초 실측, 2026-09-04 재확인), 필수 체크를 구성하는 것 자체가 불가능하다. 실제로 `main`의 최신 커밋은 `backend-tests`가 빨간 채로 머지됐다.

  **따라서 머지 전에 사람이 직접 확인한다.**

  ```bash
  gh run list --branch <브랜치>     # 결론을 본다
  gh run view <run-id>              # 빨갛다면 어느 잡인지 읽는다
  ```

  🔴 **그런데 PR 을 열기 전에는 볼 결론이 없다** (2026-09-05 정정, TST-3). `backend-tests`
  와 `e2e` 는 `pull_request` 와 `main` 으로의 `push` 에서만 돈다. 즉 작업 브랜치에 아무리
  push 해도 실행이 생기지 않고, `gh run list` 는 **빈 목록**을 준다. 빈 목록은 *"아직 안
  끝났다"* 와 글자 하나 다르지 않으므로, 그것을 초록으로 읽으면 검증되지 않은 머지가 된다.
  따라서 순서는 **PR 을 먼저 열고, 그 뒤에 위 명령으로 결론을 본다**. 급하면
  `gh workflow run backend-tests.yml --ref <브랜치>` 로 직접 돌린다(`workflow_dispatch`).

  초록을 확인하지 않은 머지는 검증되지 않은 머지다. 실패는 추측하지 말고 trace/로그로 진단한다([`AGENTS.md` 작업 원칙](AGENTS.md)). 플랜을 올리거나 public으로 바꾸면 `.github/workflows/backend-tests.yml` 말미의 필수 체크 목록을 그대로 적용한다.
- **앱 버그를 테스트로 가리지 않는다.** 권한·격리·룰엔진 결정성은 프롬프트가 아니라 `test/`로 강제한다(SPEC §5.1).

### PR 전 체크리스트

- [ ] RED→GREEN→REFACTOR 순서 준수
- [ ] `pnpm run verify` 초록 (계약을 바꿨다면 `pnpm run verify:full`)
- [ ] `gh run list --branch <브랜치>` 로 CI 결론을 직접 확인 (§5. CI는 머지를 막지 못한다)
- [ ] harness 자산 변경 시 `.claude`/`.codex` 양쪽 미러
- [ ] `src/domain/interfaces/ports/` 변경 시 계약 sentinel·`TESTING.md` 동기화 (단일 PR)
- [ ] 관련 `PLAN_NN` 진행 현황/레지스터 갱신(해당 시)
