```json
{
  "id": "HB-16-production-self-healing",
  "title": "(부록) 프로덕션 Self-Healing 루프: 회귀탐지→Poisson 게이트→트리아지→자동 PR",
  "status": "stub",
  "depth_tier": "appendix",
  "part": "PART-02",
  "chapter": "CH-16",
  "topic_tags": [
    "eval_promotion"
  ],
  "local_contract_refs": [],
  "source_refs": [
    {
      "source_type": "langchain_blog_2026",
      "source_status": "local_full_content",
      "local_path": "reference/Langchain/articles/how-my-agents-self-heal-in-production/article.md",
      "url": "https://www.langchain.com/blog/how-my-agents-self-heal-in-production",
      "title": "how-my-agents-self-heal-in-production",
      "evidence_role": "pattern",
      "line_or_section": "article"
    }
  ],
  "generated_at": "2026-06-19T00:18:06.258259+00:00",
  "generator_version": "langchain-playbook-tools/0.1.0"
}
```

# (부록) 프로덕션 Self-Healing 루프: 회귀탐지→Poisson 게이트→트리아지→자동 PR

코딩 에이전트 시대에 "배포(ship)"의 어려움은 코드를 내보내는 것이 아니라 그 이후에 있다. 마지막 배포가 무언가를 망가뜨렸는지 판단하고, 원인을 조사하고, 사용자가 알아차리기 전에 고치는 일 — 이것이 진짜 비용이다. 이 부록 챕터는 한 에이전트 배포 파이프라인이 "배포하고 떠나도, 회귀가 생기면 시스템이 스스로 잡아내고 루프를 닫는다"는 목표를 어떻게 구현했는지를 패턴으로 분해한다. 핵심은 네 단계의 결합이다: 배포 직후의 회귀탐지(regression detection), 통계적 게이트(Poisson test), 인과 트리아지(triage agent), 그리고 자동 PR(coding agent). 이 챕터는 메커니즘의 정본이 아니라 운영 아키텍처 패턴의 EVIDENCE이며, 정확한 API/시그니처는 discovery-only로 표시한다.

## 핵심 개념 (Mental Model)

self-healing 루프의 본질은 "deploy → monitor → triage → fix"를 사람 개입 없이 닫는 것이다 [src: how-my-agents-self-heal-in-production]. 이 패턴이 풀어야 하는 어려운 문제는 회귀를 잡는 것 자체가 아니라, **신호 대 잡음(signal-to-noise)** 문제다. 프로덕션 시스템은 항상 배경 오류율(background error rate)을 갖는다 — 네트워크 타임아웃, 서드파티 API 문제, 일시적 실패. "내 마지막 배포가 무언가를 깨뜨렸나?"에 답하려면 *내 변경이 유발한 오류*를 *원래 있던 잡음*에서 분리해야 한다 [src: how-my-agents-self-heal-in-production].

이를 위해 파이프라인은 **두 개의 분리된 경로(two paths)**를 둔다 [src: how-my-agents-self-heal-in-production]:

1. **빌드 실패 경로 (build failure)** — 즉각적이고 결정론적이다. Docker 이미지가 빌드되지 않으면 그 원인은 거의 항상 가장 최근 변경이다. 따라서 좁은 diff(last commit to main)와 에러 로그만으로 코딩 에이전트가 행동하기에 충분한 컨텍스트가 된다 [src: how-my-agents-self-heal-in-production].
2. **서버측 회귀 경로 (server-side regression)** — 윈도우(window)에 걸친 확률적 판단이 필요하다. 여기에 Poisson 게이트와 트리아지 에이전트가 들어간다 [src: how-my-agents-self-heal-in-production].

