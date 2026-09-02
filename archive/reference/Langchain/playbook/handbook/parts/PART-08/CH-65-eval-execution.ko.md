```json
{
  "id": "HB-65-eval-execution",
  "title": "eval 실행과 반복: offline/online/ad-hoc, 다중 trial, 효율 지표",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-08",
  "chapter": "CH-65",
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
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-we-build-evals-for-deep-agents/article.md",
      "url": "https://www.langchain.com/blog/how-we-build-evals-for-deep-agents",
      "title": "how-we-build-evals-for-deep-agents",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# eval 실행과 반복: offline/online/ad-hoc, 다중 trial, 효율 지표

dataset과 grader를 만드는 일(Part 8의 앞 챕터들)이 "무엇으로 채점하느냐"라면, 이 챕터는 "그 채점을 어떻게 돌리고, 결과를 어떻게 믿고, 무엇을 다음 사이클로 되먹이느냐"를 다룬다. 핵심 긴장은 단순하다. 에이전트는 비결정적이고, grader도 틀릴 수 있으며, "정확한데 비효율적인" 실행이 무수히 존재한다. 따라서 실행 단계는 단발 점수가 아니라 **반복 가능한 실험(experiment)**으로 설계되어야 한다. eval 메커니즘의 정본은 Part 8이며, 이 챕터는 그 안에서 "실행과 반복(loop)" 슬라이스를 책임진다. (durable execution/checkpoint는 CH-11, streaming은 CH-12, Skills 평가는 CH-82를 cross-ref.)

## 핵심 개념 (Mental Model)

세 가지 시점(timing)을 분리하는 것이 출발점이다. **offline**은 큐레이션된 dataset으로 배포 전(pre-deployment)에 돌리는 통제된 실험이고, **online**은 production 트래픽의 실제 trace 위에서 연속적으로 도는 평가이며, **ad-hoc**은 수집된 trace를 탐색적으로 분석해 예상하지 못한 패턴을 발견하는 작업이다. 셋은 경쟁 관계가 아니라 보완 관계이며 모두 써야 한다 [src: agent-evaluation-readiness-checklist]. 대부분의 반복 작업은 offline에서 일어나고, online/ad-hoc은 에이전트가 production에 도달한 뒤 "내가 몰랐던 실패"를 메우는 역할이다 [src: agent-evaluation-readiness-checklist].

두 번째 축은 **비결정성에 대한 방어**다. 모델 출력은 실행마다 달라지므로 task당 단발 실행은 노이즈다. 비용이 허락하는 한 task를 여러 번 반복(repetition)하고, 개선을 선언하기 전에 신뢰구간(confidence interval)을 계산해야 한다. 제품 요구에 따라 pass@k(k번 중 한 번이라도 성공)나 pass^k(k번 모두 성공) 같은 지표를 골라 쓴다 [src: agent-evaluation-readiness-checklist]. 또한 각 trial은 **격리된 깨끗한 환경**에서 돌아야 한다. trial 2가 trial 1의 산출물을 볼 수 있으면 결과가 독립적이지 않다 — 코딩 에이전트는 신선한 컨테이너/VM, API 에이전트는 staging/mock, DB 에이전트는 trial 간 snapshot·restore가 필요하다 [src: agent-evaluation-readiness-checklist].

세 번째 축은 **품질과 효율의 분리**다. 모델 선택은 먼저 correctness로 거르고, 그 바를 통과한 모델들 사이에서 efficiency로 비교한다 [src: how-we-build-evals-for-deep-agents]. 효율의 기준점은 **ideal trajectory** — "불필요한 행동 없이 올바른 결과를 내는 단계 시퀀스"라는 primitive다 [src: how-we-build-evals-for-deep-agents]. 이걸 분모로 삼아 step ratio, tool call ratio, latency ratio를 잰다. 중요한 점: 이는 "경로가 아니라 결과를 채점하라"와 충돌하지 않는다. ideal trajectory는 correctness가 아니라 efficiency를 재는 것이라, 창의적 경로를 택한 에이전트도 여전히 통과시키되 "더 오래 걸렸는지"만 본다 [src: agent-evaluation-readiness-checklist].

마지막으로 **task failure(에이전트가 틀림)와 evaluation failure(grader가 틀림)를 절대 섞지 않는다**. run status(complete/error/timeout)를 명시적으로 추적해야 timeout을 "추론 오류"로 오염시키지 않는다 [src: agent-evaluation-readiness-checklist].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    subgraph OFFLINE["offline (pre-deploy)"]
      DS[curated dataset] --> RUN[N trials / task]
      RUN --> M{metrics}
      M -->|correctness| C[pass/fail]
      M -->|efficiency| E[step/tool/latency ratio]
      C --> CI[confidence interval]
    end
    subgraph GATE["CI/CD quality gate"]
      CI --> CHEAP[cheap code-based graders]
      CHEAP -->|pass| PREVIEW[preview deploy]
      PREVIEW --> JUDGE[LLM-as-judge online evals]
      JUDGE -->|all gates pass| PROD[promote to prod]
      JUDGE -->|fail| AQ[annotation queue + alert]
    end
    subgraph PROD_LOOP["online + ad-hoc"]
      PROD --> TRACES[production traces]
      TRACES --> ONLINE[online evals]
      TRACES --> ADHOC[ad-hoc trace exploration]
      ONLINE --> FB[failures + user feedback]
      ADHOC --> FB
    end
    FB -.flywheel.-> DS
```

