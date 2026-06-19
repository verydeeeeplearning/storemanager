---
description: 다음 구현 작업을 결정론적으로 찾는다 (PLAN_00 Blocking → PLAN_25 포인터 → 남은 RED → 다음 한 걸음).
---
범위: $ARGUMENTS  (비어 있으면 전체; PLAN/capability 약칭이면 그 범위로 한정)

추측하지 말고 아래를 순서대로 실행해 보고한다. 각 항목에 [결정론]/[LLM] 표기.

1. **[결정론] 차단 게이트**: `grep -nE "Blocking" docs/plans/PLAN_00_index.md` → `gate_status=Blocking` 행의 `blocking_gate`/`next_action`을 보고한다.
2. **[LLM] 현재 포인터**: `docs/plans/PLAN_25_phase1_wbs.md` 상단 `▶ 다음 실행 작업` + §3 현재 주차 미완 작업을 읽어 보고한다. 순서는 `PLAN_00 §6` 종속 그래프를 따른다.
3. **[결정론] 남은 RED**: `pytest -m awaiting_impl --collect-only -q` 로 남은 스텁을 집계한다. ⚠️ 전부 green이어도 완료가 아니다(awaiting_impl 자동 skip).
4. **[LLM] 다음 한 걸음**: 대상 `PLAN_NN` Phase의 RED 테스트 경로 → GREEN 구현 파일을 `docs/HARNESS_PROTOCOL.md §1`에 따라 매핑해 제시한다.

작업 규약 정본은 `docs/HARNESS_PROTOCOL.md`. 라우팅·요약만 하고 구현 강제는 `/gate`·test가 한다.
