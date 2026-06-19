```json
{
  "id": "HB-96-langchain-labs",
  "title": "(부록) LangChain Labs와 continual learning 비전",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-10",
  "chapter": "CH-96",
  "topic_tags": [
    "deployment_fleet"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/introducing-langchain-labs/article.md",
      "url": "https://www.langchain.com/blog/introducing-langchain-labs",
      "title": "introducing-langchain-labs",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/introducing-managed-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/introducing-managed-deep-agents",
      "title": "introducing-managed-deep-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# (부록) LangChain Labs와 continual learning 비전

이 챕터는 핸드북의 마지막 Part(Part 10, 플랫폼 운영) 부록으로, "에이전트가 한 번 배포되고 끝나는 것이 아니라 스스로 개선되는 시스템(self-improving system)"이라는 방향성을 두 개의 2026년 발표 글로 정리한다. 하나는 응용 연구 조직인 **LangChain Labs**의 continual learning 비전이고, 다른 하나는 그 비전을 제품 형태로 가장 먼저 구현한 **Managed Deep Agents**의 운영 계층(operational layer)이다. 둘은 같은 논제의 양면이다 — "agent run마다 신호(signal)가 발생하는데, 이걸 어떻게 잡아서(capture) 데이터로 바꾸고(transform) 개선으로 되돌리느냐(apply)"가 핵심 질문이다 [src: introducing-langchain-labs]. 이 부록은 EVIDENCE/패턴 챕터이므로, 여기 나오는 API 표면이나 제품 기능은 normative 계약이 아니라 "발표 시점에 보고된(reported) 방향"으로만 읽어야 한다. durable execution·checkpoint의 정본은 CH-11, streaming은 CH-12, eval 메커니즘은 Part 8, deep agents 런타임 메커니즘은 Part 3, 플랫폼 fleet 운영은 Part 10 본문을 참조한다.

## 핵심 개념 (Mental Model)

continual learning의 출발점은 단순하다. **모든 agent run은 학습 신호를 담고 있다.** 문제는 그 신호를 사용 가능한 데이터로 변환하고 다시 시스템에 적용하는 일이 여전히 미해결(open problem)이라는 점이다 [src: introducing-langchain-labs]. LangChain의 논지는, 이 "capture → transform → store" 파이프라인이 바로 LangSmith가 처음부터 하려던 일이며, 따라서 trace 인프라를 이미 가진 팀은 continual learning에서 출발점이 앞선다는 것이다 [src: introducing-langchain-labs].

개선이 적용되는 위치(layer)는 한 군데가 아니다. 발표 글은 세 층을 명시한다 — **agent harness 최적화**, **다른 모델 선택**, **모델 fine-tuning** [src: introducing-langchain-labs]. 즉 "더 똑똑한 모델"만이 답이 아니라, harness를 다듬거나 더 싼 모델을 적재적소에 배치하는 것도 self-improvement의 일부다. Labs가 잡은 연구 방향 네 가지가 이 멘탈 모델을 구체화한다 — (1) 대규모 agent 데이터에서 신호 채굴(mining), (2) cost·latency·성능의 Pareto frontier에서 효율적 에이전트, (3) 평가·시뮬레이션 환경의 체계적 구축, (4) 모델 패밀리 간 prompt optimization [src: introducing-langchain-labs].

여기서 결정적으로 강조되는 자산이 **trace**다. "trace가 그 데이터의 원천이며, 모든 팀이 trace로 더 나은 에이전트를 만들도록 돕고 싶다"는 문장이 Labs의 입장을 압축한다 [src: introducing-langchain-labs]. 곧 에이전트가 몇 달 만에 인류가 지금까지 생산한 것보다 많은 데이터를 만들 텐데, 그 데이터에서 eval·환경 생성·harness 엔지니어링·post-training용 신호를 뽑는 것이 어렵다는 인식이다 [src: introducing-langchain-labs].

Managed Deep Agents는 이 비전을 "운영 가능한 런타임"으로 착지시킨다. 핵심 통찰은 **"에이전트를 만드는 건 쉬워졌지만 프로덕션에서 굴리는 건 여전히 어렵다"**이다 [src: introducing-managed-deep-agents]. 장기 실행 에이전트는 모델 호출 하나로 끝나지 않고 durable execution, streaming, memory, files, tool access, human approval, sandbox, tracing, 그리고 개선 루프까지 필요하다 [src: introducing-managed-deep-agents]. 팀이 이걸 직접 다 소유하면 에이전트가 사용자에게 닿기도 전에 인프라 유지보수에 매몰된다. Managed Deep Agents는 오픈소스 Deep Agents harness 둘레의 **운영 계층(operational layer)을 패키징**해서, 개발자가 런타임 재구축이 아니라 에이전트 행동에 집중하게 한다 [src: introducing-managed-deep-agents]. 그리고 이 둘을 잇는 다리가 **LangSmith Engine**이다 — run 사이에 trace를 검토해 버그·개선점을 찾고, 대화에서 배워 Context Hub 파일을 갱신함으로써, 에이전트가 "실제로 한 일"로부터 개선되게 만든다 [src: introducing-managed-deep-agents].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    subgraph RUNTIME["Managed runtime (LangSmith-hosted)"]
        A[Deep Agent run] -->|durable threads, streaming| B[checkpoint / HITL]
        B --> T[(traces)]
        A --> SB[sandbox: code / shell / file I/O]
    end

    subgraph DEF["Agent definition (versioned)"]
        M[AGENTS.md]
        SK[skills/]
        SUB[subagents/]
        TJ[tools.json]
    end

    DEF -->|defines behavior| A
    T -->|review traces| ENG[LangSmith Engine]
    ENG -->|find bugs / learnings| CH[Context Hub files]
    CH -->|carried into next run| A

    T -.->|large-scale signal| LABS[LangChain Labs:\ncontinual learning research]
    LABS -.->|harness opt / model choice / fine-tune| DEF
```

