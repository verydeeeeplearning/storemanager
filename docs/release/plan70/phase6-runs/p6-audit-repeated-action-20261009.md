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

## 공통 판정 규칙 분리

Primary에서 `src/domain/services/manager_action_repetition.py`의 `is_repeated_action(previous, current)`를 만들었습니다. 검증된 행동 서명의 최근 두 값과 현재 값을 그대로 비교합니다. 기존 서명은 행동 종류·도구·대기 조건·누락 입력을 담으며, native 소비자도 설명문·run·tool call의 식별자를 이 서명과 분리해야 합니다. durable 기록과 현재 권한 검사는 소비자가 맡습니다. 기존 `judge_reassessment`도 이 규칙을 사용하며 총 재판단 상한, 오류와 반환 enum은 유지합니다.

RED는 새 모듈이 없는 상태의 import 오류 1건입니다. GREEN은 새 규칙·기존 도메인·기존 재판단 use case 39건이 0.20초에 통과했습니다. 동등한 복원 서명과 네 서명 필드의 변화, 첫 두 선택과 세 번째 선택을 검사합니다. 마지막에 같은 세 시험과 Clean Architecture 센서를 함께 실행해 **46 passed, 2.14초**를 확인했습니다. source 2개 mypy, 변경 Python 3개 Ruff·포맷 검사도 통과했습니다. 명령은 `uv run --frozen --no-sync`를 사용했고 PG 변수는 loopback의 닫힌 포트로 지정했습니다.

이 결과는 공통 규칙과 옛 소비의 회귀 증거입니다. native 선택 witness·조각 및 새 wakeup의 누적·현재 권한 아래 원자 인계·실제 PG/그래프 증거는 통합 담당자가 이어서 연결합니다. 해당 증거가 나오기 전까지 6.3은 미완료입니다.

## 적용 전 경계 검토

새 경로의 조립을 읽고 세 경계를 대조했습니다. 첫째, 설치본 `ToolNode`는 wrapper를 호출한 뒤 원래 handler에서 도구와 인자를 검증합니다. 선택 callback은 wrapper 진입 시점이 아니라 정본 정책 executor의 schema·quota 승인 뒤에 두어야 합니다. 둘째, 조사 도구 객체를 부모와 하위 에이전트가 공유하면 callback도 함께 공유됩니다. 운영 부모의 callback 있는 읽기 도구와 callback 없는 조사 도구를 별도로 조립한 소스를 확인했습니다. 실제 DB의 하위 에이전트 선택 0건은 별도 full composition PG로 검증할 예정입니다.

셋째, private 결과 보존 기한이 운영 Case 기한보다 짧으면 이전 두 선택이 먼저 만료되어 새 wakeup의 반복 감지가 초기화될 수 있었습니다. 새 adapter는 원문 없는 선택 metadata를 원래 승인된 업무 또는 마감 원천의 `operational_expires_at`·`retention_policy_ref`에 맞춥니다. `0190` 후보도 원천의 정확한 기한과 정책 참조를 검사하며, 실제 private 결과·인계 영수증의 짧은 보존 기한은 별도로 유지합니다. `forbidden_actions` 거절도 adapter와 SQL에 명시했습니다. 변경된 소스는 직접 읽어 확인했으며, 짧은 private TTL의 반대대조와 실제 원자 저장은 PG 실행 전입니다.

이 세 경계와 0190 후보의 작성·단위 결과는 Phase 6 완료 증거와 구분합니다. 적용한 SQL은 이후 수정하지 않고, 실제 PG·브라우저·전체 품질 게이트 뒤에 최종 판정합니다.

## 실제 PG 집중 수리 결과

통합 담당자의 전용 로컬 DB 실행과 작업 트리 로그를 직접 대조했습니다. 최초 31건은 0190 함수의 SQL 문법 때문에 setup 오류로 끝나 기능은 실행하지 못했습니다(31 errors, 11.83초). 실제 DB 조회로 전체 rollback과 0190 미적용을 확인한 뒤 괄호 문법을 수리했습니다. 두 번째 실행은 0190을 성공 적용하고 **26 passed·5 failed, 226.39초**로 끝났습니다. 0190의 적용 파일 SHA256은 `92B4559EA1662BE55F72440F4CA002E8481EEA7FE76F1D520BBCB11AA8DE052E`이며 이후 수정하지 않습니다.

남은 오류 종류·dict row·정본 취소 상태와 full composition 시험 예산을 수리한 후보의 집중 재실행은 **5 passed, 71.62초**입니다. 실제 매니저 조립의 grant/margin 조사 child 조회를 부모 선택에서 제외하고, 부모 세 번째 선택의 원래 handler 0회, 실제 인계·자기 실행 중지·약속 0개·PG checkpoint 종료와 callback/감사 결속을 확인했습니다. 짧은 private 결과 기한이 지나도 운영 선택 이력을 유지하는 대조와 terminal 응답 재생·실제 outer 취소 전이도 통과했습니다. 로그는 작업 트리의 `tmp/plan70-p6-choice-focus3-20261009.log`입니다.

서로 다른 후보의 26건과 5건을 합산해 전체 통과로 표시하지 않습니다. 같은 최종 후보의 전체 Phase 6 PG 묶음·named 브라우저 흐름·전체 품질 게이트와 요구사항 감사가 남아 있으며, Phase 6 완료 전까지 체크박스는 미완료로 유지합니다.
