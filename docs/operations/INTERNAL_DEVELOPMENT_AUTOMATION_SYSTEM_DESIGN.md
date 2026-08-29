# 내부 개발 자동화 시스템 설계 및 비용안

> 문서 상태: Proposed v0.2 — LLM subscription-only  
> 기준일: 2026-08-28  
> 대상 장비: Mac mini M4 Pro · 14C CPU / 20C GPU / 16C NE · 48GB 통합 메모리 · 1TB SSD · GbE · macOS  
> 범위: Store OS의 개발·테스트·배포·장애 대응 자동화. 제품 안에서 고객 업무를 수행하는 Agent Runtime과는 별도 시스템이다.

## 0. 결론

이 시스템은 다음 조합으로 시작하는 것이 가장 현실적이다.

1. **Founder 명령 표면**: Claude Code Channels + Telegram을 기본으로 하고 Hermes Agent는 subscription-only 검증 뒤 선택한다. Founder마다 개인 Telegram 계정을 연결하고 공유 계정은 쓰지 않는다.
2. **결정론적 통제 계층**: 별도 private repository의 얇은 `opsctl`이 명령 검증, 정족수, 작업 임대, 파일 잠금, 구독 한도, 증거, 승인, 중지를 관리한다.
3. **개발 실행 계층**: ChatGPT Pro 20x의 Codex와 Claude Max 20x의 공식 Claude Code를 각각 하나의 실행 lane으로 둔다. Prime Agent는 ChatGPT Pro OAuth를 사용하는 Codex lane에만 선택적으로 붙인다.
4. **작업 격리**: Agent별 Git worktree와 외부 container/VM을 만든다. 기존 사람이 작업 중인 checkout을 Agent가 직접 사용하지 않는다.
5. **정본**: 주차별 목표·작업·PR·승인·배포 증거의 정본은 GitHub다. Mac mini의 로컬 DB는 임대와 프로세스 상태를 위한 복구 가능한 임시 상태다.
6. **검증과 배포**: Agent가 만든 커밋은 GitHub Actions가 독립 검증한다. 운영 배포는 Mac mini가 아니라 protected GitHub Environment와 기존 GCP WIF 경로가 담당한다.
7. **초기 병렬도**: 구현 worker 2개 + 읽기 전용 reviewer/triage 1개가 적정하다. 무거운 전체 pytest, Next build, Playwright는 하나의 독점 슬롯으로 직렬화한다.
8. **비용 기준안**: 공개 정액제 중 최고 사용량 플랜인 ChatGPT Pro 20x와 Claude Max 20x를 각각 1개 사용하면 초기 권장 운영비는 **월 약 $498, 약 69.7만 원**이다. 환율·세금·결제 예비비 10%를 더해 **월 80만 원 한도**로 시작한다. LLM API 사용료는 **$0**이며, 인건비와 기존 Store OS 운영 인프라는 별도다.

Hermes나 Prime Agent 자체가 이미 상위 Agent harness이므로 내부 개발 자동화에 별도 LangGraph/LangChain 실행 루프를 다시 만들지 않는다. Store OS 제품 런타임은 기존 LangGraph·LangChain 계약을 그대로 유지한다. 내부 자동화는 단순한 상태 머신과 정책 코드로 충분한 동안 `opsctl`로 관리한다.

이 문서에서 “API를 사용하지 않는다”는 것은 **OpenAI·Anthropic의 LLM API key와 종량제 inference를 사용하지 않는다**는 뜻이다. GitHub, Telegram, GCP 같은 운영 서비스 API는 자동화에 필요하다. LLM 인증은 모두 이름이 지정된 구독자의 OAuth/login 세션으로만 수행하고, 사용 한도에 도달하면 추가 credit을 구매하지 않고 reset까지 queue를 멈춘다.

---

## 1. 목표와 비목표

### 1.1 목표

- 여러 Founder가 휴대폰에서 자연어로 주차별 목표를 제안·승인·중지·조회한다.
- 승인된 목표를 GitHub 작업으로 분해하고, 독립 작업은 여러 coding agent가 병렬로 수행한다.
- 모든 Agent 실행은 명시된 기준 커밋, 허용 경로, 구독 lane, 시간, 테스트, 위험 등급을 가진다.
- Agent가 코드를 변경하고 테스트하고 로컬 커밋까지 만들되, 원격 push·PR·배포 권한은 통제 계층이 가진다.
- CI, 운영 로그, trace, E2E 실패를 자동 수집해 재현 테스트와 수정 Draft PR을 만든다.
- Agent의 prompt·skill·subscription lane 개선은 자동 적용하지 않고 eval과 승인 뒤 승격한다.
- Mac mini 재부팅, worker 중단, 중복 메시지, 네트워크 단절 뒤에도 정확히 한 번의 상태 전이를 유지한다.

### 1.2 비목표

- Mac mini를 고객-facing production runtime이나 유일한 CI로 사용하지 않는다.
- Hermes/Prime Agent에 production DB, 운영 배포 키, 고객 개인정보 원문을 주지 않는다.
- Agent가 직접 main에 push하거나 운영 배포를 승인하게 하지 않는다.
- 현재 Store OS monorepo를 frontend/backend/agent별 repository로 분리하지 않는다.
- 대화 메시지의 마지막 명령이 이전 Founder 결정을 덮어쓰는 방식으로 운영하지 않는다.
- 실패 trace가 자동으로 prompt·skill·memory를 고치는 자가변경 루프를 허용하지 않는다.

---

## 2. 전체 시스템 구성도

```mermaid
flowchart TB
    subgraph FC[Founder Council]
        F1[Founder A 휴대폰]
        F2[Founder B 휴대폰]
        F3[Founder C 휴대폰]
        F4[Founder D 휴대폰]
    end

    MSG[Telegram 기본 채널<br/>Claude Code Channels 우선<br/>Hermes 선택]

    subgraph MM[Mac mini - 내부 개발 자동화 전용]
        H[Founder Gateway<br/>명령·상태·알림]
        C[opsctl Control Plane<br/>정책·정족수·구독 한도·임대·중지]
        S[(SQLite WAL<br/>lease·lock·process·dedupe)]
        D[Dispatcher / Watchdog<br/>launchd 상시 실행]
        R[Cross-model Reviewer / Triage<br/>동일 구독 pool 사용]

        subgraph WP[격리된 Worker Pool]
            W1[Worker 1<br/>Codex / Prime 선택<br/>ChatGPT Pro 20x OAuth]
            W2[Worker 2<br/>공식 Claude Code<br/>Claude Max 20x OAuth]
            T[Heavy Test Slot<br/>pytest·Next build·Playwright]
        end

        OT[OTel redacted exporter]
        AUTH[macOS Keychain<br/>구독 OAuth 세션]
    end

    GH[GitHub Organization<br/>Issues·Projects·PR·Rules·Evidence]
    APP[GitHub App<br/>짧은 수명 토큰]
    CI[GitHub Actions<br/>독립 CI·보안·readiness]
    ENV[Protected Environments<br/>staging / production]
    GCP[Store OS GCP Runtime<br/>Cloud Run·Scheduler·Supabase]
    LF[Self-host Langfuse<br/>agent-ops project]
    SM[Secret Manager / Keychain]
    TS[Tailscale private admin path]

    F1 --> MSG
    F2 --> MSG
    F3 --> MSG
    F4 --> MSG
    MSG --> H --> C
    C <--> S
    D <--> C
    C --> W1
    C --> W2
    C --> R
    W1 --> T
    W2 --> T
    W1 --> C
    W2 --> C
    R --> C
    C --> APP --> GH
    GH --> CI --> ENV --> GCP
    CI --> C
    GCP --> C
    C --> OT --> LF
    AUTH --> W1
    AUTH --> W2
    SM --> C
    TS --> H
```