ASCII로 본 핵심 루프(품질→효율 게이팅):

```
correctness bar ──┬── model A: PASS ──┐
                  ├── model B: PASS ──┼──> efficiency compare (ratios) ──> pick
                  └── model C: FAIL ──┘        (lower ratio = better)
```

## 코드 워크스루 (annotated)

Deep Agents 팀은 pytest + GitHub Actions로 eval을 CI에서 돌려, 변경이 깨끗하고 재현 가능한 환경에서 실행되게 한다. 각 eval은 주어진 모델로 Deep Agent 인스턴스를 만들고 task를 먹인 뒤 correctness와 efficiency 지표를 계산한다. tag로 부분집합만 실행해 비용을 아끼고 표적 실험을 한다 — 아래 명령은 그 패턴을 보여준다 [src: how-we-build-evals-for-deep-agents].

```bash
export LANGSMITH_API_KEY="lsv2_..."
uv run pytest tests/evals \
  --eval-category file_operations \
  --eval-category tool_use \
  --model baseten:nvidia/zai-org/GLM-5
```

위 CLI 플래그(`--eval-category`, `--model`)와 카테고리 토큰은 Deep Agents 레포에서 보고된 형태이며, **정확한 시그니처/플래그 집합은 공식 docs 캐싱이 필요(discovery-only)**하다. 이 챕터의 근거는 "패턴"이지 normative API가 아니다. 패턴의 골자는 (1) eval = 모델 인스턴스화 + task 주입 + 지표 계산, (2) 카테고리 tag로 표적 실행이라는 두 가지다 [src: how-we-build-evals-for-deep-agents].

효율 지표 계산은 ideal trajectory를 분모로 쓰는 단순 비율이다. 아래는 article의 worked 수치(6 step / 5 tool call / 14s vs ideal 4/4/8s)를 그대로 재현한 의사코드다. 이 수치 매핑과 "solve rate = 기대 step 수 / 관측 latency, 미해결 시 0" 정의는 article에서 보고된 것이다 [src: how-we-build-evals-for-deep-agents].

```python
def score(observed, ideal):
    return {
        "correctness":  1 if observed.solved else 0,
        "step_ratio":   observed.steps     / ideal.steps,     # 6/4 = 1.5
        "tool_ratio":   observed.tool_calls / ideal.tool_calls, # 5/4 = 1.25
        "latency_ratio": observed.latency  / ideal.latency,   # 14/8 = 1.75
        "solve_rate":   (ideal.steps / observed.latency) if observed.solved else 0.0,
    }
```

여기서 step/tool/latency ratio는 "낮을수록 좋음", solve rate는 "높을수록 좋음"이며, correctness가 0이면 solve rate도 0으로 떨어뜨려 "빠르지만 틀린" 실행이 점수를 얻지 못하게 한다 [src: how-we-build-evals-for-deep-agents].

다중 trial과 신뢰구간의 골격은 다음과 같다. 단발 벤치마크는 노이즈이므로 반복 후 구간을 본다는 원칙을 코드로 옮긴 것이다 [src: agent-evaluation-readiness-checklist].

