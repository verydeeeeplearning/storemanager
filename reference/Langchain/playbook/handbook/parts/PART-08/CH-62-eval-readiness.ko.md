```json
{
  "id": "HB-62-eval-readiness",
  "title": "평가 준비: 에러 분석부터 success criteria",
  "status": "stub",
  "depth_tier": "core",
  "part": "PART-08",
  "chapter": "CH-62",
  "topic_tags": [
    "eval_promotion"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/agent-evaluation-readiness-checklist/article.md",
      "url": "https://www.langchain.com/blog/agent-evaluation-readiness-checklist",
      "title": "agent-evaluation-readiness-checklist",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# 평가 준비: 에러 분석부터 success criteria

에이전트 평가(agent evaluation)는 전통적 소프트웨어 테스트와 다르다. 전통 테스트는 결정적 입출력을 단언하지만, 에이전트는 비결정적이고, 같은 입력에도 다른 경로를 택하며, "말은 맞지만 실제 상태는 틀린" 실패를 흔히 낸다. 이 챕터는 평가 *인프라를 짓기 전에* 무엇을 준비해야 하는가에 집중한다. 핵심 메시지는 단순하다: 가장 단순한 평가부터 시작해 신호(signal)를 얻고, 더 단순한 방법이 진짜 실패를 놓친다는 증거가 생겼을 때에만 복잡도를 더하라 [src: agent-evaluation-readiness-checklist].

## 핵심 개념 (Mental Model)

평가 준비는 "테스트를 짠다"가 아니라 "무엇을 합격으로 볼지 합의한다"에서 출발한다. 가장 먼저 할 일은 자동화가 아니라 **실제 트레이스 20~50개를 사람이 직접 읽는 것**이다. 어떤 자동 시스템보다 raw trace 정독에서 실패 패턴을 더 많이 배운다 [src: agent-evaluation-readiness-checklist].

성공 기준(success criteria)은 **명확해야** 한다. 두 전문가가 pass/fail에 합의하지 못하면 그 태스크는 정의가 덜 된 것이다. "문서를 잘 요약하라"는 모호하고, "회의록에서 핵심 액션 아이템 3개를 추출하되 각 20단어 미만, 담당자가 언급됐으면 포함하라"는 명확하다 [src: agent-evaluation-readiness-checklist].

평가는 목적이 다른 두 종류로 **분리**해야 한다. **Capability eval**은 "무엇을 할 수 있나?"를 묻고 낮은 통과율에서 시작해 올라갈 언덕을 준다. **Regression eval**은 "여전히 동작하나?"를 묻고 ~100% 통과율로 후퇴(backsliding)를 잡는다. 분리하지 않으면, 기존 동작만 지키다 개선이 멈추거나, 새 기능만 좇다 회귀를 출시하게 된다 [src: agent-evaluation-readiness-checklist].

준비의 절대량은 **에러 분석(error analysis)**에 들어간다. 보고된 권고에 따르면 평가 노력의 60~80%를 여기 써야 한다 [src: agent-evaluation-readiness-checklist]. 실패를 모으고 → 사전 분류 없이 open coding으로 모든 이슈를 적고 → failure taxonomy(prompt 문제, tool design 문제, model 한계, tool 실패, data gap 등)로 묶고 → 새 범주가 더 안 나올 때까지 반복한다 [src: agent-evaluation-readiness-checklist]. 근본 원인이 prompt면 prompt를, tool interface면 파라미터/예시/경계를, model 한계면 예시 추가나 아키텍처/모델 교체를 손본다 [src: agent-evaluation-readiness-checklist].

마지막 두 축은 **소유권**과 **무죄추정 역전**이다. 한 명의 domain expert가 데이터셋 유지·judge 재보정·새 실패 triage·"충분히 좋음" 정의를 소유해야 한다(위원회 설계 금지) [src: agent-evaluation-readiness-checklist]. 그리고 에이전트를 탓하기 전에 인프라·데이터 파이프라인 이슈를 먼저 배제하라 — 보고된 사례에서 단일 extraction 버그를 고치자 벤치마크가 50%에서 73%로 올랐다 [src: agent-evaluation-readiness-checklist].

> 단일 출처 정합성: eval *메커니즘*(데이터셋/judge/CI 게이트)의 정본은 Part 8이며, 이 챕터는 그 "준비" 단계다. durable execution/checkpoint 정본은 CH-11, streaming은 CH-12, Skills 평가의 세부는 CH-82를 cross-ref하라. (사례) 제품/벤더 수치는 모두 "보고된 결과"로만 다룬다.

## 아키텍처 다이어그램 (mermaid/ascii)

평가 준비의 흐름과 평가 레벨(run/trace/thread)을 함께 그린다.

```mermaid
flowchart TD
  P[production traces] --> R[20-50개 수동 정독]
  R --> EA[에러 분석: open coding -> taxonomy]
  EA --> SC[명확한 success criteria 정의]
  SC --> SPLIT{eval 분리}
  SPLIT -->|낮은 통과율, 오를 언덕| CAP[capability evals]
  SPLIT -->|~100% 통과, 후퇴 방지| REG[regression evals]
  CAP --> DS[dataset 구성 + reference solution]
  REG --> DS
  DS --> GR[grader 설계: code / LLM-judge / human]
  GR --> RUN[offline 실행 + 다중 trial]
  RUN -->|일관 고통과율| PROMO[capability -> regression 승격]
  PROMO --> CICD[CI/CD quality gate]
  CICD --> ONL[online + ad-hoc 평가]
  ONL -->|새 실패| EA
