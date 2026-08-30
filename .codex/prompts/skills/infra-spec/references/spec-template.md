# spec.md 골격

`.infra/spec.md`를 이 형태로 만든다. 섹션 번호와 제목은 고정한다.
**사람이 읽고 직접 고치는 파일이다.** 기계용 수치는 `.infra/ledger.yaml`로 뺀다.

---

```markdown
---
name: notiflex
version: 3
status: draft            # draft | signed-off
target:
  cloud: gcp             # aws | gcp | azure | ncp | onprem | undecided
  runtime: kubernetes    # kubernetes | managed | hybrid | undecided
  region: asia-northeast3
control_plane: gitops    # gitops | direct  (build가 세운다)
signed_off_at:
---

# <프로젝트> 인프라 스펙

## 1. 목표와 성공 기준
사용자가 말한 것을 그대로. 요약하지 않는다.
- 무엇을 만드는가 / 누구를 위한 것인가
- 3개월 뒤 "성공했다"의 모습
- 명시적으로 하지 않을 것

## 2. 확인된 사실
`context.md`에서 가져온다. 없으면 비어 있어도 된다.

| ID | 항목 | 값 | source | 층 |
|---|---|---|---|:--:|
| F-03 | RDBMS | PostgreSQL (pgx v5) | app/db.go:12 | L1 |

진단(스케일아웃·복원력 제약):
| ID | 위치 | 현상 | 필요한 것 |
|---|---|---|---|
| D-01 | app/main.go:42 | 인메모리 카운터 | 공유 캐시 |

## 3. 요구사항
| 항목 | 값 | 근거 |
|---|---|---|
| 가용성 목표 | 99.5% | 문답 |
| RPO / RTO | 24h / 4h | 문답 |
| 예상 규모 | 동시 200 · 일 50만 요청 | 문답 |
| 지연 목표 | p95 300ms | 문답 |
| 트래픽 패턴 | 업무시간 집중, 야간 1/10 | 문답 |
| 데이터 민감도 | 개인정보 포함 | 기획서 §4 |

## 4. 제약
| 항목 | 값 |
|---|---|
| 타깃 클라우드 | GCP (기존 계정 있음) |
| 리전·데이터 주권 | 국내 리전 필수 |
| 규제 | 개인정보보호법 |
| 예산 상한 | $350/월 |
| **운영 역량** | 쿠버네티스 운영 경험 있음 (2명) |
| 기존 자산 | 없음 |

## 5. 논리 아키텍처
`references/capability-vocab.md`의 어휘로만. **벤더 이름 금지.**

```yaml
compute.service:      { name: api, protocol: http, stateless: true, source: [F-01] }
compute.worker:       { name: worker, source: [F-05] }
datastore.relational: { ha: true, size: small, rpo: 24h, source: [F-03] }
cache.shared:         { purpose: [counter, session], source: [F-04, D-01] }
network.ingress:      { public: true, tls: managed }
secret.store:         { tier: T2, rotation: manual }
messaging.stream:     { tier: T3, ordering_scope: tenant, source: ["설계서 §3.2"] }
observability:        { metrics: T1, logs: T1, traces: T3 }
delivery.deploy:      { strategy: rolling }
```

## 6. 결정
되돌리기 어려운 순으로 정렬한다.

### D-001 · 컨테이너 런타임 · 🔴 되돌림: 배포 방식 전면 재작성
**채택** 관리형 쿠버네티스 / **대안** 서버리스 컨테이너, 관리형 오토파일럿
**근거** T3의 테넌트 격리가 노드 단위 분리를 요구(§5) · 팀에 운영 경험 있음(§4)
**기각** 서버리스 컨테이너 — DaemonSet 계열 관측 에이전트를 얹을 수 없음
**version_lock** 카탈로그 `compute.service/managed-k8s` 참조

### D-002 · 공유 캐시 · 🟢 되돌림: 커넥션 문자열 교체
**채택** 관리형 인메모리 스토어 / **대안** 클러스터 내 셀프호스팅
**근거** D-01·D-02 해결에 필요 · 운영 부담 최소화(§4 예산 여유 있음)
**기각** 셀프호스팅 — 백업·업그레이드 책임이 팀으로 넘어옴

*(🔴 재구축급 / 🟡 부분 재작성 / 🟢 설정 교체)*

## 7. 성숙도 티어와 전환 트리거
| 티어 | 포함 | 월 추정 | 전환 트리거 (관측 조건) |
|---|---|---:|---|
| **T1 지금** | 런타임·DB·캐시·인그레스·GitOps·메트릭/로그 | $180 | — |
| **T2 곧** | 시크릿 저장소·무중단 배포·CDN | +$140 | p95 > 800ms 5분 지속 **또는** SLA 계약 체결 |
| **T3 나중** | 테넌트 격리·이벤트 스트림·트레이싱 | +$620 | 서비스 4개 이상 **또는** 엔터프라이즈 계약 |

## 8. 예산
### 비용 (T1 기준)
| 항목 | 월 추정 |
|---|---:|
| 컴퓨트 | $95 |
| 데이터스토어 | $48 |
| 인그레스·LB | $22 |
| 그 외 | $15 |
| **합계** | **$180** |

### 용량 (쿠버네티스 타깃일 때) — `고정`은 축소 불가
| 컴포넌트 | CPU | 고정 | 비고 |
|---|---:|:--:|---|
| 시스템·관리형 에이전트 | 240m | ✅ | 관리형이라 patch 불가 |
| GitOps 컨트롤러 | 500m | | |
| 메트릭 스택 | 100m | | 최소 5m까지 축소 가능 |
| 애플리케이션 | 100m | | |
| **잔여** | **2260m** | | 노드 2대 기준 가용 3200m |

## 9. 열린 질문 [OPEN]
지우지 않는다. 이게 있는 채로 렌더하면 해당 부분은 "잠정"으로 표시된다.
- [OPEN] 기존 VPC를 재사용하는가 — 미확인
- [OPEN] 감사 로그 보존 기간 — 법무 확인 대기

## 10. 변경 이력
번복을 지우지 않고 위에 쌓는다.
- 2026-08-05 · v3 · 예산 상한 $200 → $350. D-001을 서버리스에서 관리형 쿠버네티스로 번복
  ↳ v2 결정을 뒤집음. 사유: T3 테넌트 격리 요구가 새로 확인됨
- 2026-08-04 · v2 · 초안
```

