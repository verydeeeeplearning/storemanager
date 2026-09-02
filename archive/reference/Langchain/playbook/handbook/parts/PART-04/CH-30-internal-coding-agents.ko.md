```json
{
  "id": "HB-30-internal-coding-agents",
  "title": "내부 코딩 에이전트: Open SWE & Deep Agents 합성",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-04",
  "chapter": "CH-30",
  "topic_tags": [
    "subagents"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/open-swe-an-open-source-framework-for-internal-coding-agents/article.md",
      "url": "https://www.langchain.com/blog/open-swe-an-open-source-framework-for-internal-coding-agents",
      "title": "open-swe-an-open-source-framework-for-internal-coding-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 내부 코딩 에이전트: Open SWE & Deep Agents 합성

내부 코딩 에이전트(internal coding agent)는 개발팀 옆에서 실제 작업을 수행하는 자율 에이전트다. Stripe(Minions), Ramp(Inspect), Coinbase(Cloudbot) 같은 조직들이 각자 독립적으로 만들었음에도 불구하고 거의 동일한 아키텍처 패턴으로 수렴했다는 관찰이 이 챕터의 출발점이다 [src: open-swe-an-open-source-framework-for-internal-coding-agents]. LangChain은 이 수렴된 패턴을 Deep Agents와 LangGraph 위에 합성(compose)한 오픈소스 프레임워크 Open SWE로 정리했다. 이 챕터는 그 합성 패턴 — 격리된 샌드박스, 큐레이션된 툴셋, 서브에이전트 위임, 결정론적 미들웨어, 워크플로 통합 — 을 멘탈 모델 수준에서 설명한다. 여기서는 '왜 이렇게 조합하는가'에 집중하고, 런타임 메커니즘 정본(durable execution/checkpoint=CH-11, streaming=CH-12, Skills=CH-82, deep agents 런타임=Part 3, 플랫폼 운영=Part 10)은 각 정본 챕터를 참조한다.

## 핵심 개념 (Mental Model)

내부 코딩 에이전트의 핵심 통찰은 **수렴(convergence)**이다. 서로 다른 조직이 독립적으로 만들었는데도 같은 구조에 도달했다면, 그 구조는 우연이 아니라 프로덕션 엔지니어링 환경에 에이전트를 배치할 때의 공통 제약에서 나온 것이다 [src: open-swe-an-open-source-framework-for-internal-coding-agents]. 보고된 수렴 축은 다섯 가지다: (1) 격리된 실행 환경, (2) 큐레이션된 툴셋, (3) Slack 우선 호출, (4) 시작 시점의 풍부한 컨텍스트, (5) 서브에이전트 오케스트레이션.

첫 번째 멘탈 모델은 **"먼저 격리하고, 경계 안에서는 전권을 준다(isolate first, then grant full permissions inside the boundary)"**이다. 각 작업은 전용 클라우드 샌드박스(원격 Linux 환경)에서 돌아가며, 그 안에서 에이전트는 매 액션마다 승인 프롬프트 없이 명령을 실행한다. 실수의 폭발 반경(blast radius)을 프로덕션에서 격리하는 대가로, 경계 내부에서는 마찰 없는 자율성을 얻는다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

두 번째 멘탈 모델은 **"축적이 아니라 큐레이션(curated, not accumulated)"**이다. Stripe 엔지니어링 팀의 보고에 따르면 그들의 에이전트는 약 500개의 툴에 접근하지만, 이는 시간이 지나며 쌓인 게 아니라 의도적으로 선별·유지된 것이다. 툴의 수량보다 큐레이션이 더 중요하다는 보고다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

세 번째 멘탈 모델은 **"합성하되 포크하지 않는다(compose, don't fork)"**이다. Open SWE는 기존 에이전트를 포크하거나 처음부터 만드는 대신 Deep Agents 위에 합성한다. 이는 Ramp가 OpenCode 위에 Inspect를 만든 방식과 유사하다. 합성의 두 이점은 (a) 업그레이드 경로 — 기반 프레임워크가 개선되면 커스터마이징을 재구축하지 않고도 그 개선을 흡수하고, (b) 포크 없는 커스터마이징 — 조직 고유의 툴·프롬프트·워크플로를 코어 로직 수정이 아니라 설정(configuration)으로 유지한다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

네 번째 멘탈 모델은 **에이전트적(agentic) vs 결정론적(deterministic) 오케스트레이션의 분리**다. 모델이 판단해야 하는 부분은 에이전트 루프에 맡기고, 반드시 일어나야 하는 부분(PR 생성, 메시지 주입)은 미들웨어로 강제한다. 이 분리가 유연성과 신뢰성을 동시에 잡는 방법이다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
  subgraph Triggers["호출 표면 (Invocation)"]
    SL[Slack mention<br/>repo:owner/name]
    LN["Linear @openswe"]
    GH["GitHub PR @openswe"]
  end
  Triggers -->|deterministic thread_id| ROUTE{thread 라우팅}
  ROUTE -->|기존 thread| AGENT
  ROUTE -->|신규 thread| CTX[컨텍스트 조립]

  subgraph CTX["컨텍스트 엔지니어링 (2-layer)"]
    AM["AGENTS.md<br/>(repo-wide 규약)"]
    SRC["Source context<br/>(Linear issue / Slack thread)"]
  end
  CTX --> AGENT

  subgraph SBX["격리 클라우드 샌드박스 (per-thread)"]
    direction TB
    AGENT["Deep Agents 메인 루프<br/>create_deep_agent(...)"]
    MW["미들웨어 (deterministic)<br/>check_message_queue_before_model<br/>ToolErrorMiddleware<br/>open_pr_if_needed"]
    TOOLS["큐레이션 툴셋<br/>execute / fetch_url / http_request<br/>commit_and_open_pr / linear_comment<br/>+ Deep Agents 내장(read/write/edit/grep/task)"]
    SUB["서브에이전트 (task 툴)<br/>격리 컨텍스트 · 자체 todo"]
    AGENT --- MW
    AGENT --> TOOLS
    AGENT -->|위임| SUB
  end
  TOOLS -->|commit_and_open_pr| PR["GitHub draft PR"]
  MW -->|safety net| PR
```

