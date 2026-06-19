```json
{
  "id": "HB-61-trace-redaction-pii",
  "title": "(부록) trace는 redaction이 필요하다: PII 정책",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-07",
  "chapter": "CH-61",
  "topic_tags": [
    "trace_redaction"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/production-monitoring/article.md",
      "url": "https://www.langchain.com/blog/production-monitoring",
      "title": "production-monitoring",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/from-traces-to-insights-understanding-agent-behavior-at-scale/article.md",
      "url": "https://www.langchain.com/blog/from-traces-to-insights-understanding-agent-behavior-at-scale",
      "title": "from-traces-to-insights-understanding-agent-behavior-at-scale",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# (부록) trace는 redaction이 필요하다: PII 정책

에이전트 관측가능성(agent observability)은 전통 APM과 다르게 시스템 메트릭이 아니라 **입력과 출력 그 자체** — 즉 완전한 prompt-response 쌍, 멀티턴 컨텍스트, 에이전트 trajectory의 중간 단계 — 를 붙잡아야만 품질을 판단할 수 있다 [src: production-monitoring]. 바로 이 점이 redaction을 부록이 아니라 설계 제약으로 끌어올린다. 자연어 대화 전체를 저장·검색·클러스터링하는 순간, 그 안에는 사용자의 전화번호·주소·결제정보·건강정보가 평문으로 섞여 들어온다. 이 챕터는 "왜 trace가 PII의 저수지가 되는가", "redaction을 파이프라인 어디에 꽂아야 하는가", "redaction과 관측가능성이 충돌할 때 무엇을 포기하는가"를 자영업 운영 OS('내 가게 매니저') 맥락에서 다룬다. 정확한 SDK 시그니처/마스킹 API는 discovery-only로 표시한다.

## 핵심 개념 (Mental Model)

전통 소프트웨어의 로그는 `POST /api/checkout 200 OK 342ms` 한 줄로 요약 가능하지만, 에이전트 상호작용은 수십 단계로 이어지는 자연어 대화이고 "잘 됐는지"는 상태코드로 답할 수 없다 [src: production-monitoring]. 이 비대칭이 PII 문제의 뿌리다. 입력 공간이 무한하기 때문에 사용자가 어떤 민감정보를 어떤 표현으로 흘릴지 **프로덕션 전에는 예측 불가능**하다 — "지난주에 산 신발 환불해줘"부터 "order #12345 환불"까지 같은 의도가 무한히 변주된다 [src: production-monitoring]. 따라서 redaction은 "알려진 필드를 가린다"가 아니라 "예측 못한 자연어에서 민감정보를 탐지·제거한다"는 문제로 재정의된다.

멘탈 모델의 핵심은 세 가지다.

1. **Trace는 평문 자연어의 저수지다.** 관측가능성을 위해 의미 검색(semantic search)이 필요하고, 그래서 시스템 메시지·few-shot 예시까지 포함한 전체 컨텍스트를 보존해야 한다 [src: production-monitoring]. 보존량이 클수록 PII 노출 면적도 커진다. redaction은 이 보존 욕구와 정면으로 긴장한다.

2. **소비자가 cross-functional이다.** trace를 AI/ML 엔지니어뿐 아니라 PM·SME(도메인 전문가)·데이터 사이언티스트가 함께 본다 [src: production-monitoring]. 즉 원본 PII에 접근하는 인간의 수가 SRE 한 팀이 아니라 여러 직무로 퍼진다. redaction은 "누가 무엇을 볼 수 있는가"라는 접근통제 문제와 합쳐진다.

3. **자동화 파이프라인이 PII를 2차 전파한다.** 프로덕션 trace는 annotation queue로 라우팅되고, dataset에 편입되고, LLM-as-judge 평가기로 흘러간다 [src: production-monitoring]. Insights Agent 같은 클러스터링 시스템은 수천 개 대화를 묶어 패턴을 발견한다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale]. redaction이 캡처 시점에 안 걸리면, 평문 PII가 평가 데이터셋·클러스터 리포트로 영구 복제된다.

원칙: **redaction은 캡처 경계(capture boundary)에서 한 번, 그리고 trace가 다른 시스템으로 넘어가기 전에 강제되어야 한다.** LangChain 블로그도 "프라이버시 제약을 존중하면서 full prompt-response를 캡처하는 것"을 미해결 과제(open challenge)로 명시한다 [src: production-monitoring]. 즉 이건 풀린 문제가 아니라 trade-off를 설계로 박아넣는 문제다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    U[사용자 자연어 입력<br/>무한 입력공간] --> A[Agent Runtime<br/>LangGraph kernel]
    A -->|prompt/response/tool steps| CAP[Trace Capture]

    subgraph RB[Redaction Boundary - 캡처 경계]
      R1[1. 결정적 룰<br/>regex/패턴: 전화·카드·주민번호]
      R2[2. 분류기/LLM 탐지<br/>비정형 PII]
      R3[3. 토큰화/마스킹<br/>역참조 키 보존]
    end

    CAP --> RB
    RB -->|redacted trace| STORE[(Trace Store<br/>semantic search)]

    STORE --> AQ[Annotation Queue<br/>cross-functional 리뷰]
    STORE --> OE[Online Evaluators<br/>safety/PII 검출]
    STORE --> INS[Insights Agent<br/>클러스터링]
    OE -.PII 누락 경고.-> ALERT[Alert/Webhook]
    AQ --> DS[(Eval Dataset)]
    DS --> EXP[Experiments]
```

