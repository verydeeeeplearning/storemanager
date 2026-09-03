```json
{
  "id": "HB-89-deploy-cli",
  "title": "Deploy CLI와 LangGraph 배포: CI/CD",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-10",
  "chapter": "CH-89",
  "topic_tags": [
    "deployment_fleet"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/introducing-deploy-cli/article.md",
      "url": "https://www.langchain.com/blog/introducing-deploy-cli",
      "title": "introducing-deploy-cli",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Deploy CLI와 LangGraph 배포: CI/CD

LangGraph 에이전트를 로컬에서 실행하는 것과 프로덕션에서 안정적으로 굴리는 것 사이에는 깊은 골이 있다. 그 골을 메우는 일은 보통 Docker 이미지 빌드, 영속화(persistence)용 Postgres 프로비저닝, 스트리밍용 Redis 셋업 같은 인프라 작업으로 채워진다. `deploy cli`는 이 일련의 작업을 한 줄 명령으로 압축해, 에이전트 배포를 CI/CD 파이프라인의 한 단계로 만드는 것을 목표로 한다 [src: introducing-deploy-cli]. 이 챕터는 그 CLI를 "메커니즘"이 아니라 "운영 표면(operational surface)"으로 본다 — 즉 어떤 명령이 무엇을 프로비저닝하고, 그것을 어떻게 GitHub Actions/GitLab CI 같은 파이프라인에 끼워 넣는지에 집중한다. durable execution/checkpoint의 정본은 CH-11, 스트리밍 채널의 정본은 CH-12이며, 여기서는 그것들이 "배포 시점에 자동으로 프로비저닝되는 의존성"이라는 사실만 다룬다.

## 핵심 개념 (Mental Model)

`deploy cli`의 핵심 멘탈 모델은 **"로컬 프로젝트 → 단일 명령 → 관리형 배포(managed deployment)"** 라는 직선이다. `langgraph deploy`는 로컬 LangGraph 프로젝트로부터 Docker 이미지를 빌드하고, 그 이미지를 LangSmith Deployment 위에서 돌리는 데 필요한 인프라를 프로비저닝한다 [src: introducing-deploy-cli]. 여기서 "인프라"에는 영속화를 위한 Postgres와 스트리밍 메시지를 위한 Redis 같은 지원 서비스가 포함되며, 개발자는 이 인프라를 수동으로 셋업하지 않아도 된다는 것이 이 도구의 핵심 약속이다 [src: introducing-deploy-cli].

두 번째 멘탈 모델은 **"CLI는 CI/CD의 1급 시민"** 이라는 점이다. `langgraph deploy`가 한 단계(single step)로 배포를 끝낸다는 설계는 이 명령을 GitHub Actions, GitLab CI, Bitbucket Pipelines 같은 기존 CI/CD 워크플로에 그대로 끼워 넣을 수 있게 한다 [src: introducing-deploy-cli]. 즉 "사람이 대시보드에서 클릭"하는 배포가 아니라 "파이프라인 스텝이 명령을 실행"하는 배포가 1차 사용 패턴이다.

세 번째 멘탈 모델은 **"deploy는 단일 명령이 아니라 명령 패밀리(command family)"** 라는 것이다. `langgraph deploy`(배포)를 중심으로, 워크스페이스의 배포 목록을 보는 `langgraph deploy list`, 로그를 보는 `langgraph deploy logs`, 배포를 제거하는 `langgraph deploy delete`가 함께 제공되어 생성–조회–진단–삭제의 라이프사이클을 CLI로 닫는다 [src: introducing-deploy-cli]. 이 패밀리는 모두 `langgraph-cli` 패키지 안의 명령 세트로 묶여 있다 [src: introducing-deploy-cli].

마지막으로, 이 CLI는 **프로젝트 생성(scaffolding)과도 연결된다**. `langgraph new`로 deep agent / simple agent 템플릿을 생성할 수 있어, "새 프로젝트 골격 생성 → 로컬 개발 → `langgraph deploy`"라는 end-to-end 경로가 한 도구 패밀리 안에서 이어진다 [src: introducing-deploy-cli]. 다만 본 챕터의 정직성 원칙상, 아래에서 다루는 정확한 플래그·서브커맨드 시그니처·환경변수 이름은 블로그가 명시한 범위를 넘으면 추정하지 않는다. 정확한 CLI 시그니처와 옵션 표는 공식 docs 캐싱이 필요하며 현재는 discovery-only다(블로그가 가리키는 `docs.langchain.com/langsmith/cli#deploy`는 발견용 링크일 뿐 normative 근거가 아니다).

