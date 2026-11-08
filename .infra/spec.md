> 현재 운영 환경은 미지정 상태입니다. 이전 환경 폐쇄와 새 배포 조건은 [운영 환경 상태](../docs/operations/GCP_ENVIRONMENT_STATUS.md)를 따릅니다.

---
name: store-os-devops-autoloop
version: 2
status: draft            # draft | signed-off  — 인계 검토 후 담당자와 함께 사인오프
target:
  cloud: gcp
  runtime: managed       # Cloud Run 기반 매니지드. k8s 없음(PLAN_34 §2)
  region: asia-northeast3
control_plane: direct    # gitops 아님 — 선언형 JSON + 멱등 apply (D-005)
signed_off_at:
handoff:
  purpose: 인프라 담당자 인계용 상세 스펙
  role_ref: "AGENTS.md 팀 R&R — 레포·CI/CD·파이프라인·데브옵스/인프라 = 홍진영"
  reader_assumption: "이 레포를 처음 보는 인프라 엔지니어가 이 문서만으로 착수할 수 있어야 한다"
---

# 내 가게 매니저 (Store OS) — DevOps 자동 리포팅·대응 인프라 스펙

> **이 문서의 지위** — `.infra/spec.md`는 인프라 작업의 **단일 계약**이다. 코드(`infra/`·`.github/workflows/`)는 이 문서에서 파생되며, 이 문서가 바뀌면 하류 산출물은 stale이 된다. 사람이 직접 고치는 것이 정상 경로다.
>
> **상위 계약과의 관계** — Store OS 로컬 계약이 항상 우선한다(`docs/HARNESS_PROTOCOL.md §0`). 이 스펙은 *배포·관측 배선*만 소유하고, 도메인 계약(`src/domain/interfaces/ports/`)·런타임 계약(PLAN_27/28/29)·보안 실체(PLAN_06)를 재정의하지 않는다. 충돌 시 그쪽이 이긴다.
>
> **§1~§10** = 스펙 본체(왜·무엇을). **§11~§17** = 인계용 부록(어떻게·누가·언제 됐다고 판정하나).

**목차**

| 절 | 내용 | 주 독자 |
|---|---|---|
| §1~§4 | 목표·사실·요구사항·제약 | 전원 |
| §5 | 논리 아키텍처 (벤더 중립) | 설계 리뷰어 |
| §6 | 결정 10건 + 기각 사유 | 설계 리뷰어 |
| §7~§8 | 티어·전환 트리거·예산 | PM·의사결정자 |
| §9~§10 | 열린 질문·변경 이력 | 전원 |
| **§11** | **구현 작업 분해 (T1 8건 / T2 3건)** | **인프라 담당** |
| **§12** | **컴포넌트 계약 (스키마·규약·정책 정의)** | **인프라 담당** |
| **§13** | **권한·아이덴티티 매트릭스** | **인프라 담당·보안 리뷰어** |
| **§14** | **검증 계획 — "됐다"의 증거** | **인프라 담당·리뷰어** |
| **§15** | **함정 목록 (이 레포 특유)** | **인프라 담당 — 착수 전 필독** |
| **§16** | **착수 체크리스트** | **인프라 담당** |
| **§17** | **용어** | 전원 |

---

## 1. 목표와 성공 기준

> 사용자 원문: "infra-loop plugin 활용해서 GCP 기반 Devops 파이프라인 설계해보자. 나의 목표는 **버그나 이슈가 자동으로 리포팅 되고 그걸 또 자동으로 대응하는 파이프라인**을 구성하는게 목표야"

**무엇을 / 누구를 위해**
프로덕션(및 CI)에서 발생하는 소프트웨어 결함이 사람의 관찰 없이 탐지되어 단일 원장에 기록되고, 그 기록을 자동 대응 에이전트가 읽어 진단·수정 제안까지 만들어내는 파이프라인. 대상은 Store OS를 만드는 개발팀(4인, 상시 온콜 없음)이지 매장 점주가 아니다.

**3개월 뒤 "성공했다"의 모습**
- 프로덕션에서 500이 나거나 `/tick`이 멈추면, 아무도 로그를 안 봐도 15분 안에 GitHub Issue가 열리고 Discord에 알림이 온다.
- 같은 결함이 100번 나도 Issue는 1개다(중복 제거). 고쳐지면 닫히고, 재발하면 다시 열린다.
- 열린 Issue 중 상당수에 대해 자동 대응 에이전트가 근본원인 진단과 수정 PR을 이미 올려놨고, 사람은 리뷰·머지만 한다.
- "무슨 일이 일어나는지 모르는 채로 파일럿을 돌리는" 상태가 끝난다.

**명시적으로 하지 않을 것**
- 매장 인시던트(PLAN_40 F09 / PLAN_43)와 섞지 않는다. 그건 테넌트 RLS 범위의 *제품* 도메인이고, 이 스펙은 *운영* 도메인이다. 테이블·원장·알림 채널을 공유하지 않는다.
- 자동 머지·자동 배포 승인·자동 롤백을 하지 않는다(D-007·D-008).
- Kubernetes를 도입하지 않는다(PLAN_34 §2 정합).
- 계약(포트·도메인 불변식)을 재정의하지 않는다.

---

## 2. 확인된 사실

전체는 `.infra/context.md §3`. 여기엔 결정에 실제로 쓰인 것만.

| ID | 항목 | 값 | source | 층 |
|---|---|---|---|:--:|
| F-01 | 백엔드 진입점 | FastAPI `create_app`, `/healthz`·`/readyz`·`/tick` + 18 라우터 | `main.py:203,418,424,436,622` | L1 |
| F-02 | 배포 대상 | Cloud Run(api) min=0 max=20, cpu2/mem2Gi, timeout 900s, VPC egress private-ranges-only | `backend-deploy.yml:542-547` | L1 |
| F-03 | 배포 트리거 | `workflow_dispatch` 수동 전용 | `backend-deploy.yml:3-4` | L1 |
| F-04 | 인증 | keyless WIF, SA 4종(deploy/api/migration/scheduler) | `backend-deploy.yml:276`, `bootstrap-production.sh:473` | L1 |
| F-05 | 자율 루프 구동 | Cloud Scheduler `* * * * *` → `POST /tick`, OIDC, 재시도 3회, backoff 10s~5m, attempt-deadline 15m | `backend-deploy.yml:578-584` | L1 |
| F-06 | 큐·내구성 | DB-as-queue(`FOR UPDATE SKIP LOCKED`) + outbox/DLQ, 전부 Postgres | `PLAN_34:54,124-126,141` | L2 |
| F-07 | 활성 GCP API | artifactregistry·cloudscheduler·cloudresourcemanager·compute·iam·iamcredentials·run·secretmanager·serviceusage·sts **뿐** | `bootstrap-production.sh:257-271` | L1 |
| F-08 | 런타임 시크릿 | 13개 **정확 일치** 강제 — 추가·누락 시 배포 실패 | `backend-deploy.yml:247-262` | L1 |
| F-09 | 알림 | Discord webhook 3개(배포결과·PR/push·TODO). 런타임 장애 알림 0건 | `backend-deploy.yml:719`, `discord-notify.yml`, `todo-digest.yml` | L1 |
| F-10 | 관측 | LangSmith 켜짐(`retired-project`), OTel exporter 존재하나 `OTEL_EXPORTER_OTLP_ENDPOINT` 미설정=no-op | `backend-deploy.yml:537`, `otel_exporter.py:53`, `.env.example:161` | L1 |
| F-11 | CI 게이트 | ruff·format·mypy·pytest(+cov)·security·readiness·manifest / typecheck·vitest·build·Playwright | `backend-tests.yml`, `e2e.yml` | L1 |
| F-12 | 롤백 경계 | 스냅샷 캡처·자동 복원 있으나 digest-less 리비전 삭제 후 **forward-only** | `backend-deploy.yml:403,625-717` | L1 |
| F-13 | 리전 | `asia-northeast3`(GCP 서울). PLAN_34 §0.3의 "ap-northeast-2"는 AWS 표기 오류 | `backend-deploy.yml:27` vs `PLAN_34:56` | L1 |
| F-14 | 운영 역량 | 4인 팀·상시 온콜 없음·k8s 미도입 방침 | `AGENTS.md` 팀표, `PLAN_34:109` | L2 |
| F-15 | PII | 국내 자영업 PII, PIPA 정합. trace redaction은 fail-closed 경계 존재 | `PLAN_34:56`, `otel_exporter.py:50` | L1/L2 |
| F-16 | `/readyz` 인증 | 인증 없으면 401 — 외부 무인증 프로브 불가 | `main.py:424-428` | L1 |
| F-17 | `/healthz` 성격 | 프로세스 생존만. **의존성 검사 금지**(thundering 방지) | `main.py:418-422`, `PLAN_34:129` | L1/L2 |
| F-18 | 미러 불변식 | `.claude/` ↔ `.codex/prompts/` 트리 parity + 바이트 동일, `test/harness`가 CI에서 강제 | `AGENTS.md`, `HARNESS_PROTOCOL.md §6` | L1 |
| F-19 | clean-arch 센서 | domain 외부의존·application→infrastructure import는 pytest 실패 | `test/harness/test_clean_arch_boundaries.py` | L1 |

