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
`InMemorySandboxControlLedger` 이고, 그것은 인스턴스가 둘이면 원장도 둘이라 멱등성이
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
- Phase 3~4: 대기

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

🔴 **원장은 아직 프로세스 안에 있다.** `InMemorySandboxControlLedger` 는 인스턴스가 둘이면
원장도 둘이라 멱등성이 사라진다. 내구 원장(Postgres)과 RLS 는 Phase 3 과 함께 붙인다.
그때까지 이 서비스는 **단일 인스턴스로만** 배포할 수 있다.