위 그림에서 호출 표면은 결정론적 `thread_id`를 생성해 후속 메시지를 같은 실행 에이전트로 라우팅한다. 샌드박스는 thread별로 영속(persistent)이며 follow-up에서 재사용된다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

## 코드 워크스루 (annotated)

아래는 기사에 등장하는 합성 진입점의 형태다. 정확한 시그니처/파라미터는 공식 docs 캐싱이 필요한 discovery-only이며, 여기서는 패턴 골격으로만 읽어야 한다.

```python
agent = create_deep_agent(
    model="anthropic:claude-opus-4-6",          # 모델 교체 가능 (provider 무관)
    system_prompt=construct_system_prompt(       # AGENTS.md + source context 주입
        repo_dir, ...
    ),
    tools=[                                       # 큐레이션 툴셋 (수량보다 선별)
        http_request,
        fetch_url,
        commit_and_open_pr,
        linear_comment,
        slack_thread_reply,
    ],
    backend=sandbox_backend,                      # Modal / Daytona / Runloop / LangSmith
    middleware=[                                  # 결정론적 훅
        ToolErrorMiddleware(),
        check_message_queue_before_model,
        # open_pr_if_needed 등 ...
    ],
)
```

이 호출의 네 인자가 곧 네 개의 합성 축이다. `model`은 LLM을 교체 가능한 슬롯으로 둔다 — 기본값은 Claude Opus 4 계열이며 서브태스크별로 다른 모델을 둘 수 있다고 보고된다 [src: open-swe-an-open-source-framework-for-internal-coding-agents]. `system_prompt`는 두 컨텍스트 레이어(repo-wide `AGENTS.md` + task별 source context)를 합쳐 주입하는 자리다. `backend`는 샌드박스 제공자를 꽂는 플러그 포인트로, 자체 백엔드 구현도 가능하다. `middleware`는 모델이 빠뜨려도 반드시 일어나야 하는 결정론적 동작을 거는 자리다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

