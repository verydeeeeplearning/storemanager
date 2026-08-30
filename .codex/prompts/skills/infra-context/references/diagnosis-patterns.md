# 진단 패턴 — 코드에서 인프라 요구를 읽어내는 법

`context.md §4`를 채울 때 이 패턴들로 스캔한다. 발견한 것만 적는다. 없는 걸 지어내지 않는다.

각 발견은 4요소로 적는다: **위치 · 현상 · 깨지는 조건 · 필요한 것**

---

## A. 스케일아웃을 막는 것 (replicas > 1에서 깨짐)

| 패턴 | 찾는 법 | 필요한 것 |
|---|---|---|
| 인메모리 카운터·시퀀스 | 전역 변수 증가, `atomic.AddInt64`, `count++` | 공유 캐시 / DB 시퀀스 |
| 프로세스 메모리 세션 | 세션 맵, 인메모리 스토어, 로컬 JWT 블랙리스트 | 외부 세션 저장소 |
| 인메모리 캐시만 사용 | `sync.Map`, LRU 라이브러리, 모듈 전역 dict | 공유 캐시 |
| 프로세스 내 락 | `sync.Mutex`로 감싼 비즈니스 로직, 파일 락 | 분산 락 (캐시/DB 기반) |
| 싱글톤 스케줄러 | 앱 부팅 시 시작하는 크론 루프, `@Scheduled` | 외부 스케줄러 / 리더 선출 |
| 로컬 rate limiter | 인메모리 토큰 버킷 | 공유 카운터 |
| WebSocket 로컬 브로드캐스트 | 커넥션 맵에 직접 push | pub/sub 백플레인 |

## B. 복원력을 막는 것 (재시작·재배포에서 깨짐)

| 패턴 | 찾는 법 | 필요한 것 |
|---|---|---|
| 로컬 파일 쓰기 | `os.Create`, `open(..., 'w')`, 업로드 저장 경로 | 오브젝트 스토리지 / PVC |
| 임시 디렉터리 의존 | `/tmp` 결과물을 나중에 다시 읽음 | 오브젝트 스토리지 |
| 종료 처리 없음 | SIGTERM 핸들러 부재, graceful shutdown 없음 | preStop·terminationGracePeriod (앱 수정 필요) |
| 헬스 엔드포인트 없음 | `/health`·`/ready` 부재 | probe 대상 필요 (앱 수정 필요) |
| 시작 시 1회 연결 후 재시도 없음 | 커넥션 실패 시 즉시 종료 | 재시도 로직 (앱 수정 필요) |
| 마이그레이션을 앱 부팅에서 실행 | 부팅 시 `AutoMigrate` | 별도 Job으로 분리 |

## C. 보안·설정 표면

| 패턴 | 찾는 법 | 필요한 것 |
|---|---|---|
| 하드코딩 시크릿 | 소스에 박힌 비밀번호·토큰·키 | 시크릿 저장소 (**즉시 보고**) |
| `.env` 커밋 | 저장소에 `.env` 존재 | 시크릿 저장소 + 히스토리 정리 |
| 평문 커넥션 문자열 | 설정 파일의 DSN | 시크릿 참조 |
| 인증 없는 내부 엔드포인트 | 관리·디버그 라우트 | 네트워크 경계 / 인증 |
| CORS 전체 허용 | `*` origin | 인그레스 정책 |

## D. 관측 가능성 준비도

| 패턴 | 찾는 법 | 필요한 것 |
|---|---|---|
| 비구조 로그 | `fmt.Println`, `print()` | 구조화 로깅 (앱 수정 필요) |
| 메트릭 노출 없음 | `/metrics` 부재 | 계측 (앱 수정 필요) |
| 트레이스 컨텍스트 전파 없음 | 서비스 간 호출에 헤더 전파 없음 | OTel SDK (앱 수정 필요) |
| 상관관계 ID 없음 | 요청 ID 미들웨어 부재 | 로그 상관관계 |

## E. 데이터·의존성 지문 — 논리 아키텍처의 1차 근거

의존성 파일에서 클라이언트 라이브러리를 찾아 **어떤 능력이 이미 쓰이고 있는지** 확정한다.

| 능력 | 지문 예 |
|---|---|
| `datastore.relational` | pgx · database/sql · gorm · sqlalchemy · prisma · hibernate |
| `datastore.keyvalue` / `cache.shared` | go-redis · valkey-go · redis-py · ioredis · lettuce |
| `datastore.object` | aws-sdk s3 · cloud.google.com/go/storage · minio |
| `messaging.queue` | amqp · sqs · pika · bull |
| `messaging.stream` | sarama · confluent-kafka · kafkajs · pulsar |
| `datastore.search` | elasticsearch · opensearch · meilisearch |
| `observability.traces` | opentelemetry · jaeger · datadog-trace |

**의존성에 있는데 문서에 없으면 §5 충돌**(코드O·문서X)로 올린다.
**문서에 있는데 의존성에 없으면 §6 의도**로 내린다.

---

## 보고 형식

진단은 사용자에게 이렇게 보여준다. 추상적으로 말하지 않는다.

```
스케일아웃을 막는 것 3가지를 찾았습니다.

  app/main.go:42    인메모리 카운터 — replicas > 1 에서 값이 갈라짐
                    → 공유 캐시 또는 DB 시퀀스 필요
  app/session.go:18 세션을 프로세스 메모리에 보관 — 재배포 시 로그아웃
                    → 외부 세션 저장소 필요
  app/report.go:60  로컬 파일 쓰기 — Pod 재시작 시 유실
                    → 오브젝트 스토리지 필요
```

**"(앱 수정 필요)"로 표시된 항목은 인프라만으로 해결되지 않는다.** 별도로 묶어서 보고하고,
infra-build가 앱 PR로 분리할 수 있게 `context.md §4`에 `app_change: true`로 표시한다.