ASCII 보강 (redaction이 없을 때의 누출 경로):

```
[원본 PII] --(redaction 누락)--> Trace Store
                                   |--> Annotation Queue --> 사람 N명이 평문 열람
                                   |--> Dataset --> Experiment --> 영구 보존
                                   |--> Insights 클러스터 리포트 --> PII가 군집 라벨에 노출
```

다이어그램의 요지: redaction은 단일 게이트(RB)여야 하며, 그 게이트를 통과한 trace만 store에 들어간다. store 이후의 모든 소비자(AQ/OE/INS)는 이미 redacted된 데이터만 본다. Online Evaluator는 safety 차원에서 "출력에 민감정보가 남아있는가"를 실시간 검사하는 2차 방어선으로 쓸 수 있다 [src: production-monitoring].

## 코드 워크스루 (annotated)

아래는 redaction 게이트의 개념 구조다. LangGraph/LangSmith의 정확한 콜백·마스킹 시그니처는 공식 docs 캐싱이 필요하다(discovery-only) — 여기서는 패턴만 보인다.

```python
# 개념적 redaction 게이트 (시그니처는 예시 — 실제 API는 docs 확인 필요)
class RedactionGate:
    def __init__(self, rules, classifier, vault):
        self.rules = rules          # 결정적 패턴(전화/카드/주민번호)
        self.classifier = classifier # 비정형 PII 탐지(이름/주소 등)
        self.vault = vault          # 토큰 <-> 원본 역참조 저장소

    def redact(self, trace_payload: dict) -> dict:
        text_fields = extract_text(trace_payload)  # prompt/response/tool I/O
        for field in text_fields:
            field.value = self._apply(field.value)
        return trace_payload

    def _apply(self, text: str) -> str:
        # 1단계: 결정적 룰 — 빠르고 재현 가능, 형식 PII에 강함
        text = self.rules.mask(text)
        # 2단계: 분류기 — 비정형/문맥 PII 탐지(이름·주소·자유서술)
        spans = self.classifier.detect(text)
        for span in spans:
            token = self.vault.tokenize(span)   # 가역 토큰(권한자만 복원)
            text = replace_span(text, span, token)
        return text
```

이 코드의 설계 의도를 산문으로 근거화한다. 1단계 결정적 룰을 먼저 두는 이유는, 프로덕션 trace가 수천~수백만 건 규모이고 동기 경로에서 redaction이 도는 경우 지연을 최소화해야 하기 때문이다 — LangChain은 LLM 기반 평가가 trace당 수 초의 지연을 더할 수 있어 동기 사용자 경로엔 부적합하다고 본다 [src: production-monitoring]. 2단계 분류기를 두는 이유는, 입력이 자연어라 형식 패턴(regex)만으로는 잡히지 않는 PII("우리 가게 단골 김사장님이 어제…")가 흔하기 때문이다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale]. vault 토큰화를 쓰는 이유는 관측가능성을 완전히 죽이지 않기 위해서다 — 같은 사용자의 멀티턴 컨텍스트를 그룹핑하려면 동일 토큰이 유지돼야 하고, 이건 trace가 멀티턴을 묶어야 한다는 요구와 직결된다 [src: production-monitoring].