진단(자동 리포팅·대응을 막는 지점):

| ID | 위치 | 현상 | 필요한 것 |
|---|---|---|---|
| D-01 | `main.py:150,354,366` | 평문 로그(`basicConfig`/JSON formatter 0건) → 예외가 `textPayload`·`severity=DEFAULT`로 들어가 오류 그룹화 안 됨 | 구조화 로깅 |
| D-02 | `bootstrap-production.sh:257-271` | `monitoring`·`clouderrorreporting`·`pubsub` API 미활성 | 관측·이벤트 API 활성화 |
| D-03 | `main.py:451-453`, `backend-deploy.yml:583` | `/tick` 실패가 500 응답에만 담기고 Scheduler가 3회 재시도 후 조용히 포기 → 자율 루프 정지가 무음 | 실패 신호의 외부 방출 |
| D-04 | `backend-deploy.yml:719-741` | 알림이 "배포 결과" 1회성. 배포 후 런타임 오류·지연·DLQ는 어떤 채널로도 안 나감 | 런타임 신호 알림 경로 |
| D-05 | 레포 전역 | IaC 0개. 알림 정책을 둘 선언적 위치가 없고 drift 감지 없음 | 관측 리소스의 버전관리 위치 |
| ~~D-06~~ | ✅ **해소됨 (2026-09-03)** | `deploy/web/Dockerfile` + `web-deploy.yml` 이 실재한다. 사용자 표면이 파이프라인 안으로 들어왔다 | 잔여 없음. W7 은 신규구축이 아니라 배포 실행만 남는다 |
| D-07 | 레포 전역 | `gh issue` 호출 0건 — 리포트 목적지 미정의 | 결함 원장 |

---

## 3. 요구사항

| 항목 | 값 | 근거 |
|---|---|---|
| 탐지→리포트 지연 | p95 15분 이내 | §1 성공 기준 |
| 중복 제거 | 동일 fingerprint는 Issue 1개, 재발 시 재오픈 | §1 |
| 알림 채널 | Discord(기존 webhook 재사용) + GitHub Issue | 체크포인트 A |
| 리포트 원장 | GitHub Issues = 단일 원장, Discord = 미러 | 체크포인트 A |
| 자동 대응 범위 | 진단 + 수정 PR 자동 생성. 머지는 사람 | 문답 |
| 자가치유 | 없음 — 감지·알림까지 | 문답 |
| 배포 트리거 | 조건부 자동(롤백 가능 변경만 자동, 마이그레이션 포함 시 수동) | 문답 |
| 관측 데이터 보존 | 30일(플랫폼 기본) | D-009 |
| 온콜 | 없음. 야간 무응답 허용 | F-14 |
| 대상 표면 | api + web (mobile 제외) | 체크포인트 A |
| 리포터 멱등성 | at-least-once 전달 하에서 중복 이슈 0 | D-002 forward_constraint |

---

## 4. 제약

| 항목 | 값 |
|---|---|
| 타깃 클라우드 | GCP (`retired-project`, 계정·WIF 기존) |
| 리전·데이터 주권 | `asia-northeast3` 서울 고정. PII 국내 거주(F-13·F-15) |
| 규제 | 개인정보보호법(PIPA). **로그·스택트레이스를 GitHub Issue에 싣는 것은 국외 이전 소지** → §9 [OPEN-04] |
| 예산 상한 | **$50/월** (기존 Cloud Run·Supabase 비용과 별도) |
| 운영 역량 | 매니지드 선호. k8s 운영 안 함. 상시 온콜 없음 |
| 기존 자산 | 성숙한 배포 워크플로(741줄)·WIF·SA 4종·Discord webhook 3개·CI 게이트 3종 |
| **비양보 규율** | ① 시크릿은 env/Secret Manager 전용 ② 권한·격리는 프롬프트가 아니라 코드/테스트로 강제 ③ Discord는 승인 표면이 아니다(D34-4) ④ 런타임 시크릿 13개 정확 일치(F-08)를 깨지 않는다 ⑤ 헤더·바디·traceback을 응답에 노출하지 않는다(`main.py:351,365`) ⑥ `.claude/` ↔ `.codex/prompts/` 미러(F-18) |

---

## 5. 논리 아키텍처

벤더 이름 금지. `capability-vocab.md` 어휘 + **신규 어휘 2종**(`report.sink`, `remediation.agent` — 결함 원장과 자동 대응 실행체를 표현할 어휘가 기존 목록에 없어 추가).

```yaml
# ── 신호 생산 (센서) ────────────────────────────────────────────
observability.logs:
  structured: true             # D-01 해결 후 true
  severity_mapping: required   # 예외 → ERROR, 도메인거부 → WARNING
  pii: possible                # F-15. 수집 단계 마스킹 필수
  retention: 30d
  volume: small                # 2매장 파일럿
  scope: [api, web]
  source: [D-01, F-15]

observability.metrics:
  derivation: [platform, logs-derived]
  series: [error_count, tick_success, dlq_enqueued, deploy_outcome, endpoint_up]
  cardinality: low             # 서비스·리비전·오류그룹까지만
  retention: 30d
  source: [D-02, D-03, F-06]

observability.traces:
  status: partial              # 어댑터 존재, 싱크 미배선
  sampling: 10%
  tier: T3
  source: [F-10]

observability.alerting:
  channels: [chat, event-bus]
  policies: [new_error_group, error_rate_burst, tick_stalled, dlq_accumulating, endpoint_unreachable]
  slo: none                    # SLO 기반은 T3
  source: [D-02, D-03, D-04]

# ── 신호 전달 ──────────────────────────────────────────────────
messaging.pubsub:
  fanout: 1
  delivery: at-least-once      # 리포터가 멱등이어야 함
  purpose: 알림 정책 → 자동화 진입점
  source: [D-04]

compute.service:
  name: ops-relay
  protocol: http
  stateless: true
  concurrency: low
  scale_to_zero: true
  purpose: 이벤트 버스 구독 → 결함 이벤트 정규화 → 원장 트리거
  isolation: 제품 런타임(api)과 분리된 별도 서비스·별도 워크로드 아이덴티티
  source: [D-04, D-07, F-08]

# ── 원장과 대응 (신규 어휘) ────────────────────────────────────
report.sink:                   # ★ 신규 어휘 — 결함 리포트의 단일 원장
  dedupe_key: fingerprint(service, error_group)
  state_machine: [open, triaged, in_progress, resolved, reopened]
  assignee: supported
  mirror: chat                 # 미러는 알림 전용, 원장 아님
  pii_policy: redacted_only    # 원문 로그 본문 금지, 참조 링크만
  source: [D-07, F-15]

remediation.agent:             # ★ 신규 어휘 — 자동 대응 실행체
  input: report.sink 항목
  output: 진단 코멘트 + 수정 제안(변경 제안 단위)
  authority: propose-only      # 머지·배포 권한 없음
  verifier: 기존 CI 게이트(F-11)
  retry_cap: 이슈당 2회
  tier: T2
  source: [F-11, 문답]

# ── 전달 파이프라인 ───────────────────────────────────────────
delivery.build:
  trigger: [pull_request, main_push, manual]
  registry: private
  units: [api, web, ops-relay]
  source: [F-02, D-06]

delivery.deploy:
  strategy: zero-traffic-candidate-then-cutover   # 기존 구현 유지(F-02)
  approval: conditional                            # D-006
  rollback: snapshot-restore (forward-only 경계 존재)
  source: [F-03, F-12]

delivery.config:
  environments: [production]
  drift_policy: declarative-file-is-truth + CI drift 센서
  source: [D-05]

identity.workload:
  federation: true             # 기존 WIF 재사용
  least_privilege: true        # 신규 컴포넌트는 신규 아이덴티티
  source: [F-04]

secret.store:
  injection: runtime-reference
  rotation: manual
  constraint: 제품 런타임 시크릿 목록(13개 정확일치)을 건드리지 않는다
  source: [F-08]
```

**데이터 흐름 (논리)**

```
  [api 예외]  [/tick 실패]  [DLQ 적재]  [엔드포인트 무응답]  [CI 실패]  [배포 실패]
       └──────────┴───────────┴──────────────┴───────────────┘         │
                              ▼                                        │
                 observability.logs (구조화·마스킹)                     │
                              ▼                                        │
                 observability.metrics (로그 파생 + 플랫폼)             │
                              ▼                                        │
                 observability.alerting (정책 5종)                      │
                              ▼                                        │
                    messaging.pubsub  ◀───────────────────────────── ───┘
                              ▼
                 compute.service · ops-relay
                   (정규화 → fingerprint → 멱등)
                              ▼
        ┌──────────── report.sink (단일 원장) ────────────┐
        │  open → triaged → in_progress → resolved        │
        │        ↖──────── reopened ────────↙             │
        └──────────────────┬──────────────────────────────┘
                           ├──▶ chat 미러 (알림 전용, 승인 표면 아님)
                           ▼
                 remediation.agent  [T2]
                   진단 코멘트 + 수정 제안(PR)
                           ▼
                 기존 CI 게이트 (F-11)  ──▶  사람 리뷰·머지
```

