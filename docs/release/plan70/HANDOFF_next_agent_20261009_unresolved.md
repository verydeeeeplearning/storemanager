# PLAN_70 미결 작업 인계 (2026-10-09)

**상태: 사용자 요청으로 구현을 중지했습니다. Phase 6은 미결이며 Phase 7~8은 미착수입니다.**

사용자는 2026-10-09 22시대에 장시간 진행한 작업을 미결로 남기고 다른 Agent가 이어받을 수 있도록 메모를 요청했습니다. 이 지시가 앞선 “Phase 8까지 계속 진행” 지시를 대체합니다. 현재 Agent와 하위 Agent의 작업은 모두 중지·동결했습니다. 사용자가 다음 Agent에게 재개를 지시하면 아래 위치와 실제 로그에서 시작합니다.

## 1. 반드시 알아야 할 작업 위치

| 항목 | 현재 상태 |
|---|---|
| 사용자 기본 폴더 | `C:/Users/aquap/Desktop/내 가게 매니저` |
| 기본 폴더 브랜치·기록 직전 HEAD | `codex/plan70-agent-manager`, `93a11a3f02787a6bcdfae41d42e80978c9e041e9` |
| **Phase 6 실제 구현 폴더** | **`C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`** |
| 실제 구현 브랜치·HEAD | `codex/plan70-phase6`, `e036b9b1575cd2786ac126712387906d92522945` |
| Phase 6 코드·시험·보고서 | 위 작업 트리에 **미커밋 상태로 보존**했습니다. 수정 파일뿐 아니라 많은 새 파일도 아직 추적되지 않았습니다 |
| 작업 트리 첨부 | 현재 채팅에 관리 작업 트리로 첨부되어 있습니다. 삭제하거나 archive하지 않았습니다 |

**기본 폴더의 코드만 읽으면 최신 Phase 6 구현을 놓칩니다.** 다음 Agent는 먼저 실제 구현 폴더에서 `git status`와 현재 파일을 확인합니다. 미커밋 파일을 정리·삭제하거나 옛 코드로 되돌리지 않습니다. 이번 인계에서는 구현을 완료 커밋으로 만들거나 기본 폴더에 통합하지 않았습니다.

기본 폴더의 `.ignore`, `docs/biz/미녀와야수짐_본사제안_20260913/`, 작업용 `tmp/`는 이번 구현 완료 범위와 섞지 않습니다. 작업 트리의 `.venv`·Node 의존 폴더는 기존 기본 폴더의 의존성을 사용하는 junction이므로 임의 삭제하지 않습니다.

## 2. 완료·미결을 구분한 현재 상태

| 범위 | 판정 |
|---|---|
| Phase 1~4 | 기존 완료 기록을 유지합니다. PLAN_70의 각 Phase와 실행 기록을 따릅니다 |
| Phase 5 | 완료. `95c6fd34`에 실제 PG·브라우저·전체 게이트와 복구 시험 수리 증거를 기록했습니다 |
| Phase 6 | **미결. 상당한 구현과 집중 검증은 있지만 전체 PG·브라우저·전체 게이트·완료 감사가 끝나지 않았습니다** |
| Phase 7 | 구현 미착수. 사전 매핑·설계 메모와 야간 보류의 순수 계산 helper만 있습니다 |
| Phase 8 | 구현 미착수. API·DB·질문 패널 제거 사전검토만 있습니다. 실제 DROP·API 제거는 하지 않았습니다 |

Phase 6에서 구현한 것은 예약 확인·지원 원천 입력, 도구의 예약/결과/완료/질문/인계, 현재 권한과 실행 중지, 완료 확인 기록과 원천 깨우기, 활동 화면, 비공개 질문·결과, 마감 사건, 기한 지난 비공개 자료 정리, 반복 행동의 세 번째 선택 인계입니다. **이 목록은 전체 완료 선언이 아닙니다.** 실제 코드와 각 요구사항의 시험 범위를 다시 감사해야 합니다.

## 3. 가장 최신 실제 검증 결과

모든 아래 Phase 6 로그는 **실제 구현 폴더의 `tmp/`**에 있습니다. 종료 요약과 후보가 있는 실행만 통과 증거로 사용합니다.

