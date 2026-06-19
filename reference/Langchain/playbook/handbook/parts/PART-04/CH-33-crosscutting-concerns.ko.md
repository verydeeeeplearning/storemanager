```json
{
  "id": "HB-33-crosscutting-concerns",
  "title": "횡단 관심사: 메모리·HITL·evals 피드백 루프",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-04",
  "chapter": "CH-33",
  "topic_tags": [
    "eval_promotion"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-we-built-langchains-gtm-agent/article.md",
      "url": "https://www.langchain.com/blog/how-we-built-langchains-gtm-agent",
      "title": "how-we-built-langchains-gtm-agent",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/why-fleet-has-both-general-purpose-chat-and-specialized-agents/article.md",
      "url": "https://www.langchain.com/blog/why-fleet-has-both-general-purpose-chat-and-specialized-agents",
      "title": "why-fleet-has-both-general-purpose-chat-and-specialized-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 횡단 관심사: 메모리·HITL·evals 피드백 루프

이 챕터는 단일 에이전트 워크플로를 가로지르는 세 가지 횡단 관심사 — **메모리(memory)**, **human-in-the-loop(HITL)**, **evals 피드백 루프** — 를 하나의 닫힌 피드백 시스템으로 묶어서 본다. 이 셋은 보통 따로 설명되지만, 실전에서는 서로를 강화하는 한 몸이다. HITL 승인 지점은 단순한 안전장치가 아니라 사람이 만든 신호를 수집하는 **데이터 수집 메커니즘**이 되고, 그 신호가 메모리로 적층되어 다음 실행을 개선하며, evals가 그 개선이 실제로 회귀 없이 이뤄졌는지를 게이트한다 [src: how-we-built-langchains-gtm-agent]. 이 챕터의 정본 범위는 "세 루프를 어떻게 연결하는가"이다. durable execution/checkpoint 메커니즘 자체는 CH-11, 메모리 정책 일반론은 Part 5, eval 실행 메커니즘은 Part 8을 정본으로 cross-ref한다.

## 핵심 개념 (Mental Model)

세 관심사를 따로 보면 각각 흔한 기능이다. 함께 보면 **자기개선 루프(self-improving loop)** 가 된다.

1. **HITL = 안전 + 신호 수집의 이중 역할.** GTM 에이전트의 첫 번째 비협상 원칙은 "사람의 명시적 검토·승인 없이는 아무것도 전송하지 않는다"였다. 잘못 보낸 이메일 한 통이 수개월의 관계를 무너뜨릴 수 있기 때문이다 [src: how-we-built-langchains-gtm-agent]. 그러나 핵심 학습은, HITL이 안전을 넘어 **데이터 수집 메커니즘**으로 작동했다는 점이다. rep의 모든 행동(send / edit / cancel)이 학습 가능한 신호가 되었다 [src: how-we-built-langchains-gtm-agent].

2. **메모리 = 편집 diff에서 추출한 선호의 적층.** rep이 Slack에서 draft를 편집하면, 시스템이 원본과 수정본을 비교하고, 변경이 실질적이면 LLM이 diff를 분석해 구조화된 스타일 관찰(무엇이 바뀌었나 / 무엇을 함의하나 / 인용 예시)을 추출한다. 이 관찰은 rep별 키로 PostgreSQL에 저장되고, 이후 모든 실행이 drafting 전에 이를 읽는다 [src: how-we-built-langchains-gtm-agent]. 핵심은 메모리가 **작업(job)에 스코프된 영속 상태**라는 점이다. Fleet은 이를 일반화해 General Purpose Chat의 thread-level context와 Specialized Agent의 job-scoped persistent memory를 구분한다 — 전자는 thread가 끝나면 사라지고, 후자는 사실을 기억하고 시간에 따라 갱신하며 다음 실행에서 재사용된다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

3. **evals = 개선과 회귀를 가르는 게이트.** GTM 팀은 "코드가 아니라 성공의 정의부터 시작"했다. production 코드 작성 전에 LangSmith에서 무엇이 성공인지 정의하고, rep이 실제로 마주치는 대표 시나리오의 작은 라이브러리를 만들어 기본기를 검증한 뒤 확장했다 [src: how-we-built-langchains-gtm-agent]. eval은 두 층위로 돈다: rule-based assertion(올바른 도구·순서·중복 draft 없음)과 LLM judge(tone·word count·formatting). 둘 다 CI의 full eval suite로 돌고, 설명되지 않는 행동 drift는 조사할 가치가 있는 버그로 취급한다 [src: how-we-built-langchains-gtm-agent].

이 셋이 한 루프를 이룬다: **HITL이 신호를 만들고 → 메모리가 신호를 적층하고 → eval이 적층의 결과를 게이트한다.** GTM 팀의 표현으로 "eval suite와 rep feedback loop는 서로를 강화한다 — 하나는 회귀를 잡고, 다른 하나는 개선을 추동한다" [src: how-we-built-langchains-gtm-agent]. 한 가지 중요한 구분: ad hoc 작업에는 thread-level context로 충분하지만, 반복되는 책임(recurring responsibility)이 되는 순간 durable instruction + scoped memory를 가진 형태로 "졸업"시켜야 한다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    T[Trigger: 새 Salesforce 리드] --> DNS{do-not-send 체크}
    DNS -->|차단| STOP[중단·로그]
    DNS -->|통과| RES[research: CRM·Gong·LinkedIn·웹]
    RES --> MEM_R[(rep별 스타일 메모리\nPostgreSQL 읽기)]
    MEM_R --> DRAFT[skill 로드 후 draft 작성]
    DRAFT --> HITL{Slack DM\nsend / edit / cancel}
    HITL -->|edit| DIFF[원본↔수정본 diff 분석\nLLM이 스타일 관찰 추출]
    DIFF --> MEM_W[(메모리 쓰기\nrep별 키)]
    MEM_W -.weekly cron 압축.-> MEM_R
    HITL -->|send/edit/cancel| TRACE[(LangSmith trace에\n액션 부착)]
    TRACE --> EVAL[eval suite in CI\n① rule-based ② LLM judge]
    EVAL -->|회귀 발견| FIX[수정·재실행]
    EVAL -->|충분히 일관| CODIFY[기본 동작으로 codify]
    CODIFY -.-> DRAFT
    HITL -->|48h SLA 무응답:silver| AUTO[자동 전송]
```

