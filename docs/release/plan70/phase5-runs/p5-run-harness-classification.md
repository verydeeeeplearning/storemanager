# PLAN_70 조립 파일의 Supabase 인벤토리 분류 (2026-10-09)

`test/harness/test_legacy_inventory.py`의 기존 `SUPABASE_SURFACES`에 `src/infrastructure/composition/manager_agent.py`를 `rewire`로 등록했습니다. 새 조립 파일은 `supabase_repo.PostgresStateRepository`를 `RepositoryToolAuditSink`에 실제로 주입합니다. 주석 언급만 있는 `mention`이나 삭제 대상이 아니라, 유지할 runtime·PostgreSQL 감사 경계입니다. 현재 어댑터가 이전될 때 조립 import를 함께 옮겨야 하므로 기존 composition의 `parts.py`·`runtime.py`와 같은 분류를 사용합니다. 센서 예외나 허용 상태를 추가하지 않았습니다.

Supabase 스킬을 먼저 읽고 공식 changelog를 확인했습니다. 이번 수정은 저장소 인벤토리이며 Supabase 기능·스키마·권한을 변경하지 않습니다. 따라서 DB 질의나 advisor·PG·브라우저 실행은 하지 않았습니다.

| 검사 | 실제 명령 | 결과 |
|---|---|---|
| RED | `uv run pytest test/harness/test_legacy_inventory.py::test_every_supabase_surface_is_classified` | 새 manager_agent 조립 파일 미분류로 1 failed, 0.39초, 종료 코드 1 |
| GREEN·분류 경계 | `uv run pytest test/harness/test_legacy_inventory.py -k 'every_supabase_surface_is_classified or a_mention_is_really_only_a_mention'` | 13 passed·10 deselected, 0.30초, 종료 코드 0 |
| lint | `uv run ruff check test/harness/test_legacy_inventory.py` | 통과 |

실제 runtime 조립의 소스는 고치지 않았습니다. 묶음 목표 UI와 생성된 DTO의 단일 타입 출처도 그대로 유지했습니다.