### 2.1 권한 흐름의 핵심

- Claude Code Channels 또는 Hermes는 **명령 입력과 상태 전달**만 담당한다. GitHub push나 배포 권한은 갖지 않는다.
- Hermes가 별도 LLM을 요구하는 기능은 기본 구성에서 끈다. 향후 Nous Portal 같은 정액 구독을 별도 승인했을 때만 활성화한다.
- Claude Code Channels의 Telegram 연동은 현재 research preview다. Founder별 sender ID를 allowlist에 등록하되, 기능 변경이나 장애에 대비해 같은 구조화 명령을 받는 Hermes/단순 Telegram gateway fallback을 유지한다.
- coding agent는 **격리 worktree 안의 파일 수정·테스트·로컬 커밋**까지만 한다.
- `opsctl`은 결과의 기준 SHA, 허용 경로, 테스트 증거, secret scan을 검사한 뒤 GitHub App의 짧은 수명 토큰으로 branch push와 Draft PR 생성만 수행한다.
- GitHub Actions가 깨끗한 환경에서 다시 검증한다.
- staging/production 배포는 GitHub protected environment의 사람 승인을 통과해야 한다.

---

## 3. 제품 Runtime과 내부 자동화 Runtime의 경계

| 구분 | Store OS 제품 Runtime | 내부 개발 자동화 |
|---|---|---|
| 목적 | 점주·직원·매장 capability 실행 | 코드 개발·검증·배포·장애 대응 |
| 주요 기반 | LangGraph outer runtime, LangChain/Deep Agents inner path | Codex, Claude Code, Prime Agent 선택, Channels/Hermes, `opsctl` |
| 상태 정본 | Store OS Postgres/RLS/checkpointer/outbox | GitHub + 로컬 SQLite 임시 상태 |
| 개인정보 | tenant·store 격리 계약 적용 | 원칙적으로 고객 원문 미수집, redacted evidence만 |
| 승인 | 제품의 ToolPolicyGateway·approval-linked outbox | Founder Council·CODEOWNERS·GitHub Environment |
| 배포 | Cloud Run/Scheduler/Supabase | GitHub Actions를 호출할 뿐 직접 운영 credential 미보유 |

내부 자동화에 LangGraph를 추가하지 않는 이유는 다음과 같다.

- Codex·Claude Code·Prime Agent가 이미 계획, 장기 실행, subagent, schedule, memory, background session을 제공한다.
- 내부 통제 문제의 대부분은 LLM 추론이 아니라 정족수, CAS, 임대 TTL, 파일 잠금, 멱등성, 구독 quota와 같은 결정론적 규칙이다.
- 여기에 또 하나의 Agent graph를 넣으면 Agent 내부 상태와 통제 상태가 이중화되고, 중지·재개·승인의 권위가 불명확해진다.
- 향후 단순 DB 상태 머신으로 표현하기 어려운 장기 분기 workflow가 실제 측정으로 확인될 때만 LangGraph 도입 ADR을 별도로 연다.

제품 런타임 변경 시에는 [AGENTS.md](../../AGENTS.md), [HARNESS_PROTOCOL.md](../HARNESS_PROTOCOL.md), [PLAN_27](../plans/PLAN_27_agent_runtime_orchestration_contract.md), [TESTING.md](../../TESTING.md)의 기존 계약이 우선한다.

---

## 4. Founder Council: 여러 Founder의 명령과 승인

### 4.1 신원 원칙

- Telegram/Slack의 각 사용자 ID를 내부 `principal_id`와 1:1 매핑한다.
- Founder마다 개인 계정과 MFA를 사용한다. 공용 Telegram 계정이나 공용 GitHub 계정은 금지한다.
- Channels/Hermes의 pairing과 allowlist는 입구 보안일 뿐이다. 고위험 승인 권위는 `opsctl`과 GitHub에 둔다.
- Channels의 permission relay는 allowlist 사용자가 tool 사용을 승인할 수 있으므로 production·secret·DB 권한에는 사용하지 않는다.
- 운영 배포·secret·DB/RLS 같은 고위험 행위는 모바일 메시지 하나만으로 완료되지 않는다. GitHub Environment 또는 별도 2차 인증이 필요하다.

### 4.2 초기 역할 매핑

현재 팀 R&R을 권한 역할에 다음과 같이 매핑한다. 이것은 법적 Founder 지위가 아니라 시스템 권한의 초기안이다.

| 멤버 | 초기 시스템 역할 | 주 승인 범위 |
|---|---|---|
| 김태환 | Product/AI owner | 주차 목표, 제품 범위, Agent/eval 정책 |
| 김민수 | Engineering owner | 코드 병합, staging, 앱 아키텍처 |
| 황동건 | GTM/CRM owner | 마케팅·CRM·브랜드·대외 메시지 |
| 홍진영 | Infra/Security owner | CI/CD, production, DB/RLS, secret |

### 4.3 정족수와 권한표

