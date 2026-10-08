# PLAN_70 Phase 4 사전 조사 보고

이 폴더는 [PLAN_70](../../../plans/PLAN_70_autonomous_manager_agent.md) Phase 4(에이전트 실행 경로의 틈 막기)를 시작하기 전에 HEAD `3c74f1bd`에서 한 읽기 전용 조사 결과입니다. 질문 하나를 조사 담당 하나가 맡았고, 공통 지침은 [p4-recon-brief.md](p4-recon-brief.md)에 있습니다. 조사 담당은 파일을 고치지 않았고 시험 스위트를 실행하지 않았습니다. 다만 설치본(LangChain 1.3.15, LangGraph 1.2.11, deepagents 0.7.5)의 동작은 짧은 프로브로 직접 실행해 확인했습니다.

| 파일 | 질문 | 계획서 항목 |
|---|---|---|
| [p4-recon-budget.md](p4-recon-budget.md) | `/tick` 에이전트 경로의 예산 원장 | 4.1, 4.6 |
| [p4-recon-subagents.md](p4-recon-subagents.md) | general-purpose 하위 에이전트와 하위 에이전트 상속 | 4.2, 4.7, 4.12 |
| [p4-recon-store.md](p4-recon-store.md) | 매장 ID 없는 run | 4.3, 4.8 |
| [p4-recon-stop.md](p4-recon-stop.md) | 그래프 실행 중 중지 요청 | 4.4, 4.9 |
| [p4-recon-limits.md](p4-recon-limits.md) | 실행 한도, `max_no_progress_turns`(D-15), 게이트웨이 우회 센서(D-53) | 4.5, 4.10, 4.13 |
| [p4-recon-effects.md](p4-recon-effects.md) | 외부 효과 등록부(A6), `Outbox`(D-55), `PolicyProviderPort` | 4.11, 4.14 |

조사 결과로 정한 내용은 PLAN_70 Phase 4의 4.0절에 있습니다.