게이트 이후 단계는 store에 redacted trace만 흘려보낸다.

```python
# 캡처 -> redaction -> store 의 단방향 흐름
def on_trace_emit(trace_payload):
    safe = redaction_gate.redact(trace_payload)
    trace_store.write(safe)        # store에는 redacted만 들어간다
    # store 하위 소비자(annotation/eval/insights)는 safe만 본다
```

이 단방향성이 중요한 이유는, store 이후 데이터가 annotation queue → dataset → experiment로 **계속 이동**하도록 설계돼 있기 때문이다 [src: production-monitoring]. 한 번 redaction을 놓치면 그 PII는 평가 자산으로 굳는다. 그래서 redaction은 store 진입 이전, 단일 게이트에 둔다.

## 결정 표 · Use-When / Avoid-When

| 결정 | Use-When (이럴 때) | Avoid-When (피할 때) | 근거 |
|---|---|---|---|
| 캡처 시점 redaction (store 진입 전) | 규제 산업·결제/건강정보가 입력에 섞일 수 있을 때, cross-functional 리뷰어가 많을 때 | 내부 전용 디버깅 trace이고 접근자가 극소수로 통제될 때 | full payload 캡처가 프라이버시와 충돌하는 open challenge [src: production-monitoring] |
| 결정적 룰(regex/패턴) 1차 | 전화·카드·주민번호처럼 형식이 고정된 PII, 저지연 동기 경로 | 비정형 자유서술 PII가 주된 위협일 때(룰만으론 누락) | LLM 평가의 지연/비용 회피 필요 [src: production-monitoring] |
| 분류기/LLM 기반 redaction 2차 | 이름·주소·문맥 의존 PII가 자연어에 퍼져 있을 때 | 비용·지연 예산이 빠듯하고 샘플링 불가할 때 | 자연어 무한 입력공간 [src: from-traces-to-insights-understanding-agent-behavior-at-scale] |
| 가역 토큰화(vault) | 멀티턴 그룹핑·사용자 코호트 분석을 유지해야 할 때 | 법적으로 완전 비가역 삭제가 요구될 때 | 멀티턴 컨텍스트 그룹핑 요구 [src: production-monitoring] |
| Online evaluator로 PII 누출 2차 검사 | redaction 룰의 누락을 운영 중 감시하고 싶을 때(safety 차원) | 모든 trace 동기 평가로 비용 폭증할 때 → 10~20% 샘플링 | safety/sensitive 검출은 online eval의 역할, 샘플링 권장 [src: production-monitoring] |
| Insights Agent 클러스터링을 redacted 위에서만 | 패턴 발견이 필요하되 군집 라벨에 PII가 새면 안 될 때 | redaction 전 원본으로 돌리려는 유혹이 있을 때(금지) | 클러스터가 수천 trace를 묶어 노출 면적 확대 [src: from-traces-to-insights-understanding-agent-behavior-at-scale] |

## Failure Modes & Troubleshooting

- **F1. Regex만 믿고 비정형 PII 누락.** 형식 룰은 카드번호는 잡아도 "강남점 박점장 연락처 받아둬"의 이름·관계 정보는 못 잡는다. 자연어는 무한 변주된다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale]. 처방: 2단계 분류기를 병행하고, online evaluator의 safety 검사로 누락분을 사후 탐지한다 [src: production-monitoring].

- **F2. 동기 경로에 무거운 redaction을 넣어 지연 폭발.** LLM 호출형 처리는 trace당 수 초를 더할 수 있다 [src: production-monitoring]. 처방: 결정적 룰만 동기로, 분류기 단계는 비동기 배치로 분리하고 store 진입 전에만 완결시킨다.