---

## 6. 결정

되돌리기 어려운 순. **기각 사유가 이 절의 핵심이다** — 6개월 뒤 같은 논의를 막는다.

### D-001 · 결함 원장 = 이슈 트래커(GitHub Issues) + 채팅 미러 · 🟡 되돌림: 리포터 출력 어댑터 교체 + 기존 이슈 이관
**채택** GitHub Issues를 단일 원장, Discord는 알림 미러
**대안** Discord 단독 / 자체 Postgres 테이블 / 외부 이슈 SaaS
**근거** 중복 제거·상태 전이·담당자 배정·PR 링크가 공짜(§3) · `remediation.agent`가 `gh` CLI로 바로 읽고 쓰는 입출력이 되어 자동 대응 루프가 한 도구로 닫힌다(F-11의 CI가 같은 곳에 있다) · 체크포인트 A 사용자 선택
**기각** Discord 단독 — append-only 채널이라 중복 제거·상태 추적·담당자 배정을 담지 못한다
**기각** 자체 Postgres 테이블 — 제품 도메인 테이블과 같은 DB에 운영 결함을 넣으면 §1의 "매장 인시던트와 섞지 않는다"가 코드가 아니라 규율로만 지켜진다. 개발자 워크플로(PR·리뷰)와도 분리돼 브릿지를 또 만들어야 한다
**⚠ 조건** PII·스택트레이스 원문을 이슈 본문에 싣지 않는다(`pii_policy: redacted_only`). 국외 이전 판단은 §9 [OPEN-04]

### D-002 · 신호 전달 = 이벤트 버스 경유 (알림 정책 → Pub/Sub) · 🟢 되돌림: 알림 채널 타입 변경
**채택** 알림 정책의 알림 채널을 Pub/Sub 토픽으로 두고, 자동화가 그 토픽을 소비
**대안** 알림 정책 → webhook 직접 호출 / 알림 정책 → 이메일 → 파싱
**근거** webhook 직결은 재시도·백프레셔·다중 소비자가 없다. 버스를 한 겹 두면 리포터가 죽어 있어도 신호가 유실되지 않고, 나중에 소비자(대시보드·주간 다이제스트)를 붙일 때 정책을 다시 안 만진다
**기각** 이메일 파싱 — 구조가 깨지기 쉽고 지연이 크다
**forward_constraint** `set_now: delivery=at-least-once` → **리포터는 반드시 멱등.** 지금 안 정하면 T2의 `remediation.agent`가 같은 이슈에 중복 PR을 연다

### D-003 · 자동화 실행체 = 전용 scale-to-zero 서비스(`ops-relay`) · 🟡 되돌림: 서비스 삭제 + 트리거 재배선
**채택** 제품 `api`와 분리된 전용 Cloud Run 서비스(min=0, 전용 SA, 전용 시크릿). Pub/Sub push 구독을 받아 정규화·fingerprint 계산 후 이슈 트래커로 `repository_dispatch`
**대안** 기존 `api`에 엔드포인트 추가 / CI 스케줄 워커가 버스를 폴링 / 서버리스 함수
**근거** 기존 `api`에 붙이면 (a) 제품 런타임과 운영 자동화의 경계가 오염되고 — `api`는 테넌트 RLS 컨텍스트 위에서만 도는 표면이다 — (b) **런타임 시크릿 13개 정확 일치 검증(F-08, `backend-deploy.yml:253`)이 깨진다.** 이슈 트래커 자격증명을 추가하는 순간 프로덕션 배포가 실패한다. 이게 결정적
**기각** CI 스케줄 폴링 — 5분 주기 폴링은 private 저장소 CI 분 소모가 무료 한도(월 2000분)를 넘겨 §4 예산 상한을 깬다. 이벤트 기반이라야 싸다
**기각** 서버리스 함수 — Cloud Run과 실질 동일한데 배포 도구·로그 경로가 하나 더 늘어난다. 기존 파이프라인이 이미 Cloud Run에 최적화돼 있다
**forward_constraint** `set_now: 전용 SA + 전용 Secret Manager 항목` → 제품 SA에 이슈 트래커 권한을 절대 주지 않는다. 나중에 되돌리기 매우 비싸다

### D-004 · 구조화 로깅 = 표준 라이브러리 JSON 포매터 (신규 의존 0) · 🟢 되돌림: 포매터 교체
**채택** `logging.Formatter` 서브클래스가 플랫폼 규약 필드(`severity`, 트레이스 상관 ID, 오류 이벤트 타입)를 stdout JSON으로 방출. `src/infrastructure/observability/`에만 둔다
**대안** 클라우드 SDK 로깅 라이브러리 / 사이드카 수집기
**근거** 신규 런타임 의존 0 · domain/application 무오염(F-19 센서 통과) · 로컬·CI·프로덕션에서 동일 코드 경로 · Cloud Run은 stdout을 그대로 수집하므로 SDK가 필요 없다
**기각** 클라우드 SDK — 무거운 의존 추가 + 로컬에서 다른 경로를 타 재현성이 떨어진다
**⚠ 비양보** 기존 규율(`main.py:351` "헤더·바디 절대 로깅 금지", `main.py:365` "traceback 응답 노출 금지")을 깨지 않는다. 스택트레이스는 **로그에만**, 마스킹 경계를 통과한 뒤

### D-005 · 관측 리소스 정의 = 선언형 JSON + 멱등 apply · 🟡 되돌림: IaC 도구로 재작성
**채택** 알림 정책·로그 기반 지표·업타임 체크를 `deploy/gcp/observability/*.json`으로 버전관리하고, 기존 부트스트랩과 같은 스타일의 멱등 apply 스크립트 + CI drift 센서
**대안** Terraform 도입 / 기존 bash에 함수 추가
**근거** 사용자 선택 · 신규 도구 0개 · 정책 본문이 리뷰 가능한 JSON diff로 남는다 · 레포 규율("코드/테스트로 강제")과 정합해 drift 센서를 CI 게이트로 만들 수 있다
**기각** Terraform — state 백엔드·기존 명령형 부트스트랩과의 이원화·임포트 작업이 지금 규모($50/월, 리소스 십수 개)에 비해 과하다. 리소스 40개 초과 또는 환경 2개 이상이면 재검토(§7 T3)
**기각** bash 함수 추가 — 정책 본문이 문자열에 묻혀 diff·리뷰가 어렵고 drift 감지가 불가능하다

### D-005-R1 · Terraform 채택 (2026-09-03 갱신) · 🟡 되돌림: 선언형 JSON으로 환원

> **🔒 위 D-005 원문을 지우지 않는다.** 기각을 뒤집는 것이 아니라, 그 기각이 스스로 정한
> 전환 조건에 도달했음을 기록한다. 원문이 사라지면 6개월 뒤 같은 논의를 처음부터 다시 한다.

**무엇이 바뀌었나** D-005의 기각 사유는 *"지금 규모(리소스 십수 개)에 비해 과하다"* 였고, 같은 줄이 **"리소스 40개 초과 또는 환경 2개 이상이면 재검토"** 라는 조건을 함께 적어 뒀다. `ledger.yaml`의 `tier_transition_triggers.T2_to_T3`도 `managed_resource_count > 40`이면 `terraform_migration`을 해제한다고 정했다.

**측정** 2026-09-03 실측 **45개**다. 내역은 `ledger.yaml`의 `verified_facts.managed_resources`에 있고, `test/unit/deploy/test_infra_spec_freshness.py`가 구성요소 합과 총계, 그리고 임계 초과 여부를 코드로 확인한다.

**채택** GCP 리소스 전체를 Terraform으로 선언한다. 관측 리소스(알림 정책 5종, 로그 기반 지표 5종, 업타임 체크)도 별도 JSON 체계로 두지 않고 같은 Terraform 안에 둔다. 선언 위치가 둘이면 drift 감지도 둘이 되기 때문이다.

**⚠ 이 갱신이 바꾸지 않는 것** 기각의 논리는 여전히 옳다. 리소스가 십수 개였다면 Terraform은 지금도 과했을 것이다. 바뀐 것은 규모이지 판단 기준이 아니다.

**정본** 실행 지시는 `docs/plans/PLAN_62_production_platform_v2.md` D62-02·D62-06이 소유한다.

### D-006 · 배포 승인 = 조건부 자동 · 🟡 되돌림: 워크플로 트리거 되돌림
**채택** main 머지 시, **판정기가 "롤백 가능"으로 분류한 변경만** 자동 배포. 그 외는 기존 수동 `workflow_dispatch`. 규칙표는 §12.6
**대안** 전면 자동(PLAN_34 D34-7 문서값) / 전면 수동(현재 코드값 F-03)
**근거** F-12의 forward-only 경계가 실재한다 — digest-less 리비전을 지운 뒤엔 자동 롤백이 꺼진다. 스키마를 건드리는 배포를 자동 트리거에 태우면 실패 시 사람이 없는 시간에 복구 불가 상태가 된다. 반대로 순수 코드 변경까지 수동으로 묶어두면 자동 대응 루프가 사람 손에서 끊긴다
**기각** 전면 자동 / 전면 수동 — 위 근거
**§10 기록** PLAN_34 D34-7과 현재 코드의 충돌을 이 결정으로 해소. PLAN_34 갱신 필요

