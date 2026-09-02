```json
{
  "id": "HB-25-harness-profiles-tuning",
  "title": "Harness Profiles: 모델별 튜닝으로 open-weight production화",
  "status": "stub",
  "depth_tier": "standard",
  "part": "PART-03",
  "chapter": "CH-25",
  "topic_tags": [
    "model_gateway"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/tuning-deep-agents-different-models/article.md",
      "url": "https://www.langchain.com/blog/tuning-deep-agents-different-models",
      "title": "tuning-deep-agents-different-models",
      "evidence_role": "pattern",
      "line_or_section": "article"
    },
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/deep-agents-0-6/article.md",
      "url": "https://www.langchain.com/blog/deep-agents-0-6",
      "title": "deep-agents-0-6",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# Harness Profiles: 모델별 튜닝으로 open-weight production화

같은 모델이라도 **하네스(harness)** — 즉 모델을 감싸는 base system prompt, 도구 집합과 그 description, 그리고 각 턴을 가공하는 middleware — 가 무엇이냐에 따라 성능이 크게 달라진다. 단일 범용 하네스 하나로 모든 모델 패밀리를 최적으로 다루는 것은 불가능하며, deepagents는 이 변동분을 **harness profile**이라는 모델별 선언적 override 단위로 분리해 버전·diff·교체 가능한 1급 추상으로 만든다 [src: tuning-deep-agents-different-models]. 이 챕터는 profile이 왜 필요한지(특히 Kimi·Qwen·DeepSeek 같은 open-weight 모델을 production에 올리는 맥락), 어떤 부분을 override하는지, 어떻게 등록·운영하는지를 다룬다.

## 핵심 개념 (Mental Model)

핵심 통찰은 단순하다. 모델은 서로 다른 tool-calling format과 prompt convention으로 post-train된다. 그런데 대부분의 하네스는 그 저자가 기준으로 삼은 닫힌 모델 하나에 맞춰 튜닝되어 있다. 다른 모델을 차갑게(cold) 끼워 넣으면 모델이 "하네스가 못 알아듣는 방언(dialect)"을 말하게 되어, 실제 능력의 일부만 발휘된다 [src: deep-agents-0-6]. 즉 점수가 낮은 이유가 모델 자체가 아니라 모델과 하네스 사이의 인터페이스 불일치인 경우가 많다.

이 격차는 측정 가능할 만큼 크다. 보고된 결과(reported)로, 하네스 레이어 변경만으로 `gpt-5.2-codex`가 Terminal-Bench 2.0에서 52.8% → 66.5%(Top 30 → Top 5)로 올랐고, tau2-bench에서 `gpt-5.3-codex`는 20%, `opus-4.7`은 10% 향상되었으며, tau2-bench 전반에서 prompt와 middleware만으로 10~20점이 움직인다 [src: deep-agents-0-6]. 모델을 바꾸지 않고서다.

profile이 override하는 표면은 모델별로 변하는 부분들이다: system prompt의 prefix/suffix, 도구의 포함 여부와 이름(naming), middleware 선택, subagent 설정, 그리고 skills [src: tuning-deep-agents-different-models]. 무엇을 어떻게 바꿀지는 각 모델 패밀리의 prompting guide에서 가져온다. 예컨대 Codex 계열은 `apply_patch`·`shell_command` 같은 특정 도구 구현·이름을 권장하고, Claude 계열은 다른 convention을 강조한다 [src: tuning-deep-agents-different-models].

여기서 결정적인 운영상 장점은 **call site가 바뀌지 않는다는 것**이다. profile을 모델/provider에 등록(또는 YAML에서 load)해 두면 `create_deep_agent`가 모델을 swap할 때 알아서 적응한다 [src: tuning-deep-agents-different-models]. 덕분에 profile을 diff·version·교체할 수 있고, 한 모델에 들인 튜닝 노력이 다음으로 이월된다 [src: deep-agents-0-6]. 모델 게이트웨이 관점에서는, 모델 선택과 하네스 튜닝을 분리해 둔 덕에 비용·성능 트레이드오프를 모델 단위로 갈아끼울 수 있다. 정확한 field surface·merge semantics·plugin packaging의 시그니처는 공식 docs 캐싱 필요(discovery-only)다.

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TB
    CALL["create_deep_agent(model=..., tools, system_prompt)\n(call site 불변)"]
    REG["Profile Registry\n(register_harness_profile / YAML load)"]
    RESOLVE{"model 식별자로\nprofile 매칭"}
    BASE["Base Harness\n(범용 prompt/tools/middleware)"]
    PROF["Harness Profile (override layer)\n- system_prompt prefix/suffix\n- tool 포함/이름 (apply_patch, shell_command)\n- middleware 선택 (excluded_*)\n- subagent 설정\n- skills"]
    MERGE["Merged Harness\n= Base ⊕ Profile"]
    MODEL["대상 모델\n(OpenAI / Anthropic / Google /\nKimi / Qwen / DeepSeek ...)"]

    CALL --> RESOLVE
    REG --> RESOLVE
    RESOLVE -->|일치 profile 있음| PROF
    RESOLVE -->|없음| BASE
    BASE --> MERGE
    PROF --> MERGE
    MERGE --> MODEL
```

