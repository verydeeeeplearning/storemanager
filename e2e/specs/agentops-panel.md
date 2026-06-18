# Spec: agentops-panel — Phase 1 최소 AgentOps 패널

> 상태: **계획 스텁** (앱 미구현). 실제 selector는 앱 생성 후 `/e2e-gen`이 라이브 검증.
> 정렬: **PLAN_23 Phase 1** · PLAN_25 W8A · PLAN_27 runtime contract.

## Flow
- id: `agentops-panel` / 시작 경로: `/ops/runs/:run_id`
- 한 줄: run status와 approval queue가 runtime identity를 보여준다.

## 기대결과
- `run_id`, `trace_id`, `termination_reason`이 표시된다.
- approval queue 항목은 approve/edit/reject 액션을 제공한다.
- cost/quality summary는 raw trace가 아니라 redacted summary와 source reference만 노출한다.
