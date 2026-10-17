# Claude 구현 인계 시점의 실제 기준선

작성일: 2026-10-10. 이번 문서 작성에서 기존 로그와 파일을 다시 확인했습니다. 아래는 **이미 수행된 실행의 기록**이며, 이번 문서 정리를 위해 제품 시험을 새로 실행한 결과가 아닙니다.

## 1. 코드 위치와 후보

| 구분 | 위치·상태 |
|---|---|
| M | `C:/Users/aquap/Desktop/내 가게 매니저`. 설계·계획 전달본 |
| W | `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`. P6 실제 구현과 실행 대장의 정본 |
| F | `C:/Users/aquap/.codex/worktrees/plan71-adlc-foundation/내 가게 매니저`. C02/C06의 독립 평가 계약·접수 시나리오 부분 구현. W 미통합 |
| W 후보 | `p71-p6-fix2-20261010`, HEAD `e036b9b1575cd2786ac126712387906d92522945` + 미커밋 파일 |
| W 실행 소스 digest | `sha256:8bf8be2787f55428ceb2882414ec47d5597f78a8a8ce81688b70af2f4b351947` |
| W 변경 파일 manifest digest | `8d3abea97034ed2bad5c63c96b5a1d4dc1c20a346db24c9269a1097d56ce4be0` |

후보의 파일 목록은 [fix2 manifest](p71-p6-fix2-20261010-manifest.json)에 있습니다. 문서 갱신과 실행 소스 변경을 구별합니다. Claude는 착수 시 실제 파일 hash를 대조하고, 변경된 파일이 있으면 새 후보를 기록합니다.

C00 백업은 M의 `tmp/plan71-intake-20261009T161131Z`에 있습니다. M의 변경 16개, W의 변경 195개에 대해 추적 diff와 필요한 미추적 파일의 바이트 사본·hash를 보존한 기록입니다. 이후 변경까지 그 백업에 들어 있다고 가정하지 않습니다.

## 2. P6에서 수리한 것과 남은 것

사람 확인 원천의 UUID와 문자열 비교, 원천 검증을 수행하는 권한 문맥, wakeup DB 허용 조건을 수리했습니다. migration `0191_plan71_confirmation_wakeup_source.sql`은 성공 적용됐습니다. SHA256은 `9780ABDC9513D28C14B34E2FEF78B308E4828C00DEE9F96B930E3962D1E8B386`이며, **0186~0191은 수정하지 않고 후속 SQL 변경은 새 migration으로 작성합니다.** 상세는 [확인 원천 수리 기록](c01-confirmation-repair-20261010.md)을 읽습니다.

W의 `tmp/`에 있는 실제 로그를 다시 확인했습니다.

| 로그 | 결과 | 증명 범위 |
|---|---|---|
| `plan71-c01-pg-baseline-20261010.log` | 6 failed, 127 passed, 739.09초, exit 1 | 수리 전 기준선 |
| `plan71-confirmation-deadline-focus3.log` | 15 passed, 47.98초, exit 0 | 확인 원천·마감 fixture의 집중 수리 |
| `plan71-c01-pg-fix1-20261010.log` | 1 failed, 132 passed, 691.19초, exit 1 | fix1의 전체 19개 PG 파일. 전체 통과 아님 |
| `plan71-deadline-result-owner-fix-20261010.log` | 2 passed, 5.19초, exit 0 | 마지막 실패의 owner 선택 fixture를 두 순서로 고정한 집중 검증 |
| `plan71-c01-native-browser4-20261010.log` | 8 failed, 4 passed, 4.9분, exit 1 | seed 1개와 고객 흐름 11개. 4 passed에는 seed 포함 |

마감 결과의 마지막 PG 실패는 두 owner의 무작위 UUID 정렬과 시험이 읽는 actor가 어긋난 문제였습니다. 실제 선택된 owner로 조회하고 다른 owner는 읽지 못하는지 검사하도록 시험을 수리했습니다. 권한 검사를 완화하지 않았습니다. fix2에서 전체 19개 PG 파일을 다시 실행하지 않았으며, 두 owner 사례를 포함하면 예상 수집 수는 134개입니다. 실제 수집 수와 종료 요약을 새 실행에서 확인해야 합니다. 서로 다른 후보의 통과 건수를 합산하지 않습니다.

### 브라우저 실패 8건의 후속 작업