위 흐름은 GTM 에이전트의 inbound lead 처리 경로와 메모리/eval 루프를 합친 것이다. do-not-send 체크가 가장 먼저 오고(에이전트는 "보낼 이유"보다 "보내지 않을 이유"를 먼저 찾도록 설계됨), 통과해야 research·draft로 넘어간다 [src: how-we-built-langchains-gtm-agent]. silver 리드에 대한 48시간 SLA 자동 전송은 HITL 게이트를 우회하는 의도된 예외다 [src: how-we-built-langchains-gtm-agent].

```
General Purpose Chat            Specialized Agent
───────────────────            ─────────────────
thread-level context     →     job-scoped persistent memory
설정 없음(요청만)         →     instructions·tools·skills·triggers 구성
워크스페이스 통합 전체    →     필요한 도구로 스코프
generic subagent         →     커스텀 subagent(독립 model/tool/prompt)
thread 끝나면 종료        →     반복 실행·진화하는 메모리
"졸업(graduation)" ─────────────┘
```

이 ascii는 작업이 ad hoc에서 recurring으로 바뀔 때 "졸업"하는 경로다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

## 코드 워크스루 (annotated)

아래는 **메모리 피드백 루프**의 개념적 의사코드다. GTM 글이 서술한 동작(diff 비교 → 실질적 변경이면 LLM 추출 → rep별 PostgreSQL 저장 → 다음 실행이 drafting 전 읽기 → weekly cron 압축)을 그대로 구조화한 것이다 [src: how-we-built-langchains-gtm-agent]. 정확한 함수 시그니처·클래스명·DB 스키마는 소스에 없으므로 **공식 docs 캐싱 필요(discovery-only)** 로 둔다.

```python
# 의사코드 — 실제 API 시그니처 아님(discovery-only)
def on_rep_action(action, original_draft, final_draft, rep_id, trace_id):
    # 1) 모든 액션을 trace에 부착 — 이게 신호 수집의 핵심
    attach_to_trace(trace_id, action)  # send | edit | cancel

    # 2) edit인 경우에만 메모리 추출 경로
    if action == "edit":
        diff = compute_diff(original_draft, final_draft)
        if is_substantive(diff):              # 사소한 오타는 거른다
            obs = llm_extract_style(diff)      # {changed, implies, example?}
            memory_store.upsert(key=rep_id, observation=obs)

def draft_for_lead(lead, rep_id):
    prefs = memory_store.read(key=rep_id)     # drafting 전에 항상 읽기
    skill = load_outbound_skill(lead.state)    # customer / warm / cold 분기
    return generate_draft(lead, skill, prefs)

# weekly cron: 메모리 비대화 방지
def compact_memories():
    for rep_id in memory_store.keys():
        memory_store.replace(rep_id, summarize(memory_store.read(rep_id)))
```