### D-007 · 자동 대응 권한 = propose-only · 🟢 되돌림: 워크플로 권한 축소/확대
**채택** `remediation.agent`는 진단 코멘트와 수정 PR까지만. 머지·배포 권한 없음. main 직접 push 금지
**대안** 진단만 / 저위험 클래스 자동 머지
**근거** 사용자 선택 · 기존 CI 게이트(F-11)가 이미 강력한 검증자라 "생성은 자동, 승인은 사람" 구조가 자연스럽다 · 레포 전반의 propose-only 철학(soft memory·approval outbox)과 같은 모양
**기각** 저위험 자동 머지 — 위험 클래스 정의와 감사 로그가 선행돼야 한다. T3 후보
**forward_constraint** `set_now: 이슈당 재시도 상한 2회 + 라벨 게이팅` → 무한 PR 루프 방지. 나중에 붙이면 이미 스팸을 맞은 뒤다

### D-008 · 런타임 자가치유 = 없음(감지·알림까지) · 🟢 되돌림: 조치 자동화 추가
**채택** 자동 복구 동작 없음. 문제를 원장과 채널로 올리고 조치는 사람
**근거** 사용자 선택 · F-12 forward-only 경계에서 자동 롤백이 상태를 더 나쁘게 만들 수 있다 · 온콜 체계가 없어(F-14) 자동 조치의 오작동을 감시할 사람이 없다

### D-009 · 관측 데이터 보존 = 30일 · 🟢 되돌림: 버킷 설정값 변경
**채택** 플랫폼 기본 보존(30일) 유지. 장기 보관 버킷 만들지 않음
**근거** 대부분의 장애 분석에 충분하고 무료 티어 안에 들어온다(§8) · 감사 요건이 확정되면 그때 별도 버킷으로 분리하는 게 싸다
**⚠ 카탈로그 경고 반영** "보존 기본값이 길게 잡히는 함정" + "디버그 로그를 켠 채 두면 수집량 과금이 빠르게 는다" → **`LOG_LEVEL=INFO` 고정을 지금 심는다**

### D-010 · 중복 제거 키 = fingerprint(service, error_group) · 🟢 되돌림: 키 함수 변경
**채택** 서비스·오류 그룹의 조합 해시를 이슈 라벨에 심어 멱등 upsert. **리비전은 키에서 제외**하고 본문 사실로만 기록
**근거** D-002의 at-least-once 전달에서 중복 이슈를 막는 유일한 수단
**⚠ 이 미묘함을 놓치지 말 것** 리비전을 dedupe 키에 넣으면 배포마다 같은 버그가 새 이슈로 열린다. 재발은 **재오픈**으로 표현하고, "어느 리비전에서 몇 번" 은 본문 누적으로 표현한다

*(🔴 재구축급 / 🟡 부분 재작성 / 🟢 설정 교체)*

---

## 7. 성숙도 티어와 전환 트리거

| 티어 | 포함 | 월 추정 | 전환 트리거 (관측 조건) |
|---|---|---:|---|
| **T1 지금** | 관측 API 활성화 · api/web 구조화 로깅 · 로그 기반 지표 5종 · 알림 정책 5종 · Pub/Sub 채널 · `ops-relay` · 이슈 리포터(중복제거·재오픈) · Discord 미러 · 선언형 JSON + drift 센서 · **web 컨테이너화 + 배포** | **$3~8** | — |
| **T2 곧** | `remediation.agent`(진단 코멘트 + 수정 PR) · 조건부 자동 배포 판정기 | **+$8~20** | T1 가동 후 **14일 연속** 운영 **&** `주당 신규 이슈 ≤ 10건` **&** `오탐 라벨 비율 < 20%` — 노이즈 위에 자동 PR을 얹으면 스팸이 된다 |
| **T3 나중** | OTel 실싱크·트레이스 상관 · SLO 기반 알림(에러버짓) · 안전 동작 자동 복구(Scheduler resume·DLQ 재처리) · 트래픽 자동 롤백 · 제품 "문의하기" 연동 · Terraform 전환 | **+$25~60** | 트레이스: `단일 이슈 진단에 30분+ 소요가 월 3회` · SLO: `유료 고객 SLA 계약` · 자동복구: `동일 수동 조치가 월 5회 반복` · Terraform: `관리 리소스 40개 초과` **또는** `환경 2개 이상` · 자동롤백: `무중단이 비즈니스 요구가 될 때`(PLAN_34 §8과 동일) |

> 미룬 항목은 silent cap이 아니다. 각 트리거는 T1의 지표·라벨로 실제 감지 가능하다(PLAN_34 §8 규율 계승).

---

## 8. 예산

### 비용 (T1 기준, USD/월)

| 항목 | 월 추정 | 근거 |
|---|---:|---|
| 로그 수집·보존 | $0 | 무료 티어(50GiB/월) 내. 2매장 파일럿 + `LOG_LEVEL=INFO` |
| 오류 그룹화 | $0 | 무료 |
| 로그 기반 지표·알림 정책·업타임 체크 | $0~1 | 사용자 정의 지표 무료 티어 내, 업타임 체크 무료 한도 내 |
| 이벤트 버스 | $0 | 무료 티어(10GiB/월) 내 |
| `ops-relay` 서비스 | $0~1 | min=0, 월 수백 요청 |
| `web` 서비스 | $2~5 | min=0, 파일럿 트래픽 |
| 아티팩트 저장소 증분 | $0~1 | 이미지 2종 추가 |
| CI 실행 시간 | $0 | 이벤트 기반, 무료 한도 내 ([OPEN-02] 확인 후 확정) |
| **T1 합계** | **$3~8** | 상한 $50 대비 여유 |
| *T2 증분(LLM 토큰)* | *+$8~20* | *이슈당 $0.3~1 × 월 20건 가정* |
| **T1+T2 합계** | **$11~28** | **상한 $50 이내** |

> 비용이 예측을 벗어나는 유일한 경로는 **로그 수집량**이다. 카탈로그 경고("디버그 로그를 켠 채로 두면 비용이 빠르게 는다")를 D-009의 `LOG_LEVEL=INFO` 고정으로 선제 차단했다. 이 값을 임시로 DEBUG로 올린 뒤 되돌리지 않는 것이 가장 흔한 사고 시나리오다.

### 쿼터 원장 (매니지드 타깃 — 용량 대신 쿼터)

| 항목 | 현재 | T1 후 | 한도·비고 |
|---|---:|---:|---|
| Cloud Run 서비스 | 1 (api) | 3 (api, web, ops-relay) | 리전당 기본 한도 충분 |
| Cloud Run Job | 4 | 4 | 변화 없음 |
| Scheduler 잡 | 1 (tick) | 1 | 변화 없음 |
| 서비스 계정 | 4 | **5** (`ops-relay` 전용 추가) | 최소권한 — D-003 |
| Secret Manager 항목 | 기존 + 이슈 트래커 자격증명 1 | +1 | ⚠ **런타임 시크릿 13개 정확일치 목록은 건드리지 않는다**(F-08) |
| Pub/Sub 토픽·구독 | 0 | 1 / 1 | |
| 알림 정책 | 0 | 5 | |
| 로그 기반 지표 | 0 | 5 | 사용자 정의 지표 무료 한도 내 |
| 업타임 체크 | 0 | 1 | `/healthz`만 (F-16: `/readyz`는 인증 필요) |
| 활성화 API | 10 | **13** | `monitoring`·`clouderrorreporting`·`pubsub` 추가 |

---

## 9. 열린 질문 [OPEN]

지우지 않는다. **`blocks` 표시가 있는 항목은 해당 작업 착수 전 해소해야 한다.**

