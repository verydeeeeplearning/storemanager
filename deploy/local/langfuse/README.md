# Local self-host Langfuse

이 디렉터리는 Store OS의 로컬 Langfuse OSS 개발 스택이다. Langfuse Cloud나 Enterprise
라이선스를 전제로 하지 않는다. 평가·데이터셋·실험·score와 OTLP 수집은 자체 호스팅한
오픈소스 서버에서 처리하고, 서버·Postgres·ClickHouse·Redis·MinIO의 운영 책임은 별도로
관리한다.

## 키를 두 종류로 나누는 이유

자체 호스팅이어도 프로젝트 API는 어떤 프로젝트로 기록할지와 호출 자격을 확인해야 한다.
Langfuse UI의 프로젝트 설정에서 만든 public/secret 키 쌍이 그 인증 정보다. OSS 서버에
키를 쓰는 것은 Cloud 구독이나 Enterprise 라이선스가 필요한 신호가 아니다.

| 범위 | 변수 | 보관·사용 |
|---|---|---|
| 서버 첫 초기화 | `LANGFUSE_INIT_PROJECT_PUBLIC_KEY` / `LANGFUSE_INIT_PROJECT_SECRET_KEY` | 이 compose의 headless initialization. 첫 기동 시에만 프로젝트를 만든다 |
| Store OS OTLP/API client | `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` | 루트 `.env`(로컬) 또는 운영 Secret Manager. `LANGFUSE_SECRET_KEY`는 secret binding으로만 주입한다 |
| Langfuse 내부 | `LANGFUSE_NEXTAUTH_SECRET`, `LANGFUSE_SALT`, `LANGFUSE_ENCRYPTION_KEY`, DB/MinIO password | 서버 세션·암호화·스토리지. 프로젝트 API 키와 섞지 않는다 |

로컬 기본값은 테스트 전용 예제값이다. 운영에 복사하지 말고, 운영 프로젝트에서 새 키를
발급해 Secret Manager에 넣는다. 실제 운영은 [Agent Runtime Production Rollout](../../../docs/operations/AGENT_RUNTIME_PRODUCTION_ROLLOUT.md)의
Secret map과 self-host endpoint 계약을 따른다.

## 기동과 확인

```bash
cp deploy/local/langfuse/.env.example deploy/local/langfuse/.env
docker compose --env-file deploy/local/langfuse/.env \
  -f deploy/local/langfuse/compose.yaml config --quiet
docker compose --env-file deploy/local/langfuse/.env \
  -f deploy/local/langfuse/compose.yaml up -d
curl http://localhost:3001/api/public/health
```

응답의 `status`가 `OK`이고 version이 선택한 이미지 version과 일치해야 한다. 데이터가
있는 볼륨에서 프로젝트 키를 바꿔도 기존 프로젝트가 임의로 새 프로젝트로 바뀌지 않는다.
키를 회전할 때는 새 키를 먼저 발급·주입·합성 trace로 확인한 뒤 이전 키를 폐기한다.

web 포트는 `127.0.0.1:3001`에만 공개하고 나머지 서비스는 Compose 내부 네트워크에서
통신한다. web과 worker 모두 `TELEMETRY_ENABLED=false`다. Redis 대기열은
`langfuse-redis` named volume과 AOF `appendfsync everysec`를 사용한다. 이 설정은
컨테이너 교체 시 대기 작업을 보존하기 위한 것이며, 전원 장애 시 최근 약 1초의 쓰기가
유실될 수 있다. 완전 무손실이나 백업을 의미하지 않는다.
[Redis 공식 persistence 설명](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/)

기존 익명 Redis volume을 사용하던 스택에 이 변경을 적용할 때는 먼저 ingest를 멈추고
대기 작업이 처리됐는지 확인한 뒤 volume을 이전한다. 새 named volume을 지정하는 것만으로
기존 대기열이 복사되지는 않는다. 2026-09-10 검증은 별도로 생성한 합성 데이터 전용 스택에서
수행했으며 기존 개발·운영 Redis volume은 변경하지 않았다.

Store OS OTLP smoke는 루트 `.env`에 다음을 별도로 설정한 뒤 실행한다.

```dotenv
LANGFUSE_HOST=http://localhost:3001
LANGFUSE_PUBLIC_KEY=pk-lf-local-dev-0000
LANGFUSE_SECRET_KEY=sk-lf-local-dev-0000
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:3001/api/public/otel/v1/traces
# v3 local default is /api/public/traces; set this only when the selected version uses v4 observations API.
# LANGFUSE_QUERY_ENDPOINT=http://localhost:3001/api/public/v2/observations
STOREOS_TRACE_SINK_HOSTS=localhost
```

`OTEL_EXPORTER_OTLP_HEADERS`에 같은 Langfuse 키를 다시 넣지 않는다. Store OS가
`LANGFUSE_PUBLIC_KEY`와 `LANGFUSE_SECRET_KEY`에서 Basic 인증을 파생하는 단일 경로를
사용해야 회전 중 두 출처가 갈라져 조용히 401이 되는 일을 피할 수 있다.

## 이미지 변경과 운영 경계

`compose.yaml`의 `x-image-pins`가 web/worker와 모든 의존 이미지의 단일 버전 목록이다.
major tag, `latest`, 무태그 이미지를 추가하지 않는다. 버전을 바꿀 때 네 서비스가 같은
검토 묶음으로 갱신되는지 `uv run --frozen --no-sync pytest -q test/unit/deploy/test_langfuse_selfhost_bindings.py`
와 `docker compose ... config --quiet`로 확인한다. 운영 후보는 이 태그를 그대로 복사하지
말고 선택한 OSS release의 digest, 저장소·백업·네트워크·복원 증거를 기록한다.

실제 운영의 trace 수신·프로젝트 조회·키 회전·retention·백업/복원은 PLAN_66 OBS-03/04의
외부 검증이다. 이 로컬 스택의 health 응답이나 compose parse 성공만으로 운영 수신을
승격하지 않는다. 상태를 접수(`accepted`)·수신(`received`)·조회 검증
(`query_verified`)으로 나누는 bounded synthetic probe와 회전·복원 런북은
[Langfuse self-host observability runbook](../../../docs/operations/LANGFUSE_SELFHOST_OBSERVABILITY_RUNBOOK.md)을
따른다. 로컬 fake 계약은 다음처럼 실제 키 없이 실행한다.

```bash
uv run --frozen --no-sync pytest -q \
  test/unit/observability/test_langfuse_delivery_contract.py \
  test/unit/deploy/test_langfuse_delivery_smoke_contract.py
```
