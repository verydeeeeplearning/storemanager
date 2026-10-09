# Phase 8 질문 패널 흡수 사전검토

**상태: 구현 전 조회 계약 대조입니다. Phase 7 뒤에 실제 도구와 화면 변경을 확정합니다.**

[PLAN_70 8.7](../../../plans/PLAN_70_autonomous_manager_agent.md)은 질문 패널의 조회 기능을 매니저 도구로 옮긴 뒤 대화 입구를 합치도록 합니다. 기존 질문 API와 화면을 제거하는 것만으로 이 항목이 완료되지는 않습니다.

## 기존 조회와 현재 매니저 도구

기존 `QueryIntent`와 `AnswerStoreQueryUseCase`는 아래 다섯 조회를 제공합니다. 실제 자료는 `PostgresStoreQueryReader`가 읽고, 마진과 원가는 화면과 같은 `PostgresFinanceService`를 사용합니다. 모델이 계산식을 새로 만들거나 SQL을 작성하는 계약이 아닙니다.

| 기존 조회 | 원래 읽는 자료와 결과 | 현재 native 도구와 비교 |
|---|---|---|
| `STORE_LIST` | 현재 권한으로 볼 수 있는 매장 목록과 수 | 근무·마진·지원사업 도구에 같은 조회가 없습니다. |
| `STORE_MARGIN` | 매장 마진과 권한 범위 내 다른 매장 중앙값 비교 | 현재 매장의 `manager_margin_evidence`·`manager_margin_compute`는 정본 계산을 제공하지만 다른 매장 비교 계약까지 대체했는지는 확인해야 합니다. |
| `MARGIN_RANKING` | 권한 범위 내 매장들의 마진 순위 | 현재 매장에 결속한 네 읽기 도구에 같은 순위 조회가 없습니다. |
| `MARGIN_CAUSE` | 메뉴별 원가·판매 입력과 원인 설명 근거 | 현재 마진 근거와 기존 메뉴별 입력·계산식·근거 링크의 대체 범위를 대조합니다. |
| `OPEN_CASES` | 범위 내 미해결 업무 최대 20건을 심각도·최근 순으로 조회 | 매장 활동 기록과 근무·마진·지원사업 문맥 도구는 이 조회와 다른 계약입니다. |

현재 native 도구의 실제 이름은 `manager_schedule_context`, `manager_margin_evidence`, `manager_margin_compute`, `manager_grant_context`입니다(`src/infrastructure/agents/tools/manager_reads.py`). 이름이 비슷하다는 이유로 다섯 조회가 모두 옮겨졌다고 판정하지 않습니다.

## 유지할 경계

기존 reader는 접수자의 멤버십으로 여러 매장의 조회 범위를 정합니다. 현재 매니저 read adapter는 실행 run의 한 매장에 결속하며, 모델의 매장 인자로 범위를 늘리지 않습니다. 매장 목록·비교·순위를 옮길 때에는 이 차이를 제품 SPEC와 현재 권한 계약으로 확인합니다. 한 매장 조회를 여러 매장 조회로 조용히 넓히거나 기존 비교 기능이 사라진 상태를 완료로 기록하지 않습니다.

도구에는 열거된 조회 종류와 명시 날짜를 사용하고, 서버가 검증한 현재 범위에서만 자료를 읽습니다. 현재 권한·run 중지·보존 기한·고정 정책·감사·개인정보 검사는 매니저 도구 경로를 따릅니다. 모델 분류·문장 생성용 별도 서비스가 필요하다는 뜻은 아닙니다. 실제 계산과 근거 투영은 기존 정본을 재사용합니다.

기존 답변의 근거 링크, 계산 입력·계산식, 자료 없음과 조회 실패의 구분, 권한 밖 매장에 대한 비공개 처리를 보존합니다. `AnswerStoreQueryUseCase`의 숫자 검증과 `Evidence`·`QueryAnswer` 값 객체는 해당 도구의 소비 여부를 확인하고 처리합니다. `/v1/assistant/*` 제거만을 근거로 재사용한 도메인·포트·reader까지 지우지 않습니다.

## 화면·API 정리 범위

기존 입구는 `AppShell.tsx`가 소유한 `AssistantPanel`입니다. `AgentOwnerShell`은 이미 매니저 대화를 입구로 사용합니다. 일반 셸의 우하단 버튼은 매니저 대화를 열도록 바꾸며, 기존 질문 패널의 별도 대화 UI를 제거합니다. 매니저가 꺼져 있거나 현재 역할로 접근할 수 없는 상태도 실제 화면에서 확인합니다.

조회 기능을 옮긴 뒤 정리할 범위는 다음과 같습니다.

- 백엔드 assistant router·서비스의 API 조립과 `main.py`의 import·생성자 인자·router 등록
- `web/app/api/assistant/conversation/route.ts`, 별도 assistant transport와 패널 컴포넌트
- 백엔드와 웹의 `ASSISTANT_CONVERSATION` 플래그, 예시 설정·개발 기동 설정·관련 계약
- 별도 패널 전용 시험과 API 전용 시험, 생성 OpenAPI와 backend/BFF 경로 대조 센서

입구를 검사하는 `assistant-surfaces.test.ts`와 브라우저 시험은 실제 셸의 매니저 입구를 검사하도록 옮깁니다. 기존 계산·권한·숫자·관측 상태 시험은 새 도구를 검증하는 회귀 센서로 보존하거나 소비 경로에 맞게 이동합니다.

최종 완료 증거는 다섯 조회가 실제 매니저 run의 도구 호출과 답변으로 이어지는 시험, 권한 철회·다른 매장·자료 없음·근거 투영의 반대대조, 일반 셸 버튼에서 매니저 대화까지 이어지는 브라우저 시험입니다. 이 사전검토는 구현·시험 실행·흡수 완료를 선언하지 않습니다.
