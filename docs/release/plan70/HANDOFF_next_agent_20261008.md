# PLAN_70 다음 에이전트 인계 (2026-10-08, Windows PC)

> **2026-10-09 전체 계획 진행:** 사용자는 Phase 8의 최종 검증까지 계속 진행하고 독립 작업은 병렬로 수행하도록 지시했습니다. Phase 5를 완료했으며 실제 실패·수리·PG·브라우저·전체 게이트 증거는 [Phase 5 기록](phase5-runs/p5-run-composition.md)에 있습니다. 현재 Phase 6을 별도 작업 트리 `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`, 브랜치 `codex/plan70-phase6`에서 구현·검토 중입니다. 현 실행 상태는 [Phase 6 실제 실행 기록](phase6-runs/p6-current-execution.md)을 따릅니다. 전용 로컬 DB에 188개 migration을 적용했고 실제 PG 실패를 수리 중입니다. 작업 트리의 Phase 6 기록이 최신 구현과 검증 결과를 소유합니다. 기억은 `agent_store`, 직원 연락의 한국 시간 22:00~08:00 발송 보류는 사용자 결정입니다. 다음 조각의 즉시 처리는 구현 기본값이며 사용자 확정 결정으로 기록하지 않습니다. 아래 본문은 2026-10-08의 인계 기록입니다.

이 문서는 [PLAN_70 자율형 매니저 에이전트 전환](../../plans/PLAN_70_autonomous_manager_agent.md) 작업을 이어받는 에이전트의 진입점입니다. 이 문서는 어디까지 끝났는지, 어디서 시작하는지, 어떤 방식으로 일했는지를 적습니다. 계획의 정본은 PLAN_70이고, 이 문서와 PLAN_70이 어긋나면 PLAN_70이 이깁니다.

**2026-10-08 인계 시점의 상태는 'Phase 4 완료, Phase 5 미착수'였습니다.** 당시 사용자의 'Phase 4까지만 하자' 지시로 멈췄으며, 2026-10-09의 재개·전체 계획 진행 지시가 그 중지 지시를 대체했습니다. 현재는 위 진행 기록을 따릅니다.

## 1. 작업 위치

| 항목 | 값 |
|---|---|
| 작업 폴더 | `C:\Users\aquap\Desktop\내 가게 매니저` |
| 브랜치 | `codex/plan70-agent-manager` |
| HEAD | 이 인계 문서를 담은 커밋입니다. `git log -1`로 확인합니다. 직전 커밋은 Phase 4 기록 `9f70586d`입니다 |
| main 대비 | 이 인계 커밋을 포함해 main(`9d0e9608`)보다 커밋 191개가 앞서 있습니다. 갈라진 뒤 main에 새 커밋은 없습니다. PLAN_70의 첫 커밋은 `79001c46`입니다 |
| 원격 | 이 브랜치는 upstream이 없고 push하지 않았습니다. push, PR, merge는 사용자 승인 대상입니다 |
| 작업 트리 | 이 계획의 변경은 모두 커밋했습니다. 추적하지 않는 `.ignore`, `docs/biz/미녀와야수짐_본사제안_20260913/`, `tmp/`는 이 작업이 만든 것이 아니므로 건드리지 않습니다 |
| 시험 DB | Docker 컨테이너 `storeos-plan68-db-20261003`, `127.0.0.1:55468`, DB `storeos_k05`입니다. `axgentic-lens-db-1`은 다른 프로젝트의 컨테이너이므로 건드리지 않습니다 |
| 실행 중인 프로세스 | 이 세션이 띄운 시험, 서버, 하위 에이전트는 모두 끝났습니다 |

## 2. 먼저 읽을 파일

다음 순서로 읽습니다.