- **F3. Store 이후 소비자에서 PII 재노출.** annotation queue·dataset·experiment로 데이터가 계속 이동하므로 [src: production-monitoring], store 직전에 redaction을 안 걸면 평문이 평가 자산으로 굳는다. 처방: redaction을 단일 캡처 게이트로 강제하고, store 쓰기 경로를 redaction 출력에만 연결한다.

- **F4. Insights 클러스터 라벨에 PII가 샌다.** 클러스터링은 대표 예시·집계 속성을 보여주는데 [src: from-traces-to-insights-understanding-agent-behavior-at-scale], 원본을 클러스터링하면 군집 라벨/예시에 민감정보가 노출된다. 처방: 클러스터링 입력을 redacted trace로 제한하고, on-the-fly 속성 계산도 redacted 텍스트 위에서만.

- **F5. 과잉 redaction으로 디버깅 불능.** 전부 마스킹하면 "왜 실패했는지"를 trajectory에서 못 읽는다 — 중간 단계 가시성이 관측가능성의 핵심인데 [src: production-monitoring] 그게 사라진다. 처방: 가역 토큰화로 권한자만 복원, 동일 엔티티엔 동일 토큰을 부여해 구조는 보존한다.

- **F6. Cross-functional 리뷰어 전원이 원본 접근.** PM·SME·데이터 사이언티스트가 함께 trace를 본다 [src: production-monitoring]. 전원 평문 접근은 노출 면적을 직무 수만큼 곱한다. 처방: 역할별 접근통제 — 복원 권한은 최소 인원, 일반 리뷰는 redacted 뷰. (RBAC 강제 메커니즘 정본은 CH-61 범위 밖, 권한 매트릭스는 본 핸드북의 보안 파트 참조.)

## Worked Example

'내 가게 매니저'의 고객 응대 capability를 가정한다. 점주가 "어제 010-1234-5678 김민지 손님이 환불 요청했는데 카드 5555-44**-**** 로 처리했어, 트레이스 확인해줘"라고 입력한다. 이 한 문장에 전화번호·이름·카드번호가 섞인다 — 전형적인 무한 입력공간의 PII 혼입이다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale].

흐름:

1. **캡처 직전 게이트 진입.** RedactionGate가 prompt/response/tool I/O 텍스트를 추출한다.
2. **1단계 결정적 룰.** `010-1234-5678` → `[PHONE_a91]`, `5555-44xx-xxxx` → `[CARD_7f0]`. 형식 PII는 저지연으로 마스킹 [src: production-monitoring].
3. **2단계 분류기.** "김민지 손님" 같은 비정형 이름은 분류기가 span으로 탐지해 `[NAME_3c2]`로 토큰화. 이건 regex로는 일반화가 어려운 자연어 PII다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale].
4. **가역 토큰화.** `[PHONE_a91]`은 vault에 매핑돼, 같은 손님이 다음 턴에 다시 등장하면 동일 토큰이 재사용되어 멀티턴 그룹핑이 유지된다 [src: production-monitoring].
5. **Store 진입.** redacted trace만 trace store에 기록. 이후 annotation queue로 라우팅돼 SME가 "환불 처리 적절했는가"를 평문 PII 없이 검토한다 [src: production-monitoring].
6. **2차 방어선.** online evaluator(safety)가 출력에 카드번호 잔존 여부를 10~20% 샘플로 검사, 누락 시 webhook 경고 [src: production-monitoring].
7. **패턴 분석.** Insights Agent가 "환불 관련 클러스터"를 redacted trace 위에서 군집화 — 군집 라벨엔 `[NAME_*]` 토큰만 보이고 실명은 안 샌다 [src: from-traces-to-insights-understanding-agent-behavior-at-scale].

결과: 점주는 디버깅에 필요한 trajectory 구조(어떤 도구를 어떤 순서로 호출했는가)를 그대로 보면서도 [src: production-monitoring], 손님의 실명·전화·카드번호는 store 어디에도 평문으로 남지 않는다. 복원이 꼭 필요한 분쟁 상황에서만 권한자가 vault로 역참조한다.

## 근거 (Sources)
- [src: production-monitoring]
- [src: from-traces-to-insights-understanding-agent-behavior-at-scale]
