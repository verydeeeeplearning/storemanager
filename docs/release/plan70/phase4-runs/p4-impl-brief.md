# PLAN_70 Phase 4 실행 공통 지침

레포: `C:\Users\aquap\Desktop\내 가게 매니저` (Windows, Git Bash). 브랜치 `codex/plan70-agent-manager`, 시작 HEAD `a1374bc9`. 계획서: `docs/plans/PLAN_70_autonomous_manager_agent.md` Phase 4(4.0 결정 표, 4.1~4.17). 항목별 근거, 수정 위치, RED 시험 안: `docs/release/plan70/phase4-recon/`의 보고서. 각 항목을 고치기 전에 해당 보고서의 절과 4.0 결정 표의 행을 다시 읽습니다. 결정 표가 보고서와 다르면 결정 표를 따릅니다(예: `recursion_limit`은 보고서 권고 a가 아니라 선택지 b).

## 작업 트리 공유와 파일 잠금

- 이 작업 트리에서는 **다른 실행 담당 2개가 동시에** 다른 항목을 고칩니다. 따라서 다음을 지킵니다.
  - `git add -A`, `git add .`, `git commit -a`, `git stash`, `git checkout -- .`, `git restore .`, `git reset --hard`를 쓰지 않습니다.
  - 커밋은 이 항목에서 바꾼 경로만 명시합니다: `git add <경로들>` 다음 `git commit -F <메시지 파일> -- <같은 경로들>`. 지운 파일도 경로로 적습니다.
  - 되돌릴 때도 이 항목의 경로만 `git restore --source=HEAD --staged --worktree -- <경로들>`로 되돌립니다.
  - `.git/index.lock` 충돌이 나면 몇 초 뒤 다시 시도합니다. lock 파일을 지우지 않습니다.
  - 미추적 파일 `.ignore`, `docs/biz/...`, `tmp/`는 다른 사람의 것입니다. 건드리지 않습니다.
- **공용 파일 잠금.** 경로를 지정해 커밋해도, 같은 파일에 다른 담당의 커밋하지 않은 수정이 있으면 그 수정까지 함께 커밋됩니다. 따라서 아래 공용 파일은 고치기 전에 잠금을 잡고, 그 항목을 커밋한 뒤 풉니다.
  - 잠금 디렉터리: `C:/Users/aquap/AppData/Local/Temp/claude/C--Users-aquap-Desktop---------/8802d788-66ae-49ad-a30c-4743fbc928bb/scratchpad/plan70/locks/`
  - 잡기: `mkdir "<잠금 디렉터리>/<키>"`(이미 있으면 실패하므로 원자적입니다). 성공하면 `<키>/owner.txt`에 담당 이름과 항목을 적습니다. 실패하면 20초 간격으로 다시 시도합니다(`for i in $(seq 1 90); do mkdir ... && break; sleep 20; done`). 30분 넘게 못 잡으면 다른 항목을 먼저 하고 결과 파일에 적습니다.
  - 풀기: 그 항목의 커밋이 끝난 직후 `rm -rf "<잠금 디렉터리>/<키>"`. 되돌림이나 보류로 끝나도 풉니다.
  - 여러 개를 잡을 때는 키의 알파벳 순서로 잡습니다(교착 방지). 잡고 있는 시간을 줄이기 위해, 새 파일(시험, 새 모듈)을 먼저 쓰고 공용 파일 수정은 항목의 끝에 몰아서 합니다.
  - 공용 파일과 키:
    | 키 | 파일 |
    |---|---|
    | `runtime` | `src/infrastructure/composition/runtime.py` |
    | `parts` | `src/infrastructure/composition/parts.py` |
    | `composition-init` | `src/infrastructure/composition/__init__.py` |
    | `apps` | `src/infrastructure/agents/apps.py` |
    | `container` | `src/infrastructure/agents/config/container.py` |
    | `tick-driver` | `src/infrastructure/agents/tick_driver.py` |
    | `ports` | `src/domain/interfaces/ports/__init__.py`, `src/domain/interfaces/ports/tool_execution.py`, `src/domain/interfaces/ports/state_runtime.py` |
    | `policy-hook` | `src/infrastructure/kernel/policy_hook.py` |
    | `subagent-authority` | `src/infrastructure/agents/subagent_authority.py` |
    | `declared-surface` | `test/harness/test_declared_surface_has_a_runtime_path.py` |
    | `tick-driver-test` | `test/unit/agents/test_tick_driver_composition.py` |
    | `ecosystem-test` | `test/harness/test_langchain_ecosystem.py` |
    | `security-scope` | `test/harness/test_security_gate_scope.py` |
    | `fakes` | `test/fakes.py`, `test/support/static_policy_provider.py` |
    | `env-example` | `.env.example` |
    | `docs-shared` | `TESTING.md`, `docs/agents/memory-index.md`, `docs/operations/REMAINING_WORK_20260906.md` |
  - 표에 없는 기존 파일을 고쳐야 하는데 다른 담당도 고칠 것 같으면, 그 파일 경로를 키로 바꿔(`/`를 `-`로) 같은 방식으로 잡습니다.
