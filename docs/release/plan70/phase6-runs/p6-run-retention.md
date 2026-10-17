# Phase 6 비공개 기록의 독립 보존 정리

2026-10-09에 Phase 6 워크트리에서 구현했습니다. 원래 작업 폴더는 수정하지 않았습니다.

## 구현

비공개 결과·Case 질문·사람 확인 기록의 물리 삭제를 매니저의 `native_due_pass`에서 `/tick` 유지보수로 옮겼습니다. 매니저 실행 플래그가 꺼져 있거나 메시지 worker 설정이 없어도, 기본 운영 조립인 `driver=None`에서 세 정리 callback을 연결합니다. 모델이나 사람 권한을 만들거나 조회하지 않습니다. 기존 매장 기억의 정리 배선은 유지했습니다.

새 경량 `PostgresManagerPrivateRetention`은 기존 `app.purge_manager_operational_outputs`, `app.purge_manager_agent_case_notes`, `app.purge_manager_human_attestations`를 재사용합니다. 종류마다 별도 앱 DB 연결·트랜잭션에 테넌트 GUC를 적용하고, 기본 한도는 각 250건입니다. 명시한 batch는 1~1,000의 정수만 허용합니다. 실제 만료 판단과 삭제 권한은 기존 DB 함수가 강제합니다. 원천·도구 영수증·Case·승인 기록을 삭제하거나 변경하지 않습니다.

tick 보고서는 `manager_output_expired`, `manager_note_expired`, `manager_attestation_expired`에 삭제 건수를 구분합니다. 각각의 `*_retention_configured`와 `*_errors`도 제공합니다. 한 정리가 실패해도 다른 정리를 계속하며, 전체 `errors`에는 `manager-{종류}-retention:{tenant_id}`를 남깁니다. 예외 본문과 비공개 내용은 보고서나 로그에 싣지 않습니다. DB 함수가 미설치되었거나 실행에 실패하면 정리 오류로 보고하며, 정상 삭제로 꾸미지 않습니다.

원천·결과·사람 확인 어댑터와 0186~0188 마이그레이션은 수정하지 않았습니다. 새 환경변수나 포트도 추가하지 않았습니다.

## 실제 검증

모든 Python 명령은 PG 환경변수를 제거하고 `PYTHONUTF8=1`로 실행했습니다. `uv run --frozen --no-sync`를 사용했습니다.

- RED: `pytest test/unit/runtime/test_manager_private_retention.py -k 'private_artifacts or one_private or default_production' --tb=short -q`가 7건 실패했습니다. 유지보수 callback 부재와 운영 보고서의 구성 필드 부재를 확인했습니다.
- GREEN: `pytest test/unit/runtime/test_manager_private_retention.py test/unit/runtime/test_tick_maintenance.py test/unit/runtime/test_manager_message_tick_composition.py test/unit/runtime/test_checkpoint_retention_composition.py test/unit/infrastructure/test_manager_agent_composition.py --tb=short -q`가 33건 통과했습니다. 신규 12건은 종류별 집계·실패 격리, unset/false/true 플래그와 worker 미구성 상태의 실제 기본 운영 배선, 세 SQL 함수의 별도 테넌트 트랜잭션, batch 제한을 검사합니다.
- `mypy src/infrastructure/runtime/tick_maintenance.py src/infrastructure/composition/runtime.py src/infrastructure/composition/manager_agent.py src/infrastructure/persistence/manager_private_retention.py --no-incremental`이 소스 4개에서 통과했습니다.
- 해당 소스 4개와 신규 단위·PG 파일 2개의 `ruff check`, `ruff format --check`가 통과했습니다.
- `pytest test/harness/test_clean_arch_boundaries.py test/harness/test_legacy_inventory.py -k 'every_supabase_surface_is_classified or test_domain or test_application' --tb=short -q`가 3건 통과했습니다.
- `pytest test/harness/test_declared_surface_has_a_runtime_path.py -k port test/harness/test_clean_arch_boundaries.py --tb=short -q`가 13건 통과했습니다. 새 domain Protocol은 만들지 않았습니다. 기존 유지보수의 `Callable[[str], int]` 계약에 실제 bound 메서드를 대입하며, mypy가 이 대입을 검사합니다. 운영 조립 시험은 이름 확인에 그치지 않고 실제 어댑터를 거쳐 각 SQL 함수 호출까지 확인합니다. 포트·레이어 센서의 예외나 미구현 등록부를 늘리지 않았습니다.
- `pytest test/integration/test_manager_private_retention_pg.py --collect-only -q`로 PG 9건을 수집했습니다. PG는 실행하지 않았습니다.

## 작성한 PG 회귀와 남은 확인

새 PG 시험은 실제 native CHECK 접수·현재 run·결과 writer로 두 결과를 기록한 뒤, 원래 접수의 선언된 보존 기한이 자연 만료되면 1건씩 삭제하는지 검사합니다. 다른 테넌트 scope와 아직 살아 있는 결과는 삭제하지 않습니다. 별도의 시험은 실제 `ask_owner`로 만든 질문을 점주 권한 철회 뒤에도 만료 시 물리 삭제하며 원래 도구 영수증을 유지하는지, 실제 사람 확인을 worker 없이 만료 삭제하는지 검사합니다. DB 함수의 다른 테넌트 인자와 한도 초과 거부도 작성했습니다. 비공개 행의 immutable 시각을 고치지 않습니다.

PG·브라우저·DDL·시드·커밋은 실행하지 않았습니다. 물리 삭제와 실제 앱 DB 역할의 권한 경계는 coordinator가 0188 적용 후 이 PG 파일을 단독 실행해 확인해야 합니다. 이는 새 시험의 작성·수집 결과이며 실제 PG 통과 기록은 아닙니다.