1. `AGENTS.md`(자동 적재)와 [`docs/HARNESS_PROTOCOL.md`](../../HARNESS_PROTOCOL.md)
2. 이 문서
3. [PLAN_70](../../plans/PLAN_70_autonomous_manager_agent.md)의 0절(사용자 결정, 설계 결정, Muse 정렬 결정), 5절의 Phase 5, 8.6절과 8.8절(넘긴 항목)
4. [자율형 매니저 에이전트 설계](../../design/autonomous-manager-agent-design-20261007.md)와 [Muse 정렬 검토](../../design/autonomous-manager-muse-alignment-20261008.md)
5. [Phase 4 실행 기록](phase4-runs/README.md)과 [Phase 4 사전 조사](phase4-recon/README.md). Phase 5의 매니저 에이전트는 Phase 4가 고친 조립 경로 위에 올라가므로, 그 경로의 규칙을 먼저 압니다
6. LangChain, LangGraph, Deep Agents 코드를 만지기 전에 `docs/agents/langchain-ecosystem.md`, `web/`을 만지기 전에 `docs/agents/e2e-control.md`의 필요한 절

`docs/release/plan68/`의 옛 인계 문서(`HANDOFF_next_agent_20261005.md`, `HANDOFF_next_agent_20261007.md`)는 PLAN68의 단계 파이프라인과 Mac mini 환경을 기준으로 씁니다. PLAN_70이 mgr01 실행 구조를 대체했으므로, 그 문서의 다음 작업 목록을 그대로 실행하지 않습니다. 다만 그 문서들이 적은 결함이 PLAN_70에서 모두 처리되었는지는 이 인계에서 확인하지 않았습니다.

## 3. 어디까지 했는가

| Phase | 내용 | 상태 | 커밋 | 기록 |
|---|---|---|---|---|
| 1 | 기준선 고정과 계약 개정 | 완료 | `79001c46` 등 | PLAN_70 8.1절, 8.2절 |
| 2 | 쓸모없는 코드 제거(등급 1~4) | 완료 | 81개 | [phase2-manifests](phase2-manifests/README.md), [phase2-runs](phase2-runs/README.md), 8.3절, 8.4절 |
| 3 | 결함 의심 50건 처리 | 완료 | 54개 | [phase3-triage](phase3-triage/README.md), [phase3-runs](phase3-runs/README.md), 8.5절, 8.6절 |
| 4 | 에이전트 실행 경로의 틈 막기 | 완료 | 16개 | [phase4-recon](phase4-recon/README.md), [phase4-runs](phase4-runs/README.md), 8.7절, 8.8절 |
| 5 | 매니저 에이전트와 대화 경로 | 미착수 | | PLAN_70 5절 |
| 6 | 후속 확인과 원천 사건 | 미착수 | | PLAN_70 5절 |
| 7 | 반복 책임과 직원 연락 | 미착수 | | PLAN_70 5절 |
| 8 | 옛 파이프라인 제거와 최종 검증 | 미착수 | | PLAN_70 5절 |

Phase 4가 만든 것 중 Phase 5가 그대로 써야 하는 규칙은 다음과 같습니다.

- 모든 Deep Agents 조립은 `src/infrastructure/agents/deep_agent_assembly.py`의 `assemble_deep_agent` 한 곳을 지납니다. 이 함수는 general-purpose 하위 에이전트와 내장 `execute` 도구를 끄고, 조립 직후 그 결과를 검사합니다. 매니저 에이전트도 이 함수로 조립합니다.
- middleware 순서는 `TenantScopeMiddleware` → 실행 확인(`RunAuthorityMiddleware`) → 폭주 제동(`RunawayBrakeMiddleware`) → `ReviewGate`입니다(`src/infrastructure/agents/config/container.py`). Phase 5의 5.4는 실행 확인에 접수자 권한과 입력 보존 기한을 더합니다.
- 에이전트 그래프 경로는 매장 ID 없는 run을 거부합니다(`src/infrastructure/agents/context.py`의 `require_store_scope`). 지금 점주와 본사 관리자의 매니저 메시지 해석은 `store_id=None`으로 만들어지므로, 5.2의 매장 선택 결정을 먼저 구현해야 이 경로에 올릴 수 있습니다.
- 한도는 3가지입니다. tick 하나의 조각은 모델 호출 4회입니다(`tick_driver.py`의 `AGENT_PIECE_MODEL_CALLS`). run 전체 상한은 400회입니다(`apps.py`의 `DEFAULT_MAX_MODEL_CALLS`). 폭주 제동은 정책 값(같은 호출 30번, 진전 없는 차례 20번)을 씁니다. 하위 에이전트 1회 작업의 상한은 20회입니다(`apps.py`의 `SUBAGENT_MAX_MODEL_CALLS`).
- 도구를 새로 만들면 외부 효과 종류(없음, 게시, 발송, 지출)를 `ToolSpec.external_effect`에 적어야 합니다(`src/domain/interfaces/ports/tool_execution.py`). 분류 기준은 받는 사람입니다. 센서 `test/harness/test_external_effect_registry.py`가 빠진 도구를 잡습니다.
- 하위 에이전트 spec은 `subagent_authority.py`의 `seal_subagent`를 거쳐야 조립됩니다. 하위 에이전트는 읽기 도구만 받습니다.
- `src`에서 모델을 만들 때는 모델 게이트웨이를 거칩니다. `init_chat_model` 직접 호출 등은 `test/harness/test_no_gateway_bypass.py`가 막습니다.

