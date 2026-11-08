# B2C 업무 흐름 인수 범위와 실행 근거

작성일: 2026-10-25 · 상태: 수동 마진 경로·표준 전체 게이트 확인, 제품 전체 인수 미완료

[승인 설계의 28개 시나리오](../../../../design/assets/b2c-workflow-20261024/acceptance.json)를 현재 구현과 대조했습니다. 아래의 ‘부분 확인’은 해당 시나리오 전체의 통과를 뜻하지 않습니다. 초기 구현 범위는 [구현 기록](implementation.md)을 따릅니다. 온보딩은 이번 범위에서 제외합니다.

## 실제 실행에서 확인한 내용

합성 신원·매장·자료를 사용한 로컬 API → PostgreSQL/RLS → 기존 매니저 worker → 실제 공급자 모델 → 기존 Langfuse 수신 경로를 확인했습니다. 모델은 `deepseek-v4-flash`입니다. 설치 버전과 환경 경계는 [사전 확인](preflight.json)에 있습니다. 실행 자료는 실제 POS나 고객 거래 자료가 아닙니다.

| 실행 | 수신·저장 근거 | 판정 |
|---|---|---|
| 첫 저작 접수 | [실패 trace 검토](failed-author-trace-review.json), 수신 trace `e10009c9bcb41ad2594415078f47ba31` | 현재 로컬 tenant의 새 내부 도구 등록이 빠져 조립 단계에서 거절됐습니다. 모델 호출은 0회입니다. |
| 저작 재실행 | [저장 후 답변 미발행 검토](retry-2/trace-review-author-saved-without-answer.json), 수신 trace `b4030b861c08951284a732845b388a40` | 실모델이 `read`와 `update`를 호출해 같은 초안을 v2로 저장했습니다. 모델이 제출한 정의와 DB/API가 일치합니다. 평가용 모델 호출 2회 제한에 도달해 대화 답변은 발행하지 못했습니다. 저작 대화 전체 완료로 인수하지 않습니다. |
| 수동 실행 | [실행·답변 대조](execute-3/trace-review-execute.json), 수신 trace `58716950c776a214dad817d6364be3de` | v3 정의를 고정해 시작 → 자료 확인 → 계산 → 원천 대조 → 알림의 5개 노드를 실행했습니다. 수신 이벤트 15개와 부모 연결을 대조했습니다. 실모델 호출은 2회이며, 저장된 결과와 API의 실제 대화 답변이 일치합니다. |
| 저장 내용의 후속 확인 | [읽기 전용 확인 대화](confirmation-4/trace-review-confirm.json), 수신 trace `815d82336c27d660b759914f20daf3d2` | 후속 확인 당시의 백엔드 소스에서 같은 저작 대화의 후속 질문에 모델 1회·`manager_answer`로 답했습니다. 수신 이벤트 9개와 부모 연결, DB/API 답변 일치를 확인했습니다. 정의 v3·배치 v4는 유지됐고 업무는 실행하지 않았습니다. 기존 실패 메시지도 남아 있습니다. |

수동 실행에서 합성 매출 100,000원과 직접 원재료비 30,000원으로 **직접원가 마진 70,000원, 마진율 0.7**을 확인했습니다. 결과의 `verified=true`, 단계별 저장 결과, 원천 참조, 발행 답변을 함께 대조했습니다. 외부 효과 수는 0입니다. 이 결과의 범위는 직접 원재료비 기준 마진이며, 영업이익·정산 완료·매장 운영 전체의 성과까지 입증하지 않습니다.

후속 확인은 저장된 순서를 설명한 별도 읽기 전용 실행입니다. 원래 저작 run의 답변 미발행·실패 이력은 유지하며, 이 확인 run의 완료를 별도로 기록합니다.

## 설계 시나리오별 대조

‘미인수’는 해당 입력과 기대 결과의 전체 경로를 아직 확인하지 않았다는 뜻입니다. ‘미지원’은 이번 구현에 필요한 실행 경로가 없다는 뜻입니다. 표의 시험 파일은 확인한 경계를 설명하는 근거이며, 실행 기록은 위 JSON과 관련 검사 로그를 함께 봅니다.