---

## `.infra/ledger.yaml` (기계용)

`spec.md §8`의 수치를 기계가 읽을 형태로 중복 보관한다. build·verify가 이걸 읽는다.

```yaml
cost:
  currency: USD
  period: month
  budget_cap: 350
  tiers:
    T1: { total: 180, items: { compute: 95, datastore: 48, ingress: 22, other: 15 } }
    T2: { delta: 140 }
    T3: { delta: 620 }
capacity:
  target: kubernetes
  allocatable: { cpu: 3200m, mem: 6.5Gi }
  committed:
    - { component: system-agents, cpu: 240m, fixed: true, reason: "관리형 — patch 불가" }
    - { component: gitops-controller, cpu: 500m, fixed: false }
    - { component: metrics-stack, cpu: 100m, fixed: false, min: 5m }
    - { component: app, cpu: 100m, fixed: false }
  headroom: { cpu: 2260m }
```

---

## 기입 규칙

- **§1은 사용자의 말 그대로.** 압축하면 나중에 왜 이렇게 갔는지 아무도 모른다.
- **§5에 벤더 이름 금지.** 이 규율이 클라우드 교체 가능성을 만든다.
- **§6의 기각 사유를 반드시 적는다.** 이게 그대로 ADR이 되고, 6개월 뒤 같은 논의를 막는다.
- **§6의 되돌림 비용을 반드시 표시한다.** 사람이 어디에 시간을 쓸지 판단하는 유일한 신호다.
- **§7의 트리거는 관측 가능한 조건으로.** "고객이 늘면"은 알림으로 못 만든다.
- **§9를 지우지 않는다.** 모르는 걸 모른다고 두는 게 지어내는 것보다 낫다.
- **§10에 번복을 쌓는다.** 지우면 두 달 뒤 같은 제안을 다시 하게 된다.