## 4. 어디서부터 시작하는가

사용자가 Phase 5를 지시하면 다음 순서로 진행합니다.

### 4.1 하위 에이전트 호출의 예산 원장 합산 확인(가장 먼저)

Phase 4에서 확인하지 못한 항목입니다(PLAN_70 8.8절). 하위 에이전트 안의 모델 호출이 durable 예산 원장(`model_budget_reservations`)에서 부모와 같은 run으로 합산되는지 PG 시험으로 확인합니다. 하위 에이전트는 부모와 같은 `GatewayBoundModel` 클래스를 쓰지만, 같은 게이트웨이와 run 문맥으로 예약되는지는 재지 않았습니다. 합산되지 않으면 run 전체 비용 상한이 하위 에이전트 호출을 막지 못하는 결함이므로, 5.14(조사 전용 하위 에이전트 도입)보다 먼저 확인합니다.

시험을 쓸 때는 `test/integration/test_tick_gateway_budget_pg.py`의 모양을 따를 수 있습니다. 이 확인을 맡았던 담당의 기록은 [phase4-runs/p4-run-subcap.md](phase4-runs/p4-run-subcap.md) 2절이며, 시작 전에 사용자가 중지했습니다.

### 4.2 사용자 결정 받기

- PLAN_70 0.3절 결정 6(soft memory 저장소)을 Phase 5 착수 전에 정해야 합니다. 매장 기억(5.12)이 이 결정을 씁니다. 선택지는 soft memory 표를 다시 쓰는 것과 `agent_store`를 쓰는 것입니다.
- 대화 run의 응답 속도를 정해야 합니다. 조각이 모델 호출 4회이므로 대화 run도 tick마다 4회씩만 처리합니다. 대화 run은 조각을 마친 직후 이어 가는 방식이 필요한지 5.9에서 정합니다.
- 다매장 대화의 매장 결정은 이미 내려졌습니다(PLAN_70 4.0절, 5.2절). 대화 매장이 1개면 그 매장, 여러 개면 웹에서 점주가 고른 매장을 쓰고, 고르지 않았으면 매장을 되묻는 답변만 하고 도구는 부르지 않습니다.

### 4.3 Phase 5 진행 방식

Phase 3과 Phase 4는 다음 순서로 진행했고, Phase 5도 같은 순서를 권합니다.

1. 읽기 전용 사전 조사: 질문 하나에 조사 담당 하나를 둡니다. 예시 지침은 [phase4-recon/p4-recon-brief.md](phase4-recon/p4-recon-brief.md)입니다.
2. 결정 표: 조사 결과로 정한 내용을 PLAN_70의 해당 Phase 앞에 '5.0 사전 조사와 결정' 절로 적고, 사용자 결정이 필요한 항목은 권고안과 함께 묻습니다.
3. 실행 담당: 공용 파일이 겹치지 않게 묶음을 나누고 공통 지침을 줍니다. 예시 지침은 [phase4-runs/p4-impl-brief.md](phase4-runs/p4-impl-brief.md)입니다.
4. 게이트: 6절의 명령을 실행합니다. Phase 5는 계약을 바꾸는 Phase이므로 PLAN_70 품질 게이트대로 `verify:full`을 1회 실행합니다.
5. 기록: 담당별 결과를 `docs/release/plan70/phase5-runs/`로 옮기고, PLAN_70 Notes에 결과와 넘긴 항목을 적고, PLAN_00의 PLAN_70 행을 고칩니다.