## 아키텍처 다이어그램 (mermaid/ascii)

아래 다이어그램은 `langgraph deploy` 한 줄이 트리거하는 빌드–프로비저닝 흐름과, 그것이 CI/CD 안에 어떻게 위치하는지를 보여준다. Postgres/Redis가 "deploy가 자동으로 세우는 의존성"으로 표시된 점에 주목하라(그 내부 메커니즘은 CH-11/CH-12).

```mermaid
flowchart TD
    DEV[로컬 LangGraph 프로젝트] -->|langgraph new| TPL[deep/simple agent 템플릿]
    subgraph CI[CI/CD 파이프라인: GitHub Actions / GitLab CI / Bitbucket]
        STEP[deploy step: langgraph deploy]
    end
    DEV --> STEP
    STEP -->|1. build| IMG[Docker 이미지]
    STEP -->|2. provision| INFRA[LangSmith Deployment 인프라]
    IMG --> INFRA
    INFRA --> PG[(Postgres · persistence)]
    INFRA --> RD[(Redis · streaming)]
    INFRA --> RUN[관리형 에이전트 런타임]
    OPS[운영자/파이프라인] -->|deploy list| INFRA
    OPS -->|deploy logs| RUN
    OPS -->|deploy delete| INFRA
```

ASCII 보조 뷰 — 명령 패밀리와 라이프사이클:

```
            ┌──────────────────── langgraph-cli 패키지 ────────────────────┐
 langgraph new ─▶ 프로젝트 골격
            │                                                              │
 langgraph deploy ──▶ [build image] ──▶ [provision: PG + Redis + runtime] │
            │                                                              │
 deploy list  ──▶ 워크스페이스의 배포 조회                                  │
 deploy logs  ──▶ 실행 중 배포의 로그 스트림 (진단)                         │
 deploy delete──▶ 배포 제거 (정리/롤백 경계)                                │
            └──────────────────────────────────────────────────────────────┘
```

## 코드 워크스루 (annotated)

블로그가 제시한 "정확한" 호출은 `uvx`를 통한 진입이다. 아래 블록은 그 진입점과 명령 패밀리의 형태만 보여주며, 주석에는 인용을 달지 않는다(근거는 블록 밖 산문에 붙는다).

```bash
# uvx로 langgraph-cli를 가져와 deploy를 즉시 실행 (격리 실행)
uvx --from langgraph-cli langgraph deploy

# 사용 가능한 모든 명령 보기
langgraph deploy --help

# 워크스페이스 내 배포 목록
langgraph deploy list

# 실행 중 배포의 로그
langgraph deploy logs

# 배포 제거
langgraph deploy delete
```

위 `uvx --from langgraph-cli langgraph deploy` 진입 방식과 `--help`/`list`/`logs`/`delete` 네 명령은 블로그가 문자 그대로 제시한 형태다 [src: introducing-deploy-cli]. `langgraph deploy`가 실행되면 CLI가 로컬 프로젝트로부터 Docker 이미지를 빌드하고 필요한 인프라(Postgres·Redis 포함)를 프로비저닝한다는 동작도 블로그에 명시되어 있다 [src: introducing-deploy-cli]. 다만 각 서브커맨드가 받는 인자(예: 배포 이름, 워크스페이스 지정, 환경변수 주입, 로그 follow 플래그)의 정확한 철자는 블로그 범위를 벗어나므로 여기서 단정하지 않는다 — 정확한 옵션 시그니처는 공식 docs 캐싱이 필요(discovery-only)다.

