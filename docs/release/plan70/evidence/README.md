# PLAN_70 조사 보고서

이 폴더는 [PLAN_70](../../../plans/PLAN_70_autonomous_manager_agent.md)의 근거가 된 조사 보고서 12건을 보관합니다. 보고서는 2026-10-07에 작성했으며, 레포로 옮길 때 본문을 고치지 않았습니다(줄바꿈만 LF로 맞췄습니다).

## 보고서 목록

| 파일 | 조사 질문 | 인용하는 문서 |
|---|---|---|
| `r1-deep-agents-runtime.md` | Deep Agents 실행 경로가 매니저를 올릴 수 있는 상태인지, 막아야 할 틈은 무엇인지 | 설계 §4.2, §4.5, §4.11 |
| `r2-manager-surface.md` | 웹 화면과 API가 매니저 내부 값에 어떻게 결합되어 있는지 | 설계 §4.9 |
| `r3-guarantees.md` | 지금 매니저 코드와 시험이 지키는 제품 보장(P1~P14)과 단계 구조 때문에 생긴 규칙은 무엇인지 | 설계 §2, §4.10 |
| `r4-framework-api.md` | 설치된 LangChain, LangGraph, Deep Agents가 제공하는 API와 한계는 무엇인지 | 설계 §2, §4.3, §4.5, §5 |
| `r5-pipeline-map.md` | 단계 파이프라인의 테이블, 트리거, 코드가 어떻게 연결되어 있는지 | 설계 §4.8 |
| `dc-a1-domain-application.md` | `src/domain/`, `src/application/`의 쓸모없는 코드 | 쓸모없는 코드 목록 |
| `dc-a2-infrastructure.md` | `src/infrastructure/`, `scripts/`의 Python 쓸모없는 코드 | 쓸모없는 코드 목록 |
| `dc-b-endpoints.md` | 백엔드 api 앱 route 296개의 호출처 | 쓸모없는 코드 목록 §5 |
| `dc-c-web.md` | `web/`, `e2e/`의 TS·JS 쓸모없는 코드 | 쓸모없는 코드 목록 |
| `dc-d-flags-staged.md` | 기능 플래그 뒤의 꺼진 코드와 미연결 표시 코드 | 쓸모없는 코드 목록 |
| `dc-e-database.md` | migration 0001~0177의 DB 객체 | 쓸모없는 코드 목록, 설계 §4.3 |
| `dc-g-scripts-tests.md` | `scripts/`와 시험 지원 코드 | 쓸모없는 코드 목록 |

## 읽을 때 주의할 점

- 줄 번호는 조사 시점의 작업 트리(브랜치 `codex/plan68-u05`, 커밋 `4aceec78`와 커밋하지 않은 PLAN68 Phase 5.1 작업) 기준입니다. 따라서 코드가 바뀐 뒤에는 줄 번호가 어긋날 수 있습니다. 커밋하지 않았던 작업은 보존 브랜치 `backup/plan68-round-repin-wip-20261007`에 있습니다.
- 보고서가 언급하는 분석 스크립트(`split.py`, `classify.py`, `r4_probe*.py`, `dcgraph.py`, `deadcode_index.py` 등)는 세션 임시 폴더에서 실행했으며 레포에 포함하지 않았습니다.
- 모든 보고서는 정적 분석입니다. 운영 DB의 행 수, 배포 환경의 플래그 값, 외부 시스템의 호출은 확인하지 않았습니다.
