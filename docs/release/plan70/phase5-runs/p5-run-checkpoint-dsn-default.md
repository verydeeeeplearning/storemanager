# 2026-10-09 체크포인트 PG 시험의 DSN 기본값 수리

`test/integration/test_manager_agent_checkpoint_pg.py`의 세 DSN 읽기가 `os.environ[...]`을 사용해 기본값 규약을 어겼습니다. 변경 전 해당 정적 센서는 이 파일의 28·32·91행을 지목하며 1건 통과·1건 실패했습니다. 실행 시간은 6.88초입니다.

세 곳을 `os.environ.get`으로 바꾸고 `test/conftest.py`와 같은 명시적 기본값을 넣었습니다. admin은 `postgresql://postgres:postgres@127.0.0.1:5433/storeos`, app은 `postgresql://app:app@127.0.0.1:5433/storeos`입니다. 설정된 시험 환경변수는 그대로 우선하며, 운영 DSN이나 hosted 설정은 변경하지 않았습니다. admin 준비와 tenant-bound app saver의 역할 분리도 유지합니다.

변경 후 `test/harness/test_db_test_dsn_always_has_a_default.py`의 두 센서가 8.09초에 통과했습니다. 소유 PG 시험 파일의 ruff도 통과했습니다. DB가 없을 때의 준비·skip 판단은 기존 `pg_admin` fixture가 담당합니다. 이번 작업에서는 실제 PG나 브라우저를 실행하지 않았습니다. 기존 frozen 모델 한도와 adapter 타입 증명 변경은 그대로 두었습니다.