CI 파이프라인에 끼워 넣는 골격은 다음과 같은 형태가 된다(이는 블로그가 언급한 "single step + CI/CD 통합" 패턴의 구현 예시이며, 워크플로 YAML 자체의 키는 GitHub Actions 규약을 따른다).

```yaml
# .github/workflows/deploy.yml — 패턴 예시 (정확한 인증/env 키는 docs 확인 필요)
jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Deploy LangGraph agent
        run: uvx --from langgraph-cli langgraph deploy
        env:
          LANGSMITH_API_KEY: ${{ secrets.LANGSMITH_API_KEY }}
```

이렇게 `langgraph deploy`를 워크플로의 한 step으로 두는 것이 블로그가 의도한 통합 패턴이다 — 한 단계로 배포가 끝나므로 별도 오케스트레이션 없이 push/merge 트리거에 연결할 수 있다 [src: introducing-deploy-cli]. 단, 위 YAML의 `LANGSMITH_API_KEY` 같은 secret/env 키 이름은 예시이며 실제 이름은 공식 docs로 확정해야 한다(discovery-only).

## 결정 표 · Use-When / Avoid-When

| 상황 | Use `langgraph deploy` (CLI) | Avoid / 대안 |
|------|------------------------------|--------------|
| 로컬 LangGraph 프로젝트를 관리형 환경에 빠르게 올리고 싶다 | 한 명령으로 build+provision을 끝낸다 [src: introducing-deploy-cli] | — |
| 배포를 CI/CD(push/merge)에 자동 연결하고 싶다 | single-step 명령을 파이프라인 step으로 [src: introducing-deploy-cli] | 수동 대시보드 클릭 배포 |
| Postgres/Redis를 직접 운영하기 싫다 | CLI가 지원 서비스를 자동 프로비저닝 [src: introducing-deploy-cli] | 자체 Postgres/Redis 직접 셋업 |
| 배포 현황·로그를 CLI로 점검하고 싶다 | `deploy list` / `deploy logs` [src: introducing-deploy-cli] | 외부 모니터링만 의존 |
| self-host / 에어갭(air-gapped) 등 관리형 외 환경이 요구된다 | (블로그 근거 없음) | self-host 배포 경로는 별도 — CH-90대 운영 챕터 cross-ref, docs 확인 |
| fleet 규모(다수 배포)의 거버넌스·승급(promotion)이 필요하다 | 단건 배포 도구로는 부족 | eval→promotion 메커니즘은 Part 8, fleet 운영은 Part 10 다른 챕터 |
| 정확한 플래그/인자 시그니처가 계약 수준으로 필요하다 | — | 공식 docs 캐싱 후 사용(discovery-only) |

요지: 이 CLI는 "단일 LangGraph 프로젝트의 관리형 배포를 CI/CD화"하는 데 최적이다. 반대로 멀티 배포 거버넌스, 평가 기반 승급, self-host 토폴로지처럼 블로그 근거 밖 주제는 이 챕터로 단정하지 말고 해당 정본 Part로 넘긴다.

## Failure Modes & Troubleshooting

블로그는 행복 경로(happy path)만 서술하므로, 아래 실패 모드는 "이 도구가 무엇을 하는지"로부터 연역한 운영 관점이며, 진단 명령은 블로그가 제공한 것만 사용한다. 정확한 에러 코드·메시지·종료 코드는 docs 확인이 필요(discovery-only)하다.