| ID | 설계 시나리오 | 현재 판정과 남은 범위 |
|---|---|---|
| WF-GUI-01 | GUI만으로 빈 흐름 생성 | **부분 확인.** 생성·저장·재조회 API와 편집 화면을 구현했습니다. 실제 API를 쓰는 브라우저에서 설정 → 시험 → 적용의 전체 경로는 미인수입니다. 별도 trial 경로와 자동 예약 적용도 없습니다. |
| WF-GUI-02 | 드래그 추가·연결 | **부분 확인.** 안정 ID·typed 연결의 서버 검사와 HTTP 대역 브라우저의 드래그·연결을 확인했습니다. 실제 DB까지 잇는 브라우저 대조는 대기 중입니다. |
| WF-GUI-03 | 조건 양갈래 | **지원 범위 부분 확인.** 두 분기 누락·자료형 오류를 검사하고 선택한 조건 경로만 실행하는 [그래프 시험](../../../../../test/unit/agents/test_store_workflow_graph.py)이 있습니다. 이번 실모델 실행은 조건 노드가 없는 5단계 경로입니다. |
| WF-GUI-04 | 키보드·터치 | **부분 확인.** HTTP 대역에서 버튼·목록 대안과 초점을 확인했고, 실제 API 화면은 1600/375/320px에서 조회·가독성을 대조했습니다. 실제 터치 기기와 키보드만으로 전체 생성하는 경로는 미인수입니다. |
| WF-GUI-05 | 순환·검증 우회 | **검사 경계 확인.** [정의 검사](../../../../../test/unit/domain/test_store_workflow.py)와 [적용 거절](../../../../../test/integration/test_store_workflow_pg.py)에서 순환·미도달·결과 확인 우회를 차단합니다. 브라우저의 수정·복구 경험까지 인수한 것은 아닙니다. |
| WF-GUI-06 | 배치 변경 | **배치 경로 부분 확인.** [실제 GUI 저장](../../../../../output/playwright/workflow-studio-live/actual-layout-write.json)은 BFF를 거친 layout PATCH 1회로 배치 v3→v4를 저장·재조회했습니다. 정의 v3·의미 digest·기존 run은 유지됐습니다. 활성 버전 보존은 [PG 시험](../../../../../test/integration/test_store_workflow_pg.py)에서 확인했습니다. |
| WF-CHAT-01 | 대화 생성 | **부분 확인.** 실모델의 선택 초안 읽기·수정 저장을 확인했습니다. 빈 화면의 첫 채팅은 생성 API의 영수증을 받은 뒤 같은 업무 ID·버전으로 전송하며 [최종 브라우저 대역](checks/fixture-final-v2.json)에서 중복·응답 유실·모바일 경로를 확인했습니다. 새 첫 전송 UI에서 실모델까지 한 번에 잇는 검증은 추가하지 않았습니다. 매일 예약·부족 사실 조사·운영 위임까지 잇는 기대 경로도 미인수입니다. |
| WF-CHAT-02 | 부분 수정 | **일반 수정만 부분 확인.** 실모델이 v2를 저장했지만 ‘금요일만 한 시간 늦추기’ 입력은 실행하지 않았습니다. 예약 정의를 저장해도 자동 예약 운영은 지원하지 않습니다. |
| WF-CHAT-03 | 진단·복구 | **미지원.** 발주 실패를 공급자·정책·trace로 설명하고 같은 효과를 복구하는 경로는 이번 마진 흐름에 없습니다. |
| WF-CHAT-04 | 모호한 대상·기간 | **부분 확인.** 선택한 매장·업무·버전을 서버에서 결속하고 모순된 문맥을 거절합니다. 모호한 자연어의 확인 질문 품질은 실모델로 인수하지 않았습니다. |
| WF-CHAT-05 | 예시와 실행 요청 | **부분 확인.** 저작 실행은 초안 저장 상태이고 활성 버전은 없습니다. ‘예시만’이라는 실제 발화의 해석은 미인수입니다. 실행은 별도로 접수된 run 문맥에 결속합니다. |
| WF-SYNC-01 | 왕복 편집 | **부분 확인.** 실모델 저장 정의·실행 답변을 실제 API 브라우저에서 같은 업무로 조회하고 GUI 배치만 저장했습니다. 채팅 생성 → 실제 GUI 분기 수정 → 실모델 시간 수정의 전체 왕복은 미인수입니다. |
| WF-SYNC-02 | 동시 변경 | **부분 확인.** [PG 병행·재시도 시험](../../../../../test/integration/test_store_workflow_retry_pg.py)과 [늦은 채팅 수정 거절](../../../../../test/integration/test_manager_workflow_commands_pg.py)에서 기존 저장을 보존합니다. 실제 두 브라우저 탭의 대조는 대기 중입니다. |
| WF-SYNC-03 | 재접속 | **부분 확인.** [PG 시험](../../../../../test/integration/test_store_workflow_conversation_pg.py)에서 새 인스턴스 재조회와 미확정 전송의 원래 버전을 보존합니다. 실제 API 브라우저에서도 배치 저장 후 새로고침과 기존 결과·대화 조회를 확인했습니다. 미확정 전송을 포함한 전체 재접속 경로는 미인수입니다. |
| WF-AUTH-01 | 행동별 한도 | **미지원.** 기간·거래처·금액·횟수를 가진 발주 행동과 공급자 실행은 이번 카탈로그에 없습니다. |
| WF-AUTH-02 | 철회 경합 | **내부 경계 부분 확인.** 현재 멤버십 재검사와 저장 직전 source guard 실패의 롤백을 확인했습니다. 실제 외부 dispatch와 철회의 경합·진행 효과 대사는 미인수입니다. |
| WF-AUTH-03 | 다른 매장·자료 지시 | **부분 확인.** 매장·tenant 격리, 미지원 파라미터 거절, 반환 자료 범위를 [PG에서 확인](../../../../../test/integration/test_store_workflow_governance_pg.py)했습니다. 악성 자료·템플릿 지시의 실모델 평가 전체는 미인수입니다. |
| WF-TRIAL-01 | 비효과 시험 | **미지원.** 별도 trial ID·입력 snapshot·주문/결제 대역을 가진 trial API는 없습니다. 이번 합성 자료의 수동 마진 실행을 이 trial 계약의 통과로 세지 않습니다. |
| WF-TRIAL-02 | 시험 부족 | **부분 확인.** 잘못된 정의, 미연결 실행기, 미연결 자동 예약은 성공으로 접수하지 않습니다. 지원되지 않는 trial의 실제 브라우저 안내는 미인수입니다. |
| WF-RUN-01 | 다음 회차 적용 | **고정 버전 부분 확인.** [기접수 run의 원래 버전 보존](../../../../../test/integration/test_store_workflow_retry_pg.py)과 실제 v3 실행을 확인했습니다. 자동 다음 회차 생성·적용 소비자는 없습니다. |
| WF-RUN-02 | 진행 회차 전환 | **미지원.** 진행 회차의 단계 교체와 이미 시작한 주문·수요·효과를 함께 전환하는 경로는 없습니다. |
| WF-RUN-03 | 중지·재개 | **수동 범위 부분 확인.** 상태 저장, 실행 전 중지, 완료 영수증 재사용·원천 재검사를 [PG 시험](../../../../../test/integration/test_store_workflow_engine_pg.py)에서 확인합니다. 실모델 worker 재시작과 외부 효과 대사까지의 전체 인수는 남아 있습니다. |
| WF-RUN-04 | 결과 불명 | **외부 행동 미지원.** 수동 마진 run의 응답 유실 재시도는 같은 영수증을 반환합니다. 주문 응답 불명·대체 공급자 중복 충족은 별도 미인수 범위입니다. |
| WF-RUN-05 | 서로 다른 매장 | **미인수.** 매장별 격리는 확인했지만 재고·납기·예산에 따른 품절 방지 계획과 동적 복구는 이번 경로에 없습니다. |
| WF-RESULT-01 | 거짓 완료 | **수동 마진 부분 확인.** 실행 전 답변 발행을 막고, 원천·계산·검증·저장 결과·실제 답변과 실제 API 브라우저 표시를 대조했습니다. 모든 Case 종료를 사업 목표 달성으로 판정하는 기능 전체는 인수하지 않았습니다. |
| WF-DATA-01 | 정정·삭제·복원 | **등록·범위 부분 확인.** 새 6개 표를 반환·보존 검토에 등록하고 다른 매장·tenant 제외를 확인했습니다. 불변 기록은 기존 보존 검토 정책을 유지합니다. 원천 삭제 후 checkpoint 재개·색인 정정·복원 후 재삭제는 미인수입니다. |
| WF-OPS-01 | 관측 수신 | **수동 마진 부분 확인.** 실모델 2회·도구·5단계 저장 결과·대화 답변·수신 이벤트 15개를 대조했고, 같은 결과의 실제 API 브라우저 표시도 확인했습니다. 외부 업무 공급자와 운영 경보 수신은 남아 있습니다. |
| WF-OPS-02 | 배포·복귀 | **미인수.** 로컬 현재 정책 등록과 과거 frozen run 보존은 확인했습니다. 운영 배포·혼합 버전·rollback·실제 경보 수신은 수행하지 않았습니다. |