- 공용 문서(`TESTING.md`, `docs/operations/REMAINING_WORK_*.md`, `docs/plans/*.md`)는 고치기 직전에 다시 읽습니다.
- **고치지 않는 파일:** `docs/plans/PLAN_70_autonomous_manager_agent.md`(주 세션이 관리합니다), `docs/design/*.md`(설계 문서 정정은 주 세션이 4.17에서 합니다). 계획서와 설계에 반영할 내용은 결과 파일에 적습니다.
- push, PR, 배포, hosted DB 작업, GitHub 설정 변경을 하지 않습니다. 실제 `.env` 파일을 읽거나 출력하거나 고치지 않습니다(`.env.example`은 항목이 요구할 때만 고칩니다).
- 시드 스크립트(`scripts/seed/*`)를 어떤 DB에도 실행하지 않습니다. `storeos_dev`, `storeos_dev_plan68_e2e` DB를 시험에 쓰지 않습니다.
- `deploy/*/Dockerfile`은 고치지 않습니다.
- `[[슬러그]]` 표기(메모리 인용)를 새로 넣지 않습니다. 넣으면 `docs/agents/memory-index.md`의 인용 수 센서가 빨개집니다.
- `web/` 파일은 이 Phase에서 고치지 않습니다(고쳐야 하면 결과 파일에 '보류'로 적습니다).

## 설치본 API 확인

- 버전: LangChain 1.3.15, LangGraph 1.2.11, deepagents 0.7.5. 공식 API는 설치본 소스(`.venv/Lib/site-packages/...`)와 `uv run --frozen --no-sync python -c ...`로 확인합니다. 모델 기억의 API 지식보다 설치본이 우선합니다.
- `AGENTS.md`의 LangChain 생태계 규칙을 따릅니다. 생태계가 이미 푼 문제(middleware 훅, 구조화 출력, 체크포인팅)를 다시 풀지 않습니다. 경계(privacy, 예산, 인가, 감사, RLS)는 Store OS 포트가 소유합니다.

## 항목 하나의 절차 (TDD)

