# PLAN_70 Phase 2 삭제 실행 공통 지침

레포: `C:\Users\aquap\Desktop\내 가게 매니저` (Windows, Git Bash). 브랜치 `codex/plan70-agent-manager`. 계획서: `docs/plans/PLAN_70_autonomous_manager_agent.md`(Phase 2). 삭제 명세: `docs/release/plan70/phase2-manifests/`.

## 작업 트리 공유

- 이 작업 트리에서는 **다른 subagent 하나가 동시에 다른 영역(웹 또는 Python)을 고치고 있다.** 따라서 다음을 지킨다.
  - `git add -A`, `git add .`, `git commit -a`, `git stash`, `git checkout -- .`, `git restore .`, `git reset --hard`를 쓰지 않는다.
  - 커밋은 이 묶음에서 바꾼 경로만 명시해서 만든다: `git add <경로들>` 다음 `git commit -m "<메시지>" -- <같은 경로들>`. 지운 파일도 경로로 적는다(`git rm <경로>` 사용 가능).
  - 되돌릴 때도 이 묶음에서 바꾼 경로만 `git restore --source=HEAD --staged --worktree -- <경로들>`로 되돌린다.
  - `.git/index.lock` 충돌이 나면 몇 초 뒤 다시 시도한다. lock 파일을 지우지 않는다.
  - 미추적 파일 `.ignore`, `docs/biz/...`, `tmp/`는 다른 사람의 것이다. 건드리지 않는다.
  - 공용 문서(`TESTING.md`, `docs/operations/REMAINING_WORK_*.md`, `docs/plans/*.md`)를 고칠 때는 고치기 직전에 다시 읽는다. Edit가 '파일이 바뀌었다'고 실패하면 다시 읽고 다시 고친다.
- push, PR, 배포, hosted DB 작업을 하지 않는다.

## 묶음 하나의 절차 (TDD)

1. **재확인.** 명세의 항목을 지우기 직전에 `git grep -nw <이름> -- ':!archive/reference'`로 다시 검색한다. 명세 작성 뒤 새 참조가 생겼으면 그 항목은 지우지 않고 결과 파일에 '유지로 바뀜'으로 적는다. 경로 목록이 필요하면 `git ls-files -z`를 쓴다.
2. **RED.** 명세의 '함께 고칠 것' 중 센서·등재 사전(`test/harness/*`, `web/lib/*.test.ts` 등)을 목표 상태로 먼저 고치고, 그 센서를 실행해 **실패하는 것을 확인**한다. 센서 변경이 없는 묶음은 이 단계를 건너뛰고 결과 파일에 '센서 변경 없음'으로 적는다.
3. **GREEN.** 코드, 그 코드만 쓰는 시험, re-export, `__all__`, 문서 참조를 지운다. 명세가 '이관'이라고 적은 것은 지우지 않고 옮긴다.
4. **확인.** 다음을 실행하고 결과(통과·실패 수)를 결과 파일에 적는다.
   - Python을 바꿨으면: `uv run --frozen --no-sync ruff check <바꾼 py 파일과 디렉터리>`, `uv run --frozen --no-sync ruff format --check <같은 범위>`, `uv run --frozen --no-sync mypy`(전체, 약 1~2분), 그리고 바뀐 센서와 영향받는 시험 파일 또는 디렉터리의 `pytest`. 명세의 '시험 명령'을 기본으로 쓴다.
   - 웹을 바꿨으면: `pnpm run typecheck`, `pnpm --dir web lint`, 영향받는 vitest 파일(`pnpm --dir web exec vitest run <파일들>`).
   - pytest는 항상 `PYTHONUTF8=1`을 붙여 실행한다(D-51 때문에 Windows에서 필요).
   - PG 시험이 필요하면 다음 환경 변수를 붙인다. PG 시험은 한 번에 한 프로세스만 실행한다(웹 담당은 PG 시험을 실행하지 않는다).
     `STOREOS_TEST_ADMIN_DSN=postgresql://postgres:postgres@127.0.0.1:55468/storeos_k05`, `STOREOS_TEST_APP_DSN=postgresql://app:app@127.0.0.1:55468/storeos_k05`, `STOREOS_TEST_SANDBOX_CONTROL_DSN=postgresql://sandbox_control:sandbox_control@127.0.0.1:55468/storeos_k05`
   - 전체 스위트(`pnpm run verify`, `verify:full`, `pytest test` 전체)는 실행하지 않는다. Phase 끝에 따로 실행한다.
