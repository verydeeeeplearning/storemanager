# PLAN_70 Phase 3 결함 수정 실행 공통 지침

레포: `C:\Users\aquap\Desktop\내 가게 매니저` (Windows, Git Bash). 브랜치 `codex/plan70-agent-manager`, 시작 HEAD `2b36bbd0`. 계획서: `docs/plans/PLAN_70_autonomous_manager_agent.md` Phase 3(3.1 확정 분류 표). 항목별 근거와 처리안: `docs/release/plan70/phase3-triage/`의 보고서. 각 항목을 고치기 전에 해당 보고서의 절을 다시 읽습니다.

## 작업 트리 공유

- 이 작업 트리에서는 **다른 실행 담당 3개가 동시에** 다른 항목을 고칩니다(Python, PG, 웹, 문서 묶음). 따라서 다음을 지킵니다.
  - `git add -A`, `git add .`, `git commit -a`, `git stash`, `git checkout -- .`, `git restore .`, `git reset --hard`를 쓰지 않습니다.
  - 커밋은 이 항목에서 바꾼 경로만 명시합니다: `git add <경로들>` 다음 `git commit -F <메시지 파일> -- <같은 경로들>`. 지운 파일도 경로로 적습니다.
  - 되돌릴 때도 이 항목의 경로만 `git restore --source=HEAD --staged --worktree -- <경로들>`로 되돌립니다.
  - `.git/index.lock` 충돌이 나면 몇 초 뒤 다시 시도합니다. lock 파일을 지우지 않습니다.
  - 미추적 파일 `.ignore`, `docs/biz/...`, `tmp/`는 다른 사람의 것입니다. 건드리지 않습니다.
  - 공용 문서(`TESTING.md`, `docs/operations/REMAINING_WORK_*.md`, `docs/plans/*.md`)는 고치기 직전에 다시 읽습니다. Edit가 '파일이 바뀌었다'고 실패하면 다시 읽고 다시 고칩니다.
  - **`docs/plans/PLAN_70_autonomous_manager_agent.md`는 고치지 않습니다**(주 세션이 관리합니다). 계획서에 반영할 내용은 결과 파일에 적습니다.
- push, PR, 배포, hosted DB 작업, GitHub 설정 변경을 하지 않습니다. 실제 `.env` 파일을 읽거나 출력하거나 고치지 않습니다(`.env.example`은 항목이 요구할 때만 고칩니다).
- 시드 스크립트(`scripts/seed/*`)를 어떤 DB에도 실행하지 않습니다. `storeos_dev`, `storeos_dev_plan68_e2e` DB를 시험에 쓰지 않습니다.
- `deploy/*/Dockerfile`은 고치지 않습니다(실행 파일 digest 고정 때문에 다른 시험이 깨집니다). 항목이 요구하면 결과 파일에 '보류'로 적습니다.

## 항목 하나의 절차 (TDD)

1. **재확인.** 보고서의 `파일:줄`을 HEAD에서 다시 읽습니다. 다른 담당의 커밋으로 바뀌었을 수 있습니다. 검색은 `git grep -n -w <이름> -- ':!archive/reference'`, 경로 목록은 `git ls-files -z`를 씁니다. Git Bash는 `/`로 시작하는 `git grep` 패턴을 경로로 바꾸므로 `'[/]tick'`처럼 씁니다.
2. **RED.** 결함을 재현하는 시험을 먼저 쓰고 실행해 **실패를 확인**합니다. 실패 출력의 핵심 줄을 결과 파일에 적습니다. 특성화 시험(이미 초록이어야 하는 시험)은 그렇다고 적고, 변이(코드를 일부러 깨뜨림)로 시험이 빨개지는 것을 확인한 뒤 변이를 되돌립니다.
3. **GREEN.** 최소 수정으로 시험을 통과시킵니다.
4. **확인.**
   - Python: `uv run --frozen --no-sync ruff check <바꾼 파일>`, `uv run --frozen --no-sync ruff format --check <바꾼 파일>`, `uv run --frozen --no-sync mypy`(전체), 바꾼 시험과 영향받는 시험 파일의 `pytest`. 전역 `ruff`가 아니라 `uv run`을 씁니다.
   - 웹: `pnpm run typecheck`, `pnpm --dir web lint`, 영향받는 vitest 파일(`pnpm --dir web exec vitest run <파일들>`).
   - pytest는 항상 `PYTHONUTF8=1`을 붙입니다. 명령줄에 `-q`를 붙이지 않습니다(설정의 `-q`와 합쳐져 결과 줄이 사라집니다).
   - **PG 시험은 PG 묶음 담당만 실행합니다.** 다른 담당은 PG 환경 변수를 주지 않고 실행하며(PG 시험은 skip됨), 다시 돌려야 할 PG 시험 파일을 결과 파일의 'PG 재실행 필요' 목록에 적습니다.
   - PG 묶음 담당의 환경 변수: `STOREOS_TEST_ADMIN_DSN=postgresql://postgres:postgres@127.0.0.1:55468/storeos_k05`, `STOREOS_TEST_APP_DSN=postgresql://app:app@127.0.0.1:55468/storeos_k05`, `STOREOS_TEST_SANDBOX_CONTROL_DSN=postgresql://sandbox_control:sandbox_control@127.0.0.1:55468/storeos_k05`. 컨테이너가 꺼져 있으면(`docker ps`) PG 시험이 모두 skip되므로, skip 수를 반드시 확인합니다.
   - 전체 스위트(`pnpm run verify`, `pytest test` 전체)는 실행하지 않습니다.
5. **실패 처리.** 실패가 이 항목의 수정 때문이면 고칩니다. 원인이 불분명하거나 항목 밖의 결함이면 시험을 skip, xfail, 기대값 완화로 숨기지 않습니다. 이 항목의 경로만 되돌리고, 증상과 로그 요약을 결과 파일에 적고, 다음 항목으로 넘어갑니다. 기준선 실패(`test_env_key_parity`, `test_tracked_binary_assets_stay_bounded`)는 이 항목의 실패로 세지 않습니다.
6. **커밋.** 항목 하나에 커밋 하나입니다. 메시지는 한국어이고, 첫 줄은 `fix(plan70): D-xx <무엇을 고쳤는지>`(문서만 바꾸면 `docs(plan70)`, 시험만 더하면 `test(plan70)`)입니다. 본문에는 결함, RED 시험과 실패 확인, 수정, 실제로 실행한 확인 명령과 결과 수만 적습니다. 실행하지 않은 시험 수는 적지 않습니다. 마지막 줄은 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`입니다.
7. 보안 시험(`@pytest.mark.security` 또는 `test/security/`)을 새로 더하는 것은 괜찮습니다(보안 게이트 기준선은 하한입니다). 보안 시험을 지워야 하면 지우기 전에 결과 파일에 이유를 적고 커밋 본문에 지운 시험 이름을 모두 적습니다.

## 결과 파일

지정된 결과 파일에 항목마다 다음을 적습니다: 항목 ID, 커밋 해시(또는 '되돌림', '보류'), RED 시험과 실패 확인 출력, 수정한 `파일:줄`, 실행한 명령과 결과, PG 재실행 필요 목록, 계획서에 반영할 내용, 남은 문제. 한국어 '~합니다' 체로 쓰고 줄표(—)를 쓰지 않습니다.