| 실행·로그 | 실제 결과·해석 |
|---|---|
| 첫 Phase 6 PG 묶음 — 기본 폴더 `tmp/plan70-p6-pg-cohort-20261009.log` | 21 failed·27 passed·41 errors, 225.35초. 생성자·권한 문맥·fixture를 수리했습니다 |
| 수리 후 92건 실행 | 94%에서 handle/process가 사라지고 종료 요약이 없습니다. 전체 통과로 세지 않습니다 |
| `plan70-p6-0189-focus-20261009.log` | 3 failed·23 passed, 164.22초. 같은 시각 표현 비교와 변조 rollback 10건은 통과했고 이후 질문·복구를 수리했습니다 |
| `plan70-p6-question-recovery-focus-20261009.log` | 3 failed·6 passed, 58.98초. 질문 조회는 통과했고 head 변경 fixture와 실제 재시도 대기 기대를 수리했습니다 |
| `plan70-p6-choice-focus-20261009.log`, session 43757 | 31 errors, 11.83초. 0190 SQL 문법의 setup 실패라 기능 실행은 0건입니다. 실제 DB 조회로 전체 rollback·미적용을 확인한 뒤 수리했습니다 |
| `plan70-p6-choice-focus2-20261009.log`, session 53303 | **5 failed·26 passed, 226.39초.** 0190을 성공 적용했습니다. 기존 질문/head/역할/기한과 hard-exit 복구는 통과했습니다. 남은 5건을 아래 실행 전에 수리했습니다 |
| **`plan70-p6-choice-focus3-20261009.log`, session 71911** | **5 passed, 71.62초, exit 0. 최신 집중 수리의 실제 통과 결과입니다** |

마지막 5건은 strict terminal 응답 재생, 짧은 private TTL 뒤 선택 이력 유지, 실제 parent 그래프의 세 번째 handler 0과 원자 인계·외부 취소 CAS, full `build_manager_agent`의 grant/margin parent·research child 대조입니다. 실제 parent 선택 3개와 child 선택 0개, 원래 조회 handler 5회와 provider 8회, 원자 인계·자기 stop·active 약속 0개·PG checkpoint 종료를 검사했습니다. 모델 응답만 고정했고 접수·원천·인계·영수증은 실제 DB를 사용했습니다.

**서로 다른 후보의 26건과 5건을 합산해 “31건 모두 통과”로 표시하지 않습니다.** 현재 후보의 전체 Phase 6 PG 묶음은 아직 실행하지 않았습니다.

다음 두 담당 보고서는 사용자 중지 전에 마지막 5건 통과를 아직 추가하지 못했습니다. 이전 실패 기록을 현재 미수리 실패로 오인하지 말고 위 최신 로그를 읽습니다.

- `docs/release/plan70/phase6-runs/p6-run-repeated-actions.md`
- `docs/release/plan70/phase6-runs/p6-run-action-choice-graph-authoring.md`

기본 폴더의 [반복 행동 감사 기록](phase6-runs/p6-audit-repeated-action-20261009.md)은 최신 5건의 통과와 남은 게이트를 구분해 기록했습니다. 실제 구현 폴더의 `p6-current-execution.md`, `p6-run-integration-20261009.md`, `p6-run-native-browser-authoring.md`와 각 기능 보고서도 함께 읽습니다. 작성·수집·단위 통과를 실제 PG·브라우저 통과로 바꾸어 읽지 않습니다.

## 4. 수리한 원인과 다음 Agent가 반복하지 않을 함정

- Case 결과 JSON의 날짜 표현이 같은 순간을 다르게 표기해 원자 commit 검사가 실패했습니다. 0189가 timestamp를 정확한 시각으로 비교합니다. 다른 필드·권한·lease·사건·TTL 조건은 유지했습니다.
- 실제 `PROVIDE_FACTS` 값과 질문/활동 SQL의 소문자 `provide_facts`가 달랐습니다. 정본 enum 값을 소비하도록 수리했습니다. Case RLS에 metadata binding이 필요하다는 초기 가설은 실제 코드와 맞지 않아 채택하지 않았습니다.
- `ScriptedChatModel`이 constructor 입력 list를 복사합니다. 로컬 list가 아니라 실제 `model.calls`를 검사해야 합니다.
- 만료된 lease는 실제 outer retry의 30초 대기를 거칩니다. 즉시 재claim을 기대하지 않습니다. 마지막 통과 시험은 원래 input의 자연 만료 뒤 새 claim으로 terminal 결과를 복구하면서 provider·도구를 다시 호출하지 않는 경계를 확인했습니다.
- `NEEDS_TAKEOVER`에서 불가능한 stop 전이를 시험하지 않습니다. 실제 허용된 head 변화와 정본 상태 전이를 사용합니다.
- SQL `CASE`를 PL/pgSQL `IF` 조건에 넣은 세 곳은 괄호가 필요했습니다. 0190은 실패한 초안의 전체 rollback을 확인한 뒤 수리하여 성공 적용했습니다.
- 중지 직후 유효한 실행권이 있는 run은 `RUNNING`과 stop/version 표시를 유지할 수 있습니다. 이후 정본 `consume_stop_request`가 `CANCELLING`→`CANCELLED`를 한 번 소비합니다.
- full composition의 시스템·skill·프로필·도구 schema를 포함한 실제 입력 추정량은 기존 시험 입력 cap 20,000을 넘었습니다. 새 시험 파일의 **할당 전** frozen caps를 기존 full composition 시험과 같은 범위로 설정하고 추정 입력·frozen budget·DB 예약/정산을 대조했습니다. 운영 예산 검사를 완화하지 않았습니다.
- SDK는 모델의 숨은 `runtime` 인자를 실제 runtime으로 덮습니다. 부모 read choice는 saved AI tool-call의 원래 args와 주입 후 visible args를 대조해 잘못된 인자를 choice 0·source 0으로 거절합니다.
- parent와 child에 같은 `BaseTool` 객체를 넘기면 closure callback도 공유됩니다. callback 있는 parent 도구와 callback 없는 research 도구를 별도로 구성했습니다.
- 같은 행동을 세 번째 선택하는 규칙은 일반 30/20 폭주 제동과 다릅니다. 서버 고정 서명·Case 단위 실제 선택 witness가 조각·새 wakeup·재생을 넘겨 유지하며, 원문 없는 counter metadata의 기한은 운영 원천의 기한입니다. private note/result의 짧은 TTL과 섞지 않습니다.