| 행위 | 최소 승인 | 자동화 동작 |
|---|---:|---|
| 상태·비용·진행률 조회 | Founder 1명 | 즉시 조회 |
| 주차 목표 초안 제안 | Founder 1명 | `PROPOSED` 생성 |
| 주차 목표 활성화 | 서로 다른 Founder 2명, Product/Engineering 중 1명 포함 | immutable mission version 생성 |
| 승인 범위 안의 우선순위 조정 | 해당 domain owner 1명 | 미시작 task만 재정렬 |
| 범위 확대·구독 좌석 추가 | Founder 2명 | 새 mission version과 고정비 변경 필요 |
| 일반 PR merge | Engineering owner 또는 지정 CODEOWNER | CI green 뒤 merge 가능 |
| staging 배포 | Engineering owner 1명 | protected environment 승인 |
| production 배포 | Engineering + Infra, 서로 다른 2명 | protected environment 2인 승인 |
| DB migration·RLS·secret 변경 | Infra + 다른 Founder 1명 | 별도 high-risk review |
| 가격·계약·대량 CRM 발송 | GTM + 다른 Founder 1명 | payload digest를 승인에 결속 |
| 전체/범위별 긴급 중지 | Founder 누구나 1명 | 즉시 stop, 실행 중 worker 취소 |
| 긴급 중지 후 재개 | Founder 2명, Engineering/Infra 중 1명 포함 | 원인·대응 evidence 필요 |
| 장애 rollback | Engineering 또는 Infra 1명 | 즉시 실행 가능, 사후 audit 필수 |

### 4.4 충돌 처리

주차 목표와 정책은 수정 가능한 한 행이 아니라 **불변 버전**이다.

```mermaid
stateDiagram-v2
    [*] --> PROPOSED
    PROPOSED --> REVIEWING
    REVIEWING --> ACTIVE: 정족수 충족
    REVIEWING --> REJECTED
    ACTIVE --> SUPERSEDED: 새 버전 승인
    ACTIVE --> PAUSED: stop 또는 충돌
    PAUSED --> ACTIVE: 재개 정족수 충족
    REVIEWING --> CONFLICTED: 상충 명령
    ACTIVE --> CONFLICTED: 범위·구독 lane 상충
    CONFLICTED --> REVIEWING: Founder 조정안
```

- 같은 scope에 상충하는 명령이 들어오면 `last message wins`를 금지한다.
- 영향받은 scope의 dispatch를 `CONFLICTED`로 멈추고, Founder에게 차이와 선택지를 보낸다.
- 이미 실행 중인 무관 task는 계속 진행할 수 있다.
- 모든 승인에는 `mission_version`, `task_id`, `commit_sha`, `target_env`, `workflow_version`, `payload_digest`, `expires_at`을 결속한다.

### 4.5 Founder 휴대폰 명령 예시

```text
/goal propose 2026-W36 "MON-03 실데이터 관통 + 배포 차단 2건 해소" task_cap=40
/goal review 2026-W36-v1
/goal approve 2026-W36-v1
/status scope=week
/usage providers
/cost fixed
/stop scope=deploy reason="의심스러운 secret 노출"
/incident inspect INC-2026-0828-01
/resume scope=deploy evidence=EV-...
```

자연어도 허용하되 Channels/Hermes가 바로 실행하지 않고 위 구조화 명령의 preview로 변환해 Founder에게 확인시킨다.

---

## 5. Git과 repository 전략

### 5.1 repository를 나눌 것인가

**제품 repository는 현재 monorepo를 유지한다.** `web/`, 동결된 `mobile/`, Python backend, E2E, 배포 workflow와 계약 테스트가 서로 교차 검증하므로 frontend/backend 단위 분리는 병렬성을 높이기보다 계약 drift를 만든다.

대신 private repository 하나를 새로 둔다.

```text
store-os/                 # 기존 제품 monorepo, 그대로 유지
store-os-agent-ops/       # 내부 자동화 정책·controller·skills·eval·runbook
```

`store-os-agent-ops`에는 고객 데이터나 제품 secret을 넣지 않는다. 다음만 저장한다.

```text
opsctl/
  cli.py
  controller.py
  state.py
  missions.py
  tasks.py
  leases.py
  locks.py
  dispatcher.py
  policy.py
  approvals.py
  evidence.py
  incidents.py
  adapters/
    hermes.py
    prime_agent.py
    codex.py
    claude.py
    github.py
policies/
profiles/
skills/
evals/
runbooks/
schemas/
```

### 5.2 Agent 병렬 개발 방식

```mermaid
flowchart LR
    B[승인된 base_sha] --> CL[자동화 전용 clean clone]
    CL --> WT1[worktree task-A]
    CL --> WT2[worktree task-B]
    CL --> WT3[worktree task-C reviewer]
    WT1 --> C1[격리 container A]
    WT2 --> C2[격리 container B]
    WT3 --> C3[읽기 전용 container C]
    C1 --> EV[Evidence packet]
    C2 --> EV
    EV --> PUSH[Controller 검사 후 push]
    PUSH --> PR[Draft PR]
```

- Agent는 사람이 사용하는 checkout이 아니라 자동화 전용 clean clone에서 출발한다.
- task마다 명시적 `base_sha`를 고정하고 별도 worktree와 container를 만든다.
- repository를 나누지 않고 **vertical capability slice**를 작업 단위로 한다.
- `backend agent`, `frontend agent`처럼 수평 계층으로 나누면 하나의 기능이 여러 PR과 승인에 걸쳐 깨진 상태로 남기 쉽다.

### 5.3 작업 manifest

```yaml
task_id: DEV-2026-W36-014
mission_version: 2026-W36-v1
base_sha: 0123456789abcdef
objective: "MON-03 지원금 dossier 오류 재현 및 회귀 테스트 추가"
agent_role: implementer
allowed_paths:
  - src/infrastructure/agents/**
  - test/integration/agents/**
read_only_paths:
  - AGENTS.md
  - TESTING.md
  - docs/plans/**
forbidden_paths:
  - .github/workflows/backend-deploy.yml
  - deploy/gcp/**
resource_locks:
  - contract:agent-runtime
test_commands:
  - uv run pytest test/integration/agents -q
risk: medium
max_wall_minutes: 120
max_turns: 40
max_attempts: 2
subscription_lane: chatgpt-pro-20x
on_quota_exhausted: pause_until_reset
```

### 5.4 독점 잠금 대상

다음 변경은 같은 시간에 하나의 task만 소유한다.

- domain port와 공용 schema
- DB migration, RLS, auth
- composition root와 capability registry
- OpenAPI 생성물
- root lockfile과 package manager 설정
- `PLAN_00`/`PLAN_25` 상태 포인터
- 전체 pytest, Next build, Playwright dev server
- staging/production deploy

서로 다른 capability의 구현·테스트·문서는 병렬화할 수 있다. 공유 계약 변경이 필요해지면 구현 task를 일시 중지하고 계약 task를 선행한다.

---

## 6. Agent 역할 구성

