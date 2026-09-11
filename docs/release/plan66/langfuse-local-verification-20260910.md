# PLAN_66 Langfuse OSS 로컬 구현·검증 기록

2026-09-10. **자체 호스팅 OSS의 로컬 수신 검증을 실제 서버로 수행했다. OBS-01~04 전체 완료나 운영 출시 승인은 아니다.**

## 검증 환경

- 별도로 생성한 Docker Compose 프로젝트 `plan66-langfuse-validation`, loopback `127.0.0.1:3301`.
- Langfuse web/worker `3.225.2`, Postgres `16.4`, ClickHouse `24.3.6.48`, Redis `7.2.5`, MinIO `RELEASE.2024-06-13T22-53-53Z`.
- 새 로컬 프로젝트와 무작위 테스트 키를 사용했다. 기존 개발·운영 스택, 고객 데이터, GCP, 운영 키에는 접근하거나 변경하지 않았다.
- 테스트 키는 ignored `local.env`에만 보관한다. 이 문서와 공개 가능한 JSON 증거에는 키·Authorization header·고객 식별자를 넣지 않는다.
- 저장한 이미지 digest·포트·볼륨·telemetry 값과 실행 결과는 [증거 JSON](langfuse-local-evidence-20260910.json)에 기록한다.

자체 호스팅에서도 프로젝트 public/secret key는 **어느 프로젝트에 기록하고 조회할 수 있는지 인증**하기 위해 필요하다. Cloud 구독·Enterprise 라이선스와는 별개다. 서버 내부 세션·암호화 키와도 구분한다. [Langfuse 공식 headless initialization](https://langfuse.com/self-hosting/administration/headless-initialization)

## 실제 서버에서 발견해 수정한 결함

### 1. trace 목록을 상세 조회로 잘못 가정한 검증기

첫 smoke는 POST 200과 trace 수신까지 확인했으나 `required_span_missing`으로 실패했다. 실제 `3.225.2` 목록 응답의 `observations`는 **observation ID 문자열 배열**이었다. 상세 API에는 root와 필수 span이 모두 저장돼 있었다. exporter가 데이터를 잃은 상황이 아니었다.

검증기는 이제 `/api/public/traces/{traceId}`를 직접 조회한다. 인덱스 반영 전의 상세 404는 정해진 시간 안에서 재시도하고, 401/403·5xx·연결 실패는 실패로 유지한다. v4 flat observation 응답에서는 observation `id`보다 `traceId`를 사용한다. v4 변경은 mock 응답 계약만 검증했으며 실제 v4 서버 검증은 하지 않았다.

검증기 테스트 RED는 3 실패/9 통과였다. 수정 후 smoke 명령 계약과 함께 18개가 통과했다. 첫 실제 실패 JSON도 보존했다.

추가로 실제 metadata 구조를 조회해 `resourceAttributes`에 저장된 합성 tenant hash와 smoke ref를 확인했다. 이름만 일치하면 통과하던 검증기에 두 값의 일치 조건을 추가했다. 누락·다른 tenant hash·다른 smoke ref의 3개 RED 이후 mock 계약 21개와 실제 로컬 probe가 통과했다. v4 조회에는 공식 API의 `metadata` field group을 추가했다. [Langfuse Observations API](https://langfuse.com/docs/api-and-data-platform/features/observations-api)

NaN·Infinity를 timing 환경변수로 넣으면 조회 마감 시간이 무한해질 수 있는 결함도 수정했다. 음의 Infinity는 기존에도 거부됐으며, 메시지 문자열에 의존하지 않는 시험에서 8개 실패/4개 통과를 확인한 뒤 모두 통과시켰다.

### 2. 로컬 Compose의 노출·telemetry·대기열 보존

기존 선언은 web 포트를 모든 인터페이스에 열었고, worker에는 telemetry 비활성화가 명시돼 있지 않았다. Redis도 명시적인 named volume/AOF 설정이 없었다. 두 신규 선언 검증이 먼저 실패했다.

web을 `127.0.0.1:3001`에 한정하고 worker에도 `TELEMETRY_ENABLED=false`를 명시했다. Redis에 named volume과 AOF `everysec`를 추가했다. 해당 선언과 probe 관련 25개 테스트가 통과했다.

AOF `everysec`는 전원 장애 시 최근 약 1초의 쓰기 손실 가능성을 남긴다. 컨테이너 재생성 검증은 무손실 보장이나 백업 보장이 아니다. 기존 익명 volume의 대기열은 새 named volume에 자동 이전되지 않으므로, 기존 스택 적용 전에 ingest 중지·drain·이전 확인이 필요하다. [Redis 공식 persistence 설명](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/)

Compose의 기존 “self-host면 데이터 이전 검토가 사라진다”, “redaction이 보존을 통제한다”는 설명도 정정했다. 입력 최소화와 저장된 데이터의 만료·삭제는 별도 검증 대상이다.

## 실제 실행 결과

| 시험 | 결과 | 증명 범위 |
|---|---|---|
| 정상 합성 trace | POST 200 → 상세 조회 200, root/필수 span 일치 | 실제 로컬 프로젝트의 수신·저장·조회 |
| 저장된 합성 식별자까지 확인하는 강화 probe | 동일 trace의 tenant hash·smoke ref 일치 | 이름만 보는 성공 판정의 공백 보강 |
| 틀린 프로젝트 secret | POST 401, query 0회, exit 1 | 잘못된 키를 성공으로 보고하지 않음. 폐기한 키의 회전 검증은 아님 |
| ClickHouse 중지 | POST 200, query timeout, `query_transport_error`, success=false | 저장 조회 장애를 접수 성공과 구별 |
| ClickHouse 복구 | 기존 합성 trace 상세 재조회 성공 | 해당 장애 주입 뒤 로컬 회복 |
| 여섯 서비스 전체 stop/up | 기존 프로젝트와 합성 trace 3건 유지 | 같은 볼륨을 사용한 재기동. 백업 복원과 구별 |
| worker 중지 → 새 trace 접수 → Redis 컨테이너 교체 → worker 재개 | 교체 전 trace 404, 이후 동일 trace/name/필수 span 200 | 아직 처리되지 않은 실제 trace의 대기열 보존·처리 |
| 스택 정지 → 네 저장소 tar 백업 → 새 volume/별도 스택 복원 | 과거 합성 trace 5건과 필수 span 확인, 복원 환경의 새 trace도 POST/query 성공 | 같은 버전의 로컬 cold backup·복원. 운영 복구 목표나 키 회전 검증은 아님 |

대기열 시험의 첫 실행은 worker 재개 직후 조회 timeout을 시험 helper가 재시도하지 않아 중단됐다. 다음 조회에서 서버는 회복돼 있었다. helper의 기존 60초 복구 대기 구간 안에서만 일시 HTTP 오류를 재시도하도록 고쳤으며, 재실행은 최종 상세 조회까지 통과했다. 제품 smoke 검증기가 query timeout을 실패로 처리하는 계약은 유지했다.

복원 대상은 별도 `plan66-langfuse-restore-validation` 프로젝트의 새 네 volume이며 web 포트는 `127.0.0.1:3302`다. source 스택을 정지한 상태에서 Postgres·ClickHouse·MinIO·Redis의 아카이브를 만들고 각 SHA-256을 기록했다. 원본 volume을 재사용하지 않고 백업을 새 volume에 풀어 검증했다. 원본 스택도 재기동해 기존 trace를 다시 확인했다. 기존 테스트 프로젝트 인증 정보를 그대로 사용했으며 키를 회전하지 않았다. 백업 파일은 ignored 로컬 폴더에 보관하고 공개 JSON에는 크기와 hash만 기록한다.

장애·재기동·대기열·복원 시험은 metadata 대조 보강 전에 수행한 exact trace/name/span 검증이다. 이후 강화 probe의 실제 성공은 별도 `delivery` 증거다. 앞선 시험을 새로운 metadata 대조까지 모두 재실행한 결과로 읽지 않는다.

## 회귀 검증과 남은 범위

`test/unit/observability`, 두 Langfuse deploy 계약 파일, `test/harness/test_langfuse_boundary.py`를 함께 실행해 **최종 154 통과, 0 실패, 0 skip**을 확인했다. 이전 139건은 metadata·finite 보강 전, 142건은 finite 보강 전의 기록이며 최종 결과와 합산하지 않는다. 변경 Python 파일의 ruff/format 및 probe·smoke 모듈 mypy도 통과했다. 독립 검토에서 추가 P1/P2는 발견되지 않았다.

이 결과는 다음을 증명하지 않는다.

- 운영 TLS·네트워크 egress·IAM·Secret Manager 주입과 실제 GCP 후보 rollout.
- 운영 키 회전 및 폐기한 키의 거부, retention 정책의 실제 저장소별 만료·삭제, 법적 보존 처리.
- 버전 업그레이드 뒤 마이그레이션·호환성, production RPO/RTO, 고객 데이터량에서의 부하.
- Store OS의 모든 실제 요청이 운영 Langfuse에 연결되는 end-to-end 경로. 이번 실제 POST는 독립 합성 probe를 사용했다.

OBS-01~04는 `in_progress`로 유지한다. 전체 PLAN_66의 45개 작업과 8개 출시 게이트도 이 로컬 결과만으로 승격하지 않는다.

운영 절차의 정본은 [Langfuse OSS 관측 런북](../../operations/LANGFUSE_SELFHOST_OBSERVABILITY_RUNBOOK.md)과 [로컬 스택 README](../../../deploy/local/langfuse/README.md)다.