```python
def run_task(task, k=5):
    results = [run_in_isolated_env(task) for _ in range(k)]  # 각 trial은 격리
    pass_at_k = any(r.solved for r in results)
    pass_pow_k = all(r.solved for r in results)
    mean = sum(r.solved for r in results) / k
    return pass_at_k, pass_pow_k, mean  # CI는 mean 위에서 별도 계산
```

`run_in_isolated_env`가 trial마다 새 컨테이너/snapshot을 강제한다는 점이 핵심이다 — 공유 상태가 새면 독립성이 깨진다 [src: agent-evaluation-readiness-checklist].

## 결정 표 · Use-When / Avoid-When

| 선택지 | Use-When | Avoid-When |
| --- | --- | --- |
| **offline eval** | 배포 전 변경 검증, dataset 위 통제 실험, 반복 개선 | production에서만 드러나는 미지의 실패를 잡으려 할 때(부적합) [src: agent-evaluation-readiness-checklist] |
| **online eval** | 실시간 트래픽에서 안전성/포맷/품질 휴리스틱 상시 감시 | 아직 dataset도 없고 핵심 task 신호조차 없는 초기 [src: agent-evaluation-readiness-checklist] |
| **ad-hoc 탐색** | 예상 못 한 패턴·놀라운 사용자 행동 발견 | 회귀 게이트로 재현성이 필요한 자리(자동 pass/fail이 맞음) [src: agent-evaluation-readiness-checklist] |
| **다중 trial(pass@k/pass^k)** | 비결정적 에이전트, 개선 선언 전 통계적 확신 필요 | 비용이 금지적이고 task가 사실상 결정적일 때 [src: agent-evaluation-readiness-checklist] |
| **효율 지표(ratio)** | correctness 바를 통과한 모델들 간 latency·cost 트레이드오프 비교 | 아직 정확도조차 못 넘은 모델 비교(먼저 correctness) [src: how-we-build-evals-for-deep-agents] |
| **cheap code-based grader in CI** | 매 커밋, 빠르고 객관적인 검증 | 의미적·주관적 품질 판단(이때만 LLM-as-judge를 preview/prod에) [src: agent-evaluation-readiness-checklist] |
| **capability→regression 승격** | 꾸준히 높은 pass rate를 달성한 능력을 "여전히 되나" 가드로 전환 | pass rate가 아직 낮아 등반 중인 능력(capability로 유지) [src: agent-evaluation-readiness-checklist] |

CI/CD 게이트의 보고된 흐름은: 코드/프롬프트 변경 트리거 → offline eval(싸고 빠른 grader) → 통과 시 preview 배포 → preview에서 online eval(LLM-as-judge) → 모든 게이트 통과 시에만 prod 승격, 실패 trace는 annotation queue로 라우팅하고 팀에 알림이다 [src: agent-evaluation-readiness-checklist].

## Failure Modes & Troubleshooting

- **단발 실행으로 개선을 선언**: 비결정성 때문에 우연한 green을 "개선"으로 오독. 처방 — 여러 repetition 후 신뢰구간으로 판단, 필요 시 pass@k/pass^k [src: agent-evaluation-readiness-checklist].
- **trial 간 상태 누수**: trial 1의 파일/DB row를 trial 2가 봐서 독립성 붕괴. 처방 — fresh container, staging/mock, snapshot·restore로 격리 [src: agent-evaluation-readiness-checklist].
- **task failure를 evaluation failure로 오염**: timeout/error를 grader가 "추론 오류"로 채점. 처방 — run status(complete/error/timeout)를 명시 추적해 분리 [src: agent-evaluation-readiness-checklist].
- **grader 불공정(창의적 정답을 fail)**: "failed" task가 사실 grader가 예상 못 한 유효 해법. 처방 — 실패 eval의 trace를 수동 리뷰해 grader 공정성 검증 [src: agent-evaluation-readiness-checklist].
- **효율을 correctness로 착각**: ideal trajectory 위반을 오답으로 처리. 처방 — ratio는 efficiency 신호일 뿐, 결과가 맞으면 통과시키되 "더 걸렸음"만 기록 [src: agent-evaluation-readiness-checklist].
- **eval suite 비대화**: 수백 개를 무작정 추가해 "개선의 착시". 처방 — production 행동을 직접 재는 eval만 유지하고 신호 없는 것은 주기적으로 prune. more evals ≠ better agents [src: how-we-build-evals-for-deep-agents].
- **pass rate 정체를 못 알아챔**: 같은 유형 task를 더 넣어도 새 실패가 안 나옴. 처방 — 더 어려운 task·새 능력·다른 차원으로 suite를 진화 [src: agent-evaluation-readiness-checklist].
- **인프라 이슈를 에이전트 탓으로**: 추출 버그 하나가 벤치마크를 50%→73%로 움직인 보고 사례처럼, timeout·malformed 응답·stale cache가 추론 실패로 위장. 처방 — 데이터 파이프라인부터 의심 [src: agent-evaluation-readiness-checklist].