| 역할 | 기본 제품 | 책임 | 쓰기 권한 |
|---|---|---|---|
| Founder concierge | Claude Code Channels 또는 Hermes | 명령 구조화, preview, 상태·구독 한도·승인 알림 | control API 호출만 |
| Planner | Codex 또는 Claude Code | 목표를 dependency-aware task로 분해 | Issue draft만 |
| Implementer A | Codex, 필요 시 Prime Agent wrapper | ChatGPT Pro 20x OAuth로 코드 구현·테스트·로컬 커밋 | 자신의 worktree |
| Implementer B | 공식 Claude Code | Claude Max 20x login으로 독립 capability 구현 또는 디버깅 | 자신의 worktree |
| Reviewer | Claude/Codex 교차 모델 | diff·계약·보안·테스트 evidence 검토 | 읽기 전용, review report |
| Test worker | deterministic scripts | pytest, typecheck, build, Playwright | artifact 디렉터리만 |
| Incident triage | 구독 lane의 경량 모델 + 규칙 엔진 | 로그 정규화, 중복 제거, 재현 후보 작성 | incident/evidence만 |
| Release manager | `opsctl` + GitHub Actions | SHA·승인·CI·환경 정책 확인 | GitHub App 제한 권한 |

같은 모델이 구현과 최종 검토를 독점하지 않도록 기본적으로 Codex 구현은 Claude가, Claude 구현은 Codex가 검토한다. 위험도가 높은 변경은 모델 검토와 별개로 사람이 승인한다.

### 6.1 Subscription-only 실행 경계

- **OpenAI lane**: ChatGPT Pro 20x의 Codex login/OAuth를 사용한다. Prime Agent를 쓸 경우 `/login`의 ChatGPT Plus/Pro provider만 허용하고 `OPENAI_API_KEY`는 주입하지 않는다.
- **Anthropic lane**: 반드시 Anthropic 공식 Claude Code의 Pro/Max login을 사용한다. `ANTHROPIC_API_KEY`와 usage credit은 사용하지 않는다.
- **Prime + Claude 금지**: Prime Agent 문서상 Claude Pro/Max를 제3자 harness에서 사용하는 경로는 plan limit이 아니라 별도 extra usage로 종량 과금될 수 있다. 따라서 이 조합은 정책에서 차단한다.
- **한도 도달 시**: 다른 계정의 credential을 돌려 쓰거나 자동으로 credit을 구매하지 않는다. 해당 lane을 `QUOTA_PAUSED`로 바꾸고 reset 시각 뒤 재개한다.
- **계정 공유 금지**: ChatGPT Pro와 Claude Max는 지정된 실제 운영자 계정에 귀속한다. 여러 Founder는 Telegram 명령 권한을 공유할 수 있지만 모델 로그인 credential은 공유하지 않는다.
- **병렬성 의미**: 구독 2개로 Codex lane 1개와 Claude lane 1개를 동시에 운용한다. reviewer는 별도 과금 계정이 아니라 두 lane이 구현을 마친 뒤 교차 검토한다.

---

## 7. Task와 Run 상태 모델

```mermaid
stateDiagram-v2
    [*] --> PROPOSED
    PROPOSED --> READY: mission 활성 + dependency 충족
    READY --> LEASED: worker 임대
    LEASED --> RUNNING
    RUNNING --> VERIFYING
    VERIFYING --> PR_DRAFT: local gate 통과
    PR_DRAFT --> REVIEW_READY: CI + reviewer 통과
    REVIEW_READY --> MERGED: 사람/CODEOWNER 승인
    MERGED --> STAGING
    STAGING --> PROD_APPROVAL
    PROD_APPROVAL --> DEPLOYED
    DEPLOYED --> OBSERVING
    OBSERVING --> DONE

    RUNNING --> RETRYABLE: 재현 가능한 일시 오류
    RETRYABLE --> READY: attempt 한도 내
    RUNNING --> QUOTA_PAUSED: 구독 사용 한도 도달
    QUOTA_PAUSED --> READY: usage window reset
    RUNNING --> BLOCKED: 외부 입력 필요
    VERIFYING --> QUARANTINED: scope/secret/dirty 위반
    READY --> CONFLICTED: mission/lock 충돌
    PR_DRAFT --> SUPERSEDED: base 또는 목표 변경
```

### 7.1 정확히 한 번 처리

- 모든 inbound 메시지는 `(platform, message_id)`로 dedupe한다.
- task lease는 owner와 TTL을 가지며 heartbeat가 끊기면 회수한다.
- 상태 전이는 `expected_version`을 가진 compare-and-set으로만 수행한다.
- push·PR·배포 요청은 `task_id + commit_sha + action`으로 멱등 키를 만든다.
- terminal task는 같은 명령으로 다시 실행되지 않는다. 재작업은 새 task version으로 만든다.

### 7.2 Evidence packet

Agent가 성공을 주장하려면 최소 다음을 제출한다.

```json
{
  "task_id": "DEV-2026-W36-014",
  "base_sha": "...",
  "result_sha": "...",
  "changed_paths": ["..."],
  "tests": [{"command": "...", "exit_code": 0, "artifact_ref": "..."}],
  "lint_typecheck": [],
  "secret_scan": {"passed": true},
  "contract_refs_opened": ["..."],
  "known_limits": ["..."],
  "subscription_routes": ["chatgpt-pro-20x:codex", "claude-max-20x:claude-code"],
  "usage_window": {"codex": "available", "claude": "available"},
  "quota_paused": false,
  "started_at": "...",
  "ended_at": "..."
}
```

자연어로 “완료”라고 말하는 것은 완료 증거가 아니다. `opsctl`이 packet의 SHA·경로·테스트 artifact를 검증한 뒤에만 Draft PR을 만든다.

---

## 8. 자동 오류 탐지와 디버깅 체계

```mermaid
flowchart LR
    S1[GitHub Actions 실패]
    S2[Cloud Run / Scheduler 오류]
    S3[Langfuse redacted trace]
    S4[Playwright·readiness 회귀]
    S5[구독 한도·지연·무진전 경보]

    S1 --> N[Normalize + Redact]
    S2 --> N
    S3 --> N
    S4 --> N
    S5 --> N
    N --> DD[Fingerprint + Dedupe]
    DD --> I[Incident 생성]
    I --> T[Read-only triage]
    T --> R[격리 환경 재현]
    R -->|재현 성공| F[회귀 테스트 먼저]
    R -->|재현 실패| B[BLOCKED + 필요한 증거 요청]
    F --> X[Debug worker 수정]
    X --> V[독립 CI + reviewer]
    V --> P[Draft PR]
    P --> H[사람 승인·배포]
```

### 8.1 탐지 규칙

- build/typecheck/unit test 실패는 결정론적 신호이므로 즉시 재현 lane으로 보낸다.
- 운영 오류는 배포 SHA, tenant-safe fingerprint, 최근 baseline과 함께 본다. 단일 로그 한 줄만으로 자동 수정하지 않는다.
- 같은 fingerprint는 하나의 incident로 합치고 occurrence만 누적한다.
- 새 배포 직후 오류율·지연이 baseline을 넘으면 canary 중지 또는 rollback 제안을 만든다.
- 동일 tool/error 반복, 진전 없는 turn, 구독 한도 도달은 worker를 중지하고 `NO_PROGRESS`, `STALLED`, `QUOTA_PAUSED`로 분류한다.

