# PLAN_70 Phase 2 삭제 명세

이 폴더는 [PLAN_70](../../../plans/PLAN_70_autonomous_manager_agent.md) Phase 2(쓸모없는 코드 제거)의 삭제 명세 6건을 보관합니다. 명세는 2026-10-07에 HEAD `79001c46` 기준으로 작성했습니다. 작성 중에는 레포를 수정하지 않았고, 시험과 DB도 실행하지 않았습니다.

| 파일 | 영역 | 근거 보고서 |
|---|---|---|
| `p2-manifest-a1.md` | `src/domain/`, `src/application/` | `../evidence/dc-a1-domain-application.md` |
| `p2-manifest-a2.md` | `src/infrastructure/`, `scripts/`의 Python | `../evidence/dc-a2-infrastructure.md` |
| `p2-manifest-web.md` | `web/`, `e2e/` | `../evidence/dc-c-web.md` |
| `p2-manifest-dg.md` | 기능 플래그, `scripts/`, 시험 지원 코드 | `../evidence/dc-d-flags-staged.md`, `../evidence/dc-g-scripts-tests.md` |
| `p2-manifest-db.md` | migration의 DB 객체와 DROP migration 초안 | `../evidence/dc-e-database.md` |
| `p2-manifest-routes.md` | 화면 없는 API 13묶음 | `../evidence/dc-b-endpoints.md` |

## 읽을 때 주의할 점

- 줄 번호는 HEAD `79001c46` 기준입니다. Phase 2의 묶음을 하나씩 지울 때마다 다음 묶음의 줄 번호가 어긋나므로, 지우기 직전에 다시 검색합니다.
- 명세가 언급하는 분석 스크립트(`a2tmp/indep.py`, `bff_counts.py` 등)는 세션 임시 폴더에서 실행했으며 레포에 포함하지 않았습니다.
- 명세의 '시험 명령'은 작성 중에 실행하지 않은 명령입니다. 실행 결과는 PLAN_70의 Notes에 기록합니다.
- 각 명세의 사용자 결정은 PLAN_70 Phase 2의 2.0 표(P2-Q1~P2-Q10)로 모았습니다.