| ID | 내용 | 심각도 | blocks |
|---|---|:--:|---|
| **OPEN-01** | **`web`이 현재 어디에 배포돼 있는가** — 레포에 web Dockerfile·배포 워크플로·호스팅 설정이 없어 확인 불가. 미배포면 W7은 신규 구축이고, 다른 곳(별도 호스팅)에 떠 있다면 로그 수집 경로 설계가 달라진다 | 高 | W7 |
| **OPEN-02** | **GitHub 저장소 공개/비공개와 CI 분 잔량** — D-003의 기각 근거(폴링 비용)와 T2 에이전트 실행 비용이 여기 달려 있다. 공개 저장소면 폴링 대안이 다시 살아난다 | 中 | 비용 확정, W9 |
| **OPEN-03** | **Discord 채널 분리** — 배포 알림 채널과 장애 알림 채널을 나눌 것인가. 지금 3개 webhook이 각기 다른 용도로 쓰이고 있어 4번째를 추가할지, 기존 것에 얹을지 미정 | 低 | W6 |
| **OPEN-04** | **결함 리포트의 국외 이전 판단** — GitHub은 국외 서비스다. 스택트레이스·로그 발췌에 매장 PII가 섞이면 PIPA 국외 이전 소지가 있다. 스펙상 `pii_policy: redacted_only`(원문 금지·참조 링크만)로 fail-closed 설계했으나, **마스킹 이후에도 이전 대상인지의 법적 판단은 미확인.** PLAN_25 W0.4 개인정보보호법 트랙과 함께 확인 | 高 | W5 본문 정책 확정 |
| **OPEN-05** | **`remediation.agent`의 실행 주체** — 저장소 CI 러너 위에서 코딩 에이전트를 돌린다는 것까지는 정해졌으나, 어느 에이전트/모델을 쓸지와 자격증명 보관 위치는 T2 착수 시 결정 | 中 | W9 (T2) |
| **OPEN-06** | **오탐 라벨 운영** — T2 전환 트리거가 "오탐 비율 < 20%"인데, 누가 언제 오탐 라벨을 다는지의 운영 규칙 미정 | 中 | T2 전환 판정 |
| **OPEN-07** | **DLQ 적재 시점의 로그 방출 여부** — `src/infrastructure/outbox/worker.py`의 DLQ 처리 본문을 이번 스캔에서 읽지 않았다. 구조화 로그를 이미 방출하는지, W2에서 추가해야 하는지 확인 필요 | 中 | W3 (`dlq_accumulating` 정책) |
| **OPEN-08** | **알림 정책의 "신규 오류 그룹" 구현 경로** — 오류 그룹화 서비스의 알림 채널 지원 범위(Pub/Sub 직결 가능 여부)를 라이브 문서로 확인해야 한다. 본 스펙은 **로그 기반 지표를 1차 경로**로 두어 이 불확실성과 무관하게 동작하도록 설계했으나(§12.4 P1), 그룹화 서비스 직결이 가능하면 더 간단해진다 | 低 | W3 구현 방식 |

---

## 10. 변경 이력

번복을 지우지 않고 위에 쌓는다.

- **2026-08-07 · v2 · 인계용 상세화.** §11~§17(작업 분해·컴포넌트 계약·권한 매트릭스·검증 계획·함정·착수 체크리스트·용어) 추가. 사실 F-16~F-19 보강, [OPEN-07]·[OPEN-08] 추가. 결정 내용 변경 없음
  ↳ `status`는 `draft` 유지 — 사인오프는 인계받은 담당자의 검토와 함께 한다
- **2026-08-07 · v1 · 초안.** 체크포인트 A 판정 3건(범위=api+web, 배포=조건부 자동, 원장=Issues+Discord) 및 축·능력 질문 4건 반영
  ↳ `PLAN_34 §0.3 D34-7`("prod 배포 = 자동")과 `backend-deploy.yml`(수동 전용)의 충돌을 **D-006 조건부 자동**으로 해소. **PLAN_34 갱신 필요**
  ↳ `PLAN_34 §0.3 D34-5`의 리전 표기 `ap-northeast-2`는 AWS 표기 오류. 사실은 `asia-northeast3`(F-13). **PLAN_34 정정 필요**

---
---

# 부록 — 인계용 (§11~§17)

> 여기부터는 **구현 담당자를 위한 절**이다. §1~§10이 "왜·무엇을"이라면 이 부록은 "어떻게·누가·언제 됐다고 판정하나"다. 스펙 본체가 바뀌면 이 부록도 함께 갱신한다.

## 11. 구현 작업 분해

### 11.1 의존 그래프

```
        W0 (착수 확인·API 활성화)
              │
      ┌───────┼───────────────┬──────────────┐
      ▼       ▼               ▼              ▼
     W1      W2              W4             W7
  구조화   신호 방출       이벤트 버스     web 컨테이너
   로깅   (tick·DLQ)      + 채널           + 배포
      │       │               │              │
      └───┬───┘               │              │
          ▼                   │              │
         W3 ◀─────────────────┘              │
   지표·알림정책(선언형 JSON)                 │
          │                                  │
          ▼                                  │
         W5 ──────────────────────────────────┘
    ops-relay + 이슈 리포터
          │
          ▼
         W6                W8
   Discord 미러        drift 센서·CI 게이트
          │                 │
          └────────┬────────┘
                   ▼
              === T1 완료 ===
                   │
          ┌────────┴────────┐
          ▼                 ▼
         W9                W10
  remediation.agent   조건부 자동배포 판정기
       [T2]                [T2]
```

### 11.2 작업 카드 (T1)

각 카드: **목적 / 산출물 위치 / 선행 / 수용 기준 / 되돌리기 / 예상 공수**.
공수는 이 레포에 익숙한 1인 기준 추정치다.

---

#### W0 · 착수 확인과 관측 API 활성화
- **목적** 알림 정책을 만들 수 있는 상태를 만든다. 현재는 API가 꺼져 있어 리소스 생성 자체가 불가(D-02).
- **산출물** `deploy/gcp/bootstrap-production.sh`의 `enable_apis()`에 3개 추가: `monitoring`·`clouderrorreporting`·`pubsub`.
- **선행** [OPEN-01]·[OPEN-02] 답, GCP 프로젝트 편집 권한.
- **수용 기준** 부트스트랩 재실행이 멱등하게 통과하고, 활성 API가 13개가 된다.
- **되돌리기** 🟢 API 비활성화(리소스 삭제 선행).
- **공수** 0.5h + 확인 대기.

#### W1 · 구조화 로깅 (api)
- **목적** D-01 해소. 예외가 플랫폼에서 `severity=ERROR`로 인식되고 오류 그룹화·로그 기반 지표의 입력이 된다.
- **산출물**
  - `src/infrastructure/observability/structured_logging.py` (신규) — 포매터 + 설정 함수. 계약은 §12.1.
  - `src/infrastructure/composition.py` 또는 `api/main.py` 부팅 경로에서 1회 설정.
  - `test/unit/infrastructure/test_structured_logging.py` (신규) — 필드·마스킹·레벨 매핑.
- **선행** 없음(W0과 병렬 가능).
- **수용 기준**
  1. 모든 로그 라인이 단일 라인 JSON이고 `severity` 필드를 갖는다.
  2. `main.py:364`의 미처리 예외 경로가 스택트레이스를 **로그에만** 싣고, 응답은 여전히 `{"detail":"internal_error"}`다.
  3. `main.py:389`의 도메인 에러가 `WARNING`으로, 미매핑 도메인 에러가 `ERROR`로 나간다.
  4. 마스킹 단위 테스트가 전화번호·이메일·토큰 패턴을 가린다.
  5. `pytest -m security`·clean-arch 센서(F-19)·`ruff format --check src test scripts` 통과.
- **되돌리기** 🟢 포매터 설정 호출 제거.
- **공수** 4~6h.
- **⚠ 비양보** `main.py:351`(헤더·바디 미로깅)·`main.py:365`(traceback 응답 미노출) 규율을 깨지 않는다. 마스킹은 fail-closed — 판단 불가하면 가린다.

#### W2 · 결정적 실패 신호 방출 (`/tick`·DLQ)
- **목적** D-03·D-04 해소. 지금은 자율 루프 정지와 DLQ 적재가 무음이다.
- **산출물**
  - `/tick` 실패 경로(`main.py:451-453`)가 구조화 `ERROR` 로그를 방출. 필드는 §12.1의 `event` 규약.
  - `/tick` **성공** 경로도 구조화 `INFO` 로그를 방출 — `tick_stalled` 정책이 **성공 신호의 부재**를 감지하기 때문(§12.4 P3). 성공 로그가 없으면 이 정책은 만들 수 없다.
  - outbox DLQ 적재 지점의 구조화 로그 ([OPEN-07] 확인 후 필요 시 추가).
- **선행** W1.
- **수용 기준** 로컬에서 `/tick` 강제 실패 시 `event=tick_failed` JSON 라인이, 정상 시 `event=tick_completed` 라인이 나온다. DLQ 적재 시 `event=outbox_dead_lettered` 라인이 나온다.
- **되돌리기** 🟢 로그 호출 제거.
- **공수** 3~4h (+ [OPEN-07] 조사 1h).

#### W3 · 로그 기반 지표 5종 + 알림 정책 5종 (선언형 JSON)
- **목적** 신호를 알림으로 승격. D-05가 요구한 "선언적 위치"를 여기서 만든다.
- **산출물**
  - `deploy/gcp/observability/metrics/*.json` (5개) — §12.4 표의 지표.
  - `deploy/gcp/observability/policies/*.json` (5개) — §12.4 표의 정책.
  - `deploy/gcp/observability/channels/pubsub.json` (1개).
  - `deploy/gcp/apply-observability.sh` — 멱등 apply. `bootstrap-production.sh` 스타일(`set -euo pipefail`, `die()`, `require_*`) 따름.
  - `deploy/gcp/observability/README.md` — 정책을 추가/수정하는 절차.
- **선행** W0·W2·W4.
- **수용 기준**
  1. apply를 **두 번** 실행해도 결과가 같다(멱등).
  2. 5개 정책이 전부 Pub/Sub 채널을 향한다.
  3. 각 정책의 임계값·창(window)이 §12.4 표와 일치한다.
  4. 정책 JSON에 프로젝트 ID·시크릿이 하드코딩돼 있지 않다(치환 변수 사용).