핵심 포인트는 세 가지다. 첫째, `attach_to_trace`가 send/edit/cancel **모두**에 대해 무조건 실행된다 — 사람이 흐름 안에 있기 때문에 피드백 루프가 작동한다 [src: how-we-built-langchains-gtm-agent]. 둘째, 메모리 쓰기는 "실질적(substantive)" 편집에만 일어나 노이즈를 줄인다 [src: how-we-built-langchains-gtm-agent]. 셋째, `draft_for_lead`는 항상 메모리를 먼저 읽고 relationship state에 따라 skill을 분기 로드한다 — customer ≠ warm prospect ≠ cold contact [src: how-we-built-langchains-gtm-agent]. skill 로딩 메커니즘 정본은 CH-82이며, 여기서는 cross-ref만 한다.

다음은 **eval 게이트**의 개념적 구조다. 두 층위(rule-based + LLM judge)와 mocked external API 하네스를 반영한다 [src: how-we-built-langchains-gtm-agent].

```python
# 의사코드 — CI eval suite 구조(개념)
def run_eval_suite(scenario_library):
    with mock_external_apis():                # 통제된 환경에서 관찰
        for scenario in scenario_library:     # rep이 실제 마주친 상황 기반
            run = agent.run(scenario.input)
            # 층위 1: 결정론적 규칙
            assert correct_tools(run) and correct_order(run)
            assert no_duplicate_drafts(run)
            # 층위 2: LLM judge — 주관 차원 점수화
            score = llm_judge(run.output, dims=["tone", "word_count", "format"])
            record(scenario, score)
```

여기서 mocked API는 실제 데이터를 건드리기 전 통제된 환경에서 행동을 관찰하기 위한 것이다 [src: how-we-built-langchains-gtm-agent]. LLM-as-a-judge의 일반 메커니즘은 Part 8이 정본이다.

## 결정 표 · Use-When / Avoid-When

| 패턴 | Use-When | Avoid-When | 근거 |
|---|---|---|---|
| HITL 승인 게이트 | 행동이 비가역적·고비용(이메일 전송 등), 사람 판단이 신호로 가치 있음 | 완전 내부·저위험 읽기전용 작업, 지연이 치명적 | [src: how-we-built-langchains-gtm-agent] |
| 자동 SLA 우회(48h) | HITL 미응답으로 기회가 새는 게 더 큰 손실인 등급(silver lead) | 모든 등급에 일괄 적용(고위험 리드까지 자동화) | [src: how-we-built-langchains-gtm-agent] |
| edit-diff 메모리 적층 | 산출물 스타일이 사람마다 다르고 반복 개선이 필요 | 일회성 작업, 선호가 무의미한 결정론적 출력 | [src: how-we-built-langchains-gtm-agent] |
| thread-level context | ad hoc·탐색적·일회성 작업, 끝나면 재실행 불필요 | 반복·정기·이벤트 구동 책임 | [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents] |
| job-scoped persistent memory | 반복되는 책임, 사실이 시간에 따라 진화 | 매번 다른 일회성, 메모리 오염 위험 | [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents] |
| eval-first(코드보다 정의 먼저) | 새 워크플로 시작, 회귀 탐지가 중요 | 절대 — GTM 팀은 retrofit이 critical하게 어려웠다고 보고 | [src: how-we-built-langchains-gtm-agent] |
| weekly cron 메모리 압축 | 메모리가 시간에 따라 비대해질 때 | 메모리 양이 작고 정밀 인용이 중요한 단계 | [src: how-we-built-langchains-gtm-agent] |

