# C02·C06 독립 기반 구현 — 2026-10-10

위치: C:/Users/aquap/.codex/worktrees/plan71-adlc-foundation/내 가게 매니저 (F). 기준HEAD e036b9b1575cd2786ac126712387906d92522945에서 분리했습니다. W의 P6 미커밋 후보에는 아직 통합하지 않았습니다.

## 구현한 범위

- `src/domain/interfaces/ports/feature_evaluation.py`: 불변 후보·사례·관측 계약,내용 digest와 고정 pin,필수 oracle 및 실행 범위 판정.
- `src/infrastructure/evaluation/feature_registry.py`:71개 항목/165개 원문 대응 검증,142개 최소 설계 슬롯과 명시적으로 등록한 추가 사례.
- `src/infrastructure/evaluation/application_scenarios.py`: 검토된 executor와 인증된 fixture resolver 계약을 소비하는 로컬 실행 접합부. 미지원/미확인/누락은 통과로 만들지 않습니다.
- `test/unit/evaluation/test_feature_evaluation.py`, `test_application_scenarios.py`: 후보·사례 변조,권한·범위,missing/UNKNOWN,등록·중복·실행 지원 구분.

독립 검토에서 sdk_semantic이 실제 효과를 주장할 수 있는 문제를 찾았습니다. DTO에서도 해당 조합을 거절하고,실제 제품 PG 흐름은 isolated_application 범위로 구분했습니다. 이는 **보고된 증거의 범위 검사**이며 실행 환경의 권한·sandbox 격리 구현은 아직 아닙니다.

## 실제 검증

GPT-6.1 Sol 구현자가 F에서 기존 M의 .venv를 UV_PROJECT_ENVIRONMENT로 사용했습니다. `uv run --frozen --no-sync`와 닫힌 loopback PG DSN을 사용했고 DB/model/cloud/install은 실행하지 않았습니다.

- 최초 RED: 아직 없는 계약/runner 모듈 때문에 실패.
- 범위 수리 RED:2 failed·1 passed.
- 최종 `pytest test/unit/evaluation/test_feature_evaluation.py test/unit/evaluation/test_application_scenarios.py test/harness/test_clean_arch_boundaries.py --tb=short`: **26 passed·0.80초**.
- 변경5개 파일 Ruff 통과,소스3개 파일 `mypy --follow-imports=silent` 통과.
- 독립 읽기 전용 재검토: 지적된 P2 해결,이 한정 범위 내 추가 blocking finding 없음.

## 공통 포트 연결 후 추가 검증

F의 `src/domain/interfaces/ports/__init__.py`에 DTO4개,실행 범위/상태 alias,기능 평가 전용 validator alias를 재수출했습니다. 새 infrastructure 소비자는 공통 ports 패키지에서 가져옵니다. `test/unit/domain/test_runtime_contracts.py`에 정확한 필드·불변성과 범위 값을 고정했습니다.

패키지 미재수출 RED 뒤,새 평가 시험·전체 runtime_contracts sentinel·clean-architecture를 함께 실행해 **74 passed·1.16초**였습니다. 변경7개 파일 Ruff와 소스4개 파일 mypy도 통과했습니다. W 통합 전 F에서 얻은 증거입니다.

## 남은 연결

후속으로 F에 실제 매니저 접수 시나리오 adapter와 단위/실제 PG 시험을 추가했습니다. 전용 격리 DB의 실제 PG 로그는 3 passed·21.06초·exit 0입니다. 합성 자료·scripted provider에서 정상 접수, 사람 확인 재생, 원래 권한 회수 거절을 확인한 좁은 범위입니다. 원래 142개 설계 슬롯의 통과나 실모델 품질로 합산하지 않습니다. 파일·DB·시험 범위는 [최신 인계 기준선 §4](claude-handoff-baseline-20261010.md#4-f의-c02c06-부분-구현)를 따릅니다.

W 통합, 다른 기능 executor, 내구 증거 저장, SDK 평가·기존 승격 gate mapping이 남았습니다. C02/C06 전체 완료로 표시하지 않습니다. F의 코드는 미커밋 상태로 보존합니다.
