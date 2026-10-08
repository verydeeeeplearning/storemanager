# PLAN_70 Phase 2 실행 보고

이 폴더는 [PLAN_70](../../../plans/PLAN_70_autonomous_manager_agent.md) Phase 2(쓸모없는 코드 제거)를 실행한 기록입니다. 각 실행 담당이 [삭제 명세](../phase2-manifests/)의 묶음을 처리하면서 묶음마다 결과를 적었습니다. 결과에는 커밋 해시, 지운 파일과 심볼, 옮긴 시험, 고친 센서, 실제로 실행한 명령과 통과·실패 수, 유지로 바뀐 항목이 들어 있습니다.

모든 담당은 [p2-impl-brief.md](p2-impl-brief.md)의 공통 지침을 따랐습니다. 이 지침에는 작업 트리 공유 규칙, 묶음 하나의 TDD 절차, 지우지 않는 항목, 사용자 결정 P2-Q1~Q10이 있습니다.

| 파일 | 영역 | 묶음 |
|---|---|---|
| [p2-run-web.md](p2-run-web.md) | 웹·e2e | W1~W6 |
| [p2-run-web-gs.md](p2-run-web-gs.md) | 구 `[surface]` 표면 정리 | GS-P1~GS-P4, GS-1~GS-6 |
| [p2-run-pa.md](p2-run-pa.md) | 도메인·애플리케이션 | C1a, C1b, C2, C4, C5 |
| [p2-run-pb.md](p2-run-pb.md) | 도메인·애플리케이션(보안 불변식 이관 포함) | C7a, C1c, C3, C6, C7b |
| [p2-run-pc.md](p2-run-pc.md) | 도메인·애플리케이션, 인프라 일부 | C8a~C13, B7b, B7c |
| [p2-run-pd1.md](p2-run-pd1.md) | 인프라·스크립트 Python | P-a, B1~B6h, B7a |
| [p2-run-pd2.md](p2-run-pd2.md) | 인프라·스크립트 Python, 고아 정리 | P-b, B6i, B7e~B7p(B7j·B7o는 보류), 고아 정리 1·2 |
| [p2-run-dg.md](p2-run-dg.md) | 플래그·scripts·시험 지원 | DG-1~DG-9 |
| [p2-run-db.md](p2-run-db.md) | DB 객체 | DB-0(행 수 확인), DB-2, DB-3 (migration 0177) |
| [p2-run-routes.md](p2-run-routes.md) | 화면 없는 API | R1~R4 |
| [p2-followups.md](p2-followups.md) | 실행 중에 모은 후속 항목 | 전체 |

후속 항목 중 다음 Phase로 넘긴 것은 PLAN_70 Notes §8.4에 정리했습니다.

보고서에 적힌 로컬 접속 문자열은 이 PC의 시험용 컨테이너 값입니다. `test/conftest.py`, `deploy/local/`, `.github/workflows/backend-tests.yml`에 이미 있는 로컬 전용 역할과 같고, 운영 자격 증명이 아닙니다.