"task shape가 task difficulty보다 중요하다 — 일회성 작업도 복잡할 수 있고, 반복 작업도 단순할 수 있다. 기준은 그 일이 **재사용 가능한 패턴인가**이다" [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

## Failure Modes & Troubleshooting

- **메모리 비대화(bloat).** 모든 edit을 무차별 저장하면 메모리가 부풀고 drafting 품질이 흐려진다. 대응: "substantive" 게이트로 사소한 변경을 거르고, weekly cron으로 압축한다 [src: how-we-built-langchains-gtm-agent].
- **메모리 오염(context pollution).** 메인 에이전트 컨텍스트에 모든 사실을 밀어넣으면 흐려진다. Fleet 패턴은 context-intensive 작업을 자체 conversation history를 가진 subagent로 offload해 메인 컨텍스트를 보호한다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].
- **eval retrofit의 함정.** eval을 나중에 붙이면, 프롬프트를 손보거나 모델 버전을 바꿀 때 회귀를 잡기 어렵다. GTM 팀은 처음부터 eval을 세팅한 것이 "critical했다"고 보고했다 [src: how-we-built-langchains-gtm-agent]. 대응: 코드보다 성공 정의·시나리오 라이브러리를 먼저 만든다.
- **설명되지 않는 behavior drift.** 프롬프트/모델 변경 후 행동이 미묘하게 바뀌는 것을 "기능"으로 넘기면 품질이 조용히 무너진다. GTM 팀은 unexplained drift를 **버그로 취급**한다 [src: how-we-built-langchains-gtm-agent].
- **HITL을 안전장치로만 보기.** 승인 버튼만 두고 액션을 trace에 부착하지 않으면 데이터 수집 기회를 통째로 버린다. 모든 send/edit/cancel을 trace에 묶어야 학습 루프가 닫힌다 [src: how-we-built-langchains-gtm-agent].
- **ad hoc 작업을 영구 채팅으로 운영.** 반복 작업을 chat thread로 돌리면 프롬프트를 매번 다시 쓰고 컨텍스트를 재구축하게 된다. 패턴이 반복되면 Specialized Agent로 졸업시켜야 한다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].
- **subagent 출력 비결정성.** 병렬 subagent 출력이 들쭉날쭉하면 메인이 신뢰할 수 없다. 구조화된 output schema를 메인 에이전트와의 **계약(contract)** 으로 두면 예측 가능해진다 [src: how-we-built-langchains-gtm-agent].

## Worked Example

**시나리오: "내 가게 매니저"의 발주 제안 에이전트에 세 루프를 적용한다.**

가상의 매장 운영 에이전트가 매주 발주 제안 draft를 점주에게 보낸다고 하자. GTM 패턴을 그대로 옮기면 다음과 같다.

1. **HITL 게이트.** 발주는 비용을 발생시키므로 비가역·고비용 액션이다 → 점주 승인 없이는 발주하지 않는다. 모바일웹 알림에 send/edit/cancel 버튼을 둔다. 이는 "단 한 번의 잘못된 액션이 관계(여기선 현금흐름)를 해친다"는 GTM의 비협상 원칙과 같은 논리다 [src: how-we-built-langchains-gtm-agent]. 단, 저위험 소모품(예: 영수증 용지)은 48h SLA 자동 발주 같은 등급별 우회를 둘 수 있다 [src: how-we-built-langchains-gtm-agent].

2. **메모리 적층.** 점주가 "치킨 무 5박스 → 3박스"로 편집하면, diff를 분석해 "이 점주는 무류 발주를 보수적으로 잡는다"는 구조화 관찰을 매장별 키로 저장하고, 다음 발주 draft가 이를 먼저 읽는다. 매주 cron으로 압축해 비대화를 막는다 [src: how-we-built-langchains-gtm-agent].

3. **task shape 판단.** 주간 발주는 명백히 **반복되는 책임**이므로 General Purpose Chat이 아니라 durable instruction + 매장-scoped memory + 주간 schedule trigger를 가진 Specialized Agent로 둔다. 반면 "이번 명절 특수 품목 한 번만 분석" 같은 일회성 질의는 thread-level context로 충분하다 [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents].

4. **eval 게이트.** 코드보다 먼저 "좋은 발주 제안"의 정의와 대표 시나리오(성수기/비수기/신메뉴 출시/재고 임박)를 작은 라이브러리로 만든다. CI에서 ① rule-based(허용 품목만, 예산 상한 초과 없음, 중복 발주 없음)와 ② LLM judge(제안 근거의 명료성·수량 합리성)를 돌린다. 외부 POS/재고 API는 mock해 실데이터 전에 통제 환경에서 검증한다 [src: how-we-built-langchains-gtm-agent].

이렇게 하면 점주의 편집이 메모리를 키우고, eval이 회귀를 막으며, 충분히 일관된 패턴은 기본 동작으로 codify된다 — GTM 팀이 "충분한 rep에 걸쳐 일관되면 기본 동작으로 codify한다"고 한 것과 동일한 루프다 [src: how-we-built-langchains-gtm-agent]. 권한 강제·격리·룰엔진 결정성은 이 핸드북 외부의 본 레포 계약(`test/`)이 강제하며, 여기 블로그 패턴은 normative API가 아니라 아키텍처 증거로만 사용한다.

## 근거 (Sources)
- [src: how-we-built-langchains-gtm-agent]
- [src: why-fleet-has-both-general-purpose-chat-and-specialized-agents]