1. **재확인.** 보고서의 `파일:줄`을 HEAD에서 다시 읽습니다. 다른 담당의 커밋으로 바뀌었을 수 있습니다. 검색은 `git grep -n -w <이름> -- ':!archive/reference'`, 경로 목록은 `git ls-files -z`를 씁니다. Git Bash는 `/`로 시작하는 `git grep` 패턴을 경로로 바꾸므로 `'[/]tick'`처럼 씁니다.
2. **RED.** 결함을 재현하는 시험을 먼저 쓰고 실행해 **실패를 확인**합니다. 실패 출력의 핵심 줄을 결과 파일에 적습니다. 처음부터 초록인 센서는 그렇다고 적고, 코드를 일부러 깨뜨려(변이) 시험이 빨개지는 것을 확인한 뒤 변이를 되돌립니다(`cmp` 또는 `git diff --quiet`로 확인).
3. **GREEN.** 최소 수정으로 시험을 통과시킵니다. Clean Architecture 의존 규칙을 지킵니다(domain은 외부 의존 0, application은 infrastructure를 import하지 않음). `test/harness/test_clean_arch_boundaries.py`가 강제합니다.
4. **확인.**
   - Python: `uv run --frozen --no-sync ruff check <바꾼 파일>`, `uv run --frozen --no-sync ruff format --check <바꾼 파일>`, `uv run --frozen --no-sync mypy`(전체), 바꾼 시험과 영향받는 시험 디렉터리의 `pytest`. 전역 `ruff`가 아니라 `uv run`을 씁니다. 커밋 전에 `uv run --frozen --no-sync ruff check src test scripts`를 한 번 실행해 줄 길이 같은 위반이 없는지 봅니다(Phase 3에서 바꾼 파일만 검사해 놓친 사례가 있습니다).
   - pytest는 항상 `PYTHONUTF8=1`을 붙입니다. 명령줄에 `-q`를 붙이지 않습니다(설정의 `-q`와 합쳐져 결과 줄이 사라집니다).
   - **PG 시험은 PG 담당(예산 묶음)만 실행합니다.** 다른 담당은 PG 환경 변수를 주지 않고 실행하며(PG 시험은 skip됨), 다시 돌려야 할 PG 시험 파일을 결과 파일의 'PG 재실행 필요' 목록에 적습니다. PG 담당은 자기 항목을 마친 뒤 다른 담당 결과 파일의 목록을 모아 실행합니다.
   - PG 담당의 환경 변수: `STOREOS_TEST_ADMIN_DSN=postgresql://postgres:postgres@127.0.0.1:55468/storeos_k05`, `STOREOS_TEST_APP_DSN=postgresql://app:app@127.0.0.1:55468/storeos_k05`, `STOREOS_TEST_SANDBOX_CONTROL_DSN=postgresql://sandbox_control:sandbox_control@127.0.0.1:55468/storeos_k05`. 컨테이너가 꺼져 있으면(`docker ps`) PG 시험이 모두 skip되므로 skip 수를 반드시 확인합니다. PG pytest 프로세스는 한 번에 하나만 실행합니다.
   - 전체 스위트(`pnpm run verify`, `pytest test` 전체)는 실행하지 않습니다. 대신 `test/harness`, `test/unit/agents`, `test/security`처럼 영향받는 디렉터리 단위로 실행합니다.
5. **실패 처리.** 실패가 이 항목의 수정 때문이면 고칩니다. 원인이 불분명하거나 항목 밖의 결함이면 시험을 skip, xfail, 기대값 완화로 숨기지 않습니다. 이 항목의 경로만 되돌리고, 증상과 로그 요약을 결과 파일에 적고, 다음 항목으로 넘어갑니다. 다른 담당의 커밋하지 않은 작업 때문에 실패하는 것으로 보이면(예: 메모리 인용 수), 원인을 결과 파일에 적고 자기 변경과 무관한지 `git diff`로 확인합니다.
6. **커밋.** 항목 하나에 커밋 하나를 기본으로 하고, RED 시험만 먼저 커밋해도 됩니다(`test(plan70): ...`). 메시지는 한국어이고, 첫 줄은 `fix(plan70): 4.x <무엇을 고쳤는지>`(문서만 바꾸면 `docs(plan70)`, 시험만 더하면 `test(plan70)`, 새 기능이면 `feat(plan70)`)입니다. 본문에는 결함, RED 시험과 실패 확인, 수정, 실제로 실행한 확인 명령과 결과 수만 적습니다. 실행하지 않은 시험 수는 적지 않습니다. 마지막 줄은 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`입니다.
7. 보안 시험(`@pytest.mark.security` 또는 `test/security/`)을 새로 더하는 것은 괜찮습니다(보안 게이트 기준선은 하한입니다). 이 Phase의 하위 에이전트, 매장 범위, 실행 확인, 등록부 시험에는 `@pytest.mark.security`를 붙입니다. 보안 시험을 지워야 하면 지우기 전에 결과 파일에 이유를 적고 커밋 본문에 지운 시험 이름을 모두 적습니다.
8. **Python 파일의 줄 끝.** `*.py`는 LF입니다. Windows에서 Python `Path.write_text`는 `\n`을 CRLF로 바꾸므로, 스크립트로 파일을 쓸 때는 bytes로 씁니다. Edit 도구는 안전합니다.

## 결과 파일

지정된 결과 파일에 항목마다 다음을 적습니다: 항목 번호, 커밋 해시(또는 '되돌림', '보류'), RED 시험과 실패 확인 출력, 수정한 `파일:줄`, 실행한 명령과 결과, PG 재실행 필요 목록, 계획서와 설계에 반영할 내용, 남은 문제. 한국어 '~합니다' 체로 쓰고 줄표(—)를 쓰지 않습니다. 결과 파일은 처음에 제목과 절 목록을 만들고, 항목을 마칠 때마다 갱신합니다.