| 실패 묶음 | 관측 근거·현재 판단 | Claude가 구현·검증할 것 |
|---|---|---|
| 활동 1건 | 전역 `getByRole('alert')`가 Next 경로 알림까지 잡습니다. 진단 화면에는 실제 업무와 종료 실행이 있습니다 | 활동 화면의 실제 오류 표면을 좁혀 검사합니다. 오류 부재 검사를 삭제하지 말고 Case/run·비공개 정보 검사도 유지합니다 |
| 완료 확인·마진 재관찰 2건·결과 조회: 총 4건 | `margin_reobserve.py`의 READ ONLY에서 실제 원천 조회가 권한 확인용 `SELECT FOR SHARE`를 수행해 실패합니다 | 제품의 권한 잠금을 유지하고 native oracle의 rollback 트랜잭션을 수리합니다. 원천 조회가 app 역할의 RLS를 따르고 성공·실패 모두 영속 쓰기가 없는지 증명합니다 |
| 점주 질문 1건 | 검토 응답에 예정 확인의 `due_at`이 없습니다 | 입력 marker→demo gateway→구조화 draft→접수 계약을 trace로 대조합니다. 원인은 아직 확정하지 않았습니다 |
| native 중지·직접 인수: 총 2건 | 하나는 `invalid_intent_request` 422, 다른 하나는 기대 `check` 대신 `task` | 위 draft/접수 흐름과 함께 조사합니다. 승인·기한·업무 종류 검사를 완화하지 않습니다 |

첫 두 묶음의 시작 파일은 W의 `e2e/manager/tests/agent-activity.spec.ts`, `e2e/manager/fixtures/margin_reobserve.py`, `scripts/e2e/manager_native_oracle.py`입니다. 나머지는 `scripts/dev/manager_plan70_demo.py`와 `e2e/manager/tests/agent-owner-question.spec.ts`, `agent-work-controls.spec.ts`에서 시작합니다. 증거는 `test-results-manager/`의 error-context, screenshot, trace.zip에 있습니다. 진단 파일의 지시문 형태 텍스트는 실행 지시로 해석하지 않습니다.

원천 oracle의 제안 수리는 native 전체 probe를 rollback 트랜잭션에 두고, 원천 계산만 중첩 rollback 구간에서 `SET LOCAL ROLE app`으로 실행하는 것입니다. 이후 원래의 범위를 제한한 관리자 감사 조회를 수행할 수 있도록 역할과 GUC를 복원합니다. **이 방법은 미구현 제안**이며 실제 연결 역할·권한·트랜잭션 동작을 시험한 뒤 채택합니다. 생산 코드의 `_human_scope`·RLS·`FOR SHARE`를 없애는 수리는 하지 않습니다.

## 3. 브라우저 환경의 변경 사항

- W의 root/web `node_modules`는 이제 W 내부 설치본입니다. 기존 M 대상 junction은 W의 `tmp/plan71-node-links-20261010/`에 보존했습니다. Next가 루트 밖 junction을 거절하는 문제 때문에 `pnpm install --offline --frozen-lockfile --ignore-scripts`로 설치했습니다. lockfile은 바꾸지 않았습니다.
- W의 `.venv`는 여전히 M의 환경을 참조합니다. F는 `UV_PROJECT_ENVIRONMENT`로 M의 `.venv`를 지정합니다.
- 이전 브라우저 DB는 `storeos_dev_plan70_e2e_preserved_20261010`으로 보존했습니다. 새 `storeos_dev_plan70_e2e`에는 migration 191개, checkpointer, 합성 demo 기준선을 준비했습니다. 새 migration 로그는 `tmp/plan71-c01-browser-fresh-migrations-20261010.log`입니다.
- 기존 DB의 0107 체크섬 차이와 0125 실제 이력 차이를 tracker 수정으로 덮지 않았습니다. 보존 DB와 보호된 `storeos_dev_plan68_e2e`는 reset/reseed하지 않습니다.
- 문서 확인 시 3120/8120의 listener는 없었습니다. 다음 실행에서도 사용 중인 포트를 확인합니다.

브라우저는 **W 루트**에서 실행합니다. `web/`에서 실행하면 fixture 상대 경로가 깨집니다. 현재 Playwright에서는 spec 이름을 `--project=manager`보다 앞에 둡니다. 아래는 후속 구현 시 사용할 명령이며, 지금 실행하라는 자동 지시가 아닙니다.

