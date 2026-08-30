# 논리 능력 어휘

`spec.md §5`는 **이 어휘로만** 쓴다. 벤더·제품 이름이 한 글자도 들어가면 안 된다.
`RDS`·`Cloud SQL`·`Valkey`는 §6(결정)에서 처음 등장한다.

이 규율이 무너지면 클라우드를 바꿀 때 §5부터 다시 써야 한다. 그러면 이 플러그인의 존재 이유가 없다.

---

## 어휘 목록

### compute
| 능력 | 의미 | 속성 |
|---|---|---|
| `compute.service` | 상시 실행, 요청을 받음 | `protocol` · `stateless` · `concurrency` · `latency_budget` |
| `compute.worker` | 상시 실행, 큐/스트림을 소비 | `source` · `parallelism` · `idempotent` |
| `compute.job` | 스케줄·단발 실행 | `schedule` · `timeout` · `idempotent` |
| `compute.function` | 이벤트 기반 단발, 상시 실행 아님 | `trigger` · `cold_start_tolerance` |

### datastore
| 능력 | 의미 | 속성 |
|---|---|---|
| `datastore.relational` | 트랜잭션·조인이 필요한 데이터 | `ha` · `size` · `rpo` · `rto` · `read_replica` |
| `datastore.keyvalue` | 키 조회 중심, 스키마 없음 | `ha` · `size` · `durability` |
| `datastore.document` | 문서 지향 | `ha` · `size` · `query_pattern` |
| `datastore.object` | 파일·바이너리 | `size` · `access_pattern` · `retention` · `public` |
| `datastore.search` | 전문 검색·집계 | `size` · `freshness` |
| `datastore.timeseries` | 시계열 | `retention` · `resolution` |

### messaging
| 능력 | 의미 | 속성 |
|---|---|---|
| `messaging.queue` | 작업 분배, 소비 후 삭제 | `ordering` · `retry` · `dlq` · `throughput` |
| `messaging.stream` | 재생 가능한 로그, 다중 구독 | `ordering_scope` · `retention` · `throughput` · `replay` |
| `messaging.pubsub` | 팬아웃, 보존 없음 | `fanout` · `delivery` |

### 그 외
| 능력 | 의미 | 속성 |
|---|---|---|
| `cache.shared` | 프로세스 간 공유 상태 | `purpose` · `eviction` · `durability` |
| `secret.store` | 자격증명 보관·주입 | `rotation` · `audit` · `injection` |
| `network.ingress` | 외부 진입점 | `public` · `tls` · `waf` · `custom_domain` |
| `network.egress` | 외부로 나가는 경로 | `static_ip` · `allowlist` |
| `network.internal` | 서비스 간 통신 경계 | `isolation` · `mtls` |
| `identity.workload` | 워크로드의 클라우드 자원 접근 | `federation` · `least_privilege` |
| `identity.human` | 사람의 인프라 접근 | `sso` · `mfa` · `roles` |
| `observability.metrics` | 수치 지표 | `retention` · `cardinality` |
| `observability.logs` | 로그 수집·조회 | `retention` · `volume` · `pii` |
| `observability.traces` | 분산 트레이싱 | `sampling` · `retention` |
| `observability.alerting` | 알림 | `channels` · `slo` |
| `delivery.build` | 빌드·아티팩트 | `trigger` · `registry` |
| `delivery.deploy` | 배포 방식 | `strategy` · `approval` · `rollback` |
| `delivery.config` | 환경별 설정 관리 | `environments` · `drift_policy` |
| `tenancy.isolation` | 테넌트 격리 수준 | `level` · `noisy_neighbor` |

---

## 기입 예

```yaml
compute.service:
  name: api
  protocol: http
  stateless: true            # context.md D-01 해결 후 true
  latency_budget: 300ms p95
  source: [F-01, F-02]

datastore.relational:
  ha: true
  size: small                # < 50GB
  rpo: 24h                   # [OPEN] 확정 대기
  read_replica: false
  source: [F-03]

cache.shared:
  purpose: [counter, session]
  durability: none           # 유실 허용
  source: [F-04, D-01, D-02]

messaging.stream:
  tier: T3                   # 지금 만들지 않음
  ordering_scope: tenant
  retention: 7d
  replay: true
  source: ["설계서 §3.2 원문 — context.md §7"]
```

---

## 묶음 결정 (어휘가 아니다)

아래 둘은 §5에 쓰는 능력 이름이 아니라 **여러 능력을 한 번에 결정하는 카탈로그 항목**이다.
§5에는 개별 능력으로 적고, 결정할 때만 묶음 카탈로그를 쓴다.

| 카탈로그 | 묶는 능력 |
|---|---|
| `observability.stack` | `observability.metrics` · `.logs` · `.traces` · `.alerting` |
| `delivery.gitops` | `delivery.deploy`의 제어 방식 + `delivery.config`의 드리프트 정책 |

## 규칙

- **속성값은 요구사항 언어로 쓴다.** `db.t4g.medium`이 아니라 `size: small`.
- **`source`에 `context.md`의 ID를 인용한다.** 근거 없는 능력은 넣지 않는다.
- **`tier`를 붙일 수 있다.** T2·T3 능력도 §5에 적되 지금 렌더하지 않는다.
  `forward_constraints` 판정에 이 정보가 필요하다.
- **어휘에 없는 능력이 필요하면 추가한다.** 다만 `<대분류>.<소분류>` 형식을 지키고,
  spec.md §5 상단에 새 어휘임을 표시한다.
- **속성이 `[OPEN]`이어도 진행한다.** 해당 결정만 잠정으로 표시된다.
