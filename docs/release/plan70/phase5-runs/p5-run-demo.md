# PLAN_70 독립 브라우저 시연 준비 (2026-10-09)

새 `storeos_dev_plan70_e2e`를 쓰는 시연 지원을 추가했습니다. 기존 보호 대상 `storeos_dev_plan68_e2e`를 초기화하거나 다시 시드하지 않습니다. 실제 DB 연결, 서버 기동, tick, Playwright는 조정 담당만 실행합니다.

## 1. 구현한 경계

- `scripts/dev/manager_plan70_demo.py`가 정확한 새 DB 이름과 `127.0.0.1`을 확인합니다. query·fragment·다른 DB·hosted 주소를 거부합니다. app과 service 접속 대상이 같은지 확인한 뒤 환경을 정규화합니다.
- 새 시드는 같은 tenant의 합성 매장 2개, 점주·멤버십, 메뉴·매출·과금·예산·런타임 아티팩트를 멱등으로 추가합니다. 원격 데이터·실제 결제·실제 고객 정보는 사용하지 않습니다. DROP, DELETE, 기존 결정 서명 키 추가는 없습니다.
- 새 API는 실제 `PostgresManagerMemoryRepository` 경로와 `PostgresProductApprovalService`를 사용합니다. 대화 준비 상태를 임의 callback으로 참으로 만들지 않습니다. profile과 intake의 실 조립은 조정 담당의 공용 runtime 연결을 사용합니다.
- `Plan70DemoGateway`는 설치된 모델 접합부의 native 도구 형상을 사용합니다. assistant의 호출 ID와 tool 응답 ID를 결속해 초안 제안→답변 도구→종료 순서로 멈춥니다. 고정 모델이라는 문구를 본문·초안에 붙이고 사용량은 합성 추정으로 표시합니다.
- `run_manager_demo.py`는 새 DB에서만 새 gateway/API와 `manager.agent_for`를 사용합니다. 옛 경로의 서명 설정을 새 경로에 기본으로 만들지 않습니다.
- 매니저 조립·driver·tick에 같은 실제 `ActiveRuntimeTracer`를 주입합니다. 기존 `PostgresTrajectoryStore`가 먼저 추적을 저장하고, 합성 시연의 외부 exporter는 명시적으로 비워 둡니다.
- `seed_manager_demo.py`는 새 DB 이름에서만 새 시드로 분기합니다. 표준 개발 tenant·첫 매장·점주의 활성 owner 멤버십을 먼저 확인하고, 없으면 쓰기 전에 멈춥니다. 멤버십의 매장이 첫 매장이거나 NULL인 tenant 전체 점주도 허용합니다. tenant·사용자·owner 역할·active 상태 검사는 유지합니다. 옛 서명·업무 시드로 진입하지 않습니다.
- 같은 새 DB의 시드 트랜잭션에서 기존 `service_principal_id(DEV_TENANT_ID)`를 사용해 서비스 주체가 없을 때만 추가합니다. 현재 자격과 트리거가 만든 감사 기록은 실제 resolver로 확인합니다. 기존 active 주체의 ID·자격은 재사용하고, 철회·감사 불일치·사람 멤버십 충돌은 거부합니다. 기존 주체를 회전하거나 다시 활성화하지 않습니다.

## 2. 실행 준비 명령

아래 명령은 작성했으며 이 작업자가 실행하지 않았습니다. 먼저 조정 담당이 새 DB를 만들고 현재 migration과 checkpointer, 표준 개발 tenant·매장·owner 멤버십을 적용해야 합니다. 공유·운영·옛 브라우저 DB를 대신 넣지 않습니다. 매장 기억 보존 설정 `MANAGER_RETENTION_POLICY_REF`와 `MANAGER_RETENTION_SECONDS`도 같은 시연 환경에 지정합니다.

기본 점주 멤버십은 `tenant_id=DEV_TENANT_ID`, `user_id=DEV_ACTOR_ID`, `role='owner'`, `status='active'`여야 합니다. `store_id=NULL`인 tenant 전체 멤버십 또는 `store_id=DEV_STORE_ID`인 첫 매장 멤버십을 사용할 수 있습니다. tenant 전체 점주에게 기본 시드를 맞추기 위해 별도 매장별 멤버십을 추가할 필요는 없습니다.

서비스 주체 발급에는 위 새 DB의 admin DSN이 필요합니다. app 역할에는 발급 권한이 없습니다. `ON CONFLICT(tenant_id) DO NOTHING`으로 기존 행을 보존하며, `0069` migration의 감사 트리거를 사용합니다. 감사행을 직접 만들거나 트리거를 끄지 않습니다. 기존 주체가 철회되었거나 감사 근거가 맞지 않으면 전체 시드를 중단하고 기존 상태를 유지합니다.

```powershell
$env:APP_ENV = 'dev'
$env:DATABASE_URL = 'postgresql://app:app@127.0.0.1:55468/storeos_dev_plan70_e2e'
$env:STOREOS_SERVICE_DSN = 'postgresql://postgres:postgres@127.0.0.1:55468/storeos_dev_plan70_e2e'
$env:STOREOS_APP_DSN = $env:DATABASE_URL
$env:MANAGER_MESSAGE_MAINTENANCE_DSN = $env:STOREOS_SERVICE_DSN
$env:STOREOS_PHONE_HASH_PEPPER = 'plan70-local-only-pepper-at-least-16-chars'
$env:STOREOS_MANAGER_DEMO_BUSINESS_DATE = '2026-10-09'
$env:PYTHONUTF8 = '1'
uv run --frozen --no-sync python -m scripts.dev.manager_plan70_demo seed $env:STOREOS_SERVICE_DSN
```