Deep Agents가 합성 기반으로서 제공하는 인프라는 내장 플래닝(`write_todos`), 파일 기반 컨텍스트 관리, `task` 툴을 통한 네이티브 서브에이전트 스폰, 그리고 결정론적 오케스트레이션을 위한 미들웨어 훅이다 [src: open-swe-an-open-source-framework-for-internal-coding-agents]. 미들웨어 중 `check_message_queue_before_model`은 실행 도중 도착한 Linear 코멘트나 Slack 메시지를 다음 모델 호출 직전에 주입해, 작업 중에도 사용자가 추가 입력을 줄 수 있게 한다. `open_pr_if_needed`는 에이전트가 PR 생성 단계를 끝내지 못했을 때 커밋하고 PR을 여는 안전망(safety net)으로 동작한다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

서브에이전트는 `task` 툴로 스폰되며 각자 자신의 미들웨어 스택·todo 리스트·파일 작업을 가진 격리 컨텍스트를 받는다. 서로 다른 서브태스크가 대화 히스토리를 오염시키지 않으므로 복잡한 다면적 작업에서 추론이 더 명료해진다고 보고된다 [src: open-swe-an-open-source-framework-for-internal-coding-agents]. 서브에이전트의 런타임 메커니즘 상세는 Part 3을, 메모리 정책은 Part 5를, deepagents harness 내부 압축은 CH-22를 정본으로 참조한다.

## 결정 표 · Use-When / Avoid-When

| 결정 축 | Use-When (이 패턴을 채택) | Avoid-When (다른 선택) |
| --- | --- | --- |
| 합성(compose) vs 포크/스크래치 | 기반 프레임워크의 개선을 계속 흡수하고 org 레이어만 유지하고 싶을 때 | 기반과 근본적으로 다른 실행 모델이 필요해 합성이 더 복잡해질 때 |
| 격리 샌드박스 + 전권 | 실수의 폭발 반경을 프로덕션에서 분리하고 액션마다의 승인 프롬프트를 없애고 싶을 때 | 작업이 프로덕션 자원에 직접 부수효과를 내야 하고 격리가 불가능할 때 |
| 큐레이션 툴셋 | 테스트·유지·추론 가능성을 우선하고 필요할 때 명시적으로 툴을 추가하려 할 때 | 탐색 단계라 어떤 툴이 필요한지 아직 모를 때(과도한 선별이 막힘) |
| 서브에이전트 위임 | 독립적 서브태스크를 격리 컨텍스트로 분해해 메인 히스토리 오염을 막아야 할 때 | 작업이 단일·선형이라 위임 오버헤드가 이득을 넘을 때 |
| 결정론적 미들웨어 | PR 생성·메시지 주입처럼 반드시 일어나야 하는 단계를 모델 판단에 맡길 수 없을 때 | 모든 단계가 모델 재량으로 충분하고 강제가 불필요할 때 |
| Slack 우선 호출 | 개발자를 기존 커뮤니케이션 워크플로에서 만나 컨텍스트 전환을 없애려 할 때 | 팀이 Slack/Linear/GitHub를 쓰지 않고 별도 표면이 더 자연스러울 때 |

## Failure Modes & Troubleshooting

**1. 컨텍스트 오버플로(context overflow).** 장시간 코딩 작업은 파일 내용·명령 출력·검색 결과 같은 중간 데이터를 대량 생성한다. 이를 전부 대화 히스토리에 유지하면 더 큰 코드베이스에서 컨텍스트가 넘친다. Deep Agents는 파일 기반 메모리로 큰 결과를 오프로드(offload)해 이를 완화한다 [src: open-swe-an-open-source-framework-for-internal-coding-agents]. 증상이 보이면 대형 출력이 히스토리에 누적되는지부터 점검한다. (압축 정책 정본은 CH-22.)

**2. 샌드박스 도달 불가(unreachable sandbox).** thread별 샌드박스가 죽거나 응답하지 않을 수 있다. Open SWE는 샌드박스가 도달 불가가 되면 자동 재생성하는 동작을 가진다고 보고된다 [src: open-swe-an-open-source-framework-for-internal-coding-agents]. 재생성 후에는 thread별 영속성 덕분에 follow-up이 같은 논리적 작업으로 이어진다.

**3. PR 누락(missing PR).** 에이전트가 작업은 했는데 PR 생성 단계를 빠뜨리는 경우가 있다. 이는 프롬프트 기반 검증의 본질적 약점이다. `open_pr_if_needed` 미들웨어가 백스톱으로 커밋·PR을 강제한다 [src: open-swe-an-open-source-framework-for-internal-coding-agents]. 즉 "반드시 일어나야 하는 단계"는 프롬프트가 아니라 미들웨어로 보장해야 한다.