위 다이어그램에서 실선 루프(run → trace → Engine → Context Hub → 다음 run)는 Managed Deep Agents가 발표 시점에 제공한다고 밝힌 구체적 개선 루프이고, 점선 루프(trace → Labs → 정의/모델/harness)는 Labs가 연구 중이라고 밝힌 더 넓은 continual learning 방향이다 [src: introducing-managed-deep-agents] [src: introducing-langchain-labs]. 핵심은 두 루프 모두 **trace를 공통 입력으로 삼는다**는 점이다.

## 코드 워크스루 (annotated)

아래는 발표 글이 서술한 워크플로(API-first 생성 → 파일 업로드 → thread 생성 → run 스트리밍)를 개념적으로 옮긴 의사 코드다. 정확한 메서드 시그니처·SDK 클래스·필드명은 발표 글에 없으므로 사실로 쓰지 않는다. 글이 명시한 것은 API 표면이 `/v1/deepagents` 아래에 있고, 프로젝트 형태가 `AGENTS.md`·`skills/`·`subagents/`·`tools.json`을 유지한다는 점뿐이다 [src: introducing-managed-deep-agents].

```python
# (개념 의사 코드 — 정확한 SDK 시그니처는 공식 docs 캐싱 필요: discovery-only)

# 1) 에이전트 정의: repo에 그대로 두는 Deep Agents 프로젝트 형태
#    AGENTS.md, skills/, subagents/, tools.json
project_files = load_project("./my-agent")   # 4종 파일 묶음

# 2) API-first 생성/업데이트 (표면: /v1/deepagents)
agent = client.deepagents.create(
    name="support-triage",
    files=project_files,        # 정의를 LangSmith에 저장 + 버전 관리
)

# 3) thread 생성 후 run 스트리밍 — 커스텀 agent 서버 배포 없이
thread = client.deepagents.threads.create(agent_id=agent.id)
for event in client.deepagents.runs.stream(thread_id=thread.id, input=user_msg):
    handle(event)               # 토큰/스텝 스트리밍 (정본: CH-12)

# 4) tools.json에 정의된 도구에 HITL을 켤 수 있음
#    sandbox 백엔드 실행(code/shell/file I/O)도 같은 런타임에서 구성
```

발표 글이 명시한 사실들만 옮기면 — (a) launch path가 **API-first**이며 에이전트를 생성/업데이트한 뒤 정의 파일을 업로드/참조한다, (b) 거기서 thread를 만들고 run을 **앱에서 직접 스트리밍**할 수 있으며 커스텀 agent 서버를 배포할 필요가 없다, (c) `tools.json`에 정의된 도구에 **Human-in-the-loop를 켤 수 있고** sandbox 기반 실행을 지원한다, (d) 모든 run이 LangSmith에 **자동으로 traced** 된다 [src: introducing-managed-deep-agents]. durable threads·checkpointing·streaming·HITL이 런타임 기본기로 묶여 제공된다는 것이 핵심이며, 이 메커니즘들의 정본 설명은 각각 CH-11(durable/checkpoint)과 CH-12(streaming)에 있다.