## 5. DB와 실행 환경

**2026-10-09 중지 확인:** pytest·API·매니저 demo·브라우저 실행 프로세스가 없고, 3000/3120/8120 listener도 없습니다. 기존 로컬 PG의 55468은 유지했습니다. 시험 session 71911도 정상 종료했습니다. 중지 후 새 전체 묶음이나 Phase 7을 시작하지 않았습니다.

| 용도 | DB |
|---|---|
| Phase 6 단독 PG 시험 | `127.0.0.1:55468/storeos_plan70_phase6_k05` |
| 새 매니저 브라우저 | `127.0.0.1:55468/storeos_dev_plan70_e2e` |
| **보호된 옛 브라우저 DB** | **`storeos_dev_plan68_e2e`는 reset·reseed하지 않습니다** |

hosted DB·외부 발송·push·PR·배포는 실행하지 않았습니다. 로컬 PG는 한 프로세스만 사용하고, PG/브라우저/전체 게이트 중에는 해당 작업 트리의 소스·시험·문서를 수정하지 않습니다. `.env` 파일을 새로 바꾸지 말고 명령에 명시한 loopback DSN을 사용합니다.

**0186~0190은 성공 적용한 파일이므로 수정하지 않습니다.** 이후 SQL 수리는 새 forward migration으로 합니다.

| 파일 번호 | 적용 파일 SHA256 |
|---|---|
| 0186 | `8D5E580DBF3937D425DCC49F0443BA62FE4CA033213B1D45421ED975D04BB1AE` |
| 0187 | `FE853CAF486C4849620000BA8FCE096CD895F90DE9BDFC8FEDE913B86D9183BB` |
| 0188 | `F5E7B6C8911D39C0FA7A595E1B3B98C2DAFEEE4A369ECE047C13D8403F40DC7A` |
| 0189 | `FE1F675CB89A40D2075ADB6D7FFED775F9E58283B94B840A090EF545A3F2D0E8` |
| 0190 | `92B4559EA1662BE55F72440F4CA002E8481EEA7FE76F1D520BBCB11AA8DE052E` |

## 6. 재개 후 첫 검증과 남은 순서

실제 구현 폴더에서 현재 파일과 미커밋 변경을 확인한 뒤 다음 전체 영향 PG 묶음부터 시작합니다. 통합 담당자가 인계한 명령이며 **아직 전체 실행 결과는 없습니다.** 같은 후보의 수집 목록과 결과를 새 로그로 남깁니다. pytest에 `-q`를 추가하거나 파이프로 종료코드를 가리지 않습니다.