API와 tick은 같은 환경을 사용합니다. API를 띄우는 프로세스에 `LOCAL_DEV_API_PORT=8120`을 지정합니다. tick의 반복 횟수와 간격은 실제 새 driver의 처리 시간을 본 뒤 정합니다.

```powershell
uv run --frozen --no-sync python scripts/dev/run_manager_demo.py api
uv run --frozen --no-sync python scripts/dev/run_manager_demo.py tick --loop 0.5 --count 6
```

브라우저 하네스의 guard·기본 DSN·seed 호출은 조정 담당이 새 DB로 연결합니다. 새 지원을 준비한 것만으로 기존 `pnpm run e2e:manager`가 새 DB를 사용하는 것은 아닙니다. 현재 스펙에는 기억의 반려→재승인과 다매장 명시적 선택·같은 요청 재생·선택 변경 거부·결정 없는 접수 복원이 들어 있습니다.

## 3. 실제 확인한 결과

| 검사 | 명령 | 결과 |
|---|---|---|
| RED | `uv run pytest test/unit/test_manager_plan70_demo.py` | 구현 모듈 부재로 수집 오류 1건, 종료 코드 1 |
| GREEN·기존 회귀 | `uv run pytest test/unit/test_manager_plan70_demo.py test/unit/test_manager_demo_guard.py` | 51 passed, 4.11초, 종료 코드 0 |
| 파일별 정적 검사 | 신규 demo module·runner·해당 시험 2개에 `ruff format`와 `ruff check` | 통과 |
| 대화·기억 웹 회귀 | 관련 웹 시험 7개 파일의 `vitest run` | 123 passed, 2.38초, 종료 코드 0 |
| 브라우저 코드 타입 | `pnpm --dir web exec tsc --noEmit -p ../e2e/tsconfig.json` | 종료 코드 0 |
| 표준 시드 선행조건 RED | `uv run pytest test/unit/test_manager_plan70_demo.py -k missing_standard_owner_fixture` | `DID NOT RAISE SystemExit`, 1 failed·14 deselected, 0.91초, 종료 코드 1 |
| tracer·시드 진입점 GREEN | `uv run pytest test/unit/test_manager_plan70_demo.py test/unit/test_manager_demo_guard.py` | 53 passed, 2.64초, 종료 코드 0 |
| 마무리 정적 검사 | demo module·runner·seed 진입점·시험 2개에 `ruff format --check`와 `ruff check` | 통과 |
| tenant 전체 점주 RED | `uv run pytest test/unit/test_manager_plan70_demo.py -k standard_active_owner_bootstrap` | tenant-wide 점주가 잘못 거부되어 1 failed·6 passed·15 deselected, 1.11초, 종료 코드 1 |
| tenant 전체 점주 GREEN | 같은 명령 | 7 passed·15 deselected, 0.69초, 종료 코드 0 |
| 서비스 주체 RED | `uv run pytest test/unit/test_manager_plan70_demo.py -k principal` | helper 부재로 5 failed·23 deselected, 0.52초, 종료 코드 1 |
| 서비스 주체 GREEN | 같은 명령 | 5 passed·23 deselected, 0.23초, 종료 코드 0 |
| 서비스 주체·시드 회귀 | `uv run pytest test/unit/test_manager_plan70_demo.py` | 28 passed, 2.33초, 종료 코드 0 |
| 서비스 주체 타입 검사 | `uv run mypy scripts/dev/manager_plan70_demo.py` | 1개 소스 파일 문제 없음, 종료 코드 0 |

단위 시험은 정확한 대상 거부, 잘못된 service 범위에서 환경 불변, prod 조립 거부, 옛 DB seed 연결 거부, 두 매장의 tenant·점주 결속, 파괴적 SQL 부재, 실제 memory/approval 서비스 주입, worker 준비 callback 대체 부재, native 호출 ID 결속을 확인합니다. 실제 PG seed 성공이나 새 runtime의 전체 실행은 아직 검증하지 않았습니다.

마무리 시험에는 같은 실제 추적기의 세 조립 지점 전달, durable store 사용, 외부 전송 없음, 표준 기본 시드가 없을 때 SQL 쓰기 없음, 새 seed CLI가 옛 서명 경로를 호출하지 않음도 포함했습니다. 브라우저 하네스는 기존 호출인 `python scripts/seed/seed_manager_demo.py <new-db-admin-dsn>`을 그대로 쓸 수 있습니다. 파일 포맷 도중 Windows 파일 매핑 오류가 한 번 있었으며 직접 줄 길이를 고친 뒤 `format --check`와 lint로 확인했습니다.

tenant 전체 점주 회귀 시험은 prerequisite SQL을 메모리 SQLite에서 실제로 평가하고 이후 PostgreSQL 전용 쓰기는 기록만 합니다. NULL 매장·첫 매장 점주 허용, 다른 매장·tenant·사용자·역할과 철회된 멤버십 거부를 확인했습니다. 실제 PostgreSQL 시드 재실행은 조정 담당이 맡으며, 이 작업자는 PG나 시드를 실행하지 않았습니다.

서비스 주체 시험은 실제 current principal resolver를 사용하며 메타데이터 DB 응답만 대체합니다. 없는 주체의 canonical ID 발급, 기존 active 주체 재사용, 철회·감사 불일치·기존 사람 충돌 거부, 아직 발급되지 않은 canonical ID의 사람 충돌을 INSERT 전에 거부하는지 확인했습니다. 원래 부트스트랩 시험에서는 새 helper 호출 여부도 확인합니다. 실제 DB 트리거 감사 생성은 조정 담당의 새 시드 실행에서 검증할 항목입니다. 이 작업자는 PG·브라우저·시드를 실행하지 않았습니다.