### 8.2 자동 수정의 한계

- 자동 디버깅의 최고 권한은 **재현 테스트 + 수정 Draft PR 생성**이다.
- DB/RLS/auth/secret/가격/CRM 대량 발송 관련 수정은 자동 merge하지 않는다.
- 운영 rollback은 허용된 기술 책임자가 수행하며, Agent는 근거와 명령 preview만 만든다.
- prompt·skill·model 변경은 incident를 없앴다는 이유만으로 승격하지 않는다. holdout eval과 회귀 gate가 필요하다.

---

## 9. Mac mini 운영 설계

### 9.1 권장 자원 배분

| 자원 | 정상 운영 | 비고 |
|---|---:|---|
| macOS·Founder gateway·`opsctl`·watchdog | CPU 3~4 core, RAM 8~10GB | 항상 예약 |
| Implementer 1 | CPU 4 core, RAM 8GB | container/worktree |
| Implementer 2 | CPU 4 core, RAM 8GB | container/worktree |
| Reviewer/triage | CPU 2 core, RAM 6GB | 기본 읽기 전용 |
| Heavy test slot | CPU 최대 10 core, RAM 12~16GB | reviewer 또는 worker 하나를 잠시 정지하고 실행 |
| 여유 | RAM 약 10GB 이상 | page pressure와 cache 여유 |

48GB에서 세 개의 무거운 구현 Agent와 전체 테스트를 동시에 돌리는 것은 throughput보다 swap·불안정성을 키운다. 초기 steady-state는 구현 2개와 reviewer 1개가 적절하다.

### 9.2 디스크 정책

- automation clone과 task worktree는 사람이 쓰는 checkout과 완전히 분리한다.
- pnpm store와 uv cache는 공유하되 task container에서는 읽기/캐시 용도로만 노출한다.
- terminal run의 worktree는 PR 생성 뒤 72시간, 실패 trace artifact는 14일, 보안 incident artifact는 정책 기간만 보존한다.
- 여유 공간 250GB에서 경고, 150GB에서 새 task dispatch를 중지한다.
- build와 Playwright를 반복해 생성되는 `.next`, trace, video, container layer를 일일 정리한다.

### 9.3 서비스 관리

macOS `launchd`로 다음 서비스를 독립 실행한다.

- `agentops.founder-gateway`
- `agentops.controller`
- `agentops.dispatcher`
- `agentops.watchdog`
- `agentops.cleanup-daily`
- `agentops.digest-daily`

재부팅 시 `opsctl reconcile`이 GitHub의 활성 task와 로컬 lease를 비교한다. 실행 프로세스가 없는 lease는 만료시키고, local commit이 남은 worktree는 quarantine한 뒤 사람이 복구 여부를 결정한다.

### 9.4 Mac mini가 맡지 않는 것

- production deployment credential 장기 보관
- 고객 production database
- 유일한 Git remote 또는 evidence store
- production ingress
- main branch merge authority
- 유일한 CI gate

---

## 10. 보안 설계

### 10.1 실행 격리

- `agentops` 전용 macOS 사용자와 rootless Colima/Linux VM을 사용한다.
- Prime Agent 공식 안내처럼 worker/kernel은 보안 sandbox가 아니므로 외부 container/VM 경계를 별도로 둔다.
- task에는 해당 worktree만 mount하고 host home, Keychain, 다른 worktree, Docker socket은 mount하지 않는다.
- outbound network는 package registry, GitHub, OpenAI/Anthropic의 공식 구독 endpoint 등 명시 allowlist만 연다.
- 실행 이미지 digest와 Agent 버전을 pin하고 canary 검증 뒤 갱신한다.

### 10.2 credential

- Agent container에는 GitHub write token과 production credential을 주지 않는다.
- controller가 GitHub App private key를 macOS Keychain 또는 Secret Manager에서 읽고 짧은 수명 installation token을 발급한다.
- 배포 credential은 기존 GitHub Actions + GCP WIF 경계에만 둔다.
- LLM provider API key 환경변수(`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`)는 worker와 controller에서 금지한다. 구독 OAuth/login credential은 지정된 provider lane의 격리된 사용자 profile에서만 읽는다.
- ChatGPT 추가 credit과 Claude usage credit/extra usage는 자동 구매를 끄고, 결제 수단 알림을 활성화한다.
- Founder 메시지에 붙은 secret, 고객 원문, 로그 원문은 model 전송 전에 차단·redact한다.

### 10.3 데이터와 개인 구독 플랜의 위험

- ChatGPT Pro 20x와 Claude Max 20x는 **최고 사용량의 공개 정액 개인 플랜**이지, 최고 수준의 조직 거버넌스 플랜이 아니다.
- 두 계정 모두 모델 개선을 위한 데이터 사용을 비활성화한 뒤 private repository를 연결한다. Claude의 공식 정책상 Pro/Max는 이 설정이 켜져 있으면 Claude Code 데이터가 모델 개선에 사용될 수 있고, 끄면 일반 보존 기간은 30일이다.
- Claude Code에는 `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`, `DISABLE_FEEDBACK_COMMAND=1`을 적용하고 `/feedback`, `/bug`, `/share`로 session transcript를 보내지 않는다.
- 고객 production 원문, secret, 결제·노무 개인정보는 개인 구독 모델에 전송하지 않는다. redacted fixture와 synthetic data만 사용한다.
- 회사 보안 정책이 no-training-by-default, 중앙 사용자 관리, audit log, retention/residency를 요구하면 개인 Pro/Max 연결을 중단하고 ChatGPT Business/Enterprise 및 Claude Team/Enterprise를 별도 검토한다. 이는 사용량 tier와 별개의 거버넌스 결정이다.

### 10.4 중지와 복구

- `/stop all`, `/stop task`, `/stop deploy`, `/stop provider`를 제공한다.
- 모든 run은 wall clock, turn, context reset, 반복 tool call, 무진전 한도를 가진다. 구독 UI가 제공하는 사용량 window는 관측하되 임의의 token/USD 값을 만들어내지 않는다.
- kill 뒤 child process, container, port, lease가 남지 않았는지 watchdog이 확인한다.
- Mac mini가 손실되어도 GitHub Issue/PR/Evidence로 mission 상태를 복원할 수 있어야 한다.
- production 배포는 Mac mini 부재 상태에서도 사람이 GitHub에서 수행할 수 있어야 한다.