ASCII 보강 — profile이 base 위에 얹히는 레이어 구조:

```
        ┌─────────────────────────────────────┐
        │  Harness Profile (model-specific)    │  ← override only the deltas
        │   prompt suffix · tool aliasing ·    │
        │   excluded_tools/middleware · skills │
        ├─────────────────────────────────────┤
        │  Base Deep Agents Harness            │  ← generic defaults
        │   base prompt · default tools · mw   │
        └─────────────────────────────────────┘
                         │
                         ▼
                   selected model
```

## 코드 워크스루 (annotated)

먼저 가장 흔한 경로: profile을 명시적으로 register하지 않고 그냥 모델만 지정하는 경우. deepagents는 OpenAI·Anthropic·Google에 대한 built-in profile을 기본 제공하므로, 지원 모델이면 profile이 자동 적용된다.

```python
agent = create_deep_agent(
    model="google_genai:gemini-3.1-pro-preview",
    tools=[internet_search],
    system_prompt=research_instructions,
)
```

위 호출은 평범한 agent 생성처럼 보이지만, 지원 모델에 대해서는 built-in profile이 자동으로 적용된다는 점이 핵심이다 — call site에는 profile 흔적이 없다 [src: tuning-deep-agents-different-models].

다음은 자신만의 profile을 코드로 등록하는 경우. 모델/provider 식별자를 키로, override 묶음을 값으로 register한다.

```python
from deepagents import (
    HarnessProfile,
    register_harness_profile,
)

register_harness_profile(
    "openai:gpt-5.4",
    HarnessProfile(
        system_prompt_suffix="Respond in under 100 words.",
        excluded_tools={"execute"},
        excluded_middleware={"SummarizationMiddleware"},
    ),
)
```

`HarnessProfile`은 system prompt suffix를 덧붙이고, 특정 도구(`execute`)와 특정 middleware(`SummarizationMiddleware`)를 제외하는 식의 override를 선언한다 [src: tuning-deep-agents-different-models]. 이런 override 묶음이 곧 "이 모델에는 이렇게 말하라"는 방언 번역기다. 다만 `HarnessProfile`의 전체 필드 목록과 정확한 타입 시그니처는 공식 docs 캐싱 필요(discovery-only)다.

운영 친화적인 대안은 YAML로 선언하는 것이다. prompt·도구 제외·middleware 제외·subagent 토글을 한 파일에 담아 버전 관리한다.

```yaml
# openai.yaml
base_system_prompt: You are helpful.
system_prompt_suffix: Respond briefly.
excluded_tools:
  - execute
  - grep
excluded_middleware:
  - SummarizationMiddleware
  - my_pkg.middleware:TelemetryMiddleware
general_purpose_subagent:
  enabled: false
```