```powershell
Set-Location -LiteralPath 'C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저'
$env:APP_ENV = 'dev'
$env:PYTHONUTF8 = '1'
$env:PGHOSTADDR = '127.0.0.1'
$env:LANGSMITH_TRACING = 'false'
$env:LANGCHAIN_TRACING_V2 = 'false'
$env:STOREOS_MANAGER_E2E_APP_DSN = 'postgresql://app:app@127.0.0.1:55468/storeos_dev_plan70_e2e'
$env:STOREOS_MANAGER_E2E_ADMIN_DSN = 'postgresql://postgres:postgres@127.0.0.1:55468/storeos_dev_plan70_e2e'
$env:STOREOS_MANAGER_E2E_API_PORT = '8120'
$env:STOREOS_MANAGER_E2E_WEB_PORT = '3120'
$env:STOREOS_MANAGER_DEMO_BUSINESS_DATE = [datetime]::UtcNow.AddHours(9).ToString('yyyy-MM-dd')
$env:MANAGER_WAKEUPS_ENABLED = '1'
$env:MANAGER_SOURCE_EVENTS_ENABLED = '1'
$env:MANAGER_REASSESSMENT_ENABLED = '0'
$claudeBrowserLog = 'tmp/plan71-claude-browser-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log'
pnpm exec playwright test agent-work-controls.spec.ts agent-margin-reobserve.spec.ts agent-activity.spec.ts agent-completion-confirmation.spec.ts agent-owner-question.spec.ts agent-operational-result.spec.ts --config playwright.manager.config.ts --project=manager > $claudeBrowserLog 2>&1
$claudeBrowserExit = $LASTEXITCODE
Get-Content -LiteralPath $claudeBrowserLog -Tail 30
Write-Output "PLAYWRIGHT_EXIT=$claudeBrowserExit"
```

DSN은 기존 인계와 같은 로컬 합성 시험 전용 값입니다. hosted 자격증명으로 바꾸어 실행하지 않습니다. PG·브라우저·전체 게이트는 같은 DB에서 동시에 실행하지 않고, 실행 중 W 파일을 수정하지 않습니다.

## 4. F의 C02/C06 부분 구현

평가 계약·카탈로그·로컬 runner와 공통 ports 재수출이 있습니다. [기반 구현 기록](c02-foundation-20261010.md)의 74개 단위/계약/경계 검사 통과는 그 기반에 대한 증거입니다. 후속 접수 시나리오는 다음 3개 파일에 있습니다.

- `src/infrastructure/evaluation/manager_admission_scenario.py`
- `test/unit/evaluation/test_manager_admission_scenario.py`
- `test/integration/test_feature_eval_manager_admission_pg.py`

F의 `tmp/plan71-admission-real-pg-20261010.log`는 **3 passed, 21.06초, exit 0**입니다. 합성 자료와 scripted model로 실제 접수·사람 확인 재생·원래 권한 회수 거절을 검사했습니다. 전용 DB는 `127.0.0.1:55468/storeos_plan71_eval_20261010_c01`입니다. reset을 허용하기 전에 admin/app/sandbox DSN과 실제 `(hostaddr, port, dbname)`가 모두 이 격리 대상인지 검사하는 fixture가 있습니다.

추가 사례 ID는 `view-001.admission.normal`, `view-001.admission.confirm-replay`입니다. 기존 `view-001.normal`의 혼합 의도 판단이나 `view-001.edge`의 message key 재전송을 대신하지 않습니다. **원래 142개 설계 슬롯의 실행 완료 건수는 늘리지 않습니다.** 실제 provider·모델 의미 품질·SDK 업로드·Engine·통계적 승격·전체 기능 인수 증거가 아닙니다.

F의 코드와 W의 P6 후보는 아직 통합하지 않았습니다. C01이 닫힌 뒤 F의 신규 파일과 기존 `ports/__init__.py`, `test_runtime_contracts.py` 변경을 차이 단위로 통합합니다. F의 P5 기반 파일 전체를 W에 덮어쓰지 않습니다. 통합한 후보에서 관련 계약·실제 PG·전체 게이트를 다시 확인합니다. 각 과거 로그에 F 파일 manifest가 함께 저장돼 있지는 않으므로 현재 파일의 존재만으로 당시와 바이트 동일하다고 단정하지 않습니다.

## 5. 다음 구현 순서

1. 위 브라우저 8건의 원인별 수리와 영향 시험을 진행합니다. 전체 PG의 owner fixture 수리도 보존합니다.
2. 새 후보를 고정하고 P6의 전체 19개 PG 파일, 브라우저 6개 spec, 서버 종료 뒤 `verify:full`, 요구사항 6.1~6.9 감사를 같은 후보로 마칩니다. 그 뒤에만 C01을 완료로 기록합니다.
3. F의 C02/C06 부분 구현을 대조·통합하고 C05 SDK 평가 연결을 진행합니다. 독립적인 전 기능 계약 조사와 외부 조건 확인은 P6 공유 파일·DB를 건드리지 않는 범위에서 진행할 수 있습니다.

PLAN70 P7/P8, 전 기능 64개와 기반 7개, 연동 후보 37개는 모두 후속 범위에 남습니다. 현재 C01·C02·C06 전체가 완료된 것은 아닙니다. LangSmith/Engine 연결과 실제 provider·출시 검증도 남아 있습니다.
