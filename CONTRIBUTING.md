# CONTRIBUTING — 내 가게 매니저 (Store OS)

> 이 repo에서 일하는 모든 기여자(사람·Claude Code·Codex)를 위한 기여 규약.
> **작업 방법의 정본은 [`docs/HARNESS_PROTOCOL.md`](docs/HARNESS_PROTOCOL.md)** 다 — TDD 사이클·다음 작업 찾기·품질 게이트·문서 충돌 위계·Clean Architecture. 이 문서는 그 위에 git/PR 협업 규약만 더한다.

---

## 0. 시작 전 (필독 순서)

1. [`README.md`](README.md) — 상태·quick start·문서 맵
2. [`docs/HARNESS_PROTOCOL.md`](docs/HARNESS_PROTOCOL.md) — 개발 프로토콜 정본
3. [`AGENTS.md`](AGENTS.md) — 에이전트 공통 지침·컨트롤 표면

## 1. 핵심 불변식 (코드가 강제 — 우회 불가)

prose 권고가 아니라 `test/harness/`의 always-green 센서가 강제한다. 위반하면 `pytest`가 실패하고 CI가 머지를 막는다.

| 불변식 | 강제 위치 |
|---|---|
| `.claude/` ↔ `.codex/prompts/` 바이트 동일 미러 | `test/harness/test_harness_selfcheck.py` |
| Clean Architecture 종속규칙 (domain 외부의존 0 · application은 ports·도메인만) | `test/harness/test_clean_arch_boundaries.py` |
| 런타임 포트 계약 parity | `test/unit/domain/test_runtime_contracts.py` |

- **harness 자산을 추가/수정/삭제하면 `.claude/`와 `.codex/prompts/` 양쪽을 같은 상대경로로 함께 바꾼다.** (한쪽만 바꾸면 미러 센서가 실패한다.)
- **`ports.py` 계약을 바꾸면 단일 PR 안에서 동기화**한다: `ports.py` + 계약 sentinel(`test_runtime_contracts.py`) + (해당 시) `TESTING.md` RED 인벤토리. ([`HARNESS_PROTOCOL.md` §5](docs/HARNESS_PROTOCOL.md))

## 2. 작업 흐름 (TDD)

[`HARNESS_PROTOCOL.md` §1–2](docs/HARNESS_PROTOCOL.md)를 따른다: 다음 작업 4단계로 결정 → **RED**(실패 테스트/스텁 먼저) → **GREEN**(최소 구현, `ports.py`에만 의존) → **REFACTOR**. `awaiting_impl` 마커는 GREEN 전환 시에만 제거한다.

## 3. 자가검증 (PR 전 필수)

```bash
ruff check src test               # CI 머지 게이트
ruff format <변경한 파일>          # 작업한 파일만 (repo 전역 포맷 정리는 별도 작업)
mypy src
pytest -m "not awaiting_impl"     # 센서·self-check·미러·clean-arch·계약
pytest -m security                # 변경이 권한·격리·룰엔진에 닿으면
```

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
- PR은 **CI(`backend-tests.yml` + `e2e.yml`) green**이어야 머지된다. 실패는 추측하지 말고 trace/로그로 진단한다([`AGENTS.md` 작업 원칙](AGENTS.md)).
- **앱 버그를 테스트로 가리지 않는다.** 권한·격리·룰엔진 결정성은 프롬프트가 아니라 `test/`로 강제한다(SPEC §5.1).

### PR 전 체크리스트

- [ ] RED→GREEN→REFACTOR 순서 준수
- [ ] `ruff check src test` · `mypy src` 통과 (변경 파일은 `ruff format`)
- [ ] `pytest -m "not awaiting_impl"` green (보안 영향 시 `-m security`도)
- [ ] harness 자산 변경 시 `.claude`/`.codex` 양쪽 미러
- [ ] `ports.py` 변경 시 계약 sentinel·`TESTING.md` 동기화 (단일 PR)
- [ ] 관련 `PLAN_NN` 진행 현황/레지스터 갱신(해당 시)
