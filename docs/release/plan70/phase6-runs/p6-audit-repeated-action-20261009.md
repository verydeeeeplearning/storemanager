# Phase 6 반복 행동 인계 감사

**상태: 6.3의 새 경로 구현·실제 검증 증거가 필요합니다.**

2026-10-09에 Phase 6 작업 트리의 native 조립과 시험을 읽었습니다. [PLAN_70 6.3](../../../plans/PLAN_70_autonomous_manager_agent.md)은 반복 행동 감지와 한도 초과 시 사람 인계를 요구합니다. [설계 4.5절](../../../design/autonomous-manager-agent-design-20261007.md)의 표 4행은 같은 행동을 세 번째 고르면 사람에게 넘기고 `judge_reassessment` 규칙을 이동하도록 정합니다. 같은 절의 Phase 4 정정은 이 규칙과 기존 폭주 방지의 도구 반복 30회·진전 없는 차례 20회를 명시적으로 구분합니다.

현재 `_drive_manager_agent`는 `RunawayBrakeMiddleware.from_control(context.control)`을 조립합니다. 현재 정책 fixture의 값도 30과 20입니다. 이 일반 제동을 세 번째 행동 인계 규칙의 구현으로 판정할 수 없습니다. `judge_reassessment`의 실제 호출은 옛 `reassess_manager_case.py`에서 찾았으며, native 도구·조립·middleware에는 해당 규칙의 새 소비를 확인하지 못했습니다.

`test_manager_agent_limit_handover.py`는 `SimpleNamespace`로 도구 저장소와 terminal receipt를 만들고 `_handover_after_framework_limit`를 직접 호출합니다. 세 한도 종류가 취소 결과로 변환되는 wrapper 계약은 검사하지만, 실제 모델의 행동 반복을 감지하거나 실제 Case를 인계하는 PG 증거는 아닙니다. `test_manager_agent_composition_pg.py`의 frozen model cap 시험은 모델 상한을 검사하며, 이 별도 반복 행동 계약을 대신하지 않습니다.

통합 담당자에게 다음 완료 증거를 요청했습니다.

- 같은 행동 선택의 식별 기준과 세 번째 선택의 실제 감지 경로
- 조각 재개·재시작·새 입력에서 원래 계획의 반복 행동 보장이 유지되는 증거
- 감지 후 현재 접수자 권한·run lease·Case 버전·서비스 상태를 재확인한 실제 인계
- 같은 트랜잭션의 Case 사건·도구 영수증, 자기 run 중지와 active 재개 약속 0개
- 인계 뒤 provider·도구 재호출이 없고 중복 처리도 없는 실제 그래프·PG 시험

현재 통과한 일반 한도·원자 commit 검사는 유지합니다. 이 감사는 해당 시험의 실패를 새로 선언하지 않으며, 아직 충족하지 못한 별도 요구사항을 기록합니다. 구현과 실제 gate가 끝나면 이 문서에 정확한 파일·명령·종료 결과를 연결합니다. Phase 6 완료 전까지 6.3을 완료로 표시하지 않습니다.
