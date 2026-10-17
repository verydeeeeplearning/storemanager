# Phase 6 native 브라우저 시험 작성·검사

2026-10-09에 Phase 6 워크트리에서 작성했습니다. 통합 담당자가 실제 PG·브라우저 실행을 맡고, 이 작업에서는 작성·단위 시험·타입 검사·시험 목록 수집만 수행했습니다. 원래 작업 폴더와 보호된 `storeos_dev_plan68_e2e` DB는 수정하거나 실행하지 않았습니다.

## 구현한 시험 경로

`Plan70DemoGateway`에 `[reobserve ...]`, `[partial ...]` 시연을 추가했습니다. 제안에는 검토할 영업일을 보존하고, 실제 operational input의 날짜로 `manager_margin_evidence`를 호출합니다. 실제 도구 반환의 schema·기능·영업일을 검사한 뒤 `record_result`, 비공개 `manager_answer`를 호출합니다. 자료가 모두 연결돼도 사람 확인이 없으면 업무 완료를 요청하지 않습니다.

서버가 검증한 `manager.completion_confirmations` 원천과 긍정 확인이 input에 있고 실제 조회가 complete일 때만 `complete_case`를 호출합니다. 그 직전에 `record_result`로 업무 버전을 바꿔 기존 확인을 오래된 확인으로 만들지 않습니다. generic 답변, 기존 묶음 목표, owner-question 시연은 유지했습니다. 고정 시연은 모델 품질의 증거로 사용하지 않습니다.

`scripts/e2e/manager_native_oracle.py`는 실제 접수 producer·원래 행위자, 업무·예약·실행 결속·도구 영수증과 현재 finance 자료를 읽습니다. 조회 도구의 durable audit 결과 참조를 현재 자료로 다시 계산한 참조와 비교합니다. 과거 legacy recheck/reassessment 행을 native 결과로 만들어 내지 않습니다. 기존 margin fixture의 legacy 조회 분기는 유지하고, 새 DB에는 native oracle을 연결했습니다. native prepare는 별도 서비스 주체를 넣지 않습니다.

공용 `harness.ts`는 변경하지 않았습니다. 기존 `marginReobserveFixture('prepare'|'probe', args)`와 `workControlFixture('native-probe', caseId)` 호출 형식을 사용합니다. 새 `native-work.ts`는 실제 대화·검토·배치 접수 응답을 확인하고 native snapshot과 null decision 형상을 검사합니다. Phase 6 흐름은 정확한 새 DB 프로필을 요구하며 다른 프로필에서 skip하지 않습니다.

마진은 원가 누락과 판매 수량 충돌에서 실제 원천 저장·동일 Case·새 원천 실행·달라진 조회 digest를 확인합니다. 완료 확인을 검토하기 전에는 두 finance 원천 영수증과 실제 업무 실행이 모두 끝나도록 기다립니다. 비용 입력으로 다른 실행이 아직 진행 중인 상태에서 사람 확인을 검토해 그 확인이 바로 오래된 버전이 되는 시험 구성을 피합니다.

활동·질문 시험은 실제 Case 링크와 비공개 질문 카드에 범위를 고정합니다. 같은 질문 Case가 활동의 `owner_question` 행으로도 표시되고 본문은 활동에 노출되지 않아야 합니다. 완료 확인 시험은 실제 자료 확인 뒤 사람 확인을 1건 기록·복원·재전송하고, 다음 실제 원천 실행이 완료 도구를 사용해 업무를 닫는지 검사합니다. 결과 시험은 실제 저장된 본문·시각을 업무 상세에서 읽고 새로고침·중지 후에도 같은 기록을 보여 주는지 검사합니다.

기존 업무 제어의 실행 중 중단·heartbeat 지연·CAS 시험 3개는 남겼습니다. 여기에 native로 접수한 CHECK를 중지하거나 사람이 인수하면 실제 확인 약속을 닫고 tick이 새 실행을 만들지 않는 2개 흐름을 추가했습니다. 제품 UI, API, source adapter, 적용된 0186~0189 migration은 이 작업에서 수정하지 않았습니다.