개선 루프 쪽 의사 코드는 다음과 같다. 글이 든 예시는 "support triage 에이전트에서 사용자가 같은 내부 프로세스를 반복해서 묻는 걸 Engine이 알아채고 operating notes를 갱신"하는 시나리오다 [src: introducing-managed-deep-agents].

```python
# (개념 — Engine은 opt-in. 정확한 트리거/설정은 docs 캐싱 필요: discovery-only)
enable_langsmith_engine(agent.id)   # run 사이 trace 리뷰를 켬

# run들이 쌓이면 Engine이:
#   - trace에서 버그/개선 영역(프롬프트·코드)을 찾고
#   - 실제 사용에서 학습해 Context Hub 파일을 갱신
# => 다음 run은 갱신된 operating notes를 안고 시작
```

여기서 **Context Hub**는 run 사이에 사용자 선호·프로젝트 디테일·연구 노트·운영 절차 같은 working context를 보존/갱신하는 managed 저장소로 서술된다 [src: introducing-managed-deep-agents]. 메모리 정책의 정본은 Part 5이고, deepagents harness 내부 압축은 CH-22다 — 이 부록은 그 메커니즘을 재정의하지 않고 cross-ref만 한다.

## 결정 표 · Use-When / Avoid-When

| 상황 | Use Managed Deep Agents (관리형) | Avoid / 자체 구축·다른 경로 |
|------|-----------------------------------|------------------------------|
| 장기 horizon·도구·아티팩트가 필요한 에이전트 | 적합. durable execution·sandbox·tracing이 묶여 제공 [src: introducing-managed-deep-agents] | 단발 prompt+tool 호출이면 과한 인프라 |
| 런타임 인프라를 직접 소유하기 싫을 때 | 적합. 운영 계층이 패키징됨 [src: introducing-managed-deep-agents] | 규제/온프레미스로 호스팅 통제가 필수면 신중 |
| 실사용에서 에이전트를 개선하고 싶을 때 | Engine + Context Hub 루프 활용 [src: introducing-managed-deep-agents] | 결정성·재현성이 절대 우선이면 자동 갱신은 위험 |
| 다중 모델 미래에서 마이그레이션 부담을 줄이고 싶을 때 | Labs의 prompt optimization 방향이 겨냥하는 문제 [src: introducing-langchain-labs] | 단일 모델 고정 환경이면 우선순위 낮음 |
| 비용·지연 제약 하에서 효율을 짜내야 할 때 | Pareto frontier·저비용 subagent(open model) 연구가 표적 [src: introducing-langchain-labs] | 성능이 유일 지표면 다른 트레이드오프 |
| 접근성(지금 당장) | 발표 시점 **private beta / waitlist**, design partner 우선 [src: introducing-managed-deep-agents] | 즉시 self-serve GA가 필요하면 대기 필요 |

핵심 의사결정 축은 "운영 계층을 빌릴 것인가, 소유할 것인가"다. 글 자체가 "팀이 직접 만들 수 있지만, 에이전트가 사용자에게 닿기도 전에 소유할 게 많아진다"고 인정한다 [src: introducing-managed-deep-agents]. 자체 구축 경로(오픈소스 Deep Agents harness)는 그대로 열려 있고, Managed는 "LangSmith가 런타임을 관리하는 가장 빠른 경로"로 포지셔닝된다 [src: introducing-managed-deep-agents].

## Failure Modes & Troubleshooting

- **자동 개선이 곧 무규제 학습이 아니다.** Engine이 Context Hub를 갱신해 에이전트가 "스스로 배운다"는 그림은 매력적이지만 [src: introducing-managed-deep-agents], 본 레포(Store OS)의 권한·격리·룰엔진 결정성은 프롬프트가 아니라 `test/`가 강제한다는 원칙과 충돌할 수 있다. continual learning 루프를 도입한다면 갱신된 context를 회귀 테스트로 게이트하라(eval 메커니즘 정본은 Part 8).
- **trace를 학습 데이터로 쓰면 PII가 흐른다.** Labs의 모든 방향이 trace를 원천으로 삼으므로 [src: introducing-langchain-labs], trace redaction·PII 마스킹이 선행되지 않으면 신호 채굴이 곧 데이터 유출이 된다. cross-cutting 가드(PLAN_06)와 정렬할 것.
- **private beta 가용성 가정 금지.** 발표 시점 Managed Deep Agents는 private beta이며 design partner 우선이라 즉시 self-serve가 아니다 [src: introducing-managed-deep-agents]. "지금 API로 띄우면 된다"는 계획은 waitlist 상태를 확인하기 전엔 위험하다.
- **API 표면을 normative로 굳히지 말 것.** 글이 밝힌 건 `/v1/deepagents` 표면과 4종 파일(`AGENTS.md`·`skills/`·`subagents/`·`tools.json`) 형태 정도다 [src: introducing-managed-deep-agents]. 정확한 엔드포인트·파라미터·에러 모델은 공식 docs 캐싱이 필요한 discovery 영역이다.
- **벤더 파트너 언급을 성능 보증으로 오독하지 말 것.** Harvey·Nvidia·Prime Intellect·Fireworks·Baseten 같은 파트너와 Nemotron 같은 open model 언급은 연구 협업의 맥락일 뿐 [src: introducing-langchain-labs], 특정 수치·배수의 근거가 아니다. 수치는 "reported"로만 인용하라(이 글들엔 정량 수치 자체가 없다).
- **Context Hub를 메모리 정책의 정본으로 오해하지 말 것.** 메모리 정책 정본은 Part 5, harness 내부 압축은 CH-22다. Context Hub는 "managed 저장 위치"라는 운영 관점으로만 다룬다.

