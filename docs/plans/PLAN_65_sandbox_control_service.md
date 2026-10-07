# PLAN_65 · 샌드박스 제어 서비스

| 항목 | 내용 |
|---|---|
| 상태 | Draft · Phase 1 착수 (2026-09-06) |
| 소유 | 코드 실행 표면(원격 샌드박스)의 **서버 쪽** |
| 근거 | D63-05(실행 엔진 = Cloud Run Job) · `REMAINING_WORK_20260903` 그룹 3 · `REMAINING_WORK_20260906` gcp-deploy-8·secret-10 |
| 선행 | 없음 (코드 작업은 GCP 없이 진행 가능. 배포만 GCP 에 종속) |

---

## 1. 왜 이것이 출시를 막는가

배포 워크플로가 `SANDBOX_ENABLED=true` 를 **고정**으로 싣고
(`backend-deploy.yml`), 배포 센서가 그 문자열을 단언한다
(`test_backend_deploy_workflow.py`). 그런데 그 값이 가리킬 제어 서비스가 없고 시크릿
`sandbox-control-endpoint` 도 비어 있어, api·worker 조립이 첫 줄에서 거부된다.

🔴 **끄는 것으로 우회하지 않는다.** `SANDBOX_ENABLED=false` 로 내리면 도구 실행 표면이
사라지고, 그 부재는 *"기능이 없다"* 가 아니라 *"에이전트가 아무 일도 하지 않는다"* 로
나타난다. 그 상태는 화면에서 정상과 구별되지 않는다.

## 2. 계약은 이미 추출돼 있다 — 그것이 이 계획의 출발점이다

클라이언트(`src/infrastructure/sandbox/remote.py`, 1,406줄)가 서버의 명세다. 그리고
`test/unit/sandbox/test_remote_sandbox.py` 의 `FakeClient` 가 **그 명세의 실행 가능한
모델**이다. 응답 필드, 참조 형식, phase 전이가 전부 거기 있다.

### 2.1 엔드포인트 다섯

| 메서드·경로 | 뜻 |
|---|---|
| `POST /v1/workspaces` | 작업공간 생성 → `workspace_id` |
| `POST /v1/workspaces/{workspace_id}/execute` | 실행 → `exit_code`·`stdout_ref`·`stderr_ref`·`artifact_refs` |
| `DELETE /v1/workspaces/{workspace_id}` · `/v1/workspaces/by-request/{request_id}` | 철거 → `teardown_ref` |
| `GET /v1/executions/by-request/{request_id}` | 복구 조회 → `phase` + 위 값들 |
| 상태 확인 경로(설정 가능) | `readiness_probe` 가 부른다 |

### 2.2 권위 되울림 — 이 계약의 중심

모든 응답은 `api_version`·`tenant_id`·`run_id`·`request_id`·`request_digest` 를 **요청과
같은 값으로** 되돌려줘야 한다. 하나라도 다르면 클라이언트가
`sandbox_recovery_authority_mismatch` 로 거부한다.

🔒 이것은 형식 검사가 아니라 **혼선 방지**다. 되울림이 없으면 다른 테넌트의 실행 결과를
받고도 그것을 알 수 없다. 클라이언트가 이미 그렇게 설계돼 있으므로 서버가 이 규약을 깨면
전 경로가 조용히 잘못된 답을 준다.

### 2.3 phase 다섯

`not_found` → `created` → `executing` → `executed` → `torn_down`. 복구 조회는 **효과를
재생하기 전에** 이 원장을 읽는다. 즉 원장이 서버의 정본이고, 멱등성은 여기서 나온다.

### 2.4 출력은 응답에 싣지 않는다

`stdout_ref`·`stderr_ref`·`artifact_refs` 는 전부 **참조**다
(`artifact:sandbox:{tenant_id}/agent-runs/{run_id}/…`). 실물은 GCS 에 있다. 클라이언트가
응답 크기에 상한을 걸고 있으므로(`_bounded_response_bytes`) 인라인 출력은 계약 위반이다.

## 3. Phase 분할

### Phase 1 — 계약을 실행 가능한 형태로 고정한다 (RED)

**목표** 진짜 클라이언트가 진짜 서버(ASGI)를 향해 돌면서, `FakeClient` 가 통과시키던 것과
**같은 것**을 통과시키는지 재는 대조 스위트.

- RED: `test/integration/test_sandbox_control_contract.py` — `httpx.ASGITransport` 로 실
  클라이언트를 실 앱에 꽂는다. 처음에는 앱이 없으므로 전부 빨갛다.