YAML profile은 `base_system_prompt`/`system_prompt_suffix`로 프롬프트를, `excluded_tools`/`excluded_middleware`로 도구·미들웨어 제외를, `general_purpose_subagent.enabled`로 subagent 구성을 제어한다 [src: tuning-deep-agents-different-models]. middleware는 `my_pkg.middleware:TelemetryMiddleware`처럼 dotted-path로 외부 패키지 것을 지목할 수 있다는 점에 주목하라. 이 YAML이 profile을 코드 배포와 분리해 "운영 산출물"로 버전·리뷰·태깅하게 해 준다.

Codex 계열 profile에서 실제로 적용한 변경의 성격은 두 갈래다: (1) 도구 변경 — deepagents의 기본 `edit_file` 구현을 권장 도구 `apply_patch`로 override하고, `execute` 도구 이름을 `shell_command`로 alias, (2) 프롬프트 변경 — tool calling·planning 위주, 예컨대 "도구 호출 전에 필요한 모든 파일·자원을 먼저 정하고 독립 작업은 병렬 tool call로 묶어라"는 지시 [src: tuning-deep-agents-different-models]. Opus 계열은 도구 사용·planning에 집중한 프롬프트 변경이 주였고, tool 결과를 받은 뒤 품질을 반성하라(`tool_result_reflection`), 파일·테스트·심볼 상태는 기억이 아니라 도구로 직접 관찰하라(`tool_usage`)는 식의 블록을 추가했다 [src: tuning-deep-agents-different-models].

## 결정 표 · Use-When / Avoid-When

| 상황 | Use harness profile | Avoid / 대안 |
| --- | --- | --- |
| open-weight 모델(Kimi K2.6, GLM 5.1, DeepSeek V4)을 production에 올려 비용 절감을 노린다 | ✅ profile로 방언을 맞춰야 실제 능력이 나온다. 보고된 결과로 20×+ 저비용이 viable해진다 [src: deep-agents-0-6] | profile 없이 cold drop → 능력의 일부만 발휘 [src: deep-agents-0-6] |
| 같은 코드베이스에서 여러 모델을 A/B로 비교 | ✅ profile을 diff·version·swap하며 동일 call site로 비교 [src: deep-agents-0-6] | call site마다 prompt를 하드코딩 → 비교 불가·드리프트 |
| 모델 패밀리별 prompting guide가 명확히 다르다(Codex vs Claude) | ✅ 가이드를 profile로 옮겨 도구 이름·프롬프트를 패밀리별 최적화 [src: tuning-deep-agents-different-models] | 단일 범용 프롬프트 고수 → 어느 모델에도 최적 아님 [src: tuning-deep-agents-different-models] |
| frontier 모델 하나만, 단순 단발 작업 | ⚠️ 기본 harness/built-in profile로 충분할 수 있음 | 과도한 profile 분기로 운영 복잡도만 증가 |
| 정확한 field·merge 규칙·plugin packaging이 필요 | — | 공식 Profiles docs 캐싱(discovery-only) 후 진행 |

추가 휴리스틱: profile 변경은 "모델을 안 바꾸고 점수를 올리는" 가장 싼 레버다. tau2-bench 전반에서 prompt·middleware만으로 10~20점이 움직이므로(보고된 결과), 모델 교체 전에 profile부터 튜닝하는 편이 비용 효율적이다 [src: deep-agents-0-6].

## Failure Modes & Troubleshooting