두 번째 경로의 멘탈 모델은 "**여러 겹의 게이트(layered gates)**"다. 통계 테스트 하나로는 "우리 코드 변경 때문에 스파이크가 났다"와 "서드파티 API가 죽어서 스파이크가 났다"를 구분할 수 없다 — 서버 오류는 독립적(independent)이지 않을 수 있고, 트래픽 스파이크나 API 장애는 상관된 실패(correlated failures)를 만들어 독립성 가정을 위반하기 때문이다 [src: how-my-agents-self-heal-in-production]. 그래서 통계 게이트는 "후보를 좁히는" 1차 필터일 뿐이고, 인과성 판단은 LLM 기반 트리아지 에이전트가 맡는다. 마지막으로 코딩 에이전트는 "변경하고 싶어하는" 경향이 있으므로, 트리아지가 green-light를 줄 때까지 코딩 에이전트에게 오류를 직접 먹이지 않는다 — 이것이 false positive와 환각적 인과 사슬(hallucinated causal chain)을 막는 핵심 설계다 [src: how-my-agents-self-heal-in-production].

요약하면 멘탈 모델은: **결정론적 신호는 즉시 처리, 확률적 신호는 통계로 1차 거르고 → LLM으로 인과 검증 → 그 다음에만 자동 수정**. 게이트를 겹칠수록 코딩 에이전트에 도달하는 프롬프트는 "모든 스파이크의 덤프"가 아니라 "초점 잡힌 조사 지시"가 된다 [src: how-my-agents-self-heal-in-production].

## 아키텍처 다이어그램 (mermaid/ascii)

```mermaid
flowchart TD
    D[Deploy to production] --> GH[Self-healing GitHub Action triggers]
    GH --> BL[Capture build + server logs]

    BL --> P1{Build path}
    BL --> P2{Server-side path}

    P1 -->|Docker build fails| DIFF1[Pipe error logs + git diff last commit→main]
    DIFF1 --> SWE[Coding agent: research → fix → open PR]

    P2 --> BASE[Baseline: 7-day error logs]
    BASE --> NORM1[Normalize → error signatures<br/>regex strip UUID/timestamp/long-num, truncate 200ch]
    P2 --> WIN[Poll current revision errors<br/>60-min post-deploy window]
    WIN --> NORM2[Normalize same way]

    NORM1 --> POIS{Poisson test<br/>p < 0.05?}
    NORM2 --> POIS
    POIS -->|New signature, repeated| FLAG[Flag as potential regression]
    POIS -->|Observed >> expected| FLAG
    POIS -->|Within distribution| DROP[Drop as noise]

    FLAG --> TRI[Triage agent]
    TRI --> CLS[Classify changed files:<br/>runtime / prompt-config / test / docs / CI]
    CLS -->|non-runtime only| DROP2[Unlikely deploy-caused → stop]
    CLS -->|runtime| CAUSE[Establish causal link:<br/>diff line ↔ observed error]
    CAUSE --> VERDICT[Structured verdict:<br/>decision, confidence, reasoning,<br/>attributed signatures]
    VERDICT -->|green-light| SWE
    SWE --> NOTIFY[Notify human: PR ready for review]
```

이 다이어그램은 본문 article의 흐름도(self-healing-flow / poisson-test / triage-agent 이미지)를 텍스트로 재구성한 것이다 [src: how-my-agents-self-heal-in-production].

## 코드 워크스루 (annotated)

아래 의사코드는 article이 서술한 단계들을 절차로 재구성한 것이다. 정확한 라이브러리 함수명·시그니처·CLI 플래그는 article에 명시되어 있지 않으므로 **discovery-only(공식 docs 캐싱 필요)**로 간주해야 한다. 개념 흐름만 신뢰하라.

