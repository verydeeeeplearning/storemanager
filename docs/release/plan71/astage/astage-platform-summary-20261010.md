saved: C:/Users/aquap/AppData/Local/Temp/claude/C--Users-aquap-Desktop---------/2260707d-6b80-414f-9dee-74b5e8e68e76/scratchpad/astage-platform.md

보고서에는 F045부터 F055까지 11개 절이 있습니다. 맨 끝 '영역 요약' 절은 없습니다. 그 절을 쓰려는 Write 호출이 서브에이전트는 보고서 파일을 쓰지 말라는 이유로 거절되었고, 우회하지 않았습니다. 요약 내용은 아래에 적습니다. 모든 내용은 정적 확인이며, 시험과 e2e는 실행하지 않았고 W의 파일은 수정하지 않았습니다.

**기능별 분류 개수**

| 기능 | 있음·연결됨 | 미배선 | 결함 | 신규 |
|---|---|---|---|---|
| F045 | 6 | 0 | 0 | 0 |
| F046 | 6 | 0 | 0 | 0 |
| F047 | 6 | 후보 1 | 후보 1 | 0 |
| F048 | 6 | 0 | 0 | 0 |
| F049 | 2 | 1 | 0 | 3 |
| F050 | 4 | 0 | 후보 1 | 1 |
| F051 | 5 | 0 | 0 | 1 |
| F052 | 5 | 0 | 1 | 0 |
| F053 | 5 | 1 | 0 | 0 |
| F054 | 0 | 0 | 0 | 6 |
| F055 | 0 | 0 | 0 | 6 |

- 후보는 표 밖에 적은 항목입니다.
- F045~F048은 구현과 시험 파일이 이미 있어, 남은 것은 작은 평가 공백입니다.
- F049~F055는 사용자 화면이나 API가 부족하거나 계약부터 새로 정해야 합니다.

**먼저 할 B단계 후보 3개**

1. **F052 업종 선택 입력 연결**
   - 변경 파일: `web/components/StoreRegistrationBoard.tsx`와 `web/app/api/onboarding/stores/[[...operation]]/route.ts`입니다.
   - 근거: `web` 소스 어디에서도 `bizType`을 보내지 않아, 화면으로 만든 매장은 업종 기본 구성을 받지 못합니다.
   - 서버는 로그 한 줄만 남기고 건너뜁니다(`src/infrastructure/runtime/automation_provisioning.py:222-265`).
   - 외부 조건이 없고, `/standards`에 임시 기준이 보이는지로 끝난 상태를 확인할 수 있습니다.
2. **F047 직원 초대의 동의 증빙 연결과 동의 게이트 확인**
   - 직원 초대 수락이 보내는 동의 증빙은 화면 상수입니다(`web/components/InviteAccept.tsx:66`).
   - 서버는 문자열이 비어 있지 않은지만 봅니다(`src/infrastructure/api/invitations.py:207`).
   - 따라서 승인된 문안이나 철회와 이어지지 않습니다.
   - 웹의 동의 필수 게이트는 루트(`web/app/page.tsx`)와 `/consent-terms`에서만 호출되고, `web/proxy.ts`에는 없습니다.
   - 승인된 직원 동의 문안 정의가 먼저 필요합니다.
3. **F049 연결 목록 읽기 모델 확장과 화면**
   - `GET /v1/manager/connections`의 BFF는 있으나 이를 호출하는 화면이 없습니다.
   - 마지막 수신 시각은 `pos_webhook_events`로 외부 조건 없이 계산할 수 있습니다.
   - F051의 격리·대사 표시와 F055의 외부 접근 항목이 얹힐 자리라서 영역 안에서 먼저 하는 편이 좋습니다.

후순위로 두 가지를 적었습니다.
- F050의 POS와 수동 입력 교차 중복 확인 시험은 코드 변경 없이 결함 여부를 가려 줍니다.
- F053의 manager agent 문서 검색 연결은 PLAN70 manager 구성 파일(`src/infrastructure/composition/manager_agent.py`)과 겹칩니다. 이 파일은 PLAN70 Phase 7·8과 겹치는 유일한 곳으로 추정합니다.

**보류한 외부 조건**

임의로 해제하지 않았습니다.
- 실제 Identity Platform 로그인(F047)
- 제공자 세션 폐기(F048)
- POS 공급자 계정, 실서명, 취소 의미, 실샘플 payload(F049, F051)
- LightRAG와 모델의 실제 구성(F053)
- 법령 기준(F054)
- 공급자 접근권 회수 API(F055)

`/tmp` 대신 쓰는 부분 파일은 같은 scratchpad의 `astage-platform-parts/` 폴더에 있습니다.