## Worked Example

내 가게 매니저(Store OS) 맥락에 대입해 보자. 가게 운영 에이전트가 매주 "마감 정산이 안 맞는다"는 같은 유형의 문의를 반복적으로 처리한다고 하자. continual learning 멘탈 모델을 적용하면 다음 흐름이 된다.

1. 각 정산 처리 run이 LangSmith에 자동 traced 된다 — 이게 신호의 원천이다 [src: introducing-managed-deep-agents].
2. run 사이에 LangSmith Engine이 trace를 검토해 "사용자들이 같은 정산 절차를 반복 질문한다"는 패턴을 포착하고, 에이전트의 operating notes(Context Hub)를 갱신한다 — 글의 support triage 예시와 동형이다 [src: introducing-managed-deep-agents].
3. 다음 run은 갱신된 절차 노트를 안고 시작하므로, 같은 질문에 더 빨리·일관되게 답한다 — "실제로 한 일로부터 개선"되는 루프 [src: introducing-managed-deep-agents].
4. 더 넓게는, 누적된 정산 trace가 eval·환경 생성의 데이터가 되고, 저비용 subagent로 정산 분류를 옮기는 harness 최적화나 모델 교체를 검토할 수 있다 — Labs가 말한 Pareto frontier·harness 엔지니어링 방향이다 [src: introducing-langchain-labs].

단, Store OS의 불변식은 그대로 유지되어야 한다. Context Hub가 자동으로 갱신한 "정산 절차"라도 권한 강제·cross-tenant 격리·룰엔진 결정성은 `test/`가 막아야 하며, 자동 학습된 변경은 readiness 게이트(Part 8 eval, PLAN_06 가드)를 통과한 뒤에만 프로덕션에 반영한다. 이렇게 하면 "self-improving 비전"을 채택하면서도 "프롬프트가 아니라 코드/테스트가 강제한다"는 본 레포 원칙을 지킨다.

## 근거 (Sources)
- [src: introducing-langchain-labs] — LangChain Labs 출범, continual learning 비전, 네 가지 연구 방향(데이터 채굴·Pareto 효율·평가/시뮬 환경·prompt optimization), trace를 데이터 원천으로 보는 관점, 개선이 적용되는 세 층(harness·모델 선택·fine-tuning), 파트너(Harvey·Nvidia·Prime Intellect·Fireworks·Baseten)와 Nemotron 언급.
- [src: introducing-managed-deep-agents] — API-first 관리형 런타임, `/v1/deepagents` 표면, durable threads·streaming·checkpointing·HITL, 4종 프로젝트 파일(`AGENTS.md`·`skills/`·`subagents/`·`tools.json`), Context Hub, LangSmith Engine 개선 루프(trace 리뷰 → context 갱신), `tools.json` 기반 도구·sandbox 실행, 자동 tracing, private beta/waitlist 가용성, support triage 예시.
- Cross-ref(정본): durable execution/checkpoint=CH-11 · streaming=CH-12 · Skills=CH-82 · deep agents 런타임 메커니즘=Part 3 · 메모리 정책=Part 5 / harness 내부 압축=CH-22 · eval 메커니즘=Part 8 · 플랫폼 fleet 운영=Part 10 본문.
- discovery-only: 정확한 SDK 시그니처·엔드포인트·파라미터·Engine 설정은 공식 docs(docs.langchain.com) 캐싱 필요 — 본 부록에서는 normative로 쓰지 않음.
