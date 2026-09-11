# Langfuse OSS 자체 호스팅 관측 런북

이 런북은 PLAN_66의 OBS-03·OBS-04를 운영자가 실행할 때 쓰는 문서다. Store OS는
Langfuse Cloud를 사용하지 않는다. 이 환경에서 `LANGFUSE_PUBLIC_KEY`와
`LANGFUSE_SECRET_KEY`가 필요한 이유는 자체 호스팅한 **프로젝트 API/OTLP 요청을 인증**하기
위해서다. 이는 Cloud 구독이나 Enterprise 라이선스 키가 아니다. Langfuse 서버 내부의
`NEXTAUTH_SECRET`, `SALT`, `ENCRYPTION_KEY`, Postgres/ClickHouse/MinIO 비밀번호와도 별개의
값이다.

## 판정 범위

관측 후보 검증은 합성 trace 하나를 전송하고 같은 self-host 인스턴스의 public query API로
조회한다. 검증기는 요청 본문과 키를 증거에 넣지 않고, 최대 15초(운영 기본값) 동안 조회를
반복한다. `scripts/checks/smoke_langfuse_delivery.py`의 종료 코드는 다음 계약을 따른다.

| 상태 | 의미 | 출시 판정 |
|---|---|---|
| `accepted=true` | OTLP POST가 2xx를 받았다. 서버가 HTTP 요청을 받았다는 뜻이다 | 단독으로 성공 아님 |
| `received=true` | query API 응답에 합성 trace ID가 나타났다 | 필수 span이 없으면 성공 아님 |
| `query_verified=true` | trace/name/필수 span 및 저장된 합성 tenant hash·smoke ref가 일치한다 | `success=true`일 때만 0 종료 |
| `failed` | 키 거부·query 장애·인덱스 지연·필수 span 누락·전송 장애 | 후보 승격 차단 |

HTTP 202/204가 와도 query가 끝까지 비어 있으면 `failure_code=index_lag`다. query가
trace를 보여도 필수 span이 없으면 `failure_code=required_span_missing`다. POST 401/403은
`ingest_auth_rejected`, query 401/403은 `query_auth_rejected`, query 5xx는
`query_failed`로 분류한다. 예외의 본문·URL·키는 출력하지 않고 종류도 일반적인 failure
code로만 남긴다. 이름과 필수 span이 있어도 저장된 `metadata.resourceAttributes`의
`storeos.tenant_ref_hash` 또는 `storeos.smoke_ref`가 기대한 합성 값과 다르거나 없으면
`trace_context_mismatch`로 실패한다. 실제 조회한 metadata 값 자체는 증거에 출력하지 않는다.
시간 설정의 NaN·Infinity는 구성 오류로 거부한다.

## 로컬 fake 검증

실제 키나 외부 호출 없이 다음 테스트를 먼저 실행한다.

```powershell
uv run --frozen --no-sync pytest -q `
  test/unit/observability/test_langfuse_delivery_contract.py `
  test/unit/deploy/test_langfuse_delivery_smoke_contract.py `
  --junitxml=.omx/plan66/obs03-04-focused.xml
```

이 테스트는 `httpx.MockTransport`로 다음 상황을 모두 확인한다.

1. POST 202 → 첫 query empty 또는 v3 상세 404 → 두 번째 query에서 trace/name/span 일치
2. 잘못된 project key의 POST 401은 query를 하지 않고 실패
3. HTTP 접수 후 인덱스 지연은 제한 시간 만료 뒤 실패
4. query 저장소 503은 접수 성공과 분리해 실패
5. trace는 보이지만 필수 span이 없으면 `received=true`, `query_verified=false`
6. 전송 예외와 증거 출력에 secret·raw tenant reference가 남지 않음

## 후보 환경 synthetic smoke

로컬 Langfuse를 직접 띄울 때는 [local Langfuse README](../../deploy/local/langfuse/README.md)의
server-only initialization 값을 사용하고, Store OS client key를 별도로 넣는다. 아래의
tenant reference는 고객 tenant ID가 아니라 실행마다 승인된 **synthetic 문자열**이어야 한다.

```powershell
$env:APP_ENV = "dev"
$env:OTEL_EXPORTER_OTLP_ENDPOINT = "http://localhost:3001/api/public/otel/v1/traces"
$env:LANGFUSE_PUBLIC_KEY = "<local-OSS-project-public-key>"
$env:LANGFUSE_SECRET_KEY = "<local-OSS-project-secret-key>"
$env:LANGFUSE_SMOKE_TENANT_REF = "plan66-synthetic-local"
uv run --frozen --no-sync python scripts/checks/smoke_langfuse_delivery.py
```

운영 후보에서는 `APP_ENV=prod`, TLS endpoint, `STOREOS_TRACE_SINK_HOSTS`를 함께 설정한다.
검증기는 process environment를 그대로 목적지 검증에 사용하므로 prod의 HTTPS와 self-host
allowlist 검사가 우회되지 않는다.

```bash
export APP_ENV=prod
export OTEL_EXPORTER_OTLP_ENDPOINT='https://<our-langfuse-host>/api/public/otel/v1/traces'
export STOREOS_TRACE_SINK_HOSTS='<our-langfuse-host>'
export LANGFUSE_PUBLIC_KEY='<project-public-key-from-our-OSS-instance>'
export LANGFUSE_SECRET_KEY='<secret-manager-injected-project-secret>'
export LANGFUSE_SMOKE_TENANT_REF='plan66-synthetic-staging-<run-ref>'
uv run --frozen --no-sync python scripts/checks/smoke_langfuse_delivery.py \
  > langfuse-delivery-evidence.json
