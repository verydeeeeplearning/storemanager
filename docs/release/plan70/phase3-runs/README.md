# PLAN_70 Phase 3 실행 보고

이 폴더는 [PLAN_70](../../../plans/PLAN_70_autonomous_manager_agent.md) Phase 3(결함 처리)를 실행한 기록입니다. 분류 확정 보고는 [phase3-triage](../phase3-triage/)에 있고, 이 폴더에는 그 분류에 따라 결함을 고친 실행 담당 9곳의 결과가 있습니다. 결과에는 항목마다 커밋 해시, 결함을 재현한 시험과 실패 출력, 수정한 `파일:줄`, 실제로 실행한 명령과 통과·실패 수, 계획서에 반영할 내용, 남은 문제가 들어 있습니다.

모든 담당은 [p3-impl-brief.md](p3-impl-brief.md)의 공통 지침을 따랐습니다. 이 지침에는 작업 트리 공유 규칙, 항목 하나의 TDD 절차, PG 시험을 한 담당만 실행한다는 규칙, 결과 파일 형식이 있습니다.

| 파일 | 영역 | 항목 |
|---|---|---|
| [p3-run-py.md](p3-run-py.md) | Python 코드 결함 | D-01, D-07 후속, D-33, D-39, D-05a, D-51, D-19, D-49, D-25 |
| [p3-run-pg.md](p3-run-pg.md) | PG 시험 | D-52, D-54, D-04, Python 묶음의 PG 재실행 |
| [p3-run-web.md](p3-run-web.md) | 웹 코드 결함 | D-28, D-30 |
| [p3-run-docs.md](p3-run-docs.md) | 문서 정정 | D-15, D-17, D-18, D-26, D-32, D-41, D-43, D-48, D-50, P2-1~P2-5 |
| [p3-run-webdoc.md](p3-run-webdoc.md) | 웹 표시와 문서 | D-36과 Q-MA-1, D-42 화면 문구, D-37, D-35, Q-MA-2, 이진 자산 상한 |
| [p3-run-del.md](p3-run-del.md) | 사본·선언 표 삭제 | D-02, D-09, D-14 |
| [p3-run-guard.md](p3-run-guard.md) | 보안 가드와 센서 | D-57, D-13, D-55, D-45, D-42 센서 |
| [p3-run-deploy.md](p3-run-deploy.md) | 배포 설정 | D-56, D-21a, D-38 |
| [p3-run-db2.md](p3-run-db2.md) | DB와 PG | D-22, D-23, D-20, D-03, D-44, 출시 게이트 PG 재실행 |

항목별 결과와 다음 Phase로 넘긴 항목은 PLAN_70 Notes §8.5에 정리했습니다.

옮길 때 바꾼 것은 한 가지입니다. 결과 파일 2곳(`p3-run-py.md`, `p3-run-webdoc.md`)에 있던 메모리 슬러그 표기 4건에서 대괄호를 뺐습니다. 대괄호가 있으면 `test/harness/test_memory_citations_resolve.py`가 이 기록을 인용으로 세어 `docs/agents/memory-index.md`의 인용 수와 어긋나기 때문입니다.

보고서에 적힌 로컬 접속 문자열은 이 PC의 시험용 컨테이너 값입니다. `test/conftest.py`, `deploy/local/`, `.github/workflows/backend-tests.yml`에 이미 있는 로컬 전용 역할과 같고, 운영 자격 증명이 아닙니다.