- 🔒 **`FakeClient` 를 지우지 않는다.** 그것은 단위 층의 빠른 대역이고, 새 스위트는 실물
  대조다. 둘이 같은 것을 주장하는지는 새 스위트가 `FakeClient` 와 **같은 시나리오
  목록**을 돌아서 보인다.

### Phase 2 — 원장 포트와 다섯 엔드포인트 (GREEN)

- `src/infrastructure/api/sandbox_control.py` — FastAPI 앱.
- 요청 원장 **포트**. `request_id` 유일, phase 전이만 허용, 되울림 값은 원장에서 읽는다.
- 🔴 원장이 없으면 멱등성이 없다. 재시도가 두 번째 실행을 만든다.

🔴 **2026-09-06 정정 — 내구 원장(PG)은 Phase 3 으로 옮겼다.** 이 단계가 만든 것은 포트와
`InMemorySandboxControlLedger` 이고, 그것은 인스턴스가 둘이면 원장도 둘이라 멱등성이 (2026-10-07 PLAN_70 B5: `InMemorySandboxControlLedger` 는 시험 대역이 되어 `test/support/sandbox_control_ledger.py` 로 옮겼다)
사라진다. 옮긴 이유는 내구 원장이 마이그레이션·RLS·연결 팩토리를 함께 요구해서 실행 엔진과
같은 묶음이 되기 때문이다. 그때까지 이 서비스는 **단일 인스턴스로만** 배포할 수 있다.

### Phase 3 — 내구 원장과 실행 엔진

- 내구 원장(PG): 테넌트 스코프 테이블 + RLS, phase 전이를 한 문장으로 원자화한다.
- Cloud Run Job 트리거, 완료 대기, stdout/stderr/산출물을 GCS 로 올리고 참조를 원장에 적는다.
- 🔒 로컬에서는 같은 포트 뒤에 프로세스 실행기를 둔다. 그래야 GCP 없이 관통 검증이 된다.

### Phase 4 — Terraform 배선과 배포 계약

- Cloud Run 서비스 하나 + Job 하나 + 시크릿 `sandbox-control-endpoint`.
- `SANDBOX_CONTROL_CREDENTIAL_REF` 등 파생 불가 변수 다섯을 `emit_github_variables.py`
  등재에서 내린다.

## 4. 이 계획이 하지 않는 것

- **샌드박스 정책값을 정하지 않는다.** `SANDBOX_EXECUTION_PROFILES_JSON` 이 요구하는 한도는
  운영자가 정한다. 이 서비스는 `_validate_limits` 가 서버 최대치를 넘는 요청을
  `sandbox_limits_exceed_server_maximum` 로 거절하는 규약만 구현한다.
- **MCP 를 열지 않는다.** `MCP_ENABLED` 는 PLAN_45 Phase 5 가 소유한다.

## 5. 진행

- Phase 1: **완료** (2026-09-06). `test/integration/test_sandbox_control_contract.py` 가
  실 클라이언트를 실 앱에 연결하고 계약 시나리오 4건을 세웠다.
- Phase 2: **완료** (2026-09-06). `src/infrastructure/api/sandbox_control.py` 가 원장과
  다섯 엔드포인트를 구현하고, Phase 1 의 RED 4건이 GREEN 으로 넘어갔다.
- Phase 3: **완료** (2026-09-06). 내구 원장(마이그레이션 0107)·실행 엔진 둘·조립·진입점.
  `test/unit/sandbox/`(26건), `test/unit/api/test_sandbox_control_entrypoint.py`(17건),
  `test/security/test_sandbox_control_ledger_rls.py` 가 이 단계를 잰다.
- Phase 4: **완료** (2026-09-06). 러너 스크립트·Terraform 선언(서비스 1·Job 1·신원 2·
  버킷 1·시크릿 2)·배포 워크플로 배선·변수 파생. `test/unit/sandbox/test_sandbox_runner.py`
  (11건)와 `test/unit/deploy/`(418건)가 이 단계를 잰다.

### 5.1 Phase 1 이 남긴 것

⚠️ **`httpx.ASGITransport` 는 동기 클라이언트에 꽂히지 않는다**(비동기 전용이라
`__enter__` 가 없다. 실측 2026-09-06). 그래서 같은 일을 하는 `fastapi.testclient.TestClient`
를 쓴다. 그것도 `httpx.Client` 의 하위 클래스이므로 요청·응답 직렬화는 실물이며, 다만
소켓을 지나지 않으므로 이 스위트가 재는 범위는 **앱 경계까지**다.