**4. 검증 신뢰도(validation trust).** 에이전트는 커밋 전 린터·포매터·테스트를 돌리도록 지시받지만 이는 프롬프트 주도라 결정론적이지 않다. 신뢰가 필요하면 결정론적 CITS 체크, 시각 검증, 리뷰 게이트를 추가 미들웨어로 얹어 검증 레이어를 확장한다 [src: open-swe-an-open-source-framework-for-internal-coding-agents]. eval 메커니즘 정본은 Part 8.

**5. 미들웨어 미사용으로 인한 비결정성.** 메시지 주입·자동 PR 같은 동작을 에이전트 루프에 맡기면 간헐적으로 누락된다. 증상이 "가끔만 동작"이면 해당 동작이 미들웨어로 분리됐는지 확인한다 — 에이전트적/결정론적 분리가 깨지면 신뢰성이 떨어진다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

## Worked Example

시나리오: 한 백엔드 엔지니어가 Linear 이슈에 `@openswe` 코멘트로 "결제 웹훅 핸들러에 멱등성 키 검증을 추가하라"고 요청한다.

1. **호출 + 컨텍스트 조립.** Linear 트리거가 발동하고 에이전트는 👀로 인지(acknowledge)를 표시한다. 이슈 제목·설명·코멘트 전체(source context)와 레포 루트의 `AGENTS.md`(repo-wide 규약: 테스트 요구사항·아키텍처 결정)가 시작 전에 system prompt로 조립된다. 두 레이어 접근이 repo-wide 지식과 task별 정보를 균형 잡는다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

2. **샌드박스 + 플래닝.** thread별 격리 클라우드 샌드박스가 만들어지고 레포가 clone-in된다. 에이전트는 `write_todos`로 작업을 분해한다: (a) 웹훅 핸들러 위치 찾기, (b) 멱등성 저장소 인터페이스 확인, (c) 검증 로직 추가, (d) 테스트 작성, (e) 린트·테스트 실행 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

3. **서브에이전트 위임.** 메인 에이전트가 "테스트 작성"을 `task` 툴로 서브에이전트에 위임한다. 서브에이전트는 격리 컨텍스트에서 테스트만 다루므로 핸들러 구현 추론과 테스트 추론이 서로를 오염시키지 않는다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

4. **작업 중 입력 주입.** 엔지니어가 실행 도중 Linear에 "키 TTL은 24h로"라는 코멘트를 단다. `check_message_queue_before_model`이 다음 모델 호출 직전에 이 메시지를 주입해, 에이전트는 재시작 없이 요구를 반영한다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

5. **검증 + PR + 안전망.** 에이전트는 린터·포매터·테스트를 돌린 뒤 `commit_and_open_pr`로 draft PR을 연다. 만약 이 단계를 빠뜨렸다면 `open_pr_if_needed`가 백스톱으로 PR을 생성한다. 결과는 Linear 코멘트로 회신되고 PR 링크가 Slack thread에 올라간다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

6. **리뷰 피드백 루프.** 리뷰어가 PR 코멘트에 `@openswe`를 태그하면, 결정론적 thread_id 덕분에 같은 실행 에이전트로 라우팅되어 같은 브랜치에 수정 푸시를 한다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

이 전체 루프에서 "모델이 판단하는 부분"(어떤 코드를 어떻게 고칠지)과 "반드시 일어나야 하는 부분"(메시지 주입·PR 생성)이 명확히 분리돼 있음을 본다 — 이것이 합성 패턴의 핵심 가치다. 비교표상 Open SWE는 ~15개 큐레이션 툴, 플러그형 샌드박스, 서브에이전트+미들웨어 오케스트레이션, 프롬프트 주도+PR 안전망 검증으로 정리되며, Stripe/Ramp/Coinbase의 내부 구현과 코어 패턴은 같고 통합 디테일만 다르다고 보고된다 [src: open-swe-an-open-source-framework-for-internal-coding-agents].

## 근거 (Sources)
- [src: open-swe-an-open-source-framework-for-internal-coding-agents]