```

평가 레벨은 행동의 단위가 다르다. 아래 ascii는 run/trace/thread의 포함 관계다.

```text
thread (multi-turn)  ── 대화 전체, 맥락 유지
  └─ trace (full-turn) ── 한 턴의 전체 경로 (여기서 시작하라)
       ├─ run (single-step) ── 한 스텝: 올바른 tool 선택? 유효한 API call?
       ├─ run
       └─ run
```

대부분 팀은 **trace-level(full-turn)** 에서 시작해야 한다. 단위당 신호가 가장 크기 때문이다 [src: agent-evaluation-readiness-checklist]. run-level은 특정 스텝 디버깅에, thread-level은 multi-turn 대화가 있을 때 층층이 더한다 [src: agent-evaluation-readiness-checklist].

## 코드 워크스루 (annotated)

아래는 trace-level 평가의 *개념적* 골격이다. 정확한 SDK 시그니처(클래스명/파라미터/`evaluate` 호출 형태)는 공식 docs 캐싱이 필요한 discovery-only 영역이며, 여기서는 패턴만 보인다.

full-turn 평가는 세 차원을 채점한다: final response(출력이 옳고 유용한가), trajectory(합리적 경로였는가 — 정확히 예상한 경로가 아니어도 유효하면 OK), state changes(올바른 산출물을 만들었는가). 아래 구조는 이 세 차원과, "말이 아니라 실제 상태"를 검증하는 패턴을 따른다 [src: agent-evaluation-readiness-checklist].

```python
# 개념 골격 (정확한 평가 API는 docs 캐싱 필요)
def grade_full_turn(trace, reference):
    checks = {}
    # 1) final response: 객관적이면 code-based 비교
    checks["final_response"] = exact_or_semantic_match(
        trace.final_output, reference.expected_output
    )
    # 2) trajectory: '정확한 경로'가 아니라 '유효한 경로'인지
    checks["trajectory_valid"] = is_reasonable_path(trace.steps)
    # 3) state change: 말이 아니라 실제 상태를 본다
    #    "Meeting scheduled!" 텍스트가 아니라 캘린더 이벤트 자체를 조회
    checks["state"] = verify_calendar_event(
        time=reference.time, attendees=reference.attendees
    )
    return checks  # 모놀리식 점수 대신 차원별 binary