⚠️ **앱 임포트를 모듈 수준에서 하면 안 된다.** `_build_app()` 안에서 늦게 임포트하는
이유는, 모듈 수준 임포트가 수집 단계에서 `ImportError` 를 내고 그것은 skip 이 아니라
**오류**이기 때문이다. 마커는 오류를 막아 주지 못한다.

### 5.2 Phase 2 가 정한 것

**원장이 되울림의 출처다.** 조회 응답은 요청 헤더가 아니라 **원장에 적힌 값**을
되돌려준다. 따라서 같은 `request_id` 를 다른 내용으로 다시 쓰면 되울림이 어긋나고
클라이언트가 영구 거절한다. 헤더를 그대로 메아리치는 구현이었다면 그 재사용이 조용히
통과하고, 앞선 실행의 결과가 새 요청의 답이 된다. 이 차이는 뮤테이션으로 실측했다.

**실행 선점을 원장이 말한다.** `begin_execution` 이 `ExecutionClaim(record, claimed)` 을
돌려주고, `claimed` 가 참인 호출만 실행 엔진을 부른다. 호출자가 앞서 읽은 phase 로
판단하면 읽기와 쓰기 사이에 도착한 재시도가 같은 결론에 이르러 둘 다 실행한다.

**참조는 원장에 적기 전에 판정한다.** 실행 엔진이 남의 테넌트를 가리키는 참조를 만들면
500 으로 거절하고 원장에 적지 않는다. 클라이언트도 같은 참조를 거절하지만, 그때는 이미
원장에 적힌 뒤라 이후 모든 복구 조회가 같은 잘못된 값을 되돌려준다.

**형식 판정을 한 벌로 모았다.** `src/infrastructure/sandbox/refs.py` 가 참조 형식과
식별자 형식의 정본이고, 클라이언트와 제어 서비스가 그 함수를 함께 부른다. 두 쪽이 규칙을
각자 적으면 한쪽만 고쳐지는 순간 서버가 만든 참조를 클라이언트가 거절한다.

🔴 **원장은 아직 프로세스 안에 있다.** `InMemorySandboxControlLedger` 는 인스턴스가 둘이면 (2026-10-07 PLAN_70 B5: `InMemorySandboxControlLedger` 는 시험 대역이 되어 `test/support/sandbox_control_ledger.py` 로 옮겼다)
원장도 둘이라 멱등성이 사라진다. 내구 원장(Postgres)과 RLS 는 Phase 3 과 함께 붙인다.
그때까지 이 서비스는 **단일 인스턴스로만** 배포할 수 있다.

### 5.3 Phase 3 이 정한 것

**원장이 한도를 들고 있다.** 클라이언트는 한도를 생성 시점에만 보내는데 실행기는 실행
시점에 타임아웃이 필요하다. 그래서 `sandbox_control_requests.limits` 를 `jsonb NOT NULL`
로 두고 여섯 키를 전부 요구한다. 원장에 없으면 `sandbox_limits_missing_from_ledger` 로
500 을 준다. 기본값을 두면 운영자가 정한 상한이 아니라 코드가 정한 상한이 적용되고, 그
차이는 어디에도 보이지 않는다.

**제어 원장은 제품 데이터와 신뢰 경계를 공유하지 않는다.** 전용 역할 `sandbox_control`,
전용 GUC `sandbox.tenant_id`, 제품 표를 향한 외래키 없음, `app` 역할에 권한 0. 같은
데이터베이스를 쓰는 이유는 레포의 절단·격리 기계를 그대로 쓰기 위해서이며, 권한은 나눈다.

**로컬 프로세스 실행기는 격리가 아니다.** 두 겹으로 막는다. `APP_ENV=prod` 에서 생성이
거부되고, 조립한 사람이 `acknowledged_unsafe=True` 를 적지 않아도 거부된다. 조립 쪽
(`composition/parts.py`)도 같은 판정을 한 번 더 한다.

**판정이 없는 실행을 성공으로 읽지 않는다.** Cloud Run Job 의 성공은 태스크가 끝났다는
사실이지 우리 프로그램이 무엇을 했다는 사실이 아니다. 판정은 매니페스트에서만 읽고,
없으면 `sandbox_job_manifest_missing` 으로 거절한다. 매니페스트는 **이름만** 싣는다 -
참조를 통째로 실으면 실행된 코드가 원장에 적힐 참조를 고를 수 있다.