## 실제 실행한 검사

Python 명령은 PG 환경변수를 제거하고 `PYTHONUTF8=1`, `uv run --frozen --no-sync`로 실행했습니다.

- RED: `pytest test/unit/test_manager_plan70_native_browser_gateway.py --tb=short -q`가 10건 실패했습니다. 영업일·시나리오 보존, 실제 조회와 결과 기록, 사람 확인 뒤 완료 선택, 다른 날짜·기능·schema 조회 거부가 없던 상태를 확인했습니다.
- GREEN: `pytest test/unit/test_manager_native_browser_oracle.py test/unit/test_manager_plan70_native_browser_gateway.py test/unit/test_manager_plan70_demo.py --tb=short -q`가 43건 통과했습니다. 신규 gateway 10건, oracle 3건과 기존 시연 30건입니다.
- 생산 helper·시연 소스 4개에 대한 `mypy --no-incremental`이 통과했습니다. 대상은 `manager_plan70_demo.py`, `manager_native_oracle.py`, `margin_reobserve.py`, `work_controls.py`입니다.
- 위 Python 소스 4개와 신규 단위 파일 2개의 `ruff check`, `ruff format --check`가 통과했습니다.
- `web`에서 `pnpm exec tsc --noEmit -p ../e2e/tsconfig.json`이 통과했습니다.
- 아래 6개 spec을 `playwright --list`로 수집했습니다. seed 1개와 고객 흐름 11개, 총 12개입니다. 목록 수집은 실제 브라우저·서버·seed 실행이 아닙니다.

| spec | 고객 흐름 수 |
|---|---:|
| `agent-work-controls.spec.ts` | 5 |
| `agent-margin-reobserve.spec.ts` | 2 |
| `agent-activity.spec.ts` | 1 |
| `agent-completion-confirmation.spec.ts` | 1 |
| `agent-owner-question.spec.ts` | 1 |
| `agent-operational-result.spec.ts` | 1 |

## 통합 담당자의 실제 실행 목록

coordinator가 새 DB와 현재 migration·bootstrap을 준비한 뒤 실행할 목록입니다. 실행 위치는 워크트리의 `web`이며 API·웹 포트는 각각 8120·3120입니다. 이 명령을 작성 담당자가 실행하지는 않았습니다.

```powershell
$env:APP_ENV = 'dev'
$env:STOREOS_MANAGER_E2E_APP_DSN = 'postgresql://app:app@127.0.0.1:55468/storeos_dev_plan70_e2e'
$env:STOREOS_MANAGER_E2E_ADMIN_DSN = 'postgresql://postgres:postgres@127.0.0.1:55468/storeos_dev_plan70_e2e'
$env:STOREOS_MANAGER_E2E_API_PORT = '8120'
$env:STOREOS_MANAGER_E2E_WEB_PORT = '3120'
$env:MANAGER_WAKEUPS_ENABLED = '1'
$env:MANAGER_SOURCE_EVENTS_ENABLED = '1'
$env:MANAGER_REASSESSMENT_ENABLED = '0'
pnpm exec playwright test --config ../playwright.manager.config.ts --project manager agent-work-controls.spec.ts agent-margin-reobserve.spec.ts agent-activity.spec.ts agent-completion-confirmation.spec.ts agent-owner-question.spec.ts agent-operational-result.spec.ts
```

같은 명령에 `--list`를 붙인 수집만 실제로 확인했습니다. 이 문서의 고객 흐름은 모두 아직 작성·수집 단계이며 실제 브라우저 통과로 기록하지 않습니다. 소스와 fixture의 실제 DB 결속·transaction 경계·물리 보존은 coordinator의 PG와 브라우저 결과로 별도 확인해야 합니다.

활동의 질문 kind 조건은 manager_wakeup 담당자가 별도로 수정하고 있습니다. 그 담당자의 RED 1건→GREEN 17건은 단위 시험 증거이며 실제 PG 통과 증거로 옮겨 적지 않았습니다. 이 작업에서 PG·브라우저·DB·seed·server 기동·DDL·커밋은 수행하지 않았습니다.
