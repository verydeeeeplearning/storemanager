> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# PLAN68 migration 통합과 main 병합 실행 계획 · 2026-10-04

**Status**: Complete (로컬 main 반영, push 없음)
**Started**: 2026-10-04
**Last Updated**: 2026-10-04

## 개요

2026-10-04 사용자 결정에 따라 미커밋 상태의 PLAN68 산출물과 이전 세션 변경을 로컬 main에 반영한다. 반영 전에 미배포 migration 0139~0153을 파일 2개로 통합하고, 전체 검증 게이트를 다시 실행할 수 있게 복구한다. 또한 실시간 3D 아바타 작업을 PLAN68 계획에 정식 작업으로 추가한다.

### 사용자 결정 (2026-10-04)

| 항목 | 결정 |
|---|---|
| 커밋 범위 | PLAN68 변경과 이전 세션 변경을 주제별 커밋으로 반영한다. `tmp/`와 `docs/biz/미녀와야수짐_본사제안_20260913/`(128MB)은 커밋하지 않고 작업 트리에 그대로 둔다. |
| mixed-item WIP | 정적 오류만 고치고 main에서 제외한다. 작업 트리와 별도 로컬 WIP 브랜치에 보존한다. |
| 원격 반영 | 로컬 main까지만 반영한다. push는 결과 확인 후 별도로 결정한다. |
| 3D 범위 | 실시간 3D 모델을 새 작업 P68-U17로 계획에 추가한다. |

### 성공 기준

- [x] 현재 작업 트리 전체가 로컬 백업 브랜치에 보존된다.
- [x] migration 0139~0153이 파일 2개로 통합되고, 기존 15개 적용 결과와 스키마 덤프가 같다.
- [x] 같은 DB 함수는 통합 파일 안에서 한 번만 정의된다.
- [x] 정적 검사, 전체 pytest(실 PG 포함), 웹 검사·빌드, 보안 시험이 커밋 대상 트리에서 실행되고 결과가 기록된다. 기존 실패 6건과 kp-db 환경 오류 34건은 해소하지 않고 기록했다.
- [x] mixed-item WIP는 main 커밋에 포함되지 않고 작업 트리와 WIP 브랜치에 남는다.
- [x] 로컬 main이 origin/main의 6개 커밋을 포함한 상태로 새 커밋을 갖는다.
- [x] P68-U17이 PLAN_68, 68B, 실행 대장에 공수·의존·인수 조건과 함께 등록된다.

## 사전 확인 결과

- migration 실행기(`scripts/db/migrate_storeos.py`)는 파일 이름과 SHA-256으로 적용 이력을 기록하고, 같은 이름의 체크섬이 바뀌면 실패한다.
- 0139~0154는 synthetic DB(`127.0.0.1:55468`)에만 적용되었고, 이 DB는 테스트 fixture가 매번 다시 만든다. 공용 개발 DB 컨테이너(5433)는 PLAN68 시작 전부터 정지 상태다. 운영 배포 워크플로는 `workflow_dispatch` 전용이다. 따라서 통합으로 체크섬 충돌이 생기는 DB는 없다.
- 소스·시험 코드에서 PLAN68 migration 파일 이름을 참조하는 곳은 없다.
- origin/main에만 있는 커밋 6개는 `.github/workflows` 4개 파일의 버전 갱신이다.
- `ruff check .` 오류 182건은 미추적 빌드 스크립트 4개(`tmp/` 2개, 미녀와야수짐 `.build/` 2개)에서 발생한다.
- 하네스 실패 7건은 종료 고객 문서 삭제가 git에 기록되지 않은 상태(6건)와 PLAN66 증거 1건의 삭제 파일 인용에서 발생한다.

## 단계

### 1단계: 보존

- [x] 별도 index로 현재 작업 트리 전체(`tmp/`, 128MB 폴더 제외)를 `backup/plan68-worktree-20261004` 브랜치에 커밋한다. 작업 트리와 현재 index는 바꾸지 않는다.

### 2단계: 게이트 복구

- [x] `pyproject.toml`의 ruff `extend-exclude`에 커밋하지 않는 빌드 스크립트 경로를 추가한다.
- [x] PLAN66 증거의 삭제 파일 인용을 §8.5 규칙에 따라 정리한다.
- [x] 하네스를 다시 실행해 7건 해소를 확인한다(종료 고객 삭제는 커밋 후 확인).

### 3단계: mixed-item WIP 분리

- [x] WIP 정적 오류(Ruff 22, mypy 1)를 고친다.
- [x] WIP 전용 파일 4개와, 공유 파일 2개(`ports/__init__.py`, `test_manager_message_settlement_pg.py`)의 WIP 부분을 분리해 보관한다.
- [x] 공유 파일 2개를 마지막 검증 지점의 내용으로 되돌린 상태에서 검증한다.

### 4단계: migration 통합

- [x] 0139~0143을 `0139_manager_conversation_foundation.sql`, 0144~0153을 `0140_manager_intent_pipeline.sql`로 합친다. 실행 순서는 유지한다.
- [x] 여러 번 정의된 함수는 첫 정의 위치에 최종 정의 1개만 남긴다. plpgsql 이외 함수는 생성 시점 의존성을 확인한 뒤 같은 규칙을 적용한다.
- [x] 빈 DB 2개에 0001~0138을 적용한 뒤, 하나에는 기존 15개를, 다른 하나에는 통합본 2개를 적용한다. `pg_dump --schema-only` 결과가 같은지 비교한다.
- [x] WIP의 0154는 `0141_manager_mixed_item_results.sql`로 이름을 바꿔 WIP 보관본에 둔다.