```python
# 1) 배포 직후 GitHub Action이 트리거되어 로그를 수집
def on_deploy(revision):
    build_logs, server_logs = capture_logs(revision)

    # --- Path 1: Build failure (deterministic) ---
    if build_failed(build_logs):
        diff = git_diff("main~1", "main")        # 좁은 diff: last commit → main
        hand_off_to_coding_agent(
            error=build_logs,
            diff=diff,
        )
        return

    # --- Path 2: Server-side regression (probabilistic) ---
    baseline = collect_errors(window_days=7)     # 7일 baseline
    baseline_sigs = [normalize(e) for e in baseline]

    observed = poll_errors(revision, window_min=60)  # 배포 후 60분 윈도우
    observed_sigs = [normalize(e) for e in observed]

    candidates = poisson_gate(baseline_sigs, observed_sigs)
    if not candidates:
        return                                    # 분포 안이면 잡음으로 폐기

    verdict = triage_agent(diff=git_diff("main~1", "main"),
                           errors=candidates)
    if verdict.decision == "regression_caused_by_deploy":
        hand_off_to_coding_agent(
            prompt=verdict.focused_investigation,
        )
```

위 `normalize`는 article이 말한 "error signature" 생성이다 — regex로 UUID·timestamp·긴 숫자열을 치환하고 200자로 절단해, 논리적으로 동일한 오류가 표면 차이에도 같은 버킷으로 묶이도록 한다 [src: how-my-agents-self-heal-in-production].

```python
def normalize(error_text):
    s = error_text
    s = regex_replace_uuids(s)         # UUID → <UUID>
    s = regex_replace_timestamps(s)    # timestamp → <TS>
    s = regex_replace_long_numbers(s)  # 긴 숫자열 → <N>
    return s[:200]                     # 200자 절단
```

`poisson_gate`는 7일 baseline으로 각 signature의 시간당 기대 오류율(λ)을 추정하고, 이를 60분 윈도우로 스케일한 뒤, 관측 카운트가 분포가 예측하는 것을 유의하게 초과하면(*p < 0.05*) 회귀 후보로 플래그한다. baseline에 전혀 없던 완전히 새로운 signature는 윈도우 안에서 반복 발생하면 플래그한다 [src: how-my-agents-self-heal-in-production].

```python
def poisson_gate(baseline_sigs, observed_sigs):
    flagged = []
    base_counts = count_by_signature(baseline_sigs)
    obs_counts  = count_by_signature(observed_sigs)
    for sig, obs in obs_counts.items():
        if sig not in base_counts:
            if obs >= REPEAT_THRESHOLD:       # 새 signature가 반복되면
                flagged.append(sig)
            continue
        lam_hour = base_counts[sig] / (7 * 24)   # 시간당 기대율
        lam_window = lam_hour * (60 / 60)        # 60분 윈도우로 스케일
        # 관측이 분포 예측을 유의하게 초과하면 회귀 후보
        if poisson_upper_tail(obs, lam_window) < 0.05:
            flagged.append(sig)
    return flagged
```

트리아지 에이전트는 Deep Agents 위에 구축되었고, last commit의 diff와 특정 오류를 입력으로 받는다. 먼저 변경된 모든 파일을 runtime / prompt·config / test / docs / CI 등으로 분류한다. 비-runtime 파일만 건드렸다면 배포가 오류를 유발했을 가능성은 극히 낮으므로 거기서 멈춘다 — 이것이 "테스트 파일에서 프로덕션 버그로 가는 환각적 인과 사슬"을 차단한다. runtime 변경에 대해서는 diff의 특정 라인과 관측된 오류 사이의 구체적 인과 링크를 확립해야 하며, 결정·confidence·reasoning·귀속된 error signature를 담은 **구조화된 verdict(structured verdict)**를 반환한다 [src: how-my-agents-self-heal-in-production].

```python
def triage_agent(diff, errors):
    files = classify_changed_files(diff)   # runtime / prompt-config / test / docs / CI
    if all(f.kind != "runtime" for f in files):
        return Verdict(decision="not_deploy_caused", confidence="high")
    # runtime 변경: diff 라인 ↔ 오류의 구체적 인과 링크 요구
    return Verdict(
        decision=...,        # regression_caused_by_deploy 등
        confidence=...,
        reasoning=...,
        attributed_signatures=...,   # 좁혀진 focused investigation
    )
```