---

## 11. 관측, 평가, 자가개선

Store OS가 채택한 self-host Langfuse를 단일 trace/eval sink로 유지하고 `agent-ops` 전용 project를 분리한다. hosted LangSmith 같은 두 번째 sink를 추가하지 않는다. 운영 Langfuse 인스턴스는 아직 PLAN_34의 배포 범위이므로, 준비 전에는 redacted local evidence만 보관하고 외부 sink가 준비된 것처럼 간주하지 않는다.

### 11.1 수집 지표

- task lead time, queue time, first-pass success
- Agent별 retry·timeout·quarantine·quota pause 비율
- PR당 변경량, review finding, 회귀 escape
- 구독 lane·task·mission별 session 수, 사용 window, quota 차단 시간
- CI 분, flaky failure, cache hit
- incident MTTD, MTTR, 자동 재현 성공률
- 사람 승인 대기 시간과 Founder conflict 수

### 11.2 개선 승격 흐름

```text
redacted trace
  -> 개선 후보 제안
  -> 별도 branch의 prompt/skill/model policy 변경
  -> 고정 holdout + 실제 과거 task replay
  -> 구독 사용량·정확도·안전 회귀 비교
  -> 사람 승인
  -> canary worker 1개
  -> 전체 worker 승격 또는 rollback
```

- Agent가 자신의 base system prompt를 직접 다시 쓰지 못하게 한다.
- 새 skill은 executable code이므로 일반 PR과 동일한 보안 review를 받는다.
- eval dataset은 trace를 자동 복사해 만들지 않는다. redaction, 사람 선별, assertion gate를 통과한 항목만 편입한다.
- Agent/모델 버전 업데이트는 floating latest가 아니라 version pin + canary로 수행한다.

---

## 12. 비용 산정

### 12.1 산정 가정

- Founder 4명은 Telegram command channel을 사용하고, coding subscription은 지정된 운영자만 보유
- Mac mini 구입비는 이미 지출됐으므로 **추가 CAPEX $0**
- 공개 가격이 있는 개인 정액제 중 최고 사용량 tier를 선택
- ChatGPT Pro 20x 1개와 Claude Max 20x 1개로 2개 병렬 lane 구성
- GitHub Team private repository, Linux hosted runner 사용
- 1달 CI 사용량 6,000 Linux runner 분: Team 포함 3,000분 + 초과 3,000분
- OpenAI·Anthropic API key, pay-as-you-go, 추가 usage credit을 사용하지 않음
- 구독 한도에 도달하면 해당 lane은 reset까지 일시 중지
- 계획 환율 **$1 = ₩1,400**. 실제 카드 환율·부가세·해외결제 수수료는 별도
- 기존 Store OS GCP/Supabase/Cloud Run 비용과 인건비는 제외

### 12.2 공식 단가 스냅샷