### 5단계: 전체 검증

- [x] `uv lock --check`, `ruff check .`, `ruff format --check .`, `mypy`
- [x] 전체 `pytest test`(synthetic PG 연결, PG skip 차단)
- [x] `pnpm run verify:web`, `pnpm --dir web build`
- [x] `pytest -m security`
- [x] 새 실패는 원인을 고친다. 시험을 제외해 숨기지 않는다. 기존 실패는 범위와 사유를 기록한다.

### 6단계: 커밋과 병합

- [x] `plan68/integration` 브랜치를 origin/main 기준으로 만들고 주제별로 커밋한다.
- [x] 로컬 main을 이 브랜치로 fast-forward한다. push하지 않는다.
- [x] WIP 보관본을 작업 트리에 복원하고 `wip/plan68-mixed-item` 브랜치에도 보존한다.
- [x] 인계 문서에 이전 migration 번호와 새 파일의 대응표를 추가한다.

### 7단계: 3D 작업 계획 추가

- [x] PLAN_68 §4·§6·§9·§12, 68B, 실행 대장에 P68-U17(실시간 3D 매니저 아바타)을 추가한다.

## 원본 대응

| 이전 migration(배포 이력 없음) | 통합 후 파일 |
|---|---|
| 0139_agent_conversations, 0140_manager_message_retirement, 0141_manager_events, 0142_manager_responsibility_drafts, 0143_manager_decisions | `0139_manager_conversation_foundation.sql` |
| 0144_manager_intent_drafts, 0145_manager_intent_acceptance, 0146_manager_business_capability, 0147_manager_interpretation_checkpoint, 0148_manager_work_evidence, 0149_manager_plan_results, 0150_manager_input_retention, 0151_manager_completed_review_provenance, 0152_manager_processing_heartbeat, 0153_manager_message_run_requests | `0140_manager_intent_pipeline.sql` |
| 0154_manager_mixed_item_results(WIP, 미적용) | `0141_manager_mixed_item_results.sql`(WIP, main 미포함, `wip/plan68-mixed-item` 브랜치) |

여러 번 정의된 함수 4개의 최종 정의 출처는 다음과 같다. `app.manager_processing_update_guard`는 원본 0152, `app.validate_manager_decision_binding`은 원본 0146, `app.validate_accepted_decision_handoff`는 원본 0151, `app.require_manager_interpretation_claim`은 원본 0150이다. 이전 증거 파일(`evidence/*-candidate.json`)에 기록된 원본 파일 이름과 해시는 당시 기록으로 보존하며 현재 파일을 가리키지 않는다.

원본 15개가 이미 적용된 DB에는 통합본을 그대로 적용할 수 없다. 실행기는 파일 이름으로 이력을 추적하므로 통합본을 새 파일로 인식하고, 이미 있는 테이블 때문에 실패한다. 따라서 그런 DB는 초기화한 뒤 적용해야 한다. 현재 해당하는 DB는 테스트 fixture가 매번 다시 만드는 synthetic DB뿐이다.

## 위험과 대응

| 위험 | 가능성 | 영향 | 대응 |
|---|---|---|---|
| 통합 migration의 의미가 기존과 달라짐 | 중간 | 높음 | 스키마 덤프 비교와 PLAN68 PG 시험 재실행으로 확인한다. 차이가 있으면 통합하지 않은 15개 파일로 되돌린다. |
| 공유 파일에서 WIP 부분 분리 누락 | 중간 | 중간 | WIP 파일을 작업 트리에서 치운 상태에서 전체 시험을 실행해 import 누락을 확인한다. |
| 이전 세션 변경에 검증되지 않은 결함 존재 | 중간 | 중간 | 전체 검증 결과를 기록하고, PLAN68과 무관한 실패는 병합 전에 사용자에게 보고한다. |
| 전체 시험이 synthetic DB를 초기화 | 높음 | 낮음 | 전용 synthetic DB만 사용하고 PG 시험은 한 세션씩 실행한다. |

## 되돌리기

- 1단계 이후 어느 단계에서든 `backup/plan68-worktree-20261004` 브랜치에서 파일을 복원할 수 있다.
- main fast-forward 전까지 main은 바뀌지 않는다. fast-forward 이후에는 `git reset --hard origin/main`이 아니라 백업 브랜치와 비교해 필요한 파일만 복원한다.

## 진행 기록

- 2026-10-04: 계획 작성, 사용자 결정 기록.
- 2026-10-04: 백업 브랜치 `backup/plan68-worktree-20261004` 생성. ruff 제외(루트 `./tmp`, `./docs/biz/*/.build`)와 PLAN66 증거 superseded 표시로 lint 182건·하네스 7건 해소.
- 2026-10-04: mixed-item WIP 정적 오류 수정 후 분리. 공유 파일 2개는 마지막 검증 시점 해시와 일치하는 내용으로 되돌림. WIP는 `wip/plan68-mixed-item` 브랜치와 작업 트리에 보존.
- 2026-10-04: migration 통합. 독립 검증 2회(문장 단위 대조, 카탈로그 22개 범주·새 클러스터 비교)에서 동일. 이동 표시 주석 2곳의 사실 오류(중간 정의를 '이동'으로 표기)를 단순화 검토에서 찾아 수정.
- 2026-10-04: 통합 브랜치 `plan68/integration`에 주제별 커밋 9개를 만든 뒤 로컬 main을 fast-forward. 검증 수치와 남은 실패는 [인계 문서](HANDOFF_next_agent_20261004.md) '병합 후 갱신' 절에 있다.
