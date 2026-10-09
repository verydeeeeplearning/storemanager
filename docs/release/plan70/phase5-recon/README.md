# PLAN_70 Phase 5 사전 조사 (2026-10-09)

사용자의 작업 재개 요청에 따라 Phase 5의 선행 예산 검증과 구현 경로 조사를 진행합니다. 이전 인계의 'Phase 4까지만 진행' 중지는 이번 요청으로 해제되었습니다. Phase 5 전체 구현은 아직 시작하지 않았습니다.

## 1. 확정한 항목

사용자는 매장 기억 저장소로 `agent_store`를 선택했습니다. `PostgresTenantStore`가 현재 운영 조립에 연결되어 있으므로 이 경로를 씁니다. 기억 도구와 API에는 매장 범위 확인, 식별번호 가리기, 감사 기록, 행동 규칙 기억의 승인 확인을 추가해야 합니다. 옛 soft memory 표와 공용 트리거는 이번 결정만으로 제거하지 않습니다.

부모와 하위 에이전트의 예산 원장 합산은 실제 PG 시험으로 확인했습니다. 시험의 구성과 결과는 [선행 예산 검증](../phase5-runs/p5-run-budget.md)에 있습니다.

대화 run이 조각을 마친 직후 같은 요청에서 이어 갈지, 다음 정기 tick까지 기다릴지는 사용자 답변을 기다립니다. 권고는 요청 시간 한도 안에서 다음 조각을 바로 처리하는 방식입니다. 조각 한도, 예산 확인, 중지 확인을 유지하며 요청 시간이 부족하면 체크포인트에서 다음 tick으로 넘깁니다. 이 방식의 실제 시간 한계와 lease 처리는 5.9 구현 전에 확인합니다.

## 2. 현재 구현과 다음 변경 위치

| 영역 | 현재 구현에서 확인한 사실 | Phase 5에서 할 일 |
|---|---|---|
| 메시지 pass | `RunManagerMessages._step`이 접수자의 현재 접근 권한을 다시 해석하고 기존 `ProcessManagerMessage`를 부릅니다 | 5.2, 5.9에서 새 run 생성 경로를 연결합니다. 권한 철회 시 처리 종료 규칙을 유지합니다 |
| 매장 선택 | `PostgresManagerMessageRunHandoff.prepare`는 owner와 hq_admin의 해석 범위를 `store_id=None`으로 만듭니다 | 대화 매장이 1개면 그 매장, 여러 개면 점주가 선택한 매장을 서버에서 검증합니다. 미선택이면 질문만 남기고 에이전트 도구를 호출하지 않습니다 |
| 실행 확인 | `RunAuthorityMiddleware`는 모델과 도구 호출 전에 주입한 callback을 실행합니다 | 5.4에서 접수자 권한과 입력 보존 기한을 callback에 넣습니다. 같은 검사를 조사 하위 에이전트도 받습니다 |
| 메시지 처리 개방 | `manager_message_worker_configured()`가 현재 결정 서명 플래그와 검증 키를 요구합니다 | 5.6에서 새 경로를 고를 때만 결정 서명 요구를 빼고, staged 승인과 공통 설정 확인을 유지합니다 |
| 대화 조각 | `AgentGraphDriver._continue_after_piece`는 `done=False`로 돌려주고 다음 tick에서 체크포인트를 이어 갑니다 | 5.9에서 사용자 선택에 따라 대화 run의 다음 조각 처리 시점을 정합니다 |
| 접수와 복원 | `PostgresManagerIntentAcceptanceRepository.accepted_reviews`가 접수 링크의 결정 ID와 snapshot을 읽고, 결정 저장소의 세션으로 현재 권한을 확인합니다 | 5.10에서 새 접수 경로의 저장·복원을 결정 원장 없이 구현하고, 검토 hash와 현재 권한 확인을 유지합니다. 기존 경로는 Phase 8까지 남깁니다 |
| 매장 기억 | `agent_store`는 테넌트 RLS를 쓰고, 매장은 코드가 namespace로 구분합니다. 현재 `/store/` 파일 쓰기는 허용합니다 | 기억용 namespace를 매장 ID에 결속하고 API·도구의 권한을 확인합니다. 파일 도구로 승인 필요 기억을 직접 바꾸는 우회도 막아야 합니다 |
| 하위 에이전트 | 현재 `build_agent_subagents`는 analyst와 선택적 searcher를 만들고 모델 객체를 공유합니다 | 5.14의 이름 있는 조사 spec도 같은 run 문맥의 게이트웨이 모델과 상속 가드를 받게 합니다. 읽기 도구 봉인을 유지합니다 |

이 표는 현재 호출처의 위치와 변경 대상을 정리한 것입니다. 깨우기 값 객체, 목표, 새 기억 API, 초안 접수, 웹 복원, 개인정보 체크포인트 경계의 구현이나 검증을 완료했다고 주장하지 않습니다.

## 3. 프레임워크 근거

이 PC의 설치본을 `uv run --frozen --no-sync`로 확인했습니다. LangChain 1.3.15, LangGraph 1.2.11, Deep Agents 0.7.5입니다. [공식 하위 에이전트 문서](https://docs.langchain.com/oss/python/deepagents/subagents)는 이름 있는 하위 에이전트의 middleware가 부모에서 자동 상속되지 않는다고 설명합니다. 현재 조립은 부모 가드를 spec에 명시하고, 단일 조립 함수가 상속과 도구 권위를 검사합니다.

관측은 기존 self-host Langfuse 경로를 유지합니다. 프레임워크 스킬의 LangSmith 설정 예시는 이 레포의 규약보다 우선하지 않습니다.