```

`langfuse-delivery-evidence.json`이 `success=true`일 때만 후보 검증을 통과시킨다. compose
parse, `/api/public/health`, POST 2xx, exporter queue count는 query 검증을 대신하지 않는다.
외부 후보에서 이 명령을 실행하지 못한 경우 `OBS-03`은 미검증 상태로 남긴다.

현재 local compose는 Langfuse `3.225.2`이므로 검증기는 기본 query endpoint
`/api/public/traces`에 생성한 trace ID를 붙여 **`/api/public/traces/{traceId}` 상세 조회**를
사용한다. 실제 v3 목록 응답의 `observations`에는 이름 대신 observation ID 문자열이
들어 있으므로 목록만으로 필수 span을 검증할 수 없다. 상세 응답의 404는 인덱스 반영을
기다리는 동안 제한 시간 안에서 재시도하며, 끝까지 404이면 `index_lag`로 실패한다.
401/403·5xx·연결 장애를 인덱스 지연으로 바꾸지 않는다.
Langfuse v4로 upgrade할 때는 호환성 matrix에 맞춰
`LANGFUSE_QUERY_ENDPOINT=https://<our-langfuse-host>/api/public/v2/observations`를 명시하고,
`fields=core,basic,trace_context,metadata`·filter·trace freshness 계약을 staging에서 확인한다. v4의
observations row 응답은 trace ID로 묶여야 하며, 현재 probe는 flat `traceId`/`traceName`/`name`
행도 합쳐서 exact trace name과 required span을 확인한다. flat row의 `id`는 observation
ID이므로 trace 그룹은 `traceId`를 사용한다. 버전만 바꾸고 이전 read API가
계속 된다고 가정하지 않는다. OTLP ingestion mode/header도 선택한 release의 matrix와
대조한다([Langfuse compatibility matrix](https://langfuse.com/docs/compatibility)). 실제
upgrade evidence 없이는 OBS-04를 닫지 않는다.

## redacted evidence schema

증거는 `langfuse_delivery_evidence` 스키마 version 1의 allow-list다. 허용되는 값은 상태,
일반적인 HTTP 숫자, 시도 횟수, latency, 고정된 span/trace **이름**, self-host hostname,
그리고 상관관계를 위한 SHA-256 reference뿐이다.

| 필드 | 의미 | 금지 값 |
|---|---|---|
| `schema_version`, `kind` | 증거 형식 식별 | — |
| `state`, `success` | 최종 상태와 출시 판정 | 접수만으로 `success=true` |
| `accepted`, `received`, `query_verified` | 세 단계를 분리한 boolean | 단계 병합 |
| `failure_code` | 제한된 실패 분류 | exception message/body |
| `endpoint_host` | 목적지 hostname | URL credential/query/fragment |
| `trace_ref` | synthetic trace ID의 SHA-256 | raw trace ID |
| `tenant_ref_hash` | synthetic tenant reference의 SHA-256 | 실제 고객 tenant ID |
| `trace_name`, `required_span_name` | 기대 이름 | payload/attribute 값 |
| `observed_trace_names`, `observed_span_names` | query가 돌려준 이름만 | raw observation/PII |
| `ingest_http_status`, `query_http_status`, `query_attempts`, `elapsed_ms` | bounded probe 계측 | request/response 본문 |

예시는 다음처럼 값이 비식별화된 상태여야 한다.

```json
{
  "schema_version": 1,
  "kind": "langfuse_delivery_evidence",
  "state": "query_verified",
  "success": true,
  "accepted": true,
  "received": true,
  "query_verified": true,
  "failure_code": null,
  "endpoint_host": "langfuse.staging.internal",
  "trace_ref": "sha256:<64-hex>",
  "tenant_ref_hash": "sha256:<64-hex>",
  "trace_name": "storeos.obs.synthetic.v1",
  "required_span_name": "storeos.obs.synthetic.required",
  "observed_trace_names": ["storeos.obs.synthetic.v1"],
  "observed_span_names": ["storeos.obs.synthetic.required"],
  "ingest_http_status": 202,
  "query_http_status": 200,
  "query_attempts": 2,
  "elapsed_ms": 1200
}
```

증거에 project secret/public key, Authorization header, raw OTLP JSON, customer/store/actor
identifier, exception text를 넣지 않는다. 증거를 GitHub artifact나 운영 티켓에 올릴 때도
이 allow-list를 그대로 사용한다.

## project key 회전

자체 호스팅 프로젝트에서 키를 회전할 때는 새 키가 먼저 실제로 작동하고, 구 키가 폐기된
뒤에는 작동하지 않는 순서를 지킨다.

1. 승인된 Langfuse OSS 운영자 계정으로 기존 프로젝트에서 새 public/secret key pair를
   발급한다. 키 값은 채팅·git·CI log에 복사하지 않고 Secret Manager의 새 version에
   저장한다.
2. 새 secret version과 새 public key variable을 **후보 revision에만** 주입한다. 기존
   revision을 먼저 끊지 않아야 회전 중 요청이 사라지지 않는다.
3. 후보 revision에서 위 synthetic smoke를 실행해 `query_verified=true`를 확인한다.
   출력은 redacted evidence만 보존한다.
4. 새 revision을 승격하고 active route에서 같은 smoke를 다시 실행한다. endpoint와
   project가 같은지 `trace_name`, required span, query 결과로 확인한다.
5. 모든 active consumer가 새 key를 사용한다는 배포 증거를 확인한 뒤 OSS project UI/API에서
   이전 key를 revoke한다. Secret Manager의 이전 version은 disable/destroy 정책을 운영
   승인대로 적용하고, secret 값은 기록하지 않는다.
6. 폐기된 구 key를 별도 격리 smoke에 넣어 POST 401/403(`ingest_auth_rejected`)가 되는지
   확인한다. 구 key가 계속 수락되면 회전은 실패이며 성공으로 기록하지 않는다.

public key를 Secret Manager private map에 넣거나 server `ENCRYPTION_KEY`를 project key처럼
교체하지 않는다. 회전 전후에 `test_runtime_secret_parity.py`와
`test_langfuse_selfhost_bindings.py`를 실행해 공급 경계를 확인한다.

## retention과 권한

Langfuse OSS core의 compose 기동이나 project key 발급만으로 보존 기간·삭제·법적 보존이
설정되었다고 판단하지 않는다. 현재 compose는 `LANGFUSE_INIT_PROJECT_RETENTION`을 일부러
설정하지 않는다. retention owner가 다음을 별도 승인하고 evidence에 `retention_policy_ref`,
effective date, delete/hold procedure를 기록해야 한다.

- Store OS trace redaction이 원문 개인정보와 actor identity를 내보내지 않는지 확인한다.
- Langfuse Postgres metadata, ClickHouse observations, MinIO event/object data의 보존 정책과
  deletion job을 각각 정의한다. Redis는 durable history로 취급하지 말고 queue 장애 시
  재처리 정책을 확인한다.
- tenant opt-out과 `telemetry_enabled=false`가 OTLP 발행을 차단하는 기존 테스트를 유지한다.
- Langfuse project 운영자, read-only reviewer, runtime writer의 권한을 분리하고 project
  secret을 브라우저·frontend·GitHub variable에 넣지 않는다.
- 승인된 self-host hostname 밖으로 egress하지 않으며, hosted Langfuse domain을 allowlist에
  넣지 않는다. `OTEL_EXPORTER_OTLP_HEADERS`에 별도 인증을 넣어 Langfuse key 출처를 두
  군데로 만들지 않는다.

실제 retention 삭제·opt-out·권한 검증은 local unit test만으로 종료할 수 없다. staging에서
synthetic data로 정책을 적용하고 operator evidence를 추가해야 `OBS-04`를 닫을 수 있다.

## backup과 restore

Langfuse 스택은 web/worker만 백업하면 복원되지 않는다. 버전과 시점을 고정한 뒤 다음 순서로
실행한다.

1. 현재 image digest, compose/env **이름 목록**, schema/migration version, backup 시각,
   retention policy ref를 기록한다. 키 값과 Secret Manager payload는 기록하지 않는다.
2. ingest를 잠시 quiesce하거나 cutover 시각을 정하고 Postgres, ClickHouse, MinIO를 같은
   시점 기준으로 snapshot/export한다. Redis는 durable trace source가 아니므로 queue
   drain/replay 절차를 별도로 기록한다.
3. 격리된 restore 환경에서 snapshot을 복원하고, 기존 project metadata와 synthetic trace가
   보이는지 query API로 확인한다. 복원 환경은 production endpoint를 가리키지 않는다.
4. restore 환경에 새 project key를 주입해 synthetic smoke를 통과시키고, historical trace
   하나와 새 trace 하나를 각각 `query_verified=true`로 확인한다. 결과는 redacted schema로
   보존한다.
5. ClickHouse/MinIO/Postgres row/object 수, trace name/span name, 보존 경계, tenant-safe
   attribute가 source와 일치하는지 확인한다. 불일치하면 cutover하지 않는다.
6. 승인된 cutover 뒤 active route를 바꾸고 smoke를 재실행한다. 데이터 스키마가 바뀐
   migration 뒤에는 이미지 tag만 되돌려 복원한다고 가정하지 않는다. forward fix 또는
   호환 snapshot restore 절차를 따른다.

복원 실패·부분 백업·query empty·key 인증 실패는 모두 rollback/restore 실패로 기록한다.
health 200이나 compose parse 성공은 복원 증거가 아니다.

## 업그레이드와 장애 대응

운영 후보는 `latest`/major tag가 아닌 web·worker·Postgres·ClickHouse·Redis·MinIO의 선택된
digest를 함께 고정한다. staging upgrade는 다음 순서다.

1. pre-upgrade snapshot과 현재 smoke evidence를 만든다.
2. 새 digest로 격리 환경을 올리고 migration 로그, health, synthetic POST/query를 순서대로
   확인한다.
3. 과거 snapshot trace와 새 trace를 모두 query한다. trace name, required span, redaction,
   tenant-safe identifier가 바뀌지 않았는지 확인한다.
4. retention·권한·backup restore 재검증이 끝난 뒤에만 promote한다. migration이 비가역이면
   이전 image tag로 자동 rollback하지 말고 호환 restore/forward fix를 선택한다.

장애 시 아래 표의 failure code를 따라 조치한다.

| 증상 | 조치 | 성공으로 볼 조건 |
|---|---|---|
| `ingest_auth_rejected` | project key 출처·Secret version·project를 확인하고 새 키 회전 절차로 이동 | 새 키 smoke가 query verified |
| `index_lag` | query/index/ClickHouse worker queue와 저장소 용량을 확인 | 제한 시간 내 trace/name/span 조회 |
| `required_span_missing` | exporter payload와 worker transform을 확인. raw payload를 증거에 복사하지 않음 | 필수 span이 query에 나타남 |
| `query_failed`/`query_transport_error` | Langfuse web/worker·DB/ClickHouse/MinIO·네트워크를 분리 진단 | query API 2xx + exact match |
| `ingest_transport_error` | TLS/DNS/allowlist/egress를 확인 | POST 2xx 뒤 query verified |

후보 승격과 관측 장애의 처리 정책은 운영자가 정한다. 제품 전체를 무조건 정지하거나
trace를 무조건 버리는 새 정책을 이 런북이 만들지 않는다. 다만 후보 검증에서는
`query_verified=false`를 승격 성공으로 보고하지 않는다.

## OBS-03/04 외부 staging 종료 조건

로컬 fake 검증은 상태기계·redaction·bounded timeout을 증명한다. 다음 항목은 실제 우리
Langfuse OSS staging에서 운영자가 증거를 첨부해야 한다.

- 선택한 OSS release의 web/worker/DB/ClickHouse/Redis/MinIO digest와 network/egress 정책
- 실제 프로젝트에서 발급한 키의 존재·새 키 smoke·active route smoke·구 키 revoke 후 거부
- POST 접수, query 수신, exact trace/span 조회의 각 status와 bounded latency
- 잘못된 키, 인덱스 지연, query/storage 장애의 실패 코드와 승격 차단 결과
- retention/opt-out/권한 검증과 Postgres·ClickHouse·MinIO 백업/격리 복원
- 선택 버전 upgrade 후 historical/new synthetic trace query와 schema 호환 판단

이 항목을 실행할 실제 계정·Secret Manager·self-host URL·스토리지 backup 권한이 아직
없으면 `OBS-03`/`OBS-04`는 로컬 구현 완료가 아니라 **외부 검증 대기**로 상태를 유지한다.