## 5. 작업 방식

- 이 세션에서 사용자는 하위 에이전트를 모두 `model: "sonnet"`으로 실행하게 했습니다.
- 하위 에이전트는 마지막 텍스트 블록만 반환합니다. 따라서 프롬프트 맨 앞에 '다른 작업보다 먼저 Write로 결과 파일을 만들고, 절을 마칠 때마다 갱신하고, 최종 응답은 `saved: <경로>` 한 줄로 한다'는 지시를 둡니다. 결과가 빠지면 다시 요청하지 않고 `C:\Users\aquap\.claude\tools\read_subagent_report.py --best`로 트랜스크립트에서 회수합니다.
- 여러 담당이 같은 작업 트리를 씁니다. 따라서 커밋은 경로를 지정해서 합니다(`git add <경로>` 다음 `git commit -F <메시지 파일> -- <경로>`). `git add -A`, `git stash`, 넓은 범위의 restore, `git checkout HEAD`를 쓰지 않습니다.
- 공용 파일(`runtime.py`, `apps.py`, `container.py` 등)은 세션 임시 폴더의 잠금 디렉터리로 한 번에 한 담당만 고치게 했습니다.
- 커밋 메시지에는 실제로 실행한 숫자만 적습니다. 꼬리말은 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`입니다.
- 한국어 문서는 '~입니다/~합니다'로 쓰고, 줄표(—)를 쓰지 않으며, 숫자는 아라비아 숫자로 씁니다.

## 6. 게이트와 시험 명령

PG 없이 전체 검사를 실행합니다. 2026-10-08 측정에서 이 PC의 Python 센서는 12분 21초, 전체는 약 17분 걸렸습니다.

```bash
env -u STOREOS_TEST_ADMIN_DSN -u STOREOS_TEST_APP_DSN -u STOREOS_TEST_SANDBOX_CONTROL_DSN PYTHONUTF8=1 pnpm run verify
```

PG 시험은 바꾼 영역의 파일만 골라 실행합니다. PG pytest 프로세스는 한 번에 하나만 실행하고, 결과의 skip 수를 확인합니다. 컨테이너가 꺼져 있으면 PG 시험이 모두 건너뜀으로 끝납니다.

```bash
STOREOS_TEST_ADMIN_DSN=postgresql://postgres:postgres@127.0.0.1:55468/storeos_k05 STOREOS_TEST_APP_DSN=postgresql://app:app@127.0.0.1:55468/storeos_k05 STOREOS_TEST_SANDBOX_CONTROL_DSN=postgresql://sandbox_control:sandbox_control@127.0.0.1:55468/storeos_k05 PYTHONUTF8=1 uv run --frozen --no-sync pytest -rs <시험 파일들>
```

위 접속 문자열은 이 PC의 시험용 컨테이너 값이며, `test/conftest.py`의 로컬 전용 역할과 같습니다. 문서를 고친 뒤에는 하네스 센서를 실행합니다.

```bash
PYTHONUTF8=1 uv run --frozen --no-sync pytest test/harness
```

`web/`의 문구를 바꾸면 `web/`에서 `node scripts/build-font-subsets.mjs`로 폰트 서브셋을 다시 만듭니다. 화면을 바꾸면 Playwright mock 전체(`--project=setup --project=chromium`)를 실행합니다.

## 7. 알려진 함정

- `pyproject.toml`의 `addopts`에 이미 `-q`가 있습니다. 따라서 `-q`를 더 붙이면 요약 줄이 사라집니다.
- 시험 스위트가 도는 동안 소스나 문서를 고치지 않습니다. 문서 센서와 시험이 고친 파일을 읽어 결과가 섞입니다.
- 줄 끝이 CRLF인 문서가 있습니다(`AGENTS.md`, `docs/plans/PLAN_00_index.md`, `docs/operations/REMAINING_WORK_20260906.md`, `docs/design/autonomous-manager-agent-design-20261007.md`, `docs/agents/execution-status.md`). 이 파일들은 바이트 단위로 `\r\n`을 지켜 고칩니다. PLAN_70과 `.py` 파일은 LF입니다.
- 결과 기록을 레포로 옮길 때 `[[슬러그]]` 모양의 메모리 인용에서 대괄호를 뺍니다. 그대로 두면 `test/harness/test_memory_citations_resolve.py`가 인용으로 세어 `docs/agents/memory-index.md`의 수와 어긋납니다.
- 긴 Python 코드를 heredoc으로 넘기면 셸이 깨질 수 있습니다. 스크립트를 임시 폴더에 파일로 쓰고 실행합니다.
- 한글 경로 때문에 `git ls-files`는 프로그램에서 읽을 때 반드시 `-z`를 씁니다. LangChain 어휘를 검색할 때는 `archive/reference/`를 제외합니다.
- PG 표시가 없는 `test/integration` 파일은 PG 대상 실행 목록에서 빠지기 쉽습니다. Phase 4에서 `test_tick_selects_the_work_engine.py`가 이렇게 빠졌다가 PG 없는 `pytest test`에서 드러났습니다.
- 부하에 따라 실패하는 시험이 3개 있습니다. 실패하면 단독으로 다시 실행해 확인합니다.
  - `web/components/StaffSchedule.acknowledgement.test.tsx`의 첫 시험: 전체 vitest 실행에서 기본 대기 1초를 넘깁니다.
  - `test/integration/test_manager_message_recovery_pg.py`의 worker 강제 종료 시험: 종료 지점에 닿기 전에 tick을 마치고 종료 코드 3을 냅니다.
  - Playwright의 dev 서버 첫 컴파일 시간 초과: `--last-failed --workers=2`로 다시 실행합니다.

## 8. 승인 없이 하지 않는 일

- push, PR, merge, 배포
- hosted DB에 migration 적용, hosted DB의 DROP 적용
- 외부 발송, voice egress, 유료 서비스 사용
- `.env`, 인증 설정, 운영 설정의 변경이나 값 출력. 시크릿은 환경 변수로만 다룹니다
- 브라우저 시험 DB `storeos_dev_plan68_e2e`의 reset이나 reseed
- 등급 4 API 제거(묶음마다 사용자 재확인)
- 사용자의 이메일 주소를 외부 서비스에 보내는 일

## 9. 사람이 할 일과 사용자 결정 대기

사람이 할 일과 사용자 결정 대기 항목의 전체 목록은 PLAN_70 8.6절과 8.8절에 있습니다. 주요 항목은 다음과 같습니다.

- GitHub production 변수 등록(D-38, D-40, D-37)과 소스 감시 Job 만들기(D-21)
- hosted DB에 migration 0177, 0178을 적용하기 전에 행 수 확인
- hosted DB의 옛 run 정책 스냅샷에 폭주 제동 값 0이 있는지 확인(Phase 4)
- `pnpm run e2e:live` 1회 실행(D-56)

모델 API 키(`DEEPSEEK_API_KEY`, `OPENAI_API_KEY`)는 이번 작업으로 새로 필요해진 것이 아닙니다. 운영 배포 워크플로(`.github/workflows/backend-deploy.yml`)가 원래부터 이 키를 포함한 시크릿 19개의 연결을 요구합니다. Phase 4는 운영에서 키가 없을 때 worker가 기동 단계에서 바로 실패하게 바꿨을 뿐입니다. 키는 운영 배포를 준비할 때 `scripts/ops/put_secrets.py`로 GCP Secret Manager에 넣습니다.

## 10. 폴더 지도

`docs/release/plan70/`의 내용은 다음과 같습니다.

| 경로 | 내용 |
|---|---|
| `dead-code-inventory-20261007.md` | 쓸모없는 코드 목록(Phase 2, 3의 입력) |
| `evidence/` | 목록을 만들 때의 조사 보고 |
| `phase2-manifests/`, `phase2-runs/` | Phase 2 삭제 명세와 실행 기록 |
| `phase3-triage/`, `phase3-runs/` | Phase 3 분류 확정과 실행 기록 |
| `phase4-recon/`, `phase4-runs/` | Phase 4 사전 조사와 실행 기록 |
| `HANDOFF_next_agent_20261008.md` | 이 문서 |