- **Cold-drop 저성능.** open-weight 모델을 profile 없이 넣었을 때 점수가 frontier 대비 크게 낮다면, 모델 한계가 아니라 tool-calling format·prompt convention 불일치일 가능성이 높다. 먼저 해당 패밀리 profile(또는 직접 작성한 profile)을 적용해 본다 [src: deep-agents-0-6].
- **도구 이름 불일치.** 모델이 특정 도구 이름·구현(예: Codex의 `apply_patch`/`shell_command`)을 기대하는데 하네스가 기본 `edit_file`/`execute`를 노출하면 도구 호출이 어긋난다. profile에서 도구를 override·alias 한다 [src: tuning-deep-agents-different-models].
- **불필요한 middleware 간섭.** 모델별로 도움이 안 되거나 토큰을 낭비하는 middleware(예: 요약 middleware)는 `excluded_middleware`로 제외한다. 외부 패키지 middleware는 dotted-path로 지목해야 정확히 빠진다 [src: tuning-deep-agents-different-models].
- **call site 드리프트.** 모델마다 prompt를 호출부에 하드코딩하면 비교·롤백이 불가능해진다. profile로 분리해 call site를 불변으로 유지하라 [src: tuning-deep-agents-different-models].
- **profile이 적용 안 됨.** 모델 식별자(provider 접두 포함, 예: `openai:gpt-5.4`)가 register 키와 정확히 매칭되는지 확인한다. 매칭 실패 시 base harness로 떨어진다 [src: tuning-deep-agents-different-models]. 정확한 매칭·merge 우선순위 규칙은 공식 docs 캐싱 필요(discovery-only).
- **long-context에서 체크포인트 비대.** profile 튜닝과 별개로, 장시간 실행에서 checkpoint 저장이 폭증하면 storage·write 병목이 생긴다. 이 문제의 정본은 durable execution/`DeltaChannel` 쪽이다 — CH-11(durable execution), CH-12(streaming/DeltaChannel) 참조.

## Worked Example

상황: 내부 비용 절감을 위해 기존 frontier 모델 agent를 open-weight `GLM-5`로 옮기되, call site는 건드리지 않고 성능을 회복시키고 싶다.

1. **베이스라인 측정.** 모델만 open-weight로 바꿔 cold-drop 상태에서 점수를 잰다. 보통 frontier 대비 일부만 나오는데, 이는 모델이 하네스가 못 알아듣는 방언을 말하기 때문이다 [src: deep-agents-0-6].

2. **profile 작성.** 해당 모델 패밀리의 prompting guide를 근거로 override를 모은다. 도구 이름이 어긋나면 alias·override, 도움 안 되는 middleware는 제외, planning·tool-usage 지침을 prompt suffix로 추가한다. YAML로 선언해 버전 관리한다 [src: tuning-deep-agents-different-models].

```yaml
# glm5.yaml
system_prompt_suffix: |
  Before any tool call, decide ALL files and resources you will need.
  Read files before describing them. Run tests before claiming they pass.
excluded_middleware:
  - SummarizationMiddleware
```

위 suffix는 Codex/Opus 가이드에서 본 "기억이 아니라 도구로 상태를 직접 관찰" 원칙과 "독립 작업 병렬화" 원칙을 옮긴 것으로, prompt만으로 점수를 끌어올리는 전형적 레버다 [src: tuning-deep-agents-different-models].

3. **등록 후 동일 call site로 실행.** profile을 모델 식별자에 등록하면 `create_deep_agent(model="baseten:zai-org/GLM-5", ...)` 같은 호출이 그대로 적응한다. 코드 변경 없이 하네스만 바뀐다 [src: tuning-deep-agents-different-models].

4. **interpreter로 보강(선택).** open-weight 모델은 Anthropic이 대중화한 Programmatic Tool Calling을 API 차원으로 갖지 못할 수 있는데, interpreter(`REPLMiddleware`)를 middleware로 추가하면 어떤 모델에서도 PTC 패턴(코드로 도구를 호출, 중간 결과를 runtime state에 보관, 노이즈 필터 후 관련 컨텍스트만 모델로 반환)을 구현할 수 있다 [src: deep-agents-0-6]. 이는 round-trip과 토큰 소모를 줄여 저비용 모델의 경제성을 더 키운다. interpreter '런타임 메커니즘'의 상세는 Part 3 내 해당 챕터 참조.

5. **재측정·이월.** profile 적용 후 다시 점수를 재고, 개선분을 확인한다. 보고된 결과로 prompt·middleware만으로 10~20점 이동이 가능하므로, 이 단계에서 viable 여부가 갈린다. 만족스러우면 profile을 PR로 공유하거나 entry point plugin으로 배포해 재사용한다 [src: deep-agents-0-6].

결과적으로, "모델 선택"과 "하네스 튜닝"이 분리되어 — 모델은 비용으로 고르고, 성능은 profile로 회복한다. 이것이 open-weight production화의 핵심 운영 루프다.

## 근거 (Sources)
- [src: tuning-deep-agents-different-models]
- [src: deep-agents-0-6]
