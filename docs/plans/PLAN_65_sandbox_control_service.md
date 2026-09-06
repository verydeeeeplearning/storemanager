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

### Phase 2 — 원장과 다섯 엔드포인트 (GREEN)

- `src/infrastructure/api/sandbox_control.py` — FastAPI 라우터.
- 요청 원장(PG). `request_id` 유일, phase 전이만 허용, 되울림 값은 원장에서 읽는다.
- 🔴 원장이 없으면 멱등성이 없다. 재시도가 두 번째 실행을 만든다.

### Phase 3 — 실행 엔진 (Cloud Run Job 트리거·완료 대기·출력 수집)

- Job 트리거, 완료 대기, stdout/stderr/산출물을 GCS 로 올리고 참조를 원장에 적는다.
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
  실 `httpx.Client` 를 `ASGITransport` 로 실 앱에 연결하고, 계약 시나리오 4건을
  `awaiting_impl("PLAN_65 Phase 2")` 로 세웠다. 대조 2건은 마커 없이 상시 실행된다.
  `TESTING.md` 의 활성 RED 개수를 0에서 4로 고쳤다(센서
  `test_the_documented_red_count_matches_the_tree` 가 실제로 발화해 갱신을 강제했다).
- Phase 2~4: 대기

### 5.1 Phase 1 이 남긴 것

🔒 **RED 4건은 검증을 중단시키지 않는다.** 마커가 붙은 것은 실 앱을 요구하는 시나리오
4건뿐이고, 두 대조는 계속 돈다. 따라서 단위 대역과 실물 대조가 같은 시나리오 목록을
다루는지는 Phase 2 이전에도 매 실행마다 확인된다.

⚠️ **앱 임포트를 모듈 수준에서 하면 안 된다.** `_build_app()` 안에서 늦게 임포트하는
이유는, 모듈 수준 임포트가 수집 단계에서 `ImportError` 를 내고 그것은 skip 이 아니라
**오류**이기 때문이다. 마커는 오류를 막아 주지 못한다.