**미조립은 개발에서 503, 운영에서 기동 실패다.** 운영이 개발처럼 503 으로 뜨면 배포는
성공으로 보이고 `/healthz` 도 초록인데 도구 실행만 전부 실패한다. 그 증상은 배포 실패가
아니라 며칠 뒤 사용자 불만으로 나타난다.

🔴 **인증 전에 형식이 새고 있었다** (실측 2026-09-06). `_authority_guard` 는 인증을 먼저
하도록 쓰여 있었지만, FastAPI 의 바디 검증은 **그 함수가 불리기 전에** 끝난다. 그래서
토큰 없는 호출이 빈 바디를 보내면 422 응답이 필수 필드를 하나하나 알려 주었다. 즉 그
함수가 막으려던 누출이 한 겹 위에서 열려 있었다. `RequestValidationError` 처리기를 붙여
인증되지 않은 호출자에게는 `_bearer` 와 **글자까지 같은** 401 을 주고, 인증된 호출자에게만
원래의 422 를 준다. 두 401 코드(`_missing`·`_rejected`)를 그대로 따라가야 한다는 것도
실측으로 드러났다 - 하나로 합치면 바디 형식이 맞았는지가 그 차이로 드러난다.

⚠️ **`PATH` 는 운영자 설정 키가 아니다.** 로컬 실행기가 하위 프로세스에 최소 환경을
넘기며 `PATH` 를 읽는데, env 파리티 센서는 그것을 미문서 키로 셌다. `.env.example` 에
`PATH=` 를 적는 것은 해롭다 - 그 파일을 복사해 `.env` 로 쓰는 것이 이 레포의 규약이고,
빈 `PATH` 는 그 프로세스의 모든 하위 명령을 실행 불가로 만든다. 센서에
`_PROCESS_ENV_NAMES` 를 두되, 그 목록의 이름이 `.env.example` 에 **없다는 것**을 강제하는
반대 방향 시험을 함께 둔다([[register-is-not-falsifiable]]).

⚠️ **재지 못한 것 하나.** 실제 Cloud Run Job 이 이 요청을 받아들이는지는 확인되지 않았다.
GCP 프로젝트가 재구축되기 전이므로(`REMAINING_WORK_20260906` 3단계) 라이브 경로는 Phase 4
이후에 선다. `test/unit/sandbox/test_cloud_run_executor.py` 가 초록인 것을 *"운영에서
돈다"* 로 읽으면 안 된다([[fakes-cannot-say-it-runs]]).

### 5.4 Phase 4 가 정한 것

**러너 버킷과 제품 버킷을 나눴다.** Cloud Run 태스크 안에서는 메타데이터 서버가 그대로
도달 가능하므로, 실행된 코드가 러너 Job 의 서비스 계정 토큰을 얻을 수 있다. 그 계정에
제품 버킷 쓰기가 있으면 샌드박스 하나가 다른 테넌트의 산출물을 덮어쓸 수 있다. 그래서
러너에게는 자기 버킷 하나만 주고, 제어 서비스가 바이트를 제품 버킷으로 **옮긴 뒤에**
참조를 원장에 적는다.

🔴 **이 분리는 격리 위생이 아니라 상한이 성립하는 유일한 자리다.** 러너가 자기 안에서
건 `max_output_bytes` 는 러너를 장악한 코드가 지우면 그만이다. 강제는 경계 바깥에서만
성립하므로, 옮기는 단계에서 제어 서비스가 상한을 다시 건다. Phase 3 의 실행기는 매니페스트만
읽고 참조를 만들었는데, 그 설계에서는 원장이 가리키는 바이트를 실행된 코드가 나중에 다시
쓸 수 있었다 - 그러면 그것을 증거라고 부를 수 없다.

**러너는 항상 0 으로 끝난다.** 자식의 종료 코드로 끝나면 Cloud Run 이 태스크 실패로 읽고
재시도하는데, 재시도는 같은 요청을 두 번 실행하고 원장은 그것을 한 번으로 본다. 종료 코드는
매니페스트가 나르고, Job 의 `max_retries` 는 0 이다.

**매니페스트를 마지막에 적는다.** 매니페스트가 있다는 것은 업로드가 전부 끝났다는 뜻이어야
한다. 순서를 뒤집으면 중간에 죽은 실행이 매니페스트만 남기고, 그 실행은 산출물 없는 성공으로
보고된다.