| 항목 | 2026-08-28 기준 단가 | 설계 반영 |
|---|---:|---|
| Git | $0 | open-source CLI. 원격 협업 비용은 GitHub에서 발생 |
| GitHub Team | $4/user/month | 4명 = $16/month. repository rules·multiple reviewers 사용 ([공식 가격](https://github.com/pricing)) |
| GitHub Actions | Team에 3,000분/month 포함, 초과 Linux 2-core $0.006/min | 6,000분이면 초과 $18 ([공식 billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)) |
| **ChatGPT Pro 20x** | **$200/month** | Codex 포함. 공개 고정 가격 개인 plan 중 최고 사용량 tier 1개 ([OpenAI Docs](https://learn.chatgpt.com/docs/pricing)) |
| **Claude Max 20x** | **$200/month** | Claude Code 포함. Max 20x tier 1개 ([공식 가격](https://claude.com/pricing), [Max 안내](https://support.claude.com/en/articles/11049741-choosing-a-claude-plan)) |
| OpenAI·Anthropic LLM API | **$0** | API key를 만들거나 worker에 주입하지 않음 |
| Hermes Agent | software $0, MIT | Founder command plane. 모델·tool 비용은 별도 ([공식 repository](https://github.com/NousResearch/hermes-agent)) |
| Prime Agent | software $0, MIT | ChatGPT Pro OAuth의 Codex lane에서만 선택 사용. Claude extra usage 경로는 차단 ([provider 문서](https://github.com/PrimeIntellect-ai/prime-agent/blob/main/packages/coding-agent/docs/providers.md)) |
| Tailscale Standard | $8/user/month | 4명 = $32/month. 상업용 admin path ([공식 가격](https://tailscale.com/pricing)) |
| Colima | software $0, MIT | Mac의 rootless Linux/container 경계 ([공식 repository](https://github.com/abiosoft/colima)) |
| Langfuse OSS self-host | software $0, core feature 무제한 | PLAN_34에서 배포할 self-host에 별도 project. 표의 infra 금액은 계획 예비비 ([공식 self-host 가격](https://langfuse.com/pricing-self-host)) |
| GCP Secret Manager | 6 active versions 무료, 이후 $0.06/version/month; 10,000 access 무료 | GitHub App·Telegram credential용 월 $1~$5 예산. LLM key는 저장하지 않음 ([공식 가격](https://cloud.google.com/secret-manager/pricing)) |
| Telegram Bot API | 별도 subscription $0 가정 | Founder 휴대폰 채널. SMS/WhatsApp 유료 채널은 별도 |
| GitHub Copilot Business 선택 | $19/user/month | Codex+Claude가 있으므로 초기안에서 제외 ([공식 plan](https://docs.github.com/en/copilot/get-started/plans)) |

### 12.3 권장 월 고정비 계산

```text
ChatGPT Pro 20x                   $200
Claude Max 20x                   $200
GitHub Team                        $16
Tailscale Standard                 $32
GitHub Actions 예상 초과분          $18
Secret Manager                      $2
Langfuse 추가 infra/backup 계획값   $20
Mac mini 전기료 계획값              $10
---------------------------------------
월 합계                            $498
```

- `$498 × ₩1,400 = ₩697,200/month`
- 환율·부가세·해외결제 예비비 10% 포함: **₩766,920/month**
- 실제 운영 승인 한도는 반올림해 **월 ₩800,000**으로 둔다.
- 이 중 LLM API 또는 추가 usage credit 예산은 **₩0**이다.

### 12.4 구독 수량별 월 운영비

Founder가 휴대폰 명령을 내리는 데 ChatGPT/Claude 계정은 필요하지 않다. 추가 구독은 실제 coding operator가 늘어날 때만 산다.

| 구성 | LLM 구독 | 기타 고정·계획비 | 월 합계 | 예비비 10% 포함 |
|---|---:|---:|---:|---:|
| **권장: dual lane** | Pro 20x 1 + Max 20x 1 = $400 | $98 | **$498 / ₩697,200** | **₩766,920** |
| 운영자 2명, 각 dual lane | Pro 20x 2 + Max 20x 2 = $800 | $98 | **$898 / ₩1,257,200** | **₩1,382,920** |
| Founder 4명 모두 직접 AI 사용 | Pro 20x 4 + Max 20x 4 = $1,600 | $98 | **$1,698 / ₩2,377,200** | **₩2,614,920** |

**권고:** 처음에는 ChatGPT Pro 20x 1개와 Claude Max 20x 1개만 둔다. 이 두 구독만으로 Codex와 Claude의 2개 독립 lane을 병렬 실행하고 서로 교차 검토할 수 있다. Founder 전원에게 모델 계정을 사지 않는다.

### 12.5 구독 한도와 처리량

정액제는 task당 가격이 없지만 무제한 capacity를 보장하지 않는다. OpenAI는 local message와 cloud task가 5시간 window를 공유하고 추가 weekly limit이 적용될 수 있다고 명시한다. Claude도 웹·모바일·Claude Code가 같은 rolling 5시간/weekly pool을 공유한다.

따라서 token 비용 대신 다음을 측정한다.

- provider별 5시간 window 잔량과 reset 시각
- quota 때문에 멈춘 시간과 queue 길이
- task당 session/turn/context reset 수
- Codex lane과 Claude lane의 first-pass success와 review throughput

4주 평균으로 업무 시간의 10% 이상이 quota 대기라면 두 번째 **실명 운영자**의 Pro 20x/Max 20x 쌍을 추가하거나 Enterprise 견적을 받는다. 공용·가상 계정을 여러 개 만들어 rate limit을 우회하지 않는다.

### 12.6 1회성 권장 예산

Mac mini는 이미 있으므로 구매비는 0이다. 다음은 장애 복구를 위한 대략적 계획 예산이며 특정 제품 견적은 아니다.

| 항목 | 계획 범위 | 필요성 |
|---|---:|---|
| UPS | ₩150,000~₩300,000 | 순간 정전·안전 종료 |
| 외장 SSD 2TB | ₩150,000~₩250,000 | encrypted backup·artifact 여유 |
| FIDO2 hardware key 2개 | ₩120,000~₩200,000 | GitHub/provider 관리자 2차 인증 |
| **합계** | **₩420,000~₩750,000** | 첫 구축 시 1회 |

### 12.7 포함하지 않은 가장 큰 비용

- 구축 인력: M0~M5 기준 약 **25~40 engineer-days × 회사 내부 일 단가**
- 기존 Store OS GCP, Supabase, Cloud Run, Scheduler, 운영 Langfuse 인프라
- ChatGPT Enterprise·Claude Enterprise처럼 영업 견적이 필요한 plan
- LLM 기능이 필요한 Hermes용 별도 정액 구독. 기본안은 Claude Code Channels와 결정론 명령을 사용
- 유료 Slack, WhatsApp/SMS, PagerDuty, Sentry 등 선택 서비스
- 법무·개인정보·노무 전문가 검수
- 장애 시 사람이 수행하는 review와 incident command 시간

---

## 13. 구독 한도와 비용 통제 규칙

- 월 LLM 고정비는 ChatGPT Pro 20x $200 + Claude Max 20x $200이며 자동 추가 결제를 허용하지 않는다.
- `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, Claude extra usage, ChatGPT/Claude 추가 credit을 preflight에서 탐지하면 해당 worker를 시작하지 않는다.
- 5시간/주간 구독 잔량 60%·80%·95% 사용 시 Founder digest를 보내고, 95%에서는 신규 저우선순위 task를 queue에 보류한다.
- planner, 분류, dedupe, status digest는 구독에 포함된 경량 모델 또는 결정론 코드로 처리한다.
- 동일 prompt prefix와 repository summary는 context 재사용이 가능한 형식으로 고정한다.
- 전체 repository를 매 turn 다시 읽지 않고 task manifest와 code graph, 변경 인접 파일을 우선한다.
- 반복 실패는 모델을 계속 호출하지 않고 2회 뒤 `BLOCKED` 또는 `QUARANTINED`로 전환한다.
- quota에 도달하면 `QUOTA_PAUSED`로 전환하고 reset 뒤 이어간다. 다른 계정이나 API key로 자동 failover하지 않는다.
- GitHub Actions는 Linux runner를 기본으로 하고 macOS hosted runner는 실제 macOS 검증에만 제한한다.
- 긴 E2E는 PR마다 무조건 전부 돌리기보다 영향 기반 narrow gate + merge 전 full gate로 구성하되, 현재 Store OS 정본이 요구하는 gate는 생략하지 않는다.

---

## 14. 구현 단계

### M0 — 안전한 기반, 2~3일

- `store-os-agent-ops` private repository 생성
- dedicated `agentops` macOS user, Colima, automation clean clone
- GitHub App 최소 권한과 secret 저장
- `opsctl` schema: Principal, Mission, Task, Run, Lease, Lock, Evidence, Approval, Incident
- launchd, kill switch, disk/subscription-quota guard
- 완료 기준: Agent가 기존 사람 checkout과 운영 secret을 볼 수 없음

### M1 — Founder Council 읽기 전용, 3~5일

- Claude Code Channels 기반 Telegram gateway, Founder별 pairing/allowlist; Hermes는 subscription-only 검증 뒤 선택
- `/status`, `/usage`, `/cost fixed`, `/incident`, daily digest
- command audit와 dedupe
- 완료 기준: Founder 4명의 신원이 분리되고 공유 계정이 없음

### M2 — 목표에서 Draft PR까지 단일 worker, 5~7일

- mission version·정족수
- GitHub Issue/Project adapter
- task manifest, worktree/container, Evidence packet
- controller push + Draft PR
- 완료 기준: 한 개 목표가 사람 개입 없이 Draft PR과 CI evidence까지 도달

### M3 — 병렬 worker와 reviewer, 5~8일

- implementer 2개, reviewer 1개
- path/contract/resource lock
- base drift·merge conflict·stale lease 처리
- 완료 기준: 독립 task 2개는 병렬, 공용 contract task는 자동 직렬화

### M4 — 승인·staging·production, 5~7일

- GitHub Environment 정족수
- approval payload digest, expiry, exactly-once
- rollback runbook과 post-deploy observation
- 완료 기준: Agent 또는 모바일 메시지만으로 production 배포 불가

### M5 — 자동 디버깅, 5~8일

- CI/Cloud/Langfuse/E2E incident ingestion
- fingerprint·dedupe·baseline
- 자동 재현, regression-first debug Draft PR
- 완료 기준: 알려진 회귀 fixture가 incident→재현 test→Draft PR로 관통

### M6 — 평가·구독 사용량·자가개선, 지속

- task별 subscription lane/quota dashboard
- prompt/skill/lane holdout eval
- canary promotion·rollback
- 월별 ROI와 병목 재조정

전체 첫 구축은 한 명이 전담하면 약 5~7주, 기존 제품 개발과 병행하면 7~10주를 예상한다. M2가 끝나면 실제 개발 가치를 내기 시작하므로 M6까지 완성한 뒤 사용하려고 기다리지 않는다.

---

## 15. 운영 주기

| 주기 | 자동 작업 | 사람 입력 |
|---|---|---|
| 연속 | dispatch, heartbeat, lease 회수, incident dedupe, subscription quota guard | 필요 없음 |
| 매일 오전 | Founder digest: 진행·구독 잔량·차단·승인 대기 | 승인 또는 우선순위 조정 |
| 매일 야간 | dependency/security 후보, flaky 분석, artifact cleanup | 고위험 PR만 review |
| 매주 시작 | 전주 evidence와 backlog로 mission 초안 | Founder가 주차 목표 전달·정족수 승인 |
| 매주 종료 | throughput, first-pass, quota pause, incident, skill 후보 보고 | 다음 주 task cap·범위 결정 |
| 매월 | Agent/model/version canary 검토, 구독 좌석 최적화 | 고정비 한도 재승인 |

---

## 16. 완료 인수 기준

- [ ] 여러 Founder의 모바일 신원이 각각 내부 principal로 기록된다.
- [ ] mission 활성화·구독 좌석 추가·production 배포에 정해진 정족수가 강제된다.
- [ ] 상충 명령은 `CONFLICTED`가 되고 마지막 메시지가 임의로 이기지 않는다.
- [ ] 독립 task 2개가 같은 product repo에서 별도 worktree로 병렬 실행된다.
- [ ] 공용 contract/DB migration/full E2E 충돌은 lock으로 직렬화된다.
- [ ] Agent가 사람의 dirty workspace를 수정하지 않는다.
- [ ] Agent container에는 GitHub write token과 production credential이 없다.
- [ ] 모든 Draft PR은 base/result SHA, 테스트, subscription lane, 변경 경로를 가진 Evidence packet을 포함한다.
- [ ] CI 실패 시 merge와 배포가 차단된다.
- [ ] production은 서로 다른 Engineering·Infra 승인 없이는 배포되지 않는다.
- [ ] 중복 모바일 메시지와 재시도는 side effect를 한 번만 만든다.
- [ ] Mac mini 재부팅 뒤 활성 task가 reconcile되고 stale lease가 회수된다.
- [ ] quota, timeout, no-progress, repeated-tool 한도가 실제 worker를 중지 또는 일시 정지한다.
- [ ] worker 환경에 OpenAI·Anthropic LLM API key가 없고 추가 usage credit이 비활성화돼 있다.
- [ ] Prime Agent의 Claude subscription route가 정책과 테스트로 차단된다.
- [ ] 알려진 장애 fixture가 incident→재현 test→수정 Draft PR로 관통한다.
- [ ] skill/prompt/model 변경은 eval과 사람 승인 없이 active worker에 반영되지 않는다.

---

## 17. 주요 결정 기록

| ID | 결정 | 이유 |
|---|---|---|
| ADR-IA-001 | 제품 monorepo 유지, agent-ops repo만 분리 | 계약과 E2E의 교차 결합을 보존 |
| ADR-IA-002 | Channels/Hermes는 command plane, Codex·Claude Code는 worker | 모바일 UX와 코드 실행 권한 분리 |
| ADR-IA-003 | 내부 자동화에 별도 LangGraph 미도입 | 상위 harness와 상태 머신 중복 방지 |
| ADR-IA-004 | GitHub가 mission/task/PR/evidence 정본 | Mac 손실 시 복구 가능 |
| ADR-IA-005 | Agent별 worktree + 외부 sandbox | 병렬성, 격리, 변경 추적 |
| ADR-IA-006 | Agent에게 GitHub write/prod credential 미지급 | prompt injection과 supply-chain 피해 제한 |
| ADR-IA-007 | Founder Council 정족수와 conflict state | 여러 Founder의 권한 충돌을 명시적으로 처리 |
| ADR-IA-008 | LLM API 종량제 금지, Pro 20x + Max 20x 고정 구독 | 월 비용을 고정하고 사용자의 구독제 운영 결정을 반영 |
| ADR-IA-009 | self-host Langfuse 단일 sink | 관측 목적지와 개인정보 노출면을 늘리지 않음 |
| ADR-IA-010 | 첫 병렬도 2 implementer + 1 reviewer | 48GB 장비에서 테스트 여유와 안정성 확보 |

---

## 18. 참고 자료

### Local Store OS contracts

- [AGENTS.md](../../AGENTS.md)
- [HARNESS_PROTOCOL.md](../HARNESS_PROTOCOL.md)
- [TESTING.md](../../TESTING.md)
- [PLAN_11 eval/promotion](../plans/PLAN_11_eval_promotion.md)
- [PLAN_25 Phase 1 WBS](../plans/PLAN_25_phase1_wbs.md)
- [PLAN_27 runtime orchestration contract](../plans/PLAN_27_agent_runtime_orchestration_contract.md)
- [GCP 배포 handoff](HANDOFF_20260819_GCP배포.md)

### Official project and pricing sources

- [Hermes Agent repository](https://github.com/NousResearch/hermes-agent)
- [Hermes security guide](https://hermes-agent.nousresearch.com/docs/user-guide/security/)
- [Prime Agent repository](https://github.com/PrimeIntellect-ai/prime-agent)
- [Prime Agent subscription provider behavior](https://github.com/PrimeIntellect-ai/prime-agent/blob/main/packages/coding-agent/docs/providers.md)
- [OpenAI Codex pricing](https://developers.openai.com/codex/pricing)
- [Claude plans](https://claude.com/pricing)
- [Claude Max plan](https://support.claude.com/en/articles/11049741-choosing-a-claude-plan)
- [Claude Code subscription authentication](https://code.claude.com/docs/en/authentication)
- [Claude Code feature availability](https://code.claude.com/docs/en/feature-availability)
- [Claude Code Channels](https://code.claude.com/docs/en/channels)
- [Claude Code data usage](https://code.claude.com/docs/en/data-usage)
- [GitHub plans](https://github.com/pricing)
- [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)
- [Tailscale pricing](https://tailscale.com/pricing)
- [Langfuse self-host pricing](https://langfuse.com/pricing-self-host)
- [Google Secret Manager pricing](https://cloud.google.com/secret-manager/pricing)