verdict가 green-light면 코딩 에이전트(article의 Open SWE)가 인계받아 버그를 작업하고 PR을 열며, 준비되면 사람에게 리뷰 알림이 간다 — 오류 탐지부터 제안된 수정까지 전 과정이 수동 개입 없이 일어난다 [src: how-my-agents-self-heal-in-production].

## 결정 표 · Use-When / Avoid-When

| 상황 | Use this pattern | Avoid / 주의 |
|------|------------------|--------------|
| 빈번한 자동 배포 + 사람이 모든 회귀를 즉시 못 보는 서비스 | 전체 self-healing 루프(monitor→triage→PR) 도입 가치 큼 [src: how-my-agents-self-heal-in-production] | 배포 빈도가 낮고 사람 리뷰가 충분하면 ROI 낮음 |
| 빌드 실패 자동 처리 | 즉시 적용 — 좁은 diff + 에러 로그로 결정론적, false positive 거의 없음 [src: how-my-agents-self-heal-in-production] | — |
| 배경 오류율이 높은 프로덕션에서 회귀만 분리하고 싶을 때 | Poisson 게이트로 잡음 위 스파이크만 플래그 [src: how-my-agents-self-heal-in-production] | 오류가 상관·버스티(bursty)하면 독립성 가정 위반 → 통계 단독 신뢰 금지 [src: how-my-agents-self-heal-in-production] |
| 통계 플래그를 코딩 에이전트로 바로 넘기고 싶은 유혹 | 금지 — 반드시 트리아지 게이트 경유 [src: how-my-agents-self-heal-in-production] | 코딩 에이전트는 "변경하려는" 편향이 있어 false positive를 코드로 만든다 [src: how-my-agents-self-heal-in-production] |
| 사전 정의형 모니터를 원할 때 | (보고된 대안) PR 머지마다 LLM이 diff를 읽고 임계값 포함 모니터를 생성하는 방식 — 더 명확한 신호 [src: how-my-agents-self-heal-in-production] | 사후 그룹핑(regex/임베딩)만으로는 신호가 흐릴 수 있음 |
| 고심각도 + 저confidence 인과 사슬 | (future) 즉시 rollback 고려 [src: how-my-agents-self-heal-in-production] | 항상 fix-forward만 하면 위험 |

eval 메커니즘의 정본은 Part 8, durable execution/checkpoint는 CH-11, deep agents 런타임 메커니즘은 Part 3을 참조하라. 이 챕터는 운영 루프 패턴의 EVIDENCE에 한정된다.

## Failure Modes & Troubleshooting

- **상관된 실패를 회귀로 오판**: 트래픽 스파이크나 서드파티 API 장애는 독립성 가정을 깨고, Poisson 테스트만으로는 "코드 때문"과 "외부 때문"을 구분 못 한다. → 트리아지 에이전트를 반드시 게이트로 두어 인과를 검증하라 [src: how-my-agents-self-heal-in-production].
- **환각적 인과 사슬(test/docs → prod bug)**: 트리아지가 비-runtime 변경만 있는데도 인과를 지어내면 false positive PR이 양산된다. → 변경 파일을 runtime/non-runtime으로 먼저 분류해 비-runtime-only면 조기 종료 [src: how-my-agents-self-heal-in-production].
- **error grouping 누락**: regex 정규화(UUID/timestamp/긴 숫자 치환)는 sanitization 한계로 의미가 같은 오류를 못 묶는 경우가 남는다 — article 저자도 "제대로 맞추는 데 시간이 걸렸고 여전히 빠지는 케이스가 있다"고 인정한다 [src: how-my-agents-self-heal-in-production]. → (보고된 개선안) 임베딩 후 클러스터링, 또는 소형 모델로 분류·그룹핑. 단, 클러스터 시프트 vs 정상 변동의 거리 임계값 튜닝이 과제 [src: how-my-agents-self-heal-in-production].
- **과거 버전에서 도입된 지연 발현 버그 미귀속**: 트리아지가 현재 vs 직전 버전 diff만 보면, 더 이전에 들어가 나중에 드러난 버그는 자동 귀속되지 않는다. lookback 확대가 자명한 해법이나, diff를 많이 넣을수록 신호가 흐려져 인과 특정이 어려워진다 — 균형이 미해결 [src: how-my-agents-self-heal-in-production].
- **항상 fix-forward의 위험**: 깨진 배포를 살려둔 채 PR을 만드는 기본 동작은, 고심각도·저confidence 상황에선 부적절. → 심각도·오류율·triage confidence로 rollback vs forward를 분기 [src: how-my-agents-self-heal-in-production].
- **자동 수정의 silent 회귀**: 이 루프가 특히 유용했던 영역은 시끄럽게 죽지 않는 버그 — 잘못된 기본값을 반환하는 silent failure, 코드/배포 간 설정 불일치, 한 버그를 고치면 다음이 드러나는 연쇄 회귀였다 [src: how-my-agents-self-heal-in-production]. 즉 크래시 없는 회귀를 잡는 데 강점이 있으니 모니터링을 크래시에만 묶지 말 것.