## Worked Example

내 가게 매니저의 "재고 보충 발주" 에이전트를 예로 들자. 능력 eval은 `tool_use`·`retrieval` 카테고리로 tag하고, 각 eval에 "어떤 능력을 재는지"를 설명하는 docstring을 달아 자기문서화하며, tag로 표적 실행이 되게 한다 [src: how-we-build-evals-for-deep-agents].

ideal trajectory: 사용자 해석 → 매장 재고 조회 → 공급사 가격 조회 → 발주 1건 생성 = **4 step, 4 tool call, ~8초**. 어떤 모델이 같은 발주를 6 step, 5 tool call, 14초에 끝냈다면(불필요한 조회 1회, 병렬화 실패) correctness=1, step_ratio=1.5, tool_ratio=1.25, latency_ratio=1.75, solve rate=4/14≈0.29로 채점된다 — 보고된 수치 매핑과 동일한 구조다 [src: how-we-build-evals-for-deep-agents].

운영 절차: (1) 각 task를 격리 환경에서 k회 반복, mean에 신뢰구간을 붙인다 [src: agent-evaluation-readiness-checklist]. (2) CI에서 매 PR마다 cheap code-based grader(발주 row가 실제로 생성됐는지 DB 조회 = state change 검증)를 돌린다. 단순히 "발주 완료!"라는 응답이 아니라 실제 상태를 확인해야 한다 [src: agent-evaluation-readiness-checklist]. (3) preview에서 LLM-as-judge로 "공급사 선택 사유가 타당한가" 같은 의미 판단을 본다 [src: agent-evaluation-readiness-checklist]. (4) prod 승격 후 online eval로 실트래픽을 감시하고, ad-hoc으로 "예상 못 한 공휴일 발주 폭주" 같은 패턴을 탐색한다 [src: agent-evaluation-readiness-checklist]. (5) production 실패와 사용자 피드백을 dataset·error analysis·eval 개선으로 되먹이는 flywheel을 돌린다 — 이게 시간이 갈수록 에이전트를 낫게 만드는 바퀴다 [src: agent-evaluation-readiness-checklist].

승격 규칙: "발주 row 생성" 능력 eval이 꾸준히 ~100%에 가까워지면 regression suite로 승격해 "여전히 되나"를 가드하고, 새 능력(예: 다공급사 비교 발주)은 낮은 pass rate의 capability eval로 시작해 등반한다 [src: agent-evaluation-readiness-checklist]. 모델 교체 결정도 같은 순서다: 먼저 correctness 바를 통과한 후보를 추리고, 그중 step/tool/latency ratio로 효율을 비교해 고른다 [src: how-we-build-evals-for-deep-agents]. capability↔regression의 정책적 분리와 promotion 게이트의 정본은 Part 8 내 eval_promotion 챕터들과 정합한다.

## 근거 (Sources)
- [src: agent-evaluation-readiness-checklist] — offline/online/ad-hoc 구분, 다중 trial(pass@k/pass^k)·신뢰구간, trial 격리, task vs evaluation failure, CI/CD 품질 게이트, capability→regression 승격, flywheel, "결과를 채점/효율은 별개" 원칙.
- [src: how-we-build-evals-for-deep-agents] — pytest+CI 실행 패턴, category tag 표적 실행, ideal trajectory primitive, correctness→efficiency 순서, step/tool/latency ratio·solve rate 정의와 worked 수치, more evals ≠ better agents.