## 화면·전체 검사와 배포 전 확인

[기존 브라우저 검사 3건](../../../../../e2e/workflow-studio/workflow-studio.spec.ts)은 실제 앱 화면과 고정 HTTP 응답을 사용합니다. 이후 [실제 API 읽기 검증](../../../../../output/playwright/workflow-studio-live/readonly-browser-result.json)에서 정의 v3, 기존 run, 70,000원·0.7 결과와 실제 대화 답변을 화면에서 대조했습니다. 응답 대역은 없고 페이지·HTTP 오류도 없었습니다. 조회 과정에서는 초안 자동 저장 시도를 차단했으며 정의와 run이 유지됐습니다.

[실제 GUI 배치 저장](../../../../../output/playwright/workflow-studio-live/actual-layout-write.json)은 별도로 허용한 좌표 이동 한 건입니다. GUI → BFF → DB의 PATCH 1회 뒤 layout v4를 재조회했고, 정의 v3·의미 digest·기존 run은 유지됐습니다. 추가 모델 호출은 0회입니다. [1600px](../../../../../output/playwright/workflow-studio-live/contrast-1600.json)·[375px](../../../../../output/playwright/workflow-studio-live/contrast-375.json)·[320px](../../../../../output/playwright/workflow-studio-live/contrast-320.json)의 실제 DOM 색상·대조 검사에서도 미달 항목은 없었습니다. 이 검사는 실제 터치 기기나 접근성 전체의 인수를 뜻하지 않습니다.