## Worked Example

가게 운영 OS의 백엔드 서비스에 새 결제 환불 로직을 배포했다고 하자. 시나리오를 article 패턴에 매핑한다.

1. **배포 → Action 트리거**: 프로덕션 배포 직후 self-healing Action이 빌드·서버 로그를 캡처한다 [src: how-my-agents-self-heal-in-production].
2. **빌드 경로**: Docker 이미지는 정상 빌드 → 빌드 실패 경로는 건너뛴다. (만약 실패였다면 `main~1..main` diff + 에러 로그를 코딩 에이전트에 즉시 인계.)
3. **baseline 수집**: 지난 7일 오류 로그를 normalize. 예) `RefundError: gateway timeout for txn <UUID> at <TS>`가 `RefundError: gateway timeout for txn <UUID> at <TS>`(200자 절단)로 버킷됨 [src: how-my-agents-self-heal-in-production].
4. **60분 윈도우 폴링**: 새 revision에서 같은 방식으로 normalize. `RefundError: negative balance computed`라는 **새 signature**가 60분 안에 14회 반복 → 새 signature 반복 규칙으로 플래그 [src: how-my-agents-self-heal-in-production].
5. **Poisson 게이트**: 기존 `gateway timeout` signature는 시간당 λ를 60분으로 스케일했을 때 관측이 분포 내(잡음)라 폐기. 새 `negative balance` signature는 baseline 부재 + 반복 → 후보로 통과 [src: how-my-agents-self-heal-in-production].
6. **트리아지**: diff 파일 분류 결과 `refund_service.py`(runtime)와 `README.md`(docs)가 변경됨. runtime 변경 존재 → 인과 분석 진행. 트리아지가 `refund_service.py`의 부호 처리 라인과 `negative balance` 오류 사이 구체적 링크를 확립하고, `decision=regression_caused_by_deploy, confidence=high, attributed_signatures=[negative balance computed]`의 구조화 verdict 반환 [src: how-my-agents-self-heal-in-production].
7. **루프 종료**: green-light → 코딩 에이전트가 좁혀진 조사 프롬프트(전체 스파이크 덤프가 아님)를 받아 수정 PR을 열고, 리뷰 준비 알림이 사람에게 간다 [src: how-my-agents-self-heal-in-production].

만약 변경이 `README.md`와 테스트 픽스처뿐이었다면, 트리아지는 비-runtime-only로 판단해 조기 종료하고 PR을 만들지 않았을 것이다 — false positive 방지 [src: how-my-agents-self-heal-in-production]. 이 패턴은 단일 에이전트 배포를 위해 만들어졌지만 "코드를 배포하는 모든 서비스"로 일반화된다: 무언가 깨지고, 누군가 알아채고, 누군가 고치는 — 그 루프를 자동화할수록 엔지니어링 시간이 반응에서 구축으로 이동한다 [src: how-my-agents-self-heal-in-production].

## 근거 (Sources)
- [src: how-my-agents-self-heal-in-production]
