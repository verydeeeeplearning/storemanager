# PLAN_70 Phase 4 실행 보고

이 폴더는 [PLAN_70](../../../plans/PLAN_70_autonomous_manager_agent.md) Phase 4(에이전트 실행 경로의 틈 막기)를 실행한 기록입니다. 사전 조사 보고는 [phase4-recon](../phase4-recon/)에 있고, 이 폴더에는 그 조사와 PLAN_70 4.0절의 결정에 따라 코드를 고친 실행 담당 5곳의 결과가 있습니다. 결과에는 항목마다 커밋 해시, 결함을 재현한 시험과 실패 출력, 수정한 위치, 변이 확인, 실제로 실행한 명령과 통과·실패 수, 계획서에 반영할 내용, 남은 문제가 들어 있습니다.

모든 담당은 [p4-impl-brief.md](p4-impl-brief.md)의 공통 지침을 따랐습니다. 이 지침에는 작업 트리 공유 규칙, 공용 파일 잠금, 항목 하나의 TDD 절차, PG 시험을 한 담당만 실행한다는 규칙, 결과 파일 형식이 있습니다.

| 파일 | 담당 | 항목 |
|---|---|---|
| [p4-run-graph.md](p4-run-graph.md) | 그래프 1차 | 4.2와 4.7(general-purpose 하위 에이전트 끄기), 4.3과 4.8(매장 없는 run 거부), 4.4와 4.9(실행 확인 middleware) |
| [p4-run-registry.md](p4-run-registry.md) | 등록부 | 4.11(외부 효과 등록부), 4.13(게이트웨이 우회 센서), 4.14(D-55, `PolicyProviderPort`) |
| [p4-run-budget.md](p4-run-budget.md) | 예산 | 4.1과 4.6(durable 예산 원장 연결), 4.16(운영 기동 거부), 41개 파일과 매니저 66개 파일의 PG 재실행 |
| [p4-run-graph2.md](p4-run-graph2.md) | 그래프 2차 | 4.12와 4.12a(하위 에이전트 상속과 봉인), 4.5, 4.10, 4.15, 4.17(실행 한도와 폭주 제동), 독립 검증 2개 |
| [p4-run-subcap.md](p4-run-subcap.md) | 하위 에이전트 상한 | 하위 에이전트 모델 호출 상한을 20회로 낮춤(사용자 결정) |

하위 에이전트 상한 담당은 항목 1(`bb773ce7`)을 커밋한 뒤 사용자가 중지했습니다. 따라서 이 담당의 결과 파일에서 항목 2(원장 합산 PG 시험)와 3절 이후는 '진행 중' 또는 '진행 전'으로 남아 있습니다. 확인하지 못한 원장 합산은 PLAN_70 Notes 8.8절에 Phase 5 착수 전 확인 항목으로 올렸습니다.

항목별 결과와 게이트 실행 결과는 PLAN_70 Notes 8.7절에, 다음 Phase로 넘긴 항목은 8.8절에 정리했습니다.

옮길 때 바꾼 것은 한 가지입니다. `p4-run-registry.md`에 있던 메모리 슬러그 표기 1건에서 대괄호를 뺐습니다. 대괄호가 있으면 `test/harness/test_memory_citations_resolve.py`가 이 기록을 인용으로 세어 `docs/agents/memory-index.md`의 인용 수와 어긋나기 때문입니다.

결과 파일에 나오는 `scratchpad/plan70/...` 경로는 실행 당시 담당이 쓴 임시 폴더이며 레포에 없습니다. 공통 지침에 적힌 로컬 접속 문자열은 이 PC의 시험용 컨테이너 값입니다. `test/conftest.py`, `deploy/local/`, `.github/workflows/backend-tests.yml`에 이미 있는 로컬 전용 역할과 같고, 운영 자격 증명이 아닙니다.