**자식은 부모 환경을 물려받지 않는다.** 부모 환경에는 출력 버킷과 접두사가 있고, 자식이
그것을 읽으면 자기 판정을 직접 덮어쓸 수 있다. 자식은 `PATH`·`HOME`·`TMPDIR` 만 받는다.

⚠️ **메타데이터 서버는 막지 못했다.** 위 조치들은 자식이 **환경변수로** 위치를 아는 것을
막을 뿐이고, 러너 컨테이너 안에서 `169.254.169.254` 로 토큰을 얻는 경로는 남아 있다. 그
경로를 실제로 막으려면 러너를 별도 이미지로 분리하고 태스크 수준 네트워크 정책을 걸어야
하며, 그것은 이 계획의 범위 밖이다. 지금 서 있는 방어는 **그 토큰이 가진 것이 버킷 하나
뿐**이라는 사실이다.

🔴 **범위를 하나 정정한다.** §3 Phase 4 는 *"파생 불가 변수 다섯을 `emit_github_variables.py`
등재에서 내린다"* 고 적었는데, 실제로 내려간 것은 **0개**다. 대신 여섯이 새로 파생됐다
(`GCP_SANDBOX_CONTROL_SERVICE`·`GCP_SANDBOX_RUNNER_JOB`·두 서비스 계정·
`GCP_SANDBOX_CONTROL_SECRET_MAP`·`SANDBOX_OUTPUT_BUCKET`). 기존 다섯이 남은 이유는
*"백엔드가 없어서"* 가 아니라 **값의 성격**이다 - 허용 호스트·허용 시크릿 참조·실행
프로파일은 사람이 검토해 정하는 것이고, 목록을 넓히는 것은 격리를 넓히는 것이다. 자동
파생시키면 그 검토가 사라진다. 등재 사유를 그 사실로 고쳐 적었다.

⚠️ **`SANDBOX_CONTROL_CREDENTIAL_REF` 는 두 곳이 같아야 한다.** 서버는 Secret Manager
`sandbox-control-shared-secret` 을 `SANDBOX_CONTROL_SHARED_SECRET` 로 읽고, 클라이언트는
같은 값을 `STOREOS_SCOPED_CREDENTIALS_JSON` 안에서 이 참조가 가리키는 자리로 읽는다.
한쪽만 회전하면 모든 도구 실행이 401 로 죽고, 그 증상은 *"에이전트가 도구를 안 쓴다"* 로
보인다. 🔒 값을 넣는 것은 사람의 일이다 - 이 작업은 시크릿 값을 다루지 않는다.

🔴 **연결 예산 센서가 지도를 하나 더 세고 있었다** (실측 2026-09-06).
`test_connection_budget.py` 의 Job 파서가 여는 중괄호에서 깊이를 0 으로 시작해
`local.jobs` 의 닫는 중괄호를 종료로 읽지 못했고, 스캔이 `local.job_schedules` 까지
삼켰다. 그래서 Job 9개를 15개로 셌다. 그 오차는 예산을 **보수적인 쪽으로** 틀리게 했으므로
아무 신호도 내지 않았고, 값이 상한 100 에 정확히 걸려 있다가 Job 을 하나 더하자 그때서야
빨개졌다. 파서를 고치고, 같은 이름이 두 번 나오는지 보는 대조 시험을 함께 뒀다.

⚠️ **`--no-allow-unauthenticated` 금지 규칙을 구간으로 좁혔다.** 그 규칙은 배포되는
서비스가 제품 API 하나뿐일 때 옳았다. 반드시 비공개여야 하는 서비스가 생긴 뒤로는, 금지를
그대로 두면 그 서비스가 **비공개라고 선언하지 못한 채** 배포된다 - 규칙의 목적과 정반대다.
제품 API 후보 배포 구간은 공개를, 샌드박스 제어 구간은 비공개를 각각 요구하도록 나눴다.

⚠️ **여전히 재지 못한 것.** GCP 프로젝트가 없으므로(`terraform init` 이 상태 버킷에서 403 을
받는다) `terraform validate` 는 백엔드를 뗀 사본에서만 돌렸고, `plan`·`apply` 는 돌리지
못했다. 배포 워크플로도 실행된 적이 없다. 즉 이 단계가 세운 것은 **선언과 그 선언을 지키는
센서**이며, 라이브 경로는 GCP 재구축 뒤에 선다([[wiring-exists-vs-wiring-runs]]).