- **이미지 빌드 실패**: `langgraph deploy`는 로컬 프로젝트로 Docker 이미지를 빌드한다 [src: introducing-deploy-cli]. 따라서 의존성 누락·Dockerfile/프로젝트 구조 문제가 가장 먼저 깨지는 지점이다. CI에서 빌드 단계 로그를 우선 확인하고, 로컬에서 동일 명령을 재현해 격리한다.
- **인프라 프로비저닝 실패**: Postgres/Redis 등 지원 서비스 프로비저닝이 권한·쿼터·네트워크로 막힐 수 있다 [src: introducing-deploy-cli]. 자동 프로비저닝이라는 약속 때문에 이 단계는 사용자에게 불투명하게 보이기 쉬우므로, 배포 직후 `langgraph deploy logs`로 런타임 기동 로그를 확인한다 [src: introducing-deploy-cli].
- **CI 자격증명/인증 누락**: single-step 통합은 파이프라인이 LangSmith Deployment에 인증할 수 있어야 성립한다 [src: introducing-deploy-cli]. CI에서 secret 미주입이 가장 흔한 실패다. secret은 반드시 CI secret store(env)로만 주입하고 로그에 노출하지 않는다(레포 운영 원칙과 일치).
- **"배포가 어디 갔는지 모름"**: 여러 번 배포 후 워크스페이스 상태가 모호할 때는 `langgraph deploy list`로 현재 배포 집합을 확인하고, 불필요한 배포는 `langgraph deploy delete`로 정리한다 [src: introducing-deploy-cli]. delete는 정리/롤백의 경계이므로 CI에서 자동 호출 시 가드(승인/환경 분리)를 둔다.
- **명령 형태 혼동**: 사용 가능한 명령과 옵션이 헷갈리면 `langgraph deploy --help`가 1차 진실 소스다 [src: introducing-deploy-cli]. 본 챕터의 표가 아니라 `--help` 출력과 공식 docs를 계약 근거로 삼는다.

## Worked Example

시나리오: "내 가게 매니저"의 어떤 LangGraph 에이전트(예: 단순 운영 보조 에이전트)를 main 브랜치 머지 시 자동 배포하고 싶다고 하자. 절차는 다음과 같다.

1. **골격 생성/확인**: 신규라면 `langgraph new`로 simple agent 템플릿을 생성한다(deep agent 템플릿도 선택 가능) [src: introducing-deploy-cli]. 기존 프로젝트라면 이 단계는 건너뛴다.
2. **로컬 검증**: 로컬에서 에이전트가 도는지 확인한다. (커널 불변식·권한·격리는 프롬프트가 아니라 `test/`가 강제한다 — 배포 전 pytest 게이트를 통과시켜야 한다. 이는 레포의 작업 원칙이며 배포 CLI와 직교한다.)
3. **수동 1회 배포로 경로 검증**: 파이프라인에 넣기 전에 로컬/운영자 머신에서 `uvx --from langgraph-cli langgraph deploy`를 한 번 실행해 build+provision 경로가 성립하는지 확인한다 [src: introducing-deploy-cli]. 성공 후 `langgraph deploy list`로 배포가 워크스페이스에 등록됐는지 확인한다 [src: introducing-deploy-cli].
4. **CI step 화**: 위 코드 워크스루의 GitHub Actions 골격처럼 `langgraph deploy`를 머지 트리거 job의 한 step으로 둔다. single-step 설계 덕분에 별도 오케스트레이션이 필요 없다 [src: introducing-deploy-cli]. 인증 secret은 CI secret store로만 주입한다.
5. **배포 후 점검**: 배포 직후 `langgraph deploy logs`로 런타임이 정상 기동했는지 확인하고, 문제가 있으면 빌드 로그→프로비저닝 로그 순으로 좁힌다 [src: introducing-deploy-cli].
6. **정리/롤백 경계**: 잘못된 배포는 `langgraph deploy delete`로 제거한다 [src: introducing-deploy-cli]. 운영 환경에서는 delete를 사람 승인 뒤에만 실행되도록 가드한다.

이 6단계 중 1·3·4·5·6의 명령은 모두 블로그가 제시한 것이며, 2단계(테스트 게이트)는 레포 운영 원칙에서 온 직교 요구사항이다. 멀티 배포 승급/거버넌스로 확장하려면 이 챕터를 넘어 평가 메커니즘(Part 8)과 fleet 운영(Part 10의 다른 챕터)으로 이어가라.

## 근거 (Sources)
- [src: introducing-deploy-cli]