- **되돌리기** 🟡 정책 삭제 스크립트 필요 — apply 스크립트에 `--delete` 경로를 함께 만든다.
- **공수** 1~1.5일.

#### W4 · 이벤트 버스 + 알림 채널
- **목적** 알림 → 자동화 진입점. D-002.
- **산출물** Pub/Sub 토픽 1 + 구독 1(push), 알림 채널 1. `bootstrap-production.sh`에 `ensure_*` 함수 추가.
- **선행** W0.
- **수용 기준** 토픽에 수동 publish한 메시지가 `ops-relay`(W5 배포 후)에 도달한다. 구독 재시도 정책이 설정돼 있다.
- **되돌리기** 🟢 토픽·구독 삭제.
- **공수** 3~4h.

#### W5 · `ops-relay` 서비스 + 이슈 리포터 ★ 핵심
- **목적** D-003·D-001. 결함 이벤트를 정규화해 원장에 멱등 반영.
- **산출물**
  - `deploy/ops-relay/Dockerfile` + 최소 애플리케이션 (언어 자유 — Python이면 기존 uv 체계 재사용 가능).
  - 정규화·fingerprint·upsert 로직. 계약은 §12.2·§12.3.
  - 전용 SA·전용 시크릿(§13).
  - 배포 워크플로 `.github/workflows/ops-relay-deploy.yml` (기존 `backend-deploy.yml`의 WIF·Artifact Registry 패턴 재사용, 단 **런타임 시크릿 맵 검증 로직은 복사하지 않는다** — 그건 제품 api 전용이다).
  - 단위 테스트: 같은 이벤트 2회 → 이슈 1개, 닫힌 이슈에 재발 → 재오픈.
- **선행** W3·W4.
- **수용 기준**
  1. **멱등**: 동일 fingerprint 이벤트를 10회 보내면 이슈는 1개, 본문의 발생 카운트만 는다.
  2. **재오픈**: 닫힌 이슈의 fingerprint가 다시 오면 재오픈되고 라벨이 `reopened`로 바뀐다.
  3. **PII fail-closed**: 이벤트에 마스킹되지 않은 필드가 있으면 이슈를 만들지 않고 `ERROR` 로그만 남긴다(§12.3).
  4. 인증되지 않은 요청은 401. Pub/Sub push의 OIDC 토큰을 검증한다.
  5. 제품 SA·제품 시크릿·제품 DB에 접근하지 않는다(§13 매트릭스로 증명).
- **되돌리기** 🟡 서비스 삭제 + 구독 대상 변경.
- **공수** 2~3일.

#### W6 · Discord 미러
- **목적** 알림 즉시성. 원장은 아니다.
- **산출물** `ops-relay`가 이슈 생성/재오픈 시 Discord webhook 호출. 기존 `discord-notify.yml`의 페이로드 스타일 따름.
- **선행** W5, [OPEN-03] 답.
- **수용 기준** 이슈 링크가 포함된 메시지가 도착한다. **webhook 미설정 시 graceful skip**(기존 워크플로 관례). 메시지에 승인 버튼·액션이 없다(D34-4 — Discord는 승인 표면이 아니다).
- **되돌리기** 🟢 webhook env 제거.
- **공수** 2~3h.

#### W7 · web 컨테이너화 + 배포
- **목적** D-06. 사용자 표면을 파이프라인 안으로.
- **산출물** `deploy/web/Dockerfile`(Next.js standalone), Cloud Run 서비스, `.github/workflows/web-deploy.yml`, web 측 구조화 로깅.
- **선행** **[OPEN-01] 해소 필수.**
- **수용 기준** `pnpm --dir web build` 산출물이 컨테이너에서 뜨고, 서버 측 오류가 §12.1 규약으로 로깅되어 W3의 지표에 잡힌다.
- **되돌리기** 🟡 서비스 삭제.
- **공수** 1~1.5일 (미배포 상태 가정. [OPEN-01] 결과에 따라 크게 달라짐).

#### W8 · drift 센서 + CI 게이트
- **목적** D-05의 "파일이 진실"을 강제. 선언형 JSON이 실제 리소스와 어긋나는 것을 머지 전에 잡는다.
- **산출물**
  - `scripts/check_observability_drift.py` — 선언 파일 vs 라이브 리소스 비교.
  - `.github/workflows/`의 기존 게이트에 편입 또는 신규 워크플로.
  - `test/harness/` 정적 센서 — JSON 스키마 유효성·필수 필드·하드코딩 시크릿 부재(자격증명 없이 도는 always-green 센서).
- **선행** W3.
- **수용 기준** 정책을 콘솔에서 손으로 바꾸면 CI가 실패한다. 자격증명 없는 환경(포크 PR)에서는 정적 센서만 돌고 통과한다.
- **되돌리기** 🟢 게이트 비활성화.
- **공수** 1일.

### 11.3 작업 카드 (T2 — 트리거 충족 후)

#### W9 · `remediation.agent`
- **목적** §1의 최종 목표. 이슈 → 진단 → 수정 PR.
- **산출물** `repository_dispatch` 또는 이슈 라벨을 트리거로 하는 워크플로 + 에이전트 실행 스텝 + 가드(§12.5).
- **선행** T1 전환 트리거 충족, [OPEN-05]·[OPEN-02] 답.
- **수용 기준** ① PR만 만들고 머지·main push를 못 한다(권한으로 강제) ② 이슈당 시도 2회 상한 ③ 만든 PR이 기존 CI 게이트를 그대로 통과해야 리뷰 대상이 된다 ④ 에이전트가 프로덕션 시크릿에 접근하지 않는다.
- **공수** 2~4일.

#### W10 · 조건부 자동 배포 판정기 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- **목적** D-006 실현.
- **산출물** main push 시 변경 경로를 분류해 자동/수동을 결정하는 워크플로 + 판정 규칙(§12.6) + 규칙 단위 테스트.
- **수용 기준** §12.6 표의 각 행에 대해 판정 테스트가 있고, **분류 불가 입력은 수동으로 떨어진다**(fail-closed).
- **공수** 1일.

### 11.4 공수 합계

| 티어 | 합계 (1인 기준) |
|---|---|
| T1 (W0~W8) | **7~9 개발일** |
| T2 (W9~W10) | **3~5 개발일** |

---

## 12. 컴포넌트 계약

> 구현 자유도를 남기되, **이 계약을 어기면 파이프라인이 조용히 안 돈다.**

### 12.1 구조화 로그 레코드 (W1)

한 줄 = 하나의 JSON 오브젝트. 필수 필드:

| 필드 | 타입 | 값 | 비고 |
|---|---|---|---|
| `severity` | string | `DEBUG`\|`INFO`\|`WARNING`\|`ERROR`\|`CRITICAL` | 플랫폼이 심각도로 인식하는 예약 필드 |
| `message` | string | 사람이 읽는 요약 | **PII 금지** |
| `event` | string | 기계 판별용 이벤트명 (아래 목록) | 로그 기반 지표의 필터 키 |
| `service` | string | `api`\|`web`\|`ops-relay` | |
| `revision` | string | 배포 리비전 (`SERVICE_VERSION`) | 이미 주입됨(`backend-deploy.yml:537`) |
| `timestamp` | RFC3339 | | |
| `error.type` | string | 예외 클래스명 | ERROR일 때만 |
| `error.stack` | string | 스택트레이스 | **마스킹 통과 후에만.** ERROR일 때만 |
| `http.method`/`http.path`/`http.status`/`http.duration_ms` | | 액세스 로그 | 기존 `main.py:354` 대체 |
| `trace` | string | 트레이스 상관 ID | 있으면 |

**이벤트명 목록 (최소)**

| `event` | severity | 방출 지점 |
|---|---|---|
| `http_access` | INFO | `main.py` 액세스 미들웨어 |
| `unhandled_error` | ERROR | `main.py:364` |
| `domain_error` | WARNING | `main.py:386` (매핑된 것) |
| `unmapped_domain_error` | ERROR | `main.py:399` |
| `tick_completed` | INFO | `/tick` 성공 — **P3 정책의 근거. 빠뜨리면 안 된다** |
| `tick_failed` | ERROR | `/tick` errors 경로 |
| `outbox_dead_lettered` | ERROR | DLQ 적재 ([OPEN-07]) |

**마스킹 규칙 (fail-closed)**
- 전화번호·이메일·사업자번호·주민번호 패턴 → 고정 토큰으로 치환.
- 인증 헤더·토큰·DSN·API 키 패턴 → 전체 치환.
- 판단 불가하면 **가린다**. 통과시키지 않는다.
- 기존 도메인 경계 `prepare_trace_export`(`observability.py`)의 redaction 정책과 **모순되지 않게** 맞춘다. 두 곳에서 다른 기준을 쓰면 나중에 반드시 어긋난다.

### 12.2 결함 이벤트 (알림 → `ops-relay`)

`ops-relay`가 받아 정규화한 뒤 내부적으로 다루는 형태:

```
schema_version   : 1
fingerprint      : sha256(service + "|" + error_group)   ← 리비전 미포함 (D-010)
service          : api | web | ops-relay | ci | deploy
error_group      : 오류 그룹 식별자 또는 event명
severity         : critical | high | medium
policy           : 발화한 알림 정책 ID (P1~P5)
first_seen       : RFC3339
last_seen        : RFC3339
occurrence_count : int
revision         : 관측된 리비전 목록 (본문 사실로만)
evidence         : { log_query_url, error_group_url, run_url }   ← 링크만. 본문 금지
```

**불변식**
1. `evidence`는 **링크만** 담는다. 로그 본문·스택트레이스 원문을 넣지 않는다(D-001 ⚠ 조건).
2. `fingerprint`는 결정론적이다. 같은 입력 → 같은 값.
3. 알 수 없는 필드가 오면 **드롭하지 말고** `severity=medium`으로 승격해 원장에 올린다 — 조용한 유실이 최악이다.

### 12.3 이슈 규약 (`report.sink`)

| 요소 | 규약 |
|---|---|
| 제목 | `[<service>] <error_group 요약>` |
| 라벨 (필수) | `ops-auto` (자동 생성 표식) · `fp:<fingerprint 앞 12자>` (dedupe 키) · `sev:<severity>` |
| 라벨 (운영) | `triaged` · `false-positive` (오탐 — T2 트리거 측정용, [OPEN-06]) · `reopened` |
| 본문 | ① 무엇이 / ② 언제 처음·마지막 / ③ 몇 번 / ④ 어느 리비전에서 / ⑤ 증거 링크 / ⑥ 관련 코드 경로 추정 |
| 본문 금지 | 로그 원문 · 스택트레이스 원문 · 테넌트 식별자 · 매장/직원 개인정보 |
| 상태 전이 | `open` → (사람) `triaged` → (PR 링크) `in_progress` → (PR 머지) `resolved`(close) → (재발) `reopened` |
| upsert 규칙 | `fp:` 라벨로 열린 이슈 검색 → 있으면 본문 카운트/`last_seen` 갱신, 없고 닫힌 이슈가 있으면 재오픈, 둘 다 없으면 신규 생성 |

**PII fail-closed** — 본문 생성 직전 마스킹 검사를 한 번 더 한다. 검사 실패 시 **이슈를 만들지 않고** 내부 `ERROR` 로그만 남긴다. 국외 원장에 PII를 흘리는 것보다 리포트 1건을 잃는 편이 낫다([OPEN-04]).

### 12.4 알림 정책 5종 (W3)

| ID | 이름 | 감지 대상 | 지표(로그 기반) | 조건 | 심각도 |
|---|---|---|---|---|:--:|
| **P1** | `new_error_group` | 새로운 종류의 오류 출현 | `error_count` — `severity>=ERROR` 카운터, 라벨: `service`·`error_group`·`revision` | 임의 시계열이 5분 창에서 `> 0` | high |
| **P2** | `error_rate_burst` | 오류 급증 | 동일 `error_count` 합계 | 5분 창 합계가 임계 초과 (초기값 `> 10`, 파일럿 트래픽 관측 후 조정) | critical |
| **P3** | `tick_stalled` | **자율 루프 정지** | `tick_success` — `event=tick_completed` 카운터 | **부재(absence)** — 10분간 데이터 없음 | critical |
| **P4** | `dlq_accumulating` | 부작용 유실 위험 | `dlq_enqueued` — `event=outbox_dead_lettered` 카운터 | 15분 창 합계 `> 0` | high |
| **P5** | `endpoint_unreachable` | 서비스 무응답 | 업타임 체크 (`/healthz`) | 2회 연속 실패 | critical |

**설계 주석 (반드시 읽을 것)**
- **P3이 이 파이프라인에서 가장 중요한 정책이다.** 다른 정책은 "나쁜 일이 일어남"을 잡지만, P3은 "아무 일도 안 일어남"을 잡는다. `/tick`은 자율 루프의 유일한 구동원(PLAN_34 §3.2)이므로, 이게 멈추면 시스템은 조용히 죽어 있다. **부재 조건이라 성공 로그(`tick_completed`)가 반드시 선행되어야 한다** — W2가 W3의 선행인 이유.
- **P5는 정상을 증명하지 않는다.** `/healthz`는 프로세스 생존만 보고 의존성을 검사하지 않는다(F-17, `PLAN_34:129`). DB가 죽어도 P5는 초록이다. **P5가 초록이라고 안심하면 안 되고, P3·P1과 반드시 병행해야 한다.** `/readyz`는 인증이 필요해(F-16) 외부 무인증 프로브로 쓸 수 없다.
- **P1의 임계값은 낮게, P2는 높게.** P1은 "처음 보는 오류"라 1건도 의미가 있고, P2는 "이미 아는 오류의 폭증"이라 임계가 있어야 노이즈가 안 난다.
- **모든 정책은 Pub/Sub 채널 하나만 바라본다**(D-002). 정책마다 다른 채널을 붙이면 나중에 리포터를 바꿀 때 5곳을 고쳐야 한다.

### 12.5 `remediation.agent` 가드 (T2, W9)

| 가드 | 내용 | 강제 수단 |
|---|---|---|
| propose-only | PR 생성까지만 | 토큰 권한에서 머지·push 권한 제거 (문서 규약이 아니라 **권한으로**) |
| 브랜치 | `ops-auto/<fingerprint 앞 12자>` 고정 | 워크플로 |
| 재시도 상한 | 이슈당 2회 | 이슈 코멘트/라벨로 시도 횟수 추적 |
| 라벨 게이팅 | `ops-auto` 라벨이 있고 `false-positive`가 없을 때만 기동 | 워크플로 조건 |
| 시크릿 격리 | 프로덕션 런타임 시크릿 접근 금지 | 워크플로 환경 분리 |
| 검증자 | 기존 CI 게이트(F-11)가 유일한 통과 기준. 게이트를 우회하거나 수정하는 PR은 자동 거부 | `.github/workflows/**` 변경 시 라벨링/차단 |
| 미러 불변식 | 에이전트가 `.claude/` 또는 `.codex/prompts/`를 건드리면 **양쪽 모두** 갱신해야 한다(F-18) | `test/harness` 미러 센서가 CI에서 차단 |

### 12.6 조건부 자동 배포 판정 규칙 (T2, W10)

main 머지 시 변경 경로를 분류한다. **하나라도 "수동"에 걸리면 전체가 수동이다.**

| 변경 경로 | 판정 | 이유 |
|---|:--:|---|
| `src/infrastructure/persistence/migrations/**` | **수동** | 스키마 변경 → forward-only 경계(F-12)에서 자동 롤백 불가 |
| `deploy/**` | **수동** | 배포 자체의 형태가 바뀜 |
| `.github/workflows/backend-deploy.yml` | **수동** | 배포 파이프라인 자기수정 |
| `scripts/{migrate,setup_storeos_checkpointer,bootstrap_storeos_runtime,contract_runtime_executable_digest}*.py` | **수동** | 배포 잡의 동작 변경 |
| `pyproject.toml` / `uv.lock` | **수동** | 런타임 의존 변경 → 이미지 표면 변화 |
| `src/**` (위 제외) | 자동 | 순수 코드. 리비전 롤백으로 복구 가능 |
| `web/**`, `test/**`, `docs/**` | 자동 | |
| 위 어디에도 매칭 안 됨 | **수동** | **fail-closed 기본값** |

추가 조건: 자동 경로라도 **게이트 전부 통과 + `/readyz` smoke 성공**이라야 승격한다(기존 `backend-deploy.yml` 로직 그대로 재사용).

---

## 13. 권한·아이덴티티 매트릭스

**원칙** — 신규 컴포넌트는 신규 아이덴티티를 갖는다. 기존 제품 SA의 권한을 넓히지 않는다(D-003 forward_constraint).

| 아이덴티티 | 기존/신규 | 필요한 권한 | 절대 주면 안 되는 것 |
|---|:--:|---|---|
| `deploy` SA | 기존 | (현행 유지) + 관측 리소스 apply를 이 SA로 할 경우 모니터링/로깅 설정 편집 권한 | 제품 DB 접근 |
| `api-runtime` SA | 기존 | **변경 없음** | **이슈 트래커 자격증명 — 절대 금지** |
| `migration` SA | 기존 | 변경 없음 | |
| `scheduler` SA | 기존 | 변경 없음 | |
| **`ops-relay-runtime` SA** | **신규** | ① `ops-relay` 전용 시크릿 1건 접근 ② 로그 쓰기 ③ (필요 시) 로그 조회 링크 생성 | **제품 DB·제품 시크릿·Supabase·KP DB 일체** |
| Pub/Sub push 아이덴티티 | 신규 | `ops-relay` 서비스 호출 권한만 | 그 외 전부 |
| 이슈 트래커 자격증명 | 신규 | 이슈 읽기·쓰기·라벨. (T2에서) PR 생성 | **머지 권한·main push 권한·설정 변경 권한** |