```powershell
$env:PYTHONUTF8 = '1'
$env:STOREOS_REQUIRE_PG = '1'
$env:STOREOS_TEST_ADMIN_DSN = 'postgresql://postgres:postgres@127.0.0.1:55468/storeos_plan70_phase6_k05'
$env:STOREOS_TEST_APP_DSN = 'postgresql://app:app@127.0.0.1:55468/storeos_plan70_phase6_k05'
$env:STOREOS_TEST_SANDBOX_CONTROL_DSN = 'postgresql://sandbox_control:sandbox_control@127.0.0.1:55468/storeos_plan70_phase6_k05'
$plan70PgFiles = @(
  'test/integration/test_manager_agent_followups_pg.py'
  'test/integration/test_manager_agent_operational_inputs_pg.py'
  'test/integration/test_manager_agent_check_recovery_pg.py'
  'test/integration/test_manager_agent_attestations_pg.py'
  'test/integration/test_manager_confirmation_wakeup_pg.py'
  'test/integration/test_manager_agent_operational_recovery_pg.py'
  'test/integration/test_manager_agent_operational_output_lock_pg.py'
  'test/integration/test_manager_agent_deadline_service_pg.py'
  'test/integration/test_manager_activity_pg.py'
  'test/integration/test_manager_operational_results_pg.py'
  'test/integration/test_manager_private_retention_pg.py'
  'test/integration/test_manager_agent_composition_pg.py'
  'test/integration/test_manager_agent_case_tool_commit_pg.py'
  'test/integration/test_manager_agent_pending_questions_pg.py'
  'test/integration/test_manager_agent_action_choices_pg.py'
  'test/integration/test_manager_agent_repeated_action_graph_pg.py'
  'test/integration/test_manager_agent_action_choice_graph_pg.py'
  'test/integration/test_db_isolation_covers_every_table.py'
  'test/integration/test_manager_read_tools_pg.py'
)
uv run --frozen --no-sync pytest @plan70PgFiles --tb=short
```

그다음 남은 순서는 다음과 같습니다.

1. 실패가 있으면 실제 trace/로그로 원인을 확인하고 필요한 범위만 수리합니다. 기대값 완화·skip·가짜 승인/Case/원천으로 가리지 않습니다.
2. 새 브라우저 DB에 forward migration과 기존 bootstrap을 적용합니다. 보호된 옛 DB는 그대로 둡니다. `p6-run-native-browser-authoring.md`의 명령으로 `agent-work-controls`, `agent-margin-reobserve`, `agent-activity`, `agent-completion-confirmation`, `agent-owner-question`, `agent-operational-result`를 실행합니다. 현재 후보는 seed 1개와 고객 흐름 11개를 **수집만** 완료했습니다.
3. 브라우저 실행 종료 뒤 `pnpm run verify:full`을 현재 후보에서 1회 실행합니다. 이 명령에는 실제 PG DSN을 주지 않고, PG 환경은 loopback 닫힌 포트로 명시해 긴 PG 전체 실행이 섞이지 않게 합니다.
4. PLAN_70 6.1~6.9와 품질 게이트를 요구사항별로 감사합니다. 전부 증명된 뒤에만 Phase 6을 완료 표시하고 관련 변경을 범위별로 커밋·기본 폴더에 통합합니다.
5. Phase 7의 7.1~7.10을 구현·검증합니다. 그다음 Phase 8을 수행합니다. 현재 중지 상태에서 자동으로 이 순서를 실행하지 않습니다.

## 7. 다음 단계의 결정과 사전 자료

- 매장 기억은 사용자 선택대로 **`agent_store`**입니다.
- 직원 연락은 사용자 선택대로 한국 시간 **22:00~08:00 발송 보류**입니다. 실제 claim·발송에 연결하는 것은 Phase 7 미결입니다.
- 다음 조각을 즉시 처리하는 방식과 아침 점검의 구체 시각 등은 구현 기본값/설계 판단입니다. 사용자 확정 결정으로 적지 않습니다.
- 기본 폴더의 `a260d377`은 야간 보류의 순수 계산 helper와 회귀 증거입니다. 실제 발송 연결의 완료 증거가 아닙니다.
- 실제 작업 트리의 `phase7-runs/p7-readonly-mapping-20261009.md`, `p7-native-round-boundaries.md`는 접수·회차·인계·연락의 기존 결속을 정리한 사전 자료입니다.
- Phase 8 API 제거 후보는 실제 작업 트리의 `phase8-manifests/manager-api-removal-review.md`입니다. 기본 폴더의 [DB 의존 사전검토](phase8-manifests/p8-db-dependency-review-20261009.md), [질문 패널 흡수 사전검토](phase8-manifests/p8-query-absorption-review-20261009.md)도 읽습니다. 과거 19개 제거표만으로 옛 claim·회차·결정 표를 지우면 현재 native 경로와 공용 Case/승인/연락이 깨질 수 있습니다.
- 등급 4 매니저 API 10개 제거는 PLAN_70 0.2의 기존 사용자 결정대로 **실제 제거 범위를 검토 자료로 만든 뒤 묶음 직전에 재확인**해야 합니다. 이번에 제거 승인을 새로 요청하거나 API를 삭제하지 않았습니다.

현재 미결은 “마지막 실패 5건을 아직 못 고침”이 아니라, **최신 수정 후보에서 전체 Phase 6의 동작을 아직 끝까지 검증·감사하지 못한 상태**입니다. 발견하지 못한 결함이 없다고 보장하지 않습니다. 다음 Agent는 위 실제 전체 묶음부터 검증하고, Phase 7~8까지의 원래 범위를 유지합니다.