5. **실패 처리.** 실패가 이 묶음의 삭제 때문이면 고친다. 원인이 불분명하거나 묶음 밖의 결함이면 시험을 skip·xfail·기대값 완화로 숨기지 않는다. 그 묶음의 경로만 되돌리고 결과 파일에 증상과 로그 요약을 적은 뒤 다음 묶음으로 넘어간다. 기준선에서 이미 실패하던 시험(`test_env_key_parity.py`, `test_security_gate_scope.py`의 기준선 표류, `test_tracked_binary_assets_stay_bounded.py`)은 이 묶음의 실패로 세지 않는다.
6. **커밋.** 묶음 하나에 커밋 하나. 메시지는 한국어, 첫 줄 `refactor(plan70): <묶음 ID> <무엇을 지웠는지>`, 본문에 지운 것·옮긴 것·고친 센서, 실제로 실행한 확인 명령과 결과 수만 적는다. 실행하지 않은 시험 수는 적지 않는다. 마지막 줄은 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## 지우지 않는 것 (규칙 7)

목록 §6 등급 5(REDESIGN)와 `/v1/manager/*`, soft memory 객체, 결함 의심 '고칠 대상'(D-01 `checkpoint_safety`, D-02 `enforce_quota`, D-03 `notify_deadlines`, D-04 `new_source_receipt`, D-05 `cancel_wakeup`, D-06 `missing_readiness_requirements`, D-07 `safe_for_agent`, D-14 `release_gates`, D-20 골든 평가, D-22 `verify_webhook_signature`, D-23·D-35 vision, D-28 `exportBody`, D-33 `STOREOS_RUN_CHECKPOINTER_SETUP`, D-42 `autonomy_state`, D-44, D-45 `labor_calcs`, D-49), 그리고 명세가 '보류'로 적은 항목.

## 사용자 결정 (2026-10-07, PLAN_70 Phase 2의 2.0 표)

- P2-Q1: 대상 코드가 사라지는 보안 표시(`@pytest.mark.security`) 시험은 그 코드와 같은 커밋에서 지운다. 커밋 본문에 지운 보안 시험 이름을 모두 적는다. `test/harness/test_security_gate_scope.py`의 기준선 상수는 고치지 않는다(Phase 2 마지막에 따로 고정한다).
- P2-Q2~Q4: C7a(두 보안 불변식을 `RunContextResolver` 경로 시험으로 옮김)를 먼저 하고, 그다음 C1c, C6, C7b를 한다.
- P2-Q5: 지우는 코드를 설명하는 계약 문장(SPEC, PLAN_27, PLAN_28, PLAN_44, PLAN_61) 옆에 '> **2026-10-07 PLAN_70 개정.** …' 문단을 두고 같은 커밋에서 고친다. 원문 문장은 지우지 않는다.
- P2-Q6: Langfuse 실험 어댑터(a2 B7d)는 남긴다.
- P2-Q8: DB는 sandbox v1 함수 5개만 지운다. inner model replay(O10)는 남긴다.
- P2-Q9: 화면 없는 API는 제거 권고 9개 route만 지운다.
- P2-Q10: 법령·출처 감시 스크립트, 청구·비용 스크립트 3개, Supabase → Cloud SQL 이전 도구(a2 B7o, dg 묶음 10), `PEO02_INSTRUCTION`(a2 B7j)은 남긴다.

## 등급 3 항목을 지울 때

그 코드를 '곧 쓴다'고 적은 계획 문서의 해당 줄 끝에 ` (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)`을 덧붙인다. 문장을 다시 쓰지 않는다.

## 결과 파일

지정된 결과 파일에 묶음마다 다음을 적는다: 묶음 ID, 커밋 해시(또는 '되돌림'), 지운 파일·심볼, 옮긴 것, 고친 센서, 실행한 명령과 결과, 유지로 바뀐 항목과 이유, 남은 문제. 한국어 '~합니다' 체, 줄표(—) 없이 쓴다.
