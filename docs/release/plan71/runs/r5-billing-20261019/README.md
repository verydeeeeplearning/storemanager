# F056 이전 결제 키 폐기 복구 · 2026-10-19

**2026-10-19 후속 통합:** [공통 인계](../../HANDOFF_next_agent_20261019.md)와 [통합 근거](../r5-integrated-candidate-20261019/w-named-merge-v1.json)를 우선합니다. 관측 5개·월 한도 사유 전달 3개·반환 17개·새 프로세스 import 3개를 구성했고 생성 API는 W에서 다시 만들었습니다. 기존 0362와 과거 SQL을 보존하고 새 0363만 더했습니다. 호환성 검사·실제 설치 서버 HTTP·production build는 통과했으나 앞 전체 v3는 실패이며 후속 표준 전체 게이트와 실제 Agent 인수는 별도입니다. 실제 모델 비용 8,109원·native 추가 예약 여지 55원을 유지하며 실제 결제·발송·모델 재실행·커밋·배포는 없습니다. 아래는 기존 결제·질문 보완의 시점별 기록입니다.

현재 후보·실행·변이·복원은 billing-stage-checkpoint-v1.json과 ZIP, W 선택 통합은 billing-w-merge-v1.json을 따릅니다. 소유 소스 12개만 W에 옮겼으며 native read model과 다른 W 수정은 보존했습니다. TESTING의 같은 절에 검사별 통과 범위와 앞선 실패를 구분했습니다. W 통합 뒤 검사와 clean 전체 게이트는 별도입니다.

[공식 API](https://docs.tosspayments.com/reference)는 빌링키 삭제를 DELETE /v1/billing/{billingKey}로 규정하고 성공 응답을 200으로 설명합니다. [공식 헤더 가이드](https://docs.tosspayments.com/reference/using-api/authorization)는 네트워크 실패 시 멱등 요청의 같은 키 재사용과 다른 HTTP 메서드의 멱등성을 설명합니다. 기존 gateway의 tenant·key 기반 폐기 요청 식별자를 유지했습니다. 실제 공급자의 계정·응답·삭제 완료는 이번 합성 검사의 증거가 아닙니다.

과거에는 폐기 사유만 남아 대상 키가 확정되지 않은 기록이 있으므로 새 의도를 임의로 만들지 않았습니다. 늦은 등록 응답과 해지의 별도 복구, 기존 광범위한 404 판정의 실제 공급자 확인, 반환·보존·파기 분류와 전체 F056/R5·앞선 실제 인수는 남아 있습니다. DEV/E2E는 0343이며 새 SQL은 소유 시험 DB에서만 검증했습니다. 커밋·배포·실제 결제/공급자 삭제·모델 호출은 추가하지 않았습니다.

## W의 후속 보완

Stage checkpoint 이후 W에서 수신 설정·기존 DB 준비 검사를 보완했습니다. 최신 소스는 W이며 Stage 전체를 다시 복사하지 않습니다. 새 0362는 native 수신거부 사유를 보존합니다. 같은 주제/채널만 조회하며 긴급 정책을 임의로 예외 처리하지 않습니다. 결제 등록은 구 구조에서 공급자 호출 전에 503으로 멈추고 해지는 유지합니다.

PG 42개, 변이 7개와 복원 뒤 6개·633개 소스, API 단위 907개·subtest 11개, 웹 4282개·기존 skip 6개, 모바일 61개와 브라우저 인증 1개·고객 4개가 통과했습니다. 실제 DEV/E2E의 checksum 283개와 0343 유지, 읽기 전용 준비 상태는 rollout-schema-readonly-probe-v1.json을 따릅니다. 소유 시험 DB에는 tracker가 없을 수 있으므로 기록된 migration 이력과 물리 제약의 준비 상태를 구분합니다. 전체 게이트·실제 공급자/Agent/배포는 별도입니다.


## 질문·답변 실제 경로와 후보 v3

후속 변경은 ../r5-reminders-20261019/native-question-terminal-w-correction-v1.json과 native-notify-flow-review-v1.json을 따릅니다. 현재 소스는 종료 묶음 제어, 사실 입력 대기 표시, 질문 도구의 설명을 포함합니다. 단위·계약 108개, 실제 PG 51개, 변이 9개 검출·복원 뒤 15개와 실제 모델/375px 답변 재개 근거가 있으며 비용 원장은 7990원입니다.

이전 전체 v2는 N2 실제 오류 수정 때문에 중단했습니다. 새 native-billing-w-candidate-v3.json과 native-billing-w-full-v3.json을 함께 봅니다. 후자는 전체 검사 종료 후에만 생기며, 실행 중 상태와 로그는 tmp/native-billing-w-full-state-v3.json과 tmp/native-billing-w-full-v3.log입니다. 전체 통과·일반 요청의 질문 선택·정상 취소 자동 coverage·운영 모니터링·배포·전체 R3-B/R4/R5 인수는 별도입니다. accepted 원장은 바꾸지 않습니다.