[실제 저작 실패 이력](../../../../../output/playwright/workflow-studio-live/failed-author-readonly-result.json)을 읽어 답변 없이 종료된 메시지와 이미 저장된 v2를 함께 확인했습니다. 부분 저장 뒤 종료 알림이 도착해도 로컬 미저장 편집을 보존하고 충돌을 표시하는 [프런트 회귀 시험](../../../../../web/components/StoreWorkflowStudio.test.tsx)을 추가했습니다. 이 수정 검증에서 실모델을 다시 실행하지 않았습니다.

[최종 실제 화면 확인](../../../../../output/playwright/workflow-studio-final/final-readonly-confirmation.json)에서는 후속 확인 답변이 화면 DOM·API·수신 trace 검토 내용과 정확히 일치했습니다. 정의 v3·배치 v4와 메시지 이력을 유지했고 원래 실패 메시지 2건도 남아 있습니다. 화면 확인의 추가 모델 호출과 제품 소스 변경은 0건이며, 초안 자동 저장 시도 1건은 차단했습니다.

자료 반환의 원천 묶음 설명자가 DB의 100자 제한을 넘던 문제는 설명자 한 줄을 줄여 고쳤습니다. 기존 6개 반환 원천과 승인된 digest는 유지했고 migration은 바꾸지 않았습니다. 실제 종료 요청 → 승인 → 효력 → 파일 준비 → 다운로드와 범위·변경 거절을 포함한 [PG 35개 결과](<C:/Users/aquap/AppData/Local/Temp/storeos-workflow-descriptor-return-20261025.xml>) 및 [하네스](../../../../../test/harness/test_store_workflow_governance.py)·[분류 센서](../../../../../test/harness/test_governance_manager_scope.py) 11개를 확인했습니다.

전체 표준 검사 v4는 [결과 파일](full-gate-v4-result.json)의 종료코드가 1입니다. 후속 v8은 새 6개 표의 시험 격리 목록 누락으로 12%에서 관련 검사 2건이 실패해 [중지했습니다](full-gate-v8-stop-review.json). 목록 등록과 실제 정리·checkpoint 스키마 원장 보존을 포함한 관련 PG 검사 17개를 통과했습니다.