```

여기서 핵심은 **state change 검증**이다. 에이전트가 "Done!"이라고 말해도 실제 상태가 틀릴 수 있으므로, 코드를 쓰면 실행하고, DB를 갱신하면 행을 조회하고, 회의를 잡으면 캘린더 이벤트의 시각·참석자·설명을 확인해야 한다 [src: agent-evaluation-readiness-checklist]. 또한 단일 "correctness" 평가자 대신 차원별 특화 grader로 분해하라 — 보고된 사례에서 한 팀은 content accuracy·structure·visual formatting·formula·text quality 5개 평가자를 각자 임계값으로 운영했다 [src: agent-evaluation-readiness-checklist].

grader 선택은 차원별로 다르다. 객관적 정답이 있으면 code-based가 기본이고, LLM-as-judge는 진짜 주관적 평가에만 예약한다. 객관 태스크에 LLM-judge를 쓰면 일관성 없는 판정이 진짜 회귀를 가릴 수 있다 [src: agent-evaluation-readiness-checklist]. 점수는 1~5 척도보다 **binary pass/fail**을 선호하라 — 인접 점수의 주관차를 없애고 더 작은 표본으로 유의성을 얻으며, 복잡 태스크는 여러 binary로 분해하면 된다 [src: agent-evaluation-readiness-checklist].

```python
# LLM-as-judge는 사람 선호에 '보정'해야 신뢰 가능
judge = build_judge(
    rubric=my_rubric,
    require_reasoning=True,          # 점수의 이유를 출력 -> 정확도 + 감사 가능
    few_shot=corrections_from_humans # 교정본을 few-shot으로 자동 누적
)
# 라벨 20+개로 시작, 운영급 신뢰엔 ~100개로 성장
# judge는 시간이 지나며 drift -> 정기 재보정
```

judge 보정은 라벨 20개 이상에서 시작해 운영급 신뢰를 위해 ~100개로 키우고, 출력에 reasoning을 포함시키며, drift 때문에 정기적으로 재보정해야 한다. 어떤 단일 judge도 모든 벤치마크에서 한결같이 신뢰되지는 않는다는 점도 보고됐다 [src: agent-evaluation-readiness-checklist]. judge 보정/few-shot 평가자의 정확한 설정 화면·필드명은 docs 캐싱이 필요한 discovery-only다.

## 결정 표 · Use-When / Avoid-When

| 결정 항목 | Use-When | Avoid-When |
|---|---|---|
| trace-level부터 시작 | 대부분의 팀, 신호/노력 비율 최대화 | 아키텍처가 안정적이고 특정 스텝만 디버깅할 때(→run-level) [src: agent-evaluation-readiness-checklist] |
| run-level(single-step) eval | tool 선택/유효 API call 검증 | tool 정의가 아직 바뀌는 중(평가가 깨짐) [src: agent-evaluation-readiness-checklist] |
| thread-level(multi-turn) | 다턴 대화·맥락 유지가 제품 핵심 | trace-level이 아직 견고하지 않을 때(나중에 층층이) [src: agent-evaluation-readiness-checklist] |
| code-based grader | 객관적 정답·포맷·실행 결과 | 유효하지만 예상 밖 포맷에 false-fail 위험 [src: agent-evaluation-readiness-checklist] |
| LLM-as-judge | 뉘앙스/rubric 기반 주관 평가 | 객관 태스크(불일치가 회귀를 가림), 보정 없이 사용 [src: agent-evaluation-readiness-checklist] |
| human grader | 보정·주관 기준·edge case | 비싸고 느려 스케일 어려움 [src: agent-evaluation-readiness-checklist] |
| binary pass/fail | 명확한 사고·빠른 반복·작은 표본 | (참고) LLM-judge 특정 상황에선 짧은 0~5 척도가 정렬↑일 수 있음(보고됨) [src: agent-evaluation-readiness-checklist] |
| capability→regression 승격 | 일관되게 높은 통과율 달성 후 | 통과율이 아직 불안정할 때 [src: agent-evaluation-readiness-checklist] |
| 새 eval 추가 | production에서 신경 쓰는 행동을 직접 측정 | 진척의 착시만 주는 무차별 추가 [src: agent-evaluation-readiness-checklist] |

guardrail과 evaluator를 혼동하지 마라. **guardrail**은 실행 중(사용자가 보기 전) 밀리초 안에 위험·오류 출력을 막는다(PII 탐지, format validation, safety filter). **evaluator**는 생성 후 비동기로 초~분 단위로 품질을 재고 회귀를 잡는다(LLM-judge 점수, trajectory 분석) [src: agent-evaluation-readiness-checklist]. 둘의 정본 분담은 inline runtime vs async quality다.

## Failure Modes & Troubleshooting

- **인프라를 에이전트 실패로 오진.** timeout·malformed API 응답·stale cache가 reasoning 실패로 위장한다. 데이터 파이프라인을 먼저 점검하라(보고된 사례: 단일 extraction 버그 수정으로 50%→73%) [src: agent-evaluation-readiness-checklist].
- **task failure와 evaluation failure 혼동.** grader가 timeout을 "잘못된 추론"으로 표시하면 신호가 오염된다. run status(complete/error/timeout)를 명시적으로 추적해 둘을 분리하라 [src: agent-evaluation-readiness-checklist].
- **불공정한 grader.** "fail"이 실은 grader가 예상 못 한 창의적 정답일 수 있다. 실패 트레이스를 수동 정독해 grader 공정성을 확인하라 [src: agent-evaluation-readiness-checklist].
- **정확한 경로를 강제.** "tool A→B→C 순서 필수" 같은 채점은 더 똑똑한 경로를 찾은 에이전트를 떨어뜨린다. 경로가 아니라 산출물을 채점하고, 점진적 진척엔 partial credit을 주라 [src: agent-evaluation-readiness-checklist].
- **trial 간 상태 누수.** trial 2가 trial 1의 산출물을 보면 결과가 독립이 아니다. coding 에이전트는 fresh container/VM, API 에이전트는 staging/mock, DB 에이전트는 snapshot/restore로 격리하라 [src: agent-evaluation-readiness-checklist].
- **비결정성 무시.** 모델 출력은 run마다 변한다. 다중 trial로 confidence interval을 계산한 뒤 개선을 선언하고, 필요 시 pass@k / pass^k를 쓰라. 95% 정확하지만 10배 느린 에이전트는 개선이 아닐 수 있으니 turns·token·latency·cost도 함께 추적하라 [src: agent-evaluation-readiness-checklist].
- **포화된 eval 갈아대기.** 통과율이 평탄해지고 같은 유형을 더 넣어도 새 실패가 안 나오면, 더 어려운 태스크·새 능력·다른 차원으로 진화시켜라 [src: agent-evaluation-readiness-checklist].
- **eval 비대화.** 모든 eval은 시스템에 압력을 준다. 무차별 추가는 진척의 착시를 만든다. production 행동을 직접 측정하는 것만 남기고 신호 없는 건 주기적으로 가지치기하라 [src: agent-evaluation-readiness-checklist].
- **off-the-shelf 지표 의존.** "helpfulness"·"coherence" 같은 일반 지표는 거짓 확신을 준다. 에러 분석에서 도출한 *내 실패 모드*를 잡는 custom evaluator만이 의미 있다 [src: agent-evaluation-readiness-checklist].

## Worked Example

가게 운영 에이전트가 "다음 주 화요일 오전 11시에 김사장님과 발주 미팅을 잡아줘"를 처리한다고 하자. 평가 준비를 순서대로 적용한다.

1. **수동 정독.** production 트레이스 30개를 읽으니, 에이전트가 "미팅을 잡았습니다!"라고 답했지만 실제 캘린더엔 이벤트가 없는 경우가 반복됐다. 이는 state change 실패다 [src: agent-evaluation-readiness-checklist].
2. **명확한 success criteria.** "미팅을 잘 잡아라"(모호) 대신 "지정 요일·시각(KST)에, 참석자=요청자+김사장, 제목에 '발주' 포함된 캘린더 이벤트가 *실제로 존재*해야 한다"로 못 박는다 [src: agent-evaluation-readiness-checklist].
3. **에러 분석.** 실패를 open coding하니 두 범주가 보인다 — (a) tool design 문제: `create_event`가 timezone을 옵션으로 둬 종종 UTC로 저장됨, (b) model 한계: "다음 주 화요일" 상대 날짜 해석 흔들림. (a)는 절대 timezone을 필수 파라미터로 만들어 구조적으로 실수를 막고, (b)는 few-shot 예시를 추가한다 [src: agent-evaluation-readiness-checklist].
4. **데이터셋.** reference solution이 있는 명확한 태스크를 만든다. **positive**(요청이 명확하면 잡아야 함)와 **negative**(시각이 누락된 모호 요청이면 *잡지 말고* 되물어야 함) 둘 다 넣는다. 모호 요청에도 잡아버리면 실패다 [src: agent-evaluation-readiness-checklist].
5. **grader.** "이벤트가 존재하고 필드가 맞는가"는 객관적이므로 code-based로 캘린더를 조회한다(텍스트 응답을 믿지 않는다). "사용자에게 공손히 확인했는가"만 LLM-judge로, 사람 라벨 20+개로 보정한다 [src: agent-evaluation-readiness-checklist].
6. **실행/격리.** 각 trial은 snapshot/restore된 테스트 캘린더에서 돈다(이전 trial 이벤트가 보이면 안 됨). 비결정성 때문에 태스크당 다중 trial로 통과율과 confidence interval을 본다 [src: agent-evaluation-readiness-checklist].
7. **승격.** timezone 수정 후 이 capability eval이 일관되게 ~100%를 유지하면 regression 스위트로 승격하고, CI에서 매 커밋마다 싼 code-based grader로 돌린다. 비싼 LLM-judge는 preview/production에 예약한다 [src: agent-evaluation-readiness-checklist].
8. **flywheel.** production에서 새 실패(예: 공휴일 처리)가 나오면 에러 분석으로 돌려보내 데이터셋·평가를 키운다. 이것이 시간이 갈수록 에이전트를 낫게 만드는 바퀴다 [src: agent-evaluation-readiness-checklist].

이 예시는 본 핸드북의 "(사례)는 EVIDENCE 전용" 원칙을 따른다 — 위 캘린더 동작은 제품 normative API가 아니라 평가 패턴을 보이기 위한 예시다. 도메인 권한·격리·룰엔진의 실제 강제는 프롬프트가 아니라 코드/테스트가 한다(본 레포 SPEC §5.1).

## 근거 (Sources)
- [src: agent-evaluation-readiness-checklist]