**검증 방법** — §14.3의 권한 센서로 "제품 SA에 이슈 트래커 시크릿 접근 권한이 없음"을 자동 확인한다. 문서 약속이 아니라 코드로 강제한다(§4 비양보 ②).

---

## 14. 검증 계획 — "됐다"의 증거

이 레포는 **센서(테스트)가 규율을 강제하는** 문화다(F-18·F-19). 이 파이프라인도 같은 방식으로 검증한다.

### 14.1 단위·정적 센서 (자격증명 불필요 — 항상 CI에서 돈다)

| 센서 | 무엇을 막나 | 위치 제안 |
|---|---|---|
| 로그 포매터 계약 | 필수 필드 누락·severity 매핑 오류 | `test/unit/infrastructure/` |
| 마스킹 fail-closed | PII 패턴이 로그·이슈 본문으로 새는 것 | `test/security/` (`-m security`) |
| fingerprint 결정성·멱등 | 중복 이슈 폭발 | `test/unit/` |
| 관측 JSON 스키마 유효성 | 잘못된 정책 파일이 머지되는 것 | `test/harness/` (always-green) |
| 하드코딩 시크릿 부재 | 정책 JSON·스크립트에 자격증명 커밋 | `test/harness/` |
| 배포 판정 규칙 (T2) | 마이그레이션이 자동 배포로 새는 것 | `test/unit/` |
| clean-arch 경계 | 로그 포매터가 domain/application을 오염 | 기존 `test/harness/test_clean_arch_boundaries.py`가 자동 커버 |
| 미러 parity | `.claude/`·`.codex/prompts/` 발산 | 기존 `test/harness/test_harness_selfcheck.py`가 자동 커버 |

### 14.2 통합 검증 (자격증명 필요 — 수동/스케줄)

| 검증 | 방법 | 통과 기준 |
|---|---|---|
| 종단 리허설 | 합성 오류 이벤트를 Pub/Sub에 직접 publish | 15분 내 이슈 1건 + Discord 1건. 이슈에 PII 없음 |
| 멱등 | 같은 이벤트 10회 publish | 이슈 1건, 카운트 10 |
| 재오픈 | 이슈 close 후 같은 fingerprint 재발 | 재오픈 + `reopened` 라벨 |
| P3 부재 감지 | Scheduler 잡을 일시정지 후 15분 대기 | `tick_stalled` 발화 → 이슈 생성 |
| drift | 콘솔에서 정책 임계값을 손으로 변경 | CI drift 센서 실패 |
| 권한 격리 | 제품 `api-runtime` SA로 이슈 트래커 시크릿 접근 시도 | 거부됨 |

> **주의** — 합성 오류를 만들려고 프로덕션 `api`에 "일부러 500을 내는 엔드포인트"를 추가하지 말 것. 테스트 표면은 prod에서 반드시 비활성이어야 한다(`AGENTS.md` 작업 원칙). Pub/Sub에 직접 publish하는 쪽이 안전하고 충분하다.

### 14.3 운영 검증 (T1→T2 전환 판정)

`.infra/ledger.yaml`의 `tier_transition_triggers.T1_to_T2` 3개 지표를 14일간 측정한다. 측정 주체와 오탐 라벨 규칙은 [OPEN-06].

---

## 15. 함정 목록 — 착수 전 필독

이 레포 특유의 것들이다. 일반적인 GCP 지식만으로는 밟는다.

1. **런타임 시크릿 13개 정확 일치** (`backend-deploy.yml:247-262`) — 제품 `api`에 시크릿을 하나라도 추가/제거하면 **프로덕션 배포가 즉시 실패**한다. `ops-relay`를 별도 서비스로 분리한 결정적 이유(D-003). 이 목록을 건드릴 계획이 생기면 먼저 이 스펙을 갱신하라.
2. **forward-only 경계** (`backend-deploy.yml:625-717`) — digest-less 리비전을 지운 뒤에는 자동 롤백이 **의도적으로 꺼진다**. 자동 배포 판정기(§12.6)가 fail-closed여야 하는 이유.
3. **`/readyz`는 인증이 필요하다** (F-16) — 외부 업타임 체크로 쓸 수 없다. `/healthz`만 쓴다.
4. **`/healthz`는 정상을 증명하지 않는다** (F-17) — 의존성 검사를 하지 않는다. 초록이어도 DB가 죽어 있을 수 있다. P3·P1과 병행하지 않으면 무의미하다.
5. **Discord는 승인 표면이 아니다** (D34-4) — 알림만. 버튼·액션·승인 링크를 붙이지 말 것. 보안 비양보 항목이다.
6. **로그 레벨을 DEBUG로 올린 채 두지 말 것** (D-009) — 비용이 예측을 벗어나는 유일한 경로다.
7. **dedupe 키에 리비전을 넣지 말 것** (D-010) — 배포마다 같은 버그가 새 이슈로 열린다.
8. **`.claude/` ↔ `.codex/prompts/` 미러** (F-18) — 자동 대응용 커맨드·스킬을 추가하면 **양쪽에 같은 상대경로·바이트 동일**로 넣어야 한다. 아니면 미러 센서가 실패한다(머지는 막히지 않는다).
9. **clean-arch 센서** (F-19) — 로그 포매터는 `src/infrastructure/`에만. `domain`이 외부 패키지를 import하면 pytest가 실패한다.
10. **`ruff format --check .`** — 새로 추가하는 스크립트도 포맷 대상이다. 범위는 린트와 같은 `.` 이다.
11. **at-least-once** (D-002) — Pub/Sub 재전송은 예외가 아니라 정상이다. 멱등하지 않으면 이슈가 폭발한다.
12. **제품 인시던트와 섞지 말 것** (§1) — `PostgresIncidentSignalWorker`·`BusinessSliKind`는 테넌트 RLS 범위의 *매장* 인시던트다. 패턴은 참고하되 테이블·원장·채널을 공유하지 않는다.
13. **GitHub Actions script injection** — PR 제목·이슈 본문 등 공격자 제어 가능 값을 `run:` 안에 `${{ }}`로 직접 넣지 않는다. 전부 `env:`로 주입한다. 기존 `discord-notify.yml` 상단 주석이 같은 규율을 명시한다. **자동 대응 에이전트는 이슈 본문을 입력으로 받으므로 이 위험이 특히 크다.**

---

## 16. 착수 체크리스트

담당자가 첫날 확인할 것.

- [ ] `.infra/context.md`를 읽었다 (사실의 출처와 미확인 범위를 안다)
- [ ] `docs/HARNESS_PROTOCOL.md` §0 문서 위계를 안다 (충돌 시 Store OS wins)
- [ ] `.github/workflows/backend-deploy.yml`을 처음부터 끝까지 읽었다 (특히 247-262, 625-717)
- [ ] §15 함정 13개를 읽었다
- [ ] **[OPEN-01]** web이 현재 어디에 배포돼 있는지 확인했다 → W7 범위 확정
- [ ] **[OPEN-02]** 저장소 공개여부·CI 분 잔량 확인 → 비용 확정
- [ ] **[OPEN-04]** PII 국외이전 판단을 PLAN_25 W0.4 트랙에 올렸다 → W5 본문 정책 확정
- [ ] **[OPEN-07]** `src/infrastructure/outbox/worker.py`의 DLQ 처리에서 로그 방출 여부 확인 → W2 범위 확정
- [ ] GCP 프로젝트(`retired-project`) 편집 권한과 `gh` CLI 인증이 있다
- [ ] 로컬에서 `pytest -m "not awaiting_impl"`·`ruff check .`·`mypy src`가 통과한다 (기준선 확보)
- [ ] 이 스펙의 사인오프 여부를 결정했다 (`status: draft` → `signed-off`)

**작업 순서 권장** — W0 → (W1 ∥ W4 ∥ W7) → W2 → W3 → W5 → (W6 ∥ W8) → T1 종료 판정 → 14일 관측 → W9·W10. (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)

---

## 17. 용어

| 용어 | 뜻 |
|---|---|
| `report.sink` | 결함 리포트의 단일 원장. 여기서는 GitHub Issues (신규 어휘) |
| `remediation.agent` | 원장을 읽고 진단·수정 제안을 만드는 자동 대응 실행체 (신규 어휘) |
| fingerprint | 중복 제거 키. `sha256(service + "|" + error_group)`. 리비전 미포함 |
| propose-only | 제안까지만 하고 확정 권한은 없는 권한 모델. 이 레포 전반의 철학 |
| fail-closed | 판단이 불확실하면 **막는** 쪽으로 기본값을 둔다. 마스킹·배포 판정·PII 검사에 적용 |
| forward-only | 되돌릴 수 없고 앞으로만 갈 수 있는 상태. digest-less 리비전 제거 후의 배포 |
| T1/T2/T3 | 성숙도 티어. 지금/곧/나중. 각각 관측 가능한 전환 트리거를 가진다 |
| L1/L2/L3 | 사실 신뢰도. L1=코드·실행 중 인프라(가장 강함), L2=설계서, L3=기획서 |
| 🔴🟡🟢 | 되돌림 비용. 재구축급 / 부분 재작성 / 설정 교체 |