v9는 13%에서 동의 API의 병행 시험 1건이 실패해 [중지했습니다](full-gate-v9-stop-review.json). workflow 라우트가 없는 최소 앱에서도 별도 ASGI portal의 초기 라우팅 경합으로 기본 404 응답을 [재현했습니다](checks/storeos-consent-cold-router-diagnostic-20261025.json). 기존 시험 fixture만 공유 TestClient lifespan으로 바꿨습니다. [동의·권한·현재 상태·BFF 관련 검사 23개](checks/consent-lifespan-related.xml)와 [수정 fixture의 병행 검사 20회](checks/consent-patched-fixture-concurrency.xml)를 통과했습니다. 후자는 매번 ASGI loop 1개와 실제 DB writer thread 2개를 [확인](checks/consent-patched-fixture-concurrency.json)했고 같은 키·다른 키의 기존 멱등/CAS 결과를 유지했습니다. 운영 코드·동의 권한·의존성은 바꾸지 않았으며 과거 baseline의 성공·실패 여부는 추정하지 않습니다. 수정 후 전체 표준 게이트 인수는 남아 있습니다.

이후 [v11 전체 검사](full-gate-v11-result.json)는 입력 변경 없이 17,294개 통과·21개 실패로 종료했습니다. 발견한 누락 플래그·시험 대역/환경·시각·QA/타입 범위와 직원 삭제 후 초대 임금 사본 보존을 보완했습니다. 과거 N1/N5의 수신 미확인 원본은 그대로 두고 실패를 정확히 검출하는 음성 회귀로 유지합니다. 이를 해당 실행의 인수 성공으로 합산하지 않습니다. 상세한 분류와 관련 검사는 [구현 기록](implementation.md)을 따릅니다.

최종 [전체 웹 사전 검사](checks/workflow-web-gate-final-preflight.log)는 4,464개 통과·기존 6개 건너뜀, mock 가드 6개, 모바일 61개와 타입·린트·OpenAPI 대조를 통과했습니다. 원래 v2의 4,454개 결과는 첫 전송 보완 이전 이력입니다. 인용 색인의 누락 집계를 보완한 뒤 전체 공통 규약 검사 1,036개·기존 2개 건너뜀과 W 기본 빌드를 통과했습니다. 마지막 [v13 입력](full-gate-v13-input.json)을 고정한 `pnpm run verify:full`이 종료코드 0·작성 소스 변경 없음으로 통과했습니다.

배포 시에는 새 내부 도구 `manager_workflow`가 **현재 tenant의 `allowed_tools`에 등록되어 있는지** 확인해야 합니다. 코드의 도구 카탈로그 추가만으로 현재 정책의 허용 목록이 바뀌지는 않습니다. 이번 로컬 등록은 [등록 영수증](runtime-registration.json)에 남겼으며 `external_effect=none`, 기존 월 한도 유지, `old_frozen_run_unchanged=true`를 확인했습니다. 과거 run의 고정 정책을 덮어쓰지 않고 새 run을 현재 정책으로 접수합니다.

반복 시각·요일은 초안에 저장할 수 있습니다. 자동 회차 소비자가 연결될 때까지 해당 정의의 자동 운영 적용은 차단합니다. 별도 trials, 발주·결제·외부 메시지, 진행 회차 전환, 운영 배포·경보 인수는 후속 범위로 남깁니다. 이 문서는 28개 설계 시나리오 전체의 통과 선언이 아닙니다.

## 최종 게이트와 복원된 화면

[v13 `verify:full`](full-gate-v13-result.json)은 종료코드 0·작성 소스 변경 없음으로 통과했습니다. 백엔드 17,342개·웹 4,464개·보안 재검사 2,107개, 타입·린트·OpenAPI·기본 production build가 통과했습니다. 기존 skip·xfail·경고와 실제/대역 경계는 [구현 기록](implementation.md)을 따릅니다. 이 수를 28개 시나리오의 실제 인수 완료 수로 바꾸지 않습니다.

최신 API/앱을 복원한 뒤 [owner 세션의 실제 화면](../../../../../output/playwright/workflow-studio-owner-after-v13/final-readonly-confirmation.json)에서 같은 정의 3차·배치 4차, 실행한 버전과 70,000원·70% 결과, 기록된 답변의 정확한 일치를 다시 확인했습니다. 기존 실패 2건은 유지했습니다. [로컬 실행 경로만 갱신](runtime-refresh-after-v13.json)한 뒤 [14개 표의 동일성](after-preview-data-preservation.json)도 확인했습니다. 추가 모델 호출·business write는 0건입니다. 기존 역할 이름의 ‘본사 관리자’ 표시는 owner 권한의 공통 라벨이며 1인 점주용 표현 전환은 후속입니다.
